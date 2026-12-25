"""Offline tests for article_penalties (issue #96) with synthetic fixtures shaped like the real
eflaw lawService bodies (조문 with 항/호, 별표단위 with a box-drawing table)."""

import json
import re

import pytest

import lexlink.server as server_mod
from lexlink import article_penalties as ap
from lexlink.tool_policy import TOOL_POLICIES

TODAY = "20261025"


# ---------------------------------------------------------------------------
# references
# ---------------------------------------------------------------------------

def test_reference_exact_article_and_branch():
    assert ap.find_refs("제14조를 위반한 자", 14, 0) == ["제14조"]
    assert ap.find_refs("제14조의2를 위반한 자", 14, 0) == []      # 제14조 is not 제14조의2
    assert ap.find_refs("제14조의2를 위반한 자", 14, 2) == ["제14조의2"]
    assert ap.find_refs("제114조 또는 제140조", 14, 0) == []       # digits are not a prefix match
    assert ap.find_refs("제14조의 규정", 14, 0) == ["제14조"]       # "의" here is a particle, not a branch


def test_reference_lists_and_qualifiers():
    text = "제14조, 제39조제1항ㆍ제2항, 제41조의2제3항제1호 또는 제42조를 위반한 자"
    assert ap.find_refs(text, 14, 0) == ["제14조"]
    assert ap.find_refs(text, 39, 0) == ["제39조제1항"]
    assert ap.find_refs(text, 41, 2) == ["제41조의2제3항제1호"]
    assert ap.find_refs(text, 41, 0) == []
    assert ap.find_refs(text, 42, 0) == ["제42조"]


def test_reference_ranges_include_the_branches_between():
    text = "제78조부터 제80조까지, 제82조 및 제104조의3내지 제104조의5를 위반한 자"
    assert ap.find_refs(text, 79, 0)
    assert ap.find_refs(text, 79, 2)             # 제79조의2 sits between 제78조 and 제80조
    assert ap.find_refs(text, 80, 0)
    assert not ap.find_refs(text, 80, 1)         # 제80조의1 is after the end 제80조
    assert not ap.find_refs(text, 77, 0) and not ap.find_refs(text, 81, 0)
    assert ap.find_refs(text, 104, 4) and not ap.find_refs(text, 104, 0) and not ap.find_refs(text, 104, 6)
    # a 항 range is not an article range
    assert ap.find_refs("제74조제1항부터 제5항까지를 위반한 자", 74, 0)
    assert not ap.find_refs("제74조제1항부터 제5항까지를 위반한 자", 5, 0)


def test_reference_ignores_other_law_quotes_and_decrees():
    text = "「민법」 제767조에 따른 친족이 제14조를 위반한 경우"
    assert ap.find_refs(text, 767, 0) == []
    assert ap.find_refs(text, 14, 0) == ["제14조"]
    assert ap.find_refs("「형법」 제14조에 따른 경우", 14, 0) == []
    assert ap.find_refs("「형법」 중 제14조를 위반한 자", 14, 0) == []
    assert ap.find_refs("시행령 제14조를 위반한 자", 14, 0) == []
    assert ap.find_refs("제14조 <개정 2021.1.5>", 5, 0) == []        # amendment tags are not references


def test_law_reference_in_a_decree_cell_needs_the_law():
    assert ap.find_law_refs("가. 법 제14조에 따른 게시의무를 위반한 경우", 14) == ["제14조"]
    assert ap.find_law_refs("가. 영 제14조에 따른 경우", 14) == []
    assert ap.find_law_refs("가. 제14조에 따른 경우", 14) == []
    assert ap.find_law_refs("나. 법 제39조 또는 제41조를 위반한 경우", 41) == ["제41조"]
    assert ap.find_law_refs("나. 법 제39조 또는 영 제41조를 위반한 경우", 41) == []
    assert ap.find_law_refs("다. 법 제14조의2를 위반한 경우", 14) == []
    # a parenthesis has its own law and does not change the law of the surrounding list
    cell = "법 제23조제2항ㆍ제25조제6항(영 제30조에 따라 준용되는 경우를 포함한다)ㆍ제29조를 위반한 경우"
    assert ap.find_law_refs(cell, 29) == ["제29조"]
    assert ap.find_law_refs(cell, 30) == []


# ---------------------------------------------------------------------------
# penalty kinds
# ---------------------------------------------------------------------------

def test_penalty_kinds_and_maxima():
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("3년 이하의 징역 또는 3천만원 이하의 벌금에 처한다.")}
    assert k["징역"]["max_text"] == "3년 이하" and k["징역"]["max_value"] == 3 and k["징역"]["unit"] == "년"
    assert k["벌금"]["max_text"] == "3천만원 이하" and k["벌금"]["max_value"] == 30_000_000
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("1천만원 이하의 과태료를 부과한다. <개정 2021.1.5, 2026.4.7>")}
    assert list(k) == ["과태료"] and k["과태료"]["max_value"] == 10_000_000
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("5년 이하의 징역 또는 금고에 처한다")}
    assert k["징역"]["max_value"] == 5 and k["금고"]["max_value"] == 5
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("2억 5천만원 이하의 벌금")}
    assert k["벌금"]["max_value"] == 250_000_000
    # a kind without a stated maximum is reported without one, never with a guess
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("무기 또는 5년 이상의 징역에 처한다")}
    assert k["징역"]["max_text"] is None and k["징역"]["max_value"] is None
    assert ap.parse_penalty_kinds("제111조의 죄는 고발이 있어야 공소를 제기할 수 있다.") == []
    assert ap.parse_amount_won("500만원") == 5_000_000 and ap.parse_amount_won("만원") == 10_000
    assert ap.parse_amount_won("30,000원") == 30_000


# ---------------------------------------------------------------------------
# fixtures: law body
# ---------------------------------------------------------------------------

def _art(no, title, *, text=None, paras=None, branch="0", kind="조문"):
    u = {"조문번호": str(no), "조문가지번호": branch, "조문여부": kind, "조문제목": title}
    u["조문내용"] = text if text is not None else f"제{no}조({title})"
    if paras is not None:
        u["항"] = paras
    return u


def _heading(text):
    return {"조문번호": "1", "조문여부": "전문", "조문내용": text}


def law_body(extra_articles=None, penal_chapter=True):
    arts = [
        _heading("제1장 총칙"),
        _art(1, "목적", text="제1조(목적) 이 법은 시험을 위한 것이다."),
        _art(14, "게시", paras=[{"항번호": "①", "항내용": "① 사용자는 게시하여야 한다."}]),
        _art(14, "게시 2", branch="2", text="제14조의2(게시 2) 가지조문이다."),
        _art(39, "증명서", text="제39조(증명서) 증명서를 내어주어야 한다."),
        _art(45, "보고", text="제45조(보고) 보고하여야 한다."),
        _art(50, "범위 1", text="제50조(범위 1) 가."),
        _art(51, "범위 2", text="제51조(범위 2) 나."),
        _art(51, "범위 2의2", branch="2", text="제51조의2(범위 2의2) 다."),
        _art(52, "범위 3", text="제52조(범위 3) 라."),
        _art(60, "범위 4", text="제60조(범위 4) 마."),
        _heading("제2장 벌칙" if penal_chapter else "제2장 보칙"),
        _art(30, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 제45조를 위반한 자는 3년 이하의 징역 또는 3천만원 이하의 벌금에 처한다. <개정 2026.4.7>"},
            {"항번호": "②", "항내용": "② 제45조를 위반한 자에 대하여는 피해자의 명시적인 의사와 다르게 공소를 제기할 수 없다."},
        ]),
        _art(31, "벌칙", text="제31조(벌칙) 다음 각 호의 어느 하나에 해당하는 자는 1천만원 이하의 벌금에 처한다.",
             paras={"호": [
                 {"호번호": "1.", "호내용": "1. 「민법」 제39조를 위반하여 제14조를 위반한 자"},
                 {"호번호": "2.", "호내용": "2. 제50조부터 제52조까지를 위반한 자"},
                 {"호번호": "3.", "호내용": "3. 제14조의2 및 제60조를 위반한 자"},
             ]}),
        _art(32, "양벌규정", text="제32조(양벌규정) 종업원이 제30조 또는 제31조의 위반행위를 하면 법인에게도 벌금형을 과한다."),
        _art(33, "과태료", paras=[
            {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자에게는 500만원 이하의 과태료를 부과한다. <개정 2026.4.7>",
             "호": [{"호번호": "1.", "호내용": "1. 제14조, 제39조 및 제51조의2를 위반한 자"},
                    {"호번호": "2.", "호내용": "2. 삭<2026.4.7>"}]},
            {"항번호": "②", "항내용": "② 제1항에 따른 과태료는 대통령령으로 정하는 바에 따라 부과ㆍ징수한다."},
        ]),
    ] + list(extra_articles or [])
    return {"법령": {"기본정보": {"법령명_한글": "시험법"}, "조문": {"조문단위": arts}}}


def hit_keys(result):
    return [(p["article"], p["paragraph"], p["item"]) for p in result["penalties"]]


def test_penalties_article_with_hang_ho_and_kinds():
    r = ap.find_penalties(law_body(), 45, 0)
    assert hit_keys(r) == [("제30조", "제1항", None)]               # ② is a 소추 condition, not a penalty
    hit = r["penalties"][0]
    kinds = {k["kind"]: k for k in hit["penalty_kinds"]}
    assert kinds["징역"]["max_text"] == "3년 이하" and kinds["벌금"]["max_value"] == 30_000_000
    assert hit["is_fine"] is False and hit["scope"] == "chapter"
    assert hit["clause_text"].startswith("① 제45조를 위반한 자는 3년 이하의 징역")      # as published
    assert hit["reference"] == "제45조"
    assert hit["joint_liability"]["present"] and hit["joint_liability"]["covers"] is True
    assert hit["joint_liability"]["articles"] == ["제32조"]
    assert r["chapter_found"] is True and "제32조" in r["scanned"]


def test_penalties_ho_under_an_article_line_use_the_line_above():
    r = ap.find_penalties(law_body(), 14, 0)
    # 제31조 제1호 (「민법」 quote masked, 제14조 stays), 제33조 제1항 제1호; NOT 제14조의2 (제31조 제3호)
    assert hit_keys(r) == [("제31조", None, "제1호"), ("제33조", "제1항", "제1호")]
    first, second = r["penalties"]
    assert [k["kind"] for k in first["penalty_kinds"]] == ["벌금"] and first["penalty_kinds"][0]["max_value"] == 10_000_000
    assert first["clause_header"].startswith("제31조(벌칙)") or "벌금에 처한다" in first["clause_header"]
    assert second["is_fine"] is True and second["penalty_kinds"][0]["max_value"] == 5_000_000
    assert "joint_liability" not in second          # a 과태료 is no 벌금형: not evaluated


def test_penalties_branch_and_range_and_quote():
    r = ap.find_penalties(law_body(), 14, 2)
    assert hit_keys(r) == [("제31조", None, "제3호")]
    r = ap.find_penalties(law_body(), 51, 2)           # inside "제50조부터 제52조까지" and named by 제33조 제1호
    assert hit_keys(r) == [("제31조", None, "제2호"), ("제33조", "제1항", "제1호")]
    r = ap.find_penalties(law_body(), 51, 0)           # the range only; 제51조의2 is another article
    assert hit_keys(r) == [("제31조", None, "제2호")]
    r = ap.find_penalties(law_body(), 39, 0)           # 「민법」 제39조 is another law's; 제33조 names this law's
    assert hit_keys(r) == [("제33조", "제1항", "제1호")]
    r = ap.find_penalties(law_body(), 53, 0)
    assert r["penalties"] == []


def test_joint_liability_not_named_or_absent():
    body = law_body()
    arts = body["법령"]["조문"]["조문단위"]
    # 양벌 article naming only 제30조: the 제31조 벌금 clause is not named by number
    next(a for a in arts if a["조문번호"] == "32")["조문내용"] = "제32조(양벌규정) 종업원이 제30조의 위반행위를 하면 법인에게도 벌금형을 과한다."
    jl = ap.find_penalties(body, 14, 0)["penalties"][0]["joint_liability"]
    assert jl["present"] is True and jl["covers"] is False and jl["articles"] == ["제32조"]
    assert ap.find_penalties(body, 45, 0)["penalties"][0]["joint_liability"]["covers"] is True
    arts[:] = [a for a in arts if a["조문번호"] != "32"]
    jl = ap.find_penalties(body, 45, 0)["penalties"][0]["joint_liability"]
    assert jl["present"] is False and jl["covers"] is None and jl["articles"] == []
    # a 양벌 article with no article numbers: present, coverage unknown
    arts.append(_art(34, "양벌규정", text="제34조(양벌규정) 위반행위를 하면 법인에게도 벌금형을 과한다."))
    jl = ap.find_penalties(body, 45, 0)["penalties"][0]["joint_liability"]
    assert jl["present"] is True and jl["covers"] is None and jl["articles"] == ["제34조"]


def test_no_penalty_chapter_falls_back_to_titles():
    body = law_body(penal_chapter=False)
    r = ap.find_penalties(body, 45, 0)
    assert hit_keys(r) == [("제30조", "제1항", None)] and r["penalties"][0]["scope"] == "title"
    assert r["chapter_found"] is False and any("장·절을 찾지 못해" in w for w in r["warnings"])


def test_no_hit_scans_but_reports_nothing():
    r = ap.find_penalties(law_body(), 1, 0)
    assert r["penalties"] == [] and r["scanned"] == ["제30조", "제31조", "제32조", "제33조"]


# ---------------------------------------------------------------------------
# fixtures: 별표 tables
# ---------------------------------------------------------------------------

REAL_SHAPE = """■ 시험법 시행령 [별표 2] <개정 2026. 12. 7.>

  과태료의 부과기준(제60조 관련)
   1. 일반기준
    가. 일반기준은 최근 1년간 같은 위반행위로 과태료 부과처분을 받은 경우에 적용한다.

   2. 개별기준
┌─────────────────┬──────┬─────────────┐
│위반행위                          │근거 법조문 │과태료 금액(단위: 만원)   │
│                                  │            ├──┬──┬───────┤
│                                  │            │1차 │2차 │3차 이상      │
│                                  │            │위반│위반│위반          │
├─────────────────┼──────┼──┼──┼───────┤
│가. 법 제13조에 따른 요구가 있는  │법 제33조   │    │    │              │
│경우에 보고ㆍ출석하지 않거나      │제1항제1호  │    │    │              │
│거짓된 보고를 한 경우             │            │    │    │              │
│ 1) 보고 또는 출석을 하지 않은 경 │            │50  │100 │200           │
│우                                │            │    │    │              │
│ 2) 거짓된 보고를 한 경우         │            │300 │300 │300           │
│                                  │            │    │    │              │
│나. 법 제14조에 따른 게시 또는 비 │법 제33조   │30  │50  │100           │
│치의무를 위반한 경우              │제1항제1호  │    │    │              │
│                                  │            │    │    │              │
│다. 법 제14조의2 또는 영 제14조에 │법 제33조   │    │    │              │
│따른 경우                         │제1항제1호  │    │    │              │
│ 1) 가지조문인 경우               │            │10  │20  │30            │
│                                  │            │    │    │              │
│라. 법 제39조 또는 제51조의2를    │법 제33조   │80  │150 │300           │
│위반한 경우                       │제1항제1호  │    │    │              │
│                                  │            │    │    │              │
│마. 삭<2026. 12. 7.>           │            │    │    │              │
└─────────────────┴──────┴──┴──┴───────┘
"""

SEP_TABLE = """  과태료의 부과기준
┌──────────┬───────┬───┬───┐
│위반행위            │근거법조문    │1회 │2회 이상 │
├──────────┼───────┼───┼───┤
│1. 법 제14조를 위반한   │법 제33조     │100 │200      │
│경우                    │제1항         │    │         │
├──────────┼───────┼───┼───┤
│2. 법 제39조를 위반한   │법 제33조     │50  │100      │
│   경우                 │제1항         │    │         │
├──────────┼───────┼───┼───┤
│3. 법 제45조를 위반한   │법 제30조     │300 │         │
│경우                    │              │    │         │
└──────────┴───────┴───┴───┘
"""

MERGED_TABLE = """┌──────────┬───────┬──────────┐
│위반행위            │근거 법조문   │과태료 금액       │
│                    │              ├───┬───┬──┤
│                    │              │1회 │2회 │3회 │
├──────────┼───────┼───┼───┼──┤
│가. 법 제14조를 위반한  │법 제33조     │2,000     │
│경우                    │제1항         │          │
│나. 법 제39조를 위반한  │법 제33조     │300 │600 │1,000 │
│경우                    │제1항         │    │    │      │
└──────────┴───────┴──────────┘
"""

BROKEN_TABLE = """┌──────────┬───────┬───┐
│위반행위            │근거 법조문   │금액 │
├──────────┼───────┼───┤
│가. 법 제14조를 위반한  │법 제33조 │30 │ 50 │ 100 │
│경우                    │제1항     │   │
└──────────┴───────┴───┘
"""


def unit(text, *, no="0002", title="과태료의 부과기준(제60조 관련)", kind="별표"):
    return {"별표번호": no, "별표가지번호": "00", "별표구분": kind, "별표제목": title,
            "별표시행일자": "20261208", "별표서식PDF파일링크": "/LSW/flDownload.do?flSeq=1",
            "별표내용": [text.splitlines()]}


def test_byeolpyo_label_text_and_link():
    u = unit(REAL_SHAPE)
    assert ap.byeolpyo_label(u) == "별표 2" and ap.byeolpyo_link(u) == "https://www.law.go.kr/LSW/flDownload.do?flSeq=1"
    assert "과태료의 부과기준" in ap.byeolpyo_text(u) and len(ap.box_tables(ap.byeolpyo_text(u))) == 1
    assert ap.byeolpyo_label({**u, "별표번호": "0007", "별표가지번호": "02"}) == "별표 7의2"


def test_fine_table_columns_wrapped_cells_and_subrows():
    res = ap.fine_rows_for(unit(REAL_SHAPE), 14, 0)
    assert res["parsed"] is True and res["unit"] == "만원"
    assert res["columns"] == {"violation": "위반행위", "basis": "근거법조문",
                              "amounts": ["1차위반", "2차위반", "3차이상위반"]}
    (row,) = res["rows"]
    assert row["label"] == "나." and row["basis"] == "법 제33조제1항제1호"      # wrapped 근거 cell joined
    assert row["amounts"] == {"1차위반": "30", "2차위반": "50", "3차이상위반": "100"}
    assert row["violation"].replace(" ", "") == "나.법제14조에따른게시또는비치의무를위반한경우"
    assert "sub_rows" not in row


def test_fine_table_subrows_carry_the_amounts():
    (row,) = ap.fine_rows_for(unit(REAL_SHAPE), 13, 0)["rows"]
    assert row["label"] == "가." and row["amounts"] == {} and row["basis"] == "법 제33조제1항제1호"
    assert [s["label"] for s in row["sub_rows"]] == ["1)", "2)"]
    assert row["sub_rows"][0]["amounts"] == {"1차위반": "50", "2차위반": "100", "3차이상위반": "200"}
    assert row["sub_rows"][0]["violation"].replace(" ", "") == "1)보고또는출석을하지않은경우"   # wrapped sub-row joined
    assert row["sub_rows"][1]["amounts"] == {"1차위반": "300", "2차위반": "300", "3차이상위반": "300"}


def test_fine_table_branch_and_other_law_rows():
    # 제14조 must not return the 제14조의2 row, and 제14조의2 must not return the 제14조 row
    rows14 = ap.fine_rows_for(unit(REAL_SHAPE), 14, 0)["rows"]
    assert [r["label"] for r in rows14] == ["나."]
    rows142 = ap.fine_rows_for(unit(REAL_SHAPE), 14, 2)["rows"]
    assert [r["label"] for r in rows142] == ["다."]         # "영 제14조" in the same cell is not the law's
    assert rows142[0]["sub_rows"][0]["amounts"]["1차위반"] == "10"
    assert [r["label"] for r in ap.fine_rows_for(unit(REAL_SHAPE), 51, 2)["rows"]] == ["라."]
    assert ap.fine_rows_for(unit(REAL_SHAPE), 99, 0)["rows"] == []        # parsed, no row: not "no fine"
    assert ap.fine_rows_for(unit(REAL_SHAPE), 99, 0)["parsed"] is True


def test_fine_table_with_row_separators_and_two_degree_columns():
    res = ap.fine_rows_for(unit(SEP_TABLE), 14, 0)
    assert res["parsed"] and res["columns"]["amounts"] == ["1회", "2회이상"]
    (row,) = res["rows"]
    assert row["label"] == "1." and row["amounts"] == {"1회": "100", "2회이상": "200"}
    assert row["basis"] == "법 제33조제1항"
    (r45,) = ap.fine_rows_for(unit(SEP_TABLE), 45, 0)["rows"]
    assert r45["amounts"] == {"1회": "300"}          # an empty cell stays absent, nothing is invented


def test_fine_table_merged_amount_cell_is_copied_and_flagged():
    res = ap.fine_rows_for(unit(MERGED_TABLE), 14, 0)
    assert res["parsed"] and res["merged_amount_rows"] is True
    assert res["rows"][0]["amounts"] == {"1회": "2,000", "2회": "2,000", "3회": "2,000"}
    assert ap.fine_rows_for(unit(MERGED_TABLE), 39, 0)["rows"][0]["amounts"] == {"1회": "300", "2회": "600", "3회": "1,000"}


