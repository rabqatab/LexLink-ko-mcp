"""
HTTP-mode traffic logger (pure ASGI, privacy-preserving by default).

LoggingMiddleware forwards every ASGI message immediately and unchanged while
keeping capped copies of the request/response bytes. One JSONL entry per MCP
call is queued to a single background daemon thread, so the event loop never
blocks on disk I/O and streams are never buffered.

Default entry fields: timestamp, token_id, method, tool_name, declared argument
key names (no values; unknown ones only as a count), status, error_code, http_status, response_bytes,
duration_ms, client_ip, user_agent, client_name/client_version, protocol_version (the
MCP-Protocol-Version header, when it is a well-formed date) and, for tools/call, upstream_calls
(law.go.kr requests that call made; cache hit = 0; see upstream_count.py).
client_name/client_version come from the request itself when it carries them (``initialize``
clientInfo; 2026-07-28 requests carry ``params._meta["io.modelcontextprotocol/clientInfo"]`` on
every request), otherwise from the session's initialize, remembered per mcp-session-id in a
bounded LRU and dropped on DELETE. Per-request state (upstream count) is handed over per HTTP
request, so 2026-07-28 sessionless requests are logged like session requests.
Client-controlled strings are control-char-stripped and truncated. With LEXLINK_LOG_ARGUMENTS=true,
argument values (minus oc/token/authorization keys, OC redacted) are logged without result bodies.
With LEXLINK_LOG_BODIES=true, argument values and the result body are logged.

Environment variables:
    LEXLINK_LOG_DIR             log directory (default: <repo>/logs/playmcp)
    LEXLINK_LOG_RETENTION_DAYS  delete YYYY-MM-DD.jsonl older than N days (default 30; 0 = keep)
    LEXLINK_LOG_ARGUMENTS       "true" to log argument values (no result bodies)
    LEXLINK_LOG_BODIES          "true" to log argument values and result bodies
    LEXLINK_LOG_CAPTURE_MAX_BYTES  per-direction capture cap (default 1048576)
    LEXLINK_TRUSTED_PROXIES     exact peer IPs allowed to set X-Forwarded-For
"""

import atexit
import json
import logging
import os
import queue
import re
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from .client import redact_oc
from . import upstream_count, oc_context
from .oc_context import secret_ocs
from .http_security import NO_AUTH_TOKEN_ID, resolve_client_ip

logger = logging.getLogger(__name__)

# Default log directory
LOG_DIR = Path(__file__).parent.parent.parent / "logs" / "playmcp"

_DATED_FILE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\.jsonl$")
_SENSITIVE_KEYS = {"oc", "apikey", "api_key", "password", "secret"}
_SENSITIVE_SUBSTRINGS = ("token", "authorization")
UNKNOWN = "<unknown>"
# Fixed set of MCP methods that may appear in default-mode logs. Anything else
# (client-controlled free text) is logged as "<unknown>".
KNOWN_METHODS = frozenset({
    "initialize", "ping", "tools/list", "tools/call", "prompts/list",
    "prompts/get", "resources/list", "resources/templates/list",
    "resources/read", "resources/subscribe", "resources/unsubscribe",
    "completion/complete", "logging/setLevel", "notifications/initialized",
    "notifications/cancelled", "notifications/progress",
    "notifications/roots/list_changed",
    # 2026-07-28
    "server/discover", "subscriptions/listen",
})
CLIENT_INFO_META_KEY = "io.modelcontextprotocol/clientInfo"
_PROTOCOL_VERSION_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
_DROP_WARN_INTERVAL = 60.0
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
CLIENT_FIELD_MAX = 100
USER_AGENT_MAX = 200
MAX_TRACKED_SESSIONS = 4096
_RESPONSE_KEY_RE = re.compile(r'error_code\\*"\s*:\s*\\*"([A-Za-z0-9_]+)')


def get_log_dir() -> Path:
    raw = os.getenv("LEXLINK_LOG_DIR", "").strip()
    return Path(raw) if raw else LOG_DIR


# ---------------------------------------------------------------------------
# Background writer
# ---------------------------------------------------------------------------

