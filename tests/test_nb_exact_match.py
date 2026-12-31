"""#153: the upstream case-number search (nb) is a prefix match.

Measured live 2026-12-29: nb=83누38 lists 8 rows with 83누38 8th; nb=85누5 lists 62 rows with 85누5 last
(62nd) in the default order and 1st with sort=dasc. prec_status read only the first 20 rows, so it answered
case_not_found for 85누5; prec_search returned the rows in upstream order without saying which one is exact.
Offline: the fake upstream below pages, sorts by 선고일자 for sort=dasc and numbers rows like the upstream
(``id`` = absolute position).
"""

import json

import pytest

import lexlink.server as server_mod
from lexlink import guards, prec_extras
from lexlink import precedent_status as ps
from lexlink.cache import get_cache
from lexlink.search_budget import text_len

pytestmark = pytest.mark.unit


def row(no, date, pid, kind="판결", court="대법원", name="사건"):
    return {"사건번호": no, "선고일자": date, "판례일련번호": pid, "판결유형": kind, "법원명": court, "사건명": name,
            "데이터출처명": "대법원"}


def prefix_rows(prefix: str, n: int, start_pid: int = 1000, first_year: int = 1986) -> list:
    """``n`` rows whose 사건번호 starts with ``prefix`` (prefix+"0".., never ``prefix`` itself), newest first."""
    out = []
    for i in range(n):
        no = f"{prefix}{i % 10}{i // 10 if i >= 10 else ''}"
        out.append(row(no, f"{first_year + (n - i) // 40}.{(n - i) % 12 + 1:02d}.15", str(start_pid + i)))
    return out


class PagingClient:
    """nb lists (default order newest first) with display/page/sort, citing lists, bodies."""
    calls: list = []
    nb_lists: dict = {}
    query_lists: dict = {}
    detc_body: dict = {}

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        PagingClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do" and params.get("target") == "detc":
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                    "raw_content": json.dumps(PagingClient.detc_body, ensure_ascii=False)}
        if endpoint == "/DRF/lawSearch.do":
            if params.get("nb"):
                rows = list(PagingClient.nb_lists.get(params["nb"], []))
                if params.get("sort") == "dasc":
                    rows.sort(key=lambda r: r["선고일자"])
            else:
                rows = list(PagingClient.query_lists.get((params.get("query") or "").strip('"'), []))
            d, p = int(params.get("display") or 20), int(params.get("page") or 1)
            page_rows = [{"id": str((p - 1) * d + i + 1), **r} for i, r in enumerate(rows[(p - 1) * d:p * d])]
            body = {"PrecSearch": {"totalCnt": str(len(rows)), "page": str(p), "prec": page_rows}}
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                    "raw_content": json.dumps(body, ensure_ascii=False)}
        return {"status": "error", "error_code": "NOT_FOUND", "message": "일치하는 판례가 없습니다", "request_id": "fake"}


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", PagingClient)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    PagingClient.calls = []
    PagingClient.nb_lists = {}
    PagingClient.query_lists = {}
    get_cache().invalidate()
    server = server_mod.create_server()
    yield lambda name, **kw: server._tool_manager.get_tool(name).fn(**kw)
    get_cache().invalidate()


def nb_calls():
    return [c[1] for c in PagingClient.calls if c[1].get("nb")]


R_8538 = row("83누38", "1983.06.14", "38")
LIST_8338 = [row(f"83누38{d}", f"1984.0{d % 9 + 1}.10", f"38{d}") for d in (7, 6, 0, 1, 3, 4, 9)] + [R_8538]
R_855 = row("85누5", "1985.03.12", "5")
LIST_855 = prefix_rows("85누5", 61) + [R_855]       # 62 rows, the exact row last and oldest


# ---- prec_status: target lookup -------------------------------------------------------------------

