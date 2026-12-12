"""Offline tests for law_info and upcoming_changes (issue #68) with a fake law.go.kr client."""

import json
from pathlib import Path

import pytest

import lexlink.server as server_mod
from lexlink import law_info as li

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = "20261025"


def _rows():
    return json.loads((FIXTURES / "eflaw_search_copyright.json").read_text(encoding="utf-8"))["LawSearch"]["law"]


def _body(mst: str, *, reason=True, depts=2, kind="일부개정", article_text="본문"):
    law = {
        "법령키": "x",
        "기본정보": {
            "법령명_한글": "저작권법", "법령ID": "000798", "공포번호": "99999", "공포일자": "20261020",
            "시행일자": "20270421", "제개정구분": kind, "전화번호": "044-000-0000",
            "소관부처": {"content": "문화체육관광부", "소관부처코드": "1371000"},
            "법종구분": {"content": "법률", "법종구분코드": "A0002"},
            "연락부서": {"부서단위": [
                {"부서명": f"과{i}", "부서연락처": f"044-000-000{i}", "소관부처명": "문화체육관광부",
                 "소관부처코드": "1371000"} for i in range(depts)] if depts > 1 else
                {"부서명": "과0", "부서연락처": "044-000-0000", "소관부처명": "문화체육관광부",
                 "소관부처코드": "1371000"}},
        },
        "조문": {"조문단위": [{"조문번호": "1", "조문내용": article_text}]},
    }
    if reason:
        law["제개정이유"] = {"제개정이유내용": [["[일부개정]", "◇ 개정이유", "  " + "가" * 50], ["◇ 주요내용", "  나" * 1]]}
    return json.dumps({"법령": law}, ensure_ascii=False)


class FakeClient:
    calls: list = []
    law_kwargs: dict = {}
    articles: dict = {}  # mst -> article text for JO requests
    rows_override: list = None
    ignore_query: bool = False  # upstream fuzzy search: return rows whatever the query

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            rows = FakeClient.rows_override if FakeClient.rows_override is not None else _rows()
            if params.get("LID"):
                rows = [r for r in rows if r.get("법령ID") == params["LID"]]
                if not params.get("nw"):
                    rows = [r for r in rows if r.get("현행연혁코드") == "현행"]
            elif params.get("query") and not FakeClient.ignore_query:
                q = params["query"].replace(" ", "")
                rows = [r for r in rows if q in r.get("법령명한글", "").replace(" ", "")]
            total = len(rows)
            if params.get("LID"):
                size, page = int(params.get("display", 100)), int(params.get("page", 1))
                rows = rows[(page - 1) * size: page * size]
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "eflaw", "totalCnt": str(total), "page": 1, "law": rows}},
                ensure_ascii=False)}
        mst = str(params.get("MST") or "")
        if params.get("JO"):
            text = FakeClient.articles.get(mst, "제1조(목적) 같다.")
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON",
                    "raw_content": _body(mst, reason=False, article_text=text)}
        return {"status": "ok", "request_id": "f", "upstream_type": "JSON",
                "raw_content": _body(mst, **FakeClient.law_kwargs)}


