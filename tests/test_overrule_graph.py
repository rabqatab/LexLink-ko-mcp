"""LEXLINK_OVERRULE_GRAPH (#98): the local overruling dataset as a secondary, draft-only evidence source.

Synthetic JSONL only (tmp_path); the upstream is the same fake used by the prec_status tests."""

import json
import logging
import os

import pytest

import lexlink.server as server_mod
from lexlink import citation_verdicts as cv
from lexlink import overrule_graph as og
from lexlink import precedent_status as ps
from lexlink.cache import get_cache
import test_prec_status as ts
import test_prec_service_check_overruled as tsvc

pytestmark = pytest.mark.unit

TODAY = "20261213"


def edge(overruled="94므1713", status="verified", scope="full", quote="변경한다", ver="syn-1", **over):
    e = {"overruling": {"case_no": "2013므2250", "decided_on": "2014-07-16", "en_banc": True, "court": "대법원"},
         "overruled": {"case_no": overruled, "case_no_raw": overruled, "case_no_list": [overruled]},
         "scope": scope, "quote": quote, "sources": [{"kind": "synthetic", "ref": "x", "checked_on": "2026-12-13"}],
         "dataset_version": ver, "status": status, "unknown_field": 1}
    e.update(over)
    return e


def write(path, *edges, raw_lines=()):
    path.write_text("\n".join([json.dumps(e, ensure_ascii=False) for e in edges] + list(raw_lines)) + "\n",
                    encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.delenv(og.ENV_VAR, raising=False)
    monkeypatch.delenv(og.BLOCK_ENV_VAR, raising=False)
    og._GRAPH.__init__()   # new loader state per test
    yield


KEY = (1994, "므", 1713)


# ---- loader ------------------------------------------------------------------------------------

def test_unset_disabled(monkeypatch):
    assert og.dataset_check([KEY], None) is None and not og.enabled()


def test_missing_file_warns_once_and_behaves_as_unset(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv(og.ENV_VAR, str(tmp_path / "nope.jsonl"))
    with caplog.at_level(logging.WARNING):
        assert og.dataset_check([KEY], None) is None
        assert og.dataset_check([KEY], None) is None
    assert len([r for r in caplog.records if og.ENV_VAR in r.getMessage()]) == 1


def test_corrupt_file_binary_and_all_bad_lines(monkeypatch, tmp_path, caplog):
    p = tmp_path / "g.jsonl"
    p.write_bytes(b"\xff\xfe\x00garbage")
    monkeypatch.setenv(og.ENV_VAR, str(p))
    assert og.dataset_check([KEY], None) is None
    p.write_text("not json\n{}\n[1]\n", encoding="utf-8")
    assert og.dataset_check([KEY], None) is None


def test_bad_lines_skipped_good_kept(monkeypatch, tmp_path, caplog):
    p = write(tmp_path / "g.jsonl", edge(), raw_lines=["{broken", json.dumps({"overruled": {}}),
                                                       json.dumps(edge(status="weird"))])
    monkeypatch.setenv(og.ENV_VAR, str(p))
    with caplog.at_level(logging.WARNING):
        ds = og.dataset_check([KEY], None)
    assert ds["status"] == "dataset_only" and len(ds["edges"]) == 1
    assert any("skipped 3" in r.getMessage() for r in caplog.records)


def test_empty_valid_file_is_enabled(monkeypatch, tmp_path):
    p = tmp_path / "g.jsonl"
    p.write_text("", encoding="utf-8")
    monkeypatch.setenv(og.ENV_VAR, str(p))
    assert og.dataset_check([KEY], None)["status"] == "not_in_dataset"


def test_joined_numbers_and_year_forms(monkeypatch, tmp_path):
    e = edge()
    e["overruled"] = {"case_no_raw": "94므1713, 1720", "case_no_list": ["94므1713", "1994므1720"]}
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    for k in ((1994, "므", 1713), (1994, "므", 1720)):
        assert og.dataset_check([k], None)["status"] == "dataset_only"
    assert og.dataset_check([(1994, "므", 1721)], None)["status"] == "not_in_dataset"


@pytest.mark.parametrize("scope,expect", [("full", "full"), ("to_extent_inconsistent", "to_extent_inconsistent"),
                                          ("partial", "partial"), ("unknown", "unknown"), ("bogus", "unknown"), (None, "unknown")])
def test_scope_values(monkeypatch, tmp_path, scope, expect):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(scope=scope))))
    assert og.dataset_check([KEY], None)["edges"][0]["scope"] == expect


def test_edge_is_compact_and_quote_truncated(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(quote="가" * 900))))
    ds = og.dataset_check([KEY], None)
    e = ds["edges"][0]
    assert len(e["quote"]) == og.QUOTE_MAX + 1 and e["quote"].endswith("…")
    assert set(e) == {"overruling", "scope", "quote", "quote_span", "status", "grade", "grade_reason", "edge_id", "method", "paths",
                      "tags", "sources", "dataset_version"}   # "manual" only on a line that has one
    assert ds["blocked_edges"] is None   # no block list set
    assert e["grade"] == "verified" and e["grade_reason"] == "both_paths" and e["edge_id"] is None and e["method"] is None and e["paths"] == e["tags"] == []
    assert e["overruling"] == {"case_no": "2013므2250", "decided_on": "2014-07-16", "en_banc": True}
    assert ds["dataset_version"] == "syn-1" and "미검수" in ds["note"] and "AI 추출" in ds["note"]


@pytest.mark.parametrize("statuses,live,expect", [
    (["verified"], ps.OVERRULED_FOUND, "agrees"),
    (["verified"], ps.NONE_FOUND, "dataset_only"),
    (["verified"], ps.INCOMPLETE, "dataset_only"),
    (["verified"], ps.POSSIBLE, "dataset_only"),
    (["verified"], ps.CASE_NOT_FOUND, "dataset_only"),
    (["verified"], None, "dataset_only"),
    ([], ps.OVERRULED_FOUND, "live_only"),
    ([], ps.NONE_FOUND, "not_in_dataset"),
    (["single_source"], ps.OVERRULED_FOUND, "live_only"),      # info only: not counted as agreement
    (["single_source"], ps.NONE_FOUND, "dataset_needs_check"),   # #132: 확인 필요, was not_in_dataset
    (["conflict"], ps.NONE_FOUND, "conflict_in_dataset"),
    (["conflict"], ps.OVERRULED_FOUND, "conflict_in_dataset"),
    (["verified", "conflict"], ps.OVERRULED_FOUND, "agrees"),          # verified decides; conflict only flags
    (["verified", "conflict"], ps.NONE_FOUND, "dataset_only"),
])
def test_status_matrix(monkeypatch, tmp_path, statuses, live, expect):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *[edge(status=s) for s in statuses])))
    ds = og.dataset_check([KEY], live)
    assert ds["status"] == expect and len(ds["edges"]) == len(statuses)


def test_mtime_reload(monkeypatch, tmp_path):
    p = write(tmp_path / "g.jsonl", edge(status="single_source"))
    monkeypatch.setenv(og.ENV_VAR, str(p))
    assert og.dataset_check([KEY], None)["status"] == "dataset_needs_check"
    write(p, edge(status="verified"), edge(overruled="99다1", status="verified"))
    os.utime(p, ns=(1, 2_000_000_000_000_000_000))
    assert og.dataset_check([KEY], None)["status"] == "dataset_only"
    p.unlink()
    assert og.dataset_check([KEY], None) is None          # vanished: back to "no dataset"


# ---- prec_status / prec_service --------------------------------------------------------------------

@pytest.fixture
def status(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", tsvc.Fake)
    monkeypatch.setenv("OC", "test")
    monkeypatch.delenv("SLIM_RESPONSE", raising=False)
    ts.FakeClient.calls, tsvc.Fake.fail_search = [], False
    tsvc.Fake.body_missing, tsvc.Fake.garbage, tsvc.Fake.totals = set(), set(), {}
    get_cache().invalidate()
    server = server_mod.create_server()
    return (lambda **kw: server._tool_manager.get_tool("prec_status").fn(**kw),
            lambda **kw: server._tool_manager.get_tool("prec_service").fn(**kw))


def test_unset_responses_identical_and_no_new_key(monkeypatch, tmp_path, status):
    st, svc = status
    a = st(case_number="94므1713")
    get_cache().invalidate()
    b = svc(id="111970", check_overruled=True)
    assert "dataset_check" not in a and "dataset_check" not in json.dumps(b)
    # a missing/corrupt path behaves exactly like unset (same bytes, same upstream call count)
    monkeypatch.setenv(og.ENV_VAR, str(tmp_path / "missing.jsonl"))
    get_cache().invalidate()
    a2 = st(case_number="94므1713")
    get_cache().invalidate()
    b2 = svc(id="111970", check_overruled=True)
    assert json.dumps(a, ensure_ascii=False, sort_keys=True) == json.dumps(a2, ensure_ascii=False, sort_keys=True)
    assert json.dumps(b, ensure_ascii=False, sort_keys=True) == json.dumps(b2, ensure_ascii=False, sort_keys=True)


def test_prec_status_and_service_with_dataset(monkeypatch, tmp_path, status):
    st, svc = status
    base = st(case_number="94므1713")
    get_cache().invalidate()
    base_svc = svc(id="111970", check_overruled=True)
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge())))
    get_cache().invalidate()
    n0 = len(ts.FakeClient.calls)
    out = st(case_number="94므1713")
    n_status = len(ts.FakeClient.calls) - n0
    ds = out.pop("dataset_check")
    assert out == base and ds["status"] == "agrees"          # nothing else changed, incl. upstream_calls
    get_cache().invalidate()
    s = svc(id="111970", check_overruled=True)
    assert s["overruled_check"].pop("dataset_check")["status"] == "agrees"
    assert s == base_svc
    # dataset-only: the live scan finds nothing for a case the dataset says is overruled
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(overruled="92다17754"))))
    get_cache().invalidate()
    out2 = st(case_number="92다17754")
    assert out2["overruling_status"] != ps.OVERRULED_FOUND and out2["dataset_check"]["status"] == "dataset_only"
    # upstream_calls are the live scan's, unchanged by the dataset
    assert n_status > 0


