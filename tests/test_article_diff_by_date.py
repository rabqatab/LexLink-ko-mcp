"""article_amendment_diff by date (issue #108). Offline, synthetic data only (no OC, no network).

The fake upstream reproduces what was measured on 2026-12-15 (주택법 MST 289171 제2조):
* one MST can carry an article with a later 시행일 (단계 시행): lawService target=law + MST + JO answers the
  latest stage's wording (시행예정 on today), with that later 조문시행일자;
* target=eflaw + MST + efYd + JO ignores efYd and answers the unit of the MST's first 시행일 (#91), while
  the whole body (MST + efYd, no JO) holds the text of that 시행일;
* the history listing (LID, nw=1,2,3) comes newest 시행일 first, 100 rows a page.
"""

import json

import pytest

import lexlink.server as server_mod
from lexlink.tool_policy import TOOL_POLICIES

TODAY = "20261215"
LID = "009001"
NAME = "합성주택법"


def _row(mst, ef, status="연혁", pub=None, pubno="100", lid=LID, name=NAME, kind="일부개정", abbr=None):
    return {"현행연혁코드": status, "법령일련번호": mst, "법령명한글": name, "법령구분명": "법률",
            "소관부처명": "테스트부", "공포번호": pubno, "제개정구분명": kind, "법령ID": lid,
            "시행일자": ef, "공포일자": pub or ef, "법령약칭명": "합주법" if abbr is None and lid == LID else (abbr or "")}


# MST 790 (2025), MST 800 (현행 from 2026-01-01, its 제2조 changes again on 2027-01-01: 단계 시행)
ROWS = [
    _row("780", "20200101", pubno="80"),
    _row("790", "20250101", pubno="90"),
    _row("800", "20260101", status="현행", pub="20251201", pubno="95"),
    _row("800", "20270101", status="시행예정", pub="20251201", pubno="95"),
]

ART2_2025 = "제2조(정의) 주택이란 집을 말한다. 지역: 가도"
ART2_2026 = "제2조(정의) 주택이란 집을 말한다. 지역: 나도 <개정 2025.12.1>"
ART2_2027 = "제2조(정의) 주택이란 집을 말한다. 지역: 다도(시행예정) <개정 2025.12.1>"
BODIES = {
    ("780", "20200101"): {1: "제1조(목적) 같은 목적.", 2: ART2_2025},
    ("790", "20250101"): {1: "제1조(목적) 같은 목적.", 2: ART2_2025, 4: "제4조 (보호) 보호한다.",
                          5: "제5조(표기) 표기한다. 〈개정 2020.1.1〉"},
    ("800", "20260101"): {1: "제1조(목적) 같은 목적.", 2: ART2_2026, 3: "제3조(신설) 새 의무. <신설 2025.12.1>",
                          4: "제4조(보호) 보호한다.", 5: "제5조(표기) 표기한다. <개정 2020.1.1>"},
    ("800", "20270101"): {1: "제1조(목적) 같은 목적.", 2: ART2_2027, 3: "제3조(신설) 새 의무. <신설 2025.12.1>"},
}


def _first_date(mst):
    return min(r["시행일자"] for r in FakeClient.rows if r["법령일련번호"] == mst)


def _last_date(mst):
    return max(r["시행일자"] for r in FakeClient.rows if r["법령일련번호"] == mst)


def _unit(num, text, ef):
    return {"조문번호": str(num), "조문여부": "조문", "조문내용": text, "조문시행일자": ef, "조문변경여부": "N"}


def _ok(body):
    return {"status": "ok", "request_id": "f", "raw_content": json.dumps(body, ensure_ascii=False)}


def _not_found():
    return {"status": "error", "error_code": "NOT_FOUND", "message": "일치하는 법령이 없습니다", "request_id": "f"}


