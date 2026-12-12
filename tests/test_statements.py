"""One-line `statement` at the front of core tool results (issue #71). Offline, no OC."""

import json

import pytest

import lexlink.server as server_mod
from lexlink.cache import get_cache
from lexlink.statements import STATEMENT_TOOLS, add_statement

pytestmark = pytest.mark.unit

FAKE_OC = "unit-test-oc"


def ok(raw, **extra):
    return {"status": "ok", "request_id": "r", "upstream_type": "JSON",
            "raw_content": raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False), **extra}


LAW_ROWS = {"law": [
    {"법령명한글": "민법", "법령구분명": "법률", "현행연혁코드": "현행", "시행일자": "20260317", "법령일련번호": "284415"},
    {"법령명한글": "민법법인 및 특수법인 등기규칙", "법령구분명": "대법원규칙", "현행연혁코드": "현행",
     "시행일자": "20240101", "법령일련번호": "1"}], "totalCnt": "9", "키워드": "민법", "page": "1"}


# ---------- contract: additive, first key, never replaces ----------

def test_statement_is_first_and_other_keys_unchanged():
    base = ok("{}", ranked_data=LAW_ROWS, id_note="x")
    out = add_statement("law_search", dict(base), {"query": "민법"})
    assert list(out)[0] == "statement"
    rest = {k: v for k, v in out.items() if k != "statement"}
    assert rest == base and list(rest) == list(base)  # same keys, same values, same order


def test_existing_statement_error_and_other_tools_untouched():
    has = ok("{}", statement="이미 있음")
    assert add_statement("law_search", has, {}) is has
    err = {"status": "error", "error_code": "NOT_FOUND", "message": "m"}
    assert add_statement("prec_service", err, {}) is err
    other = ok("{}", ranked_data=LAW_ROWS)
    assert add_statement("cache_stats", other, {}) is other
    assert add_statement("law_search", "text", {}) == "text"


def test_unreadable_body_gets_no_statement():
    html = {"status": "ok", "upstream_type": "HTML", "raw_content": "<html>…</html>"}
    assert "statement" not in add_statement("law_search", html, {"query": "민법"})
    assert "statement" not in add_statement("prec_service", html, {"id": "1"})


def test_builder_failure_never_fails_the_call():
    weird = ok("{}", ranked_data={"law": "not-a-list", "totalCnt": "x"})
    out = add_statement("law_search", weird, {"query": "민법"})
    assert out["status"] == "ok"


# ---------- search ----------

def test_law_search_names_exact_match():
    s = add_statement("law_search", ok("{}", ranked_data=LAW_ROWS), {"query": "민법"})["statement"]
    assert s == ('법령(공포일 기준) 검색 "민법": 총 9건 중 2건(1쪽). '
                 "이름이 정확히 일치하는 행: 민법(법률, 현행, 시행 2026-03-17, MST 284415).")


def test_law_search_without_exact_match_says_so():
    rows = dict(LAW_ROWS, 키워드="근로")
    s = add_statement("eflaw_search", ok("{}", ranked_data=rows), {"query": "근로"})["statement"]
    assert "이름이 정확히 일치하는 법령 없음" in s and s.startswith("법령(시행일 기준) 검색")


def test_zero_results():
    raw = {"PrecSearch": {"키워드": "없는말", "totalCnt": "0", "page": "1"}}
    res = ok(raw, warning="no_results", search_applied={"search": 1, "scope": "사건명", "defaulted": False})
    assert add_statement("prec_search", res, {"query": "없는말"})["statement"] == '판례 검색 "없는말", 사건명: 결과 0건.'


def test_prec_search_first_row_and_scope():
    ranked = {"prec": [{"법원명": "대법원", "선고일자": "2014.07.16", "사건번호": "2013므2250",
                        "판결유형": "전원합의체 판결", "사건명": "이혼등"}], "totalCnt": "1", "page": "1"}
    res = ok("{}", ranked_data=ranked, search_applied={"search": 2, "scope": "본문 전문검색", "defaulted": True})
    s = add_statement("prec_search", res, {"query": "이혼"})["statement"]
    assert s == '판례 검색 "이혼", 본문 전문검색: 총 1건 중 1건(1쪽). 첫 행: 대법원 2014-07-16 2013므2250 전원합의체 판결(이혼등).'


