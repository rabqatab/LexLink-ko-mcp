"""law_constitutional_check: 헌재 decisions on a law article, outcome from the 주문 (offline).

tests/fixtures/detc_orders_live.json holds the verbatim 주문 of real decisions (law.go.kr detc_service,
read 2026-11-01; the 한정위헌 / 한정합헌 orders of #107 read 2026-12-15); detc_service_trimmed.json holds two
trimmed full responses.
"""

import json
import pathlib

import pytest

import lexlink.server as server_mod
from lexlink import constitutional as cn
from lexlink.cache import get_cache
from lexlink.upstream_count import count_upstream_call

pytestmark = pytest.mark.unit

FIX = pathlib.Path(__file__).parent / "fixtures"
ORDERS = json.loads((FIX / "detc_orders_live.json").read_text(encoding="utf-8"))
TRIMMED = json.loads((FIX / "detc_service_trimmed.json").read_text(encoding="utf-8"))


def by_case(no):
    return next((i, v) for i, v in ORDERS.items() if v["case_number"] == no)


def row(no):
    i, v = by_case(no)
    return {"헌재결정례일련번호": i, "사건번호": no, "종국일자": v["decision_date"], "사건명": v["case_name"]}


def body(no):
    i, v = by_case(no)
    return {"사건번호": no, "종국일자": v["decision_date"], "사건명": v["case_name"],
            "심판대상조문": v["target_provisions"], "판시사항": "", "전문": f"【주　　문】{v['order']}【이　　유】1. 사건개요"}


@pytest.mark.parametrize("title,law,art,branch,expected", [
    ("형법 제241조 위헌소원", "형법", 241, 0, True),
    ("형법 제241조 제1항 위헌확인", "형법", 241, 0, True),
    ("구 형법 제241조 위헌소원", "형법", 241, 0, True),
    ("민법(2005. 3. 31. 법률 제7427호로 개정된 것) 제847조 제1항 위헌소원", "민법", 847, 0, True),
    ("민법 제844조 제2항 등 위헌확인", "민법", 844, 0, True),
    ("관세법 제241조 제1항 등 위헌소원", "형법", 241, 0, False),
    ("군형법 제241조 위헌소원", "형법", 241, 0, False),
    ("민법 시행령 제1118조 위헌확인", "민법", 1118, 0, False),
    ("형법 제2410조 위헌소원", "형법", 241, 0, False),
    ("형법 제241조의2 위헌소원", "형법", 241, 0, False),
    ("형법 제241조의2 위헌소원", "형법", 241, 2, True),
    ("민법 제847조 제1항 위헌제청", "형법", 847, 0, False),
])
def test_title_names_article(title, law, art, branch, expected):
    assert cn.title_names_article(title, law, art, branch) is expected


@pytest.mark.parametrize("case,article,outcome,specific", [
    ("2009헌바17", 241, "위헌", True),                     # 형법 제241조(간통) 2015-02-26
    ("2007헌가17", 241, "합헌", True),                     # 2008-10-30
    ("2015헌바67", 241, "각하", False),
    ("95헌가14", 847, "헌법불합치", True),                 # 민법 제847조 제1항 1997-03-27
    ("2012헌바357", 847, "합헌", True),                    # 2015-03-26, rewritten provision
    ("95헌가6", 809, "헌법불합치", True),                  # 민법 제809조 제1항 (동성동본 금혼) 1997-07-16
    ("2018헌바115", 809, "합헌", True),                    # same 주문: 제809조 합헌, 제815조 헌법불합치
    ("2018헌바115", 815, "헌법불합치", True),
    ("2013헌마623", 844, "헌법불합치", True),
    ("2017헌바127", 270, "헌법불합치", True),              # 형법 제269조 제1항, 제270조 제1항 중 ‘의사’ (list of two articles)
    ("2017헌바127", 269, "헌법불합치", True),
    ("2020헌가4", 1118, "헌법불합치", True),               # 민법 제1112조 제1호부터 제3호 및 제1118조
    ("2020헌가4", 1113, "합헌", True),
    ("2020헌가4", 1112, "위헌/헌법불합치", True),          # 제4호 위헌, 제1호~제3호 헌법불합치
    ("2015헌마924", 14, "위헌", True),
])
def test_classify_real_orders(case, article, outcome, specific):
    i, v = by_case(case)
    got = cn.classify_order(v["order"], article, 0, "민법" if case[:4] in ("2018", "2013", "2020", "2012", "95헌가") and case != "2017헌바127" else None)
    labels = "/".join(dict.fromkeys(o["outcome"] for o in got["outcomes"]))
    assert labels == outcome
    assert got["article_specific"] is specific


def test_mixed_outcome_sentence_is_split_per_article():
    order = "민법 제1조는 헌법에 위반되지 아니하나 제2조는 헌법에 위반된다. 제3조 및 제4조는 헌법에 합치되지 아니한다."
    assert [o["outcome"] for o in cn.classify_order(order, 1, 0, "민법")["outcomes"]] == ["합헌"]
    assert [o["outcome"] for o in cn.classify_order(order, 2, 0, "민법")["outcomes"]] == ["위헌"]
    for art in (3, 4):
        assert [o["outcome"] for o in cn.classify_order(order, art, 0, "민법")["outcomes"]] == ["헌법불합치"]


def test_adverse_order_without_an_article_is_needs_review_not_adverse():
    fields = {"사건번호": "99헌가1", "종국일자": "20000101", "사건명": "민법 제5조 위헌제청",
              "전문": "【주　문】심판대상조항은 헌법에 위반된다.【이　유】1."}
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, fields, 5, 0, "민법")
    assert rec["article_specific"] is False and rec["adverse"] is False and rec["needs_review"] is True


def test_sibling_regulation_sentences_are_not_attributed_to_the_law():
    order = "민법 시행령 제1118조는 헌법에 위반된다."
    assert cn.classify_order(order, 1118, 0, "민법")["outcomes"] == []


def test_extract_order_both_bracket_styles():
    for i in ("44928", "137419"):
        fields = TRIMMED[i]["DetcService"]
        order = cn.extract_order(fields)
        assert order and "헌법에" in order and "이유" not in order[:5]


def test_resolve_official_name():
    rows = [{"법령명한글": "난민법", "법령약칭명": ""}, {"법령명한글": "민법", "법령약칭명": ""},
            {"법령명한글": "가족관계의 등록 등에 관한 법률", "법령약칭명": "가족관계등록법"}]
    assert cn.resolve_official_name("민법", rows) == ("민법", "exact")
    assert cn.resolve_official_name("가족관계등록법", rows) == ("가족관계의 등록 등에 관한 법률", "abbreviation")
    assert cn.resolve_official_name("가족관계등록", rows) is None
    assert cn.resolve_official_name("없는법", rows) is None


# ---- tool ------------------------------------------------------------------------------------

NOISE = [
    {"헌재결정례일련번호": "999", "사건번호": "2022헌바187", "종국일자": "2025.10.23",
     "사건명": "특정범죄 가중처벌 등에 관한 법률 제6조 제5항 등 위헌소원"},
    {"헌재결정례일련번호": "998", "사건번호": "2013헌바388", "종국일자": "2015.10.21", "사건명": "관세법 제241조 제1항 등 위헌소원"},
]
# #110: rows titled for another law are candidates now; these two are read and dropped (their 주문 does not
# name 형법 제241조). Synthetic 주문, not live text.
ORDERS["999"] = {"case_number": "2022헌바187", "decision_date": "20251023", "target_provisions": "",
                 "case_name": NOISE[0]["사건명"], "order": "특정범죄 가중처벌 등에 관한 법률 제6조 제5항은 헌법에 위반되지 아니한다."}
ORDERS["998"] = {"case_number": "2013헌바388", "decision_date": "20151021", "target_provisions": "",
                 "case_name": NOISE[1]["사건명"], "order": "관세법 제241조 제1항은 헌법에 위반되지 아니한다."}
FAM = "가족관계의 등록 등에 관한 법률"
LISTS = {
    "형법 제241조": NOISE + [row(n) for n in ("2015헌바67", "2009헌바17", "2014헌마276", "2013헌바357", "2013헌마362", "2007헌가17")],
    # 형법 제270조 is in the 주문 of 2017헌바127 (사건명: 형법 제269조 제1항 등)
    "형법 제270조": [row("2017헌바127"), row("2010헌바402")],
    # 민법 제1118조: 사건명 names 제1112조 / 제1113조 / 제809조; 2022헌마399 (제809조, 각하) has no 제1118조 in its 주문
    "민법 제1118조": [row("2020헌가4"), row("2012헌바467"), row("2022헌마399")],
    "민법 제815조": [row("2018헌바115")],
    f"{FAM} 제14조": [row(n) for n in ("2015헌마924", "2021헌마130", "2020헌마844", "2020헌마505")],
    "민법 제1조": [],
}
def lrow(name, lid, abbr=""):
    return {"법령명한글": name, "법령약칭명": abbr, "법령ID": lid, "법령구분명": "법률", "소관부처명": "법무부",
            "현행연혁코드": "현행", "법령일련번호": "1" + lid, "시행일자": "20260101", "공포일자": "20250101"}


LAW_ROWS = {
    "민법": [lrow("난민법", "011111"), lrow("민법", "001706"), lrow("민법 시행령", "001707")],
    "형법": [lrow("형법", "001692")],
    "가족관계등록법": [lrow(FAM, "010444", "가족관계등록법")],
    FAM: [lrow(FAM, "010444", "가족관계등록법")],
    # 상법 hidden behind longer names on a full first page (연혁 rows of other laws); 현행 only (nw=3) has it
    "상법": [lrow(f"{p}상법", f"02{i:04d}") for i, p in enumerate(["해", "선원", "보", "국가배"] * 25)],
    ("상법", "3"): [lrow("해상법", "020000"), lrow("상법", "001702")],
}
LISTS["상법 제2조"] = []
# #81: a registered 법령약칭명 that is not in the local alias table: target=eflaw does not find it,
# target=law matches 법령약칭명
DEMO = "집회 및 시위에 관한 법률"
LAW_ROWS[("집시법", "law")] = [lrow(DEMO, "001234", "집시법")]
LAW_ROWS[DEMO] = [lrow(DEMO, "001234", "집시법")]
# #107: 2011헌가29 and 2010헌가2 are 한정위헌 ("…에 적용하는 한 헌법에 위반된다"), 2008헌가25 헌법불합치
LISTS[f"{DEMO} 제10조"] = [row(n) for n in ("2011헌가29", "2010헌가2", "2008헌가25")]


class FakeClient:
    calls: list = []
    fail = None
    totals: dict = {}
    bad_body: set = set()

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        count_upstream_call()   # as LawAPIClient._get does (the tool adds its name-search calls from this counter)
        if FakeClient.fail:
            return dict(FakeClient.fail)
        if endpoint == "/DRF/lawSearch.do":
            if params.get("target") in ("law", "eflaw"):
                rows = LAW_ROWS.get((params["query"], params.get("nw")), LAW_ROWS.get(params["query"], []))
                if params.get("target") == "law" and (params["query"], "law") in LAW_ROWS:
                    rows = LAW_ROWS[(params["query"], "law")]
                if params.get("nw") == "3" and (params["query"], "3") not in LAW_ROWS:
                    rows = [r for r in rows if r["법령명한글"] == params["query"]]
                raw = {"LawSearch": {"totalCnt": str(len(rows)), "law": rows}}
            else:
                q = params["query"].strip('"')
                rows = LISTS.get(q, [])
                raw = {"DetcSearch": {"totalCnt": str(FakeClient.totals.get(q, len(rows))), "Detc": rows}}
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(raw, ensure_ascii=False)}
        i = str(params["ID"])
        if i in FakeClient.bad_body:
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": "<html>점검</html>"}
        if i not in ORDERS:
            return {"status": "error", "error_code": "NOT_FOUND", "message": "일치하는 헌재결정례가 없습니다", "request_id": "f"}
        return {"status": "ok", "request_id": "f", "upstream_type": "JSON",
                "raw_content": json.dumps({"DetcService": body(ORDERS[i]["case_number"])}, ensure_ascii=False)}


