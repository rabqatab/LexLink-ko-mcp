"""Offline tests for law_hierarchy (#97) with a fake law.go.kr client and synthetic lsStmd fixtures.

Shapes mirror what law.go.kr returned on 2026-12-13 (single child = dict, several = list, nested
시행령/시행규칙/행정규칙/자치법규 slots, `관련법령` "" or {"conlaw": ...}); every value is synthetic.
"""

import json

import pytest

import lexlink.server as server_mod
from lexlink import law_hierarchy as lh

FAKE_OC_LINK = "/DRF/lawService.do?OC=test&target=law&MST=%s&type=XML&mobileYn="


def _law(name, lid, mst, kind=None, eff="20260101"):
    h = {"법령일련번호": mst, "법령ID": lid, "법령명": name, "시행일자": eff, "공포번호": "1", "공포일자": "20251201",
         "본문상세링크": FAKE_OC_LINK % mst}
    if kind:
        h["법종구분"] = {"content": kind, "법종구분코드": "X"}
    return h


def _adm(name, aid, seq, kind, eff="20250101"):
    return {"기본정보": {"행정규칙ID": aid, "행정규칙명": name, "발령일자": eff, "시행일자": eff, "발령번호": "1",
                      "본문상세링크": "/DRF/lawService.do?OC=test&target=admrul", "행정규칙일련번호": seq,
                      "법종구분": {"content": kind, "법종구분코드": "B"}}}


def _ord(name, oid, seq, eff="20250101"):
    return {"기본정보": {"자치법규ID": oid, "자치법규명": name, "공포일자": eff, "시행일자": eff, "공포번호": "1",
                      "본문상세링크": "/DRF/ordinInfoR.do?OC=test&target=ordin", "자치법규일련번호": seq}}


def _doc(root, tree="", related=""):
    return {"법령체계도": {"기본정보": root, "관련법령": related, "상하위법": tree}}


def _basic():
    """법률 with one 시행령 (dict), whose single 시행규칙 (dict) has one 훈령 (dict); 법률-level 예규 list."""
    top = {"기본정보": _law("가나법", "100001", "5001", "법률", "20261210"),
           "시행령": {"기본정보": _law("가나법 시행령", "100002", "5002", "대통령령"),
                    "시행규칙": {"기본정보": _law("가나법 시행규칙", "100003", "5003", "고용노동부령"),
                              "행정규칙": {"훈령": _adm("가나 훈령", "11", "2100000000011", "훈령")}}},
           "행정규칙": {"예규": [_adm("가나 예규 1", "21", "2100000000021", "예규"),
                              _adm("가나 예규 2", "22", "2100000000022", "예규")],
                     "고시": _adm("가나 고시", "31", "2100000000031", "고시")}}
    return _doc(_law("가나법", "100001", "5001", "법률", "20261210"), {"법률": top})


class FakeClient:
    calls: list = []
    doc: object = None          # dict -> JSON body; str -> raw body; Exception -> raised
    search_rows: list = None

    def __init__(self, *a, **k):
        pass

    def get(self, endpoint, params, response_type="JSON"):
        FakeClient.calls.append((endpoint, dict(params)))
        if endpoint == "/DRF/lawSearch.do":
            rows = FakeClient.search_rows if FakeClient.search_rows is not None else [
                {"현행연혁코드": "현행", "법령일련번호": "5001", "법령명한글": "가나법", "법령구분명": "법률",
                 "법령ID": "100001", "시행일자": "20261210", "공포일자": "20260609", "공포번호": "1",
                 "제개정구분명": "일부개정", "법령약칭명": ""}]
            q = (params.get("query") or "").replace(" ", "")
            rows = [r for r in rows if not q or q in r["법령명한글"].replace(" ", "")]
            return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": json.dumps(
                {"LawSearch": {"target": "eflaw", "totalCnt": str(len(rows)), "page": 1, "law": rows}}, ensure_ascii=False)}
        d = FakeClient.doc
        if isinstance(d, dict) and d.get("status") == "error":
            return d
        raw = d if isinstance(d, str) else json.dumps(d, ensure_ascii=False)
        return {"status": "ok", "request_id": "f", "upstream_type": "JSON", "raw_content": raw}


