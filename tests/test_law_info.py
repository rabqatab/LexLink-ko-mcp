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

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            rows = _rows()
            if params.get("LID"):
                rows = [r for r in rows if r.get("법령ID") == params["LID"]]
            elif params.get("query"):
                q = params["query"].replace(" ", "")
                rows = [r for r in rows if q in r.get("법령명한글", "").replace(" ", "")]
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "eflaw", "totalCnt": str(len(rows)), "page": 1, "law": rows}},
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


def test_upcoming_lists_only_future_versions(tools):
    out = tools("upcoming_changes", law_name="저작권법")
    assert out["status"] == "ok" and out["as_of"] == TODAY
    got = [(u["mst"], u["effective_date"]) for u in out["upcoming"]]
    assert sorted(got) == sorted([("285693", "20261029"), ("285693", "20270101"), ("291259", "20270421")])
    assert out["total_upcoming"] == 3 and all(u["days_until_effective"] > 0 for u in out["upcoming"])
    assert out["current"]["mst"] == "283335"
    assert "article_diff" not in out["upcoming"][0]


def test_upcoming_none(tools, monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: "20300101")
    out = tools("upcoming_changes", law_name="저작권법")
    assert out["upcoming"] == [] and out["warning"] == "no_upcoming"


def test_upcoming_article_diff_compares_with_previous_version(tools):
    FakeClient.articles = {"283335": "제1조(목적) 옛 문장.", "285693": "제1조(목적) 새 문장.", "291259": "제1조(목적) 새 문장."}
    out = tools("upcoming_changes", law_name="저작권법", article=1)
    by = {}
    for u in out["upcoming"]:
        by.setdefault(u["mst"], u)
    assert by["285693"]["article_diff"]["old_mst"] == "283335"
    assert by["285693"]["article_diff"]["has_changes"] is True
    assert by["291259"]["article_diff"]["old_mst"] == "285693"
    assert by["291259"]["article_diff"]["has_changes"] is False
    # one comparison per MST even though 285693 has two 시행일자
    jo_calls = [p for e, p in FakeClient.calls if p.get("JO")]
    assert len({p["MST"] for p in jo_calls}) == 3
    assert out["article"] == "제1조"


def test_upcoming_requires_law(tools):
    assert tools("upcoming_changes")["status"] == "error"


def test_policies_registered():
    from lexlink.tool_policy import TOOL_POLICIES
    assert TOOL_POLICIES["law_info"]["category"] == "law" and TOOL_POLICIES["upcoming_changes"]["category"] == "law_history"
