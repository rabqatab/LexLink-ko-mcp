"""#141 through real tools and the real LawAPIClient: the HTTP transport is mocked (httpx.MockTransport), the
answers come from the synthetic fakes of the tools' own test modules, and transient failures (503, empty-body 404)
are injected on chosen requests. Checks that a retry never costs a call its answer (CALL_BUDGET), that it stays
inside each tool's cap or ceiling, and the one-retry-per-call rule. Fake OC only."""

import asyncio
import json

import httpx
import pytest

import lexlink.client as client_mod
import lexlink.server as server_mod
from lexlink.cache import get_cache
from lexlink.client import LawAPIClient
from lexlink.tool_policy import TOOL_POLICIES

import test_annex_as_of as annex_t
import test_article_diff_by_date as diff_t
import test_article_penalties as pen_t
import test_law_as_of as asof_t
import test_as_of_effective_date_diff as staged_t
import test_law_hierarchy as hier_t

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setattr(client_mod, "TRANSIENT_RETRY_BACKOFF_S", 0)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    asyncio.set_event_loop(asyncio.new_event_loop())
    get_cache().invalidate()
    yield
    get_cache().invalidate()


class Wire:
    """A LawAPIClient factory whose HTTP goes to ``fake_get(endpoint, params)`` (a fake's answer dict), with
    ``faults``: [{"match": fn(endpoint, params), "code": 503, "times": 1}] answered instead, in order."""

    def __init__(self, monkeypatch, fake_get, faults=()):
        self.fake_get = fake_get
        self.faults = [dict(f) for f in faults]
        self.sent: list = []
        monkeypatch.setattr(server_mod, "LawAPIClient", self.make)

    def handler(self, request):
        endpoint, params = request.url.path, dict(request.url.params)
        self.sent.append((endpoint, params))
        for f in self.faults:
            if f.get("times", 1) > 0 and f["match"](endpoint, params):
                f["times"] = f.get("times", 1) - 1
                return httpx.Response(f.get("code", 503), text=f.get("body", ""), request=request)
        res = self.fake_get(endpoint, params)
        if res.get("status") == "ok":
            return httpx.Response(200, text=res["raw_content"], request=request)
        if res.get("error_code") == "NOT_FOUND":
            return httpx.Response(200, text="일치하는 법령이 없습니다", request=request)
        return httpx.Response(500, text="fake error", request=request)

    def make(self, *a, **k):
        c = LawAPIClient(base_url="http://law.test")
        c.client = httpx.Client(transport=httpx.MockTransport(self.handler))
        return c

    def count(self, pred):
        return sum(1 for e, p in self.sent if pred(e, p))


def is_lid(e, p):
    return e == "/DRF/lawSearch.do" and bool(p.get("LID"))


def is_service(mst=None):
    return lambda e, p: e == "/DRF/lawService.do" and (mst is None or str(p.get("MST")) == mst)


def tool_of(name):
    server = server_mod.create_server()

    def call(**kw):
        get_cache().invalidate()          # every call reaches the wire
        return server._tool_manager.get_tool(name).fn(**kw)
    return call


# ---------------------------------------------------------------- S1: annex_as_of

def _annex_long_history(monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: annex_t.TODAY)
    old = [annex_t.row(annex_t.LAW, "999001", str(3000 + i), f"{1950 + i // 10}{(i % 10) + 1:02d}01", "19490101")
           for i in range(250)]
    annex_t.Fake.calls, annex_t.Fake.page_size, annex_t.Fake.add_current = [], 100, False
    annex_t.Fake.rows = annex_t.LAW_ROWS + old + annex_t.DEC_ROWS
    annex_t.Fake.bodies = annex_t.law_bodies()
    tgt = old[0]
    annex_t.Fake.bodies[(tgt["법령일련번호"], tgt["시행일자"])] = {"법령": {
        **annex_t.law_body()["법령"], "기본정보": {"법령명_한글": annex_t.LAW, "시행일자": tgt["시행일자"]}}}
    fake = annex_t.Fake()
    return (lambda e, p: fake.get(e, p)), tgt


