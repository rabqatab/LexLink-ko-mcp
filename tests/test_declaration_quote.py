"""prec_status: ``declaration_quote`` on 확인 필요 answers (issue #160, offline).

All decision bodies are SYNTHETIC: they copy only sentence shapes of 전원합의체 declarations; case numbers are plain
tokens. ``target_confirmed`` (``names_this_case`` before rule revision 4) follows the rule fixed before implementation (issue #160 comment, DESIGN (78)).
"""

import json

import pytest

from lexlink import overrule_graph as og
from lexlink import precedent_status as ps
from lexlink.cache import get_cache
import test_overrule_graph as tog
import test_prec_status as ts
import test_prec_status_declaration_forms as tdf

pytestmark = pytest.mark.unit

K1 = {(2010, "다", 1)}


def q(body, keys=K1, field="판례내용", anchor=None, sid="7"):
    return ps.declaration_quote({field: body}, keys, sid, anchor)


def names(body, keys=K1):
    got = q(body, keys)
    return False if got is None else got["target_confirmed"]   # no quote: nothing is named


# ---- target_confirmed: true forms -------------------------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "대법원 2010. 1. 1. 선고 2010다1 판결은 이 판결의 견해에 배치되는 범위 내에서 이를 변경하기로 한다.",
    "따라서 종전의 대법원 2010다1 판결을 비롯한 같은 취지의 판결들은 모두 변경한다.",
    "그러므로 2009다5, 2010다1 판결 등은 본 판결로서 모두 폐기하는 바이다.",            # named in the list
])
def test_the_sentence_confirms_this_case(body):
    got = q(body)
    assert got == {"text": body, "truncated": False, "source_id": "7", "field": "판례내용",
                   "case_number_in_sentence": True, "target_confirmed": True}


# ---- rule revision 5 (review M4, S8, S9) ---------------------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "2010다1 판결은 변경함이 상당하다.",
    "2010다1 판결은 폐기되어야 한다.",
    "상고이유의 요지는 다음과 같다. 2010다1 판결은 폐기되어야 한다.",       # reported content over two sentences
    "원고의 주장은 이렇다. 2010다1 판결은 변경되어야 한다.",
    "반대 견해의 논거는 이러하다. 2010다1 판결은 변경함이 상당하다.",
    "그렇다면 2010다1 판결은 폐기되어야 한다.",
])
def test_m4_soft_final_forms_never_confirm(body):
    got = q(body)
    assert (got["case_number_in_sentence"], got["target_confirmed"]) == (True, False)
    assert ps.quote_sentence([("2013므2250", got)], "w") == IN_SENTENCE("2013므2250 판결", "w")


@pytest.mark.parametrize("intro", [
    "대법원장 갑을병의 반대의견은 다음과 같다. ",
    "대법원장 갑을의 별개의견 ",
    "대법관 갑은 아래와 같이 의견을 개진한다. ",
    "대법관 갑은 다음과 같이 그 의견을 밝힌다. ",
    "대법관 갑의 의견은 다음과 같다. ",
])
def test_s8_minority_intros(intro):
    got = q("상고를 기각한다. " + intro + "2010다1 판결은 이를 변경한다.")
    assert got is None or got["target_confirmed"] is False
    assert names("상고를 기각한다. 2010다1 판결은 이를 변경한다.") is True   # without the intro: confirmed


def test_s9_a_truncated_quote_keeps_the_number_of_its_full_sentence():
    body = "2010다1 판결 및 " + "그 밖의 여러 사정을 함께 고려한 " * 40 + "종전 판결들은 모두 이를 변경하기로 한다."
    got = q(body)
    assert got["truncated"] is True and "2010다1" not in got["text"]
    assert (got["case_number_in_sentence"], got["target_confirmed"]) == (True, False)
    st = ps.quote_sentence([("2013므2250", got)], "w")
    assert st == IN_SENTENCE("2013므2250 판결", "w") and "적혀 있지 않습니다" not in st
    # a truncated quote whose full sentence lacks the number says so
    other = "2009다5 판결 및 " + "그 밖의 여러 사정을 함께 고려한 " * 40 + "종전 판결들은 모두 이를 변경하기로 한다."
    got = q(other)
    assert got["truncated"] is True and (got["case_number_in_sentence"], got["target_confirmed"]) == (False, False)
    assert ps.quote_sentence([("2013므2250", got)], "w") == NOT_IN("2013므2250 판결", "w")


@pytest.mark.parametrize("body", [
    # round-2 review (M3): only a connective, 종전의/기존의/위 and a citation head may come before the number; real
    # declarations that open with a description are false too (conservative by design)
    "이와 달리 판단한 대법원 2010다1 판결을 비롯한 같은 취지의 판결들은 모두 변경한다.",
    "위 견해와 저촉되는 2009다5, 2010다1 판결 등은 본 판결로서 모두 폐기하는 바이다.",
])
def test_a_described_prefix_is_false_even_for_a_real_declaration(body):
    assert names(body) is False


def test_the_62다836_shape_is_quoted_but_not_named_under_the_whitelists():
    # #151 form: a description of another decision's holding ("…재심사유가 된다는 취지의") sits between 62다836 and the
    # verb (M2), and before 70다2326 (M3): every number of that sentence is false
    got = ps.declaration_quote({"판례내용": tdf.SHAPE_62}, {tdf.key_62()}, "2")
    assert got["target_confirmed"] is False and got["text"] == tdf.SHAPE_62
    for key in ((1967, "다", 874), (1970, "다", 2326), (1967, "다", 87)):
        assert ps.declaration_quote({"판례내용": tdf.SHAPE_62}, {key}, "2")["target_confirmed"] is False


# ---- target_confirmed: the three false forms (rule 3) -------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "2010다1 판결은 변경할 필요가 없고, 2011다2 판결은 변경한다.",
    "2010다1 판결의 견해는 변경할 것은 아니나 2011다2 판결은 폐기하기로 한다.",
    "2010다1 판결을 변경하지 아니하고 2011다2 판결은 변경한다.",
    "2010다1 판결은 폐기할 것은 아니며 2011다2 판결은 폐기한다.",
])
def test_a_negation_between_number_and_verb_is_false(body):
    assert names(body) is False
    # the case the verb does change is false too: a clause about another case comes before it (M3 prefix)
    assert names(body, {(2011, "다", 2)}) is False


