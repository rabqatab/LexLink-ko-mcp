"""Offline tests for the 별표 as of a date (#124): annex_as_of and article_penalties(as_of).

Synthetic fixtures only. The fake law.go.kr answers name searches like the real one (measured 2026-12-16): every
연혁/현행/시행예정 row of the matching laws, sorted by name and, within one law, newest 시행일 first, numbered by ``id``;
a 법령ID history (LID) newest first with sort=efdes; and one whole body per (MST, efYd)."""

import json

import pytest

import lexlink.server as server_mod
from lexlink import article_penalties as ap
from lexlink.tool_policy import TOOL_POLICIES

from test_article_penalties import REAL_SHAPE, law_body, _art

TODAY = "20261216"

# the same table drawn with heavy/mixed lines, as older 별표 are (근로기준법 시행령 별표 7, 2012-2018)
HEAVY_SHAPE = """[별표 2] <개정 2014.9.24.>
  과태료의 부과기준(제60조 관련)
   1. 일반기준
    가. 일반기준은 최근 1년간 같은 위반행위로 과태료 부과처분을 받은 경우에 적용한다.
   2. 개별기준
┏━━━━━━━━━━━━━━━━━┯━━━━━━┯━━━━━━━━━━━━━┓
┃위반행위                          │근거 법조문 │과태료 금액(만원)         ┃
┃                                  │            ├──┬──┬───────┨
┃                                  │            │1차 │2차 │3차 이상      ┃
┠─────────────────┼──────┼──┼──┼───────┨
┃                                  │            │    │    │              ┃
┃가. 법 제13조에 따른 요구가 있는  │법 제33조   │    │    │              ┃
┃경우에 보고ㆍ출석하지 않은 경우   │제1항제1호  │    │    │              ┃
┃ 1) 보고 또는 출석을 하지 않은 경 │            │40  │80  │160           ┃
┃우                                │            │    │    │              ┃
┃ 2) 거짓된 보고를 한 경우         │            │200 │200 │200           ┃
┃                                  │            │    │    │              ┃
┃나. 법 제14조에 따른 게시 또는 비 │법 제33조   │20  │40  │80            ┃
┃치의무를 위반한 경우              │제1항제1호  │    │    │              ┃
┗━━━━━━━━━━━━━━━━━┷━━━━━━┷━━┷━━┷━━━━━━━┛
"""

# an old table whose 근거 column is titled "해당 법조문" and whose amounts are one column
OLD_COLUMN_SHAPE = """  과태료의 부과기준
┏━━━━━━━━━━━━━━━━━━━━┯━━━━━━━━┯━━━━┓
┃위반행위                                │해당 법조문     │금액    ┃
┠────────────────────┼────────┼────┨
┃1. 법 제14조에 따른 게시의무를 위반한 자│법 제33조제1항  │100만원 ┃
┃2. 법 제39조를 위반한 자                │법 제33조제1항  │300만원 ┃
┗━━━━━━━━━━━━━━━━━━━━┷━━━━━━━━┷━━━━┛
"""


def unit(text, *, no="0002", br="00", title="과태료의 부과기준(제60조 관련)", kind="별표", ef="20150101"):
    return {"별표번호": no, "별표가지번호": br, "별표구분": kind, "별표제목": title, "별표시행일자": ef,
            "별표서식PDF파일링크": "/LSW/flDownload.do?flSeq=9", "별표서식파일링크": "/LSW/flDownload.do?flSeq=8",
            "별표내용": [text.splitlines()]}


def body(name, ef, *units, arts=None):
    law = {"기본정보": {"법령명_한글": name, "시행일자": ef}, "조문": {"조문단위": arts or [_art(1, "목적")]}}
    if units:
        law["별표"] = {"별표단위": list(units)}
    return {"법령": law}


def row(name, law_id, mst, ef, announced, status="연혁", kind="법률"):
    return {"현행연혁코드": status, "법령일련번호": mst, "법령명한글": name, "법령구분명": kind, "소관부처명": "시험부",
            "공포번호": mst[-3:], "법령ID": law_id, "시행일자": ef, "공포일자": announced, "법령약칭명": "",
            "제개정구분명": "일부개정"}


LAW = "시험법"
DEC = "시험법 시행령"
LAW_ROWS = [row(LAW, "999001", "5001", "20260101", "20251201", "현행"),
            row(LAW, "999001", "4001", "20150101", "20141201")]
DEC_ROWS = [row(DEC, "999002", "6002", "20270101", "20261201", "시행예정", "대통령령"),
            row(DEC, "999002", "5002", "20260101", "20251201", "현행", "대통령령"),
            row(DEC, "999002", "4502", "20200701", "20200101", kind="대통령령"),    # a staged MST: 2020-01-01 and 2020-07-01
            row(DEC, "999002", "4502", "20200101", "20200101", kind="대통령령"),
            row(DEC, "999002", "4002", "20150101", "20141201", kind="대통령령")]


class Fake:
    calls: list = []
    rows: list = []
    bodies: dict = {}
    page_size: int = 100
    add_current: bool = False     # an old-name search also lists the law's 현행 row (measured: 남녀고용평등법 시행령)

    def __init__(self, *a, **k):
        pass

    @staticmethod
    def _answer(rows, total=None):
        rows = [dict(r, id=str(i + 1)) for i, r in enumerate(rows)]
        return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
            {"LawSearch": {"target": "eflaw", "totalCnt": str(total if total is not None else len(rows)), "page": 1,
                           "law": rows}}, ensure_ascii=False)}

    def get(self, endpoint, params, response_type="JSON"):
        Fake.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            if params.get("LID"):
                rows = sorted((r for r in Fake.rows if r["법령ID"] == params["LID"]),
                              key=lambda r: r["시행일자"], reverse=True)
                page = int(params.get("page") or 1)
                return self._answer(rows[(page - 1) * 100: page * 100], len(rows))
            q = (params.get("query") or "").replace(" ", "")
            rows = [r for r in Fake.rows if q in r["법령명한글"].replace(" ", "")
                    or (params.get("target") == "law" and q and q == r.get("법령약칭명", "").replace(" ", ""))]
            if params.get("efYd"):        # 시행일 range "A~B"
                lo, hi = params["efYd"].split("~")
                rows = [r for r in rows if lo <= r["시행일자"] <= hi]
            if Fake.add_current:
                ids = {r["법령ID"] for r in rows}
                rows += [r for r in Fake.rows if r["법령ID"] in ids and r["현행연혁코드"] == "현행" and r not in rows]
            if params.get("nw") == "3":
                rows = [r for r in rows if r["현행연혁코드"] == "현행"]
            rows.sort(key=lambda r: r["시행일자"], reverse=True)
            if params.get("sort") != "efdes":
                rows.sort(key=lambda r: r["법령명한글"])       # stable: name, then newest 시행일 first
            return self._answer(rows[:Fake.page_size], len(rows))
        key = (str(params.get("MST")), str(params.get("efYd")))
        if key not in Fake.bodies:
            return {"status": "error", "error_code": "NOT_FOUND", "message": "일치하는 법령이 없습니다", "request_id": "f"}
        return {"status": "ok", "request_id": "f", "upstream_type": "JSON",
                "raw_content": json.dumps(Fake.bodies[key], ensure_ascii=False)}