class FakeClient:
    calls: list = []
    rows: list = ROWS
    jo_override: dict = {}     # (mst, num) -> (text, 조문시행일자) for the eflaw JO answer
    lid_order = None           # callable(rows) -> rows: an upstream that ignores sort=efdes
    eflaw_fault = None         # error code answered by every eflaw lawService request (미신청, TIMEOUT ...)
    law_fault = None           # the same for target=law lawService (MST-level text)
    fault_extra: dict = {}     # fields the client adds to that error (hints, oc_source, may_be_not_subscribed)
    search_fault = None        # the same for every lawSearch request (law-name resolution, history)

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do" and FakeClient.search_fault:
            return {"status": "error", "error_code": FakeClient.search_fault, "message": f"fake {FakeClient.search_fault}",
                    "request_id": "f", **FakeClient.fault_extra}
        if endpoint == "/DRF/lawSearch.do":
            rows = FakeClient.rows
            if params.get("LID"):
                rows = sorted((r for r in rows if r["법령ID"] == params["LID"]),
                              key=lambda r: r["시행일자"], reverse=True)
                if FakeClient.lid_order:
                    rows = FakeClient.lid_order(rows)
            elif params.get("target") == "law":   # current laws; matches 법령명한글 and 법령약칭명
                q = params["query"].replace(" ", "")
                rows = [r for r in rows if q in (r["법령명한글"], r["법령약칭명"])]
            else:
                rows = [r for r in rows if r["법령명한글"] == params["query"].replace(" ", "")]
            if params.get("target") == "law" or not params.get("nw") or params.get("nw") == "3":
                rows = [r for r in rows if r["현행연혁코드"] == "현행"]
            page, display = int(params.get("page", 1)), int(params.get("display", 100))
            chunk = rows[(page - 1) * display: page * display]
            return _ok({"LawSearch": {"totalCnt": str(len(rows)), "page": str(page), "law": chunk}})
        mst, jo = params.get("MST"), params.get("JO")
        if params.get("target") == "law" and FakeClient.law_fault:
            return {"status": "error", "error_code": FakeClient.law_fault, "message": f"fake {FakeClient.law_fault}.",
                    "request_id": "f", **FakeClient.fault_extra}
        if params.get("target") == "law":   # MST-level text: the latest stage's wording
            last = _last_date(mst) if any(r["법령일련번호"] == mst for r in FakeClient.rows) else None
            if last is None:
                return _not_found()
            row = next(r for r in FakeClient.rows if r["법령일련번호"] == mst and r["시행일자"] == last)
            head = {"법령명_한글": NAME, "법령ID": row["법령ID"], "시행일자": last, "공포일자": row["공포일자"]}
            num = int(jo[:4])
            text = BODIES.get((mst, last), {}).get(num)
            body = {"법령": {"기본정보": head}}
            if text:
                body["법령"]["조문"] = {"조문단위": _unit(num, text, last)}
            return _ok(body)
        if FakeClient.eflaw_fault:
            return {"status": "error", "error_code": FakeClient.eflaw_fault, "message": f"fake {FakeClient.eflaw_fault}",
                    "request_id": "f", **FakeClient.fault_extra}
        ef = params.get("efYd")
        row = next((r for r in FakeClient.rows if r["법령일련번호"] == mst and r["시행일자"] == ef), None)
        if row is None:
            return _not_found()
        head = {"법령명_한글": NAME, "법령ID": row["법령ID"], "시행일자": ef, "공포일자": row["공포일자"]}
        if not jo:
            units = [_unit(n, t, ef) for n, t in sorted(BODIES.get((mst, ef), {}).items())]
            return _ok({"법령": {"기본정보": head, "조문": {"조문단위": units}}})
        # the #91 quirk: JO ignores efYd and answers the MST's first 시행일 unit
        first = _first_date(mst)
        num = int(jo[:4])
        text, unit_ef = FakeClient.jo_override.get((mst, num), (BODIES.get((mst, first), {}).get(num), first))
        body = {"법령": {"기본정보": head}}
        if text:
            body["법령"]["조문"] = {"조문단위": _unit(num, text, unit_ef)}
        return _ok(body)


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    FakeClient.rows = ROWS
    FakeClient.jo_override = {}
    FakeClient.lid_order = None
    FakeClient.eflaw_fault = None
    FakeClient.law_fault = None
    FakeClient.search_fault = None
    FakeClient.fault_extra = {}
    from lexlink.cache import get_cache
    server = server_mod.create_server()

    def run(name="article_amendment_diff", **kw):
        FakeClient.calls = []
        get_cache().invalidate()
        return server._tool_manager.get_tool(name).fn(**kw)
    return run


def _services():
    return [p for e, p in FakeClient.calls if e == "/DRF/lawService.do"]