def test_a_view_of_the_named_case_is_not_whitelisted():
    # "B 판결의 견해를 폐기한다": "의 견해" is not list filler, so even B is not named (review M2: no loosening)
    body = "2010다1 판결은 폐기할 것은 아니며 2011다2 판결의 견해를 폐기한다."
    assert names(body) is False and names(body, {(2011, "다", 2)}) is False


@pytest.mark.parametrize("body", ["2010다1 판결은 변경하지 아니한다.", "2010다1 판결을 변경할 것은 아니다.",
                                  "2010다1 판결은 폐기할 필요가 없다."])
def test_a_negated_declaration_alone_is_no_declaration(body):
    assert q(body) is None


@pytest.mark.parametrize("body", ["2010다1 판결은 유지하고 2011다2 판결은 변경한다.",
                                  "2010다1 판결은 그대로 유지하되, 2011다2 판결은 폐기하는 바이다.",
                                  "2010다1 판결은 유지하기로 하고 2011다2 판결은 변경하기로 한다."])
def test_a_keep_marker_is_false(body):
    assert names(body) is False and names(body, {(2011, "다", 2)}) is False   # M3 prefix: false for both


@pytest.mark.parametrize("body", ["2010다1 판결의 취지에 따라 2011다2 판결을 변경한다.",
                                  "2010다1 판결의 취지에 비추어 2011다2 판결은 이를 변경하기로 한다.",
                                  "2010다1 판결 참조. 2011다2 판결은 변경한다.",   # a neighbouring "sentence" too
                                  "종래 판례는 그러하였다(2010다1 판결 참조), 이러한 견해는 폐기한다."])
def test_a_basis_marker_is_false(body):
    assert names(body) is False


# ---- token-exact keys, years, joined numbers ---------------------------------------------------------------------

def test_same_prefix_numbers_do_not_count():
    assert names("2010다12 판결은 이를 변경하기로 한다.") is False
    assert names("2010다1 판결은 이를 변경하기로 한다.", {(2010, "다", 12)}) is False
    assert names("2010다1 판결은 이를 변경하기로 한다.", {(2010, "나", 1)}) is False


def test_two_and_four_digit_years_are_one_key():
    assert names("94므1713 판결은 이를 변경한다.", {(1994, "므", 1713)}) is True
    assert names("1994므1713 판결은 이를 변경한다.", {(1994, "므", 1713)}) is True


def test_the_second_number_of_a_joined_case_counts():
    body = "대법원 1995. 5. 23. 선고 94므1713, 1720 판결은 이 판결의 견해에 배치되는 범위에서 변경하기로 한다."
    assert names(body, {(1994, "므", 1720)}) is True
    assert names(body, {(1994, "므", 1721)}) is False


# ---- rule 4: neighbouring sentences, 참조판례, "등" ----------------------------------------------------------------

def test_a_number_in_a_neighbouring_sentence_does_not_count():
    body = "종래 2010다1 판결은 그와 같이 보았다. 이와 견해를 달리하는 판결들은 모두 변경하기로 한다."
    got = q(body)
    assert got["target_confirmed"] is False and got["text"] == "이와 견해를 달리하는 판결들은 모두 변경하기로 한다."
    # the status rules' splitter runs "…(… 참조). 다음 문장" together; this field ends a sentence at ")."
    body = "종래 대법원은 그렇게 보아 왔다(2010다1 판결 등 참조). 그러나 이러한 견해는 폐기하기로 한다."
    got = q(body)
    assert got["target_confirmed"] is False and got["text"] == "그러나 이러한 견해는 폐기하기로 한다."


def test_a_number_only_in_참조판례_does_not_count():
    fields = {"참조판례": "대법원 2010. 1. 1. 선고 2010다1 판결(변경)",
              "판례내용": "이와 달리 본 대법원 판결들은 이 판결의 견해에 배치되는 범위에서 모두 변경한다."}
    got = ps.declaration_quote(fields, K1, "7")
    assert got["field"] == "판례내용" and got["target_confirmed"] is False


def test_a_number_only_implied_by_deung_does_not_count():
    body = "대법원 2009. 5. 1. 선고 2009다5 판결 등은 이 판결의 견해에 배치되는 범위 내에서 모두 변경한다."
    assert names(body) is False
    assert names(body, {(2009, "다", 5)}) is True


# ---- rule 1: majority opinion only -----------------------------------------------------------------------------

@pytest.mark.parametrize("head", ["[대법관 갑을병의 반대의견] ", "대법관 갑을병의 별개의견은 다음과 같다. ",
                                  "[대법관 갑을병, 정무기의 별개의견] ", "대법원판사 갑을병의 소수의견은 다음과 같다. "])
def test_a_declaration_in_a_separate_or_dissenting_opinion_is_never_quoted(head):
    minority = "2010다1 판결은 이를 폐기하기로 한다."
    assert ps.declaration_quote({"판례내용": "[다수의견] 상고를 기각한다. " + head + minority}, K1, "7") is None
    # with a majority generic declaration before it, that one is quoted and it names no case
    body = "[다수의견] 이와 다른 종전 판결들은 모두 변경하기로 한다. " + head + minority
    got = ps.declaration_quote({"판례내용": body}, K1, "7")
    assert got["text"] == "이와 다른 종전 판결들은 모두 변경하기로 한다." and got["target_confirmed"] is False


# ---- rule 5: truncation ------------------------------------------------------------------------------------------

def test_a_truncated_sentence_is_false_and_says_so():
    body = "2010다1 판결 및 " + "그 밖의 여러 사정을 함께 고려한 " * 40 + "종전 판결들은 모두 이를 변경하기로 한다."
    got = q(body)
    assert got["truncated"] is True and got["target_confirmed"] is False
    assert len(got["text"]) <= ps.DECLARATION_QUOTE_MAX and "변경하기로 한다" in got["text"]
    assert got["text"].startswith("…") and got["text"][1:].strip() in body
    short = "2010다1 판결은 이를 변경하기로 한다."
    assert q(short)["truncated"] is False


def test_generic_declarations_name_no_case_and_the_anchor_picks_the_leads_sentence():
    body = ("종래 2010다1 판결은 다르게 보았다. 첫째 문장의 판결들은 모두 변경하기로 한다. "
            "또 이와 다른 대법원 판결들은 이 판결의 견해에 배치되는 범위에서 변경한다.")
    got = q(body, anchor=("판례내용", "…또 이와 다른 대법원 판결들은 이 판결의 견해에"))
    assert got["text"].startswith("또 이와 다른") and got["target_confirmed"] is False
    assert q(body)["text"] == "첫째 문장의 판결들은 모두 변경하기로 한다."   # no anchor: the first


