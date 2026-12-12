"""Dual-era compatibility matrix against the real ASGI app (mcp 2.x, one /mcp endpoint).

(a) 2025-11-25: initialize + Mcp-Session-Id, session_not_found 404 body, idle TTL (one timer).
(b) 2026-07-28: stateless server/discover, tools/list, tools/call with Mcp-Method/Mcp-Name;
    header mismatch -> 400 -32020; GET/DELETE -> 405; no session binding, no 503 at the cap.
(c) X-LexLink-OC in both eras: the caller's OC reaches law.go.kr (mocked) and never appears in
    responses or logs.
(d) request log rows in both eras.
Synthetic values only; the upstream is an httpx MockTransport.
"""
import asyncio
import json
import logging
import os
import sys
import threading
from pathlib import Path

import httpx
import pytest
from mcp.shared.inbound import encode_header_value  # non-ASCII Mcp-Name -> =?base64?...?=
from starlette.testclient import TestClient

from lexlink import http_server, server as server_mod
from lexlink.params import set_ignore_oc_override
from lexlink.raw_logger import _parse_response_messages

pytestmark = pytest.mark.unit

TOKEN = "fake-token-dual-aaaaaaaa"
TOKEN2 = "fake-token-dual-bbbbbbbb"
ENV_OC = "fake-env-oc-5151"
HDR_OC = "fake-user-oc-6262"
HDR_OC2 = "fake-user-oc-7373"
LEGACY = "2025-11-25"
MODERN = "2026-07-28"
ACCEPT = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
MODERN_META = {
    "io.modelcontextprotocol/protocolVersion": MODERN,
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "modern-cli", "version": "2.5.0"},
}
LAW = {"LawSearch": {"law": [{"법령명한글": "민법", "법령일련번호": "1", "법령ID": "1", "현행연혁코드": "현행",
                              "시행일자": "20240101", "공포일자": "20240101", "법령구분명": "법률",
                              "법령상세링크": "/DRF/lawService.do?OC={oc}&target=law&MST=1"}],
                      "totalCnt": 1, "page": 1}}


@pytest.fixture
def env(monkeypatch, tmp_path):
    for k in list(os.environ):
        if k.startswith("LEXLINK_"):
            monkeypatch.delenv(k)
    monkeypatch.setenv("LEXLINK_AUTH_TOKENS", f"a:{TOKEN},b:{TOKEN2}")
    monkeypatch.setenv("LEXLINK_ALLOWED_HOSTS", "testserver")
    monkeypatch.setenv("LEXLINK_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LEXLINK_ACCEPT_OC_HEADER", "true")
    monkeypatch.setenv("OC", ENV_OC)
    seen = []  # (path, OC) as received by the mocked law.go.kr
    mode = {"echo": False}
    lock = threading.Lock()

    def handler(request: httpx.Request):
        oc = request.url.params.get("OC")
        with lock:
            seen.append((request.url.path, oc))
        body = json.dumps(LAW, ensure_ascii=False).replace("{oc}", oc or "")
        if mode["echo"]:
            body = body.replace("민법", f"민법 echo {oc} end", 1)
        return httpx.Response(200, text=body, request=request)

    real = server_mod.LawAPIClient

    def make_client(*a, **k):
        c = real(base_url="http://law.test")
        c.client = httpx.Client(transport=httpx.MockTransport(handler))
        return c

    monkeypatch.setattr(server_mod, "LawAPIClient", make_client)
    from lexlink.cache import get_cache
    get_cache().invalidate()
    yield seen, mode, tmp_path
    set_ignore_oc_override(False)
    get_cache().invalidate()


def _auth(token=TOKEN):
    return {**ACCEPT, "Authorization": f"Bearer {token}"}


def _messages(r):
    return _parse_response_messages(r.content, r.headers.get("content-type", ""))


def _result(r, rid):
    msg = next(m for m in _messages(r) if m.get("id") == rid)
    assert "result" in msg, msg
    return msg["result"]