def test_service_shell_still_gets_dataset_check(monkeypatch, tmp_path, status):
    st, svc = status
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge())))
    tsvc.Fake.fail_search = True
    get_cache().invalidate()
    oc = svc(id="111970", check_overruled=True)["overruled_check"]
    assert oc["verdict"] == "unverifiable" and oc["dataset_check"]["status"] == "dataset_only"


# ---- citation_verdicts ------------------------------------------------------------------------------

ROWS = [{"사건번호": "94므1713", "법원명": "대법원", "선고일자": "1995.05.23", "판례일련번호": "111970", "판결유형": "판결"}]
CIT = [{"case_number": "94므1713", "court": "대법원", "judgment_type": "판결"}]


def _verdict(live, ds):
    calls = {"n": 0}

    def st_fn(pid):
        calls["n"] += 1
        r = {"status": "ok", "overruling_status": live, "statement": "s", "evidence": [], "leads": []}
        if live == ps.OVERRULED_FOUND:
            r["evidence"] = [{"source": {"case_number": "2013므2250", "decision_date": "20140716", "id": "187486"},
                              "evidence": "explicit_marker", "quote": "q", "confidence": "high"}]
        if ds is not None:
            r["dataset_check"] = ds
        return r

    out = cv.run_citation_verdicts(
        citations=CIT, text=None, as_of=None, today=TODAY, law_as_of=lambda *a: None,
        fetch_article_body=lambda *a: None, prec_lookup=lambda f: {"status": "ok", "rows": ROWS},
        prec_body=lambda pid: {"status": "error", "error_code": "NOT_FOUND"},
        prec_status=st_fn, constitutional_check=lambda *a: None, resolve_alias=lambda n: n)
    return out["citations"][0], calls["n"]


def _ds(status, edges=("verified",)):
    return {"status": status, "edges": [{"status": x} for x in edges], "dataset_version": "v", "note": og.DRAFT_NOTE,
            "needs_check_edges": sum(x in og.NEEDS_CHECK_STATUSES for x in edges)}


@pytest.mark.parametrize("live", [ps.NONE_FOUND, ps.INCOMPLETE, ps.POSSIBLE])
def test_dataset_only_turns_into_needs_check(live):
    c, n = _verdict(live, _ds("dataset_only"))
    assert c["verdict"] == "ambiguous" and "dataset_overruled_live_unconfirmed" in c["reasons"]
    assert c["verdict"] != "overruled" and c["overruled"]["dataset_check"]["edges"] and n == 1


def test_agreement_keeps_overruled_and_adds_corroboration():
    c, _ = _verdict(ps.OVERRULED_FOUND, _ds("agrees"))
    assert c["verdict"] == "overruled" and "dataset_corroborates_overruling" in c["reasons"]
    assert c["overruled"]["dataset_check"]["status"] == "agrees"


@pytest.mark.parametrize("ds", ["not_in_dataset", "live_only", "conflict_in_dataset"])
def test_info_only_statuses_do_not_change_verdict(ds):
    base, _ = _verdict(ps.NONE_FOUND, None)
    c, _ = _verdict(ps.NONE_FOUND, _ds(ds))
    assert c["verdict"] == base["verdict"] == "verified" and c["reasons"] == base["reasons"]
    assert c["overruled"]["dataset_check"]["status"] == ds


def test_unset_citation_output_unchanged():
    c, _ = _verdict(ps.NONE_FOUND, None)
    assert "dataset_check" not in c["overruled"] and c["verdict"] == "verified"


# ---- adversarial review fixes ---------------------------------------------------------------------------

def _e2e(rows_pid="1", case="92다17754", fail=False):
    """citation_verdicts wired to the real run_prec_status over the fake upstream (no hand-made dataset_check)."""
    get_cache().invalidate()
    tsvc.Fake.fail_search = fail
    tsvc.Fake.body_missing, tsvc.Fake.garbage, tsvc.Fake.totals = set(), set(), {}
    rows = [{"사건번호": case, "법원명": "대법원", "선고일자": "1992.09.14", "판례일련번호": rows_pid, "판결유형": "판결"}]
    out = cv.run_citation_verdicts(
        citations=[{"case_number": case, "court": "대법원"}], text=None, as_of=None, today=TODAY,
        law_as_of=lambda *a: None, fetch_article_body=lambda *a: None,
        prec_lookup=lambda f: {"status": "ok", "rows": rows},
        prec_body=lambda pid: {"status": "error", "error_code": "NOT_FOUND"},
        prec_status=lambda pid: ps.run_prec_status(get_client=lambda: tsvc.Fake(), oc="t", case_number=None, prec_id=pid),
        constitutional_check=lambda *a: None, resolve_alias=lambda n: n)
    tsvc.Fake.fail_search = False
    return out["citations"][0]


def test_generic_declaration_adds_a_reason_not_a_verdict(monkeypatch):
    # #146: a read decision's undirected "…판결들은 … 변경하기로 한다" -> reason only, verdict as before
    def run(live, cited):
        out = cv.run_citation_verdicts(
            citations=CIT, text=None, as_of=None, today=TODAY, law_as_of=lambda *a: None,
            fetch_article_body=lambda *a: None, prec_lookup=lambda f: {"status": "ok", "rows": ROWS},
            prec_body=lambda pid: {"status": "error", "error_code": "NOT_FOUND"},
            prec_status=lambda pid: {"status": "ok", "overruling_status": live, "statement": "s", "evidence": [],
                                     "leads": [], "cited_without_change_marker": cited},
            constitutional_check=lambda *a: None, resolve_alias=lambda n: n)
        return out["citations"][0]
    gen = [{"source": {"case_number": "2013므2250"}, "cited_as": None, "generic_change": {"quote": "변경하기로 한다"},
            "generic_change_cited_as_support": False}]
    plain = [{"source": {"case_number": "2013므2250"}, "cited_as": {"quote": "q"}, "generic_change": None,
              "generic_change_cited_as_support": False}]
    for live in (ps.NONE_FOUND, ps.INCOMPLETE):
        base, hinted = run(live, plain), run(live, gen)
        assert "overruling_generic_declaration" not in base["reasons"]
        assert "overruling_generic_declaration" in hinted["reasons"]
        assert hinted["verdict"] == base["verdict"]
        assert [r for r in hinted["reasons"] if r != "overruling_generic_declaration"] == base["reasons"]


def test_generic_declaration_reason_end_to_end(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", tsvc.Fake)
    ts.FakeClient.calls = []
    c = _e2e()            # 92다17754: 2013므2250 declares an undirected 변경 and cites it as support
    assert c["overruled"]["status"] == ps.NONE_FOUND and "확인 필요" in c["overruled"]["statement"]
    assert c["verdict"] == "verified" and "overruling_generic_declaration" in c["reasons"]


@pytest.fixture
def fake_upstream(monkeypatch):
    monkeypatch.setattr(server_mod, "LawAPIClient", tsvc.Fake)
    ts.FakeClient.calls = []


def test_m1_verified_plus_conflict_is_still_needs_check(monkeypatch, tmp_path, fake_upstream):
    p = write(tmp_path / "g.jsonl", edge(overruled="92다17754", status="verified"),
              edge(overruled="92다17754", status="conflict"))
    monkeypatch.setenv(og.ENV_VAR, str(p))
    c = _e2e()
    assert c["verdict"] == "ambiguous" and "dataset_overruled_live_unconfirmed" in c["reasons"]
    ds = c["overruled"]["dataset_check"]
    assert ds["status"] == "dataset_only" and ds["dataset_has_conflict"] is True
    # conflict alone stays information only
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g2.jsonl", edge(overruled="92다17754", status="conflict"))))
    c = _e2e()
    assert c["verdict"] == "verified" and c["overruled"]["dataset_check"]["status"] == "conflict_in_dataset"


def test_s1_live_failure_keeps_dataset_and_unverifiable(monkeypatch, tmp_path, fake_upstream):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(overruled="92다17754"))))
    c = _e2e(fail=True)
    assert c["verdict"] == "unverifiable" and "dataset_overruled_live_unconfirmed" in c["reasons"]
    assert c["overruled"]["dataset_check"]["status"] == "dataset_only"
    # prec_status error response (case_number known) carries it too; unset env: no key
    get_cache().invalidate()
    tsvc.Fake.fail_search = True
    r = ps.run_prec_status(get_client=lambda: tsvc.Fake(), oc="t", case_number="92다17754", prec_id=None)
    assert r["status"] == "error" and r["dataset_check"]["status"] == "dataset_only"
    monkeypatch.delenv(og.ENV_VAR)
    get_cache().invalidate()
    assert "dataset_check" not in ps.run_prec_status(get_client=lambda: tsvc.Fake(), oc="t", case_number="92다17754", prec_id=None)
    tsvc.Fake.fail_search = False
    c = _e2e(fail=True)
    assert c["verdict"] == "unverifiable" and "dataset_check" not in json.dumps(c)


def test_s2_different_overruling_is_not_agreement(monkeypatch, tmp_path, fake_upstream):
    e = edge(overruled="94므1713")
    e["overruling"]["case_no"] = "2001다99999"
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    c = _e2e(rows_pid="111970", case="94므1713")
    assert c["verdict"] == "overruled" and c["overruled"]["dataset_check"]["status"] == "agrees_different_overruling"
    assert "dataset_corroborates_overruling" not in c["reasons"] and "dataset_names_different_overruling" in c["reasons"]
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(overruled="94므1713"))))
    c = _e2e(rows_pid="111970", case="94므1713")
    assert c["overruled"]["dataset_check"]["status"] == "agrees" and "dataset_corroborates_overruling" in c["reasons"]


def test_s3_key_precedence_and_own_key_dropped(monkeypatch, tmp_path):
    e = edge()
    e["overruled"] = {"case_no_list": ["94므1713", "2013므2250"], "case_no_raw": "94므1799", "case_no": "94므1800"}
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    assert og.dataset_check([(1994, "므", 1713)], None)["status"] == "dataset_only"
    for k in ((1994, "므", 1799), (1994, "므", 1800), (2013, "므", 2250)):
        assert og.dataset_check([k], None)["status"] == "not_in_dataset"
    e["overruled"] = {"case_no_list": [], "case_no_raw": "94므1799", "case_no": "94므1800"}   # raw only when list is empty
    write(tmp_path / "g.jsonl", e)
    os.utime(tmp_path / "g.jsonl", ns=(5, 5))
    assert og.dataset_check([(1994, "므", 1799)], None)["status"] == "dataset_only"
    assert og.dataset_check([(1994, "므", 1800)], None)["status"] == "not_in_dataset"


