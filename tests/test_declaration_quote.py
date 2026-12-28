"""prec_status: ``declaration_quote`` on 확인 필요 answers (issue #160, offline).

All decision bodies are SYNTHETIC: they copy only sentence shapes of 전원합의체 declarations; case numbers are plain
tokens. ``names_this_case`` follows the rule fixed before implementation (issue #160 comment, DESIGN (78)).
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
    return None if got is None else got["names_this_case"]


# ---- names_this_case: true forms -------------------------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "대법원 2010. 1. 1. 선고 2010다1 판결은 이 판결의 견해에 배치되는 범위 내에서 이를 변경하기로 한다.",
    "이와 달리 판단한 대법원 2010다1 판결을 비롯한 같은 취지의 판결들은 모두 변경한다.",
    "위 견해와 저촉되는 2009다5, 2010다1 판결 등은 본 판결로서 모두 폐기하는 바이다.",   # named in the list
    "2010다1 판결은 변경함이 상당하다.",                                                # a soft lead's sentence
])
def test_the_sentence_names_this_case(body):
    got = q(body)
    assert got == {"text": body, "truncated": False, "source_id": "7", "field": "판례내용", "names_this_case": True}


def test_the_62다836_shape_names_the_case_although_the_status_rules_only_lead():
    # #151 form: the verb and the number are in one sentence, the explicit rules could not tie them (a lead)
    got = ps.declaration_quote({"판례내용": tdf.SHAPE_62}, {tdf.key_62()}, "2")
    assert got["names_this_case"] is True and got["text"] == tdf.SHAPE_62
    # the other numbers of that sentence name themselves, a number absent from it does not
    assert ps.declaration_quote({"판례내용": tdf.SHAPE_62}, {(1967, "다", 874)}, "2")["names_this_case"] is True
    assert ps.declaration_quote({"판례내용": tdf.SHAPE_62}, {(1967, "다", 87)}, "2")["names_this_case"] is False


# ---- names_this_case: the three false forms (rule 3) -------------------------------------------------------------

@pytest.mark.parametrize("body", [
    "2010다1 판결은 변경할 필요가 없고, 2011다2 판결은 변경한다.",
    "2010다1 판결의 견해는 변경할 것은 아니나 2011다2 판결은 폐기하기로 한다.",
    "2010다1 판결을 변경하지 아니하고 2011다2 판결은 변경한다.",
    "2010다1 판결은 폐기할 것은 아니며 2011다2 판결의 견해를 폐기한다.",
])
def test_a_negation_between_number_and_verb_is_false(body):
    assert names(body) is False
    assert names(body, {(2011, "다", 2)}) is True   # the case the verb does change


@pytest.mark.parametrize("body", ["2010다1 판결은 변경하지 아니한다.", "2010다1 판결을 변경할 것은 아니다.",
                                  "2010다1 판결은 폐기할 필요가 없다."])
def test_a_negated_declaration_alone_is_no_declaration(body):
    assert q(body) is None


@pytest.mark.parametrize("body", ["2010다1 판결은 유지하고 2011다2 판결은 변경한다.",
                                  "2010다1 판결은 그대로 유지하되, 2011다2 판결은 폐기하는 바이다.",
                                  "2010다1 판결은 유지하기로 하고 2011다2 판결은 변경하기로 한다."])
def test_a_keep_marker_is_false(body):
    assert names(body) is False and names(body, {(2011, "다", 2)}) is True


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
    assert got["names_this_case"] is False and got["text"] == "이와 견해를 달리하는 판결들은 모두 변경하기로 한다."
    # the status rules' splitter runs "…(… 참조). 다음 문장" together; this field ends a sentence at ")."
    body = "종래 대법원은 그렇게 보아 왔다(2010다1 판결 등 참조). 그러나 이러한 견해는 폐기하기로 한다."
    got = q(body)
    assert got["names_this_case"] is False and got["text"] == "그러나 이러한 견해는 폐기하기로 한다."


def test_a_number_only_in_참조판례_does_not_count():
    fields = {"참조판례": "대법원 2010. 1. 1. 선고 2010다1 판결(변경)",
              "판례내용": "이와 달리 본 대법원 판결들은 이 판결의 견해에 배치되는 범위에서 모두 변경한다."}
    got = ps.declaration_quote(fields, K1, "7")
    assert got["field"] == "판례내용" and got["names_this_case"] is False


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
    assert got["text"] == "이와 다른 종전 판결들은 모두 변경하기로 한다." and got["names_this_case"] is False


# ---- rule 5: truncation ------------------------------------------------------------------------------------------

def test_a_truncated_sentence_is_false_and_says_so():
    body = "2010다1 판결 및 " + "그 밖의 여러 사정을 함께 고려한 " * 40 + "종전 판결들은 모두 이를 변경하기로 한다."
    got = q(body)
    assert got["truncated"] is True and got["names_this_case"] is False
    assert len(got["text"]) <= ps.DECLARATION_QUOTE_MAX and "변경하기로 한다" in got["text"]
    assert got["text"].startswith("…") and got["text"][1:].strip() in body
    short = "2010다1 판결은 이를 변경하기로 한다."
    assert q(short)["truncated"] is False


def test_generic_declarations_name_no_case_and_the_anchor_picks_the_leads_sentence():
    body = ("종래 2010다1 판결은 다르게 보았다. 첫째 문장의 판결들은 모두 변경하기로 한다. "
            "또 이와 다른 대법원 판결들은 이 판결의 견해에 배치되는 범위에서 변경한다.")
    got = q(body, anchor=("판례내용", "…또 이와 다른 대법원 판결들은 이 판결의 견해에"))
    assert got["text"].startswith("또 이와 다른") and got["names_this_case"] is False
    assert q(body)["text"] == "첫째 문장의 판결들은 모두 변경하기로 한다."   # no anchor: the first


def test_no_declaration_sentence_gives_no_quote():
    assert q("2010다1 판결을 참조하였다.") is None
    assert q("사용자가 취업규칙을 변경하고자 하는 경우 2010다1 판결에 따른다.") is None


# ---- the statement ---------------------------------------------------------------------------------------------

def _scan(body):
    bodies = {}
    out = ps.check_status(key=tdf.key_62(), co_keys=[], case_text="62다836", target_row=tdf._TGT,
                          search=lambda p: {"rows": [tdf._TGT] if "nb" in p else [tdf._EB], "total": 1},
                          service=lambda pid: {"판례내용": body}, bodies=bodies)
    return out, bodies


def _statement(out):
    return ps.statement(out["overruling_status"], "62다836", out["searched_scope"], 0,
                        out["cited_without_change_marker"], out["leads"])


NAMED = (" 이번 조회에서 읽은 75다634 판결의 변경 선언 문장(leads[].declaration_quote)에는 이 사건번호가 적혀 있지만, "
         "이 문장만으로 변경을 확정하지 않습니다(확인 필요).")


def test_names_true_adds_one_sentence_and_keeps_check_needed():
    out, bodies = _scan(tdf.SHAPE_62)
    before = _statement(out)
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    dq = out["leads"][0]["declaration_quote"]
    assert dq == {"text": tdf.SHAPE_62, "truncated": False, "source_id": "2", "field": "판례내용", "names_this_case": True}
    after = _statement(out)
    head, rest = before.split(" 변경 여부는 확인 필요입니다.")
    assert after == head + NAMED + " 변경 여부는 확인 필요입니다." + rest
    assert out["overruling_status"] == ps.POSSIBLE and "확정하지 않습니다" in after and "변경되었습니다" not in after


@pytest.mark.parametrize("body", [
    # generic lead: the departed citation plus an undirected declaration
    "종래 대법원은 1963.4.25. 선고 62다836 판결과 같이 판시하여 왔다. 이와 견해를 달리하는 판결들은 모두 변경하기로 한다.",
    # unparsed lead kept by the #151 review rule (main read it as evidence) though the case is kept before the verb
    "그 밖에 1963.4.25. 선고 62다836 판결은 그대로 유지하고 이와 견해를 달리한 판결들은 변경한다.",
])
def test_names_false_keeps_todays_wording(body):
    out, bodies = _scan(body)
    assert out["overruling_status"] == ps.POSSIBLE, out
    before = _statement(out)
    ps.attach_lead_quotes(out["leads"], bodies, {tdf.key_62()})
    assert out["leads"][0]["declaration_quote"]["names_this_case"] is False
    assert _statement(out) == before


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
    body = ("그러므로 위 이론과 상치되는 판단을 한 1992. 9. 14. 선고 92다17754 판결 및 2000. 1. 1. 선고 99다874 판결 등과 "
            "그 송달은 재심사유가 된다는 취지의 2001. 1. 1. 선고 2000다2326 판결 등은 본 판결로서 모두 폐기하는 바이다.")
    monkeypatch.setattr(ts, "DECISION", _decision(body))
    st, svc = _status(monkeypatch)
    out = st(case_number="92다17754")
    assert out["overruling_status"] == ps.POSSIBLE
    lead = out["leads"][0]
    assert lead["wording"] == "unparsed_change_declaration"
    assert lead["declaration_quote"] == {"text": body, "truncated": False, "source_id": "187486", "field": "판례내용",
                                         "names_this_case": True}
    assert (" 이번 조회에서 읽은 2013므2250 판결의 변경 선언 문장(leads[].declaration_quote)에는 이 사건번호가 적혀 있지만, "
            "이 문장만으로 변경을 확정하지 않습니다(확인 필요). 변경 여부는 확인 필요입니다.") in out["statement"]
    assert "declaration_quote" not in out["next_step"][0]   # a lead's quote sits on the lead only
    get_cache().invalidate()
    chk = svc(id="1", check_overruled=True)["overruled_check"]   # prec_service(check_overruled) copies the leads
    assert chk["leads"][0]["declaration_quote"]["names_this_case"] is True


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
                  "field": "판례내용", "names_this_case": False}
    # false: the statement is the #157 one, unchanged
    assert "declaration_quote" not in out["statement"] and out["statement"].startswith(base["statement"])



def test_dataset_edge_quote_names_the_case_by_its_joined_number(monkeypatch, tmp_path):
    # the live scan reads the first number only (94므1713); the decision names the joined 94므1720: live finds nothing,
    # the dataset edge says 2013므2250 changed it. names_this_case counts any key of the joined target.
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
                                                        "field": "판례내용", "names_this_case": True}
    note = (" 로컬 데이터셋(dataset_check, 초안)에는 이 판례의 확인 전 변경 기록(등급 needs_check)이 있습니다"
            "(status dataset_needs_check) — 원문을 확인하세요(확인 필요). 이번 조회에서 읽은 2013므2250 판결의 변경 선언 "
            "문장(next_step[].declaration_quote)에는 이 사건번호가 적혀 있지만, 이 문장만으로 변경을 확정하지 않습니다(확인 필요). "
            '확정하려면 prec_service(id="187486", sections="full", max_chars=20000)로 2013므2250 판결을 열어 ')
    assert out["statement"].startswith(base["statement"] + note)
    assert out["overruling_status"] == base["overruling_status"] and out["upstream_calls"] == base["upstream_calls"]


def test_dataset_edge_named_sentence_in_the_statement():
    ds = {"status": "dataset_needs_check", "grade": "needs_check", "edges": []}
    plain = ps.dataset_note(ps.NONE_FOUND, ds)
    named = ps.dataset_note(ps.NONE_FOUND, ds, named=["2013므2250"])
    assert named == plain + (" 이번 조회에서 읽은 2013므2250 판결의 변경 선언 문장(next_step[].declaration_quote)에는 "
                             "이 사건번호가 적혀 있지만, 이 문장만으로 변경을 확정하지 않습니다(확인 필요).")
    assert ps.dataset_note(ps.NONE_FOUND, ds, named=[]) == plain


def test_step_quotes_only_for_a_prec_service_id_that_was_read():
    body = {"판례내용": "2010다1 판결은 이를 변경하기로 한다."}
    steps = ps.edge_next_steps([{"overruling": {"case_no": "2015다1", "decided_on": None, "prec_seq": "11"},
                                 "paths": ["declaration"], "status": "single_source"},
                                {"overruling": {"case_no": "2016다2", "decided_on": None},
                                 "paths": ["declaration"], "status": "single_source"},
                                {"overruling": {"case_no": "2017다3", "decided_on": None, "prec_seq": "33"},
                                 "paths": ["declaration"], "status": "single_source"}])
    got = ps.step_quotes(steps, {"11": body}, K1)
    assert got[0]["names_this_case"] is True and got[0]["source_id"] == "11"
    assert got[1] is None and got[2] is None   # prec_search (no id) / an id not read in this call