def test_ai_search_has_no_total():
    ranked = {"검색결과개수": "1", "법령조문": [{"법령명": "특정범죄 가중처벌 등에 관한 법률", "조문번호": "0005",
                                           "조문가지번호": "03"}]}
    s = add_statement("aiSearch", ok("{}", ranked_data=ranked), {"query": "뺑소니 처벌"})["statement"]
    assert s == '법령 조문 지능형 검색 "뺑소니 처벌": 1건. 첫 행: 특정범죄 가중처벌 등에 관한 법률 제5조의3.'


# ---------- service ----------

PREC = {"PrecService": {"법원명": "대법원", "선고일자": "20220819", "선고": "선고", "사건번호": "2021도3451",
                        "판결유형": "판결", "사건명": "강제추행", "판례내용": "본문"}}


@pytest.mark.parametrize("extra,tail", [
    ({}, "판례내용 전체."),
    ({"sections": "summary", "full_body_chars": 9624}, "판례내용 9,624자 제외(sections=summary, 인용 불가)."),
    ({"full_body_chars": 9624, "next_offset": 1977, "truncated": True}, "판례내용 9,624자 중 일부 쪽(다음 offset=1977)."),
    ({"full_body_chars": 30000, "truncated": True}, "판례내용 30,000자 중 일부만"),
    ({"warning": "empty_body"}, "업스트림이 판례내용을(를) 비워 보냄(empty_body)."),
])
def test_prec_service_says_how_much_body(extra, tail):
    s = add_statement("prec_service", ok(PREC, **extra), {"id": "228541"})["statement"]
    assert s.startswith("대법원 2022-08-19 선고 2021도3451 판결(강제추행): ")
    assert tail in s


def test_prec_service_xml_body():
    xml = ("<PrecService><법원명>대법원</법원명><선고일자>20220819</선고일자><선고>선고</선고>"
           "<사건번호>2021도3451</사건번호><판결유형>판결</판결유형><사건명>강제추행</사건명></PrecService>")
    res = {"status": "ok", "upstream_type": "XML", "raw_content": xml}
    assert add_statement("prec_service", res, {})["statement"] == "대법원 2022-08-19 선고 2021도3451 판결(강제추행): 판례내용 전체."


def test_law_service_toc_view():
    raw = {"법령": {"기본정보": {"법령명_한글": "형법", "법종구분": {"content": "법률"}, "시행일자": "20261002",
                                  "공포일자": "20260929"}}}
    res = ok(raw, full_body_chars=50463, toc_total=463, truncated=True)
    assert add_statement("law_service", res, {"id": "001692"})["statement"] == \
        "형법(법률, 시행 2026-10-02, 공포 2026-09-29): 목차만(조문 463개, 조문 본문 50,463자 제외)."


def test_decc_service_reads_precservice_root():
    raw = {"PrecService": {"재결청": "국민권익위원회", "의결일자": "20220111", "사건번호": "2020-10940",
                           "사건명": "고용유지지원금 일부 지급거부처분 취소청구"}}
    s = add_statement("decc_service", ok(raw), {"id": "243263"})["statement"]
    assert s == "행정심판례 국민권익위원회 2022-01-11 2020-10940(고용유지지원금 일부 지급거부처분 취소청구): 이유 전체."


def test_ordin_service_uses_resolved_block():
    res = ok({"LawService": {}}, resolved={"자치법규명": "강진군 주차장 조례", "지자체기관명": "강진군",
                                           "자치법규ID": "2021769", "자치법규일련번호": "2169057"})
    s = add_statement("ordin_service", res, {"id": "2021769"})["statement"]
    assert s.startswith("자치법규 강진군 강진군 주차장 조례(자치법규ID 2021769, 일련번호 2169057)")


# ---------- composite ----------

