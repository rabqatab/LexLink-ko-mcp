"""hang / ho / mok normalization and presence check for law_josub / eflaw_josub (issue #61).

The fake upstream mimics law.go.kr as measured live (2026-12-12): a hang/ho/mok that is not an
exact 6-digit code / existing unit is silently ignored and the WHOLE article comes back."""

import json

import pytest

import lexlink.server as server_mod
from lexlink.cache import get_cache
from lexlink.params import map_params_to_upstream
from lexlink.validation import (
    UnitFormatError, describe_unit, select_article_unit, normalize_hang, normalize_ho, normalize_mok,
)

CALLS: list = []


def _ho(n, text, branch=None):
    label = f"{n}의{branch}. " if branch else f"{n}. "
    return {"호번호": label, "호내용": f"  {label}{text}  "}


ART_840 = [  # 호 only, 항 wrapper has no 항번호 (민법 제840조 shape)
    {"조문번호": "840", "조문키": "0840000", "조문여부": "전문"},
    {"조문번호": "840", "조문키": "0840001", "조문내용": "제840조(합성)",
     "항": {"호": [_ho(i, f"사유{i}") for i in range(1, 7)]}},
]
ART_7 = {"조문번호": "7", "조문내용": "제7조(합성)", "항": [
    {"항번호": "① ", "항내용": "  ① 첫째  "}, {"항번호": "② ", "항내용": "  ② 둘째  "}]}
ART_2 = {"조문번호": "2", "조문내용": "제2조(합성)", "항": [
    {"항번호": "① ", "항내용": "  ① 각 호", "호": [
        {"호번호": "1. ", "호내용": "  1. 가", "목": [{"목번호": "가. ", "목내용": "    가. 하나"}, {"목번호": "나. ", "목내용": "    나. 둘"}]},
        _ho(2, "이", None), {"호번호": "2의2. ", "호내용": "  2의2. 이의이"}]},
    {"항번호": "② ", "항내용": "  ② 둘째"}]}
ART_750 = {"조문번호": "750", "조문내용": "제750조(합성) 단일 항 본문"}  # no 항 at all
ART_9 = {"조문번호": "9", "조문내용": "제9조(합성)", "항": {"항내용": "  단일 항 본문  ", "호": [_ho(1, "하나"), _ho(2, "둘")]}}
ART_34 = {"조문번호": "34", "조문내용": "제34조(합성)", "항": [
    {"항번호": "① ", "항내용": "  ① 첫째"},
    {"항번호": "② ", "항내용": "  ② 둘째", "호": [
        {"호번호": "1. ", "호내용": "  1. 일호", "목": [{"목번호": "가. ", "목내용": "    가. 일가"}, {"목번호": "나. ", "목내용": "    나. 일나"}]},
        {"호번호": "2. ", "호내용": "  2. 이호"}]}]}
ART_17 = {"조문번호": "17", "조문내용": "제17조(합성)", "항": [
    {"항번호": "② ", "항내용": "  ② a", "호": [_ho(1, "이일")]}, {"항번호": "③ ", "항내용": "  ③ b", "호": [_ho(1, "삼일")]}]}
ARTICLES = {"001700": ART_17, "084000": ART_840, "000700": ART_7, "000200": ART_2, "075000": ART_750, "000900": ART_9, "003400": ART_34, "004000": ART_34}


def _num(code):
    return (int(code[:4]), int(code[4:]))


def _label(item, key):
    t = str(item.get(key, "")).strip().rstrip(".")
    circ = {"①": 1, "②": 2}
    if t in circ:
        return (circ[t], 0)
    n, _, b = t.partition("의")
    return (int(n), int(b) if b else 0)


