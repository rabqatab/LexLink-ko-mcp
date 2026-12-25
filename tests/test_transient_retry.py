"""#141: one retry of a transient law.go.kr failure (empty-body 404, 5xx) in LawAPIClient.get, within the calling
tool's logical request cap, never cached when it fails. Fault injection through httpx.MockTransport; fake OC only."""

import asyncio
import json
import time

import httpx
import pytest

import lexlink.client as client_mod
import lexlink.server as server_mod
from lexlink import upstream_count as uc
from lexlink.cache import get_cache
from lexlink.client import LawAPIClient

FAKE_OC = "unit-test-oc"
BODY = json.dumps({"법령": {"기본정보": {"법령명_한글": "시험법", "시행일자": "20260101"},
                           "조문": {"조문단위": [{"조문번호": "1", "조문여부": "조문", "조문내용": "제1조(목적) 시험."}]}}},
                  ensure_ascii=False)
SERVICE = "/DRF/lawService.do"
PARAMS = {"OC": FAKE_OC, "target": "eflaw", "MST": "5001"}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(client_mod, "TRANSIENT_RETRY_BACKOFF_S", 0)
    monkeypatch.setenv("OC", FAKE_OC)
    get_cache().invalidate()
    yield
    get_cache().invalidate()


def resp(code, body=""):
    return lambda req: httpx.Response(code, text=body, request=req)


def ok(req):
    return httpx.Response(200, text=BODY, request=req)


def timeout(req):
    raise httpx.ReadTimeout("slow", request=req)


def make_client(behaviours):
    """behaviours: callables(request) -> Response | raises, one per request; the last one repeats."""
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return behaviours[min(len(calls) - 1, len(behaviours) - 1)](request)

    c = LawAPIClient(base_url="http://law.test")
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    return c, calls


def counted(fn):
    """Run fn() under a fresh physical counter; (result, physical requests)."""
    token = uc.start_counter()
    try:
        out = fn()
    finally:
        n = uc.end_counter(token)
    return out, n


# ---------------------------------------------------------------- what is retried

@pytest.mark.unit
def test_empty_404_then_200_is_retried_once():
    c, calls = make_client([resp(404), ok])
    out, n = counted(lambda: c.get(SERVICE, dict(PARAMS), "JSON"))
    assert out["status"] == "ok" and "시험법" in out["raw_content"]
    assert len(calls) == 2 and n == 2                  # the retry is a counted request (request log)


