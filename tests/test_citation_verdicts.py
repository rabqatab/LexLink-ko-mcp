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

def test_regression_set_verdicts(tool):
    out = tool(citations=CITES)
    assert out["status"] == "ok" and out["count"] == len(CITES)
    r = _by_id(out)

    # 민법 제839조의2 제3항 quoted "3년": the paragraph says 2년
    assert r["s1"]["verdict"] == "mismatch" and r["s1"]["reasons"] == ["number_mismatch"]
    assert r["s1"]["checks"]["numbers"][0]["unit_numbers"] == ["2년"]
    assert "2년을 경과한 때에는 소멸한다" in r["s1"]["source_text"]
    assert r["s1"]["source_url"].startswith("https://www.law.go.kr/%EB%B2%95%EB%A0%B9/")

    # 민법 제840조 제6호
    assert r["s2"]["verdict"] == "verified" and r["s2"]["reasons"] == []
    assert r["s2"]["source_text"].startswith("6. 기타 혼인을 계속하기 어려운 중대한 사유")

    # "5년" against 제5호 (3년) is a mismatch; against 제6호 (no period at all) it is not
    assert r["s3"]["verdict"] == "mismatch" and r["s3"]["checks"]["numbers"][0]["unit_numbers"] == ["3년"]
    assert r["s4"]["verdict"] == "verified" and r["s4"]["reasons"] == ["number_not_in_unit"]

    # 민법 제1112조 제4호: deleted 2024-09-20 (the 2020헌가4 decision predates that amendment)
    assert r["s5"]["verdict"] == "deleted" and "deleted" in r["s5"]["reasons"]
    assert r["s5"]["checks"]["unit"]["deleted_on"] == "2024-09-20"
    assert r["s5"]["constitutional"]["adverse_decisions"][0]["case_number"] == "2020헌가4"
    assert r["s5"]["constitutional"]["applies"] is False

    # nonexistent article
    assert r["s6"]["verdict"] == "not_found" and r["s6"]["reasons"] == ["article_not_found"]

    # 근로기준법 제52조 제1호 without 항: 제1호 exists under two 항
    assert r["s7"]["verdict"] == "ambiguous" and "unit_ambiguous" in r["s7"]["reasons"]
    # the current 근로기준법 revision has several 시행일 but its 부칙 never names 제52조: law-level only
    assert r["s7"]["checks"]["staged"]["law_level"] is True and r["s7"]["checks"]["staged"]["article"] is False
    assert r["s7"]["checks"]["staged"]["scan_complete"] is True
    assert "staged" not in r["s7"]["reasons"] and "staged_law_level_only" in r["s7"]["reasons"]
    assert r["s7"]["checks"]["staged"]["note"] == "이 법에는 단계 시행 부칙이 있으나 이 조문은 언급되지 않음"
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

    assert out["by_verdict"] == {"mismatch": 3, "verified": 3, "deleted": 1, "not_found": 2, "ambiguous": 1,
                                 "unconstitutional": 1, "overruled": 1}
    assert out["upstream_calls"] == len(ReplayClient.calls) == len(RECORDED)
    assert not _korean_keys(out)


def test_cache_and_dedupe(tool):
    tool(citations=CITES[:2])
    n_first = len(ReplayClient.calls)
    out = tool(citations=CITES[:2] + CITES[:2])     # repeated: everything is cached / memoized
    assert out["upstream_calls"] == 0 and len(ReplayClient.calls) == n_first
    assert [c["verdict"] for c in out["citations"]] == ["mismatch", "verified"] * 2


def test_same_article_fetched_once_for_several_units(tool):
    out = tool(citations=[CITES[1], CITES[2], CITES[3]], check_constitutional=False)
    bodies = [p for e, p in ReplayClient.calls if e == "/DRF/lawService.do" and p.get("JO") == "084000"]
    assert len(bodies) == 1
    assert [c["verdict"] for c in out["citations"]] == ["verified", "mismatch", "verified"]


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
    assert vs == [("unverifiable", "rate_limited")] * 3
    assert out["status"] == "ok"          # a 429 never fails the whole call
    assert out["rate_limited"] is True
    assert len(ReplayClient.calls) == 1   # nothing else is sent after the 429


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


def _as_of(mst_dates, found=False, checked=True, matches=None, settled=None, reason=None, unresolved=None):
    pe = {"possible": len(mst_dates) > 1 or found, "mst_effective_dates": mst_dates,
          "article_scan": {"checked": checked, "article_staged_enforcement_found": found, "matches": matches or []}}
    if settled:
        pe["earlier_amendment_unresolved_dates"] = settled
    if unresolved:
        pe["unresolved"] = unresolved
    return {"partial_effect": pe, "reason": reason}


@pytest.mark.parametrize("r,article,law_level,complete", [
    (_as_of(["20180320", "20180701"]), False, True, True),                 # law-level only
    (_as_of(["20180320", "20180701"], checked=False), False, True, False),  # 부칙 not read
    (_as_of(["20180320"], found=True, matches=[{"later_dates": ["20210701"]}]), True, False, True),
    (_as_of(["a", "b"], matches=[{}] * 5), False, True, False),            # hit cap reached
    (_as_of(["a", "b"], settled=[{"bupchik": "x"}]), False, True, False),   # uncomputable older date
    (_as_of(["a"], reason="ARTICLE_STAGED_DATE_UNRESOLVED", unresolved=[{}]), True, False, False),
])
def test_staged_checks(r, article, law_level, complete):
    v = cv.staged_checks(r)
    assert (v["article"], v["law_level"], v["scan_complete"]) == (article, law_level, complete)