def filter_article(unit_or_list, p):
    """Apply HANG/HO/MOK like upstream: only an exact existing unit narrows; else untouched."""
    units = unit_or_list if isinstance(unit_or_list, list) else [unit_or_list]
    import copy
    units = copy.deepcopy(units)
    for u in units:
        hangs = u.get("항")
        if hangs is None:
            continue
        hl = hangs if isinstance(hangs, list) else [hangs]
        if p.get("HANG") and "항번호" in hl[0]:
            hit = [h for h in hl if _label(h, "항번호") == _num(p["HANG"])]
            if hit:
                hl = hit
        if p.get("HO") and ("항번호" not in hl[0] or p.get("HANG")) and len(hl) == 1:
            for h in hl:
                hos = h.get("호")
                if hos is None:
                    continue
                hol = hos if isinstance(hos, list) else [hos]
                hit = [x for x in hol if _label(x, "호번호") == _num(p["HO"])]
                if hit:
                    h["호"] = hit[0] if len(hit) == 1 else hit
                    if p.get("MOK") and len(hit) == 1 and "목" in hit[0] and _label(h, "항번호") == (1, 0):  # live quirk: MOK ignored under 항 2-4
                        ml = hit[0]["목"] if isinstance(hit[0]["목"], list) else [hit[0]["목"]]
                        mh = [m for m in ml if m["목번호"].startswith(p["MOK"])]
                        if mh:
                            hit[0]["목"] = mh[0]
        u["항"] = hl[0] if len(hl) == 1 else hl
    return units if isinstance(unit_or_list, list) else units[0]


class Client:
    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        CALLS.append(dict(params))
        art = ARTICLES.get(params.get("JO"))
        if params.get("JO") == "001800":   # header-only when filtered, ambiguous whole article otherwise
            art = {"조문번호": "18", "조문키": "0018001"} if params.get("HO") else ART_17
        if params.get("JO") == "004000" and params.get("HANG"):   # eflawjosub quirk: header-only unit
            art = {"조문번호": "40", "조문키": "0040001"}
        elif params.get("JO") == "004000":
            art = ART_34
        body = {"법령": {"기본정보": {"법령명_한글": "합성법"}}}
        if art is not None:
            body["법령"]["조문"] = {"조문단위": filter_article(art, params)}
        return {"status": "ok", "request_id": "fake", "upstream_type": "JSON", "raw_content": json.dumps(body, ensure_ascii=False)}


@pytest.fixture
def tool(monkeypatch):
    get_cache().invalidate()
    CALLS.clear()
    monkeypatch.setattr(server_mod, "LawAPIClient", Client)
    monkeypatch.setenv("OC", "unit-test-oc")
    server = server_mod.create_server()
    # these tests read raw_content (#102 made it opt-in), so the four article tools are called with include_raw=True
    yield lambda name, **kw: server._tool_manager.get_tool(name).fn(
        **({"include_raw": True, **kw} if name in ("law_josub", "eflaw_josub", "law_service", "eflaw_service") else kw))
    get_cache().invalidate()


# ---------- normalizers ----------

@pytest.mark.unit
@pytest.mark.parametrize("value,expected", [
    (1, "000100"), ("1", "000100"), ("1항", "000100"), ("제1항", "000100"), ("제 2 항", "000200"),
    ("①", "000100"), ("⑳", "002000"), ("㉑", "002100"), ("１", "000100"), ("000100", "000100"),
    ("2의2", "000202"), ("제2항의2", "000202"), ("  3  ", "000300"), (None, None), ("", None),
])
def test_normalize_hang(value, expected):
    assert normalize_hang(value) == expected


@pytest.mark.unit
@pytest.mark.parametrize("value,expected", [
    (6, "000600"), ("6", "000600"), ("6호", "000600"), ("제6호", "000600"), ("000600", "000600"),
    ("2의2", "000202"), ("제2호의2", "000202"), ("2호의2", "000202"), ("2-2", "000202"),
    ("６", "000600"), ("000202", "000202"), ("제10호", "001000"), (None, None),
])
def test_normalize_ho(value, expected):
    assert normalize_ho(value) == expected


@pytest.mark.unit
@pytest.mark.parametrize("value", ["abc", "제호", "0", "00000", "12345", "000000", "①②", "2의", True, "6호가"])
def test_normalize_ho_invalid(value):
    with pytest.raises(UnitFormatError) as e:
        normalize_ho(value)
    assert e.value.hints


@pytest.mark.unit
def test_normalize_hang_invalid():
    for bad in ("제항", "x", "1234567", "00000"):
        with pytest.raises(UnitFormatError):
            normalize_hang(bad)