# ---- the in-force text is picked, not the later stage the MST also carries
def test_dates_pick_in_force_text_not_the_later_stage(tool):
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="2026-12-15", article=2)
    assert out["status"] == "ok" and out["mode"] == "as_of"
    o, n = out["old_version"], out["new_version"]
    assert (o["mst"], o["effective_date"], o["as_of"]) == ("790", "20250101", "20250601")
    assert (n["mst"], n["effective_date"], n["as_of"]) == ("800", "20260101", "20261215")
    assert n["text"] == ART2_2026 and "다도" not in n["text"]
    assert n["article_effective"] == "20260101" <= n["as_of"]
    assert n["text_source"] == "eflaw_jo" and not n.get("not_yet_effective")
    assert out["has_changes"] is True
    assert [c["type"] for c in out["changes"]] == ["modified"]
    assert "2025-06-01 시행 문구(MST 790, 시행 2025-01-01)" in out["statement"]
    assert "2026-12-15 시행 문구(MST 800, 시행 2026-01-01)" in out["statement"]
    assert "시행예정" not in out["statement"] and not out.get("warnings")
    assert out["law"] == {"law_id": LID, "law_name": NAME}
    # target=law (MST-level, latest stage) is never asked in date mode
    assert all(p["target"] == "eflaw" for p in _services())


def test_date_mode_upstream_calls_within_policy(tool):
    tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    budget = TOOL_POLICIES["article_amendment_diff"]["upstream_calls"]
    assert budget <= 5
    assert len(FakeClient.calls) == 4 <= budget    # name search 1 + history 1 + article 2
    lid = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lid) == 1 and lid[0]["sort"] == "efdes"


def test_future_date_reads_the_later_stage_from_the_whole_body(tool):
    out = tool(law_name=NAME, as_of_old="20261215", as_of_new="20270201", article=2)
    n = out["new_version"]
    assert (n["mst"], n["effective_date"]) == ("800", "20270101")
    assert n["text"] == ART2_2027 and n["text_source"] == "eflaw_whole_body"
    assert out["old_version"]["text"] == ART2_2026
    assert any("미래 날짜" in w for w in out["warnings"])
    assert n["as_of_in_future"] is True and "신 쪽 기준일 2027-02-01는 미래 날짜" in out["statement"]
    # the later 시행일 of the staged MST is never read by JO (it would answer the first stage)
    assert not any(p.get("efYd") == "20270101" and p.get("JO") for p in _services())


def test_jo_unit_dated_after_the_date_falls_back_to_the_whole_body(tool):
    FakeClient.jo_override = {("790", 2): (ART2_2026, "20260101")}   # JO answers a unit not yet in force
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    o = out["old_version"]
    assert o["text"] == ART2_2025 and o["text_source"] == "eflaw_whole_body"
    assert o["article_effective"] == "20250101"


# ---- MST mode: a 시행예정 article is flagged
def test_mst_mode_warns_about_future_wording(tool):
    out = tool(mst_old="790", mst_new="800", article=2)
    assert out["status"] == "ok" and out["mode"] == "mst"
    n = out["new_version"]
    assert n["text"] == ART2_2027 and n["article_effective"] == "20270101"
    assert n["not_yet_effective"] is True and not out["old_version"].get("not_yet_effective")
    assert any(w.startswith("신 쪽(MST 800)은 2027-01-01 시행 기준 본문") and "다를 수 있음" in w
               for w in out["warnings"])
    assert "신 쪽은 2027-01-01 시행 기준 본문(오늘 기준 시행 전, 현재 시행 문구와 다를 수 있음)" in out["statement"]
    assert len(FakeClient.calls) == 2 <= TOOL_POLICIES["article_amendment_diff"]["upstream_calls"]


def test_mst_mode_without_future_wording_has_no_warning(tool):
    out = tool(mst_old="780", mst_new="790", article=2)
    assert out["has_changes"] is False and "warnings" not in out
    assert "시행예정" not in out["statement"]


# ---- unchanged article; same version on both dates
def test_unchanged_article_between_dates(tool):
    out = tool(law_name=NAME, as_of_old="20200601", as_of_new="20261215", article=1)
    assert out["has_changes"] is False and out["changes"] == []
    assert out["old_version"]["mst"] == "780" and out["new_version"]["mst"] == "800"
    assert "문구 변경 없음" in out["statement"]


def test_same_version_on_both_dates_is_fetched_once(tool):
    out = tool(law_name=NAME, as_of_old="20260201", as_of_new="20261215", article=2)
    assert out["has_changes"] is False
    assert out["old_version"]["mst"] == out["new_version"]["mst"] == "800"
    assert len(_services()) == 1


# ---- an article that did not exist on the older date
def test_article_absent_on_older_date(tool):
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=3)
    o = out["old_version"]
    assert o["text"] == "" and o["mst"] == "790" and "제3조" in o["note"] and "20250601" in o["note"]
    assert out["new_version"]["text"].startswith("제3조(신설)")
    assert out["summary"].startswith("Article added")
    assert "이전 판에는 없고 새 판에 있음" in out["statement"]