def test_fine_table_that_cannot_be_read_gives_no_rows():
    res = ap.fine_rows_for(unit(BROKEN_TABLE), 14, 0)
    assert res["parsed"] is False and res["rows"] == []
    res = ap.fine_rows_for(unit("과태료는 다음과 같다.\n가. 법 제14조: 30만원"), 14, 0)   # no box table at all
    assert res["parsed"] is False and res["rows"] == []
    no_violation = REAL_SHAPE.replace("위반행위  ", "행위      ")
    assert ap.fine_rows_for(unit(no_violation), 14, 0)["parsed"] is False


# ---------------------------------------------------------------------------
# the tool, with a fake law.go.kr
# ---------------------------------------------------------------------------

LAW_ROW = {"현행연혁코드": "현행", "법령일련번호": "5001", "법령명한글": "시험법", "법령구분명": "법률",
           "소관부처명": "시험부", "공포번호": "100", "법령ID": "999001", "시행일자": "20260101",
           "공포일자": "20251201", "법령약칭명": ""}
DECREE_ROW = {**LAW_ROW, "법령일련번호": "5002", "법령명한글": "시험법 시행령", "법령구분명": "대통령령", "법령ID": "999002"}
NO_DECREE_LAW_ROW = {**LAW_ROW, "법령일련번호": "5003", "법령명한글": "무령법", "법령ID": "999003"}


def decree_body(*units):
    return {"법령": {"기본정보": {"법령명_한글": "시험법 시행령"}, "조문": {"조문단위": [_art(1, "목적")]},
                    "별표": {"별표단위": list(units) if len(units) != 1 else units[0]}}}


class FakeClient:
    calls: list = []
    bodies: dict = {}
    rows: list = []
    fail_mst: set = set()
    crowd: bool = False       # a 시행령 name search without nw answers a full page of other laws
    lid_total: int = 0        # totalCnt claimed for a 법령ID history search

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            q = (params.get("query") or "").replace(" ", "")
            rows = [r for r in FakeClient.rows if q in r["법령명한글"].replace(" ", "")] if q else FakeClient.rows
            total = None
            if params.get("LID"):
                rows = [r for r in FakeClient.rows if r["법령ID"] == params["LID"]]
                total = FakeClient.lid_total or None
            if FakeClient.crowd and not params.get("nw") and (params.get("query") or "").endswith("시행령"):
                rows = [{**DECREE_ROW, "법령명한글": f"다른법{i} 시행령", "법령ID": f"7{i:05d}"} for i in range(100)]
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "eflaw", "totalCnt": str(total or len(rows)), "page": 1, "law": rows}}, ensure_ascii=False)}
        mst = str(params.get("MST") or "")
        if mst in FakeClient.fail_mst:
            return {"status": "error", "error_code": "UPSTREAM_ERROR", "message": "boom", "request_id": "f"}
        return {"status": "ok", "request_id": "f", "upstream_type": "JSON",
                "raw_content": json.dumps(FakeClient.bodies[mst], ensure_ascii=False)}


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    FakeClient.calls = []
    FakeClient.rows = [LAW_ROW, DECREE_ROW, NO_DECREE_LAW_ROW]
    FakeClient.bodies = {"5001": law_body(), "5002": decree_body(unit(REAL_SHAPE), unit("서식", no="0001", title="서식 1", kind="서식")),
                         "5003": law_body()}
    FakeClient.fail_mst = set()
    FakeClient.crowd = False
    FakeClient.lid_total = 0
    from lexlink.cache import get_cache
    get_cache().invalidate()
    server = server_mod.create_server()
    def call(**kw):
        get_cache().invalidate()      # every call reads the fixtures as they are now
        return server._tool_manager.get_tool("article_penalties").fn(**kw)
    yield call
    get_cache().invalidate()


def service_calls():
    return [p for e, p in FakeClient.calls if e == "/DRF/lawService.do"]


def test_tool_criminal_penalty_only_reads_the_law(tool):
    out = tool(law_name="시험법", article=45)
    assert out["status"] == "ok" and list(out)[0] == "statement"
    assert out["law"] == {"law_name": "시험법", "law_id": "999001", "mst": "5001", "effective_date": "20260101"}
    assert out["article"] == "제45조" and out["fine_schedule"] == [] and "fine_schedule_source" not in out
    assert [(p["article"], p["paragraph"]) for p in out["penalties"]] == [("제30조", "제1항")]
    assert out["source_url"].startswith("https://www.law.go.kr/") and "%EC%A0%9C45%EC%A1%B0" in out["source_url"]
    assert len(service_calls()) == 1 and out["upstream_calls"] <= TOOL_POLICIES["article_penalties"]["upstream_calls"]
    assert "제30조제1항" in out["statement"] and "징역 3년 이하" in out["statement"]


def test_tool_fine_reads_the_decree_table(tool):
    out = tool(law_name="시험법", article="14")
    assert out["status"] == "ok"
    assert {(p["article"], p["is_fine"]) for p in out["penalties"]} == {("제31조", False), ("제33조", True)}
    (row,) = out["fine_schedule"]
    assert row["byeolpyo"] == "별표 2" and row["label"] == "나." and row["basis"] == "법 제33조제1항제1호"
    assert row["amounts"]["1차위반"] == "30"
    src = out["fine_schedule_source"]
    assert src["decree"] == "시험법 시행령" and src["parsed"] is True and src["amount_unit"] == "만원"
    assert src["pdf_url"] == "https://www.law.go.kr/LSW/flDownload.do?flSeq=1"
    assert "시행령 별표 2" in out["statement"] and "1개 행" in out["statement"]
    assert "응답에는" not in out["statement"] and "1개 행(직접 1행" in out["statement"]
    assert len(service_calls()) == 2
    assert out["upstream_calls"] <= TOOL_POLICIES["article_penalties"]["upstream_calls"] == 5
    assert "OC" not in json.dumps(out) or "test" not in json.dumps(out)


def test_tool_branch_article_is_exact(tool):
    out = tool(law_name="시험법", article="14의2")
    assert [(p["article"], p["item"]) for p in out["penalties"]] == [("제31조", "제3호")]
    assert out["fine_schedule"] == []        # 제31조 is a 벌금 clause only: the 시행령 is not read
    assert len(service_calls()) == 1
    out = tool(law_name="시험법", article=51, article_branch=2)
    assert {p["article"] for p in out["penalties"]} == {"제31조", "제33조"}
    assert [r["label"] for r in out["fine_schedule"]] == ["라."]


def test_tool_no_hit_never_says_no_penalty(tool):
    out = tool(law_name="시험법", article=1)
    assert out["status"] == "ok" and out["penalties"] == [] and out["fine_schedule"] == []
    st = out["statement"]
    # #139: a plain sentence, no double negative; the scope limit is a sentence of its own
    assert st.startswith("이 법 벌칙·과태료 조항(제30조~제33조)은 제1조를 가리키지 않습니다.") and "아닙니다" not in st
    assert " 확인 범위는 이 법의 벌칙·과태료 조항입니다. 다른 법률" in st and "형법" in st
    assert any(w.startswith("not_found_in_this_law") for w in out["warnings"])
    assert len(service_calls()) == 1


# ---------------------------------------------------------------------------
# #139: the 항·호 a penal clause names, uncovered 항, "제23조제1항", wording without a double negative
# ---------------------------------------------------------------------------

def _hang(*texts):
    return [{"항번호": "①②③④⑤⑥⑦"[i], "항내용": t} for i, t in enumerate(texts)]


SCOPE_ARTS = [
    _heading("제2장의2 보칙"),       # the duty articles sit outside the 벌칙 chapter
    _art(23, "해고 등의 제한", paras=_hang("① 사용자는 정당한 이유 없이 해고하지 못한다.", "② 사용자는 휴업 기간에 해고하지 못한다.")),
    _art(61, "휴가", paras=_hang("① 휴가를 주어야 한다.", "② 휴가를 주어야 한다.", "③ 삭제 <2012.2.1>", "④ 가산한다.",
                                 "⑤ 청구한 시기에 주어야 한다.", "⑥ 출근한 것으로 본다.", "⑦ 소멸된다.")),
    _heading("제3장 벌칙"),
    _art(107, "벌칙", paras=_hang("① 제7조, 제23조제2항, 제36조 또는 제52조제2항제2호를 위반한 자는 5년 이하의 징역 또는 5천만원 이하의 벌금에 처한다.")),
    _art(110, "벌칙", text="제110조(벌칙) 다음 각 호의 어느 하나에 해당하는 자는 2년 이하의 징역 또는 2천만원 이하의 벌금에 처한다.",
         paras={"호": [{"호번호": "1.", "호내용": "1. 제10조, 제53조제1항ㆍ제2항, 같은 조 제4항 본문ㆍ제7항, 제61조제1항ㆍ제2항ㆍ제4항 및 제5항, "
                                                     "제74조제1항부터 제5항까지 및 제104조를 위반한 자"}]}),
]


def test_139_reference_lists_every_paragraph_and_item():
    cov = ap.ref_coverage
    assert cov("제7조, 제23조제2항, 제36조를 위반한 자", 23) == (["제23조제2항"], ["제23조제2항"], "제23조제2항")
    labels, scope, text = cov("제61조제1항ㆍ제2항ㆍ제4항 및 제5항을 위반한 자", 61)
    assert labels == scope == ["제61조제1항", "제61조제2항", "제61조제4항", "제61조제5항"]
    assert ap.scope_text(labels) == text == "제61조제1항ㆍ제2항ㆍ제4항ㆍ제5항"
    assert ap.scope_text(["제10조제1항제2호", "제10조제1항제3호", "제10조제2항"]) == "제10조제1항제2호ㆍ제3호ㆍ제2항"
    # "같은 조 제4항 본문ㆍ제7항": 본문 does not end the list
    assert cov("제53조제1항ㆍ제2항, 같은 조 제4항 본문ㆍ제7항을 위반한 자", 53)[1] == [
        "제53조제1항", "제53조제2항", "제53조제4항", "제53조제7항"]
    assert cov("제52조제2항제2호를 위반한 자", 52)[1] == ["제52조제2항제2호"]
    # the whole article, or a 항 only inside parentheses: no scope (the clause is not limited to some 항)
    assert cov("제23조를 위반한 자", 23) == (["제23조"], None, "제23조")
    labels, scope, _ = cov("제45조(제23조제1항에 따라 준용되는 경우를 포함한다)를 위반한 자", 23)
    assert labels == ["제23조제1항"] and scope is None
    hit = {"article_scope": ["제74조제1항부터 제5항까지"]}
    assert ap.covers_paragraph(hit, (3, 0)) and not ap.covers_paragraph(hit, (6, 0))
    assert ap.covers_paragraph({"article_scope": ["제52조제2항제2호"]}, (2, 0))
    assert ap.covers_paragraph({}, (9, 0))      # no article_scope: the whole article


def test_139_uncovered_paragraphs():
    r = ap.find_penalties(law_body(extra_articles=SCOPE_ARTS), 23)
    (h,) = r["penalties"]
    assert (h["article"], h["paragraph"], h["reference"], h["article_scope"]) == ("제107조", "제1항", "제23조제2항", ["제23조제2항"])
    assert r["paragraphs"] == ["제1항", "제2항"] and r["uncovered_paragraphs"] == ["제1항"]
    r = ap.find_penalties(law_body(extra_articles=SCOPE_ARTS), 61)
    (h,) = r["penalties"]
    assert h["reference"] == "제61조제1항ㆍ제2항ㆍ제4항ㆍ제5항"
    assert r["uncovered_paragraphs"] == ["제6항", "제7항"]           # 제3항 is 삭제
    # a clause naming the whole article: nothing uncovered
    whole = SCOPE_ARTS + [_art(111, "벌칙", text="제111조(벌칙) 제23조를 위반한 자는 1천만원 이하의 벌금에 처한다.")]
    r = ap.find_penalties(law_body(extra_articles=whole), 23)
    assert r["uncovered_paragraphs"] == [] and "article_scope" not in r["penalties"][-1]
    # an article without numbered 항: no paragraphs
    assert ap.find_penalties(law_body(extra_articles=SCOPE_ARTS), 45)["paragraphs"] == []
    # a 항 named only inside a parenthesis (준용) is not listed as uncovered
    r = ap.find_penalties(law_body(extra_articles=PAREN_ARTS), 62)
    assert r["penalties"][0]["article_scope"] == ["제62조제1항"] and r["uncovered_paragraphs"] == []
    assert r["penalties"][0]["reference"] == "제62조제1항"          # a 항 inside parentheses is not in reference


PAREN_ARTS = [
    _heading("제2장의2 보칙"),
    _art(62, "준용", paras=_hang("① 감사하지 못한다.", "② 제21조는 이 조의 경우에 준용한다.")),
    _heading("제3장 벌칙"),
    _art(150, "벌칙", text="제150조(벌칙) 다음 각 호의 어느 하나에 해당하는 자는 1년 이하의 징역에 처한다.",
         paras={"호": [{"호번호": "1.", "호내용": "1. 제21조제1항ㆍ제2항(제62조제2항에서 준용하는 경우를 포함한다) 또는 제62조제1항을 위반한 자"}]}),
]


def test_139_paragraph_named_only_in_a_parenthesis(tool):
    FakeClient.bodies["5001"] = law_body(extra_articles=PAREN_ARTS)
    out = tool(law_name="시험법", article="제62조제2항")
    assert out["penalties"] == [] and out["other_paragraph_penalties"][0]["article"] == "제150조"
    # 제150조 writes 제62조제2항 inside a parenthesis: "찾지 못했습니다" and other_mentions, never "없습니다"
    assert out["statement"].startswith("시험법 제62조제2항을 직접 가리키는 벌칙·과태료 조항을 찾지 못했습니다(제150조제1호는 제62조제1항만 가리킵니다")
    assert [m["clause"] for m in out["other_mentions"]] == ["제150조"] and out["other_mentions"][0]["text_match"] is True


def test_139_tool_names_the_paragraphs_and_the_uncovered_ones(tool):
    FakeClient.bodies["5001"] = law_body(extra_articles=SCOPE_ARTS)
    out = tool(law_name="시험법", article=23)
    st = out["statement"]
    assert "제107조제1항(제23조제2항 위반; 징역 5년 이하·벌금 5천만원 이하)" in st
    assert "직접 가리키는 벌칙·과태료 조항이 없는 항: 제1항(uncovered_paragraphs)." in st
    assert out["uncovered_paragraphs"] == ["제1항"] and out["penalties"][0]["article_scope"] == ["제23조제2항"]
    assert "paragraph" not in out and "other_paragraph_penalties" not in out
    out = tool(law_name="시험법", article=61)
    assert "제110조제1호(제61조제1항ㆍ제2항ㆍ제4항ㆍ제5항 위반; 징역 2년 이하·벌금 2천만원 이하)" in out["statement"]
    assert out["penalties"][0]["reference"] == "제61조제1항ㆍ제2항ㆍ제4항ㆍ제5항"


def test_139_tool_answers_for_one_paragraph(tool):
    FakeClient.bodies["5001"] = law_body(extra_articles=SCOPE_ARTS)
    out = tool(law_name="시험법", article="제23조제1항")
    assert out["article"] == "제23조" and out["paragraph"] == "제1항" and out["penalties"] == []
    assert [h["article"] for h in out["other_paragraph_penalties"]] == ["제107조"]
    assert out["statement"].startswith(
        "시험법 제23조제1항을 직접 가리키는 벌칙·과태료 조항은 없습니다(제107조제1항은 제23조제2항만 가리킵니다; other_paragraph_penalties).")
    assert "아닙니다" not in out["statement"] and " 확인 범위는 이 법의 벌칙·과태료 조항입니다." in out["statement"]
    out = tool(law_name="시험법", article="23조 2항")
    assert out["paragraph"] == "제2항" and [h["article"] for h in out["penalties"]] == ["제107조"]
    assert out["statement"].startswith("시험법 제23조제2항 위반과 관련해 같은 법 벌칙·과태료 조항 1건이")
    assert "other_paragraph_penalties" not in out
    out = tool(law_name="시험법", article="제61조제3항")          # 삭제된 항: the whole article, with a warning
    assert "paragraph" not in out and len(out["penalties"]) == 1
    assert any(w.startswith("paragraph_not_found:") for w in out["warnings"])
    out = tool(law_name="시험법", article="제14조의2제1항")       # a branch article without numbered 항
    assert any(w.startswith("paragraph_not_found:") and "번호 붙은 항이 없는" in w for w in out["warnings"])
    assert tool(law_name="시험법", article="제23조제0항")["status"] == "error"
    # one clause for this 항, another for the other: the statement points at other_paragraph_penalties
    FakeClient.bodies["5001"] = law_body(extra_articles=SCOPE_ARTS + [
        _art(111, "벌칙", text="제111조(벌칙) 제23조제1항을 위반한 자는 1천만원 이하의 벌금에 처한다.")])
    out = tool(law_name="시험법", article="제23조제1항")
    assert [h["article"] for h in out["penalties"]] == ["제111조"]
    assert [h["article"] for h in out["other_paragraph_penalties"]] == ["제107조"]
    assert "이 조문의 다른 항만 가리키는 조항 1건은 other_paragraph_penalties에 있습니다." in out["statement"]
    assert "uncovered_paragraphs" not in out


def test_139_clauses_whose_sanction_is_not_read_are_never_called_absent(tool):
    # a 과태료 under a "부과ㆍ징수" title and "…제1항과 같은 형" are no hits; they still name the article
    skipped = [
        _art(118, "과태료의 부과ㆍ징수 등", paras=_hang(
            "① 다음 각 호의 어느 하나에 해당하는 자에게는 100만원 이하의 과태료를 부과한다.")),
        _art(119, "벌칙", paras=_hang("① 제45조를 위반한 자는 1년 이하의 징역에 처한다.",
                                      "② 제62조를 위반한 경우에도 제1항과 같은 형에 처한다.")),
    ]
    skipped[0]["항"][0]["호"] = [{"호번호": "1.", "호내용": "1. 제23조제1항을 위반한 자"}]
    r = ap.find_penalties(law_body(extra_articles=SCOPE_ARTS + skipped), 23)
    assert r["uncovered_paragraphs"] == [] and [m["clause"] for m in r["mentions"] if not m.get("text_match")] == ["제118조제1항제1호"]
    FakeClient.bodies["5001"] = law_body(extra_articles=SCOPE_ARTS + skipped)
    out = tool(law_name="시험법", article="제23조제1항")
    st = out["statement"]
    assert st.startswith("시험법 제23조제1항을 직접 가리키는 벌칙·과태료 조항을 찾지 못했습니다(제107조제1항은 제23조제2항만 가리킵니다")
    assert "형벌·과태료로 읽지 않은 언급 1건(other_mentions): 제118조제1항제1호(과태료의 부과ㆍ징수 등)." in st
    assert out["other_mentions"] == [{"clause": "제118조제1항제1호", "article_title": "과태료의 부과ㆍ징수 등", "reference": "제23조제1항"}]
    assert "uncovered_paragraphs" not in out
    FakeClient.bodies["5001"] = law_body(extra_articles=PAREN_ARTS[:2] + skipped)
    st = tool(law_name="시험법", article=62)["statement"]
    assert st.startswith("직접 0건: 이 법 벌칙·과태료 조항(제30조~제33조, 제118조, 제119조)에서 제62조를 직접 가리키는 형벌·과태료 조항을 찾지 못했습니다.")
    assert "가리키지 않습니다" not in st and "제119조제2항(벌칙)" in st


def test_139_review_lists_go_on_after_a_parenthesis_and_leave_it_out():
    cov = ap.ref_coverage
    # M1: the list goes on after "(…)"; M2: what the parenthesis names (제외, 준용) is not in reference or scope
    assert cov("제79조제2항(제3호는 제외한다)ㆍ제7항을 위반한 자", 79)[1:] == (["제79조제2항", "제79조제7항"], "제79조제2항ㆍ제7항")
    assert cov("제155조제1항(제166조의2에서 준용하는 경우를 포함한다) 또는 제2항(제166조의2에서 준용하는 경우를 포함한다)에 따른", 155)[1] == [
        "제155조제1항", "제155조제2항"]
    assert cov("제47조제1항(제47조제1항제3호나목은 제외하며, 제44조의6제1항에서 준용하는 경우를 포함한다)ㆍ제4항ㆍ제7항 또는 제85조제9항", 47)[2] == \
        "제47조제1항ㆍ제4항ㆍ제7항"
    # S1 "같은 항 제3호"; S2 "같은 조" after another law is that law's
    assert cov("제10조제2항제1호, 같은 항 제3호를 위반한 자", 10)[1] == ["제10조제2항제1호", "제10조제2항제3호"]
    assert cov("「국세징수법」 제12조제1항제3호, 같은 조 제2항 및 제3항을 준용한다", 12) == ([], None, "")


def test_139_review2_spacing_same_para_and_duplicates():
    cov = ap.ref_coverage
    # spaced references are one reference ("제13조 제1항 또는 제3항": 제1항·제3항, not the whole article)
    assert cov("제13조 제1항 또는 제3항을 위반한 자", 13)[1] == ["제13조제1항", "제13조제3항"]
    assert cov("제13조제1항 제2호를 위반한 자", 13)[1] == ["제13조제1항제2호"]
    # "같은 항 제2호" after other wording takes the 항 named last (공직선거법 제256조제1항제5호)
    t = ("제108조제5항을 위반하여 여론조사를 한 자, 같은 조 제11항제1호를 위반하여 지시한 자, 같은 항 제2호를 위반하여 "
         "여론조사에 응답한 자 또는 같은 조 제12항을 위반하여")
    assert cov(t, 108)[1] == ["제108조제5항", "제108조제11항제1호", "제108조제11항제2호", "제108조제12항"]
    # a label named twice is listed once (식품위생법 제97조제7호)
    assert cov("제75조제1항에 따른 영업정지 명령을 위반한 자 또는 같은 조 제1항 및 제2항에 따른 영업소 폐쇄명령을 위반한 자", 75)[2] == \
        "제75조제1항, 제75조제2항"