@pytest.fixture
def check(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    FakeClient.calls, FakeClient.fail, FakeClient.totals, FakeClient.bad_body = [], None, {}, set()
    get_cache().invalidate()
    server = server_mod.create_server()
    return lambda **kw: server._tool_manager.get_tool("law_constitutional_check").fn(**kw)


def test_adultery_article_struck_down_is_found_as_a_lead(check):
    out = check(law_name="형법", article=241)
    assert out["status"] == "ok" and out["decision_status"] == "adverse_decision_found"
    adv = out["adverse_decisions"]
    assert [a["case_number"] for a in adv] == ["2009헌바17"] and adv[0]["outcome"] == "위헌"
    assert adv[0]["decision_date"] == "20150226" and adv[0]["article_specific"] is True
    assert "제241조는 헌법에 위반된다" in adv[0]["order"]
    assert {d["case_number"] for d in out["decisions"]} == {"2015헌바67", "2009헌바17", "2014헌마276", "2013헌바357", "2013헌마362", "2007헌가17"}
    assert next(d for d in out["decisions"] if d["case_number"] == "2007헌가17")["outcome"] == "합헌"
    # tiers 1, 2, then (#110) the two rows titled for another law (the one naming 제241조 first): read and dropped
    assert [d["case_number"] for d in out["searched_scope"]["dropped_no_article_in_order"]] == ["2013헌바388", "2022헌바187"]
    assert out["searched_scope"]["other_title_rows_from_phrase_search"] == 2 and out["searched_scope"]["candidates"] == 8
    assert out["upstream_calls"] == 2 + 8
    assert any("in_force는 바꾸지 않습니다" in c for c in out["caveats"])
    assert any("결정 이후 개정" in c for c in out["caveats"])        # the current text may have been amended


@pytest.mark.parametrize("law,art,case,outcome", [
    ("형법", 270, "2017헌바127", "헌법불합치"),          # 사건명 says 제269조 제1항 등
    ("민법", 1118, "2020헌가4", "헌법불합치"),           # 사건명 says 제1112조 등
    ("민법", 815, "2018헌바115", "헌법불합치"),          # 사건명 says 제809조 제1항 등
    ("가족관계등록법", 14, "2015헌마924", "위헌"),       # abbreviation of the official name
])
def test_article_decided_in_a_decision_titled_for_another_article_is_found(check, law, art, case, outcome):
    out = check(law_name=law, article=art)
    assert out["decision_status"] == "adverse_decision_found", out["statement"]
    got = next(d for d in out["adverse_decisions"] if d["case_number"] == case)
    assert got["outcome"] == outcome and got["article_specific"] is True


def test_decisions_titled_for_the_law_but_not_deciding_the_article_are_dropped(check):
    out = check(law_name="민법", article=1118)
    sc = out["searched_scope"]
    assert [d["case_number"] for d in sc["dropped_no_article_in_order"]] == ["2022헌마399"]
    assert next(d for d in out["decisions"] if d["case_number"] == "2012헌바467")["outcome"] == "합헌"


def test_abbreviation_is_resolved_and_reported(check):
    out = check(law_name="가족관계등록법", article=14)
    assert out["searched_scope"]["law_name_official"] == FAM and out["searched_scope"]["law_name_resolved_by"] == "abbreviation"
    assert any("약칭" in c for c in out["caveats"])


def test_unknown_law_name_is_an_error_never_clean(check):
    out = check(law_name="없는법률명", article=1)
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and "decision_status" not in out
    assert out["reason"] == "LAW_NOT_FOUND"


def test_strict_name_resolution_finds_sangbeop_behind_longer_names(check):
    # #78 resolver: the first page is 100 rows of longer names (no exact 상법) -> nw=3 retry
    out = check(law_name="상법", article=2)
    assert out["status"] == "ok" and out["searched_scope"]["law_name_official"] == "상법"
    assert out["searched_scope"]["law_name_resolved_by"] == "exact"
    assert any(p.get("nw") == "3" for _, p in FakeClient.calls if p.get("target") == "eflaw")


def test_no_exact_name_is_law_not_found_with_candidates(check):
    # 민법 시행규칙 is not on the list: no containment match (난민법 / 민법 시행령 are not taken)
    LAW_ROWS["민법 시행규칙"] = [lrow("난민법 시행규칙", "011112"), lrow("민법 시행령", "001707")]
    try:
        out = check(law_name="민법 시행규칙", article=1)
    finally:
        del LAW_ROWS["민법 시행규칙"]
    assert out["status"] == "error" and out["reason"] == "LAW_NOT_FOUND" and "decision_status" not in out
    assert isinstance(out.get("candidates"), list)


def test_malformed_name_search_body_is_an_upstream_error(check, monkeypatch):
    real = FakeClient.get

    def get(self, endpoint, params, response_type="JSON"):
        if endpoint == "/DRF/lawSearch.do" and params.get("target") == "eflaw":
            FakeClient.calls.append((endpoint, dict(params)))
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": "{}"}
        return real(self, endpoint, params, response_type)
    monkeypatch.setattr(FakeClient, "get", get)
    out = check(law_name="형법", article=241)
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR" and "decision_status" not in out


def test_budget_unread_candidates_make_it_incomplete(check):
    out = check(law_name="형법", article="제241조", max_scan=2)
    sc = out["searched_scope"]
    assert sc["scanned"] == 2 and len(sc["not_scanned"]) == 6 and out["upstream_calls"] == 2 + 2
    assert sc["other_title_rows_not_scanned"] == 2
    assert out["decision_status"] in ("adverse_decision_found", "incomplete_search")
    assert any(c.startswith("읽지 않은 후보 6건은 searched_scope.not_scanned에 있습니다") for c in out["caveats"])
    assert sc["not_scanned_by_title"] == {"article_in_title": 4, "law_in_title": 0, "other_review_title": 2,
                                          "no_review_title": 0, "no_review_title_etc": 0}
    LISTS["형법 제999조"] = [row(n) for n in ("2015헌바67", "2014헌마276")]
    ORDERS_TITLE = {"형법 제999조": "형법 제999조 위헌소원"}
    try:
        for r in LISTS["형법 제999조"]:
            r["사건명"] = ORDERS_TITLE["형법 제999조"]
        none_found = check(law_name="형법", article=999, max_scan=1)
    finally:
        del LISTS["형법 제999조"]
    assert none_found["decision_status"] == "incomplete_search"
    # #138: the decisions read come first, the unread part after it in neutral wording
    assert none_found["statement"].startswith("형법 제999조: 읽은 결정 1건: 각하 1, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건. "
                                              "후보 2건 중 1건을 읽었습니다(이 조문을 다룬 결정 1건). 읽지 않은 후보 1건(사건명에 이 조문 1건).")
    assert "있습니다(incomplete_search). 결과는 읽은 결정에 한합니다" in none_found["statement"] and "판단할 수 없" not in none_found["statement"]


def test_truncated_search_list_is_incomplete(check):
    FakeClient.totals["민법 제1조"] = 250
    out = check(law_name="민법", article=1)
    assert out["decision_status"] == "incomplete_search" and out["searched_scope"]["list_truncated"] is True


def test_no_candidates_complete_search_is_not_a_clean_bill(check):
    out = check(law_name="민법", article=1)
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"
    assert out["statement"].endswith("검색 범위 밖의 결정은 확인하지 않았습니다.") and "아닙니다" not in out["statement"]
    # #138: the "단서(lead)" caveat only for adverse / needs_review
    assert not any("단서(lead)" in c for c in out["caveats"])


def test_unreadable_body_is_an_error(check):
    FakeClient.bad_body = {by_case("2009헌바17")[0]}
    out = check(law_name="형법", article=241)
    assert out["status"] == "error" and "decision_status" not in out


def test_upstream_failure_is_error(check):
    FakeClient.fail = {"status": "error", "error_code": "TIMEOUT", "message": "x", "request_id": "r"}
    out = check(law_name="형법", article=241)
    assert out["status"] == "error" and out["error_code"] == "TIMEOUT" and "decision_status" not in out


def test_validation(check):
    assert check(law_name="", article=1)["error_code"] == "VALIDATION_ERROR"
    assert check(law_name="형법", article="")["error_code"] == "VALIDATION_ERROR"


def test_policy():
    from lexlink.tool_policy import TOOL_POLICIES
    assert TOOL_POLICIES["law_constitutional_check"]["category"] == "constitutional"


# ---- 2009헌바106 (민법 제1008조): old 전문 without brackets (integration review M3) ----

OLD_JEONMUN = (
    "사      건      2009헌바106  민법 제1008조 등 위헌소원청  구  인      김○갑당해사건      "
    "대전지방법원 서산지원 2005가단9038 소유권이전등기주           문이 사건 심판청구를 각하한다.이           유"
    "기록에 의하면, 청구인은 변호사를 대리인으로 선임하지 아니한 채 이 사건 심판청구를 하였고 ..."
)


def test_extract_order_spaced_old_form():
    assert cn.extract_order({"전문": OLD_JEONMUN}) == "이 사건 심판청구를 각하한다."
    rec = cn.decision_record({"사건번호": "2009헌바106", "사건명": "민법 제1008조 등 위헌소원"},
                             {"전문": OLD_JEONMUN, "사건번호": "2009헌바106"}, 1008, 0, "민법")
    assert rec["outcome"] == "각하" and not rec["needs_review"]


def test_unreadable_order_is_never_clean():
    row = {"헌재결정례일련번호": "1", "사건번호": "2000헌바1", "사건명": "민법 제1008조 위헌소원", "종국일자": "2000.01.01"}
    res = cn.check_article(
        law_name="민법", article=1008, branch=0,
        search=lambda p: {"total": 1, "rows": [row]},
        service=lambda i: {"전문": "본문 없음", "사건번호": "2000헌바1", "사건명": row["사건명"]})
    # #138: no 주문 and no 판시사항 to read it from: "주문 미제공" (read, not usable), incomplete, never clean, and not
    # a review of the whole answer
    assert not res["decisions"] and res["searched_scope"]["unscannable"][0]["reason"].startswith("주문 미제공")
    assert res["decision_status"] == cn.INCOMPLETE


def test_registered_abbreviation_outside_alias_table(check):
    out = check(law_name="집시법", article=10)
    assert out["status"] == "ok", out
    sc = out["searched_scope"]
    assert sc["law_name_official"] == DEMO and sc["law_name_resolved_by"] == "abbreviation"
    assert any("약칭" in c for c in out["caveats"])
    assert sum(1 for _, p in FakeClient.calls if p.get("target") == "law") == 1


# ---- #107: 한정위헌 / 한정합헌 are told apart from 단순위헌 / 합헌 ----

@pytest.mark.parametrize("case,law,article,branch,outcome", [
    # 한정위헌, "…에 적용하는 한 헌법에 위반된다" (read as plain 위헌 before #107)
    ("2010헌가2", DEMO, 10, 0, "한정위헌"),
    ("2010헌가2", DEMO, 23, 0, "한정위헌"),
    ("2011헌가29", DEMO, 10, 0, "한정위헌"),
    ("2011헌가29", DEMO, 20, 0, "한정위헌"),
    # 한정위헌, "…포함되는 것으로 해석하는 한 헌법에 위반된다"
    ("2011헌바117", "형법", 129, 0, "한정위헌"),
    # 헌법불합치 and 단순위헌 unchanged
    ("2008헌가25", DEMO, 10, 0, "헌법불합치"),
    ("2009헌바17", "형법", 241, 0, "위헌"),
    ("2015헌마924", FAM, 14, 0, "위헌"),
    # 한정합헌, "…로 해석하는 한[,] [각] 헌법에 위반되지 아니한다" / "그러한 해석하에 헌법에 위반되지 아니한다"
    ("89헌가118", "도로교통법", 50, 0, "한정합헌"),
    ("89헌가118", "도로교통법", 111, 0, "한정합헌"),
    ("89헌마38", "상속세법", 32, 2, "한정합헌"),
    ("94헌가8", "증권거래법", 197, 0, "한정합헌"),
    ("89헌가104", "군사기밀보호법", 6, 0, "한정합헌"),
    # 92헌바6: 1. 제7조 한정합헌 (개정 전), 2. 제7조 합헌 (개정 후) and 제4조 … 나목 한정합헌
    ("92헌바6", "국가보안법", 7, 0, "한정합헌/합헌"),
    ("92헌바6", "국가보안법", 4, 0, "한정합헌"),
    ("92헌바6", "국가보안법", 6, 0, "합헌"),
    # plain 합헌 unchanged
    ("2007헌가17", "형법", 241, 0, "합헌"),
])
def test_limited_holdings_real_orders(case, law, article, branch, outcome):
    _, v = by_case(case)
    got = cn.classify_order(v["order"], article, branch, law)
    assert "/".join(dict.fromkeys(o["outcome"] for o in got["outcomes"])) == outcome
    assert got["article_specific"] is True


@pytest.mark.parametrize("order,article,outcome", [
    # a qualifier in one clause must not swallow the next clause's plain 위헌
    ("합성법 제1조는 갑으로 해석하는 한 헌법에 위반되지 아니하고, 제2조는 헌법에 위반된다.", 1, "한정합헌"),
    ("합성법 제1조는 갑으로 해석하는 한 헌법에 위반되지 아니하고, 제2조는 헌법에 위반된다.", 2, "위헌"),
    # "범위에서" inside a quoted provision is not a 한정 qualifier
    ("합성법 제3조 중 ‘대통령령으로 정하는 범위에서’ 부분은 헌법에 위반된다.", 3, "위헌"),
    ("합성법 제3조는 을의 범위 내에서 헌법에 위반된다.", 3, "한정위헌"),
    ("합성법 제4조는 병에 적용되는 한 헌법에 위반된다.", 4, "한정위헌"),
    ("합성법 제4조를 정을 포함하는 것으로 해석하는 것은 헌법에 위반된다.", 4, "한정위헌"),
    ("합성법 제5조 중 ‘무’ 부분은 헌법에 위반된다.", 5, "위헌"),            # 일부위헌 is still 단순위헌 of that part
    ("합성법 제6조는 헌법에 위반되지 아니한다.", 6, "합헌"),
    ("합성법 제7조는 헌법에 합치되지 아니한다.", 7, "헌법불합치"),
    ("합성법 제9조는 기의 해석한도 내에서 헌법에 위반된다.", 9, "한정위헌"),   # "해석하는 한도내에서" form (96헌마172)
    ("합성법 제9조는 기로 해석하는 한 이는 헌법에 위반된다.", 9, "한정위헌"),   # filler "이는" (2002헌바1)
    ("합성법 제9조는 기로 해석하는 한, 합성법 제9조는 헌법에 위반된다.", 9, "한정위헌"),   # restated subject
    ("합성법 제9조를 기에 적용하는 것은 헌법에 위반된다.", 9, "한정위헌"),     # 89헌가97
    ("합성법 제9조는 기에 대하여도 이를 적용하는 것이 헌법에 위반된다.", 9, "한정위헌"),   # 92헌가6
    ("합성법 제9조는 기로 해석하는 한도 내에서 헌법에 위반되지 아니하고, 제8조는 헌법에 위반된다.", 8, "위헌"),
    ("합성법 제10조는 헌법에 합치되지 아니함을 확인한다.", 10, "헌법불합치"),
    ("합성법 제10조는 헌법에 합치하지 아니한다.", 10, "헌법불합치"),
    ("합성법 제11조는 헌법에 위반됨을 확인한다.", 11, "위헌"),
    ("합성법 제12조는 헌법에 위반된다고 선언할 수 없다.", 12, "합헌"),        # 위헌 정족수 미달 (90헌바22)
    ("합성법 제13조에 대한 심판청구를 기각하고, 나머지 심판청구를 각하한다.", 13, "기각"),
])
def test_limited_holdings_synthetic(order, article, outcome):
    got = cn.classify_order(order, article, 0, "합성법")
    assert "/".join(dict.fromkeys(o["outcome"] for o in got["outcomes"])) == outcome


def test_limited_unconstitutional_record_is_adverse_but_not_void():
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2010헌가2"), 10, 0, DEMO)
    assert rec["outcome"] == "한정위헌" and rec["adverse"] is True and rec["limited_only"] is True
    assert rec["needs_review"] is False and "조문 전체가 효력을 잃은 것이 아니며" in rec["outcome_note"]
    plain = cn.decision_record({"헌재결정례일련번호": "2"}, body("2009헌바17"), 241, 0, "형법")
    assert plain["outcome"] == "위헌" and plain["adverse"] is True
    assert plain["limited_only"] is False and plain["outcome_note"] is None
    nonconf = cn.decision_record({"헌재결정례일련번호": "3"}, body("2008헌가25"), 10, 0, DEMO)
    assert nonconf["outcome"] == "헌법불합치" and nonconf["limited_only"] is False and nonconf["outcome_note"] is None


def test_limited_constitutional_record_is_not_adverse():
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("89헌가118"), 50, 0, "도로교통법")
    assert rec["outcome"] == "한정합헌" and rec["adverse"] is False and rec["needs_review"] is False
    assert rec["limited_only"] is False and "위헌 결정이 아닙니다(adverse 아님)" in rec["outcome_note"]


def test_assembly_act_article_10_tool_output(check):
    """#107 live repro (2026-12-15): 2011헌가29 / 2010헌가2 were reported as 위헌."""
    out = check(law_name=DEMO, article=10)
    assert out["decision_status"] == "adverse_decision_found"
    got = {d["case_number"]: (d["outcome"], d["adverse"], d["limited_only"]) for d in out["decisions"]}
    assert got == {"2011헌가29": ("한정위헌", True, True), "2010헌가2": ("한정위헌", True, True),
                   "2008헌가25": ("헌법불합치", True, False)}
    st = out["statement"]
    assert "헌법불합치·한정위헌 단서 3건 (한정위헌 2건, 헌법불합치 1건; 예: 2011헌가29, 20140424, 한정위헌)" in st
    assert "조문 전체가 효력을 잃은 것이 아닙니다" in st
    assert any("한정합헌" in c and "한정위헌" in c for c in out["caveats"])


def test_only_limited_holdings_statement(check):
    # the real 사건명 names 특정범죄가중법 (no 형법 tier); a synthetic 사건명 puts it in tier 1
    LISTS["형법 제129조"] = [dict(row("2011헌바117"), 사건명="형법 제129조 제1항 위헌소원")]
    try:
        out = check(law_name="형법", article=129)
    finally:
        del LISTS["형법 제129조"]
    assert out["decision_status"] == "adverse_decision_found"
    assert out["statement"].startswith("형법 제129조: 헌재 결정 중 한정위헌 단서 1건")
    assert "조문 전체가 효력을 잃은 것이 아닙니다" in out["statement"]
    # citation_verdicts passes this statement through: it must never say 효력 상실
    assert "효력 상실" not in out["statement"] and "효력 상실" not in out["decisions"][0]["outcome_note"]


def test_plain_adverse_statement_has_no_limited_wording(check):
    out = check(law_name="형법", article=241)
    assert "위헌·헌법불합치 단서 1건" in out["statement"] and "한정위헌" not in out["statement"]


# ---- #107 review: more 한정 forms, 확인 forms, 정족수 미달, inner references, quoted sentence ends ----

GACHUK = "가축분뇨의 관리 및 이용에 관한 법률"


