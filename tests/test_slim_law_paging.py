"""#84: law paging (law_service/eflaw_service offset/max_chars, TOC brief) under SLIM_RESPONSE.

Following next_offset from 0 to the end must deliver every 조문단위 (and every TOC entry) exactly
once, even though the SLIM size guard would cut an over-size page. Without SLIM the responses stay
byte-identical to main except the TOC-page statement wording (hashes recorded from main 8be6a6e and 135455f, identical). Offline,
synthetic laws only.
"""

import asyncio
import hashlib
import json
import os
import re
from pathlib import Path

import pytest

import lexlink.server as server_mod
from lexlink import sizing
from lexlink.cache import get_cache
from lexlink.statements import ARTICLE_CUT_NOTE, NEXT_OFFSET_WARNING, ONE_UNIT_WARNING

pytestmark = pytest.mark.unit

# #127 tests need the size limit on (skipped when the run sets LEXLINK_SEARCH_MAX_CHARS=off)
needs_limit = pytest.mark.skipif(os.environ.get("LEXLINK_SEARCH_MAX_CHARS", "").strip().lower() in ("off", "0", "none"),
                                 reason="LEXLINK_SEARCH_MAX_CHARS is off")

GOLDEN = Path(__file__).parent / "fixtures" / "law_paging_nonslim_main.json"