@pytest.mark.unit
@pytest.mark.parametrize("value,expected", [
    ("가", "가"), ("가목", "가"), ("가.", "가"), ("제가목", "가"), ("(가)", "가"), (" 나 ", "나"),
    ("%EB%82%98", "나"), ("하", "하"), (None, None), ("", None),
])
def test_normalize_mok(value, expected):
    assert normalize_mok(value) == expected


@pytest.mark.unit
@pytest.mark.parametrize("value", ["1", "가나", "abc", "1)"])
def test_normalize_mok_invalid(value):
    with pytest.raises(UnitFormatError):
        normalize_mok(value)


@pytest.mark.unit
def test_describe_unit():
    assert describe_unit("000100", "000202", "가") == "제1항 제2호의2 가목"
    assert describe_unit(None, "000900", None) == "제9호"


@pytest.mark.unit
def test_mok_is_percent_encoded_once():
    from urllib.parse import urlencode
    up = map_params_to_upstream({"mok": "나", "ho": "000100"})
    assert up["MOK"] == "나"
    assert urlencode(up, safe="~") in ("HO=000100&MOK=%EB%82%98", "MOK=%EB%82%98&HO=000100")


# ---------- presence check (pure) ----------

def _raw(art):
    return json.dumps({"법령": {"조문": {"조문단위": art}}}, ensure_ascii=False)


@pytest.mark.unit
def test_select_article_unit_states():
    whole = _raw(ART_2)
    assert select_article_unit(whole, "JSON", None, None, None) == ("ok", None, None)
    st, raw, lvl = select_article_unit(whole, "JSON", "000100", None, None)  # upstream ignored HANG
    assert st == "filtered" and "① 각 호" in raw and "② 둘째" not in raw
    narrowed = _raw(filter_article(ART_2, {"HANG": "000100", "HO": "000100", "MOK": "나"}))
    assert select_article_unit(narrowed, "JSON", "000100", "000100", "나") == ("ok", None, None)
    assert select_article_unit(narrowed, "JSON", "000100", "000100", "가")[2] == "mok"
    assert select_article_unit(narrowed, "JSON", "000100", "000200", None)[2] == "ho"
    assert select_article_unit("<html>", "HTML", "000100", None, None) == ("ok", None, None)
    assert select_article_unit(whole, "JSON", "000300", None, None)[2] == "hang"
    # ambiguous 호 without 항 is not guessed
    amb = _raw({"조문번호": "1", "항": [{"항번호": "① ", "호": _ho(1, "a")}, {"항번호": "② ", "호": _ho(1, "b")}]})
    assert select_article_unit(amb, "JSON", None, "000100", None) == ("ambiguous", ["①", "②"], "ho")
    assert select_article_unit(amb, "JSON", "000200", "000100", None)[0] == "filtered"


@pytest.mark.unit
def test_number_label_branch_on_circled():
    from lexlink.validation import _number_label
    assert _number_label("②의2") == (2, 2) and _number_label("② ") == (2, 0) and _number_label("2의2. ") == (2, 2)


@pytest.mark.unit
def test_nit_forms():
    assert normalize_hang("①항") == "000100" and normalize_hang("제①항") == "000100"
    assert normalize_mok("나목.") == "나"


# ---------- tools ----------

@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_josub", "eflaw_josub"])
@pytest.mark.parametrize("ho", [6, "6", "제6호", "6호", "000600"])
def test_regression_ho_plain_number_is_requested_as_000600(tool, name, ho):
    kw = dict(id="001706", jo="840", ho=ho, type="JSON")
    out = tool(name, **kw)
    assert CALLS[-1]["HO"] == "000600" and CALLS[-1]["JO"] == "084000"
    assert out["status"] == "ok"
    raw = json.loads(out["raw_content"])["법령"]["조문"]["조문단위"]
    assert "사유6" in json.dumps(raw, ensure_ascii=False) and "사유5" not in json.dumps(raw, ensure_ascii=False)


@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_josub", "eflaw_josub"])
def test_missing_ho_is_an_error_not_a_silent_ok(tool, name):
    out = tool(name, id="001706", jo="840", ho="9", type="JSON")
    assert out["status"] == "error" and out["error_code"] == "ARTICLE_NOT_FOUND"
    assert out["unit"]["ho"] == "000900" and out["unit"]["missing_level"] == "ho" and out["unit"]["label"] == "제9호"
    assert "합성법 제840조에는 제9호" in out["message"] and out["law_name"] == "합성법"
    assert any("제9호" in h for h in out["hints"])