@pytest.fixture
def tools(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setattr(server_mod, "_today", lambda: TODAY)
    monkeypatch.setenv("OC", "test")
    FakeClient.calls = []
    FakeClient.law_kwargs = {}
    FakeClient.articles = {}
    FakeClient.rows_override = None
    FakeClient.ignore_query = False
    from lexlink.cache import get_cache
    get_cache().invalidate()
    server = server_mod.create_server()
    yield lambda name, **kw: server._tool_manager.get_tool(name).fn(**kw)
    get_cache().invalidate()


def test_parse_law_info_and_paging():
    parsed = li.parse_law_info(_body("1"))
    info = parsed["info"]
    assert info["ministry"] == "문화체육관광부" and info["ministry_code"] == "1371000"
    assert info["contact_dept"] == "과0" and info["phone"] == "044-000-0000"
    assert len(info["contact_depts"]) == 2
    assert info["promulgation_no"] == "99999" and info["effective_date"] == "20270421"
    page = li.page_reason(parsed["reason"], 0, 20)
    assert page["reason_truncated"] and page["reason_next_offset"] == 20 and len(page["reason_excerpt"]) == 20
    last = li.page_reason(parsed["reason"], page["reason_chars"] - 5, 20)
    assert not last["reason_truncated"] and "reason_next_offset" not in last


def test_parse_single_department_dict_and_no_reason():
    parsed = li.parse_law_info(_body("1", reason=False, depts=1))
    assert parsed["reason"] == "" and len(parsed["info"]["contact_depts"]) == 1
    assert li.parse_law_info("{}") is None and li.parse_law_info("not json") is None


def test_law_info_by_mst_reads_whole_law_and_bounds_reason(tools):
    out = tools("law_info", mst="291259", reason_max_chars=200)
    assert out["status"] == "ok" and out["reason_available"] is True
    assert out["law_info"]["mst"] == "291259" and out["law_info"]["ministry"] == "문화체육관광부"
    assert out["reason_chars"] > 0 and len(out["reason_excerpt"]) <= 200
    svc = [p for e, p in FakeClient.calls if e == "/DRF/lawService.do"]
    assert len(svc) == 1 and "JO" not in svc[0] and svc[0]["MST"] == "291259"
    assert "article_text" not in json.dumps(out) and "조문" not in out


def test_law_info_by_name_resolves_current_mst(tools):
    out = tools("law_info", law_name="저작권법")
    assert out["status"] == "ok" and out["law_info"]["mst"] == "283335"


def test_law_info_no_reason_and_other_law_reason_note(tools):
    FakeClient.law_kwargs = {"reason": False, "kind": "타법개정"}
    out = tools("law_info", mst="1")
    assert out["reason_available"] is False and out["reason_excerpt"] == "" and "note" in out
    assert "reason_note" in out


def test_law_info_validation(tools):
    out = tools("law_info")
    assert out["status"] == "error"
    out = tools("law_info", mst="1", reason_offset=10**6)
    assert out["status"] == "ok" and out["reason_excerpt"] == "" and "note" in out


def _row(mst, eff, pub, no, name="시험법", lid="000999", abbr="", code="시행예정", kind="일부개정"):
    return {"현행연혁코드": code, "법령일련번호": mst, "법령명한글": name, "법령ID": lid, "법령구분명": "법률",
            "시행일자": eff, "공포일자": pub, "공포번호": no, "제개정구분명": kind, "법령약칭명": abbr}


def test_upcoming_one_entry_per_mst_with_staged_dates(tools):
    out = tools("upcoming_changes", law_name="저작권법")
    assert out["status"] == "ok" and out["as_of"] == TODAY
    assert [u["mst"] for u in out["upcoming"]] == ["285693", "291259"]
    first = out["upcoming"][0]
    assert first["effective_dates"] == ["20261029", "20270101"] and first["effective_date"] == "20261029"
    assert out["total_upcoming"] == 2 and all(u["days_until_effective"] > 0 for u in out["upcoming"])
    assert out["current"]["mst"] == "283335"
    assert not any(u.get("partially_in_force") for u in out["upcoming"])
    assert "article_diff" not in first


def test_upcoming_partially_in_force_when_first_stage_passed(tools, monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: "20261030")
    out = tools("upcoming_changes", law_name="저작권법")
    assert out["current"]["mst"] == "285693"
    e = next(u for u in out["upcoming"] if u["mst"] == "285693")
    assert e["partially_in_force"] is True and e["already_effective_dates"] == ["20261029"]
    assert e["effective_dates"] == ["20270101"]


def test_upcoming_none(tools, monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: "20300101")
    out = tools("upcoming_changes", law_name="저작권법")
    assert out["upcoming"] == [] and out["warning"] == "no_upcoming"


def test_upcoming_article_diff_uses_promulgation_order(tools):
    FakeClient.articles = {"283335": "제1조(목적) 옛 문장.", "285693": "제1조(목적) 새 문장.", "291259": "제1조(목적) 새 문장."}
    out = tools("upcoming_changes", law_name="저작권법", article=1)
    by = {u["mst"]: u for u in out["upcoming"]}
    assert by["285693"]["article_diff"]["old_mst"] == "283335" and by["285693"]["article_diff"]["has_changes"] is True
    assert by["291259"]["article_diff"]["old_mst"] == "285693" and by["291259"]["article_diff"]["has_changes"] is False
    assert len({p["MST"] for e, p in FakeClient.calls if p.get("JO")}) == 3
    assert out["article"] == "제1조"


def test_upcoming_diff_cap_and_bounded_text(tools, monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: "20261025")
    FakeClient.rows_override = [
        _row("100", "20260101", "20251201", "1", code="현행"),
        *[_row(str(200 + i), f"2027{i + 1:02d}01", f"2026{i + 1:02d}01", str(10 + i)) for i in range(5)],
    ]
    big = "\n".join(f"제1조 {n}항 " + "가" * 200 for n in range(40))
    FakeClient.articles = {"100": "\n".join(f"제1조 옛{n}항" for n in range(40)), **{str(200 + i): big + str(i) for i in range(5)}}
    out = tools("upcoming_changes", law_name="시험법", article=1)
    ups = out["upcoming"]
    assert out["total_upcoming"] == 5 and [u["mst"] for u in ups] == ["200", "201", "202", "203", "204"]
    compared = [u for u in ups if "has_changes" in u["article_diff"]]
    assert len(compared) == 3 and "3건까지만" in ups[3]["article_diff"]["note"]
    d = ups[0]["article_diff"]
    assert d["truncated"] and len(d["new_text"]) <= 2500 and d["new_text_chars"] > 2500
    assert len(d["changes"]) <= 20 and all(len(v) <= 401 for ch in d["changes"] for v in ch.values())
    total = sum(len(u["article_diff"].get("old_text", "")) + len(u["article_diff"].get("new_text", "")) for u in ups)
    assert total <= 12000
    assert len(json.dumps(out, ensure_ascii=False)) < 60000


def test_upcoming_ambiguous_promulgation_order_is_skipped(tools, monkeypatch):
    FakeClient.rows_override = [
        _row("100", "20260101", "20251201", "1", code="현행"),
        _row("200", "20270101", "20260601", "7"),
        _row("201", "20270201", "20260601", "7"),
    ]
    out = tools("upcoming_changes", law_name="시험법", article=1)
    by = {u["mst"]: u for u in out["upcoming"]}
    assert by["201"]["article_diff"]["skipped"] == "ambiguous_promulgation_order"
    assert by["200"]["article_diff"]["old_mst"] == "100"


def test_upcoming_inconsistent_effective_order_is_skipped(tools):
    FakeClient.rows_override = [
        _row("100", "20260101", "20251201", "1", code="현행"),
        _row("200", "20271201", "20260601", "7"),   # promulgated first, in force later
        _row("201", "20270201", "20260901", "9"),
    ]
    out = tools("upcoming_changes", law_name="시험법", article=1)
    by = {u["mst"]: u for u in out["upcoming"]}
    assert by["201"]["article_diff"]["skipped"] == "inconsistent_order"


def test_name_must_match_a_law(tools):
    out = tools("upcoming_changes", law_name="저작")
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"
    out = tools("law_info", law_name="저작")
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"
    assert tools("upcoming_changes", law_name="저작 권법")["status"] == "ok"


def test_abbreviation_resolves_with_warning(tools):
    FakeClient.rows_override = [_row("100", "20260101", "20251201", "1", code="현행", abbr="시험"),
                                _row("200", "20271201", "20260601", "7", abbr="시험")]
    out = tools("upcoming_changes", law_name="시험")
    assert out["status"] == "ok" and any(w.startswith("resolved_name_differs") for w in out["warnings"])


def test_middle_dot_is_normalized(tools):
    FakeClient.rows_override = [_row("100", "20260101", "20251201", "1", name="구조ㆍ구급법", code="현행")]
    assert tools("upcoming_changes", law_name="구조·구급법")["status"] == "ok"


def test_conflicting_identifiers_warn(tools):
    out = tools("upcoming_changes", law_name="저작권법", law_id="000798")
    assert any(w.startswith("conflicting_identifiers") for w in out["warnings"])
    out = tools("law_info", law_name="저작권법", mst="291259")
    assert any(w.startswith("conflicting_identifiers") for w in out["warnings"]) and out["law_info"]["mst"] == "291259"


def test_law_info_id_path_fills_mst(tools):
    out = tools("law_info", id="000798")
    assert out["status"] == "ok" and out["law_info"]["mst"] == "283335"


def test_law_info_paging_through_the_tool(tools):
    first = tools("law_info", mst="1", reason_max_chars=200)
    assert first["reason_truncated"] is False  # short synthetic reason
    FakeClient.law_kwargs = {}
    from lexlink import law_info as li
    full = li.parse_law_info(_body("1"))["reason"]
    # force paging with a small window through the public arguments of the helper the tool uses
    seen, off = "", 0
    while True:
        pg = li.page_reason(full, off, 20)
        seen += pg["reason_excerpt"]
        if not pg["reason_truncated"]:
            break
        off = pg["reason_next_offset"]
    assert seen == full


def test_today_is_asia_seoul(monkeypatch):
    import datetime as real
    import types

    class FakeDT(real.datetime):
        @classmethod
        def now(cls, tz=None):
            return real.datetime(2026, 12, 12, 16, 0, tzinfo=real.timezone.utc).astimezone(tz)

    fake = types.SimpleNamespace(datetime=FakeDT, timezone=real.timezone, timedelta=real.timedelta, date=real.date)
    monkeypatch.setattr(server_mod, "datetime", fake)
    assert server_mod._today() == "20261213"  # 01:00 KST; UTC date would be 20261212


def test_reason_applies_flag(tools):
    assert tools("law_info", mst="1")["reason_applies_to_this_law"] is True
    FakeClient.law_kwargs = {"kind": "타법개정"}
    out = tools("law_info", mst="2")
    assert out["reason_applies_to_this_law"] is False and "reason_note" in out


def test_upcoming_requires_law(tools):
    assert tools("upcoming_changes")["status"] == "error"


def test_policies_registered():
    from lexlink.tool_policy import TOOL_POLICIES
    assert TOOL_POLICIES["law_info"]["category"] == "law" and TOOL_POLICIES["upcoming_changes"]["category"] == "law_history"


def test_history_lookup_is_capped_at_three_pages(tools):
    rows = [_row("100", "20260101", "20251201", "1", code="현행")] + [
        _row(str(1000 + i), f"2027{i % 12 + 1:02d}01", "20260601", str(i)) for i in range(450)]
    FakeClient.rows_override = rows
    out = tools("upcoming_changes", law_name="시험법")
    hist = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
    assert len(hist) == 3 and [int(p["page"]) for p in hist] == [1, 2, 3]
    assert any("3페이지" in w for w in out["warnings"])
    # law_amendment_summary keeps its own (larger) cap
    FakeClient.calls = []
    tools("law_amendment_summary", law_name="시험법")
    # pages 1-3 are cached from the call above; 4 and 5 prove the cap is not 3 here
    assert [int(p["page"]) for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")] == [4, 5]


def test_quoted_name_resolves(tools):
    assert tools("upcoming_changes", law_name="「저작권법」")["status"] == "ok"
    assert tools("law_info", law_name="『저작권법』")["status"] == "ok"


def test_resolver_alias_passes_with_warning(tools):
    FakeClient.rows_override = [
        _row("100", "20260101", "20251201", "1", name="자본시장과 금융투자업에 관한 법률", code="현행")]
    out = tools("upcoming_changes", law_name="자통법")
    assert out["status"] == "ok" and any(w.startswith("resolved_name_differs") for w in out["warnings"])


def test_law_id_with_other_name_warns(tools):
    out = tools("upcoming_changes", law_name="민법", law_id="000798")
    assert out["law_id"] == "000798"
    assert any(w.startswith("name_does_not_match_law_id") for w in out["warnings"])
    ok = tools("upcoming_changes", law_name="저작권법", law_id="000798")
    assert not any(w.startswith("name_does_not_match_law_id") for w in ok["warnings"])


def test_inconsistent_order_note_names_manual_pair(tools):
    FakeClient.rows_override = [
        _row("100", "20260101", "20251201", "1", code="현행"),
        _row("200", "20271201", "20260601", "7"),
        _row("201", "20270201", "20260901", "9"),
    ]
    out = tools("upcoming_changes", law_name="시험법", article=1)
    note = {u["mst"]: u for u in out["upcoming"]}["201"]["article_diff"]["note"]
    assert "article_amendment_diff(mst_old=200, mst_new=201" in note


def test_exact_name_not_first_in_default_search_is_found(tools):
    only_current = [_row("100", "20260101", "20251201", "1", name="주택법", lid="000111", code="현행")]
    longer = [_row(str(900 + i), "19900101", "19891201", str(i), name="공영주택법", lid="000222", code="연혁")
              for i in range(3)]

    orig = FakeClient.get

    def get(self, endpoint, params, response_type="JSON"):
        if endpoint == "/DRF/lawSearch.do" and params.get("target") == "eflaw" and params.get("query") and not params.get("LID"):
            FakeClient.calls.append((endpoint, dict(params)))
            rows = only_current if params.get("nw") == "3" else longer
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "eflaw", "totalCnt": str(len(rows)), "page": 1, "law": rows}}, ensure_ascii=False)}
        return orig(self, endpoint, params, response_type)

    FakeClient.get = get
    try:
        FakeClient.rows_override = only_current
        out = tools("law_info", law_name="주택법")
        assert out["status"] == "ok" and out["law_info"]["mst"] == "100"
        out = tools("upcoming_changes", law_name="주택법")
        assert out["status"] == "ok" and out["law_id"] == "000111"
    finally:
        FakeClient.get = orig


