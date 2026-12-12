"""Issue #78: a law name must resolve to the law of exactly that name (or a registered 법령약칭명),
never to a containment match; the 100-row, 연혁-including name search may hide the exact row.

Fake upstream: name search without nw (or nw=1,2,3) returns up to 100 rows with the exact-name rows
only on page 2 (like 주택법 → 공영주택법); nw=3 returns the current laws only.
"""

import json

import pytest

import lexlink.server as server_mod
from lexlink.article_text import (
    closest_law_candidates, law_name_match_kind, normalize_law_name, select_law_rows,
)
from test_law_as_of import BODIES, FakeClient as BaseFake, _row, ROWS as BASE_ROWS, TODAY

HOUSING = "주택법"
NOISE = [_row("000246", "공영주택법", str(1000 + i), f"{1970 + i % 20}0101", f"{1969 + i % 20}1201",
              str(1000 + i), "일부개정", "연혁") for i in range(100)]
EXACT = [
    _row("001809", HOUSING, "5001", "20200101", "20191201", "9001", "일부개정", "연혁"),
    _row("001809", HOUSING, "5002", "20250101", "20241201", "9002", "일부개정", "현행"),
]
SUB = [_row("004949", "주택법 시행령", "6001", "20250101", "20241201", "9003", "일부개정", "현행", "대통령령")]
ABBR = [dict(_row("002222", "자본시장과 금융투자업에 관한 법률", "7001", "20250101", "20241201", "9004",
                  "일부개정", "현행"), 법령약칭명="자본시장법")]
CIVIL = [_row("001706", "민법", "9001", "20200101", "20191201", "9101", "일부개정", "현행")]  # seeded in _law_cache
NEARBY = [_row("003333", "공영주택관리법", "8001", "20250101", "20241201", "9005", "제정", "현행")]


class NamedFake(BaseFake):
    ROWS_ALL = BASE_ROWS + EXACT + SUB + ABBR + NEARBY

    def get(self, endpoint, params, response_type="JSON"):
        if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and params.get("query") == HOUSING:
            BaseFake.calls.append((endpoint, dict(params)))
            nw, page = params.get("nw"), int(params.get("page") or 1)
            if nw == "3":
                rows = [r for r in EXACT + SUB if r["현행연혁코드"] == "현행"]
            elif page == 1:
                rows = NOISE
            else:
                rows = EXACT
            body = {"LawSearch": {"totalCnt": str(300 if nw != "3" else len(rows)), "page": str(page), "law": rows}}
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                    "raw_content": json.dumps(body, ensure_ascii=False)}
        if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and params.get("query") in ("자본시장법", "자본시장과 금융투자업에 관한 법률"):
            BaseFake.calls.append((endpoint, dict(params)))
            body = {"LawSearch": {"totalCnt": "1", "page": "1", "law": ABBR}}
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                    "raw_content": json.dumps(body, ensure_ascii=False)}
        return super().get(endpoint, params, response_type)


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", NamedFake)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    BaseFake.calls = []
    BaseFake.fail = {}
    from lexlink.cache import get_cache
    get_cache().invalidate()
    # history rows for the fake housing law (LID filter) come from the base fake's ROWS: extend it
    BASE_ROWS.extend(EXACT + SUB + ABBR + NEARBY + CIVIL)
    server = server_mod.create_server()
    yield lambda name: server._tool_manager.get_tool(name).fn
    for r in EXACT + SUB + ABBR + NEARBY + CIVIL:
        BASE_ROWS.remove(r)


def searches():
    return [p for e, p in BaseFake.calls if e == "/DRF/lawSearch.do" and not p.get("LID")]


# ------------------------------------------------------------------ pure helpers

def test_normalize_law_name():
    assert normalize_law_name("「민법」") == "민법"
    assert normalize_law_name(" 개인정보 보호법 ") == normalize_law_name("개인정보보호법")
    assert normalize_law_name("국민기초생활 보장법") == normalize_law_name("국민기초생활 보장법")
    assert normalize_law_name("가·나법") == normalize_law_name("가ㆍ나법") == normalize_law_name("『가ㆍ나법』")
    assert normalize_law_name("“민법”") == "민법"