class LogWriter:
    """Single daemon thread appending JSONL lines; applies retention."""

    def __init__(self, log_dir: Path, retention_days: int = 30, maxsize: int = 10000):
        self.log_dir = Path(log_dir)
        self.retention_days = retention_days
        self._queue: queue.Queue = queue.Queue(maxsize=maxsize)
        self._current_day: Optional[date] = None
        self.dropped = 0
        self._dropped_reported = 0
        self._last_drop_warn = float("-inf")
        self._thread = threading.Thread(
            target=self._run, name="lexlink-log-writer", daemon=True
        )
        self._thread.start()

    def write(self, entry: dict) -> None:
        """Queue an entry; never blocks (drops if the queue is full)."""
        try:
            self._queue.put_nowait(entry)
        except queue.Full:
            self.dropped += 1
            self._maybe_warn_drops()

    def _maybe_warn_drops(self) -> None:
        """Warn about dropped entries at most once per minute."""
        now = time.monotonic()
        if now - self._last_drop_warn < _DROP_WARN_INTERVAL:
            return
        self._last_drop_warn = now
        logger.warning(
            "log queue full: %d entries dropped so far (%d since last warning)",
            self.dropped, self.dropped - self._dropped_reported,
        )
        self._dropped_reported = self.dropped

    def flush(self) -> None:
        """Block until everything queued so far is written."""
        self._queue.join()

    def _run(self) -> None:
        try:  # retention runs at writer start, not only at the first write
            self._current_day = datetime.now().date()
            self.apply_retention(self._current_day)
        except Exception as e:
            logger.warning("log retention failed: %s", type(e).__name__)
        while True:
            entry = self._queue.get()
            try:
                self._write_entry(entry)
            except Exception as e:  # never crash the writer
                logger.warning("log write failed: %s", type(e).__name__)
            finally:
                self._queue.task_done()

    def _write_entry(self, entry: dict) -> None:
        today = datetime.now().date()
        self.log_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        if today != self._current_day:
            self._current_day = today
            self.apply_retention(today)
        path = self.log_dir / f"{today.isoformat()}.jsonl"
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")

    def apply_retention(self, today: Optional[date] = None) -> None:
        """Delete only YYYY-MM-DD.jsonl files older than retention_days."""
        if self.retention_days <= 0:
            return
        today = today or datetime.now().date()
        cutoff = today - timedelta(days=self.retention_days)
        try:
            names = os.listdir(self.log_dir)
        except OSError:
            return
        for name in names:
            m = _DATED_FILE_RE.match(name)
            if not m:
                continue
            try:
                day = date(int(m[1]), int(m[2]), int(m[3]))
            except ValueError:
                continue
            if day < cutoff:
                try:
                    (self.log_dir / name).unlink()
                except OSError:
                    pass


_writers: dict[str, LogWriter] = {}
_writers_lock = threading.Lock()


def get_writer(log_dir: Optional[Path] = None, retention_days: Optional[int] = None) -> LogWriter:
    """Shared writer per log directory."""
    log_dir = Path(log_dir) if log_dir else get_log_dir()
    if retention_days is None:
        try:
            retention_days = int(os.getenv("LEXLINK_LOG_RETENTION_DAYS", "30"))
        except ValueError:
            retention_days = 30
    key = str(log_dir)
    with _writers_lock:
        w = _writers.get(key)
        if w is None:
            w = _writers[key] = LogWriter(log_dir, retention_days)
        return w


def flush_all() -> None:
    """Flush every writer (shutdown / tests)."""
    with _writers_lock:
        writers = list(_writers.values())
    for w in writers:
        w.flush()


atexit.register(flush_all)


# ---------------------------------------------------------------------------
# Parsing and entry building
# ---------------------------------------------------------------------------

def _is_sensitive_key(key: Any) -> bool:
    k = str(key).strip().lower()
    return k in _SENSITIVE_KEYS or any(sub in k for sub in _SENSITIVE_SUBSTRINGS)


def _redact_key(key: Any) -> Any:
    """Dict key with the OC masked (a client may put it in a key)."""
    if isinstance(key, str):
        return redact_oc(key)
    return key


def _redact_values(obj: Any) -> Any:
    """Redact OC in strings and drop oc/token/authorization-like keys, recursively."""
    if isinstance(obj, (int, float)) and not isinstance(obj, bool):
        return "***" if any(oc in str(obj) for oc in secret_ocs()) else obj
    if isinstance(obj, str):
        stripped = obj.lstrip()
        if stripped[:1] in ("{", "["):  # JSON embedded in a string (MCP text content)
            try:
                parsed = json.loads(obj)
            except ValueError:
                parsed = None
            if isinstance(parsed, (dict, list)):
                return json.dumps(_redact_values(parsed), ensure_ascii=False)
        return redact_oc(obj)
    if isinstance(obj, dict):
        return {
            _redact_key(k): _redact_values(v) for k, v in obj.items() if not _is_sensitive_key(k)
        }
    if isinstance(obj, list):
        return [_redact_values(v) for v in obj]
    return obj