def law_bodies():
    return {("5001", "20260101"): {"법령": {**law_body()["법령"], "기본정보": {"법령명_한글": LAW, "시행일자": "20260101"}}},
            ("4001", "20150101"): {"법령": {**law_body()["법령"], "기본정보": {"법령명_한글": LAW, "시행일자": "20150101"}}},
            ("6002", "20270101"): body(DEC, "20270101", unit(REAL_SHAPE, ef="20270101")),
            ("5002", "20260101"): body(DEC, "20260101", unit(REAL_SHAPE, ef="20260101")),
            ("4502", "20200701"): body(DEC, "20200701", unit(OLD_COLUMN_SHAPE, ef="20200701")),
            ("4502", "20200101"): body(DEC, "20200101", unit(HEAVY_SHAPE.replace("40  │80  │160", "45  │90  │180"), ef="20200101")),
            ("4002", "20150101"): body(DEC, "20150101", unit(HEAVY_SHAPE), unit("서식", no="0001", kind="서식"))}


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", Fake)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    Fake.calls, Fake.rows, Fake.bodies, Fake.page_size, Fake.add_current = [], LAW_ROWS + DEC_ROWS, law_bodies(), 100, False
    from lexlink.cache import get_cache
    get_cache().invalidate()
    server = server_mod.create_server()

    def call(tool, **kw):
        get_cache().invalidate()
        Fake.calls = []
        return server._tool_manager.get_tool(tool).fn(**kw)
    yield call
    get_cache().invalidate()


def services():
    return [(p.get("MST"), p.get("efYd")) for e, p in Fake.calls if e == "/DRF/lawService.do"]


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def test_normalize_box_keeps_lengths_and_reads_heavy_tables():
    assert ap.normalize_box("┏━┯┓┃┠─┼┨┗━┷┛╋║═") == "┌─┬┐│├─┼┤└─┴┘┼│─"
    assert len(ap.normalize_box(HEAVY_SHAPE)) == len(HEAVY_SHAPE)
    assert ap.box_tables(HEAVY_SHAPE) == []                       # the light-only reader does not see it
    res = ap.annex_rows(unit(HEAVY_SHAPE))
    assert res["parsed"] and res["unit"] == "만원" and res["columns"]["amounts"] == ["1차", "2차", "3차이상"]
    ga, na = res["rows"]
    assert ga["basis"] == "법 제33조제1항제1호" and ga["sub_rows"][0]["amounts"] == {"1차": "40", "2차": "80", "3차이상": "160"}
    assert na["amounts"]["1차"] == "20"


def test_fine_rows_reads_heavy_lines_on_the_current_path_too():
    u = unit(HEAVY_SHAPE)
    assert ap.fine_rows_for(u, 14, 0, normalize=False)["parsed"] is False     # the reader before #126
    res = ap.fine_rows_for(u, 14, 0)        # #126: the current (no as_of) path reads heavy/mixed lines too
    assert res["parsed"] and [r["label"] for r in res["rows"]] == ["나."]
    assert res["rows"][0]["source_lines"][0].startswith("┃나.")     # the published (heavy) line, not the normalized one
    assert res["header_lines"][0].startswith("┏")
    old = ap.fine_rows_for(unit(OLD_COLUMN_SHAPE), 14, 0, normalize=True)
    assert old["columns"]["basis"] == "해당법조문" and old["rows"][0]["amounts"] == {"금액": "100만원"}
    assert ap.parse_fine_table(ap.box_tables(ap.normalize_box(OLD_COLUMN_SHAPE))[0])["columns"]["basis"] is None


def test_parse_annex_no():
    assert ap.parse_annex_no(7) == (7, 0) and ap.parse_annex_no("별표 7") == (7, 0) and ap.parse_annex_no("[별표 7의2]") == (7, 2)
    assert ap.parse_annex_no("7-2") == (7, 2) and ap.parse_annex_no("7", 3) == (7, 3)
    for bad in ("", None, "칠", "7의2의3", True):
        with pytest.raises(ValueError):
            ap.parse_annex_no(bad)
    with pytest.raises(ValueError):
        ap.parse_annex_no("7의2", 3)


def test_text_state():
    assert ap.annex_text_state("[별표 2]\n과태료의 부과기준") == "empty"
    assert ap.annex_text_state(HEAVY_SHAPE) == "text"


# ---------------------------------------------------------------------------
# annex_as_of
# ---------------------------------------------------------------------------

def test_annex_as_of_reads_the_version_in_force(fake):
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="2016-03-01")
    assert out["status"] == "ok" and out["in_force"] is True and list(out)[0] == "statement"
    assert out["version"]["mst"] == "4002" and out["version"]["effective_date"] == "20150101"
    assert out["in_force_period"] == {"start": "20150101", "end": "20191231", "end_inclusive": True, "open_ended": False}
    assert services() == [("4002", "20150101")]                  # never the current body
    assert [r["label"] for r in out["rows"]] == ["가.", "나."] and out["rows"][1]["amounts"]["1차"] == "20"
    assert out["table"]["amount_unit"] == "만원" and out["rows_total"] == 2 and out["next_offset"] is None
    assert "20160301" in out["statement"] and "MST 4002" in out["statement"] and "시행 20150101" in out["statement"]
    assert out["source_url"].endswith("lsiSeq=4002&efYd=20150101")
    assert out["annex"]["pdf_url"].startswith("https://www.law.go.kr/") and out["annex"]["text_available"] is True
    assert out["upstream_calls"] <= TOOL_POLICIES["annex_as_of"]["upstream_calls"] == 5
    searches = [p for e, p in Fake.calls if e == "/DRF/lawSearch.do"]
    assert len(searches) == 2 and searches[1].get("LID") == "999002" and searches[1].get("sort") == "efdes"
    # (the name search finds the 법령ID; the version comes from the 법령ID history, #124 review)


def test_annex_as_of_staged_mst_reads_each_date(fake):
    a = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20200301")
    b = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20200701")
    assert a["version"]["mst"] == b["version"]["mst"] == "4502"
    assert a["version"]["effective_date"] == "20200101" and b["version"]["effective_date"] == "20200701"
    assert a["rows"][0]["sub_rows"][0]["amounts"]["1차"] == "45"
    assert b["table"]["columns"]["amounts"] == ["금액"] and b["rows"][0]["amounts"] == {"금액": "100만원"}
    assert a["staged"]["later_date_of_staged_mst"] is False and b["staged"]["later_date_of_staged_mst"] is True
    assert b["staged"]["mst_effective_dates"] == ["20200101", "20200701"] and "단계 시행" in b["statement"]
    assert a["promulgated_not_yet_effective"][0]["effective_date"] == "20200701"


def test_annex_as_of_not_yet_effective_and_default_today(fake):
    out = fake("annex_as_of", law_name=DEC, annex_no=2)
    assert out["as_of"] == TODAY and out["version"]["mst"] == "5002"
    assert out["promulgated_not_yet_effective"][0]["mst"] == "6002" and "시행 전인 개정 1건" in out["statement"]
    fut = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20270301")
    assert fut["version"]["mst"] == "6002" and fut["not_yet_effective_today"] is True
    assert "오늘 기준 아직 시행 전" in fut["statement"] and any("미래 날짜" in w for w in fut["warnings"])


def test_annex_as_of_text_view_offsets_and_article_filter(fake):
    out = fake("annex_as_of", law_name=DEC, annex_no="별표 2", as_of="20160301", view="text")
    lines = HEAVY_SHAPE.splitlines()
    assert out["text"]["lines"] == [ln.rstrip() for ln in lines] and out["lines_total"] == len(lines)
    nxt = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301", view="text", offset=5)
    assert nxt["text"]["lines"][0] == lines[5].rstrip() and nxt["text"]["line_offset"] == 5
    only = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301", article=14)
    assert [r["label"] for r in only["rows"]] == ["나."] and only["rows_total"] == 1 and "법 제14조를" in only["statement"]
    sub = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301", article=13)   # named by the parent row
    assert [r["label"] for r in sub["rows"]] == ["가."] and len(sub["rows"][0]["sub_rows"]) == 2