def test_select_law_rows_strict_never_contains():
    rows = [{"법령명한글": "공영주택법", "법령ID": "1", "법령구분명": "법률"}]
    assert select_law_rows(rows, "주택법")  # default keeps the old containment fallback
    assert select_law_rows(rows, "주택법", strict=True) == []
    assert law_name_match_kind(rows, "주택법") is None
    abbr = [{"법령명한글": "자본시장과 금융투자업에 관한 법률", "법령약칭명": "자본시장법", "법령ID": "2"}]
    assert law_name_match_kind(abbr, "자본시장법") == "abbreviation"
    assert select_law_rows(abbr, "자본시장법", strict=True)[0]["법령ID"] == "2"


def test_closest_candidates():
    rows = [{"법령명한글": "공영주택법", "법령ID": "1"}, {"법령명한글": "형법", "법령ID": "2"}]
    assert closest_law_candidates(rows, "주택법", 1) == [{"law_name": "공영주택법", "law_id": "1", "law_type": ""}]


# ------------------------------------------------------------------ law_as_of

def test_exact_row_on_page2_is_found_without_extra_search_when_nw3_has_it(tools):
    out = tools("law_as_of")(law_name=HOUSING, as_of="20230101")
    assert out["status"] == "ok" and out["law"]["law_name"] == HOUSING and out["law"]["law_id"] == "001809"
    assert out["name_match"] == "exact"
    s = searches()
    assert [p.get("nw") for p in s] == [None, "3"]  # default page (full, no exact row), then 현행 only


def test_unquoted_and_quoted_names_are_the_same(tools):
    out = tools("law_as_of")(law_name="「주택법」", as_of="20230101")
    assert out["status"] == "ok" and out["law"]["law_id"] == "001809"
    assert all(p["query"] == HOUSING for p in searches())


def test_abbreviation_is_accepted_with_warning(tools):
    out = tools("law_as_of")(law_name="자본시장법", as_of="20250601")
    assert out["status"] == "ok", out
    assert out["law"]["law_id"] == "002222"
    assert out["name_match"] == "exact"
    assert any("약칭" in c for c in out["caveats"]) and out["history_complete"] is True


def test_unknown_name_is_law_not_found_with_candidate(tools):
    out = tools("law_as_of")(law_name="공영주택", as_of="20230101")
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"
    assert out["candidates"] and out["candidates"][0]["law_id"]
    assert "가장 가까운 후보" in out["hints"][0]
    out = tools("law_as_of")(law_name="없는XYZ법", as_of="20230101")
    assert out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND" and out["candidates"] == []


def test_exact_name_search_count_unchanged(tools):
    out = tools("law_as_of")(law_name="테스트법", as_of="20200101")
    assert out["status"] == "ok"
    assert [p.get("nw") for p in searches()] == [None]


# ------------------------------------------------------------------ the other callers

@pytest.mark.parametrize("name,kwargs", [
    ("law_amendment_summary", {"law_name": HOUSING}),
    ("simplify_article", {"law_name": HOUSING, "article": 1}),
    ("chain_amendment_track", {"law_name": HOUSING}),
])
def test_other_tools_resolve_exact_not_containment(tools, name, kwargs):
    out = tools(name)(**kwargs)
    # whatever happens downstream, the resolved law is never 공영주택법
    assert "공영주택법" not in json.dumps(out, ensure_ascii=False)
    assert [p.get("nw") for p in searches()][-1] == "3"


@pytest.mark.parametrize("name", ["law_amendment_summary", "simplify_article"])
def test_other_tools_law_not_found(tools, name):
    kw = {"law_name": "공영주택", **({"article": 1} if name == "simplify_article" else {})}
    out = tools(name)(**kw)
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"


def test_seeded_law_resolves_by_id_without_name_search(tools):
    out = tools("law_amendment_summary")(law_name="민법", date_from="20100101")
    assert out["status"] == "ok" and out["law_id"] == "001706"
    assert searches() == []  # no name search at all, only the LID history query


def test_seeded_name_with_quotes_and_spaces(tools):
    out = tools("law_amendment_summary")(law_name="「 민법 」", date_from="20100101")
    assert out["status"] == "ok" and out["law_id"] == "001706" and searches() == []


def test_law_as_of_keeps_name_search_for_same_name_info(tools):
    out = tools("law_as_of")(law_name="민법", as_of="20230101")
    assert out["status"] == "ok" and out["law"]["law_id"] == "001706" and len(searches()) == 1