def _logs(tmp):
    rows = []
    for p in sorted(Path(tmp / "logs").glob("*.jsonl")):
        rows += [json.loads(x) for x in p.read_text().splitlines()]
    return rows


def _raw_logs(tmp):
    return "\n".join(p.read_text() for p in Path(tmp / "logs").glob("*.jsonl"))


# --------------------------------------------------------------------------- clients

def legacy_session(c, token=TOKEN, client="legacy-cli"):
    r = c.post("/mcp", headers=_auth(token), json={
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": LEGACY, "capabilities": {},
                   "clientInfo": {"name": client, "version": "1.32.2"}}})
    assert r.status_code == 200, r.text
    assert _result(r, 1)["protocolVersion"] == LEGACY
    h = {**_auth(token), "mcp-session-id": r.headers["mcp-session-id"],
         "mcp-protocol-version": LEGACY}
    assert c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "method": "notifications/initialized"}
                  ).status_code == 202
    return h


def legacy(c, h, method, params=None, rid=10, oc=None, extra=None):
    hh = {**h, **(extra or {}), **({"X-LexLink-OC": oc} if oc else {})}
    return c.post("/mcp", headers=hh, json={"jsonrpc": "2.0", "id": rid, "method": method,
                                            "params": params or {}})


def modern(c, method, params=None, rid=10, oc=None, token=TOKEN, name=None, extra=None,
           mcp_method=None):
    params = {**(params or {}), "_meta": MODERN_META}
    h = {**_auth(token), "MCP-Protocol-Version": MODERN, "Mcp-Method": mcp_method or method,
         **({"Mcp-Name": encode_header_value(name)} if name else {}),
         **({"X-LexLink-OC": oc} if oc else {}),
         **(extra or {})}
    return c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": rid, "method": method,
                                           "params": params})


def modern_call(c, tool, args, rid=10, **kw):
    return modern(c, "tools/call", {"name": tool, "arguments": args}, rid=rid, name=tool, **kw)


# ----------------------------------------------------------------- configuration

def test_one_idle_timer_and_one_session_cap(env):
    app = http_server.create_app()
    with TestClient(app):
        mgr = app.mcp_server.session_manager
        assert mgr.session_idle_timeout is None  # LEXLINK_SESSION_IDLE_TTL_SEC is the only timer
        assert mgr.max_sessions is None  # LEXLINK_MAX_SESSIONS is the only cap
        assert mgr.stateless is False  # 2025-era clients keep initialize + sessions
        assert mgr.max_request_body_size == 8 * 1024 * 1024  # = mcp-gateway's request limit
    assert app.session_binding.idle_ttl == 3600 and app.session_binding.max_sessions == 10000


def test_request_body_limit_env(env, monkeypatch):
    monkeypatch.setenv("LEXLINK_MAX_REQUEST_BODY_BYTES", "2048")
    app = http_server.create_app()
    with TestClient(app) as c:
        assert app.mcp_server.session_manager.max_request_body_size == 2048
        big = {"jsonrpc": "2.0", "id": 1, "method": "tools/list",
               "params": {"_meta": MODERN_META, "pad": "x" * 4096}}
        r = c.post("/mcp", json=big, headers={**_auth(), "MCP-Protocol-Version": MODERN,
                                               "Mcp-Method": "tools/list"})
        assert r.status_code == 413
    for bad in ("0", "-1", "abc"):
        monkeypatch.setenv("LEXLINK_MAX_REQUEST_BODY_BYTES", bad)
        with pytest.raises(RuntimeError, match="LEXLINK_MAX_REQUEST_BODY_BYTES"):
            http_server.create_app()


# ----------------------------------------------------------- (a) 2025-11-25 era

def test_legacy_session_flow_unchanged(env):
    seen, _, tmp = env
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c)
        tools = _result(legacy(c, h, "tools/list", rid=2), 2)["tools"]
        assert len(tools) == 68
        res = _result(legacy(c, h, "tools/call", {"name": "law_search", "arguments": {"query": "민법"}},
                             rid=3), 3)
        assert res["_meta"]["lexlink/upstream_calls"] == len(seen) >= 1
        # owner DELETE ends the session; the id then answers the actionable 404
        assert c.delete("/mcp", headers=h).status_code == 200
        r = legacy(c, h, "tools/list", rid=4)
        assert r.status_code == 404
        _assert_session_not_found(r)


