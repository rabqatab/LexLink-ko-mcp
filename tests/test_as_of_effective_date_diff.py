"""law_as_of partial_effect.effective_date_diff (issue #91). Offline, synthetic data only (no OC, no network).

The fake upstream reproduces the law.go.kr quirk measured on 2026-12-13 (근로기준법 MST 286771 제60조):
the article lookup (lawService target=eflaw, MST + efYd + JO) ignores efYd for a later 시행일 of a staged
MST and answers the unit of the MST's first 시행일, while the whole body (MST + efYd, no JO) holds the
staged text of that 시행일.
"""

import json

import pytest

import lexlink.server as server_mod
from lexlink import citation_verdicts as cv
from lexlink._helpers import SLIM_MAX_BYTES
from lexlink.as_of import article_diff_kind
from lexlink.tool_policy import TOOL_POLICIES

TODAY = "20261213"
LID = "007001"
NAME = "단계시행법"
D0, D1, D2 = "20260101", "20270101", "20280101"


def _row(mst, ef, status="연혁", pub="20251201", pubno="100", lid=LID, name=NAME):
    return {"현행연혁코드": status, "법령일련번호": mst, "법령명한글": name, "법령구분명": "법률",
            "소관부처명": "테스트부", "공포번호": pubno, "제개정구분명": "일부개정", "법령ID": lid,
            "시행일자": ef, "공포일자": pub, "법령약칭명": ""}


ROWS = [
    _row("690", "20200101", pub="20191201", pubno="90"),
    _row("700", D0, status="현행"), _row("700", D1, status="시행예정"), _row("700", D2, status="시행예정"),
    # one later date (MST 710), with a 부칙 naming 제2조 that never changes in the 시행일 bodies
    _row("710", D0, status="현행", lid="007002", name="한단계법"),
    _row("710", D1, status="시행예정", lid="007002", name="한단계법"),
    # four later dates (MST 720): the budget cannot cover them all
    _row("720", D0, status="현행", lid="007003", name="다단계법"),
    *[_row("720", ef, status="시행예정", lid="007003", name="다단계법")
      for ef in ("20270101", "20270701", "20280101", "20280701")],
]

DEL4 = "제4조 삭제 <2025.12.1>"
BODIES = {
    ("690", "20200101"): {1: "제1조(목적) 옛 목적", 2: "제2조(정의) 옛 정의"},
    ("700", D0): {1: "제1조(목적) 이 법은 목적을 정한다.", 2: "제2조(정의) 근로자란 사람이다.",
                  3: "제3조(기준) 기준은 1년이다.", 4: DEL4, 5: "제5조(특례) 특례가 있다.",
                  6: "제6조(보고) 보고한다.", 7: "제7조(벌칙) 벌금 100만원."},
    ("700", D1): {1: "제1조(목적) 이 법은   목적을 정한다.", 2: "제2조(정의) 근로자란 모든 사람이다. <개정 2025.12.1>",
                  3: "제3조(기준) 기준은 1년이다. <개정 2025.12.1>", 4: "제4조(신설) 새 의무가 있다. <신설 2025.12.1>",
                  6: "제6조 삭제 <2025.12.1>", 7: "제7조(벌칙) 벌금 100만원."},
    ("700", D2): {1: "제1조(목적) 이 법은 목적을 정한다.", 2: "제2조(정의) 근로자란 모든 사람이다. <개정 2025.12.1>",
                  3: "제3조(기준) 기준은 1년이다. <개정 2025.12.1>", 4: "제4조(신설) 새 의무가 있다. <신설 2025.12.1>",
                  6: "제6조 삭제 <2025.12.1>", 7: "제7조(벌칙) 벌금 200만원. <개정 2025.12.1>"},
    ("710", D0): {1: "제1조(목적) 처음.", 2: "제2조(정의) 같다."},
    ("710", D1): {1: "제1조(목적) 나중. <개정 2025.12.1>", 2: "제2조(정의) 같다."},
    ("720", D0): {1: "제1조 v0"},
    ("720", "20270101"): {1: "제1조 v1"}, ("720", "20270701"): {1: "제1조 v2"},
    ("720", "20280101"): {1: "제1조 v3"}, ("720", "20280701"): {1: "제1조 v4"},
}
BUPCHIK = {
    "710": [{"부칙공포일자": "20251201", "부칙공포번호": "100",
             "부칙내용": str([["부칙 <제100호,2025.12.1>",
                             "제1조(시행일) 이 법은 2026년 1월 1일부터 시행한다. 다만, 제2조의 개정규정은 "
                             "2027년 1월 1일부터 시행한다."]])}],
}


