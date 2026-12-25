"""citation_verdicts (issue #65): per-citation data verdicts (offline, recorded upstream).

The fixture holds the law.go.kr responses recorded live on 2026-12-13 for the regression set
below (OC never stored; whole-law eflaw bodies trimmed to 기본정보 + 부칙, which is all law_as_of
reads from them). The client replays them by (endpoint, params) and fails on anything else, so a
test also proves which upstream requests a verdict needs.
"""

import gzip
import json
import pathlib
import re

import pytest

import lexlink.server as server_mod
from lexlink import citation_verdicts as cv
from lexlink.cache import get_cache
from lexlink.upstream_count import count_upstream_call

pytestmark = pytest.mark.unit

FIX = pathlib.Path(__file__).parent / "fixtures" / "citation_verdicts_upstream.json.gz"
RECORDED = json.loads(gzip.decompress(FIX.read_bytes()))
TODAY = "20261213"

CITES = [
    {"id": "s1", "law_name": "민법", "article": "839의2", "paragraph": 3, "quoted_numbers": ["3년"]},
    {"id": "s2", "law_name": "민법", "article": 840, "item": 6},
    {"id": "s3", "law_name": "민법", "article": 840, "item": 5, "quoted_numbers": ["5년"]},
    {"id": "s4", "law_name": "민법", "article": 840, "item": 6, "quoted_numbers": ["5년"]},
    {"id": "s5", "law_name": "민법", "article": 1112, "item": 4},
    {"id": "s6", "law_name": "민법", "article": 9999},
    {"id": "s7", "law_name": "근로기준법", "article": 52, "item": 1},
    {"id": "s8", "law_name": "근로기준법", "article": 53, "as_of": "2018-08-01"},
    {"id": "s9", "law_name": "형법", "article": 241, "as_of": "2015-03-01"},
    {"id": "p1", "case_number": "94므1713, 1720", "court": "대법원", "decision_date": "1995. 5. 23.", "judgment_type": "판결"},
    {"id": "p2", "case_number": "2013므2250", "decision_date": "2014-07-17"},
    {"id": "p3", "case_number": "2019므99999"},
]


def _key(endpoint, params):
    return json.dumps([endpoint, {k: str(v) for k, v in sorted(params.items()) if k != "OC"}], ensure_ascii=False)


class ReplayClient:
    calls: list = []
    override = None   # (endpoint, params) -> response or None

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        params = dict(params, type=response_type)
        ReplayClient.calls.append((endpoint, params))
        count_upstream_call()   # as LawAPIClient._get does
        if ReplayClient.override is not None:
            r = ReplayClient.override(endpoint, params)
            if r is not None:
                return r
        k = _key(endpoint, params)
        assert k in RECORDED, f"unrecorded upstream request: {k}"
        return dict(RECORDED[k], request_id="replay")


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", ReplayClient)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    ReplayClient.calls = []
    ReplayClient.override = None
    get_cache().invalidate()
    server = server_mod.create_server()
    return server._tool_manager.get_tool("citation_verdicts").fn


def _by_id(out):
    return {c["id"]: c for c in out["citations"]}


def _korean_keys(o, found=None):
    found = set() if found is None else found
    if isinstance(o, dict):
        for k, v in o.items():
            if re.search("[가-힣]", str(k)):
                found.add(k)
            _korean_keys(v, found)
    elif isinstance(o, list):
        for v in o:
            _korean_keys(v, found)
    return found


# ---- regression set (recorded live 2026-12-13) ----------------------------------------------

UNRECORDED: list = []


def _unrecorded_later_body(endpoint, params):
    # #91: law_as_of now reads whole bodies at later 시행일 of staged MSTs (근로기준법 286771 @20270610,
    # 202870 @20180901/20210701, the 민법 neighbour 265307 @20260101), which the 2026-12-13 recording does
    # not hold; answer them as upstream failures (the diff then stays unchecked, neighbours fall back to JO)
    if endpoint == "/DRF/lawService.do" and not params.get("JO") and _key(endpoint, params) not in RECORDED:
        UNRECORDED.append((params.get("MST"), str(params.get("efYd"))))
        return {"status": "error", "error_code": "UPSTREAM_ERROR", "message": "not recorded"}
    return None