def test_cache_miss_for_stale_id_falls_back_to_search(tools):
    # an unknown id for the cached name (history empty) must not end in an error: fall back to the search
    import lexlink.server as sm
    BASE_ROWS[:] = [r for r in BASE_ROWS if r not in CIVIL]
    out = tools("law_amendment_summary")(law_name="민법", date_from="20100101")
    assert out["status"] == "error" and out["reason"] == "LAW_NOT_FOUND"
    assert len(searches()) >= 1
    BASE_ROWS.extend(CIVIL)


# ------------------------------------------------------------------ review follow-ups

class _BodyFake(NamedFake):
    body = None  # raw_content for the name search of "깨진법"

    def get(self, endpoint, params, response_type="JSON"):
        if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and params.get("query") == "깨진법":
            BaseFake.calls.append((endpoint, dict(params)))
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": _BodyFake.body}
        return super().get(endpoint, params, response_type)


@pytest.mark.parametrize("raw", ["{}", '{"LawSearch": {"totalCnt": "3", "law": [{"법령명한글"', "[]"])
@pytest.mark.parametrize("tool,kw", [("law_as_of", {"as_of": "20230101"}), ("law_amendment_summary", {})])
def test_malformed_search_body_is_upstream_failure(monkeypatch, tools, raw, tool, kw):
    monkeypatch.setattr(server_mod, "LawAPIClient", _BodyFake)
    _BodyFake.body = raw
    out = tools(tool)(law_name="깨진법", **kw)
    assert out["status"] == "error" and out.get("reason") != "LAW_NOT_FOUND"
    assert out["error_code"] in ("UPSTREAM_ERROR", "UPSTREAM_HTML_ERROR", "EMPTY_RESPONSE")


def test_valid_empty_body_is_law_not_found(monkeypatch, tools):
    monkeypatch.setattr(server_mod, "LawAPIClient", _BodyFake)
    _BodyFake.body = json.dumps({"LawSearch": {"totalCnt": "0", "page": "1"}})
    out = tools("law_as_of")(law_name="깨진법", as_of="20230101")
    assert out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"


def test_page2_only_when_first_page_full(tools):
    # repealed law, first page not full and no exact row: no page-2 request
    tools("law_as_of")(law_name="공영", as_of="20230101")
    assert all(not (p.get("page") == 2) for p in searches())


def test_alias_is_exact_with_single_caveat(tools):
    out = tools("law_as_of")(law_name="자본시장법", as_of="20250601")
    assert out["name_match"] == "exact"
    assert sum("약칭" in c for c in out["caveats"]) == 1
    assert not any("정확히 일치하지 않아" in c for c in out["caveats"])


def test_hints_offer_id_only_for_id_tools_and_high_similarity(tools):
    out = tools("law_as_of")(law_name="공영주택", as_of="20230101")
    assert any("법령ID 003333" in h and "호출하세요" in h for h in out["hints"]) or \
        not any("호출하세요" in h for h in out["hints"])
    out = tools("law_amendment_summary")(law_name="공영주택")
    assert not any("법령ID" in h and "호출하세요" in h and "공식 명칭" not in h for h in out["hints"])
    assert out["candidates"]


# ------------------------------------------------------------------ legal_resolver strict matching, name_resolved_from

def test_name_resolved_from(tools):
    assert tools("law_as_of")(law_name="주택법", as_of="20230101")["name_resolved_from"] == "official"
    assert tools("law_as_of")(law_name="자본시장법", as_of="20250601")["name_resolved_from"] == "alias"
    assert tools("law_as_of")(law_name="001809", as_of="20230101")["name_resolved_from"] == "id"
    assert tools("law_as_of")(law_name="주택법", as_of="20230101")["name_match"] == "exact"
    assert tools("law_amendment_summary")(law_name="민법", date_from="20100101")["name_resolved_from"] == "official"


_LR_ROW = {"법령명": "주택법", "법령ID": "001809", "조문번호": "0015", "조문제목": "사업계획 승인",
           "조문내용": "제15조(사업계획의 승인) 주택건설사업 승인"}
_LR_NOISE = [_row("000246", "공영주택법", str(1000 + i), "19700101", "19691201", str(1000 + i), "일부개정", "연혁")
             for i in range(20)]
_LR_EXACT = [_row("001809", HOUSING, "7777", "20250101", "20241201", "9", "일부개정", "현행")]