def _first_date(mst):
    return min(r["시행일자"] for r in ROWS if r["법령일련번호"] == mst)


def _unit(num, text, ef):
    return {"조문번호": str(num), "조문여부": "조문", "조문내용": text, "조문시행일자": ef, "조문변경여부": "N"}


class FakeClient:
    calls: list = []
    fail_full: dict = {}       # (mst, ef) -> error code for the whole body

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            rows = ROWS
            if params.get("LID"):
                rows = [r for r in rows if r["법령ID"] == params["LID"]]
            else:
                rows = [r for r in rows if r["법령명한글"] == params["query"].replace(" ", "")]
            if not params.get("nw"):
                rows = [r for r in rows if r["현행연혁코드"] == "현행"]
            body = {"LawSearch": {"totalCnt": str(len(rows)), "page": "1", "law": rows}}
            return {"status": "ok", "request_id": "f", "raw_content": json.dumps(body, ensure_ascii=False)}
        mst, ef, jo = params.get("MST"), params.get("efYd"), params.get("JO")
        row = next((r for r in ROWS if r["법령일련번호"] == mst and r["시행일자"] == ef), None)
        if params.get("target") != "eflaw" or row is None:
            return {"status": "error", "error_code": "NOT_FOUND", "message": "일치하는 법령이 없습니다", "request_id": "f"}
        head = {"법령명_한글": row["법령명한글"], "법령ID": row["법령ID"], "시행일자": ef, "공포일자": row["공포일자"]}
        if not jo:
            if (mst, ef) in FakeClient.fail_full:
                return {"status": "error", "error_code": FakeClient.fail_full[(mst, ef)], "message": "x", "request_id": "f"}
            units = [_unit(n, t, ef) for n, t in sorted(BODIES.get((mst, ef), {}).items())]
            body = {"법령": {"기본정보": head, "조문": {"조문단위": units},
                           "부칙": {"부칙단위": BUPCHIK.get(mst, [])}}}
            return {"status": "ok", "request_id": "f", "raw_content": json.dumps(body, ensure_ascii=False)}
        # the quirk: JO ignores efYd and answers the MST's first 시행일 unit (기본정보 keeps the requested efYd)
        first = _first_date(mst)
        num = int(jo[:4])
        body = {"법령": {"기본정보": head}}
        text = BODIES.get((mst, first), {}).get(num)
        if text:
            body["법령"]["조문"] = {"조문단위": _unit(num, text, first)}
        return {"status": "ok", "request_id": "f", "raw_content": json.dumps(body, ensure_ascii=False)}