def test_annex_history_retry_never_takes_the_body_slot(monkeypatch):
    fake_get, tgt = _annex_long_history(monkeypatch)
    w0 = Wire(monkeypatch, fake_get)
    good = tool_of("annex_as_of")(law_name=annex_t.LAW, annex_no=2, as_of=tgt["시행일자"])
    # name 1 + history 3 + body 1 = the cap; the body was read (this synthetic version has no 별표 2)
    assert good.get("reason") == "ANNEX_NOT_FOUND" and len(w0.sent) == 5
    # the first history page answers 503 once: a retry would leave no slot for the body (the review repro gave
    # CALL_BUDGET), so it is not sent and the history failure comes back as it did before #141
    w = Wire(monkeypatch, fake_get, [{"match": is_lid, "code": 503}])
    out = tool_of("annex_as_of")(law_name=annex_t.LAW, annex_no=2, as_of=tgt["시행일자"])
    assert out["status"] == "error" and out.get("reason") != "CALL_BUDGET"
    assert out["error_code"] == "UPSTREAM_ERROR" and w.count(is_lid) == 1


def test_annex_body_retry_is_sent(monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: annex_t.TODAY)
    annex_t.Fake.calls, annex_t.Fake.page_size, annex_t.Fake.add_current = [], 100, False
    annex_t.Fake.rows, annex_t.Fake.bodies = annex_t.LAW_ROWS + annex_t.DEC_ROWS, annex_t.law_bodies()
    fake = annex_t.Fake()
    w = Wire(monkeypatch, lambda e, p: fake.get(e, p), [{"match": is_service(), "code": 404}])
    out = tool_of("annex_as_of")(law_name=annex_t.DEC, annex_no=2, as_of="20260301")
    assert out["status"] == "ok" and w.count(is_service()) == 2          # empty 404, then the body
    assert out["upstream_calls"] <= TOOL_POLICIES["annex_as_of"]["upstream_calls"]


# ---------------------------------------------------------------- S1: article_amendment_diff

def _diff_setup(monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: diff_t.TODAY)
    f = diff_t.FakeClient
    f.rows, f.jo_override, f.lid_order = diff_t.ROWS, {}, None
    f.eflaw_fault = f.law_fault = f.search_fault = None
    f.fault_extra, f.calls = {}, []
    fake = f()
    return lambda e, p: fake.get(e, p)


@pytest.mark.parametrize("match", [is_lid, is_service()])
def test_article_diff_retry_never_turns_into_call_budget(monkeypatch, match):
    fake_get = _diff_setup(monkeypatch)
    Wire(monkeypatch, fake_get)
    kw = dict(law_name=diff_t.NAME, as_of_old="20250601", as_of_new="20261215", article=2)
    good = tool_of("article_amendment_diff")(**kw)
    assert good["status"] == "ok"
    w = Wire(monkeypatch, fake_get, [{"match": match, "code": 503}])
    out = tool_of("article_amendment_diff")(**kw)
    # under its hard cap the steps after a request are not known in advance: no retry, the first error stands
    assert out["status"] == "error" and out["error_code"] == "UPSTREAM_ERROR" and out.get("reason") != "CALL_BUDGET"
    assert w.count(match) == 1


# ---------------------------------------------------------------- S1 + ceiling: article_penalties

def _pen_setup(monkeypatch, abbreviation=False):
    monkeypatch.setattr(server_mod, "_today", lambda: pen_t.TODAY)
    f = pen_t.FakeClient
    f.calls, f.fail_mst, f.crowd, f.lid_total = [], set(), False, 0
    law_row = {**pen_t.LAW_ROW, "법령약칭명": "시험약칭법"} if abbreviation else pen_t.LAW_ROW
    f.rows = [law_row, pen_t.DECREE_ROW, pen_t.NO_DECREE_LAW_ROW]
    f.bodies = {"5001": pen_t.law_body(), "5003": pen_t.law_body(),
                "5002": pen_t.decree_body(pen_t.unit(pen_t.REAL_SHAPE))}
    fake = f()
    from lexlink import resolver as resolver_mod
    monkeypatch.setattr(resolver_mod, "_resolver", resolver_mod.LawNameResolver())

    def fake_get(e, p):
        if e == "/DRF/lawSearch.do" and p.get("target") == "law":   # the 약칭 lookup
            hit = [law_row] if p.get("query") == "시험약칭법" else []
            return {"status": "ok", "raw_content": json.dumps(
                {"LawSearch": {"target": "law", "totalCnt": str(len(hit)), "page": 1, "law": hit}}, ensure_ascii=False)}
        return fake.get(e, p)
    return fake_get