@pytest.mark.parametrize("nw3_has_exact", [True, False])
def test_legal_resolver_uses_exact_row_only(monkeypatch, nw3_has_exact):
    import lexlink.citation as citation_mod
    from test_low_relevance import RelevanceFake, _ai_body

    class F(RelevanceFake):
        def get(self, endpoint, params, response_type="JSON"):
            if endpoint == "/DRF/lawSearch.do" and params.get("target") == "aiSearch":
                return self._ok(_ai_body([_LR_ROW]))
            if (endpoint == "/DRF/lawSearch.do" and params.get("target") == "eflaw"
                    and params.get("query") == HOUSING and not params.get("LID")):
                rows = (_LR_EXACT if nw3_has_exact else []) if params.get("nw") == "3" else _LR_NOISE
                return self._ok(json.dumps({"LawSearch": {"totalCnt": str(len(rows)), "page": "1", "law": rows}},
                                           ensure_ascii=False))
            return super().get(endpoint, params, response_type)

    got = {}

    async def cites(**kw):
        got.update(kw)
        return {"success": True, "citations": []}

    monkeypatch.setattr(citation_mod, "extract_article_citations", cites)
    monkeypatch.setattr(server_mod, "LawAPIClient", F)
    monkeypatch.setenv("OC", "t")
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = server_mod.create_server()._tool_manager.get_tool("legal_resolver").fn(situation="주택 사업계획 승인")
    if nw3_has_exact:
        assert got.get("mst") == "7777"
        assert not any("citations_skipped" in w for w in out.get("warnings", []))
    else:
        assert got.get("mst") is None  # never the 공영주택법 row
        assert any("citations_skipped" in w and "찾지 못해" in w for w in out["warnings"])


# ------------------------------------------------------------------ #81: 법령약칭명 outside the alias table

SEX_OFFICIAL = "성폭력범죄의 처벌 등에 관한 특례법"
SEX = [dict(_row("011111", SEX_OFFICIAL, "8101", "20250101", "20241201", "9201", "일부개정", "현행"),
            법령약칭명="성폭력처벌법")]


class AbbrevFake(NamedFake):
    law_target_body = None   # override for the target=law lookup

    def get(self, endpoint, params, response_type="JSON"):
        q = params.get("query")
        if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and q in ("성폭력처벌법", SEX_OFFICIAL, "없는약칭법"):
            BaseFake.calls.append((endpoint, dict(params)))
            if params.get("target") == "law":
                raw = AbbrevFake.law_target_body or json.dumps(
                    {"LawSearch": {"totalCnt": "1" if q == "성폭력처벌법" else "0", "page": "1",
                                   "law": SEX if q == "성폭력처벌법" else []}}, ensure_ascii=False)
            else:   # target=eflaw ignores 법령약칭명: only the official name finds the law
                rows = SEX if q == SEX_OFFICIAL else []
                raw = json.dumps({"LawSearch": {"totalCnt": str(len(rows)), "page": "1", "law": rows}}, ensure_ascii=False)
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}
        return super().get(endpoint, params, response_type)


@pytest.fixture
def abbrev_tools(monkeypatch, tools):
    from lexlink.resolver import get_resolver
    monkeypatch.setattr(server_mod, "LawAPIClient", AbbrevFake)
    AbbrevFake.law_target_body = None
    # the resolver learns 약칭 from responses (a global): start each test without that learned alias
    monkeypatch.setattr(get_resolver(), "_aliases", {k: v for k, v in get_resolver()._aliases.items()
                                                     if k not in ("성폭력처벌법", "없는약칭법")})
    BASE_ROWS.extend(SEX)
    BODIES[("8101", "20250101")] = {"제2조": "제2조(정의) 이 법에서 \"성폭력범죄\"란 다음 각 호의 어느 하나에 해당하는 죄를 말한다."}
    server = server_mod.create_server()
    yield lambda name: server._tool_manager.get_tool(name).fn
    for r in SEX:
        BASE_ROWS.remove(r)
    BODIES.pop(("8101", "20250101"), None)


