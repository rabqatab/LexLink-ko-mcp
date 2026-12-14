"""Structured article fields (issue #64): statement / article / deleted_units / source_url.

Fixtures are live lawService bodies (law.go.kr, 2026-12-13) of public statutes, JSON and XML."""

import json
from pathlib import Path

import pytest

import lexlink.server as server_mod
from lexlink.article_struct import build_article_struct, law_page_url
from lexlink.cache import get_cache

FIX = Path(__file__).parent / "fixtures"
CASES = ["law_001706_jo084000", "law_001706_jo111200", "law_001565_jo000400", "law_001565_jo003400", "law_001248_jo000700"]


def _raw(name, t):
    return (FIX / f"{name}.{t.lower()}").read_text(encoding="utf-8")


def _struct(name, t="JSON", **kw):
    return build_article_struct(_raw(name, t), t, **kw)


@pytest.mark.unit
@pytest.mark.parametrize("name", CASES)
def test_xml_and_json_agree(name):
    assert _struct(name, "JSON") == _struct(name, "XML")


@pytest.mark.unit
def test_min840_unnumbered_hang_and_six_ho():
    s = _struct("law_001706_jo084000")
    assert s["statement"] == "민법 제840조(재판상 이혼원인), 2026-03-17 시행, 항 0개(번호 없는 본문), 호 6개"
    a = s["article"]
    assert (a["label"], a["title"], a["effective_date"]) == ("제840조", "재판상 이혼원인", "2026-03-17")
    assert a["text"].startswith("제840조(재판상 이혼원인) 부부의 일방은")
    assert len(a["paragraphs"]) == 1 and a["paragraphs"][0]["label"] is None
    items = a["paragraphs"][0]["items"]
    assert [i["label"] for i in items] == [f"제{n}호" for n in range(1, 7)]
    assert items[5]["text"].startswith("6. 기타 혼인을 계속하기 어려운")
    assert s["deleted_units"] == []
    assert s["source_url"] == "https://www.law.go.kr/%EB%B2%95%EB%A0%B9/%EB%AF%BC%EB%B2%95/%EC%A0%9C840%EC%A1%B0"


@pytest.mark.unit
def test_min1112_deleted_ho_keeps_date():
    s = _struct("law_001706_jo111200")
    assert s["deleted_units"] == ["제4호"]
    it = s["article"]["paragraphs"][0]["items"][3]
    assert it["deleted"] is True and it["deleted_on"] == "2024-09-20" and "삭제" in it["text"]
    assert not s["article"]["paragraphs"][0]["items"][0]["deleted"]
    assert "삭제 1개" in s["statement"]


@pytest.mark.unit
def test_sod4_branch_ho_and_mok():
    s = _struct("law_001565_jo000400")
    p1 = s["article"]["paragraphs"][0]
    assert p1["label"] == "제1항"
    assert [i["label"] for i in p1["items"]] == ["제1호", "제2호", "제2호의2", "제3호"]
    assert [m["label"] for m in p1["items"][0]["subitems"]] == ["가목", "나목", "다목", "라목", "마목", "바목"]
    assert s["deleted_units"] == ["제1항 제2호의2"]
    assert p1["items"][2]["deleted_on"] == "2024-12-31"
    assert s["statement"].startswith("소득세법 제4조(소득의 구분), 2026-01-01 시행, 항 3개, 호 8개, 목 6개")


@pytest.mark.unit
def test_sod34_hang_ho_mok():
    s = _struct("law_001565_jo003400")
    ps = s["article"]["paragraphs"]
    assert [p["label"] for p in ps][:3] == ["제1항", "제2항", "제3항"]
    assert any(sub["label"] == "가목" for p in ps for i in p["items"] for sub in i["subitems"])


@pytest.mark.unit
def test_juim7_numbered_hang_without_ho():
    s = _struct("law_001248_jo000700")
    assert [p["label"] for p in s["article"]["paragraphs"]] == ["제1항", "제2항"]
    assert s["statement"].endswith("항 2개, 호 0개")


