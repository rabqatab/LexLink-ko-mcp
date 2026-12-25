"""
HTTP client for law.go.kr Open API.

This module provides a robust HTTP client with timeout handling,
error normalization, and request logging.
"""

import concurrent.futures
import contextvars
import json
import logging
import threading
import os
import re
import time
import traceback
import uuid
from typing import Literal
from urllib.parse import urlencode

import httpx

from .upstream_count import count_upstream_call, count_retry, current_deadline, retry_allowed
from .oc_context import oc_source, secret_ocs
from .errors import ErrorCode, create_error_response, get_http_error_hints


# Set up module logger
logger = logging.getLogger(__name__)

# httpx logs full request URLs (including OC) at INFO.
logging.getLogger("httpx").setLevel(logging.WARNING)


# ---------------------------------------------------------------------------
# OC redaction
# ---------------------------------------------------------------------------

_OC_SEP = r"\?|%3F|%26|&amp;|&\#38;|&\#x26;|&|\\u0026|\\x26"
_OC_AFTER = r"(?:%26|&amp;|&\#38;|&\#x26;|&|\\u0026|\\x26)"
_OC_PARAM_RE = re.compile(
    rf'(?P<sep>{_OC_SEP})OC(?:=|%3D)(?:(?!%26)[^&"\'<>\s\\])*'
    rf'(?P<after>{_OC_AFTER}(?=[^&\s]))?',
    re.I,
)
_OC_ELEMENT_RE = re.compile(r"(<OC(?:\s[^<>]*)?>)[^<]*(</OC\s*>)", re.I)


def _oc_sub(m: "re.Match[str]") -> str:
    sep, after = m.group("sep"), m.group("after")
    if sep.lower() in ("?", "%3f"):
        # keep "?" only when another param follows
        return sep if after else ""
    # &OC=x (&next) -> &next ; &OC=x (end) -> removed
    return sep if after else ""


# Structural OC removal. Tags are scanned one at a time (linear): a tag starts
# with ``<`` + letter and cannot contain ``<`` or ``>``, so prose such as
# ``x < y and name="OC" ... > z`` is never treated as a tag.
_TAG_RE_ANY = re.compile(r"<[a-zA-Z][^<>]*>")  # name chars and attrs share one run: no backtracking
_NAME_OC_RE = re.compile(
    r"""(?<![\w-])name\s*=\s*(?:"OC"|'OC'|OC(?![\w-]))""", re.I
)
_VALUE_ATTR_RE = re.compile(
    r"""(?<![\w-])value\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'<>=`]+)""", re.I
)
_OC_ASSIGN_RE = re.compile(
    r"""(?<![\w-])(?P<key>(?P<kq>["']?)OC(?P=kq)\s*[:=]\s*)(?P<q>["'])(?P<val>(?:(?!(?P=q)).)*)(?P=q)""",
    re.I,
)
_CREDENTIAL_LIKE_RE = re.compile(r"[A-Za-z0-9_.@-]{1,64}")


def _blank_tag(m: "re.Match[str]", ) -> str:
    tag = m.group(0)
    if not _NAME_OC_RE.search(tag):
        return tag
    return _VALUE_ATTR_RE.sub('value=""', tag)


def redact_oc(text: str, oc: str | None = None, *, shared: bool = False) -> str:
    """Mask ``oc`` plus the server env OC and the current request OC (see ``oc_context``).

    ``shared=True`` is for text that goes into the shared response cache: only the server env OC
    and the structural patterns (``OC=`` params, OC labels/elements) are masked, never the caller's
    own OC literally (an OC such as ``totalCnt`` would otherwise corrupt the cached body for every
    caller). The caller's copy is masked literally at the end of the tool call (``_helpers``).

    The generic ``OC=`` patterns are documented on ``_redact_one``.
    """
    if not text:
        return text
    if shared:
        env_oc = (os.environ.get("OC") or "").strip()
        return _redact_one(text, env_oc or None)
    for secret in dict.fromkeys([*([oc] if oc else []), *secret_ocs()]):
        text = _redact_one(text, secret)
    return _redact_one(text, None) if not (oc or secret_ocs()) else text


def _redact_one(text: str, oc: str | None = None) -> str:
    """Remove the OC credential from ``text`` (HTML, JSON, JS or URLs).

    Structural removal runs first and does not depend on ``oc``:
      * HTML fields with ``name="OC"`` (any quote style, ``value`` before or
        after ``name``): the value is blanked, the tag is kept;
      * ``<OC>value</OC>`` elements: value blanked;
      * JS/JSON assignments such as ``OC = 'x'``, ``"OC":"x"``, ``oc: "x"``:
        blanked only when the value looks like a credential token (1-64 chars
        of ``[A-Za-z0-9_.@-]``) or equals ``oc``; ``OC: "Office of Command"``
        and ``DOC="x"`` are untouched;
      * the ``OC=`` query parameter in URLs (``?``, ``&``, ``&amp;``,
        ``\\u0026``, ``\\x26``, ``&#38;``, ``&#x26;``, ``%3FOC%3D``,
        ``%26OC%3D``).

    Then, if ``oc`` is given, remaining literal occurrences become ``***``:
      * ``len(oc) >= 6``: plain replacement;
      * shorter values are replaced only directly after ``=``, ``&``, or
        ``="`` / ``='`` (left context) and before a quote, ``&``, ``<``, ``>``
        or whitespace. A short value elsewhere (``"law" means``) is left alone
        on purpose, so oc="law" never alters English statute text;
      * a short value directly after an ``OC`` label (``OC g4c는``, ``oc: g4c``,
        ``(OC=g4c,``) is also replaced; the match is ASCII-delimited, so Korean
        text next to it is kept and ``DOC g4c`` / ``OC g4cx`` are untouched.
    """
    if not text:
        return text
    text = _TAG_RE_ANY.sub(_blank_tag, text)
    text = _OC_ELEMENT_RE.sub(r"\1\2", text)

    def _assign(m: "re.Match[str]") -> str:
        val = m.group("val")
        if (oc and val == oc) or _CREDENTIAL_LIKE_RE.fullmatch(val):
            q = m.group("q")
            return f"{m.group('key')}{q}{q}"
        return m.group(0)

    text = _OC_ASSIGN_RE.sub(_assign, text)
    text = _OC_PARAM_RE.sub(_oc_sub, text)
    if oc:
        if len(oc) >= 6:
            text = text.replace(oc, "***")
        else:
            text = re.sub(
                rf"""(?:(?<=[=&])|(?<==")|(?<=='))"""
                rf"""{re.escape(oc)}(?=["'&<>\s])""",
                "***", text,
            )
            # Free-text echoes ("OC g4c 는", "oc: g4c", "(OC=g4c,"): the value is redacted when an
            # ASCII-delimited "OC" label directly precedes it, whatever follows (Korean particles,
            # punctuation). Without the label a short value is left alone (see docstring).
            text = re.sub(
                rf"""(?<![A-Za-z0-9_-])(OC\s*[:=]?\s*["']?){re.escape(oc)}(?![A-Za-z0-9_])""",
                r"\1***", text, flags=re.I,
            )
    return text


