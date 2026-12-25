"""#150: a broken connection to law.go.kr (RemoteProtocolError, ConnectError, ReadError, ...) is an upstream failure:
UPSTREAM_ERROR with ``transport_error`` (no ``upstream_status``), retried once under the #141 rules, never cached,
OC never in the message or the log. Fault injection through httpx.MockTransport; fake OC only."""

import json
import logging
import time

import httpx
import pytest

import lexlink.client as client_mod
from lexlink import upstream_count as uc
from lexlink.cache import get_cache
from lexlink.citation_verdicts import _unverifiable, unverifiable_reason
from lexlink.client import LawAPIClient
from lexlink.errors import ErrorCode, failure_guidance

from test_transient_retry import (FAKE_OC, PARAMS, SERVICE, _empty_search, _under_cap, counted, make_client,
                                  make_tool, ok, resp, timeout)


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(client_mod, "TRANSIENT_RETRY_BACKOFF_S", 0)
    monkeypatch.setenv("OC", FAKE_OC)
    get_cache().invalidate()
    yield
    get_cache().invalidate()


def raises(cls, text="Server disconnected without sending a response."):
    def handler(req):
        raise cls(text, request=req)
    return handler


def disconnect(req):
    raise httpx.RemoteProtocolError("Server disconnected without sending a response.", request=req)


def refused(req):
    # httpx error text can carry the request URL (with OC): it must be redacted
    raise httpx.ConnectError(f"connection refused to {req.url}", request=req)


TRANSPORT = [httpx.RemoteProtocolError, httpx.ConnectError, httpx.ReadError, httpx.WriteError,
             httpx.CloseError, httpx.ProxyError]


# ---------------------------------------------------------------- classification

@pytest.mark.unit
@pytest.mark.parametrize("cls", TRANSPORT, ids=lambda c: c.__name__)
def test_transport_errors_are_upstream_errors(cls):
    c, calls = make_client([raises(cls)])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR"
    assert out["transport_error"] == cls.__name__ and "upstream_status" not in out
    assert cls.__name__ in out["message"] and out["request_id"]
    assert any("Retry" in h for h in out["hints"])
    assert not any("internal" in h.lower() for h in out["hints"])
    assert len(calls) == 2                               # one retry