def test_no_declaration_sentence_gives_no_quote():
    assert q("2010다1 판결을 참조하였다.") is None
    assert q("사용자가 취업규칙을 변경하고자 하는 경우 2010다1 판결에 따른다.") is None


# ---- the statement ---------------------------------------------------------------------------------------------

def _scan(body, case_no="75다634"):
    bodies = {}
    out = ps.check_status(key=tdf.key_62(), co_keys=[], case_text="62다836", target_row=tdf._TGT,
                          search=lambda p: {"rows": [tdf._TGT] if "nb" in p else [tdf._EB], "total": 1},
                          service=lambda pid: {"사건번호": case_no, "판례내용": body}, bodies=bodies)
    return out, bodies


def _statement(out):
    return ps.statement(out["overruling_status"], "62다836", out["searched_scope"], 0,
                        out["cited_without_change_marker"], out["leads"])


def CONFIRMED(x, where="leads[].declaration_quote"):
    return (f" 이번 조회에서 읽은 {x}에 이 사건번호를 변경·폐기 대상으로 적은 문장({where})이 있으나, "
            "이 문장만으로 변경을 확정하지 않습니다(확인 필요).")


def IN_SENTENCE(x, where="leads[].declaration_quote"):   # rule revision 5 (S10): neutral wording
    return (f" 이번 조회에서 읽은 {x}에 이 사건번호와 '변경·폐기' 낱말이 함께 나오는 문장({where})이 있습니다. "
            "부정·조건·근거 인용일 수도 있어 이 판례를 변경한다는 뜻인지는 판단하지 않았습니다(확인 필요).")


def NOT_IN(x, where="leads[].declaration_quote"):
    return f" 이번 조회에서 읽은 {x}의 변경·폐기 문장({where})에는 이 사건번호가 적혀 있지 않습니다(확인 필요)."


SOFT_62 = "1963.4.25. 선고 62다836 판결은 변경함이 상당하다."   # a soft lead: the sentence names this case


def _with_sentence(before, sentence):
    head, rest = before.split(" 변경 여부는 확인 필요입니다.")
    return head + sentence + " 변경 여부는 확인 필요입니다." + rest


def test_a_soft_lead_is_in_sentence_but_never_confirmed():
    # rule revision 5 (M4): "…함이 상당하다" / "…되어야 한다" never confirm
    out, bodies = _scan(SOFT_62)
    assert out["leads"][0]["wording"] == "soft_change_wording"
    before = _statement(out)
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    dq = out["leads"][0]["declaration_quote"]
    assert dq == {"text": SOFT_62, "truncated": False, "source_id": "2", "field": "판례내용",
                  "case_number_in_sentence": True, "target_confirmed": False}
    assert _statement(out) == _with_sentence(before, IN_SENTENCE("75다634 판결"))


def test_confirmed_adds_the_confirmed_sentence_and_keeps_check_needed():
    # a confirming sentence is read as evidence by the status rules, so a lead carrying one is built by hand here
    out, _ = _scan(SOFT_62)
    before = _statement(out)
    confirming = "1963.4.25. 선고 62다836 판결은 이를 변경한다."
    ps.attach_lead_quotes(out["leads"], {"2": {"사건번호": "75다634", "판례내용": confirming}}, {tdf.key_62()})
    dq = out["leads"][0]["declaration_quote"]
    assert (dq["case_number_in_sentence"], dq["target_confirmed"]) == (True, True)
    after = _statement(out)
    assert after == _with_sentence(before, CONFIRMED("75다634 판결"))
    assert out["overruling_status"] == ps.POSSIBLE and "확정하지 않습니다(확인 필요)" in after and "변경되었습니다" not in after


def test_the_62다836_shape_lead_is_in_sentence_but_not_confirmed():
    out, bodies = _scan(tdf.SHAPE_62)
    before = _statement(out)
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    dq = out["leads"][0]["declaration_quote"]
    assert (dq["case_number_in_sentence"], dq["target_confirmed"]) == (True, False)
    assert _statement(out) == _with_sentence(before, IN_SENTENCE("75다634 판결"))
    assert "대상으로 적은" not in _statement(out)


@pytest.mark.parametrize("body", [
    "1963.4.25. 선고 62다836 판결은 변경할 필요가 없고, 이와 다른 판결들은 변경한다.",             # negation
    "1963.4.25. 선고 62다836 판결의 취지에 따라 이와 다른 판결들은 이를 변경하기로 한다.",       # basis
    "1963.4.25. 선고 62다836 판결은 그대로 유지하고 이와 견해를 달리한 판결들은 변경한다.",        # keep
])
def test_negation_basis_or_keep_is_in_sentence_but_never_confirmed(body):
    got = ps.declaration_quote({"판례내용": body}, {tdf.key_62()}, "2")
    assert (got["case_number_in_sentence"], got["target_confirmed"]) == (True, False)
    assert ps.quote_sentence([("75다634", got)], "leads[].declaration_quote") == IN_SENTENCE("75다634 판결")


def test_the_sentence_speaks_for_the_strongest_quote_and_says_deung():
    conf = {"case_number_in_sentence": True, "target_confirmed": True}
    ins = {"case_number_in_sentence": True, "target_confirmed": False}
    out = {"case_number_in_sentence": False, "target_confirmed": False}
    w = "x"
    assert ps.quote_sentence([("A", out), ("B", ins)], w) == IN_SENTENCE("B 판결(인용한 판결 2건 중)", w)
    assert ps.quote_sentence([("A", ins), ("B", conf), ("C", out)], w) == CONFIRMED("B 판결(인용한 판결 3건 중)", w)
    assert ps.quote_sentence([("A", out), ("B", out)], w) == NOT_IN("A 판결(인용한 판결 2건 중)", w)
    assert ps.quote_sentence([("A", out), ("A", ins)], w) == IN_SENTENCE("A 판결", w)   # one decision: no count
    assert ps.quote_sentence([("A", None)], w) == "" and ps.quote_sentence([], w) == ""


def test_a_body_of_another_case_under_the_id_gets_no_quote():
    # review S2b: the body read under the lead's id must carry the lead's case number
    out, bodies = _scan(SOFT_62, case_no="80다1")
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    assert "declaration_quote" not in out["leads"][0]
    out, bodies = _scan(SOFT_62, case_no="75다634, 75다635")   # a joined number sharing the key is the same decision
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    assert out["leads"][0]["declaration_quote"]["case_number_in_sentence"] is True


