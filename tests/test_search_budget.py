"""Search response-size budget (#106): offline, fake upstream, no OC, no network.

Rows are SYNTHETIC (invented ids, case numbers and names; field layout of the live prec/law search
rows, checked 2026-12-15). The budget counts the text the MCP SDK sends (pretty JSON, indent=2),
so the end-to-end tests read ``server.call_tool(...)``'s text content.
"""
import asyncio
import json

import pytest

import lexlink.server as server_mod
from lexlink import search_budget as sb
from lexlink._helpers import ORDIN_ID_NOTE
from lexlink.cache import get_cache

pytestmark = pytest.mark.unit

FAKE_OC = "unit-test-oc"
LIMIT = sb.SEARCH_MAX_CHARS_DEFAULT


def prec_row(i):
    return {"id": str(i), "판례일련번호": str(900000 + i), "사건번호": f"2024다{1000 + i}", "선고일자": "2024.01.01",
            "법원명": "대법원", "사건종류명": "민사", "사건종류코드": "400101", "판결유형": "판결", "선고": "선고",
            "데이터출처명": "대법원", "사건명": f"합성 손해배상 사건 {i} " + "가" * 40,
            "판례상세링크": f"/DRF/lawService.do?target=prec&ID={900000 + i}&type=HTML&mobileYn="}


class Upstream:
    rows: list = []
    total: int = 0
    calls: list = []

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        Upstream.calls.append(dict(params))
        page = int(params.get("page", 1))
        disp = int(params.get("display", 20))
        rows = Upstream.rows[(page - 1) * disp: page * disp]
        raw = json.dumps({"PrecSearch": {"totalCnt": str(Upstream.total or len(Upstream.rows)), "page": str(page),
                                         "prec": rows}}, ensure_ascii=False)
        return {"status": "ok", "request_id": "fake", "upstream_type": response_type, "raw_content": raw}


@pytest.fixture
def server(monkeypatch):
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", Upstream)
    monkeypatch.setenv("OC", FAKE_OC)
    monkeypatch.delenv("LEXLINK_SEARCH_MAX_CHARS", raising=False)
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    Upstream.rows, Upstream.total, Upstream.calls = [prec_row(i) for i in range(1, 301)], 0, []
    yield server_mod.create_server()
    get_cache().invalidate()


def text(server, name, args) -> str:
    res = asyncio.run(server.call_tool(name, args))
    return res.content[0].text


# --- end to end: prec_search ----------------------------------------------------------------

def test_large_search_fits_the_budget_and_says_what_was_cut(server):
    t = text(server, "prec_search", {"query": "합성", "display": 100})
    assert len(t) <= LIMIT
    out = json.loads(t)
    rows = out["ranked_data"]["prec"]
    n = len(rows)
    assert 1 <= n < 100
    assert out["rows_returned"] == n and out["rows_omitted"] == 100 - n
    assert out["total_count"] == 300
    assert out["next"] == {"page": 2, "display": n}
    # first N rows, upstream order (full-text search keeps it)
    assert [r["판례일련번호"] for r in rows] == [str(900000 + i) for i in range(1, n + 1)]
    assert "raw_content" not in out and out["raw_content_omitted"] is True and "id_note" not in out
    keys = list(out)
    assert keys[:2] == ["statement", "size_note"]
    assert f"앞 {n}건만" in out["size_note"] and f"page=2, display={n}" in out["size_note"]
    assert f"총 300건 중 {n}건" in out["statement"] and "size_note" in out["statement"]
    # one upstream call, as before
    assert len(Upstream.calls) == 1


def test_next_hint_continues_without_gaps(server):
    first = json.loads(text(server, "prec_search", {"query": "합성", "display": 100}))
    nxt = first["next"]
    second = json.loads(text(server, "prec_search", {"query": "합성", **nxt}))
    got = [r["판례일련번호"] for r in first["ranked_data"]["prec"] + second["ranked_data"]["prec"]]
    assert got == [str(900000 + i) for i in range(1, len(got) + 1)]


def test_later_page_next_offset(server):
    out = json.loads(text(server, "prec_search", {"query": "합성", "display": 100, "page": 2}))
    n = out["rows_returned"]
    assert out["ranked_data"]["prec"][0]["판례일련번호"] == str(900101)
    nxt = out["next"]
    start = (nxt["page"] - 1) * nxt["display"] + nxt.get("overlap_rows", 0)
    assert start == 100 + n and (nxt["page"] - 1) * nxt["display"] <= 100 + n


