"""prec_status: "…하는 바이다" declaration forms and the unparsed-declaration fail-safe (issue #151, offline).

All bodies are SYNTHETIC; they copy only the sentence shapes of older 전원합의체 declarations (e.g. "…판결 및 …
판결 등과 … 취지의 … 판결 등은 본 판결로서 모두 폐기하는 바이다"). Case numbers are reused as plain tokens.
"""

import pytest

from lexlink import precedent_status as ps

pytestmark = pytest.mark.unit

KEY = (1963, "다", 836)
CITE = "1963.4.25. 선고 62다836 판결"
_TGT = {"사건번호": "62다836", "선고일자": "1963.04.25", "판례일련번호": "1", "판결유형": "판결", "법원명": "대법원"}
_EB = {"사건번호": "75다634", "선고일자": "1978.05.09", "판례일련번호": "2", "판결유형": "전원합의체 판결", "법원명": "대법원"}
_EB2 = {"사건번호": "80다1", "선고일자": "1980.01.01", "판례일련번호": "3", "판결유형": "전원합의체 판결", "법원명": "대법원"}


def key_62():
    return ps.parse_target("62다836")[0]


def scan(body, rows=(_EB,), bodies=None):
    bodies = bodies or {r["판례일련번호"]: body for r in rows}
    out = ps.check_status(key=key_62(), co_keys=[], case_text="62다836", target_row=_TGT,
                          search=lambda p: {"rows": [_TGT] if "nb" in p else list(rows), "total": len(rows)},
                          service=lambda pid: bodies[pid])
    text = ps.statement(out["overruling_status"], "62다836", out["searched_scope"],
                        len({e["source"]["id"] for e in out["evidence"]}), out["cited_without_change_marker"], out["leads"])
    return out, text


@pytest.mark.parametrize("verb", [
    "폐기하는 바이다", "변경하는 바이다", "변경 하는 바이다", "폐기하는바이다", "폐기하는 바입니다",
    "변경하기로 하는 바이다", "폐기하기로 하는바이다", "폐기키로 한다",
])
def test_baida_family_is_an_explicit_sentence(verb):
    body = f"이와 저촉되는 대법원 {CITE} 등은 본 판결로서 이를 {verb}."
    f = ps.find_evidence({"판례내용": body}, key_62())
    assert [e["evidence"] for e in f["explicit"]] == ["explicit_sentence"], verb
    out, text = scan({"판례내용": body})
    assert out["overruling_status"] == ps.OVERRULED_FOUND and out["leads"] == []


def test_haneunba_followed_by_a_comma_is_a_declaration():
    body = f"종전의 당원의 판례({CITE})는 본 판결로써 변경하기로 하는바, 원심판결은 유지될 수 없다."
    assert ps.find_evidence({"판례내용": body}, key_62())["explicit"]


@pytest.mark.parametrize("sent", [
    f"대법원 {CITE}은 이 사건에 그대로 적용되므로 이를 변경할 필요가 없는 바이다.",
    f"대법원 {CITE}을 폐기하지 아니하는 바이다.",
    f"대법원 {CITE}을 변경할 수 없는 바이다.",
    f"대법원 {CITE}을 폐기하는 것은 아니다.",
    f"대법원 {CITE}에서 판시한 법리를 변경하는 바와 같이 볼 수는 없다.",
    f"대법원 {CITE}이 변경하는 바 있었던 것은 아니다.",
])
def test_negated_or_narrative_baida_is_neither_evidence_nor_lead(sent):
    f = ps.find_evidence({"판례내용": sent}, key_62())
    assert f["explicit"] == [] and f["unparsed_change"] == [], sent
    out, _ = scan({"판례내용": sent})
    assert out["overruling_status"] == ps.NONE_FOUND and out["leads"] == []


def test_semicolon_list_and_list_of_precedents_tie_to_every_case():
    body = ("위 견해와 저촉되는 당원 1968.11.26 선고 68후16; 1969.3.4 선고 68후56, ; 1970.5.26 선고 69후5 , ; "
            "1974.7.23 선고 73후66 판결 등은 폐기하는 바이다.")
    for no in ("68후16", "68후56", "69후5", "73후66"):
        assert ps.find_evidence({"판례내용": body}, ps.parse_target(no)[0])["explicit"], no
    body = "이와 견해를 달리하는 당원의 1974.4.23. 선고 73도2611 판결 ; 1976.5.11. 선고 75도823 판결 등의 판례는 이를 폐기하는 바이다."
    for no in ("73도2611", "75도823"):
        assert ps.find_evidence({"판례내용": body}, ps.parse_target(no)[0])["explicit"], no