def _assert_session_not_found(r):
    data = r.json()
    assert data["error"]["data"] == {"error_code": "session_not_found"}
    assert data["error"]["code"] == -32600
    assert "initialize" in data["error"]["message"] and "세션을 찾을 수 없습니다" in data["error"]["message"]
    assert int(r.headers["content-length"]) == len(r.content)


@pytest.mark.parametrize("method", ["POST", "GET", "DELETE"])
def test_legacy_unknown_and_foreign_session_404_body(env, method):
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c)
        foreign = {**h, "Authorization": f"Bearer {TOKEN2}"}
        unknown = {**h, "mcp-session-id": "f" * 32}
        for hh in (unknown, foreign):
            r = c.request(method, "/mcp", headers=hh,
                          json={"jsonrpc": "2.0", "id": 5, "method": "tools/list"} if method == "POST" else None)
            assert r.status_code == 404
            _assert_session_not_found(r)


def test_sdk_not_found_matched_by_content_not_bytes():
    from mcp.server.streamable_http_manager import _error_response
    from lexlink.http_security import _is_sdk_not_found
    sdk = _error_response("Session not found", 404)
    assert sdk.status_code == 404 and _is_sdk_not_found(bytes(sdk.body))  # the real SDK body
    # mcp 1.26 form, other id / spacing / key order: still the SDK's "Session not found"
    assert _is_sdk_not_found(b'{"jsonrpc":"2.0","id":"server-error","error":{"code":-32600,"message":"Session not found"}}')
    assert _is_sdk_not_found(b'{"error": {"message": "Session not found", "code": -32600}, "id": null, "jsonrpc": "2.0"}')
    for other in (b'{"jsonrpc":"2.0","id":1,"error":{"code":-32600,"message":"Not Found"}}', b"Not Found",
                  b'{"x":1}', b"", b'{"jsonrpc":"2.0","id":1,"result":{},"error":{"message":"Session not found"}}'):
        assert not _is_sdk_not_found(other)


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_legacy_idle_ttl_is_the_only_timer(env, monkeypatch):
    monkeypatch.setenv("LEXLINK_SESSION_IDLE_TTL_SEC", "100")
    clock = FakeClock()
    app = http_server.create_app(clock=clock)
    with TestClient(app) as c:
        h = legacy_session(c)
        clock.t += 99
        assert legacy(c, h, "tools/list", rid=2).status_code == 200  # activity resets the timer
        clock.t += 99
        assert legacy(c, h, "tools/list", rid=3).status_code == 200
        clock.t += 101
        r = legacy(c, h, "tools/list", rid=4)
        assert r.status_code == 404
        _assert_session_not_found(r)
        # really terminated in the SDK too (not only hidden by the binding)
        assert app.mcp_server.session_manager._server_instances == {}
        assert legacy_session(c)  # a new initialize works


# ---------------------------------------------------------- (b) 2026-07-28 era