def test_continued_table_starting_with_a_sub_row_label_reads_siblings():
    cont = """┌──┬──┬──┐
│위반행위│해당 법조문│과태료 금액│
├──┼──┼──┤
│1) 법 제17조를 위반한 경우│법 제51조│30만원│
│2) 법 제18조를 위반한 경우│법 제51조│50만원│
└──┴──┴──┘"""
    res = ap.annex_rows(unit(cont))
    assert [(r["label"], r["amounts"]["과태료금액"]) for r in res["rows"]] == [("1)", "30만원"), ("2)", "50만원")]
    old = ap.parse_fine_table(ap.box_tables(cont)[0])          # current-text reader unchanged
    assert old is None or [r["label"] for r in old["rows"]] == ["1)"]
    assert ap.fine_rows_for(unit(cont), 18, 0, normalize=True)["rows"][0]["amounts"] == {"과태료금액": "50만원"}


def test_annex_as_of_article_filter_keeps_only_the_sub_rows_that_name_it(fake):
    table = """┌──┬──┬──┐
│위반행위│근거 법조문│금액│
├──┼──┼──┤
│가. 게시 의무 위반│법 제33조│    │
│ 1) 법 제17조를 위반한 경우│    │30만원│
│ 2) 법 제18조를 위반한 경우│    │50만원│
└──┴──┴──┘"""
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit(table))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301", article=18)
    (r,) = out["rows"]
    assert r["matched_in"] == "sub_row" and [s["label"] for s in r["sub_rows"]] == ["2)"]
    assert r["sub_rows"][0]["amounts"] == {"금액": "50만원"}


def test_annex_as_of_size_budget_pages_rows(fake):
    big = "\n".join(["┌──┬──┬──┐", "│위반행위│근거 법조문│금액│", "├──┼──┼──┤"]
                    + [f"│{i}. 법 제14조를 위반한 경우 {'가' * 300}│법 제33조│{i}0│" for i in range(1, 91)] + ["└──┴──┴──┘"])
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit(big))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    size = len(json.dumps(out, ensure_ascii=False, indent=2))
    assert out["rows_total"] == 90 and 0 < out["rows_returned"] < 90 and size <= 24000
    assert out["next_offset"] == out["rows_returned"] and f"offset={out['next_offset']}" in out["statement"]
    more = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301", offset=out["next_offset"])
    assert more["rows"][0]["label"] == f"{out['rows_returned'] + 1}."


def test_annex_as_of_text_not_available_never_falls_back(fake):
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit("[별표 2]\n과태료의 부과기준"))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["status"] == "ok" and out["annex"]["text_available"] is False
    assert "rows" not in out and "text" not in out
    assert "텍스트 본문이 제공되지 않습니다" in out["statement"] and "현행 별표로 대신하지 않았습니다" in out["statement"]
    assert services() == [("4002", "20150101")]


def test_annex_as_of_unreadable_table_gives_published_lines(fake):
    broken = "┌──┬──┐\n│위반행위│금액│\n├──┼──┤\n│가. 법 제14조│10│20│\n└──┴──┘"
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit(broken))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["table"]["parsed"] is False and "rows" not in out and out["text"]["lines"] == broken.splitlines()
    assert "표를 확실하게 읽지 못해" in out["statement"]


def test_annex_as_of_missing_annex_before_first_and_errors(fake):
    out = fake("annex_as_of", law_name=DEC, annex_no=9, as_of="20160301")
    assert out["status"] == "error" and out["reason"] == "ANNEX_NOT_FOUND" and "별표 2" in " ".join(out["hints"])
    out = fake("annex_as_of", law_name=DEC, annex_no=1, as_of="20160301")       # 서식 1 is not 별표 1
    assert out["reason"] == "ANNEX_NOT_FOUND"
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20100101")
    assert out["status"] == "ok" and out["in_force"] is False and out["reason"] == "BEFORE_FIRST_ENFORCEMENT"
    assert "rows" not in out and services() == []
    assert fake("annex_as_of", law_name="없는법", annex_no=2)["status"] == "error"
    assert fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160231")["status"] == "error"
    assert fake("annex_as_of", law_name=DEC, annex_no=2, view="x")["status"] == "error"


def test_annex_as_of_body_of_another_date_is_refused(fake):
    Fake.bodies[("4002", "20150101")] = body(DEC, "20200101", unit(HEAVY_SHAPE))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["status"] == "error" and out["reason"] == "BODY_EFFECTIVE_DATE_MISMATCH"


def test_annex_as_of_short_name_page_uses_the_history_and_by_id(fake):
    Fake.page_size = 2         # the name page holds only the two newest rows: not enough for 2016
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["version"]["mst"] == "4002"
    lids = [p for e, p in Fake.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(lids) == 1 and lids[0].get("sort") == "efdes"
    out = fake("annex_as_of", law_name="999002", annex_no=2, as_of="20160301")
    assert out["version"]["mst"] == "4002" and out["law"]["law_id"] == "999002"
    assert not [p for e, p in Fake.calls if e == "/DRF/lawSearch.do" and p.get("query")]


def test_annex_as_of_hard_call_cap(fake, monkeypatch):
    import lexlink.upstream_count as uc
    orig = uc.count_logical_call

    def twice():        # every request counts twice: name + history + body = 6 > the cap of 5
        orig()
        orig()
    monkeypatch.setattr(uc, "count_logical_call", twice)
    Fake.page_size = 2
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["status"] == "error" and out["reason"] == "CALL_BUDGET"
    assert services() == []          # stopped before the body: no unverified answer


def test_annex_policy():
    pol = TOOL_POLICIES["annex_as_of"]
    assert pol["upstream_calls"] == 5 and pol["evidence"] == "derived" and pol["category"] == "law_history"
    assert pol["may_expose_credential"] is False


# ---------------------------------------------------------------------------
# article_penalties(as_of)
# ---------------------------------------------------------------------------

def test_penalties_as_of_reads_law_decree_and_annex_of_that_date(fake):
    out = fake("article_penalties", law_name=LAW, article=14, as_of="2016-03-01")
    assert out["status"] == "ok" and out["as_of"] == "20160301"
    assert out["law"]["mst"] == "4001" and out["law"]["effective_date"] == "20150101"
    assert set(services()) == {("4001", "20150101"), ("4002", "20150101")}
    (r,) = out["fine_schedule"]
    assert r["label"] == "나." and r["amounts"] == {"1차": "20", "2차": "40", "3차이상": "80"}
    assert r["source_lines"][0].startswith("┃")                         # published lines
    src = out["fine_schedule_source"]
    assert src["mst"] == "4002" and src["decree_effective_date"] == "20150101"
    vu = out["versions_used"]
    assert vu["law"]["version"]["mst"] == "4001" and vu["decree"]["version"]["mst"] == "4002"
    st = out["statement"]
    assert st.startswith("기준일 20160301에 시행 중이던 버전 기준(") and "시험법 MST 4001(시행 20150101" in st
    assert "시험법 시행령 MST 4002(시행 20150101)" in st
    assert out["source_url"].endswith("lsiSeq=4001&efYd=20150101")
    assert out["upstream_calls"] <= 5


def test_penalties_as_of_staged_decree_date(fake):
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20200801")
    assert out["fine_schedule_source"]["mst"] == "4502" and out["fine_schedule_source"]["decree_effective_date"] == "20200701"
    assert out["fine_schedule"][0]["amounts"] == {"금액": "100만원"}
    assert out["versions_used"]["decree"]["staged"]["later_date_of_staged_mst"] is True
    assert "단계 시행 MST의 뒤 시행일" in out["statement"]


def test_penalties_without_as_of_is_unchanged(fake):
    out = fake("article_penalties", law_name=LAW, article=14)
    assert "as_of" not in out and "versions_used" not in out and not out["statement"].startswith("기준일")
    assert out["law"]["mst"] == "5001" and out["fine_schedule_source"]["mst"] == "5002"


def test_penalties_as_of_unavailable_annex_text_and_before_first(fake):
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit("[별표 2]\n과태료의 부과기준"))
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20160301")
    assert out["fine_schedule"] == [] and out["fine_schedule_source"]["text_available"] is False
    assert any("텍스트 본문이 제공되지 않습니다" in w and "현행 별표로 대신하지 않았습니다" in w for w in out["warnings"])
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20100101")
    assert out["status"] == "error" and out["reason"] == "BEFORE_FIRST_ENFORCEMENT"
    Fake.rows = LAW_ROWS + [r for r in DEC_ROWS if r["시행일자"] >= "20200101"]   # the 시행령 began in 2020
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20160301")
    assert out["fine_schedule"] == [] and any("시행되기 전입니다" in w for w in out["warnings"])
    assert ("5002", "20260101") not in services()                       # never the current 별표 instead