def test_registered_abbreviation_outside_alias_table_resolves(abbrev_tools):
    out = abbrev_tools("law_as_of")(law_name="성폭력처벌법", as_of="20250601")
    assert out["status"] == "ok", out
    assert out["law"]["law_name"] == SEX_OFFICIAL and out["name_match"] == "exact"
    assert out["name_resolved_from"] == "abbreviation"
    assert any("법령약칭명" in c for c in out["caveats"])
    s = searches()
    seq = [(p.get("target"), p["query"]) for p in s]
    assert seq.count(("law", "성폭력처벌법")) == 1                       # one extra call (target=law)
    i = seq.index(("law", "성폭력처벌법"))
    assert all(t == "eflaw" and q == "성폭력처벌법" for t, q in seq[:i]) and seq[i + 1] == ("eflaw", SEX_OFFICIAL)


def test_unknown_abbreviation_is_still_law_not_found(abbrev_tools):
    out = abbrev_tools("law_as_of")(law_name="없는약칭법", as_of="20250601")
    assert out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"


@pytest.mark.parametrize("body", ["{}", '{"LawSearch": {"page": "1"}}', '{"LawSearch": '])
def test_malformed_abbreviation_lookup_is_upstream_error(abbrev_tools, body):
    AbbrevFake.law_target_body = body
    out = abbrev_tools("law_as_of")(law_name="없는약칭법", as_of="20250601")
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR" and out.get("reason") != "LAW_NOT_FOUND"


def test_cached_lsabrv_list_is_used_without_a_law_search(abbrev_tools):
    from lexlink.cache import get_cache
    from lexlink.params import map_params_to_upstream
    get_cache().put("lsAbrv", map_params_to_upstream({"oc": "test", "target": "lsAbrv", "type": "JSON"}),
                    {"status": "ok", "raw_content": json.dumps({"LsAbrvSearch": {"totalCnt": "1", "law": [
                        {"법령명한글": SEX_OFFICIAL, "법령약칭명": "성폭력처벌법"}]}}, ensure_ascii=False)})
    out = abbrev_tools("law_as_of")(law_name="성폭력처벌법", as_of="20250601")
    assert out["status"] == "ok" and out["law"]["law_name"] == SEX_OFFICIAL
    assert not any(p.get("target") == "law" for p in searches())


def test_citation_verdicts_accepts_an_abbreviation_outside_the_alias_table(abbrev_tools):
    out = abbrev_tools("citation_verdicts")(citations=[{"law_name": "성폭력처벌법", "article": 2},
                                                       {"law_name": "없는약칭법", "article": 2}],
                                            check_constitutional=False)
    a, b = out["citations"]
    assert a["verdict"] == "verified", a
    assert a["checks"]["law"]["law_name"] == SEX_OFFICIAL and a["checks"]["law"]["name_resolved_from"] == "abbreviation"
    assert b["verdict"] == "not_found" and b["reasons"] == ["law_not_found"]


# ------------------------------------------------------------------ shared 약칭: prefer the current, newest row

OLD_RE = dict(_row("012004", "부동산 거래신고에 관한 법률", "8201", "20060101", "20051201", "9301", "제정", "연혁"),
              법령약칭명="부동산거래신고법")
NEW_RE = dict(_row("012480", "부동산 거래신고 등에 관한 법률", "8202", "20250101", "20241201", "9302", "제정", "현행"),
              법령약칭명="부동산거래신고법")


def test_learned_alias_prefers_current_newest_row():
    from lexlink.resolver import LawNameResolver, abbreviation_row_rank
    r = LawNameResolver()
    r.learn_from_results([OLD_RE, NEW_RE])          # old row first
    assert r.resolve("부동산거래신고법") == NEW_RE["법령명한글"]
    r.learn_from_results([OLD_RE])                  # a later old row does not override
    assert r.resolve("부동산거래신고법") == NEW_RE["법령명한글"]
    r2 = LawNameResolver()
    r2.learn_from_results([NEW_RE, OLD_RE])
    assert r2.resolve("부동산거래신고법") == NEW_RE["법령명한글"]
    r2.learn_from_results([{"법령명한글": "다른법", "법령약칭명": "민법", "현행연혁코드": "현행", "공포일자": "20991231"}])
    assert r2.resolve("민법") == "민법"              # a seed alias is never replaced
    assert abbreviation_row_rank(NEW_RE) < abbreviation_row_rank(OLD_RE)


