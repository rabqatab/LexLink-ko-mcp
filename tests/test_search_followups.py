"""#118 (lstrm_rlt_jo_search nested-row paging) and #121 (aiSearch compact rows): offline, fake upstream.

Rows are SYNTHETIC (invented law names, ids and article text; field layout of the live
lstrmRltJo / aiSearch rows, checked 2026-12-16). Sizes are the text the MCP SDK sends
(``server.call_tool`` text content), as in tests/test_search_budget.py.
"""
import asyncio
import json

import httpx
import pytest

import lexlink.server as server_mod
from lexlink import search_budget as sb
from lexlink.cache import get_cache
from lexlink.client import LawAPIClient
from lexlink.tool_policy import META_KEY, TOOL_POLICIES

pytestmark = pytest.mark.unit

FAKE_OC = "unit-test-oc"
HARD = sb.SEARCH_HARD_MAX_CHARS_DEFAULT


def linked_row(i):
    return {"id": str(i), "법령명": f"합성법{i % 7}", "조번호": f"{i % 300:04d}", "조가지번호": "00",
            "용어구분": "핵심용어", "용어구분코드": "140101",
            "조문내용": f"제{i}조(합성) 합성 조문 {i}번의 본문입니다. " + "가나다라마바사 " * 70,
            "조문연계용어링크": f"/LSW/lsTrmInfoR.do?trmSeqs=9{i:06d}&joSeq={i:06d}"}


def ai_row(i):
    return {"조문번호": f"{i:04d}", "법령일련번호": str(700000 + i), "법령명": f"합성법률{i % 9}",
            "법령편장절관코드": "01000000", "소관부처명": "합성부", "조문일련번호": f"{i:08d}", "공포번호": "12345",
            "제개정구분명": "일부개정", "조문가지번호": "00", "소관부처코드": "1234567", "법령ID": f"{i:06d}",
            "시행일자": "20240101", "조문내용": f"제{i}조(합성 처벌) 합성 조문 {i}번 본문. " + "다라마바사아자 " * 75,
            "조문제목": "합성 처벌", "공포일자": "20240101", "법령종류명": "법률"}


