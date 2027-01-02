"""Pure helpers and orchestration for ``prec_status`` (has a later decision overruled this one?).

law.go.kr has no citator. What the data does give us: the *overruling* decision (a 전원합의체
판결) lists the overruled case in its ``참조판례`` field with a ``(변경)`` marker, and its text
often says "... 판결은 이 판결의 견해에 배치되는 범위 내에서 변경한다". The old decision never names
its overruler, so the direction is always: search for LATER decisions that mention the old case
number, then read those decisions.

Approach (bounded, every step is reported in ``searched_scope``):

1. resolve the target (``prec_search nb=`` or ``prec_service`` by id) to get its date;
2. ``prec_search query=<case number> search=2`` (full-text search, newest first) lists the decisions
   that quote the number; keep the later 전원합의체 ones (only the full bench can change a
   precedent), at most ``max_scan`` of them;
3. ``prec_service`` each and look for the case number in 참조판례 / 판시사항 / 판결요지 / 판례내용.

Evidence levels (never a bare "overruled"):

* ``explicit_marker``: 참조판례 entry for the case followed by ``(변경)``/``(폐기)``.
* ``explicit_sentence``: one sentence names the case number and says it is changed (변경/폐기).
* lead only (``possible_overruling_needs_review``): the later 전원합의체 decision cites the case and
  contains a generic "... 변경한다" sentence without naming it. Not a finding. Also (fail-safe, #151) a sentence
  that names the case and has a change/폐기 declaration verb the explicit rules could not tie to it.

Absence of evidence is reported as ``no_overruling_found_in_searched_set`` together with the
scope; it never means "not overruled".
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Callable, Iterable, Optional

OVERRULED_FOUND = "overruled_found"
POSSIBLE = "possible_overruling_needs_review"
NONE_FOUND = "no_overruling_found_in_searched_set"
INCOMPLETE = "incomplete_search"      # something that could hold the answer was not read
CASE_NOT_FOUND = "case_not_found"     # the case itself is not in the 판례 index: nothing can be said

DEFAULT_MAX_SCAN = 5
MAX_SCAN_LIMIT = 10
SEARCH_PAGE_SIZE = 100
MAX_SEARCH_PAGES = 3
QUOTE_MAX = 400
# target lookup (#153). The upstream nb search is a prefix match (nb=85누5 lists 62 rows, 85누5 last), so when the
# first page (display 20: the same request and cache key as citation_verdicts' prec_lookup) has no exact row and the list
# goes on, up to TARGET_EXTRA_CALLS more pages of 100 are read in 선고일 ascending order (a short number is usually
# decided before the longer numbers it prefixes: 85누5 1st, 85누1 2nd, 88누11 1st, measured 2026-12-29). Budget:
# lookup 2 (two year forms) + 2 + citing list up to 4 + bodies up to 10 = 18, the documented maximum.
TARGET_FIRST_DISPLAY = 20
TARGET_WIDE_DISPLAY = 100
TARGET_EXTRA_CALLS = 2

# ---------------------------------------------------------------------------
# case numbers
# ---------------------------------------------------------------------------

_KINDS = (
    # two/three-letter kinds first so they win over their prefixes (민상.. are 단기 연호 era kinds)
    # kinds from the 대법원 사건부호 예규 (longer ones before their prefixes: 재가합 before 재가, 즈합 before 즈)
    "재가합|재가단|재가소|재고합|재고단|재고정|재고약|재감도|재구합|재구단|"
    "즈기|즈단|즈합|하단|하합|하면|하기|가기|가담|가확|가불|회합|회단|회확|회기|개회|헌라|초사|"
    "민재항고|형재항고|행재항고|민재항|특별항고|민특별|민상|민재|민항|형상|형비상|행상|민공|형공|민질|형질|민신|민특|민비|형비|행항|형항|행재|형재|"
    "재다|재누|재두|재도|재나|재가|재므|재스|재마|재초|초기|초재|초보|헌가|헌나|헌다|헌마|헌바|헌사|헌아|"
    "감도|감노|전도|전노|다카|다단|가합|가단|가소|나단|구합|구단|고합|고단|고정|고약|드합|드단|느합|느단|"
    "카합|카단|카기|카담|카확|카불|카정|"
    "가|나|다|라|마|바|사|아|자|차|카|타|파|하|거|너|더|러|머|버|서|어|저|고|노|도|로|모|보|소|오|조|초|코|토|포|호|"
    "구|누|두|루|무|부|수|우|주|추|쿠|투|푸|후|그|느|드|르|므|브|스|으|즈|츠|크|트|프|흐"
)
_AFTER_CASE = "판결|판례|결정|판|결|등|호(?![가-힣])|은|는|을|를|의|과|와|및|도|에|이"
# year (2 or 4 digits) + kind + number, no spaces; optional ", 1720" style joined numbers
CASE_RE = re.compile(
    # one space is tolerated between a multi-letter kind and the number ("4294민상 1350", as printed in 판례내용);
    # "93누21255판결" (no space before 판결) still counts
    rf"(?<!\d)(\d{{4}}|\d{{2}})({_KINDS})(?:(?<=[가-힣]{{2}}) )?(\d{{1,6}})(?!\d)(?!(?!{_AFTER_CASE})[가-힣])"
    rf"((?:\s*[,，、·ㆍ]\s*\d{{1,6}}(?!\d)(?!\.)(?!(?!{_AFTER_CASE})[가-힣]))*)"
)
_NUM_RE = re.compile(r"\d{1,6}")


def norm_year(y: str) -> int:
    n = int(y)
    if len(y) == 4:
        return n
    return 1900 + n if n >= 50 else 2000 + n


CaseKey = tuple  # (year, kind, number)


def civil_year(y: int) -> int:
    """단기 years (4292형상242 = 1959) to 서기."""
    return y - 2333 if y >= 4200 else y


def parse_case_numbers(text: str) -> list[CaseKey]:
    """Case keys named in ``text`` (joined "94므1713, 1720" expands to both)."""
    keys: list[CaseKey] = []
    for m in CASE_RE.finditer(text or ""):
        year, kind = norm_year(m.group(1)), m.group(2)
        for n in [m.group(3)] + _NUM_RE.findall(m.group(4) or ""):
            keys.append((year, kind, int(n)))
    return keys


def case_mentions(text: str, key: CaseKey) -> list[tuple[int, int]]:
    """(start, end) spans of every mention of ``key`` in ``text`` (including joined numbers)."""
    spans = []
    for m in CASE_RE.finditer(text or ""):
        year, kind = norm_year(m.group(1)), m.group(2)
        nums = [int(m.group(3))] + [int(n) for n in _NUM_RE.findall(m.group(4) or "")]
        if (year, kind) == (key[0], key[1]) and key[2] in nums:
            spans.append((m.start(), m.end()))
    return spans


def format_case_key(key: CaseKey) -> str:
    return f"{key[0]}{key[1]}{key[2]}"


class BodyUnreadable(Exception):
    """A candidate's 200 response could not be parsed as a 판례 body."""


def case_number_forms(key: CaseKey, indexed: Optional[str] = None, original: Optional[str] = None) -> list[str]:
    """Spellings to search for: the index's own 사건번호 when the case was found, else both year forms
    for pre-2000 cases ('94므1713' is how the index and later decisions write it; '1994므1713' is how
    a citation or a user may write it)."""
    if indexed:
        found = parse_case_numbers(indexed)
        if found:
            return [re.sub(r"\s+", "", indexed.split(",")[0])]
    two = f"{key[0] % 100:02d}{key[1]}{key[2]}"
    four = f"{key[0]}{key[1]}{key[2]}"
    if 1948 <= key[0] < 2000:
        return [two, four]
    return [four]


def format_case_no(key: CaseKey, original: Optional[str] = None) -> str:
    """'94므1713' style when the original used 2-digit years, else 4-digit."""
    if original and re.match(r"\d{2}[^\d]", original.strip()):
        return f"{key[0] % 100:02d}{key[1]}{key[2]}"
    return format_case_key(key)


_TARGET_FALLBACK_RE = re.compile(r"(?<![\d가-힣])(\d{4}|\d{2})([가-힣]{2,6})(\d{1,6})(?![\d가-힣])")
# whole-word match: a real kind that merely contains 법/원/음/조 is not rejected
_NOT_A_KIND_RE = re.compile(
    r"조|조의|항|호|호증|관|목|개|번|차|기|부|종|점|원|만원|시간|음|다음|법|민법|형법|상법|세법|년|월|일|분|건|명|회|가지|일부터|부터|까지|이내|이후|이전|이상|이하")


def parse_target(case_number: str) -> tuple[CaseKey, list[CaseKey]]:
    """Primary case key and joined co-numbers from free text like
    '94므1713', '94므1713, 1720', '대법원 1995. 5. 23. 선고 94므1713 판결'."""
    keys = parse_case_numbers(case_number or "")
    if not keys:
        # a kind that is not in the whitelist ("4290민별항고7"): accepted for the typed target only, glued form,
        # never for prose scanning; statute/unit words are rejected ("제92조의6", "2000만원1000")
        keys = [(norm_year(m.group(1)), m.group(2), int(m.group(3))) for m in _TARGET_FALLBACK_RE.finditer(case_number or "")
                if not _NOT_A_KIND_RE.fullmatch(m.group(2))][:1]
    if not keys:
        raise ValueError(
            f"사건번호를 해석할 수 없습니다: {case_number!r} (예: '94므1713', '2013므2250', '2018다248909')")
    return keys[0], keys[1:]


# ---------------------------------------------------------------------------
# text helpers
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"<br\s*/?>|</?p\s*/?>", re.I)


def clean(text: Any) -> str:
    """Upstream prose with <br/> removed and whitespace collapsed (characters otherwise unchanged)."""
    if not isinstance(text, str):
        return ""
    return re.sub(r"\s+", " ", _TAG_RE.sub(" ", text)).strip()


_ENTRY_RE = re.compile(
    r"(?:대법원|헌법재판소|[가-힣]{2,10}(?:지방법원|고등법원|법원|지원))\s*\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.")
# marker spellings seen in 참조판례 of 전원합의체 decisions: "(변경)", "(폐기)", "[폐기]", "(일부폐기)",
# "(공1993하, 3120, 변경)" (marker last inside a parenthesised info list), "(변경, 공1993…)",
# ": 본결정으로 변경" (marker after the cited case, no brackets)
_MARKER_RE = re.compile(
    r"[(\[【]\s*(?:[^()\[\]【】]{0,60}?[,，]\s*)?(?P<p>일부\s*)?(?P<m>변경|폐기)\s*(?:[,，][^()\[\]【】]{0,60})?[)\]】]"
    r"|(?P<q>본\s*(?:판결|결정)(?:에\s*의하여|으로))\s*(?P<m2>변경|폐기)(?!된|하지|되지|할\s*수|할\s*것|할\s*필요)")
# heading form: the entries after "변경된 판례" / "[본판결에 의하여 변경된 판결]" are the changed ones
# Only a real heading counts: bracketed, or a line of its own (the field's <br/> are kept as newlines for this).
_HEADING_RE = re.compile(
    r"[\[【]\s*(?:본\s*(?:판결|결정)에\s*의하여\s*)?변경된\s*(?:판례|판결|결정)\s*[\]】]"
    r"|(?m:^[ \t]*변경된[ \t]*(?:판례|판결|결정)[ \t]*$)")
_LIST_BREAK_RE = re.compile(r"/|[\[【]")        # section separator, [2] group marker or any other heading
_ENTRY_START_RE = re.compile(r"\s*(?:(?:대법원|헌법재판소|[가-힣]{2,10}(?:지방법원|고등법원|법원|지원))\s*)?\d{4}\.\s*\d{1,2}\.")
_SENT_END_RE = re.compile(r"다\.(?=\s|$)")
# explicit wording: measured on 180 en banc decisions, 135 of 137 case-naming sentences that match it sit
# next to a (변경) marker for the same case (the 2 others look like genuine omissions of the marker)
# The "…하는 바이다" family (#151) is the same declaration in older decisions: "…판결 등은 본 판결로서 모두 폐기하는
# 바이다" (75다634 of 62다836), "이를 변경 하는 바이다", "변경하기로 하는바" (하기로 already), "폐기키로 한다"; legal-db's
# extraction rules call it D4_하는바. Evidence only when the form ends the sentence (or "바이다," / "바입니다,"): not
# "…바이다라고 판시하였다", "바이고", "바이며", "하는 바와 같이", "하는 바 있다"; a connective "…하는바, …" is only a lead
# (fail-safe below). "변경하고자 한다" is a declaration (as on main), "변경하고자 하는 경우" is not.
_BAIDA_END = r"(?=\s*[.。]|\s*$)"
_BAIDA = (rf"하는\s*바(?:이다|입니다)?{_BAIDA_END}|하는\s*바(?:이다|입니다)(?=\s*[,，])|키로\s*한다")
_CHANGE_RE = re.compile(rf"(?:변경|폐기)\s*(?:하기로|한다|하고(?!자)|하고자\s*한다|하며|{_BAIDA})")
_CHANGE_MAIN_RE = re.compile(r"(?:변경|폐기)\s*(?:하기로|한다|하고|하며)")      # main 94b29a6's wording
# softer wording ("변경함이 상당하다", "변경하는 것이 타당하다", "폐기된다"): zero occurrences in those 180
# decisions, so its precision is unmeasured; a sentence naming the case with it is a lead, not evidence
_SOFT_CHANGE_RE = re.compile(
    r"(?:변경|폐기)\s*함이\s*(?:상당|타당)하다|(?:변경|폐기)\s*하는\s*것이\s*(?:상당|타당)하다"
    r"|(?:변경|폐기)\s*(?:된다|되어야\s*한다)")
# the deciding court's own declaration ("... 변경한다", "... 변경하기로 한다"), not a narrative about another
# decision ("위 전원합의체 판결은 ... 변경하였다", "... 폐기함으로써")
_DECLARE_RE = re.compile(
    rf"(?:변경|폐기)\s*(?:하기로\s*한다|한다|하기로\s*하는\s*바(?:이다|입니다)?(?=\s*[.,，。]|\s*$)|{_BAIDA})"
    # an implicit change: 2018다248909 never says "88다카16867을 변경한다" but "위와 같은 견해는 더 이상 유지하기 어렵다"
    r"|더\s*이상\s*(?:유지하기\s*어렵|유지할\s*수\s*없|유지될\s*수\s*없)")