class _OCRedactingFilter(logging.Filter):
    """Redact the OC credential from log messages (e.g. httpx request URLs at DEBUG/INFO)."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        redacted = redact_oc(message)
        if redacted != message:
            record.msg, record.args = redacted, None
        return True


# Not only the level: whoever sets these loggers to DEBUG still never sees OC.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).addFilter(_OCRedactingFilter())


# ---------------------------------------------------------------------------
# Upstream body error detection (HTTP 200 with an error inside the body)
# ---------------------------------------------------------------------------

AUTH_FAILURE_MARKER = "사용자 정보 검증에 실패하였습니다"
NOT_SUBSCRIBED_MARKER = "미신청된 목록/본문에 대한 접근입니다"
VALID_RESPONSE_TYPES = ("HTML", "XML", "JSON")
ERROR_PAGE_MARKER_RE = re.compile(r'id\s*=\s*["\']error\d{3}["\']', re.I)
_HTML_START_RE = re.compile(r"^\s*(?:<!doctype\s+html|<html)", re.I)
_TAG_RE = re.compile(r"<[^>]+>")
# "일치하는 법령이 없습니다", "일치하는 고용노동부 법령해석이 없습니다" (the subject may hold spaces)
NO_MATCH_RE = re.compile(r'일치하는 [^\n<>"{}]{1,60}? 없습니다')
# Query-keyed targets keep the narrow one-word form: their longer "no linkage" texts are
# an empty result (ok + no_results), not a missing record.
NO_MATCH_NARROW_RE = re.compile(r"일치하는 \S+ 없습니다")
_XML_SINGLE_TEXT_RE = re.compile(
    r"^\s*(?:<\?xml[^>]*\?>\s*)?(?P<open>(?:<[\w:-]+(?:\s[^<>]*)?>\s*)+)"
    r"(?P<text>[^<]*)(?P<close>(?:</[\w:-]+>\s*)+)$"
)
# Targets looked up by query/mst terms (no numeric ID), see linkage.py.
QUERY_KEYED_TARGETS = frozenset(
    {"lstrmRlt", "dlytrmRlt", "lstrmRltJo", "joRltLstrm", "lstrmAI", "dlytrm", "lsRlt", "aiRltLs"}
)


def _is_no_match_message(s: str, narrow: bool = False) -> bool:
    s = s.strip()
    m = (NO_MATCH_NARROW_RE if narrow else NO_MATCH_RE).search(s)
    return bool(m) and len(s) <= 200 and m.start() <= 20


_HTML_HIDDEN_RE = re.compile(r"<(script|style)\b.*?</\1\s*>|<!--.*?-->", re.I | re.S)
_HTML_TAG_RE = re.compile(r"<[^>]*>")


def _html_visible_text(text: str) -> str:
    """Text a browser would show: scripts, styles, comments and tags dropped, whitespace collapsed."""
    return re.sub(r"\s+", " ", _HTML_TAG_RE.sub(" ", _HTML_HIDDEN_RE.sub(" ", text))).strip()


def _is_bare_no_match(text: str, narrow: bool = False) -> bool:
    """True when the whole body is just a "일치하는 … 없습니다" message."""
    t = text.strip()
    if not t:
        return False
    if t[0] in "{[":
        try:
            data = json.loads(t)
        except ValueError:
            return False
        return (
            isinstance(data, dict)
            and len(data) == 1
            and isinstance(next(iter(data.values())), str)
            and _is_no_match_message(next(iter(data.values())), narrow)
        )
    if t[0] == "<":
        m = _XML_SINGLE_TEXT_RE.match(t)
        return (
            bool(m)
            and m.group("open").count("<") == m.group("close").count("<")
            and _is_no_match_message(m.group("text"), narrow)
        )
    return _is_no_match_message(t, narrow)


def _html_headline(body: str) -> str | None:
    """Pull the first <h1>/<h2>/<h3>/<title> text out of an HTML error page."""
    for tag in ("h2", "h1", "h3", "title"):
        m = re.search(rf"<{tag}[^>]*>(.*?)</{tag}>", body, re.I | re.S)
        if m:
            text = _TAG_RE.sub("", m.group(1)).strip()
            if text:
                return text
    return None


def _not_subscribed_hints(target: str | None) -> list[str]:
    hints = [
        "OC 계정이 이 API(target)를 신청하지 않았습니다. open.law.go.kr 로그인 후 "
        "[OPEN API] → [OPEN API 신청]에서 해당 법령종류(목록/본문)를 체크해 신청하세요.",
        "The OC account has not applied for this API target at open.law.go.kr "
        "(OPEN API → OPEN API 신청). Approval is per law type and per 목록/본문.",
    ]
    if target == "eflaw":
        hints.append(
            "대안: law_service(공포일 기준 본문) 또는 eflaw_josub(시행일 기준 조문 단위 조회)는 "
            "별도 신청 항목이므로 그대로 동작할 수 있습니다."
        )
        hints.append(
            "Alternative: use law_service (announcement-date full text) or eflaw_josub "
            "(effective-date article lookup) while the eflaw 본문 API is pending approval."
        )
    elif target:
        hints.append(f"신청 상태를 확인할 target: {target}")
    return hints


def _with_unverified_hint(error: dict) -> dict:
    """Say that the 미신청 verdict is unconfirmed (the same page also answers bad parameters)."""
    note = ("확인하지 못함: 같은 '미신청' 페이지는 잘못된 id/mst/ef_yd/type에도 표시됩니다. "
            "인자를 먼저 확인하고, 맞다면 open.law.go.kr의 신청 상태를 확인하세요.")
    return {**error, "hints": [*(error.get("hints") or []), note]}


def _service_not_found(request_id: str | None, target: str | None, message: str) -> dict:
    """NOT_FOUND for a bodyless success on lawService.do (wrong id / unknown target)."""
    if target in QUERY_KEYED_TARGETS:
        return create_error_response(
            error_code=ErrorCode.NOT_FOUND,
            message="법제처 API가 연계 정보를 반환하지 않았습니다. 연계 정보가 없거나 검색어를 확인하세요.",
            hints=[
                "연계 정보가 없거나 검색어를 확인하세요",
                "query는 정확한 용어(또는 mst는 이전 결과의 일련번호)여야 합니다",
                f"요청 target: {target}",
            ],
            request_id=request_id,
            upstream_target=target,
        )
    return create_error_response(
        error_code=ErrorCode.NOT_FOUND,
        message=message,
        hints=[
            "ID(일련번호 등)가 잘못되었을 수 있습니다. 검색 도구 결과의 실제 키(일련번호 등)를 사용하세요",
            "target 이름이 업스트림에서 알 수 없는 값일 수 있습니다",
            *([f"요청 target: {target}"] if target else []),
        ],
        request_id=request_id,
        upstream_target=target,
    )


def _json_body_is_empty(text: str) -> bool:
    """True when ``text`` is a JSON object that is {} or has only empty values."""
    try:
        data = json.loads(text)
    except ValueError:
        return False
    if not isinstance(data, dict):
        return False
    return all(v in ("", None, [], {}) for v in data.values())


def detect_upstream_body_error(
    body: str | None,
    format_type: str,
    *,
    request_id: str | None = None,
    target: str | None = None,
    endpoint: str | None = None,
) -> dict | None:
    """
    Inspect a 2xx response body for law.go.kr error conditions.

    law.go.kr signals many failures with HTTP 200:
      - 0-byte body            → unknown target / wrong endpoint       (EMPTY_RESPONSE)
      - 사용자 정보 검증 실패   → OC / IP not authorised                (OC_AUTH_FAILED)
      - 미신청된 목록/본문      → API not applied for by the OC account (API_NOT_SUBSCRIBED)
      - <div id="error500">    → generic upstream error page            (UPSTREAM_HTML_ERROR)
      - any HTML page when XML/JSON was requested                       (UPSTREAM_HTML_ERROR)
      - JSON requested, body starts with { or [ but does not parse      (UPSTREAM_ERROR)

    Returns a structured error dict (status="error") or None when the body looks
    like a normal payload. Anti-bot JS redirect pages are handled before this
    (see LawAPIClient._follow_antibot) and are not re-classified here.
    """
    fmt = (format_type or "").upper()
    text = body or ""

    # 1) Empty body with HTTP 200 → upstream did not recognise the target
    if text.strip() == "" and endpoint == "/DRF/lawService.do":
        return _service_not_found(
            request_id, target,
            "법제처 API가 본문 조회에 빈 응답을 반환했습니다. ID가 잘못되었거나 "
            "해당 target을 알 수 없습니다. law.go.kr returned an empty body for a service call.",
        )
    if text.strip() == "":
        return create_error_response(
            error_code=ErrorCode.EMPTY_RESPONSE,
            message="법제처 API가 빈 응답(0바이트)을 반환했습니다. "
                    "law.go.kr returned an empty body (HTTP 200).",
            hints=[
                "target 이름 또는 엔드포인트(lawSearch/lawService) 확인 — 알 수 없는 target이면 빈 응답이 돌아옵니다",
                "Check the target name and endpoint (lawSearch.do vs lawService.do)",
                *( [f"요청 target: {target}, endpoint: {endpoint}"] if target or endpoint else [] ),
            ],
            request_id=request_id,
            upstream_target=target,
        )

    # 2) Auth failure: law.go.kr checks the OC together with the caller IP (OC_AUTH_FAILED)
    if AUTH_FAILURE_MARKER in text:
        source = oc_source()
        hints = [
            "서버 IP가 open.law.go.kr에 등록되어 있는지 확인하세요",
            "OC 값이 올바른지 확인하세요 (이메일 ID 부분만 사용)",
            "Register your server IP at open.law.go.kr",
        ]
        if source == "header":
            hints = [
                "X-LexLink-OC로 보낸 본인 OC 계정에 이 서버의 공인 IP가 open.law.go.kr에 등록되어 있어야 합니다 "
                "(OC와 IP는 짝으로 검증됩니다)",
                "OC 값이 올바른지 확인하세요 (이메일 ID 부분만 사용)",
                "The caller's own OC account (sent in X-LexLink-OC) must have this server's public IP "
                "registered at open.law.go.kr",
            ]
        return create_error_response(
            error_code=ErrorCode.OC_AUTH_FAILED,
            message="법제처 API 인증 실패: 사용자 정보 검증에 실패하였습니다",
            request_id=request_id,
            hints=hints,
            oc_source=source,
        )

    # 3) "미신청" page: OC account has not applied for this API
    if NOT_SUBSCRIBED_MARKER in text:
        return create_error_response(
            error_code=ErrorCode.API_NOT_SUBSCRIBED,
            message="법제처 Open API 미신청: 미신청된 목록/본문에 대한 접근입니다. "
                    "This API target has not been applied for by the OC account.",
            hints=_not_subscribed_hints(target),
            request_id=request_id,
            upstream_target=target,
        )

    is_html = bool(_HTML_START_RE.match(text)) or "<html" in text[:2048].lower()

    # 4) Generic law.go.kr error page (<div id="error500"> etc.)
    if ERROR_PAGE_MARKER_RE.search(text):
        headline = _html_headline(text)
        return create_error_response(
            error_code=ErrorCode.UPSTREAM_HTML_ERROR,
            message="법제처 API가 오류 페이지를 반환했습니다"
                    + (f": {headline}" if headline else "")
                    + ". law.go.kr returned an error page.",
            hints=[
                "요청 인자(ID/MST/JO 등)와 target 이름이 올바른지 확인하세요",
                "잠시 후 다시 시도하세요 (업스트림 일시 오류일 수 있음)",
                "Check request parameters and retry; this is an upstream (law.go.kr) error page",
            ],
            request_id=request_id,
            upstream_target=target,
            upstream_headline=headline,
        )

    # 5) HTML body when a structured format was requested
    if is_html and fmt in ("XML", "JSON"):
        headline = _html_headline(text)
        return create_error_response(
            error_code=ErrorCode.UPSTREAM_HTML_ERROR,
            message=f"{fmt} 응답을 요청했지만 법제처 API가 HTML 페이지를 반환했습니다"
                    + (f" ({headline})" if headline else "")
                    + f". Expected {fmt} but law.go.kr returned HTML.",
            hints=[
                "이 target은 HTML 전용이거나, 인증/신청 문제 또는 안티봇 페이지일 수 있습니다",
                "type='HTML'로 재시도하거나 OC 신청 상태(open.law.go.kr)를 확인하세요",
                "This target may be HTML-only, or the account/IP is not authorised for it",
            ],
            request_id=request_id,
            upstream_target=target,
            upstream_headline=headline,
        )

    # 6) "일치하는 …가 없습니다" on a service (본문) call: id missing or body not provided.
    # Length bound keeps real judgments that quote the phrase from tripping this.
    # (in HTML the same message arrives inside a page, e.g. oldAndNew: "일치하는 신구법 없습니다.")
    narrow_no_match = target in QUERY_KEYED_TARGETS
    if endpoint == "/DRF/lawService.do" and (
        _is_bare_no_match(text, narrow=narrow_no_match)
        or (is_html and _is_bare_no_match(_html_visible_text(text), narrow=narrow_no_match))
    ):
        if "일치하는 법령이 없습니다" in text:
            message = (
                "일치하는 법령이 없습니다. MST(법령일련번호)가 최신인지 확인하세요. "
                "법령 개정 시 MST가 변경됩니다."
            )
            hints = [
                "법령 개정 시 MST(법령일련번호)가 바뀝니다. 검색 도구로 현행 MST를 다시 확인하세요",
                "업스트림은 '존재하지 않는 ID'와 '본문 미제공'을 구분하지 않습니다",
            ]
        elif target == "prec":
            message = (
                "해당 판례의 본문을 가져올 수 없습니다. 존재하지 않는 판례일련번호이거나, "
                "국가법령정보센터 API가 본문을 제공하지 않는 판례일 수 있습니다"
                "(예: 데이터출처명 국세법령정보시스템)."
            )
            hints = [
                "업스트림은 '존재하지 않는 ID'와 '본문 미제공 판례'를 구분하지 않습니다",
                "prec_search 결과의 데이터출처명을 확인하세요",
                'prec_search(dat_src_nm="대법원")으로 본문 제공 출처만 검색할 수 있습니다',
            ]
        elif target in QUERY_KEYED_TARGETS:
            return _service_not_found(request_id, target, "")
        else:
            message = f"일치하는 자료가 없습니다 (target={target}). ID를 확인하세요."
            hints = [
                "업스트림은 '존재하지 않는 ID'와 '본문 미제공'을 구분하지 않습니다",
                "검색 도구 결과의 실제 키(일련번호 등)를 사용하세요",
            ]
        return create_error_response(
            error_code=ErrorCode.NOT_FOUND,
            message=message,
            hints=hints,
            request_id=request_id,
            upstream_target=target,
        )

    # 7) JSON object with no content on a service call ({} or only empty values)
    if (
        endpoint == "/DRF/lawService.do"
        and (fmt == "JSON" or text.lstrip().startswith("{"))
        and _json_body_is_empty(text)
    ):
        return _service_not_found(
            request_id, target,
            "법제처 API가 본문 조회에 빈 JSON 객체를 반환했습니다. ID가 잘못되었거나 "
            "해당 target을 알 수 없습니다. law.go.kr returned an empty JSON object.",
        )

    # 8) JSON requested, body looks like JSON but does not parse. Often a cut-off transfer; an
    # error is never cached, so such a body is not served again. A leading BOM is ignored.
    jtext = text.lstrip("\ufeff \t\r\n")
    if fmt == "JSON" and jtext[:1] in ("{", "["):
        try:
            json.loads(jtext, strict=False)
        except (ValueError, RecursionError):
            return create_error_response(
                error_code=ErrorCode.UPSTREAM_ERROR,
                message="법제처 API가 해석할 수 없는 JSON 본문을 반환했습니다 (invalid JSON body).",
                hints=[
                    "잠시 후 다시 시도하세요. 해석되지 않는 응답은 캐시하지 않습니다",
                    "Retry in a few seconds; unparsable bodies are not cached",
                ],
                request_id=request_id,
                upstream_target=target,
            )

    # 9) JSON requested, body is a bare {"result": ..., "msg": ...} envelope (no law payload keys):
    # law.go.kr's generic failure message in JSON form (e.g. a rejected request). A larger object that
    # merely contains a "result" key is a normal payload and is not touched.
    if fmt == "JSON" and jtext[:1] == "{":
        try:
            obj = json.loads(jtext, strict=False)
        except (ValueError, RecursionError):
            obj = None
        if isinstance(obj, dict) and obj:
            norm = {str(k).strip().lower(): v for k, v in obj.items()}
            up_msg = str(norm.get("msg") or "").strip()
            up_result = norm.get("result")
            result_txt = str(up_result if up_result is not None else "").strip()
            code_txt = str(norm.get("code") if norm.get("code") is not None else "").strip()
            success_like = (result_txt.lower() in ("success", "정상", "ok") or up_msg.lower() in ("success", "정상", "ok")
                            or code_txt in ("0", "00"))
            if (set(norm) <= {"result", "msg", "code"} and set(norm) & {"result", "msg"}
                    and len(norm) == len(obj) and all(v is None or isinstance(v, (str, int, float, bool)) for v in obj.values())
                    and (up_msg or result_txt) and not success_like
                    and not any(_is_no_match_message(t, n) for t in (up_msg, result_txt) for n in (False, True))):
                shown = (up_msg or result_txt)[:300]
                return create_error_response(
                    error_code=ErrorCode.UPSTREAM_ERROR,
                    message="법제처 API가 오류 메시지를 반환했습니다"
                            + f": {shown}"
                            + " (law.go.kr returned an error envelope).",
                    hints=[
                        "잠시 후 다시 시도하세요 (retry)",
                        "요청 인자(ID/MST/JO/날짜 등)가 올바른지 확인하세요 (check the parameters)",
                    ],
                    request_id=request_id,
                    upstream_target=target,
                    upstream_msg=up_msg[:300],
                    upstream_result=up_result if not isinstance(up_result, str) else up_result.strip(),
                )

    return None


class DeadlineTimeout(httpx.TimeoutException):
    """The total time cap of one request, or the calling tool's context deadline, was reached."""

    def __init__(self, message: str, by_context: bool = False):
        super().__init__(message)
        self.by_context = by_context


# Worker threads that run requests so a total deadline can be enforced (see LawAPIClient._get).
# An abandoned worker ends at its next read (at most WORKER_READ_TIMEOUT_S per read), so it holds
# a thread and a connection for at most that long after its caller gave up; interpreter shutdown
# waits for running workers by the same bound.
WORKER_READ_TIMEOUT_S = 30.0
_REQUEST_POOL = concurrent.futures.ThreadPoolExecutor(max_workers=64, thread_name_prefix="lexlink-http")

# #141: law.go.kr now and then answers a valid request with an empty-body 404 or a 5xx (seen on lawService, the same
# URL answering 200 right after). LawAPIClient.get sends such a request once more after this pause, within the
# calling tool's logical request cap (upstream_count.try_count_retry); no retry when the cap or the time budget has
# no room for it.
TRANSIENT_RETRY_BACKOFF_S = 0.7


def _is_transient_failure(response: httpx.Response) -> bool:
    """A 5xx, or a 404 with an empty body (an unknown path has an error page): worth one retry."""
    code = response.status_code
    return 500 <= code < 600 or (code == 404 and not response.content.strip())


# #150: the connection to law.go.kr broke before a complete answer came back (the server closed it without a
# response, refused or reset it, a proxy on the way failed). Not a LexLink code bug: UPSTREAM_ERROR with
# ``transport_error`` = the httpx class name (no ``upstream_status``: there is no HTTP answer), and one retry under
# the #141 rules. ProxyError is kept here (a proxy between LexLink and law.go.kr, neutral hints). Timeouts stay
# TIMEOUT. LocalProtocolError / UnsupportedProtocol (a request LexLink built wrongly) are not listed: they stay
# INTERNAL_ERROR.
UPSTREAM_TRANSPORT_ERRORS = (httpx.NetworkError, httpx.RemoteProtocolError, httpx.ProxyError)
# An answer came back but could not be read (a body that does not decode, a redirect loop): also UPSTREAM_ERROR
# with ``transport_error``, not retried (the same answer would most likely come back).
UPSTREAM_RESPONSE_ERRORS = (httpx.DecodingError, httpx.TooManyRedirects)


def _is_upstream_transport_error(e: BaseException) -> bool:
    return isinstance(e, UPSTREAM_TRANSPORT_ERRORS) and not isinstance(e, httpx.TimeoutException)


class LawAPIClient:
    """HTTP client for law.go.kr API with error handling and logging."""

    def __init__(self, base_url: str = "http://www.law.go.kr", timeout: int = 15):
        """
        Initialize HTTP client.

        Args:
            base_url: Base URL for law.go.kr API
            timeout: HTTP request timeout in seconds
        """
        self.base_url = base_url
        self.timeout = timeout
        self.client = httpx.Client(timeout=timeout, follow_redirects=True)

    def _get(self, url: str, **kwargs) -> httpx.Response:
        """One counted HTTP GET to law.go.kr (per-tool-call count for the request log).

        httpx timeouts are per read (a body trickling in, or stalling after a trickle, can outlive
        them), so the request runs in a worker thread and is abandoned at a hard total deadline:
        ``self.timeout`` seconds, or less when the calling tool set a context deadline
        (``upstream_count.set_deadline``). Past it the request ends with ``DeadlineTimeout``
        (an ``httpx.TimeoutException`` -> TIMEOUT). A request whose deadline has already passed is
        not sent and not counted."""
        cap = kwargs.pop("timeout", None)
        cap = self.timeout if cap is None else min(self.timeout, cap)
        now = time.monotonic()
        deadline = now + cap
        ctx_deadline = current_deadline()
        by_context = ctx_deadline is not None and ctx_deadline < deadline
        if by_context:
            deadline = ctx_deadline
        if deadline - now <= 0:
            raise DeadlineTimeout("LexLink: the calling tool's time budget (context deadline) had already run out; "
                                  "request not sent", by_context=True)
        count_upstream_call()
        abandoned = threading.Event()

        def fetch() -> httpx.Response:
            # a queued job must not start once its caller gave up or its deadline passed
            remaining = deadline - time.monotonic()
            if abandoned.is_set() or remaining <= 0:
                raise DeadlineTimeout("LexLink: request abandoned before it was sent", by_context=by_context)
            # per-phase timeouts are short so an abandoned, stalled worker frees its thread and
            # connection soon after the caller's deadline (not after another full cap)
            timeout = httpx.Timeout(max(0.1, min(remaining, WORKER_READ_TIMEOUT_S)))
            with self.client.stream("GET", url, timeout=timeout, **kwargs) as r:
                chunks = []
                for chunk in r.iter_bytes():   # decoded bytes; the encoding headers are dropped below
                    if abandoned.is_set():
                        break
                    chunks.append(chunk)
                headers = [(k, v) for k, v in r.headers.multi_items()
                           if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")]
                return httpx.Response(r.status_code, headers=headers, content=b"".join(chunks), request=r.request)

        future = _REQUEST_POOL.submit(contextvars.copy_context().run, fetch)
        try:
            return future.result(timeout=max(0.05, deadline - time.monotonic()))
        except concurrent.futures.TimeoutError:
            abandoned.set()   # the worker stops at its next chunk (or at its own read timeout)
            raise DeadlineTimeout(
                ("LexLink: the calling tool's time budget (context deadline) ran out during the request"
                 if by_context else f"LexLink: total request time cap ({cap:g}s) reached"),
                by_context=by_context) from None

    def build_url(self, endpoint: str, params: dict) -> str:
        """
        Build complete URL with query parameters.

        Args:
            endpoint: API endpoint path (e.g., "/DRF/lawSearch.do")
            params: Query parameters (already mapped to upstream format)

        Returns:
            Complete URL with encoded query string

        Example:
            >>> client = LawAPIClient()
            >>> client.build_url("/DRF/lawSearch.do", {"OC": "g4c", "target": "eflaw"})
            'http://www.law.go.kr/DRF/lawSearch.do?OC=g4c&target=eflaw'
        """
        # Don't encode tilde in date ranges (safe="~")
        query_string = urlencode(params, safe="~")
        return f"{self.base_url}{endpoint}?{query_string}"

    def get(
        self,
        endpoint: str,
        params: dict,
        response_type: Literal["HTML", "XML", "JSON"] = "JSON"
    ) -> dict:
        """
        Execute GET request to law.go.kr API with comprehensive error handling.

        Args:
            endpoint: API endpoint (e.g., "/DRF/lawSearch.do")
            params: Query parameters (must include OC)
            response_type: Expected response format (HTML, XML, or JSON)

        Returns:
            Normalized response dict with status, data, or error

        Examples:
            Success response:
            {
                "status": "ok",
                "request_id": "uuid",
                "upstream_type": "JSON",
                "data": {...}  # or "raw_content" for HTML/XML
            }

            Error response:
            {
                "status": "error",
                "request_id": "uuid",
                "error_code": "TIMEOUT",
                "message": "Request to law.go.kr timed out",
                "hints": [...]
            }
        """
        request_id = str(uuid.uuid4())
        start_time = time.time()

        # law.go.kr answers an unknown `type` with the "미신청" page (measured on every
        # target, lawSearch and lawService alike), so reject it here instead.
        if str(response_type).upper() not in VALID_RESPONSE_TYPES:
            return create_error_response(
                error_code=ErrorCode.VALIDATION_ERROR,
                message=f"type must be one of JSON, XML, HTML (got {response_type!r}).",
                hints=["type은 JSON(기본), XML, HTML 중 하나여야 합니다. "
                       "업스트림은 잘못된 type에 '미신청' 페이지를 돌려주므로 호출하지 않았습니다."],
                request_id=request_id,
            )
        response_type = str(response_type).upper()

        # Ensure type parameter is set
        params["type"] = response_type

        url = self.build_url(endpoint, params)

        # Log request (no PII - only presence indicators)
        logger.info(
            f"API Request: {endpoint}",
            extra={
                "request_id": request_id,
                "endpoint": endpoint,
                "has_oc": "OC" in params,  # Boolean, not value
                "response_type": response_type,
                "param_count": len(params),
            }
        )

        try:
            try:
                response = self._get(url)
            except httpx.TransportError as first:
                if not _is_upstream_transport_error(first):
                    raise   # TIMEOUT, or a request LexLink built wrongly (INTERNAL_ERROR)
                response = self._retry_transport(first, url, request_id)
            else:
                response = self._retry_transient(response, url, request_id)
            response.raise_for_status()
            response = self._follow_antibot(response)

            elapsed_ms = int((time.time() - start_time) * 1000)

            logger.info(
                f"API Response: {response.status_code}",
                extra={
                    "request_id": request_id,
                    "status_code": response.status_code,
                    "elapsed_ms": elapsed_ms,
                }
            )

            # Return response (with upstream body error detection)
            return self._passthrough_response(
                response, request_id, response_type,
                target=params.get("target"), endpoint=endpoint,
                oc=params.get("OC"),
            )

        except httpx.TimeoutException as e:
            logger.error(
                "API Timeout",
                extra={"request_id": request_id, "timeout_s": self.timeout}
            )
            ctx_cause = isinstance(e, DeadlineTimeout) and e.by_context
            return create_error_response(
                error_code=ErrorCode.TIMEOUT,
                message=(str(e) if isinstance(e, DeadlineTimeout)
                         else f"Request to law.go.kr timed out after {self.timeout}s"),
                **({"deadline": "context"} if ctx_cause else {}),
                hints=[
                    "The upstream API may be slow or unavailable",
                    "Try reducing the query scope (fewer results)",
                    "Retry after a few seconds",
                    f"Consider increasing timeout (currently {self.timeout}s)",
                ],
                request_id=request_id,
                timeout_s=self.timeout,
            )

        except httpx.HTTPStatusError as e:
            logger.error(
                f"API HTTP Error: {e.response.status_code}",
                extra={
                    "request_id": request_id,
                    "status_code": e.response.status_code,
                }
            )
            return create_error_response(
                error_code=ErrorCode.UPSTREAM_ERROR,
                message=f"law.go.kr API returned error: {e.response.status_code}",
                hints=get_http_error_hints(e.response.status_code),
                request_id=request_id,
                upstream_status=e.response.status_code,
            )

        except UPSTREAM_TRANSPORT_ERRORS + UPSTREAM_RESPONSE_ERRORS as e:   # timeouts were caught above
            name = e.__class__.__name__
            detail = redact_oc(str(e), params.get("OC"))
            unreadable = isinstance(e, UPSTREAM_RESPONSE_ERRORS)
            logger.error(
                f"API {'unreadable response' if unreadable else 'connection error'}: {name}: {detail}",
                extra={"request_id": request_id, "transport_error": name},
            )
            return create_error_response(
                error_code=ErrorCode.UPSTREAM_ERROR,
                message=(f"law.go.kr response could not be read ({name})" if unreadable
                         else f"law.go.kr connection failed before a complete response ({name})")
                        + (f": {detail}" if detail else ""),
                hints=([
                    "law.go.kr sent a response that could not be read (bad encoding or a redirect loop)",
                    "Retry later; if it keeps failing, report the request_id",
                ] if unreadable else [
                    "The connection to law.go.kr broke before a complete response; this is usually temporary",
                    "Retry after a few seconds",
                    "If it keeps failing, law.go.kr or the network path to it may be down",
                ]),
                request_id=request_id,
                transport_error=name,
            )

        except Exception as e:
            # Never logger.exception: the exception text/traceback can carry the
            # request URL (with OC). Log a redacted message plus frames only.
            logger.error(
                f"Unexpected error in HTTP client: {e.__class__.__name__}: "
                f"{redact_oc(str(e), params.get('OC'))}\n"
                + "".join(traceback.format_tb(e.__traceback__)),
                extra={"request_id": request_id},
            )
            return create_error_response(
                error_code=ErrorCode.INTERNAL_ERROR,
                message=f"Unexpected error: {redact_oc(str(e), params.get('OC'))}",
                hints=[
                    "This is an internal server error",
                    "Check server logs for details",
                    "Report this issue if it persists",
                ],
                request_id=request_id,
            )

    def _retry_gate(self, extra: dict, what: str) -> bool:
        """Whether the one #141 retry may be sent now; when it may, the pause has been taken and the retry counted.

        No retry when the tool's cap (or retry ceiling and reserve) leaves no room, the per-call retry is used, or
        the context deadline is too close (before or after the pause): then nothing is sent and nothing counted."""
        if not retry_allowed():
            logger.info("API transient error not retried (no room in the tool's upstream call cap)", extra=extra)
            return False
        ctx_deadline = current_deadline()
        if ctx_deadline is not None and ctx_deadline - time.monotonic() < TRANSIENT_RETRY_BACKOFF_S + 1.0:
            return False
        # info, not error: the failure itself is logged once, by the caller, if the retry does not mend it
        logger.info(f"API transient {what}, retrying once", extra=extra)
        time.sleep(TRANSIENT_RETRY_BACKOFF_S)
        ctx_deadline = current_deadline()
        if ctx_deadline is not None and ctx_deadline - time.monotonic() < 1.0:
            return False   # the deadline came during the pause: nothing sent, nothing counted
        count_retry()
        return True

    def _retry_transient(self, response: httpx.Response, url: str, request_id: str) -> httpx.Response:
        """One more try of ``url`` after a transient failure (#141: empty-body 404, 5xx), else ``response`` as is.

        The retry is a counted request (request log and the tool's logical count), sent only when ``_retry_gate``
        allows it; a retry that times out or fails to connect gives back the first answer, so the caller sees the
        error it saw before."""
        if not _is_transient_failure(response):
            return response
        if not self._retry_gate({"request_id": request_id, "status_code": response.status_code},
                                f"HTTP {response.status_code}"):
            return response
        try:
            return self._get(url)
        except httpx.HTTPError:   # timeout / connection failure on the retry: keep the first answer
            return response

    def _retry_transport(self, first: httpx.TransportError, url: str, request_id: str) -> httpx.Response:
        """One more try of ``url`` after the connection broke (#150), under the same rules as ``_retry_transient``.

        Returns the retry's response when it is a usable answer; re-raises ``first`` when no retry is sent, or the
        retry fails too (any httpx error, or a transient 5xx / empty 404), so the caller reports the first error."""
        name = first.__class__.__name__
        if not self._retry_gate({"request_id": request_id, "transport_error": name}, f"connection error ({name})"):
            raise first
        try:
            response = self._get(url)
        except httpx.HTTPError:
            raise first from None
        if _is_transient_failure(response):
            raise first
        return response

    def _follow_antibot(self, response: httpx.Response, max_hops: int = 3) -> httpx.Response:
        """
        Follow law.go.kr JS anti-bot redirects.

        law.go.kr sometimes returns HTML pages with JavaScript redirects
        instead of API data. This method detects and follows them.

        Some endpoints (e.g., aiSearch) don't support the tokenized redirect
        path and return 404. In that case, retry the original URL — the
        anti-bot hop typically sets a session cookie that lets the retry
        succeed.
        """
        original_url = str(response.request.url)

        for i in range(max_hops):
            if "location.assign" not in response.text:
                return response

            path = self._parse_antibot_url(response.text)
            if not path:
                logger.warning(f"Anti-bot page detected but could not parse redirect (hop {i+1})")
                return response

            logger.info(f"Following anti-bot redirect (hop {i+1})")
            response = self._get(f"{self.base_url}{path}")

            if response.status_code == 404:
                logger.info("Anti-bot redirect got 404, retrying original URL")
                response = self._get(original_url)
                response.raise_for_status()
                return response

            response.raise_for_status()

        return response

    @staticmethod
    def _parse_antibot_url(html: str) -> str | None:
        """
        Parse redirect URL from law.go.kr anti-bot JavaScript.

        Handles two known patterns:
        - Pattern A (concat): x={t:'...', h:'...', o:'...'}; return x.t+x.h+x.o
        - Pattern B (substr): x={o:'...', c:N}; z=M; return o.substr(0,c)+o.substr(c+z)
        """
        # Pattern A: three-part concatenation (t + h + o)
        m = re.search(r"t:'([^']*)',h:'([^']*)'", html)
        if m:
            # Also need 'o' value
            mo = re.search(r"o:'([^']*)'", html)
            if mo:
                return m.group(1) + m.group(2) + mo.group(1)

        # Pattern B: substring slicing
        m = re.search(r"o:'([^']*)',c:(\d+)},z=(\d+)", html)
        if m:
            o, c, z = m.group(1), int(m.group(2)), int(m.group(3))
            return o[:c] + o[c + z:]

        return None

    def _verify_not_subscribed(self, error: dict, target: str, oc: str, request_id: str) -> dict:
        """Narrow down a 미신청 page with one list request on the same target.

        law.go.kr shows the identical "미신청된 목록/본문에 대한 접근입니다" page for a
        wrong ef_yd, an unknown id, an invalid type and a genuinely unapplied API, so the
        page alone proves nothing. If the list request shows the same page too, the
        account lacks the target (API_NOT_SUBSCRIBED). If the list works, the cause stays
        unknowable (bad parameters or only the 본문 API unapplied): UPSTREAM_HTML_ERROR with
        ``may_be_not_subscribed``. If the probe fails, the original error gets an
        "unconfirmed" hint.
        """
        try:
            probe_params = {"OC": oc, "target": target, "type": "JSON", "display": 1, "query": "법"}
            probe = self._get(self.build_url("/DRF/lawSearch.do", probe_params),
                                    timeout=min(self.timeout, 10))
            probe.raise_for_status()
            probe = self._follow_antibot(probe)
            text = redact_oc(probe.text, oc)
        except Exception as e:  # network trouble: keep the original classification
            logger.info(f"미신청 probe failed for target {target}: {e.__class__.__name__}")
            return _with_unverified_hint(error)
        if (
            NOT_SUBSCRIBED_MARKER not in text
            and detect_upstream_body_error(text, "JSON", request_id=request_id, target=target,
                                           endpoint="/DRF/lawSearch.do") is None
            and "totalCnt" in text
        ):
            # The page is byte-identical for bad parameters and for a missing 본문 subscription,
            # so the cause cannot be known here: say both and keep the alternatives.
            return create_error_response(
                error_code=ErrorCode.UPSTREAM_HTML_ERROR,
                message="법제처 API가 '미신청' 오류 페이지를 반환했습니다. 같은 OC로 같은 target의 목록 조회는 "
                        "정상이므로 원인은 (a) 요청 인자(id/mst/ef_yd 등)가 거부됨 또는 (b) 이 target의 '본문' API만 "
                        "미신청 중 하나이며, 업스트림은 둘을 구분하지 않아 어느 쪽인지 알 수 없습니다. "
                        "law.go.kr showed the 미신청 page while the same OC can list target "
                        f"'{target}': either the parameters were rejected or only the 본문 API is not applied for; "
                        "the upstream does not say which.",
                hints=[
                    "먼저 id/mst/ef_yd 값을 검색 도구 결과에서 다시 확인하세요 (ef_yd는 그 MST 자신의 시행일자여야 함)",
                    "인자가 맞는데도 반복되면 open.law.go.kr에서 이 target의 '본문' API 신청 여부를 확인하세요",
                    *_not_subscribed_hints(target)[2:],
                ],
                request_id=request_id,
                upstream_target=target,
                may_be_not_subscribed=True,
            )
        return _with_unverified_hint(error)

    def _passthrough_response(
        self,
        response: httpx.Response,
        request_id: str,
        format_type: str,
        target: str | None = None,
        endpoint: str | None = None,
        oc: str | None = None,
    ) -> dict:
        """
        Return response content, detecting upstream errors in the body.

        law.go.kr returns HTTP 200 even for auth failures and empty results,
        embedding the error inside XML/JSON body. This method detects known
        error patterns and returns proper error status.

        Args:
            response: HTTP response from law.go.kr
            request_id: Request ID for tracking
            format_type: Response format ("HTML", "XML", or "JSON")
            target: Upstream target name (for context-specific hints)
            endpoint: Endpoint path (for context-specific hints)

        Returns:
            Response with raw content, or error if upstream body contains error
        """
        body = redact_oc(response.text, oc, shared=True)  # cached by callers: no literal caller OC
        error = detect_upstream_body_error(
            body, format_type, request_id=request_id, target=target, endpoint=endpoint
        )
        if error is not None:
            if (
                error.get("error_code") == ErrorCode.API_NOT_SUBSCRIBED
                and endpoint == "/DRF/lawService.do" and target and oc
            ):
                error = self._verify_not_subscribed(error, target, oc, request_id)
            logger.warning(
                f"Upstream body error detected: {error['error_code']}",
                extra={"request_id": request_id, "target": target},
            )
            return error

        # Detect "no matching law" (HTTP 200 but body says no match)
        # (lawService.do reports this as NOT_FOUND via detect_upstream_body_error)
        if endpoint != "/DRF/lawService.do" and "일치하는 법령이 없습니다" in body:
            return {
                "status": "ok",
                "request_id": request_id,
                "upstream_type": format_type,
                "raw_content": body,
                "warning": "no_match",
                "message": "일치하는 법령이 없습니다. MST(법령일련번호)가 최신인지 확인하세요. 법령 개정 시 MST가 변경됩니다.",
            }

        return {
            "status": "ok",
            "request_id": request_id,
            "upstream_type": format_type,
            "raw_content": body,
        }