def test_exact_on_first_page_is_unchanged(tool):
    """83누38 is 8th of 8: one nb call (display 20, no sort) as before, no target_lookup key."""
    PagingClient.nb_lists = {"83누38": LIST_8338}
    out = tool("prec_status", case_number="83누38")
    assert out["target"]["found_in_index"] is True and out["target"]["id"] == "38"
    assert [(c["nb"], c["display"], c.get("sort"), c.get("page")) for c in nb_calls()] == [("83누38", 20, None, None)]
    assert "target_lookup" not in out["searched_scope"]
    assert out["upstream_calls"] == 2            # nb + citing list (no candidates)
    assert out["overruling_status"] == ps.NONE_FOUND


def test_exact_past_the_first_page_is_found_on_a_wider_page(tool):
    PagingClient.nb_lists = {"85누5": LIST_855}
    out = tool("prec_status", case_number="85누5")
    assert out["overruling_status"] != ps.CASE_NOT_FOUND
    assert out["target"]["found_in_index"] is True and out["target"]["id"] == "5"
    assert out["target"]["decision_date"] == "19850312"
    assert [(c["nb"], c["display"], c.get("sort"), c.get("page")) for c in nb_calls()] == [
        ("85누5", 20, None, None), ("85누5", 100, "dasc", 1)]
    lk = out["searched_scope"]["target_lookup"]
    assert lk["widened"] is True and lk["calls"] == 2 and lk["complete"] is True
    assert lk["found_with"] == {"nb": "85누5", "display": 100, "page": 1, "sort": "dasc"}
    assert out["upstream_calls"] == 3            # nb 20 + nb 100 + citing list


def test_main_misses_what_the_branch_finds():
    """The pre-#153 rule (one page of 20) misses 85누5; resolve_target finds it."""
    rows20 = LIST_855[:20]
    assert not [r for r in rows20 if (1985, "누", 5) in ps.parse_case_numbers(r["사건번호"])]


def test_exact_on_the_second_wide_page(tool):
    # 250 prefix rows dated before the exact row: dasc puts it 251st (page 3 of 100) -> not found;
    # 150 such rows: page 2
    early = [row(f"85누5{i:03d}", f"1985.01.{i % 28 + 1:02d}", str(3000 + i)) for i in range(150)]
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 60) + [R_855] + early}
    out = tool("prec_status", case_number="85누5")
    assert out["target"]["found_in_index"] is True
    assert [(c["display"], c.get("page")) for c in nb_calls()] == [(20, None), (100, 1), (100, 2)]
    assert out["searched_scope"]["target_lookup"]["found_with"]["page"] == 2


def test_budget_exhausted_states_the_scope_and_keeps_case_not_found(tool):
    """350 prefix rows, no exact one: 1 + 2 wide calls for 85누5, then the 4-digit form once (0 rows)."""
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 350)}
    out = tool("prec_status", case_number="85누5")
    assert out["overruling_status"] == ps.CASE_NOT_FOUND          # status values unchanged
    assert [(c["nb"], c["display"], c.get("page")) for c in nb_calls()] == [
        ("85누5", 20, None), ("85누5", 100, 1), ("85누5", 100, 2), ("1985누5", 20, None)]
    lk = out["searched_scope"]["target_lookup"]
    assert lk["calls"] == 4 and lk["complete"] is False
    f = lk["forms"][0]
    assert f["rows_total"] == 350 and f["rows_checked"] == 220 and f["complete"] is False
    st = out["statement"]
    assert "목록 350건 중 220건을 확인했지만 정확히 일치하는 사건번호가 없습니다(일부만 확인)" in st
    assert "찾지 못했습니다(색인에 없는 판결" not in st          # no claim that the case does not exist
    assert "확인 필요" in st and 'prec_search(nb="85누5", display=100, sort="dasc", page=3)' in st
    assert "결합사건의 뒤 번호이면 첫 번호로 다시 조회" in st
    assert "일부만 확인" in out["caveats"][0]
    assert out["target"]["lookup_complete"] is False
    assert out["next_step"] == [{"tool": "prec_search", "args": {"nb": "85누5", "display": 100, "sort": "dasc", "page": 3},
                                 "case_number": "85누5",
                                 "then": {"tool": "prec_status", "args": {"id": "<판례일련번호>"}}}]
    assert out["upstream_calls"] == 6          # 4 lookup + citing list for both year forms (0 rows each)