def test_s4_failed_read_is_retried(monkeypatch, tmp_path):
    p = write(tmp_path / "g.jsonl", edge())
    monkeypatch.setenv(og.ENV_VAR, str(p))
    real_open = open
    state = {"fail": True}

    def flaky(*a, **k):
        if state["fail"] and str(a[0]) == str(p):
            raise PermissionError("denied")
        return real_open(*a, **k)
    monkeypatch.setattr("builtins.open", flaky)
    assert og.dataset_check([KEY], None) is None
    state["fail"] = False                      # permissions fixed, file itself unchanged
    assert og.dataset_check([KEY], None)["status"] == "dataset_only"


def test_s5_responses_are_copies(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge())))
    a = og.dataset_check([KEY], None)
    a["edges"][0]["quote"] = "tampered"
    a["edges"][0]["sources"].append("x")
    b = og.dataset_check([KEY], None)
    assert b["edges"][0]["quote"] == "변경한다" and len(b["edges"][0]["sources"]) == 1


def test_n2_n3_status_case_sources_version(monkeypatch, tmp_path):
    srcs = [{"kind": "k", "ref": "r" * 500}] * 8 + ["junk"]
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(status=" Verified ", sources=srcs, ver=20261213))))
    e = og.dataset_check([KEY], None)["edges"][0]
    assert e["status"] == "verified" and len(e["sources"]) == og.MAX_SOURCES
    assert len(e["sources"][0]["ref"]) == og.SOURCE_REF_MAX and e["dataset_version"] == "20261213"


def test_agrees_unmatched_when_live_overruling_unreadable(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge())))
    assert og.dataset_check([KEY], ps.OVERRULED_FOUND, ["판결 이름 없음", None])["status"] == "agrees_unmatched"
    assert og.dataset_check([KEY], ps.OVERRULED_FOUND, [])["status"] == "agrees_unmatched"
    assert og.dataset_check([KEY], ps.OVERRULED_FOUND, ["2013므2250"])["status"] == "agrees"
    c, _ = _verdict(ps.OVERRULED_FOUND, _ds("agrees_unmatched"))
    assert c["verdict"] == "overruled" and "dataset_corroborates_overruling" not in c["reasons"]
    assert "dataset_names_different_overruling" not in c["reasons"]


def test_all_source_strings_truncated(monkeypatch, tmp_path):
    srcs = [{"kind": "k" * 500, "ref": "r" * 500, "checked_on": "d" * 500, "n": 3}]
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", edge(sources=srcs))))
    src = og.dataset_check([KEY], None)["edges"][0]["sources"][0]
    assert all(len(src[k]) == og.SOURCE_REF_MAX for k in ("kind", "ref", "checked_on")) and src["n"] == 3


# ---- #132: graph v0.2 (manual status, 확인 필요 grade, evidence fields) ---------------------------------------

MANUAL = {"by": "user", "decided_on": "2026-12-16", "basis": "protocol section 2.1",
          "basis_quote": "종래 대법원은 … 판시하여 왔다(대법원 1995. 5. 23. 선고 94므1713 판결 등 참조).",
          "basis_span": {"field": "full_text", "start": 10, "end": 60, "extra": 1}, "note": "변경·폐기 문구 없음"}


def v02(status="verified", overruled="94므1713", **over):
    """A v0.2-shaped line (synthetic content): method, paths, tags, edge_id; manual edges carry ``manual``."""
    kw = {"method": "declaration:D1+ref_mark:own", "paths": ["declaration", "ref_mark"], "tags": ["v02:R1"],
          "edge_id": f"ovr-syn-{status}", "ver": "v0.2", "verb_text": "변경하기로 한다", "verb_mark": "(변경)"}
    if status == "single_source":
        kw.update(method="ref_mark:own", paths=["ref_mark"], tags=["overruled_court_not_written"])
    if status == "manual":
        kw.update(method="manual:user_decision", paths=["manual"], tags=[], verb_text=None, verb_mark=None,
                  manual=MANUAL)
    kw.update(over)
    return edge(overruled=overruled, status=status, **kw)


@pytest.mark.parametrize("statuses,live,expect,grade,n_check,statement", [
    (["manual"], ps.NONE_FOUND, "dataset_needs_check", "needs_check", 1, True),
    (["manual"], None, "dataset_needs_check", "needs_check", 1, True),
    (["manual"], ps.INCOMPLETE, "dataset_needs_check", "needs_check", 1, True),
    (["manual"], ps.OVERRULED_FOUND, "live_only", "needs_check", 1, True),          # live decides, not the edge
    (["single_source"], ps.POSSIBLE, "dataset_needs_check", "needs_check", 1, True),
    (["single_source", "manual"], ps.NONE_FOUND, "dataset_needs_check", "needs_check", 2, True),
    (["manual", "verified"], ps.NONE_FOUND, "dataset_only", "verified", 1, False),   # verified decides
    (["single_source", "verified"], ps.OVERRULED_FOUND, "agrees", "verified", 1, False),
    (["manual", "conflict"], ps.NONE_FOUND, "conflict_in_dataset", "conflict", 1, True),   # review M2
    (["conflict"], ps.NONE_FOUND, "conflict_in_dataset", "conflict", 0, False),
    (["verified"], ps.NONE_FOUND, "dataset_only", "verified", 0, False),
    ([], ps.NONE_FOUND, "not_in_dataset", None, 0, False),
])
def test_v02_status_grade_matrix(monkeypatch, tmp_path, statuses, live, expect, grade, n_check, statement):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *[v02(s) for s in statuses])))
    ds = og.dataset_check([KEY], live, ["2013므2250"] if live == ps.OVERRULED_FOUND else None)
    assert ds["status"] == expect and ds["grade"] == grade and ds["needs_check_edges"] == n_check
    assert (ds["statement"] is not None) is statement
    assert [e["status"] for e in ds["edges"]] == sorted(statuses, key=og.STATUSES.index)
    assert ds["dataset_has_conflict"] is ("conflict" in statuses)
    assert ds["status"] not in ("agrees", "dataset_only") or "verified" in statuses   # never decided by an unverified edge


def test_v02_manual_evidence_and_statement(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("manual"), v02("single_source"))))
    ds = og.dataset_check([KEY], ps.NONE_FOUND)
    man, single = ds["edges"]
    assert man["status"] == "manual" and man["grade"] == "needs_check" and man["method"] == "manual:user_decision"
    assert man["paths"] == ["manual"] and man["tags"] == [] and man["edge_id"] == "ovr-syn-manual"
    assert man["manual"] == {"by": "user", "decided_on": "2026-12-16", "basis": "protocol section 2.1",
                             "basis_quote": MANUAL["basis_quote"],
                             "basis_span": {"field": "full_text", "start": 10, "end": 60}, "note": "변경·폐기 문구 없음"}
    assert "verb_text" not in man and "verb_mark" not in man
    assert single["grade"] == "needs_check" and single["method"] == "ref_mark:own" and "manual" not in single
    assert single["tags"] == ["overruled_court_not_written"] and single["paths"] == ["ref_mark"]
    st = ds["statement"]
    assert "검증되지 않은" in st and "단일 출처(참조판례 변경 표시만) 1건" in st and "수동 판단 1건" in st
    assert "원문을 확인" in st and man["grade_reason"] == "manual" and single["grade_reason"] == "reference_only"
    assert "2013므2250" in st and "확인 필요" in st


def test_v02_evidence_fields_bounded(monkeypatch, tmp_path):
    m = {**MANUAL, "basis_quote": "가" * 900, "by": "b" * 500, "basis_span": "not a dict"}
    e = v02("manual", manual=m, tags=["t" * 200] * 30 + [3, ""], method="m" * 500, paths="declaration")
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    got = og.dataset_check([KEY], None)["edges"][0]
    assert len(got["manual"]["basis_quote"]) == og.QUOTE_MAX + 1 and len(got["manual"]["by"]) == og.SOURCE_REF_MAX + 1
    assert got["manual"]["basis_span"] is None and got["paths"] == []
    assert len(got["tags"]) == og.TAGS_MAX and all(len(t) == og.TAG_MAX + 1 for t in got["tags"])
    assert len(got["method"]) == og.SOURCE_REF_MAX + 1
    # a manual status without the manual object still loads (grade needs_check, no "manual" key)
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g2.jsonl", v02("manual", manual=None))))
    got = og.dataset_check([KEY], None)
    assert got["status"] == "dataset_needs_check" and "manual" not in got["edges"][0]


def test_unknown_status_skipped_counted_and_warned(monkeypatch, tmp_path, caplog):
    p = write(tmp_path / "g.jsonl", v02("verified"), v02("manual"), v02("disputed"), v02("disputed"),
              v02("Retracted"), raw_lines=["{broken"])
    monkeypatch.setenv(og.ENV_VAR, str(p))
    with caplog.at_level(logging.WARNING):
        ds = og.dataset_check([KEY], None)
    assert [e["status"] for e in ds["edges"]] == ["verified", "manual"]
    assert og.load_stats() == {"loaded": 2, "skipped": 4, "blocked": 0, "by_status": {"manual": 1, "verified": 1},
                               "unknown_status": {"disputed": 2, "retracted": 1}, "block_list_ids": None,
                               "block_ids_not_found": []}
    msgs = [r.getMessage() for r in caplog.records]
    assert any("unknown status" in m and "disputed" in m for m in msgs) and any("skipped 4" in m for m in msgs)
    caplog.clear()   # logged once per load, not per lookup
    with caplog.at_level(logging.WARNING):
        og.dataset_check([KEY], None)
    assert not caplog.records
    # only unknown statuses: no usable line, dataset off (as before), but the count is still visible
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g2.jsonl", v02("disputed"))))
    assert og.dataset_check([KEY], None) is None
    assert og.load_stats()["unknown_status"] == {"disputed": 1} and og.load_stats()["loaded"] == 0


