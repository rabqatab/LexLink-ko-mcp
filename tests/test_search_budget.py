"""Search response-size limits (#106): offline, fake upstream, no OC, no network.

Rows are SYNTHETIC (invented ids, case numbers and names; field layout of the live prec/law search
rows, checked 2026-12-15). The limits count the text the MCP SDK sends (pretty JSON, indent=2),
so the end-to-end tests read ``server.call_tool(...)``'s text content.
Soft limit (LEXLINK_SEARCH_MAX_CHARS): raw_content is dropped. Hard limit
(LEXLINK_SEARCH_HARD_MAX_CHARS): rows are dropped, with warnings/next.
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
SOFT = sb.SEARCH_MAX_CHARS_DEFAULT
HARD = sb.SEARCH_HARD_MAX_CHARS_DEFAULT


def prec_row(i):
    return {"id": str(i), "판례일련번호": str(900000 + i), "사건번호": f"2024다{1000 + i}", "선고일자": "2024.01.01",
            "법원명": "대법원", "사건종류명": "민사", "사건종류코드": "400101", "판결유형": "판결", "선고": "선고",
            "데이터출처명": "대법원", "사건명": f"합성 손해배상 사건 {i} " + "가" * 40,
            "판례상세링크": f"/DRF/lawService.do?target=prec&ID={900000 + i}&type=HTML&mobileYn="}


def law_row(i):
    """Names whose relevance to "시행령" differs from upstream order, so ranking reorders them."""
    name = ("시행령" + "가" * (i % 7)) if i % 3 == 0 else ("나" * (1 + i % 5) + " 법 시행령" + "다" * (i % 4))
    return {"id": str(i), "법령일련번호": str(500000 + i), "법령명한글": name, "법령ID": f"{i:06d}",
            "법령구분명": "대통령령", "현행연혁코드": "현행", "시행일자": "20240101", "공포일자": "20240101",
            "소관부처명": "합성부", "법령상세링크": f"/DRF/lawService.do?target=law&MST={500000 + i}&type=HTML"}


class Upstream:
    rows: list = []
    calls: list = []
    cap: int = 0     # > 0: serve at most this many rows a page without saying so (cgm_expc-like)

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        Upstream.calls.append(dict(params))
        page = int(params.get("page", 1))
        disp = int(params.get("display") or params.get("numOfRows") or 20)
        if Upstream.cap:
            disp = min(disp, Upstream.cap)
        rows = Upstream.rows[(page - 1) * disp: page * disp]
        target = params.get("target")
        root, key = (("LawSearch", "law") if target in ("law", "lnkLs", "lsHstInf", "lsJoHstInf", "delHst", "lsAbrv")
                     else ("Search", target) if target in ("oldAndNew", "thdCmp", "lstrm", "licbyl")
                     else ("PrecSearch", "prec"))
        raw = json.dumps({root: {"totalCnt": str(len(Upstream.rows)), "page": str(page), key: rows}}, ensure_ascii=False)
        return {"status": "ok", "request_id": "fake", "upstream_type": response_type, "raw_content": raw}


@pytest.fixture
def server(monkeypatch):
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", Upstream)
    monkeypatch.setenv("OC", FAKE_OC)
    for k in ("LEXLINK_SEARCH_MAX_CHARS", "LEXLINK_SEARCH_HARD_MAX_CHARS", "SLIM_RESPONSE"):
        monkeypatch.delenv(k, raising=False)
    Upstream.rows, Upstream.calls, Upstream.cap = [prec_row(i) for i in range(1, 301)], [], 0
    yield server_mod.create_server()
    get_cache().invalidate()


def text(server, name, args) -> str:
    get_cache().invalidate()
    res = asyncio.run(server.call_tool(name, args))
    return res.content[0].text


def call(server, name, args) -> dict:
    return json.loads(text(server, name, args))


# --- soft limit: only raw_content goes -------------------------------------------------------------

def test_between_soft_and_hard_only_raw_goes_and_every_row_stays(server, monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "off")
    full = call(server, "prec_search", {"query": "합성", "display": 100})
    monkeypatch.delenv("LEXLINK_SEARCH_MAX_CHARS")
    monkeypatch.delenv("LEXLINK_SEARCH_HARD_MAX_CHARS")
    t = text(server, "prec_search", {"query": "합성", "display": 100})
    out = json.loads(t)
    assert SOFT < len(t) <= HARD
    assert out["ranked_data"] == full["ranked_data"] and len(out["ranked_data"]["prec"]) == 100
    assert out["raw_content_omitted"] is True and "raw_content" not in out and "id_note" not in out
    assert not {"rows_returned", "rows_omitted", "next"} & set(out)
    assert out.get("warnings") == full.get("warnings")    # nothing lost: no warning
    assert out["statement"] == full["statement"]
    assert list(out)[:2] == ["statement", "size_note"] and "raw_content" in out["size_note"]


def test_small_response_is_byte_identical(server, monkeypatch):
    on = text(server, "prec_search", {"query": "합성", "display": 5})
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "off")
    assert on == text(server, "prec_search", {"query": "합성", "display": 5})
    assert "raw_content" in json.loads(on)


# --- hard limit: rows go, in a forwarded channel ------------------------------------------------------

def test_over_hard_cuts_rows_with_warning_and_next(server, monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "30000")
    t = text(server, "prec_search", {"query": "합성", "display": 100})
    assert len(t) <= 30000
    out = json.loads(t)
    rows = out["ranked_data"]["prec"]
    n = len(rows)
    assert 1 <= n < 100 and out["rows_returned"] == n and out["rows_omitted"] == 100 - n
    assert out["total_count"] == 300 and out["next"] == {"page": 2, "display": n}
    assert [r["판례일련번호"] for r in rows] == [str(900000 + i) for i in range(1, n + 1)]
    warn = out["warnings"][-1]
    assert f"100건 중 앞 {n}건만" in warn and f"다음: page=2, display={n}" in warn
    assert warn in out["size_note"] and f"총 300건 중 {n}건" in out["statement"]
    assert len(Upstream.calls) == 1                       # no extra upstream call


def test_next_continues_without_gaps_on_upstream_order(server, monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "30000")
    got, args = [], {"query": "합성", "display": 100, "page": 2}
    out = call(server, "prec_search", args)
    got += [r["판례일련번호"] for r in out["ranked_data"]["prec"]]
    while out.get("next") and len(got) < 100:
        out = call(server, "prec_search", {"query": "합성", **out["next"]})
        got += [r["판례일련번호"] for r in out["ranked_data"]["prec"]]
    assert got[:100] == [str(900000 + i) for i in range(101, 201)]


def _law_full_page(server, monkeypatch, page):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "off")
    full = call(server, "law_search", {"query": "시행령", "display": 100, "page": page})
    monkeypatch.delenv("LEXLINK_SEARCH_MAX_CHARS")
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "12000")
    return [r["법령일련번호"] for r in full["ranked_data"]["law"]]


def test_reranked_page_two_never_points_next_past_rows(server, monkeypatch):
    """M1: display=100 on page 2 ranks within that upstream page; a smaller display pages in upstream
    order. A `next` from the cut would skip rows (the old code lost 17-18 of 100 live), so it is null and
    `refetch` re-reads the same 100 upstream rows."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    full = _law_full_page(server, monkeypatch, 2)
    assert full != sorted(full)                           # the fake really re-ranks
    out = call(server, "law_search", {"query": "시행령", "display": 100, "page": 2})
    assert out["rows_omitted"] > 0 and out["next"] is None
    assert "관련도" in out["warnings"][-1]
    rf = out["refetch"]
    got = [r["법령일련번호"] for r in out["ranked_data"]["law"]]
    for p in range(rf["page"], rf["page"] + rf["pages"]):
        page = call(server, "law_search", {"query": "시행령", "display": rf["display"], "page": p})
        got += [r["법령일련번호"] for r in page["ranked_data"]["law"]]
    assert set(got) == set(full)                          # every row of the page is reachable


