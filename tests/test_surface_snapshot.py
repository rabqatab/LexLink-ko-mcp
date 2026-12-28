"""tools/list (and the rest of the listed surface) is unchanged by the mcp 1.26 -> 2.x port.

Opt-in (needs git, uv and a network or uv cache for the reference environment):

    LEXLINK_SNAPSHOT_REF=origin/main uv run pytest tests/test_surface_snapshot.py

The reference ref is exported with ``git archive`` into a temporary directory and snapshotted
there with its own locked environment (e.g. mcp 1.26); the working tree is snapshotted with the
current environment; both over the same 2025-11-25 wire (tests/surface_snapshot.py). The only
difference allowed is a field the SDK legitimately dropped, listed in ALLOWED_DIFFS.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REF = os.getenv("LEXLINK_SNAPSHOT_REF", "").strip()

# mcp 1.26 sent "experimental": {} in the initialize capabilities; mcp 2.x omits the empty
# object. Nothing else may differ (tools, schemas, descriptions, annotations, _meta policy,
# prompts, resources, templates, serverInfo, instructions).
ALLOWED_DIFFS = {("initialize", "capabilities", "experimental")}

# Tools added after the reference ref (append the new names here, e.g. #65's citation_verdicts).
# They must be exactly the tools the working tree has beyond the reference; everything else
# is compared in full. initialize.instructions lists them, so that one text may differ.
EXPECTED_NEW_TOOLS = ["law_info", "upcoming_changes", "law_hierarchy", "article_penalties", "annex_as_of"]
ALLOWED_DIFFS = ALLOWED_DIFFS | {("initialize", "instructions")}

# #102: the four article tools gained the optional `include_raw` parameter (and its description line).
for _t in ("law_josub", "eflaw_josub", "law_service", "eflaw_service"):
    ALLOWED_DIFFS |= {("tools/list", "tools", _t, "inputSchema", "properties", "include_raw"),
                      ("tools/list", "tools", _t, "description")}

# #109: article_penalties describes the new prosecution_conditions field (description only; schema, meta unchanged).
ALLOWED_DIFFS |= {("tools/list", "tools", "article_penalties", "description")}
# #108: article_amendment_diff gained law_name/as_of_old/as_of_new (mst_old/mst_new/article now optional in the
# schema, checked at call time), a new description and upstream_calls 5 (hard cap); law_amendment_summary's description
# names mst_later_effective_dates and its date_basis text is shorter (tools/list size ceiling).
ALLOWED_DIFFS |= {("tools/list", "tools", "article_amendment_diff", "inputSchema"),
                  ("tools/list", "tools", "article_amendment_diff", "description"),
                  ("tools/list", "tools", "article_amendment_diff", "_meta", "lexlink/policy", "upstream_calls"),
                  ("tools/list", "tools", "article_amendment_diff", "_meta", "lexlink/policy", "notes"),
                  ("tools/list", "tools", "law_amendment_summary", "description"),
                  ("tools/list", "tools", "law_amendment_summary", "inputSchema", "properties", "date_basis",
                   "description")}
# #107: law_constitutional_check describes the new 한정위헌 / 한정합헌 outcomes.
ALLOWED_DIFFS |= {("tools/list", "tools", "law_constitutional_check", "description")}
# #132: prec_status names dataset_check's new status dataset_needs_check, grade and statement (2 bytes shorter).
ALLOWED_DIFFS |= {("tools/list", "tools", "prec_status", "description")}
# #146: prec_service's check_overruled text drops the double negative for not_found_in_scan (same length).
ALLOWED_DIFFS |= {("tools/list", "tools", "prec_service", "description")}
# #118: lstrm_rlt_jo_search pages its nested 연계법령 list (new optional offset/limit, description, policy notes).
# #121: aiSearch says it cannot page and that rows over the size limit become compact (description only).
ALLOWED_DIFFS |= {("tools/list", "tools", "lstrm_rlt_jo_search", "inputSchema", "properties", "offset"),
                  ("tools/list", "tools", "lstrm_rlt_jo_search", "inputSchema", "properties", "limit"),
                  ("tools/list", "tools", "lstrm_rlt_jo_search", "description"),
                  ("tools/list", "tools", "lstrm_rlt_jo_search", "_meta", "lexlink/policy", "notes"),
                  ("tools/list", "tools", "aiSearch", "description")}
# tools/list size ceiling (room for #124's annex_as_of): the three sibling linkage tools drop the Args line for
# `ctx`, which is injected by the server and is not in their input schema (description only).
ALLOWED_DIFFS |= {("tools/list", "tools", t, "description")
                  for t in ("lstrm_rlt_search", "dlytrm_rlt_search", "jo_rlt_lstrm_search")}
# #124: article_penalties gained the optional `as_of` parameter (and its description line); annex_as_of is new.
ALLOWED_DIFFS |= {("tools/list", "tools", "article_penalties", "inputSchema", "properties", "as_of"),
                  ("tools/list", "tools", "article_penalties", "_meta", "lexlink/policy", "notes")}
# #153: prec_status's target lookup reads up to 2 more nb pages (policy notes: 사건번호 확인 1~4; maximum unchanged).
ALLOWED_DIFFS |= {("tools/list", "tools", "prec_status", "_meta", "lexlink/policy", "notes"),
                  ("tools/list", "tools", "prec_search", "description"),   # nb: exact_case_number_match line
                  ("tools/list", "tools", "citation_verdicts", "_meta", "lexlink/policy", "notes")}   # 판례 1~6회


def _diff(a, b, path=()):
    if path in ALLOWED_DIFFS:
        return []
    if type(a) is not type(b):
        return [(path, a, b)]
    if isinstance(a, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            if (*path, k) in ALLOWED_DIFFS:
                continue
            if k not in a or k not in b:
                out.append(((*path, k), a.get(k, "<missing>"), b.get(k, "<missing>")))
            else:
                out += _diff(a[k], b[k], (*path, k))
        return out
    if isinstance(a, list):
        if len(a) != len(b):
            return [(path, f"len {len(a)}", f"len {len(b)}")]
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _diff(x, y, (*path, x.get("name", i) if isinstance(x, dict) else i))
        return out
    return [] if a == b else [(path, a, b)]


def test_diff_helper_allows_only_listed_fields():
    a = {"initialize": {"capabilities": {"experimental": {}, "tools": {}}}, "tools/list": {"tools": [{"name": "x", "d": 1}]}}
    b = {"initialize": {"capabilities": {"tools": {}}}, "tools/list": {"tools": [{"name": "x", "d": 2}]}}
    assert _diff(a, b) == [(("tools/list", "tools", "x", "d"), 1, 2)]


@pytest.mark.slow
@pytest.mark.skipif(not REF, reason="set LEXLINK_SNAPSHOT_REF=<git ref> to compare against a reference")
def test_surface_identical_to_reference(tmp_path):
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    archive = subprocess.run(["git", "-C", str(ROOT), "archive", REF], check=True, capture_output=True).stdout
    subprocess.run(["tar", "-x", "-C", str(ref_dir)], input=archive, check=True)
    script = ROOT / "tests" / "surface_snapshot.py"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LEXLINK_", "VIRTUAL_ENV")) and k != "OC"}
    subprocess.run(["uv", "run", "--frozen", "--project", str(ref_dir), "python", str(script),
                    str(tmp_path / "ref.json"), str(tmp_path / "ref-logs")],
                   cwd=ref_dir, env=env, check=True, capture_output=True, timeout=600)
    subprocess.run([sys.executable, str(script), str(tmp_path / "cur.json"), str(tmp_path / "cur-logs")],
                   cwd=ROOT, env=env, check=True, capture_output=True, timeout=300)
    ref = json.loads((tmp_path / "ref.json").read_text())
    cur = json.loads((tmp_path / "cur.json").read_text())
    ref_names = {t["name"] for t in ref["tools/list"]["tools"]}
    cur_names = {t["name"] for t in cur["tools/list"]["tools"]}
    new_names = cur_names - ref_names
    assert new_names <= set(EXPECTED_NEW_TOOLS) and not (ref_names - cur_names), (new_names, ref_names - cur_names)
    cur["tools/list"]["tools"] = [t for t in cur["tools/list"]["tools"] if t["name"] not in new_names]
    assert _diff(ref, cur) == []