def test_load_stats_unset_and_missing(monkeypatch, tmp_path):
    assert og.load_stats() is None
    monkeypatch.setenv(og.ENV_VAR, str(tmp_path / "nope.jsonl"))
    assert og.load_stats() is None


V01_LINES = [  # v0.1-shaped (synthetic content): no manual status, no manual object
    edge(status="verified", method="declaration:D1+ref_mark:own", paths=["declaration", "ref_mark"],
         tags=["overruling_in_development"], edge_id="ovr-a", ver="v0.1"),
    edge(overruled="92다17754", status="single_source", method="ref_mark:own", paths=["ref_mark"], tags=[],
         edge_id="ovr-b", ver="v0.1"),
    edge(overruled="88다1", status="conflict", method="declaration:D3", paths=["declaration", "ref_mark"],
         conflict_detail=[{"field": "decided_on"}], edge_id="ovr-c", ver="v0.1"),
]
OLD_KEYS = ("overruling", "scope", "quote", "status", "sources", "dataset_version")


def test_v01_file_loads_the_same(monkeypatch, tmp_path, caplog):
    """A v0.1 file: every line loads, the pre-#132 fields are unchanged, verified/conflict statuses unchanged."""
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *V01_LINES)))
    with caplog.at_level(logging.WARNING):
        a = og.dataset_check([KEY], ps.OVERRULED_FOUND, ["2013므2250"])
        b = og.dataset_check([(1992, "다", 17754)], ps.NONE_FOUND)
        c = og.dataset_check([(1988, "다", 1)], ps.NONE_FOUND)
    assert not caplog.records
    assert og.load_stats() == {"loaded": 3, "skipped": 0, "blocked": 0, "unknown_status": {}, "block_list_ids": None,
                               "block_ids_not_found": [],
                               "by_status": {"conflict": 1, "single_source": 1, "verified": 1}}
    for ds, line in ((a, V01_LINES[0]), (b, V01_LINES[1]), (c, V01_LINES[2])):
        (e,) = ds["edges"]
        assert {k: e[k] for k in OLD_KEYS} == {
            "overruling": {k: line["overruling"][k] for k in ("case_no", "decided_on", "en_banc")},
            "scope": line["scope"], "quote": line["quote"], "status": line["status"],
            "sources": line["sources"], "dataset_version": line["dataset_version"]}
        assert "manual" not in e and e["method"] == line["method"] and e["tags"] == line.get("tags", [])
    assert (a["status"], a["grade"], a["statement"]) == ("agrees", "verified", None)
    assert (c["status"], c["grade"], c["statement"]) == ("conflict_in_dataset", "conflict", None)
    assert b["status"] == "dataset_needs_check" and b["grade"] == "needs_check"   # the one intended change
    assert set(a) == {"status", "grade", "needs_check_edges", "statement", "edges", "dataset_version",
                      "blocked_edges", "dataset_has_conflict", "note"}


def test_needs_check_citation_verdict_is_ambiguous_never_overruled():
    for live in (ps.NONE_FOUND, ps.INCOMPLETE, ps.POSSIBLE):
        c, n = _verdict(live, _ds("dataset_needs_check", ("manual",)))
        assert c["verdict"] == "ambiguous" and "dataset_unverified_edge" in c["reasons"] and n == 1
        assert "dataset_overruled_live_unconfirmed" not in c["reasons"]
    c, _ = _verdict(ps.OVERRULED_FOUND, _ds("live_only", ("single_source",)))   # the live evidence decides; the edge adds nothing
    assert c["verdict"] == "overruled" and "dataset_unverified_edge" not in c["reasons"]
    assert "dataset_corroborates_overruling" not in c["reasons"]


@pytest.mark.parametrize("st", ["manual", "single_source"])
def test_e2e_unverified_edge_gives_ambiguous(monkeypatch, tmp_path, fake_upstream, st):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02(st, overruled="92다17754"))))
    c = _e2e()
    assert c["verdict"] == "ambiguous" and "dataset_unverified_edge" in c["reasons"]
    ds = c["overruled"]["dataset_check"]
    assert ds["status"] == "dataset_needs_check" and ds["edges"][0]["status"] == st and ds["statement"]
    c = _e2e(fail=True)   # a failed live check stays unverifiable; the reason and the edge are still there
    assert c["verdict"] == "unverifiable" and "dataset_unverified_edge" in c["reasons"]
    assert c["overruled"]["dataset_check"]["status"] == "dataset_needs_check"


NOT_IN_2013 = (" 이번 조회에서 읽은 2013므2250 판결의 변경·폐기 문장(next_step[].declaration_quote)에는 "
               "이 사건번호가 적혀 있지 않습니다(확인 필요).")


def test_prec_status_with_manual_edge(monkeypatch, tmp_path, status):
    st, _ = status
    base = st(case_number="92다17754")
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("manual", overruled="92다17754"))))
    get_cache().invalidate()
    out = st(case_number="92다17754")
    ds = out.pop("dataset_check")
    # #157: the overruling decision 2013므2250 is a scanned row of this response, so its id names the call; a manual
    # edge has no 참조판례 marker path, so the body is opened
    step = {"tool": "prec_service", "args": {"id": "187486", "sections": "full", "max_chars": 20000},
            "case_number": "2013므2250"}
    nxt = out.pop("next_step")
    # #160: 2013므2250 was read in this call, so its entry quotes its declaration sentence; a generic one names no case
    q = nxt[0].pop("declaration_quote")
    assert (q["case_number_in_sentence"], q["target_confirmed"]) == (False, False)
    assert q["source_id"] == "187486" and q["text"].endswith("이를 모두 변경한다.")
    assert nxt == [step] and "next_step" not in base
    # #146 review S1: only the statement gains the dataset's 확인 필요 sentence (#157: and the manual-edge check;
    # #160 rule revision 4: and what the quote shows)
    hint = (' 확정하려면 prec_service(id="187486", sections="full", max_chars=20000)로 2013므2250 판결을 열어 '
            "수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요. "
            "본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요.")
    assert out["statement"] == base["statement"] + (
        " 로컬 데이터셋(dataset_check, 초안)에는 이 판례의 확인 전 변경 기록(등급 needs_check)이 있습니다"
        "(status dataset_needs_check) — 원문을 확인하세요(확인 필요)." + NOT_IN_2013 + hint)
    assert ds["statement"].endswith(hint) and "적었는지" not in out["statement"]
    assert {**out, "statement": base["statement"]} == base and out["overruling_status"] != ps.OVERRULED_FOUND
    assert ds["status"] == "dataset_needs_check" and ds["edges"][0]["manual"]["by"] == "user"


@pytest.mark.parametrize("edge_status,ds_status,what", [
    ("verified", "dataset_only", "검증된 변경 기록이 있습니다"),
    ("manual", "dataset_needs_check", "확인 전 변경 기록(등급 needs_check)이 있습니다"),
    ("single_source", "dataset_needs_check", "확인 전 변경 기록(등급 needs_check)이 있습니다"),
    ("conflict", "conflict_in_dataset", "서로 다른 기록이 있습니다")])
def test_dataset_disagreeing_with_a_clean_scan_adds_check_needed(monkeypatch, tmp_path, status, edge_status, ds_status,
                                                                 what):
    # #146 review S1: the clean statement carries no 확인 필요 of its own; a disagreeing dataset_check adds one
    st, svc = status
    base = st(case_number="92다17754")
    assert base["overruling_status"] == ps.NONE_FOUND and "로컬 데이터셋" not in base["statement"]
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02(edge_status, overruled="92다17754"))))
    get_cache().invalidate()
    out = st(case_number="92다17754")
    assert out["dataset_check"]["status"] == ds_status
    # #157: a next step for the verified (dataset_only) or needs_check edges, by the id already in the response
    # (N6: the scan already read 2013므2250's 참조판례 without a marker, so even a ref_mark edge opens the body)
    check = ("수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요." if edge_status == "manual"
             else "이 판례를 변경·폐기 대상으로 적었는지 확인하세요.")
    nxt = ("" if ds_status == "conflict_in_dataset" else
           f' 확정하려면 prec_service(id="187486", sections="full", max_chars=20000)로 2013므2250 판결을 열어 {check}'
           " 본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요.")
    quote = "" if ds_status == "conflict_in_dataset" else NOT_IN_2013   # #160: the read decision's generic sentence
    assert out["statement"] == base["statement"] + (
        f" 로컬 데이터셋(dataset_check, 초안)에는 이 판례의 {what}(status {ds_status}) — 원문을 확인하세요(확인 필요)."
        + quote + nxt)
    assert ("next_step" in out) is bool(nxt) and "next_step" not in base
    assert out["overruling_status"] == base["overruling_status"] and out["upstream_calls"] == base["upstream_calls"]
    get_cache().invalidate()
    chk = svc(id="1", check_overruled=True)["overruled_check"]   # prec_service(check_overruled) carries it too
    assert chk["verdict"] == "not_found_in_scan" and chk["statement"] == out["statement"]


def test_dataset_note_only_for_clean_or_unfinished_and_disagreeing():
    for ds_status in ("dataset_only", "dataset_needs_check", "conflict_in_dataset"):
        for live in (ps.NONE_FOUND, ps.INCOMPLETE):
            assert "확인 필요" in ps.dataset_note(live, {"status": ds_status, "grade": "needs_check"})
        for live in (ps.OVERRULED_FOUND, ps.POSSIBLE, ps.CASE_NOT_FOUND):
            assert ps.dataset_note(live, {"status": ds_status, "grade": "needs_check"}) == ""
    for ds_status in ("agrees", "not_in_dataset", "live_only"):
        assert ps.dataset_note(ps.NONE_FOUND, {"status": ds_status}) == ""
    assert ps.dataset_note(ps.NONE_FOUND, None) == ""


# ---- #132 follow-up: block list, single_source split by path -----------------------------------------------