@pytest.mark.unit
def test_no_korean_keys_in_article():
    def keys(o):
        if isinstance(o, dict):
            for k, v in o.items():
                yield k
                yield from keys(v)
        elif isinstance(o, list):
            for v in o:
                yield from keys(v)
    for name in CASES:
        s = _struct(name)
        assert all(k.isascii() for k in keys(s))


@pytest.mark.unit
def test_unreadable_returns_none_and_jo_mismatch():
    assert build_article_struct("<html>x</html>", "HTML") is None
    assert build_article_struct("{}", "JSON") is None
    assert build_article_struct("not json", "JSON") is None
    assert _struct("law_001706_jo084000", jo_code="084000") is not None
    assert _struct("law_001706_jo084000", jo_code="084100") is None


@pytest.mark.unit
def test_law_page_url_branch_and_encoding():
    assert law_page_url("민법", "제289조의2").endswith("%EC%A0%9C289%EC%A1%B0%EC%9D%982")
    assert law_page_url("민법") == "https://www.law.go.kr/%EB%B2%95%EB%A0%B9/%EB%AF%BC%EB%B2%95"
    assert law_page_url(None) is None


@pytest.mark.unit
def test_single_deleted_article_and_list_text():
    raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법", "시행일자": "20250101"},
                              "조문": {"조문단위": {"조문번호": "5", "조문가지번호": "2", "조문내용": ["제5조의2 삭제 <2020. 1. 2.>"]}}}}, ensure_ascii=False)
    s = build_article_struct(raw, "JSON")
    assert s["article"]["label"] == "제5조의2" and s["article"]["deleted"] is True
    assert s["article"]["deleted_on"] == "2020-01-02" and s["deleted_units"] == ["제5조의2"]


# ---------- wiring into the tools ----------

class _Client:
    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        t = "xml" if response_type == "XML" else "json"
        name = {"084000": "law_001706_jo084000", "111200": "law_001706_jo111200", "000400": "law_001565_jo000400"}[params["JO"]]
        return {"status": "ok", "request_id": "fake", "upstream_type": response_type, "raw_content": _raw(name, t)}


@pytest.fixture
def tool(monkeypatch):
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", _Client)
    monkeypatch.setenv("OC", "unit-test-oc")
    server = server_mod.create_server()
    yield lambda name, **kw: server._tool_manager.get_tool(name).fn(**kw)
    get_cache().invalidate()


@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_josub", "eflaw_josub", "law_service", "eflaw_service"])
@pytest.mark.parametrize("t", ["JSON", "XML"])
def test_tools_add_fields_and_keep_raw_content(tool, name, t):
    r = tool(name, id="001706", jo=840, type=t, include_raw=True)
    assert r["raw_content"] == _raw("law_001706_jo084000", t)
    assert r["article"]["label"] == "제840조" and r["statement"].startswith("민법 제840조")
    assert r["deleted_units"] == [] and r["source_url"].startswith("https://www.law.go.kr/")


@pytest.mark.unit
def test_service_without_jo_has_no_struct(tool):
    r = tool("law_service", id="001706", jo=None)
    assert "article" not in r and "statement" not in r


@pytest.mark.unit
@pytest.mark.parametrize("t", ["JSON", "XML"])
def test_narrowed_unit_reflected(tool, t):
    r = tool("law_josub", id="001706", jo=840, ho=6, type=t)
    items = r["article"]["paragraphs"][0]["items"]
    assert [i["label"] for i in items] == ["제6호"]
    assert r["article"]["unit"] == "제6호" and "제6호" in r["statement"] and "호 1개" in r["statement"]