@pytest.fixture
def as_of(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    FakeClient.calls = []
    FakeClient.fail_full = {}
    from lexlink.cache import get_cache
    get_cache().invalidate()
    server = server_mod.create_server()

    def run(**kw):
        FakeClient.calls = []
        get_cache().invalidate()
        return server._tool_manager.get_tool("law_as_of").fn(**kw)
    return run


def _diff(out):
    return out["partial_effect"]["effective_date_diff"]


def _requests():
    return len(FakeClient.calls)


BUDGET = TOOL_POLICIES["law_as_of"]["upstream_calls"]


# ---- pure comparison rule
@pytest.mark.parametrize("base,later,kind", [
    ("제1조 가", "제1조  가", None),                                        # whitespace never counts
    ("제1조 가", "제1조 나", "text"),
    ("제1조 가", "제1조 가 <개정 2025.12.1>", "tags_only"),                  # a tag-only difference is a change
    ("제1조 가 <개정 2020.1.1>", "제1조 가 〈개정 2020. 1. 1〉", None),       # same tag, other spelling
    (None, "제1조 가", "appears"),
    ("제1조 삭제 <2020.1.1>", "제1조(신설) 가", "appears"),
    ("제1조 가", None, "disappears"),
    ("제1조 가", "제1조 삭제 <2025.12.1>", "deleted"),
    (None, None, None),
])
def test_article_diff_kind(base, later, kind):
    assert article_diff_kind(base, later) == kind


# ---- no later dates
def test_no_later_dates_is_checked(as_of):
    out = as_of(law_name=NAME, as_of="20200601", article=1)
    assert out["version"]["mst"] == "690"
    diff = _diff(out)
    assert diff["checked"] is True and diff["later_dates"] == [] and diff["compared_dates"] == []
    assert diff["changes_on"] == [] and diff["not_compared"] == [] and diff["errors"] == []
    assert "다만" not in out["statement"] or "시행일 본문과 비교하면" not in out["statement"]


def test_last_date_of_staged_mst_has_no_later_dates(as_of):
    out = as_of(law_name=NAME, as_of="20280201", article=2)
    assert out["version"]["effective_date"] == D2
    assert _diff(out)["checked"] is True and _diff(out)["later_dates"] == []
    # the chosen article at a later 시행일 is read from the whole body, never from the stale JO unit
    assert out["article"]["text"].startswith("제2조(정의) 근로자란 모든 사람이다.")
    assert out["article"]["upstream_article_effective_date"] == D2


# ---- one later date, with and without a change
def test_one_later_date_with_change(as_of):
    out = as_of(law_name="한단계법", as_of=TODAY, article=1)
    diff = _diff(out)
    assert diff["later_dates"] == [D1] and diff["compared_dates"] == [D1]
    assert diff["changes_on"] == [D1] and diff["unchanged_on"] == [] and diff["checked"] is True
    assert diff["change_kinds"] == [{"date": D1, "kind": "text"}]
    assert out["in_force"] is True and out["partial_effect"]["possible"] is True
    assert "20270101에 바뀝니다" in out["statement"] and any("effective_date_diff" in c for c in out["caveats"])
    assert diff["agreement_with_article_scan"] == "diff_only"
    assert out["partial_effect"]["article_scan"]["article_staged_enforcement_found"] is False   # regex untouched
    assert _requests() <= BUDGET


def test_one_later_date_without_change_but_regex_hit_is_still_flagged(as_of):
    out = as_of(law_name="한단계법", as_of=TODAY, article=2)
    diff = _diff(out)
    assert diff["changes_on"] == [] and diff["unchanged_on"] == [D1] and diff["checked"] is True
    scan = out["partial_effect"]["article_scan"]
    assert scan["article_staged_enforcement_found"] is True                         # never cleared by the diff
    assert diff["agreement_with_article_scan"] == "scan_only"
    assert out["partial_effect"]["possible"] is True
    assert "partial_effect.article_scan 참조" in out["statement"]
    assert any("두 결과를 모두 보고합니다" in c for c in out["caveats"])
    v = cv.staged_checks(out)
    assert v["found"] is True and v["diff_clear"] is True and cv.staged_reason(v) == "staged"


# ---- several dates, mixed; the JO quirk
def test_several_dates_mixed_and_jo_quirk(as_of):
    out = as_of(law_name=NAME, as_of=TODAY, article=7)
    diff = _diff(out)
    assert diff["later_dates"] == [D1, D2] and diff["compared_dates"] == [D1, D2]
    assert diff["unchanged_on"] == [D1] and diff["changes_on"] == [D2] and diff["checked"] is True
    out2 = as_of(law_name=NAME, as_of=TODAY, article=2)
    # JO would answer the D0 unit for D1/D2 (unchanged); the whole bodies show the change on D1
    assert _diff(out2)["changes_on"] == [D1, D2] and _diff(out2)["unchanged_on"] == []
    jo_calls = [p for e, p in FakeClient.calls if e == "/DRF/lawService.do" and p.get("JO")]
    assert jo_calls == []   # neither the chosen article nor the later dates were read by JO
    assert _requests() <= BUDGET


def test_whitespace_only_is_unchanged_tags_only_is_a_change(as_of):
    assert _diff(as_of(law_name=NAME, as_of=TODAY, article=1))["changes_on"] == []
    d3 = _diff(as_of(law_name=NAME, as_of=TODAY, article=3))
    assert d3["changes_on"] == [D1, D2] and d3["change_kinds"][0]["kind"] == "tags_only"


def test_article_new_on_later_date(as_of):
    out = as_of(law_name=NAME, as_of=TODAY, article=4)
    assert out["article_deleted"] is True
    diff = _diff(out)
    assert diff["changes_on"] == [D1, D2] and diff["change_kinds"][0] == {"date": D1, "kind": "appears"}
    assert "20270101, 20280101에 바뀝니다" in out["statement"]


def test_article_deleted_or_gone_on_later_date(as_of):
    gone = _diff(as_of(law_name=NAME, as_of=TODAY, article=5))
    assert gone["changes_on"] == [D1, D2] and gone["change_kinds"][0]["kind"] == "disappears"
    deleted = _diff(as_of(law_name=NAME, as_of=TODAY, article=6))
    assert deleted["change_kinds"][0] == {"date": D1, "kind": "deleted"}


# ---- errors
def test_fetch_error_is_not_checked(as_of):
    FakeClient.fail_full = {("700", D2): "TIMEOUT"}
    out = as_of(law_name=NAME, as_of=TODAY, article=7)
    diff = _diff(out)
    assert diff["checked"] is False and diff["errors"] == [{"date": D2, "reason": "TIMEOUT"}]
    assert diff["compared_dates"] == [D1] and diff["changes_on"] == []
    assert diff["agreement_with_article_scan"] == "diff_incomplete"
    assert "모두 확인하지 못했습니다" in out["statement"]
    assert any("조회 실패 20280101" in c for c in out["caveats"])
    v = cv.staged_checks(out)
    assert v["diff_clear"] is False and cv.staged_reason(v) == "staged"


def test_chosen_whole_body_failure_falls_back_to_jo_and_does_not_trust_it(as_of):
    # chosen = (700, D2), a later 시행일: its whole body fails, the JO answer is the D0 unit
    FakeClient.fail_full = {("700", D2): "TIMEOUT"}
    out = as_of(law_name=NAME, as_of="20280201", article=2)
    assert out["article"]["upstream_article_effective_date"] == D0
    assert any(w["code"] == "ARTICLE_UNIT_FROM_EARLIER_EFFECTIVE_DATE" for w in out["data_warnings"])


# ---- budget
def test_budget_truncation(as_of):
    out = as_of(law_name="다단계법", as_of=TODAY, article=1)
    diff = _diff(out)
    assert diff["later_dates"] == ["20270101", "20270701", "20280101", "20280701"]
    # search 1 + history 1 + chosen whole body 1 = 3; the rest of the declared budget goes to the diff
    n = BUDGET - 3
    assert diff["compared_dates"] == diff["later_dates"][:n] and diff["not_compared"] == diff["later_dates"][n:]
    assert diff["checked"] is False and diff["changes_on"] == diff["later_dates"][:n]
    assert _requests() == BUDGET
    assert any("호출 상한으로 비교하지 않은 시행일" in c for c in out["caveats"])
    v = cv.staged_checks(out)
    assert v["diff_changes_on"] and cv.staged_reason(v) == "staged"


def test_include_transitional_does_not_change_the_diff(as_of):
    a = as_of(law_name="다단계법", as_of=TODAY, article=1)
    b = as_of(law_name="다단계법", as_of=TODAY, article=1, include_transitional=True)
    assert _diff(a) == _diff(b)


def test_reuses_the_current_version_fetch(as_of):
    # D in the past of the current date chosen=(700, D0); today is D0..D1 so the current version is the chosen
    out = as_of(law_name=NAME, as_of="20260601", article=2)
    assert out["comparison"]["is_current_version"] is True
    assert _diff(out)["checked"] is True and _requests() <= BUDGET


# ---- SLIM
def test_slim_keeps_the_diff_small(as_of, monkeypatch):
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    out = as_of(law_name=NAME, as_of=TODAY, article=2)
    diff = _diff(out)
    assert "rule" not in diff and len(diff["change_kinds"]) <= 2
    assert diff["changes_on"] == [D1, D2] and diff["checked"] is True
    assert len(json.dumps(out, ensure_ascii=False).encode()) < SLIM_MAX_BYTES


# ---- citation_verdicts mapping (#91 follow-up)
def _view(mst_dates, found=False, complete=True, diff=None, scopes=None, reason=None):
    pe = {"possible": len(mst_dates) > 1 or found, "mst_effective_dates": mst_dates,
          "article_scan": {"checked": True, "article_staged_enforcement_found": found, "matches": [],
                           "scan_complete": complete, "unresolved_scopes": scopes or []}}
    if diff is not None:
        pe["effective_date_diff"] = diff
    return cv.staged_checks({"partial_effect": pe, "reason": reason})


def _d(later, compared=None, changes=(), errors=(), not_compared=()):
    compared = list(later) if compared is None else compared
    return {"checked": not errors and not not_compared and len(compared) == len(later), "later_dates": list(later),
            "compared_dates": compared, "changes_on": list(changes), "errors": list(errors),
            "not_compared": list(not_compared), "unchanged_on": [x for x in compared if x not in changes]}


@pytest.mark.parametrize("view,reason", [
    (_view(["a"]), None),                                                         # single 시행일, nothing found
    (_view(["a"], found=True), "staged"),                                         # article hit
    (_view(["a", "b"], scopes=[{"scope": "chapter"}], complete=False), "staged"),  # unresolved scopes
    (_view(["a", "b"], diff=_d(["b"], changes=["b"])), "staged"),                  # diff found a change
    (_view(["a", "b"]), "staged"),                                                # law-level, no diff at all
    (_view(["a", "b"], diff=_d(["b"], compared=[], not_compared=["b"])), "staged"),  # budget-truncated diff
    (_view(["a", "b"], diff=_d(["b"], compared=[], errors=[{"date": "b", "reason": "TIMEOUT"}])), "staged"),
    (_view(["a", "b"], complete=False, diff=_d(["b"])), "staged"),               # clean diff, incomplete scan
    (_view(["a", "b"], diff=_d(["b"])), "staged_law_level_only"),                 # clean diff + complete scan
    (_view(["a", "b"], diff=_d([])), "staged_law_level_only"),                    # chosen is the last 시행일
    (_view(["a", "b"], reason="ARTICLE_STAGED_DATE_UNRESOLVED", diff=_d(["b"])), "staged"),
])
def test_staged_reason_branches(view, reason):
    assert cv.staged_reason(view) == reason


def test_staged_checks_machine_readable_fields():
    v = _view(["a", "b"], found=True, scopes=[{"x": 1}, {"y": 2}], complete=False, diff=_d(["b"], changes=["b"]))
    assert v["possible"] is True and v["found"] is True and v["scan_complete"] is False
    assert v["unresolved_scopes_count"] == 2 and v["effective_date_diff"]["changes_on"] == ["b"]
    absent = cv.staged_checks({"partial_effect": {}})
    for k in ("possible", "found", "scan_complete", "unresolved_scopes_count", "effective_date_diff"):
        assert k in absent
    assert absent["effective_date_diff"] is None and absent["unresolved_scopes_count"] == 0
    assert "비교한 결과" in cv.STAGED_LAW_LEVEL_ONLY_NOTE


def test_article_absent_from_whole_body_is_article_not_found(as_of):
    out = as_of(law_name=NAME, as_of=TODAY, article=9)
    assert out["status"] == "error" and out["error_code"] == "ARTICLE_NOT_FOUND"
    jo_calls = [p for e, p in FakeClient.calls if e == "/DRF/lawService.do" and p.get("JO")]
    assert not any(p["MST"] == "700" and p["efYd"] == D0 for p in jo_calls)   # the whole body decided it