@pytest.fixture
def tool(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", FakeClient)
    monkeypatch.setenv("OC", "test")
    FakeClient.calls = []
    FakeClient.doc = _basic()
    FakeClient.search_rows = None
    from lexlink.cache import get_cache
    get_cache().invalidate()
    server = server_mod.create_server()
    yield lambda **kw: server._tool_manager.get_tool("law_hierarchy").fn(**kw)
    get_cache().invalidate()


def _levels(out):
    return {t["level"]: t for t in out["tree"]}


def test_basic_tree_statement_and_two_calls(tool):
    out = tool(law_name="가나법")
    assert out["status"] == "ok"
    assert out["statement"] == "가나법(법률): 시행령 1, 시행규칙 1, 행정규칙 4(예규 2·훈령 1·고시 1)"
    assert out["law"] == {"law_name": "가나법", "law_id": "100001", "mst": "5001", "law_type": "법률", "effective_date": "20261210"}
    lv = _levels(out)
    assert list(lv) == ["시행령", "시행령/시행규칙", "시행령/시행규칙/행정규칙/훈령", "행정규칙/예규", "행정규칙/고시"]
    assert lv["시행령"]["items"][0]["parent"] == "가나법" and lv["시행령"]["items"][0]["kind"] == "대통령령"
    assert lv["시행령/시행규칙"]["items"][0]["parent"] == "가나법 시행령"
    assert "url" not in lv["시행령"]["items"][0] and "lsiSeq={mst}" in out["url_templates"]["law"]["template"] and out["url_templates"]["law"]["key"] == "mst"
    assert lv["행정규칙/예규"]["parent"] == "가나법" and "parent" not in lv["행정규칙/예규"]["items"][0]
    ex = lv["행정규칙/예규"]
    assert ex["total"] == 2 and [i["admrul_seq"] for i in ex["items"]] == ["2100000000021", "2100000000022"]
    assert out["source_url"] == "https://www.law.go.kr/lsStmdInfoP.do?lsiSeq=5001"
    assert out["related_laws"] == [] and "truncation" not in out and "warnings" not in out
    ups = [c for c in FakeClient.calls]
    assert len(ups) == 2 and ups[1][1]["target"] == "lsStmd" and ups[1][1]["ID"] == "100001"


def test_id_and_mst_are_single_call(tool):
    out = tool(law_id=100001)
    assert out["status"] == "ok" and len(FakeClient.calls) == 1 and FakeClient.calls[0][1]["ID"] == "100001"
    FakeClient.calls = []
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(mst="5001", law_id="100001")
    assert len(FakeClient.calls) == 1 and FakeClient.calls[0][1]["MST"] == "5001" and "ID" not in FakeClient.calls[0][1]
    assert any("conflicting_identifiers" in w for w in out["warnings"])


def test_requires_an_identifier(tool):
    out = tool()
    assert out["status"] == "error" and out["error_code"] == "VALIDATION_ERROR" and not FakeClient.calls


def test_dict_and_list_children_equivalent():
    one = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
                                                      "시행령": {"기본정보": _law("가 시행령", "2", "2", "대통령령")}}})
    many = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
                                                       "시행령": [{"기본정보": _law("가 시행령", "2", "2", "대통령령")},
                                                                {"기본정보": _law("나 시행령", "3", "3", "대통령령")}]}})
    a, b = lh.parse(one), lh.parse(many)
    assert [i["id"] for i in a["levels"]["시행령"]] == ["2"]
    assert [i["id"] for i in b["levels"]["시행령"]] == ["2", "3"]


def test_empty_related_and_empty_tree(tool):
    FakeClient.doc = _doc(_law("고립법", "9", "90", "법률"), "", "")
    out = tool(law_id="9")
    assert out["status"] == "ok" and out["tree"] == [] and out["related_laws"] == []
    assert out["statement"] == "고립법(법률): 하위 법령 없음" and "note" in out