def big_law(n_units=120, per=900, extra=True, chapters=True) -> str:
    units = []
    for i in range(1, n_units + 1):
        if chapters and i % 15 == 1:
            units.append({"조문번호": str(i), "조문여부": "전문", "조문내용": f"제{i // 15 + 1}장 합성장{i}"})
        units.append({"조문번호": str(i), "조문가지번호": "2" if i == 3 else "", "조문여부": "조문",
                      "조문제목": f"제목{i}", "조문내용": f"제{i}조(제목{i}) " + "가나다라" * (per // 4) + f" 끝{i}",
                      "항": [{"항번호": "①", "항내용": f"①{i} " + "마바" * 40}]})
    law = {"기본정보": {"법령명_한글": "합성대법", "법령ID": "000001"}, "조문": {"조문단위": units}}
    if extra:
        law["부칙"] = {"부칙단위": [{"부칙내용": "부칙 " * 40}]}
    return json.dumps({"법령": law}, ensure_ascii=False)


def toc_law(n=1300) -> str:
    units = []
    for i in range(1, n + 1):
        if i % 100 == 1:
            units.append({"조문번호": str(i), "조문여부": "전문", "조문내용": f"제{i // 100 + 1}편 합성편"})
        units.append({"조문번호": str(i), "조문가지번호": "", "조문여부": "조문",
                      "조문제목": f"아주 긴 합성 조문 제목의 내용{i}", "조문내용": f"제{i}조 " + "가" * 40})
    return json.dumps({"법령": {"기본정보": {"법령명_한글": "합성민법"}, "조문": {"조문단위": units}}}, ensure_ascii=False)


class StubClient:
    payload: dict = {}

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        raw = StubClient.payload[params.get("target")]
        if (params.get("JO") or params.get("jo")) and "jo" in StubClient.payload:
            raw = StubClient.payload["jo"]
        return {"status": "ok", "request_id": "r", "upstream_type": response_type, "raw_content": raw}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    get_cache().invalidate()
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    StubClient.payload = {}
    yield
    get_cache().invalidate()


@pytest.fixture
def call(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", StubClient)
    monkeypatch.setenv("OC", "test")
    server = server_mod.create_server()

    def _call(name, **kw):  # the MCP-facing function: SLIM guard and statement included
        out = server._tool_manager.get_tool(name).fn(**kw)
        return asyncio.run(out) if asyncio.iscoroutine(out) else out
    return _call


def _units_of(res) -> list:
    return sizing._units(sizing.law_units_holder(json.loads(res["raw_content"])))


def _walk(call, tool, key, **kw) -> list:
    pages, off = [], None
    for _ in range(500):
        res = call(tool, **kw, **({"offset": off} if off is not None else {}))
        assert res.get("status") == "ok", res
        pages.append(res)
        off = res.get(key)
        if off is None:
            return pages
    raise AssertionError("paging did not end")


# ---------------------------------------------------------------- SLIM: every article exactly once

@pytest.mark.parametrize("tool", ["law_service", "eflaw_service"])
@pytest.mark.parametrize("max_chars", [1000, 3000, 5000, 8000, 12000, 20000, 24000])
def test_slim_walk_delivers_every_article_exactly_once(call, monkeypatch, tool, max_chars):
    raw = big_law()
    StubClient.payload["law"] = StubClient.payload["eflaw"] = raw
    full = json.loads(raw)["법령"]["조문"]["조문단위"]
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    extra = {"ef_yd": "20200101"} if tool == "eflaw_service" else {}
    pages = _walk(call, tool, "next_offset", mst="1", sections="full", max_chars=max_chars, **extra)
    got = [u for p in pages for u in _units_of(p)]
    assert got == full                                    # each unit once, in order, uncut
    for p in pages:
        assert "건너뜀" not in p.get("statement", "") and NEXT_OFFSET_WARNING not in p.get("statement", "")
        units = _units_of(p)
        assert not any("조문단위" in f and "건만 표시" in f and "개 중" not in f for f in p.get("truncated_fields", []))
        if "next_offset" in p:                             # next_offset = start + units this page holds
            start = got.index(units[0])
            assert p["next_offset"] == start + len(units)
    if max_chars >= 8000:
        assert len(pages) > -(-len(full) * 1000 // max_chars)   # SLIM made pages smaller than max_chars alone


def test_slim_first_page_with_extra_keys_and_repro_shape(call, monkeypatch):
    """The #84 shape: max_chars=8000 used to give next_offset past the units the guard kept."""
    raw = big_law(n_units=40)
    StubClient.payload["law"] = raw
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    first = call("law_service", mst="1", sections="full", max_chars=8000)
    units = _units_of(first)
    assert first["next_offset"] == len(units) and "부칙" in json.loads(first["raw_content"])["법령"]
    assert first["truncated_fields"][0].startswith(f"조문단위: {len(json.loads(raw)['법령']['조문']['조문단위'])}개 중 1~{len(units)}번째")
    assert not any("건만 표시" in f for f in first["truncated_fields"])   # the guard did not drop units


def test_slim_single_oversize_article_is_the_only_case_left_to_skip(call, monkeypatch):
    """One article bigger than the SLIM limit cannot be split by paging: the guard cuts it, the page
    still advances by one, and the statement keeps the next_offset warning."""
    raw = json.loads(big_law(n_units=5, extra=False, chapters=False))
    raw["법령"]["조문"]["조문단위"][1]["조문내용"] = "제2조 " + "가" * 30000
    StubClient.payload["law"] = json.dumps(raw, ensure_ascii=False)
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    page = call("law_service", mst="1", sections="full", max_chars=1000, offset=1)
    assert page["next_offset"] == 2 and len(_units_of(page)) == 1
    assert ONE_UNIT_WARNING in page["statement"] and "max_chars를 줄여" not in page["statement"]
    assert "조문단위 안 조문내용" in page["statement"]
    ok = call("law_service", mst="1", sections="full", max_chars=1000, offset=2)
    assert "건너뜀" not in ok["statement"]


@pytest.mark.parametrize("max_chars", [None, 5000, 24000])
def test_slim_toc_walk_delivers_every_entry_exactly_once(call, monkeypatch, max_chars):
    raw = toc_law()
    StubClient.payload["law"] = raw
    units = json.loads(raw)["법령"]["조문"]["조문단위"]
    expected = [sizing.toc_entry(u) for u in units]
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    kw = {"max_chars": max_chars} if max_chars else {}
    pages = _walk(call, "law_service", "next_offset", mst="1", sections="brief", **kw)
    got = [e for p in pages for e in p["lexlink_toc"]]
    assert got == expected and len(pages) > 1
    for p in pages:
        assert not any(f.startswith("lexlink_toc: ") and "건만 표시" in f for f in p.get("truncated_fields", []))


# ---------------------------------------------------------------- brief + jo (#84 review)

def jo_article(n_hang=8, per=300) -> str:
    """Shaped like lawService JO answers: one 조문단위 with numbered 항 (the #64 article view repeats it)."""
    unit = {"조문번호": "2", "조문가지번호": "", "조문여부": "조문", "조문제목": "정의", "조문시행일자": "20200101",
            "조문내용": "제2조(정의)", "항": [{"항번호": f"{'①②③④⑤⑥⑦⑧⑨⑩'[j % 10]}",
                                         "항내용": f"{'①②③④⑤⑥⑦⑧⑨⑩'[j % 10]} " + "가나다라" * (per // 4)}
                                        for j in range(n_hang)]}
    return json.dumps({"법령": {"기본정보": {"법령명_한글": "합성민법", "법령ID": "000001", "시행일자": "20200101"},
                               "조문": {"조문단위": unit}}}, ensure_ascii=False)


@pytest.mark.parametrize("n_hang", [8, 25])
@pytest.mark.parametrize("max_chars", [None, 1000, 24000])
def test_slim_brief_with_jo_walk_delivers_every_toc_entry_once(call, monkeypatch, n_hang, max_chars):
    raw = toc_law()
    StubClient.payload["law"] = StubClient.payload["eflaw"] = raw
    StubClient.payload["jo"] = jo_article(n_hang=n_hang)
    expected = [sizing.toc_entry(u) for u in json.loads(raw)["법령"]["조문"]["조문단위"]]
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    kw = {"max_chars": max_chars} if max_chars else {}
    pages = _walk(call, "law_service", "next_offset", mst="1", jo="000200", sections="brief", **kw)
    assert [e for p in pages for e in p["lexlink_toc"]] == expected
    assert all("article" in p for p in pages)            # the #64 view was there when the page was fitted
    for p in pages:
        assert not any(f.startswith("lexlink_toc: ") and "건만 표시" in f for f in p.get("truncated_fields", []))
        assert "건너뜀" not in p["statement"]


def test_slim_large_jo_article_statement_does_not_claim_the_cut_counts(call, monkeypatch):
    StubClient.payload["law"] = toc_law(n=200)
    StubClient.payload["jo"] = jo_article(n_hang=31, per=600)
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    one = call("law_service", mst="1", jo="000200")
    assert one["truncated"] is True and "항 31개" not in one["statement"] and ARTICLE_CUT_NOTE in one["statement"]
    pages = _walk(call, "law_service", "next_offset", mst="1", jo="000200", sections="brief")
    units = json.loads(StubClient.payload["law"])["법령"]["조문"]["조문단위"]
    assert [e for p in pages for e in p["lexlink_toc"]] == [sizing.toc_entry(u) for u in units]
    assert all("항 31개" not in p["statement"] for p in pages)
    assert "law_josub/eflaw_josub에 jo와 hang을 주어 항 단위로 조회" in one["statement"]   # plain jo call: josub hint
    assert pages[0]["statement"].count("다음 offset=") == 1 and f"목차 {pages[0]['toc_total']}개 중 1~" in pages[0]["statement"]


def test_brief_with_jo_statement_names_the_toc_page_without_slim(call):
    StubClient.payload["law"] = toc_law()
    StubClient.payload["jo"] = jo_article()
    first = call("law_service", mst="1", jo="000200", sections="brief", max_chars=1000)
    n = first["next_offset"]
    assert first["statement"].endswith(f"; 목차 {first['toc_total']:,}개 중 1~{n}번째만(다음 offset={n})")
    assert first["statement"].startswith("합성민법 제2조(정의)")


# ---------------------------------------------------------------- without SLIM: unchanged

def golden_outputs(call) -> dict:
    """sha256 of each non-SLIM paged response (json.dumps keeps key order). Shared with the
    generator run on origin/main that wrote fixtures/law_paging_nonslim_main.json."""
    out = {}

    def rec(name, res):
        # `law` is the additive #93 object of article responses; it is not part of main's bytes.
        # `size_note` is additive only on an answer over 22K without it (#127) and with the limit on;
        # anywhere else there is none (the #119 TOC pages toc/None/* are re-paged and compared apart).
        from lexlink.search_budget import search_max_chars, text_len
        bare = {k: v for k, v in res.items() if k != "size_note"}
        limit = search_max_chars()
        if not (limit is not None and (text_len(bare) > limit or name.startswith("toc/None/"))):
            assert "size_note" not in res, name
        rest = {k: v for k, v in bare.items() if k not in ("statement", "law")}
        # #161: the only wording change on a page: the whole law at once is now max_chars=0
        # (an unpaged sections="full" over 45K is paged). Mapped back, every page is main's bytes.
        text = json.dumps(rest, ensure_ascii=False)
        text = re.sub(r'sections=\\"full\\", max_chars=0이면 전체\([\d,]+자, 클라이언트 한도를 넘을 수 있음\)를 한 번에 받습니다\.',
                      lambda m: 'offset/max_chars 없이 sections=\\"full\\"이면 전체를 한 번에 받습니다.', text)
        text = re.sub(r'sections=\\"full\\", max_chars=0\(전체 [\d,]+자, 클라이언트 한도를 넘을 수 있음\)으로만',
                      lambda m: 'sections=\\"full\\"(offset/max_chars 없이)로만', text)
        rest = json.loads(text)
        out[name] = hashlib.sha256(json.dumps(rest, ensure_ascii=False).encode()).hexdigest()
        out[name + "#statement"] = hashlib.sha256(json.dumps(res.get("statement"), ensure_ascii=False).encode()).hexdigest()

    StubClient.payload["law"] = StubClient.payload["eflaw"] = big_law()
    for tool in ("law_service", "eflaw_service"):
        extra = {"ef_yd": "20200101"} if tool == "eflaw_service" else {}
        for mc in (1000, 5000, 8000, 20000):
            for i, p in enumerate(_walk(call, tool, "next_offset", mst="1", sections="full", max_chars=mc, **extra)):
                rec(f"{tool}/full/{mc}/{i}", p)
        rec(f"{tool}/brief", call(tool, mst="1", **extra))
    get_cache().invalidate()
    StubClient.payload["law"] = toc_law()
    for mc in (None, 1000):
        kw = {"max_chars": mc} if mc else {}
        for i, p in enumerate(_walk(call, "law_service", "next_offset", mst="1", sections="brief", **kw)):
            rec(f"toc/{mc}/{i}", p)
    StubClient.payload["jo"] = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성민법"},
                                                 "조문": {"조문단위": {"조문번호": "3", "조문내용": "제3조 본문"}}}},
                                        ensure_ascii=False)
    rec("toc/with_jo", call("law_service", mst="1", jo="000300", sections="brief"))
    return out


@pytest.mark.parametrize("limit", ["off", None])
def test_non_slim_paging_is_byte_identical_to_main(call, monkeypatch, limit):
    """Every key but `statement` is byte-identical to main. The statement changes only on TOC
    pages that have a next page: "목차만(조문 N개 중 a~b번째, 다음 offset=…)" instead of
    "조문 본문 … 중 일부 쪽" (#84 review). #119: with the size limit on (default 22K), the TOC pages
    of sections="brief" without max_chars (toc/None/*) are over it on main and are re-paged; with
    the limit off they are identical too."""
    if limit:
        monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", limit)
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    got = golden_outputs(call)
    if limit is None:
        refit = [k for k in got if k.startswith("toc/None/")]
        assert refit and all(got[k] != expected.get(k) for k in refit if not k.endswith("#statement"))
        got = {k: v for k, v in got.items() if not k.startswith("toc/None/")}
        expected = {k: v for k, v in expected.items() if not k.startswith("toc/None/")}
    assert list(got) == list(expected)
    changed = [k for k in got if got[k] != expected[k]]
    assert [k for k in changed if not k.endswith("#statement")] == []
    assert all(k.startswith(("toc/", "law_service/brief", "eflaw_service/brief")) for k in changed)


# ---------------------------------------------------------------- #119: the TOC view within 22K

def _toc_walk(call, tool, **kw) -> list:
    """The default call, then sections="brief" with each next_offset (what size_note names)."""
    pages = [call(tool, mst="1", **kw)]
    while pages[-1].get("next_offset") is not None:
        assert len(pages) < 50
        pages.append(call(tool, mst="1", sections="brief", offset=pages[-1]["next_offset"], **kw))
    return pages


@pytest.mark.parametrize("tool", ["law_service", "eflaw_service"])
@pytest.mark.parametrize("n", [650, 1300, 3000])
def test_default_toc_view_stays_within_the_limit_and_announces_the_cut(call, tool, n):
    from lexlink.search_budget import text_len
    raw = toc_law(n)
    StubClient.payload["law"] = StubClient.payload["eflaw"] = raw
    kw = {"ef_yd": "20200101"} if tool == "eflaw_service" else {}
    pages = _toc_walk(call, tool, **kw)
    expected = [sizing.toc_entry(u) for u in json.loads(raw)["법령"]["조문"]["조문단위"]]
    assert [e for p in pages for e in p["lexlink_toc"]] == expected       # every entry exactly once
    assert all(text_len(p) <= 22_000 for p in pages)
    first = pages[0]
    assert len(pages) > 1 and list(first)[:2] == ["statement", "size_note"]
    nxt = first["next_offset"]
    assert f'다음 쪽: sections="brief", offset={nxt}.' in first["size_note"]
    assert "jo" in first["size_note"] and 'sections="full"과 offset/max_chars' in first["size_note"]
    assert f'이어 받기 sections="brief", offset={nxt}.' in first["notice"]
    assert f'다음 sections="brief", offset={nxt};' in first["statement"]
    assert any(d["field"] == "lexlink_toc" for d in first["truncated_detail"])


def test_fitted_toc_page_is_the_largest_that_fits(call):
    from lexlink.search_budget import text_len
    StubClient.payload["law"] = toc_law(1300)
    first = call("law_service", mst="1")
    assert 21_000 < text_len(first) <= 22_000


@pytest.mark.parametrize("n", [450, 600])   # TOC view (body over 20K), answer under 22K
def test_toc_answers_within_the_limit_are_unchanged(call, monkeypatch, n):
    StubClient.payload["law"] = toc_law(n)
    on = json.dumps(call("law_service", mst="1"), ensure_ascii=False)
    get_cache().invalidate()
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    off = json.dumps(call("law_service", mst="1"), ensure_ascii=False)
    assert on == off and "size_note" not in json.loads(on)


@needs_limit
@pytest.mark.parametrize("max_chars", [5000, 20000, 24000])
def test_explicit_max_chars_is_not_refitted(call, monkeypatch, max_chars):
    """An explicit max_chars page is never cut; #127: over 22K it only gains a leading size_note."""
    from lexlink.search_budget import text_len
    StubClient.payload["law"] = toc_law(1300)
    on = call("law_service", mst="1", sections="brief", max_chars=max_chars)
    get_cache().invalidate()
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    off = call("law_service", mst="1", sections="brief", max_chars=max_chars)
    assert {k: v for k, v in on.items() if k != "size_note"} == off
    if text_len(off) <= 22_000:
        assert json.dumps(on, ensure_ascii=False) == json.dumps(off, ensure_ascii=False)
    else:
        assert list(on)[:2] == ["statement", "size_note"] and f"{text_len(on):,}자" in on["size_note"]
        rec = int(on["size_note"].split("max_chars=")[1].split("로")[0])
        assert rec < max_chars and "offset=0부터" in on["size_note"]


# ---------------------------------------------------------------- #127: explicit pages and jo over 22K

@needs_limit
@pytest.mark.parametrize("tool", ["law_service", "eflaw_service"])
def test_explicit_page_over_the_limit_names_a_smaller_max_chars(call, tool):
    """sections="full" + offset/max_chars: content as asked, a size_note naming a smaller max_chars that fits."""
    from lexlink.search_budget import text_len
    extra = {"ef_yd": "20200101"} if tool == "eflaw_service" else {}
    StubClient.payload["law"] = StubClient.payload["eflaw"] = big_law(per=3000)
    pages = {}
    for mc in (1000, 5000, 8000, 20000, 24000):
        get_cache().invalidate()
        pages[mc] = call(tool, mst="1", sections="full", offset=2, max_chars=mc, **extra)
    for mc, page in pages.items():
        if "size_note" not in page:
            assert text_len(page) <= 22_000
            continue
        assert text_len(page) > 22_000 and f"{text_len(page):,}자" in page["size_note"]
        assert "그대로 실음" in page["size_note"] and "offset=2부터" in page["size_note"]
        rec = int(page["size_note"].split("max_chars=")[1].split("로")[0])
        assert rec < mc
        get_cache().invalidate()
        smaller = call(tool, mst="1", sections="full", offset=2, max_chars=rec, **extra)
        assert text_len(smaller) <= 21_000 and "size_note" not in smaller
    assert any("size_note" in p for p in pages.values())


@needs_limit
def test_jo_with_brief_over_the_limit_points_at_jo_alone(call):
    from lexlink.search_budget import text_len
    StubClient.payload["law"] = toc_law(1300)
    StubClient.payload["jo"] = json.dumps({"법령": {"기본정보": {"법령명_한글": "합성민법"},
                                                 "조문": {"조문단위": {"조문번호": "3", "조문내용": "제3조 본문"}}}},
                                        ensure_ascii=False)
    out = call("law_service", mst="1", jo="000300", sections="brief")
    assert text_len(out) > 22_000 and "lexlink_toc" in out
    assert "sections를 빼고 jo만" in out["size_note"] and f"{text_len(out):,}자" in out["size_note"]
    alone = call("law_service", mst="1", jo="000300")
    assert "size_note" not in alone and text_len(alone) <= 22_000


def law_with_extras(n_extra=10) -> str:
    """big_law plus 부칙 and a structure-heavy 별표: few text characters (so they go on the first page
    within max_chars) but many characters of final JSON, so page size is not proportional to max_chars."""
    d = json.loads(big_law(n_units=60, per=1200))
    d["법령"]["부칙"] = {"부칙단위": [{"부칙내용": f"부칙{i} " + "사" * 400} for i in range(n_extra)]}
    d["법령"]["별표"] = {"별표단위": [{f"별표키{k}": "아" for k in range(8)} for _ in range(n_extra * 10)]}
    return json.dumps(d, ensure_ascii=False)


@needs_limit
@pytest.mark.parametrize("n_extra", [8, 10, 12])
def test_first_page_with_extras_suggestion_is_measured(call, n_extra):
    """M1 (#127 review): on offset=0 the 부칙/별표 are in or out by budget, so a proportional max_chars
    overshoots; the suggested value is rebuilt and measured, and following it once gives <= 21,000."""
    from lexlink.search_budget import text_len
    StubClient.payload["law"] = law_with_extras(n_extra)
    proportional_over = False
    for mc in (8000, 12000, 16000, 20000, 24000):
        page = call("law_service", mst="1", offset=0, max_chars=mc)
        if "size_note" not in page:
            assert text_len(page) <= 22_000
            continue
        bare = {k: v for k, v in page.items() if k != "size_note"}
        guess = max(1000, int(mc * 19_000 / text_len(bare)) // 1000 * 1000)
        proportional_over |= text_len(call("law_service", mst="1", offset=0, max_chars=guess)) > 22_000
        rec = int(page["size_note"].split("max_chars=")[1].split("로")[0])
        follow = call("law_service", mst="1", offset=0, max_chars=rec)
        assert rec < mc and text_len(follow) <= 21_000 and "size_note" not in follow
    if n_extra == 10:
        assert proportional_over   # the fixture reproduces the review's overshoot


@needs_limit
@pytest.mark.parametrize("tool", ["law_service", "eflaw_service"])
@pytest.mark.parametrize("cache_on", [True, False])
def test_suggestion_costs_no_upstream_call_or_cache_lookup(call, monkeypatch, tool, cache_on):
    """M1 (#127 re-review): the suggested max_chars is measured on the body already fetched; the tool is
    not run again. With the cache off (body never stored: OC in the body, over max_bytes, evicted),
    upstream calls, HTTP requests and cache hits/misses equal the plain call with the limit off."""
    from lexlink import upstream_count
    from lexlink.search_budget import text_len
    gets = []
    real_get = StubClient.get

    def counting_get(self, endpoint, params, response_type="JSON"):
        gets.append(1)
        upstream_count.count_upstream_call()
        return real_get(self, endpoint, params, response_type)
    monkeypatch.setattr(StubClient, "get", counting_get)
    cache = get_cache()
    if not cache_on:
        monkeypatch.setattr(cache, "put", lambda *a, **k: None)
    StubClient.payload["law"] = StubClient.payload["eflaw"] = law_with_extras(10)
    extra = {"ef_yd": "20200101"} if tool == "eflaw_service" else {}

    def measured(**kw):
        cache.invalidate()
        before, n = dict(cache.stats()), len(gets)
        token = upstream_count.start_counter()
        out = call(tool, mst="1", sections="full", **extra, **kw)
        counted = upstream_count.end_counter(token)
        after = dict(cache.stats())
        return out, (counted, len(gets) - n, after["hits"] - before["hits"], after["misses"] - before["misses"])
    noted = 0
    for off, mc in ((0, 24000), (0, 12000), (2, 24000), (2, 20000)):
        out, cost = measured(offset=off, max_chars=mc)
        monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
        plain, plain_cost = measured(offset=off, max_chars=mc)
        monkeypatch.delenv("LEXLINK_SEARCH_MAX_CHARS")
        assert cost == plain_cost and cost[1] == 1
        # #161: the whole size in truncated_note is what max_chars=0 sends, which has a size_note only
        # with the soft limit on; apart from that number the page is the same
        def same(d):
            return {k: (re.sub(r"전체\([\d,]+자", "전체(N자", v) if k == "truncated_note" else v)
                    for k, v in d.items() if k != "size_note"}
        assert same(out) == same(plain)
        if "size_note" in out:
            noted += 1
            rec = int(out["size_note"].split("max_chars=")[1].split("로")[0])
            follow, _ = measured(offset=off, max_chars=rec)
            assert text_len(follow) <= 21_000 and "size_note" not in follow
    assert noted >= 3


def test_fitting_max_chars_lowers_until_it_fits_or_gives_up():
    from lexlink.search_budget import explicit_law_note, fitting_max_chars
    tried = []

    def overhead(mc):   # a fixed 15,000 on top of the page: the proportional guess overshoots
        tried.append(mc)
        return 15_000 + mc
    assert fitting_max_chars(22_000, 39_000, 24_000, overhead) == 6000 and tried[0] > 6000
    assert fitting_max_chars(22_000, 60_000, 20_000, lambda mc: 30_000) is None   # never fits: jo
    assert fitting_max_chars(22_000, 30_000, 1000, lambda mc: 0) is None           # already at the floor
    note = explicit_law_note(22_000, 30_000, {"offset": 5, "max_chars": 1000}, None)
    assert "max_chars=" not in note.split("더 작은")[0] and "jo로 조문을 하나씩" in note
    assert "max_chars=12000로 줄여 offset=0부터" in explicit_law_note(22_000, 30_000, {"offset": 0}, 12000)


def test_limit_off_keeps_the_old_toc_page(call, monkeypatch):
    from lexlink.search_budget import text_len
    StubClient.payload["law"] = toc_law(1300)
    monkeypatch.setenv("LEXLINK_SEARCH_MAX_CHARS", "off")
    first = call("law_service", mst="1")
    assert "size_note" not in first and text_len(first) > 22_000
