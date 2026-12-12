"""Wrong 6-digit jo: ARTICLE_NOT_FOUND gains a hint for an existing alternative reading."""

import json

import pytest

import lexlink.server as server_mod
from lexlink.cache import get_cache
from lexlink.validation import jo_alternative_codes

FAKE_OC = "unit-test-oc"
EXISTING = {"056800"}  # synthetic: only this article exists
CALLS: list = []


class Client:
    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        jo = params.get("JO") or params.get("jo")
        CALLS.append(jo)
        if jo in EXISTING:
            raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법"}, "조문": {"조문단위": [{"조문번호": "568"}]}}})
        else:
            raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법"}}})
        return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}


@pytest.fixture
def tool(monkeypatch):
    get_cache().invalidate()
    CALLS.clear()
    monkeypatch.setattr(server_mod, "LawAPIClient", Client)
    monkeypatch.setenv("OC", FAKE_OC)
    server = server_mod.create_server()
    yield lambda name, **kw: server._tool_manager.get_tool(name).fn(**kw)
    get_cache().invalidate()


@pytest.mark.unit
def test_candidates_are_conservative():
    assert jo_alternative_codes("005680") == ["056800"]
    assert jo_alternative_codes("003505") == []   # plain 제35조의5: no guess
    assert jo_alternative_codes("003500") == []
    assert jo_alternative_codes("056800") == []


@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_service", "eflaw_service", "law_josub", "eflaw_josub"])
def test_hint_for_existing_alternative(tool, name):
    kw = dict(id="001706", jo="005680", type="JSON")
    if name.startswith("eflaw"):
        kw = dict(mst="284415", ef_yd="20260317", jo="005680", type="JSON")
    out = tool(name, **kw)
    assert out["error_code"] == "ARTICLE_NOT_FOUND"
    assert out["suggested_jo"] == ["056800"]
    assert 'jo="056800"' in out["hints"][0] and 'jo="568"' in out["hints"][0] and "제568조" in out["hints"][0] and "뜻한 조문이" in out["hints"][0]


@pytest.mark.unit
def test_no_hint_when_alternative_missing_and_ok_unchanged(tool, monkeypatch):
    out = tool("law_service", id="001706", jo="003505", type="JSON")
    assert out["error_code"] == "ARTICLE_NOT_FOUND" and "suggested_jo" not in out
    assert CALLS == ["003505"]  # no extra probes for a plain reading
    CALLS.clear()
    ok = tool("law_service", id="001706", jo="056800", type="JSON")
    assert ok.get("status") == "ok" and CALLS == ["056800"]


@pytest.mark.unit
@pytest.mark.parametrize("raw", ["제10조의10", "3의20", "35의10", "10-10"])
def test_non_code_inputs_never_suggest_or_probe(tool, raw):
    out = tool("law_service", id="001706", jo=raw, type="JSON")
    assert out["error_code"] == "ARTICLE_NOT_FOUND" and "suggested_jo" not in out
    assert len(CALLS) == 1


@pytest.mark.unit
def test_bare_code_probe_is_one_plain_call(tool):
    tool("law_service", id="001706", jo="005680", type="JSON")
    assert CALLS == ["005680", "056800"]


@pytest.mark.unit
@pytest.mark.parametrize("mode", ["raise", "error"])
def test_probe_failure_leaves_error_unchanged(tool, monkeypatch, mode):
    class Bad(Client):
        def get(self, endpoint, params, response_type="JSON"):
            jo = params.get("JO") or params.get("jo")
            if jo == "056800":
                if mode == "raise":
                    raise RuntimeError("boom")
                return {"status": "error", "error_code": "UPSTREAM_ERROR", "message": "x"}
            return super().get(endpoint, params, response_type)
    monkeypatch.setattr(server_mod, "LawAPIClient", Bad)
    server = server_mod.create_server()
    out = server._tool_manager.get_tool("law_service").fn(id="001706", jo="005680", type="JSON")
    assert out["error_code"] == "ARTICLE_NOT_FOUND" and "suggested_jo" not in out