def test_only_the_first_three_leads_get_a_quote():
    rows = [{**tdf._EB, "사건번호": f"7{i}다1", "판례일련번호": str(10 + i)} for i in range(5)]
    bodies = {str(10 + i): {"사건번호": f"7{i}다1", "판례내용": SOFT_62} for i in range(5)}
    leads = [{"source": {"case_number": r["사건번호"], "id": r["판례일련번호"]}, "wording": "soft_change_wording",
              "cited_as": {"field": "판례내용", "quote": SOFT_62}} for r in rows]
    ps.attach_lead_quotes(leads, bodies, {tdf.key_62()})
    assert ["declaration_quote" in ld for ld in leads] == [True, True, True, False, False]


@pytest.mark.parametrize("body,in_sentence", [
    # generic lead: the departed citation plus an undirected declaration (the number is not in the quoted sentence)
    ("종래 대법원은 1963.4.25. 선고 62다836 판결과 같이 판시하여 왔다. 이와 견해를 달리하는 판결들은 모두 변경하기로 한다.",
     False),
    # unparsed lead kept by the #151 review rule (main read it as evidence) though the case is kept before the verb
    ("그 밖에 1963.4.25. 선고 62다836 판결은 그대로 유지하고 이와 견해를 달리한 판결들은 변경한다.", True),
])
def test_unconfirmed_quotes_say_what_their_fields_say(body, in_sentence):
    out, bodies = _scan(body)
    assert out["overruling_status"] == ps.POSSIBLE, out
    before = _statement(out)
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    dq = out["leads"][0]["declaration_quote"]
    assert (dq["case_number_in_sentence"], dq["target_confirmed"]) == (in_sentence, False)
    want = (IN_SENTENCE if in_sentence else NOT_IN)("75다634 판결")
    assert _statement(out) == _with_sentence(before, want) and "대상으로 적은" not in _statement(out)


# ---- end to end: byte-identical paths, lead quotes, dataset next steps ------------------------------------------

@pytest.fixture
def no_quotes(monkeypatch):
    """Turns #160 off (no quote anywhere), to compare the same call with and without it."""
    def off():
        monkeypatch.setattr(ps, "attach_lead_quotes", lambda *a, **k: None)
        monkeypatch.setattr(ps, "step_quotes", lambda steps, *a, **k: [None] * len(steps[:ps.NEXT_STEP_MAX]))
    return off


def _dump(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True)


@pytest.mark.parametrize("case,graph", [("94므1713", None), ("94므1713", "verified"), ("94므1713", "manual"),
                                        ("92다17754", None)])
def test_overruled_found_and_clean_results_are_byte_identical(monkeypatch, tmp_path, no_quotes, case, graph):
    st, _ = _status(monkeypatch)
    if graph:
        monkeypatch.setenv(og.ENV_VAR, str(tog.write(tmp_path / "g.jsonl", tog.v02(graph, overruled=case))))
    og._GRAPH.__init__()
    get_cache().invalidate()
    with_quotes = st(case_number=case)
    if graph is None:
        assert with_quotes["overruling_status"] in (ps.OVERRULED_FOUND, ps.NONE_FOUND)
    else:
        assert with_quotes["overruling_status"] == ps.OVERRULED_FOUND
    no_quotes()
    og._GRAPH.__init__()
    get_cache().invalidate()
    assert _dump(st(case_number=case)) == _dump(with_quotes)
    assert "declaration_quote" not in _dump(with_quotes)


def _status(monkeypatch):
    import lexlink.server as server_mod
    import test_prec_service_check_overruled as tsvc
    monkeypatch.setattr(server_mod, "LawAPIClient", tsvc.Fake)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    monkeypatch.delenv(og.ENV_VAR, raising=False)
    monkeypatch.delenv(og.BLOCK_ENV_VAR, raising=False)
    ts.FakeClient.calls, tsvc.Fake.fail_search = [], False
    tsvc.Fake.body_missing, tsvc.Fake.garbage, tsvc.Fake.totals = set(), set(), {}
    get_cache().invalidate()
    server = server_mod.create_server()
    return (lambda **kw: server._tool_manager.get_tool("prec_status").fn(**kw),
            lambda **kw: server._tool_manager.get_tool("prec_service").fn(**kw))


def _decision(body):
    """The 2013므2250 fixture with a synthetic 판례내용 and no 참조판례 (so nothing in it is a marker)."""
    return {**ts.DECISION, "참조판례": "", "판시사항": "", "판결요지": "", "판례내용": body}


def test_generic_change_cited_as_support_stays_byte_identical(monkeypatch, no_quotes):
    # a clean result whose read decision cites this case as plain support next to an undirected declaration
    body = ("이 사건 법리는 1992. 9. 14. 선고 92다17754 판결 등을 참조한다. 이와 견해를 달리하는 대법원 판결들은 "
            "이 판결의 견해에 배치되는 범위 내에서 모두 변경한다.")
    monkeypatch.setattr(ts, "DECISION", _decision(body))
    st, _ = _status(monkeypatch)
    out = st(case_number="92다17754")
    assert out["overruling_status"] == ps.NONE_FOUND and out["cited_without_change_marker"][0]["generic_change"]
    no_quotes()
    get_cache().invalidate()
    assert _dump(st(case_number="92다17754")) == _dump(out) and "declaration_quote" not in _dump(out)


def test_possible_lead_carries_the_quote_end_to_end(monkeypatch):
    body = "1992. 9. 14. 선고 92다17754 판결은 변경함이 상당하다."
    monkeypatch.setattr(ts, "DECISION", _decision(body))
    st, svc = _status(monkeypatch)
    out = st(case_number="92다17754")
    assert out["overruling_status"] == ps.POSSIBLE
    lead = out["leads"][0]
    assert lead["wording"] == "soft_change_wording"
    assert lead["declaration_quote"] == {"text": body, "truncated": False, "source_id": "187486", "field": "판례내용",
                                         "case_number_in_sentence": True, "target_confirmed": False}
    assert IN_SENTENCE("2013므2250 판결") + " 변경 여부는 확인 필요입니다." in out["statement"]
    assert "declaration_quote" not in out["next_step"][0]   # a lead's quote sits on the lead only
    get_cache().invalidate()
    chk = svc(id="1", check_overruled=True)["overruled_check"]   # prec_service(check_overruled) copies the leads
    assert chk["leads"][0]["declaration_quote"]["case_number_in_sentence"] is True


