"""Response-size limits for search tools (issue #106).

Why: a search with ``display=100`` used to be 60,000-320,000 characters of pretty JSON (e.g.
``prec_search`` with the full-text default: 96,469), more than half of it the same rows twice
(``raw_content`` is the upstream body as one escaped string, ``ranked_data``/``parsed_data`` the
same rows parsed). Generic MCP clients do not read results that large in place: Claude Code moves a
tool result of about 50,000 characters or more to a file. (The LexAgent app is not the reason: it
reads ``ranked_data`` (else the parsed ``raw_content``), serializes it compactly without links and
cuts that at 24,000 characters, so it never saw the duplication and does not see ``size_note``.)

The limits count the text the client receives: the pretty JSON (indent=2) the MCP SDK makes from
the tool's dict. They apply to the MCP-facing call of the search tools only (``server.py``), on
every deployment (also without SLIM_RESPONSE). Two thresholds:

1. A result within ``LEXLINK_SEARCH_MAX_CHARS`` (soft, default 22,000) is returned unchanged.
2. Over it, ``raw_content`` (and its ``id_note``) is left out when ``ranked_data``/``parsed_data``
   carries the same rows; ``raw_content_omitted: true`` and ``size_note`` say so. No row is lost.
3. Only if the result is still over ``LEXLINK_SEARCH_HARD_MAX_CHARS`` (hard, default 45,000, a
   margin under the ~50,000-character spill) are trailing rows of the page's row list dropped (tools
   with ``display`` only; the first N rows in the order the tool returned stay). A body that only
   exists as ``raw_content`` (e.g. ``elaw_search`` without ranking) is cut inside the JSON string.
   ``rows_returned``, ``rows_omitted``, ``total_count`` and ``next`` (page/display continuing right
   after the last returned row) say what was left out, and a Korean line goes into ``warnings``
   (the field clients such as LexAgent forward to the model). Rows are never dropped silently.

``next`` is null when following it could skip rows: when the rows were re-ranked within the page
(display=100 on page 2+, or a tool that ranks without an over-fetch window), for ``aiSearch``
(``page`` is ignored) and for ``prec_search`` with ``case_type``. For a re-ranked page ``refetch``
names page/display values that return the same upstream rows again in upstream order.

Service tools are not cut. On the service tools with ``offset``/``max_chars`` paging, a whole-text
answer over the soft limit keeps everything and gains a ``size_note`` naming that paging.

``0``/``off`` turns a limit off.
"""
from __future__ import annotations

import functools
import inspect
import json
import logging
import os
from typing import Any, Optional

import pydantic_core

logger = logging.getLogger(__name__)

SEARCH_MAX_CHARS_DEFAULT = 22_000        # soft: raw_content is dropped above this
SEARCH_HARD_MAX_CHARS_DEFAULT = 45_000   # hard: rows are dropped above this (Claude Code spills ~50K)
SEARCH_MAX_CHARS_MIN = 4_000
MAX_DISPLAY = 100
OVER_FETCH_WINDOW = 100
ROW_CONTAINERS = ("ranked_data", "parsed_data")
# tools whose page argument is not a row offset: no page/display continuation exists
NO_PAGE_TOOLS = frozenset({"aiSearch"})
# tools that rank keyword rows within each upstream page without the over-fetch window
NO_WINDOW_TOOLS = frozenset({"lnkLs_search"})
_OFF = {"0", "off", "false", "no", "none"}


def _env_chars(name: str, default: int) -> Optional[int]:
    raw = os.getenv(name, "").strip().lower()
    if not raw:
        return default
    if raw in _OFF:
        return None
    try:
        return max(int(raw.replace(",", "").replace("_", "")), SEARCH_MAX_CHARS_MIN)
    except ValueError:
        logger.warning("%s=%r is not a number; using %d", name, raw, default)
        return default


def search_max_chars() -> Optional[int]:
    """Soft limit (raw_content is dropped above it), or None when turned off."""
    return _env_chars("LEXLINK_SEARCH_MAX_CHARS", SEARCH_MAX_CHARS_DEFAULT)