def test_penalties_abbreviation_decree_body_at_logical_five_is_not_retried(monkeypatch):
    fake_get = _pen_setup(monkeypatch, abbreviation=True)
    w = Wire(monkeypatch, fake_get, [{"match": is_service("5002"), "code": 404}])
    out = tool_of("article_penalties")(law_name="시험약칭법", article=14)
    # 3 name searches + law body + 시행령 body = 5 = the ceiling: the 6th (the retry) is not sent
    assert out["status"] == "ok" and out["upstream_calls"] == 5 and len(w.sent) == 5
    assert w.count(is_service("5002")) == 1 and out["fine_schedule"] == []
    assert any("시행령 본문을 읽지 못해" in x for x in out["warnings"])


def test_penalties_decree_body_retry_fits_for_an_official_name(monkeypatch):
    fake_get = _pen_setup(monkeypatch)
    w = Wire(monkeypatch, fake_get, [{"match": is_service("5002"), "code": 503}])
    out = tool_of("article_penalties")(law_name="시험법", article=14)
    assert out["status"] == "ok" and out["fine_schedule"] and w.count(is_service("5002")) == 2
    assert out["upstream_calls"] == 5        # name 1 + body 1 + 시행령 search 1 + body 1 + retry 1


def is_decree_search(e, p):
    return e == "/DRF/lawSearch.do" and (p.get("query") or "").endswith("시행령")


def test_penalties_decree_search_retry_keeps_one_slot_for_the_body(monkeypatch):
    # name 1 + law body 1 + 시행령 search (3rd) fails once: its retry (4th) leaves the 5th for the 시행령 body
    fake_get = _pen_setup(monkeypatch)
    w = Wire(monkeypatch, fake_get, [{"match": is_decree_search, "code": 503}])
    out = tool_of("article_penalties")(law_name="시험법", article=14)
    assert out["status"] == "ok" and out["fine_schedule"] and w.count(is_decree_search) == 2
    assert out["upstream_calls"] == 5


def test_penalties_decree_search_retry_refused_when_the_body_would_not_fit(monkeypatch):
    # the law body is retried (4 logical before the 시행령 search); a 시행령 search retry would be the 5th and leave
    # no room for the body. The per-call allowance is widened to two retries here so that only the reserve decides.
    from lexlink import upstream_count as uc
    fake_get = _pen_setup(monkeypatch)
    w = Wire(monkeypatch, fake_get, [{"match": is_service("5001"), "code": 503},
                                     {"match": is_decree_search, "code": 503}])
    token = uc._retry_scope.set([-1])        # an outer scope with two retries left: the tool keeps it
    try:
        out = tool_of("article_penalties")(law_name="시험법", article=14)
    finally:
        uc._retry_scope.reset(token)
    assert w.count(is_service("5001")) == 2 and w.count(is_decree_search) == 1
    assert out["status"] == "ok" and out["fine_schedule"] == [] and len(w.sent) <= 5


def test_penalties_name_search_retry_is_not_sent(monkeypatch):
    # how many name searches follow is unknown: a retry there could cost the body (manual CALL_BUDGET)
    fake_get = _pen_setup(monkeypatch, abbreviation=True)
    first = {"match": lambda e, p: e == "/DRF/lawSearch.do" and p.get("query") == "시험약칭법"
             and p.get("target") == "eflaw", "code": 503}
    w = Wire(monkeypatch, fake_get, [first])
    out = tool_of("article_penalties")(law_name="시험약칭법", article=14)
    assert out["status"] == "error" and out.get("reason") != "CALL_BUDGET" and len(w.sent) == 1