@pytest.mark.unit
@pytest.mark.parametrize("code", [500, 502, 503, 504])
def test_5xx_then_200_is_retried_once(code):
    c, calls = make_client([resp(code, "<html>err</html>"), ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["status"] == "ok" and len(calls) == 2


@pytest.mark.unit
def test_404_twice_gives_the_same_error_as_before():
    c, calls = make_client([resp(404)])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 2                             # one retry only
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR"
    assert out["message"] == "law.go.kr API returned error: 404" and out["upstream_status"] == 404
    assert FAKE_OC not in json.dumps(out, ensure_ascii=False)


@pytest.mark.unit
def test_500_twice_is_one_retry():
    c, calls = make_client([resp(500, "x")])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 2 and out["error_code"] == "UPSTREAM_ERROR" and out["upstream_status"] == 500


@pytest.mark.unit
@pytest.mark.parametrize("code, body", [
    (404, "<html><body>페이지를 찾을 수 없습니다</body></html>"),   # a 404 with a page: a real "not here"
    (400, ""), (403, ""), (429, ""),
])
def test_other_4xx_are_not_retried(code, body):
    c, calls = make_client([resp(code, body), ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 1 and out["status"] == "error" and out["upstream_status"] == code


@pytest.mark.unit
def test_auth_failure_is_not_retried():
    c, calls = make_client([resp(200, "<html><body>사용자 정보 검증에 실패하였습니다.</body></html>"), ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 1 and out["status"] == "error"


@pytest.mark.unit
def test_timeout_is_not_retried():
    c, calls = make_client([timeout, ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 1 and out["error_code"] == "TIMEOUT"


@pytest.mark.unit
def test_a_retry_that_times_out_keeps_the_first_error():
    c, calls = make_client([resp(503, "x"), timeout, ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 2
    assert out["error_code"] == "UPSTREAM_ERROR" and out["upstream_status"] == 503


@pytest.mark.unit
def test_no_retry_when_the_context_deadline_is_too_close():
    c, calls = make_client([resp(503, "x"), ok])
    token = uc.set_deadline(time.monotonic() + 0.5)
    try:
        out = c.get(SERVICE, dict(PARAMS), "JSON")
    finally:
        uc.reset_deadline(token)
    assert len(calls) == 1 and out["upstream_status"] == 503


@pytest.mark.unit
def test_lawsearch_is_retried_too():
    c, calls = make_client([resp(502, "x"), resp(200, '{"LawSearch":{"totalCnt":"0","law":[]}}')])
    out = c.get("/DRF/lawSearch.do", {"OC": FAKE_OC, "target": "eflaw", "query": "시험법"}, "JSON")
    assert out["status"] == "ok" and len(calls) == 2


# ---------------------------------------------------------------- the tool's logical cap, reserve, one per call

_UNSET = object()


def _under_cap(fn, *, cap=None, ceiling=None, used=0, reserve=_UNSET):
    @uc.with_logical_counter
    def run():
        uc.set_call_cap(cap)
        uc.set_retry_ceiling(ceiling)
        for _ in range(used):
            uc.count_logical_call()
        if reserve is _UNSET:
            out = fn()
        else:
            with uc.retry_reserve(reserve):
                out = fn()
        return out, uc.logical_calls()
    return run()


@pytest.mark.unit
@pytest.mark.parametrize("kw", [{"cap": 5, "reserve": 0}, {"ceiling": 5, "reserve": 0}, {"cap": 5, "ceiling": 8, "reserve": 0}])
def test_retry_counts_toward_the_logical_cap(kw):
    c, calls = make_client([resp(404), ok])
    out, logical = _under_cap(lambda: c.get(SERVICE, dict(PARAMS), "JSON"), used=4, **kw)
    assert out["status"] == "ok" and len(calls) == 2 and logical == 5


@pytest.mark.unit
@pytest.mark.parametrize("kw", [
    {"cap": 5, "used": 5, "reserve": 0}, {"ceiling": 5, "used": 5}, {"cap": 5, "ceiling": 8, "used": 5, "reserve": 0},
    {"cap": 5, "used": 1},                   # hard cap, reserve unknown: a later step may need every slot
    {"cap": 5, "used": 1, "reserve": None},
    {"cap": 5, "used": 3, "reserve": 2},     # 3 sent + this retry + 2 promised > 5
    {"ceiling": 5, "used": 3, "reserve": 2},
    {"ceiling": 5, "used": 1},               # ceiling, reserve unknown: no retry either (#141 review M1)
    {"ceiling": 5, "used": 1, "reserve": None},
])
def test_no_retry_without_room_and_the_original_error_comes_back(kw):
    used = kw["used"]
    c, calls = make_client([resp(404), ok])
    out, logical = _under_cap(lambda: c.get(SERVICE, dict(PARAMS), "JSON"), **kw)
    assert len(calls) == 1 and logical == used         # not sent, not counted, no CallCapExceeded
    assert out["error_code"] == "UPSTREAM_ERROR" and out["upstream_status"] == 404
    assert out["message"] == "law.go.kr API returned error: 404"


@pytest.mark.unit
def test_reserve_that_fits_allows_the_retry():
    c, calls = make_client([resp(503, "x"), ok])
    out, logical = _under_cap(lambda: c.get(SERVICE, dict(PARAMS), "JSON"), cap=5, used=2, reserve=2)
    assert out["status"] == "ok" and len(calls) == 2 and logical == 3


@pytest.mark.unit
def test_uncapped_logical_counter_still_counts_the_retry():
    c, calls = make_client([resp(500, "x"), ok])
    out, logical = _under_cap(lambda: c.get(SERVICE, dict(PARAMS), "JSON"), used=7)
    assert out["status"] == "ok" and len(calls) == 2 and logical == 8


@pytest.mark.unit
def test_set_call_cap_keeps_the_retry_ceiling():
    @uc.with_logical_counter
    def run():
        uc.set_retry_ceiling(3)
        uc.set_call_cap(10)
        uc.set_call_cap(None)
        for _ in range(3):
            uc.count_logical_call()
        return uc.retry_allowed()
    assert run() is False
    assert uc.retry_allowed() is True                  # outside a tool call: nothing to cap


@pytest.mark.unit
def test_one_retry_per_tool_call():
    from lexlink._helpers import handle_tool_error
    c, calls = make_client([resp(503, "x"), ok, resp(503, "x"), ok])

    @handle_tool_error
    def tool_call():
        return [c.get(SERVICE, dict(PARAMS), "JSON")["status"], c.get(SERVICE, dict(PARAMS), "JSON")["status"]]

    assert tool_call() == ["ok", "error"] and len(calls) == 3     # the second failure is not retried
    calls.clear()
    assert tool_call()[0] == "ok"                       # a new tool call has its own retry


@pytest.mark.unit
def test_nested_tool_shares_the_outer_retry():
    from lexlink._helpers import handle_tool_error
    c, calls = make_client([resp(503, "x"), ok, resp(503, "x"), ok])

    @handle_tool_error
    def inner():
        return c.get(SERVICE, dict(PARAMS), "JSON")["status"]

    @handle_tool_error
    def outer():
        return [inner(), inner()]

    assert outer() == ["ok", "error"] and len(calls) == 3


@pytest.mark.unit
def test_deadline_during_the_pause_sends_and_counts_nothing(monkeypatch):
    c, calls = make_client([resp(503, "x"), ok])
    # the pause ends past the deadline (as if it had been long): the retry is not sent and not counted
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: uc.set_deadline(time.monotonic() + 0.5))
    token = uc.set_deadline(time.monotonic() + 10)

    @uc.with_logical_counter
    def run():
        uc.set_retry_ceiling(5)
        uc.count_logical_call()
        with uc.retry_reserve(0):         # the retry is allowed: only the deadline after the pause stops it
            return c.get(SERVICE, dict(PARAMS), "JSON"), uc.logical_calls()
    try:
        out, logical = run()
    finally:
        uc.reset_deadline(token)
    assert len(calls) == 1 and logical == 1 and out["upstream_status"] == 503
    # control: the same retry with time left after the pause is sent
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: None)
    c, calls = make_client([resp(503, "x"), ok])
    token = uc.set_deadline(time.monotonic() + 10)
    try:
        out, logical = run()
    finally:
        uc.reset_deadline(token)
    assert len(calls) == 2 and logical == 2 and out["status"] == "ok"


@pytest.mark.unit
def test_failure_is_logged_once_as_error(caplog):
    import logging
    c, _ = make_client([resp(503, "x")])
    with caplog.at_level(logging.INFO, logger="lexlink.client"):
        c.get(SERVICE, dict(PARAMS), "JSON")
    errors = [r for r in caplog.records if r.levelno >= logging.WARNING and "503" in r.getMessage()]
    assert len(errors) == 1


# ---------------------------------------------------------------- through a tool: the cache is never poisoned

def make_tool(monkeypatch, behaviours):
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return behaviours[min(len(calls) - 1, len(behaviours) - 1)](request)

    def make(*a, **k):
        c = LawAPIClient(base_url="http://law.test")
        c.client = httpx.Client(transport=httpx.MockTransport(handler))
        return c

    monkeypatch.setattr(server_mod, "LawAPIClient", make)
    asyncio.set_event_loop(asyncio.new_event_loop())
    server = server_mod.create_server()
    return (lambda **kw: server._tool_manager.get_tool("eflaw_service").fn(**kw)), calls


@pytest.mark.unit
def test_failed_retry_is_not_cached(monkeypatch):
    tool, calls = make_tool(monkeypatch, [resp(404), resp(404), ok])
    first = tool(mst="5001", ef_yd="20260101", sections="full")
    assert first["status"] == "error" and first["error_code"] == "UPSTREAM_ERROR" and len(calls) == 2
    second = tool(mst="5001", ef_yd="20260101", sections="full")
    assert second["status"] == "ok" and len(calls) == 3   # went upstream again
    third = tool(mst="5001", ef_yd="20260101", sections="full")
    assert third["status"] == "ok" and len(calls) == 3    # the good answer is cached


@pytest.mark.unit
def test_recovered_answer_is_cached(monkeypatch):
    tool, calls = make_tool(monkeypatch, [resp(503, "x"), ok])
    assert tool(mst="5001", ef_yd="20260101", sections="full")["status"] == "ok" and len(calls) == 2
    assert tool(mst="5001", ef_yd="20260101", sections="full")["status"] == "ok" and len(calls) == 2


# ---------------------------------------------------------------- tools that count their own requests

def _empty_search(root, key):
    body = json.dumps({root: {"totalCnt": "0", key: []}})
    return lambda req: httpx.Response(200, text=body, request=req)


@pytest.mark.unit
def test_prec_status_upstream_calls_include_the_retry():
    from lexlink.precedent_status import run_prec_status
    c, calls = make_client([resp(503, "x"), _empty_search("PrecSearch", "prec")])
    out, physical = counted(lambda: run_prec_status(get_client=lambda: c, oc=FAKE_OC, case_number="2099다12345",
                                                    prec_id=None))
    assert len(calls) >= 2 and out["upstream_calls"] == len(calls) == physical


@pytest.mark.unit
def test_constitutional_check_upstream_calls_include_the_retry():
    from lexlink.constitutional import run_constitutional_check
    c, calls = make_client([resp(503, "x"), _empty_search("DetcSearch", "Detc")])
    out, physical = counted(lambda: run_constitutional_check(get_client=lambda: c, oc=FAKE_OC, law_name="시험법",
                                                             article=1, official=True))
    assert len(calls) >= 2 and out.get("upstream_calls") == len(calls) == physical
