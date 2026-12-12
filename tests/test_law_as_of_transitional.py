"""law_as_of.transitional_provisions (issue #72): 적용례/경과조치 of later amendments that name the article.

Additive only: partial_effect (possible, article_scan) and every other field must not change.
"""
import copy

import pytest

from lexlink.as_of import transitional_provisions
from test_law_as_of import BUPCHIK, as_of  # noqa: F401  (as_of is a fixture)

LATER = {
    "부칙공포일자": "20261001", "부칙공포번호": "5000",
    "부칙내용": [["부칙 <제5000호,2026.10.1>",
                "제1조(시행일) 이 법은 2027년 12월 1일부터 시행한다.",
                "제2조(적용례) 제2조의 개정규정은 이 법 시행 후 최초로 체결하는 계약부터 적용한다.",
                "제3조(경과조치) ① 이 법 시행 당시 종전의 제3조의2에 따른 처분은 그 효력을 유지한다.",
                "② 제4조부터 제6조까지의 개정규정에 관하여는 종전의 규정에 따른다.",
                "제4조(다른 법률의 개정) 형법 일부를 다음과 같이 개정한다.",
                "제2조 중 \"가\"를 \"나\"로 한다."]],
}


def tp(article, branch=0, d="20200101", unit=LATER):
    return transitional_provisions([unit], article, branch, d)


def test_names_article_only():
    got = tp(2)
    assert [(x["section"], x["kind"]) for x in got] == [("제2조(적용례)", "적용례")]
    assert got[0]["announced_date"] == "20261001" and got[0]["announcement_no"] == "5000"
    assert got[0]["bupchik"].startswith("부칙 <제5000호")
    assert tp(1) == []          # the 부칙's own 제1조 number and 시행일 clause are not provisions about 제1조
    assert tp(7) == []


def test_branch_article_and_range_and_ho_paragraph():
    assert [x["kind"] for x in tp(3, 2)] == ["경과조치"]
    assert tp(3, 0) == []       # 제3조의2 is not 제3조
    for art in (4, 5, 6):       # "제4조부터 제6조까지", item under 제3조(경과조치)
        got = tp(art)
        assert [x["section"] for x in got] == ["제3조(경과조치)"]
    assert tp(7) == []


def test_amend_instructions_and_earlier_units_are_skipped():
    assert tp(2, d="20261001") == []     # promulgated on/before the 기준일
    assert all("개정한다" not in x["text"] for x in tp(2))


def test_text_is_bounded():
    unit = copy.deepcopy(LATER)
    unit["부칙내용"] = [["부칙 <제5000호,2026.10.1>", "제2조(적용례) 제2조는 " + "가" * 2000 + "에 적용한다."]]
    x = tp(2, unit=unit)[0]
    assert len(x["text"]) == 700 and x["text_truncated"] is True


@pytest.mark.parametrize("art,branch", [(1, 0), (2, 0), (3, 2), (9, 0)])
@pytest.mark.parametrize("d", ["20180301", "20180901", "20200101"])
def test_law_as_of_partial_effect_unchanged(as_of, monkeypatch, art, branch, d):
    kw = dict(law_name="테스트법", as_of=d, article=art, article_branch=branch)
    try:
        before = as_of(**kw)
    except Exception as e:  # pragma: no cover
        pytest.skip(str(e))
    monkeypatch.setitem(BUPCHIK, ("500", "20271201"), [LATER])
    after = as_of(**kw)
    assert before.get("transitional_provisions") in ([], None)
    for k in before:
        if k in ("transitional_provisions", "caveats"):
            continue
        assert after[k] == before[k], k
    assert after.get("caveats", [])[:len(before.get("caveats", []))] == before.get("caveats", [])
    if before.get("status") == "ok" and "partial_effect" in before:
        assert after["partial_effect"] == before["partial_effect"]
        assert (after["partial_effect"].get("article_scan", {}).get("article_staged_enforcement_found")
                == before["partial_effect"].get("article_scan", {}).get("article_staged_enforcement_found"))
        assert after["partial_effect"]["possible"] == before["partial_effect"]["possible"]


def test_law_as_of_lists_transitional_for_the_article(as_of, monkeypatch):
    monkeypatch.setitem(BUPCHIK, ("500", "20271201"), [LATER])
    out = as_of(law_name="테스트법", as_of="20200101", article=2)
    assert [x["kind"] for x in out["transitional_provisions"]] == ["적용례"]
    assert any("transitional_provisions" in c for c in out["caveats"])
    # the staged-enforcement booleans see only the chosen version's own 부칙
    assert out["partial_effect"]["article_scan"]["article_staged_enforcement_found"] is False


def test_staged_example_booleans_identical_with_and_without(as_of, monkeypatch):
    # 부칙 of MST 300: "제1조의 개정규정은 … 2019년 1월 1일/2021년 1월 1일" -> staged True for 제1조
    kw = dict(law_name="테스트법", as_of="20180901", article=1)
    before = as_of(**kw)
    monkeypatch.setitem(BUPCHIK, ("500", "20271201"), [LATER])
    after = as_of(**kw)
    assert before["partial_effect"]["article_scan"]["article_staged_enforcement_found"] is True
    assert after["partial_effect"] == before["partial_effect"]
    assert after["in_force"] == before["in_force"]