def test_dataset_edge_next_step_carries_the_quote_of_a_decision_read_in_this_call(monkeypatch, tmp_path):
    # the live rules read the sentence as support ("… 등 참조"), the dataset says 2013므2250 changed 92다17754
    body = "종래 견해는 다르다(1992. 9. 14. 선고 92다17754 판결 등 참조). 이와 다른 종전 대법원 판결들은 모두 변경한다."
    monkeypatch.setattr(ts, "DECISION", _decision(body))
    st, _ = _status(monkeypatch)
    base = st(case_number="92다17754")
    monkeypatch.setenv(og.ENV_VAR, str(tog.write(tmp_path / "g.jsonl", tog.v02("single_source", overruled="92다17754"))))
    og._GRAPH.__init__()
    get_cache().invalidate()
    out = st(case_number="92다17754")
    assert out["dataset_check"]["status"] == "dataset_needs_check"
    dq = out["next_step"][0]["declaration_quote"]
    assert dq == {"text": "이와 다른 종전 대법원 판결들은 모두 변경한다.", "truncated": False, "source_id": "187486",
                  "field": "판례내용", "case_number_in_sentence": False, "target_confirmed": False}
    # the number is not in the quoted sentence: the statement says so, after the dataset's 확인 필요 sentence
    where = "next_step[].declaration_quote"
    assert out["statement"].startswith(base["statement"]) and NOT_IN("2013므2250 판결", where) in out["statement"]
    assert "대상으로 적은" not in out["statement"] and "확인하지 않았습니다" not in out["statement"]


def test_dataset_edge_quote_names_the_case_by_its_joined_number(monkeypatch, tmp_path):
    # the live scan reads the first number only (94므1713); the decision names the joined 94므1720: live finds nothing,
    # the dataset edge says 2013므2250 changed it. case_number_in_sentence and target_confirmed count any key of the joined target.
    body = "이와 달리 대법원 1995. 5. 23. 선고 94므1720 판결은 이 판결의 견해에 배치되는 범위에서 변경하기로 한다."
    monkeypatch.setattr(ts, "DECISION", _decision(body))
    st, _ = _status(monkeypatch)
    base = st(case_number="94므1713, 1720")
    assert base["overruling_status"] == ps.NONE_FOUND and "next_step" not in base
    monkeypatch.setenv(og.ENV_VAR, str(tog.write(tmp_path / "g.jsonl", tog.v02("single_source"))))
    og._GRAPH.__init__()
    get_cache().invalidate()
    out = st(case_number="94므1713, 1720")
    assert out["overruling_status"] == ps.NONE_FOUND and out["dataset_check"]["status"] == "dataset_needs_check"
    assert out["next_step"][0]["declaration_quote"] == {"text": body, "truncated": False, "source_id": "187486",
                                                        "field": "판례내용", "case_number_in_sentence": True, "target_confirmed": True}
    note = (" 로컬 데이터셋(dataset_check, 초안)에는 이 판례의 확인 전 변경 기록(등급 needs_check)이 있습니다"
            "(status dataset_needs_check) — 원문을 확인하세요(확인 필요)."
            + CONFIRMED("2013므2250 판결", "next_step[].declaration_quote")
            + ' 확정하려면 prec_service(id="187486", sections="full", max_chars=20000)로 2013므2250 판결을 열어 ')
    assert out["statement"].startswith(base["statement"] + note)
    assert out["overruling_status"] == base["overruling_status"] and out["upstream_calls"] == base["upstream_calls"]


def test_dataset_edge_named_sentence_in_the_statement():
    ds = {"status": "dataset_needs_check", "grade": "needs_check", "edges": []}
    plain = ps.dataset_note(ps.NONE_FOUND, ds)
    where = "next_step[].declaration_quote"
    for fields, sentence in (((True, True), CONFIRMED), ((True, False), IN_SENTENCE), ((False, False), NOT_IN)):
        q_ = {"case_number_in_sentence": fields[0], "target_confirmed": fields[1]}
        assert (ps.dataset_note(ps.NONE_FOUND, ds, quoted=[("2013므2250", q_)])
                == plain + sentence("2013므2250 판결", where))
    assert ps.dataset_note(ps.NONE_FOUND, ds, quoted=[]) == plain


def test_step_quotes_need_the_body_to_carry_the_steps_case_number():
    # review S2b: the body read under the step's id is another case: no quote
    steps = ps.edge_next_steps([{"overruling": {"case_no": "2015다1", "decided_on": None, "prec_seq": "11"},
                                 "paths": ["declaration"], "status": "single_source"}])
    body = {"사건번호": "2016다9", "판례내용": "2010다1 판결은 이를 변경하기로 한다."}
    assert ps.step_quotes(steps, {"11": body}, K1) == [None]
    assert ps.step_quotes(steps, {"11": {k: v for k, v in body.items() if k != "사건번호"}}, K1) == [None]


def test_step_quotes_only_for_a_prec_service_id_that_was_read():
    body = {"사건번호": "2015다1", "판례내용": "2010다1 판결은 이를 변경하기로 한다."}
    steps = ps.edge_next_steps([{"overruling": {"case_no": "2015다1", "decided_on": None, "prec_seq": "11"},
                                 "paths": ["declaration"], "status": "single_source"},
                                {"overruling": {"case_no": "2016다2", "decided_on": None},
                                 "paths": ["declaration"], "status": "single_source"},
                                {"overruling": {"case_no": "2017다3", "decided_on": None, "prec_seq": "33"},
                                 "paths": ["declaration"], "status": "single_source"}])
    got = ps.step_quotes(steps, {"11": body}, K1)
    assert got[0]["target_confirmed"] is True and got[0]["source_id"] == "11"
    assert got[1] is None and got[2] is None   # prec_search (no id) / an id not read in this call


# ---- review of eae36bd: false trues (M1 after the verb, M2 the gap, S1 unheaded minority sections) ----------------