def test_penalties_as_of_decree_history_over_budget_is_said(fake, monkeypatch):
    import lexlink.upstream_count as uc
    orig = uc.count_logical_call
    n = []

    def first_costs_two():            # the law's name search costs 2: law 2 + history 1 + body 1, one call left
        orig()
        if not n:
            n.append(1)
            orig()
    monkeypatch.setattr(uc, "count_logical_call", first_costs_two)
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20160301")
    assert out["status"] == "ok" and out["fine_schedule"] == []
    assert any("호출 상한" in w for w in out["warnings"]) and out["upstream_calls"] <= 5
    assert ("5002", "20260101") not in services() and ("4002", "20150101") not in services()


def test_penalties_as_of_finds_the_decree_id_on_the_law_page_and_stays_within_five(fake):
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20160301")
    searches = [p for e, p in Fake.calls if e == "/DRF/lawSearch.do"]
    assert [p.get("LID") for p in searches] == [None, "999001", "999002"]      # name, law history, 시행령 history
    assert searches[0].get("sort") == "efdes"      # newest first over every matching law: the 시행령 rows are on the page
    assert out["upstream_calls"] == 5 and out["fine_schedule_source"]["mst"] == "4002"
    by_id = fake("article_penalties", law_id="999001", article=14, as_of="20160301")
    assert by_id["fine_schedule_source"]["mst"] == "4002" and by_id["upstream_calls"] == 5   # history, body, 시행령 search, history, body


def test_penalties_as_of_law_history_reads_more_pages_within_the_cap(fake):
    old = [row(LAW, "999001", str(3000 + i), f"{1990 + i // 10}{(i % 10) + 1:02d}01", "19890101") for i in range(150)]
    Fake.rows = LAW_ROWS + old + DEC_ROWS
    for r in old:
        Fake.bodies[(r["법령일련번호"], r["시행일자"])] = {"법령": {**law_body()["법령"], "기본정보": {"법령명_한글": LAW, "시행일자": r["시행일자"]}}}
    out = fake("article_penalties", law_name=LAW, article=14, as_of="19900301")
    assert out["status"] == "ok" and out["law"]["effective_date"] == "19900301"
    assert len([p for e, p in Fake.calls if e == "/DRF/lawSearch.do" and p.get("LID")]) == 2    # two history pages
    assert any("호출 상한" in w for w in out["warnings"]) and out["upstream_calls"] <= 5         # no room for the 시행령


# ---------------------------------------------------------------------------
# #124 review: renamed laws (the name search lists only the rows under the queried name)
# ---------------------------------------------------------------------------

def _amounts(a):
    return HEAVY_SHAPE.replace("20  │40  │80", f"{a:<4}│{2 * a:<4}│{4 * a}")


# 시행령 999010: 수질환경시험법 시행령 (2005, 2008) -> 수질수생태시험법 시행령 (2012, 2016) -> 물환경시험법 시행령 (2018, 2024 현행)
WATER_DEC = [("수질환경시험법 시행령", "7005", "20050101", 11), ("수질환경시험법 시행령", "7008", "20080101", 12),
             ("수질수생태시험법 시행령", "7012", "20120101", 13), ("수질수생태시험법 시행령", "7016", "20160101", 14),
             ("수질수생태시험법 시행령", "7017", "20170601", 22),
             ("물환경시험법 시행령", "7018", "20180101", 15), ("물환경시험법 시행령", "7024", "20240101", 16)]
# 법률 999009: 수질수생태시험법 (2012, 2016) -> 물환경시험법 (2018 현행)
WATER_LAW = [("수질수생태시험법", "6012", "20120101"), ("수질수생태시험법", "6016", "20160101"), ("물환경시험법", "6018", "20180101")]
# 시행령 999020: 고용평등시험법 시행령 (2001, 2005) -> 고용평등과 가정 양립 시험법 시행령 (2008, 2020 현행)
EQ_DEC = [("고용평등시험법 시행령", "8001", "20010101", 17), ("고용평등시험법 시행령", "8005", "20050101", 18),
          ("고용평등과 가정 양립 시험법 시행령", "8008", "20080101", 19), ("고용평등과 가정 양립 시험법 시행령", "8020", "20200101", 21)]


def _renamed():
    rows, bodies = [], {}
    for lst, lid in ((WATER_DEC, "999010"), (EQ_DEC, "999020")):
        for i, (nm, mst, ef, a) in enumerate(lst):
            rows.append(row(nm, lid, mst, ef, ef, "현행" if i == len(lst) - 1 else "연혁", "대통령령"))
            bodies[(mst, ef)] = body(nm, ef, unit(_amounts(a), ef=ef))
    for i, (nm, mst, ef) in enumerate(WATER_LAW):
        rows.append(row(nm, "999009", mst, ef, ef, "현행" if i == len(WATER_LAW) - 1 else "연혁"))
        bodies[(mst, ef)] = {"법령": {**law_body()["법령"], "기본정보": {"법령명_한글": nm, "시행일자": ef}}}
    Fake.rows, Fake.bodies = rows, bodies


@pytest.mark.parametrize("name, as_of, mst, first", [
    ("수질수생태시험법 시행령", "20240101", "7024", "16"),            # old name, date after the rename: not the 2016 table
    ("물환경시험법 시행령", "20170101", "7016", "14"),                # current name, date before it: not "before the first version"
    ("고용평등시험법 시행령", "20200101", "8020", "21"),              # old name, current version
    ("수질환경시험법 시행령", "20240101", "7024", "16"),              # first name, two renames later
    ("고용평등과 가정 양립 시험법 시행령", "20050101", "8005", "18"),  # current name, date under the old name
    ("수질수생태시험법 시행령", "20130101", "7012", "13"),            # inside the old name's own stretch
])
def test_renamed_law_picks_the_version_in_force(fake, name, as_of, mst, first):
    _renamed()
    out = fake("annex_as_of", law_name=name, annex_no=2, as_of=as_of)
    assert out["status"] == "ok" and out["in_force"] is True, out.get("message")
    assert out["version"]["mst"] == mst and out["rows"][1]["amounts"]["1차"] == first
    assert out["upstream_calls"] <= 5
    assert len([p for e, p in Fake.calls if e == "/DRF/lawSearch.do" and p.get("LID")]) == 1   # always the 법령ID history


def test_renamed_law_article_penalties_reads_old_names(fake):
    _renamed()
    out = fake("article_penalties", law_name="물환경시험법", article=14, as_of="20170101")
    assert out["status"] == "ok", out.get("message")
    assert out["law"]["mst"] == "6016" and out["fine_schedule_source"]["mst"] == "7016"
    assert out["fine_schedule_source"]["decree"] == "수질수생태시험법 시행령"   # the 시행령's name on that date
    assert out["fine_schedule"][0]["amounts"]["1차"] == "14"
    assert out["upstream_calls"] <= 5
    assert ("7024", "20240101") not in services()


def test_penalties_as_of_hard_call_cap(fake, monkeypatch):
    import lexlink.upstream_count as uc
    orig = uc.count_logical_call

    def thrice():
        orig()
        orig()
        orig()
    monkeypatch.setattr(uc, "count_logical_call", thrice)
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20160301")
    assert out["status"] == "error" and out["reason"] == "CALL_BUDGET"
    assert fake("article_penalties", law_name=LAW, article=14)["status"] == "ok"     # no cap without as_of