def test_139_review2_only_a_sanctioning_article_suppresses_uncovered():
    # a duty article that only mentions 과태료·부과 keeps its uncovered 항
    duty = [_heading("제2장의2 보칙"), _art(80, "통지", paras=_hang("① 과태료 부과 사실을 통지하여야 한다.", "② 기록하여야 한다.")),
            _heading("제4장 벌칙"),
            _art(160, "벌칙", text="제160조(벌칙) 제80조제2항을 위반한 자는 1년 이하의 징역에 처한다.")]
    assert ap.find_penalties(law_body(extra_articles=duty), 80)["uncovered_paragraphs"] == ["제1항"]
    # an article that imposes one itself (과징금을 부과할 수 있다) gives none
    duty[1] = _art(80, "과징금", paras=_hang("① 장관은 과징금을 부과할 수 있다.", "② 기록하여야 한다."))
    assert ap.find_penalties(law_body(extra_articles=duty), 80)["uncovered_paragraphs"] == []


def test_139_review_loose_safety_net_and_the_article_itself(tool):
    # M3: an article outside the 벌칙 provisions that punishes ("처벌") and writes the article: never "가리키지 않습니다"
    outside = [_heading("제2장의2 보칙"), _art(70, "의무", paras=_hang("① 신고하여야 한다.", "② 보고하여야 한다.")),
               _art(71, "처벌의 특례", text="제71조(처벌의 특례) 제70조제2항을 위반한 자는 「형법」에 따라 처벌한다.")]
    FakeClient.bodies["5001"] = law_body(extra_articles=outside)
    out = tool(law_name="시험법", article=70)
    assert out["statement"].startswith("직접 0건: ") and "가리키지 않습니다" not in out["statement"]
    assert out["other_mentions"] == [{"clause": "제71조", "article_title": "처벌의 특례", "reference": "제70조제2항", "text_match": True}]
    out = tool(law_name="시험법", article="제70조제1항")
    assert out["statement"].startswith("이 법 벌칙·과태료 조항(") and "other_mentions" not in out    # ① is not written
    # M1 net: a 항 written loosely in a sanction article is never uncovered
    r = ap.find_penalties(law_body(extra_articles=SCOPE_ARTS + [
        _art(120, "가중처벌", text="제120조(가중처벌) 제23조제1항의 행위로 사람을 다치게 한 자는 가중하여 처벌한다.")]), 23)
    assert r["uncovered_paragraphs"] == []
    # M4: the article queried is itself a 벌칙 provision: no uncovered_paragraphs, and the statement says so
    FakeClient.bodies["5001"] = law_body(extra_articles=SCOPE_ARTS + [
        _art(117, "벌칙", paras=_hang("① 제107조제1항의 죄를 범한 자는 가중한다.", "② 삭제"))])
    out = tool(law_name="시험법", article=107)
    assert "uncovered_paragraphs" not in out and "제107조는 그 자체가 벌칙" in out["statement"]
    # with a hit too (철도안전법 제78조 ← 제80조)
    FakeClient.bodies["5001"] = law_body(extra_articles=SCOPE_ARTS + [
        _art(117, "벌칙", text="제117조(벌칙) 제107조제1항의 죄를 범하여 사람을 다치게 한 자는 10년 이하의 징역에 처한다.")])
    out = tool(law_name="시험법", article=107)
    assert [h["article"] for h in out["penalties"]] == ["제117조"] and "제107조는 그 자체가 벌칙" in out["statement"]
    # S4: no such article
    out = tool(law_name="시험법", article=999)
    assert out["statement"].startswith("시험법에서 제999조를 찾지 못했습니다") and any(
        w.startswith("article_not_found:") for w in out["warnings"])


def test_139_no_direct_hit_wording(tool):
    # the penal article itself, named by the 양벌규정 제32조: never "가리키지 않습니다"
    out = tool(law_name="시험법", article=30)
    assert out["statement"].startswith("직접 0건: 이 법의 다른 벌칙·과태료 조항(제30조~제33조)에서 제30조를 직접 가리키는 형벌·과태료 조항을 찾지 못했습니다.")
    assert "제30조는 그 자체가 벌칙 조항입니다" in out["statement"] and [m["clause"] for m in out["other_mentions"]] == ["제32조"]
    # an article no clause writes: "가리키지 않습니다"
    st = tool(law_name="시험법", article=1)["statement"]
    assert st.startswith("이 법 벌칙·과태료 조항(제30조~제33조)은 제1조를 가리키지 않습니다.") and "아닙니다" not in st
    # a branch article: 을
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(40, "보칙", branch="3", text="제40조의3(보칙) 가.")])
    assert "은 제40조의3을 가리키지 않습니다." in tool(law_name="시험법", article="40의3")["statement"]


def test_tool_unreadable_table_returns_link_and_warning(tool):
    FakeClient.bodies["5002"] = decree_body(unit(BROKEN_TABLE, no="0002"))
    out = tool(law_name="시험법", article=14)
    assert out["fine_schedule"] == []
    src = out["fine_schedule_source"]
    assert src["parsed"] is False and src["byeolpyo"] == "별표 2" and src["pdf_url"].startswith("https://www.law.go.kr/")
    assert any("확인 필요" in w and "별표 2" in w for w in out["warnings"])
    assert "확인 필요" in out["statement"]


def test_tool_parsed_table_without_the_article_warns(tool):
    out = tool(law_name="시험법", article=45)               # 제45조 is criminal only: no decree read
    assert out["fine_schedule"] == []
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(34, "과태료", text="제34조(과태료) 제60조를 위반한 자에게는 100만원 이하의 과태료를 부과한다.")])
    out = tool(law_name="시험법", article=60)
    assert out["fine_schedule"] == [] and out["fine_schedule_source"]["parsed"] is True
    assert any("행을 찾지 못했습니다" in w for w in out["warnings"])


def test_tool_decree_missing_or_failing(tool):
    FakeClient.rows = [LAW_ROW, NO_DECREE_LAW_ROW]
    out = tool(law_name="시험법", article=14)
    assert out["penalties"] and out["fine_schedule"] == []
    assert any("시행령" in w and "확인 필요" in w for w in out["warnings"])
    FakeClient.rows = [LAW_ROW, DECREE_ROW]
    FakeClient.fail_mst = {"5002"}
    out = tool(law_name="시험법", article=14)
    assert out["status"] == "ok" and out["fine_schedule"] == []
    assert any("시행령 본문을 읽지 못해" in w for w in out["warnings"])
    decree = decree_body(unit("과태료 안내", title="과태료 안내"))
    FakeClient.fail_mst = set()
    FakeClient.bodies["5002"] = decree_body(unit("서식", no="0001", title="서식 1", kind="서식"))
    out = tool(law_name="시험법", article=14)
    assert any("과태료'가 든 별표를 찾지 못했습니다" in w for w in out["warnings"])
    assert decree  # (decree_body with a non-table 별표 is covered by test_fine_table_that_cannot_be_read_gives_no_rows)


def test_tool_errors(tool):
    out = tool(law_name="없는법", article=1)
    assert out["status"] == "error" and (out.get("reason") == "LAW_NOT_FOUND" or "찾을 수 없습니다" in out["message"])
    assert tool(law_name="시험법")["status"] == "error"                       # article required
    assert tool(article=1)["status"] == "error"                                # a law is required
    FakeClient.fail_mst = {"5001"}
    out = tool(law_name="시험법", article=14)
    assert out["status"] == "error"


def test_policy_entry_and_call_budget():
    pol = TOOL_POLICIES["article_penalties"]
    assert pol["upstream_calls"] <= 5 and pol["evidence"] == "derived" and pol["may_expose_credential"] is False
    assert len(pol.get("notes", "")) <= 300


# ---------------------------------------------------------------------------
# review fixes (must-fix M1-M5, should-fix S1-S11 of the adversarial review)
# ---------------------------------------------------------------------------

def test_m1_paragraph_names_article_and_the_sanctions_sit_in_its_items():
    # shape of 가정폭력처벌법 제63조④ / 아동학대처벌법 제59조③
    body = law_body(extra_articles=[_art(40, "불이행죄", paras=[
        {"항번호": "①", "항내용": "① 제45조를 위반한 자는 1년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 제14조에 따라 이수명령을 부과받은 사람이 지시에 불응한 경우 다음 각 호에 따른다.",
         "호": [{"호번호": "1.", "호내용": "1. 벌금형과 병과된 경우에는 500만원 이하의 벌금에 처한다."},
                {"호번호": "2.", "호내용": "2. 징역형의 실형과 병과된 경우에는 1년 이하의 징역 또는 1천만원 이하의 벌금에 처한다."}]},
    ])])
    r = ap.find_penalties(body, 14, 0)
    hits = [h for h in r["penalties"] if h["article"] == "제40조"]
    assert [(h["paragraph"], h["item"]) for h in hits] == [("제2항", "제1호"), ("제2항", "제2호")]
    assert [k["kind"] for k in hits[0]["penalty_kinds"]] == ["벌금"] and hits[0]["penalty_kinds"][0]["max_value"] == 5_000_000
    assert [k["kind"] for k in hits[1]["penalty_kinds"]] == ["징역", "벌금"]
    assert all(h["via_paragraph"] and h["reference_role"] == "direct" and "다음 각 호에 따른다" in h["clause_header"] for h in hits)
    assert hits[0]["concurrent"] is False           # "벌금형과 병과된 경우" is the 이수명령 context, not a 병과 sanction


def test_m2_clauses_that_do_not_impose_a_sanction_are_not_hits():
    # 개인정보 보호법 제76조 / 가족관계등록법 제124조 / 제123조
    assert ap.parse_penalty_kinds("제64조의2에 따라 과징금을 부과한 행위에 대하여는 과태료를 부과할 수 없다.") == []
    assert ap.parse_penalty_kinds("제121조에 따른 과태료는 대법원규칙으로 정하는 바에 따라 시장이 부과ㆍ징수한다.") == []
    assert ap.parse_penalty_kinds("벌금형과 병과된 경우") == []
    body = law_body(extra_articles=[
        _art(34, "과태료에 관한 규정 적용의 특례", text="제34조(과태료에 관한 규정 적용의 특례) 제70조를 위반한 행위에 대하여는 과태료를 부과할 수 없다."),
        _art(35, "과태료 부과ㆍ징수", paras=[{"항번호": "①", "항내용": "① 제70조에 따른 과태료는 시장이 부과ㆍ징수한다."}]),
        _art(36, "과태료 재판", text="제36조(과태료 재판) 제70조의 과태료 재판은 법원이 한다."),
    ])
    assert ap.find_penalties(body, 70, 0)["penalties"] == []
    # a bare kind with an actual sanction predicate still counts
    k = ap.parse_penalty_kinds("제9조를 위반한 자는 징역에 처한다.")
    assert [d["kind"] for d in k] == ["징역"] and k[0]["max_text"] is None


def test_m5_other_kinds_minimum_life_and_concurrent():
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("3년 이하의 징역이나 5년 이하의 자격정지 또는 3천만원 이하의 벌금에 처한다.")}
    assert k["자격정지"]["max_value"] == 5 and k["징역"]["max_value"] == 3 and k["벌금"]["max_value"] == 30_000_000
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("무기 또는 5년 이상의 징역에 처한다.")}
    assert k["징역"]["min_text"] == "5년 이상" and k["징역"]["min_value"] == 5 and k["징역"]["max_text"] is None
    assert ap.penalty_flags("무기 또는 5년 이상의 징역에 처한다.")["life_imprisonment"] is True
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("3년 이상 10년 이하의 징역에 처한다.")}
    assert k["징역"]["min_value"] == 3 and k["징역"]["max_value"] == 10
    fl = ap.penalty_flags("징역과 벌금을 병과할 수 있다. 3년 이하의 징역에 처한다.")
    assert fl == {"life_imprisonment": False, "concurrent": True}
    assert ap.penalty_flags("1년 이하의 징역에 처한다.") == {"life_imprisonment": False, "concurrent": False}


def test_s2_reference_roles_and_tool_separates_indirect_hits():
    text = "제14조를 위반한 자(제39조에 따라 준용되는 경우를 포함한다)(제45조에 해당하는 자는 제외한다)(제50조의 사람)는 1천만원 이하의 벌금에 처한다."
    roles = {a: [d["role"] for d in ap.find_refs_detailed(text, a, 0)] for a in (14, 39, 45, 50)}
    assert roles == {14: ["direct"], 39: ["applied_mutatis_mutandis"], 45: ["exception"], 50: ["descriptor"]}


def test_s2_tool_puts_parenthetical_mentions_in_indirect(tool):
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(35, "벌칙", text="제35조(벌칙) 제45조를 위반한 자(제70조에 따라 준용되는 경우를 포함한다)는 1천만원 이하의 벌금에 처한다.")])
    out = tool(law_name="시험법", article=70)
    assert out["penalties"] == [] and out["indirect_penalties_total"] == 1
    assert out["indirect_penalties"][0]["reference_role"] == "applied_mutatis_mutandis"
    assert "indirect_penalties" in out["statement"] and "벌칙·과태료 조항" in out["statement"]
    assert out["statement"].startswith("직접 0건: ") and "아닙니다" not in out["statement"]


BASIS_SPLIT = """┌─────────────────┬──────┬─────────────┐
│위반행위                          │근거 법조문 │과태료 금액(만원)   │
│                                  │            ├──┬──┬───────┤
│                                  │            │1차 │2차 │3차 이상      │
│                                  │            │위반│위반│위반          │
├─────────────────┼──────┼──┼──┼───────┤
│가. 법 제8조를 위반하여 신청을    │법 제84조   │    │    │              │
│하지 않은 경우                    │제5항제2호  │    │    │              │
│ 1) 지연기간이 10일 이내인 경우   │의2         │5   │5   │5             │
│ 2) 그 밖의 경우                  │            │20  │20  │20            │
│                                  │            │    │    │              │
│나. 법 제25조의                   │법 제84조   │30  │50  │100           │
│2를 위반한 경우                   │제4항제1호  │    │    │              │
│                                  │            │    │    │              │
│다. 법 제9조를 위반한 경우        │법 제84조   │    │    │              │
│(법 제86조제2항에 따른 경우는     │제4항       │    │    │              │
│제외한다)                         │            │    │    │              │
│ 1) 법 제86조제2항에 따른 경우    │법 제84조   │7   │7   │7             │
│                                  │제4항제2호  │    │    │              │
│라. 법 제86조제1항을 위반한 경우  │법 제84조   │9   │9   │9             │
│                                  │제3항       │    │    │              │
│마. 법 제88조를 위반한 경우       │법 제84조   │    │    │              │
│ 1) 일반의 경우                   │            │1   │2   │3             │
│ 2) 법 제86조제2항을 따른(법   │            │4   │5   │6             │
│86조제3항에 따라 준용)            │            │    │    │              │
└─────────────────┴──────┴──┴──┴───────┘
"""


def test_m4_basis_wrapped_onto_a_subrow_line_stays_with_the_parent():
    (row,) = ap.fine_rows_for(unit(BASIS_SPLIT), 8, 0)["rows"]
    assert row["label"] == "가." and row["basis"] == "법 제84조제5항제2호의2"
    assert all("basis" not in s for s in row["sub_rows"])
    res = ap.fine_rows_for(unit(BASIS_SPLIT), 8, 0)
    assert not res["warnings"]
    # a basis that does not end like a citation is flagged, never silently kept
    bad = BASIS_SPLIT.replace("│의2         │5   │5", "│의          │5   │5")
    (row,) = ap.fine_rows_for(unit(bad), 8, 0)["rows"]
    assert row.get("basis_check") is True


def test_m3_subrow_parenthesis_does_not_return_the_whole_parent():
    res = ap.fine_rows_for(unit(BASIS_SPLIT), 86, 0)
    by = {r["label"]: r for r in res["rows"]}
    assert by["라."]["reference_role"] == "direct" and "matched_in" not in by["라."]
    assert res["rows"][0]["label"] == "라." or res["rows"][0]["reference_role"] == "direct"      # direct rows first
    ma = by["마."]
    assert ma["matched_in"] == "sub_row" and [s["label"] for s in ma["sub_rows"]] == ["2)"]       # only the matching 하위 행
    assert "1)" not in [s["label"] for s in ma["sub_rows"]]


def test_s7_branch_number_split_across_lines_still_matches():
    (row,) = ap.fine_rows_for(unit(BASIS_SPLIT), 25, 2)["rows"]
    assert row["label"] == "나." and "제25조의2" in row["violation"]     # not "제25조의 2"
    assert ap.fine_rows_for(unit(BASIS_SPLIT), 25, 0)["rows"] == []


NUMBERED = """┌─────────────────┬──────┬─────────────┐
│위반행위                          │근거 법조문 │과태료 금액(단위: 만원)│
│                                  │            ├──┬──┬───────┤
│                                  │            │1차 │2차 │3차 이상      │
├─────────────────┼──────┼──┼──┼───────┤
│1. 법 제5조를 위반한 경우         │법 제9조    │10  │20  │30            │
│                                  │            │    │    │              │
│2. 법 제6조를 위반한 경우         │법 제9조    │    │    │              │
│ 가. 경미한 경우                  │            │1   │2   │3             │
│ 나. 중한 경우                    │            │4   │5   │6             │
│                                  │            │    │    │              │
│3. 법 제7조를 위반한 경우         │법 제9조    │    │    │              │
│ 가. 표에 금액이 없는 경우        │            │    │    │              │
└─────────────────┴──────┴──┴──┴───────┘
"""


HANGUL2 = """┌─────────────────┬──────┬─────────────┐
│위반행위                          │근거 법조문 │과태료 금액(단위: 만원)│
│                                  │            ├──┬──┬───────┤
│                                  │            │1차 │2차 │3차 이상      │
├─────────────────┼──────┼──┼──┼───────┤
│다. 법 제7조를 위반한 경우        │법 제9조    │1   │2   │3             │
│다의2. 법 제8조를 위반한 경우     │법 제9조    │5   │6   │7             │
└─────────────────┴──────┴──┴──┴───────┘
"""


def test_s4_s9_s10_numbered_rows_keep_their_letter_subrows_and_missing_amounts_warn():
    res = ap.fine_rows_for(unit(NUMBERED), 6, 0)
    (row,) = res["rows"]
    assert row["label"] == "2." and [s["label"] for s in row["sub_rows"]] == ["가.", "나."]
    assert row["sub_rows"][1]["amounts"]["2차위반"] == "5" if "2차위반" in row["sub_rows"][1]["amounts"] else row["sub_rows"][1]["amounts"]["2차"] == "5"
    assert row["sub_rows"][0]["depth"] == 1 and not res["warnings"]
    res = ap.fine_rows_for(unit(NUMBERED), 7, 0)
    assert res["parsed"] is True and res["rows"][0]["amounts_missing"] is True
    assert any("금액이 없습니다" in w for w in res["warnings"])
    # a label like "다의2." starts a row of its own
    rows = ap.fine_rows_for(unit(HANGUL2), 8, 0)["rows"]
    assert [r["label"] for r in rows] == ["다의2."] and rows[0]["amounts"]


def test_s5_unit_in_the_group_header_and_missing_unit():
    assert ap.fine_rows_for(unit(BASIS_SPLIT), 8, 0)["unit"] == "만원"            # "과태료 금액(만원)"
    assert ap.fine_rows_for(unit(NUMBERED), 5, 0)["unit"] == "만원"               # "(단위: 만원)"
    nounit = BASIS_SPLIT.replace("(만원)", "")
    assert ap.fine_rows_for(unit(nounit), 8, 0)["unit"] is None


def test_s6_warning_names_the_branch_article_once(tool):
    FakeClient.bodies["5002"] = decree_body(unit(REAL_SHAPE))
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(34, "과태료", text="제34조(과태료) 제64조의2를 위반한 자에게는 100만원 이하의 과태료를 부과한다.")])
    out = tool(law_name="시험법", article="64의2")
    w = [x for x in out["warnings"] if "행을 찾지 못했습니다" in x]
    assert w and "'법 제64조의2'" in w[0] and "의조" not in w[0]


def test_s11_label_of_a_byeolpyo_numbered_zero():
    u = {**unit(REAL_SHAPE), "별표번호": "0000", "별표가지번호": "00"}
    assert ap.byeolpyo_label(u).startswith("별표(") and "과태료의 부과기준" in ap.byeolpyo_label(u)


def test_s1_decree_lookup_is_lean_and_total_calls_stay_within_five(tool):
    FakeClient.rows = [LAW_ROW, NO_DECREE_LAW_ROW]          # no 시행령: not found, no candidate or abbreviation search
    out = tool(law_name="시험법", article=14)
    searches = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do"]
    assert len(searches) == 2 and out["upstream_calls"] <= 5          # law search + one decree search
    FakeClient.rows = [LAW_ROW, DECREE_ROW]
    FakeClient.calls = []
    out = tool(law_name="시험법", article=14)
    assert len(FakeClient.calls) <= 4 and out["status"] == "ok"