def test_related_laws_dict_and_list(tool):
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), "", {"conlaw": _law("관련법", "7", "70", "법률")})
    assert [r["name"] for r in tool(law_id="1")["related_laws"]] == ["관련법"]
    from lexlink.cache import get_cache
    get_cache().invalidate()
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), "", {"conlaw": [_law("관련법", "7", "70"), _law("관련법2", "8", "80")]})
    out = tool(law_id="1")
    assert [r["id"] for r in out["related_laws"]] == ["7", "8"] and out["related_laws"][0]["url"].endswith("lsiSeq=70")


def test_truncation_reports_omitted(tool):
    rules = [_adm(f"고시 {i}", str(i), str(2100000000000 + i), "고시") for i in range(75)]
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
                                                                "행정규칙": {"고시": rules, "훈령": [_adm("훈", "900", "9000", "훈령")]}}})
    out = tool(law_id="1", max_items=20)
    lv = _levels(out)
    assert lv["행정규칙/고시"]["total"] == 75 and len(lv["행정규칙/고시"]["items"]) == 20
    assert lv["행정규칙/고시"]["omitted"] == 55 and lv["행정규칙/고시"]["truncated"] is True
    assert "truncated" not in lv["행정규칙/훈령"]
    assert out["truncation"]["max_items"] == 20 and out["truncation"]["levels"] == [
        {"level": "행정규칙/고시", "total": 75, "shown": 20, "omitted": 55}]
    assert out["statement"] == "가(법률): 행정규칙 76(고시 75·훈령 1)"
    assert any(w.startswith("truncated:") for w in out["warnings"])
    # the default cap is applied without max_items
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(law_id="1")
    assert len(_levels(out)["행정규칙/고시"]["items"]) == lh.DEFAULT_MAX_ITEMS


def test_ordinances_and_unknown_slot_kind(tool):
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
        "자치법규": {"조례": [_ord("가 조례", "o1", "3001"), _ord("나 조례", "o2", "3002")], "규칙": _ord("가 규칙", "o3", "3003")},
        "행정규칙": {"기타": _adm("기타 규정", "5", "6005", "기타")}}})
    out = tool(law_id="1")
    assert out["statement"] == "가(법률): 행정규칙 1(기타 1), 자치법규 3(조례 2·규칙 1)"
    lv = _levels(out)
    assert lv["자치법규/조례"]["items"][0]["ordin_seq"] == "3001"
    assert lv["자치법규/규칙"]["items"][0]["ordin_seq"] == "3003" and "ordinSeq={ordin_seq}" in out["url_templates"]["ordin"]["template"]


def test_시행령_input_marks_queried_and_top_law(tool):
    root = _law("가나법 시행령", "100002", "5002", "대통령령")
    doc = _basic()
    doc["법령체계도"]["기본정보"] = root
    FakeClient.doc = doc
    out = tool(law_id="100002")
    assert out["law"]["law_type"] == "대통령령"
    assert out["statement"].startswith("가나법 시행령(대통령령), 체계 최상위 가나법: ")
    assert out["system_top_law"]["id"] == "100001"
    assert _levels(out)["시행령"]["items"][0]["queried"] is True
    assert any(w.startswith("not_top_of_system") for w in out["warnings"])


def _slot_doc():
    """Real shape (가사소송법): the 시행령 slot under the 법률 holds 대법원규칙 items next to the 대통령령."""
    top = {"기본정보": _law("가사법", "1", "1", "법률"),
           "시행령": [{"기본정보": _law("가사법 시행령", "2", "2", "대통령령")},
                    {"기본정보": _law("가사규칙", "3", "3", "대법원규칙")},
                    {"기본정보": _law("가사수수료규칙", "4", "4", "대법원규칙")},
                    {"기본정보": _law("가사관할규칙", "5", "5", "대법원규칙")}],
           "시행규칙": [{"기본정보": _law("가사 시행규칙", "6", "6", "법무부령")}]}
    return _doc(_law("가사법", "1", "1", "법률"), {"법률": top})


def test_role_is_the_upstream_slot_and_kind_is_the_law_kind(tool):
    FakeClient.doc = _slot_doc()
    out = tool(law_id="1")
    assert out["statement"] == "가사법(법률): 시행령 4(대통령령 1·대법원규칙 3), 시행규칙 1"
    lv = _levels(out)
    assert list(lv) == ["시행령", "시행규칙"]
    assert [i["kind"] for i in lv["시행령"]["items"]] == ["대통령령", "대법원규칙", "대법원규칙", "대법원규칙"]
    assert out["counts_by_kind"]["시행령"] == {"대통령령": 1, "대법원규칙": 3}


