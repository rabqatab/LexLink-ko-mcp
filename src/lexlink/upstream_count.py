"""
Per-tool-call count of HTTP requests sent to law.go.kr (for the HTTP request log).

A contextvar set by the MCP middleware (``_helpers.LexLinkRequestMiddleware``) reaches
``client.py`` from the worker threads sync tools run in (``anyio.to_thread.run_sync`` copies
the context) and from ``run_coroutine_sync`` (copies it explicitly); the counter object is
shared by reference. A thread started without copying the context would not be counted.

The logging middleware runs in a different task (the ASGI request), so the finished count is
handed over through a holder dict that ``LoggingMiddleware`` puts in the ASGI scope state of each
HTTP request (``scope["state"][STATE_KEY]``) before calling the app. The MCP middleware reaches the
same scope through the Starlette request the SDK attaches to the message (``ctx.request``), in both
protocol eras, so no MCP session id is needed: a 2026-07-28 sessionless request is counted like a
2025-11-25 session request. The holder lives and dies with its HTTP request, so a count can never
be attributed to another request. A tool answered from cache sends nothing and records 0.
"""

from contextvars import ContextVar
from typing import Any, Optional

_counter: ContextVar[Optional[list]] = ContextVar("lexlink_upstream_counter", default=None)

STATE_KEY = "lexlink_upstream_calls"
_AMBIGUOUS = object()


def start_counter() -> Any:
    """Install a fresh counter in the current context; returns the reset token."""
    return _counter.set([0])


def end_counter(token: Any) -> int:
    """Remove the counter installed by ``start_counter`` and return its count."""
    counter = _counter.get()
    _counter.reset(token)
    return counter[0] if counter else 0


def count_upstream_call() -> None:
    """Count one HTTP request to law.go.kr (no-op outside a counted tool call)."""
    counter = _counter.get()
    if counter is not None:
        counter[0] += 1  # one tool call is sequential, so no lock is needed


def new_holder() -> dict:
    """A fresh per-HTTP-request holder (JSON-RPC id -> count)."""
    return {}


def _holder_of(request: Any) -> Optional[dict]:
    scope = getattr(request, "scope", None)
    state = scope.get("state") if isinstance(scope, dict) else None
    holder = state.get(STATE_KEY) if isinstance(state, dict) else None
    return holder if isinstance(holder, dict) else None


def record(request: Any, request_id: Any, count: int) -> None:
    """Store a finished call's count in the holder of the HTTP request that carried it.

    ``request`` is the Starlette request of the message (None on stdio: nothing is stored). The
    same id twice in one HTTP request is ambiguous, so neither count is reported.
    """
    holder = _holder_of(request)
    if holder is None or request_id is None:
        return
    try:
        holder[request_id] = _AMBIGUOUS if request_id in holder else count
    except TypeError:  # unhashable id
        pass


def take(holder: Optional[dict], request_id: Any) -> Optional[int]:
    """The count recorded for ``request_id`` in this HTTP request's holder, or None."""
    if not isinstance(holder, dict) or request_id is None:
        return None
    try:
        value = holder.pop(request_id, None)
    except TypeError:
        return None
    return value if isinstance(value, int) else None


def run_counted(fn):
    """Run ``fn()`` with its own counter and return ``(result, upstream_calls)``. The calls are
    also added to the enclosing tool call's counter (if any), so the request log stays right."""
    outer = _counter.get()
    token = start_counter()
    try:
        result = fn()
    finally:
        n = end_counter(token)
        if outer is not None:
            outer[0] += n
    return result, n


# Optional absolute deadline (time.monotonic()) for every law.go.kr request in this context: a tool
# with a time budget (citation_verdicts) sets it, and LawAPIClient caps each request's total time
# (connect + the whole body, not only per-read) at the remaining budget.
_deadline: ContextVar[Optional[float]] = ContextVar("lexlink_upstream_deadline", default=None)


def set_deadline(deadline: Optional[float]) -> Any:
    return _deadline.set(deadline)


def reset_deadline(token: Any) -> None:
    _deadline.reset(token)


def current_deadline() -> Optional[float]:
    return _deadline.get()


# Logical upstream requests of one tool call (issue #91): every lawSearch/lawService request the tool
# asks for, cache hits included, so a per-call budget (law_as_of: the declared upstream_calls) does not
# depend on what happens to be cached. Installed only by tools that budget themselves
# (``with_logical_counter``); a no-op everywhere else.
_logical: ContextVar[Optional[list]] = ContextVar("lexlink_logical_calls", default=None)


def count_logical_call() -> None:
    """Count one logical upstream request (no-op outside ``with_logical_counter``)."""
    counter = _logical.get()
    if counter is not None:
        counter[0] += 1
        if counter[1] is not None and counter[0] > counter[1]:
            raise CallCapExceeded(counter[1])