def lstrm_body(rows, terms=1):
    if terms == 1:
        term = {"법령용어명": "합성", "id": "1", "비고": "", "용어간관계링크": "/x", "연계법령": rows}
    else:
        size = -(-len(rows) // terms)
        term = [{"법령용어명": f"합성{t}", "id": str(t + 1), "연계법령": rows[t * size:(t + 1) * size]} for t in range(terms)]
    return json.dumps({"lstrmRltJoService": {"검색결과개수": str(terms), "키워드": "합성", "target": "lstrmRltJo",
                                              "법령용어": term}}, ensure_ascii=False)


class Fake:
    body = ""
    calls = 0


@pytest.fixture
def server(monkeypatch):
    def handler(request):
        Fake.calls += 1
        if request.url.params.get("target") == "aiSearch":
            n = int(request.url.params.get("display") or 20)
            body = json.dumps({"aiSearch": {"검색결과개수": str(n), "키워드": "합성", "target": "aiSearch",
                                            "법령조문": [ai_row(i) for i in range(1, n + 1)]}}, ensure_ascii=False)
        else:
            body = Fake.body
        return httpx.Response(200, text=body, request=request)

    def make_client(*a, **k):
        c = LawAPIClient(base_url="http://law.test")
        c.client = httpx.Client(transport=httpx.MockTransport(handler))
        return c

    get_cache().invalidate()
    monkeypatch.setattr(server_mod, "LawAPIClient", make_client)
    monkeypatch.setenv("OC", FAKE_OC)
    for k in ("LEXLINK_SEARCH_MAX_CHARS", "LEXLINK_SEARCH_HARD_MAX_CHARS", "SLIM_RESPONSE"):
        monkeypatch.delenv(k, raising=False)
    Fake.calls = 0
    yield server_mod.create_server()
    get_cache().invalidate()


def call_text(server, name, args) -> str:
    get_cache().invalidate()
    return asyncio.run(server.call_tool(name, args)).content[0].text


def call(server, name, args) -> dict:
    return json.loads(call_text(server, name, args))


def linked(out):
    t = out["parsed_data"]["법령용어"]
    return [r for h in (t if isinstance(t, list) else [t]) for r in h["연계법령"]]


# --- #118 lstrm_rlt_jo_search -------------------------------------------------------------------

def test_small_answer_is_unchanged(server):
    """Under the soft limit and without offset/limit the answer is what it was (no new field)."""
    rows = [linked_row(i) for i in range(1, 4)]
    Fake.body = lstrm_body(rows)
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성"})
    assert set(out) == {"status", "request_id", "upstream_type", "raw_content", "parsed_data"}
    assert out["raw_content"] == Fake.body and linked(out) == rows


def test_budget_returns_the_same_object_under_the_soft_limit():
    res = {"status": "ok", "raw_content": "x", "parsed_data": {"법령용어": {"연계법령": [linked_row(1), linked_row(2)]}}}
    assert sb.apply_search_budget("lstrm_rlt_jo_search", res, {}, False) is res


def test_large_answer_is_cut_and_next_reaches_every_row(server):
    rows = [linked_row(i) for i in range(1, 301)]
    Fake.body = lstrm_body(rows)
    t = call_text(server, "lstrm_rlt_jo_search", {"query": "합성"})
    out = json.loads(t)
    assert len(t) <= HARD
    n = out["rows_returned"]
    assert 0 < n < 300 and out["rows_omitted"] == 300 - n and out["rows_total"] == 300
    assert out["next"] == {"offset": n, "limit": n}
    assert "raw_content" not in out and out["raw_content_omitted"] is True
    assert any(f"offset={n}, limit={n}" in w for w in out["warnings"])
    got, nxt, pages = linked(out), out["next"], 1
    while nxt:
        t = call_text(server, "lstrm_rlt_jo_search", {"query": "합성", **nxt})
        o = json.loads(t)
        assert len(t) <= HARD
        if o.get("rows_omitted"):
            assert o["warnings"]                     # every cut is announced
        got += linked(o)
        nxt, pages = o["next"], pages + 1
        assert pages < 50
    assert got == rows


def test_offset_limit_pages_the_nested_list(server):
    rows = [linked_row(i) for i in range(1, 31)]
    Fake.body = lstrm_body(rows)
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성", "offset": 10, "limit": 5})
    assert linked(out) == rows[10:15]
    assert out["offset"] == 10 and out["rows_returned"] == 5 and out["rows_total"] == 30
    assert out["next"] == {"offset": 15, "limit": 5}
    assert "raw_content" not in out and out["raw_content_omitted"] is True
    last = call(server, "lstrm_rlt_jo_search", {"query": "합성", "offset": 25, "limit": 10})
    assert linked(last) == rows[25:] and last["next"] is None
    assert Fake.calls == 2                           # one upstream call each


def test_offset_past_the_end_warns(server):
    Fake.body = lstrm_body([linked_row(i) for i in range(1, 4)])
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성", "offset": 3})
    assert out["rows_returned"] == 0 and out["next"] is None and "offset(3)" in out["warnings"][-1]


@pytest.mark.parametrize("args", [{"offset": -1}, {"limit": 0}, {"limit": -5}])
def test_bad_offset_limit_is_refused_before_any_call(server, args):
    Fake.body = lstrm_body([linked_row(1)])
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성", **args})
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and Fake.calls == 0


def test_requested_limit_is_kept_in_next_after_a_cut(server):
    rows = [linked_row(i) for i in range(1, 301)]
    Fake.body = lstrm_body(rows)
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성", "offset": 0, "limit": 200})
    n = out["rows_returned"]
    assert n < 200 and out["next"] == {"offset": n, "limit": 200} and out["rows_total"] == 300
    assert "1~200번째 200건 중 앞" in out["warnings"][-1]


def test_rows_spread_over_several_terms_are_paged_in_order(server):
    rows = [linked_row(i) for i in range(1, 21)]
    Fake.body = lstrm_body(rows, terms=3)
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성", "offset": 5, "limit": 6})
    assert linked(out) == rows[5:11]
    assert [t["법령용어명"] for t in out["parsed_data"]["법령용어"]] == ["합성0", "합성1", "합성2"]


# --- #121 aiSearch -----------------------------------------------------------------------------

def ai_rows(out):
    return out["ranked_data"]["법령조문"]


def test_compact_row_keeps_identifiers_and_an_excerpt():
    r = sb.compact_row(ai_row(5))
    assert r["compact"] is True and "조문내용" not in r
    assert r["조문내용_발췌"].startswith("제5조(합성 처벌)") and r["조문내용_발췌"].endswith("…")
    assert len(r["조문내용_발췌"]) == sb.COMPACT_EXCERPT_CHARS + 1
    for k in ("법령명", "법령일련번호", "법령ID", "조문번호", "조문가지번호", "조문제목", "시행일자", "법령종류명"):
        assert r[k] == ai_row(5)[k]
    assert not set(r) & sb.COMPACT_DROP_FIELDS


def test_ai_search_within_the_limit_has_no_compact_rows(server):
    out = call(server, "aiSearch", {"query": "합성 처벌", "display": 7})
    assert len(ai_rows(out)) == 7 and not any(r.get("compact") for r in ai_rows(out))
    assert "rows_compacted" not in out


def test_ai_search_keeps_every_row_compacting_the_tail(server):
    t = call_text(server, "aiSearch", {"query": "합성 처벌", "display": 100})
    out = json.loads(t)
    rows = ai_rows(out)
    assert len(t) <= HARD and len(rows) == 100
    assert [r["조문번호"] for r in rows] == [f"{i:04d}" for i in range(1, 101)]   # every row, upstream order
    k = 100 - out["rows_compacted"]
    assert 0 < k < 100 and out["rows_omitted"] == 0 and out["next"] is None
    assert all("조문내용" in r and not r.get("compact") for r in rows[:k])
    assert all(r.get("compact") and "조문내용_발췌" in r for r in rows[k:])
    assert "law_josub" in out["warnings"][-1] and f"{k + 1}~100번째" in out["warnings"][-1]
    assert "발췌" in out["statement"]


def test_ai_search_too_many_even_compact_is_cut_with_warnings(server):
    t = call_text(server, "aiSearch", {"query": "합성 처벌", "display": 200})
    out = json.loads(t)
    rows = ai_rows(out)
    assert len(t) <= HARD and 0 < len(rows) < 200 and all(r.get("compact") for r in rows)
    assert out["rows_omitted"] == 200 - len(rows) and out["next"] is None
    assert out["rows_compacted"] == len(rows)            # the compact rows actually returned
    assert len(out["warnings"]) == 2 and "받을 수 없습니다" in out["warnings"][-1]


def test_description_says_ai_search_cannot_page(server):
    tool = {t.name: t for t in asyncio.run(server.list_tools())}["aiSearch"]
    assert "cannot page" in tool.description and "law_josub" in tool.description


def test_policies_unchanged_in_budget():
    for name in ("aiSearch", "lstrm_rlt_jo_search"):
        assert TOOL_POLICIES[name]["upstream_calls"] <= 5


def test_new_parameters_and_policy_meta_on_the_wire(server):
    tools = {t.name: t.model_dump(mode="json", by_alias=True, exclude_none=True)
             for t in asyncio.run(server.list_tools())}
    t = tools["lstrm_rlt_jo_search"]
    assert {"offset", "limit"} <= set(t["inputSchema"]["properties"])
    assert META_KEY in t["_meta"] and META_KEY in tools["aiSearch"]["_meta"]


def test_xml_single_row_is_paged_too(server):
    """XML parses one 연계법령 row as a dict; offset/limit still report it (live: "공정한이용" XML)."""
    Fake.body = ("<?xml version=\"1.0\" encoding=\"UTF-8\"?><lstrmRltJoService><검색결과개수>1</검색결과개수>"
                 "<법령용어 id=\"1\"><법령용어명>합성</법령용어명><연계법령 id=\"1\"><법령명>합성법</법령명>"
                 "<조번호>0001</조번호><조문내용>제1조(합성) 합성 본문</조문내용></연계법령></법령용어></lstrmRltJoService>")
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성", "type": "XML", "limit": 5})
    assert out["rows_total"] == 1 and out["rows_returned"] == 1 and out["next"] is None
    assert out["parsed_data"]["법령용어"]["연계법령"][0]["법령명"] == "합성법"


def all_linked(out):
    t = out["parsed_data"]["법령용어"]
    rows = []
    for h in (t if isinstance(t, list) else [t]):
        r = h["연계법령"]
        rows += [r] if isinstance(r, dict) else r
    return rows


def test_one_row_term_next_to_a_big_term_is_neither_repeated_nor_skipped(server):
    """A term with one linked row (a dict, not a list) beside a large term: the cut counts it, and
    following next returns every row once, in order."""
    single = linked_row(9999)
    big = [linked_row(i) for i in range(1, 200)]
    Fake.body = json.dumps({"lstrmRltJoService": {"검색결과개수": "2", "법령용어": [
        {"법령용어명": "A", "id": "1", "연계법령": single},
        {"법령용어명": "B", "id": "2", "연계법령": big}]}}, ensure_ascii=False)
    out = call(server, "lstrm_rlt_jo_search", {"query": "합성"})
    assert out["rows_total"] == 200 and out["rows_returned"] + out["rows_omitted"] == 200
    got, nxt, pages = all_linked(out), out["next"], 1
    while nxt:
        o = call(server, "lstrm_rlt_jo_search", {"query": "합성", **nxt})
        assert o["rows_total"] == 200
        got += all_linked(o)
        nxt, pages = o["next"], pages + 1
        assert pages < 50
    assert got == [single] + big


def test_compact_row_keeps_long_names_and_titles_whole():
    row = {**ai_row(3), "법령명": "가" * 42, "조문제목": "나" * 45}
    r = sb.compact_row(row)
    assert r["법령명"] == "가" * 42 and r["조문제목"] == "나" * 45
    assert [k for k in r if k.endswith("_발췌")] == ["조문내용_발췌"]