def test_시행령_slot_layout_is_the_same_for_a_시행령_input(tool):
    """Real data: asking for the 시행령 or 시행규칙 gives the same slots as asking for the 법률."""
    doc = _basic()
    doc["법령체계도"]["기본정보"] = _law("가나법 시행규칙", "100003", "5003", "고용노동부령")
    FakeClient.doc = doc
    out = tool(law_id="100003")
    assert list(_levels(out))[:2] == ["시행령", "시행령/시행규칙"]
    assert _levels(out)["시행령/시행규칙"]["items"][0]["queried"] is True


def test_mst_is_not_honored_by_upstream(tool):
    out = tool(mst="1")           # fixture answers with the current system (mst 5001)
    assert out["status"] == "ok" and out["requested_mst"] == "1"
    assert any(w.startswith("mst_not_honored") for w in out["warnings"])
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(mst="5001")
    assert "requested_mst" not in out and not any("mst_not_honored" in w for w in out.get("warnings", []))


def test_name_resolution_is_capped_at_five_calls_total(tool):
    # a full first page without the exact name forces retries / 약칭 lookups; never more than 5 requests
    FakeClient.search_rows = [{"현행연혁코드": "현행", "법령일련번호": str(i), "법령명한글": f"다른법{i}", "법령구분명": "법률",
                               "법령ID": str(900 + i), "시행일자": "20260101", "공포일자": "20250101", "공포번호": "1",
                               "제개정구분명": "일부개정", "법령약칭명": ""} for i in range(100)]
    out = tool(law_name="가나법")
    assert out["status"] == "error" and len(FakeClient.calls) <= 5
    assert all(c[1].get("target") != "lsStmd" for c in FakeClient.calls)


def test_call_cap_raises_and_uncaps():
    from lexlink import upstream_count as uc

    @uc.with_logical_counter
    def run():
        uc.set_call_cap(2)
        uc.count_logical_call(); uc.count_logical_call()
        with pytest.raises(uc.CallCapExceeded):
            uc.count_logical_call()
        uc.set_call_cap(None)
        uc.count_logical_call()
        return uc.logical_calls()
    assert run() == 4


def _ords(n):
    return {"조례": [_ord(f"조례 {i}", f"o{i}", str(3000 + i)) for i in range(n)]}


def test_ordinance_levels_default_to_10_and_total_cap(tool):
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
        "행정규칙": {"고시": [_adm(f"고시 {i}", str(i), str(7000 + i), "고시") for i in range(30)]},
        "자치법규": _ords(300)}})
    out = tool(law_id="1")
    lv = _levels(out)
    assert len(lv["자치법규/조례"]["items"]) == 10 and lv["자치법규/조례"]["total"] == 300
    assert len(lv["행정규칙/고시"]["items"]) == 30
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(law_id="1", max_items=200, max_total_items=100)
    lv = _levels(out)
    assert len(lv["행정규칙/고시"]["items"]) == 30            # non-자치법규 levels keep their share
    assert len(lv["자치법규/조례"]["items"]) == 70            # 자치법규 is cut first
    assert out["truncation"]["max_total_items"] == 100 and out["truncation"]["shown_total"] == 100
    assert sum(len(t["items"]) for t in out["tree"]) == 100


def test_counts_note_and_unique_vs_total(tool):
    out = tool(law_name="가나법")
    assert "counts_note" in out
    rules = {"예규": [_adm("같은 예규", "21", "2100000000021", "예규")]}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
        "행정규칙": rules, "시행령": {"기본정보": _law("가 령", "2", "2", "대통령령"), "행정규칙": rules}}})
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(law_id="1")
    assert out["counts"]["행정규칙"] == 1 and sum(t["total"] for t in out["tree"] if "행정규칙" in t["level"]) == 2


def test_no_hierarchy_note_does_not_claim_absence(tool):
    FakeClient.doc = _doc(_law("헌법", "1", "1", "헌법"), "", "")
    out = tool(law_id="1")
    assert out["status"] == "ok" and "하위 법령이 없다는 뜻은 아닙니다" in out["note"]