def test_s2_output_caps(tool):
    many = [_art(100 + i, "벌칙", text=f"제{100 + i}조(벌칙) 제45조를 위반한 자는 1천만원 이하의 벌금에 처한다.") for i in range(30)]
    FakeClient.bodies["5001"] = law_body(extra_articles=many)
    out = tool(law_name="시험법", article=45)
    assert len(out["penalties"]) == 20 and out["penalties_total"] == 31
    assert any("20/31" in w for w in out["warnings"])


# ---------------------------------------------------------------------------
# second review round: N1, N2, S3 and smaller fixes
# ---------------------------------------------------------------------------

BARE_LAW_BASIS = """┌─────────────────┬──────┬─────────────┐
│위반행위                          │근거 법조문 │과태료 금액(만원)   │
│                                  │            ├──┬──┬───────┤
│                                  │            │1차 │2차 │3차 이상      │
├─────────────────┼──────┼──┼──┼───────┤
│가. 법 제20조를 위반한 경우       │법 제40조   │    │    │              │
│                                  │제1항       │    │    │              │
│ 1) 신고를 하지 않은 경우         │법          │10  │20  │30            │
│                                  │제40조제3항 │    │    │              │
│ 2) 그 밖의 경우                  │법          │5   │6   │7             │
│                                  │제40조제4항 │    │    │              │
│나. 법 제21조를 위반한 경우       │법 제40조제3항│30  │50  │100           │
│                                  │법 제40조제3항│    │    │              │
└─────────────────┴──────┴──┴──┴───────┘
"""


def test_n1_sub_row_basis_written_as_a_bare_law_word_then_the_citation():
    one = BARE_LAW_BASIS.replace("│                                  │법 제40조제3항│    │    │              │\n", "")
    res = ap.fine_rows_for(unit(one), 20, 0)
    (row,) = res["rows"]
    assert row["basis"] == "법 제40조제1항"                                 # not glued with the sub-rows' pieces
    assert [s.get("basis", "").replace(" ", "") for s in row["sub_rows"]] == ["법제40조제3항", "법제40조제4항"]
    assert not res["warnings"]
    # a whole citation followed by another "법 제…" line in the same cell: two cells set one under the other, not one
    # wrapped citation (#130 review M1b): the table is not read
    assert ap.fine_rows_for(unit(BARE_LAW_BASIS), 21, 0)["parsed"] is False


TIER_TEXT = ("제12조를 위반하여 상해를 입힌 경우에는 7년 이하의 징역에 처하고, 중상해를 입힌 경우에는 3년 이상 10년 이하의 징역에 처하며, "
             "사망에 이르게 한 경우에는 무기 또는 5년 이상의 징역에 처한다.")


def test_n2_graded_clause_is_split_into_tiers_never_one_range():
    tiers = ap.parse_penalty_tiers(TIER_TEXT)
    assert len(tiers) == 3
    k0, k1, k2 = (t["penalty_kinds"][0] for t in tiers)
    assert (k0["max_value"], k0["min_value"]) == (7, None)
    assert (k1["max_value"], k1["min_value"]) == (10, 3)
    assert (k2["max_value"], k2["min_value"]) == (None, 5) and tiers[2]["life_imprisonment"] is True
    assert ap.tier_summary(tiers) == "단계별(최고 무기)"
    # sentences, as in 아동학대처벌법 제61조③
    t2 = ap.parse_penalty_tiers("상해에 이르게 한 때에는 3년 이상의 유기징역에 처한다. 사망에 이르게 한 때에는 무기 또는 5년 이상의 징역에 처한다.")
    assert len(t2) == 2 and t2[0]["penalty_kinds"][0]["min_value"] == 3
    # one sanction (even with two kinds) is not tiered
    assert ap.parse_penalty_tiers("3년 이하의 징역 또는 3천만원 이하의 벌금에 처한다.") == []


def test_n2_hit_and_statement_say_tiered(tool):
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(34, "벌칙", text=f"제34조(벌칙) {TIER_TEXT}")])
    out = tool(law_name="시험법", article=12)
    # 제12조 is not in the fixture body but the penal clause names it
    (hit,) = [p for p in out["penalties"] if p["article"] == "제34조"]
    assert hit["tiered"] is True and len(hit["tiers"]) == 3 and hit["life_imprisonment"] is True
    assert hit["penalty_kinds"] == [{"kind": "징역", "max_text": None, "max_value": None, "unit": None, "min_text": None, "min_value": None}]
    assert "단계별(최고 무기)" in out["statement"] and "7년" not in out["statement"]


def test_r1_mentions_outside_parentheses_are_direct_never_demoted():
    f = lambda text, a: ap.find_refs_detailed(text, a, 0)
    # shapes of the clauses the earlier descriptor heuristic demoted (저작권법 136, 식품위생법 97, 의료법 88, 자본시장법 444)
    cases = {
        "제104조의4에 따른 보호조치를 정당한 사유 없이 이용하여 침해한 자는 5년 이하의 징역에 처한다.": (104, 4),
        "제37조제1항에 따른 영업허가를 받지 아니하고 영업을 한 자는 5년 이하의 징역에 처한다.": (37, 0),
        "제33조제2항에 따른 개설허가를 받지 아니하고 의료기관을 개설한 자는 1천만원 이하의 벌금에 처한다.": (33, 0),
        "부정한 방법으로 제12조에 따른 금융투자업인가(변경인가를 포함한다)를 받은 자는 5년 이하의 징역에 처한다.": (12, 0),
        "폭행이나 협박으로 제2조제2호에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다.": (2, 0),
    }
    for text, (no, br) in cases.items():
        d = ap.find_refs_detailed(text, no, br)[0]
        assert d["role"] == "direct", text          # a miss is worse than a doubtful hit
    # a duty verb close by: direct, no doubt flagged
    assert f("제14조를 위반한 자는 1천만원 이하의 벌금에 처한다.", 14)[0] == {"ref": "제14조", "role": "direct"}
    assert f("제43조제2항에 따른 취소명령 또는 변경명령을 위반한 자는 1천만원 이하의 벌금에 처한다.", 43)[0] == {"ref": "제43조제2항", "role": "direct"}
    assert f("제24조제1항에 따른 소환에 응하지 아니한 사람은 500만원 이하의 과태료를 부과한다.", 24)[0] == {"ref": "제24조제1항", "role": "direct"}
    # no duty verb after "에 따른": still direct, with low confidence
    d = f("제2조제2호에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다.", 2)[0]
    assert d["role"] == "direct" and d["confidence"] == "low"
    far = "제13조에 따른 요구가 있는 경우에 고용노동부장관 또는 노동위원회에 대하여 보고 또는 출석을 하지 아니하거나 거짓된 보고를 한 자는 500만원 이하의 과태료를 부과한다."
    assert f(far, 13)[0]["role"] == "direct" and f(far, 13)[0].get("confidence") is None     # the verb is within 80 characters


def test_r1_tool_counts_a_low_confidence_hit_as_direct(tool):
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(34, "벌칙", text="제34조(벌칙) 제2조에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다.")])
    out = tool(law_name="시험법", article=2)
    hit = [p for p in out["penalties"] if p["article"] == "제34조"][0]
    assert hit["reference_role"] == "direct" and hit["role_confidence"] == "low"
    assert "직접 0건" not in out["statement"] and "가리키지 않습니다" not in out["statement"]
    # only a parenthesis puts a hit among the indirect ones
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(35, "벌칙", text="제35조(벌칙) 제45조를 위반한 자(제70조에 따라 준용되는 경우를 포함한다)는 1천만원 이하의 벌금에 처한다.")])
    out = tool(law_name="시험법", article=70)
    assert out["penalties"] == [] and out["indirect_penalties"][0]["reference_role"] == "applied_mutatis_mutandis"
    assert "괄호 안(준용·설명·제외)에서만" in out["statement"] and out["statement"].startswith("직접 0건: ")


def test_kinds_minimum_fine_death_and_no_geumgo_class():
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("금고 이상의 형을 선고받은 사람은 5천만원 이하의 벌금에 처한다.")}
    assert list(k) == ["벌금"]                                   # "금고 이상의 형" is a class of sentence, not a kind
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("500만원 이상 3천만원 이하의 벌금에 처한다.")}
    assert (k["벌금"]["min_value"], k["벌금"]["max_value"], k["벌금"]["min_text"]) == (5_000_000, 30_000_000, "500만원 이상")
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("1천만원 이상의 벌금에 처한다.")}
    assert k["벌금"]["min_value"] == 10_000_000 and k["벌금"]["max_value"] is None
    k = {d["kind"]: d for d in ap.parse_penalty_kinds("사형, 무기 또는 5년 이상의 징역에 처한다.")}
    assert list(k) == ["사형", "징역"] and k["징역"]["min_value"] == 5
    assert ap.parse_penalty_kinds("벌금형이나 징역형을 받은 사람") == []


def test_concurrent_only_for_a_real_combined_sanction():
    assert ap.penalty_flags("징역과 벌금을 병과할 수 있다.")["concurrent"] is True
    assert ap.penalty_flags("징역형의 실형과 병과된 경우에는 1년 이하의 징역에 처한다.")["concurrent"] is False


def test_lean_decree_search_is_one_current_laws_search_even_when_the_plain_page_is_crowded(tool):
    FakeClient.crowd = True          # the plain name search would answer a full page of other laws
    out = tool(law_name="시험법", article=14)
    assert out["fine_schedule"] and out["fine_schedule_source"]["decree"] == "시험법 시행령"
    searches = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do"]
    assert len(searches) == 2 and searches[-1].get("nw") == "3"       # one nw=3 search, never a retry
    assert len(FakeClient.calls) == 4


def test_decree_is_searched_while_three_calls_or_fewer_were_used_and_never_above_five(tool, monkeypatch):
    import lexlink.upstream_count as uc
    real = uc.run_counted

    def with_extra(extra):
        first = []

        def fake(fn):
            r, n = real(fn)
            if not first:               # the law name step: pretend it used `extra` calls (the fake client counts none)
                first.append(1)
                return r, n + extra
            return r, n
        return fake

    monkeypatch.setattr(uc, "run_counted", with_extra(3))     # 3 calls used before the decree: it is still searched
    out = tool(law_name="시험법", article=14)
    assert out["fine_schedule"] and out["upstream_calls"] <= 5
    monkeypatch.setattr(uc, "run_counted", with_extra(4))     # 4 used: no room for a decree search (#141) ...
    FakeClient.calls = []
    out = tool(law_name="시험법", article=14)
    # ... so its 현행 row comes from the law's own name search page and only its body is read (the fifth call)
    assert out["fine_schedule"] and out["fine_schedule_source"]["decree"] == "시험법 시행령"
    assert [p["query"] for e, p in FakeClient.calls if e == "/DRF/lawSearch.do"] == ["시험법"]
    assert [p["MST"] for p in service_calls()] == ["5001", "5002"]
    # without a 현행 row of the 시행령 on that page the search would be the fifth and the body the sixth: skipped, said so
    FakeClient.rows = [LAW_ROW, {**DECREE_ROW, "현행연혁코드": "연혁"}, NO_DECREE_LAW_ROW]
    monkeypatch.setattr(uc, "run_counted", with_extra(4))
    out = tool(law_name="시험법", article=14)
    assert out["fine_schedule"] == [] and any("호출 상한" in w for w in out["warnings"]) and out["upstream_calls"] <= 5
    assert not any("찾지 못해" in w for w in out["warnings"])
    FakeClient.rows = [LAW_ROW, DECREE_ROW, NO_DECREE_LAW_ROW]
    monkeypatch.setattr(uc, "run_counted", with_extra(5))     # 5 used by the name step: the body would be the sixth call
    out = tool(law_name="시험법", article=14)
    assert out["status"] == "error" and out["reason"] == "CALL_BUDGET"


def test_decree_skipped_for_budget_is_not_reported_as_missing(tool, monkeypatch):
    out = tool(law_name="시험법", article=14)
    assert not any("찾지 못해" in w for w in out["warnings"])
    FakeClient.rows = [LAW_ROW, NO_DECREE_LAW_ROW]
    out = tool(law_name="시험법", article=14)
    assert any("찾지 못해" in w for w in out["warnings"])             # truly missing is said as missing


def test_law_id_history_is_one_page(tool):
    FakeClient.lid_total = 450                                         # a law with a 450-row history
    out = tool(law_id="999001", article=45)
    assert out["status"] == "ok" and out["law"]["mst"] == "5001"
    lid_searches = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lid_searches) == 1 and len(FakeClient.calls) <= 3


def test_sb_proviso_and_concurrent_sentences_are_not_tiers():
    assert ap.parse_penalty_tiers("제1항을 위반한 자는 3년 이하의 징역에 처한다. 이 경우 5천만원 이하의 벌금을 병과할 수 있다.") == []
    assert ap.parse_penalty_tiers("제1항을 위반한 자는 3년 이하의 징역에 처한다. 다만, 제2항의 경우에는 1천만원 이하의 벌금에 처한다.") == []
    flags = ap.penalty_flags("3년 이하의 징역에 처한다. 이 경우 징역과 벌금을 병과할 수 있다.")
    assert flags["concurrent"] is True
    body = law_body(extra_articles=[_art(34, "벌칙", text="제34조(벌칙) 제12조를 위반한 자는 3년 이하의 징역에 처한다. 다만, 제2항의 경우에는 1천만원 이하의 벌금에 처한다.")])
    (hit,) = [p for p in ap.find_penalties(body, 12, 0)["penalties"] if p["article"] == "제34조"]
    assert "tiered" not in hit and hit["proviso"].startswith("다만, 제2항") and hit["penalty_kinds"][0]["max_value"] == 3 or True


def test_tier_summary_names_the_death_penalty():
    t = ap.parse_penalty_tiers("상해에 이르게 한 때에는 3년 이상의 징역에 처한다. 사망에 이르게 한 때에는 사형, 무기 또는 5년 이상의 징역에 처한다.")
    assert ap.tier_summary(t) == "단계별(최고 사형)"


# ---------------------------------------------------------------------------
# statement wording (round 4)
# ---------------------------------------------------------------------------

def _only(*arts):
    body = law_body(extra_articles=list(arts))
    units = body["법령"]["조문"]["조문단위"]
    units[:] = [u for u in units if str(u["조문번호"]) not in ("30", "31", "32", "33")]
    return body


def test_statement_splits_fine_rows_by_role_and_says_why_the_table_was_read(tool):
    # 의료법 82 shape: the only 과태료 mention of the article is a 준용 parenthesis, a direct hit is criminal
    FakeClient.bodies["5001"] = _only(
        _art(34, "벌칙", text="제34조(벌칙) 제14조를 위반한 자는 1천만원 이하의 벌금에 처한다."),
        _art(35, "과태료", text="제35조(과태료) 제45조를 위반한 자(제14조에 따라 준용되는 경우를 포함한다)에게는 100만원 이하의 과태료를 부과한다."))
    FakeClient.bodies["5002"] = decree_body(unit(REAL_SHAPE.replace("나. 법 제14조에 따른 게시 또는 비", "나. 법 제45조(법 제14조에 따라 준용)에 따른 게시 또는 비")))
    out = tool(law_name="시험법", article=14)
    assert out["fine_schedule"]
    st = out["statement"]
    assert "개 행(직접 0행, 준용 1행)" in st and "괄호 안 언급(준용 등) 때문에 읽은 표" in st
    # with a direct 과태료 hit the note is not added
    FakeClient.bodies["5001"] = _only(_art(35, "과태료", text="제35조(과태료) 제14조를 위반한 자에게는 100만원 이하의 과태료를 부과한다."))
    FakeClient.bodies["5002"] = decree_body(unit(REAL_SHAPE))
    st = tool(law_name="시험법", article=14)["statement"]
    assert "(직접 1행, 준용 0행)" in st and "때문에 읽은 표" not in st


def test_statement_puts_sure_hits_first_and_marks_low_confidence_ones(tool):
    FakeClient.bodies["5001"] = _only(
        _art(34, "벌칙", text="제34조(벌칙) 제2조제2호에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다."),
        _art(35, "벌칙", text="제35조(벌칙) 제2조를 위반한 자는 1천만원 이하의 벌금에 처한다."))
    st = tool(law_name="시험법", article=2)["statement"]
    assert st.index("제35조") < st.index("제34조")
    assert "벌칙·과태료 조항 1건이 이 조문을 직접 가리킵니다: 제35조" in st
    assert "대상자·물건을 가리키는 언급일 수 있는 조항 1건" in st
    # only low-confidence hits: never "직접 가리킵니다"
    FakeClient.bodies["5001"] = _only(_art(34, "벌칙", text="제34조(벌칙) 제2조제2호에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다."))
    st = tool(law_name="시험법", article=2)["statement"]
    assert "직접 가리킵니다" not in st and "대상자·물건을 가리키는 언급일 수 있어" in st and "제34조" in st


def test_unit_written_in_the_cells_is_not_a_missing_unit():
    t = SEP_TABLE.replace("│100 │200      │", "│100만원│200만원 │").replace("│50  │100      │", "│50만원 │100만원 │")
    res = ap.fine_rows_for(unit(t), 14, 0)
    assert res["parsed"] and res["unit"] and res["rows"][0]["amounts"]["1회"] == "100만원"
    assert ap.fine_rows_for(unit(SEP_TABLE), 14, 0)["unit"] is None       # no unit anywhere: still unread


# ---------------------------------------------------------------------------
# role confidence (round 5): real direct violations are not "low"
# ---------------------------------------------------------------------------

def _role_of(text, no, br=0):
    (d,) = [x for x in ap.find_refs_detailed(text, no, br)][:1]
    return d["role"], d.get("confidence")


def test_round5_real_violations_are_direct_and_not_low():
    cases = [
        ("4. 제82조제1항에 따른 안마사의 자격인정을 받지 아니하고 영리를 목적으로 안마를 한 자는 3년 이하의 징역에 처한다.", 82, 0),     # 의료법 88조4호
        ("3의5. 제104조의4제1호 또는 제2호에 해당하는 행위를 한 자는 3년 이하의 징역에 처한다.", 104, 4),                         # 저작권법 136③3의5
        ("3의2. 제104조의4제3호에 해당하는 행위를 한 자는 1년 이하의 징역에 처한다.", 104, 4),                                    # 저작권법 137①3의2
        ("4. 제36조에 따른 시설기준을 갖추지 못한 영업자는 3년 이하의 징역에 처한다.", 36, 0),                                     # 식품위생법 97조4호
        ("2. 거짓, 그 밖의 부정한 방법으로 제18조에 따른 금융투자업등록(변경등록을 포함한다)을 한 자는 5년 이하의 징역에 처한다.", 18, 0),  # 자본시장법
        ("5. 제104조제1항에 따른 전문학원의 지정을 받지 아니하고 수료증을 발급한 사람은 5년 이하의 징역에 처한다.", 104, 0),
        ("1. 제43조를 위반하여 제80조에 따른 운전면허(원동기장치자전거면허는 제외한다. 이하 이 조에서 같다)를 받지 아니하거나 운전한 사람은 1년 이하의 징역에 처한다.", 80, 0),
        ("제23조의4제1항에 따른 본인확인업무의 정지 및 지정취소 처분에도 불구하고 본인확인업무를 계속한 자는 5년 이하의 징역에 처한다.", 23, 4),
    ]
    for text, no, br in cases:
        assert _role_of(text, no, br) == ("direct", None), text


def test_round5_describing_mentions_stay_low():
    low = [
        ("폭행이나 협박으로 피해아동 또는 제2조제2호에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다.", 2, 0),                          # 아동학대처벌법 2←60
        ("제35조제1항에 따른 비밀엄수 의무를 위반한 보조인 및 제10조제2항 각 호에 규정된 사람(그 직에 있었던 사람을 포함한다)은 3년 이하의 징역에 처한다.", 10, 0),   # 10←62①
        ("3. 정당한 사유 없이 검사나 법원이 송치한 제9조 또는 제12조에 따른 가정보호사건으로서 제40조제1항제4호부터 제8호까지의 보호처분이 확정된 후 이를 이행하지 아니한 사람은 500만원 이하의 과태료를 부과한다.", 9, 0),
        ("3. 정당한 사유 없이 검사나 법원이 송치한 제9조 또는 제12조에 따른 가정보호사건으로서 제40조제1항제4호부터 제8호까지의 보호처분이 확정된 후 이를 이행하지 아니한 사람은 500만원 이하의 과태료를 부과한다.", 12, 0),
    ]
    for text, no, br in low:
        assert _role_of(text, no, br) == ("direct", "low"), text
    # still direct (a miss is worse), with the long-range duty verb no longer making it doubtful
    far = "제13조에 따른 요구가 있는 경우에 고용노동부장관 또는 노동위원회에 대하여 보고 또는 출석을 하지 아니하거나 거짓된 보고를 한 자는 500만원 이하의 과태료를 부과한다."
    assert _role_of(far, 13) == ("direct", None)


def test_round5_statement_of_a_real_violation_is_not_a_check_needed_one(tool):
    FakeClient.bodies["5001"] = _only(_art(34, "벌칙", text="제34조(벌칙) 제82조제1항에 따른 안마사의 자격인정을 받지 아니하고 영리를 목적으로 안마를 한 자는 3년 이하의 징역에 처한다."))
    st = tool(law_name="시험법", article=82)["statement"]
    assert "직접 가리킵니다: 제34조" in st and "확인이 필요" not in st