@pytest.mark.unit
def test_effective_date_is_version_date_and_article_date_separate():
    raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법", "시행일자": "20270812", "공포번호": "123", "공포일자": "20260811"},
                              "조문": {"조문단위": {"조문번호": "2", "조문시행일자": "20261112", "조문내용": "제2조(정의) 본문"}}}}, ensure_ascii=False)
    s = build_article_struct(raw, "JSON")
    assert s["article"]["effective_date"] == "2027-08-12" and s["article"]["text_effective_date"] == "2026-11-12"
    assert "2026-11-12 시행" in s["statement"] and "2027-08-12 시행" not in s["statement"]   # the date of the text (#93)
    assert s["source_url"].endswith("/%EC%A0%9C2%EC%A1%B0")   # no mst given: the current-law article link
    v = build_article_struct(raw, "JSON", mst="288701", ef_yd="20270812")
    assert v["source_url"] == "https://www.law.go.kr/lsInfoP.do?lsiSeq=288701&efYd=20270812"
    assert "source_url_note" not in v
    m = build_article_struct(raw, "JSON", mst="288701")
    assert m["source_url"].endswith("efYd=20270812") and "article.effective_date" in m["source_url_note"]
    assert "source_url_note" not in build_article_struct(raw, "JSON")   # falls back to the version 시행일자


@pytest.mark.unit
def test_mok_branch_label():
    raw = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법"}, "조문": {"조문단위": {"조문번호": "1", "조문내용": "제1조", "항": {"호": {"호번호": "1.", "호내용": "1. a", "목": [{"목번호": "가의2.", "목내용": "가의2. x"}, {"목번호": "나.", "목내용": "나. y"}]}}}}}}, ensure_ascii=False)
    subs = build_article_struct(raw, "JSON")["article"]["paragraphs"][0]["items"][0]["subitems"]
    assert [m["label"] for m in subs] == ["가목의2", "나목"]


@pytest.mark.unit
def test_truncated_view_gets_note_instead_of_silent_absence(monkeypatch):
    class C(_Client):
        def get(self, endpoint, params, response_type="JSON"):
            return {"status": "ok", "request_id": "x", "upstream_type": "JSON", "truncated": True,
                    "raw_content": json.dumps({"법령": {"기본정보": {"법령명_한글": "합성법"}, "조문": {"조문단위": {"조문번호": "9", "조문내용": "제9조"}}}})}
    monkeypatch.setattr(server_mod, "LawAPIClient", C)
    monkeypatch.setenv("OC", "unit-test-oc")
    get_cache().invalidate()
    srv = server_mod.create_server()
    r = srv._tool_manager.get_tool("law_service").fn(id="001706", jo=840)
    assert "article" not in r and any("not built" in n for n in r["notes"])
    get_cache().invalidate()


@pytest.mark.unit
def test_tool_links_requested_revision(tool):
    r = tool("eflaw_josub", mst="288701", ef_yd="20270812", jo=840)
    assert r["source_url"] == "https://www.law.go.kr/lsInfoP.do?lsiSeq=288701&efYd=20270812"
    r = tool("law_josub", id="001706", mst="288701", jo=840)   # id wins upstream: current law
    assert "lsInfoP" not in r["source_url"]
    r = tool("law_service", mst="288701", jo=840)
    assert r["source_url"].startswith("https://www.law.go.kr/lsInfoP.do?lsiSeq=288701&efYd=") and "source_url_note" in r
    assert "source_url_note" not in tool("eflaw_josub", mst="288701", ef_yd="20270812", jo=840)


# ---------- #93: staged efYd, (시행 전), law object ----------

def _staged(info_date="20270610", unit_date="20261210", **extra):
    info = {"법령명_한글": "합성법", "법령ID": "009999", "시행일자": info_date, **extra}
    return {"법령": {"기본정보": info, "조문": {"조문단위": {"조문번호": "60", "조문시행일자": unit_date, "조문내용": "제60조(연차) 본문"}}}}


@pytest.mark.unit
def test_staged_mismatch_uses_text_date_and_warns():
    s = build_article_struct(json.dumps(_staged(법령일련번호="286771")), "JSON", mst="286771", ef_yd="20270610", today="2026-12-13")
    assert len(s["warnings"][0].split("eflaw_service(")) == 2   # the call is named once
    assert s["article"]["effective_date"] == "2027-06-10" and s["article"]["text_effective_date"] == "2026-12-10"
    assert "2026-12-10 시행," in s["statement"] and "(시행 전)" not in s["statement"]
    (w,) = s["warnings"]
    assert "2026-12-10" in w and "2027-06-10" in w and "eflaw_service(mst=286771, ef_yd=20270610)" in w