def test_date_before_first_version(tool):
    out = tool(law_name=NAME, as_of_old="20100101", as_of_new="20261215", article=1)
    assert out["old_version"]["text"] == "" and "첫 버전이 시행되기 전" in out["old_version"]["note"]
    assert out["summary"].startswith("Article added")


def test_mixed_mode_mst_and_date(tool):
    out = tool(mst_old="790", law_name=NAME, as_of_new="20261215", article=2)
    assert out["mode"] == "mixed"
    assert out["old_version"]["text"] == ART2_2025 and out["new_version"]["text"] == ART2_2026


def test_mst_mode_ignores_law_name_with_a_warning(tool):
    out = tool(mst_old="780", mst_new="790", article=2, law_name=NAME)
    assert out["mode"] == "mst" and any("law_name" in w and "무시" in w for w in out["warnings"])


def test_mixed_mode_warns_when_old_side_is_later(tool):
    out = tool(mst_old="800", law_name=NAME, as_of_new="20250601", article=1)
    assert out["mode"] == "mixed" and any("뒤바뀌었는지" in w for w in out["warnings"])
    assert out["sides_reversed"] is True and "구/신이 뒤바뀌었는지 확인" in out["statement"]


def test_law_id_input(tool):
    out = tool(law_name=LID, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["new_version"]["text"] == ART2_2026
    assert not any(e == "/DRF/lawSearch.do" and p.get("query") for e, p in FakeClient.calls)


# ---- history paging stops once the older date's version is read
def test_history_stops_after_the_page_holding_the_older_dates_version(tool):
    old = [_row(str(1000 + i), f"{1990 + i // 12:04d}{i % 12 + 1:02d}01", pubno=str(i)) for i in range(150)]
    FakeClient.rows = ROWS + old
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["new_version"]["text"] == ART2_2026 and out["old_version"]["mst"] == "790"
    lid = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lid) == 1


def test_history_pages_on_when_the_older_date_is_beyond_page_one(tool):
    old = [_row(str(1000 + i), f"{1990 + i // 12:04d}{i % 12 + 1:02d}01", pubno=str(i)) for i in range(150)]
    FakeClient.rows = ROWS + old
    BODIES[("1000", "19900101")] = {1: "제1조(목적) 같은 목적."}
    try:
        out = tool(law_name=NAME, as_of_old="19900115", as_of_new="20261215", article=1)
    finally:
        del BODIES[("1000", "19900101")]
    assert out["old_version"]["mst"] == "1000" and out["has_changes"] is False
    lid = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lid) == 2


# ---- validation
@pytest.mark.parametrize("kw,msg", [
    ({"mst_old": "790", "as_of_old": "20250101", "mst_new": "800", "law_name": NAME}, "하나만"),
    ({"as_of_old": "20250101", "as_of_new": "20260101"}, "law_name"),
    ({"law_name": NAME, "as_of_old": "20270101", "as_of_new": "20260101"}, "must not be later"),
    ({"mst_new": "800"}, "mst_old 또는 as_of_old"),
    ({"law_name": NAME, "as_of_old": "20250231", "as_of_new": "20260101"}, "no such calendar date"),
])
def test_validation(tool, kw, msg):
    out = tool(article=2, **kw)
    assert out["status"] == "error" and msg in json.dumps(out, ensure_ascii=False)


def test_article_required(tool):
    out = tool(mst_old="790", mst_new="800")
    assert out["status"] == "error" and "article" in out["message"]


# ---- law_amendment_summary flags an MST that carries a later 시행일
def test_summary_flags_mst_with_later_effective_dates(tool):
    out = tool("law_amendment_summary", law_name=NAME, date_from="20250101", date_to="20261231",
               date_basis="effective")
    by_mst = {r["mst"]: r for r in out["revisions"]}
    assert by_mst["800"]["mst_later_effective_dates"] == ["20270101"]
    assert "mst_later_effective_dates" not in by_mst["790"]


# ---- #108 review: whitespace never makes a change
def test_whitespace_only_difference_is_no_change(tool):
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=4)
    assert out["old_version"]["text"] != out["new_version"]["text"]
    assert out["has_changes"] is False and out["whitespace_only_changes"] == 1
    assert all(c["whitespace_only"] for c in out["changes"])
    assert "문구 변경 없음(공백만 다른 줄 1개)" in out["statement"]