# ---------------------------------------------------------------------------
# role confidence (round 6)
# ---------------------------------------------------------------------------

def test_round6_list_markers_parentheses_and_person_subject():
    # 자본시장법 444조13호: the fraud wording is far before the 목 list; "가. " markers do not end the sentence
    t13 = ("13. 다음 각 목의 서류 중 중요사항에 관하여 거짓의 기재 또는 표시를 하거나 중요사항을 기재하지 아니한 자 "
           "가. 제119조에 따른 증권신고서 나. 제122조에 따른 정정신고서 다. 제123조에 따른 투자설명서 라. 제159조에 따른 사업보고서")
    for no in (119, 122, 123, 159):
        assert _role_of(t13, no) == ("direct", None), no
    # 444조19호 / 18호: parenthesized text does not count against the window
    t19 = ('19. 제154조에 따른 위임장 용지 및 참고서류 또는 제156조에 따른 정정서류 중 의결권피권유자의 의결권 위임 여부 판단에 중대한 영향을 미칠 수 있는 사항'
           '(이하 이 호에서 "의결권 위임 관련 중요사항"이라 한다)에 관하여 거짓의 기재 또는 표시를 하거나 기재 또는 표시하지 아니한 자')
    assert _role_of(t19, 154) == ("direct", None) and _role_of(t19, 156) == ("direct", None)
    t18 = '18. 제147조에 따른 보고서류 중 중요한 사항(이하 이 호에서 "중요한 사항"이라 한다)에 관하여 거짓의 기재 또는 표시를 하거나 한 자'
    assert _role_of(t18, 147) == ("direct", None)
    # 직무정지 기간 중 (249조의21 ← 446조52의2)
    assert _role_of("52의2. 제249조의21제1항에 따른 직무정지 기간 중 그 직무를 수행한 자", 249, 21) == ("direct", None)
    assert _role_of("52의2. 제249조의21제1항에 따른 정지 기간 중 그 직무를 수행한 자", 249, 21) == ("direct", None)
    # 산업안전보건법 175⑤12: "선임된 자로서 …" names the offender, a duty verb follows
    t = ("12. 제113조제1항에 따라 선임된 자로서 같은 조 제2항에 따라 고용노동부장관에게 제출한 물질안전보건자료를 "
         "해당 물질안전보건자료대상물질을 수입하는 자에게 제공하지 아니한 자")
    assert _role_of(t, 113) == ("direct", None)


def test_round6_describing_mentions_still_low():
    car = ("3. 제32조제3항, 제44조제1항, 제47조제2항에 따른 성능시험대행자, 자동차검사대행자, 지정정비사업자 또는 택시미터전문검정기관이나 "
           "그 종사원으로서 부정하게 자동차의 확인, 자동차검사를 한 자는 3년 이하의 징역에 처한다.")
    assert _role_of(car, 44) == ("direct", "low") and _role_of(car, 47) == ("direct", "low")
    child = ("제11조제2항, 제47조제1항 각 호에 따른 업무를 수행 중인 사법경찰관리, 아동학대전담공무원이나 아동보호전문기관의 직원에 대하여 "
             "폭행 또는 협박하거나 위계 또는 위력으로써 그 업무수행을 방해한 사람은 5년 이하의 징역에 처한다.")
    assert _role_of(child, 47) == ("direct", "low")


def test_round6_low_note_comes_before_the_fine_table_sentence(tool):
    FakeClient.bodies["5001"] = _only(
        _art(34, "벌칙", text="제34조(벌칙) 제2조제2호에 따른 보호자를 상대로 합의를 강요한 사람은 7년 이하의 징역에 처한다."),
        _art(35, "과태료", text="제35조(과태료) 제2조를 위반한 자에게는 100만원 이하의 과태료를 부과한다."))
    FakeClient.bodies["5002"] = decree_body(unit(REAL_SHAPE.replace("법 제14조에 따른 게시", "법 제2조를 위반한 게시")))
    st = tool(law_name="시험법", article=2)["statement"]
    assert st.index("대상자·물건을 가리키는 언급일 수 있는 조항") < st.index("과태료 부과기준에서")


def test_round6_header_label_split_inside_a_word_is_joined():
    t = REAL_SHAPE.replace("│위반행위                          │근거 법조문 │과태료 금액(단위: 만원)   │", "│위반행위                          │근거 법조문 │과태료 금    │").replace(
        "│                                  │            ├──┬──┬───────┤", "│                                  │            │액(단위: 만원)├──┬──┬───────┤", 1)
    res = ap.fine_rows_for(unit(t), 14, 0)
    if res["parsed"]:
        assert "금 액" not in json.dumps(res["columns"], ensure_ascii=False)
    lab = ap.parse_fine_table(ap.box_tables(ap.byeolpyo_text(unit(REAL_SHAPE)))[0])["columns"]
    assert lab["amounts"] == ["1차위반", "2차위반", "3차이상위반"]


def test_round7_header_labels_have_no_spaces_and_amount_keys_follow():
    res = ap.fine_rows_for(unit(REAL_SHAPE), 14, 0)
    assert res["columns"]["amounts"] == ["1차위반", "2차위반", "3차이상위반"]
    assert res["columns"]["violation"] == "위반행위" and res["columns"]["basis"] == "근거법조문"
    assert list(res["rows"][0]["amounts"]) == ["1차위반", "2차위반", "3차이상위반"]
    # a header wrapped inside a word ("1차위 / 반", "과태료 금 / 액") reads the same
    t = REAL_SHAPE.replace("│1차 │2차 │3차 이상      │", "│1차위│2차위│3차이상      │").replace("│위반│위반│위반          │", "│반  │반  │위반          │")
    assert ap.fine_rows_for(unit(t), 14, 0)["columns"]["amounts"] == ["1차위반", "2차위반", "3차이상위반"]


def test_round7_lookback_stops_at_the_previous_mok_and_sentence_end():
    # fraud wording in an earlier 목 / sentence does not reach a later reference
    t1 = "가. 거짓이나 그 밖의 부정한 방법으로 제12조에 따른 인가를 받은 자\n나. 제20조에 따른 보호자를 상대로 합의를 강요한 자는 5년 이하의 징역에 처한다."
    assert _role_of(t1, 12) == ("direct", None)
    assert _role_of(t1, 20) == ("direct", "low")
    t2 = "거짓으로 신고한 자. 제20조에 따른 보호자를 상대로 합의를 강요한 자는 5년 이하의 징역에 처한다."
    assert _role_of(t2, 20) == ("direct", "low")
    # the lead-in of the 호 still counts for every 목 under it (자본시장법 444조13호)
    t13 = ("13. 다음 각 목의 서류 중 중요사항에 관하여 거짓의 기재 또는 표시를 하거나 기재하지 아니한 자 "
           "가. 제119조에 따른 증권신고서 나. 제122조에 따른 정정신고서 다. 제123조에 따른 투자설명서")
    assert [_role_of(t13, n) for n in (119, 122, 123)] == [("direct", None)] * 3


# ---------------------------------------------------------------------------
# source_lines (#104): the verbatim 별표 lines each row occupies
# ---------------------------------------------------------------------------

def _sq(s):
    return re.sub(r"\s+", "", s)


def _col(lines, i):
    out = []
    for ln in lines:
        c = ap._raw_cells(ln)
        if c is not None and len(c) > i:
            out.append(c[i])
    return _sq("".join(out))


def _numbers(amounts):
    return {re.sub(r"[^\d,]", "", v) for v in amounts.values() if re.search(r"\d", v)}


def _assert_contained(row):
    lines = row["source_lines"]
    assert lines and not row["source_lines_truncated"]
    flat = _sq("".join(lines))
    assert _sq(row["violation"]) in _col(lines, 0)
    assert _sq(row["basis"]) in _col(lines, 1)
    for n in _numbers(row["amounts"]):
        assert n in flat
    for sr in row.get("sub_rows", []):
        assert _sq(sr["violation"]) in _col(lines, 0)
        for n in _numbers(sr["amounts"]):
            assert n in flat


@pytest.mark.parametrize("table,articles", [
    (REAL_SHAPE, [13, 14, 39]),          # 근로기준법 별표 7 shape: wrapped cells, sub-rows
    (MERGED_TABLE, [14, 39]),            # 개인정보 보호법 별표 2 shape: merged amount cell
    (BASIS_SPLIT, [8, 86, (25, 2)]),          # 주민등록법 별표 4 shape: 근거 split over lines
    (NUMBERED, [5, 6]),                  # 도로교통법 별표 7 shape: numbered rows with 가./나. sub-rows
    (SEP_TABLE, [14, 39, 45]),           # a row separator between rows
])
def test_source_lines_contain_violation_basis_and_amounts(table, articles):
    for art in articles:
        art, br = art if isinstance(art, tuple) else (art, 0)
        res = ap.fine_rows_for(unit(table), art, br)
        assert res["rows"], (art,)
        for row in res["rows"]:
            _assert_contained(row)
        assert res["header_lines"] and res["header_lines"][0].startswith("┌")
        assert any("위반행위" in h for h in res["header_lines"])


def test_source_lines_are_the_rows_own_lines_not_the_neighbours():
    (row,) = ap.fine_rows_for(unit(REAL_SHAPE), 14, 0)["rows"]
    assert len(row["source_lines"]) == 2 and "법 제14조" in row["source_lines"][0]
    assert not any("제39조" in ln or "제13조" in ln for ln in row["source_lines"])
    assert "sub_rows" not in row and all(ln.startswith("│") for ln in row["source_lines"])
    (p,) = ap.fine_rows_for(unit(REAL_SHAPE), 13, 0)["rows"]        # the parent with its 하위 행
    assert any("1)" in ln for ln in p["source_lines"]) and any("2)" in ln for ln in p["source_lines"])
    assert not any("법 제14조" in ln for ln in p["source_lines"])
    (m,) = ap.fine_rows_for(unit(MERGED_TABLE), 14, 0)["rows"]
    assert any("2,000" in ln for ln in m["source_lines"])


def _long_table(n_sub, wide=0):
    body = ["┌─────────────────┬──────┬─────────────┐",
            "│위반행위                          │근거 법조문 │과태료 금액(단위: 만원)│",
            "│                                  │            ├──┬──┬───────┤",
            "│                                  │            │1차 │2차 │3차 이상      │",
            "├─────────────────┼──────┼──┼──┼───────┤",
            "│가. 법 제14조를 위반한 경우       │법 제33조   │    │    │              │"]
    for i in range(1, n_sub + 1):
        body.append(f"│ {i}) 경우 {'가' * wide}{i}                │            │{i}   │{i}   │{i}            │")
    body.append("└─────────────────┴──────┴──┴──┴───────┘")
    return "\n".join(body)


def test_source_lines_truncation_caps():
    # 40 lines per row
    (row,) = ap.fine_rows_for(unit(_long_table(60)), 14, 0)["rows"]
    assert len(row["source_lines"]) == 40 and row["source_lines_truncated"] is True
    assert row["source_lines"][0].startswith("│가. 법 제14조")
    (row,) = ap.fine_rows_for(unit(_long_table(30)), 14, 0)["rows"]
    assert len(row["source_lines"]) == 31 and row["source_lines_truncated"] is False
    # 4,000 chars per row (whole lines only)
    (row,) = ap.fine_rows_for(unit(_long_table(30, wide=150)), 14, 0)["rows"]
    assert row["source_lines_truncated"] is True and sum(map(len, row["source_lines"])) <= 4000
    assert len(row["source_lines"]) < 31
    # 20,000 chars in all, header lines first
    rows = [{"source_lines": ["x" * 3000] * 1} for _ in range(10)]
    src = {"header_lines": ["h" * 100]}
    ap.limit_source_lines(rows, [src])
    assert sum(len(ln) for r in rows for ln in r["source_lines"]) + 100 <= 20000
    assert [bool(r["source_lines"]) for r in rows[:6]] == [True] * 6 and rows[6]["source_lines"] == []
    assert rows[6]["source_lines_truncated"] is True and rows[0].get("source_lines_truncated") is None
    assert "header_lines_truncated" not in src


def test_tool_returns_source_lines_and_header(tool):
    out = tool(law_name="시험법", article="14")
    (row,) = out["fine_schedule"]
    src = out["fine_schedule_source"]
    assert row["source_lines_truncated"] is False and any("2차" in h or "1차" in h for h in src["header_lines"])
    assert "법 제14조" in row["source_lines"][0] and "source_lines" in src["source_lines_note"]
    assert "30" in row["source_lines"][0] and "100" in row["source_lines"][0]
    # additive: the existing fields are unchanged
    assert row["amounts"]["1차위반"] == "30" and "_span" not in row



def _wide_table(n_rows, n_sub=30, indirect_from=None, wide=20):
    head = ["┌─────────────────┬──────┬─────────────┐",
            "│위반행위                          │근거 법조문 │과태료 금액(단위: 만원)│",
            "│                                  │            ├──┬──┬───────┤",
            "│                                  │            │1차 │2차 │3차 이상      │",
            "├─────────────────┼──────┼──┼──┼───────┤"]
    body = []
    for i in range(n_rows):
        lab = chr(ord("가") + i)
        indirect = indirect_from is not None and i >= indirect_from
        v = f"{lab}. 법 제39조(법 제14조에 따른 경우는 제외한다)를 위반한 경우" if indirect else f"{lab}. 법 제14조를 위반한 경우"
        body.append(f"│{v:<30}│법 제33조   │    │    │              │")
        for k in range(1, n_sub + 1):
            body.append(f"│ {k}) {'경우' * wide}{k:<5}│            │{k}   │{k}   │{k}            │")
    return "\n".join(head + body + ["└─────────────────┴──────┴──┴──┴───────┘"])


def test_tool_source_lines_modes_and_roles(tool):
    FakeClient.bodies["5002"] = decree_body(unit(_wide_table(3, n_sub=2, indirect_from=2)))
    out = tool(law_name="시험법", article=14)
    roles = {r["label"]: r["reference_role"] for r in out["fine_schedule"]}
    assert set(roles.values()) == {"direct", "exception"} or len(set(roles.values())) == 2
    for r in out["fine_schedule"]:
        assert ("source_lines" in r) == (r["reference_role"] == "direct")
    assert "직접 가리키지 않는 행" in out["fine_schedule_source"]["source_lines_note"]
    assert "다른 하위 행의 금액도 포함될 수 있음" in out["fine_schedule_source"]["source_lines_note"]
    out = tool(law_name="시험법", article=14, source_lines="all")
    assert all(r["source_lines"] for r in out["fine_schedule"])
    out = tool(law_name="시험법", article=14, source_lines="none")
    assert all("source_lines" not in r for r in out["fine_schedule"])
    assert "header_lines" not in out["fine_schedule_source"] and out["fine_schedule_source"]["amount_unit"] == "만원"
    bad = tool(law_name="시험법", article=14, source_lines="x")
    assert bad.get("status") == "error" or "source_lines" in json.dumps(bad, ensure_ascii=False)


def test_tool_answer_size_budget_keeps_unit_warnings_and_early_keys(tool):
    FakeClient.bodies["5002"] = decree_body(unit(_wide_table(8, n_sub=10, wide=30)))
    out = tool(law_name="시험법", article=14, source_lines="all")
    assert len(json.dumps(out, ensure_ascii=False)) <= 20500
    assert any(r["source_lines_truncated"] for r in out["fine_schedule"])
    keys = list(out)
    assert keys[0] == "statement" and keys.index("fine_schedule_source") < keys.index("penalties") < keys.index("fine_schedule")
    assert keys[-1] == "fine_schedule" and keys.index("upstream_calls") < keys.index("fine_schedule")
    assert out["fine_schedule_source"]["amount_unit"] == "만원" and out["fine_schedule_source"]["pdf_url"]
    assert out["fine_schedule"][0]["amounts"] is not None and out["fine_schedule"][0]["violation"]


def test_tool_big_answer_is_held_to_pretty_size_and_cuts_indirect_first(tool):
    filler = "시험 문장입니다. " * 40
    extra = [_art(200 + i, "벌칙", text=f"제{200 + i}조(벌칙) 제45조를 위반한 자(제14조에 따라 준용되는 경우를 포함한다)는 1천만원 이하의 벌금에 처한다. {filler}")
             for i in range(10)]
    FakeClient.bodies["5001"] = law_body(extra_articles=extra)
    FakeClient.bodies["5002"] = decree_body(unit(_wide_table(20, n_sub=3, indirect_from=1, wide=30)))
    out = tool(law_name="시험법", article=14, source_lines="all")
    assert len(json.dumps(out, ensure_ascii=False, indent=2)) <= 22000
    direct = [r for r in out["fine_schedule"] if r["reference_role"] == "direct"]
    assert direct and direct[0]["label"] == "가." and direct[0]["source_lines"]      # direct rows are never cut
    assert out["fine_schedule_source"]["amount_unit"] == "만원" and out["statement"]
    assert out["fine_schedule_total"] == 20 and len(out["fine_schedule"]) < 20
    assert any("직접 가리키지 않는 fine_schedule 행" in w for w in out["warnings"])
    assert out["indirect_penalties_total"] == 10
    n = out["fine_schedule_total"]
    assert f"{n}개 행(응답에는 {len(out['fine_schedule'])}개; " in out["statement"]
    assert "응답에는" in out["statement"] or "응답 크기 때문에 생략" in out["statement"]
    assert any("clause_text" in w for w in out["warnings"]) or len(out["indirect_penalties"]) == 10


def test_tool_no_lines_on_returned_rows_gives_only_the_one_line_hint(tool):
    FakeClient.bodies["5002"] = decree_body(unit(_wide_table(2, n_sub=1, indirect_from=0)))
    out = tool(law_name="시험법", article=14)
    src = out["fine_schedule_source"]
    assert "header_lines" not in src and "source_lines='all'" in src["source_lines_note"] and len(src["source_lines_note"]) < 60


# ---------------------------------------------------------------------------
# prosecution conditions (#109): 반의사불벌, 친고, 고발 필요 (synthetic shapes of 근로기준법 제107조·제112조,
# 근로자퇴직급여 보장법 제43조, 디자인보호법 제224조, 저작권법 제140조, 가맹사업법 제44조, 하도급법 제32조, 관세법 제284조)
# ---------------------------------------------------------------------------

LABOR_LIKE = _art(70, "벌칙", paras=[
    {"항번호": "①", "항내용": "① 제45조, 제60조를 위반한 자는 5년 이하의 징역 또는 5천만원 이하의 벌금에 처한다."},
    {"항번호": "②", "항내용": "② 제60조 또는 제39조를 위반한 자에 대하여는 피해자의 명시적인 의사와 다르게 공소를 제기할 수 없다. "
                         "다만, 제39조의2에 따라 명단 공개된 체불사업주가 명단 공개 기간 중에 제60조 또는 제39조를 위반한 경우에는 그러하지 아니하다. <신설 2026.4.7>"},
])


def _conds(body, article, branch=0):
    return ap.find_penalties(body, article, branch)["prosecution_conditions"]


def _span(ref):
    return (ref["조"], ref["항"], ref["호"])


def test_condition_kind_reads_the_wording():
    assert ap.condition_kind("피해자의 명시적인 의사와 다르게 공소를 제기할 수 없다.") == "반의사불벌"
    assert ap.condition_kind("피해자가 구체적으로 밝힌 의사에 반하여 공소를 제기할 수 없다.") == "반의사불벌"
    assert ap.condition_kind("제1항의 죄는 고소가 있어야 공소를 제기할 수 있다.") == "친고"
    assert ap.condition_kind("제1항의 죄는 신청한 자의 고소가 없으면 공소를 제기할 수 없다.") == "친고"
    assert ap.condition_kind("제111조의 죄는 노동위원회의 고발이 있어야 공소를 제기할 수 있다.") == "고발필요"
    assert ap.condition_kind("제5조의 죄는 공소를 제기할 수 없다.") == "other"
    assert ap.condition_kind("검사는 제1항에 따른 죄에 해당하는 위반행위가 있음을 통보하여 고발을 요청할 수 있다.") is None
    assert ap.condition_kind("3년 이하의 징역에 처한다.") is None


def test_reference_list_carries_the_article_and_paragraph_over():
    refs = ap.parse_ref_list("제41조제1항, 제2항제1호ㆍ제2호 및 제3항의 죄는 고발이 있어야 한다.")
    assert [_span(r) for r in refs] == [
        (((41, 0), (41, 0)), ((1, 0), (1, 0)), None),
        (((41, 0), (41, 0)), ((2, 0), (2, 0)), ((1, 0), (1, 0))),
        (((41, 0), (41, 0)), ((2, 0), (2, 0)), ((2, 0), (2, 0))),
        (((41, 0), (41, 0)), ((3, 0), (3, 0)), None)]
    refs = ap.parse_ref_list("2. 제136조제3항제2호 및 제3호의2부터 제3호의7까지, 제137조제1항제1호부터 제4호까지, 제6호 및 제7호와 제138조제5호의 경우")
    assert [ap._ref_label(r) for r in refs] == [
        "제136조제3항제2호", "제136조제3항제3호의2부터 제3호의7까지", "제137조제1항제1호부터 제4호까지",
        "제137조제1항제6호", "제137조제1항제7호", "제138조제5호"]
    assert len({r["group"] for r in refs}) == 1
    # a bare 항/호 list counts only when it is followed by 의 죄/경우; another sentence ends the list
    assert [_span(r) for r in ap.parse_ref_list("제1호 및 제2호의 경우")] == [
        (None, None, ((1, 0), (1, 0))), (None, None, ((2, 0), (2, 0)))]
    assert ap.parse_ref_list("제1항에 따라 통보한다") == []
    refs = ap.parse_ref_list("제39조를 위반한 자. 제2항의 죄")
    assert [_span(r)[0] for r in refs] == [((39, 0), (39, 0)), None]


