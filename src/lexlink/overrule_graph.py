"""Optional local dataset of 판례 변경 관계 (overruling edges) used as a SECONDARY evidence source (#98).

The primary evidence stays the live law.go.kr scan in ``precedent_status``. When ``LEXLINK_OVERRULE_GRAPH``
points to a JSONL file (one edge per line), responses of ``prec_status`` and ``prec_service(check_overruled)``
gain a ``dataset_check`` and ``citation_verdicts`` flags disagreements as ``ambiguous`` (확인 필요). The dataset
alone never concludes "overruled". With the variable unset (or the file unusable) nothing changes in any response.

Grades (#132): a ``verified`` edge (both extraction paths agree) is the only one that decides ``dataset_check.status``
(``agrees*`` / ``dataset_only``). ``single_source`` (one path) and ``manual`` (a user decision on a judgment that does
not use the words 변경/폐기) edges are grade ``needs_check`` (확인 필요): without a verified or conflict edge they
give ``dataset_needs_check``; without a verified edge always a ``statement`` asking to read the original text, never
an overruling conclusion. ``conflict`` edges (the paths disagree on a detail) are grade ``conflict`` and outrank
needs_check (precedence verified > conflict > needs_check). Each edge's ``grade_reason`` says why:
``both_paths`` (verified), ``declaration_only`` / ``reference_only`` (single_source by its one path: the 변경 선언 문장 or
the 참조판례 (변경) mark), ``single_source`` (path not given), ``manual``, ``conflict``.

Block list (#132): ``LEXLINK_OVERRULE_GRAPH_BLOCK`` may name a text file of ``edge_id`` values (UTF-8, BOM allowed;
each non-blank line exactly one ``ovr-`` + 16 hex id, ``#`` comments ignored). Those lines are left out at load time and
counted (``blocked_edges`` next to ``dataset_version`` in every ``dataset_check``; null when no block list is set), so
a frozen dataset file is never edited. A block list that is set but unreadable or malformed turns the dataset off
(with a warning) rather than serve edges known to be wrong; listed ids missing from the graph are logged.

Line format (unknown fields ignored)::

    {"overruling": {"case_no", "decided_on", "en_banc", "prec_seq", ...},
     "overruled": {"case_no", "case_no_raw", "case_no_list", ...},
     "scope": "full|to_extent_inconsistent|partial|unknown", "quote": "...", "quote_span": {"field", "start", "end"},
     "sources": [...], "dataset_version": "...", "status": "verified|single_source|manual|conflict",
     "edge_id": "...", "method": "...", "paths": [...], "tags": [...],
     "manual": {"by", "decided_on", "basis", "basis_quote", "basis_span", "note"}}   # manual edges only (v0.2)

Required: an overruled case number (``case_no_list`` / ``case_no_raw`` / ``case_no``), ``overruling.case_no``, ``status``.
A line with any other ``status`` (a later dataset version) is skipped, counted per status and logged once per load.
The file is read lazily and re-read when its mtime/size changes. Lookups are local: no upstream call.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import re
import threading
from typing import Any, Iterable, Optional

from .precedent_status import CaseKey, OVERRULED_FOUND, edge_next_steps, next_step_sentence, parse_case_numbers

logger = logging.getLogger(__name__)

ENV_VAR = "LEXLINK_OVERRULE_GRAPH"
BLOCK_ENV_VAR = "LEXLINK_OVERRULE_GRAPH_BLOCK"
EDGE_ID_RE = re.compile(r"ovr-[0-9a-f]{16}")   # the only token a block list line may hold
STATUSES = ("verified", "manual", "single_source", "conflict")   # also the edge order in dataset_check
NEEDS_CHECK_STATUSES = ("single_source", "manual")
GRADES = {"verified": "verified", "manual": "needs_check", "single_source": "needs_check", "conflict": "conflict"}
SINGLE_PATH_REASONS = {"declaration": "declaration_only", "ref_mark": "reference_only"}


def _grade_reason(status: str, paths: list[str]) -> str:
    if status == "verified":
        return "both_paths"
    if status == "single_source":
        return SINGLE_PATH_REASONS.get(paths[0], "single_source") if len(paths) == 1 else "single_source"
    return status   # manual, conflict
SCOPES = ("full", "to_extent_inconsistent", "partial", "unknown")
QUOTE_MAX = 400
MAX_SOURCES = 5
SOURCE_REF_MAX = 200
TAG_MAX, TAGS_MAX = 60, 12
DRAFT_NOTE = "초안(변호사 미검수, AI 추출) 보조 근거"

# dataset_check.status
AGREES, DATASET_ONLY, LIVE_ONLY, NOT_IN_DATASET, CONFLICT = (
    "agrees", "dataset_only", "live_only", "not_in_dataset", "conflict_in_dataset")
AGREES_UNMATCHED = "agrees_unmatched"   # live says overruled but no overruling case number could be read to compare
AGREES_DIFFERENT = "agrees_different_overruling"   # both say overruled, but name different overruling decisions
NEEDS_CHECK = "dataset_needs_check"   # only single_source/manual edges and the live scan did not find the overruling


def _s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def _numbers(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [x for x in v if isinstance(x, str)]
    return []


def _short(v: Any, n: int) -> Any:
    return v[:n] + "…" if isinstance(v, str) and len(v) > n else v


def _strs(v: Any, n: int, cap: int) -> list[str]:
    return [_short(x.strip(), n) for x in v if isinstance(x, str) and x.strip()][:cap] if isinstance(v, list) else []


def _opt(v: Any, n: int) -> Optional[str]:
    return _short(_s(v), n) or None


def _int(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def _prec_seq(v: Any) -> Optional[str]:
    """The overruling decision's 판례일련번호 (#159): 1-12 digits without a leading zero (a JSON string or a non-bool
    int), else None."""
    if isinstance(v, int) and not isinstance(v, bool):
        v = str(v)
    v = _s(v)
    return v if re.fullmatch(r"[1-9]\d{0,11}", v) else None


def _span(v: Any) -> Optional[dict]:
    """{field, start, end}: field a string, start/end non-bool ints; any other value is null."""
    if not isinstance(v, dict):
        return None
    return {"field": _opt(v.get("field"), TAG_MAX), "start": _int(v.get("start")), "end": _int(v.get("end"))}


def _manual(v: Any) -> Optional[dict]:
    """The manual decision's rationale (who, when, which sentence); None when the line has no ``manual`` object."""
    if not isinstance(v, dict):
        return None
    span = _span(v.get("basis_span"))
    return {"by": _opt(v.get("by"), SOURCE_REF_MAX), "decided_on": _opt(v.get("decided_on"), SOURCE_REF_MAX),
            "basis": _opt(v.get("basis"), SOURCE_REF_MAX), "basis_quote": _opt(v.get("basis_quote"), QUOTE_MAX),
            "basis_span": span, "note": _opt(v.get("note"), QUOTE_MAX)}