M1 = [   # negation, condition or question after the verb (all 13 of the review)
    ("판시사항", "[2] 대법원 2010다1 판결을 변경하여야 하는지 여부(소극)"),
    ("판례내용", "2010다1 판결을 변경하여야 할 것은 아니다."),
    ("판례내용", "2010다1 판결을 변경하여야 할 것으로 보이지 않는다."),
    ("판례내용", "2010다1 판결을 변경하여야 할 필요성은 인정되지 않는다."),
    ("판례내용", "2010다1 판결을 변경하여야 할 이유를 찾을 수 없다."),
    ("판례내용", "2010다1 판결을 변경함이 상당하다고 보기 어렵다."),
    ("판례내용", "2010다1 판결을 변경함은 부당하다."),
    ("판례내용", "2010다1 판결을 변경하여야 한다면 그 범위가 문제이다."),
    ("판례내용", "2010다1 판결을 변경하여야 할 정도에 이르렀다고 보기 어렵다."),
    ("판례내용", "2010다1 판결은 변경되어야 하나, 그 범위는 제한된다."),
    ("판례내용", "2010다1 판결을 변경하여야만 하는 것은 아니다."),
    ("판례내용", "반대의견과 같이 2010다1 판결을 폐기하여야 할 이유는 없다."),
    ("판례내용", "원심은 2010다1 판결을 변경하여야 함에도 이를 따랐다."),
    # more of the same family
    ("판례내용", "2010다1 판결은 변경함이 상당하다는 주장이 있으나 받아들이지 않는다."),
    ("판례내용", "상고이유는 2010다1 판결이 폐기되어야 한다고 주장한다."),
    ("판례내용", "피고는 2010다1 판결은 변경되어야 한다고 다툰다."),
    ("판례내용", "원심은 2010다1 판결은 폐기되어야 한다고 판단하였다."),
    ("판례내용", "대법원은 2015다3 전원합의체 판결로 2010다1 판결을 변경하였다."),
    ("판례내용", "2010다1 판결을 변경할 것인가가 문제된다."),
]

M2 = [   # the target as a standard, basis or exception, or not the object
    "2010다1 판결과 배치되는 판결들은 모두 폐기한다.",
    "2010다1 판결에 반하는 2011다2 판결은 변경한다.",
    "2010다1 판결에 저촉되는 범위에서 다른 판결을 변경한다.",
    "2010다1 판결의 견해와 다른 판결들은 모두 변경한다.",
    "2010다1 판결과 달리 판단한 2011다2 판결은 변경한다.",
    "2010다1 판결을 제외한 나머지 판결은 모두 변경한다.",
    "2010다1 판결 외에 같은 취지의 판결은 모두 변경한다.",
    "2010다1 판결 이외의 판결들은 변경한다.",
    "2010다1 판결이 아닌 2011다2 판결을 변경한다.",
    "2010다1 판결의 취지를 좇아 2011다2 판결을 변경한다.",
    "2010다1 판결이 밝힌 법리에 의하여 2011다2 판결을 변경한다.",
    "2010다1 판결의 법리에 기초하여 2011다2 판결을 변경한다.",
    "2010다1 판결을 바탕으로 2011다2 판결은 이를 변경하기로 한다.",
    "2010다1 판결에 근거하여 2011다2 판결은 변경한다.",
    "2010다1 판결과 같이 2011다2 판결을 변경한다.",
    "2010다1 판결을 기준으로 2011다2 판결을 변경한다.",
    "2010다1 판결을 들어 2011다2 판결을 변경한다.",
    "2010다1 판결을 따른 판결들은 모두 변경한다.",
    "2010다1 판결은 그대로 두고 2011다2 판결은 변경한다.",
    "2010다1 판결은 존중하고 2011다2 판결은 변경한다.",
    "2010다1 판결은 여전히 타당하므로, 2011다2 판결을 변경한다.",
    "2010다1 전원합의체 판결로 2011다2 판결을 변경한다.",
    "이 사건 2010다1 판결은 2011다2 판결을 변경한다.",
    "2010다1 판결을 인용한 판결들은 변경한다.",
    "2010다1 판결을 원용하여 2011다2 판결을 변경한다.",
]

S1 = [   # minority sections without the headings opinion_role reads
    "상고를 기각한다. 대법관 갑을병은 다음과 같은 반대의견을 밝힌다. 2010다1 판결은 이를 폐기하기로 한다.",
    "대법관 갑을병은 다음과 같이 별개의견을 밝힌다. 2010다1 판결은 이를 변경한다.",
    "반대의견은 다음과 같다. 2010다1 판결은 변경한다.",
    "소수의견: 2010다1 판결은 폐기되어야 한다.",
    "【대법관 갑을의 의견】 2010다1 판결은 이를 변경하기로 한다.",
    "대법관 갑을병 의견: 2010다1 판결은 변경한다.",
    "[대법관 갑의 반대의견] 다수의견에 찬성할 수 없다. [다수의견에 대한 대법관 을의 보충의견] 2010다1 판결은 폐기하기로 한다.",
]


@pytest.mark.parametrize("field,body", M1)
def test_m1_negation_or_condition_after_the_verb_is_false(field, body):
    got = ps.declaration_quote({field: body}, K1, "7")
    assert got is None or got["target_confirmed"] is False


@pytest.mark.parametrize("body", M2)
def test_m2_the_gap_whitelist_rejects_standard_basis_and_exception(body):
    assert names(body) in (False, None)


@pytest.mark.parametrize("body", S1)
def test_s1_unheaded_minority_sections_are_not_quoted_as_naming(body):
    got = q(body)
    assert got is None or got["target_confirmed"] is False


def test_s1_a_majority_heading_ends_the_minority_section():
    body = "대법관 갑을병은 다음과 같은 반대의견을 밝힌다. 다수의견에 찬성할 수 없다. [다수의견] 2010다1 판결은 이를 변경한다."
    assert names(body) is True


@pytest.mark.parametrize("body", [
    "대법원 2010. 1. 1. 선고 2010다1 판결은 이 판결의 견해에 배치되는 범위 내에서 이를 변경하기로 한다.",
    "대법원 2010. 1. 1. 선고 2010다1 판결 등과 같은 취지의 판결들은 이 판결의 견해에 배치되는 범위에서 변경하기로 한다.",
    "2010다7, 1 판결은 이를 변경한다.",
    "10다1 판결은 이를 변경한다.",
    "대판 2010. 1. 1. 2010다1 은 이를 변경한다.",
    "2009다5 판결 및 2010다1 판결은 모두 폐기하는 바이다.",
    "2010다1 판결과 그 밖에 이 판결의 견해와 다른 대법원 판결들은 모두 이 판결의 견해에 배치되는 범위 안에서 이를 변경하기로 한다.",
])
def test_the_whitelisted_true_forms_stay_true(body):
    assert names(body) is True


# ---- DESIGN (87): a supporting citation in the sentence before the declaration ---------------------------------