@pytest.mark.parametrize("status,paths,reason", [
    ("verified", ["declaration", "ref_mark"], "both_paths"),
    ("single_source", ["declaration"], "declaration_only"),
    ("single_source", ["ref_mark"], "reference_only"),
    ("single_source", [], "single_source"),
    ("single_source", ["other"], "single_source"),
    ("manual", ["manual"], "manual"),
    ("conflict", ["declaration", "ref_mark"], "conflict"),
])
def test_grade_reason_by_path(monkeypatch, tmp_path, status, paths, reason):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02(status, paths=paths))))
    assert og.dataset_check([KEY], None)["edges"][0]["grade_reason"] == reason


def test_statement_splits_single_source_paths(monkeypatch, tmp_path):
    p = write(tmp_path / "g.jsonl", v02("single_source", paths=["declaration"], edge_id="a"),
              v02("single_source", paths=["declaration"], edge_id="b"), v02("single_source", paths=["ref_mark"], edge_id="c"))
    monkeypatch.setenv(og.ENV_VAR, str(p))
    st = og.dataset_check([KEY], None)["statement"]
    assert "단일 출처(변경 선언 문장만) 2건" in st and "단일 출처(참조판례 변경 표시만) 1건" in st


def _blocked_fixture(tmp_path):
    """Synthetic graph and block list (fixture only; the server's list is made after the user's approval)."""
    g = write(tmp_path / "g.jsonl", v02("single_source", paths=["declaration"], edge_id="ovr-0000000000000b01"),
              v02("verified", edge_id="ovr-0000000000000a01"), v02("single_source", overruled="92다17754", edge_id="ovr-0000000000000b02"))
    b = tmp_path / "block.txt"
    b.write_text("# wrong edges (synthetic)\novr-0000000000000b01  # read 그대로 유지 as 변경\n\novr-0000000000000b02\novr-00000000000000ff\n",
                 encoding="utf-8")
    return g, b


def test_block_list_skips_and_counts(monkeypatch, tmp_path):
    g, b = _blocked_fixture(tmp_path)
    monkeypatch.setenv(og.ENV_VAR, str(g))
    before = og.dataset_check([KEY], None)
    assert [e["edge_id"] for e in before["edges"]] == ["ovr-0000000000000a01", "ovr-0000000000000b01"] and before["blocked_edges"] is None
    assert og.dataset_check([(1992, "다", 17754)], None)["status"] == "dataset_needs_check"
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    ds = og.dataset_check([KEY], None)
    assert [e["edge_id"] for e in ds["edges"]] == ["ovr-0000000000000a01"] and ds["blocked_edges"] == 2
    assert ds["needs_check_edges"] == 0 and ds["statement"] is None and ds["status"] == "dataset_only"
    other = og.dataset_check([(1992, "다", 17754)], None)
    assert other["status"] == "not_in_dataset" and other["edges"] == [] and other["blocked_edges"] == 2
    stats = og.load_stats()
    assert (stats["loaded"], stats["skipped"], stats["blocked"]) == (1, 0, 2)
    assert stats["block_list_ids"] == 3 and stats["block_ids_not_found"] == ["ovr-00000000000000ff"]
    # editing the block list reloads (its mtime/size are part of the cache key)
    b.write_text("ovr-0000000000000b02\n", encoding="utf-8")
    os.utime(b, ns=(7, 7_000_000_000))
    ds = og.dataset_check([KEY], None)
    assert ds["blocked_edges"] == 1 and len(ds["edges"]) == 2
    # unset again: everything back
    monkeypatch.delenv(og.BLOCK_ENV_VAR)
    assert og.dataset_check([(1992, "다", 17754)], None)["blocked_edges"] is None


def test_unreadable_block_list_turns_dataset_off(monkeypatch, tmp_path, caplog):
    g, b = _blocked_fixture(tmp_path)
    monkeypatch.setenv(og.ENV_VAR, str(g))
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(tmp_path / "missing.txt"))
    with caplog.at_level(logging.WARNING):
        assert og.dataset_check([KEY], None) is None   # never serve the edges the list was meant to hide
    assert any(og.BLOCK_ENV_VAR in r.getMessage() for r in caplog.records)
    (tmp_path / "missing.txt").write_text("ovr-0000000000000b01\n", encoding="utf-8")   # fixed: retried, no restart
    assert og.dataset_check([KEY], None)["blocked_edges"] == 1
    b.write_bytes(b"\xff\xfe\x00")
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    assert og.dataset_check([KEY], None) is None   # undecodable list: off as well


def test_blocked_edge_e2e_citation(monkeypatch, tmp_path, fake_upstream):
    g, b = _blocked_fixture(tmp_path)
    monkeypatch.setenv(og.ENV_VAR, str(g))
    assert _e2e()["verdict"] == "ambiguous"
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    c = _e2e()
    assert c["verdict"] == "verified" and c["overruled"]["dataset_check"]["blocked_edges"] == 2


# ---- #132 review: M1 block list format, M2 conflict precedence, manual quote and statement -------------------

BAD1 = "ovr-0000000000000b01"


def _graph_with_bad(tmp_path):
    return write(tmp_path / "g.jsonl", v02("single_source", paths=["declaration"], edge_id=BAD1))


@pytest.mark.parametrize("content", [
    "﻿" + BAD1 + "\n",                       # UTF-8 BOM before the first id
    BAD1 + "\r\n# comment\r\n",                   # CRLF and comments
    "  " + BAD1 + "   # reason\n\n   \n",         # spaces and a trailing comment
])
def test_block_list_valid_forms_block(monkeypatch, tmp_path, content):
    monkeypatch.setenv(og.ENV_VAR, str(_graph_with_bad(tmp_path)))
    b = tmp_path / "block.txt"
    b.write_text(content, encoding="utf-8")
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    ds = og.dataset_check([KEY], None)
    assert ds["edges"] == [] and ds["blocked_edges"] == 1 and BAD1 not in json.dumps(ds)


@pytest.mark.parametrize("content", [
    f"{BAD1},ovr-0000000000000b02\n",             # comma list
    f'"{BAD1}"\n',                                # quoted
    json.dumps([BAD1]) + "\n",                    # JSON array
    f"ovr-0000000000000b02 {BAD1}\n",             # two ids on one line
    f"{BAD1}\novr-xyz\n",                         # a token that is not an edge_id
    f"{BAD1}\nOVR-0000000000000B01\n",            # wrong case
])
def test_block_list_malformed_turns_dataset_off(monkeypatch, tmp_path, caplog, content):
    monkeypatch.setenv(og.ENV_VAR, str(_graph_with_bad(tmp_path)))
    b = tmp_path / "block.txt"
    b.write_text(content, encoding="utf-8")
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    with caplog.at_level(logging.WARNING):
        assert og.dataset_check([KEY], None) is None   # fail closed, like an unreadable list
    assert any("not one edge_id" in r.getMessage() for r in caplog.records)
    b.write_text(BAD1 + "\n", encoding="utf-8")          # fixed list: back on, without a restart
    os.utime(b, ns=(9, 9_000_000_000))
    assert og.dataset_check([KEY], None)["blocked_edges"] == 1


def test_block_list_ids_not_found_warn(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv(og.ENV_VAR, str(_graph_with_bad(tmp_path)))
    b = tmp_path / "block.txt"
    b.write_text("ovr-00000000000000ff\n", encoding="utf-8")
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    with caplog.at_level(logging.WARNING):
        ds = og.dataset_check([KEY], None)
    assert ds["blocked_edges"] == 0 and len(ds["edges"]) == 1
    warn = [r for r in caplog.records if r.levelno == logging.WARNING and "ovr-00000000000000ff" in r.getMessage()]
    assert warn and "not in" in warn[0].getMessage()
    assert og.load_stats()["block_ids_not_found"] == ["ovr-00000000000000ff"]


# M2: precedence verified > conflict > needs_check (status, grade); needs_check_edges and statement always reported
# when no verified edge; citation_verdicts gives ambiguous + dataset_unverified_edge from needs_check_edges.
MIX = [  # statuses, live, ds status, grade, needs_check_edges, statement?, verdict, extra reasons
    (["conflict", "single_source"], "found", "conflict_in_dataset", "conflict", 1, True, "overruled", ["overruled"]),
    (["conflict", "single_source"], "none", "conflict_in_dataset", "conflict", 1, True, "ambiguous",
     ["dataset_unverified_edge"]),
    (["conflict", "single_source"], "failed", "conflict_in_dataset", "conflict", 1, True, "unverifiable",
     ["overruling_unchecked", "dataset_unverified_edge"]),
    (["conflict", "manual"], "none", "conflict_in_dataset", "conflict", 1, True, "ambiguous", ["dataset_unverified_edge"]),
    (["conflict", "manual"], "found", "conflict_in_dataset", "conflict", 1, True, "overruled", ["overruled"]),
    (["verified", "conflict", "single_source"], "none", "dataset_only", "verified", 1, False, "ambiguous",
     ["dataset_overruled_live_unconfirmed"]),
    (["verified", "conflict", "single_source"], "found", "agrees", "verified", 1, False, "overruled",
     ["overruled", "dataset_corroborates_overruling"]),
    (["verified", "manual"], "none", "dataset_only", "verified", 1, False, "ambiguous",
     ["dataset_overruled_live_unconfirmed"]),
    (["verified", "conflict"], "none", "dataset_only", "verified", 0, False, "ambiguous",
     ["dataset_overruled_live_unconfirmed"]),
    (["conflict"], "none", "conflict_in_dataset", "conflict", 0, False, "verified", []),   # S1: unchanged (v0.1 meaning)
    (["single_source"], "none", "dataset_needs_check", "needs_check", 1, True, "ambiguous", ["dataset_unverified_edge"]),
    (["manual"], "found", "live_only", "needs_check", 1, True, "overruled", ["overruled"]),
]


@pytest.mark.parametrize("statuses,live,st,grade,n_check,has_stmt,verdict,reasons", MIX)
def test_m2_mixed_table(monkeypatch, tmp_path, fake_upstream, statuses, live, st, grade, n_check, has_stmt,
                        verdict, reasons):
    case, pid = ("94므1713", "111970") if live == "found" else ("92다17754", "1")
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *[
        v02(s, overruled=case, edge_id=f"ovr-{i:016x}") for i, s in enumerate(statuses)])))
    c = _e2e(rows_pid=pid, case=case, fail=live == "failed")
    ds = c["overruled"]["dataset_check"]
    assert (ds["status"], ds["grade"], ds["needs_check_edges"], ds["statement"] is not None) == (
        st, grade, n_check, has_stmt)
    assert ds["dataset_has_conflict"] is ("conflict" in statuses)
    # #146: the 92다17754 fixture's scan reads 2013므2250's undirected 변경 declaration -> one more reason, same verdict
    extra = ["overruling_generic_declaration"] if live == "none" else []
    assert c["verdict"] == verdict and c["reasons"] == extra + reasons


