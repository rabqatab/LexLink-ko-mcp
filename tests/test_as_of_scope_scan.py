"""law_as_of article_scan: 장/편/'관한 부분'/'내지' scopes of 부칙 (issue #90). Synthetic 부칙 text only."""

import pytest

from lexlink.as_of import (
    law_structure, scan_bupchik, scan_bupchik_scopes, scan_is_complete,
)
from lexlink.citation_verdicts import staged_checks

pytestmark = pytest.mark.unit

D = "20261213"


def unit(*lines, announced="20261201"):
    return {"부칙공포일자": announced, "부칙공포번호": "1", "부칙내용": [["부칙 <제1호," + announced + ">", *lines]]}


def head(proviso):
    return unit("제1조(시행일) 이 법은 공포한 날부터 시행한다. 다만, " + proviso)


def full_scan(units, article, branch=0, structure=None):
    hits = scan_bupchik(units, article, branch, D)
    ch, un = scan_bupchik_scopes(units, article, branch, D, structure=structure)
    hits = hits + ch
    return hits, un, scan_is_complete(units, hits, unresolved_scopes=un)


# --- issue table --------------------------------------------------------------------------------

@pytest.mark.parametrize("clause,kind", [
    ("제3장은 2027년 1월 1일부터 시행한다.", "chapter"),
    ("제2편제1장의 개정규정은 2027년 1월 1일부터 시행한다.", "chapter"),
    ("제2편의 개정규정은 2027년 1월 1일부터 시행한다.", "part"),
    ("제1장제2절은 2027년 1월 1일부터 시행한다.", "section"),
    ("제1절제3관은 2027년 1월 1일부터 시행한다.", "subsection"),
    ("이 법 중 임대차에 관한 부분은 2027년 1월 1일부터 시행한다.", "subject"),
    ("임대차 계약 신고 제도는 2027년 1월 1일부터 시행한다.", "other"),
])
def test_scope_sentences_are_unresolved_without_structure(clause, kind):
    hits, un, complete = full_scan([head(clause)], 12)
    assert hits == [] and complete is False
    assert [u["scope_kind"] for u in un] == [kind]
    assert un[0]["later_dates"] == ["20270101"] and un[0]["announced_date"] == "20261201"
    assert un[0]["bupchik"].startswith("부칙") and len(un[0]["text"]) <= 300


def test_naerji_range_matches_article_inside():
    u = head("제5조 내지 제9조의 개정규정은 2027년 1월 1일부터 시행한다.")
    hits, un, complete = full_scan([u], 7)
    assert len(hits) == 1 and hits[0]["later_dates"] == ["20270101"] and un == []
    assert full_scan([u], 4)[0] == [] and full_scan([u], 10)[0] == []
    assert scan_is_complete([u], []) is True       # outside the range: still a complete, empty scan


def test_naerji_range_with_branches():
    u = head("제5조의2 내지 제5조의4는 2027년 1월 1일부터 시행한다.")
    assert len(scan_bupchik([u], 5, 3, D)) == 1
    assert scan_bupchik([u], 5, 0, D) == [] and scan_bupchik([u], 5, 5, D) == []
    assert scan_bupchik([u], 6, 0, D) == []


def test_naerji_range_of_other_law_excluded():
    u = head("「민법」 제5조 내지 제9조는 2027년 1월 1일부터 시행한다.")
    assert scan_bupchik([u], 7, 0, D) == []


def test_existing_rows_still_found():
    u = head("제5조부터 제9조까지의 개정규정은 2027년 1월 1일부터 시행한다.")
    assert len(scan_bupchik([u], 7, 0, D)) == 1
    v = head("제5조의2의 개정규정은 2027년 1월 1일부터 시행한다.")
    hits, un, complete = full_scan([v], 5, 2)
    assert len(hits) == 1 and un == [] and complete is True


# --- exclusions ---------------------------------------------------------------------------------