@pytest.mark.parametrize("cite", [
    "(대법원 2010. 1. 1. 선고 2010다1 판결 참조). ",
    "(대법원 2010. 1. 1. 선고 2010다1 판결 참조.). ",     # a period inside the parenthesis
    "(대법원 2010. 1. 1. 선고 2010다1 판결 참조).",        # no space after it
    "(대법원 2010. 1. 1. 선고 2010다1 판결 참조).<br/>",   # a line break after it
    "(대법원 2010. 1. 1. 선고 2010다1 판결 등 참조). ",
    "「종전 판례의 법리이다(대법원 2010. 1. 1. 선고 2010다1 판결 참조)」 ",
])
def test_a_supporting_citation_before_the_declaration_is_not_named(cite):
    decl = "이에 저촉되는 대법원 2011. 2. 2. 선고 2011다2 판결은 폐기하기로 한다."
    body = "종전 대법원은 이렇게 보아 왔다" + cite + decl
    got = ps.declaration_quote({"판례내용": body}, K1, "7")
    assert got["target_confirmed"] is False and got["text"] == decl
    # Y ("이에 저촉되는 … Y 판결은 폐기하기로 한다") is false as well: "이에 저촉되는" is not a whitelisted prefix (M3)
    assert ps.declaration_quote({"판례내용": body}, {(2011, "다", 2)}, "7")["target_confirmed"] is False
    # without the describing prefix the same declaration names Y; a sentence cut at a citation's ")." never names
    plain = "이에 대법원 2011. 2. 2. 선고 2011다2 판결은 폐기하기로 한다."
    assert ps.declaration_quote({"판례내용": "종전 판례는 그러하였다. " + plain}, {(2011, "다", 2)}, "7")[
        "target_confirmed"] is True
    assert ps.declaration_quote({"판례내용": "종전 대법원은 이렇게 보아 왔다" + cite + plain}, {(2011, "다", 2)}, "7")[
        "target_confirmed"] is False
    # the live evidence rules (graph off) do not read X as changed either
    assert ps.find_evidence({"판례내용": body}, (2010, "다", 1))["explicit"] == []


ADV_E2E = {   # the review's end-to-end bodies (a dataset edge on top): no quote may name the case
    "soguk": ("판시사항", "[2] 대법원 1992. 9. 14. 선고 92다17754 판결을 변경하여야 하는지 여부(소극)"),
    "not_needed": ("판례내용", "따라서 1992. 9. 14. 선고 92다17754 판결을 변경하여야 할 것은 아니다. "
                              "이와 다른 종전 대법원 판결들은 모두 변경한다."),
    "standard": ("판례내용", "1992. 9. 14. 선고 92다17754 판결과 배치되는 종전 대법원 판결들은 모두 변경한다."),
    "dissent": ("판례내용", "상고를 기각한다. 대법관 갑을병은 다음과 같은 반대의견을 밝힌다. "
                           "1992. 9. 14. 선고 92다17754 판결은 이를 폐기하기로 한다."),
}


@pytest.mark.parametrize("name", list(ADV_E2E))
def test_review_end_to_end_bodies_never_name_the_case(monkeypatch, tmp_path, name):
    field, body = ADV_E2E[name]
    d = {**ts.DECISION, "참조판례": "", "판시사항": "", "판결요지": "", "판례내용": ""}
    d[field] = body
    monkeypatch.setattr(ts, "DECISION", d)
    st, _ = _status(monkeypatch)
    monkeypatch.setenv(og.ENV_VAR, str(tog.write(tmp_path / "g.jsonl", tog.v02("single_source", overruled="92다17754"))))
    og._GRAPH.__init__()
    get_cache().invalidate()
    out = st(case_number="92다17754")
    quotes = [x["declaration_quote"] for x in out.get("leads", []) + out.get("next_step", []) if "declaration_quote" in x]
    assert all(q_["target_confirmed"] is False for q_ in quotes)
    assert "대상으로 적은" not in out["statement"]   # never the confirmed wording (rule revision 4)


# ---- round-2 review (M3 prefix, S5-S7, list grammar): the reviewer's adv3 probes ----------------------------------