def test_manual_edge_keeps_quote_and_span_and_statement_notes(monkeypatch, tmp_path):
    e = v02("manual", tags=["list_open", "wording_not_overrule"], quote="종래 판결들은 더 이상 효력을 유지할 수 없다",
            quote_span={"field": "full_text", "start": 1200, "end": 1300, "x": 1})
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    ds = og.dataset_check([KEY], None)
    got = ds["edges"][0]
    assert got["quote"] == e["quote"] and got["quote_span"] == {"field": "full_text", "start": 1200, "end": 1300}
    keys = list(got)
    assert keys.index("quote") < keys.index("manual")   # quote first, then manual.basis_quote
    st = ds["statement"]
    assert "데이터셋이 변경 판결로 추정한 것: 2013므2250" in st and "변경 판결로 적힌" not in st
    hint = (' 확정하려면 prec_search(nb="2013므2250")로 판례일련번호를 찾아 '   # #157: no id known here; manual: the body
            'prec_service(id=<판례일련번호>, sections="full", max_chars=20000)로 2013므2250 판결을 열어 '
            "수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요. "
            "본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요. nb로 찾지 못하면(결합사건의 뒤 번호일 수 있음) 그 결합사건의 첫 번호로 검색하세요.")
    assert st.endswith("수동 판단 간선: 판결문에 '변경·폐기' 표현 없음, 대상 목록이 '등'으로 열려 있음, 변호사 검토 전." + hint)
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g2.jsonl", v02("manual", tags=[]))))
    assert og.dataset_check([KEY], None)["statement"].endswith("수동 판단 간선: 변호사 검토 전." + hint)
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g3.jsonl", v02("single_source", tags=["list_open"]))))
    assert "수동 판단 간선" not in og.dataset_check([KEY], None)["statement"]
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g4.jsonl", edge())))   # v0.1 line: no quote_span
    assert og.dataset_check([KEY], None)["edges"][0]["quote_span"] is None


# ---- #132 review follow-ups: span types (S1), empty block list warning (N1) -----------------------------------

@pytest.mark.parametrize("start,end,want", [
    (10, 60, (10, 60)), (0, 0, (0, 0)), (True, False, (None, None)), ("10", 60.0, (None, None)),
    (None, [1], (None, None)), ({"a": 1}, -1, (None, -1)),
])
def test_span_start_end_only_ints(monkeypatch, tmp_path, start, end, want):
    m = {**MANUAL, "basis_span": {"field": "full_text", "start": start, "end": end}}
    e = v02("manual", manual=m, quote_span={"field": 3, "start": start, "end": end})
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    got = og.dataset_check([KEY], None)["edges"][0]
    assert (got["quote_span"]["start"], got["quote_span"]["end"]) == want and got["quote_span"]["field"] is None
    assert got["manual"]["basis_span"] == {"field": "full_text", "start": want[0], "end": want[1]}


@pytest.mark.parametrize("content", ["", "# only a comment\n\n", "﻿", "﻿\n# c\n"])
def test_empty_block_list_warns_and_blocks_nothing(monkeypatch, tmp_path, caplog, content):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("single_source", edge_id=BAD1))))
    b = tmp_path / "block.txt"
    b.write_text(content, encoding="utf-8")
    monkeypatch.setenv(og.BLOCK_ENV_VAR, str(b))
    with caplog.at_level(logging.WARNING):
        ds = og.dataset_check([KEY], None)
    assert ds["blocked_edges"] == 0 and len(ds["edges"]) == 1
    assert any("lists no edge_id" in r.getMessage() and r.levelno == logging.WARNING for r in caplog.records)


# ---- #157: the next call that settles a 확인 필요 answer ------------------------------------------------

def _ing(case_no, decided_on="2020-01-01"):
    return {"case_no": case_no, "decided_on": decided_on, "en_banc": True, "court": "대법원"}


DECL = "이 판례를 변경·폐기 대상으로 적었는지 확인하세요."
MANUAL_CHECK = "수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요."
PAGED = " 본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요."
BODY = 'sections="full", max_chars=20000'
JOINED = " nb로 찾지 못하면(결합사건의 뒤 번호일 수 있음) 그 결합사건의 첫 번호로 검색하세요."
OFFSET_BACK = " 이 쪽에 basis_quote가 없으면 offset 없이 처음부터 읽으세요."
HEAD_REF = ("데이터셋에 검증되지 않은 판례 변경 간선(단일 출처(참조판례 변경 표시만) 1건; 데이터셋이 변경 판결로 추정한 것: "
            "2013므2250)이 있습니다. 확인 필요 등급이며 이 간선만으로 변경 여부를 정하지 않습니다. 원문을 확인하세요.")


def test_needs_check_statement_names_the_call_by_case_number_without_an_id(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("single_source"))))
    st = og.dataset_check([KEY], ps.NONE_FOUND)["statement"]
    assert st == HEAD_REF + (' 확정하려면 prec_search(nb="2013므2250")로 판례일련번호를 찾아 '
                             f'prec_service(id=<판례일련번호>, sections="summary")로 2013므2250 판결을 열어 {DECL}{JOINED}')
    # a declaration-only edge (no 참조판례 marker path): the declaration is in the body, so one body page
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g2.jsonl", v02("single_source", method="declaration:D1",
                                                                         paths=["declaration"]))))
    st = og.dataset_check([KEY], ps.NONE_FOUND)["statement"]
    assert "단일 출처(변경 선언 문장만) 1건" in st
    assert st.endswith(f"prec_service(id=<판례일련번호>, {BODY})로 2013므2250 판결을 열어 {DECL}{PAGED}{JOINED}")


def test_manual_edge_asks_about_the_basis_not_about_written_wording(monkeypatch, tmp_path):
    # S1: a manual edge (wording_not_overrule: no 변경·폐기 wording in the decision) must not be asked "적었는지"
    span = {"field": "full_text", "start": 5000, "end": 5100}
    e = v02("manual", tags=["wording_not_overrule"], manual={**MANUAL, "basis_span": span})
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    ds = og.dataset_check([KEY], ps.NONE_FOUND, known_ids={(2013, "므", 2250): "187486"})
    assert ds["statement"].endswith(
        "수동 판단 간선: 판결문에 '변경·폐기' 표현 없음, 변호사 검토 전. 확정하려면 "
        'prec_service(id="187486", sections="full", offset=4000, max_chars=20000)로 2013므2250 판결을 열어 '
        f"{MANUAL_CHECK}{PAGED}{OFFSET_BACK}")
    assert "적었는지" not in ds["statement"]
    steps = ps.edge_next_steps(ds["edges"], {(2013, "므", 2250): "187486"})
    assert ps.public_steps(steps) == [{"tool": "prec_service", "case_number": "2013므2250", "args": {
        "id": "187486", "sections": "full", "offset": 4000, "max_chars": 20000}}]
    # the dataset_check keys and every other value are unchanged; only the statement gains the sentence
    plain = og.dataset_check([KEY], ps.NONE_FOUND)
    assert set(ds) == set(plain) and {**ds, "statement": None} == {**plain, "statement": None}


def test_mixed_kinds_each_get_their_own_check(monkeypatch, tmp_path):
    lines = [v02("single_source", overruling=_ing("2015다1"), edge_id="a"),
             v02("manual", overruling=_ing("2016다2"), edge_id="b")]
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *lines)))
    st = og.dataset_check([KEY], ps.NONE_FOUND)["statement"]
    # edges come in dataset_check order (manual before single_source)
    assert st.endswith(f' 확정하려면 prec_search(nb="2016다2")로 판례일련번호를 찾아 prec_service(id=<판례일련번호>, {BODY})로 '
                       f'2016다2 판결을 열어 {MANUAL_CHECK} 또 prec_search(nb="2015다1")로 판례일련번호를 찾아 '
                       f'prec_service(id=<판례일련번호>, sections="summary")로 2015다1 판결을 열어 {DECL}{PAGED}{JOINED}')


def test_needs_check_statement_caps_the_calls_at_three(monkeypatch, tmp_path):
    lines = [v02("single_source", overruling=_ing(no), edge_id=f"e{i}")
             for i, no in enumerate(["2015다1", "2016다2", "2017다3", "2018다4", "2016다2"])]   # one repeat
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *lines)))
    ds = og.dataset_check([KEY], ps.NONE_FOUND, known_ids={(2016, "다", 2): "22"})
    st = ds["statement"]
    then = 'prec_service(id=<판례일련번호>, sections="summary")'
    assert st.endswith(f" 확정하려면 다음 판결을 열어 {DECL[:-1]}: "
                       f'2015다1(prec_search(nb="2015다1")로 판례일련번호를 찾은 뒤 {then}), '
                       '2016다2(prec_service(id="22", sections="summary")), '
                       f'2017다3(prec_search(nb="2017다3")로 판례일련번호를 찾은 뒤 {then}).{JOINED} '
                       "여기 적지 않은 확인 1건도 dataset_check.edges에서 같은 방법으로 확인하세요.")
    assert 'nb="2018다4"' not in st and "next_offset" not in st
    steps = ps.edge_next_steps([e for e in ds["edges"] if e["grade"] == "needs_check"], {(2016, "다", 2): "22"})
    assert [s["case_number"] for s in steps] == ["2015다1", "2016다2", "2017다3", "2018다4"]   # deduped, uncapped
    assert ps.public_steps(steps)[0] == {"tool": "prec_search", "args": {"nb": "2015다1"}, "case_number": "2015다1",
                                         "then": {"tool": "prec_service", "args": {"sections": "summary"}}}