def test_keep_one_change_the_other_still_holds_with_the_new_forms():
    s = f"대법원 {CITE}은 그대로 유지하되, 1976.5.11. 선고 75도823 판결은 폐기하는 바이다."
    assert ps.find_evidence({"판례내용": s}, key_62())["explicit"] == []
    assert ps.find_evidence({"판례내용": s}, ps.parse_target("75도823")[0])["explicit"]


# the 62다836 shape: the list runs through a description of the other decisions' holding, so the declaration is
# not tied to 62다836 by the list rule; the fail-safe keeps it as a lead
SHAPE_62 = ("그러므로 재심설에 따라서 위 이론과 상치되는 판단을 한 본원판결 즉 판결정본의 상대방에의 송달이 유효함을 전제로 하는 "
            f"{CITE} 및 1967.6.20. 선고 67다874 판결 등과 사위 판결정본의 송달은 소정의 재심사유가 된다는 취지의 "
            "1970.12.22. 선고 70다2326 판결 등은 본 판결로서 모두 폐기하는 바이다.")


def test_62다836_shape_is_a_lead_not_a_clean_result():
    f = ps.find_evidence({"판례내용": SHAPE_62}, key_62())
    assert f["explicit"] == []
    assert f["unparsed_change"] and f["unparsed_change"][0]["verb_text"].startswith("폐기하는 바")
    assert "62다836" in f["unparsed_change"][0]["quote"]
    out, text = scan({"판례내용": SHAPE_62})
    assert out["overruling_status"] == ps.POSSIBLE
    lead = out["leads"][0]
    assert lead["wording"] == "unparsed_change_declaration" and lead["source"]["case_number"] == "75다634"
    assert "75다634" in text and "확인 필요" in text and "폐기하는 바이다" in text
    # the last case of the same list is tied by the list rule: evidence
    assert ps.find_evidence({"판례내용": SHAPE_62}, ps.parse_target("70다2326")[0])["explicit"]


@pytest.mark.parametrize("tail", [
    "이러한 견해는 폐기하기로 한다.",                       # "(… 판결 등) 이러한 견해는": no 참조, not the paren rule
    "에서 표시된 의견은 관여 법관의 일치된 의견으로 변경하기로 한다.",
])
def test_other_unread_declaration_shapes_are_leads(tail):
    body = f"종래 당원은 그와 다른 견해를 표명한 바 있으나({CITE} ; 1980.3.11. 선고 79다293 판결 등) {tail}"
    out, _ = scan({"판례내용": body})
    assert out["overruling_status"] == ps.POSSIBLE
    assert out["leads"][0]["wording"] == "unparsed_change_declaration"


@pytest.mark.parametrize("body", [
    f"사용자가 취업규칙을 근로자에게 불리하게 변경하고자 하는 경우에는 동의를 얻어야 한다({CITE} 등 참조).",
    f"대법원 {CITE}은 폐기물 처리업 허가에 관한 것이다.",

    f"대법원 {CITE}은 종전 판례를 변경하였다.",
])
def test_unrelated_change_words_are_not_leads(body):
    f = ps.find_evidence({"판례내용": body}, key_62())
    assert f["explicit"] == [] and f["unparsed_change"] == [], body
    assert scan({"판례내용": body})[0]["overruling_status"] == ps.NONE_FOUND


def test_minority_opinion_declaration_is_not_a_lead():
    body = "[다수의견] 종전 입장을 유지한다. [대법관 홍길동의 반대의견] " + SHAPE_62
    f = ps.find_evidence({"판례내용": body}, key_62())
    assert f["unparsed_change"] == []
    assert scan({"판례내용": body})[0]["overruling_status"] == ps.NONE_FOUND


def test_fail_safe_never_replaces_evidence():
    # one decision is a lead only, the other carries the (변경) marker: the result stays overruled_found
    marked = {"참조판례": f"대법원 {CITE}(변경)", "판례내용": SHAPE_62}
    out, text = scan(None, rows=(_EB, _EB2), bodies={"2": {"판례내용": SHAPE_62}, "3": marked})
    assert out["overruling_status"] == ps.OVERRULED_FOUND
    assert [e["source"]["case_number"] for e in out["evidence"]] == ["80다1"]
    # the marked decision itself gives evidence, not a lead, even though its sentence is the unparsed shape
    assert [ld["source"]["case_number"] for ld in out["leads"]] == ["75다634"]
    assert "변경한다고 표시한 근거" in text