@pytest.mark.parametrize("case,law,article,outcome", [
    ("96헌마172", "헌법재판소법", 68, "한정위헌"),     # "…해석하는 한도내에서, 헌법재판소법 제68조 제1항은 헌법에 위반된다"
    ("2002헌바1", "국민의료보험법", 41, "한정위헌"),   # "…해석하는 한 이는 헌법에 위반된다"
    ("89헌가97", "국유재산법", 5, "한정위헌"),         # "…에 대하여 적용하는 것은 헌법에 위반된다"
    ("92헌가6", "지방재정법", 74, "한정위헌"),         # "…이를 적용하는 것이 헌법에 위반된다"
    ("2024헌바22", DEMO, 22, "헌법불합치"),            # "…헌법에 합치되지 아니함을 확인한다" (was 각하, unattributed)
    # 2024헌바22 for 집시법 제6조 (합헌 in sentence 2) moved to test_part_inner_next_to_own_holding_is_review_real
    ("2021헌바301", "공직선거법", 90, "헌법불합치"),
    ("2021헌바301", "공직선거법", 256, "헌법불합치"),
    ("2021헌바301", "공직선거법", 58, "합헌"),
    ("99헌바54", "상속세법", 9, "헌법불합치"),          # "헌법에 합치하지 아니한다"
    ("90헌바22", "1980년해직공무원의보상등에관한특별조치법", 2, "합헌"),   # 위헌 정족수 미달
    ("90헌바22", "1980년해직공무원의보상등에관한특별조치법", 5, "합헌"),
    ("2010헌가10", GACHUK, 52, "위헌"),               # a quoted '…과한다."는 부분' no longer splits the sentence
    ("2009헌바297", "민사소송법", 399, "합헌"),
])
def test_review_round_real_orders(case, law, article, outcome):
    _, v = by_case(case)
    got = cn.classify_order(v["order"], article, 0, law)
    assert "/".join(dict.fromkeys(o["outcome"] for o in got["outcomes"])) == outcome
    assert got["article_specific"] is True and got["needs_review"] is False


@pytest.mark.parametrize("case,law,article", [
    ("2002헌바1", "국민의료보험법", 2),     # (… 부칙 제2조에 의하여 …) in parentheses
    ("92헌가6", "지방재정법", 72),          # "제74조 제2항은 같은 법 제72조 제2항에 정한 …"
    ("2011헌바117", "제주특별자치도 설치 및 국제자유도시 조성을 위한 특별법", 299),  # "제129조 제1항의 ‘공무원’에 … 제299조 제2항의 …"
])
def test_inner_references_are_review_not_outcomes(case, law, article):
    _, v = by_case(case)
    got = cn.classify_order(v["order"], article, 0, law)
    assert got["article_specific"] is False and got["needs_review"] is True
    assert got["review_reason"] == "inner_reference"
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body(case), article, 0, law)
    assert rec["adverse"] is False and rec["needs_review"] is True and "다른 조문의 일부" in rec["needs_review_reason"]


def test_inner_reference_synthetic():
    order = "합성법 제1조 중 제2조의 갑에 을이 포함되는 것으로 해석하는 한 헌법에 위반된다."
    one = cn.classify_order(order, 1, 0, "합성법")
    assert [o["outcome"] for o in one["outcomes"]] == ["한정위헌"] and one["article_specific"] is True
    two = cn.classify_order(order, 2, 0, "합성법")
    assert two["article_specific"] is False and two["needs_review"] is True
    # a list item after "중 …" is a subject again
    order = "합성법 제1조 본문 중 ‘갑’에 관한 부분 및 제3조 제1호 중 ‘제1조 본문’ 가운데 ‘갑’에 관한 부분은 헌법에 위반된다."
    assert cn.classify_order(order, 3, 0, "합성법")["article_specific"] is True
    # a marker before the first article does not make it inner
    order = "이 사건 심판청구 중 합성법 제4조에 대한 부분은 이를 각하한다."
    got = cn.classify_order(order, 4, 0, "합성법")
    assert [o["outcome"] for o in got["outcomes"]] == ["각하"] and got["article_specific"] is True


def test_named_article_without_outcome_is_review_not_clean():
    order = "합성법 제5조 중 ‘갑’ 부분에 관하여 본다. 이 사건 심판청구를 각하한다."
    got = cn.classify_order(order, 5, 0, "합성법")
    assert got["article_specific"] is False and got["needs_review"] is True
    assert got["review_reason"] == "named_without_outcome"
    # a 주문 that does not name the article: the unattributed 각하 is still a clean 각하
    got = cn.classify_order("이 사건 심판청구를 각하한다.", 5, 0, "합성법")
    assert [o["outcome"] for o in got["outcomes"]] == ["각하"] and got["needs_review"] is False


def test_quorum_not_met_is_not_adverse():
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("90헌바22"), 2, 0, "1980년해직공무원의보상등에관한특별조치법")
    assert rec["outcome"] == "합헌" and rec["adverse"] is False and rec["needs_review"] is False
    assert "정족수" in rec["outcome_note"]


NSA = "국가보안법"
LAW_ROWS[NSA] = [lrow(NSA, "001523")]
LAW_ROWS[GACHUK] = [lrow(GACHUK, "009999")]
LISTS[f"{NSA} 제7조"] = [row("92헌바6")]
LISTS[f"{GACHUK} 제50조"] = [row("2010헌가10")]
# the real 사건명 names 감염병예방법 only (no tier); a synthetic 사건명 puts the decision in tier 1
LISTS[f"{DEMO} 제22조"] = [dict(row("2024헌바22"), 사건명=f"{DEMO} 제22조 제2항 등 위헌소원")]


def test_limited_constitutional_only_statement(check):
    out = check(law_name=NSA, article=7)
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"
    st = out["statement"]
    assert st.startswith("국가보안법 제7조: 읽은 결정 1건: 합헌(조건부)/합헌 1, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건.")
    assert "합헌(조건부)은 주문의 해석을 조건으로 한 합헌(한정합헌)입니다" in st
    note = out["decisions"][0]["outcome_note"]
    assert note.startswith("합헌(조건부, 한정합헌)") and "위헌일 수" not in note


def test_needs_review_statement_names_the_reason(check):
    ORDERS["990002"] = {"case_number": "2099헌가8", "decision_date": "20990101", "target_provisions": "",   # synthetic
                        "case_name": f"{GACHUK} 제51조 위헌제청",
                        "order": f"{GACHUK} 제52조의 ‘A’에 제51조의 B가 포함되는 것으로 해석하는 한 헌법에 위반된다."}
    LISTS[f"{GACHUK} 제51조"] = [row("2099헌가8")]
    try:
        out = check(law_name=GACHUK, article=51)
    finally:
        del LISTS[f"{GACHUK} 제51조"], ORDERS["990002"]
    assert out["decision_status"] == "needs_review"
    assert out["statement"].startswith(f"{GACHUK} 제51조: 읽은 결정 1건: 검토 필요 1, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건.")
    assert "검토 필요(needs_review): 2099헌가8(20990101)의 주문을 이 조문에 연결하지 못했습니다" in out["statement"]
    assert "다른 조문의 일부" in out["statement"]
    assert any("단서(lead)" in c for c in out["caveats"])


def test_other_provision_is_not_adverse(check):
    """#138: 2010헌가10 strikes 가축분뇨법 제52조 (the 양벌규정) "중 … 제50조 제5호 …" 부분; 제50조 itself is not decided."""
    out = check(law_name=GACHUK, article=50)
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"
    d = out["decisions"][0]
    assert (d["outcome"], d["adverse"], d["needs_review"]) == ("other_provision", False, False)
    assert d["decided_provision"].startswith("가축분뇨의 관리 및 이용에 관한 법률(2006. 9. 27. 법률 제8010호로 제정된 것) 제52조 중")
    assert d["decided_provision_outcome"] == "위헌" and "위헌" not in d["outcome"]
    assert "다른 조항 결정" in d["outcome_note"]
    assert "다른 조항 결정 1" in out["statement"]


def test_assembly_act_article_22_confirmation_form(check):
    """2024헌바22 (2026-03-26): "…헌법에 합치되지 아니함을 확인한다" was an unattributed 각하 (false clean)."""
    out = check(law_name=DEMO, article=22)
    assert out["decision_status"] == "adverse_decision_found"
    assert out["adverse_decisions"][0]["outcome"] == "헌법불합치"
    assert "한정위헌" not in out["statement"]


# ---- #107 second review ----

def _lab(order, article, law="갑법", branch=0):
    got = cn.classify_order(order, article, branch, law)
    return "/".join(dict.fromkeys(o["outcome"] for o in got["outcomes"])), got


@pytest.mark.parametrize("order,article,outcome", [
    # M1: a subject restated inside the 한정 phrase is a subject of that outcome, never an unattributed 각하
    ("1. 갑법 제3조의 ‘A’에 B가 포함되는 것으로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다. "
     "2. 나머지 심판청구를 각하한다.", 5, "한정위헌"),
    ("갑법 제3조를 A에 적용하는 한, 같은 법 제5조 제1항은 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.", 5, "한정위헌"),
    # "범위에서" inside an unquoted 부분 description is not a qualifier; 제5조 is its own subject
    ("갑법 제3조 중 대통령령으로 정하는 범위에서 부분, 제5조는 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.", 3, "위헌"),
    ("갑법 제3조 중 대통령령으로 정하는 범위에서 부분, 제5조는 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.", 5, "위헌"),
    # "헌법에 위반되고," ends an outcome
    ("갑법 제3조는 헌법에 위반되고, 제5조는 헌법에 위반되지 아니한다.", 3, "위헌"),
    ("갑법 제3조는 헌법에 위반되고, 제5조는 헌법에 위반되지 아니한다.", 5, "합헌"),
    # the literal "한정위헌" only as a holding
    ("갑법 제3조 중 한정위헌 사유에 관한 부분은 헌법에 위반되지 아니한다.", 3, "합헌"),
    # past tense: "포함시킨 것은 헌법에 위반된다" (95헌마172)
    ("갑법 제3조에 A를 포함시킨 것은 헌법에 위반된다.", 3, "한정위헌"),
    ("갑법 제3조를 A에 적용한 것은 헌법에 위반된다.", 3, "한정위헌"),
])
def test_second_review_synthetic(order, article, outcome):
    lab, got = _lab(order, article)
    assert lab == outcome and got["article_specific"] is True


def test_limited_quoted_qualifier_and_past_tense_real():
    lab, got = _lab(by_case("95헌마172")[1]["order"], 53, "공직선거및선거부정방지법")
    assert lab == "한정위헌" and got["article_specific"] is True


def test_mixed_parentheses_close_each_other():
    """2010헌바307 opens with '(' and closes with '）': 관광진흥법 제80조 is the subject of both sentences."""
    lab, got = _lab(by_case("2010헌바307")[1]["order"], 80, "관광진흥법")
    assert lab == "위헌/합헌" and got["article_specific"] is True and got["needs_review"] is False
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2010헌바307"), 80, 0, "관광진흥법")
    assert rec["adverse"] is True


@pytest.mark.parametrize("case,law,article", [
    ("2021헌바329", "감염병의 예방 및 관리에 관한 법률", 49),   # "제79조의3 제5호 중 ‘제49조 …’ 부분은 … 위반되지 아니한다"
    ("2011헌바17", "공직선거법", 93),
    ("2010헌바425", "공무원연금법", 3),
    ("89헌가104", "군사기밀보호법", 2),
    ("94헌가8", "증권거래법", 15),
])
def test_non_adverse_inner_reference_stays_clean(case, law, article):
    _, got = _lab(by_case(case)[1]["order"], article, law)
    assert got["article_specific"] is False and got["needs_review"] is False
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body(case), article, 0, law)
    assert rec["adverse"] is False and rec["needs_review"] is False


def test_inner_list_after_part_marker_stays_inner():
    """#138: inside "특가법 제2조 제1항 제1호 중 … 부분" both articles are another provision's decision, never adverse."""
    order = "특정범죄 가중처벌 등에 관한 법률 제2조 제1항 제1호 중 형법 제129조, 제130조에 관한 부분은 헌법에 위반된다."
    for art in (129, 130):
        lab, got = _lab(order, art, "형법")
        assert lab == "other_provision" and got["article_specific"] is False and got["needs_review"] is False
        assert got["outcomes"][0]["decided_provision"] == ("특정범죄 가중처벌 등에 관한 법률 제2조 제1항 제1호 중 형법 제129조, "
                                                          "제130조에 관한 부분")
        assert got["outcomes"][0]["decided_provision_outcome"] == "위헌"


@pytest.mark.parametrize("case,law,article", [
    ("96헌바22", "소득세법", 23),     # "…대통령령에 위임한 부분 이외에는 헌법에 위반되지 아니한다"
    ("96헌마61", "헌법재판소법", 68),
])
def test_except_part_is_review_not_clean(case, law, article):
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body(case), article, 0, law)
    assert rec["adverse"] is False and rec["needs_review"] is True and rec["needs_review_code"] == "except_part"
    assert "부분합헌" in rec["outcome_note"]


@pytest.mark.parametrize("order", [
    "1. 갑법 시행령 제4조 및 법 제10조는 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.",
    "1. 갑법 시행령 제4조 제1항은 헌법에 위반되지 아니하고, 같은 법 제10조는 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.",
])
def test_article_after_a_regulation_is_review_not_clean(order):
    _, got = _lab(order, 10)
    assert got["article_specific"] is False and got["needs_review"] is True
    assert got["review_reason"] == "instrument_unsure"


def test_regulation_and_law_in_one_sentence_are_told_apart():
    """2007헌마106: the law's articles and the 시행령/시행규칙 articles are 각하 in one sentence."""
    law = "게임산업진흥에 관한 법률"
    lab, got = _lab(by_case("2007헌마106")[1]["order"], 21, law)
    assert lab == "각하" and got["article_specific"] is True
    # 시행규칙 제7조 is not the law's 제7조 … but 부칙 제7조 of the law is in the same list: law's subject
    lab, got = _lab("갑법 시행령 제4조는 헌법에 위반된다.", 4)
    assert got["article_specific"] is False


def test_mixed_limited_constitutional_note_does_not_say_not_adverse():
    order = "1. 갑법 제3조는 A로 해석하는 한 헌법에 위반되지 아니한다. 2. 갑법 제3조 제2항은 헌법에 위반된다."
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, {"전문": f"【주 문】{order}【이 유】"}, 3, 0, "갑법")
    assert rec["outcome"] == "한정합헌/위헌" and rec["adverse"] is True
    assert "adverse 아님" not in rec["outcome_note"] and "adverse입니다" in rec["outcome_note"]


def test_adverse_statement_counts_review_decisions(check):
    ORDERS["990001"] = {"case_number": "2099헌가9", "decision_date": "20990101",       # synthetic adverse decision
                        "case_name": f"{GACHUK} 제50조 위헌제청", "order": f"{GACHUK} 제50조는 헌법에 위반된다.",
                        "target_provisions": ""}
    ORDERS["990003"] = {"case_number": "2099헌가10", "decision_date": "20990101",      # synthetic inner 한정위헌
                        "case_name": f"{GACHUK} 제52조 위헌제청", "target_provisions": "",
                        "order": f"{GACHUK} 제52조의 ‘A’에 제50조의 B가 포함되는 것으로 해석하는 한 헌법에 위반된다."}
    saved = LISTS[f"{GACHUK} 제50조"]
    LISTS[f"{GACHUK} 제50조"] = [row("2099헌가9"), row("2099헌가10")]
    try:
        out = check(law_name=GACHUK, article=50)
    finally:
        LISTS[f"{GACHUK} 제50조"] = saved
        del ORDERS["990001"], ORDERS["990003"]
    assert out["decision_status"] == "adverse_decision_found"
    assert out["statement"].endswith("검토 필요(needs_review) 1건.")
    rev = next(d for d in out["decisions"] if d["case_number"] == "2099헌가10")
    assert rev["needs_review_code"] == "inner_reference"
    assert any("단서(lead)" in c for c in out["caveats"])


