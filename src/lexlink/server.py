"""
LexLink MCP Server - Korean National Law Information API.

This server exposes the law.go.kr Open API through MCP tools,
enabling AI agents to search and retrieve Korean legal information.

All tools default to JSON format. XML and HTML are also supported.
"""

import asyncio
import datetime
import difflib
import functools
import inspect
import json
import logging
import os
import re
import threading
import uuid
import xml.etree.ElementTree as ET
from typing import Annotated, Optional, Union

from mcp.server.mcpserver import MCPServer, Context
from pydantic import Field, StrictInt

from . import __version__
from .client import LawAPIClient, redact_oc
from .errors import ErrorCode, create_error_response, failure_guidance
from .params import map_params_to_upstream, resolve_oc
from .article_struct import build_article_struct, law_page_url, parse_body, unmapped_keys
from .statements import STATEMENT_TOOLS, with_statement
from .search_budget import full_text_sized, search_budgeted
from .validation import (
    validate_date_range, normalize_jo, JoFormatError, normalize_hang, normalize_ho, normalize_mok,
    UnitFormatError, describe_unit, select_article_unit, describe_jo, require_text, reject_blank,
    response_has_article, extract_law_name, format_article_number, jo_alternative_codes,
)
from .parser import parse_xml_response, extract_law_list, update_law_list
from .cache import get_cache
from .law_extras import (
    DEL_HST_KINDS, LICBYL_KINDS, LICBYL_SEARCH, LSTRM_DIC_KINDS, LSTRM_SORTS,
    as_list, ascii_digits, filter_abbreviations, normalize_jo_info, normalize_ranked_rows,
    normalize_thdcmp_knd, oldnew_has_none, oldnew_versions, parse_json_root,
    parse_lstrm_xml, select_thdcmp_article, thdcmp_anchor, thdcmp_has_no_comparison,
    thdcmp_heading_rows, thdcmp_mismatch, total_count, validate_choice, validate_digits, validate_display,
    validate_gana, validate_law_list_filters, validate_list_type, validate_org, validate_yyyymmdd,
    validate_ymd_range,
)
from .ranking import detect_query_language, should_apply_ranking, rank_search_results
from .resolver import abbreviation_row_rank, get_resolver
from .tool_policy import policy_meta
from .oc_context import contains_secret_oc as oc_contains_secret
from . import guards, prec_extras
from . import law_info as law_info_mod
from . import law_hierarchy as law_hierarchy_mod
from ._helpers import (
    LexLinkRequestMiddleware, install_sdk_log_masking,
    TOOL_ANNOTATIONS, stringify_id, handle_tool_error, ToolValidationError,
    slim_response, run_search, run_service, annotate_prec_body_availability,
    extract_order, classify_order, extract_key_factors, extract_legal_terms, compute_text_diff, run_coroutine_sync,
    compact_limit, slim_limited, slim_enabled, mark_slim_cut, low_relevance_warning, SLIM_MAX_BYTES, _json_size,
    enforce_slim_limit, slim_hint,
    rename_row_ids_to_rank, run_ranked_paging, validate_paging, OVER_FETCH_WINDOW,
    query_terms, matched_query_terms, distinctive_terms, counts_as_overlap, counts_for_odds, is_criminal_case_number,
    add_no_more_results_hint, add_no_results_guidance, body_is_all_null, NO_MORE_RESULTS_HINT,
    trim_raw_to_ranked,
    NO_RESULTS_MESSAGE, NO_RESULTS_HINTS, NO_RESULTS_BODY_HINT, OUTCOME_NOTE,
)

# Set up logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)



def _today() -> str:
    """Today in Korea (Asia/Seoul, UTC+9, no DST) as YYYYMMDD (module-level so tests can patch it)."""
    kst = datetime.timezone(datetime.timedelta(hours=9))
    return datetime.datetime.now(kst).date().strftime("%Y%m%d")


# (MST, 시행일) whole eflaw bodies whose request failed inside the current citation_verdicts call (#91
# review): its article_body then goes straight to JO instead of asking for the same body again.
from contextvars import ContextVar as _ContextVar
_whole_body_failures: _ContextVar = _ContextVar("lexlink_whole_body_failures", default=None)
# annex_as_of / article_penalties(as_of): whether this call resolved (or began resolving) a 약칭, and its official name,
# so that a CALL_BUDGET answer can say to call again with the official name (#129 review S4)
_abbr_seen: _ContextVar = _ContextVar("lexlink_abbr_seen", default=None)


def _note_abbr(official: Optional[str] = None) -> None:
    rec = _abbr_seen.get()
    if rec is not None:
        rec["abbr"] = True
        if official:
            rec["official"] = official


def _abbr_hint() -> list:
    rec = _abbr_seen.get() or {}
    if not rec.get("abbr"):
        return []
    o = rec.get("official")
    return ["약칭으로 조회해 약칭 해석에 호출을 썼습니다. 정식 법령명" + (f"('{o}')" if o else "") + "으로 다시 호출하세요."]


def note_whole_body_failure(mst, ef) -> None:
    failed = _whole_body_failures.get()
    if failed is not None:
        failed.add((str(mst), str(ef)))


def create_server() -> MCPServer:
    """
    Create and configure the LexLink MCP server.

    Returns:
        Configured MCPServer instance with registered tools. Transport options
        (Host/Origin validation, body limit, session timers) belong to the
        transport: pass them to ``streamable_http_app()`` / ``sse_app()``.
    """
    # Server instructions - automatically provided to all LLM clients
    SERVER_INSTRUCTIONS = """
You are using LexLink, a Korean legal information API.

## IMPORTANT: Citation Extraction Rule

When a user asks about a specific law article (e.g., "건축법 제3조", "자본시장법 제11조"):

1. **Search**: Use `eflaw_search` to find the law
   - Extract: 법령일련번호 (MST) and 법령명한글

2. **Citations**: ALWAYS use `article_citation` to get referenced laws
   - Parameters: mst, law_name, article number
   - Parsed from the official law.go.kr hyperlinks (not LLM-based); "같은 법" is resolved heuristically, so verify against the article text when it matters

3. **Response**: Include citation summary
   - Total count, external vs internal
   - Key cited laws with article references

## Available Tools by Category

**Law Search & Content:**
- eflaw_search, law_search: Search laws
- eflaw_service, law_service: Get full law text
- article_citation: Extract citations from articles

**Case Law & Legal Research:**
- prec_search/service: Court precedents
- detc_search/service: Constitutional Court decisions
- expc_search/service: Legal interpretations
- decc_search/service: Administrative appeals

**⚠️ Search row number is not a key:**
Rows in a search result's raw_content carry `id` = row number (1, 2, 3...), and ranked_data
renames it to `rank`. Never pass it to a *_service call. Use the real key per family:
법령=법령ID/법령일련번호(MST), 판례=판례일련번호, 헌재=헌재결정례일련번호,
법령해석=법령해석례일련번호, 행정심판=행정심판재결례일련번호, 행정규칙=행정규칙일련번호,
자치법규=자치법규ID, 조약=조약일련번호.

**⚠️ Response Size — sections, offset, max_chars:**
Case-law tools (prec_service, detc_service, expc_service, decc_service) and law_service/eflaw_service
choose the size themselves when `sections` is omitted: a body of 20,000 characters or less comes back
whole, a longer one comes back as a brief view (`truncated: true`, `full_body_chars`, `truncated_note`).
Omit `sections` for case law: the size-based default returns the whole body when it is short and the
brief view when it is long. `sections="summary"` (case law only) returns the fields WITHOUT the body
(metadata and headnotes only, so it cannot be used to read or cite a judgment); `sections="brief"` forces
the brief view. `sections="full"` returns everything exactly as sent; add `offset`/`max_chars` (characters,
1000..24000) to read a long text page by page, following `next_offset`. Laws: omit `jo` and a long law
returns a table of contents (`lexlink_toc`); use `jo` for one article.

**Knowledge Base (AI-powered search):**
- aiSearch: Semantic search for law articles - returns FULL article text
- aiRltLs_search: Find semantically related laws

**Local Ordinances (자치법규):**
- ordin_search/service: Local ordinance search & retrieval
- ordinLsCon_search: Ordinance-to-law linkage

**Treaties (조약):**
- trty_search/service: International treaty search & retrieval

**Legal Knowledge Base (법령정보 지식베이스):**
- lstrm_ai_search: Legal term AI search
- dlytrm_search: Everyday term search
- lstrm_rlt_search, dlytrm_rlt_search: Term cross-references
- lstrm_rlt_jo_search, jo_rlt_lstrm_search: Term-article linkage
- ls_rlt_search: Related law search

**Committee Decisions (위원회 결정문):**
- committee_search/service: Decisions from 12 government committees

**Ministry Interpretations (중앙부처 해석):**
- cgm_expc_search/service: First-instance interpretations from 39 ministries
  (ministry names follow the current 정부조직: 재정경제부 (formerly 기획재정부), 기후에너지환경부, 산업통상부,
  성평등가족부, 국가데이터처, 지식재산처, 국가유산청. 재정경제부 and 국세청 provide the list API only —
  no full text via cgm_expc_service; use the item's 법령해석상세링크 instead)

**Special Administrative Appeals (특별행정심판):**
- special_decc_search/service: Decisions from 4 special tribunals

**Amendment History & Comparison (개정 이력·신구법·3단 비교):**
- oldAndNew_search/service: 신구법 대비 (old vs new articles of one revision)
- thdCmp_search/service: 3단 비교 (법률-시행령-시행규칙); very large without `jo`, always pass jo
- lsJoHstInf_search: laws whose articles changed on a date/period; lsHstInf_search: laws changed on a day
- delHst_search: deleted-data log; lsAbrv_search: law-name abbreviations (filtered here, upstream returns 2.3 MB)
- licbyl_search: 별표·서식 list (links only, no file content)
- lstrm_search/service: legal-term DICTIONARY with definitions (lstrm_ai_search gives related-term links, no definitions)

**Public Legal Assistance:**
- legal_resolver: Given a situation, find all applicable laws, precedents, and interpretations in one call
- simplify_article: Get a law article's text unchanged (the text is NOT simplified or rewritten and there is NO term glossary: the legal-term database links are unreliable; use lstrm_search for terms)
- check_precedent_odds: Find precedent statistics and key outcome factors for a legal question
- law_amendment_summary: See all revisions of a law in a date range
- law_info: 제개정이유, 소관부처, 담당 부서·전화 of one revision
- upcoming_changes: Revisions promulgated but not yet in force (optionally for one article)
- law_hierarchy: Short 법령 체계도 (시행령·시행규칙·행정규칙·자치법규 names/ids; lighter than chain_law_system)
- law_as_of: The law (or one article) as in force on a given date D, with MST/시행일/공포일 (사건일 기준 적용 법령)
- annex_as_of: One 별표 (e.g. 시행령 과태료 부과기준) as in force on date D, as table rows or published lines
- article_amendment_diff: Compare how a specific article changed between two versions

**Guided Workflows (Prompts):**
- analyze-legal-situation: Describe your situation in plain Korean → get applicable laws, rights, and action steps
- explain-legal-document: Paste a legal document → get plain Korean explanation
- check-legal-precedent: Ask a yes/no legal question → get precedent-backed answer (outcome distribution, not a win rate)

## Tool Selection for Casual Users

When a user describes a personal legal situation (not a specific law query):
→ Use analyze-legal-situation prompt or legal_resolver tool FIRST
→ Do NOT start with eflaw_search unless the user mentions a specific law name

When a user pastes legal text and asks "이게 무슨 뜻이야?":
→ Use explain-legal-document prompt

When a user asks "~할 수 있나요?" or "~되나요?" style questions:
→ Use check-legal-precedent prompt

When a user asks about law changes over time:
→ Use law_amendment_summary first, then article_amendment_diff for details

When a user asks what a law/article said (or which version applied) on a specific date:
→ Use law_as_of(law_name, as_of, article). Do NOT pass the date as ef_yd to eflaw_search/eflaw_service:
  there ef_yd is a 시행일 range filter / revision selector, not "in force on D"
→ For a 별표 (과태료 금액 등) on that date: annex_as_of(law_name, annex_no, as_of) or article_penalties(..., as_of)

**Chain Research Tools (one-call workflows):**
- chain_full_research: Complete legal research — statutes + precedent analysis + interpretations + citations
- chain_amendment_track: Law revision history + article-level diff
- chain_dispute_prep: All case law sources — precedents + appeals + constitutional + tribunal
- chain_law_system: Full law hierarchy — delegation tree + admin rules + linked ordinances
- cache_stats: View cache performance statistics

**Smart Features (automatic):**
- Law name resolution: abbreviations auto-resolved (자통법 → 자본시장과 금융투자업에 관한 법률)
- Response caching: repeated queries served from cache (1hr search, 24hr articles)

## Common Law 법령IDs (verified, stable across amendments)
Use these IDs directly with eflaw_service(id=...), law_service(id=...), etc. to SKIP the search step.
| Law | 법령ID |
|-----|--------|
| 민법 | 001706 |
| 형법 | 001692 |
| 상법 | 001702 |
| 대한민국헌법 | 001444 |
| 민사소송법 | 001700 |
| 형사소송법 | 001671 |
| 행정소송법 | 001218 |
| 행정절차법 | 001362 |
| 국세기본법 | 001586 |
| 소득세법 | 001565 |
| 법인세법 | 001563 |
| 근로기준법 | 001872 |
| 건축법 | 001823 |
| 자본시장법 (자본시장과 금융투자업에 관한 법률) | 010513 |
| 국토계획법 (국토의 계획 및 이용에 관한 법률) | 009294 |
| 도로교통법 | 001638 |
| 개인정보 보호법 | 011357 |
| 부동산공시법 (부동산 가격공시에 관한 법률) | 001827 |
| 민사집행법 | 009290 |
| 특정범죄가중법 (특정범죄 가중처벌 등에 관한 법률) | 001676 |
| 가사소송법 | 001206 |
| 가사소송규칙 (대법원규칙) | 005694 |
| 가족관계등록법 (가족관계의 등록 등에 관한 법률) | 010444 |
| 민사조정법 | 001202 |
| 양육비 이행확보 및 지원에 관한 법률 | 012027 |

For laws NOT in this table, use eflaw_search first.
For article_citation: you MUST first call eflaw_search to get the current MST (법령일련번호), as MST changes on law revision.

## Quick Reference
- 법령ID: Stable law identifier (use with id= parameter) — listed above for common laws
- MST (법령일련번호): Version-specific identifier from search results (changes on revision)
- Article format (jo): write the article number as is: 568, "568", "35의5" or "제35조의5". The 6-digit code is also accepted but error-prone: 4-digit article + 2-digit branch ("056800" = 제568조, "003505" = 제35조의5; "000300" is 제3조, NOT 제300조 = "030000"). Prefer the plain number; a wrong 6-digit code is read literally ("005680" = 제56조의80, not 제568조).
"""

    install_sdk_log_masking()
    server = MCPServer(
        "LexLink - Korean Law API",
        instructions=SERVER_INSTRUCTIONS,
        version=__version__,
        # One middleware for both protocol eras: per-request OC, upstream call count, OC masking
        middleware=[LexLinkRequestMiddleware()],
        # No change events are ever sent: do not serve 2026-07-28 subscriptions/listen (a
        # long-lived stream) nor advertise listChanged/subscribe (same capabilities as 2025-era)
        subscriptions=False,
    )

    # Central registration wrapper: every tool result goes through the SLIM_RESPONSE size
    # guard, and every tool is published with its policy metadata (tool_policy.py) as
    # `_meta["lexlink/policy"]`. A tool without a policy entry fails here at startup.
    _register_tool = server.tool

    # #71: the MCP-facing call of the core tools also gets a one-line `statement` as its first
    # key (statements.py, additive). The function returned to this module (used when one tool
    # calls another) stays without it, so embedded results do not change.
    # #102: the four article tools leave `raw_content` out of their MCP-facing answer unless
    # include_raw=true. Only here (after the structured fields are attached, before the statement and the
    # size guard): the function returned to this module keeps the full raw for internal readers.
    RAW_OPT_IN_TOOLS = frozenset({"law_josub", "eflaw_josub", "law_service", "eflaw_service"})

    def _drop_raw_unless_asked(fn):
        sig = inspect.signature(fn)

        def finish(res, a, kw):
            if not isinstance(res, dict) or res.get("status") != "ok" or "raw_content" not in res:
                return res
            try:
                args = sig.bind_partial(*a, **kw).arguments
            except TypeError:
                return res
            if args.get("include_raw") or not args.get("jo"):
                return res
            # only when the structured article is there to replace it (not for a TOC/paged/cut view)
            if "article" not in res or "lexlink_toc" in res or res.get("truncated") or res.get("next_offset") is not None:
                return res
            # keep raw_content when it holds anything the structured fields do not carry
            if unmapped_keys(parse_body(res.get("raw_content"), str(res.get("upstream_type") or "JSON"))):
                return res
            return {k: v for k, v in res.items() if k != "raw_content"}

        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def awrapper(*a, **kw):
                return finish(await fn(*a, **kw), a, kw)
            return awrapper

        @functools.wraps(fn)
        def wrapper(*a, **kw):
            return finish(fn(*a, **kw), a, kw)
        return wrapper

    # #106: the MCP-facing call of every search tool keeps its final text within the search
    # size limits (search_budget.py: duplicated raw_content over 22K, trailing rows over 45K with warnings/next);
    # service tools with offset/max_chars paging get a size_note when a whole text is over it.
    def _size_wrap(name, fn):
        if name.endswith("_search") or name == "aiSearch":
            return search_budgeted(name, fn)
        params = inspect.signature(fn).parameters
        if name.endswith("_service") and {"sections", "offset", "max_chars"} <= set(params):
            return full_text_sized(name, fn)
        return fn

    def _guarded_tool(*args, **kwargs):
        def decorate(fn):
            name = kwargs.get("name") or fn.__name__
            meta = {**policy_meta(name), **(kwargs.pop("meta", None) or {})}
            guarded = slim_limited(fn)
            if name in STATEMENT_TOOLS:
                limit = functools.partial(enforce_slim_limit, note=slim_hint(inspect.signature(fn).parameters))
                # raw is dropped before the size guard, so SLIM_RESPONSE measures what is sent
                wrapped = with_statement(name, _drop_raw_unless_asked(fn) if name in RAW_OPT_IN_TOOLS else fn, limit=limit)
                _register_tool(*args, meta=meta, **kwargs)(_size_wrap(name, wrapped))
                return guarded
            _register_tool(*args, meta=meta, **kwargs)(_size_wrap(name, guarded))
            return guarded
        return decorate

    server.tool = _guarded_tool

    # mcp 2.x installs an OpenTelemetry middleware outermost by default. LexLink exports no
    # traces, and spans would record exception text before any LexLink masking, so it is removed.
    server.middleware[:] = [m for m in server.middleware
                            if type(m).__name__ != "OpenTelemetryMiddleware"]

    def _get_client() -> LawAPIClient:
        """Create HTTP client from environment variables or defaults."""
        return LawAPIClient(
            base_url=os.getenv("LEXLINK_BASE_URL", "http://www.law.go.kr"),
            timeout=int(os.getenv("LEXLINK_TIMEOUT", "60")),
        )

    def _normalize_jo_arg(jo: Optional[Union[str, int]]) -> Optional[str]:
        """Normalize a user-supplied jo (35 / '35의5' / '제35조의5' / '003505') to the
        6-digit upstream code. Raises ToolValidationError (→ VALIDATION_ERROR + hints)."""
        try:
            return normalize_jo(jo)
        except JoFormatError as e:
            raise ToolValidationError(str(e), hints=e.hints) from e

    def _normalize_unit_args(jo, hang, ho, mok):
        """Normalize hang/ho/mok (2 / '제2항' / '②', 6 / '제6호' / '2의2', '가' / '가목') to the upstream
        codes. They need a jo; invalid values -> ToolValidationError (VALIDATION_ERROR + hints)."""
        try:
            hang_c, ho_c, mok_c = normalize_hang(hang), normalize_ho(ho), normalize_mok(mok)
        except UnitFormatError as e:
            raise ToolValidationError(str(e), hints=e.hints) from e
        if (hang_c or ho_c or mok_c) and not jo:
            raise ToolValidationError(
                "hang/ho/mok는 jo(조 번호)와 함께 써야 합니다. hang/ho/mok needs jo.",
                hints=["예: jo=840, ho=6 (제840조 제6호), jo=7, hang=2 (제7조 제2항)"],
            )
        if mok_c and not ho_c:
            raise ToolValidationError(
                "mok(목)는 ho(호)와 함께 써야 합니다(업스트림은 호 없는 목을 무시하고 조문 전체를 돌려줍니다). mok needs ho.",
                hints=["항이 있는 조문은 hang, ho, mok를 모두 지정하세요. 예: jo=2, hang=1, ho=1, mok='나'"],
            )
        return hang_c, ho_c, mok_c

    def _unit_ambiguous_error(response: dict, raw: str, labels: list, jo_code, hang_c, ho_c, mok_c,
                              response_type: str) -> dict:
        """ARTICLE_UNIT_AMBIGUOUS: the 호 exists under several 항 and no hang was given."""
        unit = describe_unit(hang_c, ho_c, mok_c)
        law_name = extract_law_name(raw, response_type)
        who = f"{law_name} {describe_jo(jo_code)}".strip() if jo_code else (law_name or "")
        shown = ", ".join(labels)
        return create_error_response(
            error_code=ErrorCode.ARTICLE_UNIT_AMBIGUOUS,
            message=f"{who}의 {unit}가 여러 항({shown})에 있습니다. hang을 지정하세요. "
                    f"{unit} exists under several paragraphs ({shown}); pass hang.",
            hints=[f"예: hang=2 처럼 항을 함께 지정하세요 (후보: {shown})",
                   f"Pass hang together with ho (candidates: {shown})"],
            request_id=response.get("request_id"),
            jo=jo_code,
            law_name=law_name,
            unit={"hang": hang_c, "ho": ho_c, "mok": mok_c, "label": unit, "candidate_hang_labels": labels},
        )

    def _check_unit_present(response: dict, jo_code, hang_c, ho_c, mok_c, response_type: str, refetch=None) -> dict:
        """law.go.kr sometimes ignores hang/ho/mok (nonexistent unit, or e.g. a 목 under 항 2-4) and
        returns the whole article with status ok. If the unit exists in that body it is selected
        here (unit_filtered_locally); if it does not, ARTICLE_NOT_FOUND (+ `unit`) names it."""
        if not (hang_c or ho_c or mok_c) or response.get("status") != "ok":
            return response
        raw = response.get("raw_content", "")
        state, new_raw, level = select_article_unit(raw, response_type, hang_c, ho_c, mok_c)
        if state == "ambiguous":
            return _unit_ambiguous_error(response, raw, new_raw, jo_code, hang_c, ho_c, mok_c, response_type)
        if state == "missing" and refetch is not None:
            # upstream sometimes answers a 항/호/목 filter with a header-only unit (seen on eflawjosub);
            # re-read the whole article once and look for the unit there
            try:
                whole = refetch()
                if whole.get("status") == "ok":
                    state, new_raw, level = select_article_unit(whole.get("raw_content", ""), response_type, hang_c, ho_c, mok_c)
                    if state == "ambiguous":
                        return _unit_ambiguous_error(response, whole.get("raw_content", ""), new_raw, jo_code,
                                                     hang_c, ho_c, mok_c, response_type)
                    if state == "ok":   # the whole article is the unit (single 항, no filter needed)
                        response = dict(response, raw_content=whole.get("raw_content", ""))
                        raw = response["raw_content"]
                    elif state in ("filtered", "unfiltered"):
                        response = dict(response, raw_content=whole.get("raw_content", ""))
                        raw = response["raw_content"]
            except Exception:
                pass
        if state in ("filtered", "unfiltered"):
            response = dict(response)
            if new_raw is not None:
                response["raw_content"] = new_raw
                response["unit_filtered_locally"] = True
                note = "upstream ignored hang/ho/mok and returned the whole article; LexLink selected the requested unit locally (상위 API가 항·호·목 조건을 무시해 LexLink가 요청 단위만 골랐습니다)"
            else:
                response["unit_filtered_locally"] = False
                note = "upstream ignored hang/ho/mok and returned the whole article (XML is not narrowed locally); the requested unit is in it (상위 API가 항·호·목 조건을 무시해 조문 전체가 왔습니다. 요청한 단위는 그 안에 있습니다)"
            response["notes"] = list(response.get("notes") or []) + [note]
            return response
        if state == "ok":
            return response
        law_name = extract_law_name(raw, response_type)
        unit = describe_unit(hang_c, ho_c, mok_c)
        art = describe_jo(jo_code) if jo_code else ""
        who = f"{law_name} {art}".strip()
        hints = [
            f"{who}에서 {unit}에 해당하는 단위를 찾지 못했습니다(실제로 없거나, 항이 있는 조문인데 hang 없이 ho만 준 경우). "
            "law.go.kr은 없는 항·호·목 조건을 무시하고 조문 전체를 돌려주기 때문에 이 도구가 오류로 바꿨습니다.",
            "hang/ho/mok 없이 jo만 호출하면 조문 전체를 볼 수 있습니다",
            "항이 번호로 매겨진 조문은 ho/mok를 쓸 때 hang도 함께 지정하세요(예: jo=2, hang=1, ho=1, mok='나')",
            f"No such unit in {who or 'this article'}: {unit}. law.go.kr ignores a missing hang/ho/mok and returns the whole article; "
            "call with jo only to read the article, and pass hang together with ho/mok when the article has numbered paragraphs",
        ]
        return create_error_response(
            error_code=ErrorCode.ARTICLE_NOT_FOUND,
            message=f"{who}에는 {unit}에 해당하는 단위가 없습니다. Unit not found: {unit} in {who or 'the article'}.".replace("  ", " "),
            hints=hints,
            request_id=response.get("request_id"),
            jo=jo_code,
            law_name=law_name,
            unit={"hang": hang_c, "ho": ho_c, "mok": mok_c, "missing_level": level, "label": unit},
        )

    NO_OC_CITATION_WARNING = "OC 없음: mst/법령명 일치와 조문 존재를 확인하지 못했습니다"

    # Only these block article_citation; any other upstream failure (TIMEOUT,
    # API_NOT_SUBSCRIBED, UPSTREAM_ERROR ...) must not stop the OC-free scrape.
    HARD_VERIFY_ERRORS = {ErrorCode.NOT_FOUND, ErrorCode.ARTICLE_NOT_FOUND}

    def _norm_law_name(v: str) -> str:
        """Compare key: drop 「」『』, parenthetical suffixes like (법률), and whitespace."""
        v = re.sub(r"[「」『』]", "", v or "")
        v = re.sub(r"[(（][^)）]*[)）]", "", v)
        return re.sub(r"\s+", "", v)

    def _body_abbrev(raw: str) -> str:
        m = re.search(r'"법령명약칭"\s*:\s*"([^"]*)"', raw or "")
        return m.group(1).strip() if m else ""

    def _lookup_official_abbrev(upstream_name: str, resolved_oc: str) -> str:
        """One law_search by the official name for its 법령약칭명 ("" when none/failed)."""
        try:
            res = run_search(
                get_client=_get_client, target="law", query=upstream_name,
                snake_params={"oc": resolved_oc, "target": "law", "type": "JSON",
                              "query": upstream_name, "display": 20, "page": 1},
                response_type="JSON", display=20,
            )
        except Exception:
            return ""
        if not isinstance(res, dict) or res.get("status") != "ok":
            return ""
        want = _norm_law_name(upstream_name)
        for row in law_rows(res):
            if _norm_law_name(row.get("법령명한글", "")) == want:
                return (row.get("법령약칭명") or "").strip()
        return ""

    def _verify_citation_target(
        mst: str, law_name: str, article: int, article_branch: int, resolved_oc: str,
        info: Optional[dict] = None,
    ) -> tuple[Optional[dict], list[str]]:
        """One lawService call (target=law, MST+JO) to check that mst belongs to
        law_name and that the article exists.

        Returns ``(error_response | None, warnings)``. Only NOT_FOUND,
        ARTICLE_NOT_FOUND and a name mismatch are errors; other upstream
        failures become warnings and the caller continues.
        """
        jo_code = format_article_number(article, article_branch)
        params = {"oc": resolved_oc, "target": "law", "type": "JSON", "mst": mst, "jo": jo_code}
        response = run_service(
            get_client=_get_client, target="law",
            snake_params=params, response_type="JSON", sections="full")
        if response.get("status") != "ok":
            code = response.get("error_code") or ErrorCode.UPSTREAM_ERROR
            if code in HARD_VERIFY_ERRORS:
                response = dict(response)
                response["success"] = False
                return response, []
            return None, [
                f"검증 생략: 법령 본문 조회 실패 ({code}); mst/법령명 일치와 조문 존재를 확인하지 못했습니다"
            ]
        raw = response.get("raw_content", "")
        upstream_name = extract_law_name(raw, "JSON")
        if upstream_name:
            wanted = {_norm_law_name(law_name), _norm_law_name(get_resolver().resolve(law_name))}
            known = {_norm_law_name(upstream_name)}
            abbrev = _body_abbrev(raw)
            if abbrev:
                known.add(_norm_law_name(abbrev))
            if not (wanted & known):
                # Not the official name or the body's abbreviation: ask the search
                # index once for the official 법령약칭명.
                official_abbrev = _lookup_official_abbrev(upstream_name, resolved_oc)
                if official_abbrev:
                    known.add(_norm_law_name(official_abbrev))
            if not (wanted & known):
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=f"mst={mst}의 법령명은 '{upstream_name}'이며 law_name='{law_name}'과 일치하지 않습니다. "
                            f"mst {mst} belongs to '{upstream_name}', not '{law_name}'.",
                    hints=[
                        "eflaw_search/law_search 결과의 법령일련번호(MST)와 법령명한글을 함께 사용하세요",
                        "Use the MST and 법령명한글 from the same search result row",
                    ],
                    request_id=response.get("request_id"),
                    success=False,
                    mst=mst, law_name=law_name, upstream_law_name=upstream_name,
                ), []
        if info is not None:
            # 기본정보 시행일자 (not 조문시행일자) and the fact that the name was checked
            m = re.search(r'"시행일자"\s*:\s*"(\d{8})"', raw or "")
            info["ef_yd"] = m.group(1) if m else None
            info["name_verified"] = bool(upstream_name)
        if not response_has_article(raw, "JSON"):
            err = _check_article_present(response, jo_code, "JSON")
            err["success"] = False
            err["mst"] = mst
            err["hints"] = (err.get("hints") or []) + [
                f"mst={mst}({upstream_name or law_name}) 버전에 해당 조문이 없습니다. "
                "다른 시행일 버전의 MST를 확인하거나 article/article_branch를 점검하세요"
            ]
            return err, []
        return None, []

    def _no_results_fields(body_search: bool = False) -> dict:
        """warning/message/hints for composite tools that found nothing."""
        return {
            "warning": "no_results",
            "message": NO_RESULTS_MESSAGE,
            "hints": list(NO_RESULTS_HINTS) + ([NO_RESULTS_BODY_HINT] if body_search else []),
        }

    def _check_article_present(response: dict, jo_code: Optional[str], response_type: str) -> dict:
        """After a lawService call with a jo filter, turn an article-less 'ok' body
        (law.go.kr returns only 기본정보 or {} for a non-existent JO) into
        a structured ARTICLE_NOT_FOUND error."""
        if not jo_code or response.get("status") != "ok":
            return response
        raw = response.get("raw_content", "")
        if response_has_article(raw, response_type):
            return response
        law_name = extract_law_name(raw, response_type)
        return create_error_response(
            error_code=ErrorCode.ARTICLE_NOT_FOUND,
            message=f"{describe_jo(jo_code)}(jo={jo_code}) 조문을 찾을 수 없습니다"
                    + (f" — 법령: {law_name}" if law_name else "")
                    + f". Article {describe_jo(jo_code)} not found in the upstream response.",
            hints=[
                "jo는 조 번호 그대로(568, '35의5') 쓰는 것을 권합니다. 6자리 코드라면 앞 4자리 조 + 뒤 2자리 가지번호입니다(제568조 → 056800, 제35조의5 → 003505)",
                "해당 조문이 이 법령(또는 이 MST의 시행일 버전)에 존재하지 않을 수 있습니다. 삭제·신설 조문이면 다른 버전(MST)을 확인하세요",
                "law_service/eflaw_service를 jo 없이 호출하면 전체 조문 목록을 확인할 수 있습니다 (응답이 클 수 있음)",
                "Prefer the plain article number (568, '35의5'); if you use the 6-digit code it is 4-digit article + 2-digit branch (056800 = 제568조). The article may not exist in this law/version",
            ],
            request_id=response.get("request_id"),
            jo=jo_code,
            law_name=law_name,
        )

    def _attach_article_struct(result: dict, response_type: str, jo_code, hang_c=None, ho_c=None,
                               mok_c=None, mst=None, ef_yd=None, law_target=False) -> dict:
        """Additive (#64): statement / article / deleted_units / source_url for an article response,
        plus (#93) `law` {law_name, law_id, mst, effective_date, text_effective_date, promulgation_date,
        promulgation_no} (mst is null unless the call used mst; identify an id-based call by promulgation_*)
        and `warnings` (only when ef_yd was passed and the unit returned is of another 조문시행일자).
        Never changes an existing field and never fails the call; skipped for errors, HTML,
        a page that does not hold the requested article and anything that does not parse as one article. Built from the final
        raw_content, so it reflects a locally narrowed 항/호/목 (#61); an XML body that stayed
        whole is narrowed in the parsed copy only."""
        if not jo_code or result.get("status") != "ok":
            return result
        try:
            unit_label = describe_unit(hang_c, ho_c, mok_c) if (hang_c or ho_c or mok_c) else None
            data = parse_body(result.get("raw_content", ""), response_type)
            if data is None:
                return result
            if unit_label and result.get("unit_filtered_locally") is False:
                state, new_raw, _lvl = select_article_unit(json.dumps(data, ensure_ascii=False), "JSON",
                                                           hang_c, ho_c, mok_c)
                if state == "filtered" and new_raw:
                    data = json.loads(new_raw)
            struct = build_article_struct(None, response_type, unit_label=unit_label, data=data,
                                          jo_code=jo_code, mst=mst, ef_yd=ef_yd, law_target=law_target)
        except Exception:
            logger.debug("article struct skipped", exc_info=True)
            return result
        if not struct:
            if data is not None and (result.get("truncated") or result.get("next_offset") is not None):
                note = ("statement/article not built: this size-limited view (sections/offset/max_chars) does not hold the "
                        "whole requested article; call without sections to get it (크기 제한 응답에는 요청 조문 전체가 없어 구조화 필드를 만들지 못했습니다)")
                return {**result, "notes": list(result.get("notes") or []) + [note]}
            return result
        merged = {**result, **struct}
        if struct.get("warnings") and result.get("warnings"):
            merged["warnings"] = list(result["warnings"]) + list(struct["warnings"])
        return merged

    def _check_article_present_suggest(response: dict, jo_code: Optional[str], response_type: str,
                                       probe, raw_jo=None) -> dict:
        """_check_article_present, plus: when a 6-digit jo decoded to a missing article,
        probe plausible alternative readings (probe(code) -> response) and add a hint for
        the ones that exist. Only runs on the error path; probe failures are ignored."""
        result = _check_article_present(response, jo_code, response_type)
        if result is response or not jo_code or result.get("status") != "error":
            return result
        # Only a bare 6-digit string can be a mistyped code; "제10조의10" etc. were read as written.
        if not re.fullmatch(r"[0-9]{6}", str(raw_jo).strip()):
            return result
        found = []
        for cand in jo_alternative_codes(jo_code):
            try:
                alt = probe(cand)
                if alt.get("status") == "ok" and response_has_article(alt.get("raw_content", ""), response_type):
                    found.append(cand)
            except Exception:
                continue
        if found:
            hints = list(result.get("hints") or [])
            for cand in found:
                art = str(int(cand[:4]))
                hints.insert(0, f'뜻한 조문이 {describe_jo(cand)}라면 jo="{cand}" 또는 jo="{art}"로 조회하세요. '
                                f'If you meant {describe_jo(cand)}, use jo="{cand}" or jo="{art}".')
            result = dict(result)
            result["hints"] = hints
            result["suggested_jo"] = found
        return result

    # ==================== MCP Resources: Law ID Cache ====================

    # In-memory cache: law_name -> {id, full_name, abbrev, type}
    _law_cache: dict[str, dict] = {}
    _law_cache_lock = threading.Lock()  # tool functions run in worker threads

    def _seed_cache() -> None:
        """Populate cache with frequently-referenced Korean laws."""
        # Verified against live law.go.kr API (2026-02-28)
        seed = [
            {"id": "001706", "full_name": "민법", "abbrev": None, "type": "법률"},
            {"id": "001692", "full_name": "형법", "abbrev": None, "type": "법률"},
            {"id": "001702", "full_name": "상법", "abbrev": None, "type": "법률"},
            {"id": "001444", "full_name": "대한민국헌법", "abbrev": "헌법", "type": "헌법"},
            {"id": "001700", "full_name": "민사소송법", "abbrev": None, "type": "법률"},
            {"id": "001671", "full_name": "형사소송법", "abbrev": None, "type": "법률"},
            {"id": "001218", "full_name": "행정소송법", "abbrev": None, "type": "법률"},
            {"id": "001362", "full_name": "행정절차법", "abbrev": None, "type": "법률"},
            {"id": "001586", "full_name": "국세기본법", "abbrev": None, "type": "법률"},
            {"id": "001565", "full_name": "소득세법", "abbrev": None, "type": "법률"},
            {"id": "001563", "full_name": "법인세법", "abbrev": None, "type": "법률"},
            {"id": "001872", "full_name": "근로기준법", "abbrev": None, "type": "법률"},
            {"id": "001823", "full_name": "건축법", "abbrev": None, "type": "법률"},
            {"id": "010513", "full_name": "자본시장과 금융투자업에 관한 법률", "abbrev": "자본시장법", "type": "법률"},
            {"id": "009294", "full_name": "국토의 계획 및 이용에 관한 법률", "abbrev": "국토계획법", "type": "법률"},
            {"id": "001638", "full_name": "도로교통법", "abbrev": None, "type": "법률"},
            {"id": "011357", "full_name": "개인정보 보호법", "abbrev": None, "type": "법률"},
            {"id": "001827", "full_name": "부동산 가격공시에 관한 법률", "abbrev": "부동산공시법", "type": "법률"},
            {"id": "009290", "full_name": "민사집행법", "abbrev": None, "type": "법률"},
            {"id": "001676", "full_name": "특정범죄 가중처벌 등에 관한 법률", "abbrev": "특정범죄가중법", "type": "법률"},
            # Family-law additions, verified LIVE via law_search 2026-12-12 (법령ID, 구분, 현행)
            {"id": "001206", "full_name": "가사소송법", "abbrev": None, "type": "법률"},
            {"id": "005694", "full_name": "가사소송규칙", "abbrev": None, "type": "대법원규칙"},
            {"id": "010444", "full_name": "가족관계의 등록 등에 관한 법률", "abbrev": "가족관계등록법", "type": "법률"},
            {"id": "001202", "full_name": "민사조정법", "abbrev": None, "type": "법률"},
            {"id": "012027", "full_name": "양육비 이행확보 및 지원에 관한 법률", "abbrev": None, "type": "법률"},
        ]
        with _law_cache_lock:
            for entry in seed:
                _law_cache[entry["full_name"]] = entry
                if entry["abbrev"]:
                    _law_cache[entry["abbrev"]] = entry

    _seed_cache()

    def _cache_law(full_name: str, law_id: str, abbrev: str | None, law_type: str) -> None:
        """Add a law to the cache (called after search results are ranked)."""
        if not full_name or not law_id:
            return
        if oc_contains_secret(full_name, law_id, abbrev, law_type):
            return  # shared by every caller (lexlink://laws/frequently-used): never learn an OC
        entry = {
            "id": str(law_id),
            "full_name": full_name,
            "abbrev": abbrev or None,
            "type": law_type,
        }
        with _law_cache_lock:
            _law_cache[full_name] = entry
            if entry["abbrev"]:
                _law_cache[entry["abbrev"]] = entry

    @server.resource(
        "lexlink://laws/frequently-used",
        name="frequently-used-laws",
        description="Cached mapping of frequently-used Korean law names to their stable 법령ID codes. Use these IDs directly with eflaw_service, law_service, etc. to skip the search step.",
        mime_type="application/json",
    )
    def get_frequently_used_laws() -> str:
        """Return deduplicated list of all cached law entries as JSON."""
        import json
        # Deduplicate by id (abbrev keys point to same entry)
        seen_ids: set[str] = set()
        unique: list[dict] = []
        for entry in list(_law_cache.values()):  # snapshot: worker threads may add entries meanwhile
            if entry["id"] not in seen_ids:
                seen_ids.add(entry["id"])
                unique.append(entry)
        return json.dumps(unique, ensure_ascii=False, indent=2)

    @server.resource(
        "lexlink://law/{name}",
        name="law-code-lookup",
        description="Look up a specific Korean law's stable 법령ID by name (Korean). Replace {name} with the plain name, no braces (e.g. lexlink://law/자통법). Returns the law's ID, full name, abbreviation, and type. If not found, use eflaw_search or law_search tool instead.",
        mime_type="application/json",
    )
    def get_law_by_name(name: str) -> str:
        """Look up a law by name or abbreviation.

        Resolution order:
          1. The template value arrives percent-decoded (mcp 2.x decodes it once; decoding
             it again here would turn a literal "%41" into "A")
          2. Frequently-used cache (full names + abbreviations, plus names learned
             from eflaw_search/law_search results)
          3. resolver.py seed/learned aliases (자통법 → 자본시장과 금융투자업에 관한 법률)
          4. Live law_search lookup (1 upstream call) when OC is configured
        """
        import json
        name = (name or "").strip()
        if not name:
            return json.dumps(
                {"error": "invalid_name", "message": "Law name is empty. Use lexlink://law/{한글 법령명 또는 약칭}."},
                ensure_ascii=False,
            )

        def _found(entry: dict, resolved_from: Optional[str] = None) -> str:
            out = dict(entry)
            out["query"] = name
            if resolved_from and resolved_from != name:
                out["resolved_from"] = resolved_from
            return json.dumps(out, ensure_ascii=False, indent=2)

        # 2) direct cache hit (full name or abbreviation)
        if entry := _law_cache.get(name):
            return _found(entry)

        # 3) alias resolution (seed + learned) → cache / learned IDs
        resolver = get_resolver()
        resolved = resolver.resolve(name)
        if resolved != name and (entry := _law_cache.get(resolved)):
            return _found(entry, resolved_from=resolved)
        for candidate in dict.fromkeys((resolved, name)):
            if law_id := resolver.get_law_id(candidate):
                _cache_law(candidate, law_id, None, "")
                return _found(_law_cache[candidate], resolved_from=resolved)

        # 4) live lookup via law_search (공포일 기준 현행법령 목록), exact-name match only
        lookup_error: Optional[str] = None
        try:
            resolved_oc = resolve_oc(override_oc=None)
            snake_params = {
                "oc": resolved_oc, "target": "law", "type": "JSON",
                "query": resolved, "display": 20, "page": 1,
            }
            result = run_search(
                get_client=_get_client, target="law", query=resolved,
                snake_params=snake_params, response_type="JSON", display=20,
                ranking_field="법령명한글", list_type="law",
                over_fetch_key="numOfRows", over_fetch=False,
            )
            if result.get("status") == "ok":
                data = result.get("ranked_data")
                if data is None and result.get("raw_content"):
                    try:
                        parsed = json.loads(result["raw_content"])
                        data = list(parsed.values())[0] if parsed else None
                    except (ValueError, IndexError):
                        data = None
                laws = extract_law_list(data) if isinstance(data, dict) else []
                wanted = {resolved.replace(" ", ""), name.replace(" ", "")}
                for law in laws:
                    full = (law.get("법령명한글") or "").strip()
                    abbrev = (law.get("법령약칭명") or "").strip()
                    if full.replace(" ", "") in wanted or (abbrev and abbrev.replace(" ", "") in wanted):
                        _cache_law(full, law.get("법령ID", ""), abbrev or None, law.get("법령구분명", ""))
                        if full in _law_cache:
                            return _found(_law_cache[full], resolved_from=resolved)
            else:
                lookup_error = result.get("message") or result.get("error_code")
        except Exception as e:  # OC missing, network error, ... → fall through to not_found
            lookup_error = str(e)
            # the law name is caller-supplied (query text): not logged
            logger.info(f"Resource lookup fell back to not_found: {type(e).__name__}")

        payload = {
            "error": "not_found",
            "query": name,
            "message": f"'{name}' not found in cache, aliases, or law_search exact-name match. "
                       "Use eflaw_search or law_search tool with a broader query.",
        }
        if resolved != name:
            payload["resolved_as"] = resolved
        if lookup_error:
            payload["lookup_error"] = lookup_error
        return json.dumps(payload, ensure_ascii=False, indent=2)

    # ==================== TOOL 1: eflaw_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def eflaw_search(
        query: str,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        sort: Optional[str] = None,
        ef_yd: Annotated[Optional[str], Field(description="시행일자(YYYYMMDD) 범위 필터 'YYYYMMDD~YYYYMMDD'. 시행일자가 이 범위에 드는 법령 행만 나열한다 (단일 날짜는 거부). '그 날 시행 중인 법령'이 아니다 → 기준일 시점 조회는 law_as_of. Range filter on 시행일자, NOT 'in force on D'.")] = None,
        org: Optional[str] = None,
        knd: Optional[str] = None,
        nw: Annotated[Optional[str], Field(description="상태 필터(쉼표 구분): 1=연혁(과거), 2=시행예정, 3=현행. 예: '1,2,3'. 생략하면 nw를 보내지 않아 연혁·시행예정·현행이 섞여 온다(2026-12-13 실측). Version status filter; omitted = not sent, rows of every status; '3' = 현행 only.")] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search laws listed by 시행일 (시행일 기준 법령 목록 검색). ef_yd is a 시행일 RANGE filter (YYYYMMDD~YYYYMMDD), NOT "in force on D": for the law/article text as of a date D use law_as_of.

        Without nw every status comes back mixed (measured 2026-12-13: "근로기준법" 150 rows, the first 100 were
        94 연혁, 3 시행예정, 3 현행); pass nw="3" for 현행 only, nw="2" for 시행예정, nw="1" for 연혁.

        Which tool: law_* = 공포일 기준 (id = current text, mst = that revision); eflaw_* = 시행일 기준
        (mst + ef_yd = one revision; eflaw_search can list 시행예정/연혁). *_search finds 법령ID/MST,
        *_josub returns one 조·항·호·목, *_service the law (or one 조 with jo). Text in force on a date: law_as_of.

        Args:
            query: Law name or keyword, e.g. "근로기준법"; abbreviations ("근기법") are resolved
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"|"efasc"|"efdes"
            ef_yd: RANGE FILTER on each law row's 시행일자 (YYYYMMDD~YYYYMMDD, e.g., "20240101~20241231");
                a single date is rejected. Lists laws whose enforcement date falls inside the range; it is NOT
                "the version in force on a day" (for that use law_as_of). Rows of every status unless nw is given.
            org: Ministry/department code filter
            knd: Law type filter
            nw: Status filter, comma separated: 1=연혁, 2=시행예정, 3=현행 (e.g. "3"); omitted = not sent, every status

        Returns:
            Search results with law list or error

        Examples:
            Search for "자동차관리법":
            >>> eflaw_search(query="자동차관리법", display=10, type="JSON")

            Search with date range:
            >>> eflaw_search(
            ...     query="자동차",
            ...     ef_yd="20240101~20241231",
            ...     type="JSON"
            ... )
        """
        query = require_text(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        if ef_yd:
            ef_yd = validate_date_range(ef_yd, "ef_yd")
        if nw is not None and nw != "" and not re.fullmatch(r"[123](,[123])*", str(nw).replace(" ", "")):
            raise ValueError("nw must be a comma separated subset of 1,2,3 (1=연혁, 2=시행예정, 3=현행), e.g. '1,2,3'")
        snake_params = {
            "oc": resolved_oc, "target": "eflaw", "type": type,
            "query": query, "display": display, "page": page,
        }
        if nw: snake_params["nw"] = str(nw).replace(" ", "")
        if sort: snake_params["sort"] = sort
        if ef_yd: snake_params["ef_yd"] = ef_yd
        if org: snake_params["org"] = org
        if knd: snake_params["knd"] = knd

        def cache_top_results(ranked_laws):
            for law in ranked_laws[:3]:
                _cache_law(
                    full_name=law.get("법령명한글", ""),
                    law_id=law.get("법령ID", ""),
                    abbrev=law.get("법령약칭명") or None,
                    law_type=law.get("법령구분명", ""),
                )

        return run_search(
            get_client=_get_client, target="eflaw", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="법령명한글", list_type="law",
            over_fetch_key="numOfRows", post_rank_hook=cache_top_results,
        )

    # ==================== TOOL 2: law_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def law_search(
        query: str,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        sort: Optional[str] = None,
        date: Optional[int] = None,
        org: Optional[str] = None,
        knd: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find a current law by name and get its 법령ID and MST (공포일 기준 현행법령 검색).

        Which tool: law_* = 공포일 기준 (id = current text, mst = that revision); eflaw_* = 시행일 기준
        (mst + ef_yd = one revision; eflaw_search can list 시행예정/연혁). *_search finds 법령ID/MST,
        *_josub returns one 조·항·호·목, *_service the law (or one 조 with jo). Text in force on a date: law_as_of.

        Args:
            query: Law name or keyword, e.g. "민법", "근로기준법"; abbreviations ("자본시장법") are resolved
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            sort: Sort order
            date: Announcement date (YYYYMMDD)
            org: Ministry/department code filter
            knd: Law type filter

        Returns:
            Search results with law list or error
        """
        query = require_text(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "law", "type": type,
            "query": query, "display": display, "page": page,
        }
        if sort: snake_params["sort"] = sort
        if date: snake_params["date"] = date
        if org: snake_params["org"] = org
        if knd: snake_params["knd"] = knd

        def cache_top_results(ranked_laws):
            for law in ranked_laws[:3]:
                _cache_law(
                    full_name=law.get("법령명한글", ""),
                    law_id=law.get("법령ID", ""),
                    abbrev=law.get("법령약칭명") or None,
                    law_type=law.get("법령구분명", ""),
                )

        return run_search(
            get_client=_get_client, target="law", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="법령명한글", list_type="law",
            over_fetch_key="numOfRows", post_rank_hook=cache_top_results,
        )

    # ==================== TOOL 3: eflaw_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def eflaw_service(
        id: Annotated[Optional[Union[str, int]], Field(description="법령ID. id만 주면 항상 '현재' 시행본이며 시행일을 고를 수 없다. 특정 날짜 시점 본문은 law_as_of 사용. Law ID: returns the CURRENT revision only.")] = None,
        mst: Annotated[Optional[Union[str, int]], Field(description="법령일련번호(MST; eflaw_search / law_amendment_summary / law_as_of 결과의 mst). 특정 개정본을 지정한다. Revision serial number.")] = None,
        ef_yd: Annotated[Optional[Union[str, int]], Field(description="시행일자 YYYYMMDD. 사건일/기준일이 아니다. 반드시 mst와 함께 쓰고 그 MST 자신의 시행일자 중 하나와 정확히 일치해야 한다(불일치 시 오류). id와 함께 주면 upstream이 무시하거나 빈 응답을 주므로 이 도구는 VALIDATION_ERROR를 돌려준다. 'D일 당시 본문'은 law_as_of(law_name, as_of=D). NOT the incident date; must equal the MST's own 시행일.")] = None,
        jo: Optional[Union[str, int]] = None,
        sections: Optional[str] = None,
        offset: Optional[int] = None,
        max_chars: Optional[int] = None,
        chr_cls_cd: Optional[str] = None,
        lm: Optional[str] = None,
        oc: Optional[str] = None,
        include_raw: Annotated[bool, Field(description="true: also return `raw_content` (the upstream body as an escaped string), on top of the answer (previous response plus the added fields; not byte-identical). Default false: an article answer leaves it out because its text, 항/호/목, 조문참고자료(`article.reference_notes`, incl. 헌재 고지), 편·장·절 context (`article.context`), revision annotation and 기본정보 essentials are in the structured fields; only the full 기본정보 and any field the structured view does not carry are raw-only (if an unmapped field is present raw_content is kept). Whole-law/TOC/paged views always carry it. (기본 제외, 필요하면 true)")] = False,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve ONE revision's law text (시행일 기준 법령 본문 조회). ef_yd must be that mst's own 시행일, NOT the incident date; for the text in force on a date D use law_as_of.

        Returns the revision identified by mst + ef_yd (id alone = the current revision).

        Which tool: law_* = 공포일 기준 (id = current text, mst = that revision); eflaw_* = 시행일 기준
        (mst + ef_yd = one revision; eflaw_search can list 시행예정/연혁). *_search finds 법령ID/MST,
        *_josub returns one 조·항·호·목, *_service the law (or one 조 with jo). Text in force on a date: law_as_of.

        **For one article ("제174조") ALWAYS pass `jo`**: a whole law can exceed 1MB (자본시장법 has 400+ articles).

        Args:
            id: Law ID (either id, mst or lm is required)
            mst: Law serial number (MST/lsi_seq)
            ef_yd: 시행일자 (YYYYMMDD) that SELECTS one revision of the given MST; it must equal one of that
                MST's own 시행일자 (see law_as_of / law_amendment_summary), otherwise upstream returns an error
                page. It is NOT "in force on this date": an incident date here gives an error or the wrong
                revision. For "as of date D" use law_as_of. Accepts int or str.
            lm: Law name (alternative to id/mst)
            jo: **REQUIRED for specific articles.** Article number, written as is: 568, "568", "35의5",
                "제35조의5" or "35-5". The 6-digit code is also accepted (4-digit article + 2-digit branch,
                e.g. "056800" = 제568조, "003505" = 제35조의5) but is error-prone; prefer the plain number.
                Examples: 174 (제174조), "15의2" (제15조의2), "제568조" (제568조)
                If the article does not exist, a structured ARTICLE_NOT_FOUND error is returned.
            chr_cls_cd: Language code - "010202" (Korean, default) or "010201" (Original)
            sections: "brief" or "full" (other values, including "summary", are rejected). Omitted = automatic by size:
                when jo is given, the article exactly as before; without jo, a law whose article text
                (all 조문단위) is 20,000 characters or less comes back whole, a longer one comes back as
                기본정보 + a table of contents (`lexlink_toc`: 조문번호, 조문가지번호, 조문제목, 조문여부; chapter
                headings included) with a `notice`, the same notice repeated inside raw_content as
                `lexlink_notice`, and no article bodies. "brief" forces that view (with jo: the TOC plus the
                requested article). "full" without offset/max_chars returns everything exactly as the upstream sent it.
            offset: Paging start (non-negative int; units are 조문단위 index with sections="full", TOC entry index
                with "brief"). Response `next_offset` is the value for the next call; absent on the last page.
            max_chars: Page size in characters (Unicode code points), 1000..24000, default 20000 when paging.
                A page holds whole 조문단위 that fit (at least one). All size fields (`full_chars`,
                `full_body_chars`) and limits count characters, not bytes.
            include_raw: Default false: an article answer (jo given, `article` present) does not carry `raw_content`;
                its text, 항/호/목, `article.reference_notes` (조문참고자료, incl. 헌재 위헌·헌법불합치 notices),
                `article.context` (편·장·절 headings), `article.revision`, `deleted_units`, `source_url` and `law`
                are in the structured fields. Raw-only: the full 기본정보 and any upstream field the structured view
                does not carry (then raw_content is kept). true adds `raw_content` to that answer, i.e. the previous
                response plus the added fields (`article.reference_notes/context/revision`, `law.ministry/
                amendment_type/law_kind`, the 조문참고자료 flag at the end of `statement`); it is not byte-identical
                to the old one, and under SLIM_RESPONSE its size budget is the larger one (more answers get cut).
                Whole-law, TOC and paged answers keep `raw_content` either way. (기본 제외, true면 raw_content 추가)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Full law content or specific article content

        Examples:
            Retrieve specific article (RECOMMENDED):
            >>> eflaw_service(mst="279823", jo="174", type="XML")  # 자본시장법 제174조 (6-digit "017400" also accepted)

            Retrieve full law (WARNING: large response for some laws):
            >>> eflaw_service(id="1747", type="XML")

            Page through a long law (units are characters, 조문단위 are never split):
            >>> eflaw_service(mst="279823", sections="full", max_chars=20000)   # first page, see next_offset
            >>> eflaw_service(mst="279823", sections="full", offset=57, max_chars=20000)
        """
        (id, mst, jo) = stringify_id(id, mst, jo)
        resolved_oc = resolve_oc(override_oc=oc)
        if not id and not mst and not lm:
            raise ValueError("One of 'id', 'mst' or 'lm' parameter is required")
        if mst and not id and not ef_yd:
            # Upstream answers MST-only eflaw requests with the misleading
            # "미신청" page; ef_yd is what it actually needs.
            raise ValueError(
                "'ef_yd' (effective date, YYYYMMDD) is required when using 'mst' without 'id'. "
                "Take it from eflaw_search (시행일자) or pass 'id' instead."
            )
        if ef_yd and not mst and not lm:
            raise ToolValidationError(
                "ef_yd는 mst와 함께만 유효합니다. id와 함께 주면 upstream이 ef_yd를 무시하거나 빈 응답을 돌려줍니다.",
                hints=["특정 날짜(D) 시점의 본문/조문은 law_as_of(law_name, as_of=D, article=...)를 사용하세요.",
                       "특정 개정본은 mst와 그 MST 자신의 시행일자를 ef_yd로 함께 지정하세요 (law_amendment_summary / law_as_of 결과)."],
            )
        if id and mst and ef_yd:
            id = None  # with ID present upstream ignores MST/efYd (returns {} or the current text)
        sections, offset, max_chars = guards.validate_size_args(sections, offset, max_chars, type, "law")
        raw_jo = jo
        jo = _normalize_jo_arg(jo)
        snake_params = {"oc": resolved_oc, "target": "eflaw", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        if lm: snake_params["lm"] = lm
        if ef_yd: snake_params["ef_yd"] = ef_yd
        if jo: snake_params["jo"] = jo
        if chr_cls_cd: snake_params["chr_cls_cd"] = chr_cls_cd
        response = run_service(get_client=_get_client, target="eflaw",
                               snake_params=snake_params, response_type=type,
                               sections=sections, size_mode="law", offset=offset, max_chars=max_chars,
                               has_jo=bool(jo), slim_finish=lambda r: _attach_article_struct(
                                   r, type, jo, mst=(None if id else mst), ef_yd=ef_yd))
        result = _check_article_present_suggest(
            response, jo, type, raw_jo=raw_jo, probe=
            lambda c: run_service(get_client=_get_client, target=snake_params["target"],
                                  snake_params={**snake_params, "jo": c}, response_type=type))
        return _attach_article_struct(result, type, jo, mst=(None if id else mst), ef_yd=ef_yd)

    # ==================== TOOL 4: law_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def law_service(
        id: Annotated[Optional[Union[str, int]], Field(description="법령ID. id만 주면 항상 '현재' 시행본이며 시행일을 고를 수 없다. 특정 날짜 시점 본문은 law_as_of 사용. Law ID: returns the CURRENT revision only.")] = None,
        mst: Annotated[Optional[Union[str, int]], Field(description="법령일련번호(MST; eflaw_search / law_amendment_summary / law_as_of 결과의 mst). 특정 개정본을 지정한다. Revision serial number.")] = None,
        lm: Annotated[Optional[str], Field(description="법령명 보조 파라미터(거의 불필요). Law-name helper; not a date selector.")] = None,
        ld: Annotated[Optional[int], Field(description="공포일자 YYYYMMDD(ln과 함께). 날짜 시점 선택용이 아니며 id와 함께 쓰면 upstream이 무시한다(현재본 반환). 'D일 당시 본문'은 law_as_of. NOT an as-of-date selector.")] = None,
        ln: Annotated[Optional[int], Field(description="공포번호(ld와 함께). 날짜 시점 선택용이 아님. Announcement number, not a date selector.")] = None,
        jo: Optional[Union[str, int]] = None,
        sections: Optional[str] = None,
        offset: Optional[int] = None,
        max_chars: Optional[int] = None,
        lang: Optional[str] = None,
        oc: Optional[str] = None,
        include_raw: Annotated[bool, Field(description="true: also return `raw_content` (the upstream body as an escaped string), on top of the answer (previous response plus the added fields; not byte-identical). Default false: an article answer leaves it out because its text, 항/호/목, 조문참고자료(`article.reference_notes`, incl. 헌재 고지), 편·장·절 context (`article.context`), revision annotation and 기본정보 essentials are in the structured fields; only the full 기본정보 and any field the structured view does not carry are raw-only (if an unmapped field is present raw_content is kept). Whole-law/TOC/paged views always carry it. (기본 제외, 필요하면 true)")] = False,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve full law text (공포일 기준 법령 본문 조회): id = current revision, mst = that revision. It cannot select by date; for the law/article in force on a date D use law_as_of.

        Which tool: law_* = 공포일 기준 (id = current text, mst = that revision); eflaw_* = 시행일 기준
        (mst + ef_yd = one revision; eflaw_search can list 시행예정/연혁). *_search finds 법령ID/MST,
        *_josub returns one 조·항·호·목, *_service the law (or one 조 with jo). Text in force on a date: law_as_of.

        **For one article ("제174조") ALWAYS pass `jo`**: a whole law can exceed 1MB (자본시장법 has 400+ articles).

        Args:
            id: Law ID (either id or mst is required)
            mst: Law serial number (MST)
            lm: Law modification parameter
            ld: Law date parameter (YYYYMMDD)
            ln: Law number parameter
            jo: **REQUIRED for specific articles.** Article number, written as is: 568, "568", "35의5",
                "제35조의5" or "35-5". The 6-digit code is also accepted (4-digit article + 2-digit branch,
                e.g. "056800" = 제568조, "003505" = 제35조의5) but is error-prone; prefer the plain number.
                Examples: 174 (제174조), "15의2" (제15조의2), "제568조" (제568조)
                If the article does not exist, a structured ARTICLE_NOT_FOUND error is returned.
            lang: Language - "KO" (Korean) or "ORI" (Original)
            sections: "brief" or "full" (other values, including "summary", are rejected). Omitted = automatic by size:
                when jo is given, the article exactly as before; without jo, a law whose article text
                (all 조문단위) is 20,000 characters or less comes back whole, a longer one comes back as
                기본정보 + a table of contents (`lexlink_toc`: 조문번호, 조문가지번호, 조문제목, 조문여부; chapter
                headings included) with a `notice`, the same notice repeated inside raw_content as
                `lexlink_notice`, and no article bodies. "brief" forces that view (with jo: the TOC plus the
                requested article). "full" without offset/max_chars returns everything exactly as the upstream sent it.
            offset: Paging start (non-negative int; units are 조문단위 index with sections="full", TOC entry index
                with "brief"). Response `next_offset` is the value for the next call; absent on the last page.
            max_chars: Page size in characters (Unicode code points), 1000..24000, default 20000 when paging.
                A page holds whole 조문단위 that fit (at least one). All size fields (`full_chars`,
                `full_body_chars`) and limits count characters, not bytes.
            include_raw: Default false: an article answer (jo given, `article` present) does not carry `raw_content`;
                its text, 항/호/목, `article.reference_notes` (조문참고자료, incl. 헌재 위헌·헌법불합치 notices),
                `article.context` (편·장·절 headings), `article.revision`, `deleted_units`, `source_url` and `law`
                are in the structured fields. Raw-only: the full 기본정보 and any upstream field the structured view
                does not carry (then raw_content is kept). true adds `raw_content` to that answer, i.e. the previous
                response plus the added fields (`article.reference_notes/context/revision`, `law.ministry/
                amendment_type/law_kind`, the 조문참고자료 flag at the end of `statement`); it is not byte-identical
                to the old one, and under SLIM_RESPONSE its size budget is the larger one (more answers get cut).
                Whole-law, TOC and paged answers keep `raw_content` either way. (기본 제외, true면 raw_content 추가)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Full law content or specific article content

        Examples:
            Retrieve specific article (RECOMMENDED):
            >>> law_service(mst="279823", jo="174", type="XML")  # 자본시장법 제174조 (6-digit "017400" also accepted)

            Retrieve full law (WARNING: large response for some laws):
            >>> law_service(id="009682", type="XML")

            Page through a long law (units are characters, 조문단위 are never split):
            >>> law_service(mst="279823", sections="full", max_chars=20000)   # first page, see next_offset
            >>> law_service(mst="279823", sections="full", offset=57, max_chars=20000)
        """
        (id, mst, jo) = stringify_id(id, mst, jo)
        resolved_oc = resolve_oc(override_oc=oc)
        if not id and not mst and not lm:
            raise ValueError("One of 'id', 'mst' or 'lm' parameter is required")
        sections, offset, max_chars = guards.validate_size_args(sections, offset, max_chars, type, "law")
        raw_jo = jo
        jo = _normalize_jo_arg(jo)
        snake_params = {"oc": resolved_oc, "target": "law", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        if lm: snake_params["lm"] = lm
        if ld: snake_params["ld"] = ld
        if ln: snake_params["ln"] = ln
        if jo: snake_params["jo"] = jo
        if lang: snake_params["lang"] = lang
        response = run_service(get_client=_get_client, target="law",
                               snake_params=snake_params, response_type=type,
                               sections=sections, size_mode="law", offset=offset, max_chars=max_chars,
                               has_jo=bool(jo), slim_finish=lambda r: _attach_article_struct(
                                   r, type, jo, mst=(None if id else mst), law_target=True))
        result = _check_article_present_suggest(
            response, jo, type, raw_jo=raw_jo, probe=
            lambda c: run_service(get_client=_get_client, target=snake_params["target"],
                                  snake_params={**snake_params, "jo": c}, response_type=type))
        return _attach_article_struct(result, type, jo, mst=(None if id else mst), law_target=True)

    # ==================== TOOL 5: eflaw_josub ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def eflaw_josub(
        id: Annotated[Optional[Union[str, int]], Field(description="법령ID. id만 주면 항상 '현재' 시행본이며 시행일을 고를 수 없다. 특정 날짜 시점 본문은 law_as_of 사용. Law ID: returns the CURRENT revision only.")] = None,
        mst: Annotated[Optional[Union[str, int]], Field(description="법령일련번호(MST; eflaw_search / law_amendment_summary / law_as_of 결과의 mst). 특정 개정본을 지정한다. Revision serial number.")] = None,
        ef_yd: Annotated[Optional[Union[str, int]], Field(description="시행일자 YYYYMMDD. 사건일/기준일이 아니다. 반드시 mst와 함께 쓰고 그 MST 자신의 시행일자 중 하나와 정확히 일치해야 한다(불일치 시 오류). id와 함께 주면 upstream이 무시하거나 빈 응답을 주므로 이 도구는 VALIDATION_ERROR를 돌려준다. 'D일 당시 본문'은 law_as_of(law_name, as_of=D). NOT the incident date; must equal the MST's own 시행일.")] = None,
        jo: Optional[Union[str, int]] = None,
        hang: Optional[Union[str, int]] = None,
        ho: Optional[Union[str, int]] = None,
        mok: Optional[str] = None,
        oc: Optional[str] = None,
        include_raw: Annotated[bool, Field(description="true: also return `raw_content` (the upstream body as an escaped string), on top of the answer (previous response plus the added fields; not byte-identical). Default false: an article answer leaves it out because its text, 항/호/목, 조문참고자료(`article.reference_notes`, incl. 헌재 고지), 편·장·절 context (`article.context`), revision annotation and 기본정보 essentials are in the structured fields; only the full 기본정보 and any field the structured view does not carry are raw-only (if an unmapped field is present raw_content is kept). Whole-law/TOC/paged views always carry it. (기본 제외, 필요하면 true)")] = False,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Query one article/paragraph of ONE revision (시행일 기준 조·항·호·목 조회). ef_yd must be that mst's own 시행일, NOT the incident date; for the article in force on a date D use law_as_of.

        Returns only the requested article/paragraph (best for "제174조", "제3조 제1항"), not the whole law.

        Which tool: law_* = 공포일 기준 (id = current text, mst = that revision); eflaw_* = 시행일 기준
        (mst + ef_yd = one revision; eflaw_search can list 시행예정/연혁). *_search finds 법령ID/MST,
        *_josub returns one 조·항·호·목, *_service the law (or one 조 with jo). Text in force on a date: law_as_of.

        Args:
            id: Law ID (either id or mst is required)
            mst: Law serial number (MST)
            ef_yd: 시행일자 (YYYYMMDD) that SELECTS one revision of the given MST; it must equal one of that
                MST's own 시행일자 (see law_as_of / law_amendment_summary), otherwise upstream returns an error
                page. It is NOT "in force on this date": an incident date here gives an error or the wrong
                revision. For "as of date D" use law_as_of. Accepts int or str.
            jo: Article number, written as is: 568, "568", "35의5", "제35조의5" or "35-5". The 6-digit code
                is also accepted (4-digit article + 2-digit branch, e.g. "056800" = 제568조) but is
                error-prone; prefer the plain number.
                Examples: 174 (제174조), "15의2" (제15조의2), "제568조" (제568조)
                If the article does not exist, a structured ARTICLE_NOT_FOUND error is returned.
            hang: Paragraph number, written as is: 2, "2", "제2항", "②". The 6-digit code ("000200" = 제2항)
                is also accepted. Needs jo.
            ho: Item number, written as is: 6, "6", "제6호", "2의2" / "제2호의2" (branch item). The 6-digit code
                ("000600" = 제6호, "000202" = 제2호의2) is also accepted. If the article has numbered 항,
                pass hang as well. Needs jo.
            mok: Sub-item letter: "가", "가목", "가." (needs ho, and hang when the article has numbered 항).
            A hang/ho/mok that does not exist is NOT returned as the whole article: the tool answers
            ARTICLE_NOT_FOUND with a `unit` field naming it (law.go.kr itself ignores it silently).
            include_raw: Default false: an article answer (jo given, `article` present) does not carry `raw_content`;
                its text, 항/호/목, `article.reference_notes` (조문참고자료, incl. 헌재 위헌·헌법불합치 notices),
                `article.context` (편·장·절 headings), `article.revision`, `deleted_units`, `source_url` and `law`
                are in the structured fields. Raw-only: the full 기본정보 and any upstream field the structured view
                does not carry (then raw_content is kept). true adds `raw_content` to that answer, i.e. the previous
                response plus the added fields (`article.reference_notes/context/revision`, `law.ministry/
                amendment_type/law_kind`, the 조문참고자료 flag at the end of `statement`); it is not byte-identical
                to the old one, and under SLIM_RESPONSE its size budget is the larger one (more answers get cut).
                Whole-law, TOC and paged answers keep `raw_content` either way. (기본 제외, true면 raw_content 추가)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Specific law section content

        Examples:
            Query 자본시장법 제174조:
            >>> eflaw_josub(mst="279823", jo="174", type="XML")  # "017400" also accepted

            Query 건축법 제3조 제1항:
            >>> eflaw_josub(mst="276925", jo=3, hang=1, type="XML")  # "000300"/"000100" also accepted
        """
        (id, mst, jo) = stringify_id(id, mst, jo)
        resolved_oc = resolve_oc(override_oc=oc)
        if not id and not mst:
            raise ValueError("Either 'id' or 'mst' parameter is required")
        if ef_yd and not mst:
            raise ToolValidationError(
                "ef_yd는 mst와 함께만 유효합니다. id와 함께 주면 upstream이 ef_yd를 무시하거나 빈 응답을 돌려줍니다.",
                hints=["특정 날짜(D) 시점의 본문/조문은 law_as_of(law_name, as_of=D, article=...)를 사용하세요.",
                       "특정 개정본은 mst와 그 MST 자신의 시행일자를 ef_yd로 함께 지정하세요 (law_amendment_summary / law_as_of 결과)."],
            )
        if id and mst and ef_yd:
            id = None  # with ID present upstream ignores MST/efYd (returns {} or the current text)
        raw_jo = jo
        jo = _normalize_jo_arg(jo)
        hang, ho, mok = _normalize_unit_args(jo, hang, ho, mok)
        snake_params = {"oc": resolved_oc, "target": "eflawjosub", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        if ef_yd: snake_params["ef_yd"] = ef_yd
        if jo: snake_params["jo"] = jo
        if hang: snake_params["hang"] = hang
        if ho: snake_params["ho"] = ho
        if mok: snake_params["mok"] = mok
        response = run_service(get_client=_get_client, target="eflawjosub",
                               snake_params=snake_params, response_type=type)
        result = _check_article_present_suggest(
            response, jo, type, raw_jo=raw_jo, probe=
            lambda c: run_service(get_client=_get_client, target=snake_params["target"],
                                  snake_params={**snake_params, "jo": c}, response_type=type))
        result = _check_unit_present(result, jo, hang, ho, mok, type, refetch=lambda: run_service(
            get_client=_get_client, target=snake_params["target"],
            snake_params={k: v for k, v in snake_params.items() if k not in ("hang", "ho", "mok")},
            response_type=type))
        return _attach_article_struct(result, type, jo, hang, ho, mok, mst=(None if id else mst), ef_yd=ef_yd)

    # ==================== TOOL 6: law_josub ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def law_josub(
        id: Annotated[Optional[Union[str, int]], Field(description="법령ID. id만 주면 항상 '현재' 시행본이며 시행일을 고를 수 없다. 특정 날짜 시점 본문은 law_as_of 사용. Law ID: returns the CURRENT revision only.")] = None,
        mst: Annotated[Optional[Union[str, int]], Field(description="법령일련번호(MST; eflaw_search / law_amendment_summary / law_as_of 결과의 mst). 특정 개정본을 지정한다. Revision serial number.")] = None,
        jo: Optional[Union[str, int]] = None,
        hang: Optional[Union[str, int]] = None,
        ho: Optional[Union[str, int]] = None,
        mok: Optional[str] = None,
        oc: Optional[str] = None,
        include_raw: Annotated[bool, Field(description="true: also return `raw_content` (the upstream body as an escaped string), on top of the answer (previous response plus the added fields; not byte-identical). Default false: an article answer leaves it out because its text, 항/호/목, 조문참고자료(`article.reference_notes`, incl. 헌재 고지), 편·장·절 context (`article.context`), revision annotation and 기본정보 essentials are in the structured fields; only the full 기본정보 and any field the structured view does not carry are raw-only (if an unmapped field is present raw_content is kept). Whole-law/TOC/paged views always carry it. (기본 제외, 필요하면 true)")] = False,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Query one article/paragraph (공포일 기준 조·항·호·목 조회): id = current revision, mst = that revision. It cannot select by date; for the article in force on a date D use law_as_of.

        Returns only the requested article/paragraph (best for "제174조", "제3조 제1항"), not the whole law.

        Which tool: law_* = 공포일 기준 (id = current text, mst = that revision); eflaw_* = 시행일 기준
        (mst + ef_yd = one revision; eflaw_search can list 시행예정/연혁). *_search finds 법령ID/MST,
        *_josub returns one 조·항·호·목, *_service the law (or one 조 with jo). Text in force on a date: law_as_of.

        Args:
            id: Law ID (either id or mst is required)
            mst: Law serial number (MST)
            jo: Article number, written as is: 568, "568", "35의5", "제35조의5" or "35-5". The 6-digit code
                is also accepted (4-digit article + 2-digit branch, e.g. "056800" = 제568조) but is
                error-prone; prefer the plain number.
                Examples: 174 (제174조), "15의2" (제15조의2), "제568조" (제568조)
                If the article does not exist, a structured ARTICLE_NOT_FOUND error is returned.
            hang: Paragraph number, written as is: 2, "2", "제2항", "②". The 6-digit code ("000200" = 제2항)
                is also accepted. Needs jo.
            ho: Item number, written as is: 6, "6", "제6호", "2의2" / "제2호의2" (branch item). The 6-digit code
                ("000600" = 제6호, "000202" = 제2호의2) is also accepted. If the article has numbered 항,
                pass hang as well. Needs jo.
            mok: Sub-item letter: "가", "가목", "가." (needs ho, and hang when the article has numbered 항).
            A hang/ho/mok that does not exist is NOT returned as the whole article: the tool answers
            ARTICLE_NOT_FOUND with a `unit` field naming it (law.go.kr itself ignores it silently).
            include_raw: Default false: an article answer (jo given, `article` present) does not carry `raw_content`;
                its text, 항/호/목, `article.reference_notes` (조문참고자료, incl. 헌재 위헌·헌법불합치 notices),
                `article.context` (편·장·절 headings), `article.revision`, `deleted_units`, `source_url` and `law`
                are in the structured fields. Raw-only: the full 기본정보 and any upstream field the structured view
                does not carry (then raw_content is kept). true adds `raw_content` to that answer, i.e. the previous
                response plus the added fields (`article.reference_notes/context/revision`, `law.ministry/
                amendment_type/law_kind`, the 조문참고자료 flag at the end of `statement`); it is not byte-identical
                to the old one, and under SLIM_RESPONSE its size budget is the larger one (more answers get cut).
                Whole-law, TOC and paged answers keep `raw_content` either way. (기본 제외, true면 raw_content 추가)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Specific law section content

        Examples:
            Query 자본시장법 제174조:
            >>> law_josub(mst="279823", jo="174", type="XML")  # "017400" also accepted

            Query 건축법 제3조 제1항:
            >>> law_josub(mst="276925", jo=3, hang=1, type="XML")  # "000300"/"000100" also accepted
        """
        (id, mst, jo) = stringify_id(id, mst, jo)
        resolved_oc = resolve_oc(override_oc=oc)
        if not id and not mst:
            raise ValueError("Either 'id' or 'mst' parameter is required")
        raw_jo = jo
        jo = _normalize_jo_arg(jo)
        hang, ho, mok = _normalize_unit_args(jo, hang, ho, mok)
        snake_params = {"oc": resolved_oc, "target": "lawjosub", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        if jo: snake_params["jo"] = jo
        if hang: snake_params["hang"] = hang
        if ho: snake_params["ho"] = ho
        if mok: snake_params["mok"] = mok
        response = run_service(get_client=_get_client, target="lawjosub",
                               snake_params=snake_params, response_type=type)
        result = _check_article_present_suggest(
            response, jo, type, raw_jo=raw_jo, probe=
            lambda c: run_service(get_client=_get_client, target=snake_params["target"],
                                  snake_params={**snake_params, "jo": c}, response_type=type))
        result = _check_unit_present(result, jo, hang, ho, mok, type, refetch=lambda: run_service(
            get_client=_get_client, target=snake_params["target"],
            snake_params={k: v for k, v in snake_params.items() if k not in ("hang", "ho", "mok")},
            response_type=type))
        return _attach_article_struct(result, type, jo, hang, ho, mok, mst=(None if id else mst), law_target=True)

    # ==================== TOOL 7: elaw_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def elaw_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        sort: Optional[str] = None,
        ef_yd: Optional[str] = None,
        org: Optional[str] = None,
        knd: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search English-translated Korean laws (영문법령 목록 조회).

        This tool searches Korean laws that have been translated to English.
        Useful for international users or bilingual legal research.

        Args:
            query: Search keyword (Korean or English, default "*")
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"|"efasc"|"efdes"
            ef_yd: Effective date range (YYYYMMDD~YYYYMMDD)
            org: Ministry/department code filter
            knd: Law type filter
            ctx: MCP context (injected automatically)

        Returns:
            Search results with English law list or error

        Examples:
            Search for "insurance":
            >>> elaw_search(query="insurance", display=10, type="XML")

            Search for "가정폭력방지":
            >>> elaw_search(query="가정폭력방지", type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)

        # Validate date range if provided
        if ef_yd:
            ef_yd = validate_date_range(ef_yd, "ef_yd")

        # Build parameters
        params = {
            "oc": resolved_oc,
            "target": "elaw",
            "query": query,
            "display": display,
            "page": page,
        }

        # Add optional parameters
        if sort:
            params["sort"] = sort
        if ef_yd:
            params["ef_yd"] = ef_yd
        if org:
            params["org"] = org
        if knd:
            params["knd"] = knd

        page, display = validate_paging(page, display)
        params["page"], params["display"] = page, display

        # Map to upstream format
        upstream_params = map_params_to_upstream(params)

        original_display = display
        ranking_enabled = (type in ("XML", "JSON") and should_apply_ranking(query))
        use_paging = ranking_enabled and display < OVER_FETCH_WINDOW
        applied = None

        def _fetch(p: dict) -> dict:
            return _get_client().get("/DRF/lawSearch.do", p, response_type=type)

        def _load(resp: dict):
            raw_content = resp.get("raw_content", "")
            if not raw_content:
                return None
            if type == "JSON":
                import json as _json
                try:
                    _jd = _json.loads(raw_content)
                    parsed = list(_jd.values())[0] if _jd else None
                except (ValueError, IndexError):
                    parsed = None
            else:
                parsed = parse_xml_response(raw_content)
            if not parsed:
                return None
            laws = extract_law_list(parsed)
            # Upstream wraps matched keywords, e.g. NURSING <strong class="tbl_tx_type">ACT</strong>
            from .article_text import strip_html
            for law in laws:
                for key, value in law.items():
                    if isinstance(value, str) and "<" in value:
                        law[key] = strip_html(value)
            return parsed, laws

        def _rank(laws: list) -> list:
            # elaw target accepts both Korean and English queries, so detect language
            # Korean query "가정폭력방지" -> rank by 법령명한글; English -> 법령명영문
            name_field = "법령명영문" if detect_query_language(query) == "english" else "법령명한글"
            if laws and name_field not in laws[0]:
                name_field = "법령명한글" if name_field == "법령명영문" else "법령명영문"
            return rank_search_results(laws, query, name_field)

        if use_paging:
            response, parsed_data, rows, applied = run_ranked_paging(
                fetch=_fetch, upstream_params=upstream_params, page=page, display=display,
                over_fetch_key="numOfRows", response_type=type, load=_load, rank=_rank,
            )
            if parsed_data is not None:
                parsed_data = update_law_list(parsed_data, rows)
                parsed_data["numOfRows"] = str(original_display)
                parsed_data["page"] = str(page)
                response["ranked_data"] = parsed_data
        else:
            response = _fetch(upstream_params)
            if response.get("status") == "ok" and ranking_enabled:
                loaded = _load(response)
                if loaded and loaded[1]:
                    parsed_data = update_law_list(loaded[0], _rank(loaded[1])[:original_display])
                    parsed_data["numOfRows"] = str(original_display)
                    parsed_data["page"] = str(page)
                    response["ranked_data"] = parsed_data
                elif loaded:
                    response["ranked_data"] = loaded[0]  # empty page: still expose it

        if applied is not None:
            response["ranking_applied"] = applied
        add_no_more_results_hint(response, page, display)
        add_no_results_guidance(response)
        if ranking_enabled:
            trim_raw_to_ranked(response, type)
        rename_row_ids_to_rank(response)
        return slim_response(response)

    # ==================== TOOL 8: elaw_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def elaw_service(
        id: Optional[Union[str, int]] = None,
        mst: Optional[Union[str, int]] = None,
        lm: Optional[str] = None,
        ld: Optional[int] = None,
        ln: Optional[int] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve English law full text (영문법령 본문 조회).

        This tool retrieves the complete text of Korean laws translated to English.
        Useful for international legal research and cross-border understanding.

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            id: Law ID (required if mst not provided)
            mst: Law master number (required if id not provided)
            lm: Korean law name (exact; English names do not match). Alone it is enough
                (alternative to id/mst).
            ld: Announcement date (YYYYMMDD)
            ln: Announcement number
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full English law text with articles or error

        Examples:
            Retrieve by ID:
            >>> elaw_service(id="000744", type="XML")

            Retrieve by MST:
            >>> elaw_service(mst="127280", type="XML")
        """
        (id, mst) = stringify_id(id, mst)
        if not id and not mst and not lm:
            raise ValueError("One of 'id', 'mst' or 'lm' parameter is required")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "elaw", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        if lm: snake_params["lm"] = lm
        if ld: snake_params["ld"] = ld
        if ln: snake_params["ln"] = ln
        return run_service(get_client=_get_client, target="elaw",
                          snake_params=snake_params, response_type=type)

    # ==================== TOOL 9: admrul_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def admrul_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        nw: int = 1,
        search: int = 1,
        org: Optional[str] = None,
        knd: Optional[str] = None,
        date: Optional[Union[str, int]] = None,
        prml_yd: Optional[str] = None,
        mod_yd: Optional[str] = None,
        sort: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find administrative rules (훈령, 예규, 고시, 공고, 지침) by name or text (행정규칙 목록 조회).

        Which tool: admrul_search lists rows; admrul_service(id=<행정규칙일련번호>) reads one. Laws: law_search.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            nw: 1=현행 (current), 2=연혁 (historical), default 1
            search: 1=규칙명 (rule name), 2=본문검색 (full text), default 1
            org: Ministry/department code filter
            knd: Rule type - 1=훈령, 2=예규, 3=고시, 4=공고, 5=지침, 6=기타
            date: Promulgation date (YYYYMMDD, int or str; a bad date is VALIDATION_ERROR)
            prml_yd: Promulgation date range (YYYYMMDD~YYYYMMDD)
            mod_yd: Modification date range (YYYYMMDD~YYYYMMDD)
            sort: Sort order
            ctx: MCP context (injected automatically)

        Returns:
            Search results with administrative rules list or error

        Examples:
            Search for "학교":
            >>> admrul_search(query="학교", display=10, type="XML")

            Search by date:
            >>> admrul_search(date=20250501, type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        if date is not None and str(date).strip() != "":
            date = validate_yyyymmdd(date, "date")
        if prml_yd:
            prml_yd = validate_date_range(prml_yd, "prml_yd")
        if mod_yd:
            mod_yd = validate_date_range(mod_yd, "mod_yd")
        snake_params = {
            "oc": resolved_oc, "target": "admrul", "query": query,
            "display": display, "page": page, "nw": nw, "search": search,
            "type": type,
        }
        if org: snake_params["org"] = org
        if knd: snake_params["knd"] = knd
        if date: snake_params["date"] = date
        if prml_yd: snake_params["prml_yd"] = prml_yd
        if mod_yd: snake_params["mod_yd"] = mod_yd
        if sort: snake_params["sort"] = sort
        return run_search(
            get_client=_get_client, target="admrul", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="행정규칙명", list_type="admrul",
            over_fetch_key="numOfRows",
        )

    # ==================== TOOL 10: admrul_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def admrul_service(
        id: Optional[Union[str, int]] = None,
        lid: Optional[Union[str, int]] = None,
        lm: Optional[str] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Read one administrative rule: 조문, 부칙, 별표 (행정규칙 본문 조회).

        Which tool: the id is a 행정규칙일련번호 from admrul_search.

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            id: Rule sequence number (행정규칙일련번호; required if lid/lm not provided)
            lid: Rule ID (alternative to id)
            lm: Rule name (exact match search)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full administrative rule text with content and annexes or error

        Examples:
            Retrieve by ID:
            >>> admrul_service(id="62505", type="XML")

            Retrieve by LID:
            >>> admrul_service(lid="10000005747", type="XML")
        """
        (id, lid) = stringify_id(id, lid)
        if not id and not lid and not lm:
            raise ValueError("At least one of 'id', 'lid', or 'lm' is required")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "admrul", "type": type}
        if id: snake_params["id"] = id
        if lid: snake_params["lid"] = lid
        if lm: snake_params["lm"] = lm
        return run_service(get_client=_get_client, target="admrul",
                          snake_params=snake_params, response_type=type)

    # ==================== TOOL 11: lnkLs_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lnkLs_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        sort: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search laws linked to local ordinances (법령-자치법규 연계 목록 조회).

        This tool searches Korean laws that have linkages to local ordinances.
        Useful for understanding how national laws relate to local regulations.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"
            ctx: MCP context (injected automatically)

        Returns:
            Search results with linked laws list or error

        Examples:
            Search for "자동차관리법":
            >>> lnkLs_search(query="자동차관리법", type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lnkLs", "query": query,
            "display": display, "page": page,
            "type": type,
        }
        if sort: snake_params["sort"] = sort
        return run_search(
            get_client=_get_client, target="lnkLs", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="법령명한글", list_type="law",
            over_fetch_key="numOfRows", over_fetch=False,
        )

    # ==================== TOOL 12: lnkLsOrdJo_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lnkLsOrdJo_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        knd: Optional[str] = None,
        jo: Optional[Union[str, int]] = None,
        jobr: Optional[Union[str, int]] = None,
        sort: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search ordinance articles linked to law articles (연계 법령별 조례 조문 목록 조회).

        This tool searches local ordinance articles that are linked to specific
        national law articles. Shows which local ordinances implement or relate
        to specific law provisions.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            knd: Law type code (to filter by specific law)
            jo: Article number. Accepts 20, "제20조", "20의2", "제20조의2" (preferred) or the 6-digit code "002002" (4-digit article + 2-digit branch; error-prone)
                (a branch in the value sets jobr; a conflicting jobr is an error)
            jobr: Branch article suffix (2 digits, zero-padded). Examples: "00" (main article), "02" (Article X-2)
            sort: Sort order
            ctx: MCP context (injected automatically)

        Returns:
            Search results with linked ordinance articles or error

        Examples:
            Search ordinances linked to 건축법 시행령:
            >>> lnkLsOrdJo_search(knd="002118", type="XML")

            Search specific article (제20조):
            >>> lnkLsOrdJo_search(knd="002118", jo=20, type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lnkLsOrdJo", "query": query,
            "display": display, "page": page,
            "type": type,
        }
        if knd: snake_params["knd"] = knd
        if jobr is not None and str(jobr).strip() != "":
            jobr = int(validate_digits(jobr, "jobr"))
        elif jobr is not None:
            jobr = None
        if jo is not None:
            # Same forms as every other jo: 20, "0020", "제20조", "20의2", "제20조의2", "002002".
            # The upstream takes the article number in `jo` and the branch in `jobr`.
            code = _normalize_jo_arg(jo)
            if code:
                snake_params["jo"] = int(code[:4])
                if int(code[4:]):
                    if jobr is not None and int(jobr) != int(code[4:]):
                        raise ValueError(
                            f"Conflicting branch numbers: jo={jo!r} encodes branch {int(code[4:])} "
                            f"but jobr={jobr}"
                        )
                    jobr = int(code[4:])
        if jobr is not None: snake_params["jobr"] = jobr
        if sort: snake_params["sort"] = sort
        return run_search(
            get_client=_get_client, target="lnkLsOrdJo", query=query,
            snake_params=snake_params, response_type=type, display=display,
        )

    # ==================== TOOL 13: lnkDep_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lnkDep_search(
        org: str,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        sort: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search law-ordinance links by ministry (연계 법령 소관부처별 목록 조회).

        This tool searches local ordinances linked to laws managed by a specific
        government ministry or department.

        Args:
            org: Ministry/department code (required, e.g., "1400000")
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            sort: Sort order
            ctx: MCP context (injected automatically)

        Returns:
            Search results with ministry's linked ordinances or error

        Examples:
            Search ordinances linked to ministry 1400000:
            >>> lnkDep_search(org="1400000", type="XML")
        """
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lnkDep", "org": org,
            "display": display, "page": page,
            "type": type,
        }
        if sort: snake_params["sort"] = sort
        return run_search(
            get_client=_get_client, target="lnkDep", query=org,
            snake_params=snake_params, response_type=type, display=display,
        )

    # ==================== TOOL 14: drlaw_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def drlaw_search(
        oc: Optional[str] = None,
        display: int = 20,
        page: int = 1,
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve law-ordinance linkage statistics (법령-자치법규 연계현황 조회).

        This tool retrieves statistical information about how national laws
        are linked to local ordinances. Returns HTML visualization/dashboard.

        ⚠️ Note: This API only supports HTML output format (no XML/JSON).
        Response schema is not documented by the API provider.

        Paged by `display` (max 100, default 20) and `page` (verified: the upstream honours both;
        the full list is 981 rows as of 2026-11, so use page 1..N). `parsed_data.total` is the
        overall count; `parsed_data.rows` only the requested page.

        Args:
            oc: Optional OC override (defaults to env var)
            display: Rows per page (max 100, default 20)
            page: Page number (1-based, default 1)
            ctx: MCP context (injected automatically)

        Returns:
            HTML response with linkage statistics or error

        Examples:
            Get linkage statistics:
            >>> drlaw_search()

            Second page of 100 rows:
            >>> drlaw_search(display=100, page=2)
        """
        resolved_oc = resolve_oc(override_oc=oc)
        page, display, capped = guards.cap_display(page, display)
        params = {"oc": resolved_oc, "target": "drlaw", "display": display, "page": page}
        upstream_params = map_params_to_upstream(params)
        client = _get_client()
        response = client.get("/DRF/lawSearch.do", upstream_params, response_type="HTML")
        if response.get("status") == "ok" and isinstance(response.get("raw_content"), str):
            from .linkage import parse_drlaw_html
            parsed = parse_drlaw_html(response["raw_content"])
            if parsed is not None:
                # The ~36KB HTML page is a rendered dashboard, not data: return the table instead.
                response = {k: v for k, v in response.items() if k != "raw_content"}
                parsed.update({"page": page, "display": display})
                response["parsed_data"] = parsed
                response["content_note"] = (
                    f"원본 HTML 대시보드를 표로 파싱했습니다 (page={page}, display={display}: rows는 이 페이지의 "
                    f"{len(parsed['rows'])}건, total은 전체 건수). 조문별 자치법규수는 지자체별 건수입니다."
                )
                total = parsed.get("total")
                if total is not None and not parsed["rows"] and (page - 1) * display >= total:
                    response["hints"] = list(response.get("hints") or []) + [
                        "no_more_results: 요청한 page가 마지막 페이지를 넘었습니다. 더 낮은 page를 사용하세요"
                    ]
        return guards.add_warnings(response, capped)

    # ==================== TOOL 15: lsDelegated_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lsDelegated_service(
        id: Optional[Union[str, int]] = None,
        mst: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        jo: Optional[Union[str, int]] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve delegated laws/rules/ordinances (위임 법령 조회).

        This tool retrieves information about laws, administrative rules, and
        local ordinances that are delegated by a parent law. Shows the delegation
        hierarchy and which specific articles delegate authority.

        ⚠️ Note: This API does NOT support HTML format (only XML/JSON).

        ⚠️ 응답이 매우 클 수 있음 (측정: 건축법 3.7 MB, 상법 189 KB, 민법 15 KB). 업스트림에는 크기 옵션이 없으므로
        `jo`로 한 조문의 위임 항목만 남기세요 (건축법 제2조: 3.7 MB -> 수 KB, 클라이언트 측 필터).

        Args:
            id: Law ID (required if mst not provided)
            mst: Law master number (required if id not provided)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML" (HTML not available for this endpoint)
            jo: Optional article filter (35, "35의5", "제35조의5"; the 6-digit code "003505" is also accepted). Applied client-side to the
                JSON body: only that article's 위임조문정보 is kept and `selection` reports how many
                articles the law has and how many matched (0 = this article delegates nothing; the
                upstream lists only articles that delegate). Requires type="JSON".
            ctx: MCP context (injected automatically)

        Returns:
            Delegation hierarchy with delegated laws/rules/ordinances or error

        Examples:
            Retrieve delegations for 초·중등교육법:
            >>> lsDelegated_service(id="000900", type="XML")
        """
        (id, mst) = stringify_id(id, mst)
        if not id and not mst:
            raise ValueError("Either 'id' or 'mst' parameter is required")
        jo_code = _normalize_jo_arg(jo)
        if jo_code and type.upper() != "JSON":
            raise ToolValidationError(
                "jo는 JSON 응답에서만 사용할 수 있습니다 (type='JSON')",
                hints=["type을 JSON으로 두고 jo를 지정하세요. XML 본문은 조문별로 걸러내지 않습니다"],
            )
        if type.upper() == "HTML":
            logger.warning("lsDelegated_service does not support HTML format, using XML")
            type = "XML"
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "lsDelegated", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        response = run_service(get_client=_get_client, target="lsDelegated",
                               snake_params=snake_params, response_type=type)
        if jo_code and response.get("status") == "ok" and isinstance(response.get("raw_content"), str):
            try:
                picked = guards.filter_delegated_by_jo(response["raw_content"], jo_code)
            except (ValueError, KeyError):
                return guards.add_warnings(dict(response), "jo_unfiltered: 위임 본문 구조를 해석하지 못해 jo를 적용하지 못했습니다 (전체 본문 반환)")
            response = dict(response)
            response["raw_content"] = picked["raw_content"]
            response["selection"] = picked["selection"]
            if not picked["selection"]["matched"]:
                response = guards.add_warnings(
                    response,
                    f"no_delegation_for_article: {describe_jo(jo_code)} 위임 항목 없음 (조문 존재 여부는 확인하지 않음; "
                    f"이 법에서 위임 항목이 있는 조문은 {picked['selection']['articles_with_delegation_in_law']}개)",
                )
        elif response.get("status") == "ok" and isinstance(response.get("raw_content"), str) \
                and len(response["raw_content"]) > 1_000_000:
            response = guards.add_warnings(
                dict(response),
                f"large_response: 본문이 {len(response['raw_content'].encode('utf-8')) // 1024:,} KB입니다. jo로 한 조문만 요청하면 크기가 크게 줄어듭니다",
            )
        if slim_enabled() and response.get("status") == "ok" and response.get("raw_content"):
            # the raw payload is ~486KB; return the compact tree instead (size guard trims the rest)
            response = dict(response)
            response["delegation_tree"] = compact_delegation_tree(response.pop("raw_content"), type)
        return response

    # ==================== PHASE 3: CASE LAW & LEGAL RESEARCH ====================

    def _ranked_prec_count(response: dict) -> int:
        ranked = response.get("ranked_data")
        rows = ranked.get("prec") if isinstance(ranked, dict) else None
        return 1 if isinstance(rows, dict) else (len(rows) if isinstance(rows, list) else 0)

    def _ranked_rows(response: dict, key: str):
        """Rows of ranked_data[key] (either spelling), [] when the list is empty, None when there is no
        ranked_data (XML/HTML, errors)."""
        ranked = response.get("ranked_data") if response.get("status") == "ok" else None
        if not isinstance(ranked, dict):
            return None
        rows = ranked.get(key.capitalize(), ranked.get(key.lower()))
        if rows is None:
            return [] if str(ranked.get("totalCnt", "")).strip() in ("0", "") else None
        rows = [rows] if isinstance(rows, dict) else rows
        return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else None

    # ==================== TOOL 16: prec_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def prec_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        sort: Optional[str] = None,
        org: Optional[str] = None,
        curt: Optional[str] = None,
        jo: Optional[str] = None,
        gana: Optional[str] = None,
        date: Optional[int] = None,
        prnc_yd: Optional[str] = None,
        nb: Optional[str] = None,
        dat_src_nm: Optional[str] = None,
        pop_yn: Optional[str] = None,
        case_type: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find court precedents by issue keyword, case number or court (판례 목록 조회).

        Which tool: prec_search lists rows; prec_service(id=<판례일련번호 from a row>) reads one. Overruled later? prec_status.

        Search scope: the default is full text (`search=2`, 본문 전문검색) because issue keywords
        ("재산분할 기여도") almost never occur in a case name: with the old case-name default 91 of 93
        family-law issue terms returned 0 rows. Pass `search=1` for case-name-only search (사건명,
        e.g. "손해배상(기)") or `search=3` for 참조판례. The result carries `search_applied`
        (`defaulted: true` when the default was used). `query="*"` (list/filter calls) sends no search scope.

        Row order: with `search=1` and no `sort`, a keyword query (not "*") is re-ranked by 사건명
        relevance (exact, starts-with, word, substring, shorter first) inside the first 100 upstream
        rows. Full-text and 참조판례 searches (`search=2`/`3`) keep the upstream order, because a title
        match says nothing about body relevance. Pass `sort="ddes"` (or any sort) to keep upstream
        order with `search=1` too.

        Case number as query: `query="63다131"` (exactly one case number, nothing else) is routed to
        `nb` when `nb` is not given and `search` is omitted or 1 (a case-name search for a number returns ~100
        unrelated rows). The result has `query_routed_to_nb: true`. Mixed text ("63다131 손해배상"), a quoted
        phrase ('"63다131"', full-text citation search) and an explicit `search=2`/`3` are not routed.

        Same-case rows: the upstream lists some rows more than once under different 판례일련번호 (same 사건번호,
        선고일자, 법원명; they may be copies from different sources whose content differs). `ranked_data` keeps one row per group with
        `same_case_ids` (the other ids); `duplicate_groups` lists every group; `raw_content` (when present)
        keeps every upstream row. The rows are not guaranteed to have the same text: they can come from different
        sources (대법원 vs 지방세법령정보시스템) with different 판시사항/판결유형/사건종류. The kept row prefers the
        대법원 source; `duplicate_groups[].members` lists every id with 데이터출처명, 판결유형, 사건종류명, 사건명 and what
        differs, so record which id you read. After grouping `rank` can have gaps and a page can hold fewer rows than
        `display`; `rows_before_grouping` is the count before grouping. Rows whose 선고일자 year is earlier than the case-number year (impossible)
        carry `date_warning`; the upstream date is never changed.

        Args:
            query: Search keyword (default "*" for all). An issue keyword searches the judgment text.
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: Search scope (1=case name, 2=full text, 3=참조판례). Default: 2 (full text) for a keyword
                query; other values are rejected
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes" (a sort disables the relevance re-ranking)
            org: Court type code (400201=Supreme Court, 400202=lower courts)
            curt: Court name (대법원, 서울고등법원, etc.)
            jo: Referenced law name (형법, 민법, etc.), optionally with an article ("민법 제840조"). A 가지조문
                ("민법 제839조의2") is sent as "민법 제839조의 2" (the plain form returns 0 upstream); the upstream matches
                it by token, not exactly, so rows may cite another article (see `notes`, `filters_applied.jo`)
            gana: Dictionary search (ga, na, da, ...)
            date: Decision date (YYYYMMDD). The upstream ignores `date`, so it is sent as
                prnc_yd=D~D and echoed in `filters_applied`; combining it with a different prnc_yd is an error.
            prnc_yd: Decision date range (YYYYMMDD~YYYYMMDD)
            nb: Exactly one case number as written in the case ("2025두34754"; the display form
                "대법원-2025-두-34754" is converted). A comma list is rejected: the upstream returns 0 rows for it.
                Prefix match: exact rows first (exact_case_number_match).
            dat_src_nm: Data source name (국세법령정보시스템, 근로복지공단산재판례, 대법원)
            pop_yn: Popup flag ("Y" or "N")
            case_type: 사건종류 filter: 민사, 형사, 가사, 특허, 일반행정(행정), 세무, or a 6-digit 사건종류코드
                (400101 민사, 400102 형사, 400103 가사, 400106 특허, 400107 일반행정, 400108 세무). The upstream
                has NO such parameter (unknown parameters are ignored), so LexLink post-filters one upstream window:
                it fetches 100 rows for `page` (page = 100-row pages, `display` is ignored), keeps the matching
                rows and reports `case_type_filter` (`rows_before_filter`, `rows_after_filter`, `upstream_total`).
                `totalCnt` stays the unfiltered upstream count; a page can hold few or no matching rows while a
                later page still has more. Needs type="JSON" (case-insensitive). `case_type_filter.scope` repeats these semantics even for 0 rows. Combine with `curt`/`org`/`jo` to narrow upstream.

        Returns:
            Search results with precedent list or error.
            국세법령정보시스템 항목은 본문제공="API 미제공"; dat_src_nm 으로 출처 필터 가능.

        Examples:
            Search the judgment text for an issue (full text by default):
            >>> prec_search(query="재산분할 기여도", display=10)

            Case-name search only:
            >>> prec_search(query="담보권", search=1)

            Supreme Court judgments mentioning an issue:
            >>> prec_search(query="담보권", curt="대법원")

            One case number (routed to nb):
            >>> prec_search(query="2013다61381")

            Family-case judgments for an issue (post-filter, 100-row pages):
            >>> prec_search(query="재산분할 기여도", case_type="가사")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        page, display, capped = guards.cap_display(page, display)
        search, sort, gana, _ = guards.check_search_args("prec", search, sort, gana)
        if prnc_yd:
            prnc_yd = validate_date_range(prnc_yd, "prnc_yd")
        prnc_yd, date_applied = guards.resolve_date_filter("prec", date, prnc_yd)
        nb = guards.normalize_case_number(nb)
        ct = prec_extras.normalize_case_type(case_type)
        type = type.strip().upper() if isinstance(type, str) and type.strip().upper() in ("JSON", "XML", "HTML") else type
        if ct and type != "JSON":
            raise ToolValidationError(
                "case_type은 type=\"JSON\"에서만 쓸 수 있습니다 (LexLink가 행을 걸러야 해서 JSON 행이 필요합니다)",
                hints=['type="JSON"(기본값)으로 호출하세요'])
        routed_nb = None
        if not nb and search in (None, 1):
            routed_nb = prec_extras.sole_case_number(query)
            if routed_nb:
                nb = guards.normalize_case_number(routed_nb)
                query = "*"
        jo_sent, jo_info = prec_extras.normalize_ref_jo(jo)
        if query != "*":
            jo_sent = jo  # upstream ignores JO when a query is sent: do not rewrite it (decided after nb routing)
        constitutional_hint = (not nb and search in (None, 1) and prec_extras.is_constitutional_case_number(query))
        search_defaulted = False
        if search is None and query != "*":
            search, search_defaulted = 2, True
        if ct:
            display = 100  # one whole upstream window is filtered; display is not honored
        snake_params = {
            "oc": resolved_oc, "target": "prec", "type": type,
            "query": query, "display": display, "page": page,
        }
        if search: snake_params["search"] = search
        if sort: snake_params["sort"] = sort
        if org: snake_params["org"] = org
        if curt: snake_params["curt"] = curt
        if jo:
            snake_params["jo"] = jo_sent
            if query == "*":
                # measured 2026-12-13: with any `query` (even "*") the upstream ignores JO and reads the query as a
                # 참조법령 name (JO="민법 제840조" + query="*" -> all 176,256 rows; JO alone -> 367). JO filters only
                # when no query is sent at all.
                snake_params.pop("query", None)
        if gana: snake_params["gana"] = gana
        if prnc_yd: snake_params["prnc_yd"] = prnc_yd
        if nb: snake_params["nb"] = nb
        if dat_src_nm: snake_params["dat_src_nm"] = dat_src_nm
        if pop_yn: snake_params["pop_yn"] = pop_yn
        # the title field of a prec row is 사건명 (there is no 판례명 key); an explicit sort is kept as is.
        # Title relevance only means something for a case-name search: full-text/참조판례 keep the upstream order.
        response = annotate_prec_body_availability(run_search(
            get_client=_get_client, target="prec", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field=None if (sort or search in (2, 3)) else "사건명", list_type="items", item_category="prec",
            over_fetch_key="display",
        ))
        guards.attach_filters_applied(response, date_applied)
        # #153: exact_case_number_match / upstream_rank on every row, exact rows first (additive)
        nb_exact, nb_page_warning = prec_extras.mark_nb_exact_rows(response, nb, page, display)
        guards.check_nb_exactness(response, nb, is_exact=nb_exact, no_hit_warning=nb_page_warning)
        if isinstance(response, dict) and len(prec_extras._prec_rows(response)[1] or ()) <= 1:
            response.pop("exact_case_number_moved", None)   # one row left: nothing is out of order
        if isinstance(response, dict) and response.get("status") == "ok":
            if jo:
                applied = query == "*"
                # applied = sent upstream (not "matched"); the upstream filter is a token match
                fa = {"requested": jo, "sent": jo_sent if applied else None, "applied": applied,
                      "branch_article": jo_info["article"] if applied and jo_info and jo_info["branch"] else None,
                      "match": "upstream token match, not exact (superset possible)" if applied and jo_info else None}
                guards.attach_filters_applied(response, {"jo": fa})
                if not applied:
                    guards.add_warnings(response, f"jo={jo!r}는 적용되지 않았습니다: 업스트림은 query가 있으면 JO를 무시하고 query를 참조법령명으로 "
                                        "읽습니다(JO와 키워드 query의 AND 검색은 없음). 키워드를 빼고(query 비움 또는 \"*\") jo만 쓰거나, "
                                        "query='\"제N조\"', search=2 처럼 따옴표 조문 구문으로 본문 검색하세요")
                else:
                    if jo_info:
                        guards.add_notes(response, *prec_extras.ref_jo_notes(jo_info))
                    if not _ranked_prec_count(response):
                        if jo_info:
                            art = f"{jo_info['law']} {jo_info['article']}".strip()
                            hint = (f"0건: jo는 '법령명 제N조' 형태만 안정적으로 걸러집니다. 항·호를 빼고 jo={art!r}로 다시 시도하거나, "
                                    f"query='\"{jo_info['article']}\"', search=2 로 본문 검색하세요")
                        else:
                            hint = (f"0건: jo={jo!r}에 해당하는 참조법령이 없습니다. 법령명을 공식 명칭(예: '민법', '근로기준법')으로 "
                                    "쓰고 약칭·띄어쓰기를 확인하세요")
                        response["hints"] = list(response.get("hints") or []) + [hint]
            if search:
                response["search_applied"] = {
                    "search": search, "scope": {1: "사건명", 2: "본문 전문검색", 3: "참조판례"}[search],
                    "defaulted": search_defaulted}
            if routed_nb:
                response["query_routed_to_nb"] = True
                response["routed_nb"] = nb
                guards.add_notes(response, f"query={routed_nb!r}는 사건번호 하나라서 nb={nb!r}로 조회했습니다 "
                                 "(사건명 검색은 번호로 무관한 행을 돌려줍니다). 본문에 이 번호가 인용된 판결을 찾으려면 "
                                 "query='\"사건번호\"', search=2를 쓰세요")
            if constitutional_hint:
                scope_txt = ("본문 검색(search=2, 기본값)" if search_defaulted else
                             f"search={search}({'사건명' if search == 1 else '지정한 검색범위'}) 검색")
                guards.add_notes(response, "헌법재판소 사건번호(헌가/헌바/헌마 등)는 법원 판례 색인(prec)에 없습니다. "
                                 f"detc_search(nb 또는 query)로 헌재 결정례를 조회하세요. 이 호출은 {scope_txt}으로 처리되었고 nb로 바꾸지 않았습니다")
            if routed_nb and not _ranked_prec_count(response):
                response["hints"] = [
                    "사건번호로 조회한 결과가 0건입니다: 법제처 판례 DB에 수록되지 않은 판결이거나 결합사건의 두 번째 번호일 수 있습니다",
                    "이 번호를 인용한 판결을 찾으려면 prec_search(query='\"사건번호\"', search=2)를 사용하세요"]
            warnings_extra = []
            if ct:
                prec_extras.apply_case_type_filter(response, ct)
                if ct[2]:
                    warnings_extra.append(ct[2])
            prec_extras.group_duplicate_rows(response)
            prec_extras.add_row_date_warnings(response)
            guards.add_warnings(response, *warnings_extra)
        return guards.add_warnings(response, capped, guards.nb_numeric_warning(nb),
                                   guards.nb_year_form_hint(nb, response))

    # ==================== TOOL 17: prec_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def prec_service(
        id: Union[str, int],
        lm: Optional[str] = None,
        sections: Optional[str] = None,
        offset: Optional[int] = None,
        max_chars: Optional[int] = None,
        check_overruled: bool = False,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Read one court precedent: 판시사항, 판결요지, 참조조문, body (판례 본문 조회).

        Which tool: the id is a 판례일련번호 from prec_search (a case number goes to prec_search first).

        Args:
            id: Precedent sequence number (판례일련번호, not the search row number; required, the guide has no
                name-only lookup)
            lm: Precedent name. Not sent when id is given (the upstream answers a title that is not exact
                with "일치하는 판례가 없습니다" even for a valid id); the response carries a neutral `notes` entry `lm_not_sent`.
            sections: "summary", "brief" or "full" (other values are rejected):
                - Omitted: a body of 20,000 characters or less comes back whole, exactly as before; a longer
                  body comes back as "brief". Check `full_body_chars` and `truncated` in the result.
                - "summary": every field except the body (판례내용), with the size fields below.
                - "brief": all other fields, the 주문 block, the first 6,000 characters of the body, `[…중략 N자…]`,
                  and the last 3,000 characters of the majority opinion. Separate opinions (반대/별개/보충의견)
                  are left out and counted in `full_opinions`.
                - "full": everything exactly as the upstream sent it (no paging parameters). Use it for
                  citation checks that need the whole text.
            offset: Start of a body page, in characters (Unicode code points; non-negative int). With sections "full" or
                omitted, offset and/or max_chars return one page of 판례내용 (cut back to a paragraph break) under a
                `[판례내용 시작~끝자 / 전체 N자 · 다수의견|반대의견|…|불명]` line; other fields only on the first page;
                `next_offset` is the value for the next call and is absent on the last page.
            max_chars: Page size in characters (Unicode code points), 1000..24000, default 20000 when paging.
            Size fields (summary, brief, paged results): `full_chars` (all text), `full_body_chars` (판례내용),
                `full_opinions` (absent: no separate opinions; object: counts and `chars` after the majority
                end; null: mentioned but not mappable) - all in characters, not bytes.
            check_overruled: Default false (response unchanged, no extra upstream calls). When true, runs the
                `prec_status` scan for this precedent and adds `overruled_check` {verdict (overruled_found /
                possible_overruling_needs_review / not_found_in_scan / incomplete_search / unknown /
                unverifiable), evidence_confidence (null without evidence), partial, overruling_cases [{case_number,
                id, quote, ...}], leads, statement, upstream_calls (logical), searched_scope, max_scan, note};
                same keys in every outcome (plus `dataset_check` when LEXLINK_OVERRULE_GRAPH is usable, see prec_status). 30 s total budget (then incomplete_search); absent when the base fetch errors. Costs about 7 (up to ~18) extra upstream calls. "not_found_in_scan"
                is for the candidates read. On a failed check the precedent is still returned with verdict
                "unverifiable". With offset/max_chars paging, only the first page (offset 0/omitted) carries it.
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Full precedent text with details or error. Error NOT_FOUND when the
            body is unavailable (unknown id or source not served by the API).
            sections="summary" falls back to including 판례내용 when both 판시사항
            and 판결요지 are empty (sections="summary_fallback").
            `warnings` (type="JSON" only) has `date_before_case_year` / `date_before_lower_court` when the upstream 선고일자 is
            impossible (earlier than the case-number year, or than the 원심판결 date in the body); the date
            itself is never changed.

        Examples:
            >>> prec_service(id="228541")
            Check size first without the body (headnotes/metadata only, not for citing):
            >>> prec_service(id="228541", sections="summary")
            Page through a long judgment (units are characters):
            >>> prec_service(id="228541", sections="full", max_chars=20000)             # page 1, see next_offset
            >>> prec_service(id="228541", sections="full", offset=19873, max_chars=20000)  # next page
        """
        resolved_oc = resolve_oc(override_oc=oc)
        id = guards.require_id(id)
        sections, offset, max_chars = guards.validate_size_args(sections, offset, max_chars, type, "case")
        snake_params = {
            "oc": resolved_oc, "target": "prec",
            "id": id, "type": type,
        }
        response = run_service(get_client=_get_client, target="prec",
                          snake_params=snake_params, response_type=type,
                          sections=sections,
                          size_mode="case", offset=offset, max_chars=max_chars,
                          opinion_kind="supreme", body_field="판례내용", page_drop_fields=("판시사항", "판결요지", "참조조문", "참조판례"),
                          full_text_fields=["판례내용"],
                          summary_required_fields=["판시사항", "판결요지"],
                          body_fields=["판시사항", "판결요지", "판례내용"])
        out = guards.add_notes(dict(response), guards.LM_NOT_SENT_NOTE if lm else None)
        out = guards.add_warnings(out, *prec_extras.service_date_warnings(out))
        if check_overruled and out.get("status") == "ok" and not offset:
            from .precedent_status import prec_body_case_text, run_overruled_check
            out["overruled_check"] = run_overruled_check(get_client=_get_client, oc=resolved_oc, prec_id=id,
                                                         case_text=prec_body_case_text(out))
        return out

    # ==================== prec_status (precedent citator) ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def prec_status(
        case_number: Optional[str] = None,
        id: Optional[Union[str, int]] = None,
        max_scan: int = 5,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Has a later Supreme Court en banc decision overruled this precedent? (판례 변경 여부 확인)

        law.go.kr has no citator, so this scans: decisions that quote the case number
        (prec_search query=사건번호, search=2) -> the later 대법원 전원합의체 ones -> their
        참조판례 markers ("(변경)", "(폐기)", "[폐기]", "(공…, 변경)", a "변경된 판례" list) and the sentences that
        name the case and say 변경/폐기 (also "... 판결 등을 비롯한 ... 변경하기로 한다" lists). A declaration that
        names no case ("... 판결 등은 ... 변경한다") cannot be tied to a case not cited by number. Returns
        quoted evidence with the source decision, never a bare verdict.

        Args:
            case_number: e.g. "94므1713", "대법원 1995. 5. 23. 선고 94므1713 판결" (a joined
                "94므1713, 1720" uses the first number). Give this or id.
            id: 판례일련번호 (not the search row number)
            max_scan: how many later 전원합의체 decisions to read (default 5, max 10); each is one
                prec_service call
            oc: Optional OC override

        Returns:
            overruling_status: "overruled_found" (evidence: source decision + exact quote),
            "possible_overruling_needs_review" (leads only), "case_not_found" (the case number is
            not in the 판례 index, e.g. a joined case's second number: nothing can be said;
            target.lookup_complete false: nb list read in part),
            "incomplete_search" (citing list truncated, or a candidate not read) or
            "no_overruling_found_in_searched_set" (0 변경 marks in any 전원합의체 read;
            scope: searched_scope, caveats). Also target, searched_scope, upstream_calls.
            With env LEXLINK_OVERRULE_GRAPH set to a usable file, also `dataset_check` {status (agrees / dataset_only /
            dataset_needs_check / live_only / not_in_dataset / conflict_in_dataset), grade, edges, statement, ...}:
            local 초안(AI 추출), never a verdict alone. Absent otherwise.
            Accepts "94므1713", "1994므1713" or a full citation; id must be digits.

        Examples:
            >>> prec_status(case_number="94므1713")
        """
        resolved_oc = resolve_oc(override_oc=oc)
        from .precedent_status import run_prec_status
        return run_prec_status(get_client=_get_client, oc=resolved_oc, case_number=case_number,
                               prec_id=str(id) if id not in (None, "") else None, max_scan=max_scan)

    # ==================== law_constitutional_check ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def law_constitutional_check(
        law_name: str,
        article: Union[str, int],
        article_branch: Union[int, str] = 0,
        max_scan: int = 8,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Lead: did the Constitutional Court strike down or find this article 헌법불합치? (헌재 위헌·헌법불합치 단서)

        law_as_of reads 시행일 data and does not show an article 헌재 invalidated (형법 제241조,
        2015-02-26). This tool resolves the law name (abbreviations such as 가족관계등록법 work; an
        unknown name is an error), searches the full text for the quoted "<법령명> 제N조"
        (detc_search search=2), reads the decisions whose 사건명 names the law/article, then other
        hits whose 주문 names it (2024헌바22, titled for another law) with
        detc_service and classifies each 주문 by clause (위헌, 헌법불합치, 한정위헌, 한정합헌, 합헌,
        각하, 기각); 한정위헌 voids a reading, not the article. A lead to verify:
        law_as_of's in_force is unchanged; 소급효, 잠정적용 시한 and later amendments are not computed.

        Args:
            law_name: Law name or abbreviation, e.g. "형법", "민법", "가족관계등록법"
            article: e.g. 241, "제241조", "76의2"
            article_branch: Branch number when article is a plain number
            max_scan: How many candidate decisions to read (default 8, max 12); each is one call
            oc: Optional OC override

        Returns:
            status "ok" with decisions (case_number, decision_date, outcome, quoted 주문,
            article_specific), adverse_decisions, decision_status "adverse_decision_found",
            "needs_review" (an adverse 주문 that could not be tied to the article),
            "incomplete_search" (list truncated or candidates unread) or
            "no_adverse_decision_in_searched_set" (NOT "never struck down"), searched_scope,
            upstream_calls, caveats. VALIDATION_ERROR when the law name cannot be resolved.

        Examples:
            >>> law_constitutional_check(law_name="형법", article=241)
        """
        resolved_oc = resolve_oc(override_oc=oc)
        from .constitutional import run_constitutional_check
        name = (law_name or "").strip()
        if not name or article in (None, ""):   # the same VALIDATION_ERROR as before, no upstream call
            return run_constitutional_check(get_client=_get_client, oc=resolved_oc, law_name=law_name,
                                            article=article, article_branch=article_branch, max_scan=max_scan)
        # strict name resolution shared with law_as_of (#78): exact 법령명, 법령약칭명 or registered alias,
        # nw=3 retry when the first page is full; otherwise LAW_NOT_FOUND (+ candidates). An unreadable
        # search body is an upstream error, never "no decision".
        from .upstream_count import run_counted
        info, name_calls = run_counted(lambda: _resolve_law_versions(name, resolved_oc, "JSON"))
        if info.get("status") == "error":
            info = dict(info)
            info["message"] = (f"{info.get('message', '')} (law_constitutional_check 중단: "
                               "업스트림 오류는 '위헌 결정 없음'으로 처리하지 않습니다.)")
            return info
        how = info.get("name_resolved_from") or "official"
        out = run_constitutional_check(get_client=_get_client, oc=resolved_oc, law_name=info["law_name"],
                                       article=article, article_branch=article_branch, max_scan=max_scan,
                                       official=True, input_name=name,
                                       # response values stay exact | abbreviation (a registered alias is an abbreviation)
                                       resolved_by="exact" if how in ("official", "id") else "abbreviation")
        if isinstance(out.get("upstream_calls"), int):
            out["upstream_calls"] += name_calls   # the name search now runs here
        return out

    # ==================== citation_verdicts (#65, app-internal) ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def citation_verdicts(
        citations: Optional[list[dict]] = None,
        text: Optional[str] = None,
        as_of: Optional[Union[str, int]] = None,
        check_constitutional: bool = True,
        check_overruling: bool = True,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        App-internal: data verdict per citation (인용 판정); not a model-facing tool (policy: hidden).

        Per citation: ``verdict`` (verified / mismatch / not_found / deleted / overruled /
        unconstitutional / ambiguous / unverifiable), ``reasons`` codes (docs/API_REFERENCE.md),
        ``unverifiable.reason`` (upstream_error / timeout / rate_limited / not_provided /
        unsupported; a failure is never not_found), ``checks``, ``source_text`` (cited unit, at most
        1500 chars), ``source_url``; statutes add ``constitutional``, precedents ``hit`` and
        ``overruled``. English keys only. Law names resolve strictly through law_as_of (official
        name, 법령약칭명 or registered alias). A name that does not resolve is not_found +
        law_not_found (the name as written does not exist), with ``closest_law_candidates`` as
        "did you mean" information when there are near matches.
        quoted_numbers are compared with the cited unit only (2년 = 24개월, 1주 = 7일, old "3월내" =
        3개월): another value of the same kind is a mismatch, a number absent from the unit is
        ambiguous. A requested check that fails never yields verified.

        Args:
            citations: Up to 50 structured keys. Statute {law_name or law_id, article ("839의2"),
                paragraph?, item?, subitem?, quoted_numbers? (["3년"]), quoted_title?, as_of?, id?};
                precedent {case_number ("94므1713, 1720"), court?, decision_date?, judgment_type?, id?}
            text: Optional sentence text; citations are extracted with a conservative regex
            as_of: Reference date for statutes (default today); a citation's as_of overrides it
            check_constitutional: Run law_constitutional_check per article (default true)
            check_overruling: Run prec_status per 대법원 precedent (default true)
            oc: Optional OC override

        Returns:
            status ok (also when some citations hit 429/timeouts: they are unverifiable), citations,
            by_verdict, upstream_calls (whole batch; one tools/call), rate_limited / budget_exhausted
            flags. Same law/article/case fetched once per call; after a 429 nothing more is sent.
            45-second budget per call: every upstream request is capped at the remaining budget
            (body included); precedents and core lookups run before the 헌재/overruling checks.
            Use batches of about 25; retry only unverifiable timeout / rate_limited /
            upstream_error / budget_exhausted citations.

        Examples:
            >>> citation_verdicts(citations=[{"law_name": "민법", "article": "839의2", "paragraph": 3, "quoted_numbers": ["3년"]}])
        """
        from .citation_verdicts import run_citation_verdicts
        from .constitutional import MAX_SCAN_LIMIT, run_constitutional_check
        from .precedent_status import _rows as _prec_rows, run_prec_status
        from .upstream_count import run_counted

        resolved_oc = resolve_oc(override_oc=oc)
        cache = get_cache()

        # #91 re-review: the result before the generic SLIM size guard (law_as_of's own SLIM fields are
        # still applied and reported in truncated_fields), so no staged signal is cut away
        _law_as_of_unguarded = getattr(law_as_of, "__wrapped__", law_as_of)

        def as_of_fn(who: str, d: str, art: str) -> dict:
            return _law_as_of_unguarded(law_name=who, as_of=d, article=art, oc=oc, type="JSON")

        def article_body(mst: str, eff: str, jo: str) -> dict:
            # #91: the whole eflaw body of (MST, 시행일) first. law_as_of already read it (a cache hit, no
            # request), and the JO lookup can answer an earlier 시행일's unit for a later 시행일 of a staged
            # MST. JO stays the fallback when the whole body is unavailable or holds no 조문 at all (a body
            # with 조문 but without this one answers "not found" like law_as_of, with no extra request).
            failed = _whole_body_failures.get()
            whole = {"status": "error"} if failed is not None and (str(mst), str(eff)) in failed else run_service(
                get_client=_get_client, target="eflaw", response_type="JSON",
                snake_params={"oc": resolved_oc, "target": "eflaw", "type": "JSON",
                              "mst": mst, "ef_yd": eff}, sections="full")
            if whole.get("status") == "ok":
                try:
                    has_units = bool(find_article_units(parse_law_payload(whole.get("raw_content", ""), "JSON")))
                except Exception:
                    has_units = False
                if has_units:
                    return whole
            res = run_service(get_client=_get_client, target="eflaw", response_type="JSON",
                              snake_params={"oc": resolved_oc, "target": "eflaw", "type": "JSON",
                                            "mst": mst, "ef_yd": eff, "jo": jo}, sections="full")
            if res.get("error_code") == ErrorCode.API_NOT_SUBSCRIBED:
                res = run_service(get_client=_get_client, target="law", response_type="JSON",
                                  snake_params={"oc": resolved_oc, "target": "law", "type": "JSON",
                                                "mst": mst, "jo": jo}, sections="full")
            return res

        def prec_lookup(form: str, display: int = 20, page: Optional[int] = None, sort: Optional[str] = None) -> dict:
            # same request (and cache key) as prec_status's target lookup; page/sort only for its wider pages (#153)
            snake = {"oc": resolved_oc, "target": "prec", "type": "JSON", "nb": form, "display": display}
            if page is not None:
                snake["page"] = page
            if sort:
                snake["sort"] = sort
            up = map_params_to_upstream(snake)
            resp = cache.get("prec", up)
            if resp is None:
                resp = _get_client().get("/DRF/lawSearch.do", up, "JSON")
                cache.put("prec", up, resp)
            if resp.get("status") != "ok":
                return resp
            try:
                body = json.loads(resp.get("raw_content") or "{}")
            except ValueError:
                return create_error_response(ErrorCode.UPSTREAM_ERROR, "prec 검색 응답을 해석할 수 없습니다.")
            root = next(iter(body.values())) if isinstance(body, dict) and body else None
            if not isinstance(root, dict) or "totalCnt" not in root:
                # {} / string root / truncated list: an upstream failure, never "case not found"
                return create_error_response(ErrorCode.UPSTREAM_ERROR, "prec 검색 응답에 목록(totalCnt)이 없습니다.")
            return {"status": "ok", "rows": _prec_rows(root), "total": root.get("totalCnt")}

        def prec_body(pid: str) -> dict:
            return run_service(get_client=_get_client, target="prec", response_type="JSON",
                               snake_params={"oc": resolved_oc, "target": "prec", "id": pid, "type": "JSON"},
                               sections="full")

        def prec_status_fn(pid: str) -> dict:
            return run_prec_status(get_client=_get_client, oc=resolved_oc, case_number=None, prec_id=pid)

        def constitutional_fn(name: str, num: int, branch: int) -> dict:
            # max_scan at the cap (12): fewer incomplete_search results (they make a citation ambiguous)
            return run_constitutional_check(get_client=_get_client, oc=resolved_oc, law_name=name,
                                            article=num, article_branch=branch, max_scan=MAX_SCAN_LIMIT,
                                            official=True)  # the name comes from law_as_of

        import time as _time
        from .citation_verdicts import BUDGET_S
        from .upstream_count import reset_deadline, set_deadline

        # every law.go.kr request of this call (law_as_of, 헌재, prec_status included) is capped at the
        # remaining budget by LawAPIClient, so the call ends near BUDGET_S even with a trickling body
        deadline_token = set_deadline(_time.monotonic() + BUDGET_S)
        failures_token = _whole_body_failures.set(set())
        try:
            out, n = run_counted(lambda: run_citation_verdicts(
                citations=citations, text=text, as_of=as_of, today=_today(),
                law_as_of=as_of_fn, fetch_article_body=article_body, prec_lookup=prec_lookup,
                prec_body=prec_body, prec_status=prec_status_fn, constitutional_check=constitutional_fn,
                check_constitutional=check_constitutional, check_overruling=check_overruling,
                resolve_alias=get_resolver().resolve, known_law_names=get_resolver().known_names(),
                budget_s=BUDGET_S))
        finally:
            _whole_body_failures.reset(failures_token)
            reset_deadline(deadline_token)
        out["upstream_calls"] = n
        return out

    # ==================== TOOL 18: detc_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def detc_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        gana: Optional[str] = None,
        sort: Optional[str] = None,
        date: Optional[int] = None,
        ed_yd: Optional[str] = None,
        nb: Optional[Union[str, int]] = None,
        pop_yn: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find Constitutional Court decisions by issue keyword or case number (헌재결정례 목록 조회).

        Which tool: detc_search lists rows; detc_service(id=<헌재결정례일련번호 from a row>) reads one. Was one article struck down? law_constitutional_check.

        Search scope: the default is full text (`search=2`, 본문 전문검색) because issue keywords
        ("재판청구권 제척기간") rarely occur in a decision name (measured on 870 searches: hit@20 for issue
        terms 0.00 with the old decision-name default, 0.82 with full text). Pass `search=1` for decision-name-only
        search (사건명). The result carries `search_applied` (`defaulted: true` when the default was used).
        `query="*"` (list/filter calls) sends no search scope.

        Row order: with `search=1` and no `sort`, a keyword query (not "*") is re-ranked by 사건명 relevance
        inside the first 100 upstream rows. A full-text search (`search=2`) keeps the upstream order (a title
        match says nothing about body relevance). Pass `sort` to keep upstream order with `search=1` too.

        Case number as query: `query="2013헌바1"` (exactly one 헌재 case number, nothing else; spaces such as
        "2013 헌바 1" are removed) is routed to `nb` with `query="*"` when `nb` is not given and `search` is
        omitted or 1 (the upstream rejects nb together with a query). The result has `query_routed_to_nb: true`
        and `routed_nb` (and no `search_applied`). Routing is an exact lookup, so it always requests display=100,
        page=1 (the routing note says so) because `nb` is a prefix match upstream: when
        exactly one row matches exactly, `ranked_data` keeps only it. Mixed text, a quoted phrase
        ('"2013헌바1"', full-text citation search) and an explicit `search=2` are not routed.

        Args:
            query: Search keyword (default "*" for all). An issue keyword searches the decision text.
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: Search scope (1=decision name, 2=full text). Default: 2 (full text) for a keyword
                query; other values are rejected
            gana: Dictionary search (ga, na, da, ...)
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"|"efasc"|"efdes"
            date: Final date (YYYYMMDD). The upstream ignores `date`, so it is sent as
                ed_yd=D~D and echoed in `filters_applied`; combining it with a different ed_yd is an error.
            ed_yd: Final date range (YYYYMMDD~YYYYMMDD)
            nb: One case number with year and code ("2022헌마1312"); a string, since the number carries
                Hangul. A comma list is rejected (upstream returns 0 rows). Digits only is a substring match.
                Use it with query="*" only: the upstream ignores nb when a query is sent, so that
                combination is a VALIDATION_ERROR.
            pop_yn: Popup flag ("Y" or "N")

        Returns:
            Search results with Constitutional Court decision list or error

        Examples:
            Search the decision text for an issue (full text by default):
            >>> detc_search(query="재판청구권 제척기간", display=10)

            Decision-name search only:
            >>> detc_search(query="벌금", search=1)

            One case number (routed to nb):
            >>> detc_search(query="2022헌마1312")

            Search by date:
            >>> detc_search(date=20150210)
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        page, display, capped = guards.cap_display(page, display)
        search, sort, gana, _ = guards.check_search_args("detc", search, sort, gana)
        if ed_yd:
            ed_yd = validate_date_range(ed_yd, "ed_yd")
        ed_yd, date_applied = guards.resolve_date_filter("detc", date, ed_yd)
        nb = guards.normalize_case_number(nb)
        routed_nb = None
        if not nb and search in (None, 1):
            routed_nb = prec_extras.sole_constitutional_case_number(query)
            if routed_nb:
                nb = routed_nb
                query = "*"
                display, page, capped = 100, 1, None  # routing is an exact lookup; nb is a prefix match upstream
        search_defaulted = False
        if search is None and query != "*" and not nb:
            search, search_defaulted = 2, True
        snake_params = {
            "oc": resolved_oc, "target": "detc", "type": type,
            "query": query, "display": display, "page": page,
        }
        if search and not routed_nb: snake_params["search"] = search
        if gana: snake_params["gana"] = gana
        if sort: snake_params["sort"] = sort
        if ed_yd: snake_params["ed_yd"] = ed_yd
        if nb:
            # the upstream ignores nb whenever `query` is sent, even "*" (measured: 38,739 rows instead of 1)
            if query.strip() not in ("", "*"):
                raise ToolValidationError(
                    "detc_search: nb와 query는 함께 쓸 수 없습니다 (업스트림은 query가 있으면 nb를 무시하고 전체를 돌려줍니다)",
                    hints=["사건번호만으로 조회하려면 query를 '*'로 두고 nb만 지정하세요"],
                )
            snake_params.pop("query")
            snake_params["nb"] = nb
        if pop_yn: snake_params["pop_yn"] = pop_yn
        response = run_search(
            get_client=_get_client, target="detc", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field=None if (sort or search == 2) else "사건명", list_type="items", item_category="detc",
            over_fetch_key="display",
        )
        guards.attach_filters_applied(response, date_applied)
        guards.check_nb_exactness(response, nb)
        if isinstance(response, dict) and response.get("status") == "ok":
            if search and not routed_nb:
                response["search_applied"] = {
                    "search": search, "scope": {1: "사건명", 2: "본문 전문검색"}[search],
                    "defaulted": search_defaulted}
            if routed_nb:
                response["query_routed_to_nb"] = True
                response["routed_nb"] = nb
                guards.add_notes(response, f"query={routed_nb!r}는 헌재 사건번호 하나라서 nb={nb!r}로 조회했습니다 "
                                 "(결정명 검색은 번호로 무관한 행을 돌려줍니다; nb는 업스트림에서 앞부분 일치라 "
                                 "정확 일치 확인을 위해 display=100, page=1로 조회했습니다). 본문에 이 번호가 인용된 결정을 찾으려면 query='\"사건번호\"', search=2를 쓰세요")
                rows = _ranked_rows(response, "Detc")
                if rows is not None:
                    exact = [r for r in rows if str(r.get("사건번호", "")).strip() == nb]
                    total = str(response.get("ranked_data", {}).get("totalCnt", "")).strip()
                    if not rows:
                        response["hints"] = [
                            "사건번호로 조회한 결과가 0건입니다: 헌재 결정례 DB에 수록되지 않은 사건이거나 번호가 다를 수 있습니다",
                            "이 번호를 인용한 결정을 찾으려면 detc_search(query='\"사건번호\"', search=2)를 사용하세요"]
                    elif not exact:
                        guards.add_notes(response, f"정확히 일치하는 사건번호 {nb!r}는 처음 100건의 접두 일치 행에 없습니다. "
                                         "번호를 확인하거나 nb로 page=2 이후를 조회하세요")
        return guards.add_warnings(response, capped, guards.nb_numeric_warning(nb))

    # ==================== TOOL 19: detc_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def detc_service(
        id: Union[str, int],
        lm: Optional[str] = None,
        sections: Optional[str] = None,
        offset: Optional[int] = None,
        max_chars: Optional[int] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Read one Constitutional Court decision: 판시사항, 결정요지, 심판대상조문, 전문 (헌재결정례 본문 조회).

        Which tool: the id is a 헌재결정례일련번호 from detc_search.

        Args:
            id: Constitutional Court decision sequence number (헌재결정례일련번호, not the search row number)
            lm: Decision name. Not sent when id is given (the upstream answers a title that is not exact
                with "일치하는 헌재결정례가 없습니다" even for a valid id); the response carries a neutral `notes` entry `lm_not_sent`.
            sections: "summary", "brief" or "full" (other values are rejected):
                - Omitted: a body of 20,000 characters or less comes back whole, exactly as before; a longer
                  body comes back as "brief". Check `full_body_chars` and `truncated` in the result.
                - "summary": every field except the body (전문), with the size fields below.
                - "brief": all other fields, the 주문 block, the first 6,000 characters of the body, `[…중략 N자…]`,
                  and the last 3,000 characters of the majority opinion. Separate opinions (반대/별개/보충의견)
                  are left out and counted in `full_opinions`.
                - "full": everything exactly as the upstream sent it (no paging parameters). Use it for
                  citation checks that need the whole text.
            offset: Start of a body page, in characters (Unicode code points; non-negative int). With sections "full" or
                omitted, offset and/or max_chars return one page of 전문 (cut back to a paragraph break) under a
                `[전문 시작~끝자 / 전체 N자 · 다수의견|반대의견|…|불명]` line; other fields only on the first page;
                `next_offset` is the value for the next call and is absent on the last page.
            max_chars: Page size in characters (Unicode code points), 1000..24000, default 20000 when paging.
            Size fields (summary, brief, paged results): `full_chars` (all text), `full_body_chars` (전문),
                `full_opinions` (absent: no separate opinions; object: counts and `chars` after the majority
                end; null: mentioned but not mappable) - all in characters, not bytes.
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Full Constitutional Court decision text or error

        Examples:
            >>> detc_service(id="58386")
            Check size first without the body (not for citing):
            >>> detc_service(id="58386", sections="summary")
            >>> detc_service(id="58386", sections="full", max_chars=20000)  # paged; follow next_offset
        """
        resolved_oc = resolve_oc(override_oc=oc)
        id = guards.require_id(id)
        sections, offset, max_chars = guards.validate_size_args(sections, offset, max_chars, type, "case")
        snake_params = {
            "oc": resolved_oc, "target": "detc",
            "id": id, "type": type,
        }
        response = run_service(get_client=_get_client, target="detc",
                          snake_params=snake_params, response_type=type,
                          sections=sections,
                          size_mode="case", offset=offset, max_chars=max_chars,
                          opinion_kind="detc", body_field="전문", page_drop_fields=("판시사항", "결정요지", "참조조문", "참조판례", "심판대상조문", "심판대상조문내용"),
                          full_text_fields=["전문"],
                          body_fields=["판시사항", "결정요지", "전문"])
        return guards.add_notes(dict(response), guards.LM_NOT_SENT_NOTE if lm else None)

    # ==================== TOOL 20: expc_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def expc_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        inq: Optional[Union[str, int]] = None,
        rpl: Optional[int] = None,
        gana: Optional[str] = None,
        itmno: Optional[int] = None,
        reg_yd: Optional[str] = None,
        expl_yd: Optional[str] = None,
        sort: Optional[str] = None,
        pop_yn: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find legal interpretations (official answers to questions about a law) by keyword (법령해석례 목록 조회).

        Which tool: expc_search lists rows; expc_service(id=<법령해석례일련번호 from a row>) reads one. A ministry's own first-instance answers: cgm_expc_search.

        Search scope: the default is full text (`search=2`, 본문 전문검색) because issue keywords
        ("겸직 허가") rarely occur in an interpretation title (measured on 870 searches: hit@20 for issue terms
        0.22 with the old title default, 0.79 with full text). Pass `search=1` for title-only search (안건명).
        The result carries `search_applied` (`defaulted: true` when the default was used). `query="*"`
        (list/filter calls) sends no search scope. There is no case-number parameter, so a case number as
        query is not routed.

        Row order: with `search=1` and no `sort`, a keyword query (not "*") is re-ranked by 안건명 relevance
        inside the first 100 upstream rows. A full-text search (`search=2`) keeps the upstream order. Pass `sort`
        to keep upstream order with `search=1` too.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20). **Recommend 50-100 for searches to ensure exact matches are found.**
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: 1=법령해석례명 (interpretation name), 2=본문검색 (full text). Default: 2 for a keyword query;
                other values are rejected
            inq: Inquiry organization CODE (질의기관코드, digits, e.g. 1290000 for 국방부; see 질의기관코드 in
                expc_search rows). Names are rejected with VALIDATION_ERROR: the upstream does not map a name to
                a code and returns unrelated rows.
            rpl: Reply organization code
            gana: Dictionary-style search (ga, na, da, ...)
            itmno: Item number (e.g., 13-0217 → 130217)
            reg_yd: Registration date range (YYYYMMDD~YYYYMMDD)
            expl_yd: Interpretation date range (YYYYMMDD~YYYYMMDD)
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"
            pop_yn: Popup mode - "Y" or "N"
            ctx: MCP context (injected automatically)

        Returns:
            Search results with legal interpretations list or error

        Examples:
            Search the interpretation text for an issue (full text by default):
            >>> expc_search(query="겸직 허가", display=10)

            Title-only search:
            >>> expc_search(query="임차", search=1, display=10, type="XML")

            Search by date range:
            >>> expc_search(query="자동차", expl_yd="20240101~20241231", type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        page, display, capped = guards.cap_display(page, display)
        search, sort, gana, _ = guards.check_search_args("expc", search, sort, gana)
        search_defaulted = False
        if search is None and query != "*":
            search, search_defaulted = 2, True
        inq = guards.validate_inq(inq)
        if reg_yd:
            reg_yd = validate_date_range(reg_yd, "reg_yd")
        if expl_yd:
            expl_yd = validate_date_range(expl_yd, "expl_yd")
        snake_params = {
            "oc": resolved_oc, "target": "expc", "type": type,
            "query": query, "display": display, "page": page,
        }
        if search: snake_params["search"] = search
        if inq: snake_params["inq"] = inq
        if rpl is not None: snake_params["rpl"] = rpl
        if gana: snake_params["gana"] = gana
        if itmno is not None: snake_params["itmno"] = itmno
        if reg_yd: snake_params["reg_yd"] = reg_yd
        if expl_yd: snake_params["expl_yd"] = expl_yd
        if sort: snake_params["sort"] = sort
        if pop_yn: snake_params["pop_yn"] = pop_yn
        # the title field of an expc row is 안건명 (there is no 사건명 key)
        response = run_search(
            get_client=_get_client, target="expc", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field=None if (sort or search == 2) else "안건명", list_type="items", item_category="expc",
            over_fetch_key="display",
        )
        if isinstance(response, dict) and response.get("status") == "ok" and search:
            response["search_applied"] = {
                "search": search, "scope": {1: "안건명", 2: "본문 전문검색"}[search],
                "defaulted": search_defaulted}
        return guards.add_warnings(response, capped)

    # ==================== TOOL 17: expc_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def expc_service(
        id: Union[str, int],
        lm: Optional[str] = None,
        sections: Optional[str] = None,
        offset: Optional[int] = None,
        max_chars: Optional[int] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Read one legal interpretation: 질의요지, 회답, 이유 (법령해석례 본문 조회).

        Which tool: the id is a 법령해석례일련번호 from expc_search.

        Args:
            id: Legal interpretation sequence number (법령해석례일련번호, required; not the search row number)
            lm: Legal interpretation name. Not sent when id is given (the upstream answers a title that is not
                exact with "일치하는 법령해석례가 없습니다" even for a valid id); the response carries a neutral `notes` entry `lm_not_sent`.
            sections: "summary", "brief" or "full" (other values are rejected):
                - Omitted: a body of 20,000 characters or less comes back whole, exactly as before; a longer
                  body comes back as "brief". Check `full_body_chars` and `truncated` in the result.
                - "summary": every field except the body (이유), with the size fields below.
                - "brief": all other fields, the 주문 block, the first 6,000 characters of the body, `[…중략 N자…]`,
                  and the last 3,000 characters of the majority opinion. Separate opinions (반대/별개/보충의견)
                  are left out and counted in `full_opinions`.
                - "full": everything exactly as the upstream sent it (no paging parameters). Use it for
                  citation checks that need the whole text.
            offset: Start of a body page, in characters (Unicode code points; non-negative int). With sections "full" or
                omitted, offset and/or max_chars return one page of 이유 (cut back to a paragraph break) under a
                `[이유 시작~끝자 / 전체 N자 · 다수의견|반대의견|…|불명]` line; other fields only on the first page;
                `next_offset` is the value for the next call and is absent on the last page.
            max_chars: Page size in characters (Unicode code points), 1000..24000, default 20000 when paging.
            Size fields (summary, brief, paged results): `full_chars` (all text), `full_body_chars` (이유),
                `full_opinions` (absent: no separate opinions; object: counts and `chars` after the majority
                end; null: mentioned but not mappable) - all in characters, not bytes.
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full legal interpretation text with question, answer, and reasoning or error

        Examples:
            Retrieve by ID:
            >>> expc_service(id="334617", type="XML")

            lm is not sent when id is given (the response notes `lm_not_sent`):
            >>> expc_service(id="315191", lm="여성가족부 - 건강가정기본법 제35조 제2항 관련", type="XML")
        """
        resolved_oc = resolve_oc(override_oc=oc)
        id = guards.require_id(id)
        sections, offset, max_chars = guards.validate_size_args(sections, offset, max_chars, type, "case")
        snake_params = {
            "oc": resolved_oc, "target": "expc",
            "id": id, "type": type,
        }
        response = run_service(get_client=_get_client, target="expc",
                          snake_params=snake_params, response_type=type,
                          sections=sections,
                          size_mode="case", offset=offset, max_chars=max_chars,
                          opinion_kind="plain", body_field="이유", page_drop_fields=("질의요지", "회답"),
                          full_text_fields=["이유"],
                          body_fields=["질의요지", "회답", "이유"])
        return guards.add_notes(dict(response), guards.LM_NOT_SENT_NOTE if lm else None)

    # ==================== TOOL 18: decc_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def decc_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        cls: Optional[str] = None,
        gana: Optional[str] = None,
        date: Optional[int] = None,
        dpa_yd: Optional[str] = None,
        rsl_yd: Optional[str] = None,
        sort: Optional[str] = None,
        pop_yn: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find administrative appeal decisions (행정심판 재결) by keyword or date (행정심판례 목록 조회).

        Which tool: decc_search lists rows; decc_service(id=<행정심판재결례일련번호 from a row>) reads one.

        Search scope: the default is full text (`search=2`, 본문 전문검색) because issue keywords
        ("영업정지 감경") rarely occur in a case name (measured on 870 searches: hit@20 for issue terms 0.01
        with the old case-name default, 0.42 with full text). Pass `search=1` for case-name-only search (사건명).
        The result carries `search_applied` (`defaulted: true` when the default was used). `query="*"`
        (list/filter calls) sends no search scope. There is no case-number parameter, so a case number as
        query is not routed.

        Row order: with `search=1` and no `sort`, a keyword query (not "*") is re-ranked by 사건명 relevance
        inside the first 100 upstream rows. A full-text search (`search=2`) keeps the upstream order. Pass `sort`
        to keep upstream order with `search=1` too.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: 1=사건명 (case name), 2=본문검색 (full text). Default: 2 for a keyword query;
                other values are rejected
            cls: Decision type filter (재결구분코드, digits, e.g. 429022; non-numeric values are rejected)
            gana: Dictionary search (ga, na, da, ...)
            date: Decision date (YYYYMMDD). The upstream ignores `date`, so it is sent as
                rsl_yd=D~D and echoed in `filters_applied`; combining it with a different rsl_yd is an error.
            dpa_yd: Disposition date range (YYYYMMDD~YYYYMMDD). The upstream 처분일자 is almost always empty
                (7 of 35,255 rows), so 0 rows does not mean there is no decision; the response warns (`dpa_yd_sparse`).
            rsl_yd: Decision date range (YYYYMMDD~YYYYMMDD)
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"
            pop_yn: Popup flag - "Y" or "N"
            ctx: MCP context (injected automatically)

        Returns:
            Search results with administrative appeal decisions list or error

        Examples:
            Search for all decisions:
            >>> decc_search(type="XML")

            Search the decision text for an issue (full text by default):
            >>> decc_search(query="영업정지 감경", display=10)

            Case-name search only:
            >>> decc_search(query="과징금", search=1, display=10, type="XML")

            Search by date range:
            >>> decc_search(rsl_yd="20200101~20201231", type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        page, display, capped = guards.cap_display(page, display)
        search, sort, gana, cls = guards.check_search_args("decc", search, sort, gana, cls)
        search_defaulted = False
        if search is None and query != "*":
            search, search_defaulted = 2, True
        if dpa_yd:
            dpa_yd = validate_date_range(dpa_yd, "dpa_yd")
        if rsl_yd:
            rsl_yd = validate_date_range(rsl_yd, "rsl_yd")
        rsl_yd, date_applied = guards.resolve_date_filter("decc", date, rsl_yd)
        snake_params = {
            "oc": resolved_oc, "target": "decc", "type": type,
            "query": query, "display": display, "page": page,
        }
        if search: snake_params["search"] = search
        if cls: snake_params["cls"] = cls
        if gana: snake_params["gana"] = gana
        if dpa_yd: snake_params["dpa_yd"] = dpa_yd
        if rsl_yd: snake_params["rsl_yd"] = rsl_yd
        if sort: snake_params["sort"] = sort
        if pop_yn: snake_params["pop_yn"] = pop_yn
        response = run_search(
            get_client=_get_client, target="decc", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field=None if (sort or search == 2) else "사건명", list_type="items", item_category="decc",
            over_fetch_key="display",
        )
        guards.attach_filters_applied(response, date_applied)
        if isinstance(response, dict) and response.get("status") == "ok" and search:
            response["search_applied"] = {
                "search": search, "scope": {1: "사건명", 2: "본문 전문검색"}[search],
                "defaulted": search_defaulted}
        return guards.add_warnings(response, capped, guards.DPA_YD_WARNING if dpa_yd else None)

    # ==================== TOOL 19: decc_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def decc_service(
        id: Union[str, int],
        lm: Optional[str] = None,
        sections: Optional[str] = None,
        offset: Optional[int] = None,
        max_chars: Optional[int] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Read one administrative appeal decision: 주문, 청구취지, 재결요지, 이유 (행정심판례 본문 조회).

        Which tool: the id is a 행정심판재결례일련번호 from decc_search.

        Args:
            id: Administrative appeal decision sequence number (행정심판재결례일련번호, required; not the search row number)
            lm: Decision name. Not sent when id is given (the upstream answers a title that is not exact
                with "일치하는 행정심판례가 없습니다" even for a valid id); the response carries a neutral `notes` entry `lm_not_sent`.
            sections: "summary", "brief" or "full" (other values are rejected):
                - Omitted: a body of 20,000 characters or less comes back whole, exactly as before; a longer
                  body comes back as "brief". Check `full_body_chars` and `truncated` in the result.
                - "summary": every field except the body (이유), with the size fields below.
                - "brief": all other fields, the 주문 block, the first 6,000 characters of the body, `[…중략 N자…]`,
                  and the last 3,000 characters of the majority opinion. Separate opinions (반대/별개/보충의견)
                  are left out and counted in `full_opinions`.
                - "full": everything exactly as the upstream sent it (no paging parameters). Use it for
                  citation checks that need the whole text.
            offset: Start of a body page, in characters (Unicode code points; non-negative int). With sections "full" or
                omitted, offset and/or max_chars return one page of 이유 (cut back to a paragraph break) under a
                `[이유 시작~끝자 / 전체 N자 · 다수의견|반대의견|…|불명]` line; other fields only on the first page;
                `next_offset` is the value for the next call and is absent on the last page.
            max_chars: Page size in characters (Unicode code points), 1000..24000, default 20000 when paging.
            Size fields (summary, brief, paged results): `full_chars` (all text), `full_body_chars` (이유),
                `full_opinions` (absent: no separate opinions; object: counts and `chars` after the majority
                end; null: mentioned but not mappable) - all in characters, not bytes.
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full administrative appeal decision text with details or error

        Examples:
            Retrieve by ID:
            >>> decc_service(id="243263", type="XML")

            lm is not sent when id is given (the response notes `lm_not_sent`):
            >>> decc_service(id="245011", lm="과징금 부과처분 취소청구", type="XML")
        """
        resolved_oc = resolve_oc(override_oc=oc)
        id = guards.require_id(id)
        sections, offset, max_chars = guards.validate_size_args(sections, offset, max_chars, type, "case")
        snake_params = {
            "oc": resolved_oc, "target": "decc",
            "id": id, "type": type,
        }
        response = run_service(get_client=_get_client, target="decc",
                          snake_params=snake_params, response_type=type,
                          sections=sections,
                          size_mode="case", offset=offset, max_chars=max_chars,
                          opinion_kind="plain", body_field="이유", page_drop_fields=("청구취지", "재결요지", "주문"),
                          full_text_fields=["이유"],
                          body_fields=["주문", "청구취지", "재결요지", "이유"])
        return guards.add_notes(dict(response), guards.LM_NOT_SENT_NOTE if lm else None)

    # ==================== PHASE 4: ARTICLE CITATION ====================

    # ==================== TOOL 24: article_citation ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    async def article_citation(
        mst: str,
        law_name: str,
        article: int,
        article_branch: int = 0,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        List the laws and articles one law article cites (조문 인용 조회).

        Which tool: for the article's own text use law_josub; this tool returns only what it cites.

        It parses the official hyperlinked citations from law.go.kr HTML pages,
        with zero API cost. "같은 법" and article lists are resolved heuristically
        (not guaranteed), so verify against the article text when it matters.
        It reads the version law.go.kr displays for this mst (returned as ef_yd); past
        versions carry few links, and `warnings` names mentions in the text without a link.

        The tool identifies:
        - External citations (references to other laws)
        - Internal citations (references within the same law)
        - Article, paragraph, and item level references

        Args:
            mst: Law MST code (법령일련번호) - get this from eflaw_search or law_search results
            law_name: Law name in Korean (e.g., "자본시장과 금융투자업에 관한 법률")
            article: Article number (조번호, e.g., 3 for 제3조)
            article_branch: Article branch number (조가지번호, e.g., 5 for 제35조의5, default 0)
            oc: Optional OC override (defaults to env var). With an OC, mst/law_name/article
                are verified against lawService first (mismatch -> VALIDATION_ERROR, missing
                article -> ARTICLE_NOT_FOUND); without one, verification is skipped and a
                warning is returned.

        Returns:
            Citation extraction result with:
            - success: Whether extraction succeeded
            - law_id: MST code
            - law_name: Law name
            - article: Article display (e.g., "제3조" or "제35조의5")
            - citation_count: Total number of citations found
            - citations: List of citation objects with target law, article, paragraph, item
            - internal_count: Number of same-law citations
            - external_count: Number of other-law citations

        Examples:
            Get citations from 자본시장법 제3조:
            >>> article_citation(
            ...     mst="268611",
            ...     law_name="자본시장과 금융투자업에 관한 법률",
            ...     article=3
            ... )

            Get citations from 저작권법 제35조의5 (article=35, article_branch=5):
            >>> article_citation(
            ...     mst="283335",
            ...     law_name="저작권법",
            ...     article=35,
            ...     article_branch=5
            ... )

        Workflow:
            1. First use eflaw_search(query="법명") to find the law and get MST
            2. Then use article_citation(mst=..., law_name=..., article=...) to get citations
            3. Optionally use eflaw_service to get the full article text
        """
        law_name = require_text(law_name, "law_name")
        # Import citation extractor
        from .citation import extract_article_citations

        # Validate required parameters
        if not mst:
            raise ValueError("mst (법령일련번호) is required")
        mst = str(mst).strip()
        if not re.fullmatch(r"\d+", mst):
            raise ValueError(
                f"mst must be the numeric 법령일련번호 from eflaw_search / law_search (got {mst!r})."
            )
        if not law_name:
            raise ValueError("law_name (법령명) is required")
        if article <= 0:
            raise ValueError("article must be a positive integer")

        # Citation extraction scrapes HTML (no OC needed), but the mst/law_name/article
        # triple is only verifiable upstream with an OC (lawService MST+JO).
        warnings: list[str] = []
        verify_info: dict = {}
        try:
            resolved_oc = resolve_oc(override_oc=oc)
        except ToolValidationError:
            raise  # invalid X-LexLink-OC header: report it instead of "no OC"
        except ValueError:
            resolved_oc = None
        if resolved_oc:
            error, verify_warnings = await asyncio.to_thread(
                _verify_citation_target, str(mst), law_name, article, article_branch, resolved_oc,
                verify_info,
            )
            if error:
                return error
            warnings.extend(verify_warnings)
        else:
            warnings.append(NO_OC_CITATION_WARNING)

        # Extract citations
        result = await extract_article_citations(
            mst=str(mst),
            law_name=law_name,
            article=article,
            article_branch=article_branch
        )
        result.pop("_upstream_requests", None)
        extractor_warnings = list(result.get("warnings") or [])
        if verify_info.get("name_verified"):
            # lawService already accepted law_name for this mst (official name or 약칭)
            extractor_warnings = [w for w in extractor_warnings
                                  if not w.startswith(f"law.go.kr에서 mst={mst}의 법령명은")]
        drf_ef_yd, page_ef_yd = verify_info.get("ef_yd"), result.get("ef_yd")
        if drf_ef_yd and page_ef_yd and drf_ef_yd != page_ef_yd and result.get("success"):
            note = (f"이 MST의 기본정보 시행일자는 {drf_ef_yd}이고 law.go.kr 화면은 시행일 {page_ef_yd} 버전을 "
                    f"보여 줍니다. 인용은 화면에 보이는 {page_ef_yd} 버전(ef_yd)에서 읽었습니다")
            today = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y%m%d")
            if page_ef_yd > today or drf_ef_yd <= today:
                warnings.append(note)
            else:
                # the usual case: the page shows the version in force, DRF names a staged date
                result["version_note"] = note
        if warnings or extractor_warnings:
            result["warnings"] = warnings + extractor_warnings
        else:
            result.pop("warnings", None)

        return result

    # ==================== TOOL 25: aiSearch ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def aiSearch(
        query: str,
        search: int = 0,
        display: int = 7,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Find law articles that match a plain-language question, with full article text (지능형 법령검색).

        ⭐ Use this FIRST when the user describes a situation instead of naming a law. Rows are
        candidates: confirm the article with law_josub (or law_as_of for a date) before citing.
        Returns FULL ARTICLE TEXT (조문내용), unlike eflaw_search (law list only).

        Best for: Natural language queries like "뺑소니 처벌", "음주운전 벌금"

        Args:
            query: Search query (natural language supported, e.g., "뺑소니 처벌")
            search: Search scope:
                - 0: 법령조문 (law articles, default)
                - 1: 법령 별표·서식 (law appendix/forms)
                - 2: 행정규칙 조문 (administrative rule articles)
                - 3: 행정규칙 별표·서식 (administrative rule appendix/forms)
            display: Rows (default 7; 50/100/200 work). Over the size limit, later rows become compact
                (identifiers + 조문내용_발췌; full text via law_josub), never dropped silently.
            page: Ignored: this tool cannot page (upstream returns page 1 again; `page_ignored` warning).
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            AI search results with full article text (법령조문 items with 조문내용)

        Example:
            >>> aiSearch(query="뺑소니 처벌", search=0)
            # Returns: 특정범죄 가중처벌 등에 관한 법률 제5조의3 (도주차량 운전자의 가중처벌)
        """
        query = require_text(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "aiSearch", "type": type,
            "query": query, "search": search, "display": display, "page": page,
        }
        result = run_search(
            get_client=_get_client, target="aiSearch", query=query,
            snake_params=snake_params, response_type=type, display=display,
        )
        if result.get("status") == "ok":
            rows = next((v for v in (result.get("ranked_data") or {}).values()
                         if isinstance(v, list)), [])
            low = low_relevance_warning(query, rows)
            if low:
                result["warnings"] = list(result.get("warnings") or []) + [low]
            try:
                paged = int(str(page).strip()) > 1
            except ValueError:
                paged = False
            if paged:
                guards.add_warnings(result, guards.AI_PAGE_IGNORED_WARNING)
                # page is ignored upstream, so "page past the last page" would contradict page_ignored
                hints = [h for h in (result.get("hints") or []) if h != NO_MORE_RESULTS_HINT]
                if hints:
                    result["hints"] = hints
                else:
                    result.pop("hints", None)
        return result

    # ==================== TOOL 26: aiRltLs_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def aiRltLs_search(
        query: str,
        search: int = 0,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        ⭐ PREFERRED TOOL for discovering related laws from vague topics.
        Use this when user wants to explore laws around a general subject.

        지능형 법령검색 시스템 연관법령 API (AI-powered related laws search).

        Finds laws semantically related to a given law name or keyword.

        Best for: Finding related laws like "민법" → 상법, 의료법, 소송촉진법

        Args:
            query: Law name or keyword to find related laws (e.g., "민법", "형법")
            search: Search scope:
                - 0: 법령조문 (law articles, default)
                - 1: 행정규칙조문 (administrative rule articles)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            List of semantically related law articles (법령조문 items)

        Example:
            >>> aiRltLs_search(query="민법")
            # Returns: 상법 제54조 (상사법정이율), 의료법 제50조 (「민법」의 준용), etc.
        """
        query = require_text(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "aiRltLs", "type": type,
            "query": query, "search": search,
        }
        return run_search(
            get_client=_get_client, target="aiRltLs", query=query,
            snake_params=snake_params, response_type=type, display=20,
        )

    # ==================== PHASE 7: EXTENDED LEGAL INFORMATION ====================

    # ==================== TOOL 27: ordin_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def ordin_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        nw: int = 1,
        search: int = 1,
        sort: Optional[str] = None,
        date: Optional[int] = None,
        ef_yd: Optional[str] = None,
        anc_yd: Optional[str] = None,
        anc_no: Optional[str] = None,
        org: Optional[str] = None,
        sborg: Optional[str] = None,
        knd: Optional[str] = None,
        rr_cls_cd: Optional[str] = None,
        ordin_fd: Optional[int] = None,
        gana: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find local ordinances (자치법규: 조례, 규칙) by name, text or local government (자치법규 목록 조회).

        Which tool: ordin_search lists rows; ordin_service(id=<자치법규ID>) or (mst=<자치법규일련번호>) reads one.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            nw: 1=현행 (current), 2=연혁 (historical), default 1
            search: 1=자치법규명 (ordinance name), 2=본문검색 (full text), default 1
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"
            date: Announcement date (YYYYMMDD)
            ef_yd: Effective date range (YYYYMMDD~YYYYMMDD)
            anc_yd: Announcement date range (YYYYMMDD~YYYYMMDD)
            anc_no: Announcement number
            org: Local government code filter (e.g., "6110000" for Seoul)
            sborg: Sub-organization code filter
            knd: Ordinance type code, passed to upstream as-is. Per the official guide
                (https://open.law.go.kr/LSO/openApi/guideResult.do?htmlName=ordinListGuide):
                30001=조례, 30002=규칙, 30003=훈령, 30004=예규, 30006=기타, 30010=고시,
                30011=의회규칙. Values 1/2/3 are NOT valid (live audit returned 0 rows);
                omit knd if unsure.
            rr_cls_cd: Revision type code, 제개정 종류 (rrClsCd; e.g. 300201 제정, per API reference)
            ordin_fd: Ordinance field code
            gana: Dictionary search (ga, na, da, ...)
            ctx: MCP context (injected automatically)

        Returns:
            Search results with local ordinance list or error

        Examples:
            Search for "서울시 건축 조례":
            >>> ordin_search(query="건축", org="6110000", knd="30001")

            Search current ordinances:
            >>> ordin_search(query="주차장", display=20, type="XML")
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        if ef_yd:
            ef_yd = validate_date_range(ef_yd, "ef_yd")
        if anc_yd:
            anc_yd = validate_date_range(anc_yd, "anc_yd")
        snake_params = {
            "oc": resolved_oc, "target": "ordin", "type": type,
            "query": query, "display": display, "page": page,
            "nw": nw, "search": search,
        }
        if sort: snake_params["sort"] = sort
        if date: snake_params["date"] = date
        if ef_yd: snake_params["ef_yd"] = ef_yd
        if anc_yd: snake_params["anc_yd"] = anc_yd
        if anc_no: snake_params["anc_no"] = anc_no
        if org: snake_params["org"] = org
        if sborg: snake_params["sborg"] = sborg
        if knd: snake_params["knd"] = knd
        if rr_cls_cd: snake_params["rr_cls_cd"] = rr_cls_cd
        if ordin_fd is not None: snake_params["ordin_fd"] = ordin_fd
        if gana: snake_params["gana"] = gana
        return run_search(
            get_client=_get_client, target="ordin", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="자치법규명", list_type="law",
            over_fetch_key="numOfRows",
        )

    # ==================== TOOL 28: ordin_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def ordin_service(
        id: Optional[Union[str, int]] = None,
        mst: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        verify_id: bool = False,
        ctx: Context = None,
    ) -> dict:
        """
        Read one local ordinance (자치법규 본문 조회).

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            id: 자치법규ID (either id or mst is required). NOT the 자치법규일련번호. A 일련번호 passed as id
                is NOT_FOUND, or returns a different ordinance when the same number is also some
                ordinance's 자치법규ID (measured: 2116749). Take the key from ordin_search: use
                `자치법규ID` as id, or `자치법규일련번호` as mst. Every ok response carries a `resolved`
                block (자치법규명, 지자체기관명, 자치법규ID, 자치법규일련번호): compare it with what you asked for.
            mst: 자치법규일련번호 (ordinance master/serial number; either id or mst is required)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML". `resolved` and `verify_id` need JSON or XML.
            verify_id: Default False (one upstream request). True also looks up mst=<id> (a second request, up to a
                full ordinance body) and reports `id_collision` / `id_is_serial_number` in `warnings` when the
                number is both an 자치법규ID and a 일련번호 (both are true; the result is what the id resolved to).
                With type=HTML it reports `id_check_undetermined`.
            ctx: MCP context (injected automatically)

        Returns:
            Full ordinance text or error

        Examples:
            Retrieve by ID:
            >>> ordin_service(id="000001", type="XML")

            Retrieve by MST:
            >>> ordin_service(mst="123456", type="XML")
        """
        (id, mst) = stringify_id(id, mst)
        if not id and not mst:
            raise ValueError("Either 'id' or 'mst' parameter is required")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "ordin", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        response = run_service(get_client=_get_client, target="ordin",
                          snake_params=snake_params, response_type=type)
        if response.get("status") == "ok":
            response = dict(response)
            response["resolved"] = guards.ordin_resolved(response.get("raw_content"), type)
        if verify_id and id and not mst and re.fullmatch(r"[0-9]+", id):
            # the same number can be one ordinance's 자치법규ID and another's 일련번호: look it up as mst too
            def probe():
                probe_params = map_params_to_upstream(
                    {"oc": resolved_oc, "target": "ordin", "type": "JSON", "mst": id})
                return _get_client().get("/DRF/lawService.do", probe_params, "JSON")
            response = guards.check_ordin_id_collision(dict(response), id, type, probe)
        return response

    # ==================== TOOL 29: ordinLsCon_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def ordinLsCon_search(
        query: Optional[str] = None,
        law_id: Optional[Union[str, int]] = None,
        org: Optional[Union[str, int]] = None,
        display: int = 20,
        page: int = 1,
        sort: Optional[str] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Search ordinances linked to national laws (자치법규 기준 법령 연계 목록 조회).

        One tool, three modes — pass EXACTLY ONE of query / law_id / org:
          - query  → lawSearch.do?target=lnkOrd   : linked ordinances whose name
                     matches the keyword (e.g. "주차장")
          - law_id → lawSearch.do?target=lnkLsOrd : ordinances that implement /
                     reference the statute with that 법령ID (e.g. "001823")
          - org    → lawSearch.do?target=lnkOrg   : ordinances of a local
                     government (지자체 code, e.g. "3270000" 부산 동구); each item
                     also carries the linked 법령ID / 법령명한글

        Results use root OrdinSearch (lnkOrgSearch for org mode) with list key
        `law`; items hold 자치법규ID, 자치법규일련번호, 자치법규명, 자치법규종류,
        공포일자, 공포번호, 시행일자, 제개정구분명. Use ordin_service(id=자치법규ID)
        for the full ordinance text.

        Args:
            query: Ordinance name keyword (mode lnkOrd)
            law_id: 법령ID of a statute (mode lnkLsOrd, upstream param knd)
            org: Local-government code (mode lnkOrg, upstream param org)
            display: Number of results (max 100, default 20)
            page: Page number (1-based, default 1)
            sort: lasc/ldes (name), dasc/ddes (공포일자), nasc/ndes (공포번호),
                  efasc/efdes (시행일자) — documented for lnkOrd
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Search results (ranked_data) with the ordinance list, or a
            VALIDATION_ERROR when zero or more than one mode argument is given.

        Examples:
            >>> ordinLsCon_search(query="주차장", display=2)
            >>> ordinLsCon_search(law_id="001823", display=2)
            >>> ordinLsCon_search(org="3270000", display=2)
        """
        from .linkage import select_ordin_link_mode

        (law_id, org) = stringify_id(law_id, org)
        target, mode_params, ranking_query = select_ordin_link_mode(query, law_id, org)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": target, "type": type,
            "display": display, "page": page, **mode_params,
        }
        if sort: snake_params["sort"] = sort
        # Only lnkOrd has a keyword to rank by; "*" disables ranking for the
        # knd/org modes so upstream `display` is passed through untouched.
        return run_search(
            get_client=_get_client, target=target, query=ranking_query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="자치법규명", list_type="law",
            over_fetch_key="display",
        )

    # ==================== TOOL 30: trty_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def trty_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        sort: Optional[str] = None,
        gana: Optional[str] = None,
        eft_yd: Optional[str] = None,
        conc_yd: Optional[str] = None,
        cls: Optional[int] = None,
        nat_cd: Optional[int] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search international treaties (조약 목록 조회).

        This tool searches Korean international treaties concluded and
        in effect with foreign countries and international organizations.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: Search type (1=조약명, 2=본문검색)
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"
            gana: Dictionary search (ga, na, da, ...)
            eft_yd: Effective date range (YYYYMMDD~YYYYMMDD)
            conc_yd: Conclusion date range (YYYYMMDD~YYYYMMDD)
            cls: Treaty type - 1=양자 (bilateral), 2=다자 (multilateral)
            nat_cd: Country code filter
            ctx: MCP context (injected automatically)

        Returns:
            Search results with treaty list or error

        Examples:
            Search bilateral treaties with the US:
            >>> trty_search(query="미합중국", cls=1)

            Search multilateral treaties:
            >>> trty_search(cls=2, display=20)
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        if eft_yd:
            eft_yd = validate_date_range(eft_yd, "eft_yd")
        if conc_yd:
            conc_yd = validate_date_range(conc_yd, "conc_yd")
        snake_params = {
            "oc": resolved_oc, "target": "trty", "type": type,
            "query": query, "display": display, "page": page,
        }
        if search is not None: snake_params["search"] = search
        if sort: snake_params["sort"] = sort
        if gana: snake_params["gana"] = gana
        if eft_yd: snake_params["eft_yd"] = eft_yd
        if conc_yd: snake_params["conc_yd"] = conc_yd
        if cls is not None: snake_params["cls"] = cls
        if nat_cd is not None: snake_params["nat_cd"] = nat_cd
        return run_search(
            get_client=_get_client, target="trty", query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="조약명", list_type="items", item_category="trty",
            over_fetch_key="display",
        )

    # ==================== TOOL 31: trty_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def trty_service(
        id: Union[str, int],
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve treaty full text (조약 본문 조회).

        This tool retrieves the complete text of a Korean international treaty.

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            id: Treaty sequence number (조약일련번호, required)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full treaty text with details or error

        Examples:
            Retrieve a treaty by ID:
            >>> trty_service(id="123")
        """
        if not id:
            raise ValueError("'id' parameter is required")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "trty", "type": type,
            "id": str(id),
        }
        return run_service(get_client=_get_client, target="trty",
                          snake_params=snake_params, response_type=type,
                          body_fields=["조약내용"])

    # ==================== TOOL 32: lstrm_ai_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lstrm_ai_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Find legal terms related to a word, with links to related terms and articles (법령용어 AI 조회).

        Rows carry 법령용어명, 동음이의어존재여부 and links (용어간관계링크, 조문간관계링크), NOT definitions.
        Which tool: for a definition use lstrm_search + lstrm_service; to follow the links use
        lstrm_rlt_search / lstrm_rlt_jo_search.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Search results or error
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lstrmAI", "type": type,
            "query": query, "display": display, "page": page,
        }
        return run_search(
            get_client=_get_client, target="lstrmAI", query=query,
            snake_params=snake_params, response_type=type, display=display,
        )

    # ==================== TOOL 33: dlytrm_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def dlytrm_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Search everyday terms (일상용어 조회).

        This tool searches plain-language (everyday) terms and their legal
        equivalents, helping bridge common language with formal legal terminology.

        Args:
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Search results or error
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "dlytrm", "type": type,
            "query": query, "display": display, "page": page,
        }
        return run_search(
            get_client=_get_client, target="dlytrm", query=query,
            snake_params=snake_params, response_type=type, display=display,
        )

    # ==================== TOOL 34: lstrm_rlt_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lstrm_rlt_search(
        query: Optional[str] = None,
        mst: Optional[Union[str, int]] = None,
        trm_rlt_cd: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Legal term → everyday term linkage (법령용어-일상용어 연계 조회).

        Calls lawService.do?target=lstrmRlt (a lookup, not a paged search).
        Given a legal term, returns the everyday terms it is linked to with
        the relation type (동의어/반의어/상위어/하위어/연관어), plus follow-up
        links (dlytrmRlt MST, dlytrm query). Root key: lstrmRltService.

        Args:
            query: Exact legal term, e.g. "공정한이용" (required unless mst given)
            mst: Legal-term 일련번호 (MST) from a previous linkage result,
                 e.g. "1470403" (alternative to query)
            trm_rlt_cd: Optional 용어관계코드 filter — 140301 동의어, 140302 반의어,
                 140303 상위어, 140304 하위어, 140305 연관어 (Korean names accepted)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML"

        Note: display/page are not supported by this upstream endpoint.

        Returns:
            Response with raw_content plus parsed_data (검색결과개수, 법령용어 →
            연계용어[]) or a structured error.

        Examples:
            >>> lstrm_rlt_search(query="공정한이용")
            >>> lstrm_rlt_search(mst="1470403", trm_rlt_cd="140305")
        """
        from .linkage import attach_parsed_data, require_query_or_mst, validate_trm_rlt_cd

        (mst,) = stringify_id(mst)
        require_query_or_mst(query, mst, "lstrm_rlt_search")
        trm_rlt_cd = validate_trm_rlt_cd(trm_rlt_cd)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "lstrmRlt", "type": type}
        if query: snake_params["query"] = query
        if mst: snake_params["mst"] = mst
        if trm_rlt_cd: snake_params["trm_rlt_cd"] = trm_rlt_cd
        response = run_service(get_client=_get_client, target="lstrmRlt",
                               snake_params=snake_params, response_type=type)
        return attach_parsed_data(response, type)

    # ==================== TOOL 35: dlytrm_rlt_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def dlytrm_rlt_search(
        query: Optional[str] = None,
        mst: Optional[Union[str, int]] = None,
        trm_rlt_cd: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Everyday term → legal term linkage (일상용어-법령용어 연계 조회).

        Calls lawService.do?target=dlytrmRlt (a lookup, not a paged search).
        Given an everyday word, returns the formal legal terms it maps to with
        the relation type (동의어/반의어/상위어/하위어/연관어) and follow-up links
        (lstrmRlt MST, lstrmRltJo MST). Root key: dlytrmRltService.

        Args:
            query: Exact everyday term, e.g. "월세" (required unless mst given)
            mst: Everyday-term 일련번호 (MST) from a previous result (alternative to query)
            trm_rlt_cd: Optional 용어관계코드 filter — 140301 동의어, 140302 반의어,
                 140303 상위어, 140304 하위어, 140305 연관어 (Korean names accepted)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML"

        Note: display/page are not supported by this upstream endpoint.

        Returns:
            Response with raw_content plus parsed_data (검색결과개수, 일상용어 →
            연계용어[]) or a structured error.

        Examples:
            >>> dlytrm_rlt_search(query="월세")
            >>> dlytrm_rlt_search(query="월세", trm_rlt_cd="동의어")
        """
        from .linkage import attach_parsed_data, require_query_or_mst, validate_trm_rlt_cd

        (mst,) = stringify_id(mst)
        require_query_or_mst(query, mst, "dlytrm_rlt_search")
        trm_rlt_cd = validate_trm_rlt_cd(trm_rlt_cd)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "dlytrmRlt", "type": type}
        if query: snake_params["query"] = query
        if mst: snake_params["mst"] = mst
        if trm_rlt_cd: snake_params["trm_rlt_cd"] = trm_rlt_cd
        response = run_service(get_client=_get_client, target="dlytrmRlt",
                               snake_params=snake_params, response_type=type)
        return attach_parsed_data(response, type)

    # ==================== TOOL 36: lstrm_rlt_jo_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lstrm_rlt_jo_search(
        query: Optional[str] = None,
        mst: Optional[Union[str, int]] = None,
        offset: int = 0,
        limit: Optional[int] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Legal term → article linkage (법령용어-조문 연계 조회).

        Calls lawService.do?target=lstrmRltJo (one lookup; no upstream display/page).
        Given a legal term, returns the law articles that define or use it:
        법령명, 조번호 (4 digits), 조가지번호 (2 digits), 용어구분, 조문내용.

        Args:
            query: Exact legal term, e.g. "공정한이용" (required unless mst given)
            mst: Legal-term 일련번호 (MST), e.g. "1470403" (alternative to query)
            offset: First 연계법령 row to return (0-based; pages the nested list locally)
            limit: Max 연계법령 rows. A size cut sets next={offset, limit}
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML"

        Returns:
            parsed_data (검색결과개수, 법령용어 → 연계법령[]) or a structured error.

        Examples:
            >>> lstrm_rlt_jo_search(query="공정한이용")
        """
        from .linkage import attach_parsed_data, page_linked_rows, require_query_or_mst, validate_offset_limit

        (mst,) = stringify_id(mst)
        require_query_or_mst(query, mst, "lstrm_rlt_jo_search")
        offset, limit = validate_offset_limit(offset, limit)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "lstrmRltJo", "type": type}
        if query: snake_params["query"] = query
        if mst: snake_params["mst"] = mst
        response = run_service(get_client=_get_client, target="lstrmRltJo",
                               snake_params=snake_params, response_type=type)
        response = add_no_results_guidance(attach_parsed_data(response, type))
        return page_linked_rows(response, offset, limit)

    # ==================== TOOL 37: jo_rlt_lstrm_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def jo_rlt_lstrm_search(
        jo: Union[str, int],
        query: Optional[str] = None,
        law_id: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Article → legal term linkage (조문-법령용어 연계 조회).

        Calls lawService.do?target=joRltLstrm (a lookup, not a paged search).
        Given a law (name or 법령ID) and an article, returns the legal terms
        selected in that article: 법령용어명, 용어구분 (선정용어/핵심용어),
        용어구분코드, plus lstrmRlt / lstrmRltJo follow-up links.
        Root key: joRltLstrmService.

        Args:
            jo: Article (REQUIRED). Write the number as is: "35", "35의5", "제35조의5" (preferred). The
                6-digit upstream code "003505" (4-digit article + 2-digit branch) is also accepted but error-prone.
            query: Law name, e.g. "저작권법" (required unless law_id given)
            law_id: 법령ID of the law (upstream param ID; alternative to query)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML"

        Note: display/page are not supported by this upstream endpoint.

        Returns:
            Response with raw_content, parsed_data (검색결과개수, 법령조문 →
            연계용어[]) and the normalized `jo` code, or a structured error.

        Examples:
            >>> jo_rlt_lstrm_search(query="저작권법", jo="35의5")
            >>> jo_rlt_lstrm_search(law_id="001823", jo="3")  # "003505" (제35조의5) also accepted
        """
        from ._helpers import ToolValidationError
        from .linkage import attach_parsed_data, normalize_jo_code

        (law_id,) = stringify_id(law_id)
        jo_code = normalize_jo_code(jo)
        if (not query or query.strip() in ("", "*")) and not law_id:
            raise ToolValidationError(
                "jo_rlt_lstrm_search: provide 'query' (law name) or 'law_id' (법령ID)",
                hints=[
                    "query='저작권법', jo='35의5'",
                    "law_id='001823', jo='3'",
                ],
            )
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "joRltLstrm", "type": type, "jo": jo_code}
        if query: snake_params["query"] = query
        if law_id: snake_params["id"] = law_id
        response = run_service(get_client=_get_client, target="joRltLstrm",
                               snake_params=snake_params, response_type=type)
        response = attach_parsed_data(response, type)
        if response.get("status") == "ok":
            response["jo"] = jo_code
        return response

    # ==================== TOOL 38: ls_rlt_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def ls_rlt_search(
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Related law search (관련법령 조회).

        This tool searches for laws related to a given query term. Part of the
        법령정보 지식베이스, it identifies associations between laws based on
        shared subject matter or cross-references.

        The upstream matches the EXACT law name only (measured: "민법" finds 민법's related laws,
        "민", "자동차", "주택임대차" return nothing). Find the official name with law_search first.

        Args:
            query: Exact official law name (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Search results or error
        """
        query = reject_blank(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lsRlt", "type": type,
            "query": query, "display": display, "page": page,
        }
        response = run_search(
            get_client=_get_client, target="lsRlt", query=query,
            snake_params=snake_params, response_type=type, display=display,
        )
        if response.get("warning") == "no_results":
            response["hints"] = list(response.get("hints") or []) + [guards.LS_RLT_EXACT_NAME_HINT]
        return response

    # ==================== TASK 12: 위원회 결정문 ====================

    # Committee target code mapping
    COMMITTEE_CODES = {
        "개인정보보호위원회": "ppc",
        "고용보험심사위원회": "eiac",
        "공정거래위원회": "ftc",
        "국민권익위원회": "acr",
        "금융위원회": "fsc",
        "노동위원회": "nlrc",
        "방송미디어통신위원회": "kcc",
        "산업재해보상보험재심사위원회": "iaciac",
        "중앙토지수용위원회": "oclt",
        "중앙환경분쟁조정위원회": "ecc",
        "증권선물위원회": "sfc",
        "국가인권위원회": "nhrck",
    }

    # ==================== TOOL 39: committee_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def committee_search(
        committee: str,
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        sort: Optional[str] = None,
        gana: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search committee decisions (위원회 결정문 목록 조회).

        Search decisions from Korean government committees.

        Args:
            committee: Committee name in Korean. Valid values:
                개인정보보호위원회, 고용보험심사위원회, 공정거래위원회,
                국민권익위원회, 금융위원회, 노동위원회, 방송미디어통신위원회,
                산업재해보상보험재심사위원회, 중앙토지수용위원회,
                중앙환경분쟁조정위원회, 증권선물위원회, 국가인권위원회
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: 1=안건명 (case name), 2=본문검색 (full text)
            sort: Sort order
            gana: Dictionary search
            ctx: MCP context (injected automatically)

        Returns:
            Committee decision list or error

        Examples:
            Search 공정거래위원회 decisions:
            >>> committee_search(committee="공정거래위원회", query="담합")
        """
        query = reject_blank(query, "query")
        target = COMMITTEE_CODES.get(committee)
        if not target:
            valid = ", ".join(COMMITTEE_CODES.keys())
            raise ValueError(f"Invalid committee: '{committee}'. Valid values: {valid}")

        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": target, "type": type,
            "query": query, "display": display, "page": page,
        }
        if search: snake_params["search"] = search
        if sort: snake_params["sort"] = sort
        if gana: snake_params["gana"] = gana

        return run_search(
            get_client=_get_client, target=target, query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field="안건명", list_type="items", item_category=target,
            over_fetch_key="display",
        )

    # ==================== TOOL 40: committee_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def committee_service(
        committee: str,
        id: Union[str, int],
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve committee decision full text (위원회 결정문 본문 조회).

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            committee: Committee name (same values as committee_search)
            id: Decision serial number (결정문일련번호)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full decision text or error
        """
        target = COMMITTEE_CODES.get(committee)
        if not target:
            valid = ", ".join(COMMITTEE_CODES.keys())
            raise ValueError(f"Invalid committee: '{committee}'. Valid values: {valid}")

        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": target,
            "id": str(id), "type": type,
        }
        response = run_service(get_client=_get_client, target=target,
                               snake_params=snake_params, response_type=type)
        # Unknown ids come back as 200 with every field the literal "null"/blank
        if (response.get("status") == "ok" and isinstance(response.get("raw_content"), str)
                and body_is_all_null(response["raw_content"], type, str(id))):
            return create_error_response(
                ErrorCode.NOT_FOUND,
                f"{committee} 결정문일련번호 {id}에 해당하는 결정문이 없습니다 (본문 필드가 모두 비어 있음).",
                hints=["committee_search 결과의 실제 결정문일련번호를 사용하세요"],
            )
        return response

    # ==================== TASK 13: 중앙부처 1차 해석 ====================

    # Ministry/tribunal code tables and target builders live in agency_codes.py
    # (upstream target is "{code}CgmExpc", e.g. moelCgmExpc — NOT "cgmExpc{Code}").
    from .agency_codes import (
        MINISTRY_CODES, MINISTRIES_LIST_ONLY, TRIBUNAL_CODES,
        CGM_EXPC_LIST_KEY, CGM_EXPC_TITLE_FIELD,
        SPECIAL_DECC_LIST_KEY, SPECIAL_DECC_TITLE_FIELD,
        resolve_ministry, valid_ministry_names,
        cgm_expc_target, special_decc_target, enforce_display,
    )
    from ._helpers import ToolValidationError

    # ==================== TOOL 41: cgm_expc_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def cgm_expc_search(
        ministry: str,
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        sort: Optional[str] = None,
        gana: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Find a central ministry's first-instance law interpretations (중앙부처 1차 해석 목록 조회).

        Which tool: cgm_expc_search lists rows; cgm_expc_service(ministry, id=<법령해석일련번호>) reads one.
        법제처 interpretations (법령해석례) are expc_search.

        Args:
            ministry: Ministry name in Korean. Valid values:
                고용노동부, 국토교통부, 재정경제부, 해양수산부, 행정안전부,
                기후에너지환경부, 관세청, 국세청, 교육부, 과학기술정보통신부,
                국가보훈부, 국방부, 농림축산식품부, 문화체육관광부, 법무부,
                보건복지부, 산업통상부, 성평등가족부, 외교부, 중소벤처기업부,
                통일부, 법제처, 식품의약품안전처, 인사혁신처, 기상청,
                국가유산청, 농촌진흥청, 경찰청, 방위사업청, 병무청, 산림청,
                소방청, 재외동포청, 조달청, 질병관리청, 국가데이터처,
                지식재산처, 해양경찰청, 행정중심복합도시건설청
                (former names such as 기획재정부 → 재정경제부 are accepted as aliases)
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: 1=사건명 (case name), 2=본문검색 (full text)
            sort: Sort order
            gana: Dictionary search
            ctx: MCP context (injected automatically)

        Returns:
            Ministry interpretation list or error. Each item has 안건명, 법령해석일련번호
            (use as `id` for cgm_expc_service), 해석기관명, 해석일자, 법령해석상세링크.
            For 재정경제부/국세청 only this list exists upstream — follow 법령해석상세링크
            for the text instead of cgm_expc_service.

        Examples:
            Search 고용노동부 interpretations:
            >>> cgm_expc_search(ministry="고용노동부", query="퇴직금")
        """
        query = reject_blank(query, "query")
        canonical = resolve_ministry(ministry)
        if not canonical:
            raise ValueError(
                f"Invalid ministry: '{ministry}'. Valid values: {valid_ministry_names()}"
            )
        code = MINISTRY_CODES[canonical]

        target = cgm_expc_target(code)
        resolved_oc = resolve_oc(override_oc=oc)
        # the upstream serves at most 100 rows a page without saying so (display=150 -> 100, #106 review)
        page, display, capped = guards.cap_display(page, display)
        snake_params = {
            "oc": resolved_oc, "target": target, "type": type,
            "query": query, "display": display, "page": page,
        }
        if search: snake_params["search"] = search
        if sort: snake_params["sort"] = sort
        if gana: snake_params["gana"] = gana

        # Response root is "CgmExpc", list key "cgmExpc" (same for every ministry)
        response = run_search(
            get_client=_get_client, target=target, query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field=CGM_EXPC_TITLE_FIELD, list_type="items",
            item_category=CGM_EXPC_LIST_KEY, over_fetch_key="display",
            finalize_ids=False,
        )
        # Never leak the 100-row over-fetch, even if ranking didn't run
        response = enforce_display(response, display, CGM_EXPC_LIST_KEY)
        # After enforce_display: its raw_content rewrite must keep the upstream ids
        return guards.add_warnings(rename_row_ids_to_rank(response), capped)

    # ==================== TOOL 42: cgm_expc_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def cgm_expc_service(
        ministry: str,
        id: Union[str, int],
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Read one ministry interpretation: 질의요지, 회답, 이유 (중앙부처 1차 해석 본문 조회).

        Which tool: the id is a 법령해석일련번호 from cgm_expc_search, with the same ministry.

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            ministry: Ministry name (same values as cgm_expc_search).
                Not available for 재정경제부 and 국세청 — upstream provides no
                full-text API for them (list only; see 법령해석상세링크 in search results).
            id: Interpretation serial number (법령해석일련번호 from cgm_expc_search)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full interpretation text (root CgmExpcService: 안건명, 질의요지, 회답, 이유 ...) or error
        """
        canonical = resolve_ministry(ministry)
        if not canonical:
            raise ValueError(
                f"Invalid ministry: '{ministry}'. Valid values: {valid_ministry_names()}"
            )
        if canonical in MINISTRIES_LIST_ONLY:
            raise ToolValidationError(
                f"'{canonical}' provides the interpretation list API only; law.go.kr has no "
                f"full-text (본문) API for this ministry, so cgm_expc_service cannot be used.",
                hints=[
                    f"Use cgm_expc_search(ministry='{canonical}', ...) to list interpretations.",
                    "Each list item's 법령해석상세링크 points to the ministry's own site "
                    "(taxlaw.nts.go.kr) where the full text is published.",
                    f"Ministries without full text: {', '.join(sorted(MINISTRIES_LIST_ONLY))}.",
                ],
            )
        code = MINISTRY_CODES[canonical]

        target = cgm_expc_target(code)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": target,
            "id": str(id), "type": type,
        }
        return run_service(get_client=_get_client, target=target,
                          snake_params=snake_params, response_type=type,
                          body_fields=["질의요지", "회답", "이유"])

    # ==================== TASK 14: 특별행정심판 ====================

    # TRIBUNAL_CODES ({code}SpecialDecc pattern) imported from agency_codes above.

    # ==================== TOOL 43: special_decc_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def special_decc_search(
        tribunal: str,
        query: str = "*",
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        search: Optional[int] = None,
        sort: Optional[str] = None,
        gana: Optional[str] = None,
        cls: Optional[str] = None,
        date: Optional[int] = None,
        dpa_yd: Optional[str] = None,
        rsl_yd: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Search special administrative appeal decisions (특별행정심판 목록 조회).

        Search decisions from Korean special administrative appeal tribunals.

        Args:
            tribunal: Tribunal name in Korean. Valid values:
                조세심판원, 해양안전심판원, 국민권익위원회,
                인사혁신처 소청심사위원회
            query: Search keyword (default "*")
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            search: 1=사건명 (case name), 2=본문검색 (full text); other values are rejected
            sort: Sort order - "lasc"|"ldes"|"dasc"|"ddes"|"nasc"|"ndes"
            gana: Dictionary search
            cls: 재결례유형 (재결구분코드, digits, e.g. 429150 for 조세; non-numeric values are rejected)
            date: Resolution date (YYYYMMDD). The upstream ignores `date`, so it is sent as
                rsl_yd=D~D and echoed in `filters_applied`; combining it with a different rsl_yd is an error.
            dpa_yd: Disposition date range (YYYYMMDD~YYYYMMDD). The upstream 처분일자 is empty for nearly all
                rows (ttSpecialDecc: 0 of 141,314), so 0 rows does not mean there is no decision (`dpa_yd_sparse`).
            rsl_yd: Resolution date range (YYYYMMDD~YYYYMMDD)
            ctx: MCP context (injected automatically)

        Returns:
            Special appeal decision list or error

        Examples:
            Search 조세심판원 decisions:
            >>> special_decc_search(tribunal="조세심판원", query="부가가치세")
        """
        query = reject_blank(query, "query")
        code = TRIBUNAL_CODES.get(tribunal)
        if not code:
            valid = ", ".join(TRIBUNAL_CODES.keys())
            raise ValueError(f"Invalid tribunal: '{tribunal}'. Valid values: {valid}")

        target = special_decc_target(code)
        resolved_oc = resolve_oc(override_oc=oc)
        page, display, capped = guards.cap_display(page, display)
        search, sort, gana, cls = guards.check_search_args("special_decc", search, sort, gana, cls)
        if dpa_yd:
            dpa_yd = validate_date_range(dpa_yd, "dpa_yd")
        if rsl_yd:
            rsl_yd = validate_date_range(rsl_yd, "rsl_yd")
        rsl_yd, date_applied = guards.resolve_date_filter("special_decc", date, rsl_yd)
        snake_params = {
            "oc": resolved_oc, "target": target, "type": type,
            "query": query, "display": display, "page": page,
        }
        if search: snake_params["search"] = search
        if sort: snake_params["sort"] = sort
        if gana: snake_params["gana"] = gana
        if cls: snake_params["cls"] = cls
        if dpa_yd: snake_params["dpa_yd"] = dpa_yd
        if rsl_yd: snake_params["rsl_yd"] = rsl_yd

        # Response root is "Decc", list key "decc" — not the target name
        response = run_search(
            get_client=_get_client, target=target, query=query,
            snake_params=snake_params, response_type=type, display=display,
            ranking_field=None if sort else SPECIAL_DECC_TITLE_FIELD, list_type="items",
            item_category=SPECIAL_DECC_LIST_KEY, over_fetch_key="display",
            finalize_ids=False,
        )
        # Never leak the 100-row over-fetch, even if ranking didn't run
        response = enforce_display(response, display, SPECIAL_DECC_LIST_KEY)
        # After enforce_display: its raw_content rewrite must keep the upstream ids
        response = rename_row_ids_to_rank(response)
        guards.attach_filters_applied(response, date_applied)
        return guards.add_warnings(response, capped, guards.DPA_YD_WARNING if dpa_yd else None)

    # ==================== TOOL 44: special_decc_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def special_decc_service(
        tribunal: str,
        id: Union[str, int],
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Retrieve special administrative appeal decision full text (특별행정심판 본문 조회).

        ⚠️ 응답이 클 수 있고 크기 제어 옵션 없음.

        Args:
            tribunal: Tribunal name (same values as special_decc_search)
            id: Decision serial number (재결례일련번호)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            Full decision text or error
        """
        code = TRIBUNAL_CODES.get(tribunal)
        if not code:
            valid = ", ".join(TRIBUNAL_CODES.keys())
            raise ValueError(f"Invalid tribunal: '{tribunal}'. Valid values: {valid}")

        target = special_decc_target(code)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": target,
            "id": str(id), "type": type,
        }
        return run_service(get_client=_get_client, target=target,
                          snake_params=snake_params, response_type=type,
                          body_fields=["주문", "청구취지", "재결요지", "이유"])

    # ==================== PHASE 8: PUBLIC LEGAL ASSISTANCE ====================

    # Shared helpers for the Phase 8/9 tools (article text, version selection).
    from .article_text import (
        ArticleNotFoundError, VersionNotFoundError, normalize_article, article_label,
        extract_article, find_article_units, law_rows, select_law_rows, pick_current_version,
        normalize_law_name, law_name_match_kind, closest_law_candidates, same_law_name_spelling,
        dedupe_versions, revision_record, previous_version, parse_article_history,
        end_of_current_year, strip_html, compact_delegation_tree,
    )
    from ._helpers import ToolValidationError, slim_enabled
    from .as_of import (
        normalize_as_of, build_candidates, select_as_of, describe, day_before, is_repeal,
        is_deleted_article, bupchik_units, scan_bupchik, scan_bupchik_scopes, law_structure, transitional_provisions, unit_key, scan_is_complete, _int, expired_unknown,
        announcement_inversion, assess_snapshot, flip_back_rows, lacks_later_amendment,
        same_text, latest_tag_date, article_diff_kind,
    )
    from .upstream_count import (logical_calls, with_logical_counter, set_call_cap, set_retry_ceiling, retry_reserve,
                                 CallCapExceeded)
    LAW_HIERARCHY_NAME_CALLS = 4
    from .tool_policy import TOOL_POLICIES as _TOOL_POLICIES
    from .article_text import parse_law_payload, _law_meta, _unit_number
    PERIOD_MAX = 20  # law_as_of period mode with an article: max revisions per call (1 upstream call each)
    # law_as_of's declared upstream_calls: the effective_date_diff (#91) compares only what fits under it
    LAW_AS_OF_CALL_BUDGET = _TOOL_POLICIES["law_as_of"]["upstream_calls"]
    PERIOD_ROWS_MAX = 100  # header-only period mode: max rows per call (no per-row upstream call)
    from .validation import format_article_number

    def _internal_format(response_type: str) -> str:
        """Tools accept HTML for pass-through, but internal parsing needs JSON/XML."""
        return response_type if response_type in ("JSON", "XML") else "JSON"

    def _items_from_result(result: dict, response_type: str) -> tuple[list, int]:
        """Return (items, totalCnt) from a run_search result.

        Uses ranked_data when present; otherwise falls back to the raw body so a
        failed ranking step (unknown list key) does not look like an empty result.
        """
        ranked = result.get("ranked_data")
        parsed = ranked
        if parsed is None:
            raw = result.get("raw_content", "")
            if raw and response_type == "JSON":
                try:
                    jd = json.loads(raw)
                    parsed = list(jd.values())[0] if isinstance(jd, dict) and jd else None
                except ValueError:
                    parsed = None
            elif raw:
                parsed = parse_xml_response(raw)
        if not isinstance(parsed, dict):
            return [], 0
        items: list = []
        for val in parsed.values():
            if isinstance(val, list) and (not val or isinstance(val[0], dict)):
                items = val
                break
            if isinstance(val, dict) and any(k in val for k in ("판례일련번호", "사건명", "사건번호")):
                items = [val]
                break
        total = parsed.get("totalCnt", len(items))
        if isinstance(total, str):
            total = int(total) if total.isdigit() else len(items)
        elif not isinstance(total, int):
            total = len(items)
        return items, total

    def _result_error(result: dict, source: str) -> Optional[dict]:
        """Failure record for a non-ok run_search result (code only: no upstream text)."""
        if isinstance(result, dict) and result.get("status") != "ok":
            rec = {
                "source": source,
                "error_code": result.get("error_code") or ErrorCode.UPSTREAM_ERROR,
            }
            if isinstance(result.get("upstream_status"), int):
                rec["upstream_status"] = result["upstream_status"]  # e.g. 429 (citation_verdicts: rate_limited)
            return rec
        return None

    def _failure_warnings(failures: list) -> list[str]:
        return [f"{f['source']} 조회 실패 ({f['error_code']}): 결과가 누락되었을 수 있습니다" for f in failures]

    def _all_failed_response(failures: list, request_id: Optional[str] = None) -> dict:
        """Error response when every sub-search failed (keeps a single shared code)."""
        codes = {f["error_code"] for f in failures}
        code = next(iter(codes)) if len(codes) == 1 else ErrorCode.UPSTREAM_ERROR
        listed = ", ".join(f"{f['source']}={f['error_code']}" for f in failures)
        hints = [
            "검색 결과가 없는 것이 아니라 모든 하위 조회가 실패했습니다. 잠시 후 다시 시도하세요",
            "OC 승인 및 해당 API 신청 여부(open.law.go.kr)와 네트워크 상태를 확인하세요",
        ]
        if code == ErrorCode.API_NOT_SUBSCRIBED:
            hints.append("open.law.go.kr에서 해당 목록/본문 API 사용 신청이 필요합니다")
        return create_error_response(
            error_code=code,
            message=f"모든 하위 검색이 실패했습니다: {listed}. All upstream sub-searches failed.",
            hints=hints,
            request_id=request_id,
            success=False,
            failed_sources=[dict(f) for f in failures],
        )

    def _search_with_fallback(
        *, target: str, query: str, display: int, response_type: str,
        resolved_oc: str, ranking_field: str, item_category: str,
        min_results: int = 1, extra_params: Optional[dict] = None,
    ) -> dict:
        """Case-name search (search=1) first; retry as full-text (search=2) when thin.

        Returns {"items", "total", "mode", "attempts", "errors", "all_failed"}.
        ``mode`` names the search that produced the items so callers can report it;
        ``errors`` lists failed attempts and ``all_failed`` is True when none succeeded.
        """
        modes = [(1, "사건명(search=1)"), (2, "본문(search=2)")]
        best = {"items": [], "total": 0, "mode": modes[0][1], "attempts": [],
                "errors": [], "all_failed": False}
        succeeded = 0
        for code, label in modes:
            params = {
                "oc": resolved_oc, "target": target, "type": response_type,
                "query": query, "display": display, "page": 1, "search": code,
            }
            if extra_params:
                params.update(extra_params)
            result = run_search(
                get_client=_get_client, target=target, query=query,
                snake_params=params, response_type=response_type, display=display,
                ranking_field=ranking_field, list_type="items", item_category=item_category,
                over_fetch_key="display",
            )
            err = _result_error(result, f"{target} {label}")
            if err:
                best["errors"].append(err)
                best["attempts"].append({"mode": label, "error_code": err["error_code"]})
                continue
            succeeded += 1
            items, total = _items_from_result(result, response_type)
            best["attempts"].append({"mode": label, "found": total})
            if len(items) > len(best["items"]):
                best.update(items=items, total=total, mode=label)
            if len(items) >= max(1, min_results):
                break
        best["all_failed"] = succeeded == 0
        return best

    HISTORY_MAX_PAGES = 30  # safety cap: 100 rows/page

    def _name_only_candidates(name: str, resolved_oc: str, limit: int = 3) -> list:
        """Near-match candidates when the name search returned no row at all ("개인정보법"). The pool is
        the STATIC seed alias table only (never the lsAbrv cache or learned aliases), so the same name
        always gives the same candidates whatever the cache holds. difflib ratio >= 0.8, at most
        ``limit``. No upstream call."""
        from .resolver import SEED_ALIASES
        want = normalize_law_name(name)
        if not want:
            return []
        pool: dict = {}   # official name -> best score
        for key, official in SEED_ALIASES.items():
            for k in (key, official):
                score = difflib.SequenceMatcher(None, want, normalize_law_name(k)).ratio()
                if score >= 0.8 and score > pool.get(official, 0):
                    pool[official] = score
        best = sorted(pool.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
        return [{"law_name": n, "law_id": "", "law_type": ""} for n, _ in best]

    def _registered_abbreviation(name: str, resolved_oc: str):
        """Official 법령명한글 for a registered 법령약칭명 (#81), None when there is none, or an upstream
        failure response. Uses the lsAbrv list when it is already cached (free), else one
        lawSearch target=law (that target matches 법령약칭명; target=eflaw does not)."""
        want = normalize_law_name(name)
        if not want:
            return None
        _note_abbr()
        cached = get_cache().get("lsAbrv", map_params_to_upstream({"oc": resolved_oc, "target": "lsAbrv", "type": "JSON"}))
        if cached is not None and cached.get("status") == "ok":
            _, root = parse_json_root(cached.get("raw_content", ""))
            rows = [r for r in as_list(root.get("law"))] if isinstance(root, dict) else []
            if rows:
                hits = sorted((r for r in rows if isinstance(r, dict)
                               and normalize_law_name(r.get("법령약칭명")) == want), key=abbreviation_row_rank)
                return (hits[0].get("법령명한글") or None) if hits else None
        params = {"oc": resolved_oc, "target": "law", "type": "JSON", "query": name, "display": 100, "page": 1}
        res = run_search(get_client=_get_client, target="law", query=name, snake_params=params,
                         response_type="JSON", display=100)
        err = _result_error(res, "law 법령약칭 검색")
        if err:
            return _upstream_failure_response(name, err, res)
        rows = law_rows(res)
        if not rows and not _search_body_valid(res, "JSON"):
            return _upstream_failure_response(name, {"source": "law 법령약칭 검색 (응답 해석 불가)",
                                                     "error_code": ErrorCode.UPSTREAM_ERROR})
        # a 약칭 can be shared (부동산거래신고법: 연혁 and 시행예정 rows): 현행/시행예정, newest first
        hits = sorted((r for r in rows if normalize_law_name(r.get("법령약칭명")) == want), key=abbreviation_row_rank) \
            or sorted((r for r in rows if normalize_law_name(r.get("법령명한글")) == want), key=abbreviation_row_rank)
        return (hits[0].get("법령명한글") or None) if hits else None

    def _search_body_valid(result: dict, response_type: str) -> bool:
        """True when a search body is a readable list payload (a root object with totalCnt)."""
        raw = result.get("raw_content") if isinstance(result, dict) else None
        if not raw:
            ranked = result.get("ranked_data") if isinstance(result, dict) else None
            return isinstance(ranked, dict)
        if str(response_type).upper() == "XML":
            return "<totalCnt>" in raw
        try:
            jd = json.loads(raw)
        except ValueError:
            return False
        root = next(iter(jd.values())) if isinstance(jd, dict) and jd else None
        return isinstance(root, dict) and "totalCnt" in root

    def _upstream_failure_response(law_name: str, failure: dict, result: Optional[dict] = None) -> dict:
        """Error answer for a failed law-name lookup. ``result``: the failed run_search result, whose hints and
        ``oc_source`` follow the code as in article_amendment_diff's side failure (#128, failure_guidance)."""
        check = "OC 승인 및 해당 API 신청 여부(open.law.go.kr)와 네트워크 상태를 확인하세요"
        guide, extra = failure_guidance(result, failure["error_code"],
                                        "open.law.go.kr에서 해당 법령 목록 API 사용 신청이 필요합니다",
                                        ["잠시 후 다시 시도하세요", check], fallback=[check])
        return create_error_response(
            error_code=failure["error_code"],
            message=f"법령 '{law_name}' 조회 중 upstream 오류가 발생했습니다 ({failure['source']}={failure['error_code']}). Upstream request failed.",
            hints=["법령이 없는 것이 아니라 조회가 실패했습니다.", *guide],
            success=False,
            failed_sources=[dict(failure)],
            **extra,
        )

    def _resolve_law_versions(law_name: str, resolved_oc: str, response_type: str,
                              need_history: bool = False, law_id: str = "",
                              include_repealed: bool = False,
                              max_pages: int = HISTORY_MAX_PAGES,
                              exact_retry: bool = False, use_law_cache: bool = False,
                              _abbrev_lookup: bool = True, lean: bool = False,
                              history_floor: Optional[str] = None, lean_all_versions: bool = False,
                              name_sort: Optional[str] = None) -> dict:
        """Resolve a law name to one 법령ID and (optionally) all of its versions.

        history_floor (YYYYMMDD, need_history): only the versions from the one in force on that date onward
        are needed. The history is asked newest 시행일 first (sort=efdes) and paging stops once a page reaches
        below that version's 시행일; info["history_cut_below"] is then the oldest 시행일 read (rows with an
        older 시행일 were not read). Without a monotone page order it pages to the end as usual.

        include_repealed: also look for laws with no 현행 row (retries with nw=1,2,3 and page 2).

        Step 1: eflaw search by name → rows for the 법령ID whose 법령명한글 equals the name
                (normalized; 법률 preferred unless the user named a 시행령/시행규칙). The search
                is capped at 100 rows (연혁 included), so when the first page is full and has
                no exact row it is retried for 현행 laws only (nw=3). A 법령약칭명 match is
                accepted with a warning. Anything else returns a LAW_NOT_FOUND error with the
                closest names (never a containment match).
        Step 2 (need_history): eflaw search filtered by LID (paged, nw=1,2,3: JSON
                returns only the 현행 row without it) → every 연혁/현행/시행예정 row
                of that law, de-duplicated by MST.

        An upstream failure returns the error response itself (``status == "error"``)
        so callers can pass it on instead of reporting "법령을 찾을 수 없습니다".
        """
        if use_law_cache and need_history and not law_id and law_name:
            # (opt-in: the cached path skips the name search, so it lacks same_name_laws; callers that
            # report same-name laws, e.g. law_as_of, do not use it)
            # seeded / learned 법령명→법령ID cache (only entries that carry a 법령구분 = verified against
            # law.go.kr): an exact official name needs no name search. The result must name the same law,
            # otherwise (stale id) fall through to the search below.
            want_name = normalize_law_name(_clean_law_name(law_name))
            with _law_cache_lock:
                hit = next((e for e in _law_cache.values()
                            if e.get("type") and e.get("id") and normalize_law_name(e.get("full_name")) == want_name), None)
            if hit:
                cached = _resolve_law_versions("", resolved_oc, response_type, need_history=True,
                                               law_id=str(hit["id"]), include_repealed=include_repealed,
                                               max_pages=max_pages)
                if (cached.get("status") != "error" and cached.get("versions")
                        and normalize_law_name(cached.get("law_name")) == want_name):
                    cached["from_law_cache"] = True
                    cached["name_resolved_from"] = "official"
                    return cached
        first_full = False
        if law_id:
            rows: list = []
            name_warnings: list = []
            kind = "id"
            head: dict = {"법령ID": law_id}
        else:
            rows = []
            searched_rows: list = []
            name_warnings: list = []
            # quote marks / 「」 are never part of a name: strip them from the query (a clean name is unchanged)
            query_name = _clean_law_name(law_name) or law_name
            # include_repealed: a repealed law has no 현행 row, so the default (current-only)
            # name search cannot see it; retry once with nw=1,2,3 unless an exact name matched.
            # The name search returns 연혁 rows too and is capped at 100 rows, so when that page is
            # full and holds no exact name (주택법 → 공영주택법, 상법 → 국가배상법), look at 현행
            # laws only (nw=3: a handful of rows) and, for include_repealed, the next page.
            # exact_retry=True (law_info/upcoming_changes) retries nw=3 even when page 1 was not full.
            # when: "first" | "not_full" = legacy repeat for repealed laws, skipped when page 1 was
            # full (law.go.kr then returns the very same 100 rows with nw=1,2,3) |
            # "full" = only when the previous page was truncated (nothing more to find otherwise) |
            # "first_full" = only when the first search's page 1 was truncated (page 2 exists).
            exact_retry_requested = exact_retry
            if exact_retry and get_resolver().resolve(query_name) != query_name:
                exact_retry = False  # an alias never equals an official name: no unconditional retry for it
            # name_sort (#124, article_penalties(as_of)): the first search newest 시행일 first over every matching law, so
            # its page also lists the "<law> 시행령" rows; the law is still matched by its exact name
            stages: list = [({"sort": name_sort} if name_sort else {}, "first")]
            if lean:   # ONE name search over the current laws (nw=3), no retry, abbreviation or candidate search
                _abbrev_lookup = False
                # lean_all_versions (#124, as_of reads): the default search instead, which also lists 연혁/시행예정 rows
                stages = [({} if lean_all_versions else {"nw": "3"}, "first")]
            if include_repealed:
                stages.append(({"nw": "1,2,3"}, "not_full"))
            if not lean:
                stages += [({"nw": "3"}, "always" if exact_retry else "full")]
            if include_repealed:
                stages.append(({"nw": "1,2,3", "page": 2}, "first_full"))
            last_full = False
            first_full = False
            kind = None
            for extra, when in stages:
                if (when == "full" and not last_full) or (when == "not_full" and last_full) \
                        or (when == "first_full" and not first_full):
                    continue
                search_params = {
                    "oc": resolved_oc, "target": "eflaw", "type": response_type,
                    "query": query_name, "display": 100, "page": 1, **extra,
                }
                search_result = run_search(
                    get_client=_get_client, target="eflaw", query=query_name,
                    snake_params=search_params, response_type=response_type, display=100,
                    ranking_field="법령명한글", list_type="law",
                    over_fetch_key="numOfRows",
                )
                err = _result_error(search_result, "eflaw 법령 검색")
                if err:
                    return _upstream_failure_response(law_name, err, search_result)
                stage_rows = law_rows(search_result)
                if not stage_rows and not _search_body_valid(search_result, response_type):
                    # an empty/{}/truncated body is an upstream failure, never "law not found"
                    return _upstream_failure_response(law_name, {"source": "eflaw 법령 검색 (응답 해석 불가)",
                                                                 "error_code": ErrorCode.UPSTREAM_ERROR})
                _, stage_total = _items_from_result(search_result, response_type)
                last_full = len(stage_rows) >= 100 or stage_total > len(stage_rows)
                if when == "first":
                    first_full = last_full
                searched_rows = searched_rows + stage_rows
                if law_name_match_kind(stage_rows, law_name) == "exact":
                    rows = select_law_rows(stage_rows, law_name, strict=True)
                    kind = "exact"
                    break
                sfx = next((x for x in (" 시행령", " 시행규칙") if query_name.endswith(x)), "") if when == "first" else ""
                if sfx and _abbrev_lookup and query_name[:-len(sfx)].strip():
                    # #129: "<registered 약칭> 시행령" (정보통신망법 시행령, 집시법 시행령). The search rewrites the name only
                    # when the 약칭 is already learned (warm cache); cold, the 시행령 is derived from the 약칭's official
                    # name right after this first search (one 약칭 lookup), so the answer does not depend on the cache
                    # (calls: 3 more cold, none warm). Only when that first page was not full: a full page may hold the
                    # exact row on a later page, which the usual steps below look for
                    official = get_resolver().resolve(query_name)
                    if official and official != query_name and law_name_match_kind(searched_rows, official) == "exact":
                        break     # the alias step below takes it
                    base = query_name[:-len(sfx)].strip()
                    base_official = _registered_abbreviation(base, resolved_oc) if not last_full else None
                    if isinstance(base_official, dict):
                        return base_official   # upstream failure: never LAW_NOT_FOUND
                    if base_official and normalize_law_name(base_official) != normalize_law_name(base):
                        _note_abbr(base_official + sfx)
                        try:
                            sub = _resolve_law_versions(base_official + sfx, resolved_oc, response_type,
                                                        need_history=need_history, include_repealed=include_repealed,
                                                        max_pages=max_pages, history_floor=history_floor,
                                                        _abbrev_lookup=False)
                        except ToolValidationError:
                            sub = None     # no such 시행령/시행규칙: the usual steps below
                        if sub is not None:
                            if sub.get("status") == "error":
                                return sub
                            sub = dict(sub)
                            sub["name_resolved_from"] = "abbreviation"
                            sub["name_warnings"] = [
                                f"입력값 '{law_name}'은(는) 법령약칭명입니다. 정식 법령명 '{sub.get('law_name', '')}'"
                                f"(법령ID {sub.get('law_id', '')})로 해석했습니다."] + list(sub.get("name_warnings") or [])
                            return sub
            if kind is None:
                # a registered alias (자통법 → 자본시장과 금융투자업에 관한 법률) the search rewrote to the official name
                # the cleaned name (#86: "「근기법」" resolves like "근기법"; quoting never changes the result)
                official = get_resolver().resolve(query_name)
                if official and official != query_name and law_name_match_kind(searched_rows, official) == "exact":
                    rows = select_law_rows(searched_rows, official, strict=True)
                    # #86: only the static seed table is "alias"; a learned 법령약칭명 is "abbreviation", the
                    # same value (and caveat) the cold lsAbrv/target=law lookup below gives
                    if get_resolver().is_seed_alias(query_name):
                        kind = "alias"
                        name_warnings.append(
                            f"입력값 '{law_name}'은(는) 약칭입니다. 정식 법령명 "
                            f"'{rows[0].get('법령명한글', '')}'(법령ID {rows[0].get('법령ID', '')})로 해석했습니다.")
                    else:
                        kind = "abbreviation"
                        name_warnings.append(
                            f"입력값 '{law_name}'은(는) 법령약칭명입니다. 정식 법령명 "
                            f"'{rows[0].get('법령명한글', '')}'(법령ID {rows[0].get('법령ID', '')})로 해석했습니다.")
            if kind is None and law_name_match_kind(searched_rows, law_name) == "abbreviation":
                rows = select_law_rows(searched_rows, law_name, strict=True)
                kind = "abbreviation"
                name_warnings.append(
                    f"입력값 '{law_name}'은(는) 법령약칭명입니다. 정식 법령명 "
                    f"'{rows[0].get('법령명한글', '')}'(법령ID {rows[0].get('법령ID', '')})로 해석했습니다.")
            if not rows and _abbrev_lookup:
                # #81: target=eflaw does not search 법령약칭명, so a registered 약칭 that is not in the local
                # alias table (성폭력처벌법, 집시법) is looked up once (cached lsAbrv list, else target=law)
                official = _registered_abbreviation(query_name, resolved_oc)
                if isinstance(official, dict):
                    return official   # upstream failure: never LAW_NOT_FOUND
                if official and normalize_law_name(official) != normalize_law_name(law_name):
                    _note_abbr(official)
                    sub = _resolve_law_versions(official, resolved_oc, response_type, need_history=need_history,
                                                include_repealed=include_repealed, max_pages=max_pages,
                                                exact_retry=exact_retry, use_law_cache=use_law_cache,
                                                _abbrev_lookup=False)
                    if sub.get("status") == "error":
                        return sub
                    sub = dict(sub)
                    sub["name_resolved_from"] = "abbreviation"
                    sub["name_warnings"] = [
                        f"입력값 '{law_name}'은(는) 법령약칭명입니다. 정식 법령명 '{sub.get('law_name', official)}'"
                        f"(법령ID {sub.get('law_id', '')})로 해석했습니다."] + list(sub.get("name_warnings") or [])
                    return sub
            if not rows:
                cands = closest_law_candidates(searched_rows, law_name) or ([] if lean else _name_only_candidates(law_name, resolved_oc))
                hints = ["정식 법령명(예: '저작권법', '근로기준법') 또는 6자리 법령ID로 다시 시도하세요. "
                         "비슷한 이름의 다른 법령으로 대신 조회하지 않습니다."]
                if cands:
                    hints.insert(0, "가장 가까운 후보: " + ", ".join(
                        f"{c['law_name']}(법령ID {c['law_id']})" if c["law_id"] else c["law_name"] for c in cands))
                    cn, wn = normalize_law_name(cands[0]["law_name"]), normalize_law_name(law_name)
                    if (include_repealed or exact_retry_requested) and cands[0]["law_id"] \
                            and same_law_name_spelling(cands[0]["law_name"], law_name):
                        # only law_as_of / law_info / upcoming_changes take a 법령ID; only for the same name
                        # spelled differently (#86: never 민법 시행령 -> 난민법 시행령, a mere similar name)
                        hints.append(f"그 법령이 맞으면 법령ID {cands[0]['law_id']}로 호출하세요.")
                    wd, cd = wn.replace("ㆍ", ""), cn.replace("ㆍ", "")   # a dropped ㆍ is the same name (#86)
                    if wd not in cd and cd not in wd:
                        hints.append(f"'{law_name}'은(는) 약칭일 수 있으나 약칭표에 없습니다. 전체 공식 명칭"
                                     "(예: '정보통신망 이용촉진 및 정보보호 등에 관한 법률')으로 다시 호출하세요.")
                # VALIDATION_ERROR + reason LAW_NOT_FOUND (+ closest candidates) for every caller (same as #65)
                raise ToolValidationError(
                    f"법령 '{law_name}'을(를) 찾을 수 없습니다: 법령명 또는 법령약칭명이 정확히 일치하는 법령이 없습니다.",
                    hints=hints, extra={"reason": "LAW_NOT_FOUND", "candidates": cands})
            head = rows[0]
            law_id = head.get("법령ID", "")
        info = {
            "law_id": law_id,
            "law_name": head.get("법령명한글", law_name),
            "law_type": head.get("법령구분명", ""),
            "ministry": head.get("소관부처명", ""),
        }
        # other 법령IDs with exactly this name that the name search already returned
        same_name: dict = {}
        has_current_ids: set = set()
        want = re.sub(r"\s+", "", info["law_name"])
        for r in (searched_rows if rows else []):
            rid = r.get("법령ID", "")
            if rid and rid != law_id and re.sub(r"\s+", "", r.get("법령명한글", "")) == want:
                same_name.setdefault(rid, {"law_id": rid, "law_type": r.get("법령구분명", ""), "ministry": r.get("소관부처명", "")})
                if r.get("현행연혁코드") == "현행":
                    has_current_ids.add(rid)
        info["same_name_laws"] = list(same_name.values())
        # kept apart from the same_name_laws dicts so no other tool's output changes (#97 law_hierarchy marks it)
        info["same_name_no_current_row"] = [rid for rid in same_name if rid not in has_current_ids]
        info["name_resolved_from"] = "official" if kind == "exact" else kind
        if kind in ("alias", "abbreviation"):
            _note_abbr(info["law_name"])
        # the rows the name search(es) returned, of every law (#124: article_penalties(as_of) finds the 시행령's 법령ID there)
        info["page_rows"] = searched_rows if kind != "id" else []
        # the first name search page was full (more rows than it holds): rows of an older same-name 법령ID may be beyond
        # it, e.g. after sort=efdes (#129: article_penalties(as_of) restores same_name_laws then)
        info["name_first_page_full"] = bool(kind != "id" and first_full)
        if name_warnings:
            info["name_warnings"] = list(name_warnings)  # not "warnings": those mean a truncated history

        all_rows = list(rows)
        if need_history and law_id:
            fetched: list = []
            raw_count = 0
            page = 1
            prev_min = None   # history_floor: oldest 시행일 of the previous page (order check)
            sort_desc = bool(history_floor)   # fixed for every page of this listing
            while page <= max_pages:
                lid_params = {
                    "oc": resolved_oc, "target": "eflaw", "type": response_type,
                    "lid": law_id, "display": 100, "page": page, "nw": "1,2,3",
                }
                if sort_desc:
                    lid_params["sort"] = "efdes"
                lid_result = run_search(
                    get_client=_get_client, target="eflaw", query="",
                    snake_params=lid_params, response_type=response_type, display=100,
                    ranking_field=None, list_type=None,
                )
                err = _result_error(lid_result, "eflaw 연혁 조회")
                if err:
                    return _upstream_failure_response(law_name or f"법령ID {law_id}", err, lid_result)
                raw_rows = law_rows(lid_result)
                if not raw_rows and not _search_body_valid(lid_result, response_type):
                    # an unreadable history page is an upstream failure, not "no versions"
                    return _upstream_failure_response(law_name or f"법령ID {law_id}", {"source": "eflaw 연혁 조회 (응답 해석 불가)",
                                                                 "error_code": ErrorCode.UPSTREAM_ERROR})
                fetched.extend(r for r in raw_rows if r.get("법령ID") == law_id)
                raw_count += len(raw_rows)
                _, total = _items_from_result(lid_result, response_type)
                if not raw_rows or raw_count >= total:
                    break
                if history_floor:
                    efs = [str(r.get("시행일자", "")) for r in raw_rows if re.fullmatch(r"\d{8}", str(r.get("시행일자", "")))]
                    monotone = (len(efs) == len(raw_rows) and efs == sorted(efs, reverse=True)
                                and (prev_min is None or efs[0] <= prev_min))
                    if not monotone:
                        history_floor = None   # order not as asked: read the whole history
                    else:
                        prev_min = efs[-1]
                        sel_ef = max((str(r.get("시행일자", "")) for r in fetched
                                      if str(r.get("시행일자", "")) <= history_floor), default=None)
                        if sel_ef and efs[-1] < sel_ef:
                            # every row with a 시행일 > efs[-1] is read, so the version in force on the floor
                            # date (and all rows sharing its 시행일) is complete
                            info["history_cut_below"] = efs[-1]
                            break
                if page == max_pages:
                    info["history_page_cap_hit"] = True
                    info["warnings"] = [
                        f"연혁 조회가 {max_pages}페이지({raw_count}행)에서 중단되었습니다 "
                        f"(upstream 총 {total}행): 오래된 개정 이력이 누락되었을 수 있습니다"
                    ]
                page += 1
            if fetched:
                all_rows = fetched
                if not rows:  # resolved by 법령ID: take the header fields from the history
                    head = pick_current_version(fetched) or fetched[0]
                    info.update(law_name=head.get("법령명한글", law_name),
                                law_type=head.get("법령구분명", ""), ministry=head.get("소관부처명", ""))

        info["rows"] = all_rows
        info["versions"] = dedupe_versions(all_rows)
        info["current"] = pick_current_version(all_rows) or (info["versions"][0] if info["versions"] else head)
        return info

    class _UpstreamFetchError(ValueError):
        """_fetch_article's upstream failure; ``result`` is the failed run_service answer (error_code kept)."""

        def __init__(self, message: str, result: dict):
            super().__init__(message)
            self.result = result

    def _fetch_article(mst: str, article: int, branch: int, resolved_oc: str,
                       response_type: str) -> dict:
        """Fetch one article via lawService.do?target=law&MST=…&JO=… and flatten it.

        Raises ArticleNotFoundError (with hints) when the version lacks the article.
        """
        jo = format_article_number(article, branch)
        svc_params = {
            "oc": resolved_oc, "target": "law", "type": response_type,
            "mst": str(mst), "jo": jo,
        }
        result = run_service(
            get_client=_get_client, target="law",
            snake_params=svc_params, response_type=response_type, sections="full")
        if result.get("error_code") == ErrorCode.NOT_FOUND:
            # 일치하는 법령 없음/빈 본문: callers (e.g. _try_fetch) treat it as a missing version
            raise VersionNotFoundError(
                f"MST {mst} {article_label(article, branch)}: {result.get('message', '본문을 찾을 수 없습니다')}",
                hints=result.get("hints"),
            )
        if result.get("status") != "ok":
            raise _UpstreamFetchError(
                f"MST {mst} {article_label(article, branch)} 조회 실패: {result.get('message', result.get('error_code', 'upstream error'))}",
                result)
        info = extract_article(result.get("raw_content", ""), response_type, article, branch)
        info["mst"] = str(mst)
        info["jo"] = jo
        return info

    def _version_meta(info: dict) -> dict:
        """Compact version descriptor for diff outputs."""
        law = info.get("law", {}) if info else {}
        return {
            "mst": info.get("mst", "") if info else "",
            "law_name": law.get("law_name", ""),
            "date": law.get("announced", ""),
            "announcement_no": law.get("announcement_no", ""),
            "effective_date": law.get("effective", ""),
            "revision_type": law.get("revision_type", ""),
            "article_effective": info.get("effective", "") if info else "",
            "text": info.get("text", "") if info else "",
        }

    # ==================== TOOL 45: check_precedent_odds ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def check_precedent_odds(
        query: str,
        display: int = 20,
        top_n: int = 5,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Find precedent statistics and key outcome factors for a legal question (판례 결과 분포).

        Searches court precedents, classifies each case's 주문 (disposition, e.g. 파기환송/
        상고기각/항소기각/각하/일부인용; 불명 when unclear) and extracts key factors. This is a
        distribution of dispositions, NOT a win rate: see outcome_note before drawing conclusions.
        outcome_summary counts only the sampled cases (see sample: the first few search hits,
        not a random or complete sample). A case is counted only when a distinctive (non-generic)
        query word appears in its 사건명, 판시사항 or 판결요지; every other case is listed under
        uncounted_cases with its matched words and no outcome. If nothing is counted the
        statistics are empty and warnings carries a low_relevance entry; fewer than 3 counted
        cases is flagged small_sample. The check is literal word overlap and errs both ways.

        Args:
            query: Legal question or keywords (e.g., "택배 파손 보상", "임대차 보증금 반환")
            display: Number of precedents to search (max 100, default 20)
            top_n: Number of top precedents to analyze in detail (default 5)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            Outcome statistics, key factors, and representative case summaries

        Examples:
            >>> check_precedent_odds(query="택배 파손 보상")
            >>> check_precedent_odds(query="부당해고", display=50, top_n=10)
        """
        query = require_text(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)

        # Step 1: Search precedents — 사건명(search=1) first, 본문(search=2) fallback
        # when the case-name search yields fewer than top_n hits (topical queries
        # such as "저작권 공정이용" rarely appear verbatim in case names).
        fmt = _internal_format(type)
        found = _search_with_fallback(
            target="prec", query=query, display=display, response_type=fmt,
            resolved_oc=resolved_oc, ranking_field="판례명", item_category="prec",
            min_results=max(1, top_n),
        )
        if found["all_failed"]:
            return _all_failed_response(found["errors"])
        prec_list = found["items"]
        total_found = found["total"]
        search_mode = found["mode"]

        # Cases whose 사건명 already shows a distinctive query word come first (no extra request);
        # the rest keep the upstream order.
        terms = query_terms(query)
        if terms:
            prec_list = sorted(
                prec_list,
                key=lambda it: 0 if counts_as_overlap(terms, matched_query_terms(terms, it.get("사건명", ""))) else 1)

        # Step 2: Analyze candidates until top_n are counted. Body fetches stop after top_n + 4
        # attempts (unavailable bodies included) so one call stays within 2 + top_n + 4 requests.
        outcomes = {}
        all_factors = []
        cases = []        # counted: a distinctive query word is in 사건명/판시사항/판결요지
        uncounted = []    # fetched but not counted
        unavailable = 0
        slim_cut = False
        max_fetches = max(1, top_n) + 4
        fetches = 0

        seen_case_numbers: set = set()
        for item in prec_list:
            if len(cases) >= top_n or fetches >= max_fetches:
                break
            prec_id = item.get("판례일련번호")
            if not prec_id:
                continue
            # Upstream lists the same judgment under several ids; analyze it once
            case_no = item.get("사건번호", "")
            if case_no and case_no in seen_case_numbers:
                continue
            seen_case_numbers.add(case_no)

            # Fetch the body as JSON/XML, never HTML (the HTML page cannot be parsed here)
            svc_params = {
                "oc": resolved_oc, "target": "prec",
                "id": str(prec_id), "type": fmt,
            }
            fetches += 1
            svc_result = run_service(
                get_client=_get_client, target="prec",
                snake_params=svc_params, response_type=fmt, sections="full")

            # Body unavailable (NOT_FOUND etc.): skip, try the next candidate
            if svc_result.get("status") != "ok":
                unavailable += 1
                continue

            # Parse the response to extract 판시사항 and 판결요지
            raw = svc_result.get("raw_content", "")
            holding = ""
            summary_text = ""
            body_text = ""  # 판례내용: the only place the 주문 lives

            if raw and fmt == "JSON":
                try:
                    import json as _json
                    jd = _json.loads(raw)
                    root = list(jd.values())[0] if jd else {}
                    holding = root.get("판시사항", "")
                    summary_text = root.get("판결요지", "")
                    body_text = root.get("판례내용", "")
                except:
                    pass
            elif raw:
                import re as _re
                h_match = _re.search(r'<판시사항>(.*?)</판시사항>', raw, _re.DOTALL)
                s_match = _re.search(r'<판결요지>(.*?)</판결요지>', raw, _re.DOTALL)
                if h_match:
                    holding = h_match.group(1).strip()
                if s_match:
                    summary_text = s_match.group(1).strip()
                b_match = _re.search(r'<판례내용>(.*?)</판례내용>', raw, _re.DOTALL)
                if b_match:
                    body_text = b_match.group(1).strip()

            # Upstream prose carries <br/> tags; strip them before analysis/output
            holding = strip_html(holding)
            summary_text = strip_html(summary_text)

            # Extract outcome and factors
            # Outcome comes from the 주문 only; recitals/판결요지 are never read
            order = extract_order(body_text)
            outcome = classify_order(order)
            factors = [strip_html(f) for f in extract_key_factors(holding)]

            # Advisory word overlap. The body text is not used: a 본문 (search=2) hit contains the
            # words by construction, so only 사건명, 판시사항 and 판결요지 can count a case.
            case_name = strip_html(item.get("사건명", ""))
            matched = matched_query_terms(terms, case_name, holding, summary_text)
            matched_head = matched_query_terms(terms, case_name, holding)  # not 판결요지 alone
            case_info = {
                "id": str(prec_id),
                "name": case_name,
                "date": item.get("선고일자", ""),
                "case_number": item.get("사건번호", ""),
                "court": item.get("법원명", ""),
                "matched_query_terms": matched,
            }
            if not counts_for_odds(terms, matched, matched_head):
                uncounted.append({**case_info, "low_relevance": True})
                continue
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
            all_factors.extend(f for f in factors if f)
            cases.append({
                **case_info,
                "low_relevance": False,
                "outcome": outcome,
                "order": order[:compact_limit(300)] if order else "",
                "holding": holding[:compact_limit(500)] if holding else "",
                "summary": summary_text[:compact_limit(500)] if summary_text else "",
            })
            if slim_enabled() and (len(holding or "") > 500 or len(summary_text or "") > 500):
                slim_cut = True

        # Deduplicate factors
        seen = set()
        unique_factors = []
        for f in all_factors:
            if f not in seen:
                seen.add(f)
                unique_factors.append(f)

        if slim_enabled() and (len(unique_factors) > 10 or any(len(f) >= 100 for f in unique_factors)):
            slim_cut = True
        counted = len(cases)
        analyzed = counted + len(uncounted)
        small_sample = 0 < counted < 3
        result = {
            "status": "ok",
            "query": query,
            "total_found": total_found,
            "analyzed": analyzed,
            "unavailable_cases": unavailable,
            "outcome_summary": outcomes,
            "sample": {
                "total_found": total_found,
                "analyzed": analyzed,
                "counted_in_outcome_summary": counted,
                "uncounted": len(uncounted),
                "unavailable": unavailable,
                "small_sample": small_sample,
                "selection": (
                    f"검색 결과({search_mode})를 사건명에 질의 단어가 있는 판례가 앞에 오도록 다시 정렬하고(업스트림 순서를 바꿈, "
                    f"나머지는 검색 순서 유지) 본문을 확인해, 질의 단어가 있는 판례만 최대 {top_n}건 집계했습니다"
                    "(질의 단어가 둘 이상이면 3글자 이상의 단어가 사건명 또는 판시사항에 단어 시작으로 있어야 하고, 하나면 "
                    "사건명·판시사항·판결요지 중 어디든 가능)"
                    f"(본문 조회 최대 {max_fetches}회). 무작위·전수 표본이 아닙니다"
                ),
            },
            "statistics_note": (
                f"outcome_summary는 검색된 {total_found}건 중 집계한 {counted}건의 주문 분류 건수일 뿐, "
                "전체 판례의 분포가 아니며 이 사건의 승소 확률도 아닙니다. 관련성은 질의 단어와의 글자 일치(단어 시작) "
                "검사라 거칠며, 집계된 판례도 사안과 다를 수 있으니 representative_cases를 직접 확인하세요"
            ),
            "key_factors": unique_factors[:compact_limit(10)],
            "search_mode": search_mode,
            "search_attempts": found["attempts"],
            "representative_cases": cases,
            "uncounted_cases": uncounted,
            "relevance_basis": "term_overlap: 질의 단어와의 글자 일치 참고 표시(관련성 판단 아님, 양방향 오류 가능)",
            "api_calls_made": len(found["attempts"]) + fetches,
            "outcome_note": OUTCOME_NOTE,
            "disclaimer": "이 분석은 참고용이며 법률 자문이 아닙니다. 정확한 판단을 위해 변호사와 상담하세요.",
        }
        relevance_warnings: list = []
        if analyzed and not terms:
            result["low_relevance"] = True
            relevance_warnings.append(
                "low_relevance: 질의에서 비교할 수 있는 단어를 찾지 못해 판례가 질의와 관련 있는지 확인할 수 없습니다. "
                "집계하지 않았고 representative_cases는 비웠습니다. 확인한 판례는 uncounted_cases에 있습니다")
        elif analyzed and not counted:
            result["low_relevance"] = True
            relevance_warnings.append(
                "low_relevance: 확인한 판례 어디에도 질의의 핵심 단어(" + ", ".join(distinctive_terms(terms)) + ")가 "
                "사건명·판시사항·판결요지에 없어 집계하지 않았습니다(글자 일치만 보는 참고용 검사이며 오류가 있을 수 있음). "
                "질의를 바꾸거나 uncounted_cases를 직접 확인하세요")
        elif uncounted:
            relevance_warnings.append(
                f"low_relevance: {len(uncounted)}건은 사건명·판시사항·판결요지에 질의의 핵심 단어가 없어 집계하지 않았습니다"
                "(uncounted_cases; 글자 일치만 보는 참고용 검사)")
        if small_sample:
            relevance_warnings.append(
                f"small_sample: 집계한 판례가 {counted}건뿐이라 분포로 읽을 수 없습니다. 개별 판례를 직접 확인하세요")
        if cases and all(c["outcome"] == "불명" for c in cases):
            relevance_warnings.append(
                "outcome_unclear: 집계한 판례의 결과가 모두 '불명'입니다(주문을 찾지 못했거나 해석이 애매함). "
                "분포로 쓸 수 없으니 prec_service로 주문을 직접 확인하세요")
        if found["errors"]:
            result["warnings"] = _failure_warnings(found["errors"]) + relevance_warnings
        elif not analyzed and not total_found:
            result.update(_no_results_fields(body_search=True))
        elif relevance_warnings:
            result["warnings"] = relevance_warnings
        if slim_cut:
            mark_slim_cut(result, "SLIM_RESPONSE: 판시사항/요지(500자)와 key_factors(100자·10개)가 줄었습니다. 본문은 prec_service(id=사건 id)로 조회하세요(sections를 생략하면 본문 크기에 맞게 전문 또는 brief로 옵니다).")
        return result

    # ==================== TOOL 46: legal_resolver ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def legal_resolver(
        situation: str,
        display: int = 5,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Find all applicable laws, precedents, and interpretations for a situation (법률 종합 분석).

        Given a plain language description of a legal situation, this tool searches across
        multiple legal databases in one call: law articles, court precedents, legal
        interpretations, and citation networks.

        Args:
            situation: Plain language description (e.g., "직원이 고객 데이터를 USB에 담아갔다")
            display: Results per sub-query (default 5)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Each applicable_laws entry has matched_query_terms (the situation's words found in its
        law name, title or text) and low_relevance (true when none of the situation's distinctive
        words appears). aiSearch has no relevance score and returns unrelated laws for colloquial
        questions. The flag is advisory term overlap only: it errs both ways, is not a relevance
        judgment, and never reorders or drops a result (upstream_rank is the position). Precedents
        are searched by the situation's distinctive words first (search_basis "situation_terms"),
        then by law name; a law-name hit whose 사건명 shares no word is relevance_unverified.
        query_terms_not_found lists the situation's words no returned article contains.

        Returns:
            Comprehensive legal analysis with applicable laws, precedents, interpretations, and citations

        Examples:
            >>> legal_resolver(situation="집주인이 보증금을 안 돌려줘요")
            >>> legal_resolver(situation="회사에서 갑자기 해고당했어요", display=3)
        """
        situation = require_text(situation, "situation")
        resolved_oc = resolve_oc(override_oc=oc)
        api_calls = 0
        failures: list = []
        attempted = 0

        # Step 1: AI search for relevant law articles
        ai_params = {
            "oc": resolved_oc, "target": "aiSearch", "type": type,
            "query": situation, "search": 0, "display": display, "page": 1,
        }
        ai_result = run_search(
            get_client=_get_client, target="aiSearch", query=situation,
            snake_params=ai_params, response_type=type, display=display,
        )
        api_calls += 1
        attempted += 1
        _e = _result_error(ai_result, "aiSearch")
        if _e:
            failures.append(_e)

        # Extract law articles from AI search
        applicable_laws = []
        slim_cut = False
        ranked = ai_result.get("ranked_data", {})
        articles = []
        for key, val in ranked.items():
            if isinstance(val, list):
                articles = val
                break

        resolver_warnings: list[str] = []
        low = None if _e else low_relevance_warning(situation, articles[:display])
        if low:
            resolver_warnings.append(low)

        # Advisory word overlap between the situation and each article (law name, title, text).
        # aiSearch gives no score and returns unrelated laws for colloquial questions. The flag
        # never reorders or drops anything: it only tells the reader which articles show none of
        # the situation's distinctive words. A literal check, it errs both ways.
        terms = query_terms(situation)
        law_names_seen = []
        low_articles = 0
        for pos, art in enumerate(articles[:display], 1):
            law_name = art.get("법령명", "")
            matched = matched_query_terms(
                terms, law_name, art.get("조문제목", ""), art.get("조문내용", ""))
            overlap = counts_as_overlap(terms, matched)
            applicable_laws.append({
                "law_name": law_name,
                "law_id": art.get("법령ID", ""),
                "article": art.get("조문번호", ""),
                "article_title": art.get("조문제목", ""),
                "article_text": (art.get("조문내용", "") or "")[:compact_limit(500)],
                "upstream_rank": pos,
                "matched_query_terms": matched,
                "low_relevance": not overlap,
            })
            if slim_enabled() and len(art.get("조문내용", "") or "") > 500:
                slim_cut = True
            if not overlap:
                low_articles += 1
            if law_name and law_name not in law_names_seen:
                law_names_seen.append(law_name)
        if low_articles and not _e:
            resolver_warnings.append(
                f"low_relevance: 조문 {len(applicable_laws)}건 중 {low_articles}건에서 질의의 핵심 단어"
                f"({', '.join(distinctive_terms(terms)) if terms else '비교 가능한 단어 없음'})가 법령명·조문제목·본문에 "
                "보이지 않습니다. 순서는 바꾸지 않았고(upstream_rank) 아무것도 빼지 않았습니다. 글자 일치만 보는 참고용 표시로 "
                "관련성 판단이 아니며, 맞는 조문이 표시되거나 무관한 조문이 통과할 수 있으니 직접 확인하세요")

        # Step 2: Precedents. First search the case names with the situation's distinctive words
        # (search_basis "situation_terms"); only when that finds fewer than 3, search by law name
        # ("law_name"): such a hit says nothing about the situation, so it is marked
        # relevance_unverified unless its 사건명 shares a word.
        related_precedents = []
        seen_prec_ids: set = set()
        seen_prec_cases: set = set()

        def _collect_precedents(prec_result, basis, law_name=""):
            for key, val in prec_result.get("ranked_data", {}).items():
                if not isinstance(val, list):
                    continue
                for p in val[:3]:
                    prec_id = p.get("판례일련번호", "")
                    case_no = p.get("사건번호", "")
                    if (prec_id and prec_id in seen_prec_ids) or (case_no and case_no in seen_prec_cases):
                        continue  # the same judgment is listed under several ids
                    seen_prec_ids.add(prec_id)
                    seen_prec_cases.add(case_no)
                    matched = matched_query_terms(terms, p.get("사건명", ""))
                    entry = {
                        "id": prec_id,
                        "name": p.get("사건명", ""),
                        "case_number": case_no,
                        "date": p.get("선고일자", ""),
                        "court": p.get("법원명", ""),
                        "search_basis": basis,
                        "matched_query_terms": matched,
                    }
                    if law_name:
                        entry["found_via_law"] = law_name
                    if basis == "law_name" and not counts_as_overlap(terms, matched):
                        entry["relevance_unverified"] = True
                    elif is_criminal_case_number(case_no) and len(matched) <= 1:
                        # a criminal case (도/노/고합 ...) for a civil/family situation that shares one
                        # short word only (2012도14788 matched 남편)
                        entry["relevance_unverified"] = True
                        entry["unverified_reason"] = "criminal_case_single_term"
                    related_precedents.append(entry)
                break

        def _search_precedents(query_text, basis, law_name=""):
            nonlocal api_calls, attempted
            prec_params = {
                "oc": resolved_oc, "target": "prec", "type": type,
                "query": query_text, "display": 3, "page": 1,
            }
            prec_result = run_search(
                get_client=_get_client, target="prec", query=query_text,
                snake_params=prec_params, response_type=type, display=3,
                ranking_field="판례명", list_type="items", item_category="prec",
                over_fetch_key="display",
            )
            api_calls += 1
            attempted += 1
            err = _result_error(prec_result, f"prec({query_text})")
            if err:
                failures.append(err)
            _collect_precedents(prec_result, basis, law_name)

        core_terms = distinctive_terms(terms)
        if terms and not _e:
            _search_precedents(" ".join(core_terms[:3]), "situation_terms")
            if not related_precedents and len(core_terms) > 1:
                # all words together found no case name: retry with the longest one (last on ties);
                # a 3-character word is cut by its last character (양육권 -> 양육: 양육비, 양육자지정)
                longest = max(reversed(core_terms), key=len)
                _search_precedents(longest[:-1] if len(longest) == 3 else longest, "situation_terms")
        if len(related_precedents) < 3:
            # law-name fallback: 3 laws, one more while nothing was found at all
            for n_searched, law_name in enumerate(law_names_seen[:4]):
                if n_searched >= 3 and related_precedents:
                    break
                _search_precedents(law_name, "law_name", law_name)
        unverified = sum(1 for p in related_precedents if p.get("relevance_unverified"))
        if unverified:
            resolver_warnings.append(
                f"relevance_unverified: 판례 {len(related_precedents)}건 중 {unverified}건은 법령명으로만 찾았거나, 형사 사건(도/노/고합 등)이 "
                "질의 단어 1개만 공유합니다(relevance_unverified: true). 사안과 무관할 수 있습니다")

        # Step 3: Citation network for the top article (upstream order; the overlap flag does not skip it)
        citations = []
        if applicable_laws:
            top = applicable_laws[0]
            mst = ""
            # Get MST from a quick search — prefer the 현행 version, not the first
            # row (which is usually a 시행예정 MST)
            search_params = {
                "oc": resolved_oc, "target": "eflaw", "type": type,
                "query": top["law_name"], "display": 20, "page": 1,
            }
            s_result = run_search(
                get_client=_get_client, target="eflaw", query=top["law_name"],
                snake_params=search_params, response_type=type, display=20,
                ranking_field="법령명한글", list_type="law",
                over_fetch_key="numOfRows",
            )
            api_calls += 1
            attempted += 1
            _e = _result_error(s_result, "eflaw")
            if _e:
                failures.append(_e)

            s_rows = select_law_rows(law_rows(s_result), top["law_name"], strict=True)
            _e2 = None
            if not s_rows and not _e:
                # 100+ 연혁 rows can crowd the exact row out of the 20 shown: look at 현행 laws only
                retry_params = dict(search_params, nw="3")
                r_result = run_search(
                    get_client=_get_client, target="eflaw", query=top["law_name"],
                    snake_params=retry_params, response_type=type, display=20,
                    ranking_field="법령명한글", list_type="law",
                    over_fetch_key="numOfRows",
                )
                api_calls += 1
                _e2 = _result_error(r_result, "eflaw")
                if _e2:
                    failures.append(_e2)
                s_rows = select_law_rows(law_rows(r_result), top["law_name"], strict=True)
            current_row = pick_current_version(s_rows)
            if current_row:
                mst = current_row.get("법령일련번호", "")
            elif _e or _e2:
                resolver_warnings.append(
                    f"citations_skipped: '{top['law_name']}' 법령 검색이 실패해 인용 관계를 조회하지 않았습니다 "
                    "(법령이 없다는 뜻이 아닙니다)")
            else:
                resolver_warnings.append(
                    f"citations_skipped: '{top['law_name']}'과(와) 이름이 같은 법령을 찾지 못해 인용 관계를 조회하지 않았습니다 "
                    "(비슷한 이름의 다른 법령으로 대신 조회하지 않습니다)")

            if top.get("low_relevance"):
                resolver_warnings.append(
                    f"citations_low_relevance: 인용 관계는 upstream 1순위 조문({top['law_name']} {top.get('article', '')}조)로 "
                    "찾았고, 이 조문은 질의의 핵심 단어가 보이지 않는 것으로 표시되었습니다(low_relevance). 인용 결과가 사안과 "
                    "무관할 수 있습니다")
            if mst and top.get("article"):
                try:
                    from .citation import extract_article_citations
                    art_num = int(top["article"]) if top["article"].isdigit() else 0
                    if art_num > 0:
                        # a loop may already run in this thread; run the coroutine in a worker thread
                        cit_result = run_coroutine_sync(
                            extract_article_citations(
                                mst=mst, law_name=top["law_name"],
                                article=art_num, article_branch=0,
                            )
                        )
                        # the real law.go.kr requests of the citation step (0 when cached)
                        api_calls += cit_result.pop("_upstream_requests", 1)
                        if cit_result.get("success") is False:
                            errs = "; ".join(
                                redact_oc(str(x), resolved_oc)
                                for x in (cit_result.get("errors") or ["unknown error"])
                            )
                            resolver_warnings.append(
                                f"인용 관계 추출에 실패했습니다 ({errs})"
                            )
                        for w in cit_result.get("warnings") or []:
                            resolver_warnings.append(f"인용 관계: {w}")
                        if slim_enabled() and len(cit_result.get("citations", [])) > 10:
                            slim_cut = True
                        for c in cit_result.get("citations", [])[:compact_limit(10)]:
                            citations.append({
                                "from_law": top["law_name"],
                                "from_article": f"제{art_num}조",
                                "to_law": c.get("target_law_name") or top["law_name"],
                                "to_article": f"제{c.get('target_article', '')}조" if c.get("target_article") else "",
                                "type": c.get("type", ""),
                            })
                except Exception as e:
                    # Citation extraction is best-effort, but report why it failed
                    resolver_warnings.append(
                        f"인용 관계 추출에 실패했습니다 ({e.__class__.__name__}: "
                        f"{redact_oc(str(e), resolved_oc)})"
                    )

        # Step 4: Legal interpretations
        interpretations = []
        expc_params = {
            "oc": resolved_oc, "target": "expc", "type": type,
            "query": situation, "display": 3, "page": 1, "search": 1,
        }
        expc_result = run_search(
            get_client=_get_client, target="expc", query=situation,
            snake_params=expc_params, response_type=type, display=3,
            ranking_field="사건명", list_type="items", item_category="expc",
            over_fetch_key="display",
        )
        api_calls += 1
        attempted += 1
        _e = _result_error(expc_result, "expc")
        if _e:
            failures.append(_e)

        expc_ranked = expc_result.get("ranked_data", {})
        for key, val in expc_ranked.items():
            if isinstance(val, list):
                for e in val[:3]:
                    interpretations.append({
                        "id": e.get("법령해석례일련번호", ""),
                        "title": e.get("안건명", ""),
                        "date": e.get("회신일자", ""),
                    })
                break

        result = {
            "status": "ok",
            "situation": situation,
            "applicable_laws": applicable_laws,
            "related_precedents": related_precedents,
            "legal_interpretations": interpretations,
            "citations": citations,
            "laws_analyzed": len(law_names_seen),
            "api_calls_made": api_calls,
            "disclaimer": "이 분석은 참고용이며 법률 자문이 아닙니다. 정확한 판단을 위해 변호사와 상담하세요.",
        }
        if failures and len(failures) >= attempted:
            return _all_failed_response(failures)
        if applicable_laws and all(a["low_relevance"] for a in applicable_laws):
            result["low_relevance"] = True  # no article shows a distinctive word of the situation
        result["relevance_basis"] = "term_overlap: 질의 단어와의 글자 일치 참고 표시(관련성 판단 아님, 양방향 오류 가능)"
        missing = [w for w in terms if not any(w in a["matched_query_terms"] for a in applicable_laws)]
        if applicable_laws and missing:
            result["query_terms_not_found"] = missing  # words of the situation no returned article contains
        if failures:
            resolver_warnings = _failure_warnings(failures) + resolver_warnings
        if resolver_warnings:
            result["warnings"] = resolver_warnings
        if not failures and not applicable_laws and not related_precedents and not interpretations:
            result.update(_no_results_fields())
        if slim_cut:
            mark_slim_cut(result, "SLIM_RESPONSE: 조문 본문(500자)과 인용(조문당 10건)이 줄었습니다. 전문은 eflaw_service(jo=...)·article_citation으로 조회하세요.")
        return result

    # ==================== TOOL 47: simplify_article ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def simplify_article(
        law_name: str,
        article: Union[int, str],
        article_branch: Union[int, str] = 0,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Get a law article; the text is NOT simplified and there is NO term glossary (조문 조회).

        Fetches a law article (heading + 항 + 호 + 목, from the 현행 version of the law).
        The text is never rewritten: simplified_text equals original_text and text_simplified
        is false. term_glossary is always empty (glossary_status "withheld"): the 법제처
        legal-term database marks as 동의어 pairs that differ in law (배우자 -> 반려자,
        위법행위 -> 불법행위, 재산관리인 -> 관재인, 피한정후견인 -> 한정치산자) and its
        relation labels do not separate these from sound pairs, so no link is safe to show.
        For a term use lstrm_search / lstrm_service (legal dictionary) or lstrm_rlt_search.

        Args:
            law_name: Law name (e.g., "민법", "근로기준법")
            article: Article number (e.g., 750 for 제750조). Strings such as
                "35의5" or "제35조의5" are accepted too.
            article_branch: Branch number (e.g., 5 for 제35조의5, default 0)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"

        Returns:
            The article text (unchanged, not simplified) and an empty, withheld term_glossary

        Examples:
            >>> simplify_article(law_name="민법", article=750)
            >>> simplify_article(law_name="저작권법", article=35, article_branch=5)
        """
        law_name = require_text(law_name, "law_name")
        resolved_oc = resolve_oc(override_oc=oc)
        fmt = _internal_format(type)
        article, article_branch = normalize_article(article, article_branch)

        # Step 1: Resolve the law and pick its 현행 version (not the first row,
        # which is typically a 시행예정 MST)
        law_info = _resolve_law_versions(law_name, resolved_oc, fmt)
        if law_info.get("status") == "error":
            return law_info
        current = law_info["current"]
        mst = str(current.get("법령일련번호", ""))
        if not mst:
            raise ValueError(f"법령 '{law_name}'의 MST를 확인할 수 없습니다.")

        # Step 2: Get article text — lawService.do?target=law&MST=…&JO=…
        # (full text: heading + 항내용 + 호내용 + 목내용)
        article_info = _fetch_article(mst, article, article_branch, resolved_oc, fmt)
        original_text = article_info["text"]

        article_display = f"제{article}조" if article_branch == 0 else f"제{article}조의{article_branch}"

        result = {
            "status": "ok",
            "law_name": law_info["law_name"],
            "query": law_name,
            "article": article_display,
            "article_title": article_info.get("title", ""),
            "mst": mst,
            "version": {
                "status": current.get("현행연혁코드", ""),
                "date": current.get("공포일자", ""),
                "announcement_no": current.get("공포번호", ""),
                "effective_date": current.get("시행일자", ""),
                "law_type": current.get("법령구분명", ""),
            },
            "original_text": original_text,
            "simplified_text": original_text,
            "text_simplified": False,
            "term_glossary": [],
            "glossary_status": "withheld",
            "terms_mapped": 0,
            "disclaimer": "이 도구는 조문 원문을 그대로 돌려줍니다. 법률 자문이 아닙니다.",
        }
        result["name_resolved_from"] = law_info.get("name_resolved_from", "official")
        if law_info.get("name_warnings"):
            result["warnings"] = list(law_info["name_warnings"])
        result["note"] = (
            "조문을 쉬운 말로 바꾸지 않았습니다(text_simplified: false): simplified_text는 original_text와 같은 법률 원문입니다. "
            "용어 해설(term_glossary)은 제공하지 않습니다(glossary_status: withheld): 법령용어DB의 '동의어' 연결에 법적 의미가 다른 "
            "쌍(배우자-반려자, 위법행위-불법행위, 재산관리인-관재인)이 있고 관계 표시만으로 가려낼 수 없어 어떤 연결도 안전하다고 "
            "보증할 수 없습니다. 용어는 lstrm_search / lstrm_service로 직접 확인하세요."
        )
        return result

    # ==================== TOOL 48: law_amendment_summary ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def law_amendment_summary(
        law_name: str,
        date_from: Annotated[str, Field(description="시작일 YYYYMMDD (기본 20100101). 기본적으로 '공포일' 기준이며 시행일이 아님 (date_basis로 변경). Start of range.")] = "20100101",
        date_to: Annotated[Optional[str], Field(description="종료일 YYYYMMDD (기본: 올해 말). 기본은 공포일 기준. End of range.")] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        date_basis: Annotated[str, Field(description="date_from/date_to를 무엇에 적용할지: 'announced'(기본, 공포일자) 또는 'effective'(시행일자; date_from 당시 시행 중이던 개정본도 in_force_at_period_start=true로 포함). Which date the range filters.")] = "announced",
        ctx: Context = None,
    ) -> dict:
        """
        List a law's revisions (법령 개정 이력 조회). date_from/date_to filter by 공포일 (announcement) by default, NOT 시행일; use date_basis="effective" to filter by 시행일 and keep the revision in force at date_from. For the text as of a date use law_as_of.

        Lists 연혁, 현행 and 시행예정 versions (MST) of one 법령ID (법률 preferred unless you name the 시행령).
        To compare an article between dates use article_amendment_diff with as_of_old/as_of_new.

        Args:
            law_name: Law name (e.g., "근로기준법")
            date_from: Start date YYYYMMDD (default "20100101")
            date_to: End date YYYYMMDD (default: end of the current year)
            oc: Optional OC override
            type: Response format - "JSON" (default), "XML", or "HTML"
            date_basis: "announced" (default) or "effective" (one record per (MST, 시행일자))

        Returns:
            revisions (date, effective_date, type, announcement_no, mst, status, law_type,
            mst_later_effective_dates: the MST's later 시행일, its text may hold 시행예정 wording), newest first

        Examples:
            >>> law_amendment_summary(law_name="근로기준법", date_from="20200101")
        """
        law_name = require_text(law_name, "law_name")
        resolved_oc = resolve_oc(override_oc=oc)
        fmt = _internal_format(type)
        date_to = date_to or end_of_current_year()
        validate_date_range(f"{date_from}~{date_to}", "date_from~date_to")

        # Resolve to one 법령ID and fetch all of its versions (eflaw, LID filter)
        law_info = _resolve_law_versions(law_name, resolved_oc, fmt, need_history=True, use_law_cache=True)
        if law_info.get("status") == "error":
            return law_info

        basis = (date_basis or "announced").strip().lower()
        if basis not in ("announced", "effective"):
            raise ValueError("date_basis must be 'announced' (공포일) or 'effective' (시행일).")
        if basis == "effective":
            ecands = build_candidates(law_info["rows"])
            in_range = [c for c in ecands if date_from <= c["effective_date"] <= date_to]
            start = select_as_of(ecands, date_from)["selected"]
            revisions = []
            if start is not None and all(start is not c for c in in_range):
                rec = revision_record(start["row"])
                rec["in_force_at_period_start"] = True
                revisions.append(rec)
            revisions.extend(revision_record(c["row"]) for c in in_range)
            revisions.sort(key=lambda r: (r["effective_date"], r["date"], r["announcement_no"]), reverse=True)
        else:
            revisions = [
                revision_record(row) for row in law_info["versions"]
                if date_from <= (row.get("공포일자", "") or "") <= date_to
            ]
        # #108: an MST can carry articles with a later 시행일 (단계 시행); its text (article_amendment_diff by
        # MST) may then hold wording not yet in force on this row's 시행일
        mst_dates: dict = {}
        for c in build_candidates(law_info["rows"]):
            mst_dates.setdefault(c["mst"], []).append(c["effective_date"])
        for rec in revisions:
            later = sorted(e for e in mst_dates.get(str(rec.get("mst", "")), []) if e > str(rec.get("effective_date", "")))
            if later:
                rec["mst_later_effective_dates"] = later
        current = law_info.get("current") or {}

        out = {
            "status": "ok",
            "law_name": law_info["law_name"],
            "query": law_name,
            "law_id": law_info["law_id"],
            "law_type": law_info["law_type"],
            "period": f"{date_from}~{date_to}",
            "current_mst": str(current.get("법령일련번호", "")),
            "revisions": revisions,
            "total_revisions": len(revisions),
            "total_versions": len(law_info["versions"]),
            "date_basis": basis,
            "date_filter_field": "시행일자" if basis == "effective" else "공포일자",
            "source": "eflaw_search (target=eflaw, 법령ID filter; 현행연혁코드 = status)",
        }
        out["name_resolved_from"] = law_info.get("name_resolved_from", "official")
        if law_info.get("warnings") or law_info.get("name_warnings"):
            out["warnings"] = list(law_info.get("name_warnings") or []) + list(law_info.get("warnings") or [])
        return out

    # ==================== TOOL 49: article_amendment_diff ====================
    # #108 review: a hard cap on the logical upstream requests of one call (cache hits included, so the cold
    # HTTP count can never be higher). Equal to the declared policy, which the app requires to be <= 5.
    ARTICLE_DIFF_CALL_BUDGET = _TOOL_POLICIES["article_amendment_diff"]["upstream_calls"]

    # per-call facts the CALL_BUDGET answer needs (input was a 법령ID; eflaw 본문 was 미신청)
    _article_diff_state: _ContextVar = _ContextVar("lexlink_article_diff_state", default=None)

    def _diff_state() -> dict:
        st = _article_diff_state.get()
        return st if st is not None else {}

    def _article_diff_budget_error(detail: str = "") -> dict:
        st = _diff_state()
        hints = []
        if st.get("not_subscribed"):
            detail += (" (eflaw 본문 API 미신청: 기준일별 본문을 읽을 수 없어 MST 단위 본문과 확인 조회에 호출을 썼음)")
            hints.append("open.law.go.kr에서 현행·시행일 법령 본문(eflaw) API를 신청하면 기준일별 문구를 읽을 수 있습니다.")
        elif not st.get("by_id"):
            hints.append("법령명 대신 6자리 법령ID(law_name='001809' 형식)를 주면 이름 검색을 건너뜁니다.")
        hints.append("기준일 하나씩 law_as_of(law_name, as_of, article)로 조회해 비교할 수 있습니다.")
        return create_error_response(
            error_code=ErrorCode.VALIDATION_ERROR,
            message=(f"호출 상한({ARTICLE_DIFF_CALL_BUDGET}회) 안에서 두 쪽의 조문을 확정하지 못했습니다{detail}. "
                     "No comparison is given rather than an unverified one."),
            hints=hints, reason="CALL_BUDGET")

    class _DiffSideError(Exception):
        """A date side whose in-force text could not be read: the call answers with ``response``."""

        def __init__(self, response: dict):
            super().__init__(response.get("message", ""))
            self.response = response

    def _article_diff_call_guard(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            token = _article_diff_state.set({})
            try:
                return fn(*args, **kwargs)
            except CallCapExceeded:
                return _article_diff_budget_error()
            except _DiffSideError as e:
                return e.response
            finally:
                _article_diff_state.reset(token)
        return wrapper

    def _obj_particle(label: str) -> str:
        """을/를 for an article label (제2조 → 를, 제2조의3 → 을)."""
        ch = (label or "")[-1:]
        if ch.isdigit():
            return "을" if ch in "013678" else "를"
        if "가" <= ch <= "힣":
            return "을" if (ord(ch) - 0xAC00) % 28 else "를"
        return "을(를)"

    def _nows(text: Optional[str]) -> str:
        return re.sub(r"\s+", "", text or "")

    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    @with_logical_counter
    @_article_diff_call_guard
    def article_amendment_diff(
        mst_old: Optional[Union[str, int]] = None,
        mst_new: Optional[Union[str, int]] = None,
        article: Optional[Union[int, str]] = None,
        article_branch: Union[int, str] = 0,
        oc: Optional[str] = None,
        type: str = "JSON",
        law_name: Optional[str] = None,
        as_of_old: Optional[Union[str, int]] = None,
        as_of_new: Optional[Union[str, int]] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Compare one article between two law versions or two dates (조문 신구대조).

        A date side takes the text in force that day (as law_as_of). An MST may hold 시행예정 wording
        (단계 시행): that side gets not_yet_effective and a warning. For changes between dates pass dates.

        Args:
            mst_old: Older MST, or as_of_old
            mst_new: Newer MST, or as_of_new
            article: Article (52, "제52조", "35의5")
            article_branch: Branch (2 → 제52조의2)
            oc: Optional OC override
            type: JSON (default), XML or HTML
            law_name: Law name or 법령ID (with as_of_*)
            as_of_old: Older date (20240101)
            as_of_new: Newer date

        Returns:
            old_version/new_version (mst, effective_date, article_effective, text, as_of), changes,
            unified_diff, mode, warnings

        Examples:
            >>> article_amendment_diff(law_name="주택법", as_of_old="20240101", as_of_new="20261215", article=2)
        """
        set_call_cap(ARTICLE_DIFF_CALL_BUDGET)
        resolved_oc = resolve_oc(override_oc=oc)
        fmt = _internal_format(type)
        if article in (None, ""):
            raise ValueError("article is required (조문 번호, 예: 2, '제2조', '35의5').")
        mst_old, mst_new = stringify_id(mst_old, mst_new)
        date_old = normalize_as_of(as_of_old) if as_of_old not in (None, "") else None
        date_new = normalize_as_of(as_of_new) if as_of_new not in (None, "") else None
        for side, mst_, date_ in (("old", mst_old, date_old), ("new", mst_new, date_new)):
            if mst_ and date_:
                raise ValueError(f"mst_{side}와 as_of_{side} 중 하나만 주세요 (Give either mst_{side} or as_of_{side}).")
            if not mst_ and not date_:
                raise ValueError(f"mst_{side} 또는 as_of_{side}가 필요합니다 (법령일련번호 또는 기준일).")
        if date_old and date_new and date_old > date_new:
            raise ValueError(f"as_of_old ({date_old}) must not be later than as_of_new ({date_new}).")
        if (date_old or date_new) and not (law_name or "").strip():
            raise ValueError("as_of_old/as_of_new를 쓰려면 law_name(법령명 또는 6자리 법령ID)이 필요합니다.")
        article, article_branch = normalize_article(article, article_branch)
        article_display = article_label(article, article_branch)
        wanted = (article, article_branch)
        today = _today()
        warnings: list = []
        mode = "as_of" if (date_old and date_new) else ("mst" if not (date_old or date_new) else "mixed")
        if mode == "mst" and (law_name or "").strip():
            warnings.append("law_name은 as_of_old/as_of_new와 함께일 때만 씁니다. MST 두 개로 비교했고 law_name은 무시했습니다.")

        def _left() -> int:
            return ARTICLE_DIFF_CALL_BUDGET - (logical_calls() or 0)

        # ---- date sides: one law history (law_as_of's version rules), the (MST, 시행일) in force on each date
        law_head: dict = {}
        cands: list = []
        cut_below = None
        history_short = False   # the history stopped at the page cap before reaching the earliest date
        if date_old or date_new:
            name = law_name.strip()
            floor = min(d for d in (date_old, date_new) if d)   # versions older than the one in force here are not needed
            fetch_need = 2   # one article request per side (a date side or an MST side)
            by_id = re.fullmatch(r"\d{1,6}", name) is not None
            _diff_state()["by_id"] = by_id
            if by_id:
                law_id, name_warnings = name.zfill(6), []
            else:
                found = _law_id_by_name(name, resolved_oc)
                if found.get("status") == "error":
                    return found
                law_id, name_warnings = found["law_id"], found["warnings"]
            pages = _left() - fetch_need
            if pages < 1:
                return _article_diff_budget_error(" (법령명 확인에 호출을 써서 연혁을 읽을 수 없음)")
            info = _resolve_law_versions("", resolved_oc, fmt, need_history=True, law_id=law_id,
                                         history_floor=floor, max_pages=pages)
            if info.get("status") == "error":
                return info
            cands = build_candidates(info["rows"])
            if not cands:
                raise ToolValidationError(f"법령 '{name}'의 시행일별 버전을 찾을 수 없습니다.",
                                          hints=["정식 법령명 또는 6자리 법령ID로 다시 시도하세요."])
            law_head = {"law_id": info["law_id"], "law_name": info["law_name"]}
            cut_below = info.get("history_cut_below")
            history_short = bool(info.get("history_page_cap_hit"))
            if history_short and not cut_below:
                cut_below = cands[0]["effective_date"]   # rows older than this were not read
            warnings += [str(w) for w in name_warnings]

        fetched: dict = {}   # (mst, 시행일) -> (info, source); a pair is fetched once per call

        def _jo_safe(c: dict) -> bool:
            """JO may answer this (MST, 시행일): it is the MST's first 시행일. With a cut history that is known only
            when every row of the MST was read (공포일 after the oldest 시행일 read, so no 시행일 of it is older)."""
            if _is_staged_later_date(c, cands):
                return False
            return not cut_below or str(c["row"].get("공포일자", "") or "") > cut_below

        def _eflaw(c: dict, jo: Optional[str]) -> dict:
            params = {"oc": resolved_oc, "target": "eflaw", "type": fmt, "mst": c["mst"], "ef_yd": c["effective_date"]}
            if jo:
                params["jo"] = jo
            return run_service(get_client=_get_client, target="eflaw", response_type=fmt,
                               snake_params=params, sections="full")

        def _in_force_text(c: dict, d: str):
            """(article info, text_source) of the article in force on ``d`` in (MST, 시행일) ``c``.

            JO answers the unit of the MST's first 시행일 (#91), so it is used only for that date: its answer
            (also "no such article") is that date's text, unless the unit's 조문시행일자 is after ``d``. Otherwise
            the whole body of that 시행일 (MST + efYd, no JO), which is what law_as_of reads too."""
            key = (c["mst"], c["effective_date"])
            hit = fetched.get(key)
            if isinstance(hit, ArticleNotFoundError):
                raise hit
            if hit:
                return hit
            if _jo_safe(c):
                res = _eflaw(c, format_article_number(*wanted))
                if res.get("error_code") == ErrorCode.API_NOT_SUBSCRIBED:
                    _diff_state()["not_subscribed"] = True
                    try:
                        got = _fetch_article(c["mst"], article, article_branch, resolved_oc, fmt)
                    except _UpstreamFetchError as e:
                        raise _DiffSideError(_side_failure(c["mst"], c["effective_date"], e.result))
                    warnings.append("eflaw 본문 API 미신청으로 target=law(MST 단위)로 조회했습니다. "
                                    "단계 시행 MST면 다른 시행일의 문구일 수 있습니다.")
                    fetched[key] = (got, "law_mst")
                    return fetched[key]
                if res.get("status") == "ok" or res.get("error_code") == ErrorCode.NOT_FOUND:
                    try:
                        if res.get("status") != "ok":
                            raise ArticleNotFoundError("JO: 일치하는 조문 없음")
                        got = extract_article(res.get("raw_content", ""), fmt, *wanted)
                    except ArticleNotFoundError:
                        fetched[key] = ArticleNotFoundError(f"MST {c['mst']}(시행일 {c['effective_date']})에 {article_display}이(가) 없습니다.")
                        raise fetched[key]
                    if (got.get("effective") or "") <= d:
                        fetched[key] = (got, "eflaw_jo")
                        return fetched[key]
                    # the unit is dated after d: the whole body below (the call cap aborts if it does not fit)
                else:
                    raise _DiffSideError(_side_failure(c["mst"], c["effective_date"], res))
            whole = _eflaw(c, None)
            state, got = _article_from_whole_body(whole, c["effective_date"], fmt, wanted)
            if state == "absent":
                raise ArticleNotFoundError(f"MST {c['mst']}(시행일 {c['effective_date']}) 본문 전체에 {article_display}이(가) 없습니다.")
            if state != "ok":
                raise _DiffSideError(_side_failure(c["mst"], c["effective_date"], whole, state))
            fetched[key] = (got, "eflaw_whole_body")
            return fetched[key]

        def _side_failure(mst: str, ef: Optional[str], res: dict, state: str = "") -> dict:
            """The error answer for a side whose text could not be read (date or MST side): the upstream code is
            kept (TIMEOUT, UPSTREAM_ERROR, API_NOT_SUBSCRIBED ...), never VALIDATION_ERROR. #120: the retry hint
            only for TIMEOUT/UPSTREAM_ERROR; 미신청 (also may_be_not_subscribed) gets the subscription hint; every
            other code keeps the upstream's own hints and ``oc_source`` (OC_AUTH_FAILED: IP registration, OC)."""
            failed = res.get("status") != "ok"
            code = (res.get("error_code") if failed else None) or ErrorCode.UPSTREAM_ERROR
            why = str(res.get("message") or (res.get("error_code") if failed else None) or state or "unusable").strip().rstrip(".")
            guide, extra = failure_guidance(res if failed else None, code,
                                            "open.law.go.kr에서 해당 법령 본문 API(eflaw/law)를 신청하세요.",
                                            ["잠시 후 다시 시도하세요."])
            hints = ["조회 실패이지 조문 없음이 아닙니다.", *guide]
            where = f"MST {mst}" + (f"(시행 {ef})" if ef else "")
            return create_error_response(
                error_code=code,
                message=(f"{where}의 {article_display}{_obj_particle(article_display)} 읽지 못해 비교하지 않았습니다: {why}. "
                         "Upstream request failed; no comparison is given."),
                hints=hints,
                failed_side={"mst": mst, "effective_date": ef, "state": state or None}, **extra)

        def _date_side(d: str):
            """(article info | None, note | None, extra meta) for the date side ``d``."""
            sel = select_as_of(cands, d)
            c = sel["selected"]
            if sel["outcome"] == "before_first_version":
                if history_short:   # older versions were not read (page cap): never call it "before the law"
                    raise CallCapExceeded(ARTICLE_DIFF_CALL_BUDGET)
                return None, f"기준일 {d}에는 이 법령(법령ID {law_head['law_id']})의 첫 버전이 시행되기 전입니다.", \
                    {"mst": "", "as_of": d, "side_status": "before_first_version"}
            if sel["outcome"] == "repealed":
                return None, f"기준일 {d}에는 법령이 폐지된 뒤입니다(폐지 MST {c['mst']}, 시행 {c['effective_date']}).", \
                    {"mst": "", "as_of": d, "side_status": "repealed"}
            if history_short and c["effective_date"] == cands[0]["effective_date"]:
                raise CallCapExceeded(ARTICLE_DIFF_CALL_BUDGET)   # same-day rows may sit on the unread page
            extra = {"mst": c["mst"], "as_of": d, "selected_effective_date": c["effective_date"]}
            try:
                got, source = _in_force_text(c, d)
            except ArticleNotFoundError:
                extra["side_status"] = "article_absent"
                return None, f"기준일 {d}에 시행 중인 버전(MST {c['mst']}, 시행 {c['effective_date']})에 {article_display}이(가) 없습니다.", extra
            got = dict(got, mst=c["mst"])
            extra["text_source"] = source
            ae = str(got.get("effective") or "")
            if ae > d:
                if source == "law_mst":
                    code, why = ErrorCode.API_NOT_SUBSCRIBED, (
                        f"eflaw 본문 API 미신청: MST 단위 본문(target=law)의 조문시행일자가 {ae}로 표시되어 그 날짜의 "
                        "시행 문구를 확인할 수 없습니다(업스트림은 그 MST의 조문 전체에 같은 날짜를 붙임)")
                    hints = ["open.law.go.kr에서 현행·시행일 법령 본문(eflaw) API를 신청하면 기준일별 문구를 읽을 수 있습니다."]
                else:
                    code, why = ErrorCode.UPSTREAM_ERROR, f"업스트림 본문의 조문시행일자({ae})가 기준일보다 뒤입니다"
                    hints = ["law_as_of(law_name, as_of, article)로 그날 시행 문구를 따로 확인하세요."]
                raise _DiffSideError(create_error_response(
                    error_code=code,
                    message=(f"기준일 {d}에 시행 중인 {article_display} 문구를 읽지 못해 비교하지 않았습니다(MST {c['mst']}, "
                             f"시행 {c['effective_date']}): {why}. The text in force on {d} could not be read."),
                    hints=hints, reason="IN_FORCE_TEXT_UNAVAILABLE"))
            if d > today:
                extra["as_of_in_future"] = True
                warnings.append(f"기준일 {d}는 미래 날짜입니다. 오늘({today}) 알려진 개정만 반영합니다.")
            return got, None, extra

        missing_versions: list[str] = []
        absent_law: dict = {}

        def _mst_side(mst: str):
            try:
                return _fetch_article(mst, article, article_branch, resolved_oc, fmt), None, {}
            except _UpstreamFetchError as e:
                raise _DiffSideError(_side_failure(mst, None, e.result))
            except VersionNotFoundError as e:
                # The version itself is unknown: the article cannot be called added/deleted.
                missing_versions.append(mst)
                return None, str(e), {}
            except ArticleNotFoundError as e:
                absent_law[mst] = e.law or {}
                return None, str(e), {}

        old_info, old_err, old_extra = _date_side(date_old) if date_old else _mst_side(mst_old)
        new_info, new_err, new_extra = _date_side(date_new) if date_new else _mst_side(mst_new)
        mst_old = mst_old or old_extra.get("mst", "")
        mst_new = mst_new or new_extra.get("mst", "")

        if missing_versions:
            return create_error_response(
                error_code=ErrorCode.NOT_FOUND,
                message=(f"MST {', '.join(missing_versions)}에 해당하는 법령 버전을 찾을 수 없어 "
                         f"{article_display}를 비교할 수 없습니다. "
                         "No law version exists for that MST, so no added/deleted verdict is given."),
                hints=[h for h in (old_err, new_err) if h] + [
                    "law_amendment_summary 결과의 mst(법령일련번호)를 그대로 사용하세요.",
                ],
            )

        if old_info is None and new_info is None:
            tail = ("조문 번호/가지번호가 맞는지 확인하세요." if mode == "as_of" else
                    "law_amendment_summary로 같은 법령ID의 MST인지, 조문 번호/가지번호가 맞는지 확인하세요.")
            raise ToolValidationError(
                f"{article_display} 텍스트를 두 쪽(MST {mst_old or '-'}, {mst_new or '-'}) 모두에서 찾을 수 없습니다.",
                hints=list(dict.fromkeys([h for h in (old_err, new_err) if h] + [tail])),
            )

        # An article missing from one side is only "added/deleted" when both MSTs are versions of
        # the same law (법령ID survives renames; names may differ). Otherwise there is no verdict.
        old_law = (old_info or {}).get("law") or absent_law.get(mst_old) or (law_head if date_old else {})
        new_law = (new_info or {}).get("law") or absent_law.get(mst_new) or (law_head if date_new else {})
        if old_law.get("law_id") and new_law.get("law_id") and old_law["law_id"] != new_law["law_id"]:
            return create_error_response(
                error_code=ErrorCode.VALIDATION_ERROR,
                message=(f"MST {mst_old}({old_law.get('law_name', '?')}, 법령ID {old_law['law_id']})와 "
                         f"MST {mst_new}({new_law.get('law_name', '?')}, 법령ID {new_law['law_id']})는 서로 다른 법령이라 "
                         f"{article_display}를 비교할 수 없습니다. "
                         "The two MSTs belong to different laws, so no comparison or added/deleted verdict is given."),
                hints=["law_amendment_summary로 같은 법령ID의 MST 두 개를 골라 비교하세요."],
            )
        else_warning = None
        if (old_info is None) != (new_info is None) and not (old_law.get("law_id") and new_law.get("law_id")):
            else_warning = ("조문이 없는 쪽 버전의 법령ID를 확인하지 못해 같은 법령인지 검증되지 않았습니다 "
                            "(신설/삭제 판단은 같은 법령일 때만 유효).")

        def _meta(info_, mst_, err_, extra_):
            m = _version_meta(info_) if info_ else {"mst": mst_, "text": "", "note": err_}
            if extra_:
                m.update({k: v for k, v in extra_.items() if k != "mst" or not m.get("mst")})
                if extra_.get("selected_effective_date"):
                    m["effective_date"] = extra_["selected_effective_date"]   # the chosen (MST, 시행일)
            return m

        old_meta = _meta(old_info, mst_old, old_err, old_extra)
        new_meta = _meta(new_info, mst_new, new_err, new_extra)
        result_flags: dict = {}
        # an MST side's text follows the MST's last 시행일; when that 조문시행일자 is still ahead the wording may
        # (or may not) differ from the text in force today
        for side_label, meta_, is_date in (("구", old_meta, bool(date_old)), ("신", new_meta, bool(date_new))):
            ae = re.sub(r"\D", "", str(meta_.get("article_effective") or ""))
            if not is_date and meta_.get("text") and len(ae) == 8 and ae > today:
                meta_["not_yet_effective"] = True
                warnings.append(f"{side_label} 쪽(MST {meta_.get('mst')})은 {ae[:4]}-{ae[4:6]}-{ae[6:]} 시행 기준 본문입니다"
                                f"(오늘 {today} 기준 시행 전, 현재 시행 문구와 다를 수 있음). "
                                "날짜 기준 비교는 law_name과 as_of_old/as_of_new를 쓰세요.")
        if mode == "mixed":
            eo, en = str(old_meta.get("effective_date") or ""), str(new_meta.get("effective_date") or "")
            if eo and en and eo > en:
                result_flags["sides_reversed"] = True
                warnings.append(f"구 쪽 시행일({eo})이 신 쪽 시행일({en})보다 늦습니다. 구/신이 뒤바뀌었는지 확인하세요.")
        old_text = old_meta.get("text", "")
        new_text = new_meta.get("text", "")

        same_law = bool(
            old_info and new_info
            and old_info["law"].get("law_id") and new_info["law"].get("law_id")
            and old_info["law"].get("law_id") == new_info["law"].get("law_id")
        )
        warning = None
        if old_info and new_info and not same_law and not (date_old and date_new):
            warning = (
                f"서로 다른 법령을 비교하고 있습니다: {old_info['law'].get('law_name')} "
                f"(ID {old_info['law'].get('law_id')}) vs {new_info['law'].get('law_name')} "
                f"(ID {new_info['law'].get('law_id')})"
            )

        # Handle article added/deleted
        if not old_text:
            result = {
                "status": "ok",
                "article": article_display,
                "old_version": old_meta,
                "new_version": new_meta,
                "has_changes": True,
                "changes": [{"type": "added", "old_line": None, "new_line": line} for line in new_text.splitlines()],
                "unified_diff": "\n".join(f"+{line}" for line in new_text.splitlines()),
                "summary": "Article added in new version (old version has no such article)",
            }
        elif not new_text:
            result = {
                "status": "ok",
                "article": article_display,
                "old_version": old_meta,
                "new_version": new_meta,
                "has_changes": True,
                "changes": [{"type": "deleted", "old_line": line, "new_line": None} for line in old_text.splitlines()],
                "unified_diff": "\n".join(f"-{line}" for line in old_text.splitlines()),
                "summary": "Article deleted in new version (new version has no such article)",
            }
        else:
            changes, unified, summary = compute_text_diff(old_text, new_text)
            # #108 review: the verdict ignores whitespace and notation (〈〉/<>, tag date separators), as law_as_of's
            # same_text does; such lines stay in changes, labelled whitespace_only or format_only
            ws_all = _nows(old_text) == _nows(new_text)
            fmt_all = not ws_all and same_text(old_text, new_text)
            for ch in changes:
                a, b = ch.get("old_line"), ch.get("new_line")
                if ws_all or (ch.get("type") == "modified" and _nows(a) == _nows(b)) \
                        or (ch.get("type") in ("added", "deleted") and not _nows(a or b)):
                    ch["whitespace_only"] = True
                elif fmt_all or (ch.get("type") == "modified" and same_text(a, b)):
                    ch["format_only"] = True
            real = [ch for ch in changes if not (ch.get("whitespace_only") or ch.get("format_only"))]
            result = {
                "status": "ok",
                "article": article_display,
                "old_version": old_meta,
                "new_version": new_meta,
                "has_changes": bool(real),
                "changes": changes,
                "unified_diff": unified,
                "summary": (summary if real else "No textual changes between the two versions"
                            + (" (whitespace/notation only)" if changes else "")),
            }
            n_ws = sum(1 for ch in changes if ch.get("whitespace_only"))
            n_fmt = sum(1 for ch in changes if ch.get("format_only"))
            if n_ws:
                result["whitespace_only_changes"] = n_ws
            if n_fmt:
                result["format_only_changes"] = n_fmt
        result["mode"] = mode
        result.update(result_flags)
        if law_head:
            result["law"] = law_head
        warning = warning or else_warning
        if warning:
            result["warning"] = warning
        if warnings:
            result["warnings"] = list(dict.fromkeys(warnings))
        return result

    def _law_id_by_name(name: str, resolved_oc: str) -> dict:
        """{"law_id", "warnings"} for a law name in at most two searches (article_amendment_diff's call budget),
        or an error response / LAW_NOT_FOUND.

        1. lawSearch target=law (current laws; matches 법령명한글 and 법령약칭명, so a 약칭 missing from the local
           alias table costs nothing extra). A registered alias (자통법) is searched under its official name.
        2. Only on a miss: target=eflaw nw=1,2,3 (repealed laws and laws without a current row).
        Exact name, then exact 법령약칭명; 법률 preferred unless a 시행령/시행규칙 is named (select_law_rows)."""
        query = _clean_law_name(name) or name
        official = get_resolver().resolve(query)
        alias = bool(official) and normalize_law_name(official) != normalize_law_name(query)
        search_name = official if alias else query
        seen: list = []
        for target, extra in (("law", {}), ("eflaw", {"nw": "1,2,3"})):
            params = {"oc": resolved_oc, "target": target, "type": "JSON", "query": search_name,
                      "display": 100, "page": 1, **extra}
            res = run_search(get_client=_get_client, target=target, query=search_name, snake_params=params,
                             response_type="JSON", display=100)
            err = _result_error(res, f"{target} 법령명 검색")
            if err:
                return _upstream_failure_response(name, err, res)
            rows = law_rows(res)
            if not rows and not _search_body_valid(res, "JSON"):
                return _upstream_failure_response(name, {"source": f"{target} 법령명 검색 (응답 해석 불가)",
                                                         "error_code": ErrorCode.UPSTREAM_ERROR})
            seen += rows
            if law_name_match_kind(rows, search_name):
                hit = select_law_rows(rows, search_name, strict=True)[0]
                warns = []
                if alias or normalize_law_name(hit.get("법령명한글")) != normalize_law_name(search_name):
                    warns.append(f"입력값 '{name}'은(는) 약칭입니다. 정식 법령명 '{hit.get('법령명한글', '')}'"
                                 f"(법령ID {hit.get('법령ID', '')})로 해석했습니다.")
                return {"law_id": hit.get("법령ID", ""), "warnings": warns}
        cands = closest_law_candidates(seen, name)
        hints = ["정식 법령명(예: '주택법') 또는 6자리 법령ID로 다시 시도하세요. 비슷한 이름의 다른 법령으로 대신 조회하지 않습니다."]
        if cands:
            hints.insert(0, "가장 가까운 후보: " + ", ".join(
                f"{c['law_name']}(법령ID {c['law_id']})" if c["law_id"] else c["law_name"] for c in cands))
        raise ToolValidationError(
            f"법령 '{name}'을(를) 찾을 수 없습니다: 법령명 또는 법령약칭명이 정확히 일치하는 법령이 없습니다.",
            hints=hints, extra={"reason": "LAW_NOT_FOUND", "candidates": cands})

    def _clean_law_name(name: str) -> str:
        """Query form: no quotes/brackets around the name, ·→ㆍ (law names use ㆍ)."""
        return re.sub(r"[「」『』\"'“”‘’]", "", name or "").replace("·", "ㆍ").strip()

    def _squash_law_name(name: str) -> str:
        return normalize_law_name(name)

    def _name_check(requested: str, resolved: dict):
        """(error response | None, warnings): the resolved law must be the requested one.

        Defensive: _resolve_law_versions already returns only an exact/약칭/별칭 match (or LAW_NOT_FOUND),
        so a mismatch here means a stale or hand-built ``resolved``.
        Same name (whitespace and ·/ㆍ ignored) passes. A 법령약칭명 match passes with a
        ``resolved_name_differs`` warning. Anything else is NOT_FOUND, never another law.
        """
        want = _squash_law_name(requested)
        got = resolved.get("law_name", "")
        if _squash_law_name(got) == want:
            return None, []
        abbrs = {_squash_law_name(r.get("법령약칭명", "")) for r in resolved.get("rows", []) if isinstance(r, dict)}
        if want and want in abbrs:
            return None, [f"resolved_name_differs: 요청 '{requested}'은 약칭이며 '{got}'(법령ID {resolved.get('law_id', '')})로 조회했습니다."]
        cid = resolved.get("law_id", "")
        hints = ["정식 법령명 또는 법령약칭으로 다시 시도하거나, 법령ID(id/law_id)를 지정하세요.",
                 f"가장 가까운 검색 결과 '{got}'의 법령ID는 {cid}입니다."]
        if same_law_name_spelling(got, requested):   # #86: the ID-call line only for the same name
            hints[1] += f" 그 법령이 맞으면 id/law_id={cid}로 호출하세요."
        if want not in _squash_law_name(got) and _squash_law_name(got) not in want:
            hints.append(f"'{requested}'은(는) 약칭일 수 있으나 약칭표에 없습니다. 전체 공식 명칭"
                         "(예: '정보통신망 이용촉진 및 정보보호 등에 관한 법률')으로 다시 호출하세요.")
        alias = get_resolver().resolve(_clean_law_name(requested))
        if alias and _squash_law_name(alias) == _squash_law_name(got):
            return None, [f"resolved_name_differs: 요청 '{requested}'은 약칭이며 '{got}'(법령ID {resolved.get('law_id', '')})로 조회했습니다."]
        err = create_error_response(
            error_code=ErrorCode.NOT_FOUND,
            message=(f"법령 '{requested}'과(와) 이름이 같은 법령을 찾지 못했습니다(가장 가까운 검색 결과: '{got}'). "
                     f"No law named '{requested}' (closest search hit: '{got}', not used)."),
            hints=hints,
        )
        return err, []

    # ==================== TOOL: law_info ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def law_info(
        law_name: Annotated[Optional[str], Field(description="법령명(정확한 명칭 권장). id/mst 중 하나가 없으면 필수. Law name.")] = None,
        id: Annotated[Optional[Union[str, int]], Field(description="법령ID. 현행본의 정보를 돌려준다. Law ID (current revision).")] = None,
        mst: Annotated[Optional[Union[str, int]], Field(description="법령일련번호(MST). 특정 개정본(시행예정 포함)의 제개정이유를 볼 때. Revision serial number.")] = None,
        reason_offset: Annotated[int, Field(ge=0, description="제개정이유 글자 위치(0부터). 응답의 reason_next_offset으로 이어 읽기. Character offset into the reason text.")] = 0,
        reason_max_chars: Annotated[int, Field(ge=200, le=20000, description="제개정이유 한 번에 돌려줄 최대 글자 수(200~20000, 기본 3000). Page size in characters.")] = 3000,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Law metadata: 제개정이유, 소관부처, 연락부서(담당 부서·전화) (법령 정보 조회).

        Returns the 소관부처, the contact department and phone, the revision kind (제개정구분),
        공포번호/공포일자, 시행일자 and the 제개정이유 (the reason for THIS revision, as published) of one
        revision. Give a law_name or id for the current revision, or an mst for a specific one (e.g. a
        시행예정 revision from upcoming_changes). The reason is cut to reason_max_chars; continue with
        reason_offset=reason_next_offset. 제정/폐지 등 reason이 없는 개정은 reason_available=false.
        Upstream carries the reason only on a whole-law request, so this tool reads the whole law
        (large laws are about 1MB upstream) but returns only the fields above. The article text itself is
        not returned: use law_service/eflaw_service (with jo) or law_as_of.

        Args:
            law_name: Law name (e.g., "민법"); resolved to the current revision
            id: 법령ID (current revision)
            mst: 법령일련번호 of one revision
            reason_offset: Start of the reason slice, in characters (default 0)
            reason_max_chars: Slice size in characters, 200..20000 (default 3000)
            oc: Optional OC override

        Returns:
            law_info {law_id, law_name, law_type, ministry, ministry_code, contact_dept, phone,
            contact_depts, amendment_type, promulgation_no, promulgation_date, effective_date, mst},
            reason_excerpt, reason_chars, reason_offset, reason_truncated, reason_next_offset (when cut),
            reason_available

        Examples:
            >>> law_info(law_name="민법")
            >>> law_info(mst="291317", reason_max_chars=1000)
        """
        (id, mst, _) = stringify_id(id, mst, None)
        has_name = bool(law_name and str(law_name).strip())
        if not has_name and not id and not mst:
            raise ValueError("One of 'law_name', 'id' or 'mst' is required")
        resolved_oc = resolve_oc(override_oc=oc)
        resolved_mst = ""
        warnings: list = []
        if sum(bool(x) for x in (mst, id, has_name)) > 1:
            used = "mst" if mst else "id"
            warnings.append(f"conflicting_identifiers: law_name/id/mst를 함께 줬습니다. 우선순위 mst > id > law_name에 따라 {used}만 사용했습니다.")
        if mst:
            snake = {"oc": resolved_oc, "target": "law", "type": "JSON", "mst": mst}
            resolved_mst = mst
        elif id:
            snake = {"oc": resolved_oc, "target": "law", "type": "JSON", "id": id}
            cur_result = run_search(
                get_client=_get_client, target="eflaw", query="",
                snake_params={"oc": resolved_oc, "target": "eflaw", "type": "JSON", "lid": id, "display": 1, "page": 1},
                response_type="JSON", display=1, ranking_field=None, list_type=None)
            cur_rows = [r for r in law_rows(cur_result) if r.get("법령ID") == id]
            if cur_rows:
                resolved_mst = str(cur_rows[0].get("법령일련번호", "") or "")
        else:
            name = _clean_law_name(require_text(law_name, "law_name"))
            resolved = _resolve_law_versions(name, resolved_oc, "JSON", exact_retry=True)
            if resolved.get("status") == "error":
                return resolved
            name_err, name_warn = _name_check(name, resolved)
            if name_err:
                return name_err
            warnings.extend(name_warn)
            cur = resolved.get("current") or {}
            resolved_mst = str(cur.get("법령일련번호", "") or "")
            snake = {"oc": resolved_oc, "target": "law", "type": "JSON"}
            if resolved_mst:
                snake["mst"] = resolved_mst
            else:
                snake["id"] = resolved["law_id"]
            if resolved.get("same_name_laws"):
                warnings.append("같은 이름의 다른 법령ID가 있습니다(same_name_laws): " + ", ".join(
                    f"{s['law_id']}({s['law_type']})" for s in resolved["same_name_laws"]))
        result = run_service(get_client=_get_client, target="law", snake_params=snake,
                             response_type="JSON", sections="full")
        if result.get("status") != "ok":
            return result
        parsed = law_info_mod.parse_law_info(result.get("raw_content", ""))
        if parsed is None:
            return create_error_response(
                error_code=ErrorCode.NOT_FOUND,
                message="법령 기본정보를 찾지 못했습니다. No law header in the upstream response.",
                hints=["law_name/id/mst를 확인하세요. 시행예정 개정은 upcoming_changes의 mst를 쓰세요."],
            )
        info = parsed["info"]
        info["mst"] = resolved_mst
        paged = law_info_mod.page_reason(parsed["reason"], reason_offset, reason_max_chars)
        out = {"status": "ok", "law_info": info, "reason_applies_to_this_law": True, "reason_available": bool(parsed["reason"]), **paged,
               "source": "lawService.do target=law (기본정보 + 제개정이유)"}
        if not parsed["reason"]:
            out["note"] = "이 개정본에는 제개정이유가 없습니다(제정·폐지·일괄개정 등은 비어 있을 수 있음)."
        elif reason_offset >= len(parsed["reason"]):
            out["note"] = "reason_offset이 제개정이유 길이를 넘었습니다."
        if info["amendment_type"] in ("타법개정", "타법폐지"):
            out["reason_applies_to_this_law"] = False
            out["reason_note"] = ("제개정구분이 타법개정/타법폐지입니다: 제개정이유는 이 법이 아니라 이 법을 고친 "
                                  "다른 법률의 것일 수 있습니다.")
        if warnings:
            out["warnings"] = warnings
        return out

    # ==================== TOOL: law_hierarchy ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    @with_logical_counter
    def law_hierarchy(
        law_name: Annotated[Optional[str], Field(description="법령명(정확한 명칭 권장). law_id/mst 중 하나가 없으면 필수. Law name.")] = None,
        law_id: Annotated[Optional[Union[str, int]], Field(description="법령ID(현행본). Law ID.")] = None,
        mst: Annotated[Optional[Union[str, int]], Field(description="법령일련번호(MST). 이 법령의 체계를 찾는 용도일 뿐, 업스트림은 MST를 무시하고 항상 현행 체계도를 준다(다르면 requested_mst와 mst_not_honored 경고). Revision serial; the upstream always answers with the CURRENT hierarchy.")] = None,
        max_items: Annotated[Optional[int], Field(ge=1, le=law_hierarchy_mod.MAX_ITEMS_CAP, description="단계(level)마다 돌려줄 최대 항목 수(기본 30, 자치법규 단계는 기본 10). 명시하면 자치법규 단계 기본값도 이 값으로 덮어쓴다. 비우면 기본값. Items per level; when given it also overrides the 자치법규 default.")] = None,
        max_total_items: Annotated[Optional[int], Field(ge=1, le=law_hierarchy_mod.MAX_TOTAL_CAP, description="tree 전체 항목 상한(기본 100, 최대 500; 넘으면 자치법규 단계부터 자른다). Items over the whole tree. Always includes the queried law.")] = None,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Short law hierarchy (법령 체계도): 법률 - 시행령 - 시행규칙 - 행정규칙 - 자치법규. CURRENT system only.

        Reads law.go.kr lsStmd (one small call, unlike chain_law_system's lsDelegated delegation tree)
        and returns a one-line statement, the law header, the tree as levels (path such as
        "시행령/시행규칙/행정규칙/훈령", each with total and items [{name, id, mst | admrul_seq | ordin_seq,
        kind, effective_date, parent}]; url_templates give the OC-free law.go.kr page for each serial), related_laws and an OC-free source_url. A level is cut to
        max_items (default 30; 자치법규 levels 10) and the whole tree to max_total_items (default 100,
        자치법규 cut first; the queried law is always listed); truncated levels say how many were omitted. The levels are the upstream
        slots: "시행령" directly under a 법률 can also hold 대법원규칙·국회규칙 etc. (see each item's kind;
        the statement lists them, e.g. "시행령 4(대통령령 1·대법원규칙 3)"). The upstream ignores MST and
        always returns the current system (requested_mst + mst_not_honored when they differ). A 시행령 or
        시행규칙 input returns the same tree of its top 법률 (the input is marked queried=true).
        statement and counts are UNIQUE laws/rules; a level's total counts every appearance (the same
        행정규칙 hangs under several parents), see counts_note. Upstream calls: at most 5 (name
        resolution is capped at 4; over that a structured error asks for law_id). The tree lists names and
        identifiers only (no article text and no per-article delegation: use chain_law_system or
        lsDelegated_service for that).

        Args:
            law_name: Law name (e.g., "근로기준법"); resolved to the current law
            law_id: 법령ID (current)
            mst: 법령일련번호 of one revision (wins over law_id and law_name)
            max_items: Items per level (1..200, default 30; 자치법규 levels default 10)
            max_total_items: Items over the whole tree (1..500, default 100)
            oc: Optional OC override

        Returns:
            status, statement, law {law_name, law_id, mst, law_type, effective_date}, tree
            [{level, total, items, truncated?, omitted?}], counts, related_laws, source_url, truncation
            (when cut), warnings. An unknown law is a NOT_FOUND error.

        Examples:
            >>> law_hierarchy(law_name="근로기준법")
            >>> law_hierarchy(law_id="001872", max_items=10)
        """
        (law_id, mst, _) = stringify_id(law_id, mst, None)
        has_name = bool(law_name and str(law_name).strip())
        if not has_name and not law_id and not mst:
            raise ValueError("One of 'law_name', 'law_id' or 'mst' is required")
        resolved_oc = resolve_oc(override_oc=oc)
        set_retry_ceiling(_TOOL_POLICIES["law_hierarchy"]["upstream_calls"])   # #141: name step 4 + lsStmd 1
        eff_items = max_items or law_hierarchy_mod.DEFAULT_MAX_ITEMS
        ordin_items = max_items or law_hierarchy_mod.ORDIN_DEFAULT_MAX_ITEMS
        eff_total = max_total_items or law_hierarchy_mod.DEFAULT_MAX_TOTAL
        warnings: list = []
        if sum(bool(x) for x in (mst, law_id, has_name)) > 1:
            used = "mst" if mst else "law_id"
            warnings.append(f"conflicting_identifiers: law_name/law_id/mst를 함께 줬습니다. 우선순위 mst > law_id > law_name에 따라 {used}만 사용했습니다.")
        snake = {"oc": resolved_oc, "target": "lsStmd", "type": "JSON"}
        if mst:
            snake["mst"] = mst
        elif law_id:
            snake["id"] = law_id
        else:
            name = _clean_law_name(require_text(law_name, "law_name"))
            # name resolution (search, retries, 약칭 lookups) may use at most 4 logical requests so the
            # whole call stays within the declared 5 (4 + lsStmd); the next one aborts the resolution.
            set_call_cap(LAW_HIERARCHY_NAME_CALLS)
            try:
                resolved = _resolve_law_versions(name, resolved_oc, "JSON")
            except CallCapExceeded:
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=(f"법령명 '{name}'을(를) {LAW_HIERARCHY_NAME_CALLS}회 이내의 조회로 확정하지 못했습니다. "
                             "Name resolution exceeded its request budget."),
                    hints=["정식 법령명이나 법령ID(law_id)로 다시 호출하세요."], reason="NAME_RESOLUTION_BUDGET")
            finally:
                set_call_cap(None)
            if resolved.get("status") == "error":
                return resolved
            name_err, name_warn = _name_check(name, resolved)
            if name_err:
                return name_err
            warnings.extend(name_warn)
            snake["id"] = resolved["law_id"]
            if resolved.get("same_name_laws"):
                warnings.append("같은 이름의 다른 법령ID가 있습니다(same_name_laws): " + ", ".join(
                    f"{s['law_id']}({s['law_type']}{', 현행 행 없음(검색 첫 쪽 기준)' if s['law_id'] in resolved.get('same_name_no_current_row', ()) else ''})"
                    for s in resolved["same_name_laws"]))
        with retry_reserve(0):   # #141: lsStmd is the last request
            result = run_service(get_client=_get_client, target="lsStmd", snake_params=snake,
                                 response_type="JSON", sections="full")
        if result.get("status") != "ok":
            return result
        try:
            data = json.loads(result.get("raw_content") or "")
        except ValueError:
            data = None
        parsed = law_hierarchy_mod.parse(data)
        if parsed is None or not (parsed["root"]["name"] or parsed["root"]["id"]):
            return create_error_response(
                error_code=ErrorCode.NOT_FOUND,
                message="법령 체계도를 찾지 못했습니다(빈 응답). No hierarchy for this law.",
                hints=["law_name/law_id/mst를 확인하세요. 현행 법령이어도 체계도가 없을 수 있습니다(헌법 등). 폐지·미시행 법령도 마찬가지입니다.",
                       "하위 법령은 chain_law_system 또는 law_search로 확인하세요."],
            )
        root = parsed["root"]
        summary = law_hierarchy_mod.summarize(parsed, eff_items, ordin_items, eff_total)
        related = parsed["related"]
        out = {
            "status": "ok",
            "statement": summary["statement"],
            "law": {"law_name": root["name"], "law_id": root["id"], "mst": root["mst"],
                    "law_type": parsed["root_kind"], "effective_date": root["effective_date"]},
            "tree": summary["tree"],
            "counts": summary["counts"],
            "counts_by_kind": summary["counts_by_kind"],
            "url_templates": law_hierarchy_mod.URL_TEMPLATES,
            "url_note": law_hierarchy_mod.URL_NOTE,
            "counts_note": "counts·statement는 고유 법령·규칙 수입니다. tree[].total은 등장 횟수라 같은 행정규칙이 여러 상위 법령 밑에 있으면 더 큽니다.",
            "related_laws": related[:eff_items],
            "source_url": law_hierarchy_mod.source_url(root["mst"]),
            "source": "lawService.do target=lsStmd (법령 체계도: 이름·식별자만, 조문별 위임은 chain_law_system)",
        }
        if len(related) > eff_items:
            out["related_laws_total"] = len(related)
            warnings.append(f"related_laws: {len(related)}건 중 {eff_items}건만 돌려줬습니다. max_items를 늘리세요.")
        if mst and root["mst"] and str(mst) != root["mst"]:
            out["requested_mst"] = str(mst)
            warnings.append(f"mst_not_honored: 요청한 mst {mst}가 아니라 현행 체계도(mst {root['mst']})가 왔습니다. "
                            "lsStmd는 MST를 무시하고 항상 현행 체계를 줍니다.")
        if summary["truncated_levels"]:
            out["truncation"] = {"max_items": eff_items, "ordinance_max_items": ordin_items, "max_total_items": eff_total,
                                 "shown_total": summary["shown_total"], "total_cap_hit": summary["total_cap_hit"],
                                 "levels": summary["truncated_levels"]}
            tl = summary["truncated_levels"]
            shown_txt = ", ".join(f"{t['level']} {t['total']}건 중 {t['shown']}건" for t in tl[:3])
            if len(tl) > 3:
                shown_txt += f" 외 {len(tl) - 3}단계"
            hint = ("전체 상한(max_total_items)으로 잘렸습니다. max_total_items를 늘리거나(최대 500) 필요한 단계만 보려면 max_items를 줄이세요."
                    if summary["total_cap_hit"] else "단계별 상한(max_items)으로 잘렸습니다. max_items를 늘리세요.")
            warnings.append(f"truncated: {shown_txt}. {hint}")
        top = parsed.get("top") or {}
        if top and top.get("id") and top["id"] != root["id"]:
            out["system_top_law"] = {k: top[k] for k in ("name", "id", "mst", "effective_date", "url") if k in top}
            warnings.append(
                f"not_top_of_system: '{root['name']}'은(는) {parsed['root_kind'] or '하위 법령'}입니다. tree는 체계 최상위 "
                f"'{top['name']}' 기준 전체 체계이며, 조회한 법령은 항목의 queried=true로 표시했습니다.")
        if parsed.get("top_count", 0) > 1:
            warnings.append(f"multiple_top_laws: 상위 법률이 {parsed['top_count']}개입니다. tree의 체계 최상위는 law.go.kr이 고른 법률이며, "
                            "다른 상위 법률의 하위 법령은 이 tree에 섞여 있을 수 있습니다.")
        if not summary["tree"]:
            out["note"] = ("이 법령의 체계도에 하위 법령 항목이 없습니다. 헌법처럼 체계도를 제공하지 않는 현행 법령일 수 있어 "
                           "하위 법령이 없다는 뜻은 아닙니다(chain_law_system 또는 law_search로 확인).")
        if warnings:
            out["warnings"] = warnings
        return out

    # ==================== TOOL: upcoming_changes ====================
    UPCOMING_HISTORY_PAGES = 3       # 100 rows/page, newest first: bounds the history lookup
    UPCOMING_DIFF_CAP = 3            # MSTs compared per call (2 upstream calls each)
    UPCOMING_TEXT_EACH = 2500        # chars of old_text / new_text kept per version
    UPCOMING_TEXT_TOTAL = 12000      # chars of old_text + new_text kept over all versions
    UPCOMING_CHANGES_EACH = 20       # changed lines listed per version
    UPCOMING_LINE_MAX = 400          # chars per changed line

    def _bounded_diff(diff: dict, prev_mst: str, mst: str, budget: list) -> dict:
        """article_diff entry with bounded text and change lists (budget = [chars left])."""
        changes = diff.get("changes", []) or []
        shown = []
        for ch in changes[:UPCOMING_CHANGES_EACH]:
            shown.append({k: (v[:UPCOMING_LINE_MAX] + "…" if isinstance(v, str) and len(v) > UPCOMING_LINE_MAX else v)
                          for k, v in ch.items()})
        entry = {
            "article": diff.get("article", ""),
            "old_mst": prev_mst, "new_mst": mst,
            "has_changes": diff.get("has_changes", False),
            "summary": diff.get("summary", ""),
            "changes": shown, "changes_total": len(changes),
        }
        notes = []
        if len(changes) > len(shown):
            notes.append(f"changes는 {len(shown)}/{len(changes)}줄만 싣습니다.")
        for key, field in (("old_text", "old_version"), ("new_text", "new_version")):
            text = (diff.get(field) or {}).get("text", "") or ""
            take = max(0, min(UPCOMING_TEXT_EACH, budget[0]))
            entry[key] = text[:take]
            entry[f"{key}_chars"] = len(text)
            budget[0] -= len(entry[key])
            if len(text) > take:
                notes.append(f"{key}는 {take}/{len(text)}자만 싣습니다(전문은 law_service/eflaw_service jo 사용).")
        if notes:
            entry["truncated"] = True
            entry["note"] = " ".join(notes)
        return entry

    def _promulgation_key(row: dict) -> tuple:
        no = str(row.get("공포번호", "") or "")
        return (str(row.get("공포일자", "") or ""), int(no) if no.isdigit() else -1)

    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def upcoming_changes(
        law_name: Annotated[Optional[str], Field(description="법령명. law_id가 없으면 필수. Law name.")] = None,
        law_id: Annotated[Optional[Union[str, int]], Field(description="법령ID(law_name 대신). Law ID.")] = None,
        article: Annotated[Optional[Union[int, str]], Field(description="조문 번호(예: 35, '35의5'). 주면 시행예정 개정마다 직전 버전과 그 조문이 달라지는지 비교한다. Article to check.")] = None,
        article_branch: Annotated[Union[int, str], Field(description="조문 가지번호(기본 0). Article branch number.")] = 0,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Promulgated but not yet in force (시행 예정 개정 조회): revisions with a 시행일자 after today (Asia/Seoul).

        One entry per revision (MST), oldest 시행일 first, with mst, 공포일자/번호, 개정종류,
        effective_dates (every 시행일자 after today; a staged revision has several), effective_date
        (the earliest) and days_until_effective. If the revision is already the one in force
        (`current.mst`) but has later stages, the entry has partially_in_force=true and
        already_effective_dates. With `article`, each revision is compared with the revision
        promulgated just before it (by 공포일자, 공포번호; never newer against older): has_changes,
        bounded changes and bounded old/new text (see truncated / *_chars). At most 3 revisions are
        compared; the rest say so. If the promulgation order is not unambiguous the comparison is
        skipped and flagged. Use the mst with law_info for the 제개정이유 and 담당 부서.

        Limits: only the version-level 시행일자 is used. An article whose own 시행일 is set differently
        by the 부칙 (staged enforcement) is not computed here; check it with law_as_of(article=...).
        Upstream lists a revision only after promulgation, so a bill not yet promulgated never appears.
        A name that matches no law exactly (or by 약칭) is NOT_FOUND, not a different law.

        Args:
            law_name: Law name (e.g., "1인 창조기업 육성에 관한 법률")
            law_id: 법령ID alternative (wins over law_name if both are given)
            article: Optional article number to check for change
            article_branch: Article branch number (default 0)
            oc: Optional OC override

        Returns:
            as_of (today), current {mst, effective_date}, upcoming [ {mst, effective_date,
            effective_dates, date, announcement_no, type, status, days_until_effective,
            partially_in_force?, already_effective_dates?, article_diff?} ], total_upcoming (revisions)

        Examples:
            >>> upcoming_changes(law_name="1인 창조기업 육성에 관한 법률")
            >>> upcoming_changes(law_name="119구조ㆍ구급에 관한 법률", article=1)
        """
        has_name = bool(law_name and str(law_name).strip())
        if not has_name and not law_id:
            raise ValueError("One of 'law_name' or 'law_id' is required")
        (law_id, _, _) = stringify_id(law_id, None, None)
        resolved_oc = resolve_oc(override_oc=oc)
        num = branch = None
        if article is not None and str(article).strip() != "":
            num, branch = normalize_article(article, article_branch)
        name = _clean_law_name(require_text(law_name, "law_name")) if has_name else ""
        info = _resolve_law_versions(name, resolved_oc, "JSON", need_history=True, law_id=law_id or "",
                                     max_pages=UPCOMING_HISTORY_PAGES, exact_retry=True)
        if info.get("status") == "error":
            return info
        warnings = list(info.get("warnings") or [])
        if has_name and law_id:
            warnings.append("conflicting_identifiers: law_name과 law_id를 함께 줬습니다. law_id만 사용했습니다.")
            mismatch, _ = _name_check(name, info)
            if mismatch:
                warnings.append(f"name_does_not_match_law_id: law_id {law_id}의 법령은 '{info['law_name']}'이며 요청한 law_name '{name}'과 다릅니다.")
        elif has_name:
            name_err, name_warn = _name_check(name, info)
            if name_err:
                return name_err
            warnings.extend(name_warn)
        today = _today()
        today_date = datetime.datetime.strptime(today, "%Y%m%d").date()
        cands = build_candidates(info["rows"])
        in_force = select_as_of(cands, today)["selected"]
        # one entry per MST
        by_mst: dict = {}
        for c in cands:
            e = by_mst.setdefault(c["mst"], {"row": c["row"], "dates": []})
            e["dates"].append(c["effective_date"])
        # promulgation order of all MSTs (oldest first); ties cannot be ordered
        order = sorted(by_mst, key=lambda m: _promulgation_key(by_mst[m]["row"]))
        keys = [_promulgation_key(by_mst[m]["row"]) for m in order]
        upcoming = []
        diffs_done = 0
        budget = [UPCOMING_TEXT_TOTAL]
        future = sorted((m for m, e in by_mst.items() if any(d > today for d in e["dates"])),
                        key=lambda m: (min(d for d in by_mst[m]["dates"] if d > today), m))
        for mst in future:
            e = by_mst[mst]
            future_dates = sorted(d for d in e["dates"] if d > today)
            past_dates = sorted(d for d in e["dates"] if d <= today)
            rec = revision_record(e["row"])
            rec["effective_date"] = future_dates[0]
            rec["effective_dates"] = future_dates
            rec["days_until_effective"] = (
                datetime.datetime.strptime(future_dates[0], "%Y%m%d").date() - today_date).days
            if past_dates or (in_force is not None and in_force["mst"] == mst):
                rec["partially_in_force"] = True
                rec["already_effective_dates"] = past_dates
            if num is not None:
                idx = order.index(mst)
                prev_mst = order[idx - 1] if idx > 0 else None
                if prev_mst is None:
                    rec["article_diff"] = {"note": "비교할 이전 버전이 없습니다(최초 제정)."}
                elif keys[idx - 1] == keys[idx]:
                    rec["article_diff"] = {"skipped": "ambiguous_promulgation_order",
                                           "note": f"MST {prev_mst}와 {mst}의 공포일자·공포번호가 같아 직전 버전을 정할 수 없어 비교하지 않았습니다."}
                elif min(by_mst[prev_mst]["dates"]) > min(e["dates"]):
                    rec["article_diff"] = {"skipped": "inconsistent_order",
                                           "note": f"MST {prev_mst}는 {mst}보다 먼저 공포됐지만 시행일이 더 늦어 새/옛 버전 순서가 일관되지 않아 비교하지 않았습니다. "
                                           f"직접 비교하려면 article_amendment_diff(mst_old={prev_mst}, mst_new={mst}, article=…)를 쓰세요."}
                elif diffs_done >= UPCOMING_DIFF_CAP:
                    rec["article_diff"] = {"note": f"비교는 시행예정 {UPCOMING_DIFF_CAP}건까지만 합니다."}
                else:
                    diffs_done += 1
                    diff = article_amendment_diff(mst_old=prev_mst, mst_new=mst, article=num,
                                                  article_branch=branch, oc=oc, type="JSON", ctx=ctx)
                    if diff.get("status") != "ok":
                        rec["article_diff"] = {"old_mst": prev_mst, "new_mst": mst, "error": diff}
                        warnings.append(f"조문 비교 실패({diff.get('error_code')}): MST {prev_mst} vs {mst}")
                    else:
                        rec["article_diff"] = _bounded_diff(diff, prev_mst, mst, budget)
            upcoming.append(rec)
        out = {
            "status": "ok",
            "law_name": info["law_name"], "law_id": info["law_id"], "law_type": info["law_type"],
            "as_of": today,
            "current": ({"mst": in_force["mst"], "effective_date": in_force["effective_date"]} if in_force else None),
            "upcoming": upcoming,
            "total_upcoming": len(upcoming),
            "source": "eflaw_search (법령ID filter, nw=1,2,3); 시행일자 > today (Asia/Seoul), one entry per MST",
        }
        if num is not None:
            out["article"] = article_label(num, branch)
        if not upcoming:
            out["warning"] = "no_upcoming"
            out["note"] = "공포됐으나 아직 시행되지 않은 개정이 조회되지 않았습니다(미공포 개정안은 조회되지 않음)."
        if info.get("same_name_laws"):
            warnings.append("같은 이름의 다른 법령ID가 있습니다(same_name_laws): " + ", ".join(
                f"{s['law_id']}({s['law_type']})" for s in info["same_name_laws"]))
        if warnings:
            out["warnings"] = warnings
        return out

    # ==================== TOOL: article_penalties (#96) ====================
    PENALTIES_CALL_BUDGET = _TOOL_POLICIES["article_penalties"]["upstream_calls"]
    PENALTIES_LIST_MAX = 20   # penalties / indirect_penalties entries
    INDIRECT_LIST_MAX = 10    # indirect_penalties entries
    FINE_ROWS_MAX = 20        # fine_schedule rows
    CONDITIONS_MAX = 10       # prosecution_conditions entries (#109)
    PENALTIES_TARGET_CHARS = 22000   # pretty-JSON size the answer is held to (the app cuts at 24,000)

    def _read_law_body(row: dict, resolved_oc: str) -> dict:
        """The whole eflaw body of one version row (조문 + 별표), parsed; {"error": response} on failure."""
        mst = str(row.get("법령일련번호", "") or "")
        eff = str(row.get("시행일자", "") or "")
        snake = {"oc": resolved_oc, "target": "eflaw", "type": "JSON", "mst": mst}
        if eff:
            snake["ef_yd"] = eff
        with retry_reserve(0):   # #141: the last request of its step; a retry may take any slot the cap has left
            res = run_service(get_client=_get_client, target="eflaw", response_type="JSON",
                              snake_params=snake, sections="full")
        if res.get("status") != "ok":
            return {"error": res}
        try:
            data = parse_law_payload(res.get("raw_content", ""), "JSON")
        except Exception:
            data = None
        if not isinstance(data, dict) or not data:
            return {"error": create_error_response(ErrorCode.UPSTREAM_ERROR, "법령 본문 응답을 해석할 수 없습니다.")}
        return {"data": data}

    def _penalties_call_guard(fn):
        """article_penalties(as_of) runs under a hard cap of its declared upstream_calls (#124 review); without as_of
        no cap is set and nothing changes."""
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except CallCapExceeded:
                return create_error_response(
                    error_code=ErrorCode.VALIDATION_ERROR,
                    message=(f"호출 상한({PENALTIES_CALL_BUDGET}회) 안에서 기준일에 시행 중이던 버전을 확정하지 못했습니다. "
                             "No answer is given rather than one from an unverified version."),
                    hints=["6자리 법령ID(law_id)로 다시 호출하거나 law_as_of로 그날의 버전을 확인하세요."] + _abbr_hint(),
                    reason="CALL_BUDGET")
        return wrapper

    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    @with_logical_counter
    @_penalties_call_guard
    def article_penalties(
        law_name: Annotated[Optional[str], Field(description="법령명(예: '근로기준법'). law_id가 없으면 필수. Law name.")] = None,
        article: Annotated[Union[int, str, None], Field(description="위반하는 조문 번호(예: 14, '76의3', '제76조의3'). Article that is violated.")] = None,
        law_id: Annotated[Optional[Union[str, int]], Field(description="법령ID(law_name 대신). Law ID.")] = None,
        article_branch: Annotated[Union[int, str], Field(description="조문 가지번호(기본 0). Article branch number.")] = 0,
        source_lines: Annotated[str, Field(description="별표 원문 줄: direct(기본, 직접 행만)|all|none")] = "direct",
        as_of: Annotated[Optional[Union[str, int]], Field(description="기준일(선택, 기본 현행): 법·시행령·별표를 그날 시행본으로.")] = None,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        What follows from violating one article (조문 위반 시 벌칙·과태료).

        Reads the law's whole text once and lists the clauses of ITS OWN 벌칙 chapter (장·절 title with 벌칙; else
        articles titled 벌칙/과태료) that name the article: penal article and 항·호, penalty kinds with the maxima
        read from the wording, the clause text as published, and whether a 양벌규정 names that penal article.
        When one clause is a 과태료, the rows of the 시행령 별표 "과태료의 부과기준" whose 위반행위 names "법 제N조"
        come back with the amount per 차수 (fine_schedule); a table that cannot be read with certainty is not
        guessed (link + "확인 필요"). 제14조 is not 제14조의2; "제A조부터 제B조까지" ranges count; 「other law」
        quotes are ignored. prosecution_conditions (never in penalties): 반의사불벌·친고(고소)·고발 필요 clauses
        naming the article or its penal clauses ("제111조의 죄", "제41조제1항, 제2항제1호", "이 장의 죄"): kind,
        applies, exceptions, assertion (candidate = check the text).

        Limits: only this law's own penal provisions; other laws, the 시행규칙 and 형법 are not checked, and
        "nothing found" is never "no penalty". fine_schedule rows carry source_lines (verbatim 별표 lines, capped;
        source_lines_truncated marks a cut) and fine_schedule_source.header_lines the column titles.

        Args:
            law_name: Law name
            article: Article violated, e.g. 14 or "76의3"
            law_id: 법령ID alternative
            article_branch: Article branch number (default 0)
            source_lines: direct (기본은 직접 행만) | all | none
            as_of: Date D: law, 시행령 and 별표 as in force that day (versions_used)
            oc: Optional OC override

        Returns:
            statement, status, law {law_name, law_id, mst, effective_date}, article, penalties [{article,
            article_title, paragraph, item, penalty_kinds [{kind, max_text, max_value, unit}], is_fine,
            reference, clause_text, clause_header?, joint_liability? {present, articles, covers, note}}],
            prosecution_conditions? [{article, paragraph, kind, applies, assertion, matched_via, applies_to?,
            exceptions?, clause_text, proviso?}], fine_schedule [{label, violation, basis, amounts {차수: 금액}, sub_rows?, source_lines, source_lines_truncated}], fine_schedule_source {decree, mst, byeolpyo, title, pdf_url, parsed,
            amount_unit, columns, header_lines}, source_url, warnings

        Examples:
            >>> article_penalties(law_name="근로기준법", article=14)
            >>> article_penalties(law_name="근로기준법", article="23조1항")
        """
        has_name = bool(law_name and str(law_name).strip())
        (law_id, _, _) = stringify_id(law_id, None, None)
        if not has_name and not law_id:
            raise ValueError("One of 'law_name' or 'law_id' is required")
        if article is None or str(article).strip() == "":
            raise ValueError("'article' is required (e.g. 14 or '76의3')")
        # #139: "제23조제1항" asks about one 항 (a `paragraph` parameter does not fit the tools/list size ceiling)
        para_no = None
        pm_ = re.fullmatch(r"(.*?\d+\s*조(?:\s*의\s*\d+)?)\s*제?\s*(\d+)\s*항", str(article).strip())
        if pm_:
            article, para_no = pm_.group(1), int(pm_.group(2))
            if para_no < 1:
                raise ValueError(f"Invalid paragraph number in {article!r}")
        num, branch = normalize_article(article, article_branch)
        sl_mode = str(source_lines or "direct").strip().lower()
        if sl_mode not in ("direct", "all", "none"):
            raise ValueError("'source_lines' must be 'direct', 'all' or 'none'")
        d = normalize_as_of(as_of) if as_of not in (None, "") else None
        resolved_oc = resolve_oc(override_oc=oc)
        from .upstream_count import run_counted
        from . import article_penalties as ap

        name = _clean_law_name(require_text(law_name, "law_name")) if has_name else ""
        today = _today()
        law_facts: dict = {}
        predecessor = None
        pre_checked = False     # the same-name search of the predecessor step ran (its rows list the other 법령IDs)
        set_retry_ceiling(PENALTIES_CALL_BUDGET)   # #141: a transient-failure retry only within the declared 5 calls
        if d:      # #124: the version in force on d (law_as_of's rule), not the current one
            _abbr_seen.set({})
            set_call_cap(PENALTIES_CALL_BUDGET)   # logical requests, cache hits included; `used` follows them below
            # name -> 법령ID, then its history newest first with every page the cap leaves after the body (#124 review)
            got = _version_on("" if law_id else name, law_id or "", d, resolved_oc,
                              budget=PENALTIES_CALL_BUDGET, reserve=1, name_sort="efdes")
            used = logical_calls() or 0
            if isinstance(got.get("error"), dict):
                return got["error"]
            if got.get("error") or (not got["history_complete"] and got["sel"]["outcome"] == "before_first_version"):
                raise ToolValidationError(
                    f"호출 상한({PENALTIES_CALL_BUDGET}회) 안에서 기준일 {d}에 시행 중이던 버전을 확정하지 못했습니다.",
                    hints=["6자리 법령ID(law_id)로 다시 호출하거나 law_as_of로 그날의 버전을 확인하세요."] + _abbr_hint(),
                    extra={"reason": "CALL_BUDGET"})
            info, sel = got["info"], got["sel"]
            other_lineage: list = []
            if sel["outcome"] == "before_first_version" and has_name and not law_id and got["cands"]:
                # #129: law_as_of's same_name_predecessor (근로기준법 before 1997-03-13: 법령ID 001769), as annex_as_of
                pre = _predecessor_on(got, d, resolved_oc, cap=PENALTIES_CALL_BUDGET)
                if isinstance(pre.get("error"), dict):
                    return pre["error"]
                if pre.get("error"):
                    raise ToolValidationError(
                        f"기준일 {d}에는 {info.get('law_name') or name}(법령ID {info.get('law_id', '')})의 첫 버전이 시행되기 전이라 같은 이름의 "
                        f"구법을 찾아야 하는데, 호출 상한({PENALTIES_CALL_BUDGET}회) 안에서 그날 시행 중이던 버전을 확정하지 못했습니다.",
                        hints=["law_as_of(law_name, as_of)로 그날 시행 중이던 구법의 법령ID(same_name_predecessor.law_id)를 확인한 뒤 "
                               "law_id로 다시 호출하세요."] + _abbr_hint(), extra={"reason": "CALL_BUDGET"})
                other_lineage = pre["other_lineage"]
                pre_checked = True
                if pre["same_name"]:
                    known = {x["law_id"] for x in info.get("same_name_laws") or []}
                    info = {**info, "same_name_laws": list(info.get("same_name_laws") or [])
                            + [x for x in pre["same_name"] if x["law_id"] not in known]}
                if pre["got"] is not None:
                    predecessor = pre["predecessor"]
                    got = pre["got"]
                    info = {**got["info"], "name_warnings": info.get("name_warnings"),
                            "same_name_laws": [x for x in info.get("same_name_laws") or [] if x["law_id"] != predecessor["law_id"]]
                            + [{"law_id": predecessor["replaced_law_id"], "law_type": info.get("law_type", ""),
                                "ministry": info.get("ministry", "")}],
                            "page_rows": []}    # the current 시행령's 법령ID is not the predecessor's
                    sel = got["sel"]
                used = logical_calls() or 0
            if sel["outcome"] != "in_force":
                c0 = sel["selected"]
                pnote = (" " + _predecessor_note(predecessor, d, sel["outcome"])) if predecessor else ""
                raise ToolValidationError(
                    (f"기준일 {d}에는 {(c0['row'].get('법령명한글') if c0 else '') or info.get('law_name') or name}이(가) 폐지된 뒤입니다(MST {c0['mst']}, 시행 {c0['effective_date']})." + pnote
                     if sel["outcome"] == "repealed" else
                     f"기준일 {d}에는 {info.get('law_name') or name}(법령ID {info.get('law_id', '')})의 첫 버전이 시행되기 전입니다."
                     + ("" if law_id else " 같은 이름·같은 법령구분의 구법도 그날 시행 중이지 않았습니다." + _other_lineage_note(other_lineage))),
                    hints=["law_as_of(law_name, as_of)로 그날 시행 중이던 법령(같은 이름의 구법 포함)을 확인하세요."],
                    extra={"reason": "AFTER_REPEAL" if sel["outcome"] == "repealed" else "BEFORE_FIRST_ENFORCEMENT"})
            law_facts = _version_facts(got["cands"], sel, d, today)
        else:
            with retry_reserve(None):   # #141: how many name searches follow is unknown; a retry could cost the body
                info, used = run_counted(lambda: _resolve_law_versions(
                    name, resolved_oc, "JSON", need_history=bool(law_id), law_id=law_id or "", max_pages=1))
        if info.get("status") == "error":
            return info
        warnings = list(info.get("warnings") or []) + list(info.get("name_warnings") or [])
        if has_name and law_id:
            warnings.append("conflicting_identifiers: law_name과 law_id를 함께 줬습니다. law_id만 사용했습니다.")
        elif has_name:
            name_err, name_warn = _name_check(name, info)
            if name_err:
                return name_err
            warnings.extend(name_warn)
        if info.get("same_name_laws") and not d:
            warnings.append("같은 이름의 다른 법령ID가 있습니다(same_name_laws): " + ", ".join(
                f"{s['law_id']}({s['law_type']})" for s in info["same_name_laws"]))
        cur = info.get("current") or {}
        if d:
            cur = sel["selected"]["row"]
        mst = str(cur.get("법령일련번호", "") or "")
        if not mst:
            raise ValueError(f"법령 '{name or law_id}'의 MST를 확인할 수 없습니다.")
        if used + 1 > PENALTIES_CALL_BUDGET:
            raise ToolValidationError(
                f"법령명 해석에 업스트림 호출을 {used}회 써서 호출 상한({PENALTIES_CALL_BUDGET}회) 안에서 본문을 읽을 수 없습니다.",
                hints=["정식 법령명 또는 6자리 법령ID(law_id)로 다시 호출하세요."] + _abbr_hint(), extra={"reason": "CALL_BUDGET"})
        body, n_body = run_counted(lambda: _read_law_body(cur, resolved_oc))
        used += n_body
        if d:
            used = max(used, logical_calls() or 0)
        if "error" in body:
            return body["error"]
        if d:
            meta_ef = re.sub(r"\D", "", str(_law_meta(body["data"]).get("effective") or ""))
            if meta_ef and meta_ef != str(cur.get("시행일자", "")):
                return create_error_response(
                    ErrorCode.UPSTREAM_ERROR,
                    f"MST {mst} 시행일 {cur.get('시행일자', '')}로 요청한 법 본문의 시행일자가 {meta_ef}입니다. 다른 시행일의 본문일 수 있어 답하지 않았습니다.",
                    hints=["잠시 후 다시 시도하세요."], reason="BODY_EFFECTIVE_DATE_MISMATCH")
        law_label = info["law_name"]
        art_label = article_label(num, branch)
        found = ap.find_penalties(body["data"], num, branch)
        warnings.extend(found["warnings"])
        all_hits = found["penalties"]
        # the clauses that punish/impose for the article itself first; parenthetical mentions (준용, 설명, 제외) apart
        penalties = [h for h in all_hits if h["reference_role"] == "direct"]
        indirect = [h for h in all_hits if h["reference_role"] != "direct"]
        # #139: "제23조제1항": the direct clauses that name that 항 (or the whole article); the others apart
        para_label = f"제{para_no}항" if para_no else ""
        if not found.get("article_found", True):
            warnings.append(f"article_not_found: 본문에서 {art_label}을(를) 찾지 못했습니다(없거나 번호가 다른 조문).")
        if para_no and para_label not in found["paragraphs"]:
            warnings.append(f"paragraph_not_found: 본문의 {art_label}에서 {para_label}을 찾지 못했습니다"
                            + ("(조문이 본문에 없음)." if not found.get("article_found", True) else
                               "(삭제됐거나 없는 항)." if found["paragraphs"] else "(번호 붙은 항이 없는 조문).")
                            + " 조문 전체를 기준으로 답했습니다.")
            para_no, para_label = None, ""
        tgt = art_label + para_label
        other_para = [h for h in penalties if para_no and not ap.covers_paragraph(h, (para_no, 0))]
        penalties = [h for h in penalties if not any(h is o for o in other_para)]
        out: dict = {
            "status": "ok",
            "law": {"law_name": law_label, "law_id": info["law_id"], "mst": mst,
                    "effective_date": str(cur.get("시행일자", "") or "")},
            "article": art_label,
            "penalties": penalties[:PENALTIES_LIST_MAX],
            "fine_schedule": [],
            "source_url": law_page_url(law_label, art_label) if not d else _version_url(mst, str(cur.get("시행일자", ""))),
        }
        decree_used: dict = {}
        if d:
            out["as_of"] = d
            out["versions_used"] = {"law": law_facts}
            if predecessor:
                out["same_name_predecessor"] = predecessor
                warnings.append(_predecessor_note(predecessor, d, "in_force"))
            if law_facts.get("announced_later_in_force"):
                warnings.append(_announced_later_warning(law_facts, "법: "))
            if d > today:
                warnings.append(f"기준일 {d}는 미래 날짜입니다. 오늘({today}) 알려진 개정만 반영합니다.")
        schedule_note = ""
        n_found_rows = 0
        if len(penalties) > PENALTIES_LIST_MAX:
            out["penalties_total"] = len(penalties)
            warnings.append(f"penalties는 {PENALTIES_LIST_MAX}/{len(penalties)}건만 싣습니다. 나머지는 법 본문에서 확인하세요.")
        if indirect:
            out["indirect_penalties"] = indirect[:INDIRECT_LIST_MAX]
            out["indirect_penalties_total"] = len(indirect)
            if len(indirect) > INDIRECT_LIST_MAX:
                warnings.append(f"indirect_penalties는 {INDIRECT_LIST_MAX}/{len(indirect)}건만 싣습니다.")
        if para_no:
            out["paragraph"] = para_label
            if other_para:      # direct clauses for other 항 of the article (penalties holds the ones for this 항)
                out["other_paragraph_penalties"] = other_para[:PENALTIES_LIST_MAX]
        if found.get("uncovered_paragraphs"):
            out["uncovered_paragraphs"] = found["uncovered_paragraphs"]
        conditions = found.get("prosecution_conditions") or []
        if conditions:      # 반의사불벌·친고·고발 필요 (#109): never mixed into the penalties
            out["prosecution_conditions"] = conditions[:CONDITIONS_MAX]
            if len(conditions) > CONDITIONS_MAX:
                out["prosecution_conditions_total"] = len(conditions)
                warnings.append(f"prosecution_conditions는 {CONDITIONS_MAX}/{len(conditions)}건만 싣습니다.")
        decree_id = ""
        if d and any(p["is_fine"] for p in all_hits):
            # the 시행령's 법령ID from the law's own name search page (its rows list "<law> 시행령" too): no second search
            want_dec = normalize_law_name(f"{law_label} 시행령")
            decree_id = next((str(r.get("법령ID") or "") for r in (info.get("page_rows") or [])
                              if normalize_law_name(r.get("법령명한글")) == want_dec and r.get("법령ID")), "")
        page_decree = None
        if not d and used > PENALTIES_CALL_BUDGET - 2 and any(p["is_fine"] for p in all_hits):
            # #141: no room for the 시행령 search (a 약칭 takes 3 name searches): its 현행 row from the law's own name
            # search page, when that page lists exactly one 법령ID of that name as 현행, so only the body is read
            want_dec = normalize_law_name(f"{law_label} 시행령")
            dec_rows = [r for r in (info.get("page_rows") or []) if r.get("현행연혁코드") == "현행"
                        and normalize_law_name(r.get("법령명한글")) == want_dec and r.get("법령일련번호")]
            # (#141 review N1) the page may be full (정보통신망법: 100 of 171 rows), so a second 현행 법령ID of the very
            # same "<law> 시행령" name could in principle sit beyond it; current law names are unique, and requiring a
            # non-full page would switch this off for the very case it is for
            if len({str(r.get("법령ID") or "") for r in dec_rows}) == 1:
                drow = pick_current_version(dec_rows)
                page_decree = {"status": "ok", "current": drow, "law_id": str(drow.get("법령ID") or ""),
                               "law_name": str(drow.get("법령명한글") or "").strip() or f"{law_label} 시행령"}
        if any(p["is_fine"] for p in all_hits):
            if (used > PENALTIES_CALL_BUDGET - (1 if page_decree else 2)) if not d \
                    else (PENALTIES_CALL_BUDGET - used < (2 if decree_id else 3)):
                # decree search 1 (one nw=3 name search, no second name search) + body 1; as_of: [search 1] + history 1
                # + body 1 (a transient-failure retry of a request only fits in what is left: retry_reserve)
                warnings.append("확인 필요: 호출 상한(upstream 5회) 때문에 시행령 별표를 조회하지 못했습니다. 시행령의 과태료 부과기준 별표를 직접 확인하세요.")
                schedule_note = " 시행령 별표는 호출 상한으로 조회하지 못했습니다."
            else:
                decree_name = f"{law_label} 시행령"
                def _find_decree() -> dict:
                    try:
                        with retry_reserve(1):   # #141: the 시행령 body still follows
                            return _resolve_law_versions(decree_name, resolved_oc, "JSON", lean=True)
                    except ToolValidationError:   # LAW_NOT_FOUND: the law has no 시행령 of that name
                        return {"status": "not_found"}

                decree_skip = ""
                if d:     # the 시행령 in force on d: its 법령ID history (law_as_of's rule), never the name rows
                    dgot = _version_on("" if decree_id else decree_name, decree_id, d, resolved_oc, lean=True,
                                       budget=PENALTIES_CALL_BUDGET - used, reserve=1)
                    used = logical_calls() or 0
                    if dgot.get("error") == "not_found":
                        dinfo = {"status": "not_found"}
                    elif isinstance(dgot.get("error"), dict):
                        dinfo = {"status": "error"}
                    elif dgot.get("error") == "budget" or (not dgot["history_complete"]
                                                           and dgot["sel"]["outcome"] == "before_first_version"):
                        decree_skip = (f"확인 필요: 호출 상한(upstream 5회) 때문에 기준일 {d}에 시행 중이던 '{decree_name}' 버전을 확정하지 못해 "
                                       "별표를 조회하지 않았습니다(현행 별표로 대신하지 않음). annex_as_of(law_name, annex_no, as_of)로 확인하세요.")
                    elif dgot["sel"]["outcome"] != "in_force":
                        decree_skip = (f"확인 필요: 기준일 {d}에는 '{(dgot['info'].get('law_name') or decree_name)}'이(가) "
                                       + ("폐지된 뒤입니다" if dgot["sel"]["outcome"] == "repealed" else "시행되기 전입니다(같은 이름의 구 시행령은 보지 않음)")
                                       + ". 과태료 부과기준 별표를 조회하지 않았습니다.")
                    else:
                        drow = dgot["sel"]["selected"]["row"]
                        dinfo = {**dgot["info"], "current": drow,
                                 "law_name": str(drow.get("법령명한글") or "").strip() or dgot["info"].get("law_name") or decree_name}
                        decree_used = _version_facts(dgot["cands"], dgot["sel"], d, today)
                        out["versions_used"]["decree"] = decree_used
                        if decree_used.get("announced_later_in_force"):
                            warnings.append(_announced_later_warning(decree_used, "시행령: "))
                elif page_decree is not None:
                    dinfo = page_decree
                else:
                    dinfo, n = run_counted(_find_decree)
                    used += n
                if decree_skip:
                    warnings.append(decree_skip)
                    schedule_note = " 시행령 별표는 조회하지 못했습니다."
                elif dinfo.get("status") not in ("error", "not_found") and used + 1 > PENALTIES_CALL_BUDGET:
                    warnings.append(f"확인 필요: 호출 상한(upstream 5회) 때문에 '{decree_name}' 본문은 조회하지 못했습니다. 시행령의 과태료 부과기준 별표를 직접 확인하세요.")
                    schedule_note = " 시행령 별표는 호출 상한으로 조회하지 못했습니다."
                elif dinfo.get("status") in ("error", "not_found"):
                    warnings.append(f"확인 필요: '{decree_name}'을(를) 찾지 못해 과태료 부과기준 별표를 조회하지 못했습니다. 시행령(또는 시행규칙)의 별표를 직접 확인하세요.")
                    schedule_note = " 시행령 별표는 조회하지 못했습니다."
                else:
                    dbody, n = run_counted(lambda: _read_law_body(dinfo.get("current") or {}, resolved_oc))
                    used += n
                    if d:
                        used = max(used, logical_calls() or 0)
                    d_meta_ef = (re.sub(r"\D", "", str(_law_meta(dbody["data"]).get("effective") or ""))
                                 if d and "error" not in dbody else "")
                    if d_meta_ef and d_meta_ef != str((dinfo.get("current") or {}).get("시행일자", "")):
                        warnings.append(f"확인 필요: 시행령 본문의 시행일자({d_meta_ef})가 요청한 시행일과 달라 별표를 싣지 않았습니다(다른 시행일의 별표일 수 있음).")
                        schedule_note = " 시행령 별표는 조회하지 못했습니다."
                    elif "error" in dbody:
                        warnings.append(f"확인 필요: 시행령 본문을 읽지 못해 과태료 부과기준 별표를 조회하지 못했습니다({dbody['error'].get('error_code', '')}).")
                        schedule_note = " 시행령 별표는 조회하지 못했습니다."
                    else:
                        dcur = dinfo.get("current") or {}
                        units = [u for u in ap.byeolpyo_units(dbody["data"])
                                 if "과태료" in str(u.get("별표제목", "")) and str(u.get("별표구분", "별표")) == "별표"]
                        sources, rows = [], []
                        for u in units:
                            res = ap.fine_rows_for(u, num, branch)
                            src = {"decree": dinfo["law_name"], "mst": str(dcur.get("법령일련번호", "") or ""),
                                   "decree_effective_date": str(dcur.get("시행일자", "") or ""),
                                   "byeolpyo": ap.byeolpyo_label(u), "title": str(u.get("별표제목", "")),
                                   "pdf_url": ap.byeolpyo_link(u), "parsed": res["parsed"]}
                            if res["parsed"]:
                                src.update(amount_unit=res["unit"], columns=res["columns"],
                                           violation_text_note="violation은 표의 줄바꿈을 이어 붙인 텍스트라 원문과 띄어쓰기가 다를 수 있습니다(조문 번호 비교는 공백을 무시한 원문으로 했습니다). 원문은 별표를 보세요.")
                                if res["unit"] is None:
                                    warnings.append(f"확인 필요: {src['byeolpyo']}의 금액 단위(만원 등)를 읽지 못했습니다. 별표 원문에서 단위를 확인하세요.")
                                if res["has_remarks"]:
                                    warnings.append(f"{src['byeolpyo']}에 일반기준·비고가 있습니다. 위반 횟수·감경·가중 기준은 별표의 일반기준과 비고를 확인하세요(이 도구는 싣지 않습니다).")
                                warnings.extend(f"확인 필요: {src['byeolpyo']} {w}" for w in res["warnings"])
                                if res.get("merged_amount_rows"):
                                    src["merged_amount_note"] = "일부 행은 표에서 금액 칸이 합쳐져 있어(차수 구분 없음) 그 금액을 모든 차수에 같이 적었습니다."
                                for r_ in res["rows"]:
                                    if sl_mode == "none" or (sl_mode == "direct" and r_["reference_role"] != "direct"):
                                        r_.pop("source_lines", None)
                                        r_.pop("source_lines_truncated", None)
                                if any("source_lines" in r_ for r_ in res["rows"]):
                                    src["header_lines"] = res["header_lines"]
                                    src["source_lines_note"] = (
                                        "header_lines와 각 행의 source_lines는 별표 원문 줄(상자 그리기 문자 포함)입니다. 금액·근거는 이 원문으로 대조하세요. "
                                        "matched_in이 sub_row인 행은 부모 행 전체 줄을 받으므로 다른 하위 행의 금액도 포함될 수 있음."
                                        + (" 직접 가리키지 않는 행(준용·설명·제외)에는 싣지 않았습니다(source_lines='all'로 요청)." if sl_mode == "direct" else "")
                                        + " 응답이 커지면 원문 줄을 더 싣지 않고 source_lines_truncated로 표시합니다.")
                                elif sl_mode == "direct" and res["rows"]:
                                    src["source_lines_note"] = "준용 행 원문은 source_lines='all'로 요청하세요."
                                rows.extend({"byeolpyo": src["byeolpyo"], **r} for r in res["rows"])
                                if not res["rows"]:
                                    warnings.append(f"확인 필요: {src['decree']} {src['byeolpyo']}에서 '법 {art_label}'을 가리키는 행을 찾지 못했습니다. 별표 원문을 확인하세요.")
                            elif d and ap.annex_text_state(ap.byeolpyo_text(u)) == "empty":
                                src["text_available"] = False
                                warnings.append(f"확인 필요: 기준일 {d}에 시행 중이던 {src['decree']} {src['byeolpyo']}({src['title']})는 업스트림에서 텍스트 본문이 제공되지 않습니다(이미지·HWP·PDF만). 현행 별표로 대신하지 않았습니다. PDF 링크의 원본을 확인하세요.")
                            else:
                                warnings.append(f"확인 필요: {src['decree']} {src['byeolpyo']}({src['title']})의 표를 확실하게 읽지 못해 행을 싣지 않았습니다. PDF 링크의 별표 원문을 확인하세요.")
                            sources.append(src)
                        if not units:
                            warnings.append(f"확인 필요: {dinfo['law_name']}에서 제목에 '과태료'가 든 별표를 찾지 못했습니다(시행규칙·고시 등에 있을 수 있음).")
                        rows.sort(key=lambda r: {"direct": 0, "applied_mutatis_mutandis": 1, "descriptor": 2, "exception": 3}[r["reference_role"]])
                        if len(rows) > FINE_ROWS_MAX:
                            warnings.append(f"fine_schedule은 {FINE_ROWS_MAX}/{len(rows)}행만 싣습니다(직접 가리키는 행 우선). 나머지는 별표를 확인하세요.")
                            out["fine_schedule_total"] = len(rows)
                        out["fine_schedule"] = rows[:FINE_ROWS_MAX]
                        n_found_rows = len(rows)
                        if sources:
                            out["fine_schedule_source"] = sources[0] if len(sources) == 1 else sources
                        def _n(role): return sum(1 for r in rows if r["reference_role"] == role)
                        split = f"직접 {_n('direct')}행, 준용 {_n('applied_mutatis_mutandis')}행" + (
                            f", 설명·제외 {_n('descriptor') + _n('exception')}행" if _n("descriptor") + _n("exception") else "")
                        schedule_note = (f" 시행령 {sources[0]['byeolpyo']} 과태료 부과기준에서 {len(rows)}개 행({split})을 찾았습니다."
                                         + ("" if any(p["is_fine"] for p in penalties + other_para) or not rows else
                                            " 직접 가리키는 과태료 조항이 없어 괄호 안 언급(준용 등) 때문에 읽은 표입니다.")
                                         if sources and all(s["parsed"] for s in sources) else
                                         " 시행령 별표 표는 확실하게 읽지 못해 링크만 제공합니다(확인 필요)." if sources else
                                         " 시행령에서 과태료 별표를 찾지 못했습니다.")
        tail_ind = (f" 그 밖에 괄호 안(준용·설명·제외)에서만 언급한 조항 {len(indirect)}건은 indirect_penalties에 따로 있습니다." if indirect else "")
        _COND_LABEL = {"반의사불벌": "반의사불벌", "친고": "친고(고소 필요)", "고발필요": "고발 필요", "other": "기타 소추 조건"}
        # what an exception means, said so that it cannot read as "no penalty": (not-this-condition, consequence)
        _COND_NOT = {"반의사불벌": ("반의사불벌 아님", "피해자 의사와 관계없이 공소 가능"),
                     "친고": ("친고 아님", "고소 없이 공소 가능"),
                     "고발필요": ("고발 필요 조건 아님", "고발 없이 공소 가능"),
                     "other": ("이 소추 조건 해당 없음", "")}

        def _topic(t: str) -> str:      # 은/는 after a label
            ch = t[-1] if t else "다"
            return t + ("은" if "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "는")

        # a candidate never gets an assertive label ("고소 필요") nor "…아님 — 공소 가능"
        _COND_CAND = {"반의사불벌": "반의사불벌 관련 문구", "친고": "고소 관련 문구", "고발필요": "고발 관련 문구",
                      "other": "공소 제한 문구"}

        def _in_item(c: dict) -> bool:     # an 호 단서 naming the queried article (#112): "제88조제1호 중 제19조 위반"
            return bool(c.get("item_proviso")) and c["matched_via"] == "article"

        def _where(c: dict) -> str:
            where = c["article"] + (c["paragraph"] or "") + (c["item"] or "")
            if _in_item(c):
                where += " 중 " + "·".join(c.get("article_scope") or [c["reference"]]) + " 위반"
            return where

        def _names(c: dict) -> list:
            notes = []
            if c.get("article_scope") and not _in_item(c):
                notes.append("·".join(c["article_scope"]) + " 위반에 한함")
            if c["matched_via"] != "article" and c.get("applies_to"):
                at = c["applies_to"]
                notes.append("·".join(at[:3]) + (f" 외 {len(at) - 3}건" if len(at) > 3 else "") + "에 대해")
            return notes

        def _cond_brief(c: dict) -> str:
            """An asserted condition (ap._assess): every exception full or none, no prerequisite."""
            xs = c.get("exceptions") or []
            not_, free = _COND_NOT.get(c["kind"], _COND_NOT["other"])
            where = _where(c)
            if c["applies"] is False:
                full = list(dict.fromkeys(x["reference"] for x in xs if x["type"] == "full"))
                return (f"{where}({not_}(단서로 제외" + (f": {'·'.join(full)}" if full else "") + ")"
                        + (f" — {free}" if free else "") + ")")
            notes = _names(c)
            if c.get("excepted"):
                notes.append(_topic("·".join(c["excepted"])) + f" 단서로 제외되어 {not_}")
            return where + "(" + _COND_LABEL.get(c["kind"], c["kind"]) + ("; " + ", ".join(notes) if notes else "") + ")"

        def _cand_brief(c: dict) -> str:
            where = _where(c)
            notes = _names(c) + list(c.get("candidate_reasons") or [])
            vm = c.get("via_mutatis_mutandis")
            if vm and not vm.get("same_law"):     # a same-law 준용 is named in candidate_reasons ("제328조 준용")
                notes.append(f"{vm.get('law', '다른 법')} {vm.get('article', '')} 준용".replace("  ", " "))
            # an attempt article reached by 준용 says how far the 준용 goes ("제344조(제329조부터 제332조까지의 미수범에 준용; …)"),
            # so that 형법 제342조 does not read as covering every 미수범 it lists (강도 미수)
            scope = f"{c['reference']}에 준용; " if c.get("attempt") and c.get("reference") else ""
            return (where + "(" + scope + _COND_CAND.get(c["kind"], "공소 제한 문구") + ("; " + ", ".join(notes) if notes else "")
                    + ")")

        def _cond_tail(shown: int) -> str:
            sure_c = [c for c in conditions if c.get("assertion") == "asserted"]
            cand = [c for c in conditions if c.get("assertion") != "asserted"]
            t = ""
            if sure_c:
                t += (f" 처벌 조건 조항 {len(sure_c)}건(prosecution_conditions): " + ", ".join(_cond_brief(c) for c in sure_c[:3])
                      + (f" 외 {len(sure_c) - 3}건" if len(sure_c) > 3 else "") + ".")
            if cand:
                t += (f" 처벌 조건 후보 조항 {len(cand)}건(원문 확인 필요): " + ", ".join(_cand_brief(c) for c in cand[:3])
                      + (f" 외 {len(cand) - 3}건" if len(cand) > 3 else "") + ".")
            if conditions and shown < len(conditions):
                t += (f" (prosecution_conditions는 응답 크기 때문에 {shown}/{len(conditions)}건만 실었습니다.)" if shown
                      else " (prosecution_conditions는 응답 크기 때문에 생략했습니다.)")
            return t

        own_penal = found.get("own_penal") or []
        if not conditions and (own_penal or any(not p["is_fine"] for p in penalties)):
            warnings.append("prosecution_conditions 없음이 처벌 조건(반의사불벌·친고·고발) 없음은 아닙니다(같은 법 벌칙·고발·고소 조문만 봄).")
        tail_cond = "\x00COND\x00" if conditions else ""     # filled in by _stmt() with the shown count
        def _brief(ps):
            out_ = []
            for p in ps[:4]:
                where = p["article"] + (p["paragraph"] or "") + (p["item"] or "")
                kinds = ap.tier_summary(p["tiers"]) if p.get("tiered") else "·".join(
                    k["kind"] + (f" {k['max_text']}" if k["max_text"] else "") + (f" {k['min_text']}" if k.get("min_text") and not k["max_text"] else "")
                    for k in p["penalty_kinds"])
                scope = ap.scope_text(p["article_scope"]) + " 위반; " if p.get("article_scope") else ""   # #139
                out_.append(f"{where}({scope}{kinds})")
            return ", ".join(out_) + (f" 외 {len(ps) - 4}건" if len(ps) > 4 else "")

        sure = [p for p in penalties if not p.get("role_confidence")]
        unsure = [p for p in penalties if p.get("role_confidence")]
        unsure_note = (f" (대상자·물건을 가리키는 언급일 수 있는 조항 {len(unsure)}건: {_brief(unsure)}.)" if unsure and sure else "")
        # #139: the 항 no direct clause names, and the scope of the search in a neutral sentence of its own
        if para_no and n_found_rows:
            schedule_note += " 별표 행은 항으로 거르지 않았습니다(조문 전체 기준)."
        unc = found.get("uncovered_paragraphs") or []
        unc_note = f" 직접 가리키는 벌칙·과태료 조항이 없는 항: {'·'.join(unc)}(uncovered_paragraphs)." if unc else ""
        # clauses of the 벌칙 provisions naming the article (that 항) whose sanction was not read (#139): only said when
        # nothing direct was found
        mentions = [] if penalties else [m for m in found.get("mentions") or []
                                         if ap.mention_covers(m, (para_no, 0) if para_no else None)]
        mention_note = ""
        if mentions:
            out["other_mentions"] = [{k: v for k, v in m.items() if k != "labels"} for m in mentions[:10]]
            mention_note = (f" 형벌·과태료로 읽지 않은 언급 {len(mentions)}건(other_mentions): "
                            + ", ".join(f"{m['clause']}({m['article_title']}" + ("; 조문 번호 표기만 확인" if m.get("text_match") else "")
                                        + ")" for m in mentions[:3])
                            + (f" 외 {len(mentions) - 3}건" if len(mentions) > 3 else "")
                            + ". 가중·공무원 의제·부과 절차, 다른 법 조문의 같은 번호이거나 이 도구가 읽지 못한 제재일 수 있으니 원문을 확인하세요.")
        # #139 review M4: the article queried is itself one of the 벌칙 provisions (관세법 제277조, 철도안전법 제79조)
        self_note = (f" {_topic(art_label)} 그 자체가 벌칙·과태료 조항입니다(형량·금액은 이 조문 본문을 보세요)."
                     if found.get("self_penal") or own_penal else "")
        if other_para and penalties:
            unc_note = f" 이 조문의 다른 항만 가리키는 조항 {len(other_para)}건은 other_paragraph_penalties에 있습니다." + unc_note
        scope_note = (" 확인 범위는 이 법의 벌칙·과태료 조항입니다. 다른 법률의 벌칙, 다른 조문의 준용, "
                      "별표(과태료 조항이 걸릴 때 읽는 시행령 과태료 별표 외), 형법 총칙·일반 규정은 따로 확인해야 합니다.")
        josa = ("을" if (ord(tgt[-1]) - 0xAC00) % 28 else "를") if "가" <= tgt[-1] <= "힣" else (
            "을" if tgt[-1] in "013678" else "를")
        if sure:
            statement = (f"{law_label} {tgt} 위반과 관련해 같은 법 벌칙·과태료 조항 {len(sure)}건이 이 조문을 직접 가리킵니다: "
                         + _brief(sure) + "." + unsure_note + self_note + unc_note + schedule_note + tail_ind + tail_cond)
        elif unsure:
            statement = (f"{law_label}의 벌칙·과태료 조항 중 {tgt}{josa} 가리키는 언급이 {len(unsure)}건 있으나 "
                         f"모두 대상자·물건을 가리키는 언급일 수 있어 직접 위반 조항인지 확인이 필요합니다: {_brief(unsure)}." + self_note + unc_note
                         + schedule_note + tail_ind + tail_cond + scope_note)
        elif other_para:
            # "제23조제1항을 직접 가리키는 벌칙·과태료 조항은 없습니다(제107조제1항은 제23조제2항만 가리킵니다)."
            only = "만, ".join(_topic(h["article"] + (h["paragraph"] or "") + (h["item"] or "")) + " "
                               + ap.scope_text(h["article_scope"]) for h in other_para[:4])
            statement = (f"{law_label} {tgt}{josa} 직접 가리키는 벌칙·과태료 조항"
                         + ("을 찾지 못했습니다(" if mentions else "은 없습니다(") + f"{only}만 가리킵니다"
                         + (f"; 외 {len(other_para) - 4}건" if len(other_para) > 4 else "") + "; other_paragraph_penalties)."
                         + "".join(f" {_topic(h['article'] + (h['paragraph'] or '') + (h['item'] or ''))} 괄호 안(준용 등)에서 {tgt}{josa} 언급합니다."
                                   for h in other_para[:4] if ap.mentions_paragraph(h, (para_no, 0)))
                         + self_note + mention_note + unc_note + schedule_note + tail_ind + tail_cond + scope_note)
            warnings.append("not_found_in_this_law: 다른 법률·형법 일반 규정·간접 위반(준용 등)은 이 도구가 확인하지 않습니다.")
        else:
            own_note = (f" {_topic(art_label)} 그 자체가 벌칙 조항입니다({', '.join(own_penal[:3])}"
                        + (f" 외 {len(own_penal) - 3}건" if len(own_penal) > 3 else "") + "): 형량은 이 조문 본문을 보세요."
                        if own_penal else "")
            span = found.get("scanned_span") or ""
            subj = f"이 법{'의 다른' if own_penal or found.get('self_penal') else ''} 벌칙·과태료 조항" + (f"({span})" if span else "")
            if not span:
                lead = f"이 법에서 벌칙·과태료 조항을 찾지 못해 {tgt}{josa} 가리키는 조항이 없습니다."
            elif mentions:      # named by a clause whose sanction was not read: never "가리키지 않습니다" nor "없습니다"
                lead = f"직접 0건: {subj}에서 {tgt}{josa} 직접 가리키는 형벌·과태료 조항을 찾지 못했습니다."
            elif indirect or any(c.get("names_article") and c["article"] != art_label for c in conditions):
                # mentioned only inside parentheses (준용·설명·제외) or by a 처벌 조건 clause: never "가리키지 않습니다"
                lead = f"직접 0건: {subj} 중 {tgt}{josa} 직접 가리키며 형벌·과태료를 정한 조항은 없습니다."
            else:
                lead = f"{subj}은 {tgt}{josa} 가리키지 않습니다."
            statement = lead + (own_note or self_note) + mention_note + schedule_note + tail_ind + tail_cond + scope_note
            if not found.get("article_found", True) and not all_hits:
                # #139 review S4: no such article in the body (999, 23의1): never a confident "가리키지 않습니다"
                statement = (f"{law_label}에서 {art_label}{josa} 찾지 못했습니다(이 본문에 없는 조문 번호). 조문 번호를 확인하세요."
                             + mention_note + scope_note)
            warnings.append("not_found_in_this_law: 다른 법률·형법 일반 규정·간접 위반(준용 등)은 이 도구가 확인하지 않습니다.")
        if d:      # #124: the date and the versions read come first
            def _vtxt(label: str, f: dict) -> str:
                v = f["version"]
                label = v.get("law_name") or label      # the name in force on d (a renamed law's old name)
                st_ = f.get("staged") or {}
                tags = ([("단계 시행 MST의 뒤 시행일" if st_.get("later_date_of_staged_mst") else "단계 시행 MST")
                         + "(시행일 " + "·".join(st_.get("mst_effective_dates") or []) + ")"] if st_ else []) + (
                    ["오늘 기준 시행 전 버전"] if f.get("not_yet_effective_today") else []) + (
                    [f"기준일에 공포됐으나 시행 전인 개정 {len(f['promulgated_not_yet_effective'])}건"]
                    if f.get("promulgated_not_yet_effective") else []) + (
                    [f"나중에 공포된 MST {f['announced_later_in_force']['mst']}가 이미 시행 중(낡은 단계 시행본일 수 있음)"]
                    if f.get("announced_later_in_force") else [])
                return f"{label} MST {v['mst']}(시행 {v['effective_date']}" + ("; " + ", ".join(tags) if tags else "") + ")"
            used_txt = _vtxt(law_label, law_facts) + (
                ", " + _vtxt(f"{law_label} 시행령", decree_used) if decree_used else "")
            statement = f"기준일 {d}에 시행 중이던 버전 기준({used_txt}). " + statement
        if d:
            # #129: same_name_laws as the current-text answer gives it. The as_of name search lists rows newest 시행일
            # first (for the 시행령's 법령ID), so an older same-name 법령ID can be beyond its first page: then one default
            # search when the call cap leaves room for it, else a note
            same = list(info.get("same_name_laws") or [])
            if has_name and not law_id and not pre_checked and info.get("name_first_page_full"):
                if PENALTIES_CALL_BUDGET - used >= 1:
                    q = info["law_name"]
                    res = run_search(get_client=_get_client, target="eflaw", query=q,
                                     snake_params={"oc": resolved_oc, "target": "eflaw", "type": "JSON", "query": q,
                                                   "display": 100, "page": 1},
                                     response_type="JSON", display=100, ranking_field="법령명한글", list_type="law",
                                     over_fetch_key="numOfRows")
                    used = max(used, logical_calls() or 0)
                    if _result_error(res, "eflaw 동명 법령 조회"):
                        warnings.append("같은 이름의 다른 법령ID(구법 등)가 있는지는 조회가 실패해 확인하지 못했습니다. law_as_of로 확인하세요.")
                    else:
                        want_nm = re.sub(r"\s+", "", q)
                        known = {x["law_id"] for x in same} | {info["law_id"]}
                        for r in law_rows(res):
                            rid = r.get("법령ID", "")
                            if rid and rid not in known and re.sub(r"\s+", "", r.get("법령명한글", "")) == want_nm:
                                known.add(rid)
                                same.append({"law_id": rid, "law_type": r.get("법령구분명", ""), "ministry": r.get("소관부처명", "")})
                else:
                    warnings.append("같은 이름의 다른 법령ID(구법 등)가 있는지는 호출 상한 때문에 확인하지 못했습니다. law_as_of로 확인하세요.")
            if same:
                warnings.insert(0, "같은 이름의 다른 법령ID가 있습니다(same_name_laws): " + ", ".join(
                    f"{s['law_id']}({s['law_type']})" for s in same))
        out["scanned_articles"] = found["scanned"]
        out["upstream_calls"] = used
        if warnings:
            out["warnings"] = warnings
        # the answer is held to about PENALTIES_TARGET_CHARS of pretty JSON (the wire format; the app cuts at 24,000):
        # tail first, 간접 fine_schedule rows, then clause_text of 간접 penalties, then 간접 penalties. Direct rows,
        # statement, unit and warnings are never cut.
        def _pretty(o) -> int:
            return len(json.dumps(o, ensure_ascii=False, indent=2, default=str))

        srcs = out.get("fine_schedule_source")
        srcs = srcs if isinstance(srcs, list) else [srcs] if srcs else []

        def _stmt() -> str:      # the counts in the statement are the found ones and, when cut, the ones in the answer
            st = statement
            shown = len(out["fine_schedule"])
            if n_found_rows and shown < n_found_rows:
                head = f"{n_found_rows}개 행("
                assert head in st
                st = st.replace(head, head + (f"응답에는 {shown}개; " if shown else "응답 크기 때문에 싣지 않음; "), 1)
            ind_shown = len(out.get("indirect_penalties") or [])
            if indirect and ind_shown < len(indirect):
                old = f"조항 {len(indirect)}건은 indirect_penalties에 따로 있습니다."
                new = (f"조항 {len(indirect)}건(응답에는 {ind_shown}건)은 indirect_penalties에 따로 있습니다." if ind_shown
                       else f"조항 {len(indirect)}건은 응답 크기 때문에 생략했습니다(indirect_penalties_total에 건수).")
                st = st.replace(old, new, 1)
            if conditions:
                st = st.replace("\x00COND\x00", _cond_tail(len(out.get("prosecution_conditions") or [])), 1)
            return st

        def _bare(o: Optional[dict] = None) -> dict:      # the answer without 별표 lines (they are budgeted last)
            o = out if o is None else o
            def _strip(x):
                return {k: v for k, v in x.items() if k not in ("source_lines", "header_lines")}
            fs = o.get("fine_schedule_source")
            return {**o, "statement": _stmt(), "fine_schedule": [_strip(r) for r in o["fine_schedule"]],
                    **({"fine_schedule_source": [_strip(x) for x in fs] if isinstance(fs, list) else _strip(fs)} if fs else {})}

        n_rows = len(out["fine_schedule"])
        cuts = {"rows": 0, "clause": 0, "ind": 0, "cond_text": 0, "cond": 0}

        def _cut_warnings() -> list:
            ws = []
            if cuts["rows"]:
                ws.append(f"응답 크기 때문에 직접 가리키지 않는 fine_schedule 행 {cuts['rows']}건을 뺐습니다(전체 {out.get('fine_schedule_total', n_rows)}행). 별표를 직접 확인하세요.")
            if cuts["clause"]:
                ws.append(f"응답 크기 때문에 indirect_penalties {cuts['clause']}건의 clause_text를 뺐습니다(clause_text_omitted). 법 본문에서 확인하세요.")
            if cuts["ind"]:
                ws.append(f"응답 크기 때문에 indirect_penalties {cuts['ind']}건을 뺐습니다(indirect_penalties_total은 전체 건수). 법 본문에서 확인하세요.")
            if cuts["cond_text"]:
                ws.append(f"응답 크기 때문에 prosecution_conditions {cuts['cond_text']}건의 clause_text를 뺐습니다(clause_text_omitted). 법 본문에서 확인하세요.")
            if cuts["cond"]:
                ws.append(f"응답 크기 때문에 prosecution_conditions {cuts['cond']}건을 뺐습니다(prosecution_conditions_total은 전체 건수). 법 본문에서 확인하세요.")
            return ws

        def _reserve() -> int:      # the keys a row/source keeps even when its lines are cut to nothing
            return 90 * sum("source_lines" in r for r in out["fine_schedule"]) + 60 * sum("header_lines" in x for x in srcs)

        def _cut_one() -> bool:
            ind = out.get("indirect_penalties") or []
            conds = out.get("prosecution_conditions") or []
            if any(r["reference_role"] != "direct" for r in out["fine_schedule"]):
                i = max(i for i, r in enumerate(out["fine_schedule"]) if r["reference_role"] != "direct")
                out["fine_schedule"].pop(i)
                out.setdefault("fine_schedule_total", n_rows)
                cuts["rows"] += 1
            elif any(h.get("clause_text") for h in ind):
                h = [h for h in ind if h.get("clause_text")][-1]
                h["clause_text"] = ""
                h["clause_text_omitted"] = True
                cuts["clause"] += 1
            elif ind:
                ind.pop()
                cuts["ind"] += 1
            elif any(c.get("clause_text") for c in conds):
                c = [c for c in conds if c.get("clause_text")][-1]
                c["clause_text"] = ""          # kind, exceptions and 단서 stay; the clause is in the law body
                c["clause_text_omitted"] = True
                cuts["cond_text"] += 1
            elif conds:
                conds.pop()
                out["prosecution_conditions_total"] = len(conditions)
                cuts["cond"] += 1
            else:
                return False
            return True

        def _final() -> dict:
            # key order: what a size-cut tail would lose goes last (the big fine_schedule), the unit/columns/PDF link
            # (fine_schedule_source) and warnings come early.
            o = dict(out)
            ws = warnings + _cut_warnings()
            if ws:
                o["warnings"] = ws
            if "prosecution_conditions" in o and not o["prosecution_conditions"]:
                del o["prosecution_conditions"]
            first = ["status", "law", "article", "fine_schedule_source", "warnings"]
            rest = [k for k in o if k not in first and k != "fine_schedule"]
            fin = {"statement": _stmt(), **{k: o[k] for k in first if k in o},
                   **{k: o[k] for k in rest}, "fine_schedule": o["fine_schedule"]}
            if any(r.get("source_lines") is not None for r in fin["fine_schedule"]) or any("header_lines" in x for x in srcs):
                ap.limit_source_lines(fin["fine_schedule"], [x for x in srcs if "header_lines" in x],
                                      total=max(0, PENALTIES_TARGET_CHARS - _pretty(_bare(fin)) - _reserve()),
                                      overhead=12)
            return fin

        # the answer is held to about PENALTIES_TARGET_CHARS of pretty JSON (#104): tail first, 간접 fine_schedule rows,
        # clause_text of 간접 penalties, 간접 penalties, then clause_text of prosecution_conditions and conditions (#109).
        # Direct rows, statement, unit and warnings are never cut.
        while _pretty(_bare()) + _reserve() > PENALTIES_TARGET_CHARS:
            if not _cut_one():
                break
        fin = _final()
        while _pretty(fin) > PENALTIES_TARGET_CHARS and _cut_one():    # the cut warnings themselves can tip it over
            fin = _final()
        return fin

    # ==================== TOOL: annex_as_of (#124) ====================
    # a hard cap on the logical upstream requests of one call (cache hits included), equal to the declared policy
    ANNEX_CALL_BUDGET = _TOOL_POLICIES["annex_as_of"]["upstream_calls"]
    ANNEX_TARGET_CHARS = 22000   # pretty-JSON size the answer is held to (as article_penalties; the app cuts at 24,000)
    ANNEX_LINE_CHARS_MAX = 400   # one published line longer than this is cut (line_truncated)

    def _annex_budget_error() -> dict:
        return create_error_response(
            error_code=ErrorCode.VALIDATION_ERROR,
            message=(f"호출 상한({ANNEX_CALL_BUDGET}회) 안에서 기준일에 시행 중이던 버전을 확정하지 못했습니다. "
                     "No annex text is given rather than one of an unverified version."),
            hints=["법령명 대신 6자리 법령ID를 주면 이름 검색을 건너뜁니다.",
                   "law_as_of(law_name, as_of)로 그날 시행 중인 MST·시행일을 확인할 수 있습니다."] + _abbr_hint(),
            reason="CALL_BUDGET")

    def _annex_call_guard(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except CallCapExceeded:
                return _annex_budget_error()
        return wrapper

    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    @with_logical_counter
    @_annex_call_guard
    def annex_as_of(
        law_name: Annotated[str, Field(description="법령명 또는 법령ID(예: '근로기준법 시행령').")],
        annex_no: Annotated[Union[int, str], Field(description="별표 번호: 7, '7의2', '별표 7'.")],
        as_of: Annotated[Optional[Union[str, int]], Field(description="기준일(기본 오늘), 예: 2019-01-01.")] = None,
        annex_branch: Annotated[Union[int, str], Field(description="별표 가지번호(기본 0).")] = 0,
        view: Annotated[str, Field(description="auto|rows|text")] = "auto",
        article: Annotated[Optional[Union[int, str]], Field(description="'법 제N조' 행만(선택).")] = None,
        offset: Annotated[int, Field(description="직전 응답의 next_offset.")] = 0,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        One 별표 (e.g. 과태료 부과기준) as in force on date D (기준일 시점 별표 본문).

        Picks the version in force on D as law_as_of does (staged MSTs read at their 시행일) and returns that version's
        별표: rows when it is a 위반행위 | 근거 | 차수별 금액 table read with certainty, else the published lines (text).
        Never another version's 별표; no text (image/HWP only): text_available false.

        Args:
            law_name: Law name or 법령ID
            annex_no: 별표 number
            as_of: Date D (default today)
            annex_branch: 가지번호
            view: auto | rows | text
            article: Only rows naming 법 제N조
            offset: next_offset of the previous answer
            oc: Optional OC override

        Returns:
            statement, in_force, version, staged?, promulgated_not_yet_effective?, annex {text_available, pdf_url},
            table, rows [{label, violation, basis, amounts}] or text {lines}, next_offset, warnings

        Examples:
            >>> annex_as_of(law_name="근로기준법 시행령", annex_no=7, as_of="2019-01-01")
        """
        from . import article_penalties as ap
        _abbr_seen.set({})
        set_call_cap(ANNEX_CALL_BUDGET)
        name = require_text(law_name, "law_name").strip()
        no, br = ap.parse_annex_no(annex_no, annex_branch)
        label = ap.annex_label(no, br)
        today = _today()
        d = normalize_as_of(as_of) if as_of not in (None, "") else today
        mode = str(view or "auto").strip().lower()
        if mode not in ("auto", "rows", "text"):
            raise ValueError("'view' must be 'auto', 'rows' or 'text'")
        try:
            offset = int(offset or 0)
        except (TypeError, ValueError):
            raise ValueError("'offset' must be a non-negative integer") from None
        if offset < 0:
            raise ValueError("'offset' must be a non-negative integer")
        art = normalize_article(article, 0) if article not in (None, "") else None
        resolved_oc = resolve_oc(override_oc=oc)
        by_id = re.fullmatch(r"\d{1,6}", name) is not None
        law_id = name.zfill(6) if by_id else ""
        clean = "" if by_id else _clean_law_name(name)
        # name search (law_as_of's: repealed laws too) -> 법령ID history newest first (every page the budget leaves) -> body
        got = _version_on(clean, law_id, d, resolved_oc, budget=ANNEX_CALL_BUDGET, reserve=1, include_repealed=True)
        if got.get("error"):
            return got["error"] if isinstance(got["error"], dict) else _annex_budget_error()
        info, cands, sel = got["info"], got["cands"], got["sel"]
        predecessor = None
        other_lineage: list = []
        if sel["outcome"] == "before_first_version" and got["history_complete"] and not by_id and cands:
            pre = _predecessor_on(got, d, resolved_oc, cap=ANNEX_CALL_BUDGET)
            if pre.get("error"):
                return pre["error"] if isinstance(pre["error"], dict) else _annex_budget_error()
            other_lineage = pre["other_lineage"]
            if pre["got"] is not None:
                best = pre["got"]
                predecessor = pre["predecessor"]
                info = {**best["info"], "name_warnings": info.get("name_warnings"), "same_name_laws": None}
                cands, sel = best["cands"], best["sel"]
        warnings: list = list(info.get("name_warnings") or [])
        if info.get("same_name_laws"):
            warnings.append("같은 이름의 다른 법령ID가 있습니다(same_name_laws): " + ", ".join(
                f"{s['law_id']}({s['law_type']})" for s in info["same_name_laws"]) + ". 다르면 법령ID로 다시 호출하세요.")
        law_label = info.get("law_name") or name
        out: dict = {"status": "ok",
                     "law": {"law_name": law_label, "law_id": info.get("law_id", law_id),
                             "law_type": info.get("law_type", "")},
                     "as_of": d}
        if predecessor:
            out["same_name_predecessor"] = predecessor
            warnings.append(_predecessor_note(predecessor, d, sel["outcome"]))
        if d > today:
            warnings.append(f"기준일 {d}는 미래 날짜입니다. 오늘({today}) 알려진 개정만 반영합니다.")
        if not got["history_complete"] and sel["outcome"] == "before_first_version":
            return _annex_budget_error()
        if sel["outcome"] == "before_first_version":
            first = cands[0]["effective_date"] if cands else ""
            out.update(in_force=False, reason="BEFORE_FIRST_ENFORCEMENT",
                       statement=(f"기준일 {d}에는 {law_label}(법령ID {out['law']['law_id']})의 첫 버전"
                                  + (f"(시행 {first})" if first else "") + "이 시행되기 전입니다. 별표를 싣지 않았습니다."
                                  + (" 법령ID로 조회해 같은 이름의 구법은 보지 않았습니다(law_as_of와 같음)." if by_id else
                                     " 같은 이름·같은 법령구분의 구법도 그날 시행 중이지 않았습니다." + _other_lineage_note(other_lineage))))
            if warnings:
                out["warnings"] = warnings
            return out
        c = sel["selected"]
        out.update(_version_facts(cands, sel, d, today))
        # the name in force on d (a renamed law's old name), the current one in parentheses
        on_date = str(c["row"].get("법령명한글") or "").strip() or law_label
        if normalize_law_name(on_date) != normalize_law_name(law_label):
            on_date = f"{on_date}(현재 {law_label})"
        if sel["outcome"] == "repealed":
            out.update(in_force=False, reason="AFTER_REPEAL",
                       statement=f"기준일 {d}에는 {on_date}이(가) 폐지된 뒤입니다(MST {c['mst']}, 시행 {c['effective_date']}). 별표를 싣지 않았습니다.")
            if warnings:
                out["warnings"] = warnings
            return out
        out["in_force"] = True
        out["source_url"] = _version_url(c["mst"], c["effective_date"])
        body = _read_law_body(c["row"], resolved_oc)
        if "error" in body:
            return body["error"]
        meta_ef = re.sub(r"\D", "", str(_law_meta(body["data"]).get("effective") or ""))
        if meta_ef and meta_ef != c["effective_date"]:
            return create_error_response(
                ErrorCode.UPSTREAM_ERROR,
                f"MST {c['mst']} 시행일 {c['effective_date']}로 요청한 본문의 시행일자가 {meta_ef}입니다. 다른 시행일의 별표일 수 있어 싣지 않았습니다.",
                hints=["잠시 후 다시 시도하거나 law.go.kr에서 그 시행일의 별표를 확인하세요."],
                reason="BODY_EFFECTIVE_DATE_MISMATCH", version=describe(c))
        units = ap.annex_units_by_no(body["data"], no, br)
        if not units:
            avail = [f"{ap.byeolpyo_label(u)}({ap.annex_title(u)[:30]})" for u in ap.byeolpyo_units(body["data"])
                     if str(u.get("별표구분") or "별표") == "별표"]
            raise ToolValidationError(
                f"기준일 {d}에 시행 중이던 {on_date}("
                + (f"같은 이름의 구법 법령ID {predecessor['law_id']}, " if predecessor else "")
                + f"MST {c['mst']}, 시행 {c['effective_date']})에 {label}이(가) 없습니다.",
                hints=["이 버전의 별표: " + (", ".join(avail[:15]) + (f" 외 {len(avail) - 15}개" if len(avail) > 15 else "") if avail else "없음"),
                       "별표 번호는 개정으로 바뀔 수 있습니다(예: 산업안전보건법 시행령 별표 13 → 별표 35)."],
                extra={"reason": "ANNEX_NOT_FOUND", "version": describe(c),
                       **({"same_name_predecessor": predecessor} if predecessor else {})})
        u = units[0]
        if len(units) > 1:
            warnings.append(f"이 버전에 {label}이(가) {len(units)}개 있습니다. 첫 번째만 실었습니다.")
        text = ap.byeolpyo_text(u)
        annex_ef = re.sub(r"\D", "", str(u.get("별표시행일자") or ""))
        out["annex"] = {"label": label, "title": ap.annex_title(u), "annex_effective_date": annex_ef or None,
                        "text_available": ap.annex_text_state(text) == "text",
                        "pdf_url": ap.byeolpyo_link(u), "file_url": None}
        fl = str(u.get("별표서식파일링크") or "")
        if fl:
            out["annex"]["file_url"] = fl if fl.startswith("http") else "https://www.law.go.kr" + (fl if fl.startswith("/") else "/" + fl)
        if annex_ef and annex_ef > d:
            warnings.append(f"확인 필요: {label}의 별표시행일자({annex_ef})가 기준일보다 뒤입니다. 업스트림이 붙인 날짜이며 본문은 "
                            f"시행일 {c['effective_date']} 버전의 것입니다.")
        ver_txt = f"MST {c['mst']}, 시행 {c['effective_date']}"
        flags = []
        if out.get("staged"):     # law_as_of's rule picks the (MST, 시행일) as listed, also an earlier date of a staged MST
            st_ = out["staged"]
            flags.append("단계 시행 MST(시행일 " + "·".join(st_["mst_effective_dates"]) + ")"
                         + ("의 뒤 시행일 본문" if st_["later_date_of_staged_mst"] else f"의 {c['effective_date']} 본문"))
        if out.get("not_yet_effective_today"):
            flags.append("오늘 기준 아직 시행 전인 버전")
        if out.get("promulgated_not_yet_effective"):
            flags.append(f"기준일에 공포됐으나 시행 전인 개정 {len(out['promulgated_not_yet_effective'])}건 있음")
        if out.get("announced_later_in_force"):
            x_ = out["announced_later_in_force"]
            flags.append(f"이보다 나중에 공포된 MST {x_['mst']}(공포 {x_['announced_date']}, 시행 {x_['effective_date']})가 이미 시행 중이었음")
            warnings.append(_announced_later_warning(out))
        head = (f"기준일 {d}에 시행 중이던 {on_date}({ver_txt}"
                + (f"; {', '.join(flags)}" if flags else "") + f")의 {label}")
        if ap.annex_deleted(u):      # "삭제 <2013.6.28>": the 별표 was deleted, it is not an image-only one
            out["annex"]["deleted"] = True
            out["annex"].pop("text_available", None)
            out["statement"] = (head + f"은 삭제된 별표입니다({out['annex']['title'][:40]}). 표를 싣지 않았습니다. "
                                "삭제 전 내용은 그 전 기준일로 조회하세요.")
            if warnings:
                out["warnings"] = warnings
            out["upstream_calls"] = logical_calls()
            return out
        if not out["annex"]["text_available"]:
            out["statement"] = (head + f"({out['annex']['title'][:40]})은 업스트림에서 텍스트 본문이 제공되지 않습니다(이미지·HWP·PDF만). "
                                "현행 별표로 대신하지 않았습니다. pdf_url·file_url의 원본을 확인하세요.")
            warnings.append("확인 필요: 이 버전의 별표 본문이 텍스트로 제공되지 않아 표를 싣지 않았습니다.")
            out["warnings"] = warnings
            out["upstream_calls"] = logical_calls()
            return out
        parsed = ap.annex_rows(u)
        out["table"] = {"parsed": parsed["parsed"], "tables": parsed["tables"], "parsed_tables": parsed["parsed_tables"]}
        use_rows = mode == "rows" or (mode == "auto" and parsed["parsed"] and parsed["rows"])
        if mode == "rows" and not parsed["parsed"]:
            warnings.append("확인 필요: 표를 확실하게 읽지 못해 rows를 싣지 않았습니다(view='text'로 원문 줄을 보세요).")
        lines = text.splitlines()

        def _pretty(o) -> int:
            return len(json.dumps(o, ensure_ascii=False, indent=2, default=str))

        if use_rows and parsed["parsed"]:
            out["table"].update(amount_unit=parsed["unit"], columns=parsed["columns"])
            if parsed["merged_amount_rows"]:
                out["table"]["merged_amount_note"] = "일부 행은 금액 칸이 합쳐져 있어(차수 구분 없음) 그 금액을 모든 차수에 같이 적었습니다."
            out["table"]["violation_text_note"] = "violation은 표의 줄바꿈을 이어 붙인 텍스트라 원문과 띄어쓰기가 다를 수 있습니다. 금액·근거는 원문(view='text')으로 대조하세요."
            if parsed["unit"] is None:
                warnings.append(f"확인 필요: {label}의 금액 단위(만원 등)를 읽지 못했습니다.")
            if parsed["has_remarks"]:
                warnings.append(f"{label}에 일반기준·비고가 있습니다. 감경·가중·위반 횟수 기준은 그 부분을 보세요(view='text').")
            if parsed.get("tables_differ"):
                warnings.append(f"확인 필요: {label}의 표마다 열 제목·단위가 다릅니다. table.columns·amount_unit은 첫 표의 값이며, "
                                "각 행의 table 번호와 amounts의 열 제목으로 구분하세요.")
            rows = parsed["rows"]
            if art is not None:
                def _names(text: str) -> bool:
                    return bool(ap.find_law_refs_detailed(re.sub(r"\s+", "", text or ""), art[0], art[1]))
                kept = []
                for r in rows:    # as article_penalties: a row naming it whole, else only its 하위 행 that name it
                    if _names(r.get("violation", "")):
                        kept.append(r)
                        continue
                    subs = [sr for sr in r.get("sub_rows", []) if _names(sr.get("violation", ""))]
                    if subs:
                        kept.append({**r, "sub_rows": subs, "matched_in": "sub_row"})
                rows = kept
                out["article_filter"] = f"법 {article_label(*art)}"
            total = len(rows)
            out["rows_total"] = total
            out["rows"] = []
            base = _pretty({**out, "statement": head + " " * 200, "warnings": warnings})
            left = ANNEX_TARGET_CHARS - base
            i = offset
            while i < total:
                n = _pretty(rows[i]) + 4
                if n > left and out["rows"]:
                    break
                out["rows"].append(rows[i])
                left -= n
                i += 1
            out["rows_returned"] = len(out["rows"])
            out["next_offset"] = i if i < total else None
            amt_cols = (parsed["columns"] or {}).get("amounts") or []
            stmt = (head + f"({out['annex']['title'][:40]}) 표 {parsed['tables']}개에서 "
                    + (f"법 {article_label(*art)}{_obj_particle(article_label(*art))} 가리키는 행 " if art is not None else "")
                    + f"{total}행을 읽었습니다(금액 열: {', '.join(amt_cols)}; 단위 {parsed['unit'] or '확인 필요'}).")
            if out["next_offset"] is not None:
                stmt += f" 응답에는 {offset + 1}~{i}행을 실었고 다음은 offset={i}입니다."
            out["statement"] = stmt + " rows는 LexLink가 표를 해석한 값입니다. 원문 대조는 view='text'."
        else:
            total = len(lines)
            out["lines_total"] = total
            out["text"] = {"line_offset": offset, "lines": []}
            base = _pretty({**out, "statement": head + " " * 200, "warnings": warnings})
            left = ANNEX_TARGET_CHARS - base
            i = offset
            cut_lines = 0
            while i < total:
                ln = lines[i].rstrip()
                if len(ln) > ANNEX_LINE_CHARS_MAX:
                    ln = ln[:ANNEX_LINE_CHARS_MAX]
                    cut_lines += 1
                n = len(json.dumps(ln, ensure_ascii=False)) + 8
                if n > left and out["text"]["lines"]:
                    break
                out["text"]["lines"].append(ln)
                left -= n
                i += 1
            out["lines_returned"] = len(out["text"]["lines"])
            out["next_offset"] = i if i < total else None
            if cut_lines:
                warnings.append(f"{ANNEX_LINE_CHARS_MAX}자를 넘는 줄 {cut_lines}개는 앞부분만 실었습니다.")
            why = ("" if mode == "text" else " 표를 확실하게 읽지 못해(행 단위로 해석하지 않음) 원문 줄을 그대로 싣습니다." if parsed["tables"]
                   else " 상자 표가 없어 원문 줄을 그대로 싣습니다.")
            out["statement"] = (head + f"({out['annex']['title'][:40]}) 원문 {total}줄 중 {offset + 1}~{i}줄입니다." + why
                                + (f" 다음은 offset={i}입니다." if out["next_offset"] is not None else ""))
        if warnings:
            out["warnings"] = warnings
        out["upstream_calls"] = logical_calls()
        first = ["statement", "status", "in_force", "law", "as_of", "version", "in_force_period"]
        return {**{k: out[k] for k in first if k in out}, **{k: v for k, v in out.items() if k not in first}}

    # ==================== PHASE 9: CHAIN TOOLS & UTILITIES ====================

    # ==================== TOOL 50: chain_full_research ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def chain_full_research(
        query: str,
        display: int = 5,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Complete legal research in one call (종합 법률 조사).

        Chains: AI search → statutes → precedents with outcome analysis → interpretations → citations.
        This is the most comprehensive single-call research tool.

        Args:
            query: Natural language query (e.g., "음주운전 처벌 기준", "임대차 보증금 반환")
            display: Results per sub-query (default 5)
            oc: Optional OC override
            type: Response format

        Returns:
            Combined legal analysis with statutes, precedent statistics, interpretations, and citations

        Examples:
            >>> chain_full_research(query="부당해고 구제")
            >>> chain_full_research(query="개인정보 유출 신고 의무")
        """
        query = require_text(query, "query")
        # Step 1: Get base legal analysis from legal_resolver
        base = legal_resolver(situation=query, display=display, oc=oc, type=type, ctx=ctx)

        # Step 2: Add precedent outcome analysis
        odds = check_precedent_odds(query=query, display=20, top_n=5, oc=oc, type=type, ctx=ctx)

        step_errors = [
            {"source": name, "error_code": r.get("error_code") or ErrorCode.UPSTREAM_ERROR}
            for name, r in (("legal_resolver", base), ("check_precedent_odds", odds))
            if r.get("status") != "ok"
        ]
        if len(step_errors) == 2:
            # expand to the underlying failed sub-sources when available
            detail = [f for r in (base, odds) for f in (r.get("failed_sources") or [])]
            return _all_failed_response(detail or step_errors)

        # Combine
        result = {
            "status": "ok",
            "query": query,
            "applicable_laws": base.get("applicable_laws", []),
            # legal_resolver's precedents (searched by law name): precedent_analysis below
            # searches by the query text and is empty for a colloquial question
            "related_precedents": base.get("related_precedents", []),
            "precedent_analysis": {
                "total_found": odds.get("total_found", 0),
                "outcome_summary": odds.get("outcome_summary", {}),
                "outcome_note": odds.get("outcome_note", OUTCOME_NOTE),
                "key_factors": odds.get("key_factors", []),
                "representative_cases": odds.get("representative_cases", [])[:compact_limit(3)],
                "search_mode": odds.get("search_mode", ""),
                "sample": odds.get("sample", {}),
                "uncounted_cases": len(odds.get("uncounted_cases", [])),
                "statistics_note": odds.get("statistics_note", ""),
                **({"low_relevance": True} if odds.get("low_relevance") else {}),
            },
            **({"low_relevance": True} if base.get("low_relevance") else {}),
            **({"query_terms_not_found": base["query_terms_not_found"]} if base.get("query_terms_not_found") else {}),
            "legal_interpretations": base.get("legal_interpretations", []),
            "citations": base.get("citations", []),
            "api_calls_made": base.get("api_calls_made", 0) + odds.get("api_calls_made", 0),
            "disclaimer": "이 분석은 참고용이며 법률 자문이 아닙니다.",
        }
        if slim_enabled() and len(odds.get("representative_cases", [])) > 3:
            mark_slim_cut(result, "SLIM_RESPONSE: 대표 판례를 3건으로 줄였습니다. 나머지는 check_precedent_odds(top_n=...)로 조회하세요.")
        for src in (base, odds):
            for note in src.get("truncated_notes") or []:
                mark_slim_cut(result, note)
        warnings = list(base.get("warnings") or []) + list(odds.get("warnings") or [])
        for e in step_errors:
            warnings.append(f"{e['source']} 조회 실패 ({e['error_code']}): 결과가 누락되었을 수 있습니다")
        if warnings:
            result["warnings"] = warnings
        return result

    # ==================== TOOL 51: chain_amendment_track ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def chain_amendment_track(
        law_name: str,
        article: Union[int, str] = 0,
        date_from: Annotated[str, Field(description="시작일 YYYYMMDD (기본 20200101). '공포일' 기준 범위이며 시행일이 아님; 기준일 시점 법령은 law_as_of. Start of range (announcement date).")] = "20200101",
        date_to: Annotated[Optional[str], Field(description="종료일 YYYYMMDD (기본: 올해 말). 공포일 기준. End of range (announcement date).")] = None,
        article_branch: Union[int, str] = 0,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Track law amendment history with optional article-level diff (법령 개정 추적).

        Chains: revision list (one 법령ID, 연혁/현행/시행예정) → per-article change
        history (lsJoHstInf) → full-text diff of the article between two adjacent
        versions of the SAME law. If article=0, returns only the revision list.

        Version pair selection: the most recent version in the period where
        lsJoHstInf says the article changed, against the version right before
        it; if no article-level history is available, the two most recent
        revisions in the period.

        Args:
            law_name: Law name (e.g., "근로기준법")
            article: Article number to diff (0 = summary only; 52, "35의5", "제35조의5")
            date_from: Start date YYYYMMDD (default "20200101")
            date_to: End date YYYYMMDD (default: end of the current year)
            article_branch: Branch number (e.g., 5 for 제35조의5, default 0)
            oc: Optional OC override
            type: Response format

        Returns:
            Revision history, article change history and optional article diff

        Examples:
            >>> chain_amendment_track(law_name="근로기준법")
            >>> chain_amendment_track(law_name="저작권법", article=35, article_branch=5)
        """
        law_name = require_text(law_name, "law_name")
        resolved_oc = resolve_oc(override_oc=oc)
        fmt = _internal_format(type)
        date_to = date_to or end_of_current_year()
        validate_date_range(f"{date_from}~{date_to}", "date_from~date_to")

        # Step 1: Resolve the law and list every version of that single 법령ID
        law_info = _resolve_law_versions(law_name, resolved_oc, fmt, need_history=True, use_law_cache=True)
        if law_info.get("status") == "error":
            return law_info
        all_versions = [revision_record(r) for r in law_info["versions"]]
        revisions = [r for r in all_versions if date_from <= r["date"] <= date_to]
        current = law_info.get("current") or {}

        result = {
            "status": "ok",
            "law_name": law_info["law_name"],
            "query": law_name,
            "law_id": law_info["law_id"],
            "law_type": law_info["law_type"],
            "current_mst": str(current.get("법령일련번호", "")),
            "revisions": revisions,
            "total_revisions": len(revisions),
            "period": f"{date_from}~{date_to}",
        }
        result["name_resolved_from"] = law_info.get("name_resolved_from", "official")
        if law_info.get("warnings") or law_info.get("name_warnings"):
            result["warnings"] = list(law_info.get("name_warnings") or []) + list(law_info.get("warnings") or [])

        if not article or str(article).strip() in ("0", ""):
            return result

        # Step 2: Article-level change history (lsJoHstInf) for the same 법령ID
        number, branch = normalize_article(article, article_branch)
        jo = format_article_number(number, branch)
        history: list = []
        if law_info["law_id"]:
            hist_params = {
                "oc": resolved_oc, "target": "lsJoHstInf", "type": fmt,
                "id": law_info["law_id"], "jo": jo, "display": 100,
            }
            hist_result = run_service(
                get_client=_get_client, target="lsJoHstInf",
                snake_params=hist_params, response_type=fmt,
            )
            if hist_result.get("status") == "ok":
                history = parse_article_history(hist_result.get("raw_content", ""), fmt)
        result["article"] = article_label(number, branch)
        result["article_history"] = history

        # Step 3: Choose two adjacent versions of this law to diff
        pair = None
        basis = ""
        known = {v["mst"]: v for v in all_versions}
        for change in history:
            change_date = change.get("date") or change.get("change_date") or ""
            if not (date_from <= change_date <= date_to):
                continue
            newer = known.get(change["mst"])
            if not newer:
                continue
            older = previous_version(all_versions, change["mst"])
            if older:
                pair = (older, newer)
                basis = f"lsJoHstInf: {change.get('change_date')} {change.get('reason')} (MST {change['mst']})"
                break
        if pair is None and len(revisions) >= 2:
            # Prefer in-force versions (현행/연혁): two 시행예정 rows, or a 시행예정
            # vs. an in-force one, are not a meaningful before/after pair.
            in_force = [r for r in revisions if r.get("status") != "시행예정"]
            candidates = in_force if len(in_force) >= 2 else revisions
            pair = (candidates[1], candidates[0])
            why = ("lsJoHstInf had no entry in the period" if not history else
                   f"none of the {len(history)} lsJoHstInf entries matched a version in the period")
            basis = (
                f"fallback: latest two {'in-force (현행/연혁)' if candidates is in_force else 'listed'} "
                f"revisions in period, MST {candidates[1]['mst']} vs {candidates[0]['mst']} "
                f"(article-level history did not match: {why})"
            )

        if pair is None:
            result["article_diff"] = None
            result["note"] = "비교할 두 버전이 없습니다 (기간 내 개정이 1건 이하)."
            return result

        older, newer = pair
        diff = article_amendment_diff(
            mst_old=older["mst"], mst_new=newer["mst"], article=number,
            article_branch=branch, oc=oc, type=type, ctx=ctx,
        )
        if diff.get("status") != "ok":
            result["article_diff"] = {
                "article": article_label(number, branch),
                "old_mst": older["mst"], "new_mst": newer["mst"],
                "basis": basis,
                "error": diff,
            }
            result.setdefault("warnings", []).append(
                f"조문 비교 실패({diff.get('error_code')}): article_diff에 변경 여부 판단 없음 "
                f"(MST {older['mst']} vs {newer['mst']})"
            )
            return result

        result["article_diff"] = {
            "article": diff.get("article", ""),
            "basis": basis,
            "old_mst": older["mst"],
            "old_date": older.get("date", ""),
            "old_status": older.get("status", ""),
            "new_mst": newer["mst"],
            "new_date": newer.get("date", ""),
            "new_status": newer.get("status", ""),
            "has_changes": diff.get("has_changes", False),
            "changes": diff.get("changes", []),
            "summary": diff.get("summary", ""),
            "old_text": diff.get("old_version", {}).get("text", ""),
            "new_text": diff.get("new_version", {}).get("text", ""),
        }
        if diff.get("warning"):
            result["article_diff"]["warning"] = diff["warning"]
        return result

    def _dedupe_decisions(rows: list) -> tuple:
        """(rows without repeats, number removed). Upstream lists one judgment under several ids;
        the key is 사건번호/청구번호 + court/agency + date, so the same number from another court stays."""
        seen: set = set()
        kept: list = []
        for row in rows:
            number = row.get("사건번호") or row.get("청구번호") or ""
            if number:
                key = (number, row.get("법원명") or row.get("재결청") or "",
                       row.get("선고일자") or row.get("의결일자") or row.get("종국일자") or "")
                if key in seen:
                    continue
                seen.add(key)
            kept.append(row)
        return kept, len(rows) - len(kept)

    # ==================== TOOL 52: chain_dispute_prep ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def chain_dispute_prep(
        query: str,
        display: int = 5,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        List decisions on a dispute topic from four sources (분쟁 관련 결정 목록).

        Chains: precedent search + admin appeals + constitutional decisions + special tribunal.
        Returns search-result metadata only (사건명, 사건번호, 일자, 법원/기관, 일련번호, 링크):
        no holdings, no text, no outcomes. Read a decision with prec_service / decc_service /
        detc_service / special_decc_service using the 일련번호 in each row. Rows for the same
        judgment (same 사건번호, court and date, listed under several ids) are returned once.
        search_modes shows whether a source matched on 사건명 or only on the body text; body-text
        hits can be unrelated, so title_matches_query on each row says whether its 사건명 contains
        a distinctive (non-generic) query word (a literal check, not a relevance score).

        Args:
            query: Dispute topic (e.g., "부당해고", "개인정보 유출", "조세 부과 취소")
            display: Results per category (default 5)
            oc: Optional OC override
            type: Response format

        Returns:
            Precedents, admin appeals, constitutional decisions, and special tribunal decisions

        Examples:
            >>> chain_dispute_prep(query="부당해고")
            >>> chain_dispute_prep(query="개인정보 유출 과징금")
        """
        query = require_text(query, "query")
        resolved_oc = resolve_oc(override_oc=oc)
        fmt = _internal_format(type)
        results = {}
        search_modes = {}

        # Each source: 사건명(search=1) first, 본문(search=2) fallback when the
        # case-name search returns fewer than `display` hits.
        sources = [
            ("precedents", "prec", "판례명", "prec"),
            ("admin_appeals", "decc", "사건명", "decc"),
            ("constitutional_decisions", "detc", "사건명", "detc"),
            ("special_tribunal", "ttSpecialDecc", "사건명", "decc"),
        ]
        failures: list = []
        n_failed_sources = 0
        terms = query_terms(query)
        for key, target, ranking_field, category in sources:
            found = _search_with_fallback(
                target=target, query=query, display=display, response_type=fmt,
                resolved_oc=resolved_oc, ranking_field=ranking_field,
                item_category=category, min_results=display,
            )
            rows, duplicates = _dedupe_decisions(found["items"])
            results[key] = [
                {**row, "title_matches_query": counts_as_overlap(terms, matched_query_terms(terms, row.get("사건명", "")))}
                for row in rows[:display]
            ]
            search_modes[key] = {"mode": found["mode"], "total_found": found["total"]}
            if duplicates:
                search_modes[key]["duplicates_removed"] = duplicates
            failures.extend(found["errors"])
            n_failed_sources += 1 if found["all_failed"] else 0
            if found["all_failed"]:
                search_modes[key]["error_code"] = found["errors"][-1]["error_code"]

        if n_failed_sources == len(sources):
            return _all_failed_response(failures)
        total = sum(len(v) for v in results.values())

        response = {
            "status": "ok",
            "query": query,
            "total_results": total,
            "search_modes": search_modes,
            "precedents": results["precedents"],
            "admin_appeals": results["admin_appeals"],
            "constitutional_decisions": results["constitutional_decisions"],
            "special_tribunal": results["special_tribunal"],
            "content_note": (
                "각 항목은 검색 결과의 메타데이터(사건명·사건번호·일자·일련번호·링크)뿐이며 판시사항·본문·결과는 "
                "들어 있지 않습니다. 내용은 prec_service / decc_service / detc_service / special_decc_service로 "
                "일련번호를 조회해 확인하세요"
            ),
            "disclaimer": "이 자료는 참고용이며 법률 자문이 아닙니다.",
        }
        unmatched = sum(1 for k in results for row in results[k] if not row["title_matches_query"])
        if terms and unmatched:
            response["warnings"] = [
                f"low_relevance: {unmatched}건은 사건명에 질의어가 없습니다(title_matches_query: false). "
                "본문 검색 결과는 질의와 무관할 수 있으니 prec_service 등으로 확인하세요"
            ]
        if failures:
            response["warnings"] = _failure_warnings(failures) + response.get("warnings", [])
        elif total == 0:
            response.update(_no_results_fields(body_search=True))
        return response

    # ==================== TOOL 53: chain_law_system ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def chain_law_system(
        law_name: str,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Map the full law system hierarchy (법령 체계 조회).

        Chains: law search → delegation tree → related admin rules → linked ordinances.
        Shows how a law connects to its subordinate regulations.

        Args:
            law_name: Law name (e.g., "건축법", "근로기준법")
            oc: Optional OC override
            type: Response format

        Returns:
            Law hierarchy: parent law, delegated decrees/rules, linked ordinances

        Examples:
            >>> chain_law_system(law_name="건축법")
            >>> chain_law_system(law_name="개인정보 보호법")
        """
        law_name = require_text(law_name, "law_name")
        resolved_oc = resolve_oc(override_oc=oc)

        # Step 1: Find the law — one 법령ID, 현행 version preferred over 시행예정
        fmt = _internal_format(type)
        resolved = _resolve_law_versions(law_name, resolved_oc, fmt)
        if resolved.get("status") == "error":
            return resolved
        law_info = resolved["current"]
        law_id = resolved["law_id"]
        mst = str(law_info.get("법령일련번호", ""))

        result = {
            "status": "ok",
            "law_name": resolved["law_name"],
            "law_id": law_id,
            "mst": mst,
            "version_status": law_info.get("현행연혁코드", ""),
            "effective_date": law_info.get("시행일자", ""),
            "law_type": resolved["law_type"],
            "ministry": law_info.get("소관부처명", ""),
        }

        warnings: list[str] = list(resolved.get("name_warnings") or [])

        # Step 2: Get delegation tree
        delegated_entries: list = []
        if law_id or mst:
            del_params = {
                "oc": resolved_oc, "target": "lsDelegated", "type": type,
            }
            if law_id:
                del_params["id"] = law_id
            elif mst:
                del_params["mst"] = mst
            del_upstream = map_params_to_upstream(del_params)
            client = _get_client()
            del_r = client.get("/DRF/lawService.do", del_upstream, type)
            if del_r.get("status") == "ok":
                # Compact structure instead of a JSON string cut mid-way
                result["delegation_tree"] = compact_delegation_tree(
                    del_r.get("raw_content", ""), type, max_entries=compact_limit(80),
                )
                if result["delegation_tree"].get("truncated"):
                    mark_slim_cut(result, "SLIM_RESPONSE: 위임 조문 목록을 80건으로 줄였습니다. 전체는 lsDelegated_service 또는 jo 지정 조회를 쓰세요.")
                delegated_entries = compact_delegation_tree(
                    del_r.get("raw_content", ""), type,
                ).get("entries", [])
            else:
                result["delegation_tree"] = {
                    "entries": [], "entry_count": 0,
                    "note": del_r.get("message", "lsDelegated 조회 실패"),
                }
                warnings.append(
                    f"lsDelegated 조회 실패 ({del_r.get('error_code') or ErrorCode.UPSTREAM_ERROR}): "
                    "admin_rules를 확인하지 못했습니다"
                )

        # Step 3: Linked ordinances (자치법규) — lnkLsOrd lists the ordinances
        # that implement this law (lnkLs would list laws, not ordinances).
        linked_ordinances: list = []
        if law_id:
            lnk_params = {
                "oc": resolved_oc, "target": "lnkLsOrd", "type": type,
                "knd": law_id, "display": 10, "page": 1,
            }
            lnk_r = run_search(
                get_client=_get_client, target="lnkLsOrd", query="*",
                snake_params=lnk_params, response_type=type, display=10,
                ranking_field="자치법규명", list_type="law",
                over_fetch_key="display",
            )
            lnk_err = _result_error(lnk_r, "lnkLsOrd 연계 자치법규")
            if lnk_err:
                warnings.extend(_failure_warnings([lnk_err]))
            else:
                _, lnk_total = _items_from_result(lnk_r, type)
                for item in law_rows(lnk_r)[:10]:
                    linked_ordinances.append({
                        "name": item.get("자치법규명", ""),
                        "id": item.get("자치법규ID", ""),
                        "type": item.get("자치법규종류", ""),
                    })
                result["linked_ordinances_total"] = lnk_total
        result["linked_ordinances"] = linked_ordinances

        # Step 4: Admin rules — the 위임행정규칙 entries of the delegation tree.
        # (admrul title search for the law name returns nothing for most laws,
        # e.g. 건축법, and the body search returns unrelated rules.)
        admin_rules: list = []
        seen_rules: set = set()
        for entry in delegated_entries:
            if entry.get("kind") != "위임행정규칙" or entry.get("target") in seen_rules:
                continue
            seen_rules.add(entry.get("target"))
            admin_rules.append({
                "name": entry.get("target", ""),
                "id": entry.get("target_id", ""),
                "article": entry.get("article", ""),
            })
        result["admin_rules"] = admin_rules
        if warnings:
            result["warnings"] = warnings

        if slim_enabled():
            # The 20KB guard can cut the entries below the 80 the note above promised; apply it
            # here so the delegation_tree note and truncated_notes state the number really shown.
            capped = len(result.get("delegation_tree", {}).get("entries", []))
            guarded = enforce_slim_limit(result)
            tree = guarded.get("delegation_tree")
            if guarded is not result and isinstance(tree, dict) and tree.get("entry_count"):
                shown, total = len(tree.get("entries", [])), tree["entry_count"]
                if shown < capped:
                    tree["truncated"] = True
                    tree["note"] = f"{total}건 중 {shown}건만 표시 (SLIM_RESPONSE 20KB 한도)"
                    notes = [n for n in guarded.get("truncated_notes", []) if "위임 조문 목록" not in n]
                    notes.append(
                        f"SLIM_RESPONSE: 위임 조문 {total}건 중 {shown}건만 표시했습니다. "
                        "전체는 lsDelegated_service 또는 jo 지정 조회를 쓰세요.")
                    guarded["truncated_notes"] = notes
                    guarded["truncated_note"] = (
                        f"SLIM_RESPONSE 크기 한도(20KB)로 위임 조문 {total}건 중 {shown}건만 표시했습니다. "
                        "전체는 lsDelegated_service(id=법령ID) 또는 jo 지정 조회로 받으세요.")
                    guarded["truncated_fields"] = [
                        f"delegation_tree.entries: {total}건 중 {shown}건만 표시"
                        if f.startswith("delegation_tree.entries:") else f
                        for f in guarded.get("truncated_fields", [])
                    ]
                return guarded

        return result

    # ==================== TOOL 54: cache_stats ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def cache_stats(ctx: Context = None) -> dict:
        """
        Show cache and resolver statistics (캐시 통계).

        Returns current cache hit rate, entry count, and law name resolver stats.
        Useful for monitoring server performance.

        Returns:
            Cache statistics and resolver stats
        """
        from .cache import get_cache
        from .resolver import get_resolver

        return {
            "status": "ok",
            "cache": get_cache().stats(),
            "resolver": get_resolver().stats(),
        }

    def _same_name_other_ids(law_name: str, law_id: str, first_ef: str, resolved_oc: str, fmt: str):
        """(other 법령IDs with exactly this name that had versions before ``first_ef``, lookup_failed)."""
        params = {"oc": resolved_oc, "target": "eflaw", "type": fmt, "query": law_name,
                  "display": 100, "page": 1, "nw": "1,2,3",
                  "ef_yd": f"19000101~{day_before(first_ef)}"}
        res = run_search(get_client=_get_client, target="eflaw", query=law_name, snake_params=params,
                         response_type=fmt, display=100, ranking_field="법령명한글", list_type="law",
                         over_fetch_key="numOfRows")
        if _result_error(res, "eflaw 동명 구법 조회"):
            return [], True
        want = re.sub(r"\s+", "", law_name)
        found: dict = {}
        for r in law_rows(res):
            rid = r.get("법령ID", "")
            if rid and rid != law_id and rid not in found and re.sub(r"\s+", "", r.get("법령명한글", "")) == want:
                found[rid] = {"law_id": rid, "law_type": r.get("법령구분명", ""), "ministry": r.get("소관부처명", "")}
        return list(found.values()), False

    LINEAGE_BY_NAME = ("법률", "대통령령", "헌법")  # their names identify one lineage across 법령ID changes

    def _same_lineage(a_type: str, a_min: str, b_type: str, b_min: str) -> bool:
        """May two same-name 법령IDs be treated as one law's old/new version?
        Same 법령구분명 and (a 법률/대통령령/헌법, or the same 소관부처명). Ministry names change over
        time, so they are not compared for the name-identified levels."""
        if not a_type or a_type != b_type:
            return False
        return a_type in LINEAGE_BY_NAME or (bool(a_min) and a_min == b_min)

    def _article_from_whole_body(res: dict, ef_: str, fmt: str, wanted: tuple):
        """(state, info) for the article ``wanted`` (number, branch) in the whole eflaw body requested for
        시행일 ``ef_`` (shared by law_as_of and article_amendment_diff).

        "ok"; "absent" (the body has 조문 units but not this one); "unusable" (request failed, or no 조문
        units at all); "BODY_EFFECTIVE_DATE_MISMATCH" (기본정보.시행일자 missing or not ``ef_``: the body
        may be another 시행일's); "DUPLICATE_ARTICLE_UNIT" (more than one non-전문 unit with this
        조문번호/가지번호). The last two never feed a comparison (review #91: no false "unchanged")."""
        if res.get("status") != "ok":
            return "unusable", None
        raw = res.get("raw_content", "")
        try:
            data = parse_law_payload(raw, fmt)
            units = find_article_units(data) if data else []
            if not units:
                return "unusable", None
            if re.sub(r"\D", "", str(_law_meta(data).get("effective") or "")) != str(ef_):
                return "BODY_EFFECTIVE_DATE_MISMATCH", None
            same = [u for u in units if isinstance(u, dict) and u.get("조문여부", "조문") != "전문"
                    and _unit_number(u) == (int(wanted[0]), int(wanted[1] or 0))]
            if len(same) > 1:
                return "DUPLICATE_ARTICLE_UNIT", None
            return "ok", extract_article(raw, fmt, *wanted)
        except ArticleNotFoundError:
            return "absent", None
        except Exception:   # an unreadable body is never "the article is absent"
            return "unusable", None

    def _is_staged_later_date(c: dict, cands: list) -> bool:
        """A later 시행일 of a staged MST (the MST has an earlier 시행일 too). #91 (measured 2026-12-13): the
        JO lookup ignores efYd for such a date and answers the earlier 시행일's unit; only the whole body
        (MST + efYd, no JO) holds that date's text."""
        return any(x["mst"] == c["mst"] and x["effective_date"] < c["effective_date"] for x in cands)

    # ---- the version in force on D within a few calls (#124: annex_as_of, article_penalties(as_of)) ----
    def _version_on(name: str, law_id: str, d: str, resolved_oc: str, *, budget: int, reserve: int = 1,
                    lean: bool = False, include_repealed: bool = False, name_sort: Optional[str] = None) -> dict:
        """{info, cands, sel, history_complete} for the version of one law in force on ``d``, or {"error": ...}.

        The version is always picked from the 법령ID history (newest 시행일 first, down to the version in force on
        ``d``: history_floor) with law_as_of's rule (select_as_of: latest 시행일 <= d, staged MSTs included). A name is
        only resolved to its 법령ID: the name search lists only the rows under that name, and a name can cover two
        stretches of one law's history (review of #124: 시설물의 안전 및 유지관리에 관한 특별법 시행령), so its rows never
        pick the version. ``budget``: logical requests this resolution may use, ``reserve`` of them kept for the
        caller's body read; the history gets every page left. ``lean``: one name search (default search, no retry).
        Runs inside the caller's logical counter (with_logical_counter)."""
        start = logical_calls() or 0

        def spent() -> int:
            return (logical_calls() or 0) - start

        info: dict = {}
        if not law_id:
            try:
                info = _resolve_law_versions(name, resolved_oc, "JSON", lean=lean, lean_all_versions=lean,
                                             include_repealed=include_repealed, name_sort=name_sort)
            except ToolValidationError as e:
                if lean:
                    return {"error": "not_found", "exception": e}
                raise
            if info.get("status") == "error":
                return {"error": info}
        pages = budget - spent() - reserve
        if pages < 1:
            return {"error": "budget", "info": info}
        lid = law_id or str(info.get("law_id", "") or "")
        hist = _resolve_law_versions("", resolved_oc, "JSON", need_history=True, law_id=lid,
                                     history_floor=d, max_pages=pages)
        if hist.get("status") == "error":
            return {"error": hist}
        if info:   # keep the name-search facts (name warnings, same_name_laws, the page rows)
            hist = {**info, "rows": hist["rows"], "versions": hist["versions"], "current": hist["current"],
                    **{k: hist[k] for k in ("history_cut_below", "history_page_cap_hit", "warnings") if k in hist}}
        cands = build_candidates(hist.get("rows") or [])
        sel = select_as_of(cands, d)
        complete = True
        if hist.get("history_page_cap_hit") and not hist.get("history_cut_below"):
            # the listing stopped before reaching d: a selected version is sure only with an older row read
            complete = bool(sel["selected"]) and any(c["effective_date"] < sel["selected"]["effective_date"] for c in cands)
        return {"info": hist, "cands": cands, "sel": sel, "history_complete": complete}

    def _predecessor_on(got: dict, d: str, resolved_oc: str, *, cap: int, reserve: int = 1) -> dict:
        """law_as_of's same_name_predecessor within a call cap (annex_as_of #124, article_penalties(as_of) #129).

        ``got`` is _version_on's answer for a NAME whose 법령ID's first version is after ``d``. law_as_of reads every
        candidate's history; within the cap the older 법령IDs of the same name and lineage (_same_lineage) are tried
        newest first (their latest row on or before d), one history each, and the first one in force (or repealed) on
        d is taken. Their rows come from the name search page when it lists them, else from one search limited to
        시행일 before the first version. Returns {"got", "predecessor", "same_name", "other_lineage"} or {"error":
        <response> | "budget"}; ``same_name`` is every other 법령ID of the name seen, ``other_lineage`` those of
        another 법령구분/소관부처 (never followed)."""
        info, cands = got["info"], got["cands"]
        first_ef = cands[0]["effective_date"]
        want_nm = re.sub(r"\s+", "", info["law_name"])
        seen: dict = {}

        def _alts(rows: list) -> list:
            found: dict = {}
            for r in rows:
                rid = r.get("법령ID", "")
                if not rid or rid == info["law_id"] or re.sub(r"\s+", "", r.get("법령명한글", "")) != want_nm:
                    continue
                m = found.setdefault(rid, {"law_id": rid, "law_type": r.get("법령구분명", ""),
                                           "ministry": r.get("소관부처명", ""), "latest": ""})
                seen.setdefault(rid, {k: m[k] for k in ("law_id", "law_type", "ministry")})
                ef_ = str(r.get("시행일자", "") or "")
                if ef_ <= d and ef_ > m["latest"]:
                    m["latest"] = ef_
            return sorted((m for m in found.values() if m["latest"] and _same_lineage(
                info.get("law_type", ""), info.get("ministry", ""), m["law_type"], m["ministry"])),
                key=lambda m: m["latest"], reverse=True)

        order = _alts(info.get("page_rows") or [])
        if not order:
            if cap - (logical_calls() or 0) < 2 + reserve:      # the search, one history, the caller's body
                return {"error": "budget"}
            res = run_search(get_client=_get_client, target="eflaw", query=info["law_name"],
                             snake_params={"oc": resolved_oc, "target": "eflaw", "type": "JSON", "query": info["law_name"],
                                           "display": 100, "page": 1, "nw": "1,2,3",
                                           "ef_yd": f"19000101~{day_before(first_ef)}"},
                             response_type="JSON", display=100, ranking_field="법령명한글", list_type="law",
                             over_fetch_key="numOfRows")
            if _result_error(res, "eflaw 동명 구법 조회"):
                return {"error": create_error_response(
                    ErrorCode.UPSTREAM_ERROR,
                    f"기준일 {d}에는 {info['law_name']}(법령ID {info['law_id']})의 첫 버전이 시행되기 전인데, 같은 이름의 구법 조회가 "
                    "실패해 그날 시행 중이던 법령을 확정하지 못했습니다.", hints=["잠시 후 다시 시도하세요."])}
            order = _alts(law_rows(res))
        out: dict = {"got": None, "predecessor": None, "same_name": list(seen.values()),
                     "other_lineage": [m for m in seen.values() if not _same_lineage(
                         info.get("law_type", ""), info.get("ministry", ""), m["law_type"], m["ministry"])]}
        for m in order:
            alt = _version_on("", m["law_id"], d, resolved_oc, budget=cap - (logical_calls() or 0), reserve=reserve)
            if alt.get("error"):
                return {"error": alt["error"] if isinstance(alt["error"], dict) else "budget"}
            if alt["sel"]["outcome"] in ("in_force", "repealed"):
                out["got"] = alt
                out["predecessor"] = {"law_id": alt["info"]["law_id"], "replaced_law_id": info["law_id"],
                                      "law_name": alt["info"].get("law_name", "")}
                return out
            if not alt["history_complete"]:
                return {"error": "budget"}
        return out

    def _predecessor_note(pre: dict, d: str, outcome: str) -> str:
        """The warning for a same-name predecessor; one already repealed on d was not in force (방송법 on 1985-01-01)."""
        head = (f"기준일 {d}에는 " + ("" if outcome == "repealed" else "현행 ")
                + f"법령ID {pre['replaced_law_id']}의 첫 버전이 시행되기 전이었고, 같은 이름의 구법(법령ID {pre['law_id']})")
        if outcome == "repealed":
            return head + "도 그날 이미 폐지된 뒤였습니다."
        return head + "이 시행 중이었습니다. version은 구법의 것입니다."

    def _other_lineage_note(other: list) -> str:
        """Same-name 법령IDs of another 법령구분/소관부처, never taken as the old version (해양수산부와 그 소속기관 직제
        시행규칙 on 2000-01-01: 008676, 농림수산식품부령)."""
        if not other:
            return ""
        return (" 같은 이름이지만 법령구분·소관부처가 달라 구법으로 보지 않은 법령ID: "
                + ", ".join(f"{m['law_id']}({m['law_type']})" for m in other) + ". 그 법령이면 법령ID로 다시 호출하세요.")

    def _version_facts(cands: list, sel: dict, d: str, today: str) -> dict:
        """What an as_of answer says about the chosen version: describe(), in_force_period, staged, versions
        promulgated by ``d`` but not yet in force, and whether the chosen one is not in force today."""
        c = sel["selected"]
        out: dict = {"version": describe(c)}
        nxt = sel.get("next")
        out["in_force_period"] = {"start": c["effective_date"], "end": day_before(nxt["effective_date"]) if nxt else None,
                                  "end_inclusive": True, "open_ended": nxt is None}
        same_mst = sorted(x["effective_date"] for x in cands if x["mst"] == c["mst"])
        if len(same_mst) > 1:
            out["staged"] = {"mst_effective_dates": same_mst,
                             "later_date_of_staged_mst": _is_staged_later_date(c, cands),
                             "note": "단계 시행 MST입니다. 본문은 이 MST의 시행일 "
                                     f"{c['effective_date']}(MST+efYd) 본문을 읽었습니다."}
        pending = [describe(x) for x in cands
                   if str(x["row"].get("공포일자", "") or "") <= d < x["effective_date"]]
        if pending:
            out["promulgated_not_yet_effective"] = pending
        if c["effective_date"] > today or str(c["row"].get("현행연혁코드", "")) == "시행예정":
            out["not_yet_effective_today"] = True
        # law_as_of's rule takes the latest 시행일 <= d; when that is a later date of an older staged MST, a version
        # announced after it may already have been in force (시설물의 안전 및 유지관리에 관한 특별법 시행령 on 2019-02-01:
        # MST 178894's 2019-01-01 date, while 전부개정 MST 201253 was in force from 2018-01-18)
        # (only for a later date of a staged MST: an ordinary 일부개정 with a delayed 시행일 is not flagged). The MST named
        # is law_as_of's announcement_order_inversion one (#129): the latest (공포일자, 공포번호) among the versions in
        # force before this 시행일, so the three tools name the same MST (성폭력처벌법 2014-01-01: 138754)
        inv = announcement_inversion(cands, c)
        if inv is not None and _is_staged_later_date(c, cands):
            out["announced_later_in_force"] = describe(inv)
        return out

    def _announced_later_warning(f: dict, what: str = "") -> str:
        """The "확인 필요" warning for a stale staged version (annex_as_of, article_penalties(as_of) #129)."""
        v, x_ = f["version"], f["announced_later_in_force"]
        return (f"확인 필요: {what}law_as_of 규칙(시행일이 기준일 이전인 것 중 가장 늦은 판)으로 MST {v['mst']}(시행 {v['effective_date']})를 "
                f"골랐으나, 나중에 공포된 MST {x_['mst']}(시행 {x_['effective_date']})가 먼저 시행되고 있었습니다. 고른 판은 이전 "
                "개정의 단계 시행일 본문이라 실제 시행 문구와 다를 수 있습니다. 두 판을 대조하세요.")

    def _version_url(mst: str, ef: str) -> str:
        return f"https://www.law.go.kr/LSW/lsInfoP.do?lsiSeq={mst}&efYd={ef}"

    # ==================== TOOL 55: law_as_of ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    @with_logical_counter   # per-call logical request count for the effective_date_diff budget (#91)
    def law_as_of(
        law_name: Annotated[str, Field(description=(
            "법령명(예: '근로기준법') 또는 법령ID(예: '001872'). Law name or 6-digit 법령ID."))],
        as_of: Annotated[Union[str, int], Field(description=(
            "기준일 D = 사건 발생일/계약일/처분일 등 '그 날 시행 중이던' 법령을 알고 싶은 날짜. "
            "20160503, 2016-05-03, 2016.5.3., 2016/5/3, 2016년 5월 3일 모두 허용. "
            "The incident date D goes HERE (never into ef_yd of other tools)."))],
        article: Annotated[Optional[Union[str, int]], Field(description=(
            "조문(선택): 23, '제23조', '76의2', '003505'. 생략하면 법령 헤더(MST·시행일·공포일)만 반환."))] = None,
        article_branch: Annotated[Union[int, str], Field(description=(
            "article이 숫자일 때 가지번호(제3조의2 → article=3, article_branch=2). 기본 0."))] = 0,
        as_of_end: Annotated[Optional[Union[str, int]], Field(description=(
            "기간 조회 종료일(선택). 주면 as_of~as_of_end 동안 시행된 모든 개정본(시행일 기준)과 조문을 "
            "period.revisions로 반환. 기간 중 개정이 있었는지 볼 때 사용."))] = None,
        period_after: Annotated[Optional[Union[str, int]], Field(description=(
            "기간 조회 이어받기(선택, as_of_end와 함께). 직전 응답 period.next_cursor(시행일 YYYYMMDD)를 그대로 넣으면 "
            "그 시행일 이후의 개정본부터 이어서 반환. Continue a truncated period query."))] = None,
        include_transitional: Annotated[bool, Field(description=(
            "article과 함께: 기준일 이후 공포된 개정의 부칙 중 이 조문을 언급한 적용례·경과조치를 "
            "transitional_provisions로 추가(업스트림 호출 +1회, 기본 false). partial_effect에는 영향 없음."))] = False,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Law/article text in force on date D (기준일·사건일 시점 조회): picks the revision with the latest 시행일 <= D. Returns its MST, 시행일, 공포일, article text, whether it differs from the current text, and 시행예정 versions. Use this for any "as of date" question; do NOT put D into ef_yd of eflaw_service/eflaw_josub/eflaw_search.

        law.go.kr has no "in force on D" query: its ef_yd arguments are a 시행일 range
        filter (search) or a revision selector that must equal one of an MST's own 시행일
        (service). This tool lists every (MST, 시행일) of the law, selects the right one and
        fetches that exact revision (lawService target=eflaw, MST + efYd).

        Args:
            law_name: Law name (e.g., "근로기준법") or a 법령ID (e.g., "001872")
            as_of: The date D, e.g. "2016-05-03", "2016.5.3.", "2016년 5월 3일", "2016/5/3" or 20160503.
                Invalid dates (20160231) give VALIDATION_ERROR.
            article: Optional article, e.g. 23, "23", "제23조", "76의2", "003505"
            article_branch: Branch number when article is a plain number (3 for 제N조의3)
            as_of_end: Optional end of a period; returns every revision in force between as_of and as_of_end
            period_after: Optional cursor (period.next_cursor of a truncated response) to continue a period query
            include_transitional: With article: add transitional_provisions (적용례·경과조치 of later amendments' 부칙
                that name the article; +1 upstream call). Default false; partial_effect is unaffected
            oc: Optional OC override
            type: "JSON" (default) or "XML"

        Returns:
            status "ok" with in_force true: as_of, version (mst, effective_date, announced_date,
            announcement_no, revision_type, status), valid_from/valid_until, article (label, title,
            text), comparison (is_current_version, differs_from_current for the article, current_version),
            later_amendments {exists, count (distinct MST), effective_date_count, next_effective_date},
            article_deleted (the article is a 삭제 placeholder; in_force unaffected),
            partial_effect.article_scan (부칙 passages tying the article to a later 시행일; secondary signal),
            partial_effect.effective_date_diff (primary staged signal, #91: the article at every later 시행일 of the
            same MST compared with the chosen text; checked, base_effective_date, compared_dates, changes_on,
            unchanged_on, errors [{date, reason}], later_dates, not_compared (left out to stay within the declared
            upstream_calls), change_kinds, agreement_with_article_scan; amendment tags count as a change; it never
            clears an article_scan hit or unresolved scope), scheduled_version_exists
            (+ scheduled_versions), promulgated_not_yet_effective, same_day_alternatives, partial_effect,
            period (with as_of_end), neighbors, statement, caveats.
            in_force_period {start, end, end_inclusive, open_ended} (end = day before the next version's 시행일, null if
            none; also on article, period rows and the ARTICLE_NOT_FOUND error), data_warnings (suspect upstream
            snapshots: SUSPECT_SNAPSHOT_*; text is never altered), announcement_order_inversion, period.next_cursor.
            Also: name_match ("exact"|"id"; "partial" is no longer produced: a name that is not the official name or a registered abbreviation is an error), same_name_predecessor (an older 법령ID with the
            same name was used), selected_version_later_effective_dates, truncated_fields (SLIM).
            status "ok" with in_force false: reason BEFORE_FIRST_ENFORCEMENT,
            BEFORE_EARLIEST_AVAILABLE_VERSION or AFTER_REPEAL (not an error).
            status "ok" with in_force null: reason NOT_CURRENT_UPSTREAM (D is on/after the last
            listed version of a law upstream no longer lists as 현행 or 시행예정: unknown, not "in force").
            status "error": VALIDATION_ERROR (bad date/article; unknown law name: reason LAW_NOT_FOUND + hints/candidates with the closest name and 법령ID), ARTICLE_NOT_FOUND
            (article absent in that revision, with the date context) or the upstream
            error code (an upstream failure is never reported as "not found").

        Examples:
            >>> law_as_of(law_name="근로기준법", as_of="2019-07-16", article=76, article_branch=2)
            >>> law_as_of(law_name="민법", as_of="2015.1.1.", article="제750조")
            >>> law_as_of(law_name="근로기준법", as_of="2018-01-01", as_of_end="2020-12-31", article=53)
        """
        law_name = require_text(law_name, "law_name")
        resolved_oc = resolve_oc(override_oc=oc)
        fmt = _internal_format(type)
        d = normalize_as_of(as_of)
        end = normalize_as_of(as_of_end) if as_of_end not in (None, "") else None
        if not end:   # #141: a transient-failure retry only within the declared calls (the period mode has no cap)
            set_retry_ceiling(LAW_AS_OF_CALL_BUDGET)
        if end and end < d:
            raise ValueError(f"as_of_end ({end}) must not be earlier than as_of ({d}).")
        wanted = normalize_article(article, article_branch) if article not in (None, "") else None
        cursor = normalize_as_of(period_after) if period_after not in (None, "") else None
        if cursor and not end:
            raise ValueError("period_after requires as_of_end (it continues a period query).")
        if cursor and not (d <= cursor <= end):
            raise ValueError(f"period_after ({cursor}) must lie within as_of ({d}) .. as_of_end ({end}). "
                             "It is a 시행일 date (the last one of the previous page's period.next_cursor).")
        name = (law_name or "").strip()
        if not name:
            raise ToolValidationError("law_name (법령명 또는 법령ID) is required.")
        by_id = re.fullmatch(r"\d{1,6}", name) is not None
        law_id = name.zfill(6) if by_id else ""

        info = _resolve_law_versions("" if by_id else name, resolved_oc, fmt,
                                     need_history=True, law_id=law_id,
                                     include_repealed=True)
        if info.get("status") == "error":
            return info
        cands = build_candidates(info["rows"])
        if not cands:
            raise ToolValidationError(
                f"법령 '{name}'의 시행일별 버전을 찾을 수 없습니다.",
                hints=["정식 법령명 또는 6자리 법령ID로 다시 시도하세요."],
            )

        _sq = normalize_law_name

        # the resolver only returns a law whose name equals the input, or a registered 약칭/별칭 (then one
        # caveat comes from info["name_warnings"]); a looser match is LAW_NOT_FOUND, so never "partial"
        name_match = "id" if by_id else "exact"

        orig_cands, orig_info = cands, info
        predecessor, other_ids, other_laws, pred_failed = None, [], [], False
        if select_as_of(cands, d)["outcome"] == "before_first_version":
            alt_meta, pred_failed = _same_name_other_ids(
                info["law_name"], info["law_id"], cands[0]["effective_date"], resolved_oc, fmt)
            other_ids = [m["law_id"] for m in alt_meta]
            other_laws = alt_meta
            best_alt = None
            for m in alt_meta:
                if not _same_lineage(info["law_type"], info["ministry"], m["law_type"], m["ministry"]):
                    continue  # same name but another 법령구분/소관부처: a different regulation, not the old version
                alt_id = m["law_id"]
                alt = _resolve_law_versions("", resolved_oc, fmt, need_history=True, law_id=alt_id)
                if alt.get("status") == "error":
                    pred_failed = True
                    continue
                alt_c = build_candidates(alt["rows"])
                alt_sel = select_as_of(alt_c, d)
                if alt_sel["outcome"] in ("in_force", "repealed") and (
                        best_alt is None or alt_sel["selected"]["effective_date"] > best_alt[2]["selected"]["effective_date"]):
                    best_alt = (alt, alt_c, alt_sel)
            if best_alt is not None and not by_id:
                predecessor = {"law_id": best_alt[0]["law_id"], "replaced_law_id": orig_info["law_id"],
                               "law_name": best_alt[0]["law_name"]}
                info, cands = best_alt[0], best_alt[1]

        today = _today()
        sel = select_as_of(cands, d)
        cur = select_as_of(orig_cands, today)
        if cur["outcome"] == "in_force" and cur["next"] is None and expired_unknown(orig_cands):
            cur["outcome"] = "not_current_upstream"
        cur_c = cur["selected"] if cur["outcome"] == "in_force" else None
        slim = slim_enabled()
        omitted: list = []  # fields SLIM_RESPONSE leaves out (reported in truncated_fields)
        law_label = info["law_name"]
        out: dict = {
            "status": "ok",
            "law": {"law_id": info["law_id"], "law_name": law_label,
                    "law_type": info["law_type"], "ministry": info["ministry"]},
            "as_of": d,
            "today": today,
            "name_match": name_match,
            "name_resolved_from": info.get("name_resolved_from", "id" if by_id else "official"),
            "total_versions": len(cands),
            "data_warnings": [],
            "source": "eflaw_search (LID, nw=1,2,3) + lawService target=eflaw (MST, efYd)",
        }
        caveats = [
            "시행일자 기준 판정입니다. 부칙에서 조문별로 시행일을 달리 정한 경우, 법제처가 (MST, 시행일)별로 "
            "제공하는 본문을 그대로 신뢰한 것이며 조문별 개별 시행일은 따로 검증하지 않았습니다.",
        ]
        if predecessor:
            out["same_name_predecessor"] = predecessor
            out["law"]["law_id"] = predecessor["law_id"]
            caveats.append(
                f"기준일 {d}에는 현행 법령ID {predecessor['replaced_law_id']}의 첫 버전이 시행되기 전이었고, 동일 명칭의 "
                f"구법(법령ID {predecessor['law_id']})이 시행 중이었습니다. 아래 version은 구법의 것입니다.")
        elif other_ids:
            out["same_name_other_law_ids"] = other_ids
            out["same_name_other_laws"] = other_laws
            if any(not _same_lineage(info["law_type"], info["ministry"], m["law_type"], m["ministry"]) for m in other_laws):
                caveats.append(
                    "동일 명칭이지만 법령구분 또는 소관부처가 다른 법령이 있어 구법으로 보지 않았습니다: "
                    + ", ".join(f"{m['law_id']}({m['law_type']}/{m['ministry']})" for m in other_laws))
        elif info.get("same_name_laws"):
            # already known from the name search rows (no extra request)
            out["same_name_other_law_ids"] = [m["law_id"] for m in info["same_name_laws"]]
            out["same_name_other_laws"] = info["same_name_laws"]
            caveats.append(
                f"동일 명칭의 법령이 법령ID {info['law_id']}({info['law_type']}/{info['ministry']}) 외에도 있습니다: "
                + ", ".join(f"{m['law_id']}({m['law_type']}/{m['ministry']})" for m in info["same_name_laws"])
                + f". 이 결과는 법령ID {info['law_id']} 기준이며, 다른 법령이면 법령ID로 다시 조회하세요.")
        if pred_failed:
            caveats.append("동일 명칭의 구법(다른 법령ID) 조회가 실패하여 기준일 이전 시행 여부를 확정할 수 없습니다.")
        if d > today:
            caveats.append(f"기준일 {d}: 미래 날짜입니다. 오늘({today}) 알려진 개정만 반영한 결과이며 이후 개정될 수 있습니다.")
        if wanted:
            caveats.append("위헌결정으로 인한 효력상실(예: 형법 제241조 2015-02-26)은 eflaw 시행일 데이터에 반영되지 않을 수 있습니다. "
                           "헌재 위헌·헌법불합치 단서는 law_constitutional_check(law_name, article)로 따로 확인하세요(in_force에는 반영되지 않음).")
        # history truncation notices produced by _resolve_law_versions (if any)
        for key in ("name_warnings", "warnings", "history_warnings"):
            for w in info.get(key) or []:
                caveats.append(str(w))
        if info.get("history_truncated"):
            caveats.append("연혁 목록이 조회 상한에 도달해 오래된 버전이 누락되었을 수 있습니다.")
        incomplete = bool(info.get("history_truncated") or info.get("warnings") or info.get("history_warnings"))
        out["history_complete"] = not incomplete
        if info.get("warnings"):
            out["warnings"] = list(info["warnings"])

        # 시행예정 versions (effective after today) and versions promulgated but not yet effective on D
        scheduled = [c for c in cands if c["effective_date"] > today]
        out["scheduled_version_exists"] = bool(scheduled)
        pending = [c for c in cands if (c["row"].get("공포일자", "") or "") <= d < c["effective_date"]]
        out["promulgated_not_yet_effective_exists"] = bool(pending)
        if not slim:
            out["scheduled_versions"] = [describe(c) for c in scheduled]
            out["promulgated_not_yet_effective"] = [describe(c) for c in pending]
        elif scheduled or pending:
            omitted += [k for k, v in (("scheduled_versions", scheduled),
                                       ("promulgated_not_yet_effective", pending)) if v]

        fallback_used: list = []
        data_warnings: list = out["data_warnings"]

        def _in_force_period(start: str, end_: Optional[str]) -> dict:
            """Both ends inclusive; ``end`` is the day before the next listed version's 시행일 (None = no later version)."""
            return {"start": start, "end": end_, "end_inclusive": True, "open_ended": end_ is None}

        def _snapshot_warning(kind: str, v: dict, prev: Optional[dict]) -> dict:
            label = {"ARTICLE_MISSING": "조문이 없습니다",
                     "DELETED_PLACEHOLDER": "'삭제' 자리표시만 있고 이웃 버전에는 더 늦게 개정된 본문이 있습니다",
                     "PARAGRAPHS_DROPPED": "항 수가 줄었습니다",
                     "REVERTS_TO_EARLIER_WORDING": "앞선 버전의 문언으로 되돌아갔습니다"}[kind]
            w = {"code": "SUSPECT_SNAPSHOT_" + {"ARTICLE_MISSING": "ARTICLE_MISSING",
                                                 "DELETED_PLACEHOLDER": "DELETED_PLACEHOLDER",
                                                 "PARAGRAPHS_DROPPED": "PARAGRAPHS_DROPPED",
                                                 "REVERTS_TO_EARLIER_WORDING": "WORDING_FLIP"}[kind],
                 "mst": v["mst"], "effective_date": v["effective_date"], "announced_date": v["announced_date"],
                 "message": (f"MST {v['mst']}(시행 {v['effective_date']}, 공포 {v['announced_date']}) 본문에서 {label}. "
                             "앞뒤 버전과 비교하면 업스트림 본문이 중간 개정을 반영하지 못한 스냅샷일 수 있습니다"
                             "(본문은 업스트림 그대로이며 LexLink가 고치지 않았습니다). 관보·법제처 연혁으로 확인하세요.")}
            if prev:
                w["compared_with_mst"] = prev["mst"]
            return w

        fetch_memo: dict = {}   # (mst, 시행일) -> (info, failure) or ArticleNotFoundError; one request per pair
        fallback_keys: set = set()   # pairs answered by target=law (MST-level text, not per 시행일)

        def fetch(c: dict):
            """(info, failure_response) for the article at one (MST, 시행일), memoized within this call."""
            key = (str(c["mst"]), str(c["effective_date"]))
            if key in fetch_memo:
                hit = fetch_memo[key]
                if isinstance(hit, ArticleNotFoundError):
                    raise hit
                return hit
            try:
                got = _fetch_uncached(c)
            except ArticleNotFoundError as e:
                fetch_memo[key] = e
                raise
            fetch_memo[key] = got
            return got

        full_memo: dict = {}   # (mst, 시행일) -> run_service response of the whole eflaw body (no JO)
        full_first_keys: set = set()   # pairs whose article is read from the whole body first (the chosen one)
        unconfirmed_keys: set = set()  # JO answers for a later 시행일 of a staged MST that no whole body confirmed
        body_problems: dict = {}       # (mst, 시행일) -> why its whole body could not give the article (review #91)

        def full_body(mst_: str, ef_: str) -> dict:
            """The whole eflaw body of one (MST, 시행일), one request per pair in this call."""
            key = (str(mst_), str(ef_))
            if key not in full_memo:
                full_memo[key] = run_service(
                    get_client=_get_client, target="eflaw", response_type=fmt,
                    snake_params={"oc": resolved_oc, "target": "eflaw", "type": fmt,
                                  "mst": mst_, "ef_yd": ef_}, sections="full")
                if full_memo[key].get("status") != "ok":
                    note_whole_body_failure(mst_, ef_)   # citation_verdicts then goes straight to JO
            return full_memo[key]

        def article_from_full(res: dict, ef_: str):
            """(state, info) for the wanted article in the whole body requested for 시행일 ``ef_``
            (see _article_from_whole_body)."""
            return _article_from_whole_body(res, ef_, fmt, wanted)

        def _staged_later_date(c: dict) -> bool:
            """A later 시행일 of a staged MST (the MST has an earlier 시행일 too)."""
            return _is_staged_later_date(c, cands)

        def _fetch_uncached(c: dict):
            # #91 (measured 2026-12-13, 근로기준법 MST 286771 제60조): the JO lookup ignores efYd for a later
            # 시행일 of a staged MST and answers the unit of the earlier 시행일, while the whole body at that
            # efYd holds the staged text. Read such dates (and the chosen version, whose whole body the
            # 부칙 scan needs anyway) from the whole body; JO is only the fallback.
            key = (str(c["mst"]), str(c["effective_date"]))
            staged_later = _staged_later_date(c)
            if key in full_memo or key in full_first_keys or staged_later:
                state, info_ = article_from_full(full_body(c["mst"], c["effective_date"]), c["effective_date"])
                if state == "ok":
                    return info_, None
                if state == "absent" and key not in full_first_keys:
                    raise ArticleNotFoundError(
                        f"MST {c['mst']}(시행일 {c['effective_date']}) 본문 전체에 {article_label(*wanted)}이(가) 없습니다.")
                if state == "absent":
                    # the chosen version: confirm with JO before ARTICLE_NOT_FOUND (+1 request, not-found only),
                    # which also keeps the JO error's hints (available articles) and law metadata
                    body_problems[key] = "ARTICLE_MISSING_FROM_WHOLE_BODY"
                elif state != "unusable":
                    body_problems[key] = state   # date mismatch / duplicate unit: JO fallback, never compared
            jo = format_article_number(*wanted)
            res = run_service(
                get_client=_get_client, target="eflaw", response_type=fmt,
                snake_params={"oc": resolved_oc, "target": "eflaw", "type": fmt,
                              "mst": c["mst"], "ef_yd": c["effective_date"], "jo": jo}, sections="full")
            if res.get("error_code") == ErrorCode.API_NOT_SUBSCRIBED:
                res = run_service(
                    get_client=_get_client, target="law", response_type=fmt,
                    snake_params={"oc": resolved_oc, "target": "law", "type": fmt,
                                  "mst": c["mst"], "jo": jo}, sections="full")
                if res.get("status") == "ok":
                    fallback_keys.add((str(c["mst"]), str(c["effective_date"])))
                if res.get("status") == "ok" and not fallback_used:
                    fallback_used.append(True)
                    caveats.append("eflaw 본문 API 미신청으로 target=law(MST 단위)로 조회했습니다. "
                                   "시행일이 여럿인 MST는 조문이 기준일과 다를 수 있습니다.")
            if res.get("status") != "ok":
                return None, res
            got = extract_article(res.get("raw_content", ""), fmt, *wanted)
            if staged_later and key not in fallback_keys and (got.get("effective") or "") < key[1]:
                unconfirmed_keys.add(key)   # possibly the earlier 시행일's unit (see above)
            if body_problems.get(key) == "ARTICLE_MISSING_FROM_WHOLE_BODY" \
                    and not (got.get("effective") and str(got["effective"]) >= key[1]):
                # #91 re-review: a trusted whole body (its 시행일자 checked) lacks the article and JO answers a
                # unit of an earlier 시행일 (or undated): JO ignores efYd for later 시행일, so that unit may be an
                # article a later stage removed. Only a unit dated on/after efYd may override the body.
                body_problems.pop(key, None)
                whole_ = full_memo.get(key) or {}
                law_meta_, available_ = {}, []
                try:
                    data_ = parse_law_payload(whole_.get("raw_content", ""), fmt)
                    law_meta_ = _law_meta(data_)
                    available_ = sorted({article_label(n_, b_) for n_, b_ in
                                         (_unit_number(u_) for u_ in find_article_units(data_)
                                          if isinstance(u_, dict) and u_.get("조문여부", "조문") != "전문") if n_})
                except Exception:
                    pass
                err_ = ArticleNotFoundError(
                    f"{law_meta_.get('law_name', '') + ' ' if law_meta_.get('law_name') else ''}{article_label(*wanted)}: "
                    f"이 법령 버전(MST {key[0]}, 시행일 {key[1]})에 해당 조문이 없습니다.",
                    hints=["조문이 신설되기 전 버전이거나 삭제된 조문일 수 있습니다.",
                           "law_amendment_summary로 다른 MST를 확인하거나 조문 번호/가지번호를 확인하세요.",
                           *([f"응답에 포함된 조문: {', '.join(available_[:20])}"] if available_ else [])])
                err_.law = law_meta_
                raise err_
            if key in body_problems:
                unconfirmed_keys.add(key)   # the whole body disagreed or was unreliable: never a diff base
            return got, None

        def period_block(start_c) -> dict:
            """All revisions in force during [d, end]; article text per revision when requested."""
            revs = [start_c] if start_c is not None and sel["outcome"] == "in_force" else []
            efs = sorted({c["effective_date"] for c in cands
                          if d < c["effective_date"] <= end
                          and (not revs or c["effective_date"] > revs[0]["effective_date"])})
            for e in efs:
                revs.append(select_as_of(cands, e)["selected"])
            total_revs = len(revs)
            if cursor:
                revs = [c for c in revs if c["effective_date"] > cursor]
            # With an article every revision costs one upstream call (20 per call); a header-only period
            # costs none but is still paged (100 rows) to bound the response size.
            cap = PERIOD_MAX if wanted else PERIOD_ROWS_MAX
            skipped = total_revs - len(revs)
            truncated = len(revs) > cap
            remaining = len(revs) - cap if truncated else 0
            if truncated:
                revs = revs[:cap]
            rows_out = []
            texts: list = []
            any_fail = False
            for i, c in enumerate(revs):
                nxt_c = revs[i + 1] if i + 1 < len(revs) else None
                until = day_before(nxt_c["effective_date"]) if nxt_c else None
                if nxt_c is None:
                    later = [x for x in cands if x["effective_date"] > c["effective_date"]]
                    until = day_before(later[0]["effective_date"]) if later else None
                entry = {"version": describe(c), "valid_from": max(c["effective_date"], d),
                         "valid_until": min(until, end) if until else end}
                # in_force_period: the full run of this version (not clipped to [as_of, as_of_end])
                entry["in_force_period"] = (None if is_repeal(c["row"])
                                            else _in_force_period(c["effective_date"], until))
                if announcement_inversion(cands, c) is not None:
                    entry["announcement_order_inversion"] = True
                if is_repeal(c["row"]):
                    entry["repealed"] = True
                    entry["not_in_force_from"] = c["effective_date"]   # 폐지: no in-force period
                elif wanted:
                    try:
                        a, fail = fetch(c)
                    except ArticleNotFoundError:
                        entry["article_status"] = ErrorCode.ARTICLE_NOT_FOUND
                        texts.append(None)
                    else:
                        if fail is not None:
                            entry["article_status"] = fail.get("error_code") or ErrorCode.UPSTREAM_ERROR
                            any_fail = True
                        else:
                            entry["article"] = {"label": a["article"], "title": a["title"], "text": a["text"]}
                            texts.append(a["text"])
                else:
                    texts.append(None)
                rows_out.append(entry)
            block = {"from": d, "to": end, "revision_count": len(rows_out), "revisions": rows_out}
            if cursor:
                block["continued_after"] = cursor
            if wanted:
                distinct = {re.sub(r"\s+", "", e["article"]["text"]) if "article" in e else "\0absent"
                            for e in rows_out}
                block["article_changed_within_period"] = len(distinct) > 1
                if truncated or cursor:
                    block["article_changed_scope"] = "returned_revisions_only"
                if not any_fail and not any(e.get("repealed") for e in rows_out):
                    for i, kind in flip_back_rows(texts):
                        v, before, after = (rows_out[j]["version"] for j in (i, i - 1, i + 1))
                        inv_flags = [bool(rows_out[j].get("announcement_order_inversion")) for j in (i - 1, i, i + 1)]
                        w = _snapshot_warning(kind, v, before)
                        w["identical_before_and_after_mst"] = [before["mst"], after["mst"]]
                        if inv_flags[1]:
                            # a stale snapshot is the version promulgated out of order: blame this row, when its
                            # text lacks an amendment tag that a neighbour carries
                            if not (lacks_later_amendment(texts[i], texts[i - 1])
                                    or lacks_later_amendment(texts[i], texts[i + 1])):
                                continue
                            w["code"] += "_BETWEEN_IDENTICAL_VERSIONS"
                            w["version_announced_out_of_order"] = True
                            w["message"] = (f"MST {v['mst']}(시행 {v['effective_date']}, 공포 {v['announced_date']})는 먼저 시행된 "
                                            "개정본보다 일찍 공포된 버전이고, 본문이 앞 버전 MST "
                                            f"{before['mst']}과 뒤 버전 MST {after['mst']}(둘은 서로 같음)에 있는 더 늦은 개정 표시를 "
                                            "담고 있지 않아, 업스트림 본문이 중간 개정을 반영하지 못한 스냅샷일 수 있습니다"
                                            "(본문은 업스트림 그대로).")
                        elif not any(inv_flags):
                            # nothing says which side is wrong: report the pattern only
                            w["code"] = "ARTICLE_PATTERN_DIFFERS_BETWEEN_IDENTICAL_VERSIONS"
                            w["severity"] = "notice"
                            w["version_announced_out_of_order"] = False
                            w["message"] = (f"MST {v['mst']}(시행 {v['effective_date']})의 조문만 앞 버전 MST {before['mst']}과 뒤 버전 "
                                            f"MST {after['mst']}(둘은 서로 같음)과 다릅니다. 어느 쪽이 맞는지는 판단하지 않았습니다"
                                            "(공포 순서 역전 없음).")
                        else:
                            continue  # an out-of-order neighbour is the suspect; it is reported by its own pattern
                        data_warnings.append(w)
            if truncated or cursor:
                # total = the whole period, whatever page this is; revision_count = this page;
                # skipped_by_cursor = rows before period_after; remaining = rows after this page
                block["total_revisions_in_period"] = total_revs
                block["skipped_by_cursor"] = skipped
                block["remaining_revisions"] = remaining
            if truncated:
                block["truncated"] = True
                block["next_cursor"] = revs[-1]["effective_date"]
                caveats.append(
                    f"기간 내 개정본 {total_revs}개 중 이번 호출에서 {len(revs)}개를 반환했습니다"
                    + (f"(조문 지정 시 개정본마다 업스트림 호출 1회, 호출당 최대 {PERIOD_MAX}개)" if wanted else
                       f"(호출당 최대 {PERIOD_ROWS_MAX}개)")
                    + f". 나머지 {remaining}개는 period_after={block['next_cursor']}로 이어서 조회하세요.")
            return block

        if sel["outcome"] == "before_first_version":
            first = cands[0]
            truly_new = (first["row"].get("제개정구분명", "") == "제정") and not incomplete \
                and not other_ids and not pred_failed
            out.update({
                "in_force": False,
                "reason": "BEFORE_FIRST_ENFORCEMENT" if truly_new else "BEFORE_EARLIEST_AVAILABLE_VERSION",
                "first_version": describe(first),
                "in_force_period": None,
                "not_in_force_period": {"start": None, "end": day_before(first["effective_date"]),
                                        "reason": "BEFORE_FIRST_ENFORCEMENT" if truly_new
                                        else "BEFORE_EARLIEST_AVAILABLE_VERSION"},
                "statement": (
                    f"{law_label}: 기준일 {d}에 시행 전이었습니다. 최초 시행일은 {first['effective_date']}입니다."
                    if truly_new else
                    f"{law_label}: 기준일 {d} 이전의 버전은 조회된 연혁에 없습니다(가장 이른 버전 시행일 "
                    f"{first['effective_date']}, {first['row'].get('제개정구분명', '')}). 그 이전에 시행 중이었는지는 "
                    "확인할 수 없습니다."
                    + (f" 동일 명칭의 다른 법령ID({', '.join(other_ids)})가 있습니다." if other_ids else "")
                ),
            })
            if end:
                out["period"] = period_block(None)
            out["caveats"] = caveats
            return out

        chosen = sel["selected"]
        mst, eff = chosen["mst"], chosen["effective_date"]
        version = describe(chosen)
        if sel["outcome"] == "repealed":
            out.update({
                "in_force": False,
                "reason": "AFTER_REPEAL",
                "repealed_on": eff,
                "repealing_version": version,
                "last_version_before_repeal": describe(sel["previous"]),
                "in_force_period": None,
                "not_in_force_period": {"start": eff,
                                        "end": day_before(sel["next"]["effective_date"]) if sel["next"] else None,
                                        "reason": "AFTER_REPEAL"},
                "statement": f"{law_label}: {eff}자로 폐지되어 기준일 {d}에는 시행 중이 아니었습니다 "
                             f"(폐지 MST {mst}, {version['revision_type']}).",
            })
            if end:
                out["period"] = period_block(chosen)
            out["caveats"] = caveats
            return out

        if sel["next"] is None and expired_unknown(cands):
            out.update({
                "in_force": None,
                "reason": "NOT_CURRENT_UPSTREAM",
                "last_version": version,
                "in_force_period": None,
                "in_force_period_unknown_from": eff,
                "statement": (
                    f"{law_label}: 기준일 {d}: 업스트림이 가진 마지막 버전(MST {mst}, 시행일 {eff}) 이후입니다. "
                    "이 법령은 업스트림에서 현행·시행예정으로 표시된 버전이 없어(한시법 종료·실효 등 가능) "
                    "기준일에 시행 중이었는지 확인할 수 없습니다."),
            })
            caveats.append("연혁 상 마지막 버전의 상태가 '연혁'뿐이며 폐지 표시가 없습니다. 유효기간 만료 여부를 법령 부칙에서 확인하세요.")
            if end:
                out["period"] = period_block(chosen)
            out["caveats"] = caveats
            return out

        mst_dates = sorted({c["effective_date"] for c in cands if c["mst"] == mst})
        nxt = sel["next"]
        inv = announcement_inversion(cands, chosen)
        later_all = [c for c in cands if c["effective_date"] > eff]
        later_other = [c for c in later_all if c["mst"] != mst]
        own_later_dates = sorted({c["effective_date"] for c in later_all if c["mst"] == mst})
        pending_other = [c for c in pending if c["mst"] != mst]
        out.update({
            "in_force": True,
            "version": version,
            "is_future_version": eff > today,
            "valid_from": eff,
            "valid_until": day_before(nxt["effective_date"]) if nxt else None,
            "in_force_period": _in_force_period(eff, day_before(nxt["effective_date"]) if nxt else None),
            "announcement_order_inversion": (
                {"earlier_effective_version": describe(inv),
                 "note": "이 버전보다 먼저 시행되지만 더 늦게 공포된 개정본이 있습니다. 업스트림 본문이 그 개정을 "
                         "반영하지 못했을 수 있습니다(조문 지정 시 data_warnings로 확인)."} if inv is not None else None),
            "selected_version_later_effective_dates": own_later_dates,
            "promulgated_not_yet_effective_exists": bool(pending_other),
            "later_amendments": {
                "exists": bool(later_other),
                "count": len({c["mst"] for c in later_other}),  # distinct later revisions (MST), excluding this one
                "effective_date_count": len({(c["mst"], c["effective_date"]) for c in later_all}),
                "next_effective_date": nxt["effective_date"] if nxt else None,
            },
            "partial_effect": {
                "possible": len(mst_dates) > 1,
                "mst_effective_dates": mst_dates,
                "note": ("이 개정(MST)은 시행일이 여러 개입니다(단계적 시행). 기준일에 해당하는 시행일 "
                         f"{eff} 기준 본문을 조회했습니다.") if len(mst_dates) > 1 else "",
            },
        })
        if inv is not None and not wanted:
            data_warnings.append({
                "code": "ANNOUNCEMENT_ORDER_INVERSION", "severity": "notice",
                "mst": mst, "effective_date": eff, "announced_date": version["announced_date"],
                "earlier_effective_mst": inv["mst"],
                "message": (f"MST {inv['mst']}(시행 {inv['effective_date']})는 이 버전(MST {mst}, 시행 {eff})보다 먼저 시행되지만 "
                            "더 늦게 공포되었습니다. 이 버전의 업스트림 본문이 그 개정을 반영하지 못했을 수 있으니 "
                            "조문을 지정해 다시 조회하면 앞뒤 버전과 대조합니다."),
            })
        if sel["same_day"]:
            out["same_day_alternatives"] = [describe(c) for c in sel["same_day"]]
            caveats.append(
                f"같은 시행일 {eff}에 시행되는 버전이 {len(sel['same_day']) + 1}개입니다. "
                "공포일자가 가장 늦은 MST를 선택했습니다."
            )
        if eff > today:
            caveats.append("시행예정 버전입니다. 시행일 전에 다시 개정될 수 있습니다.")
        if not slim:
            out["promulgated_not_yet_effective"] = [describe(c) for c in pending_other]
        if pending_other:
            caveats.append(
                "기준일 현재 공포되었으나 아직 시행 전인 개정이 있습니다(promulgated_not_yet_effective): "
                + ", ".join(f"MST {c['mst']}(시행 {c['effective_date']})" for c in pending_other)
                + ". 기준일에 적용되는 것은 위 version입니다."
            )
        if not slim:
            out["neighbors"] = {"previous": describe(sel["previous"]), "next": describe(nxt)}
        else:
            omitted.append("neighbors")
        is_current = bool(cur_c and cur_c["mst"] == mst and cur_c["effective_date"] == eff)
        comparison = {
            "is_current_version": is_current,
            "current_version": describe(cur_c),
            "current_state": cur["outcome"],
        }

        def _effective_date_diff(base_art: Optional[dict]) -> None:
            """partial_effect.effective_date_diff (issue #91): this article at every later 시행일 of the chosen
            MST, compared with the chosen 시행일's text. The primary staged signal: 법제처 builds each 시행일 body
            from the 부칙, so a difference is a fact, not a reading of 부칙 wording. The 부칙 regex
            (article_scan) stays as the secondary signal and is never cleared by this comparison.

            Budget: law_as_of declares upstream_calls in tool_policy. The dates compared are capped at what
            is left of it after the requests already made in this call (logical count, cache hits included)
            and the current-version comparison still to come; a later date already fetched in this call
            (or the current version itself, when it is one of these dates) costs nothing. The rest is listed
            in not_compared and checked is false.
            """
            pe_ = out["partial_effect"]
            base_text = base_art["text"] if base_art is not None else None
            diff: dict = {"checked": False, "base_effective_date": eff, "compared_dates": [], "changes_on": [],
                          "unchanged_on": [], "errors": [], "later_dates": list(own_later_dates), "not_compared": []}
            kinds: list = []
            if own_later_dates and fallback_used:
                # target=law serves one MST-level text: no per-시행일 body to compare
                diff["errors"] = [{"date": x, "reason": "EFLAW_BODY_UNAVAILABLE"} for x in own_later_dates]
            elif own_later_dates and ((str(mst), str(eff)) in unconfirmed_keys or (str(mst), str(eff)) in body_problems):
                # the base text came from a JO answer that may be an earlier 시행일's unit, or the chosen whole
                # body was unreliable (another 시행일, duplicate unit, article missing): never compare against it
                diff["errors"] = [{"date": x, "reason": "BASE_TEXT_UNCONFIRMED"} for x in own_later_dates]
            elif own_later_dates:
                comparison_needed = (not is_current) and cur_c is not None
                reuse_cur = bool(comparison_needed and str(cur_c["mst"]) == str(mst)
                                 and cur_c["effective_date"] in own_later_dates)
                used = logical_calls() or 0
                budget = max(0, LAW_AS_OF_CALL_BUDGET - used - (1 if comparison_needed else 0))
                free = [x for x in own_later_dates
                        if (str(mst), x) in full_memo or (reuse_cur and x == cur_c["effective_date"])]
                paid = [x for x in own_later_dates if x not in free]   # earliest first: nearest to D
                todo = sorted(free + paid[:budget])
                diff["not_compared"] = paid[budget:]
                paid_todo = [x for x in todo if x not in free]
                for x in todo:
                    # the whole body only: the JO lookup ignores efYd for a later 시행일 (see _fetch_uncached)
                    # #141: a retry must leave room for the planned bodies after this one and the comparison
                    left_after = len(paid_todo) - (paid_todo.index(x) + 1 if x in paid_todo else 0)
                    try:
                        with retry_reserve(left_after + (1 if comparison_needed else 0)):
                            res_ = full_body(mst, x)
                        state, later_art = article_from_full(res_, x)
                    except Exception:   # never fail the lookup because of the comparison
                        diff["errors"].append({"date": x, "reason": ErrorCode.UPSTREAM_ERROR})
                        continue
                    if state in ("BODY_EFFECTIVE_DATE_MISMATCH", "DUPLICATE_ARTICLE_UNIT"):
                        diff["errors"].append({"date": x, "reason": state})
                        continue
                    if state == "unusable":
                        diff["errors"].append({"date": x, "reason": (res_.get("error_code") if res_.get("status") != "ok"
                                                                     else None) or "FULL_BODY_WITHOUT_ARTICLES"})
                        continue
                    diff["compared_dates"].append(x)
                    kind = article_diff_kind(base_text, later_art["text"] if later_art is not None else None)
                    if kind:
                        diff["changes_on"].append(x)
                        kinds.append({"date": x, "kind": kind})
                    else:
                        diff["unchanged_on"].append(x)
            diff["checked"] = (not diff["errors"] and not diff["not_compared"]
                               and len(diff["compared_dates"]) == len(own_later_dates))
            diff["article_changes_found"] = bool(diff["changes_on"])
            diff["change_kinds"] = kinds[:2] if slim else kinds
            if slim and len(kinds) > 2:
                omitted.append("partial_effect.effective_date_diff.change_kinds[2:]")
            diff["agreement_with_article_scan"] = None   # set by _finish_effective_date_diff
            if not slim:
                diff["rule"] = ("같은 MST의 이후 시행일 본문 전체(eflaw MST+efYd, JO 없이)에서 이 조문을 골라 비교(JO 조회는 "
                                "이후 시행일을 무시하고 앞 시행일 조문을 돌려주므로 쓰지 않음). 공백은 무시하고 개정 표시(<개정 …>)는 "
                                "비교에 포함(표시만 달라도 바뀐 것으로 봄). 조문이 생기거나 없어지거나 삭제되어도 바뀐 것으로 봄.")
            pe_["effective_date_diff"] = diff
            lbl = article_label(*wanted)
            if diff["changes_on"]:
                pe_["possible"] = True
                dates_ = ", ".join(diff["changes_on"])
                pe_["note"] = ((pe_["note"] + " ") if pe_["note"] else "") + (
                    f"같은 개정(MST {mst})의 시행일별 본문 비교: 이 조문은 {dates_}에 바뀝니다.")
                caveats.append(
                    f"{lbl}: 같은 개정(MST {mst})의 이후 시행일 본문과 비교하면 이 조문은 {dates_}에 바뀝니다"
                    f"(partial_effect.effective_date_diff, 단계 시행). 위 본문은 시행일 {eff} 기준 본문이며, "
                    "그 날짜부터는 다른 내용이 적용됩니다. 기준일 이후의 사실관계에 인용할 때는 해당 시행일 본문을 확인하세요.")
            if own_later_dates and not diff["checked"]:
                parts_ = []
                if diff["not_compared"]:
                    parts_.append("호출 상한으로 비교하지 않은 시행일 " + ", ".join(diff["not_compared"]))
                if diff["errors"]:
                    parts_.append("조회 실패 " + ", ".join(e_["date"] for e_ in diff["errors"]))
                caveats.append(
                    f"{lbl}: 같은 개정(MST {mst})의 이후 시행일 본문 비교를 마치지 못했습니다({'; '.join(parts_)}). "
                    "그 시행일에 이 조문이 바뀌는지는 확인되지 않았습니다(partial_effect.effective_date_diff.checked=false). "
                    "eflaw_service(mst, ef_yd)로 해당 시행일 본문 전체를 조회해 확인하세요(eflaw_josub의 조문 조회는 이후 "
                    "시행일을 무시할 수 있음).")

        def _finish_effective_date_diff() -> None:
            """After the 부칙 scan: how the diff and article_scan agree; a scan hit the diff did not see is
            reported, never cleared."""
            pe_ = out["partial_effect"]
            diff = pe_.get("effective_date_diff")
            if diff is None:
                return
            scan_ = pe_.get("article_scan")
            scan_found = bool(scan_ and scan_.get("article_staged_enforcement_found"))
            if scan_ is None:
                diff["agreement_with_article_scan"] = None
            elif diff["changes_on"]:
                diff["agreement_with_article_scan"] = "both_found" if scan_found else "diff_only"
            elif not diff["checked"]:
                diff["agreement_with_article_scan"] = "diff_incomplete"
            else:
                diff["agreement_with_article_scan"] = "scan_only" if scan_found else "neither"
            if scan_found and not diff["changes_on"] and diff["compared_dates"]:
                caveats.append(
                    f"{article_label(*wanted)}: 시행일별 본문 비교({', '.join(diff['compared_dates'])})에서는 이 조문이 "
                    "바뀌지 않았으나 부칙 정규식 검사(partial_effect.article_scan)는 이 조문을 이후 시행일과 연결했습니다. "
                    "두 결과를 모두 보고합니다(어느 쪽도 다른 쪽을 지우지 않음). 부칙 원문을 직접 확인하세요.")

        art = None
        if wanted:
            label = article_label(*wanted)
            full_first_keys.add((str(mst), str(eff)))
            try:
                art, failure = fetch(chosen)
            except ArticleNotFoundError as e:
                if not end:
                    # explain: is the article present in the neighbouring versions?
                    present = {}
                    for tag, nb in (("previous", sel["previous"]), ("next", nxt), ("announced_later", inv)):
                        if nb is None or tag in present:
                            continue
                        try:
                            nb_art, nb_fail = fetch(nb)
                            present[tag] = (nb_art is not None) if nb_fail is None else None  # failed fetch = unknown
                        except ArticleNotFoundError:
                            present[tag] = False
                        except Exception:
                            present[tag] = None
                    base_w = {"mst": mst, "effective_date": eff, "announced_date": version["announced_date"],
                              "present_in": sorted(k for k, v_ in present.items() if v_),
                              "unknown_in": sorted(k for k, v_ in present.items() if v_ is None)}
                    names = {"previous": "앞 버전", "next": "뒤 버전",
                             "announced_later": f"늦게 공포된 MST {inv['mst'] if inv else ''}"}
                    where = ", ".join(names[k] for k in base_w["present_in"])
                    # Rule: a stale snapshot lacks an article that the version promulgated after it (yet in force
                    # before it) already has, and that the next version has too. A newly created article carries no
                    # amendment tag, so tags cannot serve as evidence for a missing article.
                    if present.get("announced_later") and present.get("next"):
                        data_warnings.append({
                            "code": "SUSPECT_SNAPSHOT_ARTICLE_MISSING", **base_w,
                            "message": (f"{label}는 이 버전(MST {mst})에는 없지만 {where}에는 있고, 늦게 공포된 MST {inv['mst']}가 "
                                        "이미 이 조문을 갖고 있고 다음 버전에도 있습니다. 업스트림 본문이 중간 개정을 "
                                        "반영하지 못한 스냅샷일 수 있습니다(본문은 업스트림 그대로, 조문 없음으로 보고합니다)."),
                        })
                    elif (present.get("previous") and present.get("next")) or (
                            present.get("announced_later") and "next" in present and present["next"] is None):
                        data_warnings.append({
                            "code": "ARTICLE_MISSING_BUT_PRESENT_IN_NEIGHBOURS", "severity": "notice", **base_w,
                            "message": (f"{label}는 이 버전(MST {mst})에는 없지만 {where}에는 있습니다. 개정 표시로는 업스트림 "
                                        "누락인지 이 버전에서의 일시 삭제인지 판단할 수 없습니다(본문은 업스트림 그대로)."),
                        })
                    return create_error_response(
                        error_code=ErrorCode.ARTICLE_NOT_FOUND,
                        message=(f"{law_label} {label}: 기준일 {d}에 시행 중인 버전(MST {mst}, 시행일 {eff})에 "
                                 f"해당 조문이 없습니다. Article not found in the version in force on {d}."),
                        hints=["조문이 신설되기 전이거나 삭제된 시점일 수 있습니다. 다른 기준일로 다시 조회하거나 "
                               "law_amendment_summary로 개정 이력을 확인하세요.",
                               *(e.hints or [])],
                        as_of=d, version=version, law_name=law_label, article=label,
                        in_force_period=_in_force_period(eff, day_before(nxt["effective_date"]) if nxt else None),
                        valid_from=eff, valid_until=day_before(nxt["effective_date"]) if nxt else None,
                        data_warnings=data_warnings,
                    )
                art, failure = None, None
                out["article_status"] = ErrorCode.ARTICLE_NOT_FOUND
            if failure is not None:
                code = failure.get("error_code") or ErrorCode.UPSTREAM_ERROR
                return create_error_response(
                    error_code=code,
                    message=(f"{law_label} {label}: 기준일 {d}의 버전(MST {mst}, 시행일 {eff})은 확인했으나 "
                             f"본문 조회에 실패했습니다 ({code}). 조문이 없다는 뜻이 아닙니다. "
                             "Version resolved but its body could not be fetched."),
                    hints=["잠시 후 다시 시도하세요", "OC 승인 및 API 신청 여부(open.law.go.kr)를 확인하세요"],
                    success=False, as_of=d, version=version, law_name=law_label, article=label,
                    **({"upstream_status": failure["upstream_status"]}
                       if isinstance(failure.get("upstream_status"), int) else {}),
                )
            prob = body_problems.get((str(mst), str(eff))) if art is not None else None
            if prob:
                data_warnings.append({
                    "code": prob, "severity": "warning", "mst": mst, "effective_date": eff,
                    "message": {
                        "BODY_EFFECTIVE_DATE_MISMATCH": (f"MST {mst}의 시행일 {eff} 본문 전체의 기본정보 시행일자가 {eff}가 아니거나 "
                                                         "비어 있어 그 본문을 쓰지 않고 조문 조회(JO)로 대신했습니다."),
                        "DUPLICATE_ARTICLE_UNIT": (f"MST {mst}의 시행일 {eff} 본문 전체에 이 조문 번호의 조문단위가 둘 이상 있어 "
                                                   "그 본문을 쓰지 않고 조문 조회(JO)로 대신했습니다."),
                        "ARTICLE_MISSING_FROM_WHOLE_BODY": (f"MST {mst}의 시행일 {eff} 본문 전체에는 이 조문이 없으나 조문 조회(JO)에는 "
                                                            "있습니다. 업스트림 응답이 서로 다릅니다."),
                    }[prob] + " 같은 MST의 시행일별 본문 비교(effective_date_diff)는 하지 않았습니다. 관보·법제처 원문으로 확인하세요."})
            if art is not None and (str(mst), str(eff)) in unconfirmed_keys and not prob:
                data_warnings.append({
                    "code": "ARTICLE_UNIT_FROM_EARLIER_EFFECTIVE_DATE", "severity": "warning",
                    "mst": mst, "effective_date": eff, "upstream_article_effective_date": art.get("effective") or None,
                    "message": (f"MST {mst}의 시행일 {eff} 본문 전체를 읽지 못해 조문 조회(JO)로 대신했으나, 돌려받은 조문의 "
                                f"조문시행일자({art.get('effective') or '없음'})가 {eff}보다 앞섭니다. 이 MST는 시행일이 여럿이고 "
                                "JO 조회는 이후 시행일을 무시하고 앞 시행일의 조문을 줄 수 있어, 위 본문이 기준일의 본문이 아닐 수 "
                                "있습니다. eflaw_service(mst, ef_yd)로 본문 전체를 확인하세요.")})
            if art is not None:
                out["article"] = {
                    "label": art["article"], "title": art["title"], "text": art["text"],
                    "upstream_article_effective_date": art["effective"],
                    "upstream_changed_flag": art["changed"],
                    "in_force_period": {**out["in_force_period"],
                                        "upstream_article_effective_date": art["effective"] or None},
                }
                if inv is not None:
                    try:
                        p_art, p_fail = fetch(inv)
                    except ArticleNotFoundError:
                        p_art, p_fail = None, True
                    if p_fail is None and p_art is not None:
                        n_text = None
                        if nxt is not None and not same_text(art["text"], p_art["text"]):
                            try:
                                n_art, n_fail = fetch(nxt)
                                n_text = n_art["text"] if n_fail is None and n_art is not None else None
                            except ArticleNotFoundError:
                                n_text = None
                        kind = assess_snapshot(art["text"], p_art["text"], n_text)
                        if kind:
                            data_warnings.append(_snapshot_warning(kind, version, describe(inv)))
                        elif (not same_text(art["text"], p_art["text"])
                              and not (is_deleted_article(art["text"]) and is_deleted_article(p_art["text"]))
                              and (is_deleted_article(art["text"])
                                   or (art["title"] and p_art["title"] and art["title"] != p_art["title"]))):
                            # no amendment-tag evidence either way (e.g. a renumbering): report the difference only
                            data_warnings.append({
                                "code": "ARTICLE_DIFFERS_FROM_INVERTED_VERSION", "severity": "notice",
                                "mst": mst, "effective_date": eff, "announced_date": version["announced_date"],
                                "compared_with_mst": inv["mst"],
                                "message": (f"이 버전(MST {mst}, 공포 {version['announced_date']})은 먼저 시행되지만 더 늦게 공포된 "
                                            f"MST {inv['mst']}(시행 {inv['effective_date']})와 {label}의 제목 또는 삭제 여부가 "
                                            "다릅니다. 개정 표시로는 어느 쪽이 맞는지 판단할 수 없습니다(조문 재배열·삭제일 수 있음). "
                                            "관보·법제처 연혁으로 확인하세요.")})
                if is_deleted_article(art["text"]):
                    out["article"]["deleted"] = True
                    out["article_deleted"] = True
                else:
                    # article-level staged enforcement lives in 부칙 only (no separate eflaw row)
                    staged_checked, staged, settled = False, [], []
                    own_units, scan_complete, unresolved_scopes, scope_scan_failed = None, False, [], False
                    try:
                        full = full_body(mst, eff)   # already fetched for the article when usable (#91)
                        if full.get("status") == "ok" and body_problems.get((str(mst), str(eff))) \
                                == "BODY_EFFECTIVE_DATE_MISMATCH":
                            raise RuntimeError("whole body of another 시행일")   # never scan it (staged_checked=False)
                        if full.get("status") == "ok":
                            full_data = parse_law_payload(full.get("raw_content", ""), fmt)
                            own_units = bupchik_units(full_data)
                            own_key = (chosen["row"].get("공포일자", ""), chosen["row"].get("공포번호", ""))
                            staged_all = scan_bupchik(own_units, wanted[0], wanted[1], d, own=own_key)
                            staged = [m_ for m_ in staged_all if not m_.get("settled_unresolved")]
                            settled = [m_ for m_ in staged_all if m_.get("settled_unresolved")]
                            staged_checked = True
                            scan_complete = scan_is_complete(own_units, staged_all)
                            # 장/편/절/관·"관한 부분" scopes (issue #90): mapped to this article via the chosen
                            # version's 편/장 structure when reliable, else listed as unresolved_scopes.
                            # A failure here keeps the article hits above and only marks the scan incomplete.
                            try:
                                scope_hits, unresolved_scopes = scan_bupchik_scopes(
                                    own_units, wanted[0], wanted[1], d, own=own_key,
                                    structure=law_structure(full_data))
                                staged_all = staged_all + scope_hits
                                staged = [m_ for m_ in staged_all if not m_.get("settled_unresolved")]
                                settled = [m_ for m_ in staged_all if m_.get("settled_unresolved")]
                                scan_complete = scan_is_complete(own_units, staged_all, unresolved_scopes=unresolved_scopes)
                            except Exception:
                                scope_scan_failed, scan_complete = True, False
                    except Exception:  # the scan is best effort; never fail the lookup because of it
                        staged_checked = False
                    # #91: before the opt-in transitional lookup, so include_transitional never changes the
                    # diff's budget or caveat order (partial_effect is unaffected by it, as documented)
                    _effective_date_diff(art)
                    # opt-in, additive: 적용례·경과조치 of later amendments that name this article
                    # (never feeds partial_effect / in_force; computed after the scan above)
                    if include_transitional:
                        try:
                            if own_units is None:
                                raise RuntimeError("chosen version's 부칙 unavailable")
                            latest_c = cands[-1]
                            if latest_c["mst"] == mst:
                                later_units = []
                            else:
                                lfull = run_service(
                                    get_client=_get_client, target="eflaw", response_type=fmt,
                                    snake_params={"oc": resolved_oc, "target": "eflaw", "type": fmt,
                                                  "mst": latest_c["mst"], "ef_yd": latest_c["effective_date"]},
                                    sections="full")
                                if lfull.get("status") != "ok":
                                    raise RuntimeError("later 부칙 unavailable")
                                later_units = bupchik_units(parse_law_payload(lfull.get("raw_content", ""), fmt))
                            trans = transitional_provisions(
                                later_units, wanted[0], wanted[1], own_keys={unit_key(u_) for u_ in own_units})
                            numbering_doubt = any(
                                w_.get("code") in ("ARTICLE_MISSING_BUT_PRESENT_IN_NEIGHBOURS",
                                                   "ARTICLE_DIFFERS_FROM_INVERTED_VERSION") for w_ in data_warnings)
                            if numbering_doubt and trans:
                                out["transitional_provisions"] = []
                                out["transitional_total"] = len(trans)
                                out["transitional_truncated"] = True
                                caveats.append(
                                    f"{label}: 이후 개정 부칙에 이 조문을 언급한 규정이 {len(trans)}건 있으나, 조문 번호가 "
                                    "바뀌었을 가능성(data_warnings)이 있어 목록을 싣지 않았습니다. 해당 부칙 원문을 직접 확인하세요.")
                            else:
                                eff_by_key: dict = {}
                                for c_ in cands:
                                    k_ = (str(c_["row"].get("공포일자", "") or ""), str(_int(c_["row"].get("공포번호")) or ""))
                                    eff_by_key.setdefault(k_, set()).add(c_["effective_date"])
                                for it in trans:
                                    efs_ = sorted(eff_by_key.get((it["announced_date"], str(_int(it["announcement_no"]) or "")), ()))
                                    if efs_:
                                        it["amendment_effective_date"] = efs_[0]   # earliest of several
                                        it["amendment_effective_dates"] = efs_
                                        it["pending"] = any(e_ > today for e_ in efs_)
                                    else:
                                        it["pending"] = None   # amendment not found in the version list: unknown
                                cap = 3 if slim else 8
                                shown = trans[:cap]
                                out["transitional_provisions"] = shown
                                out["transitional_total"] = len(trans)
                                out["transitional_truncated"] = len(trans) > len(shown)
                                if len(trans) > len(shown):
                                    omitted.append(f"transitional_provisions[{cap}:] ({len(trans) - len(shown)}건)")
                                    caveats.append(
                                        f"{label}: 적용례·경과조치가 {len(trans)}건이며 최신순 {len(shown)}건만 "
                                        f"실었습니다(transitional_total={len(trans)}).")
                                if trans:
                                    caveats.append(
                                        f"{label}: 기준일({d}) 이후 개정의 부칙에 이 조문을 언급한 적용례·경과조치가 "
                                        f"{len(trans)}건 있습니다(transitional_provisions, 원문 발췌, 최신순). 이후 부칙은 개정 후 "
                                        "조문 번호를 쓰므로 전부개정·조문 이동이 있었다면 같은 조문인지 확인하세요. "
                                        "기준일 당시 적용 여부는 각 부칙 원문으로 확인하세요.")
                                    sec_ = [(i_["bupchik"], i_["section"]) for i_ in shown]
                                    if len(set(sec_)) < len(sec_):
                                        caveats.append("transitional_provisions의 일부 항목은 같은 부칙 조(여러 항)에서 나왔습니다. "
                                                       "같은 section의 항목은 함께 읽으세요.")
                        except Exception:  # best effort, additive only
                            out["transitional_provisions"] = None
                            caveats.append("이후 개정의 부칙을 조회하지 못해 적용례·경과조치(transitional_provisions)를 확인하지 못했습니다.")
                    pe = out["partial_effect"]
                    if slim and len(staged) > 2:
                        omitted.append("partial_effect.article_scan.matches[2:]")
                    if slim and len(unresolved_scopes) > 2:
                        omitted.append("partial_effect.article_scan.unresolved_scopes[2:]")
                    pe["article_scan"] = {
                        "checked": staged_checked,
                        "article_staged_enforcement_found": bool(staged),
                        "scan_complete": scan_complete,
                        "matches": staged[:2] if slim else staged,
                        "unresolved_scopes": unresolved_scopes[:2] if slim else unresolved_scopes,
                    }
                    if scope_scan_failed:
                        caveats.append(f"{label}: 부칙의 장·편·절·관·'관한 부분' 범위 검사에 실패해 조문별 단계적 시행 검사가 "
                                       "완전하지 않습니다(partial_effect.article_scan.scan_complete=false).")
                    if unresolved_scopes:
                        n_scopes = f"{len(unresolved_scopes)}건" + (" 이상" if len(unresolved_scopes) >= 10 else "")
                        caveats.append(
                            f"{label}: 부칙에 장·편·절·관 또는 '~에 관한 부분' 등 조 번호가 아닌 범위로 기준일({d}) 이후 시행일을 "
                            f"정한 규정이 {n_scopes} 있으나 이 조문에 해당하는지 판단하지 못했습니다"
                            "(partial_effect.article_scan.unresolved_scopes, scan_complete=false). 부칙 원문과 해당 장·편의 조문 범위를 "
                            "직접 확인하세요.")
                    if not staged_checked:
                        caveats.append("부칙 전문을 조회하지 못해 조문별 단계적 시행 여부를 확인하지 못했습니다.")
                    if settled:
                        # an older amendment's "대통령령으로 정하는 날": a later revision has taken effect since,
                        # so it is treated as settled and does not change in_force
                        pe["earlier_amendment_unresolved_dates"] = [
                            {"bupchik": m_["bupchik"], "phrases": m_["settled_unresolved"], "text": m_["text"][:300]}
                            for m_ in settled]
                        caveats.append(
                            f"{label}: 이전 개정의 부칙[{settled[0]['bupchik']}]에 시행일을 계산할 수 없는 방식으로 정한 규정"
                            f"({', '.join(settled[0]['settled_unresolved'])})이 있으나, 그 뒤 개정이 이미 시행되어 이 조회의 "
                            "in_force 판단에는 쓰지 않았습니다.")
                    unresolved_hits = [m_ for m_ in staged if m_.get("unresolved")]
                    if unresolved_hits:
                        # the 부칙 ties this article to a date that cannot be computed from the text
                        # (대통령령으로 정하는 날, 시행일 기준 상대일 ...): not known to be in force on D
                        out["in_force"] = None
                        out["reason"] = "ARTICLE_STAGED_DATE_UNRESOLVED"
                        pe["unresolved"] = [{"bupchik": m_["bupchik"], "phrases": m_["unresolved"], "text": m_["text"][:400]}
                                            for m_ in unresolved_hits]
                        caveats.append(
                            f"{label}: 부칙이 이 조문의 시행일을 계산할 수 없는 방식으로 정하고 있어({', '.join(unresolved_hits[0]['unresolved'])}) "
                            f"기준일 {d}에 이 조문이 시행 중이었는지 확인할 수 없습니다(in_force=null). 부칙 원문 "
                            f"[{unresolved_hits[0]['bupchik']}]: " + unresolved_hits[0]["text"][:400].replace("\n", " "))
                    if staged:
                        pe["possible"] = True
                        later_dates = sorted({x for m_ in staged for x in m_["later_dates"]})
                        pe["note"] = ((pe["note"] + " ") if pe["note"] else "") + (
                            ("부칙에 이 조문의 시행일이 기준일 이후로 정해진 규정이 있습니다: " + ", ".join(later_dates))
                            if later_dates else "부칙에 이 조문의 시행일이 계산할 수 없는 방식으로 정해져 있습니다.")
                        dated = [m_ for m_ in staged if m_["later_dates"]]
                        if dated:
                            caveats.append(
                                f"{label}: 부칙에 기준일({d}) 이후 시행일이 적힌 규정이 있어 이 본문이 기준일에 전부 "
                                f"적용되었다고 단정할 수 없습니다. 부칙 원문 [{dated[0]['bupchik']}]: "
                                + dated[0]["text"][:400].replace("\n", " ")
                                + (f" (시행일은 공포일 {dated[0]['announced_date']} 기준 계산: "
                                   + ", ".join(dated[0]["computed_from_announcement"]) + ")"
                                   if dated[0].get("computed_from_announcement") else "")
                            )
            if (art is not None or out.get("article_status") == ErrorCode.ARTICLE_NOT_FOUND) \
                    and "effective_date_diff" not in out["partial_effect"]:
                _effective_date_diff(art)   # deleted placeholder, or the article absent (period mode)
            _finish_effective_date_diff()
            if is_current:
                comparison["differs_from_current"] = False
            elif cur_c is None:
                comparison["differs_from_current"] = True if cur["outcome"] == "repealed" else None
                comparison["note"] = ("현재 시행 중인 버전이 없습니다(폐지)." if cur["outcome"] == "repealed" else
                                      "업스트림에 현행 버전이 없어(한시법 종료 등) 현재본과 비교할 수 없습니다.")
            else:
                try:
                    cur_art, cur_fail = fetch(cur_c)
                except ArticleNotFoundError:
                    comparison["differs_from_current"] = art is not None
                    comparison["note"] = f"현재 버전(MST {cur_c['mst']})에는 이 조문이 없습니다."
                else:
                    if cur_fail is not None:
                        comparison["differs_from_current"] = None
                        comparison["note"] = (f"현재 버전 본문 조회 실패({cur_fail.get('error_code')}): "
                                              "비교하지 못했습니다.")
                    elif art is None:
                        comparison["differs_from_current"] = True
                    else:
                        same = re.sub(r"\s+", "", cur_art["text"]) == re.sub(r"\s+", "", art["text"])
                        comparison["differs_from_current"] = not same
                        if not slim and not same:
                            comparison["current_article_text"] = cur_art["text"]
                        elif slim and not same:
                            omitted.append("comparison.current_article_text")
            what = f"{law_label} {art['article'] if art else label}"
        else:
            comparison["differs_from_current"] = None
            comparison["note"] = "조문을 지정하지 않아 법령 헤더만 반환했습니다(조문 비교 없음)."
            what = law_label
        out["comparison"] = comparison
        if end:
            out["period"] = period_block(chosen)
        name_then = version.get("law_name") or law_label
        if _sq(name_then) != _sq(law_label):  # renamed law: show the name as of that version and the current one
            what = what.replace(law_label, f"{name_then}(현행 명칭: {law_label})", 1)
        pe_found = bool(out["partial_effect"].get("article_scan", {}).get("article_staged_enforcement_found")) \
            and out.get("reason") != "ARTICLE_STAGED_DATE_UNRESOLVED"
        absent = wanted is not None and art is None
        stmt = (f"기준일 {d}, {what}: 시행 중인 버전은 MST {mst} "
                f"(시행일 {eff}, 공포일 {version['announced_date']}, 공포번호 {version['announcement_no']}, "
                f"{version['revision_type']})입니다.")
        if absent:
            stmt += f" 이 버전에는 해당 조문({label})이 없습니다(ARTICLE_NOT_FOUND)."
        if out.get("article_deleted"):
            stmt += " 이 조문은 이 시점에 삭제된 상태(삭제 조문)입니다."
        if pe_found:
            stmt += (" 다만 부칙에 이 조문의 시행일이 기준일 이후로 정해진 규정이 있어 조문 전체가 기준일에 적용되었다고 "
                     "단정할 수 없습니다(partial_effect.article_scan 참조).")
        ed_diff = out["partial_effect"].get("effective_date_diff") if out.get("partial_effect") else None
        if ed_diff and ed_diff.get("changes_on"):
            stmt += (f" 같은 개정의 이후 시행일 본문과 비교하면 이 조문은 {', '.join(ed_diff['changes_on'])}에 바뀝니다"
                     "(단계 시행, partial_effect.effective_date_diff). 위 본문은 그 전까지의 내용입니다.")
        elif ed_diff and ed_diff.get("later_dates") and not ed_diff.get("checked"):
            stmt += (" 같은 개정의 이후 시행일에 이 조문이 바뀌는지 모두 확인하지 못했습니다"
                     "(partial_effect.effective_date_diff.checked=false).")
        if out.get("reason") == "ARTICLE_STAGED_DATE_UNRESOLVED":
            stmt += (" 부칙이 이 조문의 시행일을 계산할 수 없는 방식(대통령령으로 정하는 날 등)으로 정하고 있어 "
                     "기준일에 시행 중이었는지 확인할 수 없습니다(in_force=null, ARTICLE_STAGED_DATE_UNRESOLVED).")
        if (out["partial_effect"].get("article_scan") or {}).get("unresolved_scopes"):
            stmt += (" 부칙에 조 번호가 아닌 범위(장·편·'관한 부분' 등)로 기준일 이후 시행일을 정한 규정이 있어 이 조문이 "
                     "기준일에 시행 중이었다고 단정할 수 없습니다(partial_effect.article_scan.unresolved_scopes).")
        stmt += (f" 이 버전은 {out['valid_until']}까지 유효합니다." if out["valid_until"] else " 이후 시행 예정 개정은 없습니다.")
        if later_other:
            stmt += " 이후 개정이 있습니다."
        if data_warnings:
            stmt += f" 데이터 경고 {len(data_warnings)}건(data_warnings): 업스트림 본문이 의심스러우니 인용 전에 확인하세요."
        if scheduled:
            stmt += " 시행예정 버전이 있습니다."
        if end and "period" in out:
            per = out["period"]
            parts = []
            for e in per["revisions"]:
                v = e["version"]
                if wanted:
                    st = ("조문 없음" if e.get("article_status") == ErrorCode.ARTICLE_NOT_FOUND else
                          "조회 실패" if e.get("article_status") else
                          "폐지" if e.get("repealed") else "있음")
                    parts.append(f"MST {v['mst']}(시행 {v['effective_date']}): {st}")
                else:
                    parts.append(f"MST {v['mst']}(시행 {v['effective_date']})")
            stmt += (f" 기간 {d}~{end} 동안 시행된 개정본 {per.get('total_revisions_in_period', per['revision_count'])}개"
                     + (f"(이번 호출에서 {per['revision_count']}개 반환, 나머지 {per['remaining_revisions']}개는 "
                        f"period_after={per['next_cursor']}로 이어서 조회)" if per.get("truncated") else
                        f"(period_after 이후 {per['revision_count']}개)" if per.get("continued_after") else "")
                     + (": " + "; ".join(parts) + "." if parts else "."))
        out["statement"] = stmt
        if slim and omitted:
            out["truncated_fields"] = sorted(set(omitted))
        out["caveats"] = caveats
        return out

    # ==================== PHASE 11: HISTORY, COMPARISON, APPENDIX, DICTIONARY ====================

    def _run_list(target: str, snake_params: dict, response_type: str, display: int, *, query: str = "") -> dict:
        """run_search without ranking or alias resolution (``query`` is only passed for law-name lists)."""
        return run_search(
            get_client=_get_client, target=target, query=query,
            snake_params=snake_params, response_type=response_type, display=display,
        )

    def _guard_past_last_page(response: dict, page: int, first_page) -> dict:
        """lsJoHstInf / lsHstInf / delHst answer a page past the end with totalCnt 0, which
        add_no_results_guidance would report as "no results". Re-ask for page 1 to tell them apart."""
        if page <= 1 or response.get("status") != "ok" or total_count(response) != 0:
            return response
        first = first_page()
        total = total_count(first)
        if first.get("status") != "ok" or not total:
            return response
        response.pop("message", None)
        response["warning"] = "page_out_of_range"
        response["hints"] = [
            f"page={page}는 마지막 페이지를 넘었습니다 (전체 {total}건). 더 낮은 page를 사용하세요",
            NO_MORE_RESULTS_HINT,
        ]
        if isinstance(response.get("ranked_data"), dict):
            response["ranked_data"]["totalCnt"] = str(total)
        return response

    # ==================== TOOL 56: oldAndNew_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def oldAndNew_search(
        query: Optional[str] = None,
        display: int = 20,
        page: int = 1,
        sort: Optional[str] = None,
        ef_yd: Optional[str] = None,
        anc_yd: Optional[str] = None,
        date: Optional[Union[str, int]] = None,
        nb: Optional[Union[str, int]] = None,
        anc_no: Optional[str] = None,
        rr_cls_cd: Optional[Union[str, int]] = None,
        org: Optional[str] = None,
        knd: Optional[Union[str, int]] = None,
        gana: Optional[str] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Search laws that have an old/new comparison table (신구법 대비 목록 조회).

        Each row is one law revision; its 신구법일련번호 is the MST to pass to
        oldAndNew_service (신구법ID is the 법령ID). `query` is a substring match on
        the law name: "민법" also returns "난민법", so compare 신구법명 yourself.

        Args:
            query: Law name keyword (optional; omit to list everything)
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            sort: lasc/ldes (law name), dasc/ddes (공포일자), nasc/ndes (공포번호), efasc/efdes (시행일자)
            ef_yd: 시행일자 range YYYYMMDD~YYYYMMDD
            anc_yd: 공포일자 range YYYYMMDD~YYYYMMDD
            date: 공포일자 YYYYMMDD
            nb: 공포번호
            anc_no: 공포번호 or range (10000~20000)
            rr_cls_cd: 제개정 종류 코드 (300201 제정, 300202 일부개정, 300203 전부개정, 300204 폐지,
                300205 폐지제정, 300206 일괄개정, 300207 일괄폐지, 300208 기타, 300209 타법개정, 300210 타법폐지)
            org: 소관부처코드
            knd: 법령종류 code (A0001 헌법, A0002 법률, A0007 대통령령, A0009 총리령, A0011 부령 ...); other shapes are rejected
            gana: Dictionary-order initial code: ga, na, da, ra, ma, ba, sa, ah, ja, cha, ka, ta, pa, ha, etc (ㅇ is `ah`)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.oldAndNew (always a list; zero rows is a normal `ok` with
            warning "no_results"), or a structured error. Bad dates or codes are
            VALIDATION_ERROR (the upstream would answer them with 0 results).

        Examples:
            >>> oldAndNew_search(query="가사소송법")
            >>> oldAndNew_search(ef_yd="20260101~20261231", rr_cls_cd="300203")
        """
        type = validate_list_type(type, tool="oldAndNew_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        filters = validate_law_list_filters(
            sort=sort, ef_yd=ef_yd, anc_yd=anc_yd, date=date, nb=nb, anc_no=anc_no,
            rr_cls_cd=rr_cls_cd, org=org, knd=knd, gana=gana,
        )
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "oldAndNew", "type": type,
            "display": display, "page": page, **filters,
        }
        q = (query or "").strip()
        if q:
            snake_params["query"] = q
        response = _run_list("oldAndNew", snake_params, type, display, query=q)
        return guards.add_warnings(normalize_ranked_rows(response, "oldAndNew"), capped)

    OLDNEW_CAUTION = ("신구법 대비표는 법제처가 편집한 자료로 실제 법령 조문과 다를 수 있습니다(예: 구조문의 오기, 구 개정본 시행일 차이). "
                      "인용 전에 eflaw_service / law_as_of로 조문을 확인하세요.")

    def _cut_oldnew_pairs(response: dict, root_key: str, root: dict) -> dict:
        """Under SLIM_RESPONSE cut 구조문목록 and 신조문목록 to the SAME row count, so the guard
        never leaves one column longer than the other (rows are numbered `no` in both)."""
        cols = {k: as_list((root.get(k) or {}).get("조문")) for k in ("구조문목록", "신조문목록")}
        total = max(len(v) for v in cols.values())

        def build(n: int) -> dict:
            cut = dict(root)
            for k, rows in cols.items():
                cut[k] = {"조문": rows[:n]}
            out = dict(response)
            out["raw_content"] = json.dumps({root_key: cut}, ensure_ascii=False)
            return out

        lo, hi = 1, total
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _json_size(build(mid)) <= SLIM_MAX_BYTES - 2500:
                lo = mid
            else:
                hi = mid - 1
        out = build(lo)
        return mark_slim_cut(out, f"구조문목록·신조문목록을 각각 앞 {lo}건만 표시(전체 {total}건; 두 목록은 같은 건수로 잘랐습니다). "
                                  "전체는 SLIM_RESPONSE 해제 환경에서 받을 수 있습니다")

    # ==================== TOOL 57: oldAndNew_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def oldAndNew_service(
        id: Optional[Union[str, int]] = None,
        mst: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Old/new article comparison of one law revision (신구법 대비 본문 조회).

        Shows the articles of a revision (신조문목록) next to the articles they
        replaced (구조문목록), plus the base info of both revisions. The upstream
        offers no article selector; a body is typically 2-10 KB.

        An unknown id/mst, and a revision that has no comparison table, both give
        NOT_FOUND: the upstream does not tell them apart.

        ⚠️ The table is an upstream-edited product, not the statute text: it can differ
        from the statute (measured: 민법 제379조, mst 284415, the raw DRF 구조문 reads
        "연 5분" while the old revision, MST 265307, reads "연 5푼"), and the old
        revision's 시행일 can differ from law_as_of. Verify any citation with
        eflaw_service / law_as_of before relying on it. The response repeats this in `caution`.

        Args:
            id: 법령ID (either id or mst is required). Without mst the upstream picks
                the revision itself (observed: the current one); use mst for a given revision.
            mst: 법령일련번호 = 신구법일련번호 from oldAndNew_search
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            raw_content plus `versions` (old/new law_id, mst, 시행일자, 공포일자) from the
            JSON body, or a structured error.

        Examples:
            >>> oldAndNew_service(mst="284415")   # 민법
            >>> oldAndNew_service(id="001206")    # 가사소송법
        """
        (id, mst) = stringify_id(id, mst)
        id = validate_digits(id, "id")
        mst = validate_digits(mst, "mst")
        if not id and not mst:
            raise ValueError("Either 'id' or 'mst' parameter is required")
        type = validate_list_type(type, tool="oldAndNew_service")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "oldAndNew", "type": type}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        response = run_service(get_client=_get_client, target="oldAndNew",
                               snake_params=snake_params, response_type=type)
        if response.get("status") != "ok" or type != "JSON":
            return response
        root_key, root = parse_json_root(response.get("raw_content", ""))
        if root is None:
            return response
        if oldnew_has_none(root):
            return create_error_response(
                ErrorCode.NOT_FOUND, "이 법령(개정본)에는 신구법 대비표가 없습니다.",
                hints=["신구법 목록(oldAndNew_search)에 나온 신구법일련번호(MST)를 사용하세요"],
                request_id=response.get("request_id"),
            )
        response = dict(response)
        versions = oldnew_versions(root)
        response["versions"] = versions
        response["caution"] = OLDNEW_CAUTION
        new = versions.get("new", {})
        if mst and new.get("mst") not in ("", None, mst):
            response["warning"] = (f"요청한 MST {mst}와 응답의 신조문 법령일련번호 "
                                   f"{new['mst']}가 다릅니다. versions를 확인하세요")
        elif id and new.get("law_id") and new["law_id"].lstrip("0") != id.lstrip("0"):
            response["warning"] = (f"요청한 법령ID {id}와 응답의 신조문 법령ID {new['law_id']}({new.get('law_name', '')})가 "
                                   "다릅니다. id와 mst가 같은 법령인지 확인하세요")
        if slim_enabled() and _json_size(response) > SLIM_MAX_BYTES - 1500:
            response = _cut_oldnew_pairs(response, root_key, root)
        return response

    # ==================== TOOL 58: lsJoHstInf_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lsJoHstInf_search(
        reg_dt: Optional[Union[str, int]] = None,
        from_reg_dt: Optional[Union[str, int]] = None,
        to_reg_dt: Optional[Union[str, int]] = None,
        id: Optional[Union[str, int]] = None,
        jo: Optional[Union[str, int]] = None,
        org: Optional[str] = None,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Laws whose articles were amended on a date or in a period (일자별 조문 개정 이력 목록 조회).

        One row per law revision, with the changed articles in `조문정보.jo[]`
        (조문번호 6 digits, 변경사유, 조문개정일, 조문시행일, links). For the change history
        of ONE article across all revisions use `chain_amendment_track` /
        `article_amendment_diff` (they call the per-article half of this target).

        A date is required: without reg_dt or from_reg_dt/to_reg_dt the upstream
        answers 0 rows, which would read as "no amendments". `totalCnt` counts laws,
        not articles. `jo` filters only the 조문정보 content: revisions where that article
        did not change are still listed, with an empty `조문정보.jo`.

        Args:
            reg_dt: 조문 개정일 YYYYMMDD (exclusive with from_reg_dt/to_reg_dt)
            from_reg_dt: Period start YYYYMMDD (alone: from that day on)
            to_reg_dt: Period end YYYYMMDD
            id: 법령ID filter (e.g., "001706" 민법)
            jo: Article filter (35, "35의5", "제35조의5"; the 6-digit code "003505" is also accepted)
            org: 소관부처코드
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML" (HTML is not supported)
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.law (always a list; 조문정보.jo always a list) or a structured error.

        Examples:
            >>> lsJoHstInf_search(id="001706", from_reg_dt="20200101", to_reg_dt="20261231")
            >>> lsJoHstInf_search(reg_dt="20250401", org="1352000")
        """
        type = validate_list_type(type, ("JSON", "XML"), "lsJoHstInf_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        reg_dt = validate_yyyymmdd(reg_dt, "reg_dt") if reg_dt not in (None, "") else None
        from_reg_dt = validate_yyyymmdd(from_reg_dt, "from_reg_dt") if from_reg_dt not in (None, "") else None
        to_reg_dt = validate_yyyymmdd(to_reg_dt, "to_reg_dt") if to_reg_dt not in (None, "") else None
        if not (reg_dt or from_reg_dt or to_reg_dt):
            raise ToolValidationError(
                "reg_dt or from_reg_dt/to_reg_dt is required",
                hints=["날짜 없이 호출하면 업스트림이 0건을 응답해 '개정 없음'으로 오해될 수 있어 막았습니다"],
            )
        if reg_dt and (from_reg_dt or to_reg_dt):
            raise ToolValidationError("Use either reg_dt or from_reg_dt/to_reg_dt, not both")
        if from_reg_dt and to_reg_dt and from_reg_dt > to_reg_dt:
            raise ToolValidationError(f"from_reg_dt must be <= to_reg_dt, got: {from_reg_dt} > {to_reg_dt}")
        (id, jo) = stringify_id(id, jo)
        id = validate_digits(id, "id")
        jo = _normalize_jo_arg(jo)
        org = validate_org(org)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lsJoHstInf", "type": type,
            "display": display, "page": page,
        }
        for key, value in (("reg_dt", reg_dt), ("from_reg_dt", from_reg_dt), ("to_reg_dt", to_reg_dt),
                           ("id", id), ("jo", jo), ("org", org)):
            if value: snake_params[key] = value
        response = _run_list("lsJoHstInf", snake_params, type, display)
        response = _guard_past_last_page(
            response, page, lambda: _run_list("lsJoHstInf", {**snake_params, "page": 1}, type, display))
        if type == "JSON":
            normalize_ranked_rows(response, "law")
            normalize_jo_info(response)
        if jo and response.get("status") == "ok":
            response["note"] = ("jo는 조문정보만 걸러냅니다: 해당 조문이 바뀌지 않은 개정본도 조문정보.jo가 빈 채로 "
                                "목록에 나옵니다. jo가 비어 있지 않은 행만 그 조문의 개정입니다.")
        return guards.add_warnings(response, capped)

    # ==================== TOOL 59: lsHstInf_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lsHstInf_search(
        reg_dt: Union[str, int],
        org: Optional[str] = None,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Laws whose data changed on a given day (법령 변경이력 목록 조회).

        Lists every law revision that law.go.kr registered or changed on `reg_dt`
        (법령 변경일). The change day is not 공포일자 or 시행일자: a revision can be
        registered before it is promulgated, so compare those columns yourself.
        Rows carry 법령ID, 법령일련번호 (MST), 현행연혁코드 (현행/연혁/시행예정),
        제개정구분명 and the dates. For what changed inside a law use
        lsJoHstInf_search, oldAndNew_service or law_amendment_summary.

        Args:
            reg_dt: Change day YYYYMMDD (required; the upstream answers 0 rows without it)
            org: 소관부처코드
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.law (always a list; zero rows is `ok` with warning "no_results")
            or a structured error. A page past the last one is reported as
            warning "page_out_of_range" (the upstream says totalCnt 0 there).

        Examples:
            >>> lsHstInf_search(reg_dt="20260317", display=50)
        """
        type = validate_list_type(type, tool="lsHstInf_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        reg_dt = validate_yyyymmdd(reg_dt, "reg_dt")
        org = validate_org(org)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lsHstInf", "type": type,
            "reg_dt": reg_dt, "display": display, "page": page,
        }
        if org: snake_params["org"] = org
        response = _run_list("lsHstInf", snake_params, type, display)
        response = _guard_past_last_page(
            response, page, lambda: _run_list("lsHstInf", {**snake_params, "page": 1}, type, display))
        return guards.add_warnings(normalize_ranked_rows(response, "law"), capped)

    # ==================== TOOL 60: delHst_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def delHst_search(
        knd: Optional[Union[str, int]] = None,
        del_dt: Optional[Union[str, int]] = None,
        frm_dt: Optional[Union[str, int]] = None,
        to_dt: Optional[Union[str, int]] = None,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Log of data law.go.kr deleted (삭제 데이터 목록 조회).

        Each row is a deleted record: 일련번호 (the serial it had, e.g. an MST for
        법령), 구분명 (법령/행정규칙/자치법규/학칙공단) and 삭제일자. Use it to check
        whether a serial number you hold was removed; it carries no names or text.

        Args:
            knd: Data kind - 1 법령, 2 행정규칙, 3 자치법규, 13 학칙공단 (omit for all)
            del_dt: Deletion day YYYYMMDD (exclusive with frm_dt/to_dt)
            frm_dt: Range start YYYYMMDD (frm_dt and to_dt go together)
            to_dt: Range end YYYYMMDD
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default) or "XML" (HTML is not supported)
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.law (always a list; unfiltered it is about 14,000 rows, so page it)
            or a structured error. A page past the last one is reported as
            warning "page_out_of_range" (the upstream says totalCnt 0 there).

        Examples:
            >>> delHst_search(knd=1, frm_dt="20250101", to_dt="20251231")
        """
        type = validate_list_type(type, ("JSON", "XML"), "delHst_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        knd = validate_choice(knd, "knd", DEL_HST_KINDS)
        del_dt = validate_yyyymmdd(del_dt, "del_dt") if del_dt not in (None, "") else None
        frm_dt = validate_yyyymmdd(frm_dt, "frm_dt") if frm_dt not in (None, "") else None
        to_dt = validate_yyyymmdd(to_dt, "to_dt") if to_dt not in (None, "") else None
        if bool(frm_dt) != bool(to_dt):
            raise ToolValidationError("frm_dt and to_dt must be given together")
        if del_dt and frm_dt:
            raise ToolValidationError("Use either del_dt or frm_dt/to_dt, not both")
        if frm_dt and frm_dt > to_dt:
            raise ToolValidationError(f"frm_dt must be <= to_dt, got: {frm_dt} > {to_dt}")
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "delHst", "type": type,
            "display": display, "page": page,
        }
        for key, value in (("knd", knd), ("del_dt", del_dt), ("frm_dt", frm_dt), ("to_dt", to_dt)):
            if value: snake_params[key] = value
        response = _run_list("delHst", snake_params, type, display)
        response = _guard_past_last_page(
            response, page, lambda: _run_list("delHst", {**snake_params, "page": 1}, type, display))
        if isinstance(response.get("ranked_data"), dict):
            response["ranked_data"]["page"] = str(page)           # upstream says "0" for an empty page
        return guards.add_warnings(normalize_ranked_rows(response, "law"), capped)

    # ==================== TOOL 61: lsAbrv_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lsAbrv_search(
        query: Optional[str] = None,
        std_dt: Optional[Union[str, int]] = None,
        end_dt: Optional[Union[str, int]] = None,
        display: int = 20,
        page: int = 1,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Law-name abbreviations (법률명 약칭 조회): 약칭 <-> 정식 법령명.

        The upstream has no query, display or page: it always returns every
        abbreviation (about 2,700 rows, 2.3 MB). This tool fetches that list (cached
        once, unfiltered), applies the 등록일 range (std_dt/end_dt, inclusive), filters by
        `query` and pages it itself. `query` matches 법령명한글 or
        법령약칭명 (spaces and case ignored). Rows include 현행, 연혁 and 시행예정
        revisions, so one 법령ID can appear several times; 법령약칭명 is empty for laws
        without an abbreviation. To resolve an abbreviation to a law use this, then
        eflaw_search / law_search with the 법령명한글.

        The output is always JSON parsed into ranked_data (no `type` argument).

        Args:
            query: Part of the full name or of the abbreviation (omit for all)
            std_dt: 등록일 range start YYYYMMDD
            end_dt: 등록일 range end YYYYMMDD
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            oc: Optional OC override (defaults to env var)
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.law (list), ranked_data.totalCnt (after filtering) and
            ranked_data.upstream_totalCnt (before), or a structured error.

        Examples:
            >>> lsAbrv_search(query="가족관계등록법")
            >>> lsAbrv_search(std_dt="20260101", end_dt="20261231", display=100)
        """
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        std_dt = validate_yyyymmdd(std_dt, "std_dt") if std_dt not in (None, "") else None
        end_dt = validate_yyyymmdd(end_dt, "end_dt") if end_dt not in (None, "") else None
        if std_dt and end_dt and std_dt > end_dt:
            raise ToolValidationError(f"std_dt must be <= end_dt, got: {std_dt} > {end_dt}")
        resolved_oc = resolve_oc(override_oc=oc)
        # One unfiltered list under one fixed cache key (the 등록일 range is applied below):
        # a key per date pair would put a ~2.3 MB list in the cache for every pair asked.
        upstream = map_params_to_upstream({"oc": resolved_oc, "target": "lsAbrv", "type": "JSON"})
        cache = get_cache()
        resp = cache.get("lsAbrv", upstream)
        cached = resp is not None
        if resp is None:
            resp = _get_client().get("/DRF/lawSearch.do", dict(upstream), "JSON")
        if resp.get("status") != "ok":
            return resp
        _, root = parse_json_root(resp.get("raw_content", ""))
        rows = as_list(root.get("law")) if root is not None else []
        try:
            declared = int(str(root.get("totalCnt")).strip()) if root is not None else None
        except ValueError:
            declared = None
        if root is None or not rows:
            # an unparsable or empty list is never served or cached
            return create_error_response(
                ErrorCode.UPSTREAM_ERROR,
                "lsAbrv 응답이 불완전합니다 (JSON 해석 실패 또는 빈 목록)",
                hints=["잠시 후 다시 시도하세요. 불완전한 응답은 캐시하지 않습니다"],
                request_id=resp.get("request_id"), declared_total=declared, rows=len(rows),
            )
        mismatch = declared != len(rows)
        if not cached and not mismatch:
            cache.put("lsAbrv", upstream, resp)       # a list that disagrees with its own count is served, not cached
        in_range = [r for r in rows
                    if (not std_dt or str(r.get("등록일", "")) >= std_dt) and (not end_dt or str(r.get("등록일", "")) <= end_dt)]
        matched = filter_abbreviations(in_range, query)
        start = (page - 1) * display
        page_rows = [{"rank": str(start + i + 1), **{k: v for k, v in r.items() if k != "id"}}
                     for i, r in enumerate(matched[start:start + display])]
        response = {
            "status": "ok",
            "request_id": str(uuid.uuid4()),                  # per call; the cached fetch has its own id
            "upstream_type": "JSON",
            "ranked_data": {
                "target": "lsAbrv",
                "키워드": (query or "").strip(),
                "totalCnt": str(len(matched)),
                "upstream_totalCnt": str(len(rows)),
                "page": str(page),
                "numOfRows": str(len(page_rows)),
                "law": page_rows,
            },
        }
        add_no_results_guidance(response)
        add_no_more_results_hint(response, page, display)
        warnings = [response["warning"]] if response.get("warning") else []
        if matched and start >= len(matched):
            warnings.append("page_out_of_range")
        if mismatch:
            warnings.append(f"upstream_total_mismatch: upstream totalCnt {declared if declared is not None else '(missing or not a number)'} "
                            f"but {len(rows)} rows returned; the list may be incomplete (not cached)")
        if warnings:
            response["warning"] = " / ".join(warnings)
        return guards.add_warnings(response, capped)

    # ==================== TOOL 62: licbyl_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def licbyl_search(
        query: Optional[str] = None,
        search: Optional[Union[str, int]] = None,
        display: int = 20,
        page: int = 1,
        sort: Optional[str] = None,
        org: Optional[str] = None,
        mul_org: Optional[str] = None,
        knd: Optional[Union[str, int]] = None,
        gana: Optional[str] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        List 별표 / 서식 attached to laws (법령 별표ㆍ서식 목록 조회).

        Returns metadata and LINKS only, never the content of a 별표 or 서식: each
        row has 별표명, 별표번호, 별표종류, 관련법령명/ID/일련번호 (MST) and
        `별표서식파일링크` (the file, usually HWP) / `별표서식PDF파일링크` (PDF) /
        `별표법령상세링크` (detail page). The links are relative to https://www.law.go.kr
        and point to downloadable files or pages; this server does not fetch them, so
        tell the user the link rather than quoting what is "in" the appendix. (Statute
        text itself is in law_service / eflaw_service.)

        Args:
            query: Keyword (default "*" = all)
            search: What query matches - 1 별표/서식 name (default), 2 related law name, 3 appendix text
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            sort: lasc (name ascending, default) or ldes
            org: 소관부처코드; several separated by commas
            mul_org: With several org: OR (default) or AND
            knd: 1 별표, 2 서식, 3 별지, 4 별도, 5 부록
            gana: Dictionary-order initial code: ga, na, da, ra, ma, ba, sa, ah, ja, cha, ka, ta, pa, ha, etc (ㅇ is `ah`)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.licbyl (always a list; zero rows is `ok` with warning "no_results"),
            `links_note`, or a structured error. A law with no 별표 simply has no rows.

        Examples:
            >>> licbyl_search(query="가족관계의 등록 등에 관한 규칙", search=2)
            >>> licbyl_search(query="신청서", knd=2, org="1270000")
        """
        type = validate_list_type(type, tool="licbyl_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        search = validate_choice(search, "search", LICBYL_SEARCH)
        sort = validate_choice(sort, "sort", {"lasc", "ldes"})
        knd = validate_choice(knd, "knd", LICBYL_KINDS)
        mul_org = validate_choice(mul_org, "mul_org", {"OR", "AND"}, upper=True)
        gana = validate_gana(gana)
        org = validate_org(org)
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "licbyl", "type": type,
            "display": display, "page": page,
        }
        q = (query or "").strip()
        for key, value in (("query", q), ("search", search), ("sort", sort), ("org", org),
                           ("mul_org", mul_org), ("knd", knd), ("gana", gana)):
            if value: snake_params[key] = value
        response = _run_list("licbyl", snake_params, type, display)
        normalize_ranked_rows(response, "licbyl")
        if response.get("warning") == "no_results":
            others = [f"search={k}({v})" for k, v in LICBYL_SEARCH.items() if k != (search or "1")]
            response["hints"] = list(NO_RESULTS_HINTS) + [
                f"현재 search={search or '1'}({LICBYL_SEARCH[search or '1']}) 기준입니다. " + " 또는 ".join(others) + "로 다시 시도해 보세요"]
        if response.get("status") == "ok":
            response["links_note"] = ("별표서식파일링크, 별표서식PDF파일링크, 별표법령상세링크는 https://www.law.go.kr 기준 "
                                      "상대 링크입니다. 파일 내용은 가져오지 않았습니다.")
        return guards.add_warnings(response, capped)

    # ==================== TOOL 63: thdCmp_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def thdCmp_search(
        query: Optional[str] = None,
        display: int = 20,
        page: int = 1,
        sort: Optional[str] = None,
        ef_yd: Optional[str] = None,
        anc_yd: Optional[str] = None,
        date: Optional[Union[str, int]] = None,
        nb: Optional[Union[str, int]] = None,
        anc_no: Optional[str] = None,
        rr_cls_cd: Optional[Union[str, int]] = None,
        org: Optional[str] = None,
        knd: Optional[Union[str, int]] = None,
        gana: Optional[str] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Laws that have a 3단 비교 (법률-시행령-시행규칙 three-column comparison) (3단 비교 목록 조회).

        Each row is one law revision; 삼단비교일련번호 is the MST for thdCmp_service,
        and 법령ID is the stable id. `query` is a substring match on the law name
        ("민법" also returns "난민법"). Filters are the same as oldAndNew_search.

        Args:
            query: Law name keyword (optional)
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            sort: lasc/ldes (law name), dasc/ddes (공포일자), nasc/ndes (공포번호), efasc/efdes (시행일자)
            ef_yd: 시행일자 range YYYYMMDD~YYYYMMDD
            anc_yd: 공포일자 range YYYYMMDD~YYYYMMDD
            date: 공포일자 YYYYMMDD
            nb: 공포번호
            anc_no: 공포번호 or range (10000~20000)
            rr_cls_cd: 제개정 종류 코드 (300201 제정 ... 300210 타법폐지; see oldAndNew_search)
            org: 소관부처코드
            knd: 법령종류 code (A0001 헌법, A0002 법률, A0007 대통령령, A0009 총리령, A0011 부령 ...); other shapes are rejected
            gana: Dictionary-order initial code: ga, na, da, ra, ma, ba, sa, ah, ja, cha, ka, ta, pa, ha, etc (ㅇ is `ah`)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.thdCmp (always a list; zero rows is `ok` with warning "no_results")
            or a structured error.

        Examples:
            >>> thdCmp_search(query="가사소송법")
        """
        type = validate_list_type(type, tool="thdCmp_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        filters = validate_law_list_filters(
            sort=sort, ef_yd=ef_yd, anc_yd=anc_yd, date=date, nb=nb, anc_no=anc_no,
            rr_cls_cd=rr_cls_cd, org=org, knd=knd, gana=gana,
        )
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "thdCmp", "type": type,
            "display": display, "page": page, **filters,
        }
        q = (query or "").strip()
        if q:
            snake_params["query"] = q
        response = _run_list("thdCmp", snake_params, type, display, query=q)
        return guards.add_warnings(normalize_ranked_rows(response, "thdCmp"), capped)

    # ==================== TOOL 64: thdCmp_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def thdCmp_service(
        knd: Union[str, int],
        id: Optional[Union[str, int]] = None,
        mst: Optional[Union[str, int]] = None,
        jo: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Three-column comparison of a law, its 시행령 and 시행규칙 (3단 비교 본문 조회).

        ⚠️ Very large when no `jo` is given (measured tool response, knd 1/2): 가사소송법
        89/167 KB, 가족관계의 등록 등에 관한 법률 204/251 KB, 민법 610/592 KB. Always pass `jo` for
        one article. The upstream has no article parameter; `jo` is applied here to the
        JSON body (type must be JSON). Under SLIM_RESPONSE the 20 KB guard cuts the rest
        and tells you to use jo.

        knd=1 (인용조문): the 법률 articles that 시행령/시행규칙 cite. knd=2 (위임조문): each
        법률 article with the 시행령/시행규칙 articles that implement it. One article can
        have several rows (one per delegated 시행령 article). Chapter headings (rows
        without 조제목) are dropped by `jo`.

        The result is anchored to the 법률: pass a 시행령 or 시행규칙 id/mst and the upstream
        answers with its 모법 (the response does not echo your request), so check `anchor`
        (law_id, law_name, mst) and `warning`. For some laws the upstream's 시행령명 is
        unrelated (e.g. 가사소송법 -> "확정일자부 및 일자인 조제에 관한 규정"); trust the
        article rows, not the summary line.

        Args:
            knd: 1 (인용조문) or 2 (위임조문); required, the upstream returns nothing without it
            id: 법령ID (either id or mst is required); the upstream picks the revision
            mst: 법령일련번호 = 삼단비교일련번호 from thdCmp_search
            jo: One article (35, "35의5", "제35조의5"; the 6-digit code "003505" is also accepted); ARTICLE_NOT_FOUND if absent
            oc: Optional OC override (defaults to env var)
            type: "JSON" (default); "XML"/"HTML" work only without jo
            ctx: MCP context (injected automatically)

        Returns:
            raw_content (filtered to the article when jo is given), `anchor`, and with jo
            `selection` {jo, matched_rows, total_rows}, or a structured error. Unknown
            id/mst is NOT_FOUND.

        Examples:
            >>> thdCmp_service(knd=2, mst="265309", jo=2)     # 가사소송법 제2조 -> 가사소송규칙
            >>> thdCmp_service(knd=1, id="010444", jo="제3조")
        """
        knd = normalize_thdcmp_knd(knd)
        (id, mst, jo) = stringify_id(id, mst, jo)
        id = validate_digits(id, "id")
        mst = validate_digits(mst, "mst")
        if not id and not mst:
            raise ValueError("Either 'id' or 'mst' parameter is required")
        type = validate_list_type(type, tool="thdCmp_service")
        if jo is not None and jo.strip() == "":
            raise ToolValidationError("jo must not be empty", hints=["조문을 지정하지 않으려면 jo를 생략하세요(전체는 매우 큽니다)"])
        jo = _normalize_jo_arg(jo)
        if jo and type != "JSON":
            raise ToolValidationError("jo requires type='JSON' for thdCmp_service",
                                      hints=["jo 없이 호출하거나 type='JSON'을 사용하세요"])
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "thdCmp", "type": type, "knd": knd}
        if id: snake_params["id"] = id
        if mst: snake_params["mst"] = mst
        response = run_service(get_client=_get_client, target="thdCmp",
                               snake_params=snake_params, response_type=type)
        if response.get("status") != "ok" or type != "JSON":
            return response
        root_key, root = parse_json_root(response.get("raw_content", ""))
        if root is None:
            return response
        if thdcmp_has_no_comparison(root):
            return create_error_response(
                ErrorCode.NOT_FOUND, "이 법령에는 3단 비교가 없습니다 (삼단비교존재여부 N).",
                hints=["thdCmp_search 결과의 법령ID/삼단비교일련번호를 사용하세요"],
                request_id=response.get("request_id"),
            )
        response = dict(response)
        anchor = thdcmp_anchor(root)
        response["anchor"] = anchor
        mismatch = thdcmp_mismatch(anchor, id, mst)
        if mismatch:
            response["warning"] = mismatch
        if not jo:
            return response
        new_root, matched, total = select_thdcmp_article(root, jo)
        if not matched:
            return create_error_response(
                ErrorCode.ARTICLE_NOT_FOUND,
                f"{describe_jo(jo)}(jo={jo}) 조문을 3단 비교에서 찾을 수 없습니다"
                + (f" — 법령: {anchor.get('law_name')}" if anchor.get("law_name") else ""),
                hints=[
                    "jo는 조 번호 그대로(568, '35의5') 쓰는 것을 권합니다. 6자리 코드라면 앞 4자리 조 + 뒤 2자리 가지번호입니다(제568조 → 056800)",
                    "3단 비교에는 시행령·시행규칙과 연결된 법률 조문만 있을 수 있습니다. 조문 자체는 law_service로 확인하세요",
                ],
                request_id=response.get("request_id"), jo=jo, anchor=anchor,
            )
        response["raw_content"] = json.dumps({root_key: new_root}, ensure_ascii=False)
        response["selection"] = {"jo": jo, "matched_rows": matched, "total_rows": total}
        heading_rows, kept_rows = thdcmp_heading_rows(new_root)
        if heading_rows:
            only = heading_rows == kept_rows
            response["selection"]["heading_rows"] = heading_rows
            if only:
                response["selection"]["own_text_is_heading"] = True
            response["warning"] = (
                (response["warning"] + " / " if response.get("warning") else "")
                + ("이 knd에서 업스트림의 법률조문 조내용은 조문이 아니라 장·절 제목입니다(조번호만 해당 조문). "
                   if only else
                   f"반환된 {kept_rows}행 중 {heading_rows}행은 조내용이 조문이 아니라 장·절 제목입니다"
                   "(행마다 own_text_is_heading=true 표시, 조번호만 해당 조문). ")
                + "조문 본문으로 인용하지 마세요. 시행령·시행규칙 하위 조문은 유효하며, 법률 조문 본문은 knd=1 또는 "
                  "eflaw_service / law_service(jo)로 확인하세요")
        return response

    # ==================== TOOL 65: lstrm_search ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lstrm_search(
        query: Optional[str] = None,
        display: int = 20,
        page: int = 1,
        sort: Optional[str] = None,
        reg_dt: Optional[str] = None,
        gana: Optional[str] = None,
        dic_knd_cd: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        type: str = "JSON",
        ctx: Context = None,
    ) -> dict:
        """
        Search the legal-term dictionary (법령용어 사전 목록 조회).

        Which term tool to use:
        - lstrm_search + lstrm_service (this): the DICTIONARY. Find a term by name,
          then read its definition(s), 한자, source law and English equivalent.
          Use it to answer "what does 선의 mean".
        - lstrm_ai_search: terms with LINKS to related terms/articles (no definitions).
          Use it to navigate relations, then lstrm_rlt_search / lstrm_rlt_jo_search.
        Rows here are dictionary entries (법령용어명, 법령용어ID, 사전구분코드:
        011401 법령용어사전, 011402 법령정의사전, 011403 법령한영사전, 011404 알법정비사전,
        011405 생활용어사전); a matching keyword also returns long defined phrases that
        merely contain it.

        Next step: pass the row's `법령용어ID` to lstrm_service as `trm_seqs`. Do NOT pass
        the 법령용어명 as `query` when it has spaces, slashes or parentheses
        (e.g. "재산분할청구/재산분할청구권", "양육비 채무자"): the name lookup then returns
        NOT_FOUND although the term exists. A 법령용어ID can be a comma list; pass it whole.

        Args:
            query: Term keyword (omit for all)
            display: Number of results per page (max 100, default 20)
            page: Page number (1-based, default 1)
            sort: lasc/ldes (term name), rasc/rdes (등록일자)
            reg_dt: 등록일자 range YYYYMMDD~YYYYMMDD
            gana: Dictionary-order initial code: ga, na, da, ra, ma, ba, sa, ah, ja, cha, ka, ta, pa, ha, etc (ㅇ is `ah`)
            dic_knd_cd: 010101 (법령) or 010102 (행정규칙)
            oc: Optional OC override (defaults to env var)
            type: Response format - "JSON" (default), "XML", or "HTML"
            ctx: MCP context (injected automatically)

        Returns:
            ranked_data.lstrm (always a list; zero rows is `ok` with warning "no_results")
            or a structured error.

        Examples:
            >>> lstrm_search(query="선의")
            >>> lstrm_search(gana="ga", dic_knd_cd="010101", display=50)
        """
        type = validate_list_type(type, tool="lstrm_search")
        # display > 100 is served as 100 (upstream maximum): say so, like the other list tools (#106)
        page, display, capped = guards.cap_display(page, display)
        sort = validate_choice(sort, "sort", LSTRM_SORTS)
        gana = validate_gana(gana)
        dic_knd_cd = validate_choice(dic_knd_cd, "dic_knd_cd", LSTRM_DIC_KINDS)
        reg_dt = validate_ymd_range(reg_dt, "reg_dt") if reg_dt not in (None, "") else None
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {
            "oc": resolved_oc, "target": "lstrm", "type": type,
            "display": display, "page": page,
        }
        for key, value in (("query", (query or "").strip()), ("sort", sort), ("reg_dt", reg_dt),
                           ("gana", gana), ("dic_knd_cd", dic_knd_cd)):
            if value: snake_params[key] = value
        response = _run_list("lstrm", snake_params, type, display)
        return guards.add_warnings(normalize_ranked_rows(response, "lstrm"), capped)

    # ==================== TOOL 66: lstrm_service ====================
    @server.tool(annotations=TOOL_ANNOTATIONS)
    @handle_tool_error
    def lstrm_service(
        query: Optional[str] = None,
        trm_seqs: Optional[Union[str, int]] = None,
        oc: Optional[str] = None,
        ctx: Context = None,
    ) -> dict:
        """
        Definitions of one legal term from the dictionary (법령용어 본문 조회).

        Give `trm_seqs` (the `법령용어ID` of a lstrm_search row) or, for a plain headword,
        `query`. Prefer the ID: the name lookup returns NOT_FOUND for names with spaces,
        slashes or parentheses ("재산분할청구/재산분할청구권", "양육비 채무자") although the
        term exists. A 법령용어ID can be a comma list ("4725479,3829827"): pass it whole.

        Returns every dictionary entry for the term, usually from several
        dictionaries (법령용어사전, 법령정의사전 = definitions in a given law with `source`,
        법령한영사전 = English equivalent in `definition` and a sample sentence in
        `example`, 생활용어사전, 알법정비사전). Each entry stands alone; do not merge
        them. `definition` can contain HTML fragments (<a>, <img>) and a few entries have
        no definition (None). For related terms/articles use lstrm_ai_search.

        The upstream's JSON form collapses the entries into parallel arrays and loses
        which 출처/용례 belongs to which entry, so this tool reads the XML and returns
        structured `entries` (no `type` argument). A repeated 출처 is kept, one per line.

        Args:
            query: The exact term (법령용어명), e.g. "선의". A term that is not an exact
                dictionary headword is NOT_FOUND ("선" does not find "선의").
            trm_seqs: 법령용어ID from lstrm_search (digits, comma-separated for several)
            oc: Optional OC override (defaults to env var)
            ctx: MCP context (injected automatically)

        Returns:
            entries[]: term_id, name_ko, name_hanja, dict_code, dict_name, definition,
            source, example (None when absent), plus count; or a structured error.
            With trm_seqs, `warning` lists requested ids that returned no entry.

        Examples:
            >>> lstrm_service(query="상속")
            >>> lstrm_service(trm_seqs="18980")   # 재산분할청구/재산분할청구권
        """
        (trm_seqs,) = stringify_id(trm_seqs)
        q = (query or "").strip()
        seqs = None
        if trm_seqs is not None and trm_seqs.strip():
            seqs = ascii_digits(trm_seqs).replace(" ", "")
            if not re.fullmatch(r"[0-9]{1,12}(,[0-9]{1,12})*", seqs):
                raise ToolValidationError(
                    f"trm_seqs must be 법령용어ID digits, comma-separated for several, got: {trm_seqs!r}",
                    hints=["lstrm_search 결과의 `법령용어ID`를 그대로 넘기세요"],
                )
            if q:
                raise ToolValidationError("Use either query or trm_seqs, not both")
        elif not q or q == "*":
            raise ToolValidationError(
                "query or trm_seqs is required",
                hints=["lstrm_search로 찾은 행의 법령용어ID를 trm_seqs로 넘기세요 (이름에 공백·슬래시·괄호가 있으면 query는 NOT_FOUND)"],
            )
        resolved_oc = resolve_oc(override_oc=oc)
        snake_params = {"oc": resolved_oc, "target": "lstrm", "type": "XML"}
        snake_params["trm_seqs" if seqs else "query"] = seqs or q
        response = run_service(get_client=_get_client, target="lstrm",
                               snake_params=snake_params, response_type="XML")
        label = f"법령용어ID {seqs}" if seqs else f"법령용어 '{q}'"
        not_found = create_error_response(
            ErrorCode.NOT_FOUND, f"{label}를 찾을 수 없습니다.",
            hints=[
                "이름 조회(query)는 정확한 표제어여야 하며 공백·슬래시·괄호가 있는 이름은 실패할 수 있습니다. "
                "lstrm_search 행의 `법령용어ID`를 trm_seqs로 넘기세요",
                "lstrm_search로 먼저 검색하세요",
            ],
            request_id=response.get("request_id"),
        )
        if response.get("status") != "ok":
            return not_found if response.get("error_code") == ErrorCode.NOT_FOUND else response
        raw = response.get("raw_content", "")
        try:
            entries = parse_lstrm_xml(raw)
        except ET.ParseError:
            if "일치하는" in raw and not re.match(r"\s*<(?:!doctype|html)", raw, re.I):
                return not_found
            return create_error_response(
                ErrorCode.UPSTREAM_ERROR, "lstrm 응답을 XML로 해석하지 못했습니다",
                request_id=response.get("request_id"),
            )
        if not entries:
            return not_found
        out = {
            "status": "ok",
            "request_id": response.get("request_id"),
            "upstream_type": "XML",
            "query" if not seqs else "trm_seqs": q if not seqs else seqs,
            "count": len(entries),
            "entries": entries,
        }
        if seqs:
            got = {e["term_id"] for e in entries}
            missing = [i for i in seqs.split(",") if i not in got]
            if missing:
                out["warning"] = f"요청한 법령용어ID 중 항목이 없는 것: {', '.join(missing)}"
        return out

    # ==================== PROMPTS ====================

    @server.prompt(
        name="search-korean-law",
        description="Search for a Korean law by name or keyword and provide a summary"
    )
    def search_korean_law(law_name: str) -> list:
        """
        Prompt to help users search for a Korean law by name.

        Args:
            law_name: Name or keyword of the law (e.g., '민법', '자동차관리법', 'civil code')

        Returns:
            List of messages to guide the AI assistant
        """
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""Please search for the Korean law named '{law_name}' using the eflaw_search tool.

Once you find the law, provide:
1. The official Korean name (법령명한글) and English name if available
2. The law ID and announcement date
3. A brief summary of what this law covers
4. The current status (effective or historical)

If the law is found, offer to retrieve specific articles if needed."""
                }
            }
        ]

    def _prompt_jo(value) -> str:
        """6-digit jo code for a prompt's article number: int or jo-style text.

        Rejects a bool (True is an int in Python, not an article) and an explicit branch 0
        ("35의0", "제35조의0", "35-0"): there is no 조의0, so it is a typo, not 제35조.
        """
        if isinstance(value, bool):
            raise ValueError("article_number가 숫자나 '35의5' 같은 조문 번호가 아닙니다.")
        if re.search(r"(?:의|-)\s*0+\s*조?\s*$", str(value).strip()):
            raise ValueError(f"'{value}': 가지번호 0은 없습니다. 제35조는 '35', 제35조의5는 '35의5'로 쓰세요.")
        jo = normalize_jo(value)
        if jo is None:
            raise ValueError("article_number가 비어 있습니다. 예: 20, '35의5'")
        return jo

    def _plain_jo(code: str) -> str:
        """Plain article label for a normalized jo code (568, 35의5): what tools accept and models get right."""
        article, branch = int(code[:4]), int(code[4:])
        return f"{article}의{branch}" if branch else str(article)

    @server.prompt(
        name="get-law-article",
        description="Retrieve and explain a specific article from a Korean law"
    )
    def get_law_article(law_id: str, article_number: Union[StrictInt, str]) -> list:
        """
        Prompt to help users retrieve a specific article from a law.

        Args:
            law_id: Law ID (e.g., '000001' for 민법)
            article_number: Article number: 20 or "20" for 제20조; "35의5", "제35조의5" or
                "35-5" for 제35조의5

        Returns:
            List of messages to guide the AI assistant
        """
        # Same jo forms as the tools: "35의5" -> 003505 (raises on an unrecognizable value)
        formatted_jo = _prompt_jo(article_number)
        article_label_ko = describe_jo(formatted_jo)  # 제35조의5

        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""Please retrieve {article_label_ko} from law ID '{law_id}' using the eflaw_service tool with jo parameter '{_plain_jo(formatted_jo)}'.

After retrieving the article:
1. Display the full text of the article in Korean
2. Provide a clear explanation in English of what the article means
3. Highlight any important conditions, requirements, or exceptions
4. If relevant, explain how this article relates to other parts of the law

Note: Pass jo as the plain article number ("568" for 제568조, "35의5" for 제35조의5). The 6-digit code (4-digit article + 2-digit branch, "056800" = 제568조) is also accepted but error-prone."""
                }
            }
        ]

    @server.prompt(
        name="get-article-with-citations",
        description="Retrieve a law article AND all its citations (referenced laws)"
    )
    def get_article_with_citations(law_name: str, article_number: Union[StrictInt, str]) -> list:
        """
        Prompt to retrieve article content AND extract all citations.

        This prompt chains:
        1. eflaw_search to find the law
        2. eflaw_service to get article content
        3. article_citation to get all referenced laws

        Args:
            law_name: Law name (e.g., '건축법', '자본시장법')
            article_number: Article number: 3 or "3" for 제3조; "35의5", "제35조의5" or
                "35-5" for 제35조의5

        Returns:
            List of messages guiding the AI to use all three tools
        """
        jo = _prompt_jo(article_number)
        article_label_ko = describe_jo(jo)  # 제35조의5
        main_no, branch_no = int(jo[:4]), int(jo[4:])
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""Please analyze '{law_name}' {article_label_ko} with full citation information.

**REQUIRED STEPS** (must complete all 3):

1. **Search for the law** using eflaw_search:
   - Query: "{law_name}"
   - Extract: 법령일련번호 (MST) and 법령명한글 (full law name)

2. **Get article content** using eflaw_service:
   - Use the MST from step 1
   - jo parameter: "{_plain_jo(jo)}" (plain article number, e.g. "3" for 제3조, "35의5" for 제35조의5)
   - Display the full article text

3. **Extract all citations** using article_citation:
   - mst: (from step 1)
   - law_name: (from step 1)
   - article: {main_no}, article_branch: {branch_no}
   - List ALL external and internal citations

**OUTPUT FORMAT**:
- Article text in Korean
- Citation summary: total count, external vs internal
- List of all cited laws with specific article/paragraph references
- Brief explanation of why each citation is relevant"""
                }
            }
        ]

    @server.prompt(
        name="analyze-law-citations",
        description="Search a law and automatically analyze citations for specified articles"
    )
    def analyze_law_citations(law_name: str, articles: str = "1,2,3") -> list:
        """
        Prompt to search a law and analyze citations for multiple articles.

        Args:
            law_name: Law name to search
            articles: Comma-separated article numbers (e.g., "1,2,3" or "11"); 조의N forms
                such as "35의5" or "제35조의5" are accepted

        Returns:
            List of messages guiding comprehensive citation analysis
        """
        article_list = []
        for raw_article in articles.split(","):
            raw_article = raw_article.strip()
            if not raw_article:
                continue
            try:
                jo = _prompt_jo(raw_article)
                article_list.append(f"{describe_jo(jo)} (article={int(jo[:4])}, article_branch={int(jo[4:])})")
            except (JoFormatError, ValueError):
                article_list.append(raw_article)
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""Please analyze the citation network for '{law_name}'.

**WORKFLOW**:

1. **First**, search for '{law_name}' using eflaw_search to get:
   - 법령일련번호 (MST)
   - 법령명한글 (official name)

2. **Then**, for EACH of these articles: {', '.join(article_list)}
   Call article_citation with:
   - mst: (from search result)
   - law_name: (official name from search)
   - article: (each article number)
   - article_branch: (the 조의N number, 0 for a main article)

3. **Compile a citation report**:
   - Total citations per article
   - Most frequently cited external laws
   - Internal cross-references within the law
   - Summary table of all citations

**IMPORTANT**: You MUST call article_citation for each article listed above.
Do not skip the citation extraction step."""
                }
            }
        ]

    @server.prompt(
        name="search-admin-rules",
        description="Search Korean administrative rules (행정규칙) by keyword"
    )
    def search_admin_rules(keyword: str) -> list:
        """
        Prompt to help users search for administrative rules.

        Args:
            keyword: Search keyword for administrative rules (e.g., '학교', '환경')

        Returns:
            List of messages to guide the AI assistant
        """
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""Please search for Korean administrative rules (행정규칙) related to '{keyword}' using the admrul_search tool.

Administrative rules include:
- 훈령 (directives)
- 예규 (regulations)
- 고시 (public notices)
- 공고 (announcements)
- 지침 (guidelines)

After searching:
1. List the top relevant administrative rules found
2. For each rule, provide the rule name and issuing ministry
3. Note the announcement date and current status
4. Offer to retrieve the full text of any specific rule if needed

Use display=10 to get a good sample of results."""
                }
            }
        ]

    @server.prompt(
        name="tool-selection-guide",
        description="Guidance on which search tool to use based on query clarity"
    )
    def tool_selection_guide() -> list:
        """
        Prompt to guide LLMs on tool selection strategy.

        Returns:
            List of messages explaining when to use which tools
        """
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": """When searching Korean law, select tools based on query clarity:

🔍 VAGUE/UNCLEAR queries → Use aiSearch or aiRltLs_search FIRST
   These AI-powered tools use semantic search for natural language understanding.
   Examples: "음주운전 처벌", "이혼 재산분할", "뺑소니", "상속 문제"

📋 SPECIFIC queries → Use eflaw_search, law_search, prec_search
   Use these when the user mentions specific law names, article numbers, or case numbers.
   Examples: "형법 제148조의2", "민법 상속편", "대법원 2023다12345"

🔗 RELATED LAWS → Use aiRltLs_search
   When user wants to discover laws related to a topic or another law.
   Examples: "민법과 관련된 법률", "의료법 연관 법령"

Tool selection priority for unclear queries:
1. aiSearch (semantic article search) - for finding specific provisions
2. aiRltLs_search (related laws) - for exploring law landscape
3. eflaw_search/law_search (keyword) - fallback for precise matches

📚 LEGAL TERMS & DEFINITIONS → Use knowledge base tools
   lstrm_ai_search, dlytrm_search, lstrm_rlt_search, dlytrm_rlt_search
   Examples: "뺑소니 정의", "법률 용어 정리"

🏛️ COMMITTEE/TRIBUNAL DECISIONS → Use committee or special appeal tools
   committee_search, special_decc_search
   Examples: "공정거래위원회 담합 결정", "조세심판원 재결례"

🏢 MINISTRY INTERPRETATIONS → Use cgm_expc_search
   Examples: "고용노동부 근로시간 해석", "국토교통부 건축법 해석"

🌍 TREATIES → Use trty_search
   Examples: "한미 FTA", "기후변화 조약"

📋 LOCAL ORDINANCES → Use ordin_search
   Examples: "서울시 주차 조례", "청소년 보호 조례\""""
                }
            }
        ]

    # ==================== PUBLIC LEGAL ASSISTANCE PROMPTS ====================

    @server.prompt(
        name="analyze-legal-situation",
        description="Describe a legal situation in plain Korean → get applicable laws, rights, and action steps"
    )
    def analyze_legal_situation(situation: str) -> list:
        """
        Prompt for analyzing a legal situation described in plain language.

        Args:
            situation: Plain language description (e.g., "집주인이 보증금을 안 돌려줘요")
        """
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""다음 법률 상황을 분석해주세요: "{situation}"

**필수 단계** (모두 완료해야 합니다):

1. **관련 법령 찾기**: legal_resolver 도구를 사용하여 종합 분석을 수행하세요.
   - legal_resolver(situation="{situation}")

2. **판례 확인**: check_precedent_odds 도구로 유사 판례의 결과 분포(승률 아님; outcome_note 참고)를 확인하세요.
   - check_precedent_odds(query="{situation}")

3. **결과 정리**: 다음 형식으로 응답하세요:

**📋 적용 법률**
- 관련 법령과 조문 번호를 나열하세요

**⚖️ 당신의 권리**
- 해당 법률에 따른 권리를 설명하세요

**📌 조치 방법**
- 구체적인 행동 단계를 안내하세요 (내용증명, 소액재판, 신고 등)

**📊 유사 판례**
- 비슷한 사례와 결과를 요약하세요

**🏢 관련 기관**
- 도움을 받을 수 있는 기관 안내

⚠️ 이 분석은 참고용이며 법률 자문이 아닙니다. 정확한 판단을 위해 변호사와 상담하세요."""
                }
            }
        ]

    @server.prompt(
        name="explain-legal-document",
        description="Paste a legal document → get plain Korean explanation"
    )
    def explain_legal_document(document_text: str) -> list:
        """
        Prompt for explaining legal document text in plain Korean.

        Args:
            document_text: Legal text to explain (contract clause, court notice, etc.)
        """
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""다음 법률 문서를 쉬운 한국어로 설명해주세요:

---
{document_text}
---

**필수 단계**:

1. 문서에서 법률 용어를 찾아 lstrm_search로 법령용어 정의를 확인하세요. 법제처 용어 연결(dlytrm_rlt_search, lstrm_rlt_search)은 법적 의미가 다른 용어를 '쉬운 말'로 연결할 수 있어 쉬운 말 대응표로 쓰지 마세요.
2. 언급된 법령이 있으면 eflaw_search 또는 aiSearch로 관련 조문을 확인하세요.

**응답 형식**:

**📖 쉬운 설명**
- 이 문서가 무엇을 말하는지 일상적인 한국어로 설명

**📝 핵심 용어**
- (용어): lstrm_search에서 확인한 정의를 출처와 함께 적으세요. 검증된 쉬운 말 대응은 없으므로 쉬운 말로 바꿔 쓰지 말고, 정의가 확인되지 않은 용어는 "확인되지 않음"이라고 적으세요.

**💡 당신에게 미치는 영향**
- 이 문서가 당신에게 의미하는 바

**⚠️ 주의사항**
- 특이하거나 주의해야 할 조항

**📋 관련 법령**
- 이 문서에서 참조하는 법률 조항

⚠️ 이 설명은 참고용이며 법률 자문이 아닙니다."""
                }
            }
        ]

    @server.prompt(
        name="check-legal-precedent",
        description="Ask a yes/no legal question → get precedent-backed answer (outcome distribution, not a win rate)"
    )
    def check_legal_precedent(question: str) -> list:
        """
        Prompt for checking legal precedents for a yes/no question.

        Args:
            question: Legal question (e.g., "임대인이 계약 갱신을 거절할 수 있나요?")
        """
        return [
            {
                "role": "user",
                "content": {
                    "type": "text",
                    "text": f"""법률 질문: "{question}"

**필수 단계** (모두 완료해야 합니다):

1. **관련 법령 확인**: aiSearch로 관련 법률 조문을 찾으세요.
   - aiSearch(query="{question}")

2. **판례 분석**: check_precedent_odds로 판례 통계와 핵심 요소를 확인하세요.
   - check_precedent_odds(query="{question}")

3. **결과 정리**: 다음 형식으로 응답하세요:

**✅ 답변**
- 예 / 아니오 / 경우에 따라 다름 — 법적 근거와 함께

**📊 판례 통계**
- 분석한 N건의 주문 분포(예: 파기환송 a건, 상고기각 b건, 불명 c건). 승소율/성공률로 환산하지 말고 outcome_note의 해석 주의를 그대로 전달
- 핵심 판단 요소 나열

**📋 대표 판례**
- 가장 관련성 높은 2-3개 판례 요약

**🔍 핵심 판단 요소**
- 법원이 중요하게 본 요소들
- 당신의 경우에 어떤 요소가 해당하는지

**💡 참고사항**
- 상황에 따라 달라질 수 있는 부분

⚠️ 이 분석은 참고용이며 법률 자문이 아닙니다. 정확한 판단을 위해 변호사와 상담하세요."""
                }
            }
        ]

    logger.info("LexLink server initialized with 70 tools, 9 prompts, and 2 resources")
    logger.info("Phase 1 & 2 Tools (15):")
    logger.info("  - eflaw_search, law_search, eflaw_service, law_service, eflaw_josub, law_josub")
    logger.info("  - elaw_search, elaw_service, admrul_search, admrul_service")
    logger.info("  - lnkLs_search, lnkLsOrdJo_search, lnkDep_search, drlaw_search, lsDelegated_service")
    logger.info("Phase 3 Tools (8):")
    logger.info("  - prec_search, prec_service, detc_search, detc_service")
    logger.info("  - expc_search, expc_service, decc_search, decc_service")
    logger.info("Phase 4 Tools (1):")
    logger.info("  - article_citation")
    logger.info("Phase 5 Tools (2):")
    logger.info("  - aiSearch, aiRltLs_search (Knowledge Base AI-powered search)")
    logger.info("Phase 7 Tools (18):")
    logger.info("  - ordin_search, ordin_service, ordinLsCon_search")
    logger.info("  - trty_search, trty_service")
    logger.info("  - lstrm_ai_search, dlytrm_search, lstrm_rlt_search, dlytrm_rlt_search")
    logger.info("  - lstrm_rlt_jo_search, jo_rlt_lstrm_search, ls_rlt_search")
    logger.info("  - committee_search, committee_service")
    logger.info("  - cgm_expc_search, cgm_expc_service")
    logger.info("  - special_decc_search, special_decc_service")
    logger.info("Phase 8 Tools (5):")
    logger.info("  - check_precedent_odds, legal_resolver, simplify_article")
    logger.info("  - law_amendment_summary, article_amendment_diff")
    logger.info("Phase 9 Chain Tools (5):")
    logger.info("  - chain_full_research, chain_amendment_track, chain_dispute_prep")
    logger.info("  - chain_law_system, cache_stats")
    logger.info("Phase 10 Tool (1):")
    logger.info("  - law_as_of (version in force on a given date)")
    logger.info("  - citation_verdicts (app-internal citation verdicts, #65)")
    logger.info("Phase 11 Tools (11):")
    logger.info("  - oldAndNew_search, oldAndNew_service, thdCmp_search, thdCmp_service")
    logger.info("  - lsJoHstInf_search, lsHstInf_search, delHst_search, lsAbrv_search")
    logger.info("  - licbyl_search, lstrm_search, lstrm_service")
    logger.info("Prompts (9): search-korean-law, get-law-article, get-article-with-citations, analyze-law-citations, search-admin-rules, tool-selection-guide, analyze-legal-situation, explain-legal-document, check-legal-precedent")
    logger.info("Resources (2): frequently-used-laws (static), law-code-lookup (template)")
    return server