def test_deleted_annex_and_bare_label_and_entities(fake):
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit("", title="삭제 &lt;2013.6.28&gt;"))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["status"] == "ok" and out["annex"]["deleted"] is True and "text_available" not in out["annex"]
    assert out["annex"]["title"] == "삭제 <2013.6.28>" and "삭제된 별표" in out["statement"]
    assert "이미지" not in out["statement"]
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit(HEAVY_SHAPE, no="0000"))
    out = fake("annex_as_of", law_name=DEC, annex_no="별표", as_of="20160301")
    assert out["annex"]["label"] == "별표" and "별표 0" not in out["statement"]
    assert ap.parse_annex_no("[별표]") == (0, 0) and ap.annex_label(0, 0) == "별표"


def test_tables_with_other_columns_warn(fake):
    two = HEAVY_SHAPE + "\n" + OLD_COLUMN_SHAPE
    Fake.bodies[("4002", "20150101")] = body(DEC, "20150101", unit(two))
    out = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
    assert out["table"]["tables"] == 2 and any("표마다 열 제목" in w for w in out["warnings"])


def test_renamed_law_article_penalties_after_the_last_old_name_row(fake):
    _renamed()
    # 2017-08-01: the 시행령's last row under the old name is 2017-06-01; the 법령ID history picks it
    out = fake("article_penalties", law_name="물환경시험법", article=14, as_of="20170801")
    assert out["status"] == "ok" and out["law"]["mst"] == "6016" and out["fine_schedule_source"]["mst"] == "7017"
    assert out["fine_schedule"][0]["amounts"]["1차"] == "22" and out["upstream_calls"] <= 5
    by_name = fake("annex_as_of", law_name="수질수생태시험법 시행령", annex_no=2, as_of="20170801")
    by_id = fake("annex_as_of", law_name="999010", annex_no=2, as_of="20170801")
    assert by_name["version"]["mst"] == by_id["version"]["mst"] == "7017"


@pytest.mark.parametrize("as_of, mst", [("20050101", "8005"), ("20030101", "8001"), ("20210101", "8020")])
def test_old_name_search_that_also_lists_the_current_row(fake, as_of, mst):
    _renamed()
    Fake.add_current = True
    out = fake("annex_as_of", law_name="고용평등시험법 시행령", annex_no=2, as_of=as_of)
    assert out["version"]["mst"] == mst


# 시행령 999030, one name over two stretches (as 시설물의 안전 및 유지관리에 관한 특별법 시행령, measured 2026-12-16):
# 시설시험법 시행령 (2010, 2014) -> 시설관리시험법 시행령 (2016) -> 시설시험법 시행령 again (전부개정, staged MST 9018:
# 2018-01-18 and 2019-03-14; 2020 현행)
FAC = [("시설시험법 시행령", "9010", "20100101", "20100101", 11), ("시설시험법 시행령", "9014", "20140101", "20140101", 12),
       ("시설관리시험법 시행령", "9016", "20160101", "20160101", 13),
       ("시설시험법 시행령", "9018", "20180118", "20180118", 14), ("시설시험법 시행령", "9018", "20190314", "20180118", 15),
       ("시설시험법 시행령", "9020", "20200101", "20200101", 16)]


def _facility():
    rows, bodies = [], {}
    for i, (nm, mst, ef, anc, a) in enumerate(FAC):
        rows.append(row(nm, "999030", mst, ef, anc, "현행" if i == len(FAC) - 1 else "연혁", "대통령령"))
        bodies[(mst, ef)] = body(nm, ef, unit(_amounts(a), ef=ef))
    Fake.rows, Fake.bodies = rows, bodies


@pytest.mark.parametrize("as_of, mst, ef, first", [
    ("20170101", "9016", "20160101", "13"),     # the gap under the other name: the name rows would say 2014
    ("20180118", "9018", "20180118", "14"),
    ("20180601", "9018", "20180118", "14"),
    ("20181213", "9018", "20180118", "14"),
    ("20190201", "9018", "20180118", "14"),     # law_as_of's rule: the staged MST's first date until 2019-03-14
    ("20190314", "9018", "20190314", "15"),
])
def test_one_name_over_two_stretches_name_and_id_agree(fake, as_of, mst, ef, first):
    _facility()
    by_name = fake("annex_as_of", law_name="시설시험법 시행령", annex_no=2, as_of=as_of)
    by_id = fake("annex_as_of", law_name="999030", annex_no=2, as_of=as_of)
    for out in (by_name, by_id):
        assert (out["version"]["mst"], out["version"]["effective_date"]) == (mst, ef)
        assert out["rows"][1]["amounts"]["1차"] == first and out["upstream_calls"] <= 5
    if mst == "9018":
        assert "단계 시행 MST(시행일 20180118·20190314)" in by_name["statement"]
    if as_of == "20170101":
        assert "시설관리시험법 시행령(현재 시설시험법 시행령)" in by_name["statement"]     # the name in force that day


def test_same_name_predecessor_is_followed_by_name_not_by_id(fake):
    old = [row("직제시험령", "999040", "9501", "19950101", "19950101", "연혁", "대통령령")]
    new = [row("직제시험령", "999041", "9801", "19980101", "19980101", "현행", "대통령령")]
    Fake.rows = old + new
    Fake.bodies = {("9501", "19950101"): body("직제시험령", "19950101", unit(_amounts(11))),
                   ("9801", "19980101"): body("직제시험령", "19980101", unit(_amounts(12)))}
    out = fake("annex_as_of", law_name="직제시험령", annex_no=2, as_of="19960101")
    assert out["in_force"] is True and out["version"]["mst"] == "9501"
    assert out["same_name_predecessor"] == {"law_id": "999040", "replaced_law_id": "999041", "law_name": "직제시험령"}
    assert out["upstream_calls"] <= 5
    by_id = fake("annex_as_of", law_name="999041", annex_no=2, as_of="19960101")
    assert by_id["in_force"] is False and by_id["reason"] == "BEFORE_FIRST_ENFORCEMENT"


def test_stale_staged_date_of_an_older_mst_is_picked_as_law_as_of_and_said(fake):
    # as 시설물의 안전 및 유지관리에 관한 특별법 시행령 on 2019-02-01: the older MST 9016 has a staged date 2019-01-01, after the
    # 전부개정 MST 9018 (공포 2018-01-18) came into force; law_as_of's rule takes 9016@20190101, and the answer says so
    _facility()
    Fake.rows.append(row("시설관리시험법 시행령", "999030", "9016", "20190101", "20160101", "연혁", "대통령령"))
    Fake.bodies[("9016", "20190101")] = body("시설관리시험법 시행령", "20190101", unit(_amounts(23), ef="20190101"))
    for law_name in ("시설시험법 시행령", "999030"):
        out = fake("annex_as_of", law_name=law_name, annex_no=2, as_of="20190201")
        assert (out["version"]["mst"], out["version"]["effective_date"]) == ("9016", "20190101")
        assert out["staged"]["later_date_of_staged_mst"] is True
        assert out["announced_later_in_force"]["mst"] == "9018"
        assert "나중에 공포된 MST 9018" in out["statement"] and any("law_as_of 규칙" in w for w in out["warnings"])


# rows of heavy-line tables are set apart by blank lines; one row's label lost its "." (as 정보통신망법 시행령 별표 9)
GAP_SHAPE = """┏━━━━━━━━━━━━━┯━━━━━━━━━━━┯━━━┯━━━┓
┃위반행위                  │근거 법조문           │1회   │2회   ┃
┠─────────────┼───────────┼───┼───┨
┃                          │                      │      │      ┃
┃투. 법 제64조제2항에 따른 │법 제76조제4항제23호  │300   │600   ┃
┃자료를 내지 않은 경우     │                      │      │      ┃
┃                          │                      │      │      ┃
┃푸 법 제64조제3항에 따른  │법 제76조제4항제24호  │300   │600   ┃
┃검사를 거부한 경우        │                      │      │      ┃
┃                          │                      │      │      ┃
┃후. 법 제65조를 위반한 경 │법 제76조제4항제25호  │100   │200   ┃
┃우                        │                      │      │      ┃
┗━━━━━━━━━━━━━┷━━━━━━━━━━━┷━━━┷━━━┛
"""