# 다수의견 / 별개의견 / 반대의견 / 보충의견 headings: "[대법관 X의 반대의견]", "대법관 X의 별개의견은",
# "다수의견에 대한 대법관 X의 보충의견". The text after a minority heading is a minority opinion until a
# "[다수의견]" heading.
# Older decisions write "대법원판사 X의 소수의견은 다음과 같다" (#151 review).
_NAME = r"(?:대법관|대법원\s*판사)\s*[가-힣]{2,4}(?:\s*(?:[,，ㆍ·]|와|과|및)\s*[가-힣]{2,4})*"
_OPINION_HEAD_RE = re.compile(
    r"[\[【]\s*(?P<b>[^\]】]{0,60}?(?:다수|반대|별개|보충|소수)\s*의견[^\]】]{0,30}?)\s*[\]】]"
    rf"|(?P<n>(?:다수\s*의견에\s*대한\s*)?{_NAME}의\s*(?:반대|별개|보충|소수)\s*의견)"
    r"|(?P<s>다수\s*의견에\s*대한\s*보충\s*의견)")


# a citing sentence that describes the prior case law (the view a later declaration may overrule), or a next
# sentence that rejects it (#146 re-review S1'): such a "… 등 참조" is not a plain supporting citation
# (#146 third review: used only to choose the wording of the generic_change hint, never to drop it)
_PRIOR_VIEW_RE = re.compile(r"(?:판시|견지|판단|해석|설시)하여\s*왔|보아\s*왔|판시한\s*바|판시하였|취지로\s*판시"
                            r"|종래|기존|그동안|이와\s*달리")
_REJECT_NEXT_RE = re.compile(r"(?:그러나|하지만)[^.]{0,120}?"
                             r"(?:유지하기\s*어렵|따르기\s*어렵|유지할\s*수\s*없|따를\s*수\s*없|타당하지\s*않)"
                             r"|유지될\s*수\s*없|찬성할\s*수\s*없|재검토|변경되어야")


def describes_prior_view(text: str, s: int, he: int, e: int) -> bool:
    """Does the sentence ``text[s:e]`` (the case number ends at ``he``) describe prior case law, or is the cited
    view rejected after it, in the same span or the next sentence? ``_SENT_END_RE`` does not end a sentence at
    "…왔다(… 등 참조).", so the rejection is often inside ``text[he:e]``. The span can run on into the
    declaration itself; that only gives the stronger wording (over-hints), never a dropped hint."""
    if _PRIOR_VIEW_RE.search(text, s, e):
        return True
    nxt = _SENT_END_RE.search(text, e)
    return bool(_REJECT_NEXT_RE.search(text[he:nxt.end() if nxt else len(text)]))


# the headings main recognised (no 대법원판사 / 소수의견): only used to keep main's evidence as a lead (#151 review)
_OPINION_HEAD_MAIN_RE = re.compile(
    r"[\[【]\s*(?P<b>[^\]】]{0,60}?(?:다수|반대|별개|보충)\s*의견[^\]】]{0,30}?)\s*[\]】]"
    r"|(?P<n>(?:다수\s*의견에\s*대한\s*)?대법관\s*[가-힣]{2,4}(?:\s*(?:[,，ㆍ·]|와|과|및)\s*[가-힣]{2,4})*의\s*(?:반대|별개|보충)\s*의견)"
    r"|(?P<s>다수\s*의견에\s*대한\s*보충\s*의견)")


def opinion_role(text: str, pos: int, heads: "re.Pattern" = None) -> str:
    """'majority' or 'minority' for the text at ``pos`` (default majority when no heading precedes)."""
    role = "majority"
    for m in (heads or _OPINION_HEAD_RE).finditer(text, 0, pos):
        b = m.group("b")
        if b is not None:
            role = "majority" if ("다수" in b and not re.search(r"반대|별개|보충|소수", b)) else "minority"
        else:
            role = "minority"
    return role


_LIST_FILLER_RE = re.compile(
    # "… 판결 등은 본 판결로서 모두 폐기하는 바이다", "… 판결 ; 1976.5.11. 선고 75도823 판결 등의 판례는" (#151; first, so that
    # "등" alone does not win)
    r"(?:본|이)\s*판결\s*로[서써]|등의\s*판례|대법원|헌법재판소|\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.?|선고|고지|자|판결|결정|전원합의체|등|및|와|과|또는|각|[,，;·ㆍ()\s]"
    r"|공\d{2,4}[상하]?[,\s\d]*|집\d[\d\-①②]*"
    # the closing clause of a declaration that lists the cases first: "… 판결 등을 비롯한 같은 취지의 판결들은 이 판결의
    # 견해에 배치되는 범위 내에서 이를 모두 변경하기로 한다", "… 판결과 그 밖에 이 판결의 견해와 다른 대법원 판결들은 모두
    # 이 판결의 견해에 배치되는 범위 안에서 이를 변경하기로 한다"
    r"|그\s*밖에|비롯한|같은|취지의|취지|이\s*판결의|이\s*판결|견해와|견해에|견해|다른|판례들|판결들|결정들|배치되는|범위|내에서|안에서|이를|모두|들|을|를|은|는")


_BY_THIS_DECISION_RE = re.compile(r"(?:본|이)\s*판결\s*로[서써]")
# the case is set apart, not changed: "A 판결은 이 사건에 적절한 선례가 될 수 없고, …" (85도1367 on 68도754)
_DISTINGUISH_RE = re.compile(r"적절한\s*선례가\s*될\s*수\s*없|사안을\s*달리(?!\s*하지\s*아니)|사안이\s*달라"
                             r"|적절하지\s*아니하고")


def change_ties_to_case(text: str, hs: int, he: int, change_start: int) -> bool:
    """Is the 변경 wording at ``change_start`` about the case mentioned at ``hs:he``?

    When another case number sits between them, it counts as a list ("A 판결, B 판결은 변경한다")
    only if nothing but citation filler separates the case numbers; otherwise the wording belongs to
    the later case ("A 판결은 유지하되 B 판결은 변경한다").
    """
    mid = text[he:change_start]
    others = [m for m in CASE_RE.finditer(mid)]
    if not others:
        return True
    # "본/이 판결로서" closes the list before the verb; between two case numbers it is not filler ("A과 본 판결로서 B")
    if _BY_THIS_DECISION_RE.search(mid, 0, others[-1].start()):
        return False
    rest = mid
    for m in reversed(others):
        rest = rest[:m.start()] + " " + rest[m.end():]
    rest = _LIST_FILLER_RE.sub("", rest)
    return rest in ("", "은", "는", "을", "를", "도")      # the subject/object particle of the last case in the list
# right after the closing parenthesis of a citation list: ", 이러한 견해는 폐기한다" / "위와 같은 견해는 이로써 변경한다"
_PAREN_VIEW_RE = re.compile(
    r"\s*[,，]?\s*(?:이러한|이와\s*같은|위와\s*같은|그러한)\s*(?:견해|입장|판단|법리|해석|판시)(?:는|은|를|을)?\s*(?:이로써\s*)?"
    rf"(?:변경|폐기)\s*(?:하기로\s*한다|한다|하기로\s*하는\s*바(?:이다|입니다)?(?=\s*[.,，。]|\s*$)|{_BAIDA})")
# "… 판결 중 이 부분은 폐기하기로 한다" / "일부 변경한다": only part of the decision is changed
_PARTIAL_BEFORE_RE = re.compile(r"(?:(?:이|그|위)\s*부분(?:은|에\s*한(?:하여|해))?|일부(?:를|는|은)?)\s*(?:이를\s*)?$")
_NEGATED_RE = re.compile(r"(변경|폐기)\s*(?:할\s*필요가?\s*없|하지\s*(?:아니|않)|할\s*수\s*없|할\s*이유가?\s*없|(?:하고\s*있는|한|하는)\s*것(?:이|은)\s*아니)")
_GENERIC_RE = re.compile(r"(?:대법원|판결|판례|견해|결정|선례|법리)")


# fail-safe (#151): a declaration verb the explicit rules did not read. Broader than _CHANGE_RE (any present-tense
# declaration form, no tie to this case required), but it must follow the case number in its sentence, be the
# majority's, not be negated itself, and have a precedent word (판결/판례/견해/…/이를) shortly before it, so that
# "취업규칙을 변경하고" or "폐기물" does not count. A hit is only a lead (possible_overruling_needs_review), never evidence.
# Review of cd469be: it is also not raised for a supporting citation ("… 등 참조"), past the citation's closing
# "…)." (the next sentence is not this one), when the case is kept or set apart before the verb, when the case only
# qualifies another subject ("위 A 판결을 인용한 판례들은"), or when the verb is reported speech ("…폐기하여야 한다는").
_BROAD_CHANGE_RE = re.compile(
    r"(?:변경|폐기)(?![물금등절신허])\s*(?:하기로|키로|하고(?!자)|하고자\s*한다|하는\s*바(?:이다|입니다)?(?!와|가|를|에|로|\s*(?:있|없))"
    r"|한다|합니다|하며|함(?!으로써|에|이\s*없)|하여야|되어야|하여\s*(?:변경|폐기))")
_PREC_OBJECT_RE = re.compile(r"판결|판례|견해|의견|결정|입장|법리|판시|선례|이를|이것을")
# the case is kept, or the court says it need not be changed, between the case and the verb
_NOT_KEPT = r"(?!\s*(?:할|될)\s*수\s*없|\s*하기\s*어려|\s*되기\s*어려|\s*할\s*필요가?\s*없|\s*될\s*필요가?\s*없)"
_KEEP_GAP_RE = re.compile(r"유지하기로|유지하되|유지하고(?!\s*있)|유지한다|그대로\s*유지" + _NOT_KEPT
                          + r"|(?:변경|폐기)할\s*필요를\s*느끼지\s*않|"
                          + _DISTINGUISH_RE.pattern)
# a clause ends or a modifier starts between this case and the next case number before the verb, so the verb belongs
# to the later case ("A 판결은 … 적절한 선례가 될 수 없고, B 판결은 폐기한다"); list filler ("판결 및", "판결을 비롯하여,")
# does not end a clause
_CLAUSE_GAP_RE = re.compile(r"(?:하|되|있|없|않|아니하|이)고\s*[,，]?\s|[가-힣]며\s*[,，]|하되|으나|수\s*없고|이므로|하므로"
                            r"|정당하다고"
                            r"|(?:인용|원용)한|한\s*바\s*있는|들고\s*있는")
# the case only qualifies the subject: "위 A 판결을 인용한 판례들은 모두 폐기한다" (the citing decisions are changed)
_MODIFIER_AFTER_RE = re.compile(r"\s*호?\s*(?:판결|결정)?\s*(?:을|를|에서)?\s*(?:인용|원용)(?:한|하는|하여)")
# reported speech or a question after the verb: "폐기하여야 한다는 것이나", "폐기하는 바이라고 할 수는 없다",
# "변경한다고 판시하였다", "변경하여야 할 것인지", "폐기키로 한 견해"
_REPORTED_AFTER_RE = re.compile(
    r"\s*(?:한다|이다|이)?\s*(?:라고|라는|다고|다는)|\s*한다\s*(?:고|는)|(?:고|는)\s|이라|\s*할\s*(?:것인지|지\s)"
    r"|\s*한\s+(?!다)|\s*하는\s*바와")
_UNANIMOUS_RE = re.compile(r"\s*(?:한다)?는\s*것이\s*[^.]{0,40}?일치된\s*의견")
# a citation that the court follows: "…당원의 판례인 바(… 판결등) 원심이 …", "…견해이다(… 판결 등)."
_FOLLOWED_VIEW_BEFORE_RE = re.compile(r"(?:판례|견해|입장|법리)(?:인\s*바|이다|이며)\s*$")


def _reported(text: str, end: int) -> bool:
    return bool(_REPORTED_AFTER_RE.match(text, end)) and not _UNANIMOUS_RE.match(text, end)


def _cited_as_followed_view(text: str, hs: int) -> bool:
    """Is the case inside a parenthesis opened right after "…판례인 바" / "…판례이다" / "…견해이다"?"""
    op = text.rfind("(", max(0, hs - 300), hs)
    if op < 0 or text.rfind(")", op, hs) >= 0:
        return False
    return bool(_FOLLOWED_VIEW_BEFORE_RE.search(text, max(0, op - 20), op))


_CITATION_CLOSE_RE = re.compile(r"\)\s*[.。](?=\s|$)")
_VIEW_SUBJECT_RE = re.compile(r"(?:이러한|이와\s*같은|위와\s*같은|그러한)\s*(?:견해|입장|판단|법리|해석|판시)")


def unparsed_change_verb(text: str, hs: int, he: int, e: int) -> Optional["re.Match"]:
    """First declaration verb about the case at ``hs:he`` in the rest of its sentence (``text[he:e]``) that the
    explicit rules may have missed (see the comments above for what is excluded)."""
    close = _CITATION_CLOSE_RE.search(text, he, e)
    if close:
        e = close.start()
    if _MODIFIER_AFTER_RE.match(text, he):
        return None
    for m in _BROAD_CHANGE_RE.finditer(text, he, e):
        if _NEGATED_RE.match(text, m.start()) or _reported(text, m.end()):
            continue
        if not _PREC_OBJECT_RE.search(text, max(he, m.start() - 20), m.start()):
            continue
        if _KEEP_GAP_RE.search(text, he, m.start()):
            return None
        nxt = CASE_RE.search(text, he, m.start())
        # exception: prior views cited in parentheses, then discarded together ("…견해를 표명한 바 있고(A 판결등), 또
        # … 바 있으나(B 판결 등), 이러한 견해는 폐기하기로 한다", 82다708 on 66다2049)
        cited_view = (text.rfind("(", max(0, hs - 120), hs) > text.rfind(")", max(0, hs - 120), hs)
                      and _VIEW_SUBJECT_RE.search(text, max(he, m.start() - 20), m.start()))
        if nxt and not cited_view and _CLAUSE_GAP_RE.search(text, he, nxt.start()):
            return None
        return m
    return None


def _quote_with_verb(text: str, s: int, e: int, hs: int, vend: int) -> str:
    """Verbatim quote of the sentence that keeps both the case number and the declaration verb when it can."""
    if e - s <= QUOTE_MAX:
        return text[s:e].strip()
    lo = max(s, hs - 60)
    if vend - lo > QUOTE_MAX:
        lo = vend - QUOTE_MAX + 20
    hi = min(e, max(vend + 20, lo + QUOTE_MAX))
    return ("…" if lo > s else "") + text[lo:hi].strip() + ("…" if hi < e else "")


def reference_entries(ref: str) -> list[tuple[int, int]]:
    """Spans of the individual entries of a 참조판례 string (split at 'court date.' starts)."""
    starts = [m.start() for m in _ENTRY_RE.finditer(ref)]
    if not starts:
        return [(0, len(ref))] if ref else []
    if starts[0] > 0:
        starts.insert(0, 0)  # leading entry without a court prefix ("2006. 6. 22. 자 2004스42 ...")
    return list(zip(starts, starts[1:] + [len(ref)]))


def _sentence_around(text: str, start: int, end: int) -> tuple[int, int]:
    s = 0
    for m in _SENT_END_RE.finditer(text, 0, start):
        s = m.end()
    m = _SENT_END_RE.search(text, end)
    e = m.end() if m else len(text)
    return s, e


