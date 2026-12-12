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




def test_law_service_toc_view_labels_the_basic_info_date():
    raw = {"법령": {"기본정보": {"법령명_한글": "형법", "법종구분": {"content": "법률"}, "시행일자": "20261002",
                                  "공포일자": "20260929"}}}
    res = ok(raw, full_body_chars=50463, toc_total=463, truncated=True)
    s = add_statement("law_service", res, {"id": "001692"})["statement"]
    assert s.startswith("형법(법률, 공포 2026-09-29, 기본정보 시행일자 2026-10-02(현재 시행일과 다를 수 있음")
    assert s.endswith("목차만(조문 463개, 조문 본문 50,463자 제외).")
    e = add_statement("eflaw_service", res, {"id": "001692"})["statement"]
    assert e.startswith("형법(법률, 공포 2026-09-29, 시행 2026-10-02): ")


def _diff(old_text, new_text, changes, **extra):
    return {"status": "ok", "article": "제35조의5", "has_changes": bool(changes), "changes": changes,
            "old_version": {"mst": "270165", "law_name": "저작권법", "effective_date": "20250926", "text": old_text},
            "new_version": {"mst": "283335", "law_name": "저작권법", "effective_date": "20260811", "text": new_text},
            **extra}


def test_article_amendment_diff_states():
    head = "저작권법 제35조의5: MST 270165(시행 2025-09-26) → MST 283335(시행 2026-08-11), "
    assert add_statement("article_amendment_diff", _diff("a", "a", []), {})["statement"] == head + "문구 변경 없음."
    ch = [{"type": "modified"}, {"type": "added"}, {"type": "added"}]
    assert add_statement("article_amendment_diff", _diff("a", "b", ch), {})["statement"] == \
        head + "문구 변경 있음(변경된 줄 3개: 수정 1, 추가 2, 삭제 0)."
    added = add_statement("article_amendment_diff", _diff("", "x\ny", [{"type": "added"}] * 2,
                                                          warning="같은 법령인지 검증되지 않았습니다"), {})["statement"]
    assert "이전 판에는 없고 새 판에 있음(신설로 보임, 2줄)." in added and added.endswith("주의: 같은 법령인지 검증되지 않았습니다")
    assert "새 판에는 없음(삭제로 보임" in add_statement("article_amendment_diff", _diff("x", "", [{"type": "deleted"}]), {})["statement"]


def test_page_past_the_end_is_not_zero_results():
    raw = {"LawSearch": {"키워드": "민법", "totalCnt": "9", "page": "3", "law": []}}
    s = add_statement("law_search", ok(raw, ranked_data={"law": [], "totalCnt": "9", "page": "3"}),
                      {"query": "민법", "page": 3})["statement"]
    assert s == '법령(공포일 기준) 검색 "민법": 총 9건, 3쪽에는 행 없음(마지막 쪽 초과).'


def test_exact_name_prefers_current_over_scheduled():
    rows = {"law": [
        {"법령명한글": "근로기준법", "현행연혁코드": "시행예정", "시행일자": "20270610", "법령일련번호": "286771"},
        {"법령명한글": "근로기준법", "현행연혁코드": "연혁", "시행일자": "20261208", "법령일련번호": "285279"},
        {"법령명한글": "근로기준법", "현행연혁코드": "현행", "시행일자": "20261210", "법령일련번호": "286771"}],
        "totalCnt": "150", "키워드": "근로기준법", "page": "1"}
    s = add_statement("eflaw_search", ok("{}", ranked_data=rows), {"query": "근로기준법"})["statement"]
    assert s.endswith("이름이 정확히 일치하는 행: 근로기준법(현행, 시행 2026-12-10, MST 286771) 외 2행.")


def test_case_type_counts_the_filtered_window():
    ranked = {"prec": [{"법원명": "대법원", "사건번호": "2026므1", "사건명": "이혼"}], "totalCnt": "6910", "page": "1"}
    res = ok("{}", ranked_data=ranked, case_type_filter={"case_type": "가사", "rows_before_filter": 100,
                                                        "rows_after_filter": 6, "upstream_total": "6910"})
    s = add_statement("prec_search", res, {"query": "재산분할", "case_type": "가사"})["statement"]
    assert "사건종류 가사 필터: 업스트림 1번째 100행 묶음 중 6건 일치(필터 전 업스트림 총 6,910건)" in s
    assert "(1쪽)" not in s