def test_main_clause_whole_law_not_flagged():
    for line in ("제1조(시행일) 이 법은 공포한 날부터 시행한다.",
                 "제1조(시행일) 이 법은 2027년 1월 1일부터 시행한다.",
                 "이 법은 공포 후 6개월이 경과한 날부터 시행한다."):
        assert scan_bupchik_scopes([unit(line)], 12, 0, D)[1] == []


def test_main_clause_before_proviso_not_flagged_but_proviso_is():
    u = unit("제1조(시행일) 이 법은 2027년 1월 1일부터 시행한다. 다만, 제3장은 2028년 1월 1일부터 시행한다.")
    un = scan_bupchik_scopes([u], 12, 0, D)[1]
    assert [x["scope_kind"] for x in un] == ["chapter"] and un[0]["later_dates"] == ["20280101"]


def test_clause_split_after_siheng_doeji():
    u = unit("제1조(시행일) 이 법은 공포한 날부터 시행하되, 제3장은 2027년 1월 1일부터 시행한다.")
    assert len(scan_bupchik_scopes([u], 12, 0, D)[1]) == 1


def test_other_law_scope_excluded():
    for clause in ("「민법」 제3장은 2027년 1월 1일부터 시행한다.",
                   "민법 제3장은 2027년 1월 1일부터 시행한다.",
                   "「주택법」 중 임대차에 관한 부분은 2027년 1월 1일부터 시행한다."):
        assert scan_bupchik_scopes([head(clause)], 12, 0, D)[1] == []


def test_amending_other_laws_chunk_excluded():
    u = unit("제5조(다른 법률의 개정) 주택법 일부를 다음과 같이 개정한다.", "제3장은 2027년 1월 1일부터 시행한다.")
    assert scan_bupchik_scopes([u], 12, 0, D)[1] == []


def test_dates_not_later_than_d_not_flagged():
    for clause in ("제3장은 2026년 12월 13일부터 시행한다.", "이 법 중 임대차에 관한 부분은 2025년 1월 1일부터 시행한다."):
        assert scan_bupchik_scopes([head(clause)], 12, 0, D)[1] == []


def test_article_number_sentences_not_scope_sentences():
    u = head("제7조는 2027년 1월 1일부터 시행한다.")
    assert scan_bupchik_scopes([u], 12, 0, D)[1] == []
    assert scan_bupchik_scopes([u], 7, 0, D)[1] == []   # the article scan owns it
    assert scan_bupchik_scopes([head("제7조의 개정규정은 시행령이 정하는 바에 따라 2027년 1월 1일부터 시행한다.")], 12, 0, D)[1] == []


def test_no_enforcement_word_not_flagged():
    u = unit("제2조(적용례) 제3장은 2027년 1월 1일 이후 신고하는 분부터 적용한다.")
    assert scan_bupchik_scopes([u], 12, 0, D)[1] == []


# --- relative / delegated dates -----------------------------------------------------------------

def test_relative_date_in_scope_sentence():
    u = head("제3장은 공포 후 1년이 경과한 날부터 시행한다.")
    un = scan_bupchik_scopes([u], 12, 0, D)[1]
    assert un[0]["later_dates"] == ["20271202"] and "unresolved_dates" not in un[0]
    early = head("제3장은 공포 후 3일이 경과한 날부터 시행한다.")
    assert scan_bupchik_scopes([early], 12, 0, D)[1] == []


def test_delegated_date_in_scope_sentence_is_unresolved_date():
    u = head("제3장은 공포 후 1년 이내에서 대통령령으로 정하는 날부터 시행한다.")
    un = scan_bupchik_scopes([u], 12, 0, D)[1]
    assert un[0]["later_dates"] == [] and un[0]["unresolved_dates"] and un[0]["scope_kind"] == "chapter"


def test_older_unit_unresolved_date_is_settled_not_listed():
    old = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다. 다만, 제3장은 대통령령으로 정하는 날부터 시행한다.", announced="20200101")
    new = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다.", announced="20261201")
    assert scan_bupchik_scopes([old, new], 12, 0, D, own=("20261201", "1"))[1] == []
    assert len(scan_bupchik_scopes([old, new], 12, 0, D, own=None)[1]) == 1
    # a later absolute date from an older unit is still listed
    old2 = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다. 다만, 제3장은 2028년 1월 1일부터 시행한다.", announced="20200101")
    assert len(scan_bupchik_scopes([old2, new], 12, 0, D, own=("20261201", "1"))[1]) == 1


