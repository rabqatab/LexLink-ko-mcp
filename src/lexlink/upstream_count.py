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


def try_count_retry() -> bool:
    """Count one transient-failure retry (#141) as a logical request when the call's cap (``set_call_cap``, else
    ``set_retry_ceiling``) leaves room for it; False (nothing counted) when it does not. Outside
    ``with_logical_counter`` there is no cap and the retry is allowed."""
    counter = _logical.get()
    if counter is None:
        return True
    limit = counter[1] if counter[1] is not None else counter[2]
    if limit is not None and counter[0] + 1 > limit:
        return False
    counter[0] += 1
    return True


def logical_calls() -> Optional[int]:
    """Logical requests so far in the innermost ``with_logical_counter`` call, None outside one."""
    counter = _logical.get()
    return counter[0] if counter is not None else None


def with_logical_counter(fn):
    """Decorator: run ``fn`` with its own logical request counter (nested calls get their own)."""
    import functools

    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        token = _logical.set([0, None, None])   # [count, hard cap, retry ceiling]
        try:
            return fn(*args, **kwargs)
        finally:
            _logical.reset(token)
    return wrapper