def test_long_query_is_capped():
    q = "가" * 100
    s = add_statement("prec_search", ok({"PrecSearch": {"totalCnt": "0"}}), {"query": q})["statement"]
    assert '"' + "가" * 60 + '…"' in s and "가" * 61 not in s


def test_one_full_page_is_whole():
    res = ok(PREC, full_body_chars=9624)
    s = add_statement("prec_service", res, {"id": "1", "max_chars": 20000})["statement"]
    assert s.endswith("판례내용 전체(9,624자, 한 쪽).")


# ---------- SLIM_RESPONSE: everything but the statement is what the guard alone returns ----------

def _guarded(tool_name, result, monkeypatch):
    from lexlink._helpers import enforce_slim_limit
    from lexlink.statements import with_statement
    monkeypatch.setenv("SLIM_RESPONSE", "true")
    out = with_statement(tool_name, lambda id=None: json.loads(json.dumps(result)), limit=enforce_slim_limit)(id="1")
    alone = enforce_slim_limit(json.loads(json.dumps(result)))
    return out, alone


@pytest.mark.parametrize("body_chars", [5000, 6200, 6400, 6500, 6600, 7000, 30000])
def test_slim_rest_is_identical_to_guard_alone(body_chars, monkeypatch):
    from lexlink._helpers import SLIM_MAX_BYTES, _json_size
    big = dict(PREC["PrecService"], 판결요지="나" * 300, 판례내용="가" * body_chars)
    out, alone = _guarded("prec_service", ok({"PrecService": big}), monkeypatch)
    rest = {k: v for k, v in out.items() if k != "statement"}
    assert rest == alone and list(rest) == list(alone)
    assert _json_size(out) <= SLIM_MAX_BYTES
    if "statement" in out:
        assert list(out)[0] == "statement"


def test_slim_cut_body_is_not_called_whole(monkeypatch):
    big = dict(PREC["PrecService"], 판례내용="가" * 30000)
    out, _ = _guarded("prec_service", ok({"PrecService": big}), monkeypatch)
    st = out["statement"]
    assert "전체" not in st and "판례내용 30,000자 중" in st and "자만 남음(SLIM_RESPONSE 크기 한도로 잘림" in st


def test_slim_near_limit_shortens_or_drops_statement(monkeypatch):
    from lexlink._helpers import SLIM_MAX_BYTES, _json_size
    from lexlink.statements import prepend_within_limit
    base = ok({"PrecService": {"사건번호": "1"}})
    pad = SLIM_MAX_BYTES - _json_size(base) - 40
    near = dict(base, pad="x" * pad)
    assert _json_size(near) <= SLIM_MAX_BYTES
    out = prepend_within_limit("가" * 200, near, SLIM_MAX_BYTES)
    assert _json_size(out) <= SLIM_MAX_BYTES
    assert {k: v for k, v in out.items() if k != "statement"} == near
    assert prepend_within_limit("가" * 200, dict(near, pad="x" * (pad + 39)), SLIM_MAX_BYTES).get("statement") is None


def test_slim_keeps_a_tool_statement_untouched(monkeypatch):
    out, alone = _guarded("law_search", ok({"x": "가" * 30000}, statement="원래"), monkeypatch)
    assert out == alone


def test_slim_cut_list_body_names_the_unit():
    from lexlink.statements import _size_tail
    t = _size_tail({}, "조문 본문", {}, ["raw_content.법령.조문.조문단위: 463건 중 13건만 표시"])
    assert t.startswith("조문단위 463건 중 13건만 남음(SLIM_RESPONSE")
    other = _size_tail({}, "판례내용", {}, ["raw_content.PrecService.판결요지: 900자 중 300자만 표시"])
    assert other == "판례내용 전체; SLIM_RESPONSE 크기 한도로 다른 필드(판결요지)가 잘림"


def test_slim_cut_of_a_brief_names_the_full_body():
    from lexlink.statements import _size_tail
    t = _size_tail({"full_body_chars": 34834, "truncated": True}, "판례내용", {},
                   ["raw_content.PrecService.판례내용: 5252자 중 3546자만 표시"])
    assert t.startswith("판례내용 34,834자 중 brief 5,252자, 그중 3,546자만 남음(SLIM_RESPONSE")