def test_found_or_complete_lookups_have_no_lookup_complete_flag(tool):
    PagingClient.nb_lists = {"85누5": LIST_855}
    out = tool("prec_status", case_number="85누5")
    assert "lookup_complete" not in out["target"] and "next_step" not in out


class ShortPages(PagingClient):
    """totalCnt says 350, but the wide pages come back short (30 rows) or empty."""
    wide_rows = 30

    def get(self, endpoint, params, response_type="JSON"):
        out = super().get(endpoint, params, response_type)
        if params.get("nb") and params.get("sort") == "dasc":
            body = json.loads(out["raw_content"])
            body["PrecSearch"]["prec"] = body["PrecSearch"]["prec"][:ShortPages.wide_rows]
            out = {**out, "raw_content": json.dumps(body, ensure_ascii=False)}
        return out


@pytest.mark.parametrize("wide_rows,checked,empty", [(30, 80, None), (0, 20, 1)])
def test_short_or_empty_wide_page_is_not_a_complete_list(tool, monkeypatch, wide_rows, checked, empty):
    """A short page (30 of 100) or an empty page while totalCnt says 350 is not the end of the list: the statement
    keeps the partial wording and rows_checked counts the distinct rows actually read."""
    monkeypatch.setattr(server_mod, "LawAPIClient", ShortPages)
    monkeypatch.setattr(ShortPages, "wide_rows", wide_rows)
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 350)}
    out = tool("prec_status", case_number="85누5")
    f = out["searched_scope"]["target_lookup"]["forms"][0]
    assert f["complete"] is False and f["rows_checked"] == checked and f.get("empty_page") == empty
    assert "찾지 못했습니다(색인에 없는 판결" not in out["statement"]
    assert f"목록 350건 중 {checked}건을 확인했지만" in out["statement"]
    if empty:
        assert "비어 돌아왔습니다" in out["statement"]
        assert len(nb_calls()) == 3          # the empty page ends this form's paging; the 4-digit form still runs
        # the next step re-reads the empty page (a later call may serve it) instead of skipping it
        assert out["next_step"][0]["args"]["page"] == 1 and f["next_page"] == 1
    else:
        assert out["next_step"][0]["args"]["page"] == 3


def test_no_continuation_past_the_end_of_the_list():
    lookup = {"complete": False, "forms": [{"nb": "85누5", "rows_total": 150, "rows_checked": 140, "complete": False,
                                             "next_page": 3}]}
    assert ps.lookup_continue_args(lookup) is None and ps.lookup_next_steps(lookup, "85누5") == []
    lookup["forms"][0]["next_page"] = 2
    assert ps.lookup_continue_args(lookup)["page"] == 2


def test_statement_without_a_continuation_still_states_the_scope():
    sc = {"target_lookup": {"complete": False, "forms": [{"nb": "85누5", "rows_total": 150, "rows_checked": 140,
                                                           "complete": False, "next_page": 3}]},
          "search_rows_total": 0, "scanned": []}
    st = ps.statement(ps.CASE_NOT_FOUND, "85누5", sc, 0)
    assert "목록 150건 중 140건을 확인했지만" in st and "prec_search(" not in st
    assert "prec_status(id=…)로 조회하세요" in st and "결합사건의 뒤 번호이면 첫 번호로 다시 조회" in st