def test_no_steps_when_the_live_scan_found_it_or_next_to_a_conflict(monkeypatch, tmp_path):
    # S2: live_only (the live scan already found the overruling) and conflict_in_dataset name no call
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("single_source"))))
    ds = og.dataset_check([KEY], ps.OVERRULED_FOUND, ["2013므2250"])
    assert ds["status"] == "live_only" and ds["statement"] == HEAD_REF
    ds = og.dataset_check([KEY], ps.OVERRULED_FOUND, ["2020다9"])   # another overruling decision: still none
    assert ds["status"] == "live_only" and ds["statement"] == HEAD_REF
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g2.jsonl", v02("single_source", edge_id="a"),
                                             v02("conflict", edge_id="b"))))
    ds = og.dataset_check([KEY], ps.NONE_FOUND)
    assert ds["status"] == "conflict_in_dataset" and ds["statement"] == HEAD_REF
    assert ps.dataset_note_steps(ps.NONE_FOUND, ds) == []
    assert ps.dataset_note(ps.NONE_FOUND, ds) == (" 로컬 데이터셋(dataset_check, 초안)에는 이 판례의 서로 다른 기록이 있습니다"
                                                 "(status conflict_in_dataset) — 원문을 확인하세요(확인 필요).")
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g3.jsonl", v02("verified"))))
    assert og.dataset_check([KEY], ps.OVERRULED_FOUND, ["2013므2250"])["statement"] is None
    assert ps.dataset_note_steps(ps.OVERRULED_FOUND, {"status": "dataset_only", "edges": []}) == []


def test_joined_overruling_numbers_are_one_step_by_the_first_number():
    # S3 / N1: "2010다1, 2010다2" and "2010다2" are one decision; nb is the index form of the first number
    edges = [{"overruling": _ing("2010다1, 2010다2"), "paths": ["ref_mark"], "status": "single_source"},
             {"overruling": _ing("2010다2"), "paths": ["ref_mark"], "status": "single_source"},
             {"overruling": _ing("1995다3"), "paths": ["ref_mark"], "status": "single_source"},
             {"overruling": _ing("대법원 전원합의체 판결"), "paths": ["ref_mark"], "status": "single_source"}]
    steps = ps.public_steps(ps.edge_next_steps(edges))
    assert [(s["case_number"], s["args"]) for s in steps] == [("2010다1", {"nb": "2010다1"}),
                                                              ("1995다3", {"nb": "95다3"})]


def test_ids_match_on_the_decision_date_too():
    # S4: two rows of the same number with different dates; an edge takes the id of the row with its date
    known = ps.response_ids([{"case_number": "2015다1", "id": "11", "decision_date": "20150101"},
                             {"case_number": "2015다1", "id": "12", "decision_date": "20200101"}])
    pick = lambda d: ps.public_steps(ps.edge_next_steps(   # noqa: E731
        [{"overruling": _ing("2015다1", d), "paths": ["ref_mark"], "status": "single_source"}], known))[0]
    assert pick("2020-01-01")["args"] == {"id": "12", "sections": "summary"}
    assert pick("2015-01-01")["args"] == {"id": "11", "sections": "summary"}
    assert pick("2019-01-01") == {"tool": "prec_search", "args": {"nb": "2015다1"}, "case_number": "2015다1",
                                  "then": {"tool": "prec_service", "args": {"sections": "summary"}}}
    # S3': no edge date leaves two ids: no guess, the case-number lookup decides
    assert pick(None)["tool"] == "prec_search"
    # an undated row next to a dated one: both pass the date filter, two ids -> no id
    mixed = ps.response_ids([{"case_number": "2015다1", "id": "11"},
                             {"case_number": "2015다1", "id": "12", "decision_date": "20200101"}])
    one = lambda d, k: ps.public_steps(ps.edge_next_steps(   # noqa: E731
        [{"overruling": _ing("2015다1", d), "paths": ["ref_mark"], "status": "single_source"}], k))[0]
    assert one("2020-01-01", mixed)["tool"] == "prec_search"
    assert one("2019-01-01", mixed)["args"]["id"] == "11"   # only the undated row is left
    assert one(None, ps.response_ids([{"case_number": "2015다1", "id": "11", "decision_date": "20150101"}]))[
        "args"]["id"] == "11"   # one row: its id
    # N7: an id string "None" is no id
    assert ps.response_ids([{"case_number": "2015다1", "id": "None"}]) == {}
    assert ps.lead_next_steps([{"source": {"case_number": "2015다1", "id": "None"},
                                "wording": "unparsed_change_declaration"}])[0]["tool"] == "prec_search"


def test_a_marker_edge_whose_decision_was_scanned_opens_the_body():
    # N6: the scan read that decision's 참조판례 and found no marker for this case: the summary would show nothing new
    edge_ = {"overruling": _ing("2015다1", "2015-01-01"), "paths": ["ref_mark"], "status": "single_source"}
    row = {"case_number": "2015다1", "id": "11", "decision_date": "20150101"}
    assert ps.edge_next_steps([edge_], ps.response_ids([row]))[0]["args"] == {"id": "11", "sections": "summary"}
    assert ps.edge_next_steps([edge_], ps.response_ids(scanned=[row]))[0]["args"] == {
        "id": "11", "sections": "full", "max_chars": 20000}


def _clean_edge(no, decided_on, status_="single_source"):
    return v02(status_, overruled="92다17754", overruling=_ing(no, decided_on), edge_id=f"x-{no}")


def test_ids_come_from_every_row_list_of_the_response(monkeypatch, tmp_path, status):
    st, _ = status
    hint = lambda no, pid, args="sections=\"summary\"": (   # noqa: E731
        f' 확정하려면 prec_service(id="{pid}", {args})로 {no} 판결을 열어 {DECL}')
    # later_non_en_banc_citing_not_scanned: 2002스36 is cited later but not read
    monkeypatch.setitem(ts.LISTS, ("q", "92다17754"), [ts.R_2013, ts.R_2002])
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "a.jsonl", _clean_edge("2002스36", "2002-08-28"))))
    get_cache().invalidate()
    out = st(case_number="92다17754")
    assert out["overruling_status"] == ps.NONE_FOUND and out["statement"].endswith(hint("2002스36", "81848"))
    assert out["next_step"][0]["args"]["id"] == "81848"
    # unscannable: 2013므2250's body is not served (incomplete_search); its id is in searched_scope.unscannable
    monkeypatch.setitem(ts.LISTS, ("q", "92다17754"), [ts.R_2013])
    monkeypatch.setattr(ts.FakeClient, "body_missing", {"187486"})
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "b.jsonl", _clean_edge("2013므2250", "2014-07-16"))))
    get_cache().invalidate()
    out = st(case_number="92다17754")
    assert out["overruling_status"] == ps.INCOMPLETE and out["statement"].endswith(hint("2013므2250", "187486"))
    # not_scanned_en_banc: max_scan=1 reads 2016다5 first (same case kind), 2013므2250 is left unread
    monkeypatch.setattr(ts.FakeClient, "body_missing", set())
    monkeypatch.setitem(ts.LISTS, ("q", "92다17754"),
                        [ts.R_2013, ts.row("2016다5", "2016.01.01", "555", kind="전원합의체 판결")])
    get_cache().invalidate()
    out = st(case_number="92다17754", max_scan=1)
    assert out["searched_scope"]["not_scanned_en_banc"][0]["id"] == "187486"
    assert out["overruling_status"] == ps.INCOMPLETE and out["statement"].endswith(hint("2013므2250", "187486"))


def test_error_path_names_the_call_by_case_number(monkeypatch, tmp_path, status):
    st, _ = status
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("manual", overruled="92다17754"))))
    tsvc.Fake.fail_search = True
    get_cache().invalidate()
    out = st(case_number="92다17754")
    assert out["status"] == "error" and "next_step" not in out
    assert out["dataset_check"]["statement"].endswith(
        f' 확정하려면 prec_search(nb="2013므2250")로 판례일련번호를 찾아 prec_service(id=<판례일련번호>, {BODY})로 '
        f"2013므2250 판결을 열어 {MANUAL_CHECK}{PAGED}{JOINED}")


def test_overruled_found_with_a_dataset_is_unchanged(monkeypatch, tmp_path, status):
    st, _ = status
    base = st(case_number="94므1713")
    assert base["overruling_status"] == ps.OVERRULED_FOUND and "next_step" not in base
    for edge_status in ("verified", "manual"):
        monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / f"{edge_status}.jsonl", v02(edge_status))))
        get_cache().invalidate()
        out = st(case_number="94므1713")
        assert out["statement"] == base["statement"] and "next_step" not in out
        assert "확정하려면" not in (out["dataset_check"]["statement"] or "")


def test_a_manual_offset_never_replaces_the_other_check_of_the_same_decision():
    # S2': a ref_mark edge and a manual edge (basis far into the body) of one decision are two steps: the summary
    # (참조판례, dropped on an offset page) and the manual page; the offset is never the only call
    span = {"field": "full_text", "start": 30000, "end": 30100}
    edges = [{"overruling": _ing("2015다1"), "paths": ["ref_mark"], "status": "single_source"},
             {"overruling": _ing("2015다1"), "paths": ["manual"], "status": "manual",
              "manual": {**MANUAL, "basis_span": span}}]
    steps = ps.edge_next_steps(edges, {(2015, "다", 1): "11"})
    assert ps.public_steps(steps) == [
        {"tool": "prec_service", "args": {"id": "11", "sections": "summary"}, "case_number": "2015다1"},
        {"tool": "prec_service", "args": {"id": "11", "sections": "full", "offset": 29000, "max_chars": 20000},
         "case_number": "2015다1"}]
    assert ps.next_step_sentence(steps, "dataset_check.edges") == (
        f' 확정하려면 prec_service(id="11", sections="summary")로 2015다1 판결을 열어 {DECL}'
        f' 또 prec_service(id="11", sections="full", offset=29000, max_chars=20000)로 2015다1 판결을 열어 {MANUAL_CHECK}'
        f"{PAGED}{OFFSET_BACK}")
    # a declaration-only edge plus the manual one: the body from the start stays a call of its own
    edges[0]["paths"] = ["declaration"]
    args = [s["args"] for s in ps.public_steps(ps.edge_next_steps(edges, {(2015, "다", 1): "11"}))]
    assert args == [{"id": "11", "sections": "full", "max_chars": 20000},
                    {"id": "11", "sections": "full", "offset": 29000, "max_chars": 20000}]
    # two manual edges of one decision: the earliest page, and from the start when one has no body offset
    m2 = {**edges[1], "manual": {**MANUAL, "basis_span": {"field": "full_text", "start": 12000, "end": 1}}}
    assert ps.edge_next_steps([edges[1], m2])[0]["then"]["args"]["offset"] == 11000
    m3 = {**edges[1], "manual": {**MANUAL, "basis_span": None}}
    assert "offset" not in ps.edge_next_steps([edges[1], m3])[0]["then"]["args"]