def _clean_text(value: Any, max_len: int) -> Optional[str]:
    """Client-controlled value -> str without control chars, truncated; None if not a usable string."""
    if not isinstance(value, str):
        return None
    value = _CONTROL_RE.sub("", value)
    # mask OC before truncating so a cut cannot leave half a credential recognisable
    value = redact_oc(value)
    return value[:max_len].strip() or None


def _client_info(req: Optional[dict]) -> tuple[Optional[str], Optional[str]]:
    """(name, version) from an initialize request's params.clientInfo, or from the 2026-07-28
    per-request ``params._meta["io.modelcontextprotocol/clientInfo"]``."""
    params = req.get("params") if isinstance(req, dict) else None
    info = params.get("clientInfo") if isinstance(params, dict) else None
    if not isinstance(info, dict) and isinstance(params, dict):
        meta = params.get("_meta")
        info = meta.get(CLIENT_INFO_META_KEY) if isinstance(meta, dict) else None
    if not isinstance(info, dict):
        return None, None
    return (_clean_text(info.get("name"), CLIENT_FIELD_MAX),
            _clean_text(info.get("version"), CLIENT_FIELD_MAX))


class SessionClients:
    """Bounded LRU: mcp-session-id -> (token_id, client_name, client_version)."""

    def __init__(self, maxsize: int = MAX_TRACKED_SESSIONS):
        self.maxsize = maxsize
        self._data: "OrderedDict[str, tuple]" = OrderedDict()
        self._lock = threading.Lock()

    def put(self, session_id: str, token_id: str, name: Optional[str], version: Optional[str]) -> None:
        with self._lock:
            self._data[session_id] = (token_id, name, version)
            self._data.move_to_end(session_id)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def get(self, session_id: Optional[str], token_id: str) -> tuple[Optional[str], Optional[str]]:
        """Client of this session, only for the token that created it."""
        if not session_id:
            return None, None
        with self._lock:
            rec = self._data.get(session_id)
            if rec is None or rec[0] != token_id:
                return None, None
            self._data.move_to_end(session_id)
            return rec[1], rec[2]

    def drop(self, session_id: Optional[str]) -> None:
        with self._lock:
            self._data.pop(session_id, None)


def _parse_request(body: bytes) -> Optional[dict]:
    try:
        data = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    if isinstance(data, list):
        data = next((d for d in data if isinstance(d, dict)), None)
    return data if isinstance(data, dict) else None


def _parse_response_messages(body: bytes, content_type: str) -> list[dict]:
    """JSON-RPC messages from a plain JSON or SSE response capture."""
    text = body.decode("utf-8", errors="replace")
    msgs: list[Any] = []
    if "text/event-stream" in content_type or text.lstrip().startswith(("event:", "data:", "id:")):
        for block in re.split(r"\r?\n\r?\n", text):
            data_lines = [
                ln[5:].lstrip() for ln in block.splitlines() if ln.startswith("data:")
            ]
            if not data_lines:
                continue
            try:
                msgs.append(json.loads("\n".join(data_lines)))
            except ValueError:
                pass
    else:
        try:
            msgs.append(json.loads(text))
        except ValueError:
            pass
    flat: list[dict] = []
    for m in msgs:
        flat.extend(m if isinstance(m, list) else [m])
    return [m for m in flat if isinstance(m, dict)]


def _tool_payload(result: dict) -> Optional[dict]:
    """The LexLink tool response dict inside an MCP tools/call result."""
    sc = result.get("structuredContent")
    if isinstance(sc, dict):
        return sc.get("result") if isinstance(sc.get("result"), dict) else sc
    for item in result.get("content") or []:
        if isinstance(item, dict) and item.get("type") == "text":
            try:
                parsed = json.loads(item.get("text", ""))
            except (ValueError, TypeError):
                continue
            if isinstance(parsed, dict):
                return parsed
    return None


_CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")
_DICT_CODE_RE = re.compile(r"^[A-Za-z0-9_]{2,40}$")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_MAX_CODES = 10