def test_a_row_whose_label_lost_its_dot_is_its_own_row_never_joined():
    res = ap.fine_rows_for(unit(GAP_SHAPE), 64, 0)
    assert res["parsed"]
    assert [(r["label"], r["basis"], r["amounts"]) for r in res["rows"]] == [
        ("투.", "법 제76조제4항제23호", {"1회": "300", "2회": "600"}),
        ("푸", "법 제76조제4항제24호", {"1회": "300", "2회": "600"})]      # never "300300"
    assert ap.next_hangul_label("투.") == "푸" and ap.next_hangul_label("하.") == "거" and ap.next_hangul_label("1.") is None


def test_an_unlabelled_row_after_a_blank_line_is_not_read():
    # not the next label in order: the line cannot be placed with certainty, so the table is not read
    bad = GAP_SHAPE.replace("┃푸 법 제64조제3항에 따른  ", "┃법 제64조제3항에 따른    ")
    assert ap.fine_rows_for(unit(bad), 64, 0)["parsed"] is False
    assert ap.annex_rows(unit(bad))["parsed"] is False


# ---------------------------------------------------------------------------
# #129 follow-ups
# ---------------------------------------------------------------------------

def _same_name_laws():
    """근로기준법-like: an older 법령ID of the same name (in force until 1997), the current one from 1997-03-13."""
    old = [row("근로시험법", "999050", "8501", "19900101", "19891201"),
           row("근로시험법", "999050", "8601", "19970313", "19970313", "연혁")]   # its repeal date row (no body needed)
    new = [row("근로시험법", "999051", "9701", "19970313", "19970313", "연혁"),
           row("근로시험법", "999051", "9901", "20260101", "20251201", "현행")]
    Fake.rows = old + new
    old[1]["제개정구분명"] = "폐지"
    lb = law_body()["법령"]
    Fake.bodies = {(m, ef): {"법령": {**lb, "기본정보": {"법령명_한글": "근로시험법", "시행일자": ef}}}
                   for m, ef in (("8501", "19900101"), ("9701", "19970313"), ("9901", "20260101"))}


def test_penalties_as_of_follows_the_same_name_predecessor_within_five(fake):
    _same_name_laws()
    Fake.page_size = 1          # the newest-first name page lists only the current 법령ID: one more search finds the old one
    out = fake("article_penalties", law_name="근로시험법", article=45, as_of="19950101")
    assert out["status"] == "ok" and out["law"]["law_id"] == "999050" and out["law"]["mst"] == "8501"
    assert out["same_name_predecessor"] == {"law_id": "999050", "replaced_law_id": "999051", "law_name": "근로시험법"}
    assert any("구법(법령ID 999050)이 시행 중이었습니다" in w for w in out["warnings"])
    assert any("same_name_laws): 999051" in w for w in out["warnings"])
    assert out["upstream_calls"] <= 5 and len(Fake.calls) <= 5
    assert [p.get("efYd") for e, p in Fake.calls if e == "/DRF/lawSearch.do"][2] == "19000101~19970312"
    by_id = fake("article_penalties", law_id="999051", article=45, as_of="19950101")    # by 법령ID: never followed (law_as_of)
    assert by_id["status"] == "error" and by_id["reason"] == "BEFORE_FIRST_ENFORCEMENT"
    old_id = fake("article_penalties", law_id="999050", article=45, as_of="19950101")
    assert old_id["law"]["mst"] == "8501"


def test_penalties_as_of_predecessor_over_the_cap_is_call_budget(fake, monkeypatch):
    import lexlink.upstream_count as uc
    orig = uc.count_logical_call
    n = []

    def first_costs_three():          # name search 3 + history 1: no room for the same-name search, its history and the body
        orig()
        if not n:
            n.append(1)
            orig()
            orig()
    _same_name_laws()
    Fake.page_size = 1
    monkeypatch.setattr(uc, "count_logical_call", first_costs_three)
    out = fake("article_penalties", law_name="근로시험법", article=45, as_of="19950101")
    assert out["status"] == "error" and out["reason"] == "CALL_BUDGET"
    assert "같은 이름의 구법" in out["message"] and any("law_id로 다시 호출" in h for h in out["hints"])
    assert not services()           # no body of another date read


def test_penalties_as_of_restores_same_name_laws_or_says_it_was_not_checked(fake):
    _same_name_laws()
    # the newest-first name page (3 rows) holds the current 법령ID's newest row and its 시행령's; the name-sorted page
    # holds the law's own rows, the older 법령ID's too
    Fake.rows += [row("근로시험법 시행령", "999052", "9902", "20260101", "20251201", "현행", "대통령령"),
                  row("근로시험법 시행령", "999052", "9802", "20250101", "20241201", "연혁", "대통령령")]
    Fake.page_size = 3
    out = fake("article_penalties", law_name="근로시험법", article=45, as_of="20260301")     # no 과태료: calls to spare
    assert out["law"]["law_id"] == "999051"
    assert any(w.startswith("같은 이름의 다른 법령ID가 있습니다(same_name_laws): 999050") for w in out["warnings"])
    searches = [p for e, p in Fake.calls if e == "/DRF/lawSearch.do"]
    assert searches[-1].get("sort") is None and out["upstream_calls"] == 4 <= 5
    full = fake("article_penalties", law_name="근로시험법", article=45)         # the current-text answer says the same
    assert any("same_name_laws): 999050" in w for w in full["warnings"])
    Fake.page_size = 100    # the page lists every row: no extra search
    out = fake("article_penalties", law_name="근로시험법", article=45, as_of="20260301")
    assert any("same_name_laws): 999050" in w for w in out["warnings"]) and out["upstream_calls"] == 3


def test_penalties_as_of_same_name_note_when_the_cap_is_used_by_the_decree(fake):
    Fake.page_size = 3      # name page: 시험법 시행령 rows (newest first) and the law's own newest row only
    Fake.rows = LAW_ROWS + DEC_ROWS + [row(LAW, "999009", "1001", "19900101", "19891201")]
    out = fake("article_penalties", law_name=LAW, article=14, as_of="20160301")
    assert out["upstream_calls"] == 5 and out["fine_schedule_source"]["mst"] == "4002"
    assert any("호출 상한 때문에 확인하지 못했습니다" in w for w in out["warnings"])


def _staged_law():
    # MST 7001 is staged (2018-01-01 and 2019-01-01); 7002 and 7003 were promulgated later on the same day and came into
    # force before 2019-01-01. law_as_of's announcement_order_inversion names the latest (공포일자, 공포번호): 7003
    Fake.rows = [row("단계시험법", "999070", "7001", "20190101", "20170101"),
                 row("단계시험법", "999070", "7001", "20180101", "20170101"),
                 row("단계시험법", "999070", "7002", "20180901", "20180601"),
                 row("단계시험법", "999070", "7003", "20180701", "20180601"),
                 row("단계시험법", "999070", "7101", "20260101", "20251201", "현행")]
    lb = law_body()["법령"]
    Fake.bodies = {("7001", "20190101"): {"법령": {**lb, "기본정보": {"법령명_한글": "단계시험법", "시행일자": "20190101"}}}}


def test_penalties_as_of_stale_staged_version_warns_and_names_law_as_of_mst(fake):
    _staged_law()
    out = fake("article_penalties", law_name="단계시험법", article=45, as_of="20190201")
    assert out["law"]["mst"] == "7001" and out["law"]["effective_date"] == "20190101"
    assert out["versions_used"]["law"]["announced_later_in_force"]["mst"] == "7003"
    assert any(w.startswith("확인 필요: 법: law_as_of 규칙") and "MST 7003" in w for w in out["warnings"])
    la = fake("law_as_of", law_name="단계시험법", as_of="20190201")
    assert la["announcement_order_inversion"]["earlier_effective_version"]["mst"] == "7003"


