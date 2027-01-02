"""
Shared helpers for LexLink MCP tools.

Extracts common patterns from server.py to reduce duplication.
All helpers preserve exact existing behavior.
"""

import asyncio
import concurrent.futures
import contextvars
import copy
import functools
import inspect
import json
import logging
import os
import re
import traceback
from typing import Optional, Union

from mcp.types import ToolAnnotations

from .client import redact_oc
from . import upstream_count, oc_context
from .errors import ErrorCode, create_error_response
from .upstream_count import end_counter, start_counter

logger = logging.getLogger(__name__)


# Shared tool annotations — all LexLink tools are read-only, non-destructive, idempotent
TOOL_ANNOTATIONS = ToolAnnotations(
    readOnlyHint=True,
    destructiveHint=False,
    idempotentHint=True,
)


def stringify_id(*values: Optional[Union[str, int]]) -> tuple:
    """Convert id/mst/jo values to strings if they are integers.
    LLMs may extract numbers as ints from XML, but API params expect strings.
    """
    return tuple(str(v) if v is not None else None for v in values)


class ToolValidationError(ValueError):
    """ValueError subclass that carries hints (and optional extra fields) for the error response."""
    def __init__(self, message: str, hints: Optional[list[str]] = None, extra: Optional[dict] = None):
        super().__init__(message)
        self.hints = hints
        self.extra = dict(extra or {})


def run_coroutine_sync(coro):
    """Run ``coro`` to completion from sync code and return its result.

    Uses ``asyncio.run`` inside a dedicated worker thread, so it works both
    with and without an already running event loop (a coroutine on the event
    loop; ``run_until_complete`` there raises RuntimeError). Exceptions from
    the coroutine propagate to the caller. The caller's contextvars are copied into the
    thread (a plain executor thread starts with an empty context), so the per-call
    upstream request counter still sees the coroutine's requests.
    """
    ctx = contextvars.copy_context()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(ctx.run, asyncio.run, coro).result()


def _redacted_error_text(e: BaseException, kwargs: dict) -> str:
    """str(e) with the OC credential removed (argument or OC env var)."""
    return redact_oc(str(e), kwargs.get("oc"))  # env OC and request OC are added by redact_oc


def handle_tool_error(func):
    """Decorator wrapping tool functions with standardized error handling.
    Catches ToolValidationError (with hints), ValueError (without hints),
    and Exception (unexpected errors). Works with both sync and async functions.
    """
    if inspect.iscoroutinefunction(func):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            scope = upstream_count.begin_retry_scope()   # #141: one transient retry per uncapped call
            try:
                return await func(*args, **kwargs)
            except ToolValidationError as e:
                msg = _redacted_error_text(e, kwargs)
                logger.warning(f"Validation error in {func.__name__}: {msg}")
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=msg,
                    hints=e.hints,
                    **getattr(e, "extra", {}),
                )
            except ValueError as e:
                msg = _redacted_error_text(e, kwargs)
                logger.warning(f"Validation error in {func.__name__}: {msg}")
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=msg,
                )
            except Exception as e:
                msg = _redacted_error_text(e, kwargs)
                logger.error(
                    f"Unexpected error in {func.__name__}: {msg}\n"
                    + "".join(traceback.format_tb(e.__traceback__))
                )
                return create_error_response(
                    error_code=ErrorCode.INTERNAL_ERROR,
                    message=f"Unexpected error: {msg}",
                )
            finally:
                upstream_count.end_retry_scope(scope)
        return async_wrapper
    else:
        @functools.wraps(func)
        def sync_wrapper(*args, **kwargs):
            scope = upstream_count.begin_retry_scope()   # #141: one transient retry per uncapped call
            try:
                return func(*args, **kwargs)
            except ToolValidationError as e:
                msg = _redacted_error_text(e, kwargs)
                logger.warning(f"Validation error in {func.__name__}: {msg}")
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=msg,
                    hints=e.hints,
                    **getattr(e, "extra", {}),
                )
            except ValueError as e:
                msg = _redacted_error_text(e, kwargs)
                logger.warning(f"Validation error in {func.__name__}: {msg}")
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=msg,
                )
            except Exception as e:
                msg = _redacted_error_text(e, kwargs)
                logger.error(
                    f"Unexpected error in {func.__name__}: {msg}\n"
                    + "".join(traceback.format_tb(e.__traceback__))
                )
                return create_error_response(
                    error_code=ErrorCode.INTERNAL_ERROR,
                    message=f"Unexpected error: {msg}",
                )
            finally:
                upstream_count.end_retry_scope(scope)
        return sync_wrapper


def slim_enabled() -> bool:
    """True only when SLIM_RESPONSE is one of 1/true/yes/on (case-insensitive, whitespace-trimmed)."""
    return os.getenv("SLIM_RESPONSE", "").strip().lower() in {"1", "true", "yes", "on"}


def slim_response(response: dict) -> dict:
    """Remove redundant raw XML when parsed data exists.
    When SLIM_RESPONSE is enabled (see slim_enabled), removes 'raw_content' only if 'ranked_data' exists.
    """
    if not slim_enabled():
        return response
    result = response.copy()
    if "ranked_data" in result:
        result.pop("raw_content", None)
        result.pop("id_note", None)  # the note explains raw_content ids
    return result


def compact_limit(n: int) -> Optional[int]:
    """Size cap for compact deployments: n when SLIM_RESPONSE is enabled (see slim_enabled), else None (no cap). None works in slices."""
    return n if slim_enabled() else None


SLIM_MAX_BYTES = 20_000  # PlayMCP budget: bytes of the tool text as JSON-RPC re-escaped on the wire
SLIM_MIN_STRING = 200    # strings are cut to at least this many characters first
SLIM_FALLBACK_STRING = 40  # last-resort minimum once nothing else can shrink
SLIM_KEEP_KEYS = frozenset({"status", "id", "mst", "error_code", "request_id", "upstream_type"})
SLIM_NOTE = "SLIM_RESPONSE 크기 한도(20KB)로 일부가 생략되었습니다. "
SLIM_NO_PARAMS_HINT = "이 도구로는 나머지를 받을 수 없음; SLIM_RESPONSE 해제 환경 사용"


def slim_hint(params) -> str:
    """Note text telling the caller how to get the rest, using only parameters the tool has."""
    options = []
    if "jo" in params:
        options.append("jo로 조문 지정")
    if "page" in params or "display" in params:
        options.append("page/display로 나누어 조회")
    if "sections" in params:
        # sections="summary" leaves the body out: it never returns more of the text
        note = SLIM_NOTE + ('전문(sections="full")은 SLIM_RESPONSE 하에서 받을 수 없습니다; '
                            'sections="summary"는 본문을 제외한 요약입니다. 전문이 필요하면 SLIM_RESPONSE 해제 환경을 사용하세요.')
        if options:
            note += " 나머지는 " + ", ".join(options) + "(으)로 받으세요."
        return note
    if not options:
        return SLIM_NOTE + SLIM_NO_PARAMS_HINT
    return SLIM_NOTE + "나머지는 " + ", ".join(options) + "(으)로 받으세요."


def _json_size(value) -> int:
    """Bytes of the tool text for ``value`` as it goes over the wire: the pretty JSON
    re-escaped as a JSON-RPC string (quotes, newlines and backslashes grow)."""
    text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return len(json.dumps(text, ensure_ascii=False).encode("utf-8"))


def _item_size(value, depth: int) -> int:
    """Wire bytes ``value`` takes inside the pretty JSON at nesting ``depth`` (indent included)."""
    text = json.dumps(value, ensure_ascii=False, indent=2, default=str)
    return len(json.dumps(text, ensure_ascii=False).encode("utf-8")) + 2 * depth * (text.count("\n") + 1) + 2


def _note_cut(log: list, where: str, before: int, after: int, unit: str) -> None:
    """Record a cut in ``log``; repeated cuts of the same field merge into one entry."""
    for entry in log:
        if entry[0] == where:
            entry[2] = after
            return
    log.append([where, before, after, unit])


def _cut_text(text: str, keep: int) -> str:
    """First ``keep`` characters; markup is cut after its last complete closing tag."""
    if text.lstrip()[:1] == "<":
        idx = text.rfind("</", 0, keep)
        end = text.find(">", idx) if idx > 0 else -1
        if 0 < end < keep:
            return text[:end + 1]
    return text[:keep]


def _slim_atomic(node) -> bool:
    """Dicts SLIM may drop whole but never cut inside (#91 review): law_as_of's
    partial_effect.effective_date_diff (a cut changes_on/errors list would read as "no change") and
    citation_verdicts' checks.staged view that carries it."""
    return isinstance(node, dict) and (("checked" in node and "changes_on" in node) or "diff_clear" in node)


