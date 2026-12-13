"""Optional local dataset of 판례 변경 관계 (overruling edges) used as a SECONDARY evidence source (#98).

The primary evidence stays the live law.go.kr scan in ``precedent_status``. When ``LEXLINK_OVERRULE_GRAPH``
points to a JSONL file (one edge per line), responses of ``prec_status`` and ``prec_service(check_overruled)``
gain a ``dataset_check`` and ``citation_verdicts`` flags disagreements as ``ambiguous`` (확인 필요). The dataset
alone never concludes "overruled". With the variable unset (or the file unusable) nothing changes in any response.

Line format (unknown fields ignored)::

    {"overruling": {"case_no", "decided_on", "en_banc", ...},
     "overruled": {"case_no", "case_no_raw", "case_no_list", ...},
     "scope": "full|to_extent_inconsistent|partial|unknown", "quote": "...",
     "sources": [...], "dataset_version": "...", "status": "verified|single_source|conflict"}

Required: an overruled case number (``case_no_list`` / ``case_no_raw`` / ``case_no``), ``overruling.case_no``, ``status``.
The file is read lazily and re-read when its mtime/size changes. Lookups are local: no upstream call.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import threading
from typing import Any, Iterable, Optional

from .precedent_status import CaseKey, OVERRULED_FOUND, parse_case_numbers

logger = logging.getLogger(__name__)

ENV_VAR = "LEXLINK_OVERRULE_GRAPH"
STATUSES = ("verified", "single_source", "conflict")
SCOPES = ("full", "to_extent_inconsistent", "partial", "unknown")
QUOTE_MAX = 400
MAX_SOURCES = 5
SOURCE_REF_MAX = 200
DRAFT_NOTE = "초안(변호사 미검수, AI 추출) 보조 근거"

# dataset_check.status
AGREES, DATASET_ONLY, LIVE_ONLY, NOT_IN_DATASET, CONFLICT = (
    "agrees", "dataset_only", "live_only", "not_in_dataset", "conflict_in_dataset")
AGREES_UNMATCHED = "agrees_unmatched"   # live says overruled but no overruling case number could be read to compare
AGREES_DIFFERENT = "agrees_different_overruling"   # both say overruled, but name different overruling decisions


def _s(v: Any) -> str:
    return v.strip() if isinstance(v, str) else ""


def _numbers(v: Any) -> list[str]:
    if isinstance(v, str):
        return [v]
    if isinstance(v, (list, tuple)):
        return [x for x in v if isinstance(x, str)]
    return []


def _parse_edge(obj: Any) -> Optional[tuple[dict, list[CaseKey]]]:
    """(compact edge, overruled case keys) or None when a required field is missing/invalid."""
    if not isinstance(obj, dict):
        return None
    ing, ed = obj.get("overruling"), obj.get("overruled")
    if not isinstance(ing, dict) or not isinstance(ed, dict):
        return None
    status = _s(obj.get("status")).lower()
    ing_no = _s(ing.get("case_no"))
    if status not in STATUSES or not ing_no:
        return None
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
        "status": status,
        "sources": sources[:MAX_SOURCES],
        "dataset_version": str(ver) if isinstance(ver, (str, int, float)) and not isinstance(ver, bool) else None,
    }
    return edge, keys


class OverruleGraph:
    """Thread-safe lazy loader around one JSONL path."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._path: Optional[str] = None
        self._sig: Any = None
        self._index: Optional[dict[CaseKey, list[dict]]] = None   # None = no usable dataset
        self._versions: list[str] = []
        self._warned: Optional[tuple] = None

    def _warn(self, path: str, why: str) -> None:
        marker = (path, why)
        if self._warned != marker:
            self._warned = marker
            logger.warning("%s=%s: %s; continuing without the dataset", ENV_VAR, path, why)

    def _load(self, path: str) -> None:
        try:
            st = os.stat(path)
        except OSError as e:
            self._index, self._sig, self._path = None, None, path
            self._warn(path, f"cannot read ({type(e).__name__})")
            return
        sig = (st.st_mtime_ns, st.st_size)
        if path == self._path and sig == self._sig:
            return
        self._path = path
        index: dict[CaseKey, list[dict]] = {}
        versions: set[str] = set()
        good = bad = 0
        try:
            with open(path, "r", encoding="utf-8") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        parsed = _parse_edge(json.loads(line))
                    except ValueError:
                        parsed = None
                    if parsed is None:
                        bad += 1
                        continue
                    good += 1
                    edge, keys = parsed
                    if edge["dataset_version"]:
                        versions.add(str(edge["dataset_version"]))
                    for k in keys:
                        index.setdefault(k, []).append(edge)
        except (OSError, UnicodeDecodeError) as e:
            self._index, self._sig = None, None   # never cache a failed read: it is retried after a permission fix
            self._warn(path, f"unreadable file ({type(e).__name__})")
            return
        if bad and not good:
            self._index, self._sig = None, sig   # content problem: retried only when the file changes
            self._warn(path, f"no valid line ({bad} skipped)")
            return
        self._sig = sig
        if bad:
            logger.warning("%s=%s: skipped %d unusable line(s), loaded %d", ENV_VAR, path, bad, good)
        self._index, self._versions, self._warned = index, sorted(versions), None

    def snapshot(self) -> Optional[tuple[dict[CaseKey, list[dict]], list[str]]]:
        path = os.getenv(ENV_VAR, "").strip()
        if not path:
            return None
        with self._lock:
            self._load(path)
            return None if self._index is None else (self._index, self._versions)


_GRAPH = OverruleGraph()


def enabled() -> bool:
    return _GRAPH.snapshot() is not None


def _keys_of(texts: Iterable[Any]) -> set:
    out: set = set()
    for t in texts:
        if isinstance(t, str):
            out.update(parse_case_numbers(t))
    return out


def dataset_check(keys: Iterable[CaseKey], live_status: Optional[str],
                  live_overruling: Optional[Iterable[str]] = None) -> Optional[dict]:
    """``dataset_check`` for the target case keys (the typed case plus joined numbers), or None when no dataset
    is configured/usable. ``live_status`` is the live ``overruling_status`` (None when the scan did not run);
    ``live_overruling`` the case numbers of the decisions the live scan named as overruling (to tell ``agrees``
    from ``agrees_different_overruling``). A ``verified`` edge always decides the status; a conflicting edge next to
    it only sets ``dataset_has_conflict``."""
    snap = _GRAPH.snapshot()
    if snap is None:
        return None
    index, versions = snap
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
        status = CONFLICT
    else:
        status = LIVE_ONLY if live else NOT_IN_DATASET
    used = sorted({e["dataset_version"] for e in edges if e["dataset_version"]}) or versions
    return {"status": status, "edges": copy.deepcopy(edges), "dataset_version": ", ".join(used) or None,
            "dataset_has_conflict": any(e["status"] == "conflict" for e in edges), "note": DRAFT_NOTE}