def test_generic_and_soft_leads_keep_their_statement():
    lead = {"source": {"case_number": "75다634"}, "wording": "soft_change_wording"}
    scope = {"scanned": [{}], "later_en_banc_candidates": 1, "search_rows_total": 1, "not_scanned_en_banc": [],
             "unscannable": [], "unreadable": [], "search_list_truncated": False}
    text = ps.statement(ps.POSSIBLE, "62다836", scope, 0, [], [lead])
    assert "일반적인 '변경한다' 문장" in text
    text = ps.statement(ps.POSSIBLE, "62다836", scope, 0, [], [{**lead, "wording": "unparsed_change_declaration"}])
    assert "변경·폐기 선언" in text and "확인 필요" in text


def test_generic_declaration_in_baida_form_is_a_generic_change():
    body = (f"이 사건에 관하여는 대법원 {CITE}을 참조할 수 있다. "
            "이와 견해를 달리하는 종전의 대법원 판결들은 이 판결로서 모두 폐기하는 바이다.")
    out, text = scan({"판례내용": body})
    assert out["cited_without_change_marker"][0]["generic_change"]
    assert "확인 필요" in text


# ---- review of cd469be ------------------------------------------------------------------------------------------

B = "1976.5.11. 선고 75도823 판결"


def _fe(body, no="62다836"):
    return ps.find_evidence({"판례내용": body}, ps.parse_target(no)[0])


def _lead_free(body, no="62다836"):
    f = _fe(body, no)
    return f["explicit"] == [] and f["unparsed_change"] == []


@pytest.mark.parametrize("body", [
    # M1: a supporting citation whose "…참조)." does not end the sentence for _SENT_END_RE
    f"이러한 법리는 확립되어 있다({CITE} 등 참조). 이와 달리 {B}은 이 판결의 견해에 배치되는 범위에서 이를 변경하기로 한다.",
    f"이러한 법리는 확립되어 있다({CITE} 등 참조). 이와 달리 {B}은 이를 폐기하는 바이다.",
    f"당원의 견해는 이와 같으며({CITE} 각 참조) 지금도 이를 변경할 필요를 느끼지 않으며, 위 견해와 배치되는 {B}은 이를 폐기하기로 한다.",
    f"이러한 법리는 확립되어 있다({CITE} 등 참조). 이와 달리 판단한 종전 판결들은 이 판결의 견해에 배치되는 범위에서 이를 변경하기로 한다.",
    f"이는 확립된 법리이다(대법원 {CITE} 등 참조). 이와 다른 {B}은 변경한다.",
])
def test_supporting_citation_is_never_a_lead(body):
    assert _lead_free(body)
    assert scan({"판례내용": body})[0]["overruling_status"] == ps.NONE_FOUND


def test_citation_close_ends_the_fail_safe_span():
    # not marked 참조, but the parenthesis closes the sentence: the next sentence's verb is not this case's
    body = f"이러한 법리는 확립되어 있다({CITE} 등). 이와 달리 {B}은 이를 폐기하는 바이다."
    assert _fe(body)["unparsed_change"] == []


def test_keep_words_before_the_verb_block_the_evidence():
    # main read this as evidence (폐기하기로 after the case): by the design rule it is now a lead, not nothing
    body = f"당원은 {CITE}의 견해를 지금도 변경할 필요를 느끼지 않으며 이를 그대로 유지하기로 하고, 이와 다른 판결들은 이를 폐기하기로 한다."
    f = _fe(body)
    assert f["explicit"] == [] and f["unparsed_change"]


@pytest.mark.parametrize("body", [
    f"대법원 {CITE}은 그대로 유지하되 {B}은 폐기하는 바이다.",
    f"대법원 {CITE}은 정당하므로 유지하기로 하고 {B}은 이를 폐기하기로 한다.",
    f"대법원 {CITE}은 이 사건에 적절한 선례가 될 수 없고, 이와 다른 견해인 {B}은 폐기하는 바이다.",
    f"대법원 {CITE}은 이 사건에 적절한 선례가 될 수 없고, 이와 다른 견해를 취한 판결들은 모두 폐기하는 바이다.",
    f"대법원 {CITE}은 이 사건과 사안을 달리하여 적절하지 아니하고, 이 판결과 견해를 달리한 {B}은 이를 폐기하는 바이다.",
    f"위 {CITE}을 인용한 판례들은 이 판결로써 모두 폐기하는 바이다.",
    f"위 {CITE}을 인용한 {B} 등은 폐기하는 바이다.",
])
def test_kept_distinguished_or_modifier_case_is_neither_evidence_nor_lead(body):
    assert _lead_free(body), body