def test_modern_stateless_flow(env):
    seen, _, tmp = env
    app = http_server.create_app()
    with TestClient(app) as c:
        r = modern(c, "server/discover", rid=1)
        assert r.status_code == 200 and "mcp-session-id" not in r.headers
        disc = _result(r, 1)
        assert MODERN in disc["supportedVersions"]
        assert disc["capabilities"]["tools"] == {"listChanged": False}
        assert "LexLink" in disc["instructions"]
        r = modern(c, "tools/list", rid=2)
        assert r.status_code == 200 and "mcp-session-id" not in r.headers
        tools = _result(r, 2)["tools"]
        assert len(tools) == 68 and all("lexlink/policy" in t["_meta"] for t in tools)
        r = modern_call(c, "law_search", {"query": "민법"}, rid=3)
        assert r.status_code == 200 and "mcp-session-id" not in r.headers
        res = _result(r, 3)
        assert res["resultType"] == "complete" and not res.get("isError")
        assert res["_meta"]["lexlink/upstream_calls"] == len(seen) >= 1
        assert res["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "LexLink - Korean Law API"
        r = modern(c, "resources/read", {"uri": "lexlink://law/민법"}, rid=4, name="lexlink://law/민법")
        assert r.status_code == 200, r.text
        assert json.loads(_result(r, 4)["contents"][0]["text"])["query"] == "민법"
        r = modern(c, "prompts/get", {"name": "search-korean-law", "arguments": {"law_name": "민법"}},
                   rid=5, name="search-korean-law")
        assert r.status_code == 200 and _result(r, 5)["messages"]
    # nothing was bound, reserved or created as a session
    assert app.session_binding._bindings == {} and app.session_binding._reserved == 0
    assert app.session_binding._meta == {}


def test_tools_list_identical_in_both_eras(env):
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c)
        old = {"tools/list": _result(legacy(c, h, "tools/list", rid=2), 2)}
        new = {"tools/list": _result(modern(c, "tools/list", rid=2), 2)}
        for m in ("prompts/list", "resources/list", "resources/templates/list"):
            old[m] = _result(legacy(c, h, m, rid=3), 3)
            new[m] = _result(modern(c, m, rid=3), 3)
    for m, key in (("tools/list", "tools"), ("prompts/list", "prompts"), ("resources/list", "resources"),
                   ("resources/templates/list", "resourceTemplates")):
        assert old[m][key] == new[m][key], m
        # 2026-07-28 only adds the envelope fields (cache hints, resultType, serverInfo stamp)
        assert set(new[m]) - set(old[m]) <= {"ttlMs", "cacheScope", "resultType", "_meta"}, m
        assert set(new[m].get("_meta", {})) <= {"io.modelcontextprotocol/serverInfo"}, m


@pytest.mark.parametrize("case", ["no_method", "wrong_method", "no_name", "wrong_name"])
def test_modern_header_mismatch_is_400_32020(env, case):
    with TestClient(http_server.create_app()) as c:
        kw = {"no_method": {"mcp_method": ""}, "wrong_method": {"mcp_method": "tools/list"},
              "no_name": {"name": None}, "wrong_name": {"name": "law_search"}}[case]
        name = kw.pop("name", "cache_stats")
        r = modern(c, "tools/call", {"name": "cache_stats", "arguments": {}}, rid=9, name=name,
                   extra={"Mcp-Method": kw["mcp_method"]} if "mcp_method" in kw else None)
        assert r.status_code == 400
        assert r.json()["error"]["code"] == -32020


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_modern_get_delete_are_405(env, method):
    with TestClient(http_server.create_app()) as c:
        r = c.request(method, "/mcp", headers={**_auth(), "MCP-Protocol-Version": MODERN})
        assert r.status_code == 405 and r.headers["allow"] == "POST"


def test_modern_auth_still_required(env):
    with TestClient(http_server.create_app()) as c:
        r = modern(c, "tools/list", token="not-a-token")
        assert r.status_code == 401


def test_modern_is_not_limited_by_the_session_cap_and_ignores_session_ids(env, monkeypatch):
    monkeypatch.setenv("LEXLINK_MAX_SESSIONS", "1")
    app = http_server.create_app()
    with TestClient(app) as c:
        h = legacy_session(c)
        r = c.post("/mcp", headers=_auth(), json={"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                                 "params": {"protocolVersion": LEGACY, "capabilities": {},
                                                            "clientInfo": {"name": "x", "version": "0"}}})
        assert r.status_code == 503 and r.json()["error"] == "too_many_sessions"
        for i in range(5):  # sessionless: never 503
            assert modern(c, "tools/list", rid=20 + i).status_code == 200
        # an Mcp-Session-Id on a 2026-07-28 request is ignored: no 404, even foreign/unknown ids
        for sid in (h["mcp-session-id"], "0" * 32):
            r = modern(c, "tools/list", rid=30, token=TOKEN2, extra={"mcp-session-id": sid})
            assert r.status_code == 200 and "mcp-session-id" not in r.headers
        assert legacy(c, h, "tools/list", rid=40).status_code == 200  # the legacy session is intact
    assert len(app.session_binding._bindings) == 1