@pytest.mark.unit
def test_missing_hang_and_unnumbered_hang(tool):
    out = tool("law_josub", id="001", jo="7", hang="3", type="JSON")
    assert out["error_code"] == "ARTICLE_NOT_FOUND" and out["unit"]["label"] == "제3항"
    out = tool("law_josub", id="001", jo="840", hang="2", type="JSON")   # 840 has no numbered 항
    assert out["error_code"] == "ARTICLE_NOT_FOUND"
    ok = tool("law_josub", id="001", jo="7", hang="②", type="JSON")
    assert ok["status"] == "ok" and CALLS[-1]["HANG"] == "000200"
    assert "둘째" in ok["raw_content"] and "첫째" not in ok["raw_content"]


@pytest.mark.unit
def test_hang_ho_mok_chain_and_branch_item(tool):
    ok = tool("law_josub", id="001", jo="2", hang="제1항", ho="제1호", mok="나목", type="JSON")
    assert ok["status"] == "ok"
    assert (CALLS[-1]["HANG"], CALLS[-1]["HO"], CALLS[-1]["MOK"]) == ("000100", "000100", "나")
    assert "둘" in ok["raw_content"] and "하나" not in ok["raw_content"]
    ok = tool("law_josub", id="001", jo="2", hang=1, ho="2의2", type="JSON")
    assert ok["status"] == "ok" and CALLS[-1]["HO"] == "000202" and "이의이" in ok["raw_content"]
    bad = tool("law_josub", id="001", jo="2", hang=1, ho="2의3", type="JSON")
    assert bad["error_code"] == "ARTICLE_NOT_FOUND" and bad["unit"]["label"] == "제1항 제2호의3"
    # ho without hang: upstream ignores it; the 호 is unique in the article so it is selected locally
    ok = tool("law_josub", id="001", jo="2", ho="1", type="JSON")
    assert ok["status"] == "ok" and ok["unit_filtered_locally"] is True and "① 각 호" in ok["raw_content"]
    bad = tool("law_josub", id="001", jo="2", ho="9", type="JSON")
    assert bad["error_code"] == "ARTICLE_NOT_FOUND" and any("hang" in h for h in bad["hints"])


@pytest.mark.unit
def test_no_unit_args_unchanged(tool):
    out = tool("law_josub", id="001", jo="7", type="JSON")
    assert out["status"] == "ok" and "첫째" in out["raw_content"] and "둘째" in out["raw_content"]
    assert "HANG" not in CALLS[-1] and "HO" not in CALLS[-1] and "MOK" not in CALLS[-1]


@pytest.mark.unit
@pytest.mark.parametrize("kw", [dict(ho="abc"), dict(hang="x"), dict(mok="가나"), dict(mok="가"), dict(ho=0)])
def test_invalid_unit_args_are_validation_errors(tool, kw):
    out = tool("law_josub", id="001", jo="2", type="JSON", **kw)
    assert out["error_code"] == "VALIDATION_ERROR" and out["hints"]
    assert CALLS == []   # rejected before any upstream call


@pytest.mark.unit
def test_unit_without_jo_is_validation_error(tool):
    out = tool("law_josub", id="001", ho="1", type="JSON")
    assert out["error_code"] == "VALIDATION_ERROR" and CALLS == []


@pytest.mark.unit
@pytest.mark.parametrize("name", ["law_josub", "eflaw_josub"])
def test_mok_ignored_upstream_is_selected_locally(tool, name):
    out = tool(name, id="001565", jo=34, hang=2, ho=1, mok="가", type="JSON")
    assert out["status"] == "ok" and out["unit_filtered_locally"] is True and out["notes"]
    assert CALLS[-1]["MOK"] == "가" and CALLS[-1]["HANG"] == "000200"
    raw = json.loads(out["raw_content"])["법령"]["조문"]["조문단위"]
    text = json.dumps(raw, ensure_ascii=False)
    assert "일가" in text and "일나" not in text and "이호" not in text and "첫째" not in text
    assert json.loads(out["raw_content"])["법령"]["기본정보"]["법령명_한글"] == "합성법"
    miss = tool(name, id="001565", jo=34, hang=2, ho=1, mok="다", type="JSON")
    assert miss["error_code"] == "ARTICLE_NOT_FOUND" and miss["unit"]["missing_level"] == "mok"
    # upstream-filtered success is untouched
    ok1 = tool(name, id="001", jo="2", hang=1, ho=1, mok="나", type="JSON")
    assert "unit_filtered_locally" not in ok1