def test_manual_span_in_the_reference_list_opens_the_summary_and_a_body_offset_comes_with_a_way_back():
    ref = {"overruling": _ing("2015다1"), "paths": ["manual"], "status": "manual",
           "manual": {**MANUAL, "basis_span": {"field": "referenced_precedents_raw", "start": 40, "end": 90}}}
    steps = ps.edge_next_steps([ref], {(2015, "다", 1): "11"})
    assert ps.public_steps(steps)[0]["args"] == {"id": "11", "sections": "summary"}
    assert ps.next_step_sentence(steps, "x") == (
        f' 확정하려면 prec_service(id="11", sections="summary")로 2015다1 판결을 열어 {MANUAL_CHECK}')
    # a span past any real body length still gets its page; the sentence says to read from the start if it is empty
    far = {**ref, "manual": {**MANUAL, "basis_span": {"field": "full_text", "start": 900000, "end": 900050}}}
    steps = ps.edge_next_steps([far], {(2015, "다", 1): "11"})
    assert steps[0]["args"]["offset"] == 899000
    assert ps.next_step_sentence(steps, "x").endswith(f"{MANUAL_CHECK}{PAGED}{OFFSET_BACK}")
    near = {**ref, "manual": {**MANUAL, "basis_span": {"field": "full_text", "start": 999, "end": 1050}}}
    assert "offset" not in ps.edge_next_steps([near], {(2015, "다", 1): "11"})[0]["args"]   # within the margin


def _decl(no):
    return {"overruling": _ing(no), "paths": ["declaration"], "status": "single_source"}


def _man(no):
    return {"overruling": _ing(no), "paths": ["manual"], "status": "manual", "manual": {**MANUAL, "basis_span": None}}


@pytest.mark.parametrize("edges,hidden", [
    ([_decl("2013므2250"), _man("2013므2250"), _decl("2014다1"), _man("2014다1")], 1),   # 2014다1 manual hidden
    ([_decl("2015다1"), _decl("2016다2"), _decl("2017다3"), _man("2015다1")], 1),        # A manual hidden
])
def test_the_cap_counts_hidden_checks_even_of_a_named_decision(edges, hidden):
    steps = ps.edge_next_steps(edges)
    assert len(steps) == 4 and len(ps.public_steps(steps)) == 3
    st = ps.next_step_sentence(steps, "dataset_check.edges")
    assert st.endswith(f" 여기 적지 않은 확인 {hidden}건도 dataset_check.edges에서 같은 방법으로 확인하세요.")
    assert st.count("확인하세요") == len({s["_kind"] for s in steps[:3]}) + 1   # one check per kind shown, plus the rest


# ---- #159: the edge's own 판례일련번호 (overruling.prec_seq) names the call when no response row does ----------------

def _seq_ing(seq, case_no="2013므2250", decided_on="2014-07-16"):
    return {"case_no": case_no, "decided_on": decided_on, "en_banc": True, "court": "대법원", "prec_seq": seq}


@pytest.mark.parametrize("seq,want", [("999", "999"), (999, "999"), (" 187486 ", "187486"), ("", None), (None, None),
                                      ("abc", None), ("12a", None), (True, None), (1.5, None), ("1" * 13, None),
                                      ("0", None), ("0123", None), (0, None), (-5, None), ("1" * 12, "1" * 12)])
def test_loader_keeps_a_usable_prec_seq_only(monkeypatch, tmp_path, seq, want):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("single_source", overruling=_seq_ing(seq)))))
    ing = og.dataset_check([KEY], ps.NONE_FOUND)["edges"][0]["overruling"]
    assert ing.get("prec_seq") == want and ("prec_seq" in ing) is bool(want)   # additive: absent when unusable
    assert {k: v for k, v in ing.items() if k != "prec_seq"} == {"case_no": "2013므2250", "decided_on": "2014-07-16",
                                                                 "en_banc": True}


def test_hint_uses_the_edge_id_when_the_response_has_no_matching_row(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("single_source", overruling=_seq_ing("999")))))
    ds = og.dataset_check([KEY], ps.NONE_FOUND)
    assert ds["statement"] == HEAD_REF + (' 확정하려면 prec_service(id="999", sections="summary")로 2013므2250 판결을 열어 '
                                          f"{DECL}")
    assert "prec_search" not in ds["statement"] and JOINED not in ds["statement"]
    steps = ps.dataset_note_steps(ps.NONE_FOUND, ds)
    assert ps.public_steps(steps) == [{"tool": "prec_service", "args": {"id": "999", "sections": "summary"},
                                       "case_number": "2013므2250"}]


def test_a_response_resolved_id_still_wins_over_the_edge_id(monkeypatch, tmp_path):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", v02("single_source", overruling=_seq_ing("999")))))
    ds = og.dataset_check([KEY], ps.NONE_FOUND, known_ids={(2013, "므", 2250): "187486"})
    assert 'prec_service(id="187486", sections="summary")' in ds["statement"] and '"999"' not in ds["statement"]
    # S4 unchanged: a dated row with the edge's date wins; when the date filter leaves no id or two, the edge id
    known = ps.response_ids([{"case_number": "2015다1", "id": "11", "decision_date": "20150101"},
                             {"case_number": "2015다1", "id": "12", "decision_date": "20200101"}])
    e = lambda d: {"overruling": {**_ing("2015다1", d), "prec_seq": "77"}, "paths": ["ref_mark"],   # noqa: E731
                   "status": "single_source"}
    assert ps.edge_next_steps([e("2020-01-01")], known)[0]["args"]["id"] == "12"
    assert ps.edge_next_steps([e(None)], known)[0]["args"]["id"] == "77"          # two ids left
    assert ps.edge_next_steps([e("2019-01-01")], known)[0]["args"]["id"] == "77"  # no row of that date


def test_an_edge_id_the_response_gives_to_another_case_is_dropped():
    # S2a: the response holds the edge's prec_seq as the id of another case number: the id and the edge disagree, so
    # the case number (the key) decides through prec_search
    edge_ = {"overruling": {**_ing("2015다1"), "prec_seq": "77"}, "paths": ["ref_mark"], "status": "single_source"}
    other = ps.response_ids([{"case_number": "2016다9", "id": "77", "decision_date": "20160101"}])
    assert ps.public_steps(ps.edge_next_steps([edge_], other))[0]["tool"] == "prec_search"
    # the same id mapped to the edge's own number (also as a joined number) keeps it
    own = ps.response_ids([{"case_number": "2014다3, 2015다1", "id": "77", "decision_date": "20150101"}])
    assert ps.edge_next_steps([edge_], own)[0]["args"]["id"] == "77"
    # an id the response does not hold at all is kept (#159)
    assert ps.edge_next_steps([edge_], other | ps.response_ids([]))[0]["tool"] == "prec_search"
    assert ps.edge_next_steps([edge_], {})[0]["args"]["id"] == "77"


@pytest.mark.parametrize("seq", [None, "", "None", "  "])
def test_a_missing_or_empty_prec_seq_falls_back_to_prec_search(seq):
    edge_ = {"overruling": {**_ing("2015다1"), "prec_seq": seq}, "paths": ["ref_mark"], "status": "single_source"}
    assert ps.public_steps(ps.edge_next_steps([edge_]))[0] == {
        "tool": "prec_search", "args": {"nb": "2015다1"}, "case_number": "2015다1",
        "then": {"tool": "prec_service", "args": {"sections": "summary"}}}


def test_an_edge_id_that_the_scan_read_opens_the_body_and_a_manual_edge_uses_it_too():
    # the edge id is a row the live scan read in full: as for a row-resolved id (N6), the summary shows nothing new
    rows = [{"case_number": "2015다1", "id": "11", "decision_date": "20150101"},
            {"case_number": "2015다1", "id": "12", "decision_date": "20200101"}]
    known = ps.response_ids(scanned=rows)
    edge_ = {"overruling": {**_ing("2015다1", None), "prec_seq": "11"}, "paths": ["ref_mark"], "status": "single_source"}
    assert ps.edge_next_steps([edge_], known)[0]["args"] == {"id": "11", "sections": "full", "max_chars": 20000}
    man = {"overruling": {**_ing("2015다1"), "prec_seq": "55"}, "paths": ["manual"], "status": "manual",
           "manual": {**MANUAL, "basis_span": {"field": "full_text", "start": 5000, "end": 1}}}
    assert ps.public_steps(ps.edge_next_steps([man]))[0] == {
        "tool": "prec_service", "args": {"id": "55", "sections": "full", "offset": 4000, "max_chars": 20000},
        "case_number": "2015다1"}


def test_prec_status_names_the_edge_id_end_to_end(monkeypatch, tmp_path, status):
    st, _ = status
    base = st(case_number="92다17754")
    # 2002스36 is not a row of this response: without the edge id the hint is prec_search(nb="2002스36")
    e = v02("single_source", overruled="92다17754", overruling=_seq_ing("81848", "2002스36", "2002-08-28"))
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", e)))
    get_cache().invalidate()
    out = st(case_number="92다17754")
    assert out["next_step"] == [{"tool": "prec_service", "args": {"id": "81848", "sections": "summary"},
                                 "case_number": "2002스36"}]
    assert out["statement"].endswith(' 확정하려면 prec_service(id="81848", sections="summary")로 2002스36 판결을 열어 '
                                     f"{DECL}")
    assert out["overruling_status"] == base["overruling_status"] and out["upstream_calls"] == base["upstream_calls"]
    assert out["dataset_check"]["edges"][0]["overruling"]["prec_seq"] == "81848"