def test_not_found_hints_carry_id_and_abbreviation_advice(tools):
    FakeClient.rows_override = [_row("100", "20260101", "20251201", "1", name="정보통신망 이용촉진 및 정보보호 등에 관한 법률",
                                     lid="000333", code="현행")]
    FakeClient.ignore_query = True
    out = tools("upcoming_changes", law_name="정보통신망법")
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and out["reason"] == "LAW_NOT_FOUND"
    text = " ".join(out["hints"])
    assert "000333" in text and "약칭일 수 있으나" in text


def _install_retry_search():
    """Default name search lacks the exact row (공영 first); nw=3 has it. Returns a restore callable."""
    cur = _row("100", "20260101", "20251201", "1", name="주택법", lid="000999", code="현행")
    other = [_row(str(900 + i), "19900101", "19891201", str(i), name="공영주택법", lid="000222", code="연혁") for i in range(3)]
    orig = FakeClient.get

    def get(self, endpoint, params, response_type="JSON"):
        if endpoint == "/DRF/lawSearch.do" and params.get("query") and not params.get("LID"):
            FakeClient.calls.append((endpoint, dict(params)))
            rows = [cur] if params.get("nw") == "3" else other
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "eflaw", "totalCnt": str(len(rows)), "page": 1, "law": rows}}, ensure_ascii=False)}
        return orig(self, endpoint, params, response_type)
    FakeClient.get = get
    return lambda: setattr(FakeClient, "get", orig)