def test_reranked_page_one_next_is_exact(server, monkeypatch):
    """Page 1: display=100 ranks upstream page 1, the same window smaller pages rank, so `next` is exact."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    full = _law_full_page(server, monkeypatch, 1)
    out = call(server, "law_search", {"query": "시행령", "display": 100})
    got = [r["법령일련번호"] for r in out["ranked_data"]["law"]]
    while out.get("next") and len(got) < 100:
        out = call(server, "law_search", {"query": "시행령", **out["next"]})
        got += [r["법령일련번호"] for r in out["ranked_data"]["law"]]
    assert got[:100] == full


def test_limits_env(monkeypatch):
    for v, want in (("", SOFT), ("off", None), ("0", None), ("30000", 30000), ("30_000", 30000),
                    ("10", sb.SEARCH_MAX_CHARS_MIN), ("abc", SOFT)):
        monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", v)
        assert sb.search_max_chars() == want, v
    monkeypatch.delenv("LEXLINK_SEARCH_HARD_MAX_CHARS", raising=False)
    assert sb.search_hard_max_chars() == HARD


def test_error_responses_are_untouched(server):
    out = call(server, "prec_search", {"query": "합성", "sort": "nope"})
    assert out["status"] == "error" and "size_note" not in out


def test_both_off_returns_the_same_object(monkeypatch):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "off")
    res = {"status": "ok", "raw_content": "x" * 60_000, "ranked_data": {"prec": [prec_row(i) for i in range(100)]}}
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


def budget(tool, res, args, has_display=True, soft=SOFT, hard=30_000):
    return sb.apply_search_budget(tool, res, args, has_display, soft=soft, hard=hard)


def test_ai_search_says_the_rest_is_unreachable():
    out = budget("aiSearch", big(), {"display": 100})
    assert sb.text_len(out) <= 30_000 and out["rows_omitted"] > 0 and out["next"] is None
    assert "받을 수 없습니다" in out["warnings"][-1]


def test_case_type_filter_counts_follow_the_cut():
    res = big(case_type_filter={"case_type": "민사", "rows_after_filter": 100})
    out = budget("prec_search", res, {"display": 100, "case_type": "민사"})
    assert out["next"] is None and "case_type" in out["warnings"][-1]
    assert out["case_type_filter"]["rows_after_filter"] == out["rows_returned"]
    assert out["case_type_filter"]["rows_after_filter_before_size_cut"] == 100


def test_duplicate_groups_and_counts_follow_the_kept_rows():
    groups = [{"representative": "900001", "판례일련번호": ["900001", "800001"]},
              {"representative": "900099", "판례일련번호": ["900099", "800099"]}]
    res = big(duplicate_groups=groups, duplicate_groups_note="note", rows_before_grouping=102)
    res["ranked_data"]["prec"][0]["same_case_ids"] = ["800001"]
    res["ranked_data"]["prec"][98]["same_case_ids"] = ["800099"]
    res["ranked_data"]["prec"][0]["date_warning"] = "w"
    res["ranked_data"]["prec"][98]["date_warning"] = "w"
    res["date_warning_rows"] = 2
    out = budget("prec_search", res, {"display": 100})
    n = out["rows_returned"]
    assert n < 99
    assert [g["representative"] for g in out["duplicate_groups"]] == ["900001"]
    assert out["date_warning_rows"] == 1 and out["rows_before_grouping"] == n + 1
    assert "same_case_ids" in out["size_note"]             # grouped-away rows lost their raw fields
    assert res["duplicate_groups"] == groups              # the input is not changed


def test_tool_without_display_drops_raw_only():
    res = big(container="parsed_data")
    out = budget("lstrm_rlt_jo_search", res, {}, has_display=False)
    assert out["parsed_data"] == res["parsed_data"] and "raw_content" not in out
    assert out["raw_content_omitted"] is True and "rows_omitted" not in out
    assert "쪽 나누기가 없어" in out["size_note"]


def test_parsed_data_rows_are_paged():
    out = budget("drlaw_search", big(container="parsed_data", raw=False), {"display": 100, "page": 1})
    assert sb.text_len(out) <= 30_000 and out["rows_returned"] == len(out["parsed_data"]["prec"])
    assert out["total_count"] == 300 and "raw_content_omitted" not in out


def test_raw_only_rows_are_cut_inside_raw_content():
    """S1: elaw_search without ranking has no ranked_data; the rows are cut inside the JSON string."""
    rows = [prec_row(i) for i in range(1, 101)]
    res = {"status": "ok", "upstream_type": "JSON",
           "raw_content": json.dumps({"ElawSearch": {"totalCnt": "500", "law": rows}}, ensure_ascii=False)}
    out = budget("elaw_search", res, {"display": 100, "page": 1})
    assert sb.text_len(out) <= 30_000
    inner = json.loads(out["raw_content"])["ElawSearch"]
    n = out["rows_returned"]
    assert inner["law"] == rows[:n] and out["raw_content_partial"] is True
    assert out["total_count"] == 500 and out["next"] == sb.next_hint(n, n)


def test_html_is_unchanged():
    res = {"status": "ok", "raw_content": "<html>" + "x" * 60_000 + "</html>", "upstream_type": "HTML"}
    assert budget("prec_search", res, {"display": 100}) is res


def test_ordinance_id_hint_survives():
    res = big(key="law")
    res["id_note"] = "raw_content의 id는 행 번호입니다." + ORDIN_ID_NOTE
    out = budget("ordin_search", res, {"display": 100})
    assert out["id_note"] == ORDIN_ID_NOTE.strip()


def test_single_row_over_limit_keeps_that_row():
    res = big(n=3)
    for r in res["ranked_data"]["prec"]:
        r["사건명"] = "가" * 30_000
    out = budget("prec_search", res, {"display": 3})
    assert out["rows_returned"] == 1 and out["rows_omitted"] == 2


@pytest.mark.parametrize("offset,n,want", [
    (50, 50, {"page": 2, "display": 50}),
    (100, 49, {"page": 5, "display": 25}),
    (145, 45, {"page": 6, "display": 29}),
    (101, 40, {"page": 3, "display": 40, "overlap_rows": 21}),
    (7, 1, {"page": 8, "display": 1}),
])
def test_next_hint(offset, n, want):
    got = sb.next_hint(offset, n)
    assert got == want
    assert (got["page"] - 1) * got["display"] + got.get("overlap_rows", 0) == offset


@pytest.mark.parametrize("page,display,n,want", [
    (2, 100, 47, {"page": 5, "display": 25, "pages": 4, "rows_from": 101, "rows_to": 200}),
    (1, 20, 13, {"page": 1, "display": 10, "pages": 2, "rows_from": 1, "rows_to": 20}),
    (3, 100, 100, {"page": 3, "display": 100, "pages": 1, "rows_from": 201, "rows_to": 300}),
    (2, 97, 50, {"page": 2, "display": 50, "pages": 3, "rows_from": 98, "rows_to": 194}),     # prime display
    (2, 101, 60, {"page": 3, "display": 50, "pages": 3, "rows_from": 102, "rows_to": 202}),
    (2, 150, 13, {"page": 16, "display": 10, "pages": 15, "rows_from": 151, "rows_to": 300}),
])
def test_refetch_hint_covers_the_same_block(page, display, n, want):
    got = sb.refetch_hint(page, display, n)
    assert got == want
    first = (got["page"] - 1) * got["display"]
    assert first <= (page - 1) * display and first + got["pages"] * got["display"] >= page * display


# --- service tools: whole text over the soft limit gets a paging note -------------------------------

def _svc(res):
    def detc_service(id=None, sections=None, offset=None, max_chars=None):
        return res
    return sb.full_text_sized("detc_service", detc_service)


def test_full_text_keeps_everything_and_names_paging():
    body = "가" * 60_000
    res = {"statement": "헌법재판소 결정: 전문 전체.", "status": "ok", "upstream_type": "JSON",
           "raw_content": json.dumps({"DetcService": {"사건명": "합성", "전문": body}}, ensure_ascii=False)}
    out = _svc(res)(id="1", sections="full")
    assert out["raw_content"] == res["raw_content"]
    assert list(out)[:2] == ["statement", "size_note"]
    assert f"{sb.text_len(out):,}자" in out["size_note"]   # the size named is the final size
    rec = int(out["size_note"].split("max_chars=")[1].split("로")[0])
    assert 1000 <= rec <= SOFT - 3000
    assert _svc(res)(id="1", sections="full", offset=0) is res
    assert _svc(res)(id="1", sections="summary") is res
    small = {"status": "ok", "raw_content": "가" * 100}
    assert _svc(small)(id="1", sections="full") is small


def test_law_article_and_toc_views_get_no_paging_note():
    big_res = {"status": "ok", "raw_content": "가" * 60_000}

    def law_service(id=None, jo=None, sections=None, offset=None, max_chars=None):
        return big_res
    fn = sb.full_text_sized("law_service", law_service)
    one = fn(id="1", jo="750")   # #127: one article over the limit is sent whole with a size note, no paging advice
    assert {k: v for k, v in one.items() if k != "size_note"} == big_res and "offset=" not in one["size_note"]
    assert "size_note" in fn(id="1", sections="full")
    toc = {**big_res, "lexlink_toc": []}

    def law_service_toc(id=None, jo=None, sections=None, offset=None, max_chars=None):
        return toc
    assert sb.full_text_sized("law_service", law_service_toc)(id="1") is toc


def test_every_search_tool_is_wrapped_and_paged_services_get_the_note(server):
    tools = {t.name: server._tool_manager.get_tool(t.name).fn for t in asyncio.run(server.list_tools())}
    search = [n for n in tools if n.endswith("_search") or n == "aiSearch"]
    assert len(search) >= 30
    assert [n for n in search if getattr(tools[n], "lexlink_size_guard", None) != "search"] == []
    full = sorted(n for n, f in tools.items() if getattr(f, "lexlink_size_guard", None) == "full_text")
    assert {"prec_service", "detc_service"} <= set(full)
    others = [n for n, f in tools.items() if n not in search and n not in full and hasattr(f, "lexlink_size_guard")]
    assert others == []


# --- re-review (#106): served display > 100, 51-99 on page 2+, lnkLs, raw before rows, notes -----

def _ids(out, key="law", idf="법령일련번호"):
    return [r[idf] for r in out["ranked_data"][key]]


def _limits(monkeypatch, soft="4000", hard="20000"):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", soft)
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", hard)


def _unlimited(server, monkeypatch, name, args, key="law", idf="법령일련번호"):
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    monkeypatch.setenv("LEXLINK_SEARCH_HARD_MAX_CHARS", "off")
    return _ids(call(server, name, args), key, idf)


def _follow(server, name, args, out, key="law", idf="법령일련번호", limit=100):
    got = _ids(out, key, idf)
    if out.get("refetch"):
        rf = out["refetch"]
        assert rf["pages"] <= 20
        for p in range(rf["page"], rf["page"] + rf["pages"]):
            got += _ids(call(server, name, {**args, "page": p, "display": rf["display"]}), key, idf)
        return got
    nxt = out.get("next")
    while nxt and len(got) < limit:
        out = call(server, name, {**args, "page": nxt["page"], "display": nxt["display"]})
        got += _ids(out, key, idf)[nxt.get("overlap_rows", 0):]
        # an uncut page continues with the following page of the same display
        nxt = out.get("next") if "rows_omitted" in out else {"page": nxt["page"] + 1, "display": nxt["display"]}
    return got


@pytest.mark.parametrize("page", [1, 2])
def test_display_150_reranked_refetch_covers_the_served_block(server, monkeypatch, page):
    """MF1: law_search serves display=150; hints must use 150, not the 100 cap (97 rows were lost)."""
    Upstream.rows = [law_row(i) for i in range(1, 451)]
    args = {"query": "시행령", "display": 150, "page": page}
    full = _unlimited(server, monkeypatch, "law_search", args)
    assert len(full) == 150
    _limits(monkeypatch)
    out = call(server, "law_search", args)
    assert out["rows_omitted"] > 0 and out["next"] is None
    assert set(full) <= set(_follow(server, "law_search", args, out))
    rf = out["refetch"]
    assert f"업스트림 {rf['rows_from']}~{rf['rows_to']}번째" in out["warnings"][-1]


def test_display_150_upstream_order_next_starts_after_the_served_rows(server, monkeypatch):
    args = {"query": "*", "display": 150, "page": 2}
    Upstream.rows = [law_row(i) for i in range(1, 451)]
    full = _unlimited(server, monkeypatch, "law_search", args)
    _limits(monkeypatch)
    out = call(server, "law_search", args)
    n = out["rows_returned"]
    nxt = out["next"]
    assert (nxt["page"] - 1) * nxt["display"] + nxt.get("overlap_rows", 0) == 150 + n
    assert _follow(server, "law_search", {"query": "*"}, out, limit=150)[:150] == full


def test_display_60_page_2_reranked_next_is_exact(server, monkeypatch):
    """51-99 on page 2 straddles the ranked window; smaller pages use the same global order."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    args = {"query": "시행령", "display": 60, "page": 2}
    full = _unlimited(server, monkeypatch, "law_search", args)
    _limits(monkeypatch, hard="12000")
    out = call(server, "law_search", args)
    assert out["rows_omitted"] > 0 and out["next"] is not None
    assert _follow(server, "law_search", {"query": "시행령"}, out, limit=60)[:60] == full