def test_slim_drop_of_whole_units_on_a_page_warns_about_next_offset():
    # safety net (#84 review): paging fits pages to the guard, but if the guard still drops whole
    # items that next_offset counts past, the statement says so
    from lexlink.statements import NEXT_OFFSET_WARNING, _size_tail
    t = _size_tail({"next_offset": 57}, "조문 본문", {"max_chars": 20000},
                   ["raw_content.법령.조문.조문단위: 40건 중 12건만 표시"])
    assert t.startswith("조문단위 40건 중 12건만 남음(") and t.endswith(NEXT_OFFSET_WARNING)
    toc = _size_tail({"next_offset": 300, "toc_total": 900, "lexlink_toc": ["a"] * 12, "truncated": True},
                     "조문 본문", {"offset": 200}, ["lexlink_toc: 100건 중 12건만 표시"])
    assert "다른 필드(lexlink_toc)" in toc and toc.endswith(NEXT_OFFSET_WARNING)
    last = _size_tail({}, "조문 본문", {"offset": 57}, ["raw_content.법령.조문.조문단위: 40건 중 12건만 표시"])
    assert NEXT_OFFSET_WARNING not in last


def test_toc_page_statement_names_toc_entries_and_other_fields_skip_indexes():
    from lexlink.statements import _size_tail
    t = _size_tail({"next_offset": 300, "toc_total": 1337, "lexlink_toc": ["a"] * 100, "truncated": True,
                    "full_body_chars": 500000}, "조문 본문", {"offset": 200, "sections": "brief"})
    assert t == "목차만(조문 1,337개 중 201~300번째, 다음 offset=300; 조문 본문 500,000자 제외)"
    o = _size_tail({}, "판례내용", {}, ["raw_content.X.참조.0: 900자 중 300자만 표시"])
    assert "다른 필드(참조)" in o


def test_own_statement_after_slim_cut_drops_counts_and_warns_on_skip():
    from lexlink.statements import ARTICLE_CUT_NOTE, NEXT_OFFSET_WARNING, amend_own_statement
    st = "합성법 제9조(정의), 2026-12-09 시행, 항 31개, 호 41개, 목 2개, 삭제 1개"
    res = {"statement": st, "lexlink_toc": ["x"] * 10, "next_offset": 10, "raw_content": "{}"}
    out = dict(res, lexlink_toc=["x"] * 4, truncated=True)
    got = amend_own_statement(res, out, ["article.paragraphs: 31건 중 15건만 표시",
                                         "lexlink_toc: 10건 중 4건만 표시"], 20000)
    assert "항 31개" not in got["statement"] and ARTICLE_CUT_NOTE in got["statement"]
    assert got["statement"].endswith(NEXT_OFFSET_WARNING) and list(got) == list(out)
    only_article = amend_own_statement({**res, "next_offset": None}, out, ["article.paragraphs: 31건 중 15건만 표시"], 20000)
    assert only_article["statement"] == ("합성법 제9조(정의), 2026-12-09 시행, " + ARTICLE_CUT_NOTE
                                         + ". 전부 받으려면 law_josub/eflaw_josub에 jo와 hang을 주어 항 단위로 조회(한 항도 크면 ho까지)")
    # the jo article's own text cut is not a skip of the TOC page
    jo_only = amend_own_statement(res, out, ["raw_content.법령.조문.조문단위.항: 31건 중 14건만 표시"], 20000)
    assert NEXT_OFFSET_WARNING not in jo_only["statement"] and ARTICLE_CUT_NOTE in jo_only["statement"]
    untouched = amend_own_statement(res, out, ["raw_content.법령.기본정보.x: 900자 중 300자만 표시"], 20000)
    assert untouched is out


def test_slim_text_cut_on_a_page_still_warns_about_next_offset():
    # the one case that can still skip: text cut inside the single item a page cannot shrink below
    from lexlink.statements import NEXT_OFFSET_WARNING, _size_tail
    t = _size_tail({"next_offset": 58}, "조문 본문", {"offset": 57, "max_chars": 1000},
                   ["raw_content.법령.조문.조문단위.0.조문내용: 30000자 중 6000자만 표시"])
    assert t.startswith("조문단위 안 조문내용 30,000자 중 6,000자만 남음(") and t.endswith(NEXT_OFFSET_WARNING)
    t = _size_tail({"next_offset": 5000}, "판례내용", {"max_chars": 5000},
                   ["raw_content.PrecService.판례내용: 5000자 중 3000자만 표시"])
    assert t.endswith(NEXT_OFFSET_WARNING)
    last = _size_tail({}, "조문 본문", {"offset": 57, "max_chars": 1000},
                      ["raw_content.법령.조문.조문단위.0.조문내용: 30000자 중 6000자만 표시"])
    assert NEXT_OFFSET_WARNING not in last   # no next page, nothing to skip