def test_max_items_none_uses_default(tool):
    assert tool(law_id="100001", max_items=None)["status"] == "ok"


def test_oc_link_never_copied(tool):
    out = tool(law_name="가나법")
    text = json.dumps(out, ensure_ascii=False)
    assert "OC=" not in text and "test&target" not in text and "/DRF/" not in text and "본문상세링크" not in text
    assert all(v["template"].startswith("https://www.law.go.kr/") for v in out["url_templates"].values())


def test_upstream_error_passes_through(tool):
    FakeClient.doc = {"status": "error", "error_code": "UPSTREAM_ERROR", "message": "boom"}
    out = tool(law_id="1")
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR"


@pytest.mark.parametrize("body", ["", "not json", json.dumps({"법령체계도": {"기본정보": {"법령일련번호": "0", "법령ID": "", "법령명": "",
                                                                                "시행일자": "null"}, "관련법령": "", "상하위법": ""}}),
                                  json.dumps({"other": 1})])
def test_empty_or_blank_hierarchy_is_structured_not_found(tool, body):
    FakeClient.doc = body
    out = tool(mst="1")
    assert out["status"] == "error" and out["error_code"] == "NOT_FOUND"


def test_unknown_name_is_law_not_found(tool):
    out = tool(law_name="없는법")
    assert out["status"] == "error" and out.get("reason") == "LAW_NOT_FOUND"
    assert all(c[1].get("target") != "lsStmd" for c in FakeClient.calls)


def test_policy_registered():
    from lexlink.tool_policy import TOOL_POLICIES
    p = TOOL_POLICIES["law_hierarchy"]
    assert p["category"] == "law" and p["upstream_calls"] == 5


def _only_kind_doc(slot_kind, n=3, slot="시행령"):
    top = {"기본정보": _law("가", "1", "1", "법률"),
           slot: [{"기본정보": _law(f"규칙 {i}", str(10 + i), str(10 + i), slot_kind)} for i in range(n)]}
    return _doc(_law("가", "1", "1", "법률"), {"법률": top})


@pytest.mark.parametrize("kind", ["대법원규칙", "국회규칙"])
def test_single_unexpected_kind_in_slot_is_named(tool, kind):
    """민사소송법 (시행령 slot: 대법원규칙 only) / 국회법 (국회규칙 only): the kind must show."""
    FakeClient.doc = _only_kind_doc(kind)
    assert tool(law_id="1")["statement"] == f"가(법률): 시행령 3({kind} 3)"


def test_expected_kinds_stay_unnamed_and_long_lists_are_cut(tool):
    FakeClient.doc = _only_kind_doc("대통령령", 2)
    assert tool(law_id="1")["statement"] == "가(법률): 시행령 2"
    from lexlink.cache import get_cache
    get_cache().invalidate()
    FakeClient.doc = _only_kind_doc("고용노동부령", 2, slot="시행규칙")
    assert tool(law_id="1")["statement"] == "가(법률): 시행규칙 2"
    get_cache().invalidate()
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "시행령": [{"기본정보": _law(f"규칙 {i}", str(10 + i), str(10 + i), k)}
                    for i, k in enumerate(["대통령령", "대법원규칙", "대법원규칙", "국회규칙", "헌법재판소규칙", "선거관리위원회규칙"])]}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": top})
    out = tool(law_id="1")
    assert out["statement"] == "가(법률): 시행령 6(대통령령 1·대법원규칙 2·국회규칙 1·외 2종)"
    assert len(out["counts_by_kind"]["시행령"]) == 5


def test_total_cap_goes_by_layer_not_upstream_order(tool):
    # upstream order puts 시행령 before 시행규칙, but 행정규칙 appears first at the 법률 level; law layers must keep a share
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "행정규칙": {"고시": [_adm(f"고시 {i}", str(i), str(8000 + i), "고시") for i in range(100)]},
           "시행령": {"기본정보": _law("가 령", "2", "2", "대통령령"),
                    "시행규칙": {"기본정보": _law("가 규칙", "3", "3", "법무부령")}}}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": top})
    out = tool(law_id="1", max_items=100, max_total_items=50)
    lv = _levels(out)
    assert len(lv["시행령"]["items"]) == 1 and len(lv["시행령/시행규칙"]["items"]) == 1
    assert len(lv["행정규칙/고시"]["items"]) == 48