def test_sse_transport_never_bypasses_binding(env):
    app = http_server.create_app("sse")
    assert app.session_binding.modern_bypass is False
    assert http_server.create_app().session_binding.modern_bypass is True


def test_is_modern_request_mirrors_the_sdk_router():
    from mcp_types.version import HANDSHAKE_PROTOCOL_VERSIONS
    from lexlink.http_security import is_modern_request

    def scope(*values):
        return {"headers": [(b"mcp-protocol-version", v.encode()) for v in values]}

    assert not is_modern_request({"headers": []})
    for v in HANDSHAKE_PROTOCOL_VERSIONS:
        assert not is_modern_request(scope(v))
    assert is_modern_request(scope(MODERN))
    assert is_modern_request(scope("garbage"))  # the SDK rejects it on its modern path
    assert is_modern_request(scope(MODERN, LEGACY)) and not is_modern_request(scope(LEGACY, MODERN))


@pytest.mark.parametrize("pv_values,path", [
    (["garbage"], "modern"),
    ([""], "modern"),
    ([MODERN, LEGACY], "modern"),  # the SDK and LexLink both read the first header
    ([LEGACY, MODERN], "legacy"),
    ([LEGACY], "legacy"),
    ([], "legacy"),
])
def test_edge_protocol_headers_take_the_same_path_in_lexlink_and_the_sdk(env, monkeypatch, pv_values, path):
    """Drive the real session manager and record which path it took and what it received."""
    import mcp.server.streamable_http_manager as mgr_mod
    taken = []
    real_modern = mgr_mod.handle_modern_request
    real_stateful = mgr_mod.StreamableHTTPSessionManager._handle_stateful_request

    async def spy_modern(app, security, json_response, lifespan, scope, receive, send):
        taken.append(("modern", [k for k, _ in scope["headers"]]))
        await real_modern(app, security, json_response, lifespan, scope, receive, send)

    async def spy_stateful(self, scope, receive, send):
        taken.append(("legacy", [k for k, _ in scope["headers"]]))
        await real_stateful(self, scope, receive, send)

    monkeypatch.setattr(mgr_mod, "handle_modern_request", spy_modern)
    monkeypatch.setattr(mgr_mod.StreamableHTTPSessionManager, "_handle_stateful_request", spy_stateful)
    from lexlink.http_security import is_modern_request
    app = http_server.create_app()
    with TestClient(app) as c:
        h = legacy_session(c)  # a real session of TOKEN
        taken.clear()
        raw = [("authorization", f"Bearer {TOKEN2}"), ("accept", ACCEPT["Accept"]),
               ("content-type", "application/json"), ("mcp-session-id", h["mcp-session-id"]),
               *[("mcp-protocol-version", v) for v in pv_values]]
        scope_headers = [(k.encode(), v.encode()) for k, v in raw]
        assert is_modern_request({"headers": scope_headers}) is (path == "modern")
        r = c.post("/mcp", headers=raw, json={"jsonrpc": "2.0", "id": 3, "method": "tools/list",
                                              "params": {"_meta": MODERN_META}})
        if path == "modern":
            assert taken and taken[0][0] == "modern"
            # the other token's session id never reaches the SDK on the sessionless path
            assert b"mcp-session-id" not in taken[0][1]
            assert r.status_code in (200, 400) and "mcp-session-id" not in r.headers
        else:
            # TOKEN2 presenting TOKEN's session: stopped by the binding before the SDK
            assert taken == [] and r.status_code == 404
    assert len(app.session_binding._bindings) == 1