def test_rows_without_an_id_are_counted_once_across_pages(tool):
    rows = [{k: v for k, v in r.items() if k != "판례일련번호"} for r in prefix_rows("85누5", 60)]
    PagingClient.nb_lists = {"85누5": rows}
    out = tool("prec_status", case_number="85누5")
    f = out["searched_scope"]["target_lookup"]["forms"][0]
    assert f["rows_checked"] == 60 and f["complete"] is True
    assert out["statement"].startswith("85누5: 법제처 판례 목록에서 이 사건번호를 찾지 못했습니다")


def test_upstream_error_on_a_wide_page_is_an_error_not_case_not_found(tool, monkeypatch):
    class Failing(PagingClient):
        def get(self, endpoint, params, response_type="JSON"):
            if params.get("sort") == "dasc":
                PagingClient.calls.append((endpoint, dict(params)))
                return {"status": "error", "error_code": "UPSTREAM_ERROR", "message": "502", "request_id": "f"}
            return super().get(endpoint, params, response_type)
    monkeypatch.setattr(server_mod, "LawAPIClient", Failing)
    PagingClient.nb_lists = {"85누5": LIST_855}
    out = tool("prec_status", case_number="85누5")
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR"
    assert "변경 없음" in out["message"]


def test_wider_page_prefers_the_supreme_court_and_lists_the_courts(tool):
    lower = row("85누5", "1985.01.10", "777", court="서울고등법원")
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 61) + [R_855, lower]}
    out = tool("prec_status", case_number="85누5")
    assert out["target"]["id"] == "5" and out["target"]["court"] == "대법원"
    assert out["searched_scope"]["target_lookup"]["multiple_courts"] == ["대법원", "서울고등법원"]


def test_extra_calls_are_shared_by_the_year_forms(tool):
    """The 4-digit form gets its first call as before but no wide page once the budget is spent."""
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 350), "1985누5": prefix_rows("1985누5", 30)}
    out = tool("prec_status", case_number="85누5")
    assert len(nb_calls()) == 4 and out["upstream_calls"] == 6
    forms = out["searched_scope"]["target_lookup"]["forms"]
    assert [(f["nb"], f["rows_checked"], f["complete"]) for f in forms] == [("85누5", 220, False), ("1985누5", 20, False)]
    assert "목록 350건 중 220건" in out["statement"]           # the largest unread list is named


def test_not_found_in_a_complete_list_keeps_the_old_wording(tool):
    PagingClient.nb_lists = {"84다1": [row("84다127", "1984.05.01", "1"), row("84다122", "1984.04.01", "2")]}
    out = tool("prec_status", case_number="84다1")
    assert out["overruling_status"] == ps.CASE_NOT_FOUND
    assert out["statement"].startswith("84다1: 법제처 판례 목록에서 이 사건번호를 찾지 못했습니다")
    lk = out["searched_scope"]["target_lookup"]
    assert lk["complete"] is True and lk["widened"] is False and lk["calls"] == 2
    assert len(nb_calls()) == 2                 # both year forms, display 20, as before


def test_lookup_respects_the_deadline():
    calls = []

    def search(params):
        calls.append(params)
        if len(calls) > 1:
            raise ps.DeadlineExceeded()
        return {"total": 300, "rows": prefix_rows("85누5", 20)}
    with pytest.raises(ps.DeadlineExceeded):
        ps.resolve_target((1985, "누", 5), search)
    assert len(calls) == 2


def test_id_path_makes_no_nb_call(tool):
    PagingClient.nb_lists = {"85누5": LIST_855}
    tool("prec_status", id="5")
    assert nb_calls() == []


# ---- prec_search with nb -----------------------------------------------------------------------

def ranked_rows(out):
    rows = out["ranked_data"]["prec"]
    return rows if isinstance(rows, list) else [rows]