def test_by_this_decision_between_two_cases_is_not_list_filler():
    assert _fe(f"대법원 {CITE}과 본 판결로서 {B}은 폐기하는 바이다.")["explicit"] == []


def test_the_later_case_of_a_kept_and_changed_pair_is_still_found():
    assert _fe(f"대법원 {CITE}은 그대로 유지하되 {B}은 폐기하는 바이다.", "75도823")["explicit"]
    assert _fe(f"대법원 {CITE}은 이 사건에 적절한 선례가 될 수 없고, 이와 다른 견해인 {B}은 폐기하는 바이다.", "75도823")["explicit"]


def test_68도754_and_63후45_shapes_are_not_leads_70후19_stays_a_lead():
    s68 = ("소론이 들고 있는 당원 1968.7.30. 선고 68도754 판결에서의 판시내용은 구 반공법의 죄에 관한 것이므로 이 사건에 적절한 "
           "선례가 될 수 없고, 당원이 1970.10.13. 선고 70도1763 판결과 1980.2.12. 선고 78도90 판결에서 표명한 이와 상반되는 "
           "취지의 견해는 이판결로써 폐기하기로 한다.")
    assert _lead_free(s68, "68도754")
    s81 = ("위 63후45호 판결을 인용한 당원 판례들은 적용될 경우가 못된다고 한 당원 1970.7.24 선고 70후19 판결을 비롯하여, "
           "1968.11.26 선고 68후16; 1969.3.4 선고 68후56, ; 1974.7.23 선고 73후66 판결등은 폐기하는 바이다.")
    assert _lead_free(s81, "63후45")
    assert _fe(s81, "70후19")["unparsed_change"] and _fe(s81, "70후19")["explicit"] == []
    for no in ("68후16", "68후56", "73후66"):
        assert _fe(s81, no)["explicit"], no


def test_prior_views_in_parentheses_then_discarded_stay_leads():
    body = ("당원은 종전에 위 견해와 달리 입증책임이 있다는 취지의 견해를 표명한 바 있고(1967.10.25 선고 66다2049 판결등), "
            "또 자주점유로 추정되지 않는다는 취지의 견해를 표명한 바 있으나(1962.2.8 선고 4294민상941 판결 등), 이러한 견해는 폐기하기로 한다.")
    assert _fe(body, "66다2049")["unparsed_change"]


@pytest.mark.parametrize("body", [
    f"대법원 {CITE}을 변경함이 없이 이 사건에 적용한다.",
    f"대법원 {CITE}은 변경하여야 할 것인지 여부가 문제된다.",
    f"상고이유는 대법원 {CITE}을 폐기하여야 한다는 것이나, 이유 없다.",
    f"대법원 {CITE}의 견해는 지금도 타당하므로, 이와 다른 주장에 따라 이를 폐기하는 바이라고 할 수는 없다.",
    f"대법관 홍길동은 대법원 {CITE}을 폐기하여야 한다는 의견이다.",
    f"이 판결에는 대법원 {CITE}을 변경하여야 한다는 대법관 홍길동의 반대의견이 있다.",
    f"{CITE}은 종전 견해를 변경하는 바이다라고 판시하였다.",
    f"반대의견은 {CITE}은 폐기하는 바이다라고 하나 이는 옳지 않다.",
    f"{CITE}에서 폐기키로 한 견해와 같다.",
])
def test_reported_or_hypothetical_wording_is_neither_evidence_nor_lead(body):
    assert _lead_free(body), body


@pytest.mark.parametrize("body", [
    f"{CITE}이 종전 견해를 변경하는바, 이 사건에도 그 법리가 적용된다.",
    f"{CITE}은 종전 판결을 변경하는 바이고, 이 사건도 같다.",
    f"{CITE}은 종전 견해를 변경하는 바이며 이에 따른다.",
])
def test_connective_baida_is_at_most_a_lead(body):
    assert _fe(body)["explicit"] == []