# ---- #108 review: JO is never trusted for a staged MST whose first stage lies below the history cut
def test_staged_mst_with_first_stage_below_the_cut_reads_the_whole_body(tool):
    fill = [_row(str(2000 + i), f"{2011 + i // 12:04d}{i % 12 + 1:02d}01", pubno=str(200 + i)) for i in range(110)]
    staged = [_row("850", "20100101", pub="20091201", pubno="99"), _row("850", "20250301", pub="20091201", pubno="99")]
    FakeClient.rows = ROWS + fill + staged
    BODIES[("850", "20100101")] = {2: "제2조(정의) 2010년 단계 문구"}
    BODIES[("850", "20250301")] = {2: "제2조(정의) 2025년 단계 문구"}
    try:
        out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    finally:
        del BODIES[("850", "20100101")], BODIES[("850", "20250301")]
    o = out["old_version"]
    lid = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lid) == 1                       # the cut left (850, 20100101) unread
    assert (o["mst"], o["effective_date"]) == ("850", "20250301")
    assert o["text"] == "제2조(정의) 2025년 단계 문구" and o["text_source"] == "eflaw_whole_body"


# ---- #108 review: an upstream that ignores sort=efdes is read to the end
def test_history_ignoring_sort_is_read_in_full(tool):
    old = [_row(str(1000 + i), f"{1990 + i // 12:04d}{i % 12 + 1:02d}01", pubno=str(i)) for i in range(150)]
    FakeClient.rows = ROWS + old

    def unsorted(rows):   # page 1: the newest old row first, then the rest ascending (not descending)
        olds = sorted((r for r in rows if int(r["법령일련번호"]) >= 1000), key=lambda r: r["시행일자"])
        page1 = [olds[-1]] + olds[:99]
        return page1 + [r for r in rows if r not in page1]
    FakeClient.lid_order = unsorted
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["old_version"]["mst"] == "790" and out["old_version"]["text"] == ART2_2025
    lid = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lid) == 2


# ---- #108 review: name resolution and the hard call budget
BUDGET = TOOL_POLICIES["article_amendment_diff"]["upstream_calls"]


def test_policy_budget_is_at_most_five():
    assert BUDGET <= 5