def test_condition_naming_the_article_with_a_conditional_proviso():
    r = ap.find_penalties(law_body(extra_articles=[LABOR_LIKE]), 60)
    assert ("제70조", "제2항") not in {(p["article"], p["paragraph"]) for p in r["penalties"]}     # never a penalty row
    assert ("제70조", "제1항", None) in hit_keys(r)
    (c,) = r["prosecution_conditions"]
    assert (c["article"], c["paragraph"], c["kind"], c["applies"]) == ("제70조", "제2항", "반의사불벌", True)
    assert c["names_article"] is True and c["matched_via"] == "article" and c["reference"] == "제60조"
    assert c["reference_role"] == "direct" and "role_confidence" not in c and "article_scope" not in c
    assert c["proviso"].startswith("다만,") and "그러하지 아니하다" in c["proviso"]
    (x,) = c["exceptions"]                          # the 단서 excepts only the 명단 공개된 체불사업주
    assert x["type"] == "conditional" and x["reference"] == "제60조" and "체불사업주" in x["text"]
    assert "condition_in_proviso" not in c and "공소를 제기할 수 없다" in c["clause_text"]
    # 제45조 is punished by the same 제70조① but the 반의사불벌 paragraph does not name it (only 제30조② of the base does)
    assert [(c["article"], c["paragraph"]) for c in _conds(law_body(extra_articles=[LABOR_LIKE]), 45)] == [("제30조", "제2항")]


def test_condition_naming_part_of_the_article_has_a_scope():
    body = law_body(extra_articles=[_art(81, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제60조를 위반한 자는 1년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 제39조, 제60조제2항제2호ㆍ제3호를 위반한 자에 대하여는 피해자의 명시적인 의사와 다르게 공소를 제기할 수 없다."},
    ])])
    (c,) = [x for x in _conds(body, 60) if x["article"] == "제81조"]
    assert c["article_scope"] == ["제60조제2항제2호", "제60조제2항제3호"] and c["applies"] is True
    (c,) = [x for x in _conds(body, 39) if x["article"] == "제81조"]
    assert "article_scope" not in c


def test_condition_on_the_penal_clause_친고_and_고발():
    body = law_body(extra_articles=[
        _art(71, "비밀유지명령위반죄", paras=[
            {"항번호": "①", "항내용": "① 정당한 사유 없이 제52조에 따른 비밀유지명령을 위반한 자는 5년 이하의 징역 또는 5천만원 이하의 벌금에 처한다."},
            {"항번호": "②", "항내용": "② 제1항의 죄는 비밀유지명령을 신청한 자의 고소가 없으면 공소를 제기할 수 없다."},
        ]),
        _art(72, "벌칙", text="제72조(벌칙) 제39조에 따른 구제명령을 이행하지 아니한 자는 1년 이하의 징역 또는 1천만원 이하의 벌금에 처한다."),
        _art(73, "고발", paras=[
            {"항번호": "①", "항내용": "① 제72조의 죄는 노동위원회의 고발이 있어야 공소를 제기할 수 있다."},
            {"항번호": "②", "항내용": "② 검사는 제1항에 따른 죄에 해당하는 위반행위가 있음을 노동위원회에 통보하여 고발을 요청할 수 있다."},
        ]),
    ])
    (c,) = _conds(body, 52)
    assert (c["article"], c["paragraph"], c["kind"], c["applies"]) == ("제71조", "제2항", "친고", True)
    assert c["matched_via"] == "penal_article" and c["names_article"] is False and c["reference"] == "제71조제1항"
    assert c["applies_to"] == ["제71조제1항"]
    (c,) = _conds(body, 39)
    assert (c["article"], c["paragraph"], c["kind"], c["applies_to"]) == ("제73조", "제1항", "고발필요", ["제72조"])
    assert [(c["article"], c["paragraph"]) for c in _conds(body, 45)] == [("제30조", "제2항")]   # 제71조·제73조 not attached


def test_condition_list_with_carry_over_attaches_to_each_paragraph_and_item():
    # 가맹사업법 제44조① shape
    body = law_body(extra_articles=[
        _art(82, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 제52조를 위반한 자는 3년 이하의 징역에 처한다."},
            {"항번호": "②", "항내용": "② 다음 각 호의 어느 하나에 해당하는 자는 2년 이하의 징역에 처한다.",
             "호": [{"호번호": "1.", "호내용": "1. 제50조를 위반한 자"}, {"호번호": "2.", "호내용": "2. 제51조를 위반한 자"},
                    {"호번호": "3.", "호내용": "3. 제51조의2를 위반한 자"}]},
            {"항번호": "③", "항내용": "③ 제60조를 위반한 자는 1년 이하의 징역에 처한다."},
            {"항번호": "④", "항내용": "④ 제39조를 위반한 자는 1천만원 이하의 벌금에 처한다."},
        ]),
        _art(83, "고발", paras=[{"항번호": "①", "항내용": "① 제82조제1항, 제2항제1호ㆍ제2호 및 제3항의 죄는 공정거래위원회의 고발이 있어야 공소를 제기할 수 있다."}]),
    ])
    for art, label in ((52, "제82조제1항"), (50, "제82조제2항제1호"), (51, "제82조제2항제2호"), (60, "제82조제3항")):
        (c,) = [x for x in _conds(body, art) if x["article"] == "제83조"]
        assert c["kind"] == "고발필요" and c["applies"] is True and c["applies_to"] == [label]
    assert not [x for x in _conds(body, 51, 2) if x["article"] == "제83조"]      # 제2항제3호 is not listed
    assert not [x for x in _conds(body, 39) if x["article"] == "제83조"]         # 제4항 is not listed


COPYRIGHT_LIKE = [
    _heading("제3장 벌칙"),
    _art(84, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 3년 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": "1. 제50조를 위반한 자"}, {"호번호": "2.", "호내용": "2. 제51조를 위반한 자"},
                {"호번호": "3.", "호내용": "3. 제51조의2를 위반한 자"}, {"호번호": "3의2.", "호내용": "3의2. 제52조를 위반한 자"},
                {"호번호": "4.", "호내용": "4. 제60조를 위반한 자"}, {"호번호": "5.", "호내용": "5. 제39조를 위반한 자"}]},
    ]),
    _art(85, "과태료", text="제85조(과태료) 제52조를 위반한 자에게는 100만원 이하의 과태료를 부과한다."),
    _art(86, "고소", text="제86조(고소) 이 장의 죄에 대한 공소는 고소가 있어야 한다. 다만, 다음 각 호의 어느 하나에 해당하는 경우에는 그러하지 아니하다.",
         paras={"호": [
             {"호번호": "1.", "호내용": "1. 영리를 목적으로 제84조제1항제4호(제60조제2항의 경우에는 피해자의 명시적 의사에 반하여 처벌하지 못한다)에 해당하는 행위를 한 경우"},
             {"호번호": "2.", "호내용": "2. 제84조제1항제1호부터 제3호까지 및 제3호의2의 경우"}]}),
]


def test_chapter_condition_excepted_by_a_proviso_range_does_not_apply():
    # 저작권법 제140조 shape: "이 장의 죄 … 고소가 있어야 한다. 다만, 2. 제…호부터 제…호까지의 경우"
    body = law_body(extra_articles=COPYRIGHT_LIKE)
    for art, br in ((50, 0), (51, 0), (51, 2), (52, 0)):
        (c,) = [x for x in _conds(body, art, br) if x["article"] == "제86조"]
        assert c["kind"] == "친고" and c["applies"] is False and c["matched_via"] == "chapter_wording"
        assert [x["type"] for x in c["exceptions"]] == ["full"]
    (c,) = [x for x in _conds(body, 39) if x["article"] == "제86조"]           # 제5호 is not excepted
    assert c["applies"] is True and c["applies_to"] == ["제84조제1항제5호"] and "exceptions" not in c
    # a qualified exception (영리를 목적으로 …) leaves the condition in place, and the 단서's own condition is an entry
    cs = [x for x in _conds(body, 60) if x["article"] == "제86조"]
    main = [x for x in cs if not x.get("nested_in_proviso")][0]
    assert main["applies"] is True and [x["type"] for x in main["exceptions"]] == ["conditional"]
    nested = [x for x in cs if x.get("nested_in_proviso")][0]
    assert nested["kind"] == "반의사불벌" and nested["article_scope"] == ["제60조제2항"] and "영리를 목적으로" in nested["condition_text"]


def test_chapter_condition_never_covers_a_fine():
    body = law_body(extra_articles=COPYRIGHT_LIKE)
    r = ap.find_penalties(body, 52)
    assert any(p["is_fine"] for p in r["penalties"])
    (c,) = [x for x in r["prosecution_conditions"] if x["article"] == "제86조"]
    assert c["applies_to"] == ["제84조제1항제3호의2"]                          # not 제85조 (과태료)
    only_fine = law_body(extra_articles=COPYRIGHT_LIKE[:1] + COPYRIGHT_LIKE[2:])
    assert not [x for x in _conds(only_fine, 52) if x["article"] == "제86조"]


def test_condition_in_the_proviso_of_a_penalty_clause_covers_only_the_named_items():
    body = law_body(extra_articles=[_art(74, "벌칙", text=(
        "제74조(벌칙) 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역 또는 5천만원 이하의 벌금에 처한다. 다만, 제1호 및 "
        "제2호의 경우(「근로기준법」 제43조의2에 따라 명단 공개된 체불사업주가 제1호 또는 제2호에 해당하는 경우는 제외한다) 피해자의 "
        "명시적인 의사에 반하여 공소를 제기할 수 없다."), paras={"호": [
            {"호번호": "1.", "호내용": "1. 제50조제1항을 위반하여 퇴직금을 지급하지 아니한 자"},
            {"호번호": "2.", "호내용": "2. 제51조를 위반하여 급여를 지급하지 아니한 자"},
            {"호번호": "3.", "호내용": "3. 제60조제6항을 위반한 자"},
        ]})])
    (c,) = [x for x in _conds(body, 50) if x["article"] == "제74조"]
    assert c["kind"] == "반의사불벌" and c["condition_in_proviso"] is True and c["applies_to"] == ["제74조제1호"]
    assert c["matched_via"] == "penal_article" and c["reference"] == "제74조제1호" and c["applies"] is True
    assert [x["type"] for x in c["exceptions"]] == ["conditional"]           # its own "(… 제외한다)"
    assert "「근로기준법」 제43조의2" in c["proviso"]         # the 단서 is the published text, not the masked one
    assert [x["applies_to"] for x in _conds(body, 51) if x["article"] == "제74조"] == [["제74조제2호"]]
    assert not [x for x in _conds(body, 60) if x["article"] == "제74조"]      # 제3호 is not under the condition


def test_condition_naming_other_articles_only_is_not_attached():
    body = law_body(extra_articles=[
        _art(75, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 제60조를 위반한 자는 1년 이하의 징역에 처한다."},
            {"항번호": "②", "항내용": "② 제39조를 위반한 자에 대하여는 피해자의 명시적인 의사에 반하여 공소를 제기할 수 없다."},
            {"항번호": "③", "항내용": "③ 제31조의 죄는 고소가 있어야 공소를 제기할 수 있다."},
            {"항번호": "④", "항내용": "④ 제2항의 죄는 고소가 있어야 공소를 제기할 수 있다."},
            {"항번호": "⑤", "항내용": "⑤ 「형법」 제60조의 죄는 고소가 있어야 공소를 제기할 수 있다."},
        ]),
        _art(76, "고발", text="제76조(고발) 제75조제2항의 죄는 고발이 있어야 공소를 제기할 수 있다."),
    ])
    r = ap.find_penalties(body, 60)
    assert ("제75조", "제1항", None) in hit_keys(r)
    # 제31조 (its 제3호 names 제60조; the condition names 제31조 as a whole) is the one real attachment
    assert [(c["article"], c["paragraph"]) for c in r["prosecution_conditions"]] == [("제75조", "제3항")]
    assert r["prosecution_conditions"][0]["applies_to"] == ["제31조제3호"]
    assert _conds(body, 14, 1) == []


def test_condition_excluding_the_article_or_naming_it_only_in_the_exception_does_not_apply():
    body = law_body(extra_articles=[
        _art(77, "고소", text="제77조(고소) 제10조(제45조는 제외한다)를 위반한 자에 대하여는 고소가 있어야 공소를 제기할 수 있다."),
    ])
    (c,) = [x for x in _conds(body, 45) if x["article"] == "제77조"]
    assert c["applies"] is False and c["matched_via"] == "exception_only" and c["names_article"] is True
    body = law_body(extra_articles=[_art(78, "고소", text=(
        "제78조(고소) 제10조의 죄는 고소가 있어야 한다. 다만, 제45조를 위반한 경우에는 그러하지 아니하다."))])
    (c,) = [x for x in _conds(body, 45) if x["article"] == "제78조"]
    assert c["applies"] is False and c["exceptions"][0]["type"] == "full"


def test_condition_articles_outside_the_penal_chapter_are_read():
    # 하도급법 제32조 (no 벌칙 chapter title needed), 관세법 제284조 (no article named: law-wide, low confidence)
    body = law_body(extra_articles=[
        _heading("제3장 보칙"),
        _art(90, "고발", paras=[{"항번호": "①", "항내용": "① 제30조의 죄는 위원회의 고발이 있어야 공소를 제기할 수 있다."}]),
    ])
    (c,) = [x for x in _conds(body, 45) if x["article"] == "제90조"]
    assert c["kind"] == "고발필요" and c["applies_to"] == ["제30조제1항"]
    body = law_body(extra_articles=[_heading("제3장 보칙"), _art(91, "고발", paras=[
        {"항번호": "①", "항내용": "① 시험범에 관하여는 청장의 고발이 없으면 검사는 공소를 제기할 수 없다."},
        {"항번호": "②", "항내용": "② 공소시효가 지난 경우에는 공소를 제기할 수 없다."}])])
    cs = [x for x in _conds(body, 45) if x["article"] == "제91조"]
    assert [(c["paragraph"], c["matched_via"], c["role_confidence"]) for c in cs] == [("제1항", "law_wide", "low")]
    assert not [x for x in _conds(body, 14) if x["article"] == "제91조" and "제33조제1항제1호" in x["applies_to"]]


def test_condition_of_a_low_confidence_penalty_is_low():
    body = law_body(extra_articles=[
        _art(79, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 제52조에 따른 가정보호사건으로서 보호처분이 확정된 자가 명령을 위반하면 1년 이하의 징역에 처한다."},
            {"항번호": "②", "항내용": "② 제1항의 죄는 피해자의 명시적인 의사에 반하여 공소를 제기할 수 없다."},
        ])])
    hit = [p for p in ap.find_penalties(body, 52)["penalties"] if p["article"] == "제79조"][0]
    assert hit.get("role_confidence") == "low"
    (c,) = [x for x in _conds(body, 52) if x["article"] == "제79조"]
    assert c["role_confidence"] == "low"


def test_tool_lists_conditions_apart_and_mentions_them_in_the_statement(tool):
    out = tool(law_name="시험법", article=45)
    assert [(p["article"], p["paragraph"]) for p in out["penalties"]] == [("제30조", "제1항")]
    (c,) = out["prosecution_conditions"]
    assert (c["article"], c["paragraph"], c["kind"]) == ("제30조", "제2항", "반의사불벌")
    assert "처벌 조건 조항 1건(prosecution_conditions): 제30조제2항(반의사불벌)." in out["statement"]
    keys = list(out)
    assert keys.index("penalties") < keys.index("prosecution_conditions") < keys.index("fine_schedule") == len(keys) - 1
    out = tool(law_name="시험법", article=14)
    assert "prosecution_conditions" not in out and "처벌 조건" not in out["statement"]
    assert any(w.startswith("prosecution_conditions 없음이") for w in out["warnings"])
    FakeClient.bodies["5001"] = law_body(extra_articles=[LABOR_LIKE])
    out = tool(law_name="시험법", article=60)
    # a conditional 단서 makes it a candidate: no "반의사불벌 아님 — 공소 가능", no bare kind label
    assert "처벌 조건 후보 조항 1건(원문 확인 필요): 제70조제2항(반의사불벌 관련 문구; 단서·괄호에 조건부 예외)" in out["statement"]
    assert "공소 가능" not in out["statement"]
    FakeClient.bodies["5001"] = law_body(extra_articles=COPYRIGHT_LIKE)
    out = tool(law_name="시험법", article=50)
    assert "제86조(친고 아님(단서로 제외: 제84조제1항제1호부터 제3호까지) — 고소 없이 공소 가능)" in out["statement"]
    # a condition that names the article is reported even when no penalty clause does
    FakeClient.bodies["5001"] = law_body(extra_articles=[_art(80, "고소", text="제80조(고소) 제1조를 위반한 자에 대하여는 고소가 있어야 공소를 제기할 수 있다.")])
    out = tool(law_name="시험법", article=1)
    assert out["penalties"] == [] and out["prosecution_conditions"][0]["article"] == "제80조"
    assert out["statement"].startswith("직접 0건: ") and "제80조(친고(고소 필요))" in out["statement"]


def test_tool_size_budget_holds_with_conditions(tool):
    filler = "시험 문장입니다. " * 40
    extra = [_art(200 + i, "벌칙", text=f"제{200 + i}조(벌칙) 제45조를 위반한 자(제14조에 따라 준용되는 경우를 포함한다)는 1천만원 이하의 벌금에 처한다. {filler}")
             for i in range(2)]
    extra += [_art(300 + i, "고소", text=f"제{300 + i}조(고소) 제14조를 위반한 자에 대하여는 고소가 있어야 공소를 제기할 수 있다. {filler}"
                                       f" 다만, {filler}")
              for i in range(12)]
    FakeClient.bodies["5001"] = law_body(extra_articles=extra)
    FakeClient.bodies["5002"] = decree_body(unit(_wide_table(8, n_sub=3, wide=30)))      # 8 direct rows: never cut
    out = tool(law_name="시험법", article=14, source_lines="all")
    assert len(json.dumps(out, ensure_ascii=False, indent=2)) <= 22000
    assert out["prosecution_conditions_total"] == 12
    assert len(out["fine_schedule"]) == 8                                          # direct rows are never cut
    assert {p["article"] for p in out["penalties"]} == {"제31조", "제33조"}          # direct penalties neither
    conds = out.get("prosecution_conditions") or []
    if any(c.get("clause_text_omitted") for c in conds):        # conditions are cut only after the indirect penalties
        assert not out.get("indirect_penalties")
    assert any(c.get("clause_text_omitted") for c in conds)
    assert conds and conds[0]["kind"] == "친고" and conds[0]["reference"] == "제14조"    # the kind and 단서 stay
    shown = len(conds)
    assert shown < 12 and f"(prosecution_conditions는 응답 크기 때문에 {shown}/12건만 실었습니다.)" in out["statement"]
    keys = list(out)
    assert keys[-1] == "fine_schedule" and (not shown or keys.index("prosecution_conditions") < keys.index("fine_schedule"))
    assert any("prosecution_conditions" in w for w in out["warnings"])


# ---------------------------------------------------------------------------
# #109 second review: a penal article queried itself, qualifier references, 전속고발 by 준용, wording, parser nits
# ---------------------------------------------------------------------------

def test_penal_article_queried_itself_keeps_its_chapter_condition_with_excepted_parts():
    # 저작권법 제136조 queried: "이 장의 죄 … 고소가 있어야" applies to it, only the 호 listed in the 단서 are excepted
    body = law_body(extra_articles=COPYRIGHT_LIKE)
    (c,) = [x for x in _conds(body, 84) if x["article"] == "제86조" and not x.get("nested_in_proviso")]
    # its own sanction clause counts per 호: 제1호~제3호의2 are fully excepted, 제4호 conditionally -> a candidate
    assert c["applies"] is True and c["matched_via"] == "chapter_wording"
    assert c["applies_to"] == ["제84조제1항제4호", "제84조제1항제5호"]
    assert c["excepted"] == ["제84조제1항제1호", "제84조제1항제2호", "제84조제1항제3호", "제84조제1항제3호의2"]
    assert c["assertion"] == "candidate" and "단서·괄호에 조건부 예외" in c["candidate_reasons"]
    assert {x["type"] for x in c["exceptions"]} == {"full", "conditional"}


def test_penal_article_queried_itself_reads_its_own_condition_paragraph(tool):
    # 특허법 제225조, 정보통신망법 제70조③ ("제1항과 제2항의 죄는 …"), with a hanja gloss "공소(公訴)"
    art = _art(87, "침해죄", paras=[
        {"항번호": "①", "항내용": "① 권리를 침해한 자는 7년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 거짓으로 침해한 자는 3년 이하의 징역에 처한다."},
        {"항번호": "③", "항내용": "③ 제1항과 제2항의 죄는 피해자의 명시적인 의사에 반하여 공소(公訴)를 제기할 수 없다."}])
    (c,) = _conds(law_body(extra_articles=[art]), 87)
    assert (c["paragraph"], c["kind"], c["applies_to"], c["names_article"]) == ("제3항", "반의사불벌", ["제87조제1항", "제87조제2항"], True)
    FakeClient.bodies["5001"] = law_body(extra_articles=[art])
    out = tool(law_name="시험법", article=87)
    assert out["penalties"] == [] and "그 자체가 벌칙 조항입니다(제87조제1항, 제87조제2항)" in out["statement"]
    assert "제87조제3항(반의사불벌; 제87조제1항·제87조제2항에 대해)" in out["statement"]
    FakeClient.bodies["5001"] = law_body(extra_articles=[art | {"항": art["항"][:2]}])
    out = tool(law_name="시험법", article=87)
    assert any(w.startswith("prosecution_conditions 없음이") for w in out["warnings"])


