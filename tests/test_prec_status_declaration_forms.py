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
    f"대법원 {CITE}에 따라 사용자가 근로조건을 불리하게 변경하고자 하면 동의가 필요하다.",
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
