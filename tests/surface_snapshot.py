"""Wire-level snapshot of LexLink's MCP surface over 2025-11-25 Streamable HTTP.

Used by tests/test_surface_snapshot.py. Runs unchanged on mcp 1.26 and 2.x checkouts (it only
uses lexlink.http_server.create_app and Starlette's TestClient), so a reference ref can be
snapshotted in a temporary copy with its own environment:

    python tests/surface_snapshot.py OUT.json LOG_DIR

Output: initialize result, tools/list, prompts/list, resources/list, resources/templates/list.
"""
import json
import logging
import os
import re
import sys


def _messages(r):
    if "event-stream" in r.headers.get("content-type", ""):
        out = []
        for block in re.split(r"\r?\n\r?\n", r.text):
            data = [ln[5:].lstrip() for ln in block.splitlines() if ln.startswith("data:")]
            if data:
                out.append(json.loads("\n".join(data)))
        return out
    return [r.json()]


def snapshot(log_dir: str) -> dict:
    for k in list(os.environ):
        if k.startswith("LEXLINK_") or k == "OC":
            del os.environ[k]
    os.environ["LEXLINK_ALLOW_NO_AUTH"] = "true"
    os.environ["LEXLINK_LOG_DIR"] = log_dir
    from starlette.testclient import TestClient
    from lexlink import http_server

    h = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}

    def rpc(c, headers, i, method):
        r = c.post("/mcp", json={"jsonrpc": "2.0", "id": i, "method": method}, headers=headers)
        assert r.status_code == 200, (method, r.status_code, r.text)
        return next(m for m in _messages(r) if m.get("id") == i)["result"]

    with TestClient(http_server.create_app(), base_url="http://localhost:8000") as c:
        r = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-11-25", "capabilities": {},
            "clientInfo": {"name": "snapshot", "version": "0"}}})
        out = {"initialize": next(m for m in _messages(r) if m.get("id") == 1)["result"]}
        hs = {**h, "mcp-session-id": r.headers["mcp-session-id"], "mcp-protocol-version": "2025-11-25"}
        c.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers=hs)
        for i, m in enumerate(["tools/list", "prompts/list", "resources/list", "resources/templates/list"], 2):
            out[m] = rpc(c, hs, i, m)
    return out


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump(snapshot(sys.argv[2]), f, ensure_ascii=False, indent=1, sort_keys=True)