def test_regression_set_verdicts(tool):
    ReplayClient.override = _unrecorded_later_body
    UNRECORDED.clear()
    out = tool(citations=CITES)
    assert out["status"] == "ok" and out["count"] == len(CITES)
    r = _by_id(out)

    # 민법 제839조의2 제3항 quoted "3년": the paragraph says 2년
    # #110: the 헌재 check now also reads phrase-search rows titled for another law. 2016헌마54 (공무원연금법
    # 제46조의4 등; 심판대상조문 quotes 민법 제839조의2, 전문 not served) and 96헌바14 (상속세법 description quoting
    # 민법 제839조의2, 위헌) were needs_review, never adverse for 민법 (recorded 2026-12-15, 주문 section only).
    # #138: 96헌바14 decides 구 상속세법 제29조의2 (other_provision) and 2016헌마54 holds every 판시사항 (소극) on
    # 공무원연금법 only (dropped), so the check is clean
    assert r["s1"]["verdict"] == "mismatch"
    assert r["s1"]["reasons"] == ["number_mismatch"]
    assert r["s1"]["constitutional"]["decision_status"] == "no_adverse_decision_in_searched_set"
    assert r["s1"]["checks"]["numbers"][0]["unit_numbers"] == ["2년"]
    assert "2년을 경과한 때에는 소멸한다" in r["s1"]["source_text"]
    assert r["s1"]["source_url"].startswith("https://www.law.go.kr/%EB%B2%95%EB%A0%B9/")

    # 민법 제840조 제6호
    assert r["s2"]["verdict"] == "verified" and r["s2"]["reasons"] == []
    assert r["s2"]["source_text"].startswith("6. 기타 혼인을 계속하기 어려운 중대한 사유")

    # "5년" against 제5호 (3년) is a mismatch; against 제6호 (no number at all) it is not in the unit:
    # not proven wrong, not verified either -> ambiguous
    assert r["s3"]["verdict"] == "mismatch" and r["s3"]["checks"]["numbers"][0]["unit_numbers"] == ["3년"]
    assert r["s4"]["verdict"] == "ambiguous" and r["s4"]["reasons"] == ["number_not_in_unit"]

    # 민법 제1112조 제4호: deleted 2024-09-20 (the 2020헌가4 decision predates that amendment)
    assert r["s5"]["verdict"] == "deleted" and "deleted" in r["s5"]["reasons"]
    assert r["s5"]["checks"]["unit"]["deleted_on"] == "2024-09-20"
    assert r["s5"]["constitutional"]["adverse_decisions"][0]["case_number"] == "2020헌가4"
    assert r["s5"]["constitutional"]["applies"] is False

    # nonexistent article
    assert r["s6"]["verdict"] == "not_found" and r["s6"]["reasons"] == ["article_not_found"]

    # 근로기준법 제52조 제1호 without 항: 제1호 exists under two 항
    assert r["s7"]["verdict"] == "ambiguous" and "unit_ambiguous" in r["s7"]["reasons"]
    # the current 근로기준법 revision has several 시행일 and its 부칙 never names 제52조, but (#91) that is
    # not proof: the later 시행일 20270610 could not be compared (unrecorded body, answered as an upstream
    # failure above) -> still "staged"
    st7 = r["s7"]["checks"]["staged"]
    assert st7["law_level"] is True and st7["article"] is False and st7["found"] is False
    assert st7["scan_complete"] is True and st7["possible"] is True and st7["unresolved_scopes_count"] == 0
    assert st7["effective_date_diff"]["later_dates"] == ["20270610"]
    assert st7["effective_date_diff"]["errors"] == [{"date": "20270610", "reason": "UPSTREAM_ERROR"}]
    assert st7["diff_clear"] is False
    assert "staged" in r["s7"]["reasons"] and "staged_law_level_only" not in r["s7"]["reasons"]
    assert "note" not in st7
    assert len(r["s7"]["checks"]["unit"]["candidate_paragraphs"]) == 2

    # 근로기준법 제53조 on 2018-08-01: 부칙 sets 제53조제3항 to 2021-07-01
    assert r["s8"]["verdict"] == "verified" and "staged" in r["s8"]["reasons"]
    assert r["s8"]["checks"]["staged"]["article"] is True and r["s8"]["checks"]["staged"]["law_level"] is True
    assert "20210701" in r["s8"]["checks"]["staged"]["later_dates"]
    assert r["s8"]["as_of"] == "20180801"

    # 형법 제241조 on 2015-03-01: 2009헌바17 (2015-02-26) 위헌 on the text then in force
    assert r["s9"]["verdict"] == "unconstitutional"
    assert any(a["case_number"] == "2009헌바17" and a["applies_to_cited_text"]
               for a in r["s9"]["constitutional"]["adverse_decisions"])

    # 94므1713, 1720: overruled by 2013므2250; the cited court/date/type all match
    p1 = r["p1"]
    assert p1["verdict"] == "overruled" and p1["reasons"] == ["overruled"]
    assert p1["hit"] == {"case_number": "94므1713", "court": "대법원", "decision_date": "19950523",
                         "judgment_type": "판결", "precedent_id": "111970",
                         "case_name": "이혼및재산분할·이혼및위자료등(반소)"}
    assert p1["overruled"]["overruled_by"]["case_number"] == "2013므2250"
    assert p1["overruled"]["evidence"]["quote"].endswith("(변경)")
    assert p1["checks"]["joined_case_numbers"] == ["94므1720"]
    assert p1["source_url"] == "https://www.law.go.kr/LSW/precInfoP.do?precSeq=111970"

    # wrong decision date
    assert r["p2"]["verdict"] == "mismatch" and r["p2"]["reasons"] == ["date_mismatch"]
    assert r["p2"]["checks"]["decision_date"] == {"quoted": "20140717", "actual": "20140716", "match": False}

    # nonexistent case number
    assert r["p3"]["verdict"] == "not_found" and r["p3"]["reasons"] == ["case_not_found"]

    assert out["by_verdict"] == {"mismatch": 3, "verified": 2, "deleted": 1, "not_found": 2, "ambiguous": 2,
                                 "unconstitutional": 1, "overruled": 1}
    assert sorted(UNRECORDED) == [("202870", "20180901"), ("202870", "20210701"), ("265307", "20260101"),
                                  ("286771", "20270610")]
    assert out["upstream_calls"] == len(ReplayClient.calls) == len(RECORDED) + len(UNRECORDED)
    assert not _korean_keys(out)


def test_cache_and_dedupe(tool):
    tool(citations=CITES[:2])
    n_first = len(ReplayClient.calls)
    out = tool(citations=CITES[:2] + CITES[:2])     # repeated: everything is cached / memoized
    assert out["upstream_calls"] == 0 and len(ReplayClient.calls) == n_first
    assert [c["verdict"] for c in out["citations"]] == ["mismatch", "verified"] * 2


@pytest.mark.parametrize("only_other,codes", [
    (True, ["constitutional_incomplete", "constitutional_incomplete_other_titles"]),
    (False, ["constitutional_incomplete"]),
])
def test_incomplete_other_titles_reason(only_other, codes):
    """#110: when every unread 헌재 candidate is titled for another law, a distinct reason sits next to
    constitutional_incomplete; ambiguous (the verdict input) does not change."""
    cr = {"status": "ok", "decision_status": "incomplete_search", "adverse_decisions": [], "needs_review_decisions": [],
          "searched_scope": {"incomplete_only_other_titles": only_other}, "statement": "x"}
    out = cv._summarize_constitutional(cr, {}, None, "20261213", "형법")
    assert out["ambiguous"] is True and out["reason_codes"] == codes


def test_same_article_fetched_once_for_several_units(tool):
    out = tool(citations=[CITES[1], CITES[2], CITES[3]], check_constitutional=False)
    bodies = [p for e, p in ReplayClient.calls if e == "/DRF/lawService.do" and p.get("JO") == "084000"]
    assert len(bodies) == 1
    assert [c["verdict"] for c in out["citations"]] == ["verified", "mismatch", "ambiguous"]


# ---- failures are never not_found -----------------------------------------------------------