@pytest.mark.unit
def test_single_unnumbered_hang_is_hang_1(tool):
    ok = tool("law_josub", id="001", jo="9", hang=1, type="JSON")
    assert ok["status"] == "ok" and "단일 항 본문" in ok["raw_content"]
    ok = tool("law_josub", id="001", jo="9", hang="①", ho="2", type="JSON")
    assert ok["status"] == "ok" and "둘" in ok["raw_content"] and "하나" not in ok["raw_content"]
    ok = tool("law_josub", id="001", jo="840", hang=1, ho=6, type="JSON")
    assert ok["status"] == "ok" and "사유6" in ok["raw_content"] and "사유5" not in ok["raw_content"]
    assert tool("law_josub", id="001", jo="9", hang=2, type="JSON")["error_code"] == "ARTICLE_NOT_FOUND"


@pytest.mark.unit
def test_header_only_answer_is_refetched_and_selected_locally(tool):
    out = tool("eflaw_josub", id="001", jo=40, hang=2, ho=1, mok="가", type="JSON")
    assert out["status"] == "ok" and out["unit_filtered_locally"] is True
    assert "일가" in out["raw_content"] and "일나" not in out["raw_content"]
    assert len(CALLS) == 2 and "HANG" not in CALLS[-1] and "MOK" not in CALLS[-1]
    gone = tool("eflaw_josub", id="001", jo=40, hang=7, type="JSON")
    assert gone["error_code"] == "ARTICLE_NOT_FOUND" and gone["unit"]["missing_level"] == "hang"


@pytest.mark.unit
def test_article_without_hang_is_its_own_hang_1(tool):
    ok = tool("law_josub", id="001", jo="750", hang=1, type="JSON")
    assert ok["status"] == "ok" and "단일 항 본문" in ok["raw_content"]
    ok = tool("law_josub", id="001", jo="750", hang="①", type="JSON")
    assert ok["status"] == "ok"
    assert tool("law_josub", id="001", jo="750", hang=2, type="JSON")["error_code"] == "ARTICLE_NOT_FOUND"


@pytest.mark.unit
def test_ambiguous_ho_without_hang_has_its_own_error(tool):
    out = tool("law_josub", id="001", jo="17", ho="1", type="JSON")
    assert out["status"] == "error" and out["error_code"] == "ARTICLE_UNIT_AMBIGUOUS"
    assert out["unit"]["candidate_hang_labels"] == ["②", "③"] and "(②, ③)" in out["message"]
    assert "여러 항" in out["message"] and "hang을 지정" in out["message"]
    assert out["unit"]["candidate_hang_labels"]
    assert len(CALLS) == 1   # no re-read call


@pytest.mark.unit
def test_mok_label_matched_exactly():
    art = {"조문번호": "1", "항": {"항번호": "① ", "호": {"호번호": "1. ", "목": [
        {"목번호": "가의2. ", "목내용": "가의2 내용"}, {"목번호": "가. ", "목내용": "가 내용"}]}}}
    st, raw, _ = select_article_unit(_raw(art), "JSON", "000100", "000100", "가")
    assert st == "filtered" and "가 내용" in raw and "가의2" not in raw
    only_branch = {"조문번호": "1", "항": {"항번호": "① ", "호": {"호번호": "1. ", "목": {"목번호": "가의2. ", "목내용": "x"}}}}
    assert select_article_unit(_raw(only_branch), "JSON", "000100", "000100", "가")[2] == "mok"


@pytest.mark.unit
def test_ambiguity_survives_the_reread(tool):
    out = tool("eflaw_josub", id="001", jo="18", ho="1", type="JSON")
    assert out["error_code"] == "ARTICLE_UNIT_AMBIGUOUS" and out["unit"]["candidate_hang_labels"] == ["②", "③"]
    assert len(CALLS) == 2 and "HO" not in CALLS[-1]