class CallCapExceeded(BaseException):
    """Raised by ``count_logical_call`` when a tool's own cap (``set_call_cap``) is passed.

    BaseException on purpose: resolver helpers catch ``Exception`` broadly and must not swallow it.
    The tool that set the cap catches it and answers with a structured error."""


def set_call_cap(cap: Optional[int]) -> None:
    """Cap (or, with None, uncap) the logical requests of the innermost ``with_logical_counter`` call."""
    counter = _logical.get()
    if counter is not None:
        counter[1] = cap


def set_retry_ceiling(ceiling: Optional[int]) -> None:
    """Most logical requests a retry may bring the innermost ``with_logical_counter`` call to (#141), for a tool
    that keeps its declared upstream_calls by counting itself instead of a hard ``set_call_cap``. Unlike the cap
    it never raises: a retry past it is simply not sent."""
    counter = _logical.get()
    if counter is not None:
        counter[2] = ceiling


_NO_ROOM = float("inf")


class retry_reserve:
    """Context manager (#141): within it, a transient-failure retry must leave ``n`` logical requests of the cap
    (or retry ceiling) for what the caller still has to send after the current request. ``None`` = unknown: no
    retry at all under a cap or a ceiling. Outside it the reserve is unknown too (a retry could take a slot a later
    step needs: CALL_BUDGET under a hard ``set_call_cap``, a request past the ceiling otherwise), so a capped tool
    retries only where it opts in with the count it knows."""

    def __init__(self, n: Optional[int]):
        self.n = _NO_ROOM if n is None else n
        self.prev = None

    def __enter__(self):
        counter = _logical.get()
        if counter is not None:
            self.prev = counter[3]
            counter[3] = self.n
        return self

    def __exit__(self, *exc):
        counter = _logical.get()
        if counter is not None:
            counter[3] = self.prev
        return False


# At most one transient-failure retry per tool call (#141), and within the cap or ceiling: a tool with neither stays
# at its declared upstream_calls + 1. The holder is installed by the outermost tool (``begin_retry_scope``, from
# handle_tool_error) and shared by reference with the threads that copy the context.
_retry_scope: ContextVar[Optional[list]] = ContextVar("lexlink_retry_scope", default=None)
# retries actually sent, for tools that count their own requests (prec_status, law_constitutional_check)
_retry_tally: ContextVar[Optional[list]] = ContextVar("lexlink_retry_tally", default=None)


def begin_retry_scope() -> Any:
    """Install a per-tool-call retry allowance unless an outer tool already did; the token for ``end_retry_scope``."""
    if _retry_scope.get() is not None:
        return None
    return _retry_scope.set([0])


def end_retry_scope(token: Any) -> None:
    if token is not None:
        _retry_scope.reset(token)


def retry_allowed() -> bool:
    """Whether one transient-failure retry may be sent now (nothing is counted; see ``count_retry``)."""
    scope = _retry_scope.get()
    if scope is not None and scope[0] >= 1:
        return False      # one retry per tool call
    counter = _logical.get()
    limit = None
    if counter is not None:
        limit = counter[1] if counter[1] is not None else counter[2]
    if limit is None:
        return True       # no cap: the declared upstream_calls + 1 at worst
    reserve = _NO_ROOM if counter[3] is None else counter[3]
    return counter[0] + 1 + reserve <= limit


def count_retry() -> None:
    """Count a retry that is being sent: one logical request, the per-call allowance and the retry tallies."""
    counter = _logical.get()
    if counter is not None:
        counter[0] += 1
    scope = _retry_scope.get()
    if scope is not None:
        scope[0] += 1
    tally = _retry_tally.get()
    if tally is not None:
        tally[0] += 1


def try_count_retry() -> bool:
    """``retry_allowed`` and, when it is, ``count_retry``."""
    if not retry_allowed():
        return False
    count_retry()
    return True


def retries_during(fn):
    """Run ``fn()`` and return ``(result, transient-failure retries sent during it)``; added to an outer tally."""
    outer = _retry_tally.get()
    token = _retry_tally.set([0])
    try:
        result = fn()
    finally:
        n = _retry_tally.get()[0]
        _retry_tally.reset(token)
        if outer is not None:
            outer[0] += n
    return result, n


def logical_calls() -> Optional[int]:
    """Logical requests so far in the innermost ``with_logical_counter`` call, None outside one."""
    counter = _logical.get()
    return counter[0] if counter is not None else None


def with_logical_counter(fn):
    """Decorator: run ``fn`` with its own logical request counter (nested calls get their own)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        token = _logical.set([0, None, None, None])   # [count, hard cap, retry ceiling, retry reserve]
        try:
            return fn(*args, **kwargs)
        finally:
            _logical.reset(token)
    return wrapper