def test_penalties_as_of_history_retry_is_not_sent_but_the_body_retry_is(monkeypatch):
    fake_get = _pen_setup(monkeypatch)
    w = Wire(monkeypatch, fake_get, [{"match": is_lid, "code": 503}])
    out = tool_of("article_penalties")(law_name="시험법", article=14, as_of="20260301")
    assert out["status"] == "error" and out.get("reason") != "CALL_BUDGET" and w.count(is_lid) == 1
    w = Wire(monkeypatch, fake_get, [{"match": is_service("5001"), "code": 503}])
    out = tool_of("article_penalties")(law_name="시험법", article=14, as_of="20260301")
    assert out["status"] == "ok" and w.count(is_service("5001")) == 2
    assert out["upstream_calls"] <= TOOL_POLICIES["article_penalties"]["upstream_calls"]


# ---------------------------------------------------------------- ceilings: law_hierarchy, law_as_of

def _hier_setup():
    f = hier_t.FakeClient
    f.calls, f.doc, f.search_rows = [], hier_t._basic(), None
    fake = f()
    return lambda e, p: fake.get(e, p)


@pytest.mark.parametrize("ceiling, retried", [(5, True), (2, False)])
def test_law_hierarchy_retry_within_its_ceiling(monkeypatch, ceiling, retried):
    # name search 1 + lsStmd 1; the lsStmd retry is the 3rd request: within 5, not within 2
    monkeypatch.setitem(TOOL_POLICIES["law_hierarchy"], "upstream_calls", ceiling)
    is_stmd = lambda e, p: p.get("target") == "lsStmd"    # noqa: E731
    w = Wire(monkeypatch, _hier_setup(), [{"match": is_stmd, "code": 503}])
    out = tool_of("law_hierarchy")(law_name="가나법")
    assert w.count(is_stmd) == (2 if retried else 1)
    assert (out["status"] == "ok") is retried


def _asof_setup(monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: asof_t.TODAY)
    f = asof_t.FakeClient
    f.calls, f.fail = [], {}
    fake = f()
    return lambda e, p: fake.get(e, p)


def _staged_setup(monkeypatch):
    monkeypatch.setattr(server_mod, "_today", lambda: staged_t.TODAY)
    staged_t.FakeClient.calls, staged_t.FakeClient.fail_full = [], {}
    fake = staged_t.FakeClient()
    return lambda e, p: fake.get(e, p)


def _logical_peak(monkeypatch):
    """Highest logical request count seen at any HTTP request of the call."""
    from lexlink import upstream_count as uc
    peak = [0]
    real = LawAPIClient._get

    def spy(self, url, **kw):
        peak[0] = max(peak[0], uc.logical_calls() or 0)
        return real(self, url, **kw)
    monkeypatch.setattr(LawAPIClient, "_get", spy)
    return peak


def later_body(ef):
    return lambda e, p: e == "/DRF/lawService.do" and not p.get("JO") and p.get("efYd") == ef


def test_law_as_of_point_mode_never_passes_its_ceiling(monkeypatch):
    # review M1: 다단계법 plans every body the ceiling leaves (search + history + body + 5 later bodies = 8); a
    # transient failure on the first later body is not retried, since the bodies after it fill the ceiling
    budget = TOOL_POLICIES["law_as_of"]["upstream_calls"]
    w = Wire(monkeypatch, _staged_setup(monkeypatch), [{"match": later_body(staged_t.LATER720[0]), "code": 503}])
    peak = _logical_peak(monkeypatch)
    out = tool_of("law_as_of")(law_name="다단계법", as_of=staged_t.TODAY, article=1)
    assert out["status"] == "ok" and len(w.sent) == budget and peak[0] <= budget
    assert w.count(later_body(staged_t.LATER720[0])) == 1
    diff = out["partial_effect"]["effective_date_diff"]
    assert any(e["date"] == staged_t.LATER720[0] for e in diff["errors"])