def test_precedent_upstream_error_is_unverifiable(tool):
    ReplayClient.override = lambda e, p: ({"status": "error", "error_code": "UPSTREAM_ERROR", "message": "x",
                                           "upstream_status": 500} if p.get("nb") else None)
    out = tool(citations=[CITES[11]])
    c = out["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error"


def test_timeout_and_rate_limit(tool):
    ReplayClient.override = lambda e, p: ({"status": "error", "error_code": "TIMEOUT", "message": "t"}
                                          if p.get("query") == "민법" else None)
    out = tool(citations=[CITES[1]])
    assert out["citations"][0]["unverifiable"]["reason"] == "timeout"

    get_cache().invalidate()
    ReplayClient.calls = []
    ReplayClient.override = lambda e, p: ({"status": "error", "error_code": "UPSTREAM_ERROR", "message": "429",
                                           "upstream_status": 429} if p.get("query") == "민법" else None)
    out = tool(citations=[CITES[1], CITES[6], CITES[11]])
    vs = [(c["verdict"], c.get("unverifiable", {}).get("reason")) for c in out["citations"]]
    # precedents run first (phase 1), so the case lookup is done before the statute hits the 429
    assert vs == [("unverifiable", "rate_limited")] * 2 + [("not_found", None)]
    assert out["status"] == "ok"          # a 429 never fails the whole call
    assert out["rate_limited"] is True
    assert len(ReplayClient.calls) == 2   # nb lookup + the 429; nothing else is sent after the 429


def test_unknown_law_is_not_found(tool):
    ReplayClient.override = lambda e, p: ({"status": "ok", "raw_content": json.dumps(
        {"LawSearch": {"totalCnt": "0", "page": "1"}}, ensure_ascii=False)} if e == "/DRF/lawSearch.do" else None)
    out = tool(citations=[{"law_name": "없는법률이름법", "article": 1}], check_constitutional=False)
    assert out["citations"][0]["verdict"] == "not_found" and out["citations"][0]["reasons"] == ["law_not_found"]


# ---- input --------------------------------------------------------------------------------

def test_input_validation(tool):
    out = tool(citations=[{"law_name": "민법", "article": "제몇조"}, {"foo": 1},
                          {"case_number": "2015헌바1"}])
    assert [c["verdict"] for c in out["citations"]] == ["unverifiable"] * 3
    assert [c["unverifiable"]["reason"] for c in out["citations"]] == ["unsupported"] * 3
    assert ReplayClient.calls == []
    too_many = tool(citations=[CITES[1]] * (cv.MAX_CITATIONS + 1))
    assert too_many["status"] == "error" and too_many["error_code"] == "VALIDATION_ERROR"
    assert tool()["error_code"] == "VALIDATION_ERROR"
    assert tool(citations=[CITES[1]], as_of="2016-02-31")["error_code"] == "VALIDATION_ERROR"


def test_text_input_extracts_citations(tool):
    text = ("원고는 「민법」 제839조의2 제3항을 들었고, 같은 법 제840조 제6호도 들었다. 민법 제840조 제6호와 "
            "대법원 1995. 5. 23. 선고 94므1713, 1720 판결을 보라.")
    out = tool(text=text, check_constitutional=False, check_overruling=False)
    got = [(c["kind"], c["input"]) for c in out["citations"]]
    assert got == [
        ("statute", {"law_name": "민법", "article": "제839조의2", "unit": "제3항"}),
        ("statute", {"law_name": "민법", "article": "제840조", "unit": "제6호"}),
        ("precedent", {"case_number": "94므1713, 1720", "court": "대법원", "decision_date": "19950523",
                       "judgment_type": "판결"}),
    ]
    assert out["extracted_from_text"] == 3
    assert all(c["extracted_from_text"] for c in out["citations"])
    assert [c["verdict"] for c in out["citations"]] == ["verified", "verified", "verified"]


# ---- numbers --------------------------------------------------------------------------------

@pytest.mark.parametrize("a,b", [
    ("2년", "이년"), ("20분의 1", "1/20"), ("100분의 5", "5%"), ("１,０００만원", "1천만원"),
    ("12시간", "십이시간"), ("3년 이상", "3년"),
])
def test_number_normalization_equivalences(a, b):
    na, nb = cv.normalize_quoted_number(a), cv.normalize_quoted_number(b)
    assert na and nb and (na["value"], na["unit"]) == (nb["value"], nb["unit"])


def test_numbers_compared_with_cited_unit_only():
    text = "③제1항의 재산분할청구권은 이혼한 날부터 2년을 경과한 때에는 소멸한다. <개정 2012.2.10>"
    assert [n["status"] for n in cv.compare_numbers(["2년", "이년", "3년", "5명", "x"], text)] == \
        ["match", "match", "mismatch", "not_in_unit", "unparsed"]
    # dates, amendment tags and 제N조/항/호 references are not quantities
    noisy = "제53조제3항은 2021년 7월 1일부터 시행한다 [시행일: 2021. 7. 1.] 1주 간에 12시간"
    assert {(q["value"], q["unit"]) for q in cv.extract_quantities(noisy)} == {("1", "week"), ("12", "hour")}
    assert cv.extract_quantities("1. 피상속인의 직계비속은 그 법정상속분의 2분의 1") == \
        [{"value": "1/2", "unit": "ratio", "text": "2분의 1"}]
    # Hangul words that start with a numeral syllable are not numbers
    assert cv.extract_quantities("이혼한 사인 구분 일부") == []


def test_unit_lookup_ambiguity_and_unnumbered_paragraph():
    art = {"text": "제1조(x)", "paragraphs": [
        {"label": "제1항", "text": "①", "items": [{"label": "제1호", "text": "1. a", "subitems": []}]},
        {"label": "제2항", "text": "②", "items": [{"label": "제1호", "text": "1. b", "subitems": []}]}]}
    assert cv.locate_unit(art, None, "000100", None)["state"] == "ambiguous"
    assert cv.locate_unit(art, "000200", "000100", None)["text"] == "1. b"
    assert cv.locate_unit(art, "000300", None, None)["state"] == "missing"
    single = {"text": "제750조(x) 본문", "paragraphs": [{"label": None, "text": "", "items": []}]}
    assert cv.locate_unit(single, "000100", None, None)["state"] == "ok"


def test_court_and_date_normalization():
    assert cv.norm_court("서울고법") == "서울고등법원" and cv.norm_court("대법") == "대법원"
    assert cv.norm_date("1995. 5. 23.") == cv.norm_date("1995-05-23") == "19950523"
    assert cv.norm_article("제839조의2") == (839, 2) and cv.norm_article("839-2") == (839, 2)


def _as_of(mst_dates, found=False, complete=True, reason=None, truncated=False):
    pe = {"possible": len(mst_dates) > 1 or found, "mst_effective_dates": mst_dates,
          "article_scan": {"checked": True, "article_staged_enforcement_found": found, "matches": [],
                           "scan_complete": complete}}
    r = {"partial_effect": pe, "reason": reason}
    if truncated:
        r["truncated_fields"] = ["partial_effect.article_scan.matches[2:]"]
    return r


@pytest.mark.parametrize("r,article,law_level,complete", [
    (_as_of(["20180320", "20180701"]), False, True, True),                  # law-level only
    (_as_of(["20180320", "20180701"], complete=False), False, True, False),  # law_as_of: scan incomplete
    (_as_of(["20180320"], found=True), True, False, True),
    (_as_of(["a", "b"], truncated=True), False, True, False),               # SLIM cut the matches
    (_as_of(["a"], reason="ARTICLE_STAGED_DATE_UNRESOLVED", complete=False), True, False, False),
    ({"partial_effect": {"mst_effective_dates": ["a", "b"], "article_scan": {}}}, False, True, False),  # field absent
])
def test_staged_checks(r, article, law_level, complete):
    v = cv.staged_checks(r)
    assert (v["article"], v["law_level"], v["scan_complete"]) == (article, law_level, complete)



# ---- review fixes (adversarial review 2026-12-13): stubbed upstream ---------------------------

def _body(name, unit):
    data = {"법령": {"기본정보": {"법령명_한글": name}, "조문": {"조문단위": [unit]}}}
    return {"status": "ok", "raw_content": json.dumps(data, ensure_ascii=False)}


def _unit(num, title, text, items=None, paragraphs=None):
    u = {"조문번호": str(num), "조문여부": "조문", "조문제목": title, "조문내용": text}
    if paragraphs is not None:
        u["항"] = paragraphs
    elif items is not None:
        u["항"] = {"호": [{"호번호": f"{i + 1}.", "호내용": t} for i, t in enumerate(items)]}
    return u


def _ok(name, name_match="exact", **extra):
    r = {"status": "ok", "law": {"law_name": name, "law_id": "000001"}, "name_match": name_match, "in_force": True,
         "version": {"mst": "1", "effective_date": "20260101"}, "article": {"label": "x"},
         "partial_effect": {"mst_effective_dates": ["20260101"],
                            "article_scan": {"checked": True, "article_staged_enforcement_found": False,
                                             "matches": [], "scan_complete": True}}}
    r.update(extra)
    return r


NO_CC = {"status": "ok", "decision_status": "no_adverse_decision_in_searched_set", "adverse_decisions": []}


def _run(citations, as_of_result, body=None, cc=NO_CC, prec_rows=None, prec_st=None, text=None, **kw):
    calls = {"cc": 0, "prec_status": 0}

    def cc_fn(*a):
        calls["cc"] += 1
        return cc(*a) if callable(cc) else cc

    def st_fn(pid):
        calls["prec_status"] += 1
        return prec_st or {"status": "ok", "overruling_status": "no_overruling_found_in_searched_set"}

    out = cv.run_citation_verdicts(
        citations=citations, text=text, as_of=None, today=TODAY,
        law_as_of=lambda who, d, art: as_of_result(who) if callable(as_of_result) else as_of_result,
        fetch_article_body=lambda mst, eff, jo: body(jo) if callable(body) else body,
        prec_lookup=lambda form: {"status": "ok", "rows": prec_rows or []},
        prec_body=lambda pid: {"status": "error", "error_code": "NOT_FOUND"},
        prec_status=st_fn, constitutional_check=cc_fn,
        resolve_alias=lambda n: {"근기법": "근로기준법"}.get(n, n), **kw)
    return out, calls


MINBEOP_840 = _body("민법", _unit(840, "재판상 이혼원인", "제840조(재판상 이혼원인) 부부의 일방은 ... <개정 1990.1.13>",
                                 items=["1. 배우자에 부정한 행위가 있었을 때", "5. 배우자의 생사가 3년 이상 분명하지 아니한 때"]))


def test_m1_partial_name_match_is_never_verified():
    body = _body("난민법 시행령", _unit(1, "목적", "제1조(목적) 이 영은 ..."))
    out, calls = _run([{"law_name": "민법 시행령", "article": 1}], _ok("난민법 시행령", name_match="partial"), body)
    c = out["citations"][0]
    assert c["verdict"] == "ambiguous" and "name_partial" in c["reasons"]
    assert calls["cc"] == 0            # no 헌재 search for a law that may be the wrong one
    # since #78 law_as_of resolves names strictly, so ARTICLE_NOT_FOUND names the cited law
    nf = {"status": "error", "error_code": "ARTICLE_NOT_FOUND", "law_name": "상법",
          "version": {"mst": "9", "effective_date": "20200101"}}
    out, _ = _run([{"law_name": "상법", "article": 9999}], nf, _body("상법", {}))
    assert out["citations"][0]["verdict"] == "not_found"
    # a deleted unit of a partially matched law is not reported as deleted either
    body = _body("가축보호법", _unit(15, "x", "제15조(x)", items=["1. 삭제 <2020.1.1>"]))
    out, _ = _run([{"law_name": "보호법", "article": 15, "item": 1}], _ok("가축보호법", name_match="partial"), body)
    assert out["citations"][0]["verdict"] == "ambiguous"
    # a registered abbreviation is fine (law_as_of: exact, name_resolved_from alias)
    body = _body("근로기준법", _unit(2, "정의", "제2조(정의) ..."))
    out, _ = _run([{"law_name": "근기법", "article": 2}], _ok("근로기준법", name_resolved_from="alias"), body)
    assert out["citations"][0]["verdict"] == "verified"
    # law_id with a different law_name: law_name_mismatch
    out, _ = _run([{"law_id": "1", "law_name": "형법", "article": 840}], _ok("민법"), MINBEOP_840)
    assert out["citations"][0]["verdict"] == "mismatch" and "law_name_mismatch" in out["citations"][0]["reasons"]


def test_m1_text_extraction_requires_known_or_bracketed_names():
    known = {"민법", "개인정보 보호법", "근로기준법"}
    got = cv.extract_citations_from_text(
        "개인정보 보호법 제15조, 동물 보호법 제1조, 「동물보호법」 제2조, 구 민법 제840조, 같은 법 제3조, 민법 제750조",
        known)
    assert [(c["law_name"], c["article"]) for c in got if c["kind"] == "statute"] == [
        ("개인정보 보호법", "15"), ("동물보호법", "2"), ("민법", "750")]
    p = cv.extract_citations_from_text("대법원 2014. 7. 16. 선고 2013므2250 전원합의체 판결", known)
    assert p[0]["judgment_type"] == "전원합의체 판결" and p[0]["court"] == "대법원"


def test_m2_m3_quoted_numbers():
    body = _body("민법", _unit(1, "x", "제1조(x) 3년 이내에 15일 동안"))
    days = _body("민법", _unit(2, "y", "제2조(y) 15일 동안"))
    out, _ = _run([{"law_name": "민법", "article": 1, "quoted_numbers": ["3개월"]},
                   {"law_name": "민법", "article": 2, "quoted_numbers": ["15개월"]},
                   {"law_name": "민법", "article": 1, "quoted_numbers": ["석 달"]},
                   {"law_name": "민법", "article": 1, "quoted_numbers": ["삼년", "15일"]}], _ok("민법"),
                  lambda jo: days if jo == "000200" else body)
    v = [(c["verdict"], c["reasons"]) for c in out["citations"]]
    # 3개월 vs 3년 (= 36개월): same kind, other value; 15개월 vs 15일: not in the unit (ambiguous)
    assert v == [("mismatch", ["number_mismatch"]), ("ambiguous", ["number_not_in_unit"]),
                 ("ambiguous", ["number_unparsed"]), ("verified", [])]


def test_m4_malformed_bodies_are_upstream_errors():
    nf = {"status": "error", "error_code": "ARTICLE_NOT_FOUND", "law_name": "민법",
          "version": {"mst": "9", "effective_date": "20200101"}}
    for raw in ("{}", "", '"x"', '{"법령": {"기본정보": '):
        out, _ = _run([{"law_name": "민법", "article": 9999}], nf, {"status": "ok", "raw_content": raw})
        c = out["citations"][0]
        assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error", raw
    out, _ = _run([{"law_name": "민법", "article": 9999}], nf, _body("민법", {}))
    assert out["citations"][0]["verdict"] == "not_found"
    # law not found only from the specific LAW_NOT_FOUND condition
    lnf = {"status": "error", "error_code": "VALIDATION_ERROR", "message": "x", "reason": "LAW_NOT_FOUND"}
    assert _run([{"law_name": "없는법", "article": 1}], lnf)[0]["citations"][0]["verdict"] == "not_found"
    # inputs are validated first, so any other VALIDATION_ERROR (e.g. a JSON/ValueError) is upstream
    other = {"status": "error", "error_code": "VALIDATION_ERROR", "message": "x"}
    c = _run([{"law_name": "민법", "article": 1}], other)[0]["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error"
    internal = {"status": "error", "error_code": "INTERNAL_ERROR", "message": "x"}
    c = _run([{"law_name": "민법", "article": 1}], internal)[0]["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error"
    # article present in law_as_of but its body does not parse
    c = _run([{"law_name": "민법", "article": 1}], _ok("민법"), {"status": "ok", "raw_content": "{}"})[0]["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error"


@pytest.mark.parametrize("raw", ["{}", '{"PrecSearch": {"page": "1"}}', '"x"', '{"PrecSearch": "x"}', '{"PrecSearch": {'])
def test_m4_prec_index_body_without_totalcnt(tool, raw):
    ReplayClient.override = lambda e, p: {"status": "ok", "raw_content": raw} if p.get("nb") else None
    c = tool(citations=[{"case_number": "2019므99999"}])["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error"


@pytest.mark.parametrize("raw", ["{}", '{"LawSearch": {"page": "1"}}', '{"LawSearch": '])
def test_m4_law_search_body_malformed_is_not_law_not_found(tool, raw):
    ReplayClient.override = lambda e, p: {"status": "ok", "raw_content": raw} if e == "/DRF/lawSearch.do" else None
    c = tool(citations=[{"law_name": "민법", "article": 840}], check_constitutional=False)["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "upstream_error"


def test_m5_before_earliest_available_version_is_not_provided():
    r = _ok("민법", in_force=False, reason="BEFORE_EARLIEST_AVAILABLE_VERSION")
    c = _run([{"law_name": "민법", "article": 1}], r)[0]["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "not_provided"
    r = _ok("민법", in_force=False, reason="BEFORE_FIRST_ENFORCEMENT")
    assert _run([{"law_name": "민법", "article": 1}], r)[0]["citations"][0]["verdict"] == "not_found"


def test_m6_failed_or_inconclusive_checks_are_never_verified():
    cit = [{"law_name": "민법", "article": 840, "item": 1}, {"law_name": "민법", "article": 841}]
    two = lambda jo: MINBEOP_840 if jo == "084000" else _body("민법", _unit(841, "y", "제841조(y) 본문"))
    out, calls = _run(cit, _ok("민법"), two, cc={"status": "error", "error_code": "TIMEOUT", "message": "t"})
    assert [(c["verdict"], c["unverifiable"]["reason"]) for c in out["citations"]] == [("unverifiable", "timeout")] * 2
    assert "constitutional_unchecked" in out["citations"][0]["reasons"]
    assert calls["cc"] == 1            # the second check is skipped after a 헌재 timeout
    out, _ = _run(cit[:1], _ok("민법"), MINBEOP_840,
                  cc={"status": "error", "error_code": "UPSTREAM_ERROR", "upstream_status": 500, "message": "x"})
    assert out["citations"][0]["unverifiable"]["reason"] == "upstream_error"
    for status in ("needs_review", "incomplete_search"):
        out, _ = _run(cit[:1], _ok("민법"), MINBEOP_840, cc={**NO_CC, "decision_status": status})
        assert out["citations"][0]["verdict"] == "ambiguous", status
    # a stronger finding is kept when the check fails
    out, _ = _run([{"law_name": "민법", "article": 840, "item": 2, "quoted_numbers": ["5년"]}], _ok("민법"), MINBEOP_840,
                  cc={"status": "error", "error_code": "TIMEOUT"})
    assert out["citations"][0]["verdict"] == "mismatch"
    # precedents
    rows = [{"사건번호": "94므1713", "법원명": "대법원", "선고일자": "1995.05.23", "판례일련번호": "1", "판결유형": "판결"}]
    for st, want in ((({"status": "error", "error_code": "TIMEOUT"}), ("unverifiable", "timeout")),
                     ({"status": "ok", "overruling_status": "possible_overruling_needs_review"}, ("ambiguous", None)),
                     ({"status": "ok", "overruling_status": "incomplete_search"}, ("ambiguous", None))):
        out, _ = _run([{"case_number": "94므1713"}], None, prec_rows=rows, prec_st=st)
        c = out["citations"][0]
        assert (c["verdict"], (c.get("unverifiable") or {}).get("reason")) == want


def test_m7_constitutional_decision_and_amendment_tags():
    adverse = {"status": "ok", "decision_status": "adverse_decision_found",
               "adverse_decisions": [{"case_number": "2020헌가4", "decision_date": "20240425", "outcome": "헌법불합치"}]}
    body = _body("민법", _unit(1112, "유류분", "제1112조(유류분) 상속인의 유류분은 다음 각 호에 의한다. <개정 2024.9.20>",
                              items=["1. 직계비속은 그 법정상속분의 2분의 1", "4. 삭제<2024.9.20>"]))
    # sibling unit amended after the decision: cannot tell whether 제1호 was cured
    out, _ = _run([{"law_name": "민법", "article": 1112, "item": 1}], _ok("민법"), body, cc=adverse)
    c = out["citations"][0]
    assert c["verdict"] == "ambiguous" and "constitutional_decision_before_amendment" in c["reasons"]
    # the cited unit itself carries the later tag: excluded (and deleted)
    out, _ = _run([{"law_name": "민법", "article": 1112, "item": 2}], _ok("민법"), body, cc=adverse)
    assert out["citations"][0]["verdict"] == "deleted"
    # no later tag: applies; 헌법불합치 has its own reason code
    body2 = _body("민법", _unit(1112, "유류분", "제1112조(유류분) 상속인의 유류분은 ...", items=["1. 2분의 1"]))
    c = _run([{"law_name": "민법", "article": 1112, "item": 1}], _ok("민법"), body2, cc=adverse)[0]["citations"][0]
    assert c["verdict"] == "unconstitutional" and "constitutional_nonconformity" in c["reasons"]
    # a penal 위헌 decision after as_of is retroactive: not verified
    penal = _body("형법", _unit(241, "간통", "제241조(간통) ① 배우자있는 자가 간통한 때에는 2년 이하의 징역에 처한다."))
    later = {**adverse, "adverse_decisions": [{"case_number": "2009헌바17", "decision_date": "20150226", "outcome": "위헌"}]}
    c = _run([{"law_name": "형법", "article": 241, "as_of": "2010-01-01"}], _ok("형법"), penal, cc=later)[0]["citations"][0]
    assert c["verdict"] == "ambiguous" and "constitutional_penal_retroactive" in c["reasons"]


def test_limited_holding_outcomes_107():
    """#107: law_constitutional_check now reports 한정위헌 for "…에 적용하는 한 헌법에 위반된다"."""
    body = _body("합성법", _unit(10, "합성", "제10조(합성) 누구든지 해가 진 후에는 시위를 하여서는 아니 된다."))
    limited = {"status": "ok", "decision_status": "adverse_decision_found",
               "adverse_decisions": [{"case_number": "2099헌가2", "decision_date": "20200327", "outcome": "한정위헌"}]}
    c = _run([{"law_name": "합성법", "article": 10}], _ok("합성법"), body, cc=limited)[0]["citations"][0]
    assert c["verdict"] == "unconstitutional" and "constitutional_limited" in c["reasons"]
    assert "constitutional_nonconformity" not in c["reasons"]
    # a 한정합헌 label next to a plain 위헌 is not a limited holding
    mixed = {**limited, "adverse_decisions": [{**limited["adverse_decisions"][0], "outcome": "한정합헌/위헌"}]}
    c = _run([{"law_name": "합성법", "article": 10}], _ok("합성법"), body, cc=mixed)[0]["citations"][0]
    assert c["verdict"] == "unconstitutional" and "constitutional_limited" not in c["reasons"]
    # a wrong quoted number is not hidden by a 한정위헌-only result: the verdict keeps the #65 ranking
    # (unconstitutional above mismatch) and the reasons carry both codes
    body2 = _body("합성법", _unit(10, "합성", "제10조(합성) 해가 진 후 2시간 동안은 시위를 하여서는 아니 된다."))
    c = _run([{"law_name": "합성법", "article": 10, "quoted_numbers": ["3시간"]}], _ok("합성법"), body2,
             cc=limited)[0]["citations"][0]
    assert c["verdict"] == "unconstitutional"
    assert {"number_mismatch", "constitutional_limited", "unconstitutional"} <= set(c["reasons"])
    assert c["constitutional"]["adverse_decisions"][0]["limited_only"] is None   # not given by this fake check


def test_review_decisions_are_consulted_when_adverse_does_not_apply_107():
    """An adverse decision after as_of (not penal) plus a needs_review 위헌 before as_of: ambiguous, not verified."""
    body = _body("합성법", _unit(10, "합성", "제10조(합성) 누구든지 해가 진 후에는 시위를 하여서는 아니 된다."))
    cc = {"status": "ok", "decision_status": "adverse_decision_found",
          "adverse_decisions": [{"case_number": "2099헌가2", "decision_date": "20991231", "outcome": "헌법불합치"}],
          "needs_review_decisions": [{"case_number": "2001헌가1", "decision_date": "20010101", "outcome": "위헌",
                                      "needs_review": True}]}
    c = _run([{"law_name": "합성법", "article": 10}], _ok("합성법"), body, cc=cc)[0]["citations"][0]
    assert c["verdict"] == "ambiguous" and "constitutional_needs_review" in c["reasons"]
    # a review decision after as_of alone does not change a verified citation
    cc2 = {**cc, "needs_review_decisions": [{**cc["needs_review_decisions"][0], "decision_date": "20991230"}]}
    c = _run([{"law_name": "합성법", "article": 10}], _ok("합성법"), body, cc=cc2)[0]["citations"][0]
    assert c["verdict"] == "verified"


def test_m8_dashed_index_rows():
    rows = [{"사건번호": "서울중앙지방법원-2020-가합-1757", "법원명": "", "선고일자": "2023.11.23", "판례일련번호": "350134",
             "판결유형": "", "데이터출처명": "국세법령정보시스템"}]
    out, calls = _run([{"case_number": "2020가합1757", "court": "서울중앙지법", "judgment_type": "판결"}], None, prec_rows=rows)
    c = out["citations"][0]
    assert c["verdict"] == "verified" and c["hit"]["court"] == "서울중앙지방법원"
    assert c["overruled"]["status"] == "not_applicable" and calls["prec_status"] == 0
    assert "type_not_provided" in c["reasons"]
    out, _ = _run([{"case_number": "2020가합1757"}], None, prec_rows=[{"사건번호": "??", "판례일련번호": "1"}])
    assert out["citations"][0]["verdict"] == "unverifiable"


@pytest.mark.parametrize("quoted,actual,ok", [
    ("판결", "판결", True), ("판결", "전원합의체 판결", True), ("전원합의체 판결", "전원합의체 판결", True),
    ("전원합의체 판결", "판결", False), ("결정", "판결 : 확정", False), ("판결", "판결 : 항소", True),
    ("명령", "결정", False),
])
def test_m9_judgment_type(quoted, actual, ok):
    rows = [{"사건번호": "2013므2250", "법원명": "대법원", "선고일자": "2014.07.16", "판례일련번호": "1", "판결유형": actual}]
    c = _run([{"case_number": "2013므2250", "judgment_type": quoted}], None, prec_rows=rows)[0]["citations"][0]
    assert c["checks"]["judgment_type"]["match"] is ok
    assert (c["verdict"] == "mismatch") is (not ok)


def test_deleted_article_with_unit_is_deleted_and_budget():
    body = _body("민법", _unit(5, "x", "제5조 삭제 <2020.1.1>"))
    c = _run([{"law_name": "민법", "article": 5, "item": 3}], _ok("민법", article_deleted=True), body)[0]["citations"][0]
    assert c["verdict"] == "deleted" and "unit_not_found" not in c["reasons"]
    ticks = iter([0, 0, 0, 0, 100, 100, 100, 100, 100])
    out, _ = _run([{"law_name": "민법", "article": 840, "item": 1}, {"law_name": "민법", "article": 841}],
                  _ok("민법"), MINBEOP_840, clock=lambda: next(ticks), budget_s=45, check_constitutional=False)
    assert out["citations"][0]["verdict"] == "verified"
    assert out["citations"][1]["reasons"] == ["budget_exhausted"] and out["budget_exhausted"] is True


def test_quantity_word_boundaries():
    assert cv.extract_quantities("1세대 1주택자가 1분기에 2회계연도") == []
    assert cv.normalize_quoted_number("이십일") == {"value": "20", "unit": "day", "text": "이십일"}


# ---- re-review N1 and should-fixes --------------------------------------------------------------

def _nums(quoted, text):
    return [n["status"] for n in cv.compare_numbers(quoted, text)]


def test_n1a_old_statute_months():
    # 민법 제1019조 제1항 (old wording): "3월내"
    t1019 = "①상속인은 상속개시있음을 안 날로부터 3월내에 단순승인이나 한정승인 또는 포기를 할 수 있다."
    assert _nums(["3개월", "3월", "석 달"], t1019) == ["match", "match", "unparsed"]
    assert _nums(["6개월"], t1019) == ["mismatch"]
    # 민법 제841조: "6월, 그 사유있은 날로부터 2년"
    t841 = "부정으로 인한 이혼청구권은 다른 일방이 안 날로부터 6월, 그 사유있은 날로부터 2년을 경과한 때에는 이를 행사하지 못한다."
    assert _nums(["6개월", "2년", "24개월"], t841) == ["match", "match", "match"]
    # a date is not a period
    assert _nums(["7개월"], "2021년 7월 1일부터 시행한다. 매년 3월 31일까지") == ["not_in_unit"]


def test_n1b_unit_followed_by_particles():
    text = "2명의 위원을 두고, 1회의 회의는 1주의 기간 동안, 30일부터 효력이 있다"
    got = {(q["value"], q["unit"]) for q in cv.extract_quantities(text)}
    assert {("2", "person"), ("1", "count"), ("1", "week"), ("30", "day")} <= got
    assert _nums(["2명", "30일", "7일"], text) == ["match", "match", "match"]   # 1주 = 7일


def test_n1c_canonical_units():
    assert _nums(["24개월", "2년"], "2년 이내") == ["match", "match"]
    assert _nums(["12개월"], "1년간") == ["match"]
    assert _nums(["7일", "14일"], "1주 이내") == ["match", "mismatch"]


def test_penalty_phrasing_and_old_law_prefixes():
    for q in ("3년 이하의 징역", "징역 3년", "3년 이하", "3년의"):
        assert cv.normalize_quoted_number(q)["value"] == "3", q
    assert cv.normalize_quoted_number("5년 이상의 징역") == {"value": "5", "unit": "year", "text": "5년 이상의 징역",
                                                       "bound": "ge"}
    assert cv.normalize_quoted_number("100분의 50 이상")["value"] == "1/2"
    assert cv.normalize_quoted_number("12시간")["unit"] == "hour"
    known = {"민법"}
    for t in ("(구) 민법 제840조", "舊 민법 제840조", "구 민법 제840조", "구(舊) 민법 제840조", "（구）민법 제840조"):
        assert cv.extract_citations_from_text(t, known) == [], t
    assert len(cv.extract_citations_from_text("민법 제840조", known)) == 1


def test_en_banc_not_stated_is_info_only():
    rows = [{"사건번호": "2013므2250", "법원명": "대법원", "선고일자": "2014.07.16", "판례일련번호": "1",
             "판결유형": "전원합의체 판결"}]
    c = _run([{"case_number": "2013므2250", "judgment_type": "판결"}], None, prec_rows=rows)[0]["citations"][0]
    assert c["verdict"] == "verified" and c["reasons"] == ["en_banc_not_stated"]


def test_two_phases_precedents_first_and_deferred_checks():
    order = []
    rows = [{"사건번호": "94므1713", "법원명": "대법원", "선고일자": "1995.05.23", "판례일련번호": "1", "판결유형": "판결"}]
    cv.run_citation_verdicts(
        citations=[{"law_name": "민법", "article": 840, "item": 1}, {"case_number": "94므1713"}],
        text=None, as_of=None, today=TODAY,
        law_as_of=lambda *a: order.append("law_as_of") or _ok("민법"),
        fetch_article_body=lambda *a: MINBEOP_840,
        prec_lookup=lambda f: order.append("nb") or {"status": "ok", "rows": rows},
        prec_body=lambda pid: {"status": "error", "error_code": "NOT_FOUND"},
        prec_status=lambda pid: order.append("prec_status") or {"status": "ok", "overruling_status": "x"},
        constitutional_check=lambda *a: order.append("cc") or NO_CC)
    assert order == ["nb", "law_as_of", "cc", "prec_status"]


def test_client_total_deadline_caps_a_trickling_body():
    import time as _t
    import httpx
    from lexlink.client import LawAPIClient
    from lexlink import upstream_count as uc

    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(50):
                _t.sleep(0.02)
                yield b"x"

    def handler(request):
        return httpx.Response(200, stream=Trickle(), request=request)

    c = LawAPIClient(base_url="http://law.test", timeout=60)
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    token = uc.set_deadline(_t.monotonic() + 0.2)
    try:
        t0 = _t.monotonic()
        out = c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")
        assert out["error_code"] == "TIMEOUT" and _t.monotonic() - t0 < 0.6
        out = c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")   # deadline already past
        assert out["error_code"] == "TIMEOUT"
    finally:
        uc.reset_deadline(token)



# ---- re-review 2 (d3980f6): bounds, compound periods, calendar months, hard deadline ---------------

def test_bound_qualifier_is_compared():
    t250 = "①사람을 살해한 자는 사형, 무기 또는 5년 이상의 징역에 처한다."
    t329 = "타인의 재물을 절취한 자는 6년 이하의 징역 또는 1천만원 이하의 벌금에 처한다."
    assert _nums(["5년 이하의 징역", "5년 이상의 징역", "5년", "징역 5년"], t250) == \
        ["bound_mismatch", "match", "match", "match"]
    assert _nums(["6년 이상의 징역", "6년 이하", "1천만원 이하의 벌금"], t329) == ["bound_mismatch", "match", "match"]
    assert _nums(["3년 이상"], "3년의 기간") == ["bound_not_in_unit"]
    assert _nums(["3개월"], "3월내에") == ["match"] and _nums(["3개월 이내"], "3월내에") == ["match"]
    body = _body("형법", _unit(250, "살인", "제250조(살인) ①" + t250[1:]))
    out, _ = _run([{"law_name": "형법", "article": 250, "quoted_numbers": ["5년 이하의 징역"]},
                   {"law_name": "형법", "article": 250, "quoted_numbers": ["5년 이상의 징역"]}], _ok("형법"), body)
    assert [(c["verdict"], c["reasons"]) for c in out["citations"]] == [("mismatch", ["bound_mismatch"]), ("verified", [])]
    body = _body("민법", _unit(1, "x", "제1조(x) 3년의 기간"))
    c = _run([{"law_name": "민법", "article": 1, "quoted_numbers": ["3년 이상"]}], _ok("민법"), body)[0]["citations"][0]
    assert c["verdict"] == "ambiguous" and c["reasons"] == ["bound_not_in_unit"]


def test_compound_period_and_calendar_months():
    assert _nums(["18개월", "1년 6개월", "1년", "6개월"], "1년 6개월 이내에") == ["match", "match", "mismatch", "mismatch"]
    assert cv.normalize_quoted_number("1년 6개월")["value"] == "18"
    for t in ("매년 3월에 신고한다", "다음 해 3월까지", "올해 6월이 지나면", "3월 31일까지"):
        assert _nums(["3개월", "6개월"], t) == ["not_in_unit", "not_in_unit"], t
    assert cv.extract_citations_from_text("개정 전 민법 제840조, 개정 전의 민법 제841조", {"민법"}) == []


def test_budget_exhaustion_is_named():
    ticks = iter([0, 0, 0, 0, 100, 100, 100, 100, 100, 100, 100])
    out, _ = _run([{"law_name": "민법", "article": 840, "item": 1}], _ok("민법"), MINBEOP_840,
                  cc={"status": "error", "error_code": "TIMEOUT", "deadline": "context"},
                  clock=lambda: next(ticks), budget_s=45)
    c = out["citations"][0]
    assert c["verdict"] == "unverifiable" and c["unverifiable"]["reason"] == "timeout"
    assert "budget_exhausted" in c["reasons"] and out["budget_exhausted"] is True
    # a slow upstream within the budget is a plain timeout
    out, _ = _run([{"law_name": "민법", "article": 840, "item": 1}], _ok("민법"), MINBEOP_840,
                  cc={"status": "error", "error_code": "TIMEOUT"}, clock=lambda: 0, budget_s=45)
    assert "budget_exhausted" not in out["citations"][0]["reasons"] and "budget_exhausted" not in out


def test_client_deadline_is_hard_after_a_stall():
    import time as _t
    import httpx
    from lexlink.client import LawAPIClient
    from lexlink import upstream_count as uc

    class TrickleThenStall(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(3):
                _t.sleep(0.05)
                yield b"x"
            _t.sleep(3)          # a stall longer than any per-read allowance left
            yield b"y"

    c = LawAPIClient(base_url="http://law.test", timeout=60)
    c.client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, stream=TrickleThenStall(), request=r)))
    token = uc.set_deadline(_t.monotonic() + 0.5)
    counter = uc.start_counter()
    try:
        t0 = _t.monotonic()
        out = c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")
        assert out["error_code"] == "TIMEOUT" and _t.monotonic() - t0 < 1.5
        assert out.get("deadline") == "context" and "context deadline" in out["message"]
        out = c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")   # deadline already past: not sent
        assert out["error_code"] == "TIMEOUT"
    finally:
        assert uc.end_counter(counter) == 1   # the unsent request is not counted
        uc.reset_deadline(token)


# ---- re-review 3 (57f883e) -------------------------------------------------------------------------

def test_bound_with_space_or_particle():
    t = "6개월 내에 신청하고 20일 내에 결정하며 6개월을 초과하는 경우"
    assert _nums(["6개월 이내", "20일 이내", "6개월 초과", "20일 이상"], t) == \
        ["match", "match", "match", "bound_mismatch"]


def test_queued_request_is_not_sent_after_its_caller_gave_up(monkeypatch):
    import concurrent.futures as cf
    import threading
    import time as _t
    import httpx
    from lexlink import client as client_mod

    pool = cf.ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(client_mod, "_REQUEST_POOL", pool)
    release = threading.Event()
    pool.submit(release.wait, 5)          # the only worker is busy
    hits = []
    c = client_mod.LawAPIClient(base_url="http://law.test", timeout=0.3)
    c.client = httpx.Client(transport=httpx.MockTransport(
        lambda r: hits.append(1) or httpx.Response(200, text='{"LawSearch": {"totalCnt": "0"}}', request=r)))
    out = c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")
    assert out["error_code"] == "TIMEOUT"
    release.set()
    pool.shutdown(wait=True)
    assert hits == []                      # the queued job saw it was abandoned and never sent


def test_worker_read_timeout_is_min_of_remaining_and_30s():
    import time as _t
    import httpx
    from lexlink import client as client_mod
    from lexlink import upstream_count as uc

    assert client_mod.WORKER_READ_TIMEOUT_S == 30.0
    seen = []
    c = client_mod.LawAPIClient(base_url="http://law.test", timeout=60)
    c.client = httpx.Client(transport=httpx.MockTransport(
        lambda r: seen.append(r.extensions["timeout"]["read"]) or httpx.Response(200, text="{}", request=r)))
    c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")
    token = uc.set_deadline(_t.monotonic() + 5)
    try:
        c.get("/DRF/lawSearch.do", {"OC": "x", "target": "law"}, "JSON")
    finally:
        uc.reset_deadline(token)
    assert seen[0] == 30.0 and 4 < seen[1] <= 5


def test_bound_words_nits():
    t = "1년 내의 기간에, 10일 내로 하되 1천만원을 넘는 금액이나 3년을 넘지 아니하는 기간"
    assert _nums(["1년 이내", "10일 이내", "1천만원 초과", "3년 이하", "3년 초과"], t) == \
        ["match", "match", "match", "match", "bound_mismatch"]


def test_unresolved_name_is_not_found_with_candidates_as_information():
    lnf = {"status": "error", "error_code": "VALIDATION_ERROR", "message": "x", "reason": "LAW_NOT_FOUND",
           "candidates": [{"law_name": "개인정보 보호법", "law_id": "011357", "law_type": "법률"}]}
    c = _run([{"law_name": "개인정보법", "article": 15}], lnf)[0]["citations"][0]
    assert c["verdict"] == "not_found" and c["reasons"] == ["law_not_found"]
    assert c["closest_law_candidates"] == [{"law_name": "개인정보 보호법", "law_id": "011357", "law_type": "법률"}]
    lnf_none = {**lnf, "candidates": []}
    c = _run([{"law_name": "없는법", "article": 1}], lnf_none)[0]["citations"][0]
    assert c["verdict"] == "not_found" and c["reasons"] == ["law_not_found"] and "closest_law_candidates" not in c


def test_article_body_skips_a_whole_body_that_already_failed(tool):
    # #91 review item 5: law_as_of's whole-body request for the chosen version fails; citation_verdicts'
    # article_body must not ask for the same body again (it goes straight to the recorded JO lookup)
    def override(endpoint, params):
        if (endpoint == "/DRF/lawService.do" and not params.get("JO") and params.get("MST") == "286771"
                and str(params.get("efYd")) == "20261210"):
            return {"status": "error", "error_code": "TIMEOUT", "message": "x"}
        return _unrecorded_later_body(endpoint, params)
    ReplayClient.override = override
    out = tool(citations=[{"id": "s7", "law_name": "근로기준법", "article": 52, "item": 1}])
    whole = [p for e, p in ReplayClient.calls if e == "/DRF/lawService.do" and not p.get("JO")
             and p.get("MST") == "286771" and str(p.get("efYd")) == "20261210"]
    assert len(whole) == 1
    c = out["citations"][0]
    assert c["verdict"] == "ambiguous" and "staged" in c["reasons"]   # read by JO; the diff was not run