def _short_codes(*values: Any) -> list:
    """Short machine codes from warning/note values (never their free text)."""
    out: list = []
    for value in values:
        items = value if isinstance(value, list) else [value]
        for item in items:
            code = None
            if isinstance(item, str):
                head = item.split(":", 1)[0].strip()
                if _CODE_RE.match(head):
                    code = head
            elif isinstance(item, dict) and isinstance(item.get("code"), str):
                if _DICT_CODE_RE.match(item["code"]):
                    code = item["code"]
            if code and code not in out:
                out.append(code)
    return out[:_MAX_CODES]


def _first_row_list(node: Any, depth: int = 0) -> Optional[list]:
    if isinstance(node, list):
        return node
    if depth < 3 and isinstance(node, dict):
        for v in node.values():
            if isinstance(v, (dict, list)):
                found = _first_row_list(v, depth + 1)
                if found is not None:
                    return found
    return None


def summarize_result(payload: Optional[dict]) -> dict:
    """Value-free summary of a tool result: counts, short codes and flags only."""
    if not isinstance(payload, dict):
        return {}
    out: dict = {}
    ranked = payload.get("ranked_data")
    if isinstance(ranked, dict):
        total = ranked.get("totalCnt")
        try:
            if total not in (None, "") and not isinstance(total, bool):
                out["result_total"] = int(str(total).strip())
        except ValueError:
            pass
        rows = _first_row_list(ranked)
        if rows is not None:
            out["result_rows"] = len(rows)
    warn = _short_codes(payload.get("warning"), payload.get("warnings"))
    if warn:
        out["warning_codes"] = warn
    notes = _short_codes(payload.get("note"), payload.get("notes"))
    if notes:
        out["note_codes"] = notes
    applied = payload.get("search_applied")
    if isinstance(applied, dict):
        scope = applied.get("search")
        if isinstance(scope, (int, str)) and not isinstance(scope, bool) and re.fullmatch(r"[0-9]{1,2}", str(scope)):
            out["search_scope"] = int(scope)
        if isinstance(applied.get("defaulted"), bool):
            out["search_defaulted"] = applied["defaulted"]
    if payload.get("query_routed_to_nb") is True:
        out["query_routed_to_nb"] = True
    return out