@pytest.mark.parametrize("heading", ["대법원판사 홍길동의 소수의견은 다음과 같다.", "대법원 판사 홍길동, 김철수의 소수의견은 다음과 같다.",
                                     "[대법원판사 홍길동의 소수의견]"])
def test_old_minority_headings_are_minority(heading):
    body = f"[다수의견] 종전 입장을 유지한다. {heading} 대법원 {CITE}은 폐기하는 바이다."
    f = _fe(body)
    assert f["explicit"] == [] and f["unparsed_change"] == []
    assert f["cited"][0]["opinion"] == "minority"
    assert scan({"판례내용": body})[0]["overruling_status"] == ps.NONE_FOUND


@pytest.mark.parametrize("body", [f"대법원 {CITE}은 이를 폐기하고자 한다.",
                                  f"이와 견해를 달리한 대법원 {CITE}은 이 판결로써 변경하고자 한다."])
def test_hagoja_handa_is_a_declaration_again(body):
    assert [e["evidence"] for e in _fe(body)["explicit"]] == ["explicit_sentence"]


def test_precedent_object_word_is_required_before_a_broad_verb():
    body = f"대법원 {CITE}에 따라 사용자는 근로조건을 불리하게 변경하여야 할 때 동의를 받는다."
    assert _lead_free(body)
    # the same verb right after a precedent word is a lead
    assert _fe(f"대법원 {CITE}에 따라 위 판결은 변경하여야 할 때가 되었다.")["unparsed_change"]


def test_negated_broad_verb_is_skipped():
    assert _lead_free(f"이 판결은 대법원 {CITE}의 견해를 변경하고 있는 것이 아니다.")


def test_lead_quote_keeps_the_verb_and_the_statement_names_it():
    pad = "그 경우에도 같은 법리가 적용된다고 보아 원심을 유지한 사례가 여럿 있었고 " * 8
    body = f"이와 달리 {CITE} 및 {B} 등과 {pad}취지의 1970.12.22. 선고 70다2326 판결 등은 본 판결로서 모두 폐기하는 바이다."
    u = _fe(body)["unparsed_change"][0]
    assert "폐기하는 바이다" in u["quote"] and len(u["quote"]) <= ps.QUOTE_MAX + 2
    out, text = scan({"판례내용": body})
    assert "(폐기하는 바이다)" in text


def test_mixed_leads_describe_each_kind():
    scope = {"scanned": [{}, {}], "later_en_banc_candidates": 2, "search_rows_total": 2, "not_scanned_en_banc": [],
             "unscannable": [], "unreadable": [], "search_list_truncated": False}
    leads = [{"source": {"case_number": "75다634"}, "wording": "unparsed_change_declaration",
              "cited_as": {"verb_text": "폐기하는 바이다"}},
             {"source": {"case_number": "80다1"}, "wording": None, "generic_change": {"field": "판례내용", "quote": "x"}}]
    text = ps.statement(ps.POSSIBLE, "62다836", scope, 0, [], leads)
    assert "75다634" in text and "(폐기하는 바이다)" in text
    assert "일반적인 '변경한다' 문장을 둔 이후 전원합의체 판결이 1건" in text and "확인 필요" in text



# ---- second review of 4a3b707: an exclusion never turns main's evidence into nothing --------------------------

