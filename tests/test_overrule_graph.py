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
    assert set(e) == {"overruling", "scope", "quote", "status", "sources", "dataset_version"}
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
    (["single_source"], ps.NONE_FOUND, "not_in_dataset"),
    (["conflict"], ps.NONE_FOUND, "conflict_in_dataset"),
    (["conflict"], ps.OVERRULED_FOUND, "conflict_in_dataset"),
    (["verified", "conflict"], ps.OVERRULED_FOUND, "conflict_in_dataset"),
])
def test_status_matrix(monkeypatch, tmp_path, statuses, live, expect):
    monkeypatch.setenv(og.ENV_VAR, str(write(tmp_path / "g.jsonl", *[edge(status=s) for s in statuses])))
    ds = og.dataset_check([KEY], live)
    assert ds["status"] == expect and len(ds["edges"]) == len(statuses)


def test_mtime_reload(monkeypatch, tmp_path):
    p = write(tmp_path / "g.jsonl", edge(status="single_source"))
    monkeypatch.setenv(og.ENV_VAR, str(p))
    assert og.dataset_check([KEY], None)["status"] == "not_in_dataset"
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


def _ds(status):
    return {"status": status, "edges": [{"status": "verified"}], "dataset_version": "v", "note": og.DRAFT_NOTE}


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