def test_prec_search_single_exact_row_is_kept_as_before_with_flags(tool):
    PagingClient.nb_lists = {"83누38": LIST_8338}
    out = tool("prec_search", nb="83누38")
    rows = ranked_rows(out)
    assert [r["사건번호"] for r in rows] == ["83누38"] and out["ranked_data"]["totalCnt"] == "1"
    assert rows[0]["exact_case_number_match"] is True and rows[0]["rank"] == "8" and "upstream_rank" not in rows[0]
    assert out["exact_case_number_rows"] == [8] and "exact_case_number_moved" not in out
    assert any(w.startswith("nb_prefix_match") for w in out["warnings"])
    assert not any(w.startswith("nb_exact_not_on_page") for w in out["warnings"])


def test_prec_search_all_exact_rows_unchanged(tool):
    PagingClient.nb_lists = {"2000다72572": [row("2000다72572", "2001.02.09", "72572")]}
    out = tool("prec_search", nb="2000다72572")
    (r,) = ranked_rows(out)
    assert r["사건번호"] == "2000다72572" and r["exact_case_number_match"] is True and r["rank"] == "1"
    assert set(r) - set(row("x", "y", "z")) == {"rank", "exact_case_number_match"}   # one row field added
    assert "warnings" not in out and out["exact_case_number_rows"] == [1]


def test_prec_search_moves_several_exact_rows_first(tool):
    dup = {**R_855, "판례일련번호": "9005", "데이터출처명": "국세법령정보시스템", "사건번호": "대법원-85-누-5"}
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 5) + [R_855] + prefix_rows("85누5", 3, 2000) + [dup]}
    out = tool("prec_search", nb="85누5")
    rows = ranked_rows(out)
    assert [r.get("exact_case_number_match") for r in rows[:3]] == [True, True, None]   # absent = not exact
    assert [r["rank"] for r in rows[:2]] == ["6", "10"] and out["exact_case_number_rows"] == [6, 10]
    rest = [int(r["rank"]) for r in rows[2:]]
    assert rest == sorted(rest)                              # the others keep the upstream order
    assert out["exact_case_number_moved"] is True
    assert any(w.startswith("nb_prefix_match") for w in out["warnings"])


def test_prec_search_exact_row_already_first_is_not_moved(tool):
    dup = {**R_855, "판례일련번호": "9005", "사건번호": "대법원-85-누-5", "데이터출처명": "국세법령정보시스템"}
    PagingClient.nb_lists = {"85누5": [R_855, dup] + prefix_rows("85누5", 5)}
    out = tool("prec_search", nb="85누5")
    assert out["exact_case_number_rows"] == [1, 2] and "exact_case_number_moved" not in out


def test_prec_search_warns_once_when_no_exact_row_on_this_page_and_more_remain(tool):
    PagingClient.nb_lists = {"85누5": LIST_855}
    out = tool("prec_search", nb="85누5")
    rows = ranked_rows(out)
    assert len(rows) == 20 and not any("exact_case_number_match" in r for r in rows)
    assert not any("upstream_rank" in r for r in rows) and out["exact_case_number_rows"] == []
    (w,) = out["warnings"]                     # merged: no second nb_prefix_match "없습니다" warning
    assert w.startswith("nb_exact_not_on_page")
    assert "62건" in w and "1~20번째" in w and "page=2" in w and "display=100" in w and "앞 쪽" not in w
    # page 4 (rows 61-62 with display 20) holds the exact row
    out4 = tool("prec_search", nb="85누5", page=4)
    assert ranked_rows(out4)[0]["사건번호"] == "85누5" and out4["exact_case_number_rows"] == [62]


def test_prec_search_page_warning_wording_for_display_100_and_later_pages(tool):
    PagingClient.nb_lists = {"92누1": prefix_rows("92누1", 374)}
    (w,) = tool("prec_search", nb="92누1", display=100)["warnings"]
    assert "display=100으로" not in w and "page=2" in w
    (w2,) = tool("prec_search", nb="92누1", display=100, page=2)["warnings"]
    assert "앞 쪽(page 1~1)" in w2 and "page=3" in w2 and "101~200번째" in w2