@pytest.mark.unit
def test_no_mismatch_no_warning():
    s = build_article_struct(json.dumps(_staged("20261210", "20261210")), "JSON", today="2026-12-13")
    assert "warnings" not in s and "2026-12-10 시행," in s["statement"]


@pytest.mark.unit
def test_future_text_date_marked_before_in_force_and_past_not():
    fut = build_article_struct(json.dumps(_staged("20270610", "20270610")), "JSON", today="2026-12-13")
    assert "2027-06-10 시행 (시행 전), " in fut["statement"]
    past = build_article_struct(json.dumps(_staged("20260101", "20260101")), "JSON", today="2026-12-13")
    assert "(시행 전)" not in past["statement"]
    same_day = build_article_struct(json.dumps(_staged("20261213", "20261213")), "JSON", today="2026-12-13")
    assert "(시행 전)" not in same_day["statement"]
    # no unit date: falls back to the version date
    d = _staged("20270610"); del d["법령"]["조문"]["조문단위"]["조문시행일자"]
    assert "2027-06-10 시행 (시행 전)" in build_article_struct(json.dumps(d), "JSON", today="2026-12-13")["statement"]


@pytest.mark.unit
def test_law_object_json_and_xml():
    j = _struct("law_001706_jo084000", "JSON")["law"]
    assert j == _struct("law_001706_jo084000", "XML")["law"]
    assert j["law_name"] == "민법" and j["law_id"] == "001706" and j["effective_date"] == "2026-03-17"
    assert set(j) == {"law_name", "law_id", "mst", "effective_date", "text_effective_date", "promulgation_date", "promulgation_no",
                     "ministry", "amendment_type", "law_kind"}
    assert build_article_struct(_raw("law_001706_jo084000", "JSON"), "JSON", mst="288701")["law"]["mst"] == "288701"


@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_josub", "eflaw_josub", "law_service", "eflaw_service"])
def test_tools_carry_law_object(tool, name):
    r = tool(name, id="001706", jo=840)
    assert set(r["law"]) == {"law_name", "law_id", "mst", "effective_date", "text_effective_date",
                             "promulgation_date", "promulgation_no", "ministry", "amendment_type", "law_kind"}
    assert r["law"]["law_name"] == "민법" and r["law"]["law_id"] == "001706" and r["law"]["mst"] is None
    assert r["law"]["promulgation_date"] == "2026-03-17" and r["law"]["promulgation_no"] == "21454"


@pytest.mark.unit
def test_law_tool_marks_future_version_not_text():   # M1
    d = _staged("20270610", "20270610")          # unchanged article: 조문시행일자 == version date
    s = build_article_struct(json.dumps(d), "JSON", today="2026-12-13", law_target=True)
    assert "2027-06-10 시행 판(오늘 기준 시행 전 판이며" in s["statement"] and "law_as_of" in s["statement"]
    assert "(시행 전)" not in s["statement"] and "warnings" not in s
    cur = build_article_struct(json.dumps(_staged("20260101", "20260101")), "JSON", today="2026-12-13", law_target=True)
    assert "시행 전" not in cur["statement"]
    # eflaw without a future date: no marker
    e = build_article_struct(json.dumps(_staged("20260101", "20260101")), "JSON", today="2026-12-13")
    assert "시행 전" not in e["statement"]


@pytest.mark.unit
def test_warning_only_with_ef_yd_and_no_placeholder():   # S1
    d = _staged("20270610", "20261210")
    assert "warnings" not in build_article_struct(json.dumps(d), "JSON", today="2026-12-13", law_target=True)
    assert "warnings" not in build_article_struct(json.dumps(d), "JSON", today="2026-12-13")
    w = build_article_struct(json.dumps(d), "JSON", ef_yd="20270610", today="2026-12-13")["warnings"][0]
    assert "<mst>" not in w and "eflaw_service(ef_yd=20270610)" in w
    assert "text_effective_date" not in w


@pytest.mark.unit
def test_today_format_validated():
    with pytest.raises(ValueError):
        build_article_struct(json.dumps(_staged()), "JSON", today="20261213")