def test_small_response_is_byte_identical(server, monkeypatch):
    on = text(server, "prec_search", {"query": "합성", "display": 5})
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    get_cache().invalidate()
    off = text(server, "prec_search", {"query": "합성", "display": 5})
    assert on == off
    assert len(on) <= LIMIT and "raw_content" in json.loads(on)


def test_dropping_raw_alone_keeps_every_row(server, monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    full = json.loads(text(server, "prec_search", {"query": "합성", "display": 40}))
    monkeypatch.delenv("LEXLINK_SEARCH_MAX_CHARS")
    get_cache().invalidate()
    t = text(server, "prec_search", {"query": "합성", "display": 40})
    out = json.loads(t)
    assert len(json.dumps(full, ensure_ascii=False, indent=2)) > LIMIT >= len(t)
    assert out["ranked_data"] == full["ranked_data"]
    assert out["raw_content_omitted"] is True and "raw_content" not in out
    assert not {"rows_returned", "rows_omitted", "next"} & set(out)
    assert out["statement"] == full["statement"]  # rows unchanged: same statement
    assert "raw_content" in out["size_note"] and "display를 줄여" in out["size_note"]


def test_budget_can_be_set_or_turned_off(server, monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "8000")
    t = text(server, "prec_search", {"query": "합성", "display": 100})
    assert len(t) <= 8000 and json.loads(t)["rows_omitted"] > 0
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    t = text(server, "prec_search", {"query": "합성", "display": 100})
    out = json.loads(t)
    assert len(t) > 50_000 and "raw_content" in out and "rows_omitted" not in out


def test_budget_env_parsing(monkeypatch):
    for v, want in (("", LIMIT), ("off", None), ("0", None), ("30000", 30000), ("30_000", 30000),
                    ("10", sb.SEARCH_MAX_CHARS_MIN), ("abc", LIMIT)):
        monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", v)
        assert sb.search_max_chars() == want, v


def test_error_responses_are_untouched(server):
    out = json.loads(text(server, "prec_search", {"query": "합성", "sort": "nope"}))
    assert out["status"] == "error" and "size_note" not in out


def test_budget_off_returns_the_same_object(monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    res = {"status": "ok", "raw_content": "x" * 30_000, "ranked_data": {"prec": [prec_row(i) for i in range(100)]}}
    assert sb.apply_search_budget("prec_search", res, {}, True) is res


# --- apply_search_budget on synthetic results -------------------------------------------------

def big(n=100, key="prec", container="ranked_data", raw=True, **extra):
    rows = [prec_row(i) for i in range(1, n + 1)]
    out = {"status": "ok", "request_id": "fake", "upstream_type": "JSON"}
    if raw:
        out["raw_content"] = json.dumps({"Root": {key: rows}}, ensure_ascii=False)
        out["id_note"] = "raw_content의 id는 행 번호입니다."
    out[container] = {"totalCnt": str(n * 3), key: rows}
    out.update(extra)
    return out


def test_ai_search_has_no_next_page():
    out = sb.apply_search_budget("aiSearch", big(), {"display": 100}, True, limit=LIMIT)
    assert sb.text_len(out) <= LIMIT and out["rows_omitted"] > 0
    assert out["next"] is None and "page를 지원하지 않아" in out["size_note"]


def test_case_type_filter_has_no_next_page():
    res = big(case_type_filter={"case_type": "민사", "rows_after_filter": 100})
    out = sb.apply_search_budget("prec_search", res, {"display": 100, "case_type": "민사"}, True, limit=LIMIT)
    assert out["next"] is None and "case_type" in out["size_note"]
    assert out["case_type_filter"] == res["case_type_filter"]


def test_duplicate_groups_follow_the_kept_rows():
    groups = [{"representative": "900001", "판례일련번호": ["900001", "800001"]},
              {"representative": "900099", "판례일련번호": ["900099", "800099"]}]
    res = big(duplicate_groups=groups, duplicate_groups_note="note")
    res["ranked_data"]["prec"][0]["date_warning"] = "w"
    res["ranked_data"]["prec"][98]["date_warning"] = "w"
    res["date_warning_rows"] = 2
    out = sb.apply_search_budget("prec_search", res, {"display": 100}, True, limit=LIMIT)
    assert out["rows_returned"] < 99
    assert [g["representative"] for g in out["duplicate_groups"]] == ["900001"]
    assert out["date_warning_rows"] == 1
    assert res["duplicate_groups"] == groups  # the input is not changed


def test_tool_without_display_drops_raw_only():
    res = big(container="parsed_data")
    out = sb.apply_search_budget("lstrm_rlt_jo_search", res, {}, False, limit=LIMIT)
    assert out["parsed_data"] == res["parsed_data"] and "raw_content" not in out
    assert out["raw_content_omitted"] is True and "rows_omitted" not in out
    assert "쪽 나누기가 없어" in out["size_note"]


def test_parsed_data_rows_are_paged():
    res = big(container="parsed_data", raw=False)
    out = sb.apply_search_budget("drlaw_search", res, {"display": 100, "page": 1}, True, limit=LIMIT)
    assert sb.text_len(out) <= LIMIT and out["rows_returned"] == len(out["parsed_data"]["prec"])
    assert out["total_count"] == 300 and "raw_content_omitted" not in out


def test_without_duplicate_or_rows_the_result_is_unchanged():
    res = {"status": "ok", "raw_content": "<html>" + "x" * 40_000 + "</html>", "upstream_type": "HTML"}
    assert sb.apply_search_budget("prec_search", res, {"display": 100}, True, limit=LIMIT) is res


def test_ordinance_id_hint_survives():
    res = big(key="law")
    res["id_note"] = "raw_content의 id는 행 번호입니다." + ORDIN_ID_NOTE
    out = sb.apply_search_budget("ordin_search", res, {"display": 100}, True, limit=LIMIT)
    assert out["id_note"] == ORDIN_ID_NOTE.strip()


def test_single_row_over_budget_keeps_that_row():
    res = big(n=3)
    for r in res["ranked_data"]["prec"]:
        r["사건명"] = "가" * 30_000
    out = sb.apply_search_budget("prec_search", res, {"display": 3}, True, limit=LIMIT)
    assert out["rows_returned"] == 1 and out["rows_omitted"] == 2


@pytest.mark.parametrize("offset,n,want", [
    (50, 50, {"page": 2, "display": 50}),
    (100, 49, {"page": 5, "display": 25}),          # exact boundary at a smaller page
    (145, 45, {"page": 6, "display": 29}),
    (101, 40, {"page": 3, "display": 40, "overlap_rows": 21}),  # 101 is prime: overlap, never a gap
    (7, 1, {"page": 8, "display": 1}),
])
def test_next_hint(offset, n, want):
    got = sb.next_hint(offset, n)
    assert got == want
    assert (got["page"] - 1) * got["display"] + got.get("overlap_rows", 0) == offset


# --- service tools: whole text over the budget gets a paging note --------------------------------

def _svc(res):
    def detc_service(id=None, sections=None, offset=None, max_chars=None):
        return res
    return sb.full_text_sized("detc_service", detc_service)


def test_full_text_keeps_everything_and_names_paging():
    res = {"statement": "헌법재판소 결정: 전문 전체.", "status": "ok", "raw_content": "가" * 60_000}
    out = _svc(res)(id="1", sections="full")
    assert out["raw_content"] == res["raw_content"]
    assert list(out)[:2] == ["statement", "size_note"] and "offset/max_chars" in out["size_note"]
    assert _svc(res)(id="1", sections="full", offset=0) is res
    assert _svc(res)(id="1", sections="summary") is res
    small = {"status": "ok", "raw_content": "가" * 100}
    assert _svc(small)(id="1", sections="full") is small


def test_law_article_and_toc_views_get_no_paging_note():
    big_res = {"status": "ok", "raw_content": "가" * 60_000}

    def law_service(id=None, jo=None, sections=None, offset=None, max_chars=None):
        return big_res
    fn = sb.full_text_sized("law_service", law_service)
    assert fn(id="1", jo="750") is big_res                       # one article: offset paging cannot split it
    assert "size_note" in fn(id="1", sections="full")            # whole law: page it
    toc = {**big_res, "lexlink_toc": []}

    def law_service_toc(id=None, jo=None, sections=None, offset=None, max_chars=None):
        return toc
    assert sb.full_text_sized("law_service", law_service_toc)(id="1") is toc


def test_every_search_tool_is_budgeted_and_paged_services_get_the_note(server):
    tools = {t.name: server._tool_manager.get_tool(t.name).fn for t in asyncio.run(server.list_tools())}
    search = [n for n in tools if n.endswith("_search") or n == "aiSearch"]
    assert len(search) >= 30
    assert [n for n in search if getattr(tools[n], "lexlink_size_guard", None) != "search"] == []
    full = sorted(n for n, f in tools.items() if getattr(f, "lexlink_size_guard", None) == "full_text")
    assert {"prec_service", "detc_service"} <= set(full)
    others = [n for n, f in tools.items() if n not in search and n not in full and hasattr(f, "lexlink_size_guard")]
    assert others == []