def test_declared_call_bounds_hold_on_worst_paths(tools):
    from lexlink.tool_policy import TOOL_POLICIES
    restore = _install_retry_search()
    try:
        FakeClient.rows_override = [_row("100", "20260101", "20251201", "1", name="주택법", lid="000999", code="현행")]
        FakeClient.calls = []
        assert tools("law_info", law_name="주택법")["status"] == "ok"
        assert len(FakeClient.calls) == 3 <= TOOL_POLICIES["law_info"]["upstream_calls"]

        hist = [_row("100", "20260101", "20251201", "1", name="주택법", lid="000999", code="현행")]
        hist += [_row(str(200 + i), f"2027{i + 1:02d}01", f"2026{i + 1:02d}01", str(10 + i), name="주택법", lid="000999") for i in range(3)]
        hist += [_row(str(5000 + i), "20100101", "20091201", str(i), name="주택법", lid="000999", code="연혁") for i in range(400)]
        FakeClient.rows_override = hist
        FakeClient.articles = {str(m): f"제1조 {m}" for m in (100, 200, 201, 202)}
        from lexlink.cache import get_cache
        get_cache().invalidate()
        FakeClient.calls = []
        out = tools("upcoming_changes", law_name="주택법", article=1)
        assert out["status"] == "ok" and out["total_upcoming"] == 3
        names = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and not p.get("LID")]
        pages = [p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("LID")]
        assert len(names) == 2 and len(pages) == 3
        assert len(FakeClient.calls) <= TOOL_POLICIES["upcoming_changes"]["upstream_calls"]
    finally:
        restore()


def test_alias_skips_exact_retry(tools):
    FakeClient.rows_override = [_row("100", "20260101", "20251201", "1", name="자본시장과 금융투자업에 관한 법률", code="현행")]
    tools("upcoming_changes", law_name="자통법")
    assert len([p for e, p in FakeClient.calls if e == "/DRF/lawSearch.do" and p.get("query")]) == 1