# every shape below was explicit_sentence on main 94b29a6 (checked with main's find_evidence on 2026-12-26)
MAIN_EVIDENCE = [
    # M1: negated keeps / set-apart words that are not set-apart -> still evidence
    (f"{CITE}의 견해는 더 이상 그대로 유지할 수 없으므로 이를 변경하기로 한다.", "E"),
    (f"{CITE}은 그대로 유지될 수 없어 이를 폐기한다.", "E"),
    (f"{CITE}은 그대로 유지할 필요가 없다 하여 폐기하기로 한다.", "E"),
    (f"{CITE}은 유지할 필요가 없다 하여 폐기하기로 한다.", "E"),          # 4286형상39 carve-out, without 그대로
    (f"{CITE}의 견해는 그대로 유지하기 어려우므로 이를 변경하기로 한다.", "E"),
    (f"{CITE}의 견해는 이 판결의 견해와 달라 적절하지 아니하므로 이를 변경하기로 한다.", "E"),
    (f"{CITE} 중 이 판결과 사안을 달리하지 아니하는 부분은 이를 변경한다.", "E"),
    # S2
    (f"{CITE}은 이를 변경한다는 것이 관여 법관 전원의 일치된 의견이다.", "E"),
    (f"{CITE}의 견해는 이를 변경한다고 봄이 상당하다.", "L"),
    # excluded since cd469be: kept as leads
    (f"위 {CITE}을 인용한 판례들은 이 판결로써 모두 폐기한다.", "L"),
    (f"반대의견은 {CITE}은 폐기한다고 하나 이는 옳지 않다.", "L"),
    (f"{CITE}에서 폐기하기로 한 견해와 같다.", "L"),
    (f"대법원 {CITE}이 판시한 법리의 변경하기로 하는 바와 같다.", "L"),
    (f"대법원 {CITE}에 따라 사용자가 근로조건을 불리하게 변경하고자 하면 동의가 필요하다.", "L"),
    (f"대법원 {CITE}은 그대로 유지하되 이와 다른 판결들은 폐기한다.", "L"),
    (f"대법원 {CITE}은 이 사건에 적절한 선례가 될 수 없고, 이와 다른 견해를 취한 판결들은 모두 폐기한다.", "L"),
    (f"대법원판사 홍길동의 소수의견은 다음과 같다. 대법원 {CITE}은 이를 폐기한다.", "L"),
    (f"[대법원판사 홍길동의 소수의견] 대법원 {CITE}은 이를 폐기하기로 한다.", "L"),
    (f"이는 당원의 판례인 바({CITE} 등) 이와 다른 견해는 이를 변경하기로 한다.", "L"),
    # unchanged evidence
    (f"{CITE}은 이를 변경하고, 원심판결을 파기한다.", "E"),
    (f"{CITE}은 유지하기 어려우므로 이를 변경한다.", "E"),
    (f"{CITE}이 유지하고 있는 견해는 이를 변경하기로 한다.", "E"),
]


@pytest.mark.parametrize("body,want", MAIN_EVIDENCE)
def test_main_evidence_is_never_silenced(body, want):
    f = _fe(body)
    got = "E" if f["explicit"] else ("L" if f["unparsed_change"] else "-")
    assert got == want, body
    out, _ = scan({"판례내용": body})
    assert out["overruling_status"] in (ps.OVERRULED_FOUND, ps.POSSIBLE), body


def test_4286형상39_carve_out_with_and_without_그대로():
    for keep in ("유지할 필요가 없다 하여", "그대로 유지할 필요가 없다 하여"):
        body = f"이 점에 관하여 위 취지에 저촉되는 본원 {CITE} 이유는 이를 {keep} 폐기하기로 한다."
        assert _fe(body)["explicit"], keep


# S1: 78다58 shape: the court follows the cases in "…판례인 바(…)", then discards another one
S78 = ("이 점은 당원의 판례인 바(대법원 1959.1.1. 선고 4291민상577 판결, 1965.6.22. 선고 65다1043 판결, "
       "1971.10.22. 선고 71다1897 판결등) 원심이 같은 취지로 판단한 것은 정당하다고 할것이고 이와 반대되는 견해를 취한 "
       "1977.5.10. 선고 77다268 판결은 이에 이를 폐기하기로 한다.")


@pytest.mark.parametrize("no", ["4291민상577", "65다1043", "71다1897"])
def test_followed_cases_in_판례인_바_parenthesis_are_not_leads(no):
    assert _lead_free(S78, no), no


def test_the_discarded_case_of_the_78다58_shape_is_evidence():
    assert _fe(S78, "77다268")["explicit"]


def test_supportive_guard_alone_blocks_the_78다58_lead(monkeypatch):
    # disabling the 판례인 바 supportive form alone: 65다1043 would become a lead only through it? the clause gap
    # (정당하다고 … 이고) also blocks it, so the guard is pinned on a body without a clause gap
    body = "이는 당원의 확립된 판례인 바(1965.6.22. 선고 65다1043 판결, 1971.10.22. 선고 71다1897 판결등) 이와 다른 판결들은 이를 폐기하는 바이다."
    assert _lead_free(body, "65다1043")
    monkeypatch.setattr(ps, "_cited_as_followed_view", lambda text, hs: False)
    assert _fe(body, "65다1043")["unparsed_change"]


def test_clause_gap_alone_blocks_a_lead(monkeypatch):
    body = (f"원심은 {CITE}을 들어 같은 취지로 판단한 것은 정당하다고 할 것이고 이와 반대되는 1977.5.10. 선고 77다268 판결은 "
            "이를 폐기하는 바이다.")
    assert _lead_free(body)
    monkeypatch.setattr(ps, "_CLAUSE_GAP_RE", ps.re.compile(r"(?!x)x"))
    assert _fe(body)["unparsed_change"]