# ---- #107 third review: instrument scoping ----

def _rec(order, article, law="갑법", branch=0):
    return cn.decision_record({"헌재결정례일련번호": "1"}, {"전문": f"【주 문】{order}【이 유】"}, article, branch, law)


def _state(rec):
    return "ADV" if rec["adverse"] else "REV" if rec["needs_review"] else "clean"


@pytest.mark.parametrize("order,article,law,outcome,state,code", [
    # S1: a 시행령 inside the parenthesis before the article does not re-scope it
    ("1. 갑법(2010. 1. 1. 법률 제1호로 개정되고, 같은 법 시행령 부칙 제2조에 따라 시행된 것) 제5조는 헌법에 위반된다. "
     "2. 나머지 심판청구를 각하한다.", 5, "갑법", "위헌", "ADV", None),
    # S2: another law's same-numbered article is not this law's
    ("을법 제5조는 헌법에 위반된다. 갑법 제5조에 대한 심판청구를 기각한다.", 5, "갑법", "기각", "REV", "other_law"),
    ("갑법 제5조에 대한 심판청구를 기각한다. 을법 제5조는 헌법에 위반된다.", 5, "갑법", "기각", "REV", "other_law"),
    ("갑법 제5조 및 을법 제5조는 헌법에 위반된다.", 5, "갑법", "위헌", "ADV", None),
    ("갑법 제3조는 헌법에 위반되지 아니한다. 을법 제5조는 헌법에 위반되지 아니한다.", 5, "갑법", "합헌", "clean", None),
    # S3: an unsure instrument keeps the outcome, code instrument_unsure
    ("1. 갑법 시행령 제4조 및 법 제10조는 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.", 10, "갑법", "위헌", "REV",
     "instrument_unsure"),
    ("갑법 시행령 제4조 및 법 제10조는 헌법에 위반된다.", 10, "갑법", "위헌", "REV", "instrument_unsure"),
    # S4: an inner reference under a 부분합헌
    ("갑법 제5조는 제3조에 관한 부분 이외에는 헌법에 위반되지 아니한다.", 3, "갑법", "합헌", "REV", "except_part"),
    # N3: "같은 영" is the 시행령 named before
    ("갑법 시행령 제3조는 헌법에 위반되지 아니하고, 같은 영 제5조는 헌법에 위반된다.", 5, "갑법", "불명", "REV",
     "outcome_unknown"),
    # N4: an inner "이 법 제5조" after a 시행령 subject, under an adverse outcome
    ("1. 갑법 시행령 제3조 중 ‘이 법 제5조에 따른’ 부분은 헌법에 위반된다. 2. 나머지 심판청구를 각하한다.", 5, "갑법",
     "other_provision", "clean", None),     # #138: the 시행령 provision is decided, not 갑법 제5조
    # N7: 부칙 제2조 is not 본칙 제2조
    ("갑법 부칙 제2조는 헌법에 위반된다.", 2, "갑법", "위헌", "REV", "instrument_unsure"),
    ("갑법 제2조는 헌법에 위반되지 아니한다. 갑법 부칙 제2조는 헌법에 위반된다.", 2, "갑법", "합헌", "REV",
     "instrument_unsure"),
    # N8: "헌법에 위반된다고 볼 수 없다" is 합헌 (and never 한정위헌 through "…포함한 것이 헌법에 위반된다")
    ("갑법 제5조의 A에 B를 포함한 것이 헌법에 위반된다고 볼 수 없다.", 5, "갑법", "합헌", "clean", None),
    # a restated subject must be a provision designation (here no 한정 match: 제10조 위헌, 제3조 inner)
    ("갑법 제10조는 이를 적용하는 한, 같은 법 제3조에 규정된 자는 헌법에 위반된다.", 3, "갑법", "위헌", "REV",
     "inner_reference"),
    ("갑법 제5조를 제3조의 A에 B가 포함되는 것으로 해석하는 한 헌법에 위반된다.", 3, "갑법", "한정위헌", "REV",
     "inner_reference"),
    # a law name that contains 시행령
    ("고용보험법 시행령 제12조는 헌법에 위반된다.", 12, "고용보험법 시행령", "위헌", "ADV", None),
    ("고용보험법 시행령 제12조는 헌법에 위반된다.", 12, "고용보험법", "불명", "REV", "outcome_unknown"),
])
def test_third_review_synthetic(order, article, law, outcome, state, code):
    rec = _rec(order, article, law)
    assert (rec["outcome"], _state(rec), rec["needs_review_code"]) == (outcome, state, code)


def test_other_law_in_the_same_order_real():
    """2024헌바22 decides 집시법 제22조; 감염병예방법 제22조 is not named (only 제49조 in the 사건명)."""
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2024헌바22"), 22, 0, "감염병의 예방 및 관리에 관한 법률")
    assert rec["adverse"] is False and rec["needs_review"] is True and rec["needs_review_code"] == "instrument_unsure"
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2024헌바22"), 22, 0, DEMO)
    assert rec["outcome"] == "헌법불합치" and rec["adverse"] is True
    # 2010헌가10: 사회복지사업법 제56조 is struck in the same 주문; 가축분뇨법 제56조 is not this decision's
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2010헌가10"), 56, 0, GACHUK)
    assert rec["adverse"] is False and rec["needs_review_code"] == "other_law"
    # 2011헌가7: 고압가스 안전관리법 제42조의2 is not 산업안전보건법 제42조의2
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2011헌가7"), 42, 2, "산업안전보건법")
    assert rec["adverse"] is False and rec["needs_review_code"] == "other_law"
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2011헌가7"), 71, 0, "산업안전보건법")
    assert rec["outcome"] == "위헌" and rec["adverse"] is True


def test_middle_dots_in_law_names_are_interchangeable():
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2004헌가18"), 20, 0, "음반·비디오물 및 게임물에 관한 법률")
    assert rec["outcome"] == "위헌" and rec["adverse"] is True


# ---- #107 fourth review: an object particle closes only its own subject item ----

@pytest.mark.parametrize("order,article,law,outcome,state", [
    ("갑법 제12조 중 제4조를 위반한 자에 관한 부분과 제13조 중 제4조를 위반한 자에 관한 부분은 각 헌법에 위반된다.",
     13, "갑법", "위헌", "ADV"),
    ("갑법 제10조 중 제4조 제1항을 위반한 자에 관한 부분 및 제12조는 헌법에 위반된다.", 12, "갑법", "위헌", "ADV"),
    ("갑법 제10조 중 제4조 제1항을 위반한 자에 관한 부분 및 제12조는 헌법에 위반된다.", 4, "갑법", "other_provision", "clean"),
    ("갑법 제3조 제1항 제2호가 정하는 ‘영업’ 부분 및 제7조 제2항은 헌법에 위반된다.", 7, "갑법", "위헌", "ADV"),
    # 2006헌바112 shape
    ("종합부동산세법(2005. 12. 31. 법률 제7836호로 개정된 것) 제7조 제1항 전문 중 괄호 부분을 제외한 부분, 제8조 제1항, "
     "제9조 제1항ㆍ제2항은 헌법에 합치되지 아니한다.", 8, "종합부동산세법", "헌법불합치", "ADV"),
    ("종합부동산세법(2005. 12. 31. 법률 제7836호로 개정된 것) 제7조 제1항 전문 중 괄호 부분을 제외한 부분, 제8조 제1항, "
     "제9조 제1항ㆍ제2항은 헌법에 합치되지 아니한다.", 9, "종합부동산세법", "헌법불합치", "ADV"),
    # the particle still ends the item when no list item follows (H4 / H5 of the third review)
    ("갑법 제5조를 제3조의 A에 B가 포함되는 것으로 해석하는 한 헌법에 위반된다.", 3, "갑법", "한정위헌", "REV"),
    ("갑법 제5조가 제3조에 규정된 자에게도 적용되는 것으로 해석하는 한 헌법에 위반된다.", 3, "갑법", "한정위헌", "REV"),
    # S2: the queried instrument is the 시행령, so "같은 영" is its own
    ("갑법 시행령 제2조 및 같은 영 제3조는 헌법에 위반된다.", 3, "갑법 시행령", "위헌", "ADV"),
    ("갑법 시행령 제2조 및 같은 영 제3조는 헌법에 위반된다.", 3, "갑법", "불명", "REV"),
])
def test_fourth_review_subject_items(order, article, law, outcome, state):
    rec = _rec(order, article, law)
    assert (rec["outcome"], _state(rec)) == (outcome, state)



# ---- #110: phrase-search rows whose 사건명 names no law or another law are candidates ----

INFECT = "감염병의 예방 및 관리에 관한 법률"
LAW_ROWS[INFECT] = [lrow(INFECT, "001790")]


def test_decision_titled_for_another_law_is_read(check):
    """2024헌바22 (live 사건명 '감염병의 예방 및 관리에 관한 법률 제49조 제1항 제2호 등 위헌소원') decides 집시법 제22조
    제2항 (헌법불합치); main d75d591 / 706d354 never read it (no_adverse)."""
    saved = LISTS[f"{DEMO} 제22조"]
    LISTS[f"{DEMO} 제22조"] = [row("2024헌바22")]
    try:
        out = check(law_name=DEMO, article=22)
    finally:
        LISTS[f"{DEMO} 제22조"] = saved
    assert out["decision_status"] == "adverse_decision_found"
    d = out["adverse_decisions"][0]
    assert (d["case_number"], d["outcome"]) == ("2024헌바22", "헌법불합치")
    assert d["found_via"].startswith("본문 검색(사건명에 다른 법령)")
    sc = out["searched_scope"]
    assert (sc["title_matches"], sc["law_title_matches_from_phrase_search"], sc["other_title_rows_from_phrase_search"]) == (0, 0, 1)


def test_other_law_article_in_the_same_decision_never_becomes_adverse(check):
    """감염병예방법 제22조 is not decided by 2024헌바22 (its 제22조 is 집시법's): review, never adverse."""
    LISTS[f"{INFECT} 제22조"] = [row("2024헌바22")]
    try:
        out = check(law_name=INFECT, article=22)
    finally:
        del LISTS[f"{INFECT} 제22조"]
    assert out["decision_status"] == "needs_review" and not out["adverse_decisions"]
    assert out["decisions"][0]["needs_review_code"] == "instrument_unsure"


def test_unread_other_title_candidates_are_incomplete_never_clean(check):
    """Every candidate tier counts: a 합헌 decision read and an unread row titled for another law is
    incomplete_search, with the counts in the statement."""
    ORDERS["9101"] = {"case_number": "2099헌바1", "decision_date": "20990101", "target_provisions": "",   # synthetic
                      "case_name": "형법 제998조 위헌소원", "order": "형법 제998조는 헌법에 위반되지 아니한다."}
    LISTS["형법 제998조"] = [row("2099헌바1"), NOISE[0]]
    try:
        out = check(law_name="형법", article=998, max_scan=1)
        full = check(law_name="형법", article=998, max_scan=2)
    finally:
        del LISTS["형법 제998조"], ORDERS["9101"]
    assert full["decision_status"] == "no_adverse_decision_in_searched_set"     # both read, NOISE[0] dropped
    sc = out["searched_scope"]
    assert out["decision_status"] == "incomplete_search"
    assert sc["candidates"] == 2 and sc["other_title_rows_not_scanned"] == 1
    assert ("읽은 결정 1건: 합헌 1, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건. 후보 2건 중 1건을 읽었습니다(이 조문을 다룬 결정 "
            "1건). 읽지 않은 후보 1건(사건명에 다른 법령의 위헌심사 1건).") in out["statement"]
    assert sc["incomplete_only_other_titles"] is True and sc["low_weight_unread"] == []


def test_non_statute_case_types_are_not_candidates(check):
    """헌사 (가처분 신청), 헌나, 헌다, 헌라 never hold a statute 위헌: left out, listed, no call."""
    rows = [dict(NOISE[0], 헌재결정례일련번호="9001", 사건번호="2020헌사1", 사건명="효력정지가처분신청"),
            dict(NOISE[0], 헌재결정례일련번호="9002", 사건번호="2013헌다1", 사건명="통합진보당 해산"),
            dict(NOISE[0], 헌재결정례일련번호="9003", 사건번호="2016헌나1", 사건명="대통령(박근혜) 탄핵"),
            dict(NOISE[0], 헌재결정례일련번호="9004", 사건번호="2020헌라1", 사건명="국회의원과 국회의장 간의 권한쟁의")]
    LISTS["민법 제997조"] = rows
    try:
        out = check(law_name="민법", article=997)
    finally:
        del LISTS["민법 제997조"]
    sc = out["searched_scope"]
    assert [x["case_number"] for x in sc["excluded_non_statute_cases"]] == ["2020헌사1", "2013헌다1", "2016헌나1", "2020헌라1"]
    assert sc["candidates"] == 0 and out["decision_status"] == "no_adverse_decision_in_searched_set"
    assert not [c for c in FakeClient.calls if c[0] == "/DRF/lawService.do"]


@pytest.mark.parametrize("title,rank", [
    ("공직선거및선거부정방지법 제93조 제1항 위헌소원", 0),       # old name, same article number
    ("刑法 第93條의 違憲與否에 관한 憲法訴願", 0),
    ("감염병의 예방 및 관리에 관한 법률 제49조 제1항 제2호 등 위헌소원", 1),
    ("인터넷 실명제 위헌확인", 1),
    ("특정범죄 가중처벌 등에 관한 법률 제5조의4 제6항 위헌소원", 2),   # "등에 관한" is not "등"
    ("기소유예처분취소", 3),
])
def test_other_title_reading_order(title, rank):
    assert cn._other_title_rank(title, 93, 0) == rank


# ---- #115: synthetic attribution follow-ups (no live 주문 of these shapes in the 788-decision corpus) ----