def test_annex_as_of_unregistered_decree_abbreviation_resolves_cold_within_five(fake):
    import lexlink.resolver as resolver_mod
    for r_ in LAW_ROWS:
        r_["법령약칭명"] = "시험약칭법"
    try:
        resolver_mod._resolver = resolver_mod.LawNameResolver()        # cold: nothing learned
        cold = fake("annex_as_of", law_name="시험약칭법 시행령", annex_no=2, as_of="20160301")
        assert cold["status"] == "ok" and cold["version"]["mst"] == "4002" and cold["upstream_calls"] <= 5
        assert cold["law"]["law_name"] == DEC and any("법령약칭명" in w for w in cold["warnings"])
        warm = fake("annex_as_of", law_name="시험약칭법 시행령", annex_no=2, as_of="20160301")   # the 약칭 is learned now
        assert (warm["version"], warm.get("rows"), warm["warnings"]) == (cold["version"], cold.get("rows"), cold["warnings"])
    finally:
        for r_ in LAW_ROWS:
            r_["법령약칭명"] = ""
        resolver_mod._resolver = resolver_mod.LawNameResolver()


def test_annex_as_of_predecessor_wording_and_not_found(fake):
    _same_name_laws()
    Fake.rows[1]["시행일자"] = "19920101"          # the old 법령ID repealed on 1992-01-01
    out = fake("annex_as_of", law_name="근로시험법", annex_no=2, as_of="19950101")
    assert out["reason"] == "AFTER_REPEAL" and out["same_name_predecessor"]["law_id"] == "999050"
    assert any("구법(법령ID 999050)도 그날 이미 폐지된 뒤였습니다" in w for w in out["warnings"])
    assert not any("현행 법령ID" in w for w in out["warnings"])
    assert not any("시행 중이었습니다" in w for w in out["warnings"])
    nf = fake("annex_as_of", law_name="근로시험법", annex_no=2, as_of="19910101")      # the old body has no 별표
    assert nf["reason"] == "ANNEX_NOT_FOUND" and "같은 이름의 구법 법령ID 999050" in nf["message"]


def test_annex_as_of_before_first_names_same_name_laws_of_another_lineage(fake):
    other = [row("직제시험규칙", "999080", "8801", "19990101", "19990101", "연혁", "농림부령")]
    cur = [row("직제시험규칙", "999081", "9811", "20130324", "20130324", "현행", "해양부령")]
    Fake.rows = other + cur
    out = fake("annex_as_of", law_name="직제시험규칙", annex_no=1, as_of="20000101")
    assert out["reason"] == "BEFORE_FIRST_ENFORCEMENT"
    assert "같은 이름·같은 법령구분의 구법도 그날 시행 중이지 않았습니다" in out["statement"]
    assert "999080(농림부령)" in out["statement"]

# ---------------------------------------------------------------------------
# #130 review M1/M1b: amounts that cannot be placed with certainty are never read
# ---------------------------------------------------------------------------

# as 도로교통법 시행령 별표 6: one "1) 승합 2) 승용 3) 이륜" list in the amount cell is shared by every 목 of the row,
# but it is printed on the lines of the first 목s (and 라. has its own list)
ROAD_SHAPE = """┏━━━━━━━━━━━━━━━━━━━━┯━━━━━━━━┯━━━━━━━━━━━━┓
┃위반행위 및 행위자                      │근거 법조문     │과태료 금액             ┃
┠────────────────────┼────────┼────────────┨
┃2. 다음 각 목의 어느 하나에 해당하는    │제160조제3항    │1) 승합자동차등: 10만원 ┃
┃차의 고용주등                           │                │2) 승용자동차등: 9만원  ┃
┃  가. 법 제13조제3항을 위반하여 중앙선  │                │3) 이륜자동차등: 7만원  ┃
┃을 침범한 차                            │                │                        ┃
┃  나. 법 제25조의2제1항을 위반한 차     │                │                        ┃
┠────────────────────┼────────┼────────────┨
┃4의2. 다음 각 목의 어느 하나에 해당하는 │제160조제3항    │                        ┃
┃차의 고용주등                           │                │                        ┃
┃  가. 법 제18조를 위반하여 횡단ㆍ유턴ㆍ │                │1) 승합자동차등: 8만원  ┃
┃후진을 한 차                            │                │2) 승용자동차등: 7만원  ┃
┃  나. 법 제21조제1항 및 제3항을 위반하  │                │3) 이륜자동차등: 5만원  ┃
┃여 앞지르기를 한 차                     │                │                        ┃
┃  다. 법 제22조를 위반하여 앞지르기를   │                │                        ┃
┃한 차                                   │                │                        ┃
┃  라. 법 제62조를 위반하여 고속도로등에 │                │1) 승합자동차등: 6만원  ┃
┃서 횡단ㆍ유턴ㆍ후진을 한 차             │                │2) 승용자동차등: 5만원  ┃
┃                                        │                │3) 이륜자동차등: 4만원  ┃
┗━━━━━━━━━━━━━━━━━━━━┷━━━━━━━━┷━━━━━━━━━━━━┛
"""


def test_a_shared_amount_list_split_over_the_sub_rows_is_not_read():
    for art in (13, 21, 22):
        assert ap.fine_rows_for(unit(ROAD_SHAPE), art, 0, normalize=True)["parsed"] is False
    assert ap.annex_rows(unit(ROAD_SHAPE))["parsed"] is False
    # each shape alone: parent and 하위 행 both with amounts; only some 하위 행 with amounts; a list from "3)"
    two, four = ROAD_SHAPE.split("┠────────────────────┼────────┼────────────┨\n┃4의2.")
    assert ap.annex_rows(unit(two + "┗━━━━━━━━━━━━━━━━━━━━┷━━━━━━━━┷━━━━━━━━━━━━┛\n"))["parsed"] is False
    head = ROAD_SHAPE.split("┃2. ")[0]
    assert ap.annex_rows(unit(head + "┃4의2." + four))["parsed"] is False
    one = head + ("┃1. 법 제5조를 위반한 차의 고용주등        │제160조제3항    │3) 이륜자동차등: 5만원  ┃\n"
                  "┗━━━━━━━━━━━━━━━━━━━━┷━━━━━━━━┷━━━━━━━━━━━━┛\n")
    assert ap.annex_rows(unit(one))["parsed"] is False
    whole = one.replace("3) 이륜자동차등: 5만원", "1) 승합자동차등: 5만원")
    res = ap.annex_rows(unit(whole))
    assert res["parsed"] and res["rows"][0]["amounts"] == {"과태료금액": "1) 승합자동차등: 5만원"}


SHARED_OK = """┌──────┬──────┬───┐
│위반행위    │근거 법조문 │금액  │
├──────┼──────┼───┤
│가. 법 제5조│법 제90조   │100   │
│ 1) 신고 위반│            │      │
│ 2) 보고 위반│            │      │
│나. 법 제6조│법 제91조   │      │
│ 1) 신고 위반│            │10    │
│ 2) 삭제 <2023. 2. 28.>│  │      │
│ 3) 보고 위반│            │      │
│  가) 기한 위반│          │20    │
│  나) 거짓 보고│          │30    │
└──────┴──────┴───┘"""


def test_shared_parent_amount_deleted_sub_rows_and_nested_sub_rows_still_read():
    res = ap.annex_rows(unit(SHARED_OK.replace("│ 3) 보고 위반│            │      │", "│ 3) 보고 위반│            │      │")))
    assert res["parsed"], res
    ga, na = res["rows"]
    assert ga["amounts"] == {"금액": "100"} and all(not s["amounts"] for s in ga["sub_rows"])
    assert [s["amounts"] for s in na["sub_rows"]] == [{"금액": "10"}, {}, {}, {"금액": "20"}, {"금액": "30"}]
    # the same 하위 행 with its own amount and amounts under it: not placed with certainty
    bad = SHARED_OK.replace("│ 3) 보고 위반│            │      │", "│ 3) 보고 위반│            │40    │")
    assert ap.annex_rows(unit(bad))["parsed"] is False


