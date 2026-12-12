"""prec_service(check_overruled=True): attaches the prec_status verdict (offline, mocked upstream)."""

import json

import pytest

import lexlink.server as server_mod
from lexlink.cache import get_cache
import test_prec_status as ts

pytestmark = pytest.mark.unit

BODY_94 = {"사건번호": "94므1713", "선고일자": "19950523", "판결유형": "판결", "법원명": "대법원",
           "사건명": "이혼", "판시사항": "x", "판결요지": "y", "판례내용": "본문"}
BODY_92 = {"사건번호": "92다17754", "선고일자": "19920914", "판결유형": "판결", "법원명": "대법원",
           "사건명": "퇴직금", "판시사항": "x", "판결요지": "y", "판례내용": "본문"}


class Fake(ts.FakeClient):
    fail_search = False

    def get(self, endpoint, params, response_type="JSON"):
        if endpoint == "/DRF/lawSearch.do" and Fake.fail_search:
            return {"status": "error", "error_code": "UPSTREAM_ERROR", "message": "timeout", "request_id": "f"}
        if endpoint != "/DRF/lawSearch.do":
            body = {"111970": BODY_94, "1": BODY_92}.get(str(params.get("ID")))
            if body:
                ts.FakeClient.calls.append((endpoint, dict(params)))
                return {"status": "ok", "request_id": "f", "upstream_type": "JSON",
                        "raw_content": json.dumps({"PrecService": body}, ensure_ascii=False)}
        return super().get(endpoint, params, response_type)


@pytest.fixture
def svc(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", Fake)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    Fake.calls = []
    Fake.fail_search = False
    Fake.body_missing = set()
    Fake.garbage = set()
    Fake.totals = {}
    get_cache().invalidate()
    server = server_mod.create_server()
    return lambda **kw: server._tool_manager.get_tool("prec_service").fn(**kw)


def test_default_has_no_check_and_no_extra_calls(svc):
    out = svc(id="111970")
    assert "overruled_check" not in out
    assert [c for c in Fake.calls if c[0] == "/DRF/lawSearch.do"] == []


def test_check_true_overruled(svc):
    plain = svc(id="111970")
    out = svc(id="111970", check_overruled=True)
    oc = out.pop("overruled_check")
    assert out == plain
    assert oc["verdict"] == "overruled_found" and oc["confidence"] == "high"
    c = oc["overruling_cases"][0]
    assert c["case_number"] == "2013므2250" and c["id"] == "187486" and "(변경)" in c["quote"]
    assert oc["upstream_calls"] >= 1 and oc["max_scan"] == 5 and "not_found_in_scan" in oc["note"]
    assert isinstance(oc["partial"], bool)


def test_check_true_not_overruled(svc):
    out = svc(id="1", check_overruled=True)
    oc = out["overruled_check"]
    assert oc["verdict"] == "not_found_in_scan" and oc["overruling_cases"] == []
    assert oc["confidence"] == "low"


def test_upstream_failure_is_unverifiable_and_body_kept(svc):
    Fake.fail_search = True
    out = svc(id="111970", check_overruled=True)
    assert out["status"] == "ok" and out["overruled_check"]["verdict"] == "unverifiable"
    assert out["overruled_check"]["error"]
    assert "판례내용" in json.dumps(out, ensure_ascii=False)


def test_sections_summary_and_paging_first_page_only(svc):
    assert svc(id="111970", sections="summary", check_overruled=True)["overruled_check"]["verdict"] == "overruled_found"
    assert "overruled_check" in svc(id="111970", sections="full", max_chars=1000, check_overruled=True)
    assert "overruled_check" not in svc(id="111970", sections="full", offset=3, max_chars=1000, check_overruled=True)