def test_item_list_under_gak_ho():
    u = unit("제1조(시행일) 이 법은 다음 각 호의 구분에 따른 날부터 시행한다.",
             "1. 제3장: 2027년 1월 1일", "2. 나머지 규정: 공포한 날")
    un = scan_bupchik_scopes([u], 12, 0, D)[1]
    assert [x["scope_kind"] for x in un] == ["chapter"]


# --- chapter mapping ----------------------------------------------------------------------------

def body():
    rows = []

    def h(t):
        rows.append({"조문여부": "전문", "조문내용": t})

    def a(n, b=""):
        rows.append({"조문여부": "조문", "조문번호": str(n), "조문가지번호": b, "조문내용": f"제{n}조"})
    h("제1편 총칙"); h("제1장 통칙"); a(1); a(2)
    h("제2장 임대"); a(3); a(4, "2")
    h("제2편 벌칙"); h("제3장 벌칙"); a(5)
    h("제4장 보칙"); a(6)
    return {"법령": {"조문": {"조문단위": rows}}}


def test_law_structure():
    st = law_structure(body())
    assert st["articles"][(1, 0)] == {1: "1", 2: "1"} and st["articles"][(4, 2)] == {1: "1", 2: "2"}
    assert st["articles"][(5, 0)] == {1: "2", 2: "3"}
    assert law_structure({"법령": {}}) is None


def test_chapter_inside_is_a_match():
    st = law_structure(body())
    u = head("제3장은 2027년 1월 1일부터 시행한다.")
    hits, un, complete = full_scan([u], 5, structure=st)
    assert len(hits) == 1 and hits[0]["matched_by"] == "chapter_scope" and hits[0]["scope_refs"] == ["제3장"]
    assert hits[0]["later_dates"] == ["20270101"] and un == []


def test_chapter_outside_is_dropped_and_scan_stays_complete():
    st = law_structure(body())
    u = head("제3장은 2027년 1월 1일부터 시행한다.")
    hits, un, complete = full_scan([u], 3, structure=st)
    assert hits == [] and un == [] and complete is True


def test_nested_part_chapter_and_part_only():
    st = law_structure(body())
    u = head("제2편제3장의 개정규정은 2027년 1월 1일부터 시행한다.")
    assert len(full_scan([u], 5, structure=st)[0]) == 1
    assert full_scan([u], 6, structure=st)[0] == []
    v = head("제2편은 2027년 1월 1일부터 시행한다.")
    assert len(full_scan([v], 6, structure=st)[0]) == 1 and full_scan([v], 1, structure=st)[2] is True
    # wrong parent: 제1편제3장 does not exist -> unresolved
    w = head("제1편제3장은 2027년 1월 1일부터 시행한다.")
    assert full_scan([w], 5, structure=st)[1] and full_scan([w], 5, structure=st)[2] is False


def test_unknown_chapter_range_subject_and_other_law_stay_unresolved():
    st = law_structure(body())
    for clause in ("제9장은 2027년 1월 1일부터 시행한다.",
                   "제2장부터 제3장까지는 2027년 1월 1일부터 시행한다.",
                   "제3장 중 임대차에 관한 부분은 2027년 1월 1일부터 시행한다."):
        hits, un, complete = full_scan([head(clause)], 5, structure=st)
        assert hits == [] and len(un) == 1 and complete is False


def test_ambiguous_chapter_number_stays_unresolved():
    rows = body()["법령"]["조문"]["조문단위"]
    rows.append({"조문여부": "전문", "조문내용": "제3편 부록"})
    rows.append({"조문여부": "전문", "조문내용": "제3장 부칙장"})
    rows.append({"조문여부": "조문", "조문번호": "7", "조문가지번호": "", "조문내용": "제7조"})
    st = law_structure({"법령": {"조문": {"조문단위": rows}}})
    hits, un, _ = full_scan([head("제3장은 2027년 1월 1일부터 시행한다.")], 5, structure=st)
    assert hits == [] and len(un) == 1