class _UnknownStatus(str):
    """Marker for a structurally usable line whose ``status`` this version does not know (skipped, counted)."""


def _parse_edge(obj: Any) -> Any:
    """(compact edge, overruled case keys), ``_UnknownStatus(status)``, or None when a required field is missing/invalid."""
    if not isinstance(obj, dict):
        return None
    ing, ed = obj.get("overruling"), obj.get("overruled")
    if not isinstance(ing, dict) or not isinstance(ed, dict):
        return None
    status = _s(obj.get("status")).lower()
    ing_no = _s(ing.get("case_no"))
    if not ing_no or not status:
        return None
    if status not in STATUSES:
        return _UnknownStatus(status[:40])
    # case_no_list wins; case_no_raw / case_no only when it yields nothing. The overruling decision's own key
    # (a joined-number overruled list can quote it) is never an overruled key.
    own = set(parse_case_numbers(ing_no))
    keys: list[CaseKey] = []
    for field in ("case_no_list", "case_no_raw", "case_no"):
        for text in _numbers(ed.get(field)):
            for k in parse_case_numbers(text):
                if k not in keys and k not in own:
                    keys.append(k)
        if keys:
            break
    if not keys:
        return None
    scope = _s(obj.get("scope"))
    quote = _s(obj.get("quote"))
    if len(quote) > QUOTE_MAX:
        quote = quote[:QUOTE_MAX] + "…"
    sources = [{k: (v[:SOURCE_REF_MAX] if isinstance(v, str) else v) for k, v in x.items()}
               for x in (obj.get("sources") if isinstance(obj.get("sources"), list) else []) if isinstance(x, dict)]
    ver = obj.get("dataset_version")
    edge = {
        "overruling": {"case_no": ing_no, "decided_on": ing.get("decided_on"), "en_banc": ing.get("en_banc")},
        "scope": scope if scope in SCOPES else "unknown",
        "quote": quote,
        "quote_span": _span(obj.get("quote_span")),
        "status": status,
        "grade": GRADES[status],
        "grade_reason": None,
        "edge_id": _opt(obj.get("edge_id"), SOURCE_REF_MAX),
        "method": _opt(obj.get("method"), SOURCE_REF_MAX),
        "paths": _strs(obj.get("paths"), TAG_MAX, TAGS_MAX),
        "tags": _strs(obj.get("tags"), TAG_MAX, TAGS_MAX),
        "sources": sources[:MAX_SOURCES],
        "dataset_version": str(ver) if isinstance(ver, (str, int, float)) and not isinstance(ver, bool) else None,
    }
    edge["grade_reason"] = _grade_reason(status, edge["paths"])
    seq = _prec_seq(ing.get("prec_seq"))
    if seq:   # #159: additive, only when the line carries a usable 판례일련번호
        edge["overruling"]["prec_seq"] = seq
    manual = _manual(obj.get("manual"))
    if manual is not None:
        edge["manual"] = manual
    return edge, keys


