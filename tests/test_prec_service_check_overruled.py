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
    assert oc["verdict"] == "overruled_found" and oc["evidence_confidence"] == "high"
    c = oc["overruling_cases"][0]
    assert c["case_number"] == "2013므2250" and c["id"] == "187486" and "(변경)" in c["quote"]
    assert oc["upstream_calls"] >= 1 and oc["max_scan"] == 5 and "not_found_in_scan" in oc["note"]
    assert isinstance(oc["partial"], bool)


def test_check_true_not_overruled(svc):
    out = svc(id="1", check_overruled=True)
    oc = out["overruled_check"]
    assert oc["verdict"] == "not_found_in_scan" and oc["overruling_cases"] == []
    assert oc["evidence_confidence"] is None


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


FORBIDDEN = {"사건명", "사건번호", "선고일자", "법원명", "판시사항", "판결요지", "참조조문", "참조판례", "판례내용",
             "full_chars", "full_body_chars", "full_opinions", "truncated", "truncated_detail", "next_offset",
             "lexlink_toc", "toc_total"}


def _keys(o):
    if isinstance(o, dict):
        for k, v in o.items():
            yield k
            yield from _keys(v)
    elif isinstance(o, list):
        for v in o:
            yield from _keys(v)


def test_no_body_keys_inside_overruled_check(svc):
    for i in ("111970", "1"):
        assert not FORBIDDEN & set(_keys(svc(id=i, check_overruled=True)["overruled_check"]))


def test_same_keys_in_every_outcome(svc, monkeypatch):
    ok = set(svc(id="111970", check_overruled=True)["overruled_check"])
    Fake.fail_search = True
    get_cache().invalidate()
    bad = svc(id="111970", check_overruled=True)["overruled_check"]
    assert set(bad) == ok and bad["partial"] is True and bad["evidence_confidence"] is None
    assert bad["overruling_cases"] == [] and bad["leads"] == [] and bad["searched_scope"] is None
    from lexlink import precedent_status as ps

    def slow(**kw):
        import time
        time.sleep(1)
        return {}
    monkeypatch.setattr(ps, "run_prec_status", slow)
    t = ps.run_overruled_check(get_client=None, oc="x", prec_id="1", time_budget_sec=0.05)
    assert t["verdict"] == "incomplete_search" and t["partial"] is True and set(t) == ok


def test_survives_slim_response(svc, monkeypatch):
    monkeypatch.setenv("SLIM_RESPONSE", "1")
    out = svc(id="111970", check_overruled=True)
    assert out["overruled_check"]["verdict"] == "overruled_found"


def test_worker_sees_context_counter_and_request_oc(svc):
    from lexlink import oc_context, upstream_count
    tok = oc_context.begin_request_oc(None)
    oc_context._request_oc.set("req-oc")
    counter = upstream_count.start_counter()
    seen = []

    class Spy(Fake):
        def get(self, endpoint, params, response_type="JSON"):
            seen.append(oc_context.get_request_oc())
            upstream_count.count_upstream_call()
            return super().get(endpoint, params, response_type)

    import lexlink.server as sm
    sm.LawAPIClient = Spy
    try:
        server = sm.create_server()
        get_cache().invalidate()
        out = server._tool_manager.get_tool("prec_service").fn(id="111970", check_overruled=True)
    finally:
        sm.LawAPIClient = Fake
    n = upstream_count.end_counter(counter)
    oc_context.end_request_oc(tok)
    assert out["overruled_check"]["verdict"] == "overruled_found"
    assert seen and set(seen) == {"req-oc"}
    assert n == len(seen) >= 3


def test_deadline_stops_worker_and_semaphore_limits(monkeypatch):
    from lexlink import precedent_status as ps
    import threading
    started = threading.Event()
    calls = []

    def slow(**kw):
        calls.append(kw["deadline"])
        started.set()
        import time
        while time.monotonic() < kw["deadline"] + 0.05:
            time.sleep(0.01)
        return {"status": "ok"}
    monkeypatch.setattr(ps, "run_prec_status", slow)
    monkeypatch.setattr(ps, "_CHECK_SLOTS", threading.BoundedSemaphore(1))
    t = ps.run_overruled_check(get_client=None, oc="x", prec_id="1", time_budget_sec=0.1)
    assert t["verdict"] == "incomplete_search" and calls
    # slot still held by the lingering worker -> a second check is refused at once
    import time
    t0 = time.monotonic()
    t2 = ps.run_overruled_check(get_client=None, oc="x", prec_id="1", time_budget_sec=5)
    assert t2["verdict"] == "incomplete_search" and time.monotonic() - t0 < 1 and len(calls) == 1


def test_submit_failure_does_not_leak_slots(monkeypatch):
    import concurrent.futures as cf
    import threading
    from lexlink import precedent_status as ps
    slots = threading.BoundedSemaphore(4)
    monkeypatch.setattr(ps, "_CHECK_SLOTS", slots)

    def boom(self, *a, **k):
        raise RuntimeError("can't start new thread")
    monkeypatch.setattr(cf.ThreadPoolExecutor, "submit", boom)
    for _ in range(6):
        r = ps.run_overruled_check(get_client=None, oc="x", prec_id="1", time_budget_sec=1)
        assert r["verdict"] == "unverifiable" and "RuntimeError" in r["error"]
    assert [slots.acquire(blocking=False) for _ in range(4)] == [True] * 4
    assert slots.acquire(blocking=False) is False