def test_law_as_of_reserve_counts_the_current_version_comparison(monkeypatch):
    # 오단계법: MST 750 in force from 2020 with 4 later 시행일s and a later current MST 751, so the current-version
    # comparison is due after the loop: search + history + body (3) + 4 later bodies + comparison = 8, full.
    # A failure on the first later body: its retry would be the 5th request with 3 bodies and the comparison still to
    # come (9). Without the comparison's slot in the reserve the retry would be sent and the call would reach 9.
    later = ("20210101", "20220101", "20230101", "20240101")
    rows = [staged_t._row("750", ef, lid="007005", name="오단계법") for ef in ("20200101",) + later]
    rows.append(staged_t._row("751", "20250101", status="현행", pub="20241201", pubno="300", lid="007005", name="오단계법"))
    bodies = {("750", ef): {1: "제1조 a"} for ef in ("20200101",) + later}
    bodies[("751", "20250101")] = {1: "제1조 b <개정 2024.12.1>"}
    monkeypatch.setattr(staged_t, "ROWS", staged_t.ROWS + rows)
    monkeypatch.setattr(staged_t, "BODIES", {**staged_t.BODIES, **bodies})
    budget = TOOL_POLICIES["law_as_of"]["upstream_calls"]
    fake_get = _staged_setup(monkeypatch)
    w0 = Wire(monkeypatch, fake_get)
    out = tool_of("law_as_of")(law_name="오단계법", as_of="20200601", article=1)
    assert out["comparison"]["is_current_version"] is False and len(w0.sent) == budget        # full without faults
    assert out["partial_effect"]["effective_date_diff"]["compared_dates"] == list(later)
    w = Wire(monkeypatch, fake_get, [{"match": later_body(later[0]), "code": 503}])
    peak = _logical_peak(monkeypatch)
    out = tool_of("law_as_of")(law_name="오단계법", as_of="20200601", article=1)
    assert out["status"] == "ok" and w.count(later_body(later[0])) == 1
    assert len(w.sent) <= budget and peak[0] <= budget


def test_law_as_of_later_body_retry_fits_when_there_is_room(monkeypatch):
    # 한단계법: search + history + body + one later body = 4; that body's retry (the 5th) is within the ceiling
    w = Wire(monkeypatch, _staged_setup(monkeypatch), [{"match": later_body(staged_t.D1), "code": 404}])
    out = tool_of("law_as_of")(law_name="한단계법", as_of=staged_t.TODAY, article=1)
    assert out["status"] == "ok" and w.count(later_body(staged_t.D1)) == 2
    assert out["partial_effect"]["effective_date_diff"]["compared_dates"] == [staged_t.D1]


@pytest.mark.parametrize("ceiling, retried", [(5, True), (4, False)])
def test_law_as_of_retry_within_its_ceiling(monkeypatch, ceiling, retried):
    # 한단계법 with the declared calls set to 5 / 4: the later body's retry would be the 5th logical request
    monkeypatch.setitem(TOOL_POLICIES["law_as_of"], "upstream_calls", ceiling)   # read when the server is built
    w = Wire(monkeypatch, _staged_setup(monkeypatch), [{"match": later_body(staged_t.D1), "code": 503}])
    out = tool_of("law_as_of")(law_name="한단계법", as_of=staged_t.TODAY, article=1)
    assert out["status"] == "ok" and w.count(later_body(staged_t.D1)) == (2 if retried else 1)
    assert (out["partial_effect"]["effective_date_diff"]["compared_dates"] == [staged_t.D1]) is retried


def test_law_as_of_history_retry_is_not_sent(monkeypatch):
    # what follows the history is not counted in advance: no retry there, the history failure stands
    w = Wire(monkeypatch, _asof_setup(monkeypatch), [{"match": is_lid, "code": 503}])
    out = tool_of("law_as_of")(law_name=asof_t.T, as_of="20160101")
    assert out["status"] == "error" and w.count(is_lid) == 1


def test_law_as_of_period_mode_gets_one_retry_per_call(monkeypatch):
    # no ceiling in the period mode: one retry for the whole call (declared upstream_calls + 1 at worst)
    is_search = lambda e, p: e == "/DRF/lawSearch.do" and not p.get("LID")    # noqa: E731
    w = Wire(monkeypatch, _asof_setup(monkeypatch),
             [{"match": is_search, "code": 503}, {"match": is_lid, "code": 503}])
    out = tool_of("law_as_of")(law_name=asof_t.T, as_of="20100101", as_of_end="20201231", article=1)
    assert w.count(is_search) == 2 and w.count(is_lid) == 1       # the first failure retried, the second not
    assert out["status"] == "error"