def test_prec_search_no_page_warning_when_the_list_ends(tool):
    PagingClient.nb_lists = {"84다1": [row("84다127", "1984.05.01", "1"), row("84다122", "1984.04.01", "2")]}
    out = tool("prec_search", nb="84다1")
    assert not any(w.startswith("nb_exact_not_on_page") for w in out.get("warnings", []))
    assert any("정확히 일치하는 행이 없습니다" in w for w in out["warnings"])   # the existing warning stays


def test_prec_search_query_routed_to_nb_gets_the_flags(tool):
    PagingClient.nb_lists = {"83누38": LIST_8338}
    out = tool("prec_search", query="83누38")
    assert out["query_routed_to_nb"] is True and ranked_rows(out)[0]["exact_case_number_match"] is True


def test_prec_search_without_nb_has_no_flags(tool):
    PagingClient.query_lists = {"재산분할": [row("2013므2250", "2014.07.16", "1")]}
    out = tool("prec_search", query="재산분할")
    assert "exact_case_number_match" not in ranked_rows(out)[0] and "exact_case_number_rows" not in out


def real_row(no, i):
    """A prec_search row shaped like the live ones (2026-12-29: 99 rows of nb=92누1 were 41,688 chars on main)."""
    return {"사건명": "양도소득세등부과처분취소" + "ㆍ부가가치세" * (i % 3), "사건번호": no, "선고일자": "1992.12.08",
            "법원명": "대법원", "법원종류코드": "400201", "사건종류명": "세무", "사건종류코드": "400108",
            "판결유형": "판결", "선고": "선고", "데이터출처명": "대법원",
            "판례상세링크": f"/DRF/lawService.do?OC=test&target=prec&ID={100000 + i}&type=HTML&mobileYn=",
            "판례일련번호": str(100000 + i)}


def test_prec_search_page_that_fit_on_main_still_fits(tool):
    """Must-fix 1 of the #153 review: per-row fields cut a 99-row page that fit on main. A page near the hard limit
    with no exact row gets no row field at all, so every row stays."""
    rows = [real_row(f"92누1{i:04d}", i) for i in range(99)]
    PagingClient.nb_lists = {"92누1": rows + [real_row(f"92누1{i:04d}", i) for i in range(99, 374)]}
    out = tool("prec_search", nb="92누1", display=99)
    assert len(ranked_rows(out)) == 99 and "rows_omitted" not in out
    assert 40000 <= text_len(out) <= 45000      # near the limit, as the live page was


def test_prec_search_reordered_page_cut_by_size_has_no_next(tool):
    """Exact rows moved forward: the rows are no longer in upstream order, so a size cut must not offer `next`
    (following it would skip rows); refetch names the pages instead."""
    big = [{**r, "사건명": "양도소득세부과처분취소" * 26} for r in prefix_rows("85누5", 150)]
    dups = [{**R_855, "판례일련번호": "9005", "사건번호": "대법원-85-누-5", "데이터출처명": "국세법령정보시스템"}]
    PagingClient.nb_lists = {"85누5": big[:79] + [R_855] + big[79:89] + dups + big[89:]}
    out = tool("prec_search", nb="85누5", display=100)
    rows = ranked_rows(out)
    assert [r["rank"] for r in rows[:2]] == ["80", "91"] and rows[0]["exact_case_number_match"] is True
    assert text_len(out) <= 45000 and out.get("rows_omitted")
    assert out.get("next") is None and out["refetch"]["rows_from"] == 1
    assert any("사건번호가 정확히 일치하는 행을 앞으로 옮겨" in w for w in out["warnings"])