def test_lnkls_ranks_without_window_so_refetch_not_next(server, monkeypatch):
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    args = {"query": "시행령", "display": 100, "page": 1}
    full = _unlimited(server, monkeypatch, "lnkLs_search", args)
    assert full != sorted(full)
    _limits(monkeypatch)
    out = call(server, "lnkLs_search", args)
    assert out["next"] is None and out["rows_omitted"] > 0
    assert set(full) <= set(_follow(server, "lnkLs_search", args, out))
    w = out["warnings"][-1]
    assert "sort" not in w and "업스트림 순서" not in w       # SF1/N2: lnkLs sort keeps re-ranking


def test_prime_display_gets_a_short_exact_plan(server, monkeypatch):
    """N1/SF1: display=97 (prime) used to mean 97 calls of display 1; pages of 50/25/... covering the
    stated range read the same rows as a set."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    args = {"query": "시행령", "display": 97, "page": 2}
    full = _unlimited(server, monkeypatch, "lnkLs_search", args)
    _limits(monkeypatch)
    out = call(server, "lnkLs_search", args)
    rf = out["refetch"]
    assert out["next"] is None and rf["pages"] <= 5 and "98~194번째" in out["warnings"][-1]
    assert set(full) <= set(_follow(server, "lnkLs_search", args, out))


@pytest.mark.parametrize("query", ["*", "시행령"])
def test_silent_upstream_cap_uses_the_rows_served(server, monkeypatch, query):
    """MF-A: an upstream that serves 100 rows for display=150 without saying so (cgm_expc did; 12 rows
    were lost live). Page 2 then holds upstream rows 101-200, and the hints must follow that."""
    Upstream.rows, Upstream.cap = [law_row(i) for i in range(1, 451)], 100
    args = {"query": query, "display": 150, "page": 2}
    full = _unlimited(server, monkeypatch, "law_search", args)
    assert len(full) == 100
    _limits(monkeypatch)
    out = call(server, "law_search", args)
    assert out["rows_omitted"] > 0
    if query == "*":
        nxt = out["next"]
        assert (nxt["page"] - 1) * nxt["display"] + nxt.get("overlap_rows", 0) == 100 + out["rows_returned"]
        assert _follow(server, "law_search", {"query": query}, out, limit=100)[:100] == full
    else:
        assert out["next"] is None and out["refetch"]["rows_from"] == 101
        assert set(full) <= set(_follow(server, "law_search", {"query": query}, out))


def test_last_short_page_is_not_mistaken_for_a_cap():
    rows = [prec_row(i) for i in range(1, 41)]
    res = {"status": "ok", "ranked_data": {"totalCnt": "190", "prec": rows}}
    assert sb.served_display(res, {"display": 150, "page": 2}, 40, 190) == 150
    assert sb.served_display(res, {"display": 150, "page": 2}, 40, 1000) == 40


def test_cgm_expc_caps_display_like_the_other_case_tools(server):
    call(server, "cgm_expc_search", {"ministry": "고용노동부", "query": "합성", "display": 150})
    assert str(Upstream.calls[-1]["display"]) == "100"


def _xml_rows(rows):
    from xml.sax.saxutils import escape
    out = []
    for r in rows:
        inner = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in r.items() if k != "id")
        out.append(f'<law id="{r["id"]}">{inner}</law>')
    return "".join(out)


@pytest.mark.parametrize("display,page", [(33, 1), (33, 2), (50, 3), (60, 3), (10, 11), (97, 3), (7, 40), (99, 2)])
def test_xml_window_pages_match_json(display, page):
    """#111: run_ranked_paging asked the upstream for display=100 only for JSON; an XML window page kept the
    caller's display and was sliced as if it held 100 rows (display=33 page 2 came back empty). The upstream
    sizes pages by display (numOfRows is ignored), as this fake does."""
    from lexlink._helpers import run_ranked_paging
    from lexlink.ranking import rank_search_results
    rows = [law_row(i) for i in range(1, 451)]

    def run(rtype):
        def fetch(q):
            size = int(q.get("display") or 20)
            up = int(q.get("page") or 1)
            return {"status": "ok", "rows": rows[(up - 1) * size: up * size]}
        _, _, got, _ = run_ranked_paging(
            fetch=fetch, upstream_params={"display": str(display), "page": str(page)}, page=page, display=display,
            over_fetch_key="numOfRows", response_type=rtype, load=lambda r: ({}, list(r["rows"])),
            rank=lambda items: rank_search_results(items, "시행령", "법령명한글"))
        return [r["법령일련번호"] for r in got or []]
    assert run("XML") == run("JSON")
    assert len(run("XML")) == min(display, max(0, 450 - (page - 1) * display))


def test_xml_follows_next_without_losing_rows(server, monkeypatch):
    """#111 end to end: law_search type=XML display=60 page 2, cut by the hard limit; following `next` in XML
    returns the same rows, in order, as the uncut page."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    orig = Upstream.get

    def get(self, endpoint, params, response_type="JSON"):
        out = orig(self, endpoint, params, response_type)
        if response_type == "XML":
            data = json.loads(out["raw_content"])["LawSearch"]
            out = {**out, "raw_content": f"<LawSearch><totalCnt>{data['totalCnt']}</totalCnt><page>{data['page']}</page>"
                                         f"{_xml_rows(data['law'])}</LawSearch>"}
        return out
    monkeypatch.setattr(Upstream, "get", get)
    args = {"query": "시행령", "type": "XML", "display": 60, "page": 2}
    full = _unlimited(server, monkeypatch, "law_search", args)
    assert full == _unlimited(server, monkeypatch, "law_search", {**args, "type": "JSON"})
    _limits(monkeypatch, hard="12000")
    out = call(server, "law_search", args)
    assert out["rows_omitted"] > 0 and out["next"] is not None and "json_plan" not in out
    assert _follow(server, "law_search", {"query": "시행령", "type": "XML"}, out, limit=60)[:60] == full


