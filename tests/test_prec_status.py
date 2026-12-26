"""prec_status: has a later 전원합의체 decision overruled this precedent? (offline, mocked upstream)

The decision fixture is the real 대법원 2014.7.16. 선고 2013므2250 전원합의체 판결 (trimmed): its 참조판례
lists "대법원 1995. 5. 23. 선고 94므1713, 1720 판결(공1995하, 2265)(변경)".
"""

import json
import pathlib

import pytest

import lexlink.server as server_mod
from lexlink import precedent_status as ps
from lexlink.cache import get_cache

pytestmark = pytest.mark.unit

FIX = pathlib.Path(__file__).parent / "fixtures"
DECISION = json.loads((FIX / "prec_service_2013므2250_trimmed.json").read_text(encoding="utf-8"))["PrecService"]


def row(no, date, pid, kind="판결", court="대법원", name="이혼등"):
    return {"사건번호": no, "선고일자": date, "판례일련번호": pid, "판결유형": kind, "법원명": court, "사건명": name}


R_94 = row("94므1713", "1995.05.23", "111970", name="이혼및재산분할·이혼및위자료등(반소)")
R_2013 = row("2013므2250", "2014.07.16", "187486", kind="전원합의체 판결")
R_98 = row("98므213", "1998.06.12", "600745", name="이혼및위자료")
R_2002 = row("2002스36", "2002.08.28", "81848", kind="결정", name="재산분할")

# search results keyed by (query-or-nb, search mode)
LISTS = {
    ("nb", "94므1713"): [R_94],
    ("q", "94므1713"): [R_2013, R_2002, R_98, R_94],
    ("nb", "98므213"): [R_98],
    ("q", "98므213"): [R_2013, R_98],
    ("nb", "92다17754"): [row("92다17754", "1992.09.14", "1", name="퇴직금")],
    ("q", "92다17754"): [R_2013],
    ("nb", "2010므4071"): [row("2010므4071", "2013.06.20", "9", kind="전원합의체 판결")],
    ("q", "2010므4071"): [R_2013],
    ("nb", "99다1"): [],
    ("q", "99다1"): [],
}


class FakeClient:
    calls: list = []
    body_missing: set = set()
    garbage: set = set()        # ids whose 200 body is not a 판례 body
    totals: dict = {}           # (kind, term) -> totalCnt larger than the rows returned

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            kind, term = ("nb", params["nb"]) if params.get("nb") else ("q", (params.get("query") or "").strip('"'))
            rows = LISTS.get((kind, term), [])
            total = FakeClient.totals.get((kind, term), len(rows))
            body = {"PrecSearch": {"totalCnt": str(total), "page": "1", "prec": rows}}
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                    "raw_content": json.dumps(body, ensure_ascii=False)}
        pid = str(params.get("ID"))
        if pid in FakeClient.garbage:
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": "<html>점검 중</html>"}
        if pid in FakeClient.body_missing:
            return {"status": "error", "error_code": "NOT_FOUND", "message": "일치하는 판례가 없습니다", "request_id": "fake"}
        if pid == "187486":
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                    "raw_content": json.dumps({"PrecService": DECISION}, ensure_ascii=False)}
        return {"status": "ok", "request_id": "fake", "upstream_type": "JSON",
                "raw_content": json.dumps({"PrecService": {"사건번호": "98므213", "선고일자": "19980612",
                                                          "판결유형": "판결", "법원명": "대법원", "사건명": "이혼및위자료"}},
                                          ensure_ascii=False)}