@pytest.mark.parametrize("order,article,law,outcome,state", [
    # false adverse 1: an 을/를/이/가 description closes only at the subject's own "부분" + separator
    ("갑법 제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분은 헌법에 위반된다.", 4, "갑법", "위헌", "REV"),
    ("갑법 제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분은 헌법에 위반된다.", 5, "갑법", "위헌", "ADV"),
    ("갑법 제5조 제1항이 제3조의 ‘영업’ 부분, 제4조의 ‘판매’ 부분에 적용되는 한 헌법에 위반된다.", 4, "갑법", "한정위헌", "REV"),
    ("갑법 제5조를 제3조의 ‘영업’ 및 제4조의 ‘판매’에 적용하는 것은 헌법에 위반된다.", 4, "갑법", "한정위헌", "REV"),
    ("갑법 제5조가 제3조 각 호의 ‘사업자’, 제4조 각 호의 ‘단체’에 적용되는 부분은 헌법에 위반된다.", 4, "갑법", "위헌", "REV"),
    ("갑법 제5조가 제3조를 위반한 자에게 적용되는 부분, 제7조는 헌법에 위반된다.", 7, "갑법", "위헌", "ADV"),
    ("갑법 제5조가 정하는 영업 부분 및 제7조는 헌법에 위반된다.", 7, "갑법", "위헌", "ADV"),
    # false adverse 2: "같은 영" is the queried 시행령's own only when its name is in the 주문
    ("을법 시행령 제2조는 헌법에 위반되지 아니한다. 같은 영 제3조는 헌법에 위반된다.", 3, "갑법 시행령", "위헌", "REV"),
    ("같은 영 제3조는 헌법에 위반된다.", 3, "갑법 시행령", "위헌", "REV"),
    ("갑법 시행령 제2조는 헌법에 위반되지 아니한다. 같은 영 제3조는 헌법에 위반된다.", 3, "갑법 시행령", "위헌", "ADV"),
    # 부칙 inside quotes scopes only the quote
    ("갑법 제7조 중 ‘부칙 제3조에 따른’ 부분, 제9조는 헌법에 위반된다.", 9, "갑법", "위헌", "ADV"),
    ("갑법 제7조 중 ‘부칙 제3조에 따른’ 부분, 제9조는 헌법에 위반된다.", 3, "갑법", "other_provision", "clean"),
    ("갑법 제7조 중 ‘을법 제3조에 따른’ 부분, 제9조는 헌법에 위반된다.", 9, "을법", "위헌", "REV"),
    ("갑법 부칙 제2조 및 제5조는 헌법에 위반된다.", 5, "갑법", "위헌", "REV"),
    # "심판청구 중 … 에 관한 부분" splits the 청구, not a provision
    ("헌법재판소법 제68조 제2항에 의한 심판청구 중 갑법 제5조에 관한 부분은 헌법에 위반된다.", 5, "갑법", "위헌", "ADV"),
    ("갑법 제5조 중 제3조에 관한 부분은 헌법에 위반된다.", 3, "갑법", "other_provision", "clean"),     # #138
    # "위반된다고 할 것이다" is a holding
    ("갑법 제5조는 헌법에 위반된다고 할 것이다.", 5, "갑법", "위헌", "ADV"),
    ("갑법 제5조는 ‘A’로 해석하는 한 헌법에 위반된다고 할 것이다.", 5, "갑법", "한정위헌", "ADV"),
    ("갑법 제5조는 헌법에 위반된다고 할 수 없다.", 5, "갑법", "합헌", "clean"),
    # "부분ㆍ제7조" starts a new subject
    ("갑법 제5조 각 호 중 제3조를 위반한 자에 관한 부분ㆍ제7조는 헌법에 위반된다.", 7, "갑법", "위헌", "ADV"),
    ("갑법 제5조 각 호 중 제3조를 위반한 자에 관한 부분ㆍ제7조는 헌법에 위반된다.", 3, "갑법", "other_provision", "clean"),
    ("갑법 제5조 중 형법 제129조ㆍ제130조에 관한 부분은 헌법에 위반된다.", 130, "형법", "other_provision", "clean"),
    # a back-reference keeps the scope across sentences
    ("1. 을법 제5조는 헌법에 위반되지 아니한다. 2. 같은 법 제6조는 헌법에 위반된다.", 6, "갑법", "위헌", "REV"),
    ("1. 을법 제5조는 헌법에 위반되지 아니한다. 2. 같은 법 제6조는 헌법에 위반된다.", 6, "을법", "위헌", "ADV"),
    ("1. 갑법 제1조는 헌법에 위반되지 아니한다. 2. 을법 제5조는 헌법에 위반되지 아니한다. 3. 같은 법 제6조는 헌법에 "
     "위반된다.", 6, "갑법", "위헌", "REV"),
    ("1. 갑법 시행령 제5조는 헌법에 위반되지 아니한다. 2. 같은 법 제6조는 헌법에 위반된다.", 6, "갑법", "위헌", "REV"),
    ("1. 을법 제5조는 헌법에 위반되지 아니한다. 2. 갑법 제6조는 헌법에 위반된다.", 6, "갑법", "위헌", "ADV"),
    # N1: the article described before a restated subject is not that subject
    ("갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다.", 3, "갑법", "한정위헌", "REV"),
    ("갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다.", 5, "갑법", "한정위헌", "ADV"),
    ("갑법 제5조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다.", 5, "갑법", "한정위헌", "ADV"),
])
def test_issue_115_synthetic(order, article, law, outcome, state):
    rec = _rec(order, article, law)
    assert (rec["outcome"], _state(rec)) == (outcome, state)


def test_back_reference_across_sentences_real():
    """91헌가1 (live 주문, verbatim): "2. 위 법률 제31조 …" is 구 지방세법's, as before #115."""
    order = ("1. 구 지방세법(1991.12.14. 법률 제4415호로 개정되기 전의 것) 제31조 제2항 제3호 본문 중 \"으로부터 1년\"이라는 "
             "부분에 대한 위헌여부심판제청은 이를 각하한다.2. 위 법률 제31조 제2항 제3호 단서는, 당해 재산의 소유 그 자체를 "
             "과세의 대상으로 하여 부과하는 지방세와 가산금에 한하여 적용되는 것으로 해석하는 한, 헌법에 위반되지 아니한다.")
    rec = _rec(order, 31, "지방세법")
    assert rec["outcome"] == "각하/한정합헌" and rec["article_specific"] is True and _state(rec) == "clean"
    rec = _rec(order, 31, "을법")
    assert rec["article_specific"] is False and rec["adverse"] is False


def test_limited_restated_subject_real_still_adverse():
    """96헌마172 (헌법재판소법 제68조 제1항 described and restated): still 한정위헌 after the N1 change."""
    lab, got = _lab(by_case("96헌마172")[1]["order"], 68, "헌법재판소법")
    assert "한정위헌" in lab and got["article_specific"] is True


# ---- #110 / #115 review follow-ups ----

def test_candidate_without_order_and_target_is_unread_never_dropped(check):
    """2003헌마127 for 형법 제43조 (live): 전문 without a 주문 section and an empty 심판대상조문 was dropped as
    unrelated, a clean result. Now it is unscannable (incomplete_search)."""
    ORDERS["9201"] = {"case_number": "2003헌마127", "decision_date": "20040101", "target_provisions": "",   # synthetic body
                      "case_name": "기본권 침해 위헌확인", "order": ""}
    LISTS["형법 제43조"] = [row("2003헌마127")]
    try:
        out = check(law_name="형법", article=43)
    finally:
        del LISTS["형법 제43조"], ORDERS["9201"]
    sc = out["searched_scope"]
    assert out["decision_status"] == "incomplete_search" and not sc["dropped_no_article_in_order"]
    assert sc["unscannable"][0]["case_number"] == "2003헌마127" and sc["unscannable"][0]["reason"].startswith("주문·심판대상조문 없음")
    assert sc["incomplete_only_other_titles"] is True
    # read but not usable counts as read, the same way in the statement and the caveat
    assert "후보 1건 중 1건을 읽었습니다(이 조문을 다룬 결정 0건, 본문이나 주문을 쓸 수 없는 결정 1건)." in out["statement"]


def test_unread_tier1_is_not_other_titles_only(check):
    out = check(law_name="형법", article=241, max_scan=2)
    assert out["searched_scope"]["incomplete_only_other_titles"] is False


def test_incomplete_statement_counts_read_and_dropped(check):
    """S4: rows read and dropped count as read ("읽은 후보 N건(이 조문을 다룬 결정 M건)")."""
    LISTS["민법 제996조"] = [row("2022헌마399"), row("2012헌바467"), NOISE[0]]
    for r in LISTS["민법 제996조"][:2]:
        r["사건명"] = "민법 제1조 등 위헌확인"          # tier 2: law named, article not: read and dropped
    try:
        out = check(law_name="민법", article=996, max_scan=2)
    finally:
        del LISTS["민법 제996조"]
    assert out["decision_status"] == "incomplete_search"
    assert "후보 3건 중 2건을 읽었습니다(이 조문을 다룬 결정 0건, 이 조문과 관련 없는 결정 2건). 읽지 않은 후보 1건" in out["statement"]