def test_abbreviation_resolves_in_one_search(tool):
    out = tool(law_name="합주법", as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["new_version"]["text"] == ART2_2026 and any("약칭" in w for w in out["warnings"])
    assert len(FakeClient.calls) == 4 <= BUDGET


REPEALED = [_row("900", "20100101", lid="009002", name="폐지합성법", abbr=""),
            _row("901", "20150101", lid="009002", name="폐지합성법", kind="폐지", abbr="")]


def test_repealed_law_by_name_and_repealed_side_statement(tool):
    FakeClient.rows = ROWS + REPEALED
    BODIES[("900", "20100101")] = {1: "제1조(목적) 옛 목적."}
    try:
        out = tool(law_name="폐지합성법", as_of_old="20120101", as_of_new="20160101", article=1)
    finally:
        del BODIES[("900", "20100101")]
    n = out["new_version"]
    assert n["text"] == "" and n["mst"] == "" and n["side_status"] == "repealed"
    assert "2016-01-01(법령 폐지 후)" in out["statement"] and "삭제" not in out["statement"]
    assert "법령 폐지 후라 비교할" in out["statement"]
    assert len(FakeClient.calls) <= BUDGET


def test_before_first_version_statement(tool):
    out = tool(law_name=NAME, as_of_old="20100101", as_of_new="20261215", article=1)
    assert "2010-01-01(법령 시행 전)" in out["statement"] and "신설" not in out["statement"]


def test_long_history_beyond_the_budget_is_a_call_budget_error(tool):
    old = [_row(str(1000 + i), f"{1990 + i // 12:04d}{i % 12 + 1:02d}01", pubno=str(i)) for i in range(250)]
    FakeClient.rows = ROWS + old
    out = tool(law_name=NAME, as_of_old="19900115", as_of_new="20261215", article=1)
    assert out["status"] == "error" and out.get("reason") == "CALL_BUDGET"
    assert len(FakeClient.calls) <= BUDGET


def test_hard_cap_never_exceeded(tool):
    # repealed-style name (2 searches) + history + JO dated after the date (+ whole body) + the other side = 6
    rows = [dict(r, 현행연혁코드="연혁") for r in ROWS]
    FakeClient.rows = rows
    FakeClient.jo_override = {("790", 2): (ART2_2026, "20260101")}
    out = tool(law_name=NAME + " ", as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["status"] == "error" and out.get("reason") == "CALL_BUDGET"
    assert len(FakeClient.calls) == BUDGET


def test_format_only_difference_is_labelled_apart_from_whitespace(tool):
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=5)
    assert out["has_changes"] is False and out["format_only_changes"] == 1
    assert "whitespace_only_changes" not in out
    assert out["changes"][0].get("format_only") is True and not out["changes"][0].get("whitespace_only")
    assert "문구 변경 없음(표기만 다른 줄 1개)" in out["statement"]


# ---- #108 re-review: a date side never shows wording dated after its date (eflaw 본문 미신청)
def test_not_subscribed_fallback_never_passes_later_wording_as_in_force(tool):
    FakeClient.eflaw_fault = "API_NOT_SUBSCRIBED"
    out = tool(law_name=LID, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["status"] == "error" and out["error_code"] == "API_NOT_SUBSCRIBED"
    assert out["reason"] == "IN_FORCE_TEXT_UNAVAILABLE" and "미신청" in out["message"] and "20261215" in out["message"]
    assert "old_version" not in out and "has_changes" not in out
    assert len(FakeClient.calls) <= BUDGET


def test_not_subscribed_with_a_name_names_the_real_cause(tool):
    FakeClient.eflaw_fault = "API_NOT_SUBSCRIBED"
    out = tool(law_name=NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["status"] == "error" and out["reason"] == "CALL_BUDGET"
    assert "미신청" in out["message"] and not any("법령ID" in h for h in out["hints"])
    assert len(FakeClient.calls) == BUDGET


@pytest.mark.parametrize("code", ["TIMEOUT", "UPSTREAM_ERROR"])
def test_side_upstream_failure_keeps_its_error_code(tool, code):
    FakeClient.eflaw_fault = code
    out = tool(law_name=LID, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["status"] == "error" and out["error_code"] == code
    assert out["hints"] == ["조회 실패이지 조문 없음이 아닙니다.", "잠시 후 다시 시도하세요."]
    assert "제2조를 읽지 못해" in out["message"] and ".." not in out["message"]


def test_budget_error_does_not_suggest_a_law_id_for_a_law_id(tool):
    old = [_row(str(1000 + i), f"{1990 + i // 12:04d}{i % 12 + 1:02d}01", pubno=str(i)) for i in range(350)]
    FakeClient.rows = ROWS + old
    out = tool(law_name=LID, as_of_old="19900115", as_of_new="20261215", article=1)
    assert out["reason"] == "CALL_BUDGET" and not any("법령ID" in h for h in out["hints"])
    assert len(FakeClient.calls) <= BUDGET


# ---- #108 re-review: a same-day group split by a page boundary
SPLIT_LID, SPLIT_NAME = "009003", "경계법"


def _split_rows(newer: int):
    """``newer`` rows newer than 2000-01-01, then two MSTs both in force from 2000-01-01 (A first on the page,
    B announced later, so B is the version in force), then 20 older rows."""
    mk = lambda mst, ef, pub: _row(mst, ef, pub=pub, lid=SPLIT_LID, name=SPLIT_NAME, abbr="")
    rows = [mk(str(3000 + i), f"{2001 + i // 12:04d}{i % 12 + 1:02d}01", None) for i in range(newer)]
    rows += [mk("3500", "20000101", "19991101"), mk("3501", "20000101", "19991201")]
    rows += [mk(str(3600 + i), f"{1980 + i:04d}0101", None) for i in range(20)]
    newest = max(rows, key=lambda r: r["시행일자"])
    newest["현행연혁코드"] = "현행"
    return rows, newest["법령일련번호"]


@pytest.fixture
def split_bodies():
    added = {}

    def setup(newer):
        rows, newest = _split_rows(newer)
        FakeClient.rows = rows
        for mst, text in (("3500", "제1조 A판"), ("3501", "제1조 B판")):
            added[(mst, "20000101")] = {1: text}
        ef = next(r["시행일자"] for r in rows if r["법령일련번호"] == newest)
        added[(newest, ef)] = {1: "제1조 최신판"}
        BODIES.update(added)
    yield setup
    for k in added:
        BODIES.pop(k, None)


def _lid_calls():
    return len([p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")])


def test_same_day_group_split_at_page_one_reads_page_two(tool, split_bodies):
    split_bodies(99)       # page 1 ends with A, B opens page 2
    out = tool(law_name=SPLIT_LID, as_of_old="20000601", as_of_new="20261215", article=1)
    assert out["old_version"]["mst"] == "3501" and out["old_version"]["text"] == "제1조 B판"
    assert _lid_calls() == 2


def test_same_day_group_split_at_the_page_cap(tool, split_bodies):
    split_bodies(199)      # page 2 ends with A, B opens page 3
    by_name = tool(law_name=SPLIT_NAME, as_of_old="20000601", as_of_new="20261215", article=1)
    assert by_name["status"] == "error" and by_name["reason"] == "CALL_BUDGET"
    assert _lid_calls() == 2 and len(FakeClient.calls) <= BUDGET   # name 1 + history 2 (2 calls kept for the articles)
    by_id = tool(law_name=SPLIT_LID, as_of_old="20000601", as_of_new="20261215", article=1)
    assert by_id["old_version"]["mst"] == "3501" and by_id["old_version"]["text"] == "제1조 B판"
    assert _lid_calls() == 3 and len(FakeClient.calls) == BUDGET


# ---- #108 third review: an MST side's upstream failure keeps its code too (MST and mixed mode)
@pytest.mark.parametrize("code", ["TIMEOUT", "UPSTREAM_ERROR", "API_NOT_SUBSCRIBED"])
@pytest.mark.parametrize("kw", [{"mst_old": "790", "mst_new": "800"},
                                {"mst_old": "790", "law_name": LID, "as_of_new": "20261215"}])
def test_mst_side_upstream_failure_keeps_its_error_code(tool, code, kw):
    FakeClient.law_fault = code
    out = tool(article=2, **kw)
    assert out["status"] == "error" and out["error_code"] == code
    assert out["hints"][0] == "조회 실패이지 조문 없음이 아닙니다."
    assert out["failed_side"]["mst"] == "790" and "MST 790의 제2조를 읽지 못해" in out["message"]


def test_not_subscribed_side_failure_points_at_the_subscription(tool):
    # eflaw 미신청 -> target=law fallback, which is 미신청 too
    FakeClient.eflaw_fault = FakeClient.law_fault = "API_NOT_SUBSCRIBED"
    out = tool(law_name=LID, as_of_old="20250601", as_of_new="20261215", article=2)
    assert out["status"] == "error" and out["error_code"] == "API_NOT_SUBSCRIBED"
    assert any("신청하세요" in h for h in out["hints"]) and not any("잠시 후" in h for h in out["hints"])


def test_particle_after_a_branch_number(tool):
    FakeClient.law_fault = "TIMEOUT"
    out = tool(mst_old="790", mst_new="800", article=3, article_branch=3)
    assert "제3조의3을 읽지 못해" in out["message"]


# ---- #120: the side failure's hints follow the error code (fault injection on the fake upstream)
AUTH_HINTS = ["서버 IP가 open.law.go.kr에 등록되어 있는지 확인하세요", "OC 값이 올바른지 확인하세요 (이메일 ID 부분만 사용)"]
RETRY = "잠시 후 다시 시도하세요."
SUBSCRIBE = "open.law.go.kr에서 해당 법령 본문 API(eflaw/law)를 신청하세요."
DATE_KW = {"law_name": LID, "as_of_old": "20250601", "as_of_new": "20261215"}


@pytest.mark.parametrize("source", ["server", "header"])
@pytest.mark.parametrize("kw", [{"mst_old": "790", "mst_new": "800"}, DATE_KW])
def test_oc_auth_failure_keeps_the_client_hints_and_oc_source(tool, source, kw):
    FakeClient.law_fault = FakeClient.eflaw_fault = "OC_AUTH_FAILED"
    FakeClient.fault_extra = {"hints": AUTH_HINTS, "oc_source": source}
    out = tool(article=2, **kw)
    assert out["status"] == "error" and out["error_code"] == "OC_AUTH_FAILED"
    assert out["hints"] == ["조회 실패이지 조문 없음이 아닙니다.", *AUTH_HINTS]
    assert RETRY not in out["hints"] and SUBSCRIBE not in out["hints"]
    assert out["oc_source"] == source and "may_be_not_subscribed" not in out


def test_may_be_not_subscribed_html_error_gives_the_subscription_hint(tool):
    upstream = ["먼저 id/mst/ef_yd 값을 검색 도구 결과에서 다시 확인하세요 (ef_yd는 그 MST 자신의 시행일자여야 함)"]
    FakeClient.eflaw_fault = "UPSTREAM_HTML_ERROR"
    FakeClient.fault_extra = {"hints": upstream, "may_be_not_subscribed": True}
    out = tool(article=2, **DATE_KW)
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_HTML_ERROR"
    assert out["hints"] == ["조회 실패이지 조문 없음이 아닙니다.", SUBSCRIBE, *upstream]
    assert RETRY not in out["hints"] and out["may_be_not_subscribed"] is True
    assert out["failed_side"]["mst"] == "790"


def test_html_error_without_the_flag_keeps_upstream_hints_not_retry(tool):
    upstream = ["HTML 오류 페이지: 요청 인자를 확인하세요"]
    FakeClient.law_fault = "UPSTREAM_HTML_ERROR"
    FakeClient.fault_extra = {"hints": upstream}
    out = tool(mst_old="790", mst_new="800", article=2)
    assert out["error_code"] == "UPSTREAM_HTML_ERROR"
    assert out["hints"] == ["조회 실패이지 조문 없음이 아닙니다.", *upstream]
    assert RETRY not in out["hints"] and SUBSCRIBE not in out["hints"]


@pytest.mark.parametrize("code", ["TIMEOUT", "UPSTREAM_ERROR"])
@pytest.mark.parametrize("kw", [{"mst_old": "790", "mst_new": "800"}, DATE_KW])
def test_retry_hint_only_for_timeout_and_upstream_error(tool, code, kw):
    FakeClient.law_fault = FakeClient.eflaw_fault = code
    FakeClient.fault_extra = {"hints": ["업스트림 자체 안내"]}
    out = tool(article=2, **kw)
    assert out["error_code"] == code
    assert out["hints"] == ["조회 실패이지 조문 없음이 아닙니다.", RETRY]


# ---- #128: a failed law-name lookup (_upstream_failure_response) follows the same rules as #120
NAME_KW = {"law_name": NAME, "as_of_old": "20250601", "as_of_new": "20261215", "article": 2}
NAME_LEAD = "법령이 없는 것이 아니라 조회가 실패했습니다."
CHECK = "OC 승인 및 해당 API 신청 여부(open.law.go.kr)와 네트워크 상태를 확인하세요"
LIST_SUBSCRIBE = "open.law.go.kr에서 해당 법령 목록 API 사용 신청이 필요합니다"


@pytest.mark.parametrize("source", ["server", "header"])
def test_name_lookup_oc_auth_failure_keeps_the_client_hints_and_oc_source(tool, source):
    FakeClient.search_fault = "OC_AUTH_FAILED"
    FakeClient.fault_extra = {"hints": AUTH_HINTS, "oc_source": source}
    out = tool(**NAME_KW)
    assert out["status"] == "error" and out["error_code"] == "OC_AUTH_FAILED"
    assert out["hints"] == [NAME_LEAD, *AUTH_HINTS] and not any("잠시 후" in h for h in out["hints"])
    assert out["oc_source"] == source and "may_be_not_subscribed" not in out
    assert out["failed_sources"] == [{"source": "law 법령명 검색", "error_code": "OC_AUTH_FAILED"}]


@pytest.mark.parametrize("code", ["TIMEOUT", "UPSTREAM_ERROR"])
def test_name_lookup_retry_hint_only_for_timeout_and_upstream_error(tool, code):
    FakeClient.search_fault = code
    FakeClient.fault_extra = {"hints": ["업스트림 자체 안내"]}
    out = tool(**NAME_KW)
    assert out["error_code"] == code and out["hints"] == [NAME_LEAD, "잠시 후 다시 시도하세요", CHECK]


def test_name_lookup_not_subscribed_gets_the_subscription_hint(tool):
    FakeClient.search_fault = "API_NOT_SUBSCRIBED"
    FakeClient.fault_extra = {"hints": ["업스트림 자체 안내"]}
    out = tool(**NAME_KW)
    assert out["error_code"] == "API_NOT_SUBSCRIBED" and out["hints"] == [NAME_LEAD, LIST_SUBSCRIBE]


def test_name_lookup_may_be_not_subscribed_and_codes_without_hints(tool):
    FakeClient.search_fault = "UPSTREAM_HTML_ERROR"
    FakeClient.fault_extra = {"hints": ["업스트림 자체 안내"], "may_be_not_subscribed": True}
    out = tool(**NAME_KW)
    assert out["hints"] == [NAME_LEAD, LIST_SUBSCRIBE, "업스트림 자체 안내"] and out["may_be_not_subscribed"] is True
    FakeClient.fault_extra = {}   # no client hints: the generic check, never the retry hint
    out = tool(**NAME_KW)
    assert out["hints"] == [NAME_LEAD, CHECK]


def test_version_lookup_oc_auth_failure_keeps_oc_source(tool):
    # law_amendment_summary resolves through _resolve_law_versions (eflaw name search): same rules
    FakeClient.search_fault = "OC_AUTH_FAILED"
    FakeClient.fault_extra = {"hints": AUTH_HINTS, "oc_source": "header"}
    out = tool("law_amendment_summary", law_name=NAME, date_from="20200101", date_to="20261215")
    assert out["error_code"] == "OC_AUTH_FAILED" and out["oc_source"] == "header"
    assert out["hints"] == [NAME_LEAD, *AUTH_HINTS]