@pytest.fixture
def status(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    FakeClient.calls = []
    FakeClient.body_missing = set()
    FakeClient.garbage = set()
    FakeClient.totals = {}
    get_cache().invalidate()
    server = server_mod.create_server()
    return lambda **kw: server._tool_manager.get_tool("prec_status").fn(**kw)


# ---- parsing -------------------------------------------------------------------------------

def test_case_number_parsing_and_joined_numbers():
    assert ps.parse_case_numbers("94므1713, 1720 판결") == [(1994, "므", 1713), (1994, "므", 1720)]
    assert ps.parse_case_numbers("2010므4071, 4088 전원합의체 판결") == [(2010, "므", 4071), (2010, "므", 4088)]
    # article numbers, dates and 공보 pages are not case numbers
    assert ps.parse_case_numbers("민법 제839조의2 제2항, 1995. 5. 23. (공1995하, 2265)") == []
    assert ps.parse_target("대법원 1995. 5. 23. 선고 94므1713 판결")[0] == (1994, "므", 1713)
    assert ps.parse_case_numbers("대법원 1957. 12. 13. 선고 4289민상182 판결") == [(4289, "민상", 182)]
    with pytest.raises(ValueError):
        ps.parse_target("no number here")


def test_marker_belongs_to_its_own_entry_only():
    ref = ps.clean(DECISION["참조판례"])
    marked = ps.find_evidence({"참조판례": DECISION["참조판례"]}, (1994, "므", 1713))["explicit"]
    assert [e["evidence"] for e in marked] == ["explicit_marker"] and marked[0]["marker"] == "(변경)"
    assert marked[0]["quote"] == "대법원 1995. 5. 23. 선고 94므1713, 1720 판결(공1995하, 2265)(변경)"
    assert marked[0]["quote"] in ref
    # the joined co-number is the same case
    assert ps.find_evidence({"참조판례": DECISION["참조판례"]}, (1994, "므", 1720))["explicit"]
    # an entry cited without a marker next to a marked one gets no marker
    plain = ps.find_evidence({"참조판례": DECISION["참조판례"]}, (1992, "다", 17754))
    assert plain["explicit"] == [] and plain["cited"]
    assert ps.find_evidence({"참조판례": DECISION["참조판례"]}, (1998, "므", 213))["explicit"]


def test_negated_change_wording_is_not_evidence():
    f = {"판례내용": "대법원 1995. 5. 23. 선고 94므1713 판결의 견해는 그대로 유지하고 변경할 필요가 없다."}
    assert ps.find_evidence(f, (1994, "므", 1713))["explicit"] == []
    g = {"판례내용": "대법원 1995. 5. 23. 선고 94므1713 판결은 이 판결과 저촉되는 범위에서 변경한다."}
    assert ps.find_evidence(g, (1994, "므", 1713))["explicit"][0]["evidence"] == "explicit_sentence"


# ---- tool ----------------------------------------------------------------------------------

def test_overruled_found_with_source_and_exact_quote(status):
    out = status(case_number="94므1713")
    assert out["status"] == "ok" and out["overruling_status"] == "overruled_found"
    ev = out["evidence"][0]
    assert ev["source"]["case_number"] == "2013므2250" and ev["source"]["id"] == "187486"
    assert ev["source"]["decision_date"] == "20140716" and ev["source"]["decision_type"] == "전원합의체 판결"
    assert ev["evidence"] == "explicit_marker" and ev["confidence"] == "high"
    assert ev["quote"] == "대법원 1995. 5. 23. 선고 94므1713, 1720 판결(공1995하, 2265)(변경)"
    assert out["target"]["found_in_index"] is True and out["target"]["decision_date"] == "19950523"
    scope = out["searched_scope"]
    assert scope["later_en_banc_candidates"] == 1 and scope["scanned"][0]["case_number"] == "2013므2250"
    assert scope["later_non_en_banc_citing_count"] == 2          # 98므213, 2002스36 are not read
    assert out["upstream_calls"] == 3                               # nb + citing list + one body
    assert any("(변경)" in c for c in out["caveats"])


def test_direction_matters_older_citing_decisions_are_not_candidates(status):
    out = status(case_number="98므213")
    assert out["overruling_status"] == "overruled_found"
    assert out["searched_scope"]["later_en_banc_candidates"] == 1
    # 94므1713 (earlier than 98므213) is not looked at as an overruler even if it cited the case
    assert all(e["source"]["case_number"] != "94므1713" for e in out["evidence"])


def test_cited_without_marker_is_not_overruled(status):
    out = status(case_number="92다17754")
    assert out["overruling_status"] == ps.NONE_FOUND
    assert out["evidence"] == [] and out["cited_without_change_marker"][0]["source"]["case_number"] == "2013므2250"
    assert out["statement"] == (
        "92다17754: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 1건(후보 1건 전부)을 읽었고, "
        "이 판례를 지목한 변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)는 0건입니다. "
        "그중 1건은 이 판례를 변경 표시 없이 인용합니다(cited_without_change_marker). "
        "읽은 판결 중 1건(2013므2250)은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다. "
        "이 판례는 그 판결에서 근거로 인용된 것으로 보이나, 변경 대상인지 확인 필요"
        "(cited_without_change_marker[].generic_change). " + ps.NONE_FOUND_SCOPE)
    # #146 third review: 2013므2250 declares "…대법원판결들은 … 변경한다" without naming a case (it is about the
    # 퇴직급여 cases such as 94므1713) and cites 92다17754 as support: the hint is kept, in the soft wording
    item = out["cited_without_change_marker"][0]
    assert item["generic_change"] and item["generic_change_cited_as_support"] is True
    assert "뜻이 아닙니다" not in out["statement"]
    assert not any("뜻이 아닙니다" in c for c in out["caveats"])
    assert out["caveats"][-1].startswith("no_overruling_found_in_searched_set은 읽은 전원합의체 판결에 대한 결과입니다")
    assert out["overruling_status"] != "not_overruled"


# ---- statement wording per status (#146) ----------------------------------------------------

def _scope(**kw):
    base = {"scanned": [{"case_number": "2013므2250"}], "later_en_banc_candidates": 1, "search_rows_total": 4,
            "search_rows_listed": 4, "search_list_truncated": False, "not_scanned_en_banc": [], "unscannable": [],
            "unreadable": [], "later_non_en_banc_citing_count": 0, "target_date_known": True}
    return {**base, **kw}


def _cited(n=1, generic=False, cited_as=True):
    return [{"source": {"case_number": f"201{i}다1"}, "cited_as": {"quote": "q"} if cited_as else None,
             "generic_change": {"quote": "변경하기로 한다"} if generic else None} for i in range(n)]


MARKERS = "((변경)/(폐기) 또는 같은 문장의 변경한다)"


def test_clean_scan_leads_with_what_was_read_and_states_scope_positively():
    text = ps.statement(ps.NONE_FOUND, "94므1713", _scope(later_non_en_banc_citing_count=2), 0, _cited())
    assert text.startswith("94므1713: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 1건(후보 1건 전부)을 읽었고, "
                           f"이 판례를 지목한 변경 표시{MARKERS}는 0건입니다.")
    assert "그중 1건은 이 판례를 변경 표시 없이 인용합니다(cited_without_change_marker)." in text
    assert "전원합의체가 아닌 이후 인용 판결 2건은 읽지 않았습니다(later_non_en_banc_citing_count)." in text
    assert text.endswith(ps.NONE_FOUND_SCOPE)
    assert ps.NONE_FOUND_SCOPE.startswith("확인 범위는 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결의 변경 표시입니다.")
    for part in ("사건번호를 적지 않고 변경한 판결", "검색 색인에 없는 판결", "하급심 파기·취소", "헌재 결정",
                 "법령 개정에 따른 실효", "표기가 다른 인용", "결합사건 뒤 번호", "따로 확인해야"):
        assert part in ps.NONE_FOUND_SCOPE
    assert "확인 필요" not in text and "뜻이 아닙" not in text and "찾지 못했" not in text
    assert MARKERS in ps.CAVEATS[0]       # the marker phrase matches the first caveat (#146 review N4)
    # nothing cited, nothing said about citing
    assert "cited_without_change_marker" not in ps.statement(ps.NONE_FOUND, "94므1713", _scope(), 0, [])


def test_clean_scan_reports_read_decisions_that_do_not_cite_it():
    # #146 review S4: scanned N > cited M
    sc = _scope(scanned=[{"case_number": "a"}, {"case_number": "b"}, {"case_number": "c"}], later_en_banc_candidates=3)
    text = ps.statement(ps.NONE_FOUND, "94므1713", sc, 0, _cited(1))
    assert "그중 1건은 이 판례를 변경 표시 없이 인용합니다" in text
    assert "나머지 2건은 본문에서 이 사건번호 인용을 확인하지 못했습니다." in text
    none = ps.statement(ps.NONE_FOUND, "94므1713", sc, 0, [])
    assert "그중 3건은 본문에서 이 사건번호 인용을 확인하지 못했습니다." in none and "인용합니다" not in none


def test_undirected_change_declaration_is_not_a_clean_result():
    # #146 review M1: "…판결들은 … 변경하기로 한다" naming no case, the target only in 참조판례 or not cited at all
    tgt = {"사건번호": "90다1234", "선고일자": "1991.01.01", "판례일련번호": "1", "판결유형": "판결", "법원명": "대법원"}
    eb = {"사건번호": "2008다1", "선고일자": "2010.01.01", "판례일련번호": "10", "판결유형": "전원합의체 판결", "법원명": "대법원"}
    decl = "【이유】 이와 달리 위 법리와 배치되는 취지로 판시한 대법원 판결들은 이 판결의 견해에 배치되는 범위 내에서 모두 변경하기로 한다."
    for body, cites in (({"참조판례": "대법원 1991. 1. 1. 선고 90다1234 판결(공1991, 1)", "판례내용": decl}, True),
                        ({"판례내용": decl}, False)):
        out = ps.check_status(key=(1990, "다", 1234), co_keys=[], case_text="90다1234", target_row=tgt,
                              search=lambda p: {"rows": [tgt] if "nb" in p else [eb], "total": 1},
                              service=lambda pid, body=body: body)
        assert out["overruling_status"] == ps.NONE_FOUND        # status logic unchanged
        item = out["cited_without_change_marker"][0]
        assert item["generic_change"] and "변경하기로 한다" in item["generic_change"]["quote"]
        assert (item["cited_as"] is not None) is cites
        text = ps.statement(out["overruling_status"], "90다1234", out["searched_scope"], 0,
                            out["cited_without_change_marker"])
        assert ("읽은 판결 중 1건(2008다1)은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다 — "
                "이 판례가 대상인지 확인 필요(cited_without_change_marker[].generic_change).") in text
        assert ("변경 표시 없이 인용합니다" in text) is cites
        assert ("본문에서 이 사건번호 인용을 확인하지 못했습니다" in text) is (not cites)


_TGT = {"사건번호": "90다1234", "선고일자": "1991.01.01", "판례일련번호": "1", "판결유형": "판결", "법원명": "대법원"}
_EB = {"사건번호": "2008다1", "선고일자": "2010.01.01", "판례일련번호": "10", "판결유형": "전원합의체 판결", "법원명": "대법원"}
_DECL = "이와 달리 위 법리와 배치되는 취지로 판시한 대법원 판결들은 이 판결의 견해에 배치되는 범위 내에서 모두 변경하기로 한다."
_HINT = "사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다 — 이 판례가 대상인지 확인 필요"


def _one_body(body):
    out = ps.check_status(key=(1990, "다", 1234), co_keys=[], case_text="90다1234", target_row=_TGT,
                          search=lambda p: {"rows": [_TGT] if "nb" in p else [_EB], "total": 1},
                          service=lambda pid: body)
    assert out["overruling_status"] == ps.NONE_FOUND          # status logic unchanged
    return out, ps.statement(out["overruling_status"], "90다1234", out["searched_scope"], 0,
                             out["cited_without_change_marker"])


def test_dissent_supporting_citation_does_not_hide_the_declaration_hint():
    # #146 re-review M1' (P2): only the majority's own supporting citation ties the declaration to other cases
    ref = "대법원 1991. 1. 1. 선고 90다1234 판결(공1991, 1)"
    # the reviewer's body as written (a one-syllable name is not read as an opinion heading; 종래 keeps the hint)
    out, text = _one_body({"참조판례": ref, "판례내용": "【이유】 " + _DECL + " 대법관 갑의 반대의견은 다음과 같다. "
                           "종래 판례(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조)는 타당하다."})
    assert out["cited_without_change_marker"][0]["generic_change"] and _HINT in text
    # a dissent's plain supporting citation (no past-view word): the opinion alone keeps the hint
    body = {"참조판례": ref, "판례내용": "【이유】 " + _DECL + " 대법관 홍길동의 반대의견은 다음과 같다. "
                                    "이 법리(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조)는 타당하다."}
    body_cites = [c for c in ps.find_evidence(body, (1990, "다", 1234))["cited"] if c["field"] == "판례내용"]
    assert body_cites and all(c["opinion"] == "minority" and c["supporting"] and not c["prior_view"]
                              for c in body_cites)
    out, text = _one_body(body)
    assert out["cited_without_change_marker"][0]["generic_change"] and _HINT in text


def test_majority_describing_the_prior_view_keeps_the_declaration_hint():
    # #146 re-review S1' (P1): "종래 대법원은 … 판시하여 왔다(… 등 참조). 그러나 … 유지하기 어렵다. … 변경하기로 한다"
    body = {"참조판례": "대법원 1991. 1. 1. 선고 90다1234 판결(공1991, 1)",
            "판례내용": "【이유】 가. 종래 대법원은 이러한 경우 손해배상책임을 부정하는 취지로 판시하여 왔다"
                        "(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조). 나. 그러나 이러한 견해는 더 이상 유지하기 어렵다. "
                        "다. " + _DECL}
    out, text = _one_body(body)
    c = [c for c in ps.find_evidence(body, (1990, "다", 1234))["cited"] if c["field"] == "판례내용"][0]
    assert c["supporting"] and c["opinion"] == "majority" and c["prior_view"] is True
    assert out["cited_without_change_marker"][0]["generic_change"] and _HINT in text
    # the rejection in the next sentence alone (no past-view word in the citing sentence) also keeps it
    body2 = {"판례내용": "【이유】 가. 이러한 경우 손해배상책임은 부정된다(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조). "
                         "나. 그러나 이러한 견해는 더 이상 따르기 어렵다. 다. " + _DECL}
    out2, text2 = _one_body(body2)
    assert out2["cited_without_change_marker"][0]["generic_change"] and _HINT in text2


_SOFT = ("사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다. 이 판례는 그 판결에서 근거로 인용된 것으로 "
         "보이나, 변경 대상인지 확인 필요(cited_without_change_marker[].generic_change).")


def test_plain_majority_supporting_citation_softens_but_keeps_the_hint():
    # the 2013므2250 shape: a genuine "… 등 참조" for another point next to a declaration about other cases.
    # #146 third review: fail-safe, the hint is never dropped; a plain majority support only softens it
    body = {"참조판례": "대법원 1991. 1. 1. 선고 90다1234 판결(공1991, 1)",
            "판례내용": "【이유】 가. 물론 퇴직급여채권은 퇴직으로 현실화되는 것이므로(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조), "
                        "이혼 시점에서는 어느 정도의 불확실성을 지닐 수밖에 없다. 나. " + _DECL}
    out, text = _one_body(body)
    item = out["cited_without_change_marker"][0]
    assert item["generic_change"] and item["generic_change_cited_as_support"] is True
    assert _SOFT in text and _HINT not in text
    # and the real fixture: 2013므2250 cites 92다17754 as support
    real = ps.find_evidence(DECISION, (1992, "다", 17754))
    assert real["generic_change"]
    assert any(c.get("supporting") and c["opinion"] == "majority" and not c["prior_view"] for c in real["cited"])


_C = "(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조)"


@pytest.mark.parametrize("heading", ["대법원판사 이일규의 반대의견은 다음과 같다.", "4. 반대의견은 다음과 같다.",
                                     "대법관 남궁가나다의 반대의견은 다음과 같다.", "대법관 김갑동의 반대의견은 다음과 같다."])
def test_every_dissent_form_carries_a_hint(heading):
    # #146 third review: an opinion heading the parser does not read (old title, no name, a long name) counts
    # as the majority, so it gets the soft wording; a recognised dissent gets the strong one. Never no hint.
    body = {"판례내용": "【이유】 가. 원심 판단은 정당하다. 다. " + _DECL + " " + heading
                        + " 채권자는 손해배상을 청구할 수 없다" + _C + "."}
    out, text = _one_body(body)
    item = out["cited_without_change_marker"][0]
    assert item["generic_change"]
    recognised = ps.find_evidence(body, (1990, "다", 1234))["cited"][0]["opinion"] == "minority"
    assert (_HINT in text) is recognised and (_SOFT in text) is (not recognised)
    assert "확인 필요" in text


@pytest.mark.parametrize("view", [
    "대법원은 이러한 경우 손해배상을 청구할 수 없다고 보아 왔다" + _C + ". 나. 그러나 이러한 견해는 더 이상 유지될 수 없다.",
    "대법원은 이러한 경우 손해배상을 청구할 수 없다는 취지로 판시하였다" + _C + ". 나. 이러한 판례의 태도는 재검토되어야 한다.",
    "대법원은 이러한 경우 손해배상을 청구할 수 없다고 판시한 바 있다" + _C + ". 나. 그러나 위 견해에는 찬성할 수 없다.",
])
def test_past_view_phrasings_get_the_strong_hint(view):
    out, text = _one_body({"판례내용": "【이유】 가. " + view + " 다. " + _DECL})
    c = [c for c in ps.find_evidence({"판례내용": "【이유】 가. " + view}, (1990, "다", 1234))["cited"]][0]
    assert c["prior_view"] is True
    assert out["cited_without_change_marker"][0]["generic_change_cited_as_support"] is False and _HINT in text


@pytest.mark.parametrize("word,after", [
    ("보아 왔다", False), ("판시한 바 있다", False), ("판시하였다", False), ("취지로 판시", False), ("판시하여 왔다", False),
    ("견지하여 왔다", False), ("종래", False), ("기존", False), ("그동안", False), ("이와 달리", False),
    # rejections count after the citation (same span or next sentence)
    ("유지될 수 없다", True), ("찬성할 수 없다", True), ("재검토되어야 한다", True), ("변경되어야 한다", True),
    ("그러나 유지하기 어렵다", True), ("그러나 따르기 어렵다", True)])
def test_prior_view_words_are_pinned(word, after):
    cite = "(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조)"
    text = (f"가. 손해배상을 청구할 수 없다{cite}. 나. 이 견해는 {word}." if after
            else f"가. 손해배상을 청구할 수 없다 {word}{cite} 끝이다.")
    hs = text.index("90다1234")
    assert ps.describes_prior_view(text, 0, hs + 7, text.index("끝이다.") + 4 if not after else text.index("나.")) is True
    plain = "가. 손해배상을 청구할 수 있다(대법원 1991. 1. 1. 선고 90다1234 판결 등 참조) 끝이다."
    assert ps.describes_prior_view(plain, 0, plain.index("90다1234") + 7, len(plain)) is False


def test_soft_wording_says_each_decision_for_two_or_more():
    sc = _scope(scanned=[{"case_number": "a"}, {"case_number": "b"}], later_en_banc_candidates=2)
    soft = [{"source": {"case_number": f"201{i}다1"}, "cited_as": {"quote": "q"}, "generic_change": {"quote": "x"},
             "generic_change_cited_as_support": True} for i in range(2)]
    two = ps.statement(ps.NONE_FOUND, "90다1234", sc, 0, soft)
    assert "읽은 판결 중 2건(2010다1, 2011다1)은" in two and "이 판례는 각 판결에서 근거로 인용된 것으로 보이나" in two
    one = ps.statement(ps.NONE_FOUND, "90다1234", sc, 0, soft[:1])
    assert "이 판례는 그 판결에서 근거로 인용된 것으로 보이나" in one


def test_clean_scan_with_no_en_banc_candidate_says_so_plainly():
    text = ps.statement(ps.NONE_FOUND, "72누207", _scope(scanned=[], later_en_banc_candidates=0, search_rows_total=3,
                                                         later_non_en_banc_citing_count=2), 0, [])
    assert text.startswith("72누207: 이 사건번호를 본문에 적은 판결 3건 중 이후 대법원 전원합의체 판결이 없어 "
                           "읽을 전원합의체 후보 0건입니다.")
    assert "전원합의체가 아닌 이후 인용 판결 2건은 읽지 않았습니다" in text and text.endswith(ps.NONE_FOUND_SCOPE)
    assert "확인 필요" not in text
    zero = ps.statement(ps.NONE_FOUND, "72누207", _scope(scanned=[], later_en_banc_candidates=0, search_rows_total=0), 0)
    assert zero.startswith("72누207: 이 사건번호를 본문에 적은 판결을 검색에서 찾지 못해 읽을 전원합의체 후보 0건입니다"
                           "(인용 표기가 다르면 검색되지 않습니다).")
    assert "전원합의체가 아닌" not in zero


def test_unknown_target_date_says_later_is_by_year():
    text = ps.statement(ps.NONE_FOUND, "90다1234", _scope(target_date_known=False), 0, [])
    assert "이 판례의 선고일을 알 수 없어 '이후'는 사건번호 연도로 판단했습니다." in text
    assert "선고일을 알 수 없어" not in ps.statement(ps.NONE_FOUND, "90다1234", _scope(), 0, [])


def test_incomplete_leads_with_what_was_read_then_reasons_and_keeps_check_needed():
    sc = _scope(scanned=[{"case_number": "2013므2250"}], later_en_banc_candidates=3,
                not_scanned_en_banc=[{"case_number": "2020다1", "decision_date": "20200101"}],
                unscannable=[{"case_number": "2019다2"}], later_non_en_banc_citing_count=4)
    text = ps.statement(ps.INCOMPLETE, "94므1713", sc, 0, _cited())
    assert text.startswith("94므1713: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 후보 3건 중 1건을 읽었고, "
                           f"읽은 판결에서 이 판례를 지목한 변경 표시{MARKERS}는 0건입니다. 그중 1건은 이 판례를 변경 표시 없이 인용합니다")
    assert "전원합의체가 아닌 이후 인용 판결 4건은 읽지 않았습니다" in text
    assert "일부만 확인한 결과입니다: 읽지 않은 후보 전원합의체 판결 2020다1(20200101); 본문이 제공되지 않은 후보 2019다2." in text
    assert text.endswith("읽지 않은 부분의 변경 여부는 확인 필요(incomplete_search).")
    assert "판단할 수 없습니다" not in text
    none_read = ps.statement(ps.INCOMPLETE, "94므1713", _scope(scanned=[], later_en_banc_candidates=1,
                                                               unscannable=[{"case_number": "2019다2"}]), 0, [])
    assert none_read.startswith("94므1713: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 후보 1건 중 읽은 판결은 0건입니다.")
    assert "변경 표시" not in none_read.split("일부만")[0]


def test_incomplete_with_no_candidate_in_the_listed_rows():
    # #146 review N2: a truncated list whose listed rows hold no later 전원합의체 decision
    sc = _scope(scanned=[], later_en_banc_candidates=0, search_list_truncated=True, search_rows_total=900,
                search_rows_listed=300, later_non_en_banc_citing_count=5)
    text = ps.statement(ps.INCOMPLETE, "90다1234", sc, 0, [])
    assert text.startswith("90다1234: 조회한 목록(이 사건번호를 본문에 적은 판결 300건)에는 이후 대법원 전원합의체 판결 후보가 없습니다.")
    assert "전원합의체가 아닌 이후 인용 판결 5건은 읽지 않았습니다(later_non_en_banc_citing_count)." in text
    assert "일부만 확인한 결과입니다: 인용 판결 목록 900건 중 300건만 조회." in text
    assert text.endswith("확인 필요(incomplete_search).") and "0건 중 0건" not in text


def test_possible_case_not_found_keep_check_needed_and_overruled_is_unchanged():
    assert "확인 필요" in ps.statement(ps.POSSIBLE, "94므1713", _scope(), 0)
    assert "확인 필요" in ps.statement(ps.CASE_NOT_FOUND, "94므1720", _scope(), 0)
    assert ps.statement(ps.OVERRULED_FOUND, "94므1713", _scope(), 1) == (
        "94므1713: 이후 전원합의체 판결 1건이 이 판례를 변경한다고 표시한 근거가 있습니다(evidence 참조). 인용된 원문을 확인하세요.")


def test_double_negative_is_gone_from_every_status_caveat_note_and_description():
    for st in (ps.OVERRULED_FOUND, ps.POSSIBLE, ps.CASE_NOT_FOUND, ps.INCOMPLETE, ps.NONE_FOUND):
        sc = _scope(search_list_truncated=True, search_rows_total=500) if st == ps.INCOMPLETE else _scope()
        assert "뜻이 아닙" not in ps.statement(st, "94므1713", sc, 1, _cited()), st
    assert not any("뜻이 아닙" in c or "변경되지 않았다" in c for c in ps.CAVEATS)
    assert ps.CAVEATS[-1] == ("no_overruling_found_in_searched_set은 읽은 전원합의체 판결에 대한 결과입니다"
                              "(후보가 0건이면 읽은 판결이 없습니다). 검색 범위 밖은 확인하지 않았습니다.")
    note = ps.overruled_check_note(5)       # prec_service(check_overruled) note (#146 review S2)
    assert "뜻이 아닙" not in note and "'not_found_in_scan'은 읽은 후보에 대한 결과이며" in note
    server = server_mod.create_server()
    for name in ("prec_status", "prec_service"):
        desc = server._tool_manager.get_tool(name).description
        assert "never overruled" not in desc and "NOT \"not overruled\"" not in desc and "treat as 확인 필요" not in desc
    doc = (pathlib.Path(__file__).parents[1] / "docs" / "API_REFERENCE.md").read_text(encoding="utf-8")
    assert "변경된 적 없음" not in doc and "변경되지 않았다는 뜻이 아니" not in doc


def test_generic_change_sentence_is_only_a_lead(status):
    # supportive citation "(... 등 참조)" next to a 변경 of other cases is not even a lead
    out = status(case_number="2010므4071")
    assert out["overruling_status"] == ps.NONE_FOUND and out["leads"] == []
    # the same decision without its 참조판례 marker: it cites 94므1713 as the departed-from position and
    # says "견해에 배치되는 범위 내에서 변경한다" without naming the case -> a lead, not a finding
    blank = dict(DECISION, 참조판례="")
    res = ps.check_status(
        key=(1994, "므", 1713), co_keys=[], case_text="94므1713", target_row=R_94,
        search=lambda params: {"total": 2, "rows": [R_2013, R_94]}, service=lambda pid: blank)
    assert res["overruling_status"] == ps.POSSIBLE and res["evidence"] == []
    lead = res["leads"][0]
    assert lead["source"]["case_number"] == "2013므2250"
    assert "94므1713, 1720 판결" in lead["cited_as"]["quote"]
    assert "배치되는 범위 내에서" in lead["generic_change"]["quote"]


def test_unknown_target_and_no_hits_state_scope(status):
    out = status(case_number="99다1")
    assert out["overruling_status"] == ps.CASE_NOT_FOUND and out["target"]["found_in_index"] is False
    assert out["searched_scope"]["scanned"] == [] and out["searched_scope"]["search_rows_total"] == 0
    assert any("선고일을 알 수 없습니다" in c for c in out["caveats"])
    assert "확인 필요" in out["statement"] and out["overruling_status"] != ps.NONE_FOUND


@pytest.mark.parametrize("text", [
    "94므1713", "1994므1713", "94므1713, 1720", "대법원 94므1713 판결", "대법원 1995. 5. 23. 선고 94므1713 판결",
    "대법원 1995. 5. 23. 선고 94므1713, 1720 판결(공1995하, 2265)",
])
def test_citation_forms_and_year_digits_resolve_to_the_same_case(status, text):
    out = status(case_number=text)
    assert out["overruling_status"] == ps.OVERRULED_FOUND, text
    assert out["target"]["found_in_index"] is True and out["target"]["case_number"] == "94므1713"
    assert out["evidence"][0]["source"]["case_number"] == "2013므2250"


@pytest.mark.parametrize("text", ["2099다99999", "94므1720"])
def test_unknown_numbers_and_joined_second_number_are_not_a_clean_result(status, text):
    out = status(case_number=text)        # 94므1720 is only the second number of the joined case 94므1713, 1720
    assert out["overruling_status"] == ps.CASE_NOT_FOUND
    assert out["target"]["found_in_index"] is False
    assert any("첫 번호" in c for c in out["caveats"]) and "확인 필요" in out["statement"]


def test_truncated_citing_list_is_incomplete_not_clean(status):
    FakeClient.totals[("q", "92다17754")] = 500        # 500 citing decisions, one page returned
    out = status(case_number="92다17754")
    assert out["searched_scope"]["search_list_truncated"] is True
    assert out["overruling_status"] == ps.INCOMPLETE and "일부만 확인" in out["statement"]
    assert out["statement"].startswith("92다17754: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 후보 1건 중 1건을 읽었고")
    assert out["statement"].endswith("확인 필요(incomplete_search).")
    # positive evidence stays positive, with the partial scope stated
    FakeClient.totals[("q", "94므1713")] = 500
    found = status(case_number="94므1713")
    assert found["overruling_status"] == ps.OVERRULED_FOUND and "일부만 확인" in found["statement"]


def test_unparsable_200_body_names_the_candidate_and_is_incomplete(status):
    FakeClient.garbage = {"187486"}
    out = status(case_number="94므1713")
    assert out["overruling_status"] == ps.INCOMPLETE
    assert out["searched_scope"]["unreadable"][0]["case_number"] == "2013므2250"
    assert out["searched_scope"]["unscannable"] == []
    assert "2013므2250" in out["statement"] and "해석하지 못한" in out["statement"]


def test_statement_counts_decisions_not_evidence_items():
    fields = {"참조판례": "대법원 1995. 5. 23. 선고 94므1713 판결(변경)",
              "판례내용": "대법원 1995. 5. 23. 선고 94므1713 판결은 변경한다."}
    found = ps.find_evidence(fields, (1994, "므", 1713))
    assert {e["evidence"] for e in found["explicit"]} == {"explicit_marker", "explicit_sentence"}
    out = ps.check_status(
        key=(1994, "므", 1713), co_keys=[], case_text="94므1713", target_row=R_94,
        search=lambda p: {"total": 2, "rows": [R_2013, R_94]}, service=lambda pid: fields)
    assert len(out["evidence"]) == 2
    text = ps.statement(out["overruling_status"], "94므1713", out["searched_scope"], 1)
    assert "판결 1건" in text and "2건" not in text


def test_minority_opinion_hit_is_not_a_finding():
    maj = "[다수의견] 우리는 종전 입장을 유지한다. "
    dis = "[대법관 홍길동의 반대의견] 대법원 1995. 5. 23. 선고 94므1713 판결은 변경한다."
    f = ps.find_evidence({"판결요지": maj + dis}, (1994, "므", 1713))
    assert f["explicit"] == [] and f["cited"][0]["opinion"] == "minority"
    body = ("이유 1. 쟁점 대법원 1995. 5. 23. 선고 94므1713 판결은 변경한다. 2. 대법관 김철수, 이영희의 반대의견은 다음과 같다. "
            "대법원 1998. 6. 12. 선고 98므213 판결은 변경한다.")
    assert ps.find_evidence({"판례내용": body}, (1994, "므", 1713))["explicit"]
    assert ps.find_evidence({"판례내용": body}, (1998, "므", 213))["explicit"] == []
    out = ps.check_status(
        key=(1998, "므", 213), co_keys=[], case_text="98므213", target_row=R_98,
        search=lambda p: {"total": 2, "rows": [R_2013, R_98]}, service=lambda pid: {"판례내용": body})
    assert out["overruling_status"] == ps.NONE_FOUND


def test_sentence_naming_two_cases_ties_the_wording_to_the_right_one():
    s = ("대법원 1995. 5. 23. 선고 94므1713 판결은 그대로 유지하되, 대법원 1998. 6. 12. 선고 98므213 판결은 변경한다.")
    assert ps.find_evidence({"판례내용": s}, (1994, "므", 1713))["explicit"] == []
    assert ps.find_evidence({"판례내용": s}, (1998, "므", 213))["explicit"]
    both = "대법원 1995. 5. 23. 선고 94므1713, 대법원 1998. 6. 12. 선고 98므213 판결 등은 변경한다."
    assert ps.find_evidence({"판례내용": both}, (1994, "므", 1713))["explicit"]
    assert ps.find_evidence({"판례내용": both}, (1998, "므", 213))["explicit"]


@pytest.mark.parametrize("wording", ["변경함이 상당하다", "변경하는 것이 타당하다", "폐기된다"])
def test_soft_wording_is_a_lead_not_evidence(wording):
    f = ps.find_evidence({"판례내용": f"대법원 1995. 5. 23. 선고 94므1713 판결은 이 판결과 저촉되는 범위에서 {wording}."},
                         (1994, "므", 1713))
    assert f["explicit"] == [] and f["soft"]
    out = ps.check_status(
        key=(1994, "므", 1713), co_keys=[], case_text="94므1713", target_row=R_94,
        search=lambda p: {"total": 2, "rows": [R_2013, R_94]},
        service=lambda pid: {"판례내용": f"대법원 1995. 5. 23. 선고 94므1713 판결은 이 판결과 저촉되는 범위에서 {wording}."})
    assert out["overruling_status"] == ps.POSSIBLE and out["leads"][0]["wording"] == "soft_change_wording"


def test_by_id_and_validation(status):
    out = status(id="187486")           # the 전원합의체 decision itself: nothing later cites it with a marker
    assert out["status"] == "ok" and out["target"]["case_number"] == "2013므2250"
    assert out["overruling_status"] == ps.NONE_FOUND
    err = status()
    assert err["status"] == "error" and err["error_code"] == "VALIDATION_ERROR"
    bad = status(case_number="사건번호 없음")
    assert bad["error_code"] == "VALIDATION_ERROR" and bad["hints"]
    for junk in ("abc", "12x", "1; drop"):
        assert status(id=junk)["error_code"] == "VALIDATION_ERROR", junk


def test_unreadable_body_is_reported_not_hidden(status):
    FakeClient.body_missing = {"187486"}
    out = status(case_number="94므1713")
    assert out["overruling_status"] == ps.INCOMPLETE          # a candidate that could not be read is not "no overruling"
    assert out["searched_scope"]["unscannable"][0]["case_number"] == "2013므2250"


def test_upstream_failure_is_an_error_never_no_overruling(status, monkeypatch):
    def get(self, endpoint, params, response_type="JSON"):
        return {"status": "error", "error_code": "TIMEOUT", "message": "x", "request_id": "r"}

    monkeypatch.setattr(FakeClient, "get", get)
    out = status(case_number="94므1713")
    assert out["status"] == "error" and out["error_code"] == "TIMEOUT"
    assert "overruling_status" not in out


def test_scan_budget_is_bounded(status, monkeypatch):
    many = [row(f"20{10 + i}므{100 + i}", f"20{10 + i}.01.01", str(500 + i), kind="전원합의체 판결") for i in range(8)]
    LISTS[("q", "94므1713")] = many + [R_94]
    try:
        out = status(case_number="94므1713", max_scan=2)
    finally:
        LISTS[("q", "94므1713")] = [R_2013, R_2002, R_98, R_94]
    scope = out["searched_scope"]
    assert len(scope["scanned"]) + len(scope["unscannable"]) == 2 and len(scope["not_scanned_en_banc"]) == 6
    assert out["upstream_calls"] <= 1 + 1 + 2
    assert any("본문을 확인했습니다" in c for c in out["caveats"])
    assert out["overruling_status"] == ps.INCOMPLETE and "읽지 않은 후보" in out["statement"]


def test_policy_entry_and_registration():
    from lexlink.tool_policy import TOOL_POLICIES
    tools = {t.name for t in server_mod.create_server()._tool_manager.list_tools()}
    assert "prec_status" in tools and TOOL_POLICIES["prec_status"]["category"] == "precedent"
    assert TOOL_POLICIES["prec_status"]["evidence"] == "heuristic"


@pytest.mark.parametrize("tail", [
    "이 판결이 대법원 1995. 5. 23. 선고 94므1713 판결을 변경하고 있는 것이 아니다.",
    "대법원 1995. 5. 23. 선고 94므1713 판결을 변경한 것이 아니다.",
    "대법원 1995. 5. 23. 선고 94므1713 판결을 변경하는 것이 아니다.",
])
def test_not_changing_wording_is_not_evidence(tail):
    out = ps.find_evidence({"판례내용": tail}, (1994, "므", 1713))
    assert out["explicit"] == []


# ---- #157: next_step on the tool response -------------------------------------------------------------------

def _canned_leads(monkeypatch, leads):
    real = ps.check_status

    def fake(**kw):
        out = real(**kw)
        return {**out, "overruling_status": ps.POSSIBLE, "evidence": [], "leads": leads}
    monkeypatch.setattr(ps, "check_status", fake)


def _lead(no, pid, wording="unparsed_change_declaration"):
    return {"source": {"case_number": no, "id": pid}, "wording": wording, "cited_as": {"verb_text": "폐기하는 바이다"}}


def test_next_step_field_mirrors_the_statement(status, monkeypatch):
    _canned_leads(monkeypatch, [_lead("2013므2250", "187486"), _lead("2015다9", "")])
    out = status(case_number="94므1713")
    assert out["overruling_status"] == ps.POSSIBLE
    assert out["next_step"] == [
        {"tool": "prec_service", "args": {"id": "187486", "sections": "full", "max_chars": 20000},
         "case_number": "2013므2250"},
        {"tool": "prec_search", "args": {"nb": "2015다9"}, "case_number": "2015다9",
         "then": {"tool": "prec_service", "args": {"sections": "full", "max_chars": 20000}}}]
    assert ('2013므2250(prec_service(id="187486", sections="full", max_chars=20000)), 2015다9(prec_search(nb="2015다9")로 '
            '판례일련번호를 찾은 뒤 prec_service(id=<판례일련번호>, sections="full", max_chars=20000)).') in out["statement"]
    assert "변경 여부는 확인 필요입니다." in out["statement"]


def test_next_step_field_is_capped_at_three(status, monkeypatch):
    _canned_leads(monkeypatch, [_lead(f"201{i}다{i + 1}", str(100 + i)) for i in range(5)])
    out = status(case_number="94므1713")
    assert [s["args"]["id"] for s in out["next_step"]] == ["100", "101", "102"]
    assert out["statement"].endswith(" 여기 적지 않은 판결 2건도 leads에서 같은 방법으로 확인하세요.")


def test_no_next_step_without_a_settling_call(status, monkeypatch):
    for case in ("94므1713", "92다17754"):   # overruled_found, clean no_overruling_found
        out = status(case_number=case)
        assert "next_step" not in out and "확정하려면" not in out["statement"]
    assert status(case_number="94므1713")["statement"] == (
        "94므1713: 이후 전원합의체 판결 1건이 이 판례를 변경한다고 표시한 근거가 있습니다(evidence 참조). 인용된 원문을 확인하세요.")
    _canned_leads(monkeypatch, [_lead("2013므2250", "", wording="soft_change_wording")])   # soft lead, no id
    get_cache().invalidate()
    out = status(case_number="94므1713")
    assert out["overruling_status"] == ps.POSSIBLE and "next_step" not in out and "확정하려면" not in out["statement"]