def test_article_amendment_diff():
    res = {"status": "ok", "article": "제35조의5", "has_changes": False, "changes": [],
           "old_version": {"mst": "270165", "law_name": "저작권법", "effective_date": "20250926"},
           "new_version": {"mst": "283335", "law_name": "저작권법", "effective_date": "20260811"}}
    assert add_statement("article_amendment_diff", res, {})["statement"] == \
        "저작권법 제35조의5: MST 270165(시행 2025-09-26) → MST 283335(시행 2026-08-11), 문구 변경 없음."


def test_law_amendment_summary():
    res = {"status": "ok", "law_name": "근로기준법", "law_id": "001872", "period": "20230101~20261231",
           "date_basis": "announced", "revisions": [
               {"date": "20260804", "effective_date": "20261002", "type": "타법개정", "mst": "290781", "status": "연혁"}]}
    assert add_statement("law_amendment_summary", res, {})["statement"] == (
        "근로기준법(법령ID 001872): 공포일 기준 20230101~20261231 1건. "
        "첫 행(공포일 최신순): 공포 2026-08-04 시행 2026-10-02 타법개정 MST 290781 (연혁).")


def test_article_citation_success_and_failure():
    good = {"success": True, "law_name": "민법", "article": "제750조", "citation_count": 0,
            "citations": [], "internal_count": 0, "external_count": 0}
    assert add_statement("article_citation", good, {})["statement"] == "민법 제750조: 인용 0건(다른 법령 0, 같은 법령 0)."
    bad = dict(good, success=False, errors=["Could not get lsiSeq"])
    assert add_statement("article_citation", bad, {})["statement"] == "민법 제750조: 인용을 추출하지 못했습니다 (Could not get lsiSeq)."


# ---------- wiring: MCP-facing tool function ----------

class _Client:
    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        return {"status": "ok", "request_id": "fake", "upstream_type": response_type,
                "raw_content": json.dumps({"LawSearch": LAW_ROWS}, ensure_ascii=False)}


def test_registered_tool_carries_statement_and_policy(monkeypatch):
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", _Client)
    monkeypatch.setenv("OC", FAKE_OC)
    server = server_mod.create_server()
    try:
        out = server._tool_manager.get_tool("law_search").fn(query="민법")
        assert list(out)[0] == "statement" and "민법(법률, 현행" in out["statement"]
        assert "statement" not in server._tool_manager.get_tool("cache_stats").fn()
    finally:
        get_cache().invalidate()


def test_statement_tools_are_registered():
    import asyncio
    names = {t.name for t in asyncio.run(server_mod.create_server().list_tools())}
    assert STATEMENT_TOOLS <= names


def test_last_page_of_a_paged_body():
    res = ok(PREC, full_body_chars=9624, truncated=True)
    s = add_statement("prec_service", res, {"id": "228541", "offset": 8000, "max_chars": 5000})["statement"]
    assert s.endswith("판례내용 9,624자 중 마지막 쪽(다음 offset 없음).")


def test_slim_cut_is_named_in_the_statement(monkeypatch):
    from lexlink._helpers import enforce_slim_limit
    from lexlink.statements import SLIM_CUT_SUFFIX, with_statement

    monkeypatch.setenv("SLIM_RESPONSE", "true")
    big = dict(PREC["PrecService"], 판례내용="가" * 30000)

    def tool(id=None):
        return ok({"PrecService": big})

    out = with_statement("prec_service", tool, limit=enforce_slim_limit)(id="1")
    assert list(out)[0] == "statement" and out["truncated"] is True
    assert out["statement"].endswith("판례내용 전체." + SLIM_CUT_SUFFIX)
    small = with_statement("prec_service", lambda id=None: ok(PREC), limit=enforce_slim_limit)(id="1")
    assert small["statement"].endswith("판례내용 전체.")
    # a statement the tool already had is never edited
    kept = with_statement("law_search", lambda: ok({"x": "가" * 30000}, statement="원래"), limit=enforce_slim_limit)()
    assert kept["statement"] == "원래"