def test_not_supportive_guard_alone_blocks_a_lead(monkeypatch):
    body = f"이러한 법리는 확립되어 있다({CITE} 등 참조) 이와 다른 1977.5.10. 선고 77다268 판결은 이를 폐기하는 바이다."
    assert _lead_free(body)
    # without the guard (supportive always False) the same body gives a lead
    real = ps.find_evidence

    def no_guard(fields, key):
        f = {k: v.replace("참조", "") if isinstance(v, str) else v for k, v in fields.items()}
        return real(f, key)
    assert no_guard({"판례내용": body}, ps.parse_target("62다836")[0])["unparsed_change"]


# ---- #157: the next call that settles a lead -------------------------------------------------------------------

CHECK = "이 판례를 변경·폐기 대상으로 적었는지 확인하세요."
GENERIC = "그 일반 변경 선언이 이 판례에 미치는지(이 판례와 같은 견해인지) 확인하세요."
SOFT = "그 문장(변경함이 상당하다 등)이 다수의견에서 이 판례를 변경하는 선언인지 확인하세요."
PAGED = " 본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요."
BODY = 'sections="full", max_chars=20000'
SCOPE1 = {"scanned": [{}], "later_en_banc_candidates": 1, "search_rows_total": 1, "not_scanned_en_banc": [],
          "unscannable": [], "unreadable": [], "search_list_truncated": False}


def _unparsed(no, pid):
    return {"source": {"case_number": no, "id": pid}, "wording": "unparsed_change_declaration",
            "cited_as": {"verb_text": "폐기하는 바이다"}}


def test_unparsed_lead_names_prec_service_by_the_source_id():
    out, text = scan({"판례내용": SHAPE_62})
    assert out["overruling_status"] == ps.POSSIBLE
    # the declaration is in 판례내용, which sections="summary" leaves out: one body page
    assert text.endswith(" 변경 여부는 확인 필요입니다."
                         f' 확정하려면 prec_service(id="2", {BODY})로 75다634 판결을 열어 {CHECK}{PAGED}')
    assert ps.public_steps(ps.lead_next_steps(out["leads"])) == [
        {"tool": "prec_service", "args": {"id": "2", "sections": "full", "max_chars": 20000}, "case_number": "75다634"}]


def test_lead_in_a_summary_field_opens_the_summary():
    ld = {**_unparsed("75다634", "2"), "cited_as": {"field": "판결요지", "verb_text": "폐기하는 바이다"}}
    text = ps.statement(ps.POSSIBLE, "62다836", SCOPE1, 0, [], [ld])
    assert text.endswith(f' 확정하려면 prec_service(id="2", sections="summary")로 75다634 판결을 열어 {CHECK}')
    # the same decision twice, once in the body: the body wins
    body_ld = {**ld, "cited_as": {"field": "판례내용"}}
    assert ps.public_steps(ps.lead_next_steps([ld, body_ld]))[0]["args"] == {"id": "2", "sections": "full",
                                                                              "max_chars": 20000}


def test_unparsed_lead_without_an_id_falls_back_to_the_case_number():
    text = ps.statement(ps.POSSIBLE, "62다836", SCOPE1, 0, [], [_unparsed("75다634", "")])
    assert text.endswith(' 확정하려면 prec_search(nb="75다634")로 판례일련번호를 찾아 '
                         f"prec_service(id=<판례일련번호>, {BODY})로 75다634 판결을 열어 {CHECK}{PAGED}"
                         " nb로 찾지 못하면(결합사건의 뒤 번호일 수 있음) 그 결합사건의 첫 번호로 검색하세요.")
    assert ps.public_steps(ps.lead_next_steps([_unparsed("75다634", None)])) == [
        {"tool": "prec_search", "args": {"nb": "75다634"}, "case_number": "75다634",
         "then": {"tool": "prec_service", "args": {"sections": "full", "max_chars": 20000}}}]