@pytest.mark.unit
def test_law_object_promulgation_fields():   # S2
    s = build_article_struct(json.dumps(_staged(공포일자="20261101", 공포번호="21999")), "JSON", today="2026-12-13")
    assert s["law"]["promulgation_date"] == "2026-11-01" and s["law"]["promulgation_no"] == "21999" and s["law"]["mst"] is None


@pytest.mark.unit
def test_law_tool_future_version_prints_version_date_not_unit_date():
    d = _staged("20270610", "20261210")          # changed unit: 조문시행일자 older than the future version
    s = build_article_struct(json.dumps(d), "JSON", today="2026-12-13", law_target=True)
    assert "2027-06-10 시행 판(오늘 기준 시행 전 판" in s["statement"] and "2026-12-10" not in s["statement"]


# ---------- #102: what only raw_content carried is now in the structured fields ----------

def _notes_raw():
    return (FIX / "law_service_jo_notes.json").read_text(encoding="utf-8")


@pytest.mark.unit
def test_reference_notes_context_revision_and_law_extras():
    s = build_article_struct(_notes_raw(), "JSON", jo_code="000700")
    a = s["article"]
    assert a["reference_notes"][0].startswith("[헌법불합치, 2099헌바1, 2099.1.2") and a["reference_notes"][1] == "[본조신설 2020.1.1]"
    assert a["context"] == ["제2장 합성의 죄", "제1절 총칙"]
    assert a["revision"] == {"type": "일부개정", "date_text": "2025.12.1"}
    assert s["statement"].endswith("[조문참고자료: 헌법불합치 2099헌바1(2099.1.2) 고지]")
    assert s["law"]["ministry"] == "합성부" and s["law"]["amendment_type"] == "일부개정" and s["law"]["law_kind"] == "법률"


@pytest.mark.unit
def test_no_notes_means_no_new_article_keys():
    a = _struct("law_001706_jo084000")["article"]
    assert not {"reference_notes", "context", "revision"} & set(a)


@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_service", "eflaw_service"])
def test_default_response_keeps_the_notices(monkeypatch, name):
    class C:
        def __init__(self, *a, **k):
            pass

        def get(self, endpoint, params, response_type="JSON"):
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": _notes_raw()}
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", C)
    monkeypatch.setenv("OC", "unit-test-oc")
    fn = server_mod.create_server()._tool_manager.get_tool(name).fn
    r = fn(id="009999", jo=7)
    assert "raw_content" not in r
    assert r["article"]["reference_notes"][0].startswith("[헌법불합치") and "헌법불합치 2099헌바1(2099.1.2)" in r["statement"]
    assert r["article"]["context"][0] == "제2장 합성의 죄"
    assert fn(id="009999", jo=7, include_raw=True)["raw_content"] == _notes_raw()
    get_cache().invalidate()


@pytest.mark.unit
def test_unmapped_upstream_field_keeps_raw_content(monkeypatch):
    d = json.loads(_notes_raw())
    d["법령"]["조문"]["조문단위"][-1]["새로생긴키"] = "구조화 필드에 없는 값"
    raw = json.dumps(d, ensure_ascii=False)

    class C:
        def __init__(self, *a, **k):
            pass

        def get(self, endpoint, params, response_type="JSON"):
            return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": raw}
    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", C)
    monkeypatch.setenv("OC", "unit-test-oc")
    r = server_mod.create_server()._tool_manager.get_tool("law_service").fn(id="009999", jo=7)
    assert r["raw_content"] == raw and "article" in r
    get_cache().invalidate()


from lexlink.article_struct import _decision_tags, unmapped_keys  # noqa: E402


@pytest.mark.unit
def test_history_only_note_gets_no_statement_flag():
    # shape of 공직선거법 15: an amendment that followed a decision, not a notice about the current text
    n = ["[2004.3.12 법률 제7189호에 의하여 2001.7.19 헌법재판소에서 위헌결정된 이 조를 개정함]"]
    assert _decision_tags(n) == []