def build_entry(
    *,
    req_body: bytes,
    resp_body: bytes,
    content_type: str,
    http_method: str,
    http_status: int,
    response_bytes: int,
    duration_ms: float,
    token_id: str,
    client_ip: Optional[str],
    truncated_capture: bool,
    log_bodies: bool,
    tool_schemas: Optional[dict] = None,
    log_arguments: bool = False,
    user_agent: Optional[str] = None,
    client_name: Optional[str] = None,
    client_version: Optional[str] = None,
    upstream_calls: Optional[int] = None,
    oc_source: Optional[str] = None,
    gateway_request_id: Optional[str] = None,
    protocol_version: Optional[str] = None,
) -> Optional[dict]:
    """Build one log entry, or None if this request should not be logged.

    ``tool_schemas`` maps registered tool name -> iterable of declared argument
    names. Client-controlled strings (method, tool name, argument keys) are only
    logged in default mode when they match these known values.
    """
    tool_schemas = tool_schemas or {}
    rpc_id = None
    method = None
    tool_name = None
    arguments: Any = None
    if http_method == "POST":
        req = _parse_request(req_body)
        if req is not None:
            method = req.get("method")
            rpc_id = req.get("id")
            params = req.get("params")
            if method == "tools/call" and isinstance(params, dict):
                tool_name = params.get("name")
                arguments = params.get("arguments")
        else:
            m = re.search(rb'"method"\s*:\s*"([^"]+)"', req_body)
            method = m.group(1).decode("utf-8", "replace") if m else None
        if not isinstance(method, str) or not method:
            return None
        if method not in KNOWN_METHODS:
            method = UNKNOWN
    elif http_method == "GET":
        method = "GET"
    else:
        return None

    error = None
    result = None
    for msg in _parse_response_messages(resp_body, content_type):
        if "result" not in msg and "error" not in msg:
            continue
        if rpc_id is not None and msg.get("id") != rpc_id and msg.get("id") is not None:
            continue
        result, error = msg.get("result"), msg.get("error")
        break

    is_error = http_status >= 400 or bool(error)
    error_code: Optional[str] = None
    payload = None
    if isinstance(error, dict) and error.get("code") is not None:
        error_code = str(error["code"])
    if isinstance(result, dict):
        if result.get("isError"):
            is_error = True
        payload = _tool_payload(result)
        if payload is not None:
            if payload.get("status") == "error":
                is_error = True
            if payload.get("error_code"):
                error_code = str(payload["error_code"])
    if error_code is None and resp_body and method == "tools/call":
        m = _RESPONSE_KEY_RE.search(resp_body.decode("utf-8", errors="replace"))
        if m:
            error_code, is_error = m.group(1), True

    arg_keys: Optional[list] = None
    unknown_arg_keys: Optional[int] = None
    if method == "tools/call":
        known_tool = isinstance(tool_name, str) and tool_name in tool_schemas
        declared = set(tool_schemas[tool_name]) if known_tool else set()
        if not known_tool:
            tool_name = UNKNOWN
        if isinstance(arguments, dict):
            arg_keys = sorted(k for k in arguments if isinstance(k, str) and k in declared)
            unknown_arg_keys = len(arguments) - len(arg_keys) or None
    else:
        tool_name = None

    entry: dict = {
        "timestamp": datetime.now().isoformat(),
        "token_id": token_id,
        "method": method,
        "tool_name": tool_name,
        "arguments_keys": arg_keys,
        "unknown_arg_keys": unknown_arg_keys,
        "status": "error" if is_error else "ok",
        "error_code": error_code,
        "http_status": http_status,
        "response_bytes": response_bytes,
        "duration_ms": round(duration_ms, 2),
        "client_ip": client_ip,
        "user_agent": _clean_text(user_agent, USER_AGENT_MAX),
        "client_name": client_name,
        "client_version": client_version,
        "protocol_version": (protocol_version if isinstance(protocol_version, str)
                             and _PROTOCOL_VERSION_RE.match(protocol_version) else None),
        "upstream_calls": upstream_calls if method == "tools/call" else None,
        "oc_source": oc_source if method == "tools/call" else None,
        **(summarize_result(payload) if method == "tools/call" else {}),
        "gateway_request_id": (gateway_request_id if isinstance(gateway_request_id, str)
                               and _REQUEST_ID_RE.match(gateway_request_id) else None),
        "truncated_capture": True if truncated_capture else None,
    }
    if log_bodies or log_arguments:
        if isinstance(arguments, dict):
            entry["arguments"] = _redact_values(arguments)
    if log_bodies:
        if result is not None:
            entry["result"] = _redact_values(result)
        elif error is not None:
            entry["result"] = _redact_values(error)
    return {k: v for k, v in entry.items() if v is not None}


# ---------------------------------------------------------------------------
# ASGI middleware
# ---------------------------------------------------------------------------