class SharedAbbrevFake(NamedFake):
    def get(self, endpoint, params, response_type="JSON"):
        q = params.get("query")
        if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and q in ("부동산거래신고법", NEW_RE["법령명한글"]):
            BaseFake.calls.append((endpoint, dict(params)))
            if params.get("target") == "law":
                rows = [OLD_RE, NEW_RE]           # the old (연혁) row comes first
            else:
                rows = [NEW_RE] if q == NEW_RE["법령명한글"] else []
            raw = json.dumps({"LawSearch": {"totalCnt": str(len(rows)), "page": "1", "law": rows}}, ensure_ascii=False)
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}
        return super().get(endpoint, params, response_type)


def test_shared_abbreviation_lookup_prefers_current_row(monkeypatch, tools):
    from lexlink.resolver import get_resolver
    monkeypatch.setattr(server_mod, "LawAPIClient", SharedAbbrevFake)
    monkeypatch.setattr(get_resolver(), "_aliases", {k: v for k, v in get_resolver()._aliases.items()
                                                     if k != "부동산거래신고법"})
    BASE_ROWS.extend([NEW_RE])
    try:
        server = server_mod.create_server()
        out = server._tool_manager.get_tool("law_as_of").fn(law_name="부동산거래신고법", as_of="20250601")
    finally:
        BASE_ROWS.remove(NEW_RE)
    assert out["status"] == "ok", out
    assert out["law"]["law_id"] == "012480" and out["name_resolved_from"] == "abbreviation"


def test_zero_row_search_still_gives_name_candidates(tools):
    # "개인정보법": the name search returns nothing, so candidates come from known names / aliases
    out = tools("law_as_of")(law_name="개인정보법", as_of="20250601")
    assert out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"
    assert out["candidates"] and out["candidates"][0]["law_name"] == "개인정보 보호법"
    assert "가장 가까운 후보" in out["hints"][0]
    assert not any(p.get("target") == "lsAbrv" for _, p in BaseFake.calls)   # no lsAbrv fetch


def test_zero_row_candidates_do_not_depend_on_cache_or_learning(tools):
    # the same name gives the same candidates whether or not lsAbrv is cached or aliases were learned
    from lexlink.cache import get_cache
    from lexlink.params import map_params_to_upstream
    from lexlink.resolver import get_resolver
    cold = {n: tools("law_as_of")(law_name=n, as_of="20250601")["candidates"] for n in ("개인정보법", "노동법", "가족법")}
    get_cache().put("lsAbrv", map_params_to_upstream({"oc": "test", "target": "lsAbrv", "type": "JSON"}),
                    {"status": "ok", "raw_content": json.dumps({"LsAbrvSearch": {"totalCnt": "2", "law": [
                        {"법령명한글": "노동위원회법", "법령약칭명": "노동위법", "법령ID": "001111"},
                        {"법령명한글": "가족관계의 등록 등에 관한 법률", "법령약칭명": "가족법", "법령ID": "010444"}]}},
                        ensure_ascii=False)})
    get_resolver().learn_from_results([{"법령명한글": "개인정보법 시험법", "법령약칭명": "개인정보시험법",
                                        "현행연혁코드": "현행", "공포일자": "20250101"}])
    try:
        warm = {n: tools("law_as_of")(law_name=n, as_of="20250601")["candidates"] for n in ("개인정보법", "노동법")}
    finally:
        get_resolver()._aliases.pop("개인정보시험법", None)
        get_resolver()._aliases.pop("개인정보법 시험법", None)
    assert warm["개인정보법"] == cold["개인정보법"] == [{"law_name": "개인정보 보호법", "law_id": "", "law_type": ""}]
    assert warm["노동법"] == cold["노동법"]


def test_abbreviation_row_rank_orders_current_then_scheduled_then_history():
    from lexlink.resolver import abbreviation_row_rank
    cur = {"현행연혁코드": "현행", "공포일자": "20200101"}
    sched = {"현행연혁코드": "시행예정", "공포일자": "20260101"}
    hist = {"현행연혁코드": "연혁", "공포일자": "20270101"}
    assert sorted([hist, sched, cur], key=abbreviation_row_rank) == [cur, sched, hist]