ADV3_TRUE = {   # canonical declarations, and a sentence after a real "다." end
    "대법원 2010다1 판결 등과 같은 취지의 판결들은 모두 변경한다.",
    "2010다1 판결 등의 판례는 이를 변경한다.",
    "2010다1 판결과 그 밖에 이 판결의 견해와 다른 판결들은 모두 변경한다.",
    "2010다1 판결은 이 판결의 견해에 배치되는 범위 내에서 이를 변경한다.",
    "이 사건의 쟁점은 2010다1 판결을 변경할 것인지이다. 2010다1 판결은 변경한다.",
}
ADV3 = [
 "2010다1 판결과 같은 취지의 판결들은 모두 변경한다.",
 "2010다1 판결과 같은 취지의 판결들은 이를 모두 변경하기로 한다.",
 "대법원 2010다1 판결 등과 같은 취지의 판결들은 모두 변경한다.",
 "2010다1 판결을 비롯한 판결들은 모두 변경한다.",
 "2010다1 판결 등의 판례는 이를 변경한다.",
 "2010다1 판결과 그 밖에 이 판결의 견해와 다른 판결들은 모두 변경한다.",
 "2010다1 판결은 이 판결의 견해에 배치되는 범위 내에서 이를 변경한다.",
 "2010다1 판결과 판결들은 모두 변경한다.",
 "2010다1 판결 및 판례는 변경한다.",
 "2010다1 판결 또는 판결들은 변경한다.",
 "2010다1 판결자 판결은 변경한다.",
 "2010다1 판결과 대법원 판결들은 모두 변경한다.",
 "2010다1 판결(공2010상, 123)과 같은 취지의 판결들은 변경한다.",
 "2010다1 판결과 (같은 취지의) 판결들은 변경한다.",
 "2010다1 전원합의체 판결로서 판결들은 모두 폐기한다.",
 "2010다1 판결로써 모두 폐기한다.",
 "2010다1 판결로서 이를 모두 폐기하는 바이다.",
 "2010다1 판결 본 판결로서 모두 폐기하는 바이다.",
 "2010다1 결정과 결정들은 모두 변경한다.",
 "2010다1 판결 각 판결은 변경한다.",
 "2010다1 판결 선고 판결들은 변경한다.",
 "2010다1 판결 2020. 1. 1. 선고 판결들은 모두 변경한다.",
 "2010다1 판결은 판례이를 변경한다.",
 "학설에 따르면 2010다1 판결은 폐기되어야 한다.",
 "위 견해에 의하면 2010다1 판결은 변경되어야 한다.",
 "만일 그렇게 본다면 2010다1 판결은 변경되어야 한다.",
 "그렇게 보는 견해에서는 2010다1 판결을 변경한다.",
 "다수의견대로라면 2010다1 판결은 변경되어야 한다.",
 "다수의견의 논리에 의하면 2010다1 판결을 폐기하는 바이다.",
 "외국의 판례는 2010다1 판결과 같은 사안에서 이를 변경한다.",
 "참가인은 2010다1 판결은 변경함이 상당하다.",
 "재항고인은 2010다1 판결을 폐기하여야 한다.",
 "상고 이유의 주장처럼 2010다1 판결은 변경되어야 한다.",
 "이 사건의 쟁점은 2010다1 판결을 변경할 것인지이다. 2010다1 판결은 변경한다.",
 "일부 학자는 2010다1 판결을 변경하여야 한다고 하고, 2010다1 판결은 변경되어야 한다.",
 "헌법재판소는 2010다1 판결은 변경되어야 한다.",
 "2015다3 전원합의체 판결은 2010다1 판결은 변경한다.",
 "2015다3 판결이 2010다1 판결을 변경한다.",
 "2015다3 판결에서 대법원은 2010다1 판결을 폐기하기로 한다.",
 "앞서 본 2015다3 판결은 2010다1 판결을 변경하였고, 이 판결 역시 2010다1 판결을 변경한다.",
 "[대법관 갑의 반대의견] 다수의견은 옳지 않다. [다수의견의 문제점] 2010다1 판결은 변경한다.",
 "[대법관 갑의 반대의견] 다수의견은 옳지 않다. 【다수의견에 대하여】 2010다1 판결은 변경한다.",
 "대법관 갑의 반대의견은 다음과 같다. 가. 다수의견 요지 2010다1 판결은 변경한다.",
 "6. 대법관 갑, 을의 반대의견 가. [다수의견] 의 요약 2010다1 판결은 폐기한다.",
 "대법관 갑은 다음과 같이 반대의견을 개진한다. 2010다1 판결은 변경한다.",
 "대법관 갑은 반대의견을 밝힌다. 2010다1 판결은 변경한다.",
 "아래와 같은 반대의견이 있다. 2010다1 판결은 변경한다.",
 "대법관 갑의 의견 2010다1 판결은 변경한다.",
 "대법관 갑, 을, 병의 반대의견 2010다1 판결은 변경한다.",
 "대법관 갑ㆍ을의 반대의견 2010다1 판결은 변경한다.",
 "대법관 갑과 대법관 을의 반대의견 2010다1 판결은 변경한다.",
 "대법관 남궁갑을의 반대의견 2010다1 판결은 변경한다.",
 "대법관 갑을병정무의 반대의견 2010다1 판결은 변경한다.",
 "대법원판사 갑의 소수의견 2010다1 판결은 변경한다.",
 "별개의견 2010다1 판결은 변경한다.",
 "반대 의견: 2010다1 판결은 변경한다.",
 "<반대의견> 2010다1 판결은 변경한다.",
 "(반대의견) 2010다1 판결은 변경한다.",
 "≪대법관 갑의 반대의견≫ 2010다1 판결은 변경한다.",
 "2010다1 판결(공2010상, 1).은 이를 변경한다.",
 "종래 판례(2009다5 판결 참조)」 2010다1 판결은 변경한다.",
 "원심은 그렇게 보았다(2009다5 판결 참조).2010다1 판결은 변경한다.",
 "원심은 그렇게 보았다(2009다5 판결 참조)」. 2010다1 판결은 변경한다.",
 "상고이유는 (2009다5 참조). 2010다1 판결은 폐기되어야 한다.",
 "[1] 원심의 판단 [2] 2010다1 판결은 변경되어야 한다.",
 "원심은 「2010다1 판결은 변경되어야 한다」라고 하였다.",
 "원심은 2010다1 판결은 변경되어야 한다.」라고 하였다.",
]


@pytest.mark.parametrize("body", ADV3)
def test_adv3_only_the_canonical_forms_name_the_case(body):
    got = q(body)
    assert bool(got and got["target_confirmed"]) is (body in ADV3_TRUE)


def test_s5_only_an_exact_majority_bracket_ends_a_minority_section():
    assert names("[대법관 갑의 반대의견] 옳지 않다. [다수의견의 문제점] 2010다1 판결은 변경한다.") in (False, None)
    assert names("[대법관 갑의 반대의견] 옳지 않다. [ 다수 의견 ] 2010다1 판결은 변경한다.") is True
    assert names("대법관 갑은 반대의견을 개진한다. 2010다1 판결은 변경한다.") is False
    assert names("아래와 같은 별개의견이 있다. 2010다1 판결은 변경한다.") is False


def test_s6_a_bare_heading_after_a_sentence_is_a_rebuttal_not_a_section():
    body = "상고를 기각한다. 반대의견은 2009다5 판결을 들어 다투나 받아들일 수 없다. 2010다1 판결은 이를 변경한다."
    assert names(body) is True
    assert names("반대의견은 다음과 같다. 2010다1 판결은 변경한다.") is False      # at the field start
    assert names("[1] 반대의견: 2010다1 판결은 변경한다.") is False                # right after a heading


@pytest.mark.parametrize("body,want", [
    ("2010다1 판결 등 같은 취지의 판결들은 모두 변경한다.", True),
    ("2010다1 판결 및 이와 같은 취지의 판결들은 모두 변경한다.", True),
    ("2010다1 판결과 같은 취지의 판결들은 모두 변경한다.", False),     # S7: not right after 과/와
    ("2010다1 판결(공2010상, 123)과 같은 취지의 판결들은 변경한다.", False),
])
def test_s7_same_view_closer_only_after_deung_or_iwa(body, want):
    assert names(body) is want


@pytest.mark.parametrize("body", [
    "학설에 따르면 2010다1 판결은 폐기되어야 한다.",
    "2015다3 판결이 2010다1 판결을 변경한다.",
    "2015다3 판결에서 대법원은 2010다1 판결을 폐기하기로 한다.",
    "헌법재판소는 2010다1 판결은 변경되어야 한다.",
])
def test_m3_other_speaker_or_decision_before_the_number_is_false(body):
    assert names(body) is False
    assert names("2015다3, 2010다1 판결은 변경한다.") is True   # a list joined by filler only stays true