def _quote(text: str, s: int, e: int, hit: Optional[tuple[int, int]] = None) -> str:
    seg = text[s:e].strip()
    if len(seg) <= QUOTE_MAX:
        return seg
    # keep a verbatim window around the case-number mention
    if hit:
        lo = max(s, hit[0] - QUOTE_MAX // 3)
        return ("…" if lo > s else "") + text[lo:lo + QUOTE_MAX].strip() + "…"
    return seg[:QUOTE_MAX] + "…"


def _heading_start(ref: str, pos: int) -> int:
    """Start of the "변경된 판례" heading whose list runs over ``pos`` (-1 if none).

    The entries must follow the heading directly; the list ends at any "/", any "[...]" group marker or other
    heading, so nothing after a separator is ever swept in."""
    start, end = -1, -1
    for m in _HEADING_RE.finditer(ref, 0, pos):
        start, end = m.start(), m.end()
    if start < 0 or not _ENTRY_START_RE.match(ref, end):
        return -1
    if _LIST_BREAK_RE.search(ref, end, pos):
        return -1
    return start


def _in_changed_heading(ref: str, pos: int) -> bool:
    return _heading_start(ref, pos) >= 0


def _paren_view_ok(text: str, sent_start: int, hs: int, close: int, view: "re.Match") -> bool:
    """The case must sit inside the parenthesis (the one that says 참조) that ``close`` ends, and the sentence must be
    the court's own, not quoted lower-court text ("'… 참조), 이러한 견해는 폐기한다'는 원심의 판단")."""
    depth, opener = 0, -1
    for i in range(close, sent_start - 1, -1):
        c = text[i]
        if c == ")":
            depth += 1
        elif c == "(":
            depth -= 1
            if depth == 0:
                opener = i
                break
    if opener < 0 or opener > hs or "참조" not in text[opener:close]:
        return False
    before = text[sent_start:hs]
    if before.count("'") % 2 or before.count('"') % 2 or before.count("‘") > before.count("’") \
            or before.count("“") > before.count("”"):
        return False
    return not _QUOTED_VIEW_TAIL_RE.match(text, view.end(), min(len(text), view.end() + 30))


_QUOTED_VIEW_TAIL_RE = re.compile(r"\s*[’”'\"]?\s*(?:는|라는|라고|고|며)\s*(?:원심|제1심|항소심|판단|판시|주장|취지|논지|상고)")


def find_evidence(fields: dict, key: CaseKey) -> dict:
    """Evidence that the decision whose fields are given changes the case ``key``.

    ``fields`` maps 참조판례 / 판시사항 / 판결요지 / 판례내용 to the upstream strings.
    Returns ``{"explicit": [...], "cited": [...], "generic_change": [...]}`` where every item has
    ``field`` and a verbatim ``quote``.
    """
    explicit: list[dict] = []
    cited: list[dict] = []
    soft: list[dict] = []
    unparsed: list[dict] = []
    seen: set = set()

    raw_ref = fields.get("참조판례")
    # <br/> kept as newlines so a heading on a line of its own can be told from prose; quotes show spaces
    ref = clean(raw_ref) if not isinstance(raw_ref, str) else "\n".join(
        re.sub(r"[ \t\r\f\v]+", " ", ln).strip() for ln in re.sub(r"<br\s*/?>|</?p\s*/?>", "\n", raw_ref, flags=re.I).split("\n")
        if ln.strip())
    for hs, he in case_mentions(ref, key):
        for es, ee in reference_entries(ref):
            if es <= hs < ee:
                entry = ref[es:ee]
                tail = entry[hs - es:]
                # the marker must follow this case's own text, before another case number begins
                after = tail[(he - hs):]
                other = CASE_RE.search(after)
                limit = other.start() if other else len(after)
                mk = _MARKER_RE.search(after[:limit])
                item = {"field": "참조판례", "quote": re.sub(r"\s+", " ", entry).strip().rstrip(",").strip()}
                if mk:
                    word = mk.group("m") or mk.group("m2")
                    item["marker"] = mk.group(0) if mk.group("q") else f"({'일부' if mk.group('p') else ''}{word})"
                    item["marker_text"] = mk.group(0)
                    item["partial"] = bool(mk.group("p"))
                    explicit.append({**item, "evidence": "explicit_marker"})
                elif _in_changed_heading(ref, hs):
                    item["marker"] = "(변경된 판례 목록)"
                    item["marker_text"] = re.sub(r"\s+", " ", _HEADING_RE.match(ref, _heading_start(ref, hs)).group(0)).strip()
                    item["partial"] = False
                    explicit.append({**item, "evidence": "explicit_marker"})
                else:
                    cited.append(item)
                break

    generic: list[dict] = []
    for field in ("판시사항", "판결요지", "판례내용"):
        text = clean(fields.get(field))
        if not text:
            continue
        for hs, he in case_mentions(text, key):
            s, e = _sentence_around(text, hs, he)
            sent = text[s:e]
            # "(… 판결 등 참조)" cites a case as support; a bare "(… 판결 등)" after "…입장을 견지하여
            # 왔다" cites the position being departed from
            tail = text[he:he + 300]
            close = tail.find(")")
            supportive_main = "참조" in (tail[:close + 1] if close >= 0 else tail[:60])
            supportive = supportive_main or _cited_as_followed_view(text, hs)
            # the change wording must come after the case number in the same sentence and be about
            # this case, not a later one in the same sentence
            change_after = next((c for c in _CHANGE_RE.finditer(text, he, e)
                                 if change_ties_to_case(text, hs, he, c.start())), None)
            # main's own wording (no 바이다 forms): what main could have read as evidence
            raw_change = next((c for c in _CHANGE_MAIN_RE.finditer(text, he, e)
                               if change_ties_to_case(text, hs, he, c.start())), None)
            if change_after and (_MODIFIER_AFTER_RE.match(text, he) or _reported(text, change_after.end())
                                 or _KEEP_GAP_RE.search(text, he, change_after.start())):
                # "위 A 판결을 인용한 판례들은 모두 폐기하는 바이다" (A is not the target), "…변경한다고 판시하였다",
                # "…폐기하기로 한 견해" (reported, not declared), "A 판결은 적절한 선례가 될 수 없고, …" (set apart)
                change_after = None
            role = opinion_role(text, hs)
            # what main read as evidence (#151 review design rule): an exclusion added here (above, the 판례인 바
            # supportive form, the 대법원판사/소수의견 headings) may turn it into a lead, never into nothing
            main_evidence = bool(raw_change and not supportive_main and not _NEGATED_RE.search(sent)
                                 and opinion_role(text, hs, _OPINION_HEAD_MAIN_RE) == "majority")
            soft_after = next((c for c in _SOFT_CHANGE_RE.finditer(text, he, e)
                               if change_ties_to_case(text, hs, he, c.start())), None)
            # "(… 1982. 12. 28. 선고 81다카545 판결 … 각 참조), 이러한 견해는 폐기한다": the parenthesis lists the
            # decisions that expressed the position, the next clause discards that position
            paren_view = None
            for pm in re.finditer(r"\)", tail):
                if _SENT_END_RE.search(tail[:pm.start()]):
                    break
                cp = he + pm.end()
                paren_view = _PAREN_VIEW_RE.match(text, cp, min(len(text), cp + 80))
                if paren_view and not _paren_view_ok(text, s, hs, he + pm.start(), paren_view):
                    paren_view = None
                if paren_view or re.match(r"\s*[.。]", tail[pm.end():pm.end() + 3]):
                    break          # matched, or this parenthesis ends its sentence: never look past it
            if paren_view and not _NEGATED_RE.search(text[he:e]) and role == "majority":
                q = _quote(text, s, e, (hs, he))
                if (field, s) not in seen:
                    seen.add((field, s))
                    explicit.append({"field": field, "quote": q, "evidence": "explicit_sentence",
                                     "pattern": "cited_in_parenthesis_then_view_changed"})
            elif change_after and not supportive and not _NEGATED_RE.search(sent) and role == "majority":
                q = _quote(text, s, e, (hs, he))
                if (field, s) not in seen:
                    seen.add((field, s))
                    explicit.append({"field": field, "quote": q, "evidence": "explicit_sentence",
                                     "partial": bool(_PARTIAL_BEFORE_RE.search(text[max(he, change_after.start() - 25):change_after.start()]))})
            elif soft_after and not supportive and not _NEGATED_RE.search(sent) and role == "majority":
                soft.append({"field": field, "quote": _quote(text, s, e, (hs, he))})
            else:
                cited.append({"field": field, "quote": _quote(text, s, e, (hs, he)), "supporting": supportive,
                              "opinion": role, "change_wording_in_minority_opinion": bool(change_after and role == "minority"),
                              "prior_view": describes_prior_view(text, s, he, e)})
                verb = unparsed_change_verb(text, hs, he, e) if role == "majority" and not supportive else None
                if not verb and main_evidence:
                    verb = raw_change
                if verb:
                    unparsed.append({"field": field, "quote": _quote_with_verb(text, s, e, hs, verb.end()),
                                     "verb_text": verb.group(0)})
        if not generic:
            for m in _DECLARE_RE.finditer(text):
                s, e = _sentence_around(text, m.start(), m.end())
                sent = text[s:e]
                if (_NEGATED_RE.search(sent) or not _GENERIC_RE.search(sent) or parse_case_numbers(sent)
                        or opinion_role(text, m.start()) != "majority"):
                    continue
                generic.append({"field": field, "quote": _quote(text, s, e, (m.start(), m.end()))})
                break
    return {"explicit": explicit, "cited": cited, "generic_change": generic, "soft": soft, "unparsed_change": unparsed}


# ---------------------------------------------------------------------------
# declaration_quote (#160): the change-declaration sentence of a decision already read, for a 확인 필요 answer
# ---------------------------------------------------------------------------

DECLARATION_QUOTE_MAX = 600
_DQ_FIELDS = ("판시사항", "판결요지", "판례내용")     # never 참조판례: a list entry is not a declaration sentence
# a sentence ends at the status rules' "다." and also at a citation's closing ")." (the status rules' splitter runs
# "…왔다(A 판결 등 참조). 이러한 견해는 폐기한다." together; for this field the next sentence must not count), also with
# no space after it, a closing 」 before the period, or "참조)」"
_DQ_SENT_END_RE = re.compile(r"다\.(?=\s|$)|\)\s*[」』”’\"']?\s*[.。]|참조\s*\)\s*[」』”’\"']|。")
# a heading starts a new sentence (【이유】, a [1] group marker, an opinion heading such as [대법관 X의 반대의견])
_DQ_HEAD_RE = re.compile(r"【[^】]{0,60}】|\[\s*\d{1,2}\s*\]|\[[^\]]{0,60}의견[^\]]{0,30}\]")
# the change/폐기 verb: the fail-safe declaration forms (#151) and the soft forms; reported speech and negated forms
# are filtered below
_DQ_VERB_RE = re.compile(f"{_BROAD_CHANGE_RE.pattern}|{_SOFT_CHANGE_RE.pattern}")
_DQ_NEG_VERB_RE = re.compile(
    r"(?:변경|폐기)\s*(?:할\s*(?:것은|것이|것도)\s*아니|할\s*필요가?\s*없|하지\s*(?:아니|않|말)|할\s*수\s*없|할\s*이유가?\s*없"
    r"|(?:하고\s*있는|한|하는)\s*것(?:이|은)\s*아니|함이\s*없)")
# target_confirmed (review M1): the verb must be a sentence-final declaration, nothing but the end after it, so a
# negation, condition or question after the verb ("…하여야 하는지 여부(소극)", "…하여야 한다면", "…보기 어렵다") is false
# Rule revision 5 (review M4): the soft forms "…함이 상당(타당)하다" and "…되어야 한다" never confirm (reported content can
# span two sentences: "상고이유의 요지는 다음과 같다. A 판결은 폐기되어야 한다."); they give case_number_in_sentence only.
_DQ_FINAL_RE = re.compile(
    r"(?:변경|폐기)\s*(?:하기로\s*한다|한다|합니다|하기로\s*하는\s*바(?:이다|입니다)?|하는\s*바(?:이다|입니다)?|키로\s*한다)"
    r"\s*[.。]?\s*")
# review M1: a sentence whose subject is not the deciding court (the lower court, a party, the grounds of appeal or a
# minority opinion), anywhere before this case's number
_DQ_NOT_COURT_RE = re.compile(r"원심|제1심|항소심|상고이유|상고\s*논지|논지|소론|(?:반대|별개|보충|소수)\s*의견"
                              r"|원고|피고|상고인|신청인|청구인|검사")
# review M2/M3: the sentence around this case's number is read by a small grammar, not by a bag of allowed words.
#   prefix  = [connective] [종전의|기존의|위] citation-head            (before the first number of the run)
#   run     = number (citation-tail separator citation-head number)*   (a list joined by filler only)
#   tail    = citation-tail [list closer] particle [본 판결로서] [scope clause] [이를] [모두]   (up to the verb)
_DQ_DATE = r"\d{4}\.\s*\d{1,2}\.\s*\d{1,2}\.?"
_DQ_CITE_HEAD = rf"(?:\s*(?:대법원|대판|당원|헌법재판소))?(?:\s*{_DQ_DATE})?(?:\s*자)?(?:\s*선고)?\s*"
_DQ_CITE_TAIL = r"(?:\s*(?:전원합의체\s*)?(?:판결|결정))?(?:\s*\(\s*(?:공|집)\s*\d{2,4}[상하]?[\d,\s\-①②]*\))?"
_DQ_SEP = r"(?:\s*(?:[,，;·ㆍ]|및|과|와|또는|내지|등\s*(?:과|와|및)?))*"
_DQ_MID_GAP_RE = re.compile(_DQ_CITE_TAIL + _DQ_SEP + _DQ_CITE_HEAD)
_DQ_PREFIX_RE = re.compile(r"\s*(?:(?:그러므로|따라서|그렇다면|이와\s*달리|결국|이에|그리고)\s*[,，]?\s*)?"
                           r"(?:(?:종전의|기존의|위)\s*)?" + _DQ_CITE_HEAD)
_DQ_KIND_PL = r"\s*(?:대법원\s*)?(?:판결|판례|결정)들"
_DQ_CLOSER = (r"\s*등(?:\s*의\s*판례)?"                                                   # "… 판결 등(의 판례)"
              rf"|\s*(?:을|를)\s*비롯한\s*(?:이와\s*)?같은\s*취지의{_DQ_KIND_PL}"             # "… 판결을 비롯한 같은 취지의 판결들"
              rf"|\s*등\s*(?:과|와)?\s*(?:이와\s*)?같은\s*취지의{_DQ_KIND_PL}"                # "… 판결 등(과) 같은 취지의 판결들"
              rf"|\s*(?:및|과|와)\s*(?:이와|그와)\s*같은\s*취지의{_DQ_KIND_PL}"               # "… 판결 및 이와 같은 취지의 판결들"
              rf"|\s*(?:과|와|및)\s*그\s*밖에\s*(?:이|본)\s*판결의\s*견해와\s*다른{_DQ_KIND_PL}")
_DQ_LAST_GAP_RE = re.compile(
    _DQ_CITE_TAIL + rf"(?:{_DQ_CLOSER})?" + r"\s*(?:은|는|을|를|도)"
    r"(?:\s*(?:본|이)\s*판결\s*로[서써])?(?:\s*모두)?"
    r"(?:\s*(?:이|본)\s*판결의\s*견해에\s*(?:배치|저촉)되는\s*범위\s*(?:내|안)?에서)?(?:\s*이를)?(?:\s*모두)?\s*")
# review S1/S5/S6 (for this field only; opinion_role is unchanged): minority sections opened without the headings
# opinion_role reads. Inside one, the rest is minority until a bracket that is exactly [다수의견].
_DQ_MAJORITY_HEAD_RE = re.compile(r"[\[【]\s*다수\s*의견\s*[\]】]")
_DQ_STRONG_HEAD_END_RE = re.compile(r"(?:【[^】]{0,60}】|[\[【]\s*다수\s*의견\s*[\]】])$")
_DQ_JUDGE = r"대법(?:원장|관|원\s*판사)\s*(?!전원)[가-힣]{1,4}"
_DQ_JUDGES = rf"{_DQ_JUDGE}(?:\s*(?:[,，ㆍ·]|과|와|및)\s*(?:{_DQ_JUDGE}|[가-힣]{{1,4}}))*"
_DQ_MINORITY_HEAD_RE = re.compile(
    r"(?:[가-힣]{2,4}\s*(?:은|는)\s*)?다음과\s*같(?:은|이)\s*(?:반대|별개|보충|소수)\s*의견"
    r"|아래와\s*같은\s*(?:반대|별개|보충|소수)\s*의견"
    r"|의견을[^.]{0,20}?(?:밝|개진|표시|낸)"                                # review S8: "…의 의견을 다음과 같이 밝힌다"
    r"|의\s*의견은\s*다음과\s*같다"                                          # review S8
    r"|(?:^|[\]】]|\d+\.)\s*(?:반대|별개|소수|보충)\s*의견\s*(?:은|는|:)"   # bare heading: field start, after a heading/number
    r"|【\s*대법(?:원장|관|원\s*판사)[^】]{0,40}의견\s*】"
    # review S8: 대법원장 among the names; names of 1-4 letters (opinion_role reads 2-4) joined by , ㆍ 과 와 및
    rf"|{_DQ_JUDGES}의\s*(?:반대|별개|보충|소수)\s*의견"
    rf"|{_DQ_JUDGES}\s*의?\s*의견\s*:"
    rf"|{_DQ_JUDGES}의\s*의견(?!\s*[이은을에과와으도가])")


def _dq_role(text: str, pos: int) -> str:
    """'majority' or 'minority' at ``pos`` for this field: the minority headings of :func:`opinion_role` and of
    ``_DQ_MINORITY_HEAD_RE`` open a minority section; only an exact ``[다수의견]`` bracket returns to the majority (a
    bracket such as "[다수의견의 문제점]" inside a dissent does not). The last heading before ``pos`` decides."""
    events = [(m.start(), "majority") for m in _DQ_MAJORITY_HEAD_RE.finditer(text, 0, pos)]
    for m in _OPINION_HEAD_RE.finditer(text, 0, pos):
        b = m.group("b")
        if b is None or re.search(r"반대|별개|보충|소수", b):
            events.append((m.start(), "minority"))
    events += [(m.start(), "minority") for m in _DQ_MINORITY_HEAD_RE.finditer(text, 0, pos)]
    return max(events)[1] if events else "majority"


def _dq_gap_ok(text: str, he: int, vs: int) -> bool:
    """Review M2: only citation filler between case numbers (``_DQ_MID_GAP_RE``), and the citation tail, a list closer,
    a particle, "본 판결로서", the scope clause, 이를 and 모두 between the last case number and the verb."""
    parts, at = [], he
    for m in CASE_RE.finditer(text, he, vs):
        parts.append(text[at:m.start()])
        at = m.end()
    last = text[at:vs]
    return (all(_DQ_MID_GAP_RE.fullmatch(p) for p in parts) and bool(_DQ_LAST_GAP_RE.fullmatch(last)))


def _dq_prefix_ok(text: str, s: int, tokens: list, i: int) -> bool:
    """Review M3: the part of the sentence before the run of case numbers holding ``tokens[i]`` (numbers joined by
    citation filler only) is a connective, "종전의/기존의/위" and a citation head, nothing else."""
    j = i
    while j > 0 and _DQ_MID_GAP_RE.fullmatch(text, tokens[j - 1].end(), tokens[j].start()):
        j -= 1
    return bool(_DQ_PREFIX_RE.fullmatch(text, s, tokens[j].start()))


def _dq_sentence(text: str, pos: int, lo: int = 0) -> tuple[int, int]:
    """(start, end) of the sentence around ``pos`` (see ``_DQ_SENT_END_RE``), starting after the last bracketed
    heading before ``pos``."""
    s = lo
    for m in _DQ_SENT_END_RE.finditer(text, lo, pos):
        s = m.end()
    for m in _DQ_HEAD_RE.finditer(text, s, pos):
        s = m.end()
    m = _DQ_SENT_END_RE.search(text, pos)
    return s, (m.end() if m else len(text))


def _dq_verb_ok(text: str, v: "re.Match", s: int) -> bool:
    """A change/폐기 verb that declares: not negated, not reported speech, a precedent word shortly before it, and in
    the majority opinion."""
    return (not _DQ_NEG_VERB_RE.match(text, v.start()) and not _reported(text, v.end())
            and bool(_PREC_OBJECT_RE.search(text, max(s, v.start() - 20), v.start()))
            and _dq_role(text, v.start()) == "majority")


def _dq_confirms_target(text: str, s: int, e: int, keys: set) -> bool:
    """DESIGN (78) as tightened by the review: does the sentence ``text[s:e]`` itself name this case as the object of
    its change verb? True only when a token whose parsed key equals one of ``keys`` (any number of a joined case) is
    followed by a sentence-final declaration (``_DQ_FINAL_RE``, nothing after it but the end), the gap between them
    passes the whitelist (:func:`_dq_gap_ok`, so no negation, keep, basis, standard or exception wording can sit
    there), the part before the token's run of case numbers passes the prefix whitelist (:func:`_dq_prefix_ok`; the
    ``_DQ_NOT_COURT_RE`` blacklist is kept as well) and both are in the majority opinion (:func:`_dq_role`). Anything
    else, including a number only implied by "등", is False."""
    seg = text[s:e]
    # a sentence cut off at a citation's ")." / "참조)」" or at a "[n]" marker may be the tail of a longer sentence
    # (whose subject is not known): only a sentence after the field start, "다.", "。", a 【…】 heading or [다수의견]
    # can name the case
    prev = text[:s].rstrip()
    if prev and not (prev.endswith(("다.", "。")) or _DQ_STRONG_HEAD_END_RE.search(prev)):
        return False
    tokens = list(CASE_RE.finditer(text, s, e))
    for i, m in enumerate(tokens):
        year, kind = norm_year(m.group(1)), m.group(2)
        nums = [int(m.group(3))] + [int(n) for n in _NUM_RE.findall(m.group(4) or "")]
        if not any((year, kind, n) in keys for n in nums):
            continue
        hs, he = m.start(), m.end()
        if (_dq_role(text, hs) != "majority" or _DQ_NOT_COURT_RE.search(text, s, hs)
                or not _dq_prefix_ok(text, s, tokens, i)):
            continue
        for v in _DQ_VERB_RE.finditer(text, he, e):
            fin = _DQ_FINAL_RE.match(text, v.start())
            if not fin or fin.end() < s + len(seg.rstrip()) or not _dq_verb_ok(text, v, he):
                continue
            if _dq_gap_ok(text, he, v.start()):
                return True
    return False


def _dq_anchor(quote: Any) -> str:
    """The first 30 characters of an existing quote (its leading "…" dropped), to find its sentence again."""
    q = re.sub(r"\s+", " ", quote).strip().lstrip("…").strip() if isinstance(quote, str) else ""
    return q[:30]


def declaration_quote(fields: dict, keys: Iterable[CaseKey], source_id: Any, anchor: Optional[tuple] = None
                      ) -> Optional[dict]:
    """``{text, truncated, source_id, field, case_number_in_sentence, target_confirmed}`` for the decision whose
    prec_service ``fields`` were already read, or None when it has no majority change-declaration sentence. No upstream
    call.

    Candidates are majority sentences of 판시사항/판결요지/판례내용 (``anchor``'s field first) with a declaring change/폐기
    verb (:func:`_dq_verb_ok`) or a generic declaration (``_DECLARE_RE``, as for ``generic_change``). The one quoted is
    the first the strict rule confirms (:func:`_dq_confirms_target`), else the one holding ``anchor`` (``(field, quote)``
    of the lead's own fragment), else the first that holds this case's number, else the first. ``text`` is verbatim
    (the upstream string with <br/> removed and whitespace collapsed); over :data:`DECLARATION_QUOTE_MAX` characters it
    is cut around the verb (``…`` marks a cut) and ``truncated`` is true. ``case_number_in_sentence``: a whole token of
    this case is in the quoted text. ``target_confirmed``: the strict rule says the sentence declares this case changed;
    false when truncated or when the number is not in the quoted text."""
    keys = set(keys)
    pref = anchor[0] if anchor and anchor[0] in _DQ_FIELDS else None
    order = ([pref] if pref else []) + [f for f in _DQ_FIELDS if f != pref]
    snippet = _dq_anchor(anchor[1]) if anchor else ""
    cands: list[dict] = []
    for field in order:
        text = clean(fields.get(field))
        if not text:
            continue
        seen: set = set()
        hits = [(v.start(), v.end()) for v in _DQ_VERB_RE.finditer(text) if _dq_verb_ok(text, v, 0)]
        for m in _DECLARE_RE.finditer(text):
            s, e = _dq_sentence(text, m.start())
            if (not _DQ_NEG_VERB_RE.search(text, s, e) and _GENERIC_RE.search(text, s, e)
                    and _dq_role(text, m.start()) == "majority"):
                hits.append((m.start(), m.end()))
        at = text.find(snippet) if snippet and field == pref else -1
        for vs, ve in sorted(hits):
            s, e = _dq_sentence(text, vs)
            if s in seen:
                continue
            seen.add(s)
            cands.append({"field": field, "text": text, "s": s, "e": e, "vend": ve,
                          "confirmed": _dq_confirms_target(text, s, e, keys),
                          "anchored": at >= 0 and s <= at < e,
                          "token": any(k in keys for k in parse_case_numbers(text[s:e]))})
    if not cands:
        return None
    c = (next((c for c in cands if c["confirmed"]), None) or next((c for c in cands if c["anchored"]), None)
         or next((c for c in cands if c["token"]), None) or cands[0])
    text, s, e = c["text"], c["s"], c["e"]
    seg = text[s:e].strip()
    truncated = len(seg) > DECLARATION_QUOTE_MAX
    if truncated:   # keep the verb and as much before it as fits
        n = DECLARATION_QUOTE_MAX - 2
        hi = min(e, c["vend"] + 40)
        lo = max(s, hi - n)
        hi = min(e, lo + n)
        seg = ("…" if lo > s else "") + text[lo:hi].strip() + ("…" if hi < e else "")
    # rule revision 4 (DESIGN (89)): a plain fact about the sentence (a whole token of this case, any key of a joined
    # number) next to the strict rule's verdict. Rule revision 5 (review S9): over the FULL sentence, so a truncated
    # quote whose cut dropped the number still says the number is in its sentence (target_confirmed stays false)
    in_sentence = any(set(parse_case_numbers(m.group(0))) & keys for m in CASE_RE.finditer(text, s, e))
    return {"text": seg, "truncated": truncated, "source_id": _id(source_id), "field": c["field"],
            "case_number_in_sentence": bool(in_sentence),
            "target_confirmed": bool(in_sentence and c["confirmed"] and not truncated)}


# ---------------------------------------------------------------------------
# list rows
# ---------------------------------------------------------------------------

def _rows(parsed: dict) -> list[dict]:
    pr = parsed.get("prec", []) if isinstance(parsed, dict) else []
    if isinstance(pr, dict):
        pr = [pr]
    return [r for r in pr if isinstance(r, dict)]


def normalize_date(d: Any) -> str:
    return re.sub(r"\D", "", str(d or ""))[:8]


def is_en_banc(row: dict) -> bool:
    return "전원합의체" in (row.get("판결유형") or "")


def row_key(row: dict) -> Optional[CaseKey]:
    ks = parse_case_numbers(row.get("사건번호") or "")
    return ks[0] if ks else None


def brief(row: dict) -> dict:
    return {"case_number": row.get("사건번호", ""), "id": str(row.get("판례일련번호", "")),
            "decision_date": normalize_date(row.get("선고일자")), "decision_type": row.get("판결유형", ""),
            "court": row.get("법원명", ""), "case_name": clean(row.get("사건명"))}


# ---------------------------------------------------------------------------
# orchestration
# ---------------------------------------------------------------------------

SearchFn = Callable[[dict], dict]    # params -> {"total": int, "rows": [row, ...]}
ServiceFn = Callable[[str], Optional[dict]]  # 판례일련번호 -> PrecService fields (None = body unavailable)


def check_status(
    *,
    key: CaseKey,
    co_keys: list,
    case_text: str,
    search: SearchFn,
    service: ServiceFn,
    target_row: Optional[dict] = None,
    max_scan: int = DEFAULT_MAX_SCAN,
    max_pages: int = MAX_SEARCH_PAGES,
    bodies: Optional[dict] = None,
) -> dict:
    """Run the bounded scan. ``target_row`` is the list row of the target when already resolved.

    ``search``/``service`` count their own upstream calls; exceptions propagate (an upstream
    failure is never turned into "no overruling found"). ``bodies``, when given, receives 판례일련번호 -> fields of
    every candidate read (#160: :func:`declaration_quote` quotes from them without another call).
    """
    max_scan = max(1, min(int(max_scan), MAX_SCAN_LIMIT))
    target_date = normalize_date(target_row.get("선고일자")) if target_row else ""
    own_keys = {key, *co_keys}
    if target_row:
        own_keys |= set(parse_case_numbers(target_row.get("사건번호") or ""))

    forms = case_number_forms(key, (target_row or {}).get("사건번호"), case_text)
    # Quoted = phrase match. Unquoted, short numbers ("70도29") match on their parts: 6,403 rows
    # instead of 3. A joined "94므1713, 1720" citation still matches the phrase "94므1713".
    listed: list[dict] = []
    total = 0
    pages = 0
    query = forms[0]
    for qi, query in enumerate(forms):
        listed, total = [], 0
        for page in range(1, max_pages + 1):
            res = search({"query": f'"{query}"', "search": 2, "display": SEARCH_PAGE_SIZE, "page": page, "sort": "ddes"})
            pages += 1
            total = int(res.get("total") or 0)
            listed += res.get("rows") or []
            if len(listed) >= total or not res.get("rows"):
                break
        if total:
            break           # the other year form (94므1713 / 1994므1713) is tried only when this one finds nothing
    truncated_list = len(listed) < total

    def later(row: dict) -> bool:
        d = normalize_date(row.get("선고일자"))
        if target_date:
            return bool(d) and d > target_date
        rk = row_key(row)
        return bool(rk) and civil_year(rk[0]) >= civil_year(key[0])

    seen_cases: set = set()
    en_banc: list[dict] = []
    other_later: list[dict] = []
    for row in listed:
        rk = row_key(row)
        if rk in own_keys or (rk and rk in seen_cases):
            continue
        if rk:
            seen_cases.add(rk)
        if (row.get("법원명") or "대법원") != "대법원" or not later(row):
            continue
        (en_banc if is_en_banc(row) else other_later).append(row)

    # same case-kind (letter) first, then oldest first: the nearest overruler is the likeliest
    en_banc.sort(key=lambda r: ((row_key(r) or (0, "", 0))[1] != key[1], normalize_date(r.get("선고일자"))))
    to_scan, not_scanned = en_banc[:max_scan], en_banc[max_scan:]

    evidence: list[dict] = []
    leads: list[dict] = []
    cited_only: list[dict] = []
    scanned: list[dict] = []
    unscannable: list[dict] = []
    unreadable: list[dict] = []
    for row in to_scan:
        info = brief(row)
        try:
            fields = service(info["id"])
        except BodyUnreadable as e:
            unreadable.append({**info, "reason": str(e)})
            continue
        if fields is None:
            unscannable.append({**info, "reason": "body not served by the API (NOT_FOUND)"})
            continue
        scanned.append(info)
        if bodies is not None:
            bodies[info["id"]] = fields
        found = find_evidence(fields, key)
        for ev in found["explicit"]:
            evidence.append({**ev, "source": info,
                             "confidence": "high" if ev["evidence"] == "explicit_marker" and not ev.get("partial") else "medium"})
        if not found["explicit"] and found["soft"]:
            leads.append({"source": info, "cited_as": found["soft"][0], "wording": "soft_change_wording",
                          "generic_change": None})
        elif not found["explicit"] and (found["cited"] or found["generic_change"]):
            departed = [c for c in found["cited"] if c["field"] != "참조판례" and not c.get("supporting")]
            if found["generic_change"] and departed:
                leads.append({"source": info, "cited_as": departed[0], "generic_change": found["generic_change"][0]})
            elif found["unparsed_change"]:
                # fail-safe (#151): a sentence names this case and has a change/폐기 declaration verb the explicit
                # rules could not tie to it ("…판결 및 … 판결 등과 … 취지의 … 판결 등은 본 판결로서 모두 폐기하는 바이다").
                # A lead, not a hint on a clean result: the sentence is about this case, so the status must say 확인 필요.
                leads.append({"source": info, "cited_as": found["unparsed_change"][0],
                              "wording": "unparsed_change_declaration",
                              "generic_change": found["generic_change"][0] if found["generic_change"] else None})
            else:
                # generic_change (#146): a "…판결들은 … 변경하기로 한다" declaration naming no case may cover this
                # case, so it is always kept and the statement always asks to check it (fail-safe: opinion headings
                # and past-view wording cannot be read reliably enough to drop it). generic_change_cited_as_support:
                # the majority cites this case as plain support ("… 등 참조", prior_view false), which only softens
                # the wording. The status is unchanged.
                supported = any(c["field"] != "참조판례" and c.get("supporting") and c.get("opinion") == "majority"
                                and not c.get("prior_view") for c in found["cited"])
                generic = found["generic_change"][0] if found["generic_change"] else None
                cited_only.append({"source": info, "cited_as": found["cited"][0] if found["cited"] else None,
                                   "generic_change": generic,
                                   "generic_change_cited_as_support": bool(generic and supported)})

    target_unresolved = target_row is None
    incomplete = bool(truncated_list or not_scanned or unscannable or unreadable)
    if evidence:
        status = OVERRULED_FOUND
    elif leads:
        status = POSSIBLE
    elif target_unresolved:
        status = CASE_NOT_FOUND
    elif incomplete:
        status = INCOMPLETE
    else:
        status = NONE_FOUND

    scope = {
        "method": "prec_search(query=사건번호, search=2 본문 전문검색, 선고일 내림차순) -> 이후 대법원 전원합의체 판결만 prec_service로 본문 확인",
        "query": query,
        "search_rows_total": total,
        "search_rows_listed": len(listed),
        "search_pages_fetched": pages,
        "search_list_truncated": truncated_list,
        "later_en_banc_candidates": len(en_banc),
        "scanned": scanned,
        "not_scanned_en_banc": [brief(r) for r in not_scanned],
        "unscannable": unscannable,
        "unreadable": unreadable,
        "incomplete": incomplete,
        "target_resolved": not target_unresolved,
        "later_non_en_banc_citing_count": len(other_later),
        "later_non_en_banc_citing_not_scanned": [brief(r) for r in other_later[:5]],
        "target_date_known": bool(target_date),
        "max_scan": max_scan,
    }
    return {
        "overruling_status": status,
        "evidence": evidence,
        "leads": leads,
        "cited_without_change_marker": cited_only,
        "searched_scope": scope,
    }


def _incomplete_reasons(scope: dict) -> list[str]:
    reasons = []
    if scope.get("search_list_truncated"):
        reasons.append(f"인용 판결 목록 {scope['search_rows_total']}건 중 {scope['search_rows_listed']}건만 조회")
    if scope.get("not_scanned_en_banc"):
        reasons.append("읽지 않은 후보 전원합의체 판결 " + ", ".join(
            f"{c['case_number']}({c['decision_date']})" for c in scope["not_scanned_en_banc"][:5]))
    if scope.get("unscannable"):
        reasons.append("본문이 제공되지 않은 후보 " + ", ".join(c["case_number"] for c in scope["unscannable"]))
    if scope.get("unreadable"):
        reasons.append("본문을 해석하지 못한 후보 " + ", ".join(c["case_number"] for c in scope["unreadable"]))
    return reasons


_MARKERS = "((변경)/(폐기) 또는 같은 문장의 변경한다)"   # as CAVEATS[0]
# the scope of a clean scan (#146): what was checked and what must be checked apart, in positive wording
NONE_FOUND_SCOPE = ("확인 범위는 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결의 변경 표시입니다. "
                    "사건번호를 적지 않고 변경한 판결, 검색 색인에 없는 판결, 표기가 다른 인용·결합사건 뒤 번호만 인용한 판결, "
                    "하급심 파기·취소, 헌재 결정, 법령 개정에 따른 실효는 따로 확인해야 합니다.")
# a local dataset_check that disagrees with a clean or unfinished live scan (#146 review S1)
_DATASET_DISAGREES = ("dataset_only", "dataset_needs_check", "conflict_in_dataset")


# the next step of a 확인 필요 answer (#157): the call that opens the decision that would settle it
NEXT_STEP_MAX = 3
# fields prec_service(sections="summary") returns; wording in 판례내용 needs the body. sections="brief" is not used:
# it leaves out the middle of a body longer than about 9,000 characters, where a declaration can sit.
_SUMMARY_FIELDS = ("참조판례", "판시사항", "판결요지")
BODY_PAGE_CHARS = 20000
# a manual edge's basis_span counts characters of the dataset's own text, which may differ slightly from the
# prec_service body: the page starts this many characters before it
MANUAL_OFFSET_MARGIN = 1000
_BODY_SPAN_FIELDS = ("full_text", "판례내용")
_SUMMARY_SPAN_FIELDS = ("referenced_precedents_raw", "참조판례", "판시사항", "판결요지")
# what to check, per kind of hint
_CHECKS = {
    "declaration": "이 판례를 변경·폐기 대상으로 적었는지 확인하세요.",
    "generic": "그 일반 변경 선언이 이 판례에 미치는지(이 판례와 같은 견해인지) 확인하세요.",
    "soft": "그 문장(변경함이 상당하다 등)이 다수의견에서 이 판례를 변경하는 선언인지 확인하세요.",
    "manual": "수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요.",
}


def _id(v: Any) -> str:
    s = str(v if v is not None else "").strip()
    return "" if s.lower() == "none" else s


def _service_args(prec_id: str, body: bool, offset: Optional[int] = None) -> dict:
    args: dict = {"id": prec_id} if prec_id else {}
    if not body:
        return {**args, "sections": "summary"}
    args["sections"] = "full"
    if offset:
        args["offset"] = offset
    args["max_chars"] = BODY_PAGE_CHARS
    return args


def _step(g: dict) -> dict:
    sargs = _service_args(g["id"], g["body"], g["offset"])
    base = {"case_number": format_case_no(g["first"], g["original"]), "_body": g["body"], "_kind": g["kind"],
            "_key": g["first"]}
    if g["id"]:
        return {"tool": "prec_service", "args": sargs, **base}
    # no id in the response: the index form of the first number finds the row (joined numbers are not indexed)
    return {"tool": "prec_search", "args": {"nb": case_number_forms(g["first"])[0]},
            "then": {"tool": "prec_service", "args": sargs}, **base}


def next_steps(decisions: Iterable[dict]) -> list[dict]:
    """One step per distinct (decision, kind) of ``{case_no, id, body, kind, offset}`` dicts, in order and uncapped
    (callers cap with :data:`NEXT_STEP_MAX`; :func:`public_steps` gives the ``next_step`` field). Entries of the same
    kind sharing any case key (a joined "2010다1, 2010다2" and "2010다2") are one step; different kinds of the same
    decision stay apart, each with its own check (only a manual step has an offset, so an offset page is never the
    only call for a decision). One without a readable case number is skipped. An id already in the response gives
    ``prec_service``: ``sections="summary"`` unless ``body``, else one ``sections="full"`` page. Without an id,
    ``prec_search(nb=…)`` then ``prec_service``. No upstream call is made."""
    groups: list[dict] = []
    for d in decisions:
        case_no = str(d.get("case_no") or "").strip()
        ks = parse_case_numbers(case_no)
        if not ks:
            continue
        kind = d.get("kind") or "declaration"
        offset = d.get("offset") if kind == "manual" else None
        g = next((g for g in groups if g["kind"] == kind and g["keys"] & set(ks)), None)
        if g is None:
            groups.append({"keys": set(ks), "first": ks[0], "original": case_no, "id": _id(d.get("id")),
                           "body": bool(d.get("body")), "kind": kind, "offset": offset})
            continue
        g["keys"] |= set(ks)   # the first entry's number stays; the id and the body fill in
        g["id"] = g["id"] or _id(d.get("id"))
        g["body"] = g["body"] or bool(d.get("body"))
        # the earliest page: an entry read from the start (no offset) wins
        g["offset"] = None if g["offset"] is None or offset is None else min(g["offset"], offset)
    return [_step(g) for g in groups]


def public_steps(steps: list[dict]) -> list[dict]:
    """The ``next_step`` field: ``{tool, args, case_number}`` (plus ``then`` after a ``prec_search``) of the first
    :data:`NEXT_STEP_MAX` steps."""
    return [{k: st[k] for k in ("tool", "args", "case_number", "then") if k in st} for st in steps[:NEXT_STEP_MAX]]


def _args_text(args: dict) -> str:
    return ", ".join(f'{k}="{v}"' if isinstance(v, str) else f"{k}={v}" for k, v in args.items())


def _call_text(step: dict, single: bool) -> str:
    if step["tool"] == "prec_service":
        return f"prec_service({_args_text(step['args'])})"
    return (f'prec_search(nb="{step["args"]["nb"]}")로 판례일련번호를 찾{"아" if single else "은 뒤"} '
            f"prec_service(id=<판례일련번호>, {_args_text(step['then']['args'])})")


def next_step_sentence(steps: list[dict], where: str) -> str:
    """The sentences (with a leading space) naming the calls of the first :data:`NEXT_STEP_MAX` ``steps``, with what to
    check for each kind of hint; "" when there are none. ``where`` names the field holding the decisions not named.
    They ask to check; they never say the change is confirmed."""
    if not steps:
        return ""
    shown = steps[:NEXT_STEP_MAX]
    out = ""
    for i, kind in enumerate(dict.fromkeys(st["_kind"] for st in shown)):
        group = [st for st in shown if st["_kind"] == kind]
        check = _CHECKS[kind]
        head = " 확정하려면" if i == 0 else " 또"
        if len(group) == 1:
            out += f"{head} {_call_text(group[0], True)}로 {group[0]['case_number']} 판결을 열어 {check}"
        else:
            out += (f"{head} 다음 판결을 열어 {check[:-1]}: "
                    + ", ".join(f"{st['case_number']}({_call_text(st, False)})" for st in group) + ".")
    if any(st["_body"] for st in shown):
        out += " 본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요."
    if any("offset" in (st.get("then") or st)["args"] for st in shown):
        out += " 이 쪽에 basis_quote가 없으면 offset 없이 처음부터 읽으세요."
    if any(st["tool"] == "prec_search" for st in shown):
        out += " nb로 찾지 못하면(결합사건의 뒤 번호일 수 있음) 그 결합사건의 첫 번호로 검색하세요."
    if len(steps) > NEXT_STEP_MAX:   # hidden checks, also those of a decision already named (another kind of hint)
        out += f" 여기 적지 않은 확인 {len(steps) - NEXT_STEP_MAX}건도 {where}에서 같은 방법으로 확인하세요."
    return out


def _lead_needs_body(ld: dict) -> bool:
    fields = [(ld.get(k) or {}).get("field") for k in ("cited_as", "generic_change") if ld.get(k)]
    return not fields or any(f not in _SUMMARY_FIELDS for f in fields)


def lead_next_steps(leads: Iterable[dict]) -> list[dict]:
    """Next steps for POSSIBLE leads: the unparsed change declarations (#151) first, by case number when the source
    has no id, then the other leads whose source has an id: a generic lead (its declaration names no case: does it
    reach this precedent?) or a soft lead (a sentence naming this case with soft wording such as "변경함이 상당하다":
    is it the majority's change declaration?)."""
    leads = list(leads)
    unparsed = [ld for ld in leads if ld.get("wording") == "unparsed_change_declaration"]
    others = [ld for ld in leads if ld.get("wording") != "unparsed_change_declaration"
              and _id((ld.get("source") or {}).get("id"))]

    def kind(ld: dict) -> str:
        w = ld.get("wording")
        return "declaration" if w == "unparsed_change_declaration" else "soft" if w == "soft_change_wording" else "generic"
    return next_steps({"case_no": (ld.get("source") or {}).get("case_number"), "id": (ld.get("source") or {}).get("id"),
                       "body": _lead_needs_body(ld), "kind": kind(ld)} for ld in unparsed + others)


def _known_rows(known_ids: Optional[dict], key: CaseKey) -> list[dict]:
    v = (known_ids or {}).get(key)
    if isinstance(v, str):   # a bare id: no date, not scanned
        return [{"id": v, "date": "", "scanned": False}]
    return list(v or ())


def _manual_page(e: dict) -> tuple[bool, Optional[int]]:
    """(needs the body, offset) for a manual edge: its basis in the 참조판례 list is in the summary; in the body, the
    page starts a little before ``basis_span.start``; anywhere else (unknown), the body from the start."""
    span = (e.get("manual") or {}).get("basis_span") or {}
    field, start = span.get("field"), span.get("start")
    if field in _SUMMARY_SPAN_FIELDS:
        return False, None
    if field not in _BODY_SPAN_FIELDS or not isinstance(start, int) or isinstance(start, bool):
        return True, None
    return True, max(0, start - MANUAL_OFFSET_MARGIN) or None


def _one_id(rows: list[dict], date: str) -> Optional[str]:
    """The id of the rows left after the date filter (a row matches when its date equals ``date`` or either date
    is unknown), only when exactly one distinct id is left; otherwise None (the case-number lookup decides)."""
    ids = {r["id"] for r in rows if not date or not r.get("date") or r["date"] == date}
    return next(iter(ids)) if len(ids) == 1 else None


def _edge_seq(ing: dict, known_ids: Optional[dict]) -> str:
    """The edge's ``overruling.prec_seq`` (#159), or "" when the response maps that id to other case numbers only
    (the id and the edge's case number disagree: the case number stays the key, so ``prec_search`` decides)."""
    seq = _id(ing.get("prec_seq"))
    if not seq:
        return ""
    id_keys = {k for k in (known_ids or {}) for r in _known_rows(known_ids, k) if r["id"] == seq}
    if id_keys and not id_keys & set(parse_case_numbers(str(ing.get("case_no") or ""))):
        return ""
    return seq


def edge_next_steps(edges: Iterable[dict], known_ids: Optional[dict] = None) -> list[dict]:
    """Next steps for dataset edges: each edge's overruling decision. ``known_ids`` (:func:`response_ids`) gives its
    id only when the rows of the same case number leave exactly one id after the date filter (:func:`_one_id`);
    else the edge's own ``overruling.prec_seq`` (#159, read by the graph loader); else ``prec_search``. The summary is enough only for an edge read from the 참조판례 marker (path ``ref_mark``)
    whose decision the live scan did not already read; a declaration-only edge needs the body. A manual edge is its own
    step (never merged with a declaration edge of the same decision, so an offset page is never the only call) and
    is read where its ``manual.basis_span`` is."""
    out = []
    for e in edges:
        ing = e.get("overruling") or {}
        case_no = str(ing.get("case_no") or "")
        rows = [r for k in parse_case_numbers(case_no) for r in _known_rows(known_ids, k)]
        # #159: the edge's own 판례일련번호 (overruling.prec_seq) when no response row settles the id; a row-resolved
        # id keeps priority and the S4 rule (_one_id) is unchanged
        pid = _one_id(rows, normalize_date(ing.get("decided_on"))) or _edge_seq(ing, known_ids) or None
        scanned = any(r.get("scanned") for r in rows if r["id"] == pid) if pid else False
        if e.get("status") == "manual":
            body, offset = _manual_page(e)
            out.append({"case_no": case_no, "id": pid, "body": body, "kind": "manual", "offset": offset})
        else:
            body = "ref_mark" not in (e.get("paths") or ()) or scanned
            out.append({"case_no": case_no, "id": pid, "body": body, "kind": "declaration", "offset": None})
    return next_steps(out)


def response_ids(*groups: Iterable[dict], scanned: Iterable[dict] = ()) -> dict:
    """case key -> ``[{id, date, scanned}]`` of the decision rows (``brief``-style dicts) already in a prec_status
    response; ``scanned`` rows are the ones the live scan read in full."""
    out: dict = {}

    def add(row: dict, sc: bool) -> None:
        pid = _id(row.get("id"))
        if not pid:
            return
        for k in parse_case_numbers(str(row.get("case_number") or "")):
            rows = out.setdefault(k, [])
            same = next((r for r in rows if r["id"] == pid), None)
            if same:
                same["scanned"] = same["scanned"] or sc
            else:
                rows.append({"id": pid, "date": normalize_date(row.get("decision_date")), "scanned": sc})
    for g in groups:
        for row in g or ():
            add(row or {}, False)
    for row in scanned or ():
        add(row or {}, True)
    return out


def dataset_note_steps(status: str, ds: Optional[dict], known_ids: Optional[dict] = None) -> list[dict]:
    """The next steps :func:`dataset_note` names: the overruling decisions of the needs_check edges
    (``dataset_needs_check``) or of the verified edges (``dataset_only``); none for ``conflict_in_dataset``."""
    if not ds or status not in (NONE_FOUND, INCOMPLETE):
        return []
    grade = {"dataset_needs_check": "needs_check", "dataset_only": "verified"}.get(ds.get("status"))
    if grade is None:
        return []
    return edge_next_steps([e for e in ds.get("edges") or () if e.get("grade") == grade], known_ids)


def dataset_note(status: str, ds: Optional[dict], known_ids: Optional[dict] = None,
                 quoted: Iterable[tuple] = ()) -> str:
    """The 확인 필요 sentence appended to a clean/unfinished statement when the local dataset says otherwise. ``quoted``
    (#160): ``(case_number, declaration_quote)`` of the shown next steps that carry a quote."""
    if not ds or status not in (NONE_FOUND, INCOMPLETE) or ds.get("status") not in _DATASET_DISAGREES:
        return ""
    what = {"dataset_only": "검증된 변경 기록이 있습니다",
            "dataset_needs_check": f"확인 전 변경 기록(등급 {ds.get('grade')})이 있습니다",
            "conflict_in_dataset": "서로 다른 기록이 있습니다"}[ds["status"]]
    return (f" 로컬 데이터셋(dataset_check, 초안)에는 이 판례의 {what}(status {ds['status']}) — "
            "원문을 확인하세요(확인 필요)." + quote_sentence(quoted, "next_step[].declaration_quote")
            + next_step_sentence(dataset_note_steps(status, ds, known_ids), "dataset_check.edges"))


def quote_sentence(quoted: Iterable[tuple], where: str) -> str:
    """#160 rule revision 4: one sentence about the quoted declaration sentences, "" when nothing is quoted. It speaks
    for the strongest quote (confirmed > number in the sentence > number absent; the first of a class), names that
    decision and adds "(인용한 판결 N건 중)" when other decisions are quoted too, so it says what that quote's fields say. Every form
    keeps 확인 필요 and none reads as a confirmation."""
    items = [(n, q) for n, q in quoted if n and q]
    if not items:
        return ""
    n, q = max(items, key=lambda it: (it[1].get("target_confirmed", False), it[1].get("case_number_in_sentence", False),
                                      -items.index(it)))
    count = len({m for m, _ in items})
    x = f"{n} 판결" + (f"(인용한 판결 {count}건 중)" if count > 1 else "")
    if q.get("target_confirmed"):
        return (f" 이번 조회에서 읽은 {x}에 이 사건번호를 변경·폐기 대상으로 적은 문장({where})이 있으나, "
                "이 문장만으로 변경을 확정하지 않습니다(확인 필요).")
    if q.get("case_number_in_sentence"):   # rule revision 5 (review S10): neutral wording
        return (f" 이번 조회에서 읽은 {x}에 이 사건번호와 '변경·폐기' 낱말이 함께 나오는 문장({where})이 있습니다. "
                "부정·조건·근거 인용일 수도 있어 이 판례를 변경한다는 뜻인지는 판단하지 않았습니다(확인 필요).")
    return f" 이번 조회에서 읽은 {x}의 변경·폐기 문장({where})에는 이 사건번호가 적혀 있지 않습니다(확인 필요)."


def _body_is(fields: Any, case_number: Any) -> bool:
    """Review S2b: the body read under an id is the decision named by ``case_number`` (they share a case key)."""
    own = set(parse_case_numbers(str((fields or {}).get("사건번호") or "")))
    return bool(own & set(parse_case_numbers(str(case_number or ""))))


def attach_lead_quotes(leads: list, bodies: dict, keys: Iterable[CaseKey]) -> None:
    """#160: ``declaration_quote`` on each of the first :data:`NEXT_STEP_MAX` leads whose source body was read in this
    call and carries the lead's case number (in place; a lead without a quotable sentence gets no key). Only for
    ``possible_overruling_needs_review``: callers never pass the leads of an ``overruled_found`` result."""
    keys = set(keys)
    for ld in leads[:NEXT_STEP_MAX]:
        sid = _id((ld.get("source") or {}).get("id"))
        if sid not in bodies or not _body_is(bodies[sid], (ld.get("source") or {}).get("case_number")):
            continue
        frag = ld.get("generic_change") if ld.get("wording") is None and ld.get("generic_change") else ld.get("cited_as")
        frag = frag or {}
        q = declaration_quote(bodies[sid], keys, sid, (frag.get("field"), frag.get("quote")))
        if q:
            ld["declaration_quote"] = q


def step_quotes(steps: list[dict], bodies: dict, keys: Iterable[CaseKey]) -> list[Optional[dict]]:
    """#160: the ``declaration_quote`` of each shown dataset next step (the first :data:`NEXT_STEP_MAX`) whose
    ``prec_service`` id is a decision read in this call and carries the step's case number; None for the others (no id,
    not read, or the body read under that id is another case)."""
    keys = set(keys)
    out: list[Optional[dict]] = []
    for st in steps[:NEXT_STEP_MAX]:
        sid = _id(st["args"].get("id")) if st["tool"] == "prec_service" else ""
        ok = sid in bodies and _body_is(bodies[sid], st.get("case_number"))
        out.append(declaration_quote(bodies[sid], keys, sid) if ok else None)
    return out


def _read_details(scope: dict, cited: list) -> str:
    """What the read decisions show besides the change markers (NONE_FOUND and INCOMPLETE)."""
    scanned = len(scope["scanned"])
    citing = sum(1 for c in cited if c.get("cited_as") is not None)
    rest = scanned - citing
    generic = [c for c in cited if c.get("generic_change")]
    out = ""
    if citing:
        out += f" 그중 {citing}건은 이 판례를 변경 표시 없이 인용합니다(cited_without_change_marker)."
    if rest > 0:
        out += f" {'나머지' if citing else '그중'} {rest}건은 본문에서 이 사건번호 인용을 확인하지 못했습니다."
    strong = [c for c in generic if not c.get("generic_change_cited_as_support")]
    soft = [c for c in generic if c.get("generic_change_cited_as_support")]

    def names(items):
        return ", ".join((c.get("source") or {}).get("case_number", "") for c in items[:3])
    if strong:
        out += (f" 읽은 판결 중 {len(strong)}건({names(strong)})은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다 — "
                "이 판례가 대상인지 확인 필요(cited_without_change_marker[].generic_change).")
    if soft:
        out += (f" 읽은 판결 중 {len(soft)}건({names(soft)})은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다. "
                f"이 판례는 {'그' if len(soft) == 1 else '각'} 판결에서 근거로 인용된 것으로 보이나, 변경 대상인지 확인 필요"
                "(cited_without_change_marker[].generic_change).")
    other = scope.get("later_non_en_banc_citing_count") or 0
    if other:
        out += f" 전원합의체가 아닌 이후 인용 판결 {other}건은 읽지 않았습니다(later_non_en_banc_citing_count)."
    if scope.get("target_date_known") is False:
        out += " 이 판례의 선고일을 알 수 없어 '이후'는 사건번호 연도로 판단했습니다."
    return out


def statement(status: str, label: str, scope: dict, n_decisions: int, cited: list = (), leads: list = ()) -> str:
    """``n_decisions`` = number of distinct decisions behind the evidence (not evidence items);
    ``cited`` = the ``cited_without_change_marker`` items. The clean result (NONE_FOUND) leads with what was read and
    carries no 확인 필요 unless a read decision has an undirected change declaration (#146); INCOMPLETE, POSSIBLE and
    CASE_NOT_FOUND keep it."""
    scanned = len(scope["scanned"])
    partial = _incomplete_reasons(scope)
    tail = (" 일부만 확인한 결과입니다: " + "; ".join(partial) + ".") if partial else ""
    if status == OVERRULED_FOUND:
        return (f"{label}: 이후 전원합의체 판결 {n_decisions}건이 이 판례를 변경한다고 표시한 근거가 있습니다(evidence 참조). "
                "인용된 원문을 확인하세요." + tail)
    if status == POSSIBLE:
        unparsed = [ld for ld in leads if ld.get("wording") == "unparsed_change_declaration"]
        others = [ld for ld in leads if ld.get("wording") != "unparsed_change_declaration"]
        # #160 (rule revision 4): any quoted lead adds one sentence saying what its quote's fields say
        named = quote_sentence([((ld.get("source") or {}).get("case_number", ""), ld.get("declaration_quote"))
                                for ld in leads], "leads[].declaration_quote")
        if not unparsed:      # generic or soft leads only: the statement as before #151
            return (f"{label}: 이 판례를 명시적으로 변경한다는 표지는 찾지 못했지만, 이를 인용하면서 일반적인 '변경한다' 문장을 둔 "
                    "이후 전원합의체 판결이 있습니다(leads)." + named + " 변경 여부는 확인 필요입니다."
                    + next_step_sentence(lead_next_steps(leads), "leads") + tail)
        out = f"{label}: 이 판례를 명시적으로 변경한다는 표지는 찾지 못했습니다."
        if unparsed:
            # fail-safe leads (#151): the declaration names this case but its form was not read as evidence
            names = ", ".join((ld.get("source") or {}).get("case_number", "") for ld in unparsed[:3])
            verbs = "·".join(dict.fromkeys((ld.get("cited_as") or {}).get("verb_text") or "변경" for ld in unparsed[:3]))
            out += (f" 이후 전원합의체 판결 {len(unparsed)}건({names})에는 이 사건번호와 변경·폐기 선언 동사({verbs})가 한 문장에 "
                    "있지만, 이 판례를 대상으로 한 선언인지 확정하지 못했습니다(leads[].cited_as).")
        if others:
            out += (f" {'또 ' if unparsed else ''}이를 인용하면서 일반적인 '변경한다' 문장을 둔 이후 전원합의체 판결이 "
                    f"{len(others)}건 있습니다(leads).")
        return out + named + " 변경 여부는 확인 필요입니다." + next_step_sentence(lead_next_steps(leads), "leads") + tail
    if status == CASE_NOT_FOUND:
        lookup = scope.get("target_lookup")
        cont = lookup_continue_args(lookup)
        cont_txt = (f"이어서 보려면 prec_search({_args_text(cont)})부터 읽고 판례일련번호를 찾으면 prec_status(id=…)로 다시 조회하세요"
                    if cont else "판례일련번호를 알면 prec_status(id=…)로 조회하세요")
        head = (f"{label}: {lookup_scope_sentence(lookup)}. 읽지 않은 행에 있을 수 있어 이 사건이 목록에 없다고 "
                f"단정하지 않습니다. {cont_txt}(결합사건의 뒤 번호이면 첫 번호로 다시 조회)." if _lookup_partial(lookup) else
                f"{label}: 법제처 판례 목록에서 이 사건번호를 찾지 못했습니다(색인에 없는 판결이거나 결합사건의 뒤 번호일 수 있습니다; "
                "결합사건이면 첫 번호로 다시 조회).")
        return (head + " 변경 여부를 확인할 수 없습니다 — 확인 필요."
                + (f" (이 번호를 인용한 판결 {scope['search_rows_total']}건 중 이후 전원합의체 {scanned}건을 읽었지만 변경 표시는 없었습니다.)"
                   if scope["search_rows_total"] else " (이 번호를 인용한 판결도 찾지 못했습니다.)"))
    candidates = scope["later_en_banc_candidates"]
    details = _read_details(scope, list(cited))
    if status == INCOMPLETE:
        if not candidates:
            lead = (f"{label}: 조회한 목록(이 사건번호를 본문에 적은 판결 {scope.get('search_rows_listed', 0)}건)에는 "
                    "이후 대법원 전원합의체 판결 후보가 없습니다.")
        elif not scanned:
            lead = f"{label}: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 후보 {candidates}건 중 읽은 판결은 0건입니다."
        else:
            lead = (f"{label}: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 후보 {candidates}건 중 {scanned}건을 읽었고, "
                    f"읽은 판결에서 이 판례를 지목한 변경 표시{_MARKERS}는 0건입니다.")
        return (lead + details + " 일부만 확인한 결과입니다: " + "; ".join(partial)
                + ". 읽지 않은 부분의 변경 여부는 확인 필요(incomplete_search).")
    if candidates:
        lead = (f"{label}: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 {scanned}건"
                f"(후보 {candidates}건{' 전부' if scanned == candidates else ' 중'})을 읽었고, "
                f"이 판례를 지목한 변경 표시{_MARKERS}는 0건입니다.")
    elif scope["search_rows_total"]:
        lead = (f"{label}: 이 사건번호를 본문에 적은 판결 {scope['search_rows_total']}건 중 이후 대법원 전원합의체 판결이 없어 "
                "읽을 전원합의체 후보 0건입니다.")
    else:
        lead = (f"{label}: 이 사건번호를 본문에 적은 판결을 검색에서 찾지 못해 읽을 전원합의체 후보 0건입니다"
                "(인용 표기가 다르면 검색되지 않습니다).")
    return lead + details + " " + NONE_FOUND_SCOPE


def parse_prec_service(raw: str) -> Optional[dict]:
    """PrecService fields from a prec_service raw_content (JSON); None when not parseable."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    root = next(iter(data.values())) if isinstance(data, dict) and data else None
    return root if isinstance(root, dict) else None


# ---------------------------------------------------------------------------
# wiring used by the MCP tool (kept here so server.py only holds a thin wrapper)
# ---------------------------------------------------------------------------

CAVEATS = [
    "법제처에는 판례 변경을 알려주는 API가 없습니다. 이 도구는 '이후의 대법원 전원합의체 판결이 해당 사건번호를 인용하고 "
    "변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)를 한 경우'만 찾습니다.",
    "검색은 사건번호 문자열 본문 검색(search=2)에 의존합니다. 인용 표기가 다르거나 결합사건의 뒤 번호만 인용한 경우, "
    "목록에 없는 판결, 본문이 제공되지 않는 판결은 놓칠 수 있습니다.",
    "하급심의 파기·취소, 헌법재판소 결정, 법령 개정으로 인한 판례의 실효·약화는 다루지 않습니다.",
    "no_overruling_found_in_searched_set은 읽은 전원합의체 판결에 대한 결과입니다(후보가 0건이면 읽은 판결이 없습니다). "
    "검색 범위 밖은 확인하지 않았습니다.",
]


def _row_ident(row: dict) -> tuple:
    """One upstream row: its 판례일련번호, else 사건번호 + 선고일자 + 법원명 (the same row on the 20-row page and on a
    100-row page counts once)."""
    pid = str(row.get("판례일련번호") or "").strip()
    if pid:
        return ("id", pid)
    return ("row", re.sub(r"\s+", "", str(row.get("사건번호") or "")), str(row.get("선고일자") or ""),
            str(row.get("법원명") or ""))


def _plain_match(key: CaseKey):
    return lambda row: key in parse_case_numbers(row.get("사건번호") or "")


_DASH_COURT_RE = re.compile(r"^\s*(.+?)-(?:\d{4}|\d{2})-[가-힣]+-\d+\s*$")


def _row_court(row: dict) -> str:
    """법원명, else the court in a dash-form 사건번호 ("서울중앙지방법원-1985-누-5"), else "" (unknown)."""
    court = str(row.get("법원명") or "").strip()
    if court:
        return court
    m = _DASH_COURT_RE.match(str(row.get("사건번호") or ""))
    return m.group(1).strip() if m else ""


def resolve_target(key: CaseKey, search, match=None, court=None) -> tuple:
    """``(row, info, exact_rows)``: the 판례 list row of ``key`` (``None`` when not found), what the lookup read, and
    every exact row of the page it was found on.

    Each year form gets one ``nb`` call with display 20 (unchanged before #153; on that page the first exact row is
    the target, as before). When that page has no exact row and the list holds more rows, up to
    :data:`TARGET_EXTRA_CALLS` pages of 100 (sort ``dasc``) are read, shared by the forms; on such a page a 대법원 row
    is preferred and ``multiple_courts`` lists the courts when the exact rows come from several.
    ``match(row)`` decides an exact row: by default the plain 사건번호 parse, which does not read the 국세 copy's
    "대법원-85-누-5" form (the target's body and date are read from the court's own row; prec_search marks that
    form as exact by number). ``info``: ``forms`` [{nb, rows_total, rows_checked, complete, next_page, empty_page?}],
    ``calls``, ``widened``, ``complete`` (every row of every form's list was read) and ``found_with`` (on a wider
    page). ``rows_checked`` counts distinct rows read; ``complete`` needs every list position read (a short or
    empty page does not count as the end of the list). ``court(row)`` names a row's court for the 대법원 preference
    (default: 법원명, else the dash prefix; an unknown court sorts after 대법원 and before other courts)."""
    match = match or _plain_match(key)
    court = court or _row_court
    info: dict = {"forms": [], "calls": 0, "widened": False}
    extra = TARGET_EXTRA_CALLS
    for form in case_number_forms(key):
        res = search({"nb": form, "display": TARGET_FIRST_DISPLAY})
        info["calls"] += 1
        rows = res.get("rows") or []
        total = int(res.get("total") or 0)
        seen = {_row_ident(r) for r in rows}
        rec = {"nb": form, "rows_total": total, "rows_checked": min(len(seen), total),
               "complete": len(rows) >= total, "next_page": 1}
        info["forms"].append(rec)
        exact = [r for r in rows if match(r)]
        if exact:
            info["complete"] = all(f["complete"] for f in info["forms"])
            return exact[0], info, exact
        page, read = 0, 0
        while not rec["complete"] and extra > 0:
            page += 1
            extra -= 1
            res = search({"nb": form, "display": TARGET_WIDE_DISPLAY, "page": page, "sort": "dasc"})
            info["calls"] += 1
            info["widened"] = True
            more = res.get("rows") or []
            total = max(total, int(res.get("total") or 0))
            read += len(more)
            seen |= {_row_ident(r) for r in more}
            rec.update(rows_total=total, rows_checked=min(len(seen), total),
                       complete=read >= total or len(seen) >= total, next_page=page + 1)
            exact = [r for r in more if match(r)]
            if exact:
                exact.sort(key=lambda r: {"대법원": 0, "": 1}.get(court(r) or "", 2))
                courts = sorted({court(r) or "" for r in exact})
                if len(courts) > 1:
                    info["multiple_courts"] = courts
                info["found_with"] = {"nb": form, "display": TARGET_WIDE_DISPLAY, "page": page, "sort": "dasc"}
                info["complete"] = all(f["complete"] for f in info["forms"])
                return exact[0], info, exact
            if not more:
                rec["empty_page"] = page    # the list says more rows exist, the page came back empty
                rec["next_page"] = page     # a later call may serve it: continue from this page, not after it
                break
            if page * TARGET_WIDE_DISPLAY >= total:
                break                       # a short page: no further page can hold the rest
    info["complete"] = all(f["complete"] for f in info["forms"])
    return None, info, []


def _lookup_partial(lookup: Optional[dict]) -> Optional[dict]:
    """The form whose list was read only in part (the largest), when the lookup did not read every row."""
    if not lookup or lookup.get("complete", True):
        return None
    part = [f for f in lookup.get("forms") or [] if not f.get("complete")]
    return max(part, key=lambda f: f.get("rows_total") or 0) if part else None


def lookup_scope_sentence(lookup: Optional[dict]) -> str:
    f = _lookup_partial(lookup)
    if not f:
        return ""
    empty = (f" ({f['empty_page']}쪽(100건 단위, 선고일 오름차순)이 목록 건수와 달리 비어 돌아왔습니다)"
             if f.get("empty_page") else "")
    return (f"사건번호 검색(nb={f['nb']}, 앞부분 일치) 목록 {f['rows_total']}건 중 {f['rows_checked']}건을 확인했지만 "
            f"정확히 일치하는 사건번호가 없습니다(일부만 확인){empty}")


def lookup_continue_args(lookup: Optional[dict]) -> Optional[dict]:
    """prec_search args that continue a partial lookup where it stopped (sort dasc, 100 rows a page)."""
    f = _lookup_partial(lookup)
    if not f:
        return None
    page = f.get("next_page") or 1
    if (page - 1) * TARGET_WIDE_DISPLAY >= (f.get("rows_total") or 0):
        return None                         # past the end of the list: nothing to continue to
    return {"nb": f["nb"], "display": TARGET_WIDE_DISPLAY, "sort": "dasc", "page": page}


def lookup_next_steps(lookup: Optional[dict], label: str) -> list[dict]:
    """The #157 ``next_step`` of a partial lookup: read the rest of the nb list, then prec_status(id=…)."""
    args = lookup_continue_args(lookup)
    if not args:
        return []
    return [{"tool": "prec_search", "args": args, "case_number": label,
             "then": {"tool": "prec_status", "args": {"id": "<판례일련번호>"}}}]


class DeadlineExceeded(Exception):
    """The caller's time budget ran out; no further upstream call is made."""


class UpstreamFailure(Exception):
    """Carries the error response of a failed upstream call out of the scan."""

    def __init__(self, response: dict):
        super().__init__(str(response.get("message", "upstream error")))
        self.response = response


def _run_prec_status(*, get_client, oc: str, case_number: Optional[str], prec_id: Optional[str],
                    max_scan: int = DEFAULT_MAX_SCAN, deadline: Optional[float] = None) -> dict:
    """Resolve the target, run :func:`check_status` and shape the tool response."""
    from ._helpers import ToolValidationError, run_service
    from .cache import get_cache
    from .errors import ErrorCode
    from .params import map_params_to_upstream
    from .upstream_count import retries_during

    if not case_number and not prec_id:
        raise ToolValidationError("case_number (사건번호) 또는 id (판례일련번호) 중 하나가 필요합니다.",
                                  hints=["예: case_number='94므1713' 또는 id='111970'"])
    calls = {"n": 0}
    cache = get_cache()
    holder: list = []

    def client():
        if not holder:
            holder.append(get_client())
        return holder[0]

    def check_deadline():
        if deadline is not None and time.monotonic() >= deadline:
            raise DeadlineExceeded()

    def raise_failure(resp: dict):
        """UpstreamFailure, or DeadlineExceeded for a request cut by this scan's own time budget (#150 review:
        ``_run_overruled_check`` sets ``deadline`` as the context deadline too, so a slow request ends as a
        context TIMEOUT just before the budget; that is a spent budget, not an upstream failure)."""
        from .upstream_count import current_deadline
        if deadline is not None and resp.get("error_code") == ErrorCode.TIMEOUT and (
                time.monotonic() >= deadline
                or (resp.get("deadline") == "context" and current_deadline() == deadline)):
            raise DeadlineExceeded()
        raise UpstreamFailure(resp)

    def search(params: dict) -> dict:
        check_deadline()
        snake = {"oc": oc, "target": "prec", "type": "JSON", **params}
        up = map_params_to_upstream(snake)
        resp = cache.get("prec", up)
        if resp is None:
            resp, retried = retries_during(lambda: client().get("/DRF/lawSearch.do", up, "JSON"))
            calls["n"] += 1 + retried   # #141: a transient-failure retry is a request too
            cache.put("prec", up, resp)
        if resp.get("status") != "ok":
            raise_failure(resp)
        try:
            body = json.loads(resp.get("raw_content") or "{}")
        except ValueError:
            raise UpstreamFailure({"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR,
                                   "message": "prec_search 응답을 해석할 수 없습니다."})
        root = next(iter(body.values())) if isinstance(body, dict) and body else {}
        root = root if isinstance(root, dict) else {}
        return {"total": root.get("totalCnt") or 0, "rows": _rows(root)}

    def service(prec_id_: str) -> Optional[dict]:
        check_deadline()
        snake = {"oc": oc, "target": "prec", "id": str(prec_id_), "type": "JSON"}
        res, retried = retries_during(lambda: run_service(get_client=client, target="prec", snake_params=snake,
                                                          response_type="JSON", sections="full"))
        calls["n"] += 1 + retried
        if res.get("status") != "ok":
            if res.get("error_code") == ErrorCode.NOT_FOUND:
                return None
            raise_failure(res)
        fields = parse_prec_service(res.get("raw_content", ""))
        if fields is None:
            raise BodyUnreadable(f"판례일련번호 {prec_id_}: 응답(200)을 판례 본문으로 해석하지 못함")
        return fields

    def parse_or_fail(text: str):
        try:
            return parse_target(text)
        except ValueError as e:
            raise ToolValidationError(str(e), hints=["예: '94므1713', '대법원 1995. 5. 23. 선고 94므1713 판결', '2013므2250'"])

    prec_id = str(prec_id).strip() if prec_id not in (None, "") else None
    if prec_id and not re.fullmatch(r"\d{1,12}", prec_id):
        raise ToolValidationError(f"id는 숫자인 판례일련번호여야 합니다: {prec_id!r}",
                                  hints=["판례일련번호는 prec_search 결과의 판례일련번호입니다(행 번호 아님)."])
    lookup: Optional[dict] = None
    try:
        target_row: Optional[dict] = None
        if prec_id:
            try:
                target_fields = service(prec_id)
            except BodyUnreadable as e:
                return {"status": "error", "error_code": ErrorCode.UPSTREAM_ERROR, "message": str(e)}
            if target_fields is None:
                return {"status": "error", "error_code": ErrorCode.NOT_FOUND,
                        "message": f"판례일련번호 {prec_id}의 본문을 찾을 수 없습니다.",
                        "hints": ["판례일련번호는 prec_search 결과의 판례일련번호입니다(행 번호 아님)."]}
            case_text = target_fields.get("사건번호") or ""
            key, co_keys = parse_or_fail(case_text)
            target_row = {"사건번호": case_text, "선고일자": target_fields.get("선고일자"),
                          "판례일련번호": prec_id, "판결유형": target_fields.get("판결유형"),
                          "법원명": target_fields.get("법원명"), "사건명": target_fields.get("사건명")}
        else:
            case_text = case_number or ""
            key, co_keys = parse_or_fail(case_text)
            # the index writes pre-2000 numbers with two-digit years (94므1713); a citation or a user
            # may write 1994므1713, so both spellings are tried (the second only if the first finds nothing);
            # the nb search is a prefix match, so a long list is read further (#153)
            target_row, lookup, _ = resolve_target(key, search)

        bodies: dict = {}
        out = check_status(key=key, co_keys=co_keys, case_text=case_text, search=search, service=service,
                           target_row=target_row, max_scan=max_scan, bodies=bodies)
    except UpstreamFailure as f:
        resp = dict(f.response)
        resp.setdefault("status", "error")
        resp["message"] = (f"{resp.get('message', '')} (prec_status 중단: 업스트림 오류는 '변경 없음'으로 처리하지 않습니다.)")
        return resp

    label = (target_row or {}).get("사건번호") or case_number_forms(key)[0]
    caveats = list(CAVEATS)
    scope = out["searched_scope"]
    if lookup is not None and (lookup["widened"] or target_row is None):
        scope["target_lookup"] = lookup   # additive (#153): only when the first nb page did not settle the target
    partial_lookup = lookup_scope_sentence(scope.get("target_lookup")) if target_row is None else ""
    if partial_lookup:
        caveats.insert(0, f"사건번호 {label}: {partial_lookup}. 읽지 않은 행에 있을 수 있어 선고일을 알 수 없습니다. "
                          f"사건번호 연도 {key[0]}년 이후의 결정만 후보로 삼았습니다.")
    elif target_row is None:
        caveats.insert(0, f"사건번호 {label}는 법제처 판례 목록(nb 검색, 두 자리·네 자리 연도 모두)에서 찾지 못해 선고일을 알 수 없습니다. "
                          f"결합사건의 뒤 번호이면 첫 번호로 조회하세요. 사건번호 연도 {key[0]}년 이후의 결정만 후보로 삼았습니다.")
    if co_keys:
        caveats.append("결합사건 번호가 함께 입력되었습니다: " + ", ".join(format_case_key(k) for k in co_keys)
                       + ". 첫 번호 기준으로 검색하고, 인용문에서는 결합 번호도 같은 사건으로 보았습니다.")
    if scope["search_list_truncated"]:
        caveats.append(f"인용 판결 목록 {scope['search_rows_total']}건 중 {scope['search_rows_listed']}건만 조회했습니다.")
    if scope["not_scanned_en_banc"]:
        caveats.append(f"후보 전원합의체 판결 {scope['later_en_banc_candidates']}건 중 "
                       f"{len(scope['scanned']) + len(scope['unscannable']) + len(scope['unreadable'])}건만 본문을 확인했습니다"
                       "(not_scanned_en_banc 참조). max_scan을 늘려 다시 조회할 수 있습니다.")
    if scope["unreadable"]:
        caveats.append("후보 판결의 응답을 해석하지 못했습니다: " + ", ".join(c["case_number"] for c in scope["unreadable"]))
    n_decisions = len({e["source"]["id"] for e in out["evidence"]})
    # #160: the keys this precedent is known by (the typed case, joined numbers, the index row's own numbers)
    own_keys = {key, *co_keys} | set(parse_case_numbers((target_row or {}).get("사건번호") or ""))
    if out["overruling_status"] == POSSIBLE:   # never on overruled_found: its leads stay byte-identical
        attach_lead_quotes(out["leads"], bodies, own_keys)
    target = brief(target_row) if target_row else {"case_number": label, "id": "", "decision_date": "",
                                                     "decision_type": "", "court": "", "case_name": ""}
    target["found_in_index"] = target_row is not None
    if partial_lookup:
        target["lookup_complete"] = False   # additive (#153): not found, but part of the nb list was not read
    result = {
        "status": "ok",
        "overruling_status": out["overruling_status"],
        "statement": statement(out["overruling_status"], label, scope, n_decisions, out["cited_without_change_marker"],
                               out["leads"]),
        "target": target,
        "evidence": out["evidence"],
        "leads": out["leads"],
        "cited_without_change_marker": out["cited_without_change_marker"],
        "searched_scope": scope,
        "upstream_calls": calls["n"],
        "caveats": caveats,
        "evidence_note": "quote는 업스트림 본문을 그대로 옮긴 것입니다(<br/> 제거, 공백만 정리).",
    }
    from . import overrule_graph   # secondary local evidence (#98); absent (no new key) unless LEXLINK_OVERRULE_GRAPH is usable
    live_by = [(e.get("source") or {}).get("case_number") for e in out["evidence"]]
    known = response_ids([target], [e.get("source") or {} for e in out["evidence"]],
                         [ld.get("source") or {} for ld in out["leads"]],
                         [c.get("source") or {} for c in out["cited_without_change_marker"]],
                         scope["not_scanned_en_banc"], scope["unscannable"], scope["unreadable"],
                         scope["later_non_en_banc_citing_not_scanned"], scanned=scope["scanned"])
    ds = overrule_graph.dataset_check([key, *co_keys], out["overruling_status"], live_by, known_ids=known)
    steps = lead_next_steps(out["leads"]) if out["overruling_status"] == POSSIBLE else []
    if out["overruling_status"] == CASE_NOT_FOUND:
        steps = lookup_next_steps(scope.get("target_lookup"), label)   # #153: [] unless the lookup was partial
    quotes: list = []
    if ds is not None:
        result["dataset_check"] = ds
        ds_steps = dataset_note_steps(out["overruling_status"], ds, known)
        # #160: the declaration sentence of a dataset edge's decision that this call already read, on its next_step entry
        quotes = step_quotes(ds_steps, bodies, own_keys)
        quoted = [(st["case_number"], q) for st, q in zip(ds_steps, quotes) if q]
        result["statement"] += dataset_note(out["overruling_status"], ds, known, quoted)
        if not steps:
            steps = ds_steps
        else:
            quotes = []
    if steps:   # additive (#157): the calls the statement names; absent when it names none
        result["next_step"] = public_steps(steps)
        for entry, q in zip(result["next_step"], quotes):
            if q:
                entry["declaration_quote"] = q
    return result


_VERDICTS = {
    "overruled_found": "overruled_found",
    "possible_overruling_needs_review": "possible_overruling_needs_review",
    "no_overruling_found_in_searched_set": "not_found_in_scan",
    "incomplete_search": "incomplete_search",
    "case_not_found": "unknown",
}
_CONF_RANK = {"high": 3, "medium": 2, "low": 1}
CHECK_TIME_BUDGET_SEC = 30.0
MAX_CONCURRENT_CHECKS = 4
_CHECK_SLOTS = threading.BoundedSemaphore(MAX_CONCURRENT_CHECKS)


def run_prec_status(*, get_client, oc: str, case_number: Optional[str], prec_id: Optional[str],
                    max_scan: int = DEFAULT_MAX_SCAN, deadline: Optional[float] = None) -> dict:
    """:func:`_run_prec_status` plus, for an error response whose target is known from ``case_number``, the local
    ``dataset_check`` (#98: a live failure must not hide a dataset edge). Unchanged when no dataset is usable."""
    res = _run_prec_status(get_client=get_client, oc=oc, case_number=case_number, prec_id=prec_id,
                           max_scan=max_scan, deadline=deadline)
    if res.get("status") != "ok" and case_number and isinstance(res, dict):
        from . import overrule_graph
        try:
            key, co = parse_target(case_number)
        except ValueError:
            return res
        ds = overrule_graph.dataset_check([key, *co], None)
        if ds is not None:
            res = {**res, "dataset_check": ds}
    return res


def prec_body_case_text(resp: dict) -> Optional[str]:
    """사건번호 of a prec_service response (None when unreadable); only used to look up the local dataset."""
    try:
        fields = parse_prec_service(resp.get("raw_content", ""))
    except Exception:  # noqa: BLE001
        return None
    return (fields or {}).get("사건번호") or None


def overruled_check_note(max_scan: int) -> str:
    return (f"스캔 한계 안의 결과입니다(이후 전원합의체 후보 최대 {max_scan}건 본문 확인, 인용 목록 최대 300건). "
            "'not_found_in_scan'은 읽은 후보에 대한 결과이며, 하급심 파기·헌재 결정·법령 개정은 따로 확인해야 합니다. "
            "upstream_calls는 논리적 호출 수(캐시 적중 포함)입니다.")


def _check_shell(verdict: str, max_scan: int, *, partial: bool = True, statement=None, error=None, **extra) -> dict:
    """Every overruled_check has these keys, whatever the outcome."""
    out = {"verdict": verdict, "evidence_confidence": None, "partial": partial, "overruling_cases": [], "leads": [],
           "statement": statement, "upstream_calls": None, "searched_scope": None, "error": None,
           "max_scan": max_scan, "note": overruled_check_note(max_scan)}
    out["error"] = error
    out.update(extra)
    return out


def run_overruled_check(*, get_client, oc: str, prec_id: str, max_scan: int = DEFAULT_MAX_SCAN,
                        time_budget_sec: float = CHECK_TIME_BUDGET_SEC, case_text: Optional[str] = None) -> dict:
    """Wrapper adding ``dataset_check`` (#98) when LEXLINK_OVERRULE_GRAPH is usable; ``case_text`` is the body's 사건번호
    (used only when the scan itself produced no result)."""
    out = _run_overruled_check(get_client=get_client, oc=oc, prec_id=prec_id, max_scan=max_scan,
                               time_budget_sec=time_budget_sec)
    ds = out.pop("_dataset_check", None)
    if ds is None and case_text:
        from . import overrule_graph
        try:
            key, co = parse_target(case_text)
            ds = overrule_graph.dataset_check([key, *co], None)
        except ValueError:
            ds = None
    if ds is not None:
        out["dataset_check"] = ds
    return out


def _run_overruled_check(*, get_client, oc: str, prec_id: str, max_scan: int = DEFAULT_MAX_SCAN,
                         time_budget_sec: float = CHECK_TIME_BUDGET_SEC) -> dict:
    """``overruled_check`` object for ``prec_service(check_overruled=True)``. Never raises: any failure
    becomes ``verdict: "unverifiable"`` (same keys) so the precedent body is still returned. The scan runs in a
    worker thread (contextvars copied); past ``time_budget_sec`` the result is ``incomplete_search`` (partial) and
    the worker stops before its next upstream call. At most MAX_CONCURRENT_CHECKS run at once; more get
    ``incomplete_search`` immediately."""
    import concurrent.futures as cf
    import contextvars
    max_scan = max(1, min(int(max_scan), MAX_SCAN_LIMIT))
    if not _CHECK_SLOTS.acquire(blocking=False):
        return _check_shell("incomplete_search", max_scan,
                            statement="동시에 실행 중인 변경 확인이 너무 많아 이번에는 확인하지 않았습니다 — 확인 필요.")
    deadline = time.monotonic() + time_budget_sec
    submitted = False
    ex = None
    try:
        ctx = contextvars.copy_context()   # per-request OC and the upstream-call counter must reach the worker
        ex = cf.ThreadPoolExecutor(max_workers=1)

        def scan():
            # #150: the budget is also the context deadline, so LawAPIClient caps each request at it and sends no
            # transient retry (#141) past it: nothing reaches law.go.kr from this worker after the tool returned
            from .upstream_count import current_deadline, reset_deadline, set_deadline
            outer = current_deadline()
            token = set_deadline(deadline if outer is None else min(outer, deadline))
            try:
                return run_prec_status(get_client=get_client, oc=oc, case_number=None, prec_id=str(prec_id),
                                       max_scan=max_scan, deadline=deadline)
            finally:
                reset_deadline(token)

        def work():
            try:
                return ctx.run(scan)
            finally:
                _CHECK_SLOTS.release()

        fut = ex.submit(work)
        submitted = True
    except BaseException as e:  # noqa: BLE001 - the slot must come back; the precedent is still returned
        if not submitted:
            _CHECK_SLOTS.release()
        if ex is not None:
            ex.shutdown(wait=False)
        if not isinstance(e, Exception):
            raise
        return _check_shell("unverifiable", max_scan, error=f"{type(e).__name__}: {str(e)[:200]}")
    try:
        res = fut.result(timeout=time_budget_sec)
    except (cf.TimeoutError, DeadlineExceeded):
        return _check_shell("incomplete_search", max_scan,
                            statement=f"확인이 제한 시간({time_budget_sec:g}초) 안에 끝나지 않아 변경 여부를 판단할 수 없습니다 — 확인 필요.")
    except Exception as e:  # noqa: BLE001 - the precedent itself must still be returned
        return _check_shell("unverifiable", max_scan, error=f"{type(e).__name__}: {str(e)[:200]}")
    finally:
        ex.shutdown(wait=False)
    if res.get("status") != "ok":
        return _check_shell("unverifiable", max_scan,
                            error=str(res.get("message") or res.get("error_code") or "prec_status failed")[:300])
    scope = res.get("searched_scope") or {}
    st = res.get("overruling_status")
    evidence = res.get("evidence") or []
    best = max((_CONF_RANK.get(e.get("confidence"), 0) for e in evidence), default=0)
    partial = (st in ("incomplete_search", "case_not_found") or bool(scope.get("search_list_truncated"))
               or bool(scope.get("not_scanned_en_banc")) or bool(scope.get("unreadable")) or bool(scope.get("unscannable")))
    out = _check_shell(_VERDICTS.get(st, "unknown"), max_scan, partial=partial, statement=res.get("statement"))
    out.update({
        "evidence_confidence": {3: "high", 2: "medium", 1: "low"}.get(best),
        "overruling_cases": [{"case_number": (e.get("source") or {}).get("case_number"),
                              "id": (e.get("source") or {}).get("id"),
                              "decision_date": (e.get("source") or {}).get("decision_date"),
                              "quote": e.get("quote"), "evidence": e.get("evidence"),
                              "confidence": e.get("confidence")} for e in evidence],
        "leads": list(res.get("leads") or []),
        "upstream_calls": res.get("upstream_calls"),
        "searched_scope": scope,
    })
    if res.get("dataset_check") is not None:
        out["_dataset_check"] = res["dataset_check"]
    return out