def test_session_id_is_stripped_only_on_the_modern_bypass():
    from lexlink.http_security import SessionBindingMiddleware
    seen = []

    async def app(scope, receive, send):
        seen.append([k for k, _ in scope["headers"]])
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(m):
        pass

    mw = SessionBindingMiddleware(app, 10, idle_ttl=0, modern_bypass=True)
    scope = {"type": "http", "method": "POST", "path": "/mcp", "query_string": b"", "state": {},
             "headers": [(b"mcp-session-id", b"a" * 32), (b"mcp-protocol-version", MODERN.encode()),
                         (b"mcp-session-id", b"b" * 32)]}
    asyncio.run(mw(scope, receive, send))
    assert seen[-1] == [b"mcp-protocol-version"]
    assert len(scope["headers"]) == 3  # the caller's scope is not mutated


def test_failing_resource_read_does_not_log_the_law_name(env, caplog):
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c)
        with caplog.at_level(logging.INFO):
            r = legacy(c, h, "resources/read", {"uri": "lexlink://law/비밀사건법률명/../x"}, rid=7)
            assert r.status_code == 200 and "error" in _messages(r)[-1]
            r = modern(c, "resources/read", {"uri": "lexlink://nope/비밀사건법률명"}, rid=8,
                       name="lexlink://nope/비밀사건법률명")
            # 2026-07-28 answers an unknown resource with HTTP 400 + JSON-RPC -32602
            assert r.status_code == 400 and _messages(r)[-1]["error"]["code"] == -32602
    assert "비밀사건법률명" not in caplog.text


def test_no_opentelemetry_middleware():
    names = [type(m).__name__ for m in server_mod.create_server().middleware]
    assert "OpenTelemetryMiddleware" not in names and names[-1] == "LexLinkRequestMiddleware"


def test_jsonrpc_error_before_the_tool_logs_no_upstream_count(env):
    _, _, tmp = env
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c)
        r = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 9, "method": "tools/call"})
        assert _messages(r)[-1]["error"]["code"] == -32602
    row = next(e for e in _logs(tmp) if e["method"] == "tools/call")
    assert row["status"] == "error" and "upstream_calls" not in row


# ---------------------------------------------------- (c) X-LexLink-OC, both eras

def _call_in_era(c, era, tool, args, rid, oc=None, h=None):
    if era == "legacy":
        return legacy(c, h, "tools/call", {"name": tool, "arguments": args}, rid=rid, oc=oc)
    return modern_call(c, tool, args, rid=rid, oc=oc)


@pytest.mark.parametrize("era", ["legacy", "modern"])
def test_header_oc_reaches_upstream_and_never_leaks(env, era):
    seen, mode, tmp = env
    mode["echo"] = True  # upstream echoes the OC it received into free text
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c) if era == "legacy" else None
        r = _call_in_era(c, era, "law_search", {"query": "민법", "oc": "fake-arg-oc-8484"}, 11, oc=HDR_OC, h=h)
        assert r.status_code == 200
        assert seen and {o for _, o in seen} == {HDR_OC}  # the caller's own OC, not the server's
        res = _result(r, 11)
        assert res["_meta"]["lexlink/upstream_calls"] == len(seen)
        assert "echo" in r.text and HDR_OC not in r.text and ENV_OC not in r.text
        n = len(seen)
        r = _call_in_era(c, era, "law_search", {"query": "형법"}, 12, h=h)  # no header: server OC
        assert {o for _, o in seen[n:]} == {ENV_OC} and ENV_OC not in r.text
        n = len(seen)
        r = _call_in_era(c, era, "law_search", {"query": "상법"}, 13, oc=HDR_OC2, h=h)
        assert {o for _, o in seen[n:]} == {HDR_OC2} and HDR_OC2 not in r.text
    raw = _raw_logs(tmp)
    assert raw
    for secret in (HDR_OC, HDR_OC2, ENV_OC, "fake-arg-oc-8484"):
        assert secret not in raw
    rows = [e for e in _logs(tmp) if e["method"] == "tools/call"]
    assert [e["oc_source"] for e in rows] == ["header", "server", "header"]


