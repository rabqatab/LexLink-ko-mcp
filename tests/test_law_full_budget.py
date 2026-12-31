"""#161: law_service/eflaw_service answers within the 45K hard limit. Offline, synthetic laws only.

(2) a paged answer (raw_content and every field counted) stays within the limit;
(1, decision A 2026-12-31) an unpaged sections="full" over it is the offset=0 page of the default
size plus a size_note; max_chars=0 still gives the whole law; a law that fits is unchanged.
"""

import asyncio
import json

import pytest

import lexlink.server as server_mod
from lexlink import sizing
from lexlink.cache import get_cache
from lexlink.search_budget import search_hard_max_chars, text_len

pytestmark = pytest.mark.unit

TOOLS = [("law_service", {}), ("eflaw_service", {"ef_yd": "20200101"})]


def meta_law(n_units=300, per=120, annexes=12) -> str:
    """Little article text per unit, many metadata keys: raw_content far over the article count."""
    units = []
    for i in range(1, n_units + 1):
        units.append({
            "조문키": f"{i:04d}001", "조문번호": str(i), "조문가지번호": "", "조문여부": "조문",
            "조문제목": f"제목{i}", "조문시행일자": "20200101", "조문제개정유형": "일부개정",
            "조문이동이전": "", "조문이동이후": "", "조문변경여부": "N", "조문참고자료": "",
            "조문내용": f"제{i}조(제목{i}) " + "가나다라" * (per // 4) + f" 끝{i}",
            "항": [{"항번호": "①", "항제개정유형": "", "항제개정일자문자열": "",
                   "항내용": f"①{i} " + "마바" * 10,
                   "호": [{"호번호": f"{h}.", "호가지번호": "", "호내용": f"{h}. " + "사아" * 5} for h in range(1, 4)]}],
        })
    law = {"기본정보": {"법령명_한글": "합성메타법", "법령ID": "000009", "시행일자": "20200101"},
           "조문": {"조문단위": units},
           "부칙": {"부칙단위": [{"부칙내용": "부칙 " * 40}]}}
    if annexes:
        law["별표"] = {"별표단위": [{"별표번호": f"{n:04d}", "별표가지번호": "00", "별표구분": "별표",
                                 "별표제목": f"합성 기준표{n}", "별표내용": [["자" * 2000]]} for n in range(1, annexes + 1)]}
    return json.dumps({"법령": law}, ensure_ascii=False)


def small_law() -> str:
    units = [{"조문번호": str(i), "조문여부": "조문", "조문제목": f"제목{i}",
              "조문내용": f"제{i}조(제목{i}) " + "가" * 300} for i in range(1, 11)]
    return json.dumps({"법령": {"기본정보": {"법령명_한글": "합성소법"}, "조문": {"조문단위": units},
                              "부칙": {"부칙단위": [{"부칙내용": "부칙"}]}}}, ensure_ascii=False)


class StubClient:
    payload: dict = {}

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        return {"status": "ok", "request_id": "r", "upstream_type": response_type,
                "raw_content": StubClient.payload[params.get("target")]}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    get_cache().invalidate()
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    monkeypatch.delenv("LEXLINK_SEARCH_HARD_MAX_CHARS", raising=False)
    monkeypatch.delenv("LEXLINK_SEARCH_MAX_CHARS", raising=False)
    StubClient.payload = {}
    yield
    get_cache().invalidate()


@pytest.fixture
def call(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", StubClient)
    monkeypatch.setenv("OC", "test")
    server = server_mod.create_server()

    def _call(name, **kw):  # the MCP-facing function: statement, raw policy and size wrappers included
        out = server._tool_manager.get_tool(name).fn(**kw)
        return asyncio.run(out) if asyncio.iscoroutine(out) else out
    return _call


def _units_of(res) -> list:
    return sizing._units(sizing.law_units_holder(json.loads(res["raw_content"])))


def _serve(raw):
    StubClient.payload["law"] = StubClient.payload["eflaw"] = raw


@pytest.mark.parametrize("tool,extra", TOOLS)
def test_paged_24000_within_hard_limit_and_walk_complete(call, tool, extra):
    raw = meta_law()
    _serve(raw)
    response = {"status": "ok", "request_id": "r", "upstream_type": "JSON", "raw_content": raw}
    # on main the first page was over the limit: max_chars counts article text only
    assert text_len(sizing.page_law(response, 0, 24000)) > 45_000
    full = json.loads(raw)["법령"]["조문"]["조문단위"]
    pages, off = [], 0
    while off is not None:
        res = call(tool, mst="1", sections="full", offset=off, max_chars=24000, **extra)
        assert res["status"] == "ok"
        assert text_len(res) <= 45_000, (off, text_len(res))
        json.loads(res["raw_content"])               # still valid JSON text (LexAgent parses it)
        pages.append(res)
        off = res.get("next_offset")
        assert len(pages) < 100
    assert [u for p in pages for u in _units_of(p)] == full   # every unit once, in order
    assert list(pages[0])[:3] == ["statement", "size_note", "status"]


@pytest.mark.parametrize("tool,extra", TOOLS)
def test_full_over_budget_is_first_default_page(call, tool, extra):
    _serve(meta_law())
    out = call(tool, mst="1", sections="full", **extra)
    get_cache().invalidate()
    page = call(tool, mst="1", sections="full", offset=0, **extra)
    assert text_len(out) <= 45_000
    assert out["next_offset"] == page["next_offset"] and out["next_offset"] > 0
    assert list(out) == list(page)                   # same shape as the offset=0 call
    assert {k: v for k, v in out.items() if k != "size_note"} == {k: v for k, v in page.items() if k != "size_note"}
    note = out["size_note"]
    assert "45,000자" in note and f"offset={out['next_offset']}" in note and 'max_chars=0' in note
    assert "offset=0, max_chars=20000" in note
    # #155 annex hints kept on the capped first page
    assert out["dropped_annexes"][0] == {"annex_no": "1", "title": "합성 기준표1"}
    assert out["dropped_annexes_total"] == 12 and "annex_as_of(" in out["truncated_note"]
    assert 'max_chars=0' in out["truncated_note"]


@pytest.mark.parametrize("tool,extra", TOOLS)
def test_full_under_budget_unchanged(call, tool, extra):
    raw = small_law()
    _serve(raw)
    out = call(tool, mst="1", sections="full", **extra)
    upstream = {"status": "ok", "request_id": "r", "upstream_type": "JSON", "raw_content": raw}
    assert {k: v for k, v in out.items() if k != "statement"} == upstream
    assert list(out) == ["statement", *upstream]
    get_cache().invalidate()
    whole = call(tool, mst="1", sections="full", max_chars=0, **extra)
    assert json.dumps(whole, ensure_ascii=False) == json.dumps(out, ensure_ascii=False)


@pytest.mark.parametrize("tool,extra", TOOLS)
def test_max_chars_zero_gives_whole_law(call, tool, extra):
    raw = meta_law()
    _serve(raw)
    out = call(tool, mst="1", sections="full", max_chars=0, **extra)
    assert out["raw_content"] == raw and "next_offset" not in out and "truncated" not in out
    assert "본문 전체를 그대로 실음" in out["size_note"]       # the old whole-text note, as on main
    assert "전체" in out["statement"] and "쪽" not in out["statement"]
    get_cache().invalidate()
    # sections omitted + max_chars=0 is the whole law too (not the TOC)
    assert call(tool, mst="1", max_chars=0, **extra)["raw_content"] == raw


def test_hard_limit_off_keeps_full_whole(call, monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "off")
    assert search_hard_max_chars() is None
    raw = meta_law()
    _serve(raw)
    assert call("law_service", mst="1", sections="full")["raw_content"] == raw


def test_max_chars_zero_validation(call):
    _serve(meta_law())
    for kw in ({"offset": 0}, {"offset": 3}):
        res = call("law_service", mst="1", sections="full", max_chars=0, **kw)
        assert res["error_code"] == "VALIDATION_ERROR" and "max_chars=0" in json.dumps(res, ensure_ascii=False)
    assert call("law_service", mst="1", sections="brief", max_chars=0)["error_code"] == "VALIDATION_ERROR"
    assert call("law_service", mst="1", max_chars=500)["error_code"] == "VALIDATION_ERROR"
    # case law keeps 1000..24000 only
    assert call("prec_service", id="1", max_chars=0)["error_code"] == "VALIDATION_ERROR"


def test_xml_with_max_chars_zero_allowed(call):
    StubClient.payload["law"] = "<법령><기본정보/></법령>"
    out = call("law_service", mst="1", sections="full", max_chars=0, type="XML")
    assert out["status"] == "ok" and out["raw_content"] == "<법령><기본정보/></법령>"


def test_one_unit_over_budget_keeps_one_unit(call):
    """A single unit bigger than the budget is never split: the page holds it and moves on."""
    units = [{"조문번호": "1", "조문여부": "조문", "조문내용": "제1조 " + "가" * 60_000},
             {"조문번호": "2", "조문여부": "조문", "조문내용": "제2조 짧음"}]
    _serve(json.dumps({"법령": {"기본정보": {"법령명_한글": "합성대조법"}, "조문": {"조문단위": units}}}, ensure_ascii=False))
    out = call("law_service", mst="1", sections="full", offset=0, max_chars=24000)
    assert len(_units_of(out)) == 1 and out["next_offset"] == 1
