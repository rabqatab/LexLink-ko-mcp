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


def _row(mst, ef, status="연혁", pub=None, pubno="100", lid=LID, name=NAME):
    return {"현행연혁코드": status, "법령일련번호": mst, "법령명한글": name, "법령구분명": "법률",
            "소관부처명": "테스트부", "공포번호": pubno, "제개정구분명": "일부개정", "법령ID": lid,
            "시행일자": ef, "공포일자": pub or ef, "법령약칭명": ""}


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
    ("790", "20250101"): {1: "제1조(목적) 같은 목적.", 2: ART2_2025},
    ("800", "20260101"): {1: "제1조(목적) 같은 목적.", 2: ART2_2026, 3: "제3조(신설) 새 의무. <신설 2025.12.1>"},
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

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            rows = FakeClient.rows
            if params.get("LID"):
                rows = sorted((r for r in rows if r["법령ID"] == params["LID"]),
                              key=lambda r: r["시행일자"], reverse=True)
            else:
                rows = [r for r in rows if r["법령명한글"] == params["query"].replace(" ", "")]
            if not params.get("nw") or params.get("nw") == "3":
                rows = [r for r in rows if r["현행연혁코드"] == "현행"]
            page, display = int(params.get("page", 1)), int(params.get("display", 100))
            chunk = rows[(page - 1) * display: page * display]
            return _ok({"LawSearch": {"totalCnt": str(len(rows)), "page": str(page), "law": chunk}})
        mst, jo = params.get("MST"), params.get("JO")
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
    assert any(w.startswith("신 쪽(MST 800)은 2027-01-01 시행예정 문구") for w in out["warnings"])
    assert "신 쪽은 2027-01-01 시행예정 문구" in out["statement"]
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
    ({"law_name": NAME, "as_of_old": "20250231", "as_of_new": "20260101"}, ""),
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