def test_learning_is_thread_safe():
    import threading
    from lexlink.resolver import LawNameResolver
    r = LawNameResolver()
    rows = [dict(OLD_RE), dict(NEW_RE)]
    ts = [threading.Thread(target=r.learn_from_results, args=(rows if i % 2 else rows[::-1],)) for i in range(16)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert r.resolve("부동산거래신고법") == NEW_RE["법령명한글"]


# ------------------------------------------------------------------ #86: ID-call hint only for the same name; stable name_resolved_from

REFUGEE_DECREE = [_row("011878", "난민법 시행령", "8301", "20250101", "20241201", "9401", "일부개정", "현행", "대통령령")]
PARTS = [_row("013000", "소재ㆍ부품시험법", "8302", "20250101", "20241201", "9402", "일부개정", "현행")]


class SimilarNameFake(NamedFake):
    def get(self, endpoint, params, response_type="JSON"):
        q = params.get("query")
        if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and q in ("민법 시행령", "소재부품시험법"):
            BaseFake.calls.append((endpoint, dict(params)))
            rows = [] if params.get("target") == "law" else (REFUGEE_DECREE if q == "민법 시행령" else PARTS)
            raw = json.dumps({"LawSearch": {"totalCnt": str(len(rows)), "page": "1", "law": rows}}, ensure_ascii=False)
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}
        return super().get(endpoint, params, response_type)


@pytest.fixture
def similar_tools(monkeypatch, tools):
    monkeypatch.setattr(server_mod, "LawAPIClient", SimilarNameFake)
    server = server_mod.create_server()
    return lambda name: server._tool_manager.get_tool(name).fn


def test_containing_name_gets_no_id_call_hint(similar_tools):
    # 민법 시행령 does not exist; 난민법 시행령 only contains the name: show it as a candidate, never "call its ID"
    for tool, kw in (("law_as_of", {"as_of": "20250601"}), ("law_info", {}), ("upcoming_changes", {})):
        out = similar_tools(tool)(law_name="민법 시행령", **kw)
        assert out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND", (tool, out)
        assert out["candidates"] == [{"law_name": "난민법 시행령", "law_id": "011878", "law_type": "대통령령"}]
        assert any(h.startswith("가장 가까운 후보") and "011878" in h for h in out["hints"])
        assert not any("호출하세요" in h and "011878" in h for h in out["hints"]), (tool, out["hints"])


def test_dot_only_difference_keeps_id_call_hint(similar_tools):
    out = similar_tools("law_as_of")(law_name="소재부품시험법", as_of="20250601")
    assert out["reason"] == "LAW_NOT_FOUND" and out["candidates"][0]["law_id"] == "013000"
    assert any("그 법령이 맞으면 법령ID 013000로 호출하세요" in h for h in out["hints"])


def test_same_law_name_spelling():
    from lexlink.article_text import same_law_name_spelling
    assert same_law_name_spelling("개인정보보호법", "개인정보 보호법")          # spacing only
    assert same_law_name_spelling("소재·부품법", "소재ㆍ부품법")              # · vs ㆍ
    assert same_law_name_spelling("소재부품법", "소재ㆍ부품법")               # dot dropped
    assert same_law_name_spelling("「민법」", " 민 법 ")
    assert not same_law_name_spelling("민법 시행령", "난민법 시행령")         # containment
    assert not same_law_name_spelling("민법", "난민법")
    assert not same_law_name_spelling("주택법", "주택법 시행령")              # candidate adds characters
    assert not same_law_name_spelling("", "")


def test_name_resolved_from_does_not_depend_on_learning(abbrev_tools):
    from lexlink.resolver import get_resolver
    cold = abbrev_tools("law_as_of")(law_name="성폭력처벌법", as_of="20250601")
    get_resolver().learn_from_results(SEX)          # the alias is now learned (as after any search)
    assert get_resolver().resolve("성폭력처벌법") == SEX_OFFICIAL
    warm = abbrev_tools("law_as_of")(law_name="성폭력처벌법", as_of="20250601")
    assert cold["status"] == warm["status"] == "ok"
    assert cold["name_resolved_from"] == warm["name_resolved_from"] == "abbreviation"
    assert any("법령약칭명" in c for c in warm["caveats"])
    # a static seed alias stays "alias"
    assert tools_alias_kind(abbrev_tools) == "alias"


def tools_alias_kind(t):
    return t("law_as_of")(law_name="자본시장법", as_of="20250601")["name_resolved_from"]