def test_older_unit_chapter_not_mapped():
    st = law_structure(body())
    old = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다. 다만, 제3장은 2028년 1월 1일부터 시행한다.", announced="20200101")
    new = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다.")
    hits, un = scan_bupchik_scopes([old, new], 3, 0, D, own=("20261201", "1"), structure=st)
    assert hits == [] and len(un) == 1     # numbering of an older amendment is not the chosen body's


def test_chapter_with_delegated_date_inside_is_unresolved_hit():
    st = law_structure(body())
    u = head("제3장은 대통령령으로 정하는 날부터 시행한다.")
    hits, un = scan_bupchik_scopes([u], 5, 0, D, structure=st)
    assert len(hits) == 1 and hits[0]["unresolved"] and hits[0]["later_dates"] == [] and un == []


# --- completeness and consumers -----------------------------------------------------------------

def test_scan_is_complete_false_with_unresolved_scopes_only():
    u = head("제3장은 2027년 1월 1일부터 시행한다.")
    assert scan_is_complete([u], []) is True
    assert scan_is_complete([u], [], unresolved_scopes=[{"text": "x"}]) is False


def test_staged_checks_treats_scope_truncation_as_incomplete():
    r = {"partial_effect": {"article_scan": {"scan_complete": True, "matches": [], "unresolved_scopes": []}},
         "truncated_fields": ["partial_effect.article_scan.unresolved_scopes[2:]"]}
    assert staged_checks(r)["scan_complete"] is False
    r["truncated_fields"] = []
    assert staged_checks(r)["scan_complete"] is True


def test_article_head_items_and_other_law_article_not_scopes():
    u = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다.",
             "  ④ 제1조의 개정규정은 다음 각 호의 구분에 따른 날부터 시행한다.",
             "  1. 상시 300명 이상: 2027년 1월 1일", "  2. 그 밖: 2028년 1월 1일",
             "제2조 (경과조치) 형법 제2조의 개정규정은 2030년 1월 1일부터 시행한다.")
    assert scan_bupchik_scopes([u], 12, 0, D)[1] == []


def test_scope_head_items_carry_their_dates():
    u = unit("제1조(시행일) 이 법은 공포한 날부터 시행한다.",
             "  ② 제3장은 다음 각 호의 구분에 따른 날부터 시행한다.",
             "  1. 상시 300명 이상: 2027년 1월 1일", "  2. 그 밖: 2028년 1월 1일")
    un = scan_bupchik_scopes([u], 12, 0, D)[1]
    assert len(un) == 2 and {x["scope_kind"] for x in un} == {"chapter"}
    assert un[0]["later_dates"] == ["20270101"]


# --- law_as_of end to end (fake upstream) -------------------------------------------------------

from test_law_as_of import BUPCHIK, as_of  # noqa: E402,F401  (as_of is a fixture)


def test_law_as_of_reports_unresolved_scopes(as_of, monkeypatch):
    patched = [{"부칙공포일자": "20171201", "부칙공포번호": "3000",
                "부칙내용": [["부칙 <제3000호,2017.12.1>",
                            "제1조(시행일) 이 법은 공포한 날부터 시행한다. 다만, 이 법 중 임대차에 관한 부분은 2030년 1월 1일부터 시행한다."]]}]
    monkeypatch.setitem(BUPCHIK, ("300", "20180901"), patched)
    out = as_of(law_name="테스트법", as_of="20181001", article=2)
    scan = out["partial_effect"]["article_scan"]
    assert scan["checked"] is True and scan["scan_complete"] is False
    assert scan["article_staged_enforcement_found"] is False
    assert [x["scope_kind"] for x in scan["unresolved_scopes"]] == ["subject"]
    assert any("unresolved_scopes" in c for c in out["caveats"])
    assert "단정할 수 없습니다" in out["statement"]
    assert staged_checks(out)["scan_complete"] is False