@pytest.mark.parametrize("era", ["legacy", "modern"])
@pytest.mark.parametrize("oc", ["text", "content", "isError"])
def test_oc_that_equals_an_envelope_key_does_not_break_the_result(env, era, oc):
    """Only content[].text and structuredContent are masked, never the result envelope."""
    seen, _, _ = env
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c) if era == "legacy" else None
        r = _call_in_era(c, era, "law_search", {"query": "민법"}, 14, oc=oc, h=h)
        res = _result(r, 14)
        assert {o for _, o in seen} == {oc}
        assert res["content"][0]["type"] == "text" and isinstance(res["content"][0]["text"], str)
        assert res.get("isError") in (None, False)
        assert isinstance(res["_meta"]["lexlink/upstream_calls"], int)


def test_modern_host_validation(env):
    with TestClient(http_server.create_app()) as c:
        r = modern(c, "tools/list", extra={"Host": "evil.example"})
        assert r.status_code == 421


def test_oc_header_off_ignores_header_in_both_eras(env, monkeypatch):
    seen, _, _ = env
    monkeypatch.setenv("LEXLINK_ACCEPT_OC_HEADER", "false")
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c)
        _call_in_era(c, "legacy", "law_search", {"query": "민법"}, 1, oc=HDR_OC, h=h)
        _call_in_era(c, "modern", "law_search", {"query": "형법"}, 2, oc=HDR_OC)
    assert seen and {o for _, o in seen} == {ENV_OC}


def test_modern_resource_read_uses_its_own_header_oc(env):
    seen, _, _ = env
    with TestClient(http_server.create_app()) as c:
        uri = "lexlink://law/없는법령다"
        r = modern(c, "resources/read", {"uri": uri}, rid=3, name=uri, oc=HDR_OC2)
        assert r.status_code == 200, r.text
        assert seen and {o for _, o in seen} == {HDR_OC2} and HDR_OC2 not in r.text


def test_sdk_log_records_are_masked(monkeypatch, caplog):
    from lexlink import oc_context
    from lexlink._helpers import install_sdk_log_masking
    monkeypatch.setenv("OC", ENV_OC)
    monkeypatch.setenv("LEXLINK_ACCEPT_OC_HEADER", "true")
    install_sdk_log_masking()
    sdk_logger = logging.getLogger("mcp.server.mcpserver.server")
    token = oc_context.begin_request_oc({oc_context.OC_HEADER: HDR_OC})
    try:
        with caplog.at_level(logging.INFO, logger="mcp.server.mcpserver.server"):
            sdk_logger.info("Tool %r failed: %r", "law_search", f"boom OC={HDR_OC} {ENV_OC}")
            try:
                raise ValueError(f"upstream said {HDR_OC}")
            except ValueError:
                sdk_logger.exception("Tool %r raised an unexpected exception", "law_search")
    finally:
        oc_context.end_request_oc(token)
    text = caplog.text + "".join(r.exc_text or "" for r in caplog.records)
    assert "boom" in text and "upstream said" in text
    assert HDR_OC not in text and ENV_OC not in text


def test_mcp_error_message_is_masked(monkeypatch):
    from mcp.shared.exceptions import MCPError
    from lexlink import oc_context
    from lexlink._helpers import _masked_mcp_error
    monkeypatch.setenv("LEXLINK_ACCEPT_OC_HEADER", "true")
    token = oc_context.begin_request_oc({oc_context.OC_HEADER: HDR_OC})
    try:
        masked = _masked_mcp_error(MCPError(-32602, f"bad {HDR_OC}", {"echo": HDR_OC}))
        clean = MCPError(-32602, "bad thing")
        assert _masked_mcp_error(clean) is clean
        plain = ValueError("x")
        assert _masked_mcp_error(plain) is plain
    finally:
        oc_context.end_request_oc(token)
    assert masked.code == -32602 and "bad" in masked.message
    assert HDR_OC not in masked.message and HDR_OC not in json.dumps(masked.data)


# ------------------------------------------------------- (d) request log, both eras