class OverruleGraph:
    """Thread-safe lazy loader around one JSONL path."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Optional[str] = None
        self._sig: Any = None
        self._index: Optional[dict[CaseKey, list[dict]]] = None   # None = no usable dataset
        self._versions: list[str] = []
        self._blocked: Optional[int] = None   # edges left out by the block list; None = no block list set
        self._stats: Optional[dict] = None
        self._warned: Optional[tuple] = None

    def _warn(self, path: str, why: str) -> None:
        marker = (path, why)
        if self._warned != marker:
            self._warned = marker
            logger.warning("%s=%s: %s; continuing without the dataset", ENV_VAR, path, why)

    def _read_block(self, path: str, block_path: str) -> Optional[set[str]]:
        """The listed edge_ids, or None (dataset off) when the file cannot be read or any line is not exactly one
        ``ovr-`` + 16 hex token: a comma list, quotes, a JSON array or two ids on a line must not half-apply."""
        try:
            with open(block_path, "r", encoding="utf-8-sig") as f:   # a BOM must not hide the first id
                lines = f.read().splitlines()
        except (OSError, UnicodeError) as e:
            self._warn(path, f"block list {BLOCK_ENV_VAR}={block_path} unreadable ({type(e).__name__})")
            return None
        ids: set[str] = set()
        for n, ln in enumerate(lines, 1):
            tok = ln.split("#", 1)[0].strip()
            if not tok:
                continue
            if not EDGE_ID_RE.fullmatch(tok):
                self._warn(path, f"block list {BLOCK_ENV_VAR}={block_path} line {n} is not one edge_id")
                return None
            ids.add(tok)
        if not ids:   # empty, comments only or a lone BOM: nothing is blocked, which is likely not what was meant
            logger.warning("%s=%s lists no edge_id; no edge is blocked", BLOCK_ENV_VAR, block_path)
        return ids

    def _load(self, path: str, block_path: str = "") -> None:
        try:
            st = os.stat(path)
        except OSError as e:
            self._index, self._sig, self._path = None, None, path
            self._warn(path, f"cannot read ({type(e).__name__})")
            return
        try:
            bst = os.stat(block_path) if block_path else None
        except OSError as e:   # never serve edges a block list was set to hide: no dataset until it is readable
            self._index, self._sig, self._path = None, None, path
            self._warn(path, f"block list {BLOCK_ENV_VAR}={block_path} unreadable ({type(e).__name__})")
            return
        sig = (st.st_mtime_ns, st.st_size, block_path, bst and (bst.st_mtime_ns, bst.st_size))
        if path == self._path and sig == self._sig:
            return
        self._path = path
        block: set[str] = set()
        if block_path:
            got = self._read_block(path, block_path)
            if got is None:   # never serve edges a block list was set to hide: no dataset until it is readable
                self._index, self._sig = None, None
                return
            block = got
        index: dict[CaseKey, list[dict]] = {}
        versions: set[str] = set()
        good = bad = blocked = 0
        by_status: dict[str, int] = {}
        unknown: dict[str, int] = {}
        hit: set[str] = set()
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        obj = None
                    eid = _s(obj.get("edge_id")) if isinstance(obj, dict) else ""
                    if eid and eid in block:
                        blocked += 1
                        hit.add(eid)
                        continue
                    parsed = _parse_edge(obj)
                    if isinstance(parsed, _UnknownStatus):
                        unknown[str(parsed)] = unknown.get(str(parsed), 0) + 1
                        bad += 1
                        continue
                    if parsed is None:
                        bad += 1
                        continue
                    good += 1
                    edge, keys = parsed
                    by_status[edge["status"]] = by_status.get(edge["status"], 0) + 1
                    if edge["dataset_version"]:
                        versions.add(str(edge["dataset_version"]))
                    for k in keys:
                        index.setdefault(k, []).append(edge)
        except (OSError, UnicodeDecodeError) as e:
            self._index, self._sig = None, None   # never cache a failed read: it is retried after a permission fix
            self._warn(path, f"unreadable file ({type(e).__name__})")
            return
        self._stats = {"loaded": good, "skipped": bad, "blocked": blocked, "by_status": dict(sorted(by_status.items())),
                       "unknown_status": dict(sorted(unknown.items())),
                       "block_list_ids": len(block) if block_path else None,
                       "block_ids_not_found": sorted(block - hit)}
        if bad and not good:
            self._index, self._sig = None, sig   # content problem: retried only when the file changes
            self._warn(path, f"no valid line ({bad} skipped)")
            return
        self._sig = sig
        if bad:
            logger.warning("%s=%s: skipped %d unusable line(s), loaded %d", ENV_VAR, path, bad, good)
        if unknown:   # a newer dataset version: its new statuses stay out until this module knows them
            logger.warning("%s=%s: skipped %d line(s) with an unknown status %s", ENV_VAR, path,
                           sum(unknown.values()), self._stats["unknown_status"])
        if block_path:
            logger.info("%s: blocked %d edge(s) of %s", BLOCK_ENV_VAR, blocked, path)
            if block - hit:   # a typo or an id from another dataset version: the edge it meant is still served
                logger.warning("%s: %d listed edge_id(s) not in %s: %s", BLOCK_ENV_VAR, len(block - hit), path,
                               ", ".join(sorted(block - hit)[:20]))
        self._index, self._versions, self._warned = index, sorted(versions), None
        self._blocked = blocked if block_path else None

    def snapshot(self) -> Optional[tuple[dict[CaseKey, list[dict]], list[str], Optional[int]]]:
        path = os.getenv(ENV_VAR, "").strip()
        if not path:
            return None
        with self._lock:
            self._load(path, os.getenv(BLOCK_ENV_VAR, "").strip())
            return None if self._index is None else (self._index, self._versions, self._blocked)

    def stats(self) -> Optional[dict]:
        """Counts of the last read of the configured file ({loaded, skipped, blocked, by_status, unknown_status,
        block_list_ids, block_ids_not_found}), or None when it could not be read."""
        if not os.getenv(ENV_VAR, "").strip():
            return None
        with self._lock:
            self._load(os.getenv(ENV_VAR, "").strip(), os.getenv(BLOCK_ENV_VAR, "").strip())
            return copy.deepcopy(self._stats) if self._sig is not None else None


_GRAPH = OverruleGraph()


def enabled() -> bool:
    return _GRAPH.snapshot() is not None


def load_stats() -> Optional[dict]:
    """Operator check (not part of any tool response): how many lines the configured file gave, by status."""
    return _GRAPH.stats()


def _needs_check_statement(edges: list[dict], known_ids: Optional[dict] = None, steps: bool = True) -> str:
    unv = [e for e in edges if e["grade"] == "needs_check"]
    labels = {"declaration_only": "단일 출처(변경 선언 문장만)", "reference_only": "단일 출처(참조판례 변경 표시만)",
              "single_source": "단일 출처", "manual": "수동 판단"}
    kinds = [f"{lab} {n}건" for r, lab in labels.items() if (n := sum(e["grade_reason"] == r for e in unv))]
    by = ", ".join(dict.fromkeys(e["overruling"]["case_no"] for e in unv))
    out = (f"데이터셋에 검증되지 않은 판례 변경 간선({', '.join(kinds)}; 데이터셋이 변경 판결로 추정한 것: {by})이 있습니다. "
           "확인 필요 등급이며 이 간선만으로 변경 여부를 정하지 않습니다. 원문을 확인하세요.")
    manual_tags = {t for e in unv if e["status"] == "manual" for t in e["tags"]}
    if any(e["status"] == "manual" for e in unv):
        notes = [n for t, n in (("wording_not_overrule", "판결문에 '변경·폐기' 표현 없음"),
                                ("list_open", "대상 목록이 '등'으로 열려 있음")) if t in manual_tags]
        out += f" 수동 판단 간선: {', '.join(notes + ['변호사 검토 전'])}."
    if steps:   # #157: name the call that settles it
        out += next_step_sentence(edge_next_steps(unv, known_ids), "dataset_check.edges")
    return out


def _keys_of(texts: Iterable[Any]) -> set:
    out: set = set()
    for t in texts:
        if isinstance(t, str):
            out.update(parse_case_numbers(t))
    return out


def dataset_check(keys: Iterable[CaseKey], live_status: Optional[str],
                  live_overruling: Optional[Iterable[str]] = None,
                  known_ids: Optional[dict] = None) -> Optional[dict]:
    """``dataset_check`` for the target case keys (the typed case plus joined numbers), or None when no dataset
    is configured/usable. ``live_status`` is the live ``overruling_status`` (None when the scan did not run);
    ``live_overruling`` the case numbers of the decisions the live scan named as overruling (to tell ``agrees``
    from ``agrees_different_overruling``). A ``verified`` edge always decides the status; a conflicting edge next to
    it only sets ``dataset_has_conflict``. Without one, a ``conflict`` edge gives ``conflict_in_dataset``; without
    either, ``single_source``/``manual`` edges give ``dataset_needs_check`` (``live_only`` when the live scan found the
    overruling). Precedence verified > conflict > needs_check for ``status`` and ``grade``; ``needs_check_edges`` and
    ``statement`` report needs_check edges whenever there is no verified edge. ``known_ids`` (case key ->
    판례일련번호 rows already in the caller's response, :func:`precedent_status.response_ids`) lets the statement's next
    step (#157) name the id. The next step is named only for ``dataset_needs_check``: not when the live scan already
    found the overruling (``live_only``) nor next to a conflicting edge (``conflict_in_dataset``, as ``dataset_note``)."""
    snap = _GRAPH.snapshot()
    if snap is None:
        return None
    index, versions, blocked = snap
    seen: dict[int, dict] = {}
    for k in keys:
        for e in index.get(k, ()):
            seen.setdefault(id(e), e)
    edges = sorted(seen.values(), key=lambda e: STATUSES.index(e["status"]))
    verified = [e for e in edges if e["status"] == "verified"]
    live = live_status == OVERRULED_FOUND
    if verified:
        if not live:
            status = DATASET_ONLY
        else:
            live_keys = _keys_of(live_overruling or ())
            ds_keys = _keys_of(e["overruling"]["case_no"] for e in verified)
            if live_overruling is None:      # caller did not supply the live overruling cases: nothing to compare
                status = AGREES
            elif not live_keys:
                status = AGREES_UNMATCHED
            else:
                status = AGREES if live_keys & ds_keys else AGREES_DIFFERENT
    elif any(e["status"] == "conflict" for e in edges):
        status = CONFLICT   # outranks needs_check edges (#132 review M2); statement/needs_check_edges still report them
    elif any(e["grade"] == "needs_check" for e in edges):
        status = LIVE_ONLY if live else NEEDS_CHECK   # never decides: the live scan or the original text does
    else:
        status = LIVE_ONLY if live else NOT_IN_DATASET
    n_check = sum(e["grade"] == "needs_check" for e in edges)
    has_conflict = any(e["status"] == "conflict" for e in edges)
    grade = "verified" if verified else "conflict" if has_conflict else "needs_check" if n_check else None
    used = sorted({e["dataset_version"] for e in edges if e["dataset_version"]}) or versions
    return {"status": status, "grade": grade, "needs_check_edges": n_check,
            "statement": _needs_check_statement(edges, known_ids, status == NEEDS_CHECK) if n_check and not verified else None,
            "edges": copy.deepcopy(edges), "dataset_version": ", ".join(used) or None, "blocked_edges": blocked,
            "dataset_has_conflict": has_conflict, "note": DRAFT_NOTE}