LIST_TOOLS = [("oldAndNew_search", {"query": "법"}), ("thdCmp_search", {"query": "법"}), ("lstrm_search", {"query": "계약"}),
              ("licbyl_search", {"query": "신청서"}), ("lsHstInf_search", {"reg_dt": "20241231"}),
              ("delHst_search", {}), ("lsJoHstInf_search", {"from_reg_dt": "20240101", "to_reg_dt": "20241231"}),
              ("lsAbrv_search", {})]


@pytest.mark.parametrize("tool,args", LIST_TOOLS)
def test_list_tools_cap_display_and_say_so(server, tool, args):
    """Third review: these tools always served 100 rows for display > 100 without saying so, and the
    page-count inference fails near the last page (84 rows lost on lsJoHstInf page 30). They now
    report display_capped, so the hints use 100 on every page."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    out = call(server, tool, {**args, "display": 150})
    assert out["status"] == "ok", out
    assert any(str(w).startswith("display_capped") for w in out.get("warnings") or [])
    if tool != "lsAbrv_search":              # lsAbrv pages its one cached list locally
        assert str(Upstream.calls[-1]["display"]) == "100"


@pytest.mark.parametrize("page,rows_on_page", [(29, 100), (30, 50)])
def test_capped_hints_hold_near_the_last_page(page, rows_on_page):
    """display=150 served as 100, total 2,950: page 29 is full, page 30 the genuine short last page.
    The totalCnt inference alone gets these wrong ((page-1)*150 is past the total)."""
    rows = [prec_row(i) for i in range(1, rows_on_page + 1)]
    res = {"status": "ok", "warnings": ["display_capped: 업스트림 최대값(100)을 넘는 display=150는 100으로 제한했습니다."],
           "ranked_data": {"totalCnt": "2950", "prec": rows}}
    assert sb.served_display(res, {"display": 150, "page": page}, rows_on_page, 2950) == 100
    out = budget("lstrm_search", res, {"display": 150, "page": page}, hard=8_000, soft=4_000)
    n = out["rows_returned"]
    nxt = out["next"]
    assert (nxt["page"] - 1) * nxt["display"] + nxt.get("overlap_rows", 0) == (page - 1) * 100 + n


def test_summary_fallback_full_text_gets_the_note():
    """prec_service sections="summary" with empty 판시사항·판결요지 returns the whole text (summary_fallback)."""
    res = {"status": "ok", "sections": "summary_fallback", "upstream_type": "JSON",
           "raw_content": json.dumps({"PrecService": {"판시사항": "", "판례내용": "가" * 60_000}}, ensure_ascii=False)}

    def prec_service(id=None, sections=None, offset=None, max_chars=None):
        return res
    out = sb.full_text_sized("prec_service", prec_service)(id="1", sections="summary")
    assert out["raw_content"] == res["raw_content"]
    assert "summary_fallback" in out["size_note"] and 'sections="full", offset=0' in out["size_note"]
    plain = {**res, "sections": None}
    assert sb.full_text_sized("prec_service", lambda id=None, sections=None, offset=None, max_chars=None: plain)(
        id="1", sections="summary") is plain


def test_sort_advice_only_where_sort_stops_ranking():
    rows = [prec_row(i) for i in range(1, 101)]
    for i, r in enumerate(rows):
        r["rank"] = str(100 - i)
    for tool, want in (("prec_search", True), ("trty_search", False)):
        res = {"status": "ok", "ranked_data": {"prec": [dict(r) for r in rows]}}
        out = budget(tool, res, {"display": 100, "page": 2})
        assert out["next"] is None and ("sort" in out["warnings"][-1]) is want


def test_hard_only_still_drops_raw_before_rows(server, monkeypatch):
    """SF2: soft off, hard on: raw goes before any row (it used to leave 1 row next to the whole raw)."""
    _limits(monkeypatch, soft="off", hard="30000")
    out = call(server, "prec_search", {"query": "합성", "display": 100})
    assert "raw_content" not in out and out["raw_content_omitted"] is True
    assert out["rows_returned"] > 40


def test_requested_display_fields_stay(server, monkeypatch):
    """N4: ranked_data keeps the requested display/numOfRows; rows_returned says what is on the page."""
    Upstream.rows = [law_row(i) for i in range(1, 301)]
    _limits(monkeypatch)
    out = call(server, "law_search", {"query": "시행령", "display": 100})
    assert out["ranked_data"]["numOfRows"] == "100" and out["rows_returned"] < 100


def test_no_display_tool_note_does_not_suggest_display():
    out = budget("lstrm_rlt_jo_search", big(container="parsed_data"), {}, has_display=False)
    assert "display" not in out["size_note"]


def test_law_full_body_recommendation_uses_the_paged_field():
    """N3: the paged body of a law is 조문단위 (many strings), not its longest string."""
    units = [{"조문번호": str(i), "조문내용": "가" * 800} for i in range(1, 120)]
    res = {"status": "ok", "upstream_type": "JSON",
           "raw_content": json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법"}, "조문": {"조문단위": units}}},
                                     ensure_ascii=False)}

    def law_service(id=None, jo=None, sections=None, offset=None, max_chars=None):
        return res
    out = sb.full_text_sized("law_service", law_service)(id="1", sections="full")
    rec = int(out["size_note"].split("max_chars=")[1].split("로")[0])
    assert rec >= 12_000 and "jo" in out["size_note"]