GLUED = """┌──────┬──────┬───┐
│위반행위    │근거 법조문 │금액  │
├──────┼──────┼───┤
│가. 법 제5조│법 제90조   │100   │
│를 위반한 자│            │      │
│나 법 제6조 │            │150   │
│를 위반한 자│            │      │
│다. 법 제7조│법 제92조   │50    │
└──────┴──────┴───┘"""


def test_a_whole_amount_or_citation_followed_by_another_is_not_read():
    assert ap.annex_rows(unit(GLUED))["parsed"] is False                         # never "100150"
    basis = GLUED.replace("│나 법 제6조 │            │150   │", "│나 법 제6조 │법 제91조   │      │")
    assert ap.annex_rows(unit(basis))["parsed"] is False                         # never "법 제90조법 제91조"
    wrapped = GLUED.replace("│100   │", "│1,0   │", 1).replace("│나 법 제6조 │            │150   │", "│            │            │00    │")
    res = ap.annex_rows(unit(wrapped))
    assert res["parsed"] and res["rows"][0]["amounts"] == {"금액": "1,000"}       # a wrapped amount is still joined
    assert ap.parse_fine_table(ap.box_tables(GLUED.replace("나 법", "1의2. 법").replace("가. 법", "1. 법")
                                             .replace("다. 법", "2. 법"))[0])["rows"][1]["label"] == "1의2."


def test_next_label_rule_only_with_its_own_amounts_and_basis_and_no_later_label():
    assert ap.fine_rows_for(unit(GAP_SHAPE), 64, 0)["parsed"]
    # the same line without its 근거: not placed with certainty
    no_basis = GAP_SHAPE.replace("┃푸 법 제64조제3항에 따른  │법 제76조제4항제24호  │", "┃푸 법 제64조제3항에 따른  │                      │")
    assert ap.fine_rows_for(unit(no_basis), 64, 0)["parsed"] is False
    # a "푸." later in the table: the bare "푸" line is not that row
    later = GAP_SHAPE.replace("┃후. 법 제65조를 위반한 경 │", "┃푸. 법 제65조를 위반한 경 │")
    assert ap.fine_rows_for(unit(later), 64, 0)["parsed"] is False


def test_call_budget_after_an_abbreviation_says_to_use_the_official_name(fake, monkeypatch):
    import lexlink.resolver as resolver_mod
    import lexlink.upstream_count as uc
    orig = uc.count_logical_call

    def double():
        orig()
        orig()
    for r_ in LAW_ROWS:
        r_["법령약칭명"] = "시험약칭법"
    try:
        resolver_mod._resolver = resolver_mod.LawNameResolver()
        monkeypatch.setattr(uc, "count_logical_call", double)
        out = fake("annex_as_of", law_name="시험약칭법 시행령", annex_no=2, as_of="20160301")
        assert out["reason"] == "CALL_BUDGET" and any("정식 법령명" in h and "약칭" in h for h in out["hints"])
        pen = fake("article_penalties", law_name="시험약칭법", article=14, as_of="20160301")
        assert pen["reason"] == "CALL_BUDGET" and any("정식 법령명('시험법')" in h for h in pen["hints"])
        plain = fake("annex_as_of", law_name=DEC, annex_no=2, as_of="20160301")
        assert not any("약칭" in h for h in plain.get("hints") or [])
    finally:
        for r_ in LAW_ROWS:
            r_["법령약칭명"] = ""
        resolver_mod._resolver = resolver_mod.LawNameResolver()


LAW_RULE_COLUMN = """┌──────┬──────┬────┐
│위반행위    │해당 법규정 │금액    │
├──────┼──────┼────┤
│1. 법 제12조│법 제39조   │        │
│ 가. 1차    │            │1천만원 │
│ 나. 2차    │            │500만원 │
│2. 법 제14조│법 제39조   │400만원 │
└──────┴──────┴────┘"""


def test_a_column_titled_haedang_beopgyujeong_is_the_basis_on_as_of_reads():
    # as 남녀고용평등법시행령 별표 (2001): the citation is never read as an amount
    res = ap.annex_rows(unit(LAW_RULE_COLUMN))
    assert res["parsed"] and res["columns"]["basis"] == "해당법규정" and res["columns"]["amounts"] == ["금액"]
    one, two = res["rows"]
    assert one["basis"] == "법 제39조" and one["amounts"] == {} and [s["amounts"]["금액"] for s in one["sub_rows"]] == ["1천만원", "500만원"]
    assert two["amounts"] == {"금액": "400만원"}


def _t3(*body):
    head = ["┌──────┬──────┬─────┐", "│위반행위    │근거 법조문 │금액      │", "├──────┼──────┼─────┤"]
    return "\n".join(head + [f"│{v}│{b}│{a}│" for v, b, a in body] + ["└──────┴──────┴─────┘"])


def test_nesting_is_by_label_style_under_a_numbered_row():
    # as 식품위생법 시행령 별표 2 (2015): "2." › "가."(amount), "라." (none) › "1)", "2)" (amounts): read
    food = _t3(("2. 법 제11조 위반", "법 제101조", ""), (" 가. 표시 위반", "", "200만원"),
               (" 라. 기준 위반", "", ""), ("  1) 50% 이상", "", "50만원"), ("  2) 20% 이상", "", "20만원"))
    res = ap.annex_rows(unit(food))
    assert res["parsed"]
    assert [(x["label"], x["amounts"]) for x in res["rows"][0]["sub_rows"]] == [
        ("가.", {"금액": "200만원"}), ("라.", {}), ("1)", {"금액": "50만원"}), ("2)", {"금액": "20만원"})]
    # "2." › "가."(amount) › "1)", "2)" (amounts): a 목 and its own 하위 행 both with amounts: not read
    both = _t3(("2. 법 제11조 위반", "법 제101조", ""), (" 가. 표시 위반", "", "200만원"),
               ("  1) 50% 이상", "", "50만원"), ("  2) 20% 이상", "", "20만원"))
    assert ap.annex_rows(unit(both))["parsed"] is False


def test_an_unspaced_list_and_a_verb_deleted_are_not_exceptions():
    split = _t3(("4의2. 다음 차", "제160조", ""), (" 가. 법 제18조", "", "1)승합: 8만원"), ("한 차", "", "2)승용: 7만원"),
                (" 나. 법 제21조", "", "3)이륜: 5만원"))
    assert ap.annex_rows(unit(split))["parsed"] is False
    verb = _t3(("1. 법 제5조 위반", "법 제90조", ""), (" 가. 위조한 경우", "", "100만원"), (" 나. 삭제 요청 거부", "", ""))
    assert ap.annex_rows(unit(verb))["parsed"] is False
    deleted = _t3(("1. 법 제5조 위반", "법 제90조", ""), (" 가. 위조한 경우", "", "100만원"), (" 나. 삭제 <2020.1.1.>", "", ""))
    assert ap.annex_rows(unit(deleted))["parsed"]
    # "가목1)부터3)까지" is not a list
    ref = _t3(("1. 법 제5조 위반", "법 제90조", "가목1)부터3)까지의 금액"))
    assert ap.annex_rows(unit(ref))["parsed"]


def test_two_whole_citations_in_one_basis_cell_are_not_read():
    two = _t3(("1. 법 제5조 위반", "법 제90조", "100만원"), ("한 경우", "법 제91조", ""))
    assert ap.annex_rows(unit(two))["parsed"] is False
    wrapped = _t3(("1. 법 제5조 위반", "법 제90조", "100만원"), ("한 경우", "제1항", ""))
    assert ap.annex_rows(unit(wrapped))["rows"][0]["basis"] == "법 제90조제1항"