def _shrink_once(node, excess: int, path: str, log: list, floor: int = 0, depth: int = 0,
                 min_str: int = SLIM_MIN_STRING, drop_keys: bool = False) -> bool:
    """Shrink the largest shrinkable part of ``node`` by about ``excess`` bytes.

    Cuts whole trailing list items or the tail of a long string, so the result
    stays valid JSON. A part is cut down toward the size of its next-largest
    sibling (``floor``) first, so one big list does not shrink to a single item
    while others stay whole. With ``drop_keys`` (last resort) unprotected entries
    are removed. Records what changed in ``log``; False when nothing can shrink.
    """
    children = [(k, v, _json_size(v)) for k, v in
                (node.items() if isinstance(node, dict) else enumerate(node))]
    children.sort(key=lambda kv: kv[2], reverse=True)
    for rank, (key, child, size) in enumerate(children):
        where = f"{path}.{key}" if path else str(key)
        sibling = children[1][2] if rank == 0 and len(children) > 1 else children[0][2]
        level_floor = max(floor, sibling if rank == 0 else 0)
        want = min(excess, max(size - level_floor, excess // 4, 1))  # bytes to free here
        if isinstance(child, str) and len(child) > min_str:
            keep = max(min_str, len(child) - max(want // 3, 1) - 1)
            node[key] = _cut_text(child, keep)
            _note_cut(log, where, len(child), len(node[key]), "자")
            return True
        if isinstance(child, list) and len(child) > 1:
            total = len(child)
            drop = 1
            freed = _item_size(child[-1], depth + 1)
            while total - drop > 1 and freed < want:
                drop += 1
                freed += _item_size(child[-drop], depth + 1)
            del child[total - drop:]
            _note_cut(log, where, total, total - drop, "건")
            return True
        if isinstance(child, (dict, list)) and child and not _slim_atomic(child) and _shrink_once(
                child, excess, where, log, level_floor, depth + 1, min_str, drop_keys):
            return True
        if drop_keys and not (isinstance(node, dict) and key in SLIM_KEEP_KEYS):
            del node[key]
            _note_cut(log, where, 1, 0, "건")
            return True
    return False


def enforce_slim_limit(result, limit: int = SLIM_MAX_BYTES, note: str = SLIM_NOTE + SLIM_NO_PARAMS_HINT):
    """Keep a tool result within ``limit`` wire bytes when SLIM_RESPONSE is enabled.

    No-op by default and for non-dict or already small results. Otherwise
    shrinks a copy (drops trailing list items, cuts long strings, as a last
    resort drops unprotected keys; always valid JSON) and adds ``truncated: true``,
    ``truncated_fields`` and a ``truncated_note`` saying how to fetch the rest.
    ``raw_content`` stays a string: JSON text is shrunk as data and dumped back,
    markup is cut after a closing tag with ``raw_content_partial: true``.
    """
    if not slim_enabled() or not isinstance(result, dict) or _json_size(result) <= limit:
        return result
    work = copy.deepcopy(result)
    as_data = False  # work["raw_content"] holds parsed JSON while it is shrunk
    if work.get("ranked_data"):
        work.pop("raw_content", None)  # parsed copy exists
    elif isinstance(work.get("raw_content"), str) and work["raw_content"].lstrip()[:1] in ("{", "["):
        try:
            work["raw_content"] = json.loads(work["raw_content"])
            as_data = True
        except ValueError:
            pass

    def materialize() -> dict:
        """``work`` as it will be returned (raw_content back to a JSON string)."""
        if not as_data:
            return work
        final = dict(work)
        final["raw_content"] = json.dumps(work["raw_content"], ensure_ascii=False)
        return final

    log: list = []
    reserve = 900  # room for the truncated_* fields added below
    for min_str, drop_keys in ((SLIM_MIN_STRING, False), (SLIM_FALLBACK_STRING, False), (SLIM_FALLBACK_STRING, True)):
        while True:
            final = materialize()
            excess = _json_size(final) - (limit - reserve)
            if excess <= 0:
                break
            if as_data:  # data inside raw_content counts for more once it is escaped text
                excess = max(1, excess * _json_size(work) // max(_json_size(final), 1))
            if not _shrink_once(work, excess, "", log, min_str=min_str, drop_keys=drop_keys):
                break
        if _json_size(materialize()) <= limit - reserve:
            break
    out = materialize()
    if isinstance(out.get("raw_content"), str) and not as_data and any(e[0] == "raw_content" for e in log):
        out["raw_content_partial"] = True
    earlier = result.get("truncated_fields") if isinstance(result.get("truncated_fields"), list) else []
    earlier_note = result.get("truncated_note") if isinstance(result.get("truncated_note"), str) else ""
    out["truncated"] = True  # a brief/page cut made before this one is kept (truncated_detail stays as it was)
    out["truncated_fields"] = earlier + [f"{w}: {b}{u} 중 {a}{u}만 표시" for w, b, a, u in log[-8:]]
    out["truncated_note"] = (earlier_note + " " + note) if earlier_note else note
    if _json_size(out) > limit:  # still too big (protected keys): keep only the identifiers
        out = {k: v for k, v in out.items() if k in SLIM_KEEP_KEYS and not isinstance(v, (dict, list))}
        out["truncated"] = True
        out["truncated_note"] = note
    return out


def mark_slim_cut(result: dict, note: str) -> dict:
    """Flag a result that SLIM_RESPONSE shortened: ``truncated: true`` plus how to get the rest."""
    result["truncated"] = True
    notes = result.setdefault("truncated_notes", [])
    if note not in notes:
        notes.append(note)
    return result


def slim_limited(func):
    """Decorator: run ``enforce_slim_limit`` on the tool's dict result (sync or async).

    The note names only parameters the tool really has (see ``slim_hint``).
    """
    note = slim_hint(inspect.signature(func).parameters)

    if inspect.iscoroutinefunction(func):
        @functools.wraps(func)
        async def async_wrapper(*args, **kwargs):
            return enforce_slim_limit(await func(*args, **kwargs), note=note)
        return async_wrapper

    @functools.wraps(func)
    def sync_wrapper(*args, **kwargs):
        return enforce_slim_limit(func(*args, **kwargs), note=note)
    return sync_wrapper  # the SDK runs sync tool functions in a worker thread (anyio.to_thread)


UPSTREAM_CALLS_META_KEY = "lexlink/upstream_calls"
# Requests whose handlers can call resolve_oc (law.go.kr): each gets the OC of its own HTTP request,
# never one inherited from the request that created the session.
_OC_METHODS = frozenset({"tools/call", "resources/read", "prompts/get"})


def _mask_oc(obj):
    """``obj`` with the current secret OCs masked in every string (keys included)."""
    if isinstance(obj, str):
        return redact_oc(obj)
    if isinstance(obj, dict):
        return {_mask_oc(k): _mask_oc(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask_oc(v) for v in obj]
    return obj


def _mask_call_result(result: dict) -> None:
    """Mask the caller's own OC literally in the tools/call result returned to that caller.

    Cached/shared bodies are only masked structurally (``redact_oc(shared=True)``); the literal
    caller OC is removed here, from this caller's copy only: ``content[].text`` and
    ``structuredContent`` (keys and values). The envelope (``content``/``type``/``text``/
    ``isError``/``_meta`` keys) is never touched, whatever the OC looks like.
    """
    for item in result.get("content") or []:
        if isinstance(item, dict) and isinstance(item.get("text"), str):
            item["text"] = redact_oc(item["text"])
    if result.get("structuredContent") is not None:
        result["structuredContent"] = _mask_oc(result["structuredContent"])


class LexLinkRequestMiddleware:
    """mcp 2.x ``ServerMiddleware``: per-request OC, upstream call count and OC masking.

    Runs for every inbound request in both protocol eras (2025-11-25 sessions and 2026-07-28
    stateless requests) and on stdio, in the task that awaits the handler. The SDK runs sync tool
    functions in ``anyio.to_thread.run_sync``, which copies this task's context, so the OC and the
    counter contextvars reach the tool (``run_coroutine_sync`` copies them too; any other thread a
    tool spawns must do so as well).

    - ``tools/call``, ``resources/read``, ``prompts/get``: the ``X-LexLink-OC`` header of the HTTP
      request carrying this message (``ctx.request.headers``; none on stdio) becomes the request OC
      (``oc_context``; only with LEXLINK_ACCEPT_OC_HEADER=true).
    - ``tools/call``: law.go.kr requests are counted around the whole handler (error results
      included); the count goes into ``result._meta["lexlink/upstream_calls"]`` and, for the HTTP
      request log, into the per-HTTP-request holder ``raw_logger.LoggingMiddleware`` put in the ASGI
      scope state (so sessionless requests are counted too). The caller's own OC is masked in the
      result returned to that caller, and in the message/data of a JSON-RPC error.
    """

    async def __call__(self, ctx, call_next):
        method = getattr(ctx, "method", None)
        if method not in _OC_METHODS or getattr(ctx, "request_id", None) is None:
            return await call_next(ctx)
        request = getattr(ctx, "request", None)
        is_call = method == "tools/call"
        oc_token = oc_context.begin_request_oc(getattr(request, "headers", None))
        counter = start_counter() if is_call else None
        count = 0
        answered = False
        try:
            try:
                result = await call_next(ctx)
            except Exception as exc:
                masked = _masked_mcp_error(exc)
                if masked is exc:
                    raise
                raise masked from None  # the original message carries the OC
            answered = True
            if is_call and isinstance(result, dict) and oc_context.get_request_oc():
                _mask_call_result(result)
        finally:
            if counter is not None:
                count = end_counter(counter)
                # A JSON-RPC error (e.g. malformed params rejected before the tool ran) is only
                # counted when law.go.kr was actually called, as with mcp 1.26 (no count logged).
                if answered or count:
                    upstream_count.record(request, ctx.request_id, count)
            oc_context.end_request_oc(oc_token)
        if is_call and isinstance(result, dict):
            meta = result.get("_meta")
            result["_meta"] = {**(meta if isinstance(meta, dict) else {}), UPSTREAM_CALLS_META_KEY: count}
        return result


class _OcMaskingLogFilter(logging.Filter):
    """Mask secret OCs (env OC and the current request OC) in SDK log records.

    mcp 2.x logs ``str(exc)`` of failed tools/resources and tracebacks of unexpected ones; such
    text can carry the caller's OC. The record is rendered once here (message and traceback) and
    masked; the record keeps its level and logger.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            if oc_context.secret_ocs():
                record.msg = redact_oc(record.getMessage())
                record.args = None
                if record.exc_info and not record.exc_text:
                    record.exc_text = logging.Formatter().formatException(record.exc_info)
                if record.exc_text:
                    record.exc_text = redact_oc(record.exc_text)
                if record.stack_info:
                    record.stack_info = redact_oc(record.stack_info)
        except Exception:  # never drop or break a log line
            pass
        return True


_OC_LOG_FILTER = _OcMaskingLogFilter()


def install_sdk_log_masking() -> None:
    """Attach the OC-masking filter to every ``mcp`` SDK logger (idempotent).

    Logger filters do not propagate to child loggers, so each one is attached individually; the
    SDK creates its loggers at import time, and the modules that handle requests are imported by
    then (``mcp.server.mcpserver`` imports the runner, transports and dispatcher).
    """
    import mcp.server.mcpserver  # noqa: F401 - make sure the SDK loggers exist
    import mcp.server.streamable_http_manager  # noqa: F401
    import mcp.server.sse  # noqa: F401
    import mcp.server.stdio  # noqa: F401
    names = [n for n in list(logging.Logger.manager.loggerDict) if n == "mcp" or n.startswith("mcp.")]
    for name in names:
        lg = logging.getLogger(name)
        if _OC_LOG_FILTER not in lg.filters:
            lg.addFilter(_OC_LOG_FILTER)


def _masked_mcp_error(exc: Exception) -> Exception:
    """An ``MCPError`` whose message/data still contain a secret OC, rebuilt with them masked.

    Any other exception (and an MCPError without an OC) is returned unchanged.
    """
    from mcp.shared.exceptions import MCPError
    if not isinstance(exc, MCPError):
        return exc
    message, data = _mask_oc(exc.message), _mask_oc(exc.data)
    if message == exc.message and data == exc.data:
        return exc
    return MCPError(exc.code, message, data)



from .params import map_params_to_upstream
from .parser import parse_xml_response, extract_law_list, update_law_list, extract_items_list, update_items_list
from .cache import get_cache
from .resolver import get_resolver
from .ranking import rank_search_results, should_apply_ranking


ID_NOTE = (
    "raw_content의 id는 행 번호입니다. service 호출에는 판례일련번호·법령ID·"
    "법령일련번호(MST) 등 실제 키를 쓰세요."
)


ORDIN_ID_NOTE = (
    " 자치법규는 ordin_service(id=자치법규ID) 또는 ordin_service(mst=자치법규일련번호)로 조회하며, "
    "자치법규일련번호를 id에 넣으면 NOT_FOUND입니다."
)


def rename_row_ids_to_rank(response: dict) -> dict:
    """Rename each ranked_data row's ``id`` (upstream row index 1,2,3) to ``rank``.

    Upstream search rows carry ``id`` = row number, not a key usable in service
    calls. Only ``ranked_data`` is touched (raw_content stays as returned);
    rows without ``id`` are left alone. Handles list and single-dict rows.
    Adds ``id_note`` only when raw_content is kept and some row had an ``id``.
    Call after ranking, hooks and any raw_content rewrite.
    """
    ranked = response.get("ranked_data") if isinstance(response, dict) else None
    if not isinstance(ranked, dict):
        return response
    renamed = False
    ordinance = False
    for value in ranked.values():
        rows = value if isinstance(value, list) else [value]
        for row in rows:
            if isinstance(row, dict) and "id" in row:
                ordinance = ordinance or "자치법규ID" in row
                # rebuild so "rank" keeps the position of "id"
                items = [("rank" if k == "id" else k, v) for k, v in row.items()]
                row.clear()
                row.update(items)
                renamed = True
    if renamed and response.get("raw_content"):
        response["id_note"] = ID_NOTE + (ORDIN_ID_NOTE if ordinance else "")
    return response


def body_is_all_null(raw: str, response_type: str, echo_id: str = "") -> bool:
    """True when a service body only holds the literal "null"/blank for every scalar field.

    Some services answer an unknown id with HTTP 200 and ``"사건명": "null"`` etc.
    (plus an echo of the requested id, ignored via ``echo_id``).
    """
    try:
        if response_type == "JSON":
            data = json.loads(raw)
        elif response_type == "XML":
            data = parse_xml_response(raw)
        else:
            return False
    except Exception:
        return False
    root = next(iter(data.values())) if isinstance(data, dict) and len(data) == 1 else data
    if not isinstance(root, dict):
        return False
    def leaves(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                yield from leaves(v)
        elif isinstance(obj, list):
            for v in obj:
                yield from leaves(v)
        elif obj is not None:
            yield str(obj).strip()

    values = [v for v in leaves(root) if v != echo_id]
    return "null" in values and all(v in ("", "null") for v in values)


def trim_raw_to_ranked(response: dict, response_type: str) -> dict:
    """Make a JSON ``raw_content`` carry only the rows of ``ranked_data``.

    ``run_search`` over-fetches up to 100 rows to re-rank; without this the whole
    window (or, past the end, an unrelated upstream page) stays in ``raw_content``
    next to the requested page. Rows keep every upstream field (including ``id``).
    XML keeps the matching ``<tag id="n">`` elements in ranked order (left as is when
    they cannot be matched by ``id``). HTML bodies, errors and responses without
    ``ranked_data`` are left as is.
    """
    ranked = response.get("ranked_data")
    raw = response.get("raw_content")
    if (response_type not in ("JSON", "XML") or response.get("status") != "ok"
            or not isinstance(ranked, dict) or not isinstance(raw, str)):
        return response
    if response_type == "XML":
        return _trim_xml_raw(response, ranked, raw)
    try:
        data = json.loads(raw)
    except ValueError:
        return response
    if not isinstance(data, dict) or len(data) != 1:
        return response
    root_key = next(iter(data))
    if not isinstance(data[root_key], dict):
        return response
    response["raw_content"] = json.dumps({root_key: ranked}, ensure_ascii=False)
    return response


def _trim_xml_raw(response: dict, ranked: dict, raw: str) -> dict:
    import xml.etree.ElementTree as ET

    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        return response
    for key, value in ranked.items():
        rows = value if isinstance(value, list) else [value]
        if not (rows and all(isinstance(r, dict) and r.get("id") for r in rows)):
            continue
        elems = {e.get("id"): e for e in root.findall(key)}
        if not elems or any(str(r["id"]) not in elems for r in rows):
            return response
        for e in list(elems.values()):
            root.remove(e)
        for r in rows:
            root.append(elems[str(r["id"])])
        response["raw_content"] = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
        return response
    # no rows (e.g. past the end): drop any stray rows of the over-fetched page
    for key, value in ranked.items():
        if isinstance(value, list) and not value:
            for e in root.findall(key):
                root.remove(e)
            response["raw_content"] = '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode")
    return response


def detect_items_key(parsed_data: dict) -> Optional[str]:
    """Find the single list-of-dicts key in a parsed search response.

    Upstream list keys don't always match the target name (e.g. target
    "ttSpecialDecc" → root "Decc", list "decc"; "moelCgmExpc" → "cgmExpc").
    Returns the key when exactly one candidate exists, else None.
    """
    if not isinstance(parsed_data, dict):
        return None
    candidates = [
        k for k, v in parsed_data.items()
        if (isinstance(v, list) and v and all(isinstance(i, dict) for i in v))
        or (isinstance(v, dict) and v and k.lower() not in ("basicinfo", "기본정보"))
    ]
    # Prefer real lists over single-item dicts
    lists = [k for k in candidates if isinstance(parsed_data[k], list)]
    if len(lists) == 1:
        return lists[0]
    if not lists and len(candidates) == 1:
        return candidates[0]
    return None


OVER_FETCH_WINDOW = 100  # upstream max rows per request


def validate_paging(page, display) -> tuple[int, int]:
    """Return ``(page, display)`` as ints; page < 1 or display < 1 is a validation error."""
    try:
        p = int(str(page).strip()) if page not in (None, "") else 1
        d = int(str(display).strip()) if display not in (None, "") else 20
    except (TypeError, ValueError):
        raise ToolValidationError(
            f"page/display는 정수여야 합니다 (page={page!r}, display={display!r})",
            hints=["page는 1 이상, display는 1~100 사이의 정수를 사용하세요"],
        )
    if p < 1 or d < 1:
        raise ToolValidationError(
            f"page와 display는 1 이상이어야 합니다 (page={p}, display={d}). "
            f"page and display must be >= 1.",
            hints=["page는 1부터 시작합니다", "display는 1~100 사이로 지정하세요 (100 초과는 100으로 제한)"],
        )
    return p, d


def run_ranked_paging(
    *,
    fetch,
    upstream_params: dict,
    page: int,
    display: int,
    over_fetch_key: str,
    response_type: str,
    load,
    rank,
):
    """Page a ranked (over-fetched) search with a stable row order.

    Row order: the relevance-ranked first 100 upstream rows (the window), then
    upstream rows 101+ in upstream order. For ``offset = (page-1)*display``:

    - inside the window: rank the window and slice (ranking_applied None);
    - beyond it: fetch the size-100 upstream page(s) covering the slice
      (ranking_applied False);
    - straddling it: ranked tail + head of upstream page 2 ("partial").

    ``fetch(params) -> response``; ``load(response) -> (parsed, items) | None``;
    ``rank(items) -> items``. Returns ``(response, parsed, rows, applied)`` where
    ``parsed`` is None when nothing could be parsed (response returned as is,
    including any error response from a failed fetch).
    """
    W = OVER_FETCH_WINDOW
    offset = (page - 1) * display

    def request(upstream_page: int) -> dict:
        q = dict(upstream_params)
        q["page"] = str(upstream_page)
        q[over_fetch_key] = str(W)
        # The upstream sizes pages by display (numOfRows is ignored), for XML as well as JSON: without this
        # an XML window page kept the caller's display and was sliced as if it held W rows (#111)
        q["display"] = str(W)
        return fetch(q)

    if offset + display <= W:
        resp = request(1)
        loaded = load(resp) if resp.get("status") == "ok" else None
        if not loaded or not loaded[1]:
            return resp, None, None, None
        parsed, items = loaded
        return resp, parsed, rank(items)[offset:offset + display], None

    if offset >= W:
        first = offset // W + 1
        last = (offset + display - 1) // W + 1
        base_resp = base_parsed = None
        combined: list = []
        for up in range(first, last + 1):
            resp = request(up)
            if resp.get("status") != "ok":
                return resp, None, None, None
            loaded = load(resp)
            if base_resp is None:
                base_resp = resp
            if not loaded:
                return base_resp, None, None, False
            if base_parsed is None:
                base_parsed = loaded[0]
            combined.extend(loaded[1])
        start = offset - (first - 1) * W
        return base_resp, base_parsed, combined[start:start + display], False

    # straddles the window boundary
    resp1 = request(1)
    loaded1 = load(resp1) if resp1.get("status") == "ok" else None
    if not loaded1 or not loaded1[1]:
        return resp1, None, None, None
    parsed1, items1 = loaded1
    ranked1 = rank(items1)
    if len(items1) < W:  # whole result set fits in the window
        return resp1, parsed1, ranked1[offset:offset + display], None
    tail = ranked1[offset:W]
    resp2 = request(2)
    if resp2.get("status") != "ok":
        return resp2, None, None, None
    loaded2 = load(resp2)
    head = loaded2[1][:offset + display - W] if loaded2 else []
    return resp1, parsed1, tail + head, "partial"


NO_RESULTS_MESSAGE = "검색 결과가 없습니다."
NO_RESULTS_HINTS = [
    "검색어를 줄이거나 핵심 단어만 사용해 보세요",
    "약칭 대신 정식 명칭으로 검색해 보세요",
]
NO_RESULTS_BODY_HINT = "search=2(본문 검색)로 다시 시도해 보세요"


def _total_count(response: dict) -> Optional[int]:
    """totalCnt from ranked_data or raw_content, None when not found."""
    ranked = response.get("ranked_data")
    if isinstance(ranked, dict) and ranked.get("totalCnt") not in (None, ""):
        try:
            return int(str(ranked["totalCnt"]).strip())
        except ValueError:
            pass
    raw = response.get("raw_content")
    if isinstance(raw, str):
        m = re.search(r'(?:totalCnt|검색결과개수)["\']?\s*[:>=]\s*["\']?\s*(\d+)', raw)
        if m:
            return int(m.group(1))
        if _is_empty_notice(raw):
            return 0
    return None


def _is_empty_notice(raw: str) -> bool:
    """True for an upstream ``{"Law": "일치하는 ... 정보가 없습니다 ..."}`` empty-result body."""
    try:
        data = json.loads(raw)
    except ValueError:
        return False
    if not isinstance(data, dict) or len(data) != 1:
        return False
    value = next(iter(data.values()))
    return isinstance(value, str) and "정보가 없습니다" in value


def add_no_results_guidance(response: dict, *, body_search: bool = False) -> dict:
    """Add warning/message/hints to an ok search response whose total is 0."""
    if not isinstance(response, dict) or response.get("status") != "ok":
        return response
    if _total_count(response) != 0:
        return response
    response["warning"] = "no_results"
    response["message"] = NO_RESULTS_MESSAGE
    response["hints"] = list(NO_RESULTS_HINTS) + ([NO_RESULTS_BODY_HINT] if body_search else [])
    return response


NO_MORE_RESULTS_HINT = "no_more_results: 요청한 page가 마지막 페이지를 넘었습니다. 더 낮은 page를 사용하세요"


def add_no_more_results_hint(response: dict, page: int, display: int) -> dict:
    """Hint ``no_more_results`` when the page starts past a non-empty result set."""
    if not isinstance(response, dict) or response.get("status") != "ok":
        return response
    total = _total_count(response)
    if total and (page - 1) * display >= total:
        hints = list(response.get("hints") or [])
        hints.append(NO_MORE_RESULTS_HINT)
        response["hints"] = hints
    return response


def run_search(
    *,
    get_client,
    target: str,
    query: str,
    snake_params: dict,
    response_type: str = "XML",
    display: int = 20,
    ranking_field: Optional[str] = None,
    list_type: Optional[str] = None,
    item_category: Optional[str] = None,
    over_fetch_key: str = "numOfRows",
    over_fetch: bool = True,
    post_rank_hook=None,
    finalize_ids: bool = True,
) -> dict:
    """Common search tool logic.
    Handles: law name resolution, caching, param mapping, API call, XML/JSON parsing,
    relevance ranking (3 pipelines), alias learning, trimming, slim_response.
    """
    # Resolve law name aliases (e.g., "자통법" → "자본시장과 금융투자업에 관한 법률")
    resolver = get_resolver()
    resolved_query = resolver.resolve(query)
    if resolved_query != query:
        snake_params["query"] = resolved_query
        logger.info(f"Resolved query: '{query}' → '{resolved_query}'")

    page, display = validate_paging(snake_params.get("page", 1), display)
    upstream_params = map_params_to_upstream(snake_params)

    original_display = display
    ranking_enabled = (
        response_type in ("XML", "JSON")
        and ranking_field is not None
        and list_type is not None
        and should_apply_ranking(resolved_query)
    )
    use_paging = ranking_enabled and over_fetch and display < OVER_FETCH_WINDOW

    cache = get_cache()
    client_holder: list = []

    def fetch(params: dict) -> dict:
        upstream_count.count_logical_call()   # cache hits included (#91 per-call budget)
        cached = cache.get(target, params)
        if cached is not None:
            return cached
        if not client_holder:
            client_holder.append(get_client())
        resp = client_holder[0].get("/DRF/lawSearch.do", params, response_type)
        cache.put(target, params, resp)
        return dict(resp)

    def parse(resp: dict):
        raw_content = resp.get("raw_content", "")
        if not raw_content:
            return None
        if response_type == "JSON":
            import json as _json
            try:
                json_data = _json.loads(raw_content)
                # JSON responses have a root key (e.g., "LawSearch", "PrecSearch")
                return list(json_data.values())[0] if json_data else None
            except (ValueError, IndexError):
                return None
        return parse_xml_response(raw_content)

    state = {"category": item_category}

    def extract(parsed: dict) -> list:
        if list_type == "law":
            return extract_law_list(parsed)
        if list_type == "items":
            items = extract_items_list(parsed, state["category"])
            if not items:
                # Fallback: item_category didn't match the response's
                # list key (e.g. target "ttSpecialDecc" vs list key "decc").
                # If the response has exactly one list-of-dicts, use it.
                detected = detect_items_key(parsed)
                if detected:
                    state["category"] = detected
                    items = extract_items_list(parsed, detected)
            return items
        items = parsed.get(list_type, [])
        return items if isinstance(items, list) else ([items] if items else [])

    def store(parsed: dict, rows: list) -> dict:
        if list_type == "law":
            parsed = update_law_list(parsed, rows)
            parsed["numOfRows"] = str(original_display)
        elif list_type == "items":
            parsed = update_items_list(parsed, rows, state["category"])
            parsed["display"] = str(original_display)
        else:
            parsed[list_type] = rows
            parsed["numOfRows"] = str(original_display)
        parsed["page"] = str(page)
        return parsed

    def load(resp: dict):
        parsed = parse(resp)
        if not parsed:
            return None
        return parsed, extract(parsed)

    applied = None
    if use_paging:
        response, parsed_data, rows, applied = run_ranked_paging(
            fetch=fetch, upstream_params=upstream_params, page=page, display=display,
            over_fetch_key=over_fetch_key, response_type=response_type, load=load,
            rank=lambda items: rank_search_results(items, query, ranking_field),
        )
        if parsed_data is not None:
            response["ranked_data"] = store(parsed_data, rows)
            if list_type == "law" and rows:
                resolver.learn_from_results(rows)
            if post_rank_hook and rows:
                post_rank_hook(rows)
    else:
        response = fetch(upstream_params)
        if response.get("status") == "ok" and response_type in ("XML", "JSON"):
            parsed_data = parse(response)
            if parsed_data:
                if ranking_enabled:
                    items = extract(parsed_data)
                    if items:
                        # display >= 100 (or over_fetch off): rank within the page upstream returned
                        ranked_items = rank_search_results(items, query, ranking_field)
                        if len(ranked_items) > original_display:
                            ranked_items = ranked_items[:original_display]
                        response["ranked_data"] = store(parsed_data, ranked_items)
                        if list_type == "law" and ranked_items:
                            resolver.learn_from_results(ranked_items)
                        if post_rank_hook:
                            post_rank_hook(ranked_items)
                    else:
                        response["ranked_data"] = parsed_data  # empty page: still expose it
                else:
                    response["ranked_data"] = parsed_data

    if applied is not None:
        response["ranking_applied"] = applied
    add_no_more_results_hint(response, page, display)
    add_no_results_guidance(
        response,
        body_search=str(snake_params.get("search", "")) in ("1", "2") and target != "aiSearch",
    )
    if ranking_enabled:
        trim_raw_to_ranked(response, response_type)
    if finalize_ids:
        rename_row_ids_to_rank(response)
    return slim_response(response)


def _fields_empty(raw: str, response_type: str, fields: list[str]) -> bool:
    """True when every field in ``fields`` is missing or blank in the body."""
    if response_type == "JSON":
        try:
            import json as _json
            data = _json.loads(raw)
            root = list(data.values())[0] if isinstance(data, dict) and data else {}
            if not isinstance(root, dict):
                return False
        except Exception:
            return False
        return all(not str(root.get(f) or "").strip() for f in fields)
    if response_type == "XML":
        for f in fields:
            fe = re.escape(f)
            for m in re.finditer(rf'<{fe}>(.*?)</{fe}>', raw, flags=re.DOTALL):
                inner = re.sub(r'<!\[CDATA\[(.*?)\]\]>', r'\1', m.group(1), flags=re.DOTALL)
                if inner.strip():
                    return False
        return True
    return False


# Precedent 데이터출처명 values whose body the law.go.kr API does not provide
PREC_NO_BODY_SOURCES = {"국세법령정보시스템"}


def annotate_prec_body_availability(response: dict) -> dict:
    """Mark prec search items whose body is not served by the API."""
    ranked = response.get("ranked_data") if isinstance(response, dict) else None
    items = ranked.get("prec") if isinstance(ranked, dict) else None
    if isinstance(items, dict):
        items = [items]
    for item in items or []:
        if isinstance(item, dict) and item.get("데이터출처명") in PREC_NO_BODY_SOURCES:
            item["본문제공"] = "API 미제공"
    return response


def _body_fields_blank(raw: str, response_type: str, fields: list[str]) -> bool:
    """True when at least one of ``fields`` is present in the body and every present one is blank.

    A body without any of the fields (an error text, another schema) is not "a record with
    an empty body", so it does not count.
    """
    if not raw or not _fields_empty(raw, response_type, fields):
        return False
    if response_type == "JSON":
        try:
            data = json.loads(raw)
            root = list(data.values())[0] if isinstance(data, dict) and data else {}
        except Exception:
            return False
        return isinstance(root, dict) and any(f in root for f in fields)
    if response_type == "XML":
        return any(re.search(rf"<{re.escape(f)}[ >/]", raw) for f in fields)
    return False


def _annotate_empty_body(response: dict, full: dict, body_fields, response_type: str) -> dict:
    """Add the machine-readable ``empty_body`` warning (see run_service ``body_fields``)."""
    if body_fields and response.get("status") == "ok" \
            and _body_fields_blank(full.get("raw_content", ""), response_type, body_fields):
        response["warning"] = "empty_body"
        response["empty_fields"] = list(body_fields)
        response["message"] = (
            "업스트림이 이 문서의 본문 필드(" + ", ".join(body_fields) + ")를 모두 비워서 반환했습니다. "
            "기록은 존재하지만 내용이 제공되지 않았으므로 본문이 없다고 단정하지 말고 다른 출처로 확인하세요. "
            "The upstream returned this record with every body field empty."
        )
        response["hints"] = [
            "법제처 데이터 자체가 비어 있는 경우입니다(LexLink가 내용을 지우지 않음)",
            "같은 사건의 다른 일련번호나 원 출처(법원·헌법재판소·부처 사이트)에서 본문을 확인하세요",
        ]
    return response


def run_service(
    *,
    get_client,
    target: str,
    snake_params: dict,
    response_type: str = "XML",
    sections: Optional[str] = None,
    full_text_fields: Optional[list[str]] = None,
    summary_required_fields: Optional[list[str]] = None,
    body_fields: Optional[list[str]] = None,
    size_mode: Optional[str] = None,
    offset: Optional[int] = None,
    max_chars: Optional[int] = None,
    body_field: Optional[str] = None,
    page_drop_fields: tuple = (),
    has_jo: bool = False,
    opinion_kind: str = "supreme",
    slim_finish=None,
) -> dict:
    """Common service tool logic. Handles: param mapping, API call, section filtering.

    Args:
        sections: "summary" to exclude full-text fields (reduces response size for
                  PlayMCP 20KB limit), "full" for the complete response. None is the
                  complete response too, unless ``size_mode`` is set (see below).
        size_mode: "case" (prec/detc/expc/decc) or "law" (law/eflaw) turns on the size-aware
                  modes of ``sizing``: sections=None gives the full body up to
                  ``sizing.AUTO_BRIEF_THRESHOLD`` characters and a brief view above it;
                  "brief"; ``offset``/``max_chars`` character paging. Only the six public
                  tools pass it: every other caller keeps getting the full body.
        body_field: the case-law body field to size/page (``size_mode="case"``).
        page_drop_fields: fields only the first page carries (``size_mode="case"``).
        has_jo: the request names one article (law brief keeps it whole, adds the TOC).
        opinion_kind: "supreme" (prec), "detc" (헌재: opinions detected, never mapped) or "plain" (expc/decc).
        full_text_fields: List of field names to strip when sections="summary".
                         These are the verbose prose fields (판례내용, 전문, 이유, etc.)
        summary_required_fields: Fields that make a summary useful (e.g. 판시사항,
                         판결요지). If all are empty, full_text_fields are kept and
                         sections="summary_fallback" is reported.
        body_fields: The fields that carry the document itself. When the upstream
                         answers ok but every one of them is empty (a record exists, its
                         text was not supplied), the result gets ``warning: "empty_body"``
                         with ``empty_fields`` so the caller does not read it as a decision
                         with no content. Applies in every ``sections`` mode.
    """
    # A non-numeric id/mst makes law.go.kr answer HTTP 500, which would read as an upstream
    # fault ("not your fault"); it is the caller's input, so refuse it before the call.
    from .law_extras import validate_digits
    for key in ("id", "mst"):
        if snake_params.get(key) is not None:
            snake_params[key] = validate_digits(snake_params[key], key, allow_empty=True) or snake_params[key]

    response_type = str(response_type).upper()  # "xml"/"json" must behave like "XML"/"JSON"
    upstream_params = map_params_to_upstream(snake_params)

    # The cache always holds the FULL upstream response; brief/summary/pages are derived from a copy.
    cache = get_cache()
    upstream_count.count_logical_call()   # cache hits included (#91 per-call budget)
    cached_full = cache.get(target, upstream_params)
    if cached_full is None:
        client = get_client()
        cached_full = client.get("/DRF/lawService.do", upstream_params, response_type)
        cache.put(target, upstream_params, cached_full)
    response = dict(cached_full)  # section filtering must not mutate the cached full response

    if size_mode and response.get("status") == "ok":
        response = _apply_size_mode(
            response, get_client=get_client, target=target, snake_params=snake_params,
            response_type=response_type, sections=sections, size_mode=size_mode, offset=offset,
            max_chars=max_chars, body_field=body_field, page_drop_fields=page_drop_fields,
            has_jo=has_jo, opinion_kind=opinion_kind, slim_finish=slim_finish)
        if sections != "summary":
            return _annotate_empty_body(response, cached_full, body_fields, response_type)

    # Section filtering: strip full-text fields when sections="summary"
    if sections == "summary" and full_text_fields and response.get("status") == "ok":
        raw = response.get("raw_content", "")
        if size_mode == "case" and body_field and raw:
            from . import sizing
            if response_type == "JSON":
                data = sizing._parse_json(raw)
                body = sizing.body_of(raw, body_field)
                if data is not None and body is not None:
                    response.update(sizing.size_fields(data, body_field, body, opinion_kind))
            elif response_type == "XML":
                response.update(sizing.case_size_fields_xml(raw, body_field))
        if (
            raw and summary_required_fields
            and _fields_empty(raw, response_type, summary_required_fields)
        ):
            response["sections"] = "summary_fallback"
            response["warning"] = (
                "판시사항·판결요지가 비어 있어 판례내용을 포함함 "
                "(sections=summary 요청이지만 본문 전체를 반환합니다)."
            )
        elif raw and response_type == "XML":
            # Strip XML tags for full-text fields
            for field in full_text_fields:
                raw = re.sub(
                    rf'<{re.escape(field)}>.*?</{re.escape(field)}>',
                    f'<{field}>[sections=summary: excluded for size — use sections="full" to retrieve]</{field}>',
                    raw, flags=re.DOTALL,
                )
            response["raw_content"] = raw
            response["sections"] = "summary"
            response["excluded_fields"] = full_text_fields
        elif raw and response_type == "JSON":
            try:
                import json as _json
                data = _json.loads(raw)
                # Walk the JSON tree and null out full-text fields
                def _strip(obj):
                    if isinstance(obj, dict):
                        for field in full_text_fields:
                            if field in obj:
                                obj[field] = f'[sections=summary: excluded for size — use sections="full" to retrieve]'
                        for v in obj.values():
                            _strip(v)
                    elif isinstance(obj, list):
                        for item in obj:
                            _strip(item)
                _strip(data)
                response["raw_content"] = _json.dumps(data, ensure_ascii=False)
                response["sections"] = "summary"
                response["excluded_fields"] = full_text_fields
            except:
                pass  # If JSON parsing fails, return unmodified

    return _annotate_empty_body(response, cached_full, body_fields, response_type)


def _apply_size_mode(response: dict, *, get_client, target: str, snake_params: dict, response_type: str,
                     sections: Optional[str], size_mode: str, offset: Optional[int],
                     max_chars: Optional[int], body_field: Optional[str], page_drop_fields: tuple,
                     has_jo: bool, opinion_kind: str = "supreme", slim_finish=None) -> dict:
    """Derive the brief/paged view from a full response (never mutates ``response``'s raw_content).
    ``slim_finish``: what the tool adds to the result afterwards (law: the #64 article fields), so a
    law page is fitted to the SLIM limit in its final shape."""
    from . import sizing
    from .search_budget import search_hard_max_chars, search_max_chars
    whole = size_mode == "law" and max_chars == 0   # #161 opt-in: the whole law, never capped
    if whole:
        max_chars = None
    paging = offset is not None or max_chars is not None
    is_json = response_type == "JSON"
    raw = response.get("raw_content", "")
    if size_mode == "case":
        if sections == "summary" or not is_json:
            return response
        if sections == "brief":
            return sizing.brief_case(response, body_field, opinion_kind)
        if paging:
            return sizing.page_case(response, body_field, offset, max_chars, tuple(page_drop_fields), opinion_kind)
        if sections is None:
            body = sizing.body_of(raw, body_field)
            if body is not None and len(body) > sizing.AUTO_BRIEF_THRESHOLD:
                return sizing.brief_case(response, body_field, opinion_kind)
        return response  # explicit "full": exactly what the upstream sent
    # law / eflaw
    if not is_json:
        return response
    if sections == "brief":
        if has_jo:
            whole_params = {k: v for k, v in snake_params.items() if k != "jo"}
            whole = run_service(get_client=get_client, target=target, snake_params=whole_params,
                                response_type=response_type, sections="full")
            if whole.get("status") != "ok":
                return response
            return sizing.brief_law(response, offset, max_chars, with_article=True,
                                    toc_source_raw=whole.get("raw_content"), finish=slim_finish)
        if max_chars is not None:
            _leave_page_rebuild(lambda mc: _toc_final(target, slim_finish, sections, offset, mc)(
                sizing.brief_law(response, offset, mc, finish=slim_finish)))
        return sizing.brief_law(response, offset, max_chars, finish=slim_finish, fit_chars=search_max_chars(),
                                final=_toc_final(target, slim_finish, sections, offset, max_chars))
    ef_yd = snake_params.get("ef_yd")
    hard = search_hard_max_chars()
    if paging:
        # #161: the page as sent (raw_content and all fields) stays within the hard limit
        try:
            whole_chars = _whole_sent_chars(response, target, slim_finish)
        except Exception:
            logger.warning("whole-law size skipped", exc_info=True)
            whole_chars = None

        def law_page(mc):
            return sizing.page_law(response, offset, mc, finish=slim_finish, ef_yd=ef_yd, fit_chars=hard,
                                   final=_toc_final(target, slim_finish, sections, offset, mc),
                                   whole_chars=whole_chars)
        _leave_page_rebuild(lambda mc: _toc_final(target, slim_finish, sections, offset, mc)(law_page(mc)))
        return law_page(max_chars)
    if sections is None and not has_jo and not whole:
        chars = sizing.law_article_chars(raw)
        if chars is not None and chars > sizing.AUTO_BRIEF_THRESHOLD:
            # #119: the TOC view keeps within the search soft limit (22K); a shortened page says so
            return sizing.brief_law(response, offset, max_chars, finish=slim_finish,
                                    fit_chars=search_max_chars(), auto=True,
                                    final=_toc_final(target, slim_finish, sections, offset, max_chars))
    if sections in (None, "full") and not has_jo and not whole and hard:
        return _cap_whole_law(response, target, sections, slim_finish, ef_yd, hard)
    return response


def _whole_sent_chars(response: dict, target: str, slim_finish) -> int:
    """#161: the size of the whole-law answer as sent (what max_chars=0 returns: statement and the
    whole-text size_note over the soft limit included)."""
    from .search_budget import search_max_chars, text_len, whole_text_noted
    return text_len(whole_text_noted(f"{target}_service",
                                     _toc_final(target, slim_finish, "full", None, None)(response), search_max_chars()))


def _cap_whole_law(response: dict, target: str, sections, slim_finish, ef_yd, hard: int) -> dict:
    """#161 (decision A, 2026-12-31): an unpaged whole law (sections "full", or omitted with article
    text within AUTO_BRIEF_THRESHOLD) whose answer as sent (statement and the whole-text size_note
    included) is over the hard limit comes back as the offset=0 page of the default size, with a
    size_note; max_chars=0 still gives everything. Within the limit: ``response`` itself."""
    from . import sizing
    try:
        size = _whole_sent_chars(response, target, slim_finish)
    except Exception:
        logger.warning("whole-law size check skipped", exc_info=True)
        return response
    if size <= hard:
        return response
    try:
        page = sizing.page_law(response, 0, None, finish=slim_finish, ef_yd=ef_yd, fit_chars=hard,
                               final=_toc_final(target, slim_finish, sections, 0, None), whole_chars=size)
    except ToolValidationError:   # no 조문단위 to page: served whole as before
        return response
    return {"size_note": sizing.whole_law_cap_note(size, hard, page), **page}


def _leave_page_rebuild(rebuild) -> None:
    """#127: hand the size wrapper (search_budget.full_text_sized) a pure rebuild of this law page for
    another max_chars, from the body already fetched: it measures a suggested max_chars without running
    the tool again (no upstream call, no cache lookup)."""
    from .search_budget import PAGE_REBUILD
    slot = PAGE_REBUILD.get()
    if slot is not None:
        slot["rebuild"] = rebuild


def _toc_final(target: str, slim_finish, sections, offset, max_chars):
    """The law TOC answer as the tool sends it (#119 size fit): the tool's own additions (``slim_finish``)
    and the statement the registration wrapper prepends from the same size arguments."""
    from .statements import add_statement
    args = {"sections": sections, "offset": offset, "max_chars": max_chars}

    def final(res: dict) -> dict:
        return add_statement(f"{target}_service", slim_finish(res) if slim_finish else res, args)
    return final


# ============================================================
# Public Legal Assistance Helpers
# ============================================================

OUTCOME_NOTE = (
    "결과는 각 판결의 '주문'만으로 분류한 휴리스틱이며 인용 가능한 판결 결과가 아닙니다. "
    "주문을 찾지 못하거나 해석이 애매하면 '불명'으로 둡니다. 승소율이 아닙니다: "
    "상고기각·항소기각·항고기각은 아래 심급 판단이 유지된 것일 뿐 원고 승소를 뜻하지 않고(대법원 상고기각은 원심 유지), "
    "파기환송·파기자판은 원심을 뒤집은 것이지만 파기환송은 최종 결론이 아니며, "
    "원판결변경은 제1심/원심 판결이 바뀐 것으로 어느 쪽이 이겼는지 이 라벨만으로는 알 수 없고, "
    "각하·공소기각은 본안 판단 없이 종결된 것이며, "
    "유죄(1심 유죄 선고)·무죄는 형사 결과로 민사의 승소와 다릅니다. 심급·당사자별로 해석해야 합니다."
)

# Legal term suffix patterns (Korean legal jargon indicators)
LEGAL_TERM_SUFFIXES = re.compile(
    r'[\uAC00-\uD7A3]{2,}(?:자|인|권|의무|행위|사항|절차|요건|책임|위반|처분|규정|조항|법률|계약|소송|재판|판결|채권|채무|손해|배상|이행|해제|해지|취소|무효|유효)'
)


LOW_RELEVANCE_WARNING = (
    "relevance_unverified: 결과 본문·법령명에서 질의어와 글자가 일치하는 부분을 찾지 못했습니다. "
    "약어·외국어·구어체 질의는 결과가 맞아도 이 경고가 뜰 수 있으니 내용을 직접 확인하세요"
)
RELEVANCE_UNCHECKABLE_WARNING = (
    "relevance_unverified: 질의에서 비교할 수 있는 2자 이상의 글자를 찾지 못해 "
    "결과의 관련성을 확인하지 못했습니다. 결과를 직접 확인하세요"
)
_RELEVANCE_FIELDS = ("법령명", "조문제목", "조문내용")


# Colloquial words that never appear in statute text but whose usual legal term does, e.g.
# 뺑소니 -> 도주차량 운전자의 가중처벌 (특정범죄 가중처벌법 제5조의3). Their legal terms count as lexical
# evidence so a correct aiSearch result is not flagged; the list is deliberately short.
COLLOQUIAL_LEGAL_TERMS = {"뺑소니": ("도주",)}


def _query_grams(query: str) -> set:
    """Character bigrams of each word. Single-character words and digit-only
    words yield nothing: they match dates, article numbers and particles by accident."""
    grams: set = set()
    for word in re.findall(r"[0-9A-Za-z\u3131-\u318E\uAC00-\uD7A3]+", query.lower()):
        if word.isdigit():
            continue
        grams.update(word[i:i + 2] for i in range(len(word) - 1))
    return grams


def low_relevance_warning(query: str, rows: list) -> Optional[str]:
    """Soft warning when no result's name/title/body shares a bigram with the query.

    aiSearch exposes no relevance score, so this is only a lexical hint, not a
    verdict: abbreviations, foreign terms and colloquial queries can warn even
    when the results are right. Never drops data. Rows without the content
    fields (e.g. appendix searches) are not judged.
    """
    rows = [r for r in rows if isinstance(r, dict) and any(k in r for k in _RELEVANCE_FIELDS)]
    if not rows:
        return None
    grams = _query_grams(query or "")
    if not grams:
        return RELEVANCE_UNCHECKABLE_WARNING
    for colloquial, terms in COLLOQUIAL_LEGAL_TERMS.items():
        if colloquial in (query or ""):
            for term in terms:
                grams |= _query_grams(term)
    for row in rows:
        text = " ".join(str(row.get(k, "")) for k in _RELEVANCE_FIELDS).lower()
        if any(g in text for g in grams):
            return None
    return LOW_RELEVANCE_WARNING


# Verb endings and particles cut from the end of a query word (longest first), so that
# 이혼하고 -> 이혼, 외도를 -> 외도, 퇴직금은 -> 퇴직금.
_TERM_ENDINGS = tuple(sorted({
    "싶어요", "싶습니다", "싶은데", "싶어서", "싶어", "싶다", "돌려줘요", "돌려주세요", "돌려받고", "돌려받을", "돌려받아",
    "해주세요", "해줘요", "하려고", "하려면", "했는데", "했어요", "했습니다", "합니다", "하는데", "하나요", "하고", "해서",
    "하는", "하면", "하여", "해요", "하다", "한다", "했다", "되나요", "됩니다", "되는", "돼요", "되고", "있나요", "있어요",
    "없어요", "않아요", "줘요", "주세요", "받고", "받을", "받는", "받아", "에서는", "에서", "으로", "에게", "한테", "이라",
    "라고", "까지", "부터", "보다", "처럼", "이", "가", "을", "를", "은", "는", "의", "에", "도", "로", "와", "과", "만",
}, key=len, reverse=True))
# Whole words that are only an ending or filler and carry no meaning of their own.
_TERM_FILLER = frozenset({
    "해서", "하고", "하는", "하면", "싶어요", "싶어", "싶다", "돌려줘요", "돌려주세요", "해요", "해주세요", "줘요", "주세요",
    "하나요", "되나요", "있나요", "인가요", "합니다", "됩니다", "돼요", "있어요", "없어요", "않아요", "받고", "받을", "받아",
    "관련", "경우", "사항", "규정", "대한", "대하여", "대해", "따라", "따른", "위한", "위하여", "있는", "없는", "해당", "방법",
    "문제", "가능", "여부", "어떻게", "어떤", "알려줘", "알려주세요", "법률", "법령", "조항", "조문", "해야", "그리고", "그런데",
    "하지만", "때문", "정도", "이상", "이하", "또는",
})
# Words in so many cases and statutes that matching one proves nothing on its own.
GENERIC_TERMS = frozenset({"재산", "청구", "보증금", "손해배상", "합의금"})
# Colloquial words and the statute word they usually stand for (matched as an alternative form).
_TERM_ALIASES = {"집주인": "임대인", "세입자": "임차인", "남편": "배우자", "아내": "배우자", "부인": "배우자"}


def _strip_ending(word: str) -> str:
    """``word`` without trailing particles/verb endings, never shorter than 2 characters."""
    changed = True
    while changed:
        changed = False
        for ending in _TERM_ENDINGS:
            if word.endswith(ending) and len(word) - len(ending) >= 2:
                word = word[: -len(ending)]
                changed = True
                break
    return word


def query_terms(query: str) -> list:
    """Meaningful words of ``query`` for a lexical overlap check, in order.

    Hangul/Latin/digit words with particles and verb endings cut (이혼하고 -> 이혼), minus
    digit-only words, fillers and endings standing alone (해서, 싶어요). Jamo-only strings
    (ㅋㅋㅋ) and single characters give nothing: the caller must then treat the overlap
    as unverifiable, not as a match.
    """
    terms: list = []
    for word in re.findall(r"[0-9A-Za-z\uAC00-\uD7A3]+", (query or "").lower()):
        if word.isdigit() or word in _TERM_FILLER:
            continue
        stem = _strip_ending(word)
        if len(stem) >= 2 and stem not in _TERM_FILLER and stem not in terms:
            terms.append(stem)
    return terms


def distinctive_terms(terms: list) -> list:
    """The terms that can show overlap on their own: ``terms`` minus GENERIC_TERMS. When
    every term is generic they all count (nothing better to compare)."""
    return [t for t in terms if t not in GENERIC_TERMS] or list(terms)


def matched_query_terms(terms: list, *texts) -> list:
    """The ``terms`` that occur in any of ``texts`` (case-insensitive) at the START of a word
    (a mid-word hit such as 외도 in 국외도피 does not count).

    A literal check only: it shows word overlap, not meaning, and can err both ways. A term
    also matches when (3+ characters) its stem without the last character occurs (양육권 in
    "양육", 퇴직금 in "퇴직급여"), when (4+ characters) both halves occur (공정이용 in
    "공정한 이용"), or through a colloquial alias (집주인 -> 임대인).
    """
    words = re.findall(r"[0-9a-z\uAC00-\uD7A3]+", " ".join(str(t) for t in texts if t).lower())

    def has(form: str) -> bool:
        # a word must START with the form (국외도피 does not contain 외도; 양육비 starts with 양육), or
        # for a 3+ character form END with it (임대차보호법 in 주택임대차보호법)
        return any(w.startswith(form) or (len(form) >= 3 and w.endswith(form)) for w in words)

    found = []
    for term in terms:
        forms = [term]
        if len(term) >= 3:
            forms.append(term[:-1])
        if term in _TERM_ALIASES:
            forms.append(_TERM_ALIASES[term])
        half = len(term) // 2
        if any(has(f) for f in forms) or (len(term) >= 4 and has(term[:half]) and has(term[half:])):
            found.append(term)
    return found


def counts_for_odds(terms: list, matched: list, matched_head: list) -> bool:
    """Whether a fetched case is counted by check_precedent_odds.

    One distinctive term: any match (사건명/판시사항/판결요지) counts. Two or more: a distinctive term
    of 3+ characters must match in the 사건명 or 판시사항 (``matched_head``), so a short common word
    (아이) matched only in a 판결요지 cannot count an unrelated case.
    """
    distinct = distinctive_terms(terms)
    if len(distinct) < 2:
        return counts_as_overlap(terms, matched)
    return any(t in distinct and len(t) >= 3 for t in matched_head)


_CRIMINAL_CASE_RE = re.compile(r"\d{2,4}\s*(?:도|노|고합|고단|고정|고약|감도|감고|감노|전도|전노|보도|재도|재노|치도|치고)\s*\d")


def is_criminal_case_number(case_no) -> bool:
    """True for a 사건번호 of a criminal kind (2012도14788, 2019노1234, 2020고합12)."""
    return bool(_CRIMINAL_CASE_RE.search(str(case_no or "")))


def counts_as_overlap(terms: list, matched: list) -> bool:
    """True when a distinctive (non-generic) query term is among ``matched``."""
    return bool(set(distinctive_terms(terms)) & set(matched))


# The 주문 ends at ANY following 【...】 heading (이유, 청구취지 및 항소취지, ...)
# or at a known [..] heading; the body is capped so a missing heading cannot
# swallow the judgment.
_ORDER_SECTION_RE = re.compile(
    r"[【\[]\s*주\s*문\s*[】\]](?P<body>.{0,4000}?)"
    r"(?=【[^】]{1,40}】|\[\s*(?:이\s*유|[가-힣 ]{0,15}취지|원심[가-힣 ]{0,6}|별\s*지[^\]]{0,20})\s*\]|$)",
    re.S,
)
_BR_RE = re.compile(r"<br\s*/?>", re.I)
_PAGI_RE = re.compile(r"파기\s*(?:한다|하고|하며|하여|함|환송|자판|[,，])")
_REMAND_RE = re.compile(
    r"파기.{0,300}?(?:환송|이송)\s*(?:한다|하고|함)"
    r"|(?:판결|결정)[을를]?\s*(?:중.{0,150}?)?취소.{0,300}?환송\s*(?:한다|하고|함)"
)
_PAGI_DISPOSED_RE = re.compile(r"파기\s*자판|파기.{0,300}?(?:기각|취소|지급하라|처한다|정한다|무죄|각하|면소|면제|공소)")
_CHANGE_RE = re.compile(r"(?:원심|제1심|원|제\s*1\s*심)\s*(?:판결|결정|명령|심판)[^.]{0,100}?(?:변경|취소)")
_APPEAL_REJECT_RE = re.compile(r"항소[을를]?\s*(?:모두\s*)?기각\s*(?:한다|하고|함)")
_PETITION_REJECT_RE = re.compile(r"(?<!재)(?<!특별)항고[을를]?\s*(?:모두\s*)?기각\s*(?:한다|하고|함)")
_SUPREME_REJECT_RE = re.compile(r"(?:상고|재항고|특별항고)[을를]?\s*(?:모두\s*)?기각\s*(?:한다|하고|함)")
_PROSECUTION_REJECT_RE = re.compile(r"공소[을를]?\s*기각")
_CRIMINAL_RE = re.compile(r"배상명령|에 처한다|무죄|선고를 유예|집행을 유예|추징|몰수|피고인")
_ACQUIT_RE = re.compile(r"무죄[를을]?\s*선고|피고인은\s*무죄")
_CONVICT_RE = re.compile(r"(?:징역|금고|구류|벌금|과료)[^.]{0,200}?처한다")
_GRANT_RE = re.compile(r"(?:청구|신청)[을를]?\s*(?:모두\s*)?인용|지급하라|이행하라|인도하라|지급한다")
_PARTIAL_RE = re.compile(r"일부\s*(?:를|만을|만)?\s*(?:인용|기각)|나머지\s*[가-힣 ]{0,10}[을를]?\s*(?:모두\s*)?기각")
_REJECT_RE = re.compile(r"(?:청구|신청|심판청구|재심)[을를]?\s*(?:모두\s*)?기각\s*(?:한다|하고|함)")
_DISMISS_RE = re.compile(r"각하\s*(?:한다|하고|함)")
_REVOKE_RE = re.compile(r"(?:처분|판정|재결|심결)[을를]\s*(?:모두\s*)?취소\s*(?:한다|하고|함)")


def extract_order(text: str) -> str:
    """Return the 주문 (disposition) section of a judgment's 판례내용, or ''."""
    if not text:
        return ""
    m = _ORDER_SECTION_RE.search(text)
    if not m:
        return ""
    body = _BR_RE.sub(" ", m.group("body"))
    return re.sub(r"\s+", " ", body).strip()


def classify_order(order: str) -> str:
    """Classify a 주문 string into an outcome label; '불명' when unclear.

    Only the 주문 is read (never recitals/이유), and conflicting or unfamiliar
    orders give '불명' rather than a guess. Precedence: any 파기 (-> 파기환송 /
    파기자판 / 파기) or 취소·환송 outranks 기각; a 원심/제1심 판결 변경·취소 is
    원판결변경 (a trailing "나머지 ... 기각" is only a modifier); then 항소기각,
    상고기각; criminal orders only 무죄/유죄/공소기각; civil orders 일부인용,
    인용, 기각, 각하, 취소 (처분). Not a win rate: 상고기각 means the lower
    ruling stands.
    """
    if not order:
        return "불명"
    if _REMAND_RE.search(order):
        return "파기환송"
    if _PAGI_RE.search(order):
        return "파기자판" if _PAGI_DISPOSED_RE.search(order) else "파기"
    if _CHANGE_RE.search(order):
        return "원판결변경"
    criminal = bool(_CRIMINAL_RE.search(order))
    grant = bool(_GRANT_RE.search(order))
    reject = bool(_REJECT_RE.search(order))
    dismiss = bool(_DISMISS_RE.search(order))
    for pattern, label in ((_APPEAL_REJECT_RE, "항소기각"), (_PETITION_REJECT_RE, "항고기각"), (_SUPREME_REJECT_RE, "상고기각")):
        if pattern.search(order):
            # civil: 항소기각 plus a grant/dismissal is a compound order -> don't guess
            return "불명" if (grant or dismiss) and not criminal else label
    if criminal or _PROSECUTION_REJECT_RE.search(order):
        found = [label for label, pattern in (("무죄", _ACQUIT_RE), ("유죄", _CONVICT_RE),
                                              ("공소기각", _PROSECUTION_REJECT_RE)) if pattern.search(order)]
        return found[0] if len(found) == 1 else "불명"
    if _PARTIAL_RE.search(order) and (grant or reject):
        return "일부인용" if grant or "인용" in order else "불명"
    if grant + reject + dismiss + bool(_REVOKE_RE.search(order)) > 1:
        return "불명"
    if grant:
        return "인용"
    if reject:
        return "기각"
    if dismiss:
        return "각하"
    if _REVOKE_RE.search(order):
        return "취소"
    return "불명"


def extract_key_factors(text: str) -> list[str]:
    """Extract key judgment factors from 판시사항 text."""
    if not text:
        return []
    factors = []
    sentences = re.split(r'[.。\n]', text)
    for sent in sentences:
        sent = sent.strip()
        if not sent or len(sent) < 10:
            continue
        if re.search(r'여부|인지\s|을\s고려|를\s고려|에\s비추어|이\s있는지|수\s있는지|해당하는지|성립하는지', sent):
            factor = sent.strip()[:compact_limit(100)]
            if factor and factor not in factors:
                factors.append(factor)
    return factors[:compact_limit(10)]


def extract_legal_terms(text: str) -> list[str]:
    """Candidate legal terms of Korean legal text, taken on word boundaries.

    Each Hangul word has its particles/endings cut and is kept only when the whole word has a
    legal-term shape (ends in 자/인/권/의무/...). Fragments of longer words (지방자 from
    지방자치단체) are not produced. A word ending in 인 is kept only up to 5 characters:
    longer ones (지방자치단체인) are a noun plus the copula.
    """
    if not text:
        return []
    seen = set()
    terms = []
    for word in re.findall(r"[\uAC00-\uD7A3]+", text):
        word = _strip_ending(word)
        if len(word) < 2 or word in seen or not LEGAL_TERM_SUFFIXES.fullmatch(word):
            continue
        if word.endswith("인") and len(word) > 5:
            continue
        seen.add(word)
        terms.append(word)
    return terms[:20]


def compute_text_diff(old_text: str, new_text: str) -> tuple[list, str, str]:
    """Compute line-level diff between two text versions.
    Returns: (changes_list, unified_diff_string, summary_string)
    """
    import difflib

    old_lines = old_text.strip().splitlines()
    new_lines = new_text.strip().splitlines()

    changes = []
    added = deleted = modified = 0

    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        elif tag == "replace":
            for k in range(max(i2 - i1, j2 - j1)):
                ol = old_lines[i1 + k] if i1 + k < i2 else None
                nl = new_lines[j1 + k] if j1 + k < j2 else None
                if ol and nl:
                    changes.append({"type": "modified", "old_line": ol, "new_line": nl})
                    modified += 1
                elif nl:
                    changes.append({"type": "added", "old_line": None, "new_line": nl})
                    added += 1
                else:
                    changes.append({"type": "deleted", "old_line": ol, "new_line": None})
                    deleted += 1
        elif tag == "insert":
            for k in range(j1, j2):
                changes.append({"type": "added", "old_line": None, "new_line": new_lines[k]})
                added += 1
        elif tag == "delete":
            for k in range(i1, i2):
                changes.append({"type": "deleted", "old_line": old_lines[k], "new_line": None})
                deleted += 1

    unified = "\n".join(difflib.unified_diff(
        old_lines, new_lines, lineterm="", fromfile="old", tofile="new",
    ))

    summary = f"{modified} lines modified, {added} lines added, {deleted} lines deleted"
    return changes, unified, summary