@pytest.mark.unit
@pytest.mark.parametrize("cls", [httpx.LocalProtocolError, httpx.UnsupportedProtocol], ids=lambda c: c.__name__)
def test_errors_of_a_request_lexlink_built_stay_internal(cls):
    c, calls = make_client([raises(cls, "bad request"), ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["error_code"] == "INTERNAL_ERROR" and "transport_error" not in out and len(calls) == 1


@pytest.mark.unit
def test_a_code_bug_stays_internal():
    c, calls = make_client([lambda req: (_ for _ in ()).throw(KeyError("oops")), ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["error_code"] == "INTERNAL_ERROR" and len(calls) == 1


@pytest.mark.unit
def test_timeout_is_still_timeout_and_not_retried():
    c, calls = make_client([timeout, ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["error_code"] == "TIMEOUT" and "transport_error" not in out and len(calls) == 1


@pytest.mark.unit
def test_oc_is_not_in_the_message_or_the_log(caplog):
    c, _ = make_client([refused])
    with caplog.at_level(logging.DEBUG):
        out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["transport_error"] == "ConnectError"
    assert FAKE_OC not in json.dumps(out, ensure_ascii=False)
    logged = "\n".join(r.getMessage() for r in caplog.records)
    assert FAKE_OC not in logged and "ConnectError" in logged
    assert not any(r.exc_info for r in caplog.records)
    errors = [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert len(errors) == 1                              # the failure is logged once, as an error


# ---------------------------------------------------------------- the #141 retry, same rules

@pytest.mark.unit
@pytest.mark.parametrize("first", [disconnect, refused])
def test_retry_mends_a_broken_connection(first):
    c, calls = make_client([first, ok])
    out, n = counted(lambda: c.get(SERVICE, dict(PARAMS), "JSON"))
    assert out["status"] == "ok" and "시험법" in out["raw_content"]
    assert len(calls) == 2 and n == 2


@pytest.mark.unit
@pytest.mark.parametrize("second", [refused, timeout, resp(503, "x"), resp(404)],
                         ids=["connect", "timeout", "503", "empty404"])
def test_a_failed_retry_gives_the_first_error(second):
    c, calls = make_client([disconnect, second, ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 2
    assert out["error_code"] == "UPSTREAM_ERROR" and out["transport_error"] == "RemoteProtocolError"
    assert "upstream_status" not in out


@pytest.mark.unit
def test_a_retry_with_a_real_http_error_reports_that_answer():
    c, calls = make_client([disconnect, resp(400, "bad"), ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert len(calls) == 2 and out["upstream_status"] == 400 and "transport_error" not in out


@pytest.mark.unit
@pytest.mark.parametrize("kw", [{"cap": 5, "reserve": 0}, {"ceiling": 5, "reserve": 0}])
def test_retry_fits_at_the_cap_boundary(kw):
    c, calls = make_client([disconnect, ok])
    out, logical = _under_cap(lambda: c.get(SERVICE, dict(PARAMS), "JSON"), used=4, **kw)
    assert out["status"] == "ok" and len(calls) == 2 and logical == 5


@pytest.mark.unit
@pytest.mark.parametrize("kw", [
    {"cap": 5, "used": 5, "reserve": 0}, {"ceiling": 5, "used": 5},
    {"cap": 5, "used": 1}, {"cap": 5, "used": 3, "reserve": 2}, {"ceiling": 5, "used": 1, "reserve": None},
])
def test_no_retry_without_room(kw):
    c, calls = make_client([disconnect, ok])
    out, logical = _under_cap(lambda: c.get(SERVICE, dict(PARAMS), "JSON"), **kw)
    assert len(calls) == 1 and logical == kw["used"]
    assert out["error_code"] == "UPSTREAM_ERROR" and out["transport_error"] == "RemoteProtocolError"


@pytest.mark.unit
def test_no_retry_when_the_context_deadline_is_too_close():
    c, calls = make_client([disconnect, ok])
    token = uc.set_deadline(time.monotonic() + 0.5)
    try:
        out = c.get(SERVICE, dict(PARAMS), "JSON")
    finally:
        uc.reset_deadline(token)
    assert len(calls) == 1 and out["transport_error"] == "RemoteProtocolError"


@pytest.mark.unit
def test_one_retry_per_tool_call_shared_with_http_failures():
    from lexlink._helpers import handle_tool_error
    c, calls = make_client([resp(503, "x"), ok, disconnect, ok])

    @handle_tool_error
    def tool_call():
        return [c.get(SERVICE, dict(PARAMS), "JSON") for _ in range(2)]

    first, second = tool_call()
    assert first["status"] == "ok" and second["transport_error"] == "RemoteProtocolError" and len(calls) == 3


# ---------------------------------------------------------------- through tools and downstream consumers

@pytest.mark.unit
def test_failed_retry_is_not_cached(monkeypatch):
    tool, calls = make_tool(monkeypatch, [disconnect, disconnect, ok])
    first = tool(mst="5001", ef_yd="20260101", sections="full")
    assert first["error_code"] == "UPSTREAM_ERROR" and first["transport_error"] == "RemoteProtocolError"
    assert len(calls) == 2
    assert tool(mst="5001", ef_yd="20260101", sections="full")["status"] == "ok" and len(calls) == 3
    assert tool(mst="5001", ef_yd="20260101", sections="full")["status"] == "ok" and len(calls) == 3


@pytest.mark.unit
def test_recovered_answer_is_cached(monkeypatch):
    tool, calls = make_tool(monkeypatch, [disconnect, ok])
    assert tool(mst="5001", ef_yd="20260101", sections="full")["status"] == "ok" and len(calls) == 2
    assert tool(mst="5001", ef_yd="20260101", sections="full")["status"] == "ok" and len(calls) == 2


@pytest.mark.unit
def test_prec_status_reports_an_upstream_failure_not_an_internal_one():
    from lexlink.precedent_status import run_prec_status
    c, calls = make_client([disconnect])
    out, physical = counted(lambda: run_prec_status(get_client=lambda: c, oc=FAKE_OC, case_number="2099다12345",
                                                    prec_id=None))
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR"
    assert "변경 없음" in out["message"] and "overruling_status" not in out
    assert FAKE_OC not in json.dumps(out, ensure_ascii=False)
    assert physical == len(calls)


@pytest.mark.unit
def test_prec_status_upstream_calls_include_the_transport_retry():
    from lexlink.precedent_status import run_prec_status
    c, calls = make_client([disconnect, _empty_search("PrecSearch", "prec")])
    out, physical = counted(lambda: run_prec_status(get_client=lambda: c, oc=FAKE_OC, case_number="2099다12345",
                                                    prec_id=None))
    assert len(calls) >= 2 and out["upstream_calls"] == len(calls) == physical


@pytest.mark.unit
def test_constitutional_check_reports_an_upstream_failure():
    from lexlink.constitutional import run_constitutional_check
    c, calls = make_client([disconnect])
    out = run_constitutional_check(get_client=lambda: c, oc=FAKE_OC, law_name="시험법", article=1, official=True)
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR"
    assert FAKE_OC not in json.dumps(out, ensure_ascii=False)


@pytest.mark.unit
def test_failure_guidance_gives_retry_hints():
    c, _ = make_client([disconnect])
    failed = c.get(SERVICE, dict(PARAMS), "JSON")
    hints, extra = failure_guidance(failed, failed["error_code"], "SUBSCRIBE", ["RETRY"], ["FALLBACK"])
    assert hints == ["RETRY"] and "transport_error" not in extra


@pytest.mark.unit
def test_citation_verdicts_reason_is_upstream_error():
    c, _ = make_client([disconnect])
    failed = c.get(SERVICE, dict(PARAMS), "JSON")
    assert unverifiable_reason(failed) == "upstream_error"
    assert unverifiable_reason({"status": "error", "error_code": "UPSTREAM_ERROR",
                                "failed_sources": [{"error_code": failed["error_code"]}]}) == "upstream_error"
    u = _unverifiable("upstream_error", failed)
    assert u == {"reason": "upstream_error", "error_code": ErrorCode.UPSTREAM_ERROR}


# ---------------------------------------------------------------- review follow-ups

@pytest.mark.unit
@pytest.mark.parametrize("cls", [httpx.DecodingError, httpx.TooManyRedirects], ids=lambda c: c.__name__)
def test_unreadable_answers_are_upstream_errors_without_retry(cls):
    def bad(req):
        raise cls(f"bad answer for {req.url}", request=req)
    c, calls = make_client([bad, ok])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["error_code"] == "UPSTREAM_ERROR" and out["transport_error"] == cls.__name__
    assert "upstream_status" not in out and len(calls) == 1
    assert FAKE_OC not in json.dumps(out, ensure_ascii=False)


@pytest.mark.unit
def test_proxy_error_hints_do_not_blame_law_go_kr():
    c, _ = make_client([raises(httpx.ProxyError, "proxy refused")])
    out = c.get(SERVICE, dict(PARAMS), "JSON")
    assert out["error_code"] == "UPSTREAM_ERROR" and out["transport_error"] == "ProxyError"
    assert not any("law.go.kr closed" in h for h in out["hints"])


@pytest.mark.unit
def test_pre_pause_deadline_check_skips_the_pause_and_the_retry(monkeypatch):
    monkeypatch.setattr(client_mod, "TRANSIENT_RETRY_BACKOFF_S", 0.7)
    slept = []
    monkeypatch.setattr(client_mod.time, "sleep", lambda s: slept.append(s))
    c, calls = make_client([disconnect, ok])
    token = uc.set_deadline(time.monotonic() + 1.5)     # fails the check before the pause, passes the one after
    try:
        out = c.get(SERVICE, dict(PARAMS), "JSON")
    finally:
        uc.reset_deadline(token)
    assert slept == [] and len(calls) == 1 and out["transport_error"] == "RemoteProtocolError"


@pytest.mark.unit
def test_check_overruled_sends_nothing_after_its_time_budget(monkeypatch):
    """The scan worker's budget is the context deadline too, so no retry is sent after the tool returned."""
    from lexlink.precedent_status import _run_overruled_check
    monkeypatch.setattr(client_mod, "TRANSIENT_RETRY_BACKOFF_S", 0.7)
    t0 = time.monotonic()
    sent = []

    def handler(req):
        sent.append(time.monotonic() - t0)
        if len(sent) == 1:
            time.sleep(0.6)
            raise httpx.RemoteProtocolError("Server disconnected", request=req)
        return httpx.Response(200, json={"PrecService": {}}, request=req)

    c = LawAPIClient(base_url="http://law.test")
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    budget = 1.0
    _run_overruled_check(get_client=lambda: c, oc=FAKE_OC, prec_id="1", time_budget_sec=budget)
    time.sleep(1.2)                                      # a retry after the pause would have been sent by now
    assert len(sent) == 1 and all(t < budget for t in sent), sent


def _slow_client(seconds):
    def handler(req):
        time.sleep(seconds)
        return httpx.Response(200, json={"PrecService": {}}, request=req)
    c = LawAPIClient(base_url="http://law.test")
    c.client = httpx.Client(transport=httpx.MockTransport(handler))
    return c


@pytest.mark.unit
def test_a_request_cut_by_the_scan_budget_is_a_spent_budget_not_an_upstream_failure():
    """Deterministic: the context deadline is the scan budget, so the client's context TIMEOUT is DeadlineExceeded."""
    from lexlink.precedent_status import DeadlineExceeded, run_prec_status
    c = _slow_client(1.0)
    deadline = time.monotonic() + 0.3
    token = uc.set_deadline(deadline)
    try:
        with pytest.raises(DeadlineExceeded):
            run_prec_status(get_client=lambda: c, oc=FAKE_OC, case_number=None, prec_id="1", deadline=deadline)
    finally:
        uc.reset_deadline(token)


@pytest.mark.unit
def test_an_earlier_outer_deadline_keeps_the_timeout_error():
    """Prior behaviour kept: a TIMEOUT from a caller's earlier deadline (not this scan's budget) is an error."""
    from lexlink.precedent_status import run_prec_status
    c = _slow_client(1.0)
    token = uc.set_deadline(time.monotonic() + 0.2)
    try:
        out = run_prec_status(get_client=lambda: c, oc=FAKE_OC, case_number=None, prec_id="1",
                              deadline=time.monotonic() + 30)
    finally:
        uc.reset_deadline(token)
    assert out["status"] == "error" and out["error_code"] == "TIMEOUT"


@pytest.mark.unit
def test_check_overruled_on_a_slow_upstream_is_always_incomplete_search():
    from lexlink.precedent_status import _run_overruled_check
    for _ in range(5):
        out = _run_overruled_check(get_client=lambda: _slow_client(1.0), oc=FAKE_OC, prec_id="1",
                                   time_budget_sec=0.3)
        assert out["verdict"] == "incomplete_search", out