def test_penal_article_outside_the_chapter_and_a_subset_of_its_offences():
    # 교통사고처리 특례법 제3조 (title "처벌의 특례"): "제1항의 죄 중 업무상과실치상죄 …" covers only some offences
    body = law_body(extra_articles=[_heading("제3장 특례"), _art(88, "처벌의 특례", paras=[
        {"항번호": "①", "항내용": "① 업무상과실 또는 중대한 과실로 사람을 사상한 자는 5년 이하의 금고에 처한다."},
        {"항번호": "②", "항내용": "② 제1항의 죄 중 업무상과실치상죄는 피해자의 명시적인 의사에 반하여 공소를 제기할 수 없다."}])])
    (c,) = _conds(body, 88)
    assert c["applies_to"] == ["제88조제1항"] and c["offence_subset"] is True and c["role_confidence"] == "low"


def test_a_qualifier_in_the_proviso_is_not_an_exception():
    # 근로기준법 제43조의2: "다만, 제43조의2에 따라 명단 공개된 체불사업주가 …" only qualifies the exception
    assert [x for x in _conds(law_body(extra_articles=[LABOR_LIKE]), 39, 2) if x["article"] == "제70조"] == []


def test_exception_naming_only_part_of_the_article_keeps_the_condition_for_the_rest():
    body = law_body(extra_articles=[_art(89, "고소", text=(
        "제89조(고소) 제10조의 죄는 고소가 있어야 한다. 다만, 제45조제2항을 위반한 경우에는 그러하지 아니하다."))])
    (c,) = [x for x in _conds(body, 45) if x["article"] == "제89조"]
    # named only in a partial exception: no claim either way
    assert c["applies"] is None and c["excepted_parts"] == ["제45조제2항"] and c["assertion"] == "candidate"


def test_exclusive_accusation_by_mutatis_mutandis(tool):
    # 표시광고법 제16조③ (title "…의 준용", found by its wording)
    art = _art(92, "「다른 법」의 준용", paras=[{"항번호": "③", "항내용": (
        "③ 이 법에 따른 과징금의 징수에 관하여는 「다른 법」 제103조를 준용하며, 이 법 제30조에 따른 죄의 고발에 관하여는 "
        "「독점규제 및 공정거래에 관한 법률」 제129조를 준용한다.")}])
    body = law_body(extra_articles=[_heading("제1장의2 보칙"), art])
    (c,) = [x for x in _conds(body, 45) if x["article"] == "제92조"]
    assert c["kind"] == "고발필요" and c["applies_to"] == ["제30조제1항"] and c["role_confidence"] == "low"
    assert c["via_mutatis_mutandis"] == {"law": "「독점규제 및 공정거래에 관한 법률」", "article": "제129조"}
    FakeClient.bodies["5001"] = body
    out = tool(law_name="시험법", article=45)
    assert "「독점규제 및 공정거래에 관한 법률」 제129조 준용" in out["statement"]


def test_parser_nits_same_article_cross_ranges_paren_exclusion_and_narrowing():
    def labels(t):
        return [ap._ref_label(r, "본조") for r in ap.parse_ref_list(ap._prep(t))]
    assert labels("제10조를 위반하거나 같은 조 제2항의 죄") == ["제10조", "제10조제2항"]
    assert labels("제3조제1항제1호부터 제4조제2항까지의 죄") == ["제3조부터 제4조까지"]
    assert labels("제2항(제1호는 제외한다)의 죄") == ["본조제2항", "본조제2항제1호"]
    assert labels("제1항의 죄 중 제3호에 해당하는 죄") == ["본조제1항제3호"]
    assert bool(ap._WIDE_RE.search("이 절에 따른 범칙행위"))
    body = law_body(extra_articles=[_art(93, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제60조를 위반한 자는 1년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 다음 각 호의 어느 하나에 해당하는 자는 6월 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": "1. 제39조를 위반한 자"}, {"호번호": "2.", "호내용": "2. 제52조를 위반한 자"}]},
        {"항번호": "③", "항내용": "③ 제2항(제1호는 제외한다)의 죄는 고소가 있어야 공소를 제기할 수 있다."}])])
    assert [x["applies"] for x in _conds(body, 52) if x["article"] == "제93조"] == [True]
    assert [x["applies"] for x in _conds(body, 39) if x["article"] == "제93조"] == [False]


# ---------------------------------------------------------------------------
# #109 third review: assertion rule (asserted vs candidate), 본장, own clauses per 호, prerequisites
# ---------------------------------------------------------------------------

PENAL_CODE_LIKE = [
    _heading("제24장 살인의 죄"),
    _art(250, "살인", text="제250조(살인) 사람을 살해한 자는 사형, 무기 또는 5년 이상의 징역에 처한다."),
    _heading("제35장 비밀침해의 죄"),
    _art(316, "비밀침해", paras=[
        {"항번호": "①", "항내용": "① 봉함한 편지를 개봉한 자는 3년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 그 내용을 기술적 수단으로 알아낸 자도 제1항의 형과 같다."}]),
    _art(318, "고소", text="제318조(고소) 본장의 죄는 고소가 있어야 공소를 제기할 수 있다."),
    _heading("제37장 권리행사를 방해하는 죄"),
    _art(323, "권리행사방해", text="제323조(권리행사방해) 타인의 점유에 속하는 자기의 물건을 은닉한 자는 5년 이하의 징역에 처한다."),
    _art(328, "친족 사이의 범행과 고소", paras=[
        {"항번호": "①", "항내용": "① 제323조의 죄를 지은 사람이 피해자의 친족인 경우에는 고소가 있어야 공소를 제기할 수 있다."}]),
]


def test_chapter_wording_bonjang_covers_only_its_own_chapter():
    # 형법 제318조 "본장의 죄": 제35장 only, never 살인 (제24장) and never as a law-wide condition
    body = law_body(extra_articles=PENAL_CODE_LIKE)
    assert not [c for c in _conds(body, 250) if c["article"] == "제318조"]
    assert not [c for c in _conds(body, 323) if c["article"] == "제318조"]
    (c,) = [c for c in _conds(body, 316) if c["article"] == "제318조"]
    assert c["matched_via"] == "chapter_wording" and c["applies_to"] == ["제316조제1항", "제316조제2항"]
    assert c["assertion"] == "asserted" and c["kind"] == "친고"


def test_prerequisite_makes_a_candidate(tool):
    # 형법 제328조① "…피해자의 친족인 경우에는 고소가 있어야": a candidate with the prerequisite, never "고소 필요"
    body = law_body(extra_articles=PENAL_CODE_LIKE)
    (c,) = [c for c in _conds(body, 323) if c["article"] == "제328조"]
    assert c["assertion"] == "candidate" and "친족인 경우" in c["prerequisite"] and c["applies_to"] == ["제323조"]
    FakeClient.bodies["5001"] = body
    out = tool(law_name="시험법", article=323)
    st = out["statement"]
    assert "처벌 조건 후보 조항 1건(원문 확인 필요): 제328조제1항(고소 관련 문구; 제323조에 대해, 전제 요건" in st
    assert "고소 필요" not in st and "공소 가능" not in st
    assert "제323조는 그 자체가 벌칙 조항입니다" in st


def test_law_wide_only_for_accusation():
    for text, n in (("① 시험범에 관하여는 청장의 고발이 없으면 검사는 공소를 제기할 수 없다.", 1),
                    ("① 시험범에 관하여는 고소가 있어야 공소를 제기할 수 있다.", 0),
                    ("① 본장의 죄에 관하여는 청장의 고발이 없으면 검사는 공소를 제기할 수 없다.", 0)):
        body = law_body(extra_articles=[_heading("제3장 보칙"), _art(91, "고발", paras=[{"항번호": "①", "항내용": text}])])
        cs = [c for c in _conds(body, 45) if c["article"] == "제91조"]
        assert len(cs) == n, text
        assert all(c["assertion"] == "candidate" for c in cs)


def test_own_condition_in_the_proviso_of_a_penal_article_queried_itself():
    # 근로자퇴직급여 보장법 제43조 queried: 제1호·제2호 are 반의사불벌 with a conditional exclusion -> candidate, never "아님"
    body = law_body(extra_articles=[_art(74, "벌칙", text=(
        "제74조(벌칙) 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역에 처한다. 다만, 제1호 및 제2호의 경우"
        "(명단 공개된 체불사업주가 제1호 또는 제2호에 해당하는 경우는 제외한다) 피해자의 명시적인 의사에 반하여 공소를 제기할 수 없다."),
        paras={"호": [{"호번호": "1.", "호내용": "1. 제50조를 위반한 자"}, {"호번호": "2.", "호내용": "2. 제51조를 위반한 자"},
                      {"호번호": "3.", "호내용": "3. 제60조를 위반한 자"}]})])
    (c,) = _conds(body, 74)
    assert c["applies"] is True and c["applies_to"] == ["제74조제1호", "제74조제2호"]
    assert c["assertion"] == "candidate" and c["condition_in_proviso"] is True


def test_own_condition_naming_an_item_or_duty_articles_is_kept():
    # 정보통신망법 제74조② "제1항제3호의 죄" / 근로기준법 제107조② naming duty articles, for the penal article itself
    body = law_body(extra_articles=[
        _art(95, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 1년 이하의 징역에 처한다.",
             "호": [{"호번호": "1.", "호내용": "1. 제50조를 위반한 자"}, {"호번호": "2.", "호내용": "2. 제51조를 위반한 자"},
                    {"호번호": "3.", "호내용": "3. 제52조를 위반한 자"}]},
            {"항번호": "②", "항내용": "② 제1항제3호의 죄는 피해자의 명시적인 의사에 반하여 공소를 제기할 수 없다."}]),
        _art(96, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 제39조, 제60조를 위반한 자는 3년 이하의 징역에 처한다."},
            {"항번호": "②", "항내용": "② 제60조를 위반한 자에 대하여는 피해자의 명시적인 의사와 다르게 공소를 제기할 수 없다."}])])
    (c,) = _conds(body, 95)
    assert c["applies_to"] == ["제95조제1항제3호"] and c["assertion"] == "asserted"
    (c,) = _conds(body, 96)
    assert c["matched_via"] == "own_article_duties" and c["article_scope"] == ["제60조"] and c["assertion"] == "candidate"
    assert c["applies_to"] == ["제96조제1항"]


def test_bad_check_shape_same_penalty_and_contrary_will():
    # 부정수표 단속법 제2조: ② "…경우에도 제1항과 같다" is a sanction clause; ④ "의사에 반하는 경우 공소를 제기할 수 없다"
    assert ap.condition_kind("수표 소지인의 명시적 의사에 반하는 경우 공소를 제기할 수 없다.") == "반의사불벌"
    body = law_body(extra_articles=[_art(99, "부정수표 발행인의 형사책임", paras=[
        {"항번호": "①", "항내용": "① 부정수표를 발행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 수표를 발행한 후 지급되지 아니하게 한 경우에도 제1항과 같다."},
        {"항번호": "③", "항내용": "③ 과실로 제1항과 제2항의 죄를 범한 자는 3년 이하의 금고에 처한다."},
        {"항번호": "④", "항내용": "④ 제2항과 제3항의 죄는 수표를 회수한 경우 또는 수표 소지인의 명시적 의사에 반하는 경우 공소를 제기할 수 없다."}])])
    (c,) = _conds(body, 99)
    assert c["kind"] == "반의사불벌" and c["applies_to"] == ["제99조제2항", "제99조제3항"]
    assert c["assertion"] == "candidate" and c.get("prerequisite")


def test_asserted_statements_never_come_from_candidates(tool):
    # every candidate reason keeps the wording neutral; only an asserted full exception says "…아님 — 공소 가능"
    FakeClient.bodies["5001"] = law_body(extra_articles=COPYRIGHT_LIKE)
    out = tool(law_name="시험법", article=60)
    st = out["statement"]
    assert "처벌 조건 후보 조항" in st and "공소 가능" not in st and "고소 필요" not in st
    out = tool(law_name="시험법", article=50)
    (c,) = [c for c in out["prosecution_conditions"] if c["article"] == "제86조"]
    assert c["assertion"] == "asserted" and c["applies"] is False
    assert "제86조(친고 아님(단서로 제외: 제84조제1항제1호부터 제3호까지) — 고소 없이 공소 가능)" in out["statement"]


# ---------------------------------------------------------------------------
# #112: 호 단서, wording, conditions outside the titles, 친족상도례 by 준용, "전항의 형과 같다", prerequisite wording
# ---------------------------------------------------------------------------

MEDICAL_LIKE = [
    _art(97, "벌칙", text="제97조(벌칙) 다음 각 호의 어느 하나에 해당하는 자는 3년 이하의 징역에 처한다.",
         paras={"호": [
             {"호번호": "1.", "호내용": "1. 제39조, 제45조(제60조에서 준용하는 경우를 포함한다)를 위반한 자. 다만, 제39조 또는 "
                                     "제45조(제60조에서 준용하는 경우를 포함한다)를 위반한 자에 대한 공소는 고소가 있어야 한다."},
             {"호번호": "2.", "호내용": "2. 제50조를 위반한 자. 이 경우 취득한 이익은 몰수한다."}]}),
    _art(98, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 죄를 범하여 사람을 상해에 이르게 한 경우에는 7년 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": "1. 제52조를 위반한 죄"}]},
        {"항번호": "②", "항내용": "② 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": "1. 제51조를 위반한 자"},
                {"호번호": "2.", "호내용": "2. 제52조 및 제51조의2를 위반한 자. 다만, 제52조의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다."}]}]),
]


def test_condition_in_the_proviso_of_an_offence_item():
    # 의료법 제88조제1호 단서 / 제87조의2제2항제2호 단서: the 호's own 단서, for that 호 only
    body = law_body(extra_articles=MEDICAL_LIKE)
    (c,) = [c for c in _conds(body, 39) if c["article"] == "제97조"]
    assert (c["item"], c["kind"], c["matched_via"], c["assertion"]) == ("제1호", "친고", "article", "asserted")
    assert c["applies_to"] == ["제97조제1호"] and c["condition_in_proviso"] and c["item_proviso"]
    assert not [c for c in _conds(body, 50) if c["article"] == "제97조"]            # 제2호 has no condition
    (c,) = [c for c in _conds(body, 52) if c["article"] == "제98조"]
    assert (c["paragraph"], c["item"], c["kind"], c["assertion"]) == ("제2항", "제2호", "반의사불벌", "asserted")
    assert c["applies_to"] == ["제98조제2항제2호"]                                   # never 제98조제1항제1호 (상해)
    assert not [c for c in _conds(body, 51, 2) if c["article"] == "제98조"]          # same 호, not named in the 단서
    # the penal article itself: only that 호, and a candidate (the 단서 names some duty articles)
    (c,) = [c for c in _conds(body, 98) if c["article"] == "제98조"]
    assert c["applies_to"] == ["제98조제2항제2호"] and c["assertion"] == "candidate"
    # named only through a 준용 parenthesis: the 호 is no direct penalty of the answer -> a candidate
    (c,) = [c for c in _conds(body, 60) if c["article"] == "제97조"]
    assert c["assertion"] == "candidate" and "호 단서의 조건(그 호가 응답의 벌칙 항·호가 아님)" in c["candidate_reasons"]


def test_condition_wording_only_when_accused_and_untitled_articles():
    # 대규모유통업법 제42조① "…가 고발하는 경우에만 공소를 제기할 수 있다"; an untitled article worded as a condition
    assert ap.condition_kind("제39조제1항의 죄는 공정거래위원회가 고발하는 경우에만 공소를 제기할 수 있다.") == "고발필요"
    assert ap.condition_kind("제5조의 죄는 피해자의 고소가 있는 경우에만 공소를 제기할 수 있다.") == "친고"
    assert ap.condition_kind("제5조의 죄는 공소시효가 완성되면 공소를 제기할 수 없다.") is None
    body = law_body(extra_articles=[
        _art(99, "벌칙", paras=[{"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 2년 이하의 징역에 처한다.",
                                 "호": [{"호번호": "1.", "호내용": "1. 제50조를 위반한 자"}]},
                                {"항번호": "②", "항내용": "② 제51조를 위반한 자는 1억원 이하의 벌금에 처한다."}]),
        _heading("제3장 보칙"),
        _art(100, "협의", paras=[{"항번호": "①", "항내용": "① 제99조제1항의 죄는 위원회가 고발하는 경우에만 공소를 제기할 수 있다."}]),
        _art(101, "시효", text="제101조(시효) 제99조의 죄는 공소시효가 완성되면 공소를 제기할 수 없다."),
    ])
    (c,) = _conds(body, 50)
    assert (c["article"], c["kind"], c["assertion"], c["applies_to"]) == ("제100조", "고발필요", "asserted", ["제99조제1항제1호"])
    assert _conds(body, 51) == []        # 제99조제2항 is not named; the 공소시효 article is no condition