@pytest.mark.unit
def test_mixed_history_and_notice_flags_only_the_notice():
    n = ["[전문개정 2004.3.12][2004.3.12 법률 제7189호에 의하여 헌법재판소에서 위헌결정된 이 조를 개정함]",
         "[단순위헌, 2099헌가1, 2099.1.29 합성법 제9조는 헌법에 위반된다]"]
    assert _decision_tags(n) == ["단순위헌 2099헌가1(2099.1.29)"]


@pytest.mark.unit
def test_several_notices_are_all_named_and_long_lists_are_cut():
    n = ["[헌법불합치, 2099헌바1, 2099헌바2(병합), 2099.1.2 ...]", "[한정합헌, 2098헌마3, 2098.5.6 ...]",
         "[위헌, 2097헌가4, 2097.7.8 ...]"]
    t = _decision_tags(n)
    assert t == ["헌법불합치 2099헌바1 외 1건 병합(2099.1.2)", "한정합헌 2098헌마3(2098.5.6)", "위헌 2097헌가4(2097.7.8)"]
    d = json.loads(_notes_raw())
    d["법령"]["조문"]["조문단위"][-1]["조문참고자료"] = n
    st = build_article_struct(json.dumps(d, ensure_ascii=False), "JSON")["statement"]
    assert st.endswith("[조문참고자료: 헌법불합치 2099헌바1 외 1건 병합(2099.1.2); 한정합헌 2098헌마3(2098.5.6) 외 1건 고지]")
    assert "위헌 판단" not in st


@pytest.mark.unit
def test_history_only_article_statement_has_no_bracket():
    d = json.loads(_notes_raw())
    d["법령"]["조문"]["조문단위"][-1]["조문참고자료"] = ["[2004.3.12 법률 제7189호에 의하여 헌법재판소에서 위헌결정된 이 조를 개정함]"]
    s = build_article_struct(json.dumps(d, ensure_ascii=False), "JSON")
    assert "조문참고자료" not in s["statement"] and s["article"]["reference_notes"][0].endswith("개정함]")


@pytest.mark.unit
def test_unmapped_keys_sees_nested_dict_inside_known_key():
    d = json.loads(_notes_raw())
    assert unmapped_keys(d) == []
    d["법령"]["조문"]["조문단위"][-1]["조문제목"] = {"content": "합성", "새속성": "x"}
    assert unmapped_keys(d) == ["조문단위.조문제목"]


@pytest.mark.unit
@pytest.mark.parametrize("note,expected", [
    ("[헌법 불합치, 2099헌바1, 2099.9.24 합성법 제1조는 ...]", ["헌법불합치 2099헌바1(2099.9.24)"]),
    ("[단순 위헌, 2099헌가2, 2099.2.28 ...]", ["단순위헌 2099헌가2(2099.2.28)"]),
    ("[한정 합헌, 2099헌마3, 2099.3.1 ...]", ["한정합헌 2099헌마3(2099.3.1)"]),
    ("[헌법불합치, 2099헌마4]", ["헌법불합치 2099헌마4"]),                       # no date
    ("[한정위헌, 90헌마82, 1992.4.14 ...]", ["한정위헌 90헌마82(1992.4.14)"]),    # two-digit year
    ("[단순위헌, (1992.4.14) ...]", ["단순위헌(1992.4.14)"]),                      # no case number
    ("[헌법불합치결정，2099헌바5，2099.1.2 ...]", ["헌법불합치 2099헌바5(2099.1.2)"]),  # fullwidth comma, 결정
    ("[위헌, 2099헌가6, 2099.1.2 ...][한정합헌, 2098헌마7, 2098.3.4 ...]",
     ["위헌 2099헌가6(2099.1.2)", "한정합헌 2098헌마7(2098.3.4)"]),             # adjacent notices
    ("[헌법불합치, 2099헌바8, 2099.1.2 ... 2000헌가5 결정 참조 ...]", ["헌법불합치 2099헌바8(2099.1.2)"]),  # later citation is not a merged case
    ("[위헌, 2099헌가9 ] 위헌, 2098헌가1, 2098.1.1", ["위헌 2099헌가9"]),            # stops at the closing bracket
])
def test_notice_variants(note, expected):
    assert _decision_tags([note]) == expected