def test_lead_calls_are_capped_at_three_and_deduped():
    leads = [_unparsed(f"{80 + i}다{i + 1}", str(10 + i)) for i in range(5)] + [_unparsed("80다1", "10")]
    scope = {**SCOPE1, "scanned": [{}] * 5, "later_en_banc_candidates": 5, "search_rows_total": 5}
    text = ps.statement(ps.POSSIBLE, "62다836", scope, 0, [], leads)
    assert (f' 확정하려면 다음 판결을 열어 {CHECK[:-1]}: 80다1(prec_service(id="10", {BODY})), '
            f'81다2(prec_service(id="11", {BODY})), 82다3(prec_service(id="12", {BODY})).{PAGED} '
            "여기 적지 않은 확인 2건도 leads에서 같은 방법으로 확인하세요.") in text
    assert 'id="13"' not in text and "확인 필요" in text
    assert len(ps.lead_next_steps(leads)) == 5   # one entry per distinct decision
    assert [s["args"]["id"] for s in ps.public_steps(ps.lead_next_steps(leads))] == ["10", "11", "12"]


def test_generic_and_soft_leads_ask_whether_the_declaration_reaches_this_case():
    old = ("62다836: 이 판례를 명시적으로 변경한다는 표지는 찾지 못했지만, 이를 인용하면서 일반적인 '변경한다' 문장을 둔 "
           "이후 전원합의체 판결이 있습니다(leads). 변경 여부는 확인 필요입니다.")
    soft = {"source": {"case_number": "75다634"}, "wording": "soft_change_wording"}
    assert ps.statement(ps.POSSIBLE, "62다836", SCOPE1, 0, [], [soft]) == old   # no id: as before #157
    soft_id = {**soft, "source": {"case_number": "75다634", "id": "2"}}
    # S1': a soft lead names this case with soft wording ("…변경함이 상당하다"): is it the majority's declaration?
    assert ps.statement(ps.POSSIBLE, "62다836", SCOPE1, 0, [], [soft_id]) == (
        old + f' 확정하려면 prec_service(id="2", {BODY})로 75다634 판결을 열어 {SOFT}{PAGED}')
    assert GENERIC not in ps.statement(ps.POSSIBLE, "62다836", SCOPE1, 0, [], [soft_id])
    # S1: a generic declaration names no case, so the check is whether it reaches this precedent
    gen_id = {"source": {"case_number": "75다634", "id": "2"}, "wording": None,
              "cited_as": {"field": "판례내용"}, "generic_change": {"field": "판례내용", "quote": "x"}}
    assert ps.statement(ps.POSSIBLE, "62다836", SCOPE1, 0, [], [gen_id]) == (
        old + f' 확정하려면 prec_service(id="2", {BODY})로 75다634 판결을 열어 {GENERIC}{PAGED}')
    # mixed: the unparsed declaration first with its own check, then the generic lead with its own
    generic = {"source": {"case_number": "80다1", "id": "3"}, "wording": None, "generic_change": {"quote": "x"}}
    leads = [generic, _unparsed("75다634", "2")]
    steps = ps.lead_next_steps(leads)
    assert [s["case_number"] for s in steps] == ["75다634", "80다1"]
    scope = {**SCOPE1, "scanned": [{}, {}], "later_en_banc_candidates": 2, "search_rows_total": 2}
    assert ps.statement(ps.POSSIBLE, "62다836", scope, 0, [], leads).endswith(
        f' 확정하려면 prec_service(id="2", {BODY})로 75다634 판결을 열어 {CHECK} '
        f'또 prec_service(id="3", {BODY})로 80다1 판결을 열어 {GENERIC}{PAGED}')


def test_overruled_found_and_clean_statements_are_unchanged():
    marked = {"참조판례": f"대법원 {CITE}(변경)", "판례내용": SHAPE_62}
    out, text = scan(None, rows=(_EB, _EB2), bodies={"2": {"판례내용": SHAPE_62}, "3": marked})
    assert out["overruling_status"] == ps.OVERRULED_FOUND and out["leads"]   # a lead next to evidence: no call named
    assert text == ("62다836: 이후 전원합의체 판결 1건이 이 판례를 변경한다고 표시한 근거가 있습니다(evidence 참조). "
                    "인용된 원문을 확인하세요.")
    clean_body = {"판례내용": f"대법원 {CITE}은 폐기물 처리업 허가에 관한 것이다."}
    out, text = scan(clean_body)
    assert out["overruling_status"] == ps.NONE_FOUND
    assert text == ("62다836: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 1건(후보 1건 전부)을 읽었고, "
                    "이 판례를 지목한 변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)는 0건입니다. "
                    "그중 1건은 이 판례를 변경 표시 없이 인용합니다(cited_without_change_marker). " + ps.NONE_FOUND_SCOPE)
    assert "확정하려면" not in text