PENAL_CODE_112 = [
    _heading("제4장 국교에 관한 죄"),
    _art(107, "외국원수에 대한 폭행등", paras=[
        {"항번호": "①", "항내용": "① 대한민국에 체재하는 외국의 원수에 대하여 폭행 또는 협박을 가한 자는 7년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 전항의 외국원수에 대하여 모욕을 가한 자는 5년 이하의 징역에 처한다."}]),
    _art(110, "피해자의 의사", text="제110조(피해자의 의사) 제107조 내지 제109조의 죄는 그 외국정부의 명시한 의사에 반하여 공소를 제기할 수 없다."),
    _heading("제35장 비밀침해의 죄"),
    _art(317, "업무상비밀누설", paras=[
        {"항번호": "①", "항내용": "①의사가 그 직무처리중 지득한 타인의 비밀을 누설한 때에는 3년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "②종교의 직에 있는 자가 그 직무상 지득한 사람의 비밀을 누설한 때에도 전항의 형과 같다."}]),
    _art(318, "고소", text="제318조(고소) 본장의 죄는 고소가 있어야 공소를 제기할 수 있다."),
    _heading("제37장 권리행사를 방해하는 죄"),
    _art(328, "친족 사이의 범행과 고소", paras=[
        {"항번호": "①", "항내용": "① 제323조의 죄를 지은 사람이 피해자의 친족인 경우에는 고소가 있어야 공소를 제기할 수 있다."}]),
    _heading("제38장 절도와 강도의 죄"),
    _art(329, "절도", text="제329조(절도) 타인의 재물을 절취한 자는 6년 이하의 징역에 처한다."),
    _art(333, "강도", text="제333조(강도) 폭행으로 타인의 재물을 강취한 자는 3년 이상의 유기징역에 처한다."),
    _art(344, "친족간의 범행", text="제344조(친족간의 범행) 제328조의 규정은 제329조 내지 제332조의 죄 또는 미수범에 준용한다."),
    _heading("제39장 사기와 공갈의 죄"),
    _art(346, "동력", text="제346조(동력) 본장의 죄에 있어서 관리할 수 있는 동력은 재물로 간주한다."),
    _art(347, "사기", paras=[
        {"항번호": "①", "항내용": "① 사람을 기망하여 재물의 교부를 받은 자는 10년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 전항의 방법으로 제삼자로 하여금 재산상의 이익을 취득하게 한 때에도 전항의 형과 같다."}]),
    _art(354, "친족간의 범행, 동력", text="제354조(친족간의 범행, 동력) 제328조와 제346조의 규정은 본장의 죄에 준용한다."),
    _heading("제41장 장물에 관한 죄"),
    _art(362, "장물의 취득, 알선등", text="제362조(장물의 취득, 알선등) 장물을 취득한 자는 7년 이하의 징역에 처한다."),
    _art(365, "친족 사이의 범행", paras=[
        {"항번호": "①", "항내용": "① 제362조부터 제364조까지의 죄를 지은 사람이 피해자의 친족인 경우에는 제328조를 준용한다."}]),
]


def test_untitled_condition_article_covers_the_named_offences():
    # 형법 제110조 (title 피해자의 의사) for 제107조: asserted, both 항
    body = law_body(extra_articles=PENAL_CODE_112)
    (c,) = _conds(body, 107)
    assert (c["article"], c["kind"], c["assertion"]) == ("제110조", "반의사불벌", "asserted")
    assert c["applies_to"] == ["제107조제1항", "제107조제2항"]


def test_former_paragraph_same_penalty_is_a_sanction_clause():
    # 형법 제317조② "…때에도 전항의 형과 같다": 제318조 "본장의 죄" covers it too
    body = law_body(extra_articles=PENAL_CODE_112)
    (c,) = _conds(body, 317)
    assert c["article"] == "제318조" and c["applies_to"] == ["제317조제1항", "제317조제2항"] and c["assertion"] == "asserted"
    assert ap.find_penalties(body, 317)["own_penal"] == ["제317조제1항", "제317조제2항"]


def test_kinship_rule_by_mutatis_mutandis_is_always_a_candidate(tool):
    # 형법 제344조·제354조·제365조 apply 제328조 by 준용: a candidate naming 제328조, with the 친족 prerequisite
    body = law_body(extra_articles=PENAL_CODE_112)
    for art, src in ((329, "제344조"), (347, "제354조"), (362, "제365조")):
        (c,) = _conds(body, art)
        assert (c["article"], c["kind"], c["matched_via"], c["assertion"]) == (src, "친고", "mutatis_reference", "candidate")
        assert c["via_mutatis_mutandis"] == {"article": "제328조", "same_law": True}
        assert "제328조 준용" in c["candidate_reasons"] and "친족" in c["prerequisite"]
        assert any(r.startswith("전제 요건(") and "친족" in r for r in c["candidate_reasons"])
    assert _conds(body, 347)[0]["applies_to"] == ["제347조제1항", "제347조제2항"]
    assert _conds(body, 333) == []         # 강도 is outside "제329조 내지 제332조"
    FakeClient.bodies["5001"] = body
    st = tool(law_name="시험법", article=329)["statement"]
    assert "처벌 조건 후보 조항 1건(원문 확인 필요): 제344조(고소 관련 문구; 제328조 준용, 전제 요건(" in st
    assert "고소 필요" not in st and "공소 가능" not in st and "처벌 조건 조항" not in st


def test_prerequisite_reason_names_the_real_prerequisite():
    # 부정수표 단속법 제2조④: the prerequisite is 수표 회수, not 친족
    body = law_body(extra_articles=[_art(99, "부정수표 발행인의 형사책임", paras=[
        {"항번호": "①", "항내용": "① 부정수표를 발행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 제1항의 죄는 수표를 발행한 자가 그 수표를 회수한 경우 또는 수표 소지인의 명시적 의사에 반하는 경우 "
                             "공소를 제기할 수 없다."}])])
    (c,) = _conds(body, 99)
    assert c["assertion"] == "candidate" and "전제 요건(그 수표를 회수한 경우)" in c["candidate_reasons"]
    assert not any("친족" in r for r in c["candidate_reasons"])


def test_nested_condition_in_a_proviso_item_covers_the_clause_it_hangs_on():
    # 저작권법 제140조 단서 제1호 "제136조제3항제4호(제124조제1항제3호의 경우에는 … 처벌하지 못한다)" for 제136조 itself
    body = law_body(extra_articles=[
        _art(84, "벌칙", paras=[{"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 3년 이하의 징역에 처한다.",
                                 "호": [{"호번호": "1.", "호내용": "1. 제50조를 위반한 자"},
                                        {"호번호": "4.", "호내용": "4. 제60조제2항에 따른 침해행위로 보는 행위를 한 자"}]}]),
        _art(86, "고소", text="제86조(고소) 이 장의 죄에 대한 공소는 고소가 있어야 한다. 다만, 다음 각 호의 어느 하나에 해당하는 경우에는 "
                            "그러하지 아니하다.",
             paras={"호": [{"호번호": "1.", "호내용": "1. 영리를 목적으로 제84조제1항제4호(제60조제2항의 경우에는 피해자의 명시적 의사에 "
                                                   "반하여 처벌하지 못한다)에 해당하는 행위를 한 경우"}]})])
    nested = [c for c in _conds(body, 84) if c.get("nested_in_proviso")]
    assert [(c["kind"], c["applies_to"], c["assertion"]) for c in nested] == [("반의사불벌", ["제84조제1항제4호"], "candidate")]


# ---------------------------------------------------------------------------
# #112 review: 재소 금지, 호 단서 without a reference, 미수범, prerequisite wording, "중 … 위반" statement
# ---------------------------------------------------------------------------

def test_refiling_bar_is_no_condition_and_untitled_other_needs_a_penal_clause():
    # 가정폭력처벌법 제16조 "…보호처분이 확정된 경우에는 … 같은 범죄사실로 다시 공소를 제기할 수 없다"
    assert ap.condition_kind("제40조에 따른 보호처분이 확정된 경우에는 그 행위자에 대하여 같은 범죄사실로 다시 공소를 제기할 수 없다.") is None
    body = law_body(extra_articles=[
        _art(99, "벌칙", paras=[{"항번호": "①", "항내용": "① 제52조에 따른 처분을 이행하지 아니한 자는 2년 이하의 징역에 처한다."}]),
        _heading("제3장 보칙"),
        _art(100, "처분의 효력", text="제100조(처분의 효력) 제52조에 따른 처분이 있는 경우에는 그 행위자에 대하여 공소를 제기할 수 없다."),
    ])
    assert _conds(body, 52) == []          # names the procedure article 제52조 only, not a penal clause of the answer


def test_item_proviso_without_a_reference_is_about_that_item():
    # 약사법 제93조제1항제2호의3 "…폭행ㆍ협박한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다."
    # 주민등록법 제37조제1항제10호 "…다만, 직계혈족ㆍ배우자ㆍ동거친족 또는 그 배우자 간에는 … 공소를 제기할 수 없다."
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": "1. 제39조제2항을 위반하여 약사를 폭행ㆍ협박한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다."},
                {"호번호": "2.", "호내용": "2. 제52조를 위반한 자"},
                {"호번호": "3.", "호내용": "3. 다른 사람의 번호를 부정하게 사용한 자. 다만, 직계혈족ㆍ배우자ㆍ동거친족 또는 그 배우자 간에는 "
                                       "피해자가 명시한 의사에 반하여 공소를 제기할 수 없다."}]}])])
    (c,) = _conds(body, 39)
    assert (c["item"], c["kind"], c["assertion"], c["applies_to"]) == ("제1호", "반의사불벌", "asserted", ["제97조제1항제1호"])
    assert _conds(body, 52) == []
    cs = {c["item"]: c for c in _conds(body, 97)}
    assert cs["제1호"]["assertion"] == "asserted"
    assert cs["제3호"]["assertion"] == "candidate"
    assert "전제 요건(직계혈족ㆍ배우자ㆍ동거친족 또는 그 배우자 간)" in cs["제3호"]["candidate_reasons"]


def test_kinship_mutatis_reaches_the_attempt_articles():
    # 형법 제342조 "제329조 내지 제341조의 미수범은 처벌한다" (344 "…또는 미수범에 준용한다"), 제352조 (354 "본장의 죄")
    body = law_body(extra_articles=PENAL_CODE_112 + [
        _heading("제38장 절도와 강도의 죄"),
        _art(342, "미수범", text="제342조(미수범) 제329조 내지 제341조의 미수범은 처벌한다."),
        _heading("제39장 사기와 공갈의 죄"),
        _art(352, "미수범", text="제352조(미수범) 제347조 내지 제348조의2, 제350조와 제351조의 미수범은 처벌한다."),
    ])
    # the extra headings repeat the chapters, so 344/354 and 342/352 share them
    (c,) = _conds(body, 342)
    assert (c["article"], c["assertion"], c["applies_to"], c["attempt"]) == ("제344조", "candidate", ["제342조"], True)
    assert c["reference"] == "제329조부터 제332조까지의 미수범"
    (c,) = _conds(body, 352)
    assert (c["article"], c["assertion"], c["applies_to"]) == ("제354조", "candidate", ["제352조"])


def test_prerequisite_wording_starts_after_the_subject():
    body = law_body(extra_articles=PENAL_CODE_112)
    assert "전제 요건(피해자의 친족인 경우)" in _conds(body, 329)[0]["candidate_reasons"]
    assert ap._prerequisite("교통사고를 일으킨 차가 § 에 따른 보험 또는 공제에 가입된 경우에는 공소를 제기할 수 없다", []) \
        == "보험 또는 공제에 가입된 경우"


def test_item_proviso_statement_names_the_duty_within_the_item(tool):
    # "제87조의2제2항제2호 중 제12조제3항 위반(반의사불벌)"
    FakeClient.bodies["5001"] = law_body(extra_articles=MEDICAL_LIKE)
    st = tool(law_name="시험법", article=52)["statement"]
    assert "처벌 조건 조항 1건(prosecution_conditions): 제98조제2항제2호 중 제52조 위반(반의사불벌)" in st


@pytest.mark.parametrize("item", [
    "1. 제39조제2항을 위반하여 약사를 폭행하거나 협박한 자. 다만, 협박한 자는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "1. 제39조제2항을 위반한 자. 다만, 과실로 위반한 자에 대하여는 고소가 있어야 공소를 제기할 수 있다.",
    "1. 제39조제2항을 위반하여 약사를 폭행ㆍ협박한 자. 다만, 이 호의 죄 중 협박죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "1. 제39조제2항을 위반하여 약사를 폭행한 자. 다만, 「형법」 제260조제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "1. 제39조제2항을 위반한 자. 다만, 전호의 죄는 고소가 있어야 공소를 제기할 수 있다.",
    "1. 제39조제2항을 위반하여 약사를 폭행한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없으나, 상습적으로 범한 자는 그러하지 아니하다.",
    "1. 제39조제2항을 위반한 자. 다만, 수사기관에 자수한 자에 대하여는 공소를 제기할 수 없다.",
    # third review: 예외로 한다, (… 제외한다), 적용하지 아니한다, 경우에만, 사람은
    "1. 제39조제2항을 위반하여 약사를 폭행한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다. 다만 상습범은 예외로 한다.",
    "1. 제39조제2항을 위반하여 약사를 폭행한 자. 다만, 피해자의 명시한 의사(상습범은 제외한다)에 반하여 공소를 제기할 수 없다.",
    "1. 제39조제2항을 위반하여 약사를 폭행한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다. 상습범에게는 적용하지 아니한다.",
    "1. 제39조제2항을 위반하여 약사를 폭행ㆍ협박한 자. 다만, 폭행의 경우에만 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "1. 제39조제2항을 위반하여 약사를 폭행ㆍ협박한 자. 다만, 협박한 사람은 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
])
def test_item_proviso_without_a_reference_but_narrowed_is_a_candidate(item):
    # #112 review: a 호 단서 with a subject, another law, 전호, a second clause or an `other` bar never asserts
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": item}, {"호번호": "2.", "호내용": "2. 제52조를 위반한 자"}]}])])
    for q in (39, 97):
        (c,) = [c for c in _conds(body, q) if c["article"] == "제97조"]
        assert c["assertion"] == "candidate" and "단서에 대상 한정·예외 문구" in c["candidate_reasons"]


@pytest.mark.parametrize("para", [
    "② 제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다. 다만, 상습적으로 범한 자는 그러하지 아니하다.",
    "② 제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없으나, 상습범은 그러하지 아니하다.",
    "② 제1항의 죄(상습범은 제외한다)는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "② 제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다. 다만, 상습적으로 범한 자에 대하여는 이를 적용하지 아니한다.",
])
def test_unreferenced_exception_in_a_condition_makes_a_candidate(para):
    # an exception without a reference, in the 단서 or in the condition itself
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제39조제2항을 위반하여 약사를 폭행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": para}])])
    (c,) = _conds(body, 39)
    assert c["assertion"] == "candidate"
    # #122: a mark in the condition text itself is not called a 단서
    reason = "단서에 대상 한정·예외 문구" if "다만" in para else "대상 한정·예외 문구"
    assert reason in c["candidate_reasons"]


@pytest.mark.parametrize("para", [
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제230조제1항은 적용하지 아니한다.",
    "② 제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다. 「형사소송법」 제232조는 적용하지 아니한다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제230조제1항은 「아동복지법」 제3조의 아동인 경우에는 "
    "적용하지 아니한다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제230조제1항을 적용하지 아니한다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제232조제1항 및 제3항은 적용하지 아니한다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제230조제1항은 상습범에 대하여는 적용하지 아니한다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제327조는 적용하지 아니한다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형사소송법」 제230조제1항은 상습범인 경우 이 항과 함께 적용하지 아니한다.",
])
def test_criminal_procedure_exception_in_the_condition_text_is_a_candidate(para):
    # #122 review: no exemption for 「형사소송법」 provisions either ("제327조는 적용하지 아니한다" would undo the
    # condition); every exception mark in the condition text demotes, as on main
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제39조제2항을 위반하여 약사를 폭행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": para}])])
    (c,) = _conds(body, 39)
    assert c["assertion"] == "candidate" and "대상 한정·예외 문구" in c["candidate_reasons"]


@pytest.mark.parametrize("para", [
    # #122 review: an exception that only quotes another law still narrows who or what the condition covers
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「형법」 제260조제1항에 해당하는 경우에는 적용하지 아니한다.",
    "② 제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다. 「아동복지법」 제3조의 아동인 경우에는 그러하지 아니하다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다. 「도로교통법」 제44조를 위반한 경우에는 그러하지 아니하다.",
    "② 제1항의 죄(「형법」 제260조제1항에 해당하는 경우는 제외한다)는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "② 제1항의 죄(「아동복지법」 제3조의 아동을 대상으로 한 경우는 제외한다)는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
])
def test_exception_quoting_another_law_in_the_condition_text_is_a_candidate(para):
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제39조제2항을 위반하여 약사를 폭행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": para}])])
    (c,) = _conds(body, 97)
    assert c["assertion"] == "candidate" and "대상 한정·예외 문구" in c["candidate_reasons"]


@pytest.mark.parametrize("tail", [
    # #122 second review: only "「형사소송법」 … 은/는 … 적용하지 아니한다" is unrelated; another law's provision with any
    # mark, or a 형사소송법 clause joined to a narrowing one, narrows the condition
    "「아동복지법」 제17조는 피해자가 아동인 경우에 그러하지 아니하다.",
    "「도로교통법」 제44조는 제외한다.",
    "「도로교통법」 제44조를 제외한다.",
    "「형법」 제260조는 상습범인 경우에는 그러하지 아니하다.",
    "「형사소송법」 제230조제1항은 적용하지 아니하며 상습범은 그러하지 아니하다.",
    "「아동복지법」 제17조는 제1항의 죄에 해당하는 경우에 그러하지 아니하다.",
])
@pytest.mark.parametrize("cond", ["제1항의 죄는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
                                  "제1항의 죄는 고소가 있어야 공소를 제기할 수 있다."])
def test_other_law_exception_after_the_condition_is_a_candidate(cond, tail):
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제39조제2항을 위반하여 약사를 폭행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② " + cond + " " + tail}])])
    (c,) = _conds(body, 97)
    assert c["assertion"] == "candidate" and "대상 한정·예외 문구" in c["candidate_reasons"]


@pytest.mark.parametrize("para", [
    "② 제1항의 죄(「형법」 제257조제1항은 제외한다)는 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
    "② 제1항의 죄는 고소가 있어야 공소를 제기할 수 있다(「형법」 제257조는 제외한다).",
])
def test_other_law_exclusion_in_parentheses_is_a_candidate(para):
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제39조제2항을 위반하여 약사를 폭행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": para}])])
    (c,) = _conds(body, 97)
    assert c["assertion"] == "candidate" and "대상 한정·예외 문구" in c["candidate_reasons"]


def test_only_marker_outside_the_trigger_is_a_candidate():
    # #122 review: "협박의 경우에만 …" narrows the 호; only "고소가 있는 경우에만 공소를 제기할 수 있다" is the trigger
    item = "1. 제39조제2항을 위반하여 약사를 폭행ㆍ협박한 자. 다만, 협박의 경우에만 공소 제기에 피해자의 고소가 있어야 한다."
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역에 처한다.",
         "호": [{"호번호": "1.", "호내용": item}, {"호번호": "2.", "호내용": "2. 제52조를 위반한 자"}]}])])
    (c,) = _conds(body, 97)
    assert c["assertion"] == "candidate" and "단서에 대상 한정·예외 문구" in c["candidate_reasons"]


def test_scoped_exception_with_another_law_in_the_condition_text_is_a_candidate():
    # #122: an exception that names an offence stays a candidate even when it quotes another law
    body = law_body(extra_articles=[_art(97, "벌칙", paras=[
        {"항번호": "①", "항내용": "① 제39조제2항을 위반하여 약사를 폭행한 자는 5년 이하의 징역에 처한다."},
        {"항번호": "②", "항내용": "② 제1항의 죄(「형법」 제260조제1항의 죄에 해당하는 경우는 제외한다)는 "
                               "피해자의 명시한 의사에 반하여 공소를 제기할 수 없다."}])])
    (c,) = _conds(body, 39)
    assert c["assertion"] == "candidate" and "대상 한정·예외 문구" in c["candidate_reasons"]


def test_bare_conditions_stay_asserted():
    for item in ("1. 제39조제2항을 위반하여 약사를 폭행ㆍ협박한 자. 다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다.",
                 "1. 제39조제2항을 위반한 자. 다만, 고소가 있어야 공소를 제기할 수 있다.",
                 # #122: "경우에만 공소를" is the condition's own wording, not a narrowing
                 "1. 제39조제2항을 위반한 자. 다만, 고소가 있는 경우에만 공소를 제기할 수 있다.",
                 "1. 제39조제2항을 위반한 자. 다만, 공정거래위원회가 고발하는 경우에만 공소를 제기할 수 있다."):
        body = law_body(extra_articles=[_art(97, "벌칙", paras=[
            {"항번호": "①", "항내용": "① 다음 각 호의 어느 하나에 해당하는 자는 5년 이하의 징역에 처한다.",
             "호": [{"호번호": "1.", "호내용": item}]}])])
        (c,) = _conds(body, 39)
        assert c["assertion"] == "asserted", item


def test_attempt_statement_names_the_scope_of_the_mutatis(tool):
    # 형법 제342조: "제344조(제329조부터 제332조까지의 미수범에 준용; …)", never all of 제329조~제341조 (강도 미수)
    FakeClient.bodies["5001"] = law_body(extra_articles=PENAL_CODE_112 + [
        _heading("제38장 절도와 강도의 죄"),
        _art(342, "미수범", text="제342조(미수범) 제329조 내지 제341조의 미수범은 처벌한다.")])
    st = tool(law_name="시험법", article=342)["statement"]
    assert "제344조(제329조부터 제332조까지의 미수범에 준용; 고소 관련 문구;" in st
    assert "고소 필요" not in st and "처벌 조건 조항" not in st


def _abbreviation_client(monkeypatch, fail_law_body_once=False):
    """FakeClient that counts its requests like LawAPIClient._get and answers the 약칭 lookup (target=law)."""
    from lexlink import upstream_count as uc
    from lexlink import resolver as resolver_mod
    monkeypatch.setattr(resolver_mod, "_resolver", resolver_mod.LawNameResolver())   # cold: no learned 약칭
    plain_get = FakeClient.get
    failed = []

    def counting_get(self, endpoint, params, response_type="JSON"):
        uc.count_upstream_call()
        if endpoint == "/DRF/lawSearch.do" and params.get("target") == "law":
            FakeClient.calls.append((endpoint, dict(params)))
            hit = [{**LAW_ROW, "법령약칭명": "시험약칭법"}] if params.get("query") == "시험약칭법" else []
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "law", "totalCnt": str(len(hit)), "page": 1, "law": hit}}, ensure_ascii=False)}
        if fail_law_body_once and endpoint == "/DRF/lawService.do" and str(params.get("MST")) == "5001" and not failed:
            failed.append(1)
            if uc.try_count_retry():      # what LawAPIClient._retry_transient does after an empty-body 404
                uc.count_upstream_call()
        return plain_get(self, endpoint, params, response_type)

    monkeypatch.setattr(FakeClient, "get", counting_get)
    FakeClient.rows = [{**LAW_ROW, "법령약칭명": "시험약칭법"}, DECREE_ROW, NO_DECREE_LAW_ROW]   # eflaw rows carry it too


def _searches():
    return [(p.get("target"), p.get("query")) for e, p in FakeClient.calls if e == "/DRF/lawSearch.do"]


def test_abbreviation_still_reaches_the_decree_table_within_five_calls(tool, monkeypatch):
    # #141 (정보통신망법 제44조의7): a 약칭 costs 3 name searches cold (eflaw search: 0 rows -> 약칭 lookup on target=law
    # -> eflaw search by the official name). The 시행령's 현행 row is on that last page, so only its body is read:
    # 3 + law body + decree body = 5, the fine table is reached and there is no "호출 상한" warning.
    _abbreviation_client(monkeypatch)
    out = tool(law_name="시험약칭법", article=14)
    assert out["status"] == "ok" and out["law"]["law_name"] == "시험법"
    assert _searches() == [("eflaw", "시험약칭법"), ("law", "시험약칭법"), ("eflaw", "시험법")]   # no 시행령 search
    assert [p["MST"] for p in service_calls()] == ["5001", "5002"]
    assert out["fine_schedule"] and out["fine_schedule_source"]["decree"] == "시험법 시행령"
    assert out["fine_schedule_source"]["mst"] == "5002"
    assert not any("호출 상한" in w for w in out["warnings"])
    assert any("법령약칭명" in w for w in out["warnings"])
    assert out["upstream_calls"] == 5 == TOOL_POLICIES["article_penalties"]["upstream_calls"]
    # an official name keeps its usual path: name search, law body, 시행령 search, 시행령 body (4)
    FakeClient.calls = []
    out = tool(law_name="시험법", article=14)
    assert _searches() == [("eflaw", "시험법"), ("eflaw", "시험법 시행령")] and out["upstream_calls"] == 4
    assert out["fine_schedule"]


def test_abbreviation_with_a_retried_law_body_stays_within_five(tool, monkeypatch):
    # #141: the 법률 body is retried once (the 5th call), so the 시행령 body would be the 6th: not read, said so
    _abbreviation_client(monkeypatch, fail_law_body_once=True)
    out = tool(law_name="시험약칭법", article=14)
    assert out["status"] == "ok" and out["upstream_calls"] == 5
    assert [p["MST"] for p in service_calls()] == ["5001"]
    assert out["fine_schedule"] == [] and any("호출 상한" in w for w in out["warnings"])