def test_truncation_warning_names_the_right_cap_and_shortens_levels(tool):
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "행정규칙": {k: [_adm(f"{k} {i}", f"{k}{i}", str(hash(k) % 1000 * 100 + i), k) for i in range(40)]
                     for k in ("훈령", "예규", "고시", "공고", "기타")}}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": top})
    out = tool(law_id="1", max_items=200, max_total_items=60)
    w = [x for x in out["warnings"] if x.startswith("truncated")][0]
    assert "max_total_items" in w and "외 " in w and w.count("건 중") == 3
    assert out["truncation"]["total_cap_hit"] is True
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(law_id="1", max_items=10)
    w = [x for x in out["warnings"] if x.startswith("truncated")][0]
    assert "max_items를 늘리세요" in w and out["truncation"]["total_cap_hit"] is False


def test_same_name_history_only_id_is_marked(tool):
    FakeClient.search_rows = [
        {"현행연혁코드": "현행", "법령일련번호": "5001", "법령명한글": "가나법", "법령구분명": "법률", "법령ID": "100001",
         "시행일자": "20261210", "공포일자": "20260609", "공포번호": "1", "제개정구분명": "일부개정", "법령약칭명": ""},
        {"현행연혁코드": "연혁", "법령일련번호": "4001", "법령명한글": "가나법", "법령구분명": "법률", "법령ID": "100999",
         "시행일자": "19900101", "공포일자": "19891201", "공포번호": "1", "제개정구분명": "제정", "법령약칭명": ""}]
    out = tool(law_name="가나법")
    assert any("100999(법률, 현행 행 없음(검색 첫 쪽 기준))" in w for w in out["warnings"])


def test_blank_header_not_found_says_current_law_may_have_none(tool):
    FakeClient.doc = _doc({"법령일련번호": "0", "법령ID": "", "법령명": ""}, "", "")
    out = tool(law_id="1")
    assert out["error_code"] == "NOT_FOUND" and any("현행 법령이어도 체계도가 없을 수 있습니다" in h for h in out["hints"])


def _many_령(n, queried_at, kind="대법원규칙"):
    kids = [{"기본정보": _law(f"규칙 {i}", str(100 + i), str(100 + i), kind)} for i in range(n)]
    return kids


def test_queried_law_is_pinned_even_when_it_is_the_40th_of_55(tool):
    """공무원 shape: asking for a 시행령-slot law whose position is past the per-level cap."""
    kids = _many_령(55, 39)
    queried = kids[39]["기본정보"]
    FakeClient.doc = _doc(queried, {"법률": {"기본정보": _law("국가법", "1", "1", "법률"), "시행령": kids}})
    out = tool(mst=queried["법령일련번호"])
    lv = _levels(out)["시행령"]
    assert lv["total"] == 55 and len(lv["items"]) == 30 and lv["omitted"] == 25
    pinned = [i for i in lv["items"] if i.get("queried")]
    assert len(pinned) == 1 and pinned[0]["id"] == queried["법령ID"]
    assert out["truncation"]["shown_total"] == 30
    assert any("queried=true" in w for w in out["warnings"])


def test_queried_law_is_pinned_when_total_cap_leaves_nothing(tool):
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "행정규칙": {"고시": [_adm(f"고시 {i}", str(i), str(8000 + i), "고시") for i in range(20)]},
           "시행령": [{"기본정보": _law(f"령 {i}", str(50 + i), str(50 + i), "대통령령")} for i in range(5)]}
    FakeClient.doc = _doc(_law("령 4", "54", "54", "대통령령"), {"법률": top})
    out = tool(mst="54", max_total_items=3)
    assert [i["id"] for i in _levels(out)["시행령"]["items"] if i.get("queried")] == ["54"]