def test_is_seed_alias():
    from lexlink.resolver import LawNameResolver
    r = LawNameResolver()
    r.learn_from_results([{"법령명한글": "가상의 시험에 관한 법률", "법령약칭명": "가상시험법", "현행연혁코드": "현행"}])
    assert r.resolve("가상시험법") == "가상의 시험에 관한 법률" and not r.is_seed_alias("가상시험법")
    assert r.is_seed_alias("근기법") and r.is_seed_alias("근기법 시행령") and not r.is_seed_alias("없는법")


# ------------------------------------------------------------------ quoting never changes the result; seed targets are real names

@pytest.mark.parametrize("name", ["근기법", "「근기법」", "'근기법'", "“근기법”"])
def test_quoted_seed_alias_resolves_like_unquoted(monkeypatch, tools, name):
    labor = [_row("001872", "근로기준법", "8401", "20250101", "20241201", "9501", "일부개정", "현행")]

    class LaborFake(NamedFake):
        def get(self, endpoint, params, response_type="JSON"):
            if endpoint == "/DRF/lawSearch.do" and not params.get("LID") and params.get("query") in ("근기법", "근로기준법"):
                BaseFake.calls.append((endpoint, dict(params)))
                raw = json.dumps({"LawSearch": {"totalCnt": "1", "page": "1", "law": labor}}, ensure_ascii=False)
                return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}
            return super().get(endpoint, params, response_type)

    monkeypatch.setattr(server_mod, "LawAPIClient", LaborFake)
    BASE_ROWS.extend(labor)
    try:
        out = server_mod.create_server()._tool_manager.get_tool("law_as_of").fn(law_name=name, as_of="20250601")
    finally:
        BASE_ROWS.remove(labor[0])
    assert out["status"] == "ok", out
    assert out["law"]["law_name"] == "근로기준법" and out["name_resolved_from"] == "alias"


# 법령명한글 of every SEED_ALIASES target, each found as an exact current name by lawSearch target=law
# (live check 2026-12-13, sequential calls). A new or changed seed target must be added here only after
# such a check: a stale target (e.g. the former AI기본법 "인공지능산업 육성 및 신뢰 기반 조성 등에 관한 법률")
# silently never resolves.
RECORDED_OFFICIAL_NAMES = {
    "가사소송법", "개인정보 보호법", "건축법", "관세법", "국세기본법", "국토의 계획 및 이용에 관한 법률", "군형법",
    "근로기준법", "대외무역법", "대한민국헌법", "도로교통법", "독점규제 및 공정거래에 관한 법률", "민법", "민사소송법",
    "민사집행법", "법인세법", "병역법", "부동산 가격공시에 관한 법률", "부정경쟁방지 및 영업비밀보호에 관한 법률",
    "산업안전보건법", "상가건물 임대차보호법", "상법", "소득세법", "식품위생법", "약관의 규제에 관한 법률", "약사법",
    "여신전문금융업법", "외국환거래법", "의료법", "인공지능 발전과 신뢰 기반 조성 등에 관한 기본법",
    "자본시장과 금융투자업에 관한 법률", "전기통신사업법", "전자금융거래법", "전자상거래 등에서의 소비자보호에 관한 법률",
    "전자서명법", "정보통신망 이용촉진 및 정보보호 등에 관한 법률", "주택임대차보호법", "중대재해 처벌 등에 관한 법률",
    "특정범죄 가중처벌 등에 관한 법률", "행정소송법", "행정절차법", "형법", "형사소송법", "화학물질관리법",
    "화학물질의 등록 및 평가 등에 관한 법률", "환경정책기본법",
}


def test_every_seed_alias_target_is_a_recorded_official_name():
    from lexlink.resolver import SEED_ALIASES
    stale = sorted({f"{k} -> {v}" for k, v in SEED_ALIASES.items() if v not in RECORDED_OFFICIAL_NAMES})
    assert not stale, f"seed targets not in the recorded official-name list: {stale}"
    assert SEED_ALIASES["AI기본법"] == "인공지능 발전과 신뢰 기반 조성 등에 관한 기본법"


def test_not_in_abbreviation_table_hint_ignores_middle_dot(similar_tools):
    out = similar_tools("law_as_of")(law_name="소재부품시험법", as_of="20250601")
    assert any("법령ID 013000로 호출하세요" in h for h in out["hints"])
    assert not any("약칭표에 없습니다" in h for h in out["hints"])