def search_hard_max_chars() -> Optional[int]:
    """Hard limit (rows are dropped above it), or None when turned off."""
    return _env_chars("LEXLINK_SEARCH_HARD_MAX_CHARS", SEARCH_HARD_MAX_CHARS_DEFAULT)


def text_len(obj: Any) -> int:
    """Characters of the text the MCP SDK sends for a dict tool result (its own serializer)."""
    return len(pydantic_core.to_json(obj, fallback=str, indent=2).decode())


def _longest_row_list(c: dict):
    best = None
    for k, v in c.items():
        if isinstance(v, list) and len(v) > 1 and all(isinstance(x, dict) for x in v):
            if best is None or len(v) > len(best[1]):
                best = (k, v)
    return best


def _row_list(result: dict):
    """``(container key, list key, rows)`` of the page's row list, or None.

    The row list is the longest list of dicts directly under ``ranked_data`` or ``parsed_data``
    (the list that ``page``/``display`` count). Nested lists (one law's related laws, ...) are not
    rows of the page and are never cut."""
    for ck in ROW_CONTAINERS:
        c = result.get(ck)
        if isinstance(c, dict):
            best = _longest_row_list(c)
            if best:
                return ck, best[0], best[1]
    return None


def _raw_rows(result: dict):
    """``(parsed raw JSON, root key, list key, rows)`` when the rows only exist in a JSON raw_content."""
    raw = result.get("raw_content")
    if not isinstance(raw, str) or raw.lstrip()[:1] != "{" or any(isinstance(result.get(ck), dict) for ck in ROW_CONTAINERS):
        return None
    try:
        data = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(data, dict) or len(data) != 1:
        return None
    root = next(iter(data))
    if not isinstance(data[root], dict):
        return None
    best = _longest_row_list(data[root])
    return (data, root, best[0], best[1]) if best else None


def _total(result: dict) -> Optional[int]:
    from ._helpers import _total_count
    total = _total_count(result)
    if total is not None:
        return total
    for ck in ROW_CONTAINERS:
        c = result.get(ck)
        if isinstance(c, dict):
            for k in ("totalCnt", "검색결과개수", "total"):
                v = c.get(k)
                if v not in (None, ""):
                    try:
                        return int(str(v).replace(",", "").strip())
                    except ValueError:
                        pass
    return None