@pytest.mark.parametrize("order,article,law,state", [
    # S2: an adverse inner outcome (made inner by the #115 rules) next to a clean one of its own is review
    ("1. 갑법 제7조 제1항은 헌법에 위반되지 아니한다. 2. 갑법 제5조가 정하는 ‘영업’ 및 제7조 제2항은 헌법에 위반된다.",
     7, "갑법", "REV"),
    ("1. 갑법 제3조 제1항은 헌법에 위반되지 아니한다. 2. 갑법 제3조 제2항 및 제5조는 ‘A’를 B로 해석하는 한도내에서, "
     "갑법 제5조는 헌법에 위반된다.", 3, "갑법", "REV"),
    ("1. 갑법 제7조 제1항은 헌법에 위반되지 아니한다. 2. 갑법 제5조가 제3조의 ‘A’ 부분, 제7조 제2항은 헌법에 위반된다.",
     7, "갑법", "REV"),
    # S3: "위반된다고 할 것" only as a holding
    ("갑법 제5조는 헌법에 위반된다고 할 것은 아니다.", 5, "갑법", "REV"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이 아니므로 이 사건 심판청구를 기각한다.", 5, "갑법", "REV"),
    ("갑법 제5조가 헌법에 위반된다고 할 것인지 여부에 관한 심판청구를 각하한다.", 5, "갑법", "REV"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이므로 이를 선언한다.", 5, "갑법", "ADV"),
    # nits: "부분ㆍ…에 관한 부분" is one description; 같은 법 after the queried 시행령; 심판청구  중 (two spaces)
    # #138: inside the description of 갑법 제5조 (one description listing two parts): another provision's decision
    ("갑법 제5조 중 형법 제129조에 관한 부분ㆍ제130조에 관한 부분은 헌법에 위반된다.", 130, "형법", "clean"),
    ("갑법 제5조 중 제3조 부분ㆍ제4조 부분은 헌법에 위반된다.", 4, "갑법", "clean"),
    ("갑법 제5조 중 제3조에 관한 부분, 제4조에 관한 부분은 헌법에 위반된다.", 4, "갑법", "clean"),
    ("갑법 제5조 중 ‘영업’ 부분ㆍ제7조 중 ‘판매’ 부분은 헌법에 위반된다.", 7, "갑법", "ADV"),
    # ... and never clean next to the article's own 합헌 (adverse on main 706d354)
    ("갑법 제5조 중 제3조에 관한 부분, 제4조에 관한 부분은 헌법에 위반된다. 갑법 제4조는 헌법에 위반되지 아니한다.",
     4, "갑법", "REV"),
    ("1. 갑법 시행령 제2조는 헌법에 위반되지 아니한다. 2. 같은 법 제3조는 헌법에 위반된다.", 3, "갑법 시행령", "REV"),
    ("갑법 시행령 제2조는 헌법에 위반되지 아니하고, 같은 법 제3조는 헌법에 위반된다.", 3, "갑법 시행령", "REV"),
    ("헌법재판소법 제68조 제2항에 의한 심판청구  중 갑법 제5조에 관한 부분은 헌법에 위반된다.", 5, "갑법", "ADV"),
])
def test_review_followups_synthetic(order, article, law, state):
    assert _state(_rec(order, article, law)) == state


def test_part_inner_next_to_own_holding_is_review_real():
    """2024헌바22 (live): 집시법 제6조 is 합헌 on its own (sentence 2) and inside the 중-description of the 헌법불합치
    제22조 제2항 (sentence 1). An adverse inner outcome is never hidden by the article's own 합헌: review (the only
    real-corpus change of the third review, clean -> review)."""
    rec = cn.decision_record({"헌재결정례일련번호": "1"}, body("2024헌바22"), 6, 0, DEMO)
    assert rec["outcome"] == "합헌" and _state(rec) == "REV" and rec["needs_review_code"] == "inner_reference"


# ---- final review: hedged "할 것", quote restore, 참조조문 / 결정요지 ----

@pytest.mark.parametrize("order,article,state,code", [
    ("갑법 제5조는 헌법에 위반된다고 할 것이다.", 5, "ADV", None),
    ("갑법 제5조는 헌법에 위반된다고 할 것이므로 이를 선언한다.", 5, "ADV", None),
    # any other continuation: review for the article, never adverse, never the next clause's outcome
    ("갑법 제5조는 헌법에 위반된다고 할 것이나, 이를 이유로 심판청구를 인용할 수는 없으므로 이 사건 심판청구를 기각한다.",
     5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이나 이 사건 심판청구는 부적법하므로 각하한다.", 5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것인바, 이를 선언한다.", 5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이지만 이 사건 심판청구를 각하한다.", 5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이고, 같은 법 제6조는 헌법에 위반되지 아니한다.", 5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이고, 같은 법 제6조는 헌법에 위반되지 아니한다.", 6, "clean", None),
    ("갑법 제5조가 헌법에 위반된다고 할 것인지에 관하여 판단할 필요 없이 심판청구를 각하한다.", 5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이 아니다.", 5, "REV", "hedged_holding"),
    ("갑법 제5조는 헌법에 위반된다고 할 것이나, 위헌 정족수에 이르지 못하여 헌법에 위반된다고 선언할 수 없다.", 5, "REV",
     "hedged_holding"),
    ("갑법 제5조를 어떠한 것으로 해석하는 한 헌법에 위반된다고 할 것이나, 이 사건 심판청구를 기각한다.", 5, "REV",
     "hedged_holding"),
    # a quote that named the queried law does not hand the next bare article to the 시행령
    ("1. 갑법 제7조는 헌법에 위반되지 아니한다. 2. 갑법 시행령 제3조 중 ‘갑법 제5조’ 부분 및 제7조는 헌법에 위반된다.", 7,
     "REV", "instrument_unsure"),
    ("갑법 시행령 제3조 중 ‘갑법 제5조’ 부분 및 제7조는 헌법에 위반된다.", 7, "REV", "instrument_unsure"),
    ("갑법 제7조 중 ‘부칙 제3조에 따른’ 부분, 제9조는 헌법에 위반된다.", 9, "ADV", None),
])
def test_final_review_synthetic(order, article, state, code):
    rec = _rec(order, article, "갑법")
    assert (_state(rec), rec["needs_review_code"]) == (state, code)


@pytest.mark.parametrize("order,article", [
    # a hedged outcome is never clean for an inner / unsure reference either (main took the next sentence's
    # 헌법불합치 here: "할 것이고." does not end a sentence)
    ("1. 갑법 제7조 중 같은 법 제7조에 관한 부분, 제3조에 관한 부분은 헌법에 위반된다고 할 것이고. 2. 을법 제7조는 헌법에 "
     "합치되지 아니한다.", 3),
    ("1. 갑법 시행령 제3조 및 법 제5조는 헌법에 위반된다고 할 것이고. 2. 을법 제7조는 헌법에 합치되지 아니한다.", 5),
    ("이 사건 법률조항은 헌법에 위반된다고 할 것이나 이 사건 심판청구를 기각한다. 갑법 제5조는 헌법에 위반되지 아니한다.", 5),
])
def test_hedged_outcome_is_never_clean(order, article):
    assert _state(_rec(order, article, "갑법")) == "REV"


def test_reference_fields_are_a_signal_without_order(check, monkeypatch):
    """전문 without a 주문 section: 참조조문 / 결정요지 naming the article keep the row (outcome_unknown review);
    2014헌바148 lists 민법 제166조·제766조 in 참조조문."""
    import sys
    mod = sys.modules[__name__]
    real_body = mod.body

    def body_with_refs(no):
        b = real_body(no)
        if no == "2014헌바148":
            b["참조조문"] = "민법 제166조 제1항, 민법 제766조 제1항"
        return b
    monkeypatch.setattr(mod, "body", body_with_refs)
    ORDERS["9301"] = {"case_number": "2014헌바148", "decision_date": "20180830", "target_provisions": "",   # synthetic body
                      "case_name": "기본권 침해 위헌소원", "order": ""}
    LISTS["민법 제766조"] = [row("2014헌바148")]
    try:
        out = check(law_name="민법", article=766)
    finally:
        del LISTS["민법 제766조"], ORDERS["9301"]
    # #138: kept as related, but with no 주문 and no 판시사항 it is "주문 미제공" (read, not usable): incomplete, not review
    assert out["decision_status"] == "incomplete_search" and not out["decisions"]
    assert out["searched_scope"]["unscannable"][0]["reason"].startswith("주문 미제공")


# ---- third review: quotes with two designators, 중-descriptions, side fields ----

RESTORE2 = [   # reviewer's restore2.txt (the queried law as a later designator inside one quote)
    "갑법 시행령 제3조 중 ‘을법 제6조 및 갑법 제5조’ 부분 및 제7조는 헌법에 위반된다. 갑법 제7조는 헌법에 위반되지 아니한다.",
    "갑법 시행령 제3조 중 ‘을법 제6조, 갑법 제5조’ 부분 및 제7조는 헌법에 위반된다. 갑법 제7조는 헌법에 위반되지 아니한다.",
    "갑법 시행령 제3조 중 ‘부칙 제6조 및 갑법 제5조’ 부분 및 제7조는 헌법에 위반된다. 갑법 제7조는 헌법에 위반되지 아니한다.",
    "갑법 시행령 제3조 중 ‘갑법 시행규칙 제6조 및 갑법 제5조’ 부분 및 제7조는 헌법에 위반된다. 갑법 제7조는 헌법에 위반되지 "
    "아니한다.",
]


@pytest.mark.parametrize("order", RESTORE2)
def test_quote_with_the_queried_law_as_second_designator(order):
    """main read 제7조 as 갑법's (adverse); 9be4753 handed it back to the 시행령 (clean). Now never clean."""
    assert _state(_rec(order, 7, "갑법")) in ("ADV", "REV")


@pytest.mark.parametrize("order,article,state", [
    # S1: a designator inside a 중-description does not scope the next subject item
    ("1. 갑법 제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조는 헌법에 합치되지 아니한다.", 7, "ADV"),
    ("1. 갑법 제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조는 헌법에 합치되지 아니한다. 2. 갑법 제3조는 헌법에 위반되지 "
     "아니한다.", 7, "ADV"),
    ("1. 갑법 제5조 중 갑법 시행령 제5조 제1항에 관한 부분, 제7조는 헌법에 위반된다. 2. 갑법 시행령 제3조의 ‘갑법 제5조’ "
     "부분 및 제7조에 대한 심판청구를 각하한다.", 7, "ADV"),
    ("1. 부칙 제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조은 헌법에 합치되지 아니한다. 2. 갑법 시행령 제3조 제2항의 "
     "‘구 갑법(2000. 1. 1. 법률 제1호로 개정된 것) 제5조 제1항에 따른’ 부분 및 제7조 제1항이 제3조 제2항에 규정된 사항은 "
     "헌법에 위반되지 아니한다.", 7, "REV"),
    # a 시행령 subject list without a 중-description: 제7조 is the 시행령's in sentence 1 and unsure under a 각하 in
    # sentence 2; no adverse outcome reaches 갑법 제7조 (clean, as on main 706d354)
    ("1. 갑법 시행령 제5조 및 제7조는 헌법에 위반된다. 2. 갑법 시행령 제3조의 ‘갑법 제5조’ 부분 및 제7조에 대한 심판청구를 "
     "각하한다.", 7, "clean"),
])
def test_designator_inside_part_description(order, article, state):
    assert _state(_rec(order, article, "갑법")) == state


@pytest.mark.parametrize("order,article,state,code", [
    # S2: leaving a quote (or a 중-description) with no designator before it keeps "no scope", so a back-reference
    # takes the scope carried from the previous sentence (을법), not this law by default
    ("1. 을법 제2조는 헌법에 위반되지 아니한다. 2. 제3조 중 ‘갑법 제5조’ 부분 및 같은 법 제6조는 헌법에 위반된다.", 6, "REV",
     "other_law"),
    ("1. 을법 제2조는 헌법에 위반되지 아니한다. 2. 제3조의 ‘갑법 제5조에 따른’ 부분, 같은 법 제6조는 헌법에 위반된다.", 6,
     "REV", "other_law"),
    # S1 with no designator before the description and only a 시행령 named: unsure, not the 시행령's
    ("제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조는 헌법에 합치되지 아니한다.", 7, "REV", "instrument_unsure"),
])
def test_scope_after_quote_or_description_without_designator(order, article, state, code):
    rec = _rec(order, article, "갑법")
    assert (_state(rec), rec["needs_review_code"]) == (state, code)


def _side_case(order, target, ref):
    rows = [{"헌재결정례일련번호": "1", "사건번호": "2099헌바1", "종국일자": "20990101", "사건명": "기본권 침해 위헌소원"}]
    f = {"사건번호": "2099헌바1", "종국일자": "20990101", "사건명": "기본권 침해 위헌소원", "심판대상조문": target,
         "판시사항": "", "참조조문": ref, "결정요지": "",
         "전문": (f"【주　　문】{order}【이　　유】1. 사건개요" if order else "【이　　유】1. 사건개요")}
    return cn.check_article(law_name="갑법", article=7, branch=0, search=lambda q: {"rows": rows, "total": 1},
                            service=lambda i: dict(f))


def test_side_fields_keep_rows_the_order_cannot_place():
    # (b) no 주문, 심판대상조문 names another article, 참조조문 names this one: kept; #138: with no 판시사항 to read the
    # outcome from it is "주문 미제공" (incomplete_search, not review)
    out = _side_case("", "갑법 제3조", "갑법 제7조")
    assert out["decision_status"] == "incomplete_search"
    assert out["searched_scope"]["unscannable"][0]["reason"].startswith("주문 미제공")
    # (c) an adverse 주문 that names no article, 참조조문 names this one: adverse_unattributed review
    out = _side_case("위 법률조항은 헌법에 위반된다.", "", "갑법 제7조")
    assert out["decision_status"] == "needs_review"
    assert out["decisions"][0]["needs_review_code"] == "adverse_unattributed"
    # no signal anywhere: dropped as before
    out = _side_case("위 법률조항은 헌법에 위반된다.", "", "을법 제9조")
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"


# ---- final review of 73da071: 기소유예처분 취소 decisions are not kept through 참조조문 ----

# live 주문 and 참조조문, verbatim (fetched 2026-12-16)
PROSECUTION_CANCEL = [
    ("군형법", 92, 6, "2017헌마1033",
     "피청구인이 2017. 8. 10. 서울서부지방검찰청 2017년 형제23103호 사건에서 청구인에 대하여 한 기소유예처분은 청구인의 "
     "평등권과 행복추구권을 침해한 것이므로 이를 취소한다.",
     "헌법 제10조, 제11조 제1항군형법(2009. 11. 2. 법률 제9820호로 개정된 것) 제1조 제1항, 제2항군형법(2013. 4. 5. 법률 "
     "제11734호로 개정된 것) 제92조의6"),
    ("의료법", 56, 0, "2011헌마651",
     "부산지방검찰청 2011년 형제49659호 의료법위반 피의사건에서 피청구인이 2011. 7. 28. 청구인에 대하여 한 기소유예처분은 "
     "청구인의 평등권과 행복추구권을 침해한 것이므로 이를 취소한다.",
     "헌법재판소법 제68조 제1항의료법(2009. 1. 30. 법률 제9386호로 개정된 것) 제56조 제2항 제3호, 제3항, 제89조"),
    ("의료법", 91, 0, "2009헌마205",
     "대전지방검 찰청 천안지청 2008년 형제28767 호 의료법위반 피의사건에서 피청구인이 2009. 1. 22. 청구인에 대하여 한 "
     "기소유예처분은 청구인의 평등권과 행복추구권을 침해한 것이므로 이를 취소한다.",
     "헌법 제10조, 제1조 제1항헌법재판소법 제47조 제2항의료법 (2007. 4. 11. 법률 제8366호로 전부 개정되고, 2009. 12. 31. "
     "법률 제9906호로 개정되기 전의 것) 제27조, 제87조, 제91조 제2항"),
]


def _side_check(law, art, branch, case, order, ref, target=""):
    rows = [{"헌재결정례일련번호": "1", "사건번호": case, "종국일자": "20200101", "사건명": "기소유예처분취소"}]
    f = {"사건번호": case, "종국일자": "20200101", "사건명": "기소유예처분취소", "심판대상조문": target, "판시사항": "",
         "참조조문": ref, "결정요지": "", "전문": f"【주　　문】{order}【이　　유】1. 사건개요"}
    return cn.check_article(law_name=law, article=art, branch=branch, search=lambda q: {"rows": rows, "total": 1},
                            service=lambda i: dict(f))


@pytest.mark.parametrize("law,art,branch,case,order,ref", PROSECUTION_CANCEL)
def test_prosecution_cancel_is_dropped_not_review_real(law, art, branch, case, order, ref):
    """A 주문 with no article and no adverse / hedged outcome is dropped even when 참조조문 names the article
    (73da071 made these three outcome_unknown review)."""
    out = _side_check(law, art, branch, case, order, ref)
    sc = out["searched_scope"]
    assert [d["case_number"] for d in sc["dropped_no_article_in_order"]] == [case]
    assert out["decision_status"] == "no_adverse_decision_in_searched_set" and not out["decisions"]


@pytest.mark.parametrize("order,status,code", [
    ("위 법률조항은 헌법에 위반된다.", "needs_review", "adverse_unattributed"),
    ("이 사건 법률조항은 헌법에 합치되지 아니한다.", "needs_review", "adverse_unattributed"),
    ("위 법률조항은 헌법에 위반된다고 할 것이나 이 사건 심판청구를 기각한다.", "needs_review", "adverse_unattributed"),
    ("이 사건 심판청구를 각하한다.", "no_adverse_decision_in_searched_set", None),
    ("이 사건 심판청구를 기각한다.", "no_adverse_decision_in_searched_set", None),
])
def test_order_without_article_uses_side_fields_only_for_adverse(order, status, code):
    out = _side_check("갑법", 7, 0, "2099헌바1", order, "갑법 제7조")
    assert out["decision_status"] == status
    assert [d["needs_review_code"] for d in out["decisions"]] == ([code] if code else [])


# ---- c9b52c4 review: drop a 주문 without an article only when it is clearly harmless ----

# reviewer's wordings.txt: a 주문 with no article whose outcome may be adverse, also in wordings _OUTCOME_RULES does not
# read ("헌법에 위배된다", "위헌이다", "헌 법에 위반된다"): kept through 참조조문 as review, never dropped as clean
ARTICLELESS_RISKY = [
    '위 법률조항은 헌법에 합치되지 아니함을 확인한다.',
    '이 사건 법률조항은 헌법에 위반됨을 확인한다.',
    '위 법률조항은 …로 해석하는 한 헌법에 위반된다.',
    '구 갑법(2000. 1. 1. 법률 제1호로 개정되고, 2005. 1. 1. 법률 제2호로 개정되기 전의 것) 은 헌법에 위반된다.',
    '구 갑법(2000. 1. 1. 법률 제1호로 개정된 것) 은 헌법에 위반된다.',
    '위\u3000법률조항은\u3000헌법에\u3000위반된다．',
    '위 법률조항은 헌법에\n위반된다.',
    '위 법률조항은 헌법에\\r\n합치되지\n아니한다.',
    '이 사건 법률조항은 헌법에 합치하지 아니한다. 위 법률조항은 2025. 12. 31.을 시한으로 개정될 때까지 계속 적용된다.',
    '이 사건 법률조항은 헌법에 위배된다.',
    '이 사건 법률조항은 위헌이다.',
    '이 사건 법률조항은 위헌임을 선언한다.',
    '이 사건 법률조항은 위헌으로 결정한다.',
    '이 사건 법률조항은 헌법불합치 결정을 선고한다.',
    '이 사건 법률조항은 한정위헌이다.',
    '위 법률조항은 헌법에 위반되는 것으로 결정한다.',
    '이 사건 법률조항 중 ‘…’ 부분은 헌법에 위반된다.',
    '위 법률조항은 헌법에 위반된다고 할 것이나 이 사건 심판청구를 기각한다.',
    '위 법률조항이 …에게 적용되는 것은 헌법에 위반된다.',
    '이 사건 법률조항은 …에 적용하는 한 헌법에 위반된다.',
    '피청구인이 2020. 1. 1. 청구인에 대하여 한 처분은 청구인의 기본권을 침해한 것이므로 위헌임을 확인한다.',
    '피청구인의 행위는 청구인의 기본권을 침해한 것으로서 헌법에 위반된다.',
    '위 법률조항은 헌법에 합치되지 아니하므로 그 적용을 중지한다.',
    '위 법률조항은 헌법에 합치되지 아니한다고 선언한다.',
    '위 법률조항은 헌법에 불합치한다.',
    '위 법률조항은 헌법에 위반되므로 효력을 상실한다.',
    '위 법률조항은 헌법에 위반하여 무효이다.',
    '위 법률조항은 헌법에 위반 된다.',
    '위 법률조항은 헌법에 위 반된다.',
    '위 법률조항은 헌 법에 위반된다.',
    '위 법률조항은 헌법에 위반한다.',
    '위 법률조항은 헌법에 위반됨을 선언한다.',
    '위 법률조항은 …라고 해석하는 한도 내에서 헌법에 위반된다.',
    '위 법률조항은 헌법에 위반된다고 할 것인지 여부',
]
# clearly harmless: no 위헌·헌법·합치·효력 token outside a recognized non-adverse outcome
ARTICLELESS_HARMLESS = [
    '위 법률조항은 …부분 이외에는 헌법에 위반되지 아니한다.',
    '위 법률조항은 헌법에 위반된다고 선언할 수 없다.',
    '이 사건 법률조항은 헌법에 위반되지 아니한다.',
    '이 사건 심판청구를 각하한다.',
    '이 사건 심판청구를 기각한다.',
    '청구인의 평등권을 침해한 것이므로 이를 취소한다.',
    # procedural names are not outcome tokens (2022헌가21, live: "이 사건 위헌법률심판제청을 각하한다.")
    '이 사건 위헌법률심판제청을 각하한다.',
    '이 사건 헌법소원심판청구를 각하한다.',
    '청구인의 위헌확인 청구를 기각한다.',
]


def test_title_tier_record_is_not_forced_to_review(check):
    """2022헌가21 (live 주문 "이 사건 위헌법률심판제청을 각하한다.", 사건명 "국가배상법 제2조 제1항 본문 위헌제청"):
    a tier-1 row stays a clean 각하; the outcome_unknown fallback is only for rows kept through 참조조문."""
    rows = [{"헌재결정례일련번호": "1", "사건번호": "2022헌가21", "종국일자": "20230323", "사건명": "갑법 제7조 제1항 본문 위헌제청"}]
    f = {"사건번호": "2022헌가21", "종국일자": "20230323", "사건명": "갑법 제7조 제1항 본문 위헌제청", "심판대상조문": "",
         "판시사항": "", "참조조문": "갑법 제7조 제1항", "결정요지": "",
         "전문": "【주　　문】이 사건 위헌법률심판제청을 각하한다.【이　　유】1. 사건개요"}
    out = cn.check_article(law_name="갑법", article=7, branch=0, search=lambda q: {"rows": rows, "total": 1},
                           service=lambda i: dict(f))
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"
    assert out["decisions"][0]["outcome"] == "각하" and out["decisions"][0]["needs_review"] is False


@pytest.mark.parametrize("order", ARTICLELESS_RISKY)
def test_articleless_order_that_may_be_adverse_is_review(order):
    out = _side_check("갑법", 7, 0, "2099헌바1", order, "갑법(2000. 1. 1. 법률 제1호로 개정된 것) 제7조")
    assert out["decision_status"] == "needs_review", order
    assert out["decisions"][0]["needs_review_code"] in ("adverse_unattributed", "outcome_unknown")


@pytest.mark.parametrize("order", ARTICLELESS_HARMLESS)
def test_articleless_harmless_order_is_dropped(order):
    out = _side_check("갑법", 7, 0, "2099헌바1", order, "갑법(2000. 1. 1. 법률 제1호로 개정된 것) 제7조")
    assert out["decision_status"] == "no_adverse_decision_in_searched_set" and not out["decisions"]


# ---- a69e605 review: an unparsed 위헌 token in an article-less 주문 is review on every tier ----

# reviewer's adv2.txt (article-less 주문 whose outcome wording _OUTCOME_RULES does not read)
UNPARSED_ANY_TIER = [
    '헌법 소원심판청구를 인용하고 위 법률조항은 위헌결정한다.',
    '위헌법률심판제청 위 법률조항 위헌',
    '위헌 확인 청구 중 위 법률조항은 위헌 확인한다.',
    '위헌여부심판제청에 대하여 위 법률조항은 위 헌 여부에 관계없이 위헌이다.',
    '헌법재판소는 위 법률조항을 위헌으로 선고한다.',
    '위헌소원심판청구를 받아들여 위 법률조항은 헌법위반이다.',
    '헌법재판소 전원재판부는 위헌제청된 위 법률조항이 위헌임을 선언한다.',
    '위헌법률심판제청신청을 각하하고 위 법률조항은 헌법불합치 결정을 선고한다.',
    '이 사건 심판청구 중 일부를 각하한다. 위 법률조항은 헌법불합치 결정을 선고한다.',
    '위 법률조항은 위헌이다. 나머지 심판청구를 기각한다.',
    '나머지 위헌확인 청구를 기각한다. 위 법률조항은 위헌이다.',
    '위헌소원 청구를 각하한다. 위 법률조항은 효력이 없다.',
    '헌법소원 청구를 각하한다. 위 법률조항은 헌법에 위배된다.',
    '위헌확인 청구를 각하한다. 위 법률조항은 헌법에 반한다.',
    '위헌제청을 각하한다. 위 법률조항은 헌 법 에 위 반 된 다.',
]


def _tier_check(order, mode):
    """mode t1: 사건명 names the article; target: 심판대상조문 names it; side: only 참조조문 names it."""
    ref = "갑법(2000. 1. 1. 법률 제1호로 개정된 것) 제7조"
    title = {"t1": "갑법 제7조 위헌소원", "target": "갑법 위헌소원", "side": "위헌소원"}[mode]
    rows = [{"헌재결정례일련번호": "1", "사건번호": "2099헌바1", "종국일자": "20200101", "사건명": title}]
    f = {"사건번호": "2099헌바1", "종국일자": "20200101", "사건명": title, "심판대상조문": ref if mode == "target" else "",
         "판시사항": "", "참조조문": ref if mode == "side" else "", "결정요지": "",
         "전문": f"【주　　문】{order}【이　　유】1. 사건개요"}
    return cn.check_article(law_name="갑법", article=7, branch=0, search=lambda q: {"rows": rows, "total": 1},
                            service=lambda i: dict(f))


@pytest.mark.parametrize("mode", ["t1", "target", "side"])
@pytest.mark.parametrize("order", UNPARSED_ANY_TIER)
def test_unparsed_outcome_token_is_review_on_every_tier(order, mode):
    out = _tier_check(order, mode)
    assert out["decision_status"] in ("needs_review", "adverse_decision_found"), (order, mode)


@pytest.mark.parametrize("mode", ["t1", "target"])
@pytest.mark.parametrize("order", ["위헌법률심판제청을 각하한다.", "이 사건 위헌법률심판제청을 각하한다.",
                                   "이 사건 헌법소원심판청구를 각하한다.", "위헌확인 청구를 기각한다."])
def test_procedural_names_stay_clean_on_every_tier(order, mode):
    out = _tier_check(order, mode)
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"
    assert out["decisions"] and out["decisions"][0]["needs_review"] is False


@pytest.mark.parametrize("order", ["위 법률조항은 위헌확인한다.", "위 법률조항은 청구인의 평등권을 침해하므로 위헌확인한다.",
                                   "위헌 확인 청구 중 위 법률조항은 위헌 확인한다.", "위 법률조항은 위헌확인함을 선언한다."])
def test_verb_form_wihun_hwagin_is_a_token(order):
    """"위헌확인" is a procedural name, but "위헌확인한다 / 위헌 확인한다" is a holding wording: a token."""
    assert cn._order_unparsed_tokens(order) is True
    assert _tier_check(order, "side")["decision_status"] == "needs_review"


# ---- #138: reporting of 합헌·각하-only articles ----

# live 주문, verbatim (law.go.kr detc_service, read 2026-12-16)
ORDER_2014HG16 = ("특정범죄 가중처벌 등에 관한 법률(2010. 3. 31. 법률 제10210호로 개정된 것) 제5조의4 제1항 중 형법 제329조에 관한 "
                  "부분, 같은 법률 제5조의4 제1항 중 형법 제329조의 미수죄에 관한 부분, 같은 법률 제5조의4 제4항 중 형법 제363조 "
                  "가운데 형법 제362조 제1항의 ‘취득’에 관한 부분은 헌법에 위반된다.")
ORDER_2013HB343 = ("특정범죄 가중처벌 등에 관한 법률(2010. 3. 31. 법률 제10210호로 개정된 것) 제5조의4 제6항 중 ‘제1항 또는 제2항의 "
                   "죄로 두 번 이상 실형을 선고받고 그 집행이 끝나거나 면제된 후 3년 이내에 다시 제1항 중 형법 제329조에 관한 부분의 "
                   "죄를 범한 경우에는 그 죄에 대하여 정한 형의 단기의 2배까지 가중한다.’는 부분은 헌법에 위반된다.")
ORDER_90HM82 = "국가보안법(1980.12.31. 법률 제3318호, 개정 1991.5.31. 법률 제4373호) 제19조 중 제7조 및 제10조의 죄에 관한 구속기간연장부분은 헌법에 위반된다."
ORDER_2002HG5 = ("국가보안법(1980. 12. 31. 법률 제3318호로 전문개정된 것) 제13조 중 “이 법, 군형법 제13조ㆍ제15조 또는 형법 제2편 제1장 "
                 "내란의 죄ㆍ제2장 외환의 죄를 범하여 금고 이상의 형의 선고를 받고 그 형의 집행을 종료하지 아니한 자 또는 그 집행을 "
                 "종료하거나 집행을 받지 아니하기로 확정된 후 5년이 경과하지 아니한 자가 … 제7조 제5항, 제1항의 죄를 범한 때에는 그 "
                 "죄에 대한 법정형의 최고를 사형으로 한다.” 부분은 헌법에 위반된다.")


@pytest.mark.parametrize("order,law,article,head", [
    (ORDER_2014HG16, "형법", 329, "특정범죄 가중처벌 등에 관한 법률(2010. 3. 31. 법률 제10210호로 개정된 것) 제5조의4 제1항 중"),
    (ORDER_2014HG16, "형법", 362, "같은 법률 제5조의4 제4항 중 형법 제363조 가운데"),
    (ORDER_2013HB343, "형법", 329, "특정범죄 가중처벌 등에 관한 법률(2010. 3. 31. 법률 제10210호로 개정된 것) 제5조의4 제6항 중"),
    (ORDER_90HM82, "국가보안법", 7, "국가보안법(1980.12.31. 법률 제3318호, 개정 1991.5.31. 법률 제4373호) 제19조 중 제7조"),
    (ORDER_2002HG5, "국가보안법", 7, "국가보안법(1980. 12. 31. 법률 제3318호로 전문개정된 것) 제13조 중"),
])
def test_other_provision_real_orders(order, law, article, head):
    """#138: the article only inside "<another provision> 중 … 부분": outcome other_provision (never "위헌"), not adverse,
    not review; the decided provision and its outcome are given apart."""
    rec = _rec(order, article, law)
    assert (rec["outcome"], rec["adverse"], rec["needs_review"]) == ("other_provision", False, False)
    assert rec["decided_provision"].startswith(head) and rec["decided_provision_outcome"] == "위헌"
    assert "위헌" not in rec["outcome"] and rec["outcome_source"] == "주문"


def test_other_provision_head_itself_stays_adverse():
    assert _state(_rec(ORDER_2014HG16, 5, "특정범죄 가중처벌 등에 관한 법률", 4)) == "ADV"
    assert _state(_rec(ORDER_90HM82, 19, "국가보안법")) == "ADV"


@pytest.mark.parametrize("order,article,state,outcome", [
    # also a subject elsewhere in the 주문: the usual attribution, adverse
    ("갑법 제3조 중 제5조에 관한 부분 및 제5조는 헌법에 위반된다.", 5, "ADV", "위헌"),
    ("갑법 제3조 중 제5조에 관한 부분은 헌법에 위반되지 아니한다. 갑법 제5조는 헌법에 위반된다.", 5, "ADV", "위헌"),
    # its own 합헌 next to the adverse description stays review (2024헌바22 for 집시법 제6조), never clean
    ("갑법 제3조 중 제5조에 관한 부분은 헌법에 위반된다. 갑법 제5조는 헌법에 위반되지 아니한다.", 5, "REV", "합헌"),
    # the excluded part of a 부분합헌 stays review
    ("갑법 제5조 제1항 중 제3조에 관한 부분 이외에는 헌법에 위반되지 아니한다.", 3, "REV", "합헌"),
    # an unclear (hedged) holding stays review
    ("갑법 제3조 중 제5조에 관한 부분은 헌법에 위반된다고 할 것이고, 나머지 청구를 기각한다.", 5, "REV", "불명"),
    # not the clear "중 … 부분" shape: the earlier rules (review)
    ("갑법 제3조의 ‘A’에 제5조의 B가 포함되는 것으로 해석하는 한 헌법에 위반된다.", 5, "REV", "한정위헌"),
    ("갑법 제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분은 헌법에 위반된다.", 4, "REV", "위헌"),
    # an unattributed adverse 주문 next to it stays review
    ("1. 갑법 제3조 중 제5조에 관한 부분은 헌법에 위반되지 아니한다. 2. 위 법률조항은 헌법에 위반된다.", 5, "REV", None),
])
def test_other_provision_never_hides_the_articles_own_adverse(order, article, state, outcome):
    rec = _rec(order, article, "갑법")
    assert _state(rec) == state
    if outcome:
        assert outcome in rec["outcome"].split("/")


# 2017헌바456 (형법 제311조) and 2016헌바361 (국가보안법 제7조): upstream 전문 length 0 (live 2026-12-16); 판시사항 verbatim,
# 결정요지 abridged (the majority part and the start of the dissent)
HELD_2017HB456 = ("모욕죄를 규정하고 있는 형법 제311조(이하 ‘심판대상조항’이라 한다)가 명확성원칙과 과잉금지원칙에 위배되어 표현의 자유를 "
                  "침해하는지 여부(소극)")
GIST_2017HB456 = ("헌법재판소는 2013. 6. 27. 2012헌바37 결정에서 심판대상조항에 대해 합헌결정을 선고하였다. … 이 사건에서 위 선례와 달리 "
                  "판단할 만한 사정변경이 있다고 보기 어렵다.재판관 유남석, 재판관 김기영, 재판관 이미선의 반대의견 … 심판대상조항은 … "
                  "표현의 자유를 침해한다.")
HELD_2016HB361 = ("1. 국가보안법의 죄에 관하여 유기징역형을 선고할 때에 그 형의 장기 이하의 자격정지를 병과할 수 있도록 정한 "
                  "국가보안법(1991. 5. 31. 법률 제4373호로 개정된 것) 제14조 중 ‘제7조 제1항 가운데 찬양고무선전 또는 이에 동조한 자’에 "
                  "관한 부분 및 ‘제7조 제5항 가운데 제1항 중 찬양고무선전 또는 이에 동조할 목적으로 문서도화 기타의 표현물을 소지반포한 "
                  "자’에 관한 부분(이하 위 두 부분을 합하여 ‘심판대상조항’이라 한다)이 이중처벌금지원칙에 위반되는지 여부(소극)2. "
                  "심판대상조항이 책임과 형벌 간의 비례원칙에 위반되는지 여부(소극)")
GIST_2016HB361 = ("1. … 이중처벌금지원칙에 위반되지 아니한다.2. … 따라서 심판대상조항은 책임과 형벌 간의 비례원칙에 위반되지 아니한다. "
                  "재판관 이진성, 재판관 김이수, 재판관 강일원, 재판관 이선애, 재판관 유남석의 심판대상조항 중 ‘소지’ 부분에 대한 "
                  "위헌의견 … 헌법에 위반된다.")


def _no_order_case(case, title, held, gist, law, article, target="", ref=""):
    rows = [{"헌재결정례일련번호": "1", "사건번호": case, "종국일자": "20200101", "사건명": title}]
    f = {"사건번호": case, "종국일자": "20200101", "사건명": title, "심판대상조문": target, "판시사항": held,
         "결정요지": gist, "참조조문": ref, "전문": ""}
    return cn.check_article(law_name=law, article=article, branch=0, search=lambda q: {"rows": rows, "total": 1},
                            service=lambda i: dict(f))


def test_no_order_is_read_from_the_holding():
    """#138 item 4: 전문 empty, outcome from 판시사항 (outcome_source); clean, not a review of the whole answer."""
    out = _no_order_case("2017헌바456", "형법 제311조 위헌소원", HELD_2017HB456, GIST_2017HB456, "형법", 311,
                         target="형법(1995. 12. 29. 법률 제5057호로 개정된 것) 제311조")
    assert out["decision_status"] == "no_adverse_decision_in_searched_set"
    d = out["decisions"][0]
    assert (d["outcome"], d["outcome_source"], d["adverse"], d["needs_review"]) == ("합헌", "판시사항", False, False)
    assert d["outcome_note"].startswith("주문 미제공")
    out = _no_order_case("2016헌바361", "국가보안법 제14조 위헌소원", HELD_2016HB361, GIST_2016HB361, "국가보안법", 7,
                         ref="국가보안법(1991. 5. 31. 법률 제4373호로 개정된 것) 제7조 제1항, 제5항")
    d = out["decisions"][0]
    assert (d["outcome"], d["outcome_source"], d["adverse"], out["decision_status"]) == (
        "other_provision", "판시사항", False, "no_adverse_decision_in_searched_set")
    assert d["decided_provision"].startswith("국가보안법(1991. 5. 31. 법률 제4373호로 개정된 것) 제14조 중 ‘제7조 제1항")
    assert d["decided_provision"].endswith("소지반포한 자’에 관한 부분") and d["decided_provision_outcome"] == "합헌"


@pytest.mark.parametrize("case,held,gist,state,reason", [
    # a (적극) mark or adverse wording in the majority 결정요지: review (outcome 불명), never clean
    ("2099헌바1", "형법 제311조가 표현의 자유를 침해하는지 여부(적극)", "", "needs_review", None),
    ("2099헌바1", HELD_2017HB456, "심판대상조항은 헌법에 위반된다.", "needs_review", None),
    ("2099헌바1", HELD_2017HB456 + "2. 형법 제311조에 대한 심판청구가 적법한지 여부(한정 적극)", "", "needs_review", None),
    # not decidable: "주문 미제공" (unscannable), incomplete_search
    ("2099헌바1", "형법 제311조에 대한 심판청구가 적법한지 여부(소극)", "", "incomplete_search", "주문 미제공"),
    ("2099헌바1", "", "", "incomplete_search", "주문 미제공"),
    ("2099헌라1", HELD_2017HB456, "", "incomplete_search", "주문 미제공"),
])
def test_no_order_holding_rules(case, held, gist, state, reason):
    out = _no_order_case(case, "형법 제311조 위헌소원", held, gist, "형법", 311)
    assert out["decision_status"] == state
    if reason:
        assert out["searched_scope"]["unscannable"][0]["reason"].startswith(reason)
    else:
        assert out["decisions"][0]["needs_review_code"] == "outcome_unknown"
        assert out["decisions"][0]["needs_review_reason"].startswith("주문 미제공")


def test_no_order_constitutional_complaint_is_dismissal():
    out = _no_order_case("2099헌마1", "형법 제311조 위헌확인", HELD_2017HB456, "", "형법", 311)
    assert out["decisions"][0]["outcome"] == "기각"


def test_no_order_all_negative_holding_without_the_article_is_dropped():
    """2016헌마54 for 민법 제839조의2 shape: 판시사항 all (소극) about 공무원연금법; 참조조문 lists the article."""
    out = _no_order_case("2099헌마2", "공무원연금법 제46조의4 등 위헌확인",
                         "공무원연금법 제46조의4가 재산권을 침해하는지 여부(소극)", "", "민법", 839,
                         ref="민법(1990. 1. 13. 법률 제4199호로 개정된 것) 제839조 제1항")
    sc = out["searched_scope"]
    assert out["decision_status"] == "no_adverse_decision_in_searched_set" and not out["decisions"]
    assert sc["dropped_no_article_in_order"][0]["reason"].startswith("주문 미제공")


def test_one_space_order_heading():
    """2009헌마468 (live 전문 start): "주 문 … 이 유1." with single spaces."""
    f = {"전문": "사 건 2009헌마468 갑법 제5조 위헌확인 등청 구 인 김○수주 문이 사건 심판청구를 각하한다.이 유1. 사건의 개요"}
    assert cn.extract_order(f) == "이 사건 심판청구를 각하한다."
    assert cn.extract_order({"전문": "그 주 문 에서 이 유를 밝힌다."}) == ""


# 99헌바112 for 형법 제355조 (live, verbatim)
ORDER_99HB112 = ("1.구 새마을금고법(1989. 12. 30. 법률 제4152호로 개정되고, 1997. 12. 17. 법률 제5462호로 개정되기 전의 것) 제66조 "
                 "제1항 제2호는 헌법에 위반된다.2.구 새마을금고법 제20조 제1항 제7호에 대한 심판청구는 이를 각하한다.")
TARGET_99HB112 = ("구 새마을금고법(1989. 12. 30. 법률 제4152호로 개정되고, 1997. 12. 17. 법률 제5462호로 개정되기 전의 것) 제20조(임원의 "
                  "자격제한)①다음 각호의 1에 해당하는 자는 금고의 임원이 될 수 없다.1.～6. 생략7.이 법에 위반하거나 금고 또는 연합회의 "
                  "사업과 관련하여 형법 제355조 또는 형법 제356조에 해당하는 죄로 벌금 이상의 형의 선고를 받고 그 집행이 종료되거나 "
                  "집행을 받지 아니하기로 확정된 후 5년이 경과되지 아니한 자 및 형의 집행유예나 선고유예를 받고 그 기간이 만료된 날부터 "
                  "5년이 경과되지 아니한 자8.～10. 생략②～③ 생략")


@pytest.mark.parametrize("target,kept", [
    (TARGET_99HB112, False),                                       # quoted inside 새마을금고법 제20조's own text
    ("구 새마을금고법(…) 제20조 제1항 제7호 중 ‘형법 제355조’ 부분", False),
    ("구 새마을금고법(…) 제66조 제1항 제2호, 형법 제355조", True),      # a target item of its own
    ("구 새마을금고법 제20조(2010. 1. 1. 개정된 것), 형법 제355조 제1항", True),
])
def test_article_quoted_only_inside_another_provision_text_is_dropped(target, kept):
    """#138 item 5: the 주문 names other articles, never 제355조."""
    title = "구 새마을금고법 제66조 제1항 제2호 등 위헌소원"
    rows = [{"헌재결정례일련번호": "1", "사건번호": "99헌바112", "종국일자": "20010118", "사건명": title}]
    f = {"사건번호": "99헌바112", "종국일자": "20010118", "사건명": title, "심판대상조문": target, "판시사항": "",
         "결정요지": "", "참조조문": "", "전문": f"【주　　문】{ORDER_99HB112}【이　　유】1. 사건개요"}
    out = cn.check_article(law_name="형법", article=355, branch=0, search=lambda q: {"rows": rows, "total": 1},
                           service=lambda i: dict(f))
    assert bool(out["decisions"]) is kept
    if not kept:
        assert out["searched_scope"]["dropped_no_article_in_order"][0]["reason"].startswith("심판대상조문의 다른 조항 본문")
        assert out["decision_status"] == "no_adverse_decision_in_searched_set"


def test_low_weight_candidates_never_make_it_incomplete_on_their_own():
    """#138 item 2: a tier-3 row whose 사건명 has no statute-review mark (기소유예처분취소, 재판취소 등), unread or with no
    usable body, is listed (low_weight_unread) but not counted; one with such a mark still is."""
    t1 = {"헌재결정례일련번호": "1", "사건번호": "2099헌바1", "종국일자": "20990101", "사건명": "갑법 제7조 위헌소원"}
    low1 = {"헌재결정례일련번호": "2", "사건번호": "2099헌마2", "종국일자": "20980101", "사건명": "기소유예처분취소"}
    low2 = {"헌재결정례일련번호": "3", "사건번호": "2099헌마3", "종국일자": "20970101", "사건명": "재판취소"}
    rev = {"헌재결정례일련번호": "4", "사건번호": "2099헌바4", "종국일자": "20960101", "사건명": "을법 제3조 등 위헌소원"}
    body1 = {"사건번호": "2099헌바1", "사건명": t1["사건명"], "전문": "【주　　문】갑법 제7조는 헌법에 위반되지 아니한다.【이　　유】"}

    def run(rows, max_scan, bodies):
        return cn.check_article(law_name="갑법", article=7, branch=0, search=lambda q: {"rows": rows, "total": len(rows)},
                                service=lambda i: bodies.get(i), max_scan=max_scan)
    out = run([t1, low1, low2], 2, {"1": body1})     # low1 read: no body (unscannable); low2 not read
    sc = out["searched_scope"]
    assert out["decision_status"] == "no_adverse_decision_in_searched_set" and sc["incomplete"] is False
    assert sc["low_weight_unread"] == ["2099헌마3", "2099헌마2"]
    assert sc["unscannable"][0]["low_weight"] is True and len(sc["not_scanned"]) == 1
    assert sc["not_scanned_by_title"]["no_review_title"] == 1
    assert "비중이 낮아 결과 판정에 넣지 않습니다(low_weight_unread)" in cn.scope_summary(sc)
    assert cn.read_summary(out) == "읽은 결정 1건: 합헌 1, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건."
    assert out["searched_scope"]["incomplete_only_other_titles"] is False
    # a statute-review 사건명 for another law still counts; incomplete_only_other_titles keeps its meaning
    out = run([t1, rev, low1], 1, {"1": body1})
    sc = out["searched_scope"]
    assert out["decision_status"] == "incomplete_search" and sc["incomplete_only_other_titles"] is True
    assert sc["not_scanned_by_title"] == {"article_in_title": 0, "law_in_title": 0, "other_review_title": 1,
                                          "no_review_title": 1, "no_review_title_etc": 0}
    # a 사건명 ending in "등" may hide a statute review (2016헌마33 "…취소 등"): it counts
    etc = dict(low2, 사건명="기소유예처분취소 등")
    out = run([t1, etc], 1, {"1": body1})
    assert out["decision_status"] == "incomplete_search" and out["searched_scope"]["low_weight_unread"] == []
    assert out["searched_scope"]["not_scanned_by_title"]["no_review_title_etc"] == 1
    # an adverse low-weight row that is read is never hidden
    adverse = {"사건번호": "2099헌마2", "사건명": "기소유예처분취소",
               "전문": "【주　　문】1. 갑법 제7조는 헌법에 위반된다. 2. 기소유예처분을 취소한다.【이　　유】"}
    out = run([t1, low1], 2, {"1": body1, "2": adverse})
    assert out["decision_status"] == "adverse_decision_found"


def test_review_statement_also_says_unread_candidates_count(check):
    """#138: needs_review with unread counted candidates says so (results limited to what was read)."""
    ORDERS["990004"] = {"case_number": "2099헌가11", "decision_date": "20990101", "target_provisions": "",   # synthetic
                        "case_name": f"{GACHUK} 제51조 위헌제청",
                        "order": f"{GACHUK} 제52조의 ‘A’에 제51조의 B가 포함되는 것으로 해석하는 한 헌법에 위반된다."}
    ORDERS["990005"] = {"case_number": "2099헌바12", "decision_date": "20980101", "target_provisions": "",
                        "case_name": f"{GACHUK} 제51조 위헌소원", "order": f"{GACHUK} 제51조는 헌법에 위반되지 아니한다."}
    LISTS[f"{GACHUK} 제51조"] = [row("2099헌가11"), row("2099헌바12")]
    try:
        out = check(law_name=GACHUK, article=51, max_scan=1)
    finally:
        del LISTS[f"{GACHUK} 제51조"], ORDERS["990004"], ORDERS["990005"]
    st = out["statement"]
    assert out["decision_status"] == "needs_review"
    assert "읽지 않은 후보 1건(사건명에 이 조문 1건)" in st
    assert st.endswith("결과 판정에 넣는 후보 중 읽지 않았거나 쓸 수 없는 것이 있습니다. 결과는 읽은 결정에 한합니다(목록: "
                       "searched_scope.not_scanned·unscannable, max_scan을 늘려 더 읽을 수 있음).")


# ---- #138 review follow-ups ----

@pytest.mark.parametrize("held,gist,how", [
    # S1: a question in the positive form flips (소극): "헌법에 합치되는지 여부(소극)" is 헌법불합치 (2002헌바104)
    ("형법 제311조가 헌법에 합치되는지 여부(소극)", "", "none"),
    ("형법 제311조가 과잉금지원칙에 부합하는지 여부(소극)", "", "none"),
    ("형법 제311조가 과잉금지원칙에 위반되지 않는지 여부(소극)", "", "none"),
    ("형법 제311조에 의한 제한이 헌법상 정당화되는지 여부(소극)", "", "none"),
    ("형법 제311조가 합헌인지 여부(소극)", "", "none"),
    # S1: the majority 결정요지 guard
    (HELD_2017HB456, "형법 제311조는 헌법에 합치하지 아니한다.", "adverse"),
    (HELD_2017HB456, "형법 제311조는 헌법에 위배된다.", "adverse"),
    (HELD_2017HB456, "형법 제311조는 과잉금지원칙에 반하여 표현의 자유를 침해한다.", "adverse"),
    (HELD_2017HB456, "형법 제311조는 헌법에 위반되므로 위헌으로 선언한다.", "adverse"),
    (HELD_2017HB456, "재판관 전원의 일치된 의견으로 형법 제311조는 헌법에 위반된다.", "adverse"),
    (HELD_2017HB456, "형법 제311조를 A로 해석하는 한 헌법에 위반된다고 할 것이다.", "adverse"),
    # a (적극) mark not after "여부"
    (HELD_2017HB456 + " 나. 형법 제307조 제2항이 위헌인지(적극)", "", "adverse"),
    # a dissent stays outside the majority part
    (HELD_2017HB456, "형법 제311조는 위헌이라고 할 수 없다. 재판관 갑의 반대의견 형법 제311조는 헌법에 위반된다.", "ok"),
    (HELD_2017HB456, "형법 제311조는 위헌이라고 할 수 없다. [반대의견] 형법 제311조는 헌법에 위반된다.", "ok"),
    # S2: named only as a point of comparison
    ("갑법 제5조가 형법 제311조와 비교하여 평등원칙에 위반되는지 여부(소극)", "", "none"),
    ("갑법 제5조가 형법 제311조에 비하여 과잉형벌에 해당하는지 여부(소극)", "", "none"),
])
def test_holding_polarity_and_guards(held, gist, how):
    got, _ = cn.classify_holding({"판시사항": held, "결정요지": gist}, 311, 0, "형법", "2017헌바456")
    assert got == how


@pytest.mark.parametrize("order", [
    "1.구 새마을금고법 제66조 제1항 제2호는 헌법에 위반된다.2.형법 제354조 내지 제356조는 헌법에 위반되지 아니한다.",
    "1.구 새마을금고법 제66조 제1항 제2호는 헌법에 위반된다.2.형법 제354조부터 제356조까지는 헌법에 위반되지 아니한다.",
    "1.구 새마을금고법 제20조 제1항 제7호에 대한 심판청구를 각하한다.2.위 법률조항은 헌법에 위반된다.",
    "1.구 새마을금고법 제20조 제1항 제7호에 대한 심판청구를 각하한다.2.이 사건 법률조항은 위헌이다.",
])
def test_quoted_target_drop_exceptions(order):
    """S3: a range, an unattributed adverse 주문 or an unparsed 위헌 wording keeps the row (main path)."""
    title = "구 새마을금고법 제66조 제1항 제2호 등 위헌소원"
    rows = [{"헌재결정례일련번호": "1", "사건번호": "99헌바112", "종국일자": "20010118", "사건명": title}]
    f = {"사건번호": "99헌바112", "종국일자": "20010118", "사건명": title, "심판대상조문": TARGET_99HB112, "판시사항": "",
         "결정요지": "", "참조조문": "", "전문": f"【주　　문】{order}【이　　유】1. 사건개요"}
    out = cn.check_article(law_name="형법", article=355, branch=0, search=lambda q: {"rows": rows, "total": 1},
                           service=lambda i: dict(f))
    assert out["decisions"] and not out["searched_scope"]["dropped_no_article_in_order"]


def test_decided_provision_drops_the_claimant_lead():
    """2021헌마1192 (live 주문 shape): the provision starts after "청구인 …의"."""
    order = ("청구인 사단법인 ○○협회 심판청구 및 청구인 임○○, 이○○의 가축전염병 예방법(2017. 10. 31. 법률 제14977호로 "
             "개정된 것) 제48조 제3항 제2호 중 ‘제19조 제1항’, ‘제20조 제1항’에 관한 부분에 대한 심판청구를 모두 각하한다.")
    rec = _rec(order, 19, "가축전염병 예방법")
    assert rec["outcome"] == "other_provision"
    assert rec["decided_provision"].startswith("가축전염병 예방법(2017. 10. 31. 법률 제14977호로 개정된 것) 제48조")


def test_statement_counts_other_provision_adverse(check):
    out = check(law_name=GACHUK, article=50)
    assert "다른 조항 결정 1건(그중 다른 조항 위헌·헌법불합치·한정위헌 1건)" in out["statement"]


# ---- #138 second review ----

@pytest.mark.parametrize("held,gist,how", [
    # "침해한다거나 / 침해한다는 / 침해한다고" is a claim, not a holding (2003헌마601 결정요지)
    (HELD_2017HB456, "청구인은 형법 제311조가 표현의 자유를 침해한다거나 평등권을 침해한다고 주장한다. 그러나 이유 없다.", "ok"),
    (HELD_2017HB456, "형법 제311조가 표현의 자유를 침해한다는 주장은 이유 없다.", "ok"),
    (HELD_2017HB456, "선례는 위헌이라는 취지의 결정이 아니다.", "ok"),
    # comparison only when another article is the subject
    ("형법 제311조가 갑법 제5조와 비교하여 평등원칙에 위반되는지 여부(소극)", "", "ok"),
    # the majority part is not cut at "재판관 N인의 합헌의견" / "법정의견"
    (HELD_2017HB456, "재판관 4인의 합헌의견 형법 제311조는 헌법에 위반된다.", "adverse"),
    (HELD_2017HB456, "법정의견 형법 제311조는 헌법에 위배된다.", "adverse"),
    (HELD_2017HB456, "형법 제311조는 위헌이 아니다. 재판관 갑의 보충의견 형법 제311조는 헌법에 위반된다.", "ok"),
])
def test_holding_second_review(held, gist, how):
    got, _ = cn.classify_holding({"판시사항": held, "결정요지": gist}, 311, 0, "형법", "2017헌바456")
    assert got == how


def test_statement_other_provision_without_adverse_has_no_count():
    out = {"decisions": [{"outcome": "other_provision", "needs_review": False, "decided_provision_outcome": "합헌"}],
           "adverse_decisions": []}
    text = cn.read_summary(out)
    assert "다른 조항 결정 1건은" in text and "그중" not in text