def test_grouped_rows_without_an_exact_row_keep_next(tool):
    """Must-fix 2: grouping duplicates also breaks the rank order; with no exact row nothing was moved, so the size
    cut keeps `next` and says nothing about moved rows."""
    big = [{**r, "사건명": "양도소득세부과처분취소" * 26} for r in prefix_rows("85누5", 150)]
    # rows 2 and 4 are one judgment (same 사건번호/date/court); the 국세 copy comes first, the kept row is the later one
    copy = {**big[1], "판례일련번호": "8888", "데이터출처명": "국세법령정보시스템"}
    PagingClient.nb_lists = {"85누5": [big[0], copy, big[2], big[1]] + big[3:]}
    out = tool("prec_search", nb="85누5", display=100)
    ranks = [int(r["rank"]) for r in ranked_rows(out)]
    assert ranks != sorted(ranks)                     # the grouping did break the order
    assert out["exact_case_number_rows"] == [] and "exact_case_number_moved" not in out
    assert out.get("rows_omitted") and out.get("next") is not None
    assert not any("앞으로 옮겨" in w for w in out["warnings"])


# ---- citation_verdicts (same lookup) -------------------------------------------------------------

def cite(tool, case_number):
    out = tool("citation_verdicts", citations=[{"case_number": case_number}], check_overruling=False)
    return out["citations"][0]


def test_citation_finds_a_case_past_the_first_page(tool):
    PagingClient.nb_lists = {"85누5": LIST_855}
    c = cite(tool, "대법원 1985. 3. 12. 선고 85누5 판결")
    assert c["verdict"] != "not_found" and c["hit"]["precedent_id"] == "5"
    assert [(p["display"], p.get("page"), p.get("sort")) for p in nb_calls()] == [(20, None, None), (100, 1, "dasc")]


def test_citation_first_page_request_is_unchanged(tool):
    PagingClient.nb_lists = {"83누38": LIST_8338}
    c = cite(tool, "83누38")
    assert c["hit"]["precedent_id"] == "38"
    assert [(p["nb"], p["display"], p.get("page"), p.get("sort")) for p in nb_calls()] == [("83누38", 20, None, None)]


def test_citation_partial_lookup_is_not_a_definitive_not_found(tool):
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 350)}
    c = cite(tool, "85누5")
    assert c["verdict"] == "unverifiable" and c["reasons"] == ["case_lookup_incomplete"]
    assert c["unverifiable"]["reason"] == "unsupported" and "350건 중 220건" in c["unverifiable"]["message"]
    assert c["checks"]["index"]["complete"] is False


def test_citation_complete_list_without_the_case_is_still_not_found(tool):
    PagingClient.nb_lists = {"84다1": [row("84다127", "1984.05.01", "1"), row("84다122", "1984.04.01", "2")]}
    c = cite(tool, "84다1")
    assert c["verdict"] == "not_found" and c["reasons"] == ["case_not_found"]
    assert len(nb_calls()) == 2


def test_citation_reads_the_two_digit_dash_form(tool):
    """Live 2026-12-29: nb=85누5 lists "대법원-85-누-565" (국세 copy); on main that row made the citation
    upstream_error ("사건번호 형식을 해석하지 못했습니다"). It is read as 85누565 now."""
    from lexlink.citation_verdicts import row_case
    assert row_case({"사건번호": "대법원-85-누-565"}) == ([(1985, "누", 565)], "대법원")
    dash = {**row("대법원-85-누-565", "1985.09.10", "9565"), "법원명": "", "데이터출처명": "국세법령정보시스템"}
    PagingClient.nb_lists = {"84다1": [row("84다127", "1984.05.01", "1"), dash]}
    c = cite(tool, "84다1")
    assert c["verdict"] == "not_found" and c["reasons"] == ["case_not_found"]