def test_shortening_cuts_at_a_clause_and_keeps_the_slim_warning():
    from lexlink._helpers import _json_size
    from lexlink.statements import NEXT_OFFSET_WARNING, prepend_within_limit
    st = ("대법원 2022-08-19 선고 2021도3451 판결(강제추행): 조문단위 40건 중 12건만 남음"
          "(SLIM_RESPONSE 크기 한도로 잘림, truncated_fields 참조). " + NEXT_OFFSET_WARNING)
    base = ok({"x": 1})
    full = _json_size({"statement": st, **base})
    room = full - 10
    out = prepend_within_limit(st, base, room)
    assert out["statement"] != st and _json_size(out) <= room < full
    assert "…" in out["statement"] and out["statement"].endswith(NEXT_OFFSET_WARNING)
    assert "[SLIM_RESPONSE로 잘림]" in out["statement"]
    head = out["statement"].split("…")[0]
    assert st.startswith(head) and st[len(head)] in " "  # cut right after a boundary


def test_own_statement_keeps_the_skip_warning_whenever_a_variant_with_it_fits():
    # #84 review 3: near the limit a shorter statement with the warning beats a longer one without it
    from lexlink._helpers import _json_size
    from lexlink.statements import NEXT_OFFSET_WARNING, amend_own_statement
    st = "합성법 제9조(정의), 2026-12-09 시행, 항 31개, 호 5개, 목 2개"
    cuts = ["article.paragraphs: 31건 중 11건만 표시", "lexlink_toc: 300건 중 280건만 표시"]
    seen_short_with_warning = False
    for pad in range(19500, 19900, 4):
        out = {"status": "ok", "raw_content": "x" * pad, "statement": st, "article": {}, "truncated": True}
        if _json_size(out) > 20000:
            break
        got = amend_own_statement({**out, "lexlink_toc": [], "next_offset": 5}, out, cuts, 20000)
        assert _json_size(got) <= 20000 and "항 31개" not in got["statement"]
        warn_fits = _json_size(dict(out, statement=NEXT_OFFSET_WARNING)) <= 20000
        assert (NEXT_OFFSET_WARNING in got["statement"]) == warn_fits
        seen_short_with_warning |= got["statement"] in (
            "합성법 제9조(정의), 2026-12-09 시행, SLIM_RESPONSE로 잘림. " + NEXT_OFFSET_WARNING,
            "합성법 제9조(정의). " + NEXT_OFFSET_WARNING, NEXT_OFFSET_WARNING)
    assert seen_short_with_warning


def test_unit_hint_follows_the_deepest_cut_unit_and_skips_hang_without_numbered_hang():
    import json as _j
    from lexlink.statements import unit_hint
    numbered = {"raw_content": _j.dumps({"법령": {"조문": {"조문단위": {"조문번호": "449", "항": [{"항번호": "①"}]}}}})}
    plain = {"raw_content": _j.dumps({"법령": {"조문": {"조문단위": {"조문번호": "840", "항": {"호": [{"호번호": "1."}]}}}}})}
    assert "jo와 hang을 주어 항 단위" in unit_hint(numbered, ["raw_content.법령.조문.조문단위.항: 6건 중 1건만 표시"])
    assert "jo, hang, ho를 주어 호 단위" in unit_hint(numbered, ["raw_content.법령.조문.조문단위.항.호: 83건 중 37건만 표시"])
    assert "jo, hang, ho, mok를 주어 목 단위" in unit_hint(numbered, ["article.paragraphs.0.items.3.subitems: 9건 중 2건만 표시"])
    h = unit_hint(plain, ["raw_content.법령.조문.조문단위.항.호: 20건 중 5건만 표시"])
    assert "jo와 ho를 주어 호 단위" in h and "hang" not in h
    assert "SLIM_RESPONSE 없이" in unit_hint(plain, ["raw_content.법령.조문.조문단위.조문내용: 30000자 중 6000자만 표시"])