def _int(v, default: int) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def next_hint(offset: int, n: int) -> dict:
    """page/display that start right after row ``offset`` (0-based count of rows already returned),
    with a page of at most ``n`` rows. An exact page boundary is preferred down to n/2 rows;
    otherwise the page starts up to ``overlap_rows`` rows earlier (repeats, never gaps)."""
    n = max(1, min(n, MAX_DISPLAY))
    for d in range(n, max(1, (n + 1) // 2) - 1, -1):
        if offset % d == 0:
            return {"page": offset // d + 1, "display": d}
    page = offset // n + 1
    return {"page": page, "display": n, "overlap_rows": offset - (page - 1) * n}


def refetch_hint(page: int, display: int, n: int) -> dict:
    """page/display that return the same block of ``display`` upstream rows (page ``page``) again,
    in upstream order, ``pages`` calls of at most ``n`` rows (a divisor of ``display``)."""
    d = max(x for x in range(1, min(n, display) + 1) if display % x == 0)
    return {"page": (page - 1) * display // d + 1, "display": d, "pages": display // d}


def _reranked(rows: list) -> bool:
    """True when the rows' upstream positions (``rank``, the renamed upstream ``id``) are not in order."""
    ranks = []
    for r in rows:
        v = r.get("rank", r.get("id")) if isinstance(r, dict) else None
        try:
            ranks.append(int(str(v).strip()))
        except (TypeError, ValueError):
            return False
    return any(b <= a for a, b in zip(ranks, ranks[1:]))


def _adjust_after_cut(tool: str, out: dict, container: Optional[dict], kept: list) -> None:
    """Keep per-page side fields in step with the kept rows."""
    if isinstance(container, dict):
        for k in ("display", "numOfRows"):
            if k in container:
                container[k] = str(len(kept))
    if tool != "prec_search":
        return
    groups = out.get("duplicate_groups")
    if isinstance(groups, list):
        ids = {str(r.get("판례일련번호", "")) for r in kept if isinstance(r, dict)}
        left = [g for g in groups if not isinstance(g, dict) or str(g.get("representative", "")) in ids]
        if left:
            out["duplicate_groups"] = left
        else:
            out.pop("duplicate_groups", None)
            out.pop("duplicate_groups_note", None)
    if "rows_before_grouping" in out:
        out["rows_before_grouping"] = sum(1 + len(r.get("same_case_ids") or []) for r in kept if isinstance(r, dict))
    if "date_warning_rows" in out:
        n = sum(1 for r in kept if isinstance(r, dict) and r.get("date_warning"))
        if n:
            out["date_warning_rows"] = n
        else:
            out.pop("date_warning_rows", None)
    ctf = out.get("case_type_filter")
    if isinstance(ctf, dict):
        out["case_type_filter"] = {**ctf, "rows_after_filter": len(kept),
                                   "rows_after_filter_before_size_cut": ctf.get("rows_after_filter")}


def _raw_note(soft: int, grouped: bool) -> str:
    note = (f"응답 크기 기준({soft:,}자)을 넘어 raw_content(업스트림 원문 문자열)를 뺐습니다. 행은 ranked_data/parsed_data에 "
            "모두 있습니다. 원문이 필요하면 display를 줄여 받으세요.")
    if grouped:
        note += (" 같은 사건으로 묶인 행(same_case_ids)은 duplicate_groups의 요약 필드만 남고 나머지 필드(상세링크 등)는 "
                 "raw_content와 함께 빠졌으니 prec_service(id=판례일련번호)로 조회하세요.")
    return note


def apply_search_budget(tool: str, result: Any, args: dict, has_display: bool,
                        soft: Optional[int] = None, hard: Optional[int] = None) -> Any:
    """``result`` under the soft/hard limits (see module doc). Never raises."""
    soft = search_max_chars() if soft is None else soft
    hard = search_hard_max_chars() if hard is None else hard
    if not isinstance(result, dict) or result.get("status") != "ok" or (soft is None and hard is None):
        return result
    if soft is not None and hard is not None:
        hard = max(hard, soft)
    try:
        size = text_len(result)
        if size <= min(x for x in (soft, hard) if x is not None):
            return result
        return _shrink(tool, result, args, has_display, soft, hard)
    except Exception:  # the limits must never fail a call
        logger.warning("search budget skipped for %s", tool, exc_info=True)
        return result


def _front(body: dict, statement: Optional[str], note: str) -> dict:
    front = {"statement": statement} if statement is not None else {}
    front["size_note"] = note
    return {**front, **body}


def _shrink(tool: str, result: dict, args: dict, has_display: bool, soft: Optional[int], hard: Optional[int]) -> dict:
    orig_statement = result.get("statement")
    had_statement = "statement" in result
    body = {k: v for k, v in result.items() if k != "statement"}
    total = _total(result)
    raw = False
    note = None
    if soft is not None and "raw_content" in body and any(isinstance(body.get(ck), dict) for ck in ROW_CONTAINERS):
        body.pop("raw_content")
        # id_note explains the ids inside raw_content; its ordinance part (which id ordin_service takes) stays
        from ._helpers import ORDIN_ID_NOTE
        if isinstance(body.get("id_note"), str) and ORDIN_ID_NOTE in body["id_note"]:
            body["id_note"] = ORDIN_ID_NOTE.strip()
        else:
            body.pop("id_note", None)
        body["raw_content_omitted"] = True
        raw = True
        note = _raw_note(soft, bool(body.get("duplicate_groups")))
    cand = _front(body, orig_statement, note) if note else result
    if hard is None or text_len(cand) <= hard:
        return cand
    found = _row_list(body) if has_display else None
    raw_found = _raw_rows(body) if has_display and not found else None
    if not found and not raw_found:
        if not raw:
            return result
        extra = (f" 그래도 {text_len(cand):,}자로 상한({hard:,}자)을 넘지만 이 도구는 쪽 나누기가 없어 행은 모두 실었습니다.")
        return _front(body, orig_statement, note + extra)
    rows = found[2] if found else raw_found[3]
    page = max(1, _int(args.get("page"), 1))
    display = min(max(1, _int(args.get("display"), len(rows))), MAX_DISPLAY)
    refetch = None
    if tool in NO_PAGE_TOOLS:
        why = "이 도구는 page를 지원하지 않아 나머지 행은 이 도구로 받을 수 없습니다(검색어를 좁히세요)."
    elif tool == "prec_search" and isinstance(body.get("case_type_filter"), dict):
        why = ("case_type 필터 결과는 page/display로 나눌 수 없습니다(page는 업스트림 100행 단위). "
               "나머지는 curt/prnc_yd 등으로 범위를 좁혀 받으세요.")
    elif _reranked(rows) and (tool in NO_WINDOW_TOOLS or (page >= 2 and display >= OVER_FETCH_WINDOW)):
        why = "이 쪽은 관련도 순으로 쪽 안에서 다시 정렬되어, 작은 display로 이어 받으면 행이 빠질 수 있습니다."
        refetch = None  # set per n below
    else:
        why = ""

    def compose(n: int) -> dict:
        kept = rows[:n]
        out = dict(body)
        if found:
            ck, lk = found[0], found[1]
            out[ck] = {**body[ck], lk: kept}
            _adjust_after_cut(tool, out, out[ck], kept)
        else:
            data, root, lk = raw_found[0], raw_found[1], raw_found[2]
            inner = {**data[root], lk: kept}
            _adjust_after_cut(tool, out, inner, kept)
            out["raw_content"] = json.dumps({root: inner}, ensure_ascii=False)
            out["raw_content_partial"] = True
        nxt = rf = None
        if not why:
            nxt = next_hint((page - 1) * display + n, n)
        elif why.startswith("이 쪽은 관련도"):
            rf = refetch_hint(page, display, n)
        out["rows_returned"] = n
        out["rows_omitted"] = len(rows) - n
        out["total_count"] = total
        out["next"] = nxt
        if rf:
            out["refetch"] = rf
        if nxt:
            tail = f"다음: page={nxt['page']}, display={nxt['display']}" + (
                f"(앞 {nxt['overlap_rows']}건은 이미 받은 행과 겹침)" if nxt.get("overlap_rows") else "")
        elif rf:
            tail = (why + f" 이 쪽의 행을 모두 받으려면 sort를 지정하거나 page={rf['page']}부터 {rf['page'] + rf['pages'] - 1}까지 "
                    f"display={rf['display']}로 받으세요(업스트림 순서, 이미 받은 행 포함).")
        else:
            tail = why
        warn = f"크기 상한({hard:,}자)으로 이 쪽 {len(rows)}건 중 앞 {n}건만 표시했습니다(생략 {len(rows) - n}건). {tail}"
        out["warnings"] = list(out.get("warnings") or []) + [warn]
        st = orig_statement
        if had_statement:
            from .statements import _statement_for
            st = _statement_for(tool, out, args) or orig_statement
            if st:
                st = st.rstrip() + " 단, 크기 상한으로 이 쪽의 일부 행만 실었습니다(warnings)."
        row_note = (note + " " if note else "") + warn
        return _front(out, st, row_note)

    lo, hi = 1, len(rows) - 1  # at least one row stays; all rows are known not to fit
    best = compose(1)
    while lo <= hi:
        mid = (lo + hi) // 2
        c = compose(mid)
        if text_len(c) <= hard:
            best, lo = c, mid + 1
        else:
            hi = mid - 1
    return best


def _bound_args(sig: inspect.Signature, a, kw) -> dict:
    try:
        bound = sig.bind_partial(*a, **kw)
        bound.apply_defaults()
        return dict(bound.arguments)
    except TypeError:
        return dict(kw)


def _wrap(fn, finish, mark: str):
    if inspect.iscoroutinefunction(fn):
        @functools.wraps(fn)
        async def awrapper(*a, **kw):
            return finish(await fn(*a, **kw), a, kw)
        awrapper.lexlink_size_guard = mark
        return awrapper

    @functools.wraps(fn)
    def wrapper(*a, **kw):
        return finish(fn(*a, **kw), a, kw)
    wrapper.lexlink_size_guard = mark
    return wrapper


def search_budgeted(tool: str, fn):
    """Wrap a search tool's MCP-facing function (sync or async) with ``apply_search_budget``."""
    sig = inspect.signature(fn)
    has_display = "display" in sig.parameters

    def finish(res, a, kw):
        return apply_search_budget(tool, res, _bound_args(sig, a, kw), has_display)
    return _wrap(fn, finish, "search")


# Page size to recommend: the first page also carries every other field of the document.
def recommend_max_chars(limit: int, overhead: int) -> int:
    room = (limit - overhead - 2_000) // 1_000 * 1_000
    return max(1_000, min(24_000, room))


def _overhead(res: dict) -> int:
    """Characters of ``res`` that are not the body text (the longest string inside it)."""
    from .article_struct import parse_body
    data = parse_body(res.get("raw_content"), str(res.get("upstream_type") or "JSON")) if isinstance(res.get("raw_content"), str) else None
    nested = data is not None
    longest = 0

    def walk(v):
        nonlocal longest
        if isinstance(v, str):
            s = json.dumps(v, ensure_ascii=False)
            if nested:  # inside raw_content the body is escaped once more
                s = json.dumps(s, ensure_ascii=False)
            longest = max(longest, len(s))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(data if nested else res)
    return max(0, text_len(res) - longest)


def full_text_note(limit: int, size: int, rec: int) -> str:
    return (f"응답이 {size:,}자로 크기 기준({limit:,}자)을 넘습니다(본문 전체를 그대로 실음). 클라이언트가 자를 수 있으니 "
            f"offset=0, max_chars={rec}로 나누어 받고 next_offset으로 이어 받으세요.")


def full_text_sized(tool: str, fn):
    """Service tools with offset/max_chars paging: a whole-text answer over the soft limit keeps
    everything and gains a ``size_note`` (after ``statement``) naming the paging arguments."""
    sig = inspect.signature(fn)

    def finish(res, a, kw):
        limit = search_max_chars()
        if limit is None or not isinstance(res, dict) or res.get("status") != "ok":
            return res
        args = _bound_args(sig, a, kw)
        if args.get("offset") is not None or args.get("max_chars") is not None:
            return res
        if args.get("sections") not in (None, "full") or res.get("truncated"):
            return res  # summary/brief views are not the whole text
        if res.get("next_offset") is not None or "size_note" in res or "lexlink_toc" in res or args.get("jo"):
            return res  # a page, a table of contents or one article: offset paging does not apply
        try:
            if text_len(res) <= limit:
                return res
            rec = recommend_max_chars(limit, _overhead(res))

            def build(size):
                note = full_text_note(limit, size, rec)
                if "statement" in res:
                    return {"statement": res["statement"], "size_note": note,
                            **{k: v for k, v in res.items() if k != "statement"}}
                return {"size_note": note, **res}
            out = build(text_len(res))
            for _ in range(3):  # the note names the final size, the note included
                size = text_len(out)
                out = build(size)
                if text_len(out) == size:
                    break
            return out
        except Exception:
            logger.warning("size note skipped for %s", tool, exc_info=True)
            return res
    return _wrap(fn, finish, "full_text")