def test_wider_page_court_comes_from_the_dash_prefix_when_court_name_is_empty(tool):
    """A lower court's dash row with an empty 법원명 ("서울중앙지방법원-1985-누-5") must not sort as 대법원."""
    lower = {**row("서울중앙지방법원-1985-누-5", "1985.01.10", "777"), "법원명": ""}
    PagingClient.nb_lists = {"85누5": prefix_rows("85누5", 61) + [lower, R_855]}
    # prec_status matches the plain form only, so the dash row is not a candidate; resolve_target with a
    # by-number matcher shows the ordering
    from lexlink.citation_verdicts import row_case
    found, info, exact = ps.resolve_target(
        (1985, "누", 5),
        lambda p: {"total": 62, "rows": sorted(PagingClient.nb_lists["85누5"], key=lambda r: r["선고일자"])[:100]
                   if p.get("sort") else PagingClient.nb_lists["85누5"][:20]},
        match=lambda r: (1985, "누", 5) in row_case(r)[0])
    assert found["판례일련번호"] == "5" and info["multiple_courts"] == ["대법원", "서울중앙지방법원"]
    # the same through citation_verdicts: the hit is the 대법원 row and the citation is marked ambiguous
    c = cite(tool, "85누5")
    assert c["hit"]["precedent_id"] == "5"


def test_citation_budget_hit_during_the_wide_lookup_is_unverifiable_timeout():
    from lexlink import citation_verdicts as cv
    now = {"t": 0}   # the budget is spent while the first nb page is read

    def lookup(form, display=20, page=None, sort=None):
        if page is None:
            now["t"] = 100
            return {"status": "ok", "rows": prefix_rows("85누5", 20), "total": "350"}
        raise AssertionError("no wide page may be read after the budget is spent")
    out = cv.run_citation_verdicts(
        citations=[{"case_number": "85누5"}], text=None, as_of=None, today="2026-12-29",
        law_as_of=lambda *a: {}, fetch_article_body=lambda *a: {}, prec_lookup=lookup,
        prec_body=lambda pid: {"status": "error", "error_code": "NOT_FOUND"},
        prec_status=lambda pid: {}, constitutional_check=lambda *a: {}, check_overruling=False,
        clock=lambda: now["t"], budget_s=45)
    c = out["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "timeout"
    assert "budget_exhausted" in c["reasons"]


def test_detc_search_is_untouched(tool):
    """detc keeps the plain string comparison and gets no flags."""
    PagingClient.detc_body = {"DetcSearch": {"totalCnt": "2", "Detc": [{"id": "1", "사건번호": "2010헌바125"},
                                                                      {"id": "2", "사건번호": "2010헌바1"}]}}
    out = tool("detc_search", nb="2010헌바1")
    (r,) = out["ranked_data"]["Detc"] if isinstance(out["ranked_data"]["Detc"], list) else [out["ranked_data"]["Detc"]]
    assert r["사건번호"] == "2010헌바1" and "exact_case_number_match" not in r


# ---- predicate --------------------------------------------------------------------------------

@pytest.mark.parametrize("nb,case_no,expected", [
    ("85누5", "85누5", True),
    ("85누5", "85누50", False),
    ("85누5", "85누 5", True),                     # spacing
    ("1985누5", "85누5", True),                    # 4-digit nb, 2-digit index
    ("85누5", "대법원-85-누-5", True),              # 국세 dash form, 2-digit year
    ("2025두34754", "대법원-2025-두-34754", True),
    ("2010다2", "2010다1, 2010다2", True),          # joined: any number of the case
    ("2010다2", "2010다1, 2", True),
    ("2010다1", "2010다12, 2010다13", False),
    ("2010다1", "2011다1", False),
    ("4290민별항고7", "4290민별항고7", True),        # kind outside the whitelist: plain equality
    ("4290민별항고7", "4290민별항고70", False),
])
def test_exact_predicate(nb, case_no, expected):
    assert prec_extras.nb_exact_predicate(nb)({"사건번호": case_no}) is expected


def test_check_nb_exactness_default_is_the_string_rule():
    resp = {"status": "ok", "ranked_data": {"Detc": [{"사건번호": "85누5"}, {"사건번호": "1985누5"}]}}
    guards.check_nb_exactness(resp, "85누5")
    assert len(resp["ranked_data"]["Detc"]) == 1          # only the string-equal row