def test_default_total_cap_is_100(tool):
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": {"기본정보": _law("가", "1", "1", "법률"),
        "행정규칙": {k: [_adm(f"{k} {i}", f"{k}{i}", str(k.__hash__() % 1000 * 100 + i), k) for i in range(30)]
                  for k in ("훈령", "예규", "고시", "공고", "기타")}}})
    out = tool(law_id="1")
    assert out["truncation"]["max_total_items"] == 100 and out["truncation"]["shown_total"] == 100


def test_truncation_levels_listed_largest_omission_first(tool):
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "행정규칙": {"훈령": [_adm(f"훈 {i}", f"h{i}", str(1000 + i), "훈령") for i in range(35)],
                     "고시": [_adm(f"고 {i}", f"g{i}", str(2000 + i), "고시") for i in range(90)]}}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": top})
    out = tool(law_id="1")
    assert [t["level"] for t in out["truncation"]["levels"]] == ["행정규칙/고시", "행정규칙/훈령"]
    assert out["warnings"][0].startswith("truncated: 행정규칙/고시")


def test_multiple_top_laws_warning(tool):
    a = {"기본정보": _law("상위법 A", "1", "1", "법률"), "시행령": {"기본정보": _law("령", "2", "2", "대통령령")}}
    b = {"기본정보": _law("상위법 B", "3", "3", "법률")}
    FakeClient.doc = _doc(_law("령", "2", "2", "대통령령"), {"법률": [a, b]})
    out = tool(law_id="2")
    assert any(w.startswith("multiple_top_laws") for w in out["warnings"])


def test_same_name_laws_dicts_carry_no_new_keys(tool):
    """main parity: the shared resolver dict (also shown by law_as_of) keeps its three keys."""
    FakeClient.search_rows = [
        {"현행연혁코드": "현행", "법령일련번호": "5001", "법령명한글": "가나법", "법령구분명": "법률", "법령ID": "100001",
         "시행일자": "20261210", "공포일자": "20260609", "공포번호": "1", "제개정구분명": "일부개정", "법령약칭명": ""},
        {"현행연혁코드": "연혁", "법령일련번호": "4001", "법령명한글": "가나법", "법령구분명": "법률", "법령ID": "100999",
         "시행일자": "19900101", "공포일자": "19891201", "공포번호": "1", "제개정구분명": "제정", "법령약칭명": ""}]
    server = server_mod.create_server()
    out = server._tool_manager.get_tool("law_as_of").fn(law_name="가나법", as_of="20261215")
    others = out.get("same_name_other_laws") or []
    assert others and all(set(o) == {"law_id", "law_type", "ministry"} for o in others)


def test_level_parent_is_hoisted_only_when_all_items_share_it(tool):
    """4th review: a cut level must not name one parent for items that hang under several."""
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "시행령": [{"기본정보": _law("나 시행령", "2", "2", "대통령령"),
                     "자치법규": {"조례": [_ord(f"나 조례 {i}", f"n{i}", str(100 + i)) for i in range(5)]}},
                    {"기본정보": _law("가 시행령", "3", "3", "대통령령"),
                     "자치법규": {"조례": [_ord("가 조례", "g0", "200")]}}]}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": top})
    out = tool(law_id="1", max_items=3)
    lv = _levels(out)["시행령/자치법규/조례"]
    assert lv["total"] == 6 and len(lv["items"]) == 3 and "parent" not in lv
    assert all(i["parent"] == "나 시행령" for i in lv["items"])      # shown items are all 나's, but 가's exists
    from lexlink.cache import get_cache
    get_cache().invalidate()
    out = tool(law_id="1", max_items=10)      # not cut: still two parents -> per item
    assert "parent" not in _levels(out)["시행령/자치법규/조례"]


def test_level_parent_hoisted_when_single_parent_even_if_cut(tool):
    top = {"기본정보": _law("가", "1", "1", "법률"),
           "시행령": {"기본정보": _law("가 시행령", "2", "2", "대통령령"),
                    "자치법규": {"조례": [_ord(f"조례 {i}", f"o{i}", str(100 + i)) for i in range(8)]}}}
    FakeClient.doc = _doc(_law("가", "1", "1", "법률"), {"법률": top})
    lv = _levels(tool(law_id="1", max_items=3))["시행령/자치법규/조례"]
    assert lv["parent"] == "가 시행령" and all("parent" not in i for i in lv["items"])