class LoggingMiddleware:
    """Pure ASGI logger: forwards messages untouched, keeps capped copies."""

    def __init__(
        self,
        app,
        writer: Optional[LogWriter] = None,
        log_bodies: Optional[bool] = None,
        capture_max_bytes: Optional[int] = None,
        trusted_proxies: Optional[frozenset] = None,
        tool_schemas: Optional[dict] = None,
        log_arguments: Optional[bool] = None,
    ):
        self.app = app
        self.sessions = SessionClients()
        self.log_arguments = (
            os.getenv("LEXLINK_LOG_ARGUMENTS", "").strip().lower() == "true"
            if log_arguments is None else log_arguments
        )
        self.tool_schemas = tool_schemas or {}
        self.writer = writer if writer is not None else get_writer()
        self.log_bodies = (
            os.getenv("LEXLINK_LOG_BODIES", "").strip().lower() == "true"
            if log_bodies is None else log_bodies
        )
        if capture_max_bytes is None:
            try:
                capture_max_bytes = int(os.getenv("LEXLINK_LOG_CAPTURE_MAX_BYTES", "1048576"))
            except ValueError:
                capture_max_bytes = 1048576
        self.capture_max = capture_max_bytes
        if trusted_proxies is None:
            trusted_proxies = frozenset(
                p.strip() for p in os.getenv("LEXLINK_TRUSTED_PROXIES", "").split(",") if p.strip()
            )
        self.trusted_proxies = trusted_proxies

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        start = time.perf_counter()
        http_method = scope.get("method", "")
        req_buf = bytearray()
        resp_buf = bytearray()
        info = {"status": 500, "ctype": "", "total": 0, "truncated": False, "session": None}
        req_headers = {k.lower(): v for k, v in scope.get("headers", [])}
        req_session = _clean_text(req_headers.get(b"mcp-session-id", b"").decode("latin-1"), 100)
        user_agent = req_headers.get(b"user-agent", b"").decode("utf-8", "replace")
        gateway_request_id = req_headers.get(b"x-request-id", b"").decode("latin-1")
        protocol_version = req_headers.get(b"mcp-protocol-version", b"").decode("latin-1")
        # Per-HTTP-request hand-over of the tools/call upstream count (see upstream_count.py):
        # the MCP middleware finds this holder through the request scope, in both protocol eras.
        upstream_holder = upstream_count.new_holder()
        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state[upstream_count.STATE_KEY] = upstream_holder

        async def wrapped_receive():
            message = await receive()
            if message["type"] == "http.request" and http_method == "POST":
                self._capture(req_buf, message.get("body", b""), info)
            return message

        async def wrapped_send(message):
            if message["type"] == "http.response.start":
                info["status"] = message["status"]
                for k, v in message.get("headers", []):
                    if k.lower() == b"content-type":
                        info["ctype"] = v.decode("latin-1").lower()
                    elif k.lower() == b"mcp-session-id":
                        info["session"] = _clean_text(v.decode("latin-1"), 100)
            elif message["type"] == "http.response.body":
                body = message.get("body", b"")
                info["total"] += len(body)
                self._capture(resp_buf, body, info)
            await send(message)

        # Report the OC source and mask the per-request OC in what this middleware logs. The
        # contextvar is set only around build_entry below, never around the app: the MCP session
        # task inherits the context of the request that created it.
        oc_headers = {oc_context.OC_HEADER: [v.decode("latin-1") for k, v in scope.get("headers", [])
                                             if k.lower() == oc_context.OC_HEADER.encode()]}
        request_oc, oc_invalid = oc_context.parse_oc_header(oc_headers)
        # "invalid": the header was present but rejected (the call fails with VALIDATION_ERROR)
        request_oc_source = "header" if request_oc else ("invalid" if oc_invalid else "server")
        try:
            await self.app(scope, wrapped_receive, wrapped_send)
        finally:
            oc_token = oc_context.begin_request_oc(oc_headers)
            try:
                token_id = scope.get("state", {}).get("token_id", NO_AUTH_TOKEN_ID)
                req_bytes = bytes(req_buf)
                client_name = client_version = upstream_calls = None
                session = req_session or info["session"]
                if http_method == "DELETE" and info["status"] < 400:
                    self.sessions.drop(req_session)
                elif http_method == "POST":
                    parsed = _parse_request(req_bytes)
                    if parsed is not None and parsed.get("method") == "initialize":
                        client_name, client_version = _client_info(parsed)
                        if info["session"] and info["status"] < 400:
                            self.sessions.put(info["session"], token_id, client_name, client_version)
                    else:
                        # 2026-07-28: clientInfo rides on every request (_meta); else the session's
                        client_name, client_version = _client_info(parsed)
                        if client_name is None and client_version is None:
                            client_name, client_version = self.sessions.get(session, token_id)
                    if parsed is not None and parsed.get("method") == "tools/call":
                        upstream_calls = upstream_count.take(upstream_holder, parsed.get("id"))
                entry = build_entry(
                    req_body=req_bytes,
                    resp_body=bytes(resp_buf),
                    content_type=info["ctype"],
                    http_method=http_method,
                    http_status=info["status"],
                    response_bytes=info["total"],
                    duration_ms=(time.perf_counter() - start) * 1000,
                    token_id=token_id,
                    client_ip=resolve_client_ip(scope, self.trusted_proxies),
                    truncated_capture=info["truncated"],
                    log_bodies=self.log_bodies,
                    tool_schemas=self.tool_schemas,
                    log_arguments=self.log_arguments,
                    user_agent=user_agent,
                    client_name=client_name,
                    client_version=client_version,
                    upstream_calls=upstream_calls,
                    oc_source=request_oc_source,
                    gateway_request_id=gateway_request_id,
                    protocol_version=protocol_version,
                )
                if entry is not None:
                    self.writer.write(entry)
            except Exception as e:  # logging must never break a request
                logger.warning("log build failed: %s", type(e).__name__)
            finally:
                oc_context.end_request_oc(oc_token)

    def _capture(self, buf: bytearray, chunk: bytes, info: dict) -> None:
        room = self.capture_max - len(buf)
        if len(chunk) > room:
            info["truncated"] = True
        if room > 0:
            buf.extend(chunk[:room])