def test_request_log_rows_in_both_eras(env):
    seen, _, tmp = env
    with TestClient(http_server.create_app()) as c:
        h = legacy_session(c, client="LexAgent")
        legacy(c, h, "tools/call", {"name": "law_search", "arguments": {"query": "민법"}}, rid=5,
               extra={"X-Request-Id": "gw-legacy-1"})
        n_legacy = len(seen)
        modern(c, "server/discover", rid=1, extra={"X-Request-Id": "gw-modern-0"})
        modern_call(c, "law_search", {"query": "형법"}, rid=6, extra={"X-Request-Id": "gw-modern-1"})
        n_modern = len(seen) - n_legacy
        modern_call(c, "law_search", {"query": "형법"}, rid=7)  # cached
        modern(c, "tools/call", {"name": "cache_stats", "arguments": {}}, rid=8, name="law_search")
    rows = _logs(tmp)
    by_rid = {e.get("gateway_request_id"): e for e in rows}
    lg = by_rid["gw-legacy-1"]
    assert lg["method"] == "tools/call" and lg["tool_name"] == "law_search"
    assert lg["client_name"] == "LexAgent" and lg["client_version"] == "1.32.2"
    assert lg["upstream_calls"] == n_legacy >= 1 and lg["protocol_version"] == LEGACY
    assert lg["status"] == "ok" and lg["http_status"] == 200
    disc = by_rid["gw-modern-0"]
    assert disc["method"] == "server/discover" and disc["protocol_version"] == MODERN
    assert disc["client_name"] == "modern-cli" and disc["client_version"] == "2.5.0"
    md = by_rid["gw-modern-1"]
    assert md["method"] == "tools/call" and md["tool_name"] == "law_search" and md["status"] == "ok"
    assert md["client_name"] == "modern-cli" and md["protocol_version"] == MODERN
    assert md["upstream_calls"] == n_modern >= 1
    assert md["result_total"] == 1 and md["result_rows"] == 1
    modern_calls = [e for e in rows if e.get("protocol_version") == MODERN and e["method"] == "tools/call"]
    assert [e["upstream_calls"] for e in modern_calls[1:2]] == [0]  # cache hit
    mismatch = modern_calls[-1]
    assert mismatch["status"] == "error" and mismatch["http_status"] == 400
    assert mismatch["error_code"] == "-32020" and "upstream_calls" not in mismatch
    init = next(e for e in rows if e["method"] == "initialize")
    assert init["client_name"] == "LexAgent"
    assert TOKEN not in json.dumps(rows)


# -------------------------------------------------------- in-process and stdio

@pytest.mark.parametrize("mode", ["legacy", "auto"])
def test_in_process_both_eras_count_and_policy(env, mode):
    from mcp.client import Client
    seen, _, _ = env
    server = server_mod.create_server()

    async def run():
        async with Client(server, mode=mode) as client:
            res = await client.call_tool("law_search", {"query": "민법"})
            tools = (await client.list_tools()).tools
            return res, tools

    res, tools = asyncio.run(run())
    assert res.meta["lexlink/upstream_calls"] == len(seen) >= 1
    assert len(tools) == 68 and all("lexlink/policy" in (t.meta or {}) for t in tools)


@pytest.mark.parametrize("mode,version", [("legacy", LEGACY), ("auto", MODERN)])
def test_stdio_both_eras(mode, version):
    from mcp.client import Client
    from mcp.client.stdio import StdioServerParameters

    env = {k: v for k, v in os.environ.items() if not k.startswith("LEXLINK_")}
    env["OC"] = "fake-oc-for-tests"
    params = StdioServerParameters(command=sys.executable, args=["-m", "lexlink.stdio_server"], env=env)

    async def run():
        async with Client(params, mode=mode) as client:
            res = await client.call_tool("cache_stats", {})
            return client.protocol_version, res, (await client.list_tools()).tools

    negotiated, res, tools = asyncio.run(asyncio.wait_for(run(), timeout=60))
    assert negotiated == version
    assert not res.is_error and res.meta["lexlink/upstream_calls"] == 0
    assert len(tools) == 68
