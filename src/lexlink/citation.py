"""
HTML-based Citation Extractor for Korean Laws.

Extracts citations directly from law.go.kr HTML pages using pre-linked
citation data with zero API cost. Back-references such as "같은 법" are resolved
heuristically from the most recently named law, so results are not guaranteed.

Usage:
    extractor = CitationExtractor()
    citations = await extractor.extract_citations(mst="268611", article=3)
"""

import asyncio
import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field, asdict
from html import unescape
from typing import List, Optional, Dict, Any, Tuple

import httpx

from .errors import ErrorCode
from .upstream_count import count_upstream_call
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)


@dataclass
class Citation:
    """Structured citation data extracted from HTML."""

    # Target info (required)
    target_text: str              # Original link text
    target_ref_id: Optional[str]  # Reference ID from fncLsLawPop (None for articles expanded from a range)
    target_type: str              # "ALLJO" (whole law) or "JO" (article)

    # Parsed target details (optional)
    target_law_name: Optional[str] = None     # 「법명」
    target_article: Optional[int] = None      # 제N조
    target_article_branch: Optional[int] = None  # 제N조의M
    target_paragraph: Optional[int] = None    # 제N항
    target_item: Optional[int] = None         # 제N호
    target_subitem: Optional[str] = None      # 가목, 나목

    # Classification
    citation_type: str = "unknown"            # internal/external
    link_class: str = ""                      # sfon1/sfon2/sfon3/sfon4
    gap_before: str = ""                      # Plain text since the previous link (parsing aid)
    range_text: Optional[str] = None          # "제46조부터 제48조" when this article comes from a range
    range_note: Optional[str] = None          # why a range could not be listed completely
    range_end: Optional[Tuple[int, int]] = None  # (article, branch) of the range end (parsing aid)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        result = {
            "type": self.citation_type,
            "raw_text": self.target_text,
            "ref_id": self.target_ref_id,
        }

        if self.target_law_name:
            result["target_law_name"] = self.target_law_name
        if self.target_article is not None:
            result["target_article"] = self.target_article
        if self.target_article_branch is not None:
            result["target_article_branch"] = self.target_article_branch
        if self.target_paragraph is not None:
            result["target_paragraph"] = self.target_paragraph
        if self.target_item is not None:
            result["target_item"] = self.target_item
        if self.target_subitem:
            result["target_subitem"] = self.target_subitem
        if self.range_text:
            result["range_text"] = self.range_text
        if self.range_note:
            result["range_note"] = self.range_note

        return result


class CitationFetchError(Exception):
    """law.go.kr could not give the article HTML; ``code`` is an ErrorCode value."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class CitationResult:
    """Result of citation extraction for an article."""

    success: bool
    law_id: str
    law_name: str
    article: str                              # Display format: "제3조" or "제35조의5"
    citation_count: int
    citations: List[Dict[str, Any]]

    # Statistics
    internal_count: int = 0                   # Same-law citations
    external_count: int = 0                   # Other-law citations

    # Metadata
    extraction_method: str = "html"
    processing_time_ms: float = 0.0

    # Errors (if any)
    errors: List[str] = field(default_factory=list)

    # Additive (#83): only present when set
    error_code: Optional[str] = None          # ErrorCode value of a failure
    lsi_seq: Optional[str] = None             # law.go.kr page id used (= MST)
    ef_yd: Optional[str] = None               # 시행일 of the law.go.kr page that was read
    warnings: List[str] = field(default_factory=list)
    upstream_requests: int = 0                # law.go.kr requests made (not in to_dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON response."""
        return {
            "success": self.success,
            "law_id": self.law_id,
            "law_name": self.law_name,
            "article": self.article,
            "citation_count": self.citation_count,
            "citations": self.citations,
            "internal_count": self.internal_count,
            "external_count": self.external_count,
            "extraction_method": self.extraction_method,
            "processing_time_ms": self.processing_time_ms,
            "errors": self.errors if self.errors else [],
            **({"error_code": self.error_code} if self.error_code else {}),
            **({"lsi_seq": self.lsi_seq} if self.lsi_seq else {}),
            **({"ef_yd": self.ef_yd} if self.ef_yd else {}),
            **({"warnings": list(self.warnings)} if self.warnings else {}),
        }


class CitationExtractor:
    """
    Extract citations from law.go.kr HTML pages.

    This extractor parses the pre-linked citations that law.go.kr provides
    in article HTML. Citations are identified by CSS classes:
    - sfon1: Law name (「법명」)
    - sfon2: Article (제N조, 제N조의M)
    - sfon3: Paragraph (제N항)
    - sfon4: Item (제N호)
    """

    # Endpoints (law.go.kr redesign, checked 2026-12-13, issue #83):
    # - the old per-article side panel LSW/lsSideInfoP.do now answers 404;
    # - the 한글주소 page /법령/<name> no longer holds a literal "lsiSeq=<digits>" (the value
    #   sits in <input id="lsiSeq" value="...">), which is what broke the old lsiSeq lookup.
    # The site now loads the whole pre-linked body from lsInfoR.do and scrolls to the anchor
    # J<조>:<가지>. lsiSeq is the MST (법령일련번호): lsInfoP.do?lsiSeq=<mst> renders that MST,
    # and its setInfoR() defaults name the 시행일(efYd) the site shows for it. lsInfoR.do needs
    # that exact efYd (any other date gives a 438-byte "기본정보 조회 실패" page), and only the
    # version the site shows carries the citation links (근로기준법 MST 286771: efYd 20261210
    # 377 links, its staged 20270610 none), so the DRF 기본정보 시행일자 is not used here.
    LAW_GO_KR = "https://www.law.go.kr"
    LAW_PAGE_URL = "https://www.law.go.kr/LSW/lsInfoP.do"
    LAW_BODY_URL = "https://www.law.go.kr/LSW/lsInfoR.do"

    # Regex patterns
    ARTICLE_PATTERN = re.compile(r'제(\d+)조(?:의(\d+))?')
    # "제46조부터 제48조" inside one link: law.go.kr links the whole range once
    RANGE_PATTERN = re.compile(r'제(\d+)조(?:의(\d+))?\s*(?:부터|에서)\s*제(\d+)조(?:의(\d+))?')
    MAX_RANGE_EXPANSION = 200
    PARAGRAPH_PATTERN = re.compile(r'제(\d+)항')
    ITEM_PATTERN = re.compile(r'제(\d+)호')
    LAW_NAME_PATTERN = re.compile(r'「([^」]+)」')
    FNCPOP_PATTERN = re.compile(r"fncLsLawPop\s*\(\s*['\"](\d+)['\"].*?['\"](\w+)['\"]")
    # setInfoR() on lsInfoP.do: lsPopViewAll2(lsiSeq ? lsiSeq : '284415', ancYd ? ancYd : '', ...)
    PAGE_DEFAULTS_PATTERN = re.compile(
        r"lsPopViewAll2\(\s*lsiSeq\s*\?\s*lsiSeq\s*:\s*'(?P<lsiSeq>\d*)'\s*,"
        r"\s*ancYd\s*\?\s*ancYd\s*:\s*'(?P<ancYd>\d*)'\s*,"
        r"\s*ancNo\s*\?\s*ancNo\s*:\s*'(?P<ancNo>\d*)'\s*,"
        r"\s*efYd\s*\?\s*efYd\s*:\s*'(?P<efYd>\d*)'\s*,"
        r"\s*nwJoYnInfo\s*\?\s*nwJoYnInfo\s*:\s*'(?P<nwJoYnInfo>\w*)'\s*,"
        r"\s*efGubun\s*\?\s*efGubun\s*:\s*'(?P<efGubun>\w*)'\s*,"
        r"\s*chrClsCd\s*\?\s*chrClsCd\s*:\s*'(?P<chrClsCd>\d*)'\s*,"
        r"\s*ancYnChk\s*\?\s*ancYnChk\s*:\s*'(?P<ancYnChk>\d*)'"
    )
    PAGE_LAW_NAME_PATTERN = re.compile(r'<input[^>]*\bid="lsNm"[^>]*\bvalue="([^"]*)"')
    BODY_FAILED_MARKER = "기본정보 조회 실패"
    PAGE_CACHE_TTL = 6 * 3600   # the efYd the site shows for an MST moves when a staged date arrives
    BODY_CACHE_SIZE = 3         # whole-law bodies (민법 about 1.2 MB each)
    MAX_ANTIBOT_HOPS = 3
    # Text cross-check (#83 review): mentions of 제N조 / 「법명」 in the article text vs. in its links
    MENTION_PATTERN = re.compile(r'제\d+조(?:의\d+)?|「[^」]+」')
    # "제1026조제1호 및 제2호": an item/paragraph listed right after a link, left without a link
    CONTINUATION_PATTERN = re.compile(r'^\s*(?:,|및|또는|ㆍ|와|과)\s*(제\d+(?:항|호))')
    LOW_LINK_DENSITY = 0.2      # links per article below this: the version is barely linked
    # "「근로기준법」(이하 "법"이라 한다) 제2조": the alias note does not break the citation
    ALIAS_GAP_PATTERN = re.compile(r'\(이하\s*[^()]{0,40}?(?:이라|라)\s*한다\)')
    # Gap between two article links that keeps them in one list, e.g. ", ",
    # " 및 ", "부터 ", "까지, ", "까지 및 "
    LIST_CONNECTOR_PATTERN = re.compile(
        r'(?:부터|까지)?\s*(?:(?:,|ㆍ|및|와|과|또는)\s*(?:및|또는)?)?'
    )

    def __init__(self, timeout: int = 15, request_delay: float = 0.1):
        """
        Initialize citation extractor.

        Args:
            timeout: HTTP request timeout in seconds (the whole-law body gets at least 30 s)
            request_delay: Delay between requests to avoid rate limiting
        """
        self.timeout = timeout
        self.request_delay = request_delay
        self._view_cache: Dict[tuple, Tuple[float, Dict[str, str]]] = {}  # (MST, KST day) -> (time, page defaults)
        self._body_cache: "OrderedDict[tuple, Tuple[float, str]]" = OrderedDict()  # (lsiSeq, efYd) -> body

    # ------------------------------------------------------------------ fetching

    def _client(self) -> httpx.AsyncClient:
        """One client per extraction, so cookies set by an anti-bot hop reach the body request."""
        return httpx.AsyncClient(timeout=max(self.timeout, 30), follow_redirects=True)

    async def _fetch(self, client: httpx.AsyncClient, method: str, url: str,
                     what: str, stats: Optional[Dict[str, int]] = None, **kwargs) -> httpx.Response:
        """One law.go.kr request, following its JS anti-bot hop (as LawAPIClient does).

        After a hop the original request (same method and form data) is sent again, since the
        hop only sets the session cookie; a GET may take the hop's own answer unless it is a 404.
        Each request is counted (``count_upstream_call`` and ``stats["requests"]``).
        Raises CitationFetchError (TIMEOUT / UPSTREAM_ERROR) with the reason."""
        from .client import LawAPIClient  # parser only; no import cycle at module load

        def is_antibot(resp: httpx.Response) -> bool:
            return resp.status_code == 200 and "location.assign" in resp.text

        async def send(m: str, u: str, **kw) -> httpx.Response:
            count_upstream_call()
            if stats is not None:
                stats["requests"] = stats.get("requests", 0) + 1
            return await client.request(m, u, **kw)

        try:
            response = await send(method, url, **kwargs)
            hops = 0
            while is_antibot(response):
                if hops >= self.MAX_ANTIBOT_HOPS:
                    raise CitationFetchError(
                        ErrorCode.UPSTREAM_ERROR,
                        f"law.go.kr {what}: 자동요청 차단 페이지를 {self.MAX_ANTIBOT_HOPS}번 거쳐도 통과하지 못했습니다")
                path = LawAPIClient._parse_antibot_url(response.text)
                if not path:
                    raise CitationFetchError(
                        ErrorCode.UPSTREAM_ERROR,
                        f"law.go.kr {what}: 자동요청 차단(JS 리다이렉트) 페이지를 해석하지 못했습니다")
                hops += 1
                logger.info(f"citation: following anti-bot redirect (hop {hops})")
                hop = await send("GET", self.LAW_GO_KR + path)
                if method == "GET" and hop.status_code != 404:
                    response = hop
                else:
                    response = await send(method, url, **kwargs)
        except httpx.TimeoutException:
            raise CitationFetchError(ErrorCode.TIMEOUT, f"law.go.kr {what}: 응답 시간 초과")
        except httpx.HTTPError as e:
            raise CitationFetchError(
                ErrorCode.UPSTREAM_ERROR, f"law.go.kr {what}: 연결 실패 ({e.__class__.__name__})")
        if response.status_code != 200:
            raise CitationFetchError(
                ErrorCode.UPSTREAM_ERROR, f"law.go.kr {what}: HTTP {response.status_code}")
        return response

    @staticmethod
    def _today_kst() -> str:
        return time.strftime("%Y%m%d", time.gmtime(time.time() + 9 * 3600))

    async def get_law_view(self, mst: str, client: Optional[httpx.AsyncClient] = None,
                           stats: Optional[Dict[str, int]] = None) -> Dict[str, str]:
        """The parameters law.go.kr's own page uses to load MST ``mst`` (lsiSeq = MST, efYd,
        ancYnChk, ...) plus ``law_name`` (the page's 법령명). One request; cached per KST day
        (the 시행일 shown for an MST moves when a staged date arrives) and at most PAGE_CACHE_TTL."""
        key = (mst, self._today_kst())
        hit = self._view_cache.get(key)
        if hit and time.time() - hit[0] < self.PAGE_CACHE_TTL:
            return hit[1]
        if client is None:
            async with self._client() as own:
                return await self.get_law_view(mst, own, stats)
        response = await self._fetch(client, "GET", self.LAW_PAGE_URL, "법령 화면(lsInfoP.do)", stats,
                                     params={"lsiSeq": mst})
        html = response.text
        m = self.PAGE_DEFAULTS_PATTERN.search(html)
        if not m:
            raise CitationFetchError(
                ErrorCode.UPSTREAM_ERROR,
                f"law.go.kr 법령 화면(lsInfoP.do?lsiSeq={mst})에 법령 정보가 없습니다. "
                "mst가 law.go.kr에 없는 법령일련번호이거나 화면 구조가 바뀌었을 수 있습니다")
        view = {k: (v or "") for k, v in m.groupdict().items()}
        if view["lsiSeq"] != mst:
            raise CitationFetchError(
                ErrorCode.UPSTREAM_ERROR,
                f"law.go.kr 법령 화면이 mst={mst} 대신 lsiSeq={view['lsiSeq'] or '(없음)'}을 보여 줍니다")
        if not re.fullmatch(r"\d{8}", view["efYd"]):
            raise CitationFetchError(
                ErrorCode.UPSTREAM_ERROR,
                f"law.go.kr 법령 화면(lsiSeq={mst})에서 시행일자(efYd)를 찾지 못했습니다")
        # what the browser sends when it is blank (setInfoR fallbacks)
        view["nwJoYnInfo"] = view["nwJoYnInfo"] or "Y"
        view["chrClsCd"] = view["chrClsCd"] or "010202"
        view["ancYnChk"] = view["ancYnChk"] or "0"
        name = self.PAGE_LAW_NAME_PATTERN.search(html)
        view["law_name"] = unescape(name.group(1)).strip() if name else ""
        self._view_cache = {k: v for k, v in self._view_cache.items() if k[1] == key[1]}
        self._view_cache[key] = (time.time(), view)
        return view

    async def get_law_body(self, view: Dict[str, str], client: Optional[httpx.AsyncClient] = None,
                           stats: Optional[Dict[str, int]] = None) -> str:
        """Whole pre-linked law body (lsInfoR.do), as the site loads it. Small LRU cache."""
        key = (view["lsiSeq"], view["efYd"])
        hit = self._body_cache.get(key)
        if hit and time.time() - hit[0] < self.PAGE_CACHE_TTL:
            self._body_cache.move_to_end(key)
            return hit[1]
        if client is None:
            async with self._client() as own:
                return await self.get_law_body(view, own, stats)
        data = {k: view[k] for k in ("lsiSeq", "ancYd", "ancNo", "efYd", "nwJoYnInfo",
                                     "efGubun", "chrClsCd", "ancYnChk")}
        await asyncio.sleep(self.request_delay)
        response = await self._fetch(client, "POST", self.LAW_BODY_URL, "법령 본문(lsInfoR.do)", stats,
                                     data=data)
        body = response.text
        if not re.search(r'id="J\d+:\d+"', body):
            reason = ("'기본정보 조회 실패'를 돌려줬습니다" if self.BODY_FAILED_MARKER in body
                      else "조문이 없는 페이지를 돌려줬습니다")
            raise CitationFetchError(
                ErrorCode.UPSTREAM_ERROR,
                f"law.go.kr 법령 본문(lsInfoR.do, lsiSeq={view['lsiSeq']}, efYd={view['efYd']})이 {reason}")
        self._body_cache[key] = (time.time(), body)
        self._body_cache.move_to_end(key)
        while len(self._body_cache) > self.BODY_CACHE_SIZE:
            self._body_cache.popitem(last=False)
        return body

    def link_coverage(self, html: str) -> Dict[str, Any]:
        """Compare 제N조 / 「법명」 mentions in the article text with those inside its links.

        The heading (제N조(제목)), <개정 …>/[본조신설 …] notes and the unlinked 'babl' copy are
        left out. ``unlinked`` lists mentions without a link; ``continuations`` lists 항/호 that
        follow a link in a list ("제1026조제1호 및 제2호") without their own link."""
        from collections import Counter
        from bs4 import NavigableString

        soup = BeautifulSoup(html, 'html.parser')
        for t in soup.select("ul.lawico01, span.bl, span.sfon, div.babl"):
            t.decompose()
        links = soup.find_all('a', class_=lambda x: x and 'link' in x and 'sfon' in x)
        in_text = Counter(m.replace(" ", "") for m in self.MENTION_PATTERN.findall(soup.get_text(" ")))
        in_links = Counter(m.replace(" ", "") for a in links
                           for m in self.MENTION_PATTERN.findall(a.get_text(" ")))
        unlinked = list((in_text - in_links).elements())
        continuations = []
        for a in links:
            nxt = a.next_sibling
            if isinstance(nxt, NavigableString):
                m = self.CONTINUATION_PATTERN.match(str(nxt))
                if m:
                    continuations.append(f"{a.get_text(strip=True)} …{m.group(1)}")
        return {"mentions": sum(in_text.values()), "linked": sum(in_links.values()),
                "unlinked": unlinked, "continuations": continuations}

    @staticmethod
    def article_html(body: str, article_no: int, article_branch: int = 0) -> Optional[str]:
        """The HTML of one article in a whole-law body: from its anchor J<조>:<가지> to the
        next anchor. None when the body has no such article."""
        anchor = f'id="J{article_no}:{article_branch}"'
        start = body.find(anchor)
        if start < 0:
            return None
        end = body.find('<a name="', start + len(anchor))
        return body[start + len(anchor):end if end >= 0 else len(body)]

    def parse_citations(
        self,
        html: str,
        source_law_name: str
    ) -> List[Citation]:
        """
        Parse citation links from article HTML.

        Args:
            html: Article HTML content
            source_law_name: Name of the source law (for internal/external classification)

        Returns:
            List of parsed citations (not yet consolidated)
        """
        soup = BeautifulSoup(html, 'html.parser')
        citations = []

        # Find all citation links (class contains "link" and "sfon")
        link_elements = soup.find_all(
            'a',
            class_=lambda x: x and 'link' in x and 'sfon' in x
        )

        # Most recently named external law (「법명」), used to resolve "같은 법".
        last_named_law: Optional[str] = None

        for link in link_elements:
            citation = self._parse_single_link(link, source_law_name)
            if not citation:
                continue
            citation.gap_before = self._gap_before(link)

            if citation.link_class == 'sfon1':
                text = citation.target_text
                family_name = (self._family_law(source_law_name, text)
                               if text in ('법', '영', '규칙') else None)
                if family_name and not citation.gap_before.rstrip().endswith('같은'):
                    # in a 시행령/시행규칙, "법" is the parent law and "영"/"규칙" its
                    # 시행령/시행규칙 (#83 review): external, not "이 법"
                    citation.citation_type = "external"
                    citation.target_law_name = family_name
                    last_named_law = family_name
                elif text in ('법', '영', '규칙'):
                    # "같은 [법]": the 같은/이 prefix is plain text before the link
                    prefix = citation.gap_before.rstrip()
                    if prefix.endswith('같은'):
                        text = '같은 법' + {'법': '', '영': ' 시행령', '규칙': ' 시행규칙'}[text]
                    elif prefix.endswith('이') and text == '법':
                        text = '이 법'
                    else:
                        text = '이 법'  # never report a law named "법"/"영"
                    citation.target_text = text
                    citation.citation_type = "internal"
                    citation.target_law_name = source_law_name
                if family_name and citation.citation_type == "external":
                    pass
                elif self.LAW_NAME_PATTERN.search(text):
                    last_named_law = citation.target_law_name
                elif '같은 법' in text and '이 법' not in text:
                    # "같은 법" = the law named most recently, not the source law
                    if last_named_law and last_named_law != source_law_name:
                        suffix = self._same_law_suffix(link, text)
                        citation.target_law_name = last_named_law + suffix
                        citation.citation_type = "external"
                elif '이 법' in text:
                    # "이 법" = the source law; later "같은 법" refers to it
                    last_named_law = None

            if citation.link_class == 'sfon2' and citation.range_end is not None:
                citations.append(citation)
                citations.extend(self._expand_range(citation, include_end=True))
                continue
            if (citation.link_class == 'sfon2' and citation.gap_before.strip() == '부터'
                    and citations and citations[-1].link_class == 'sfon2'
                    and citations[-1].target_article is not None):
                # "제46조" + "부터" + "제48조" as two links: add what lies between
                start = citations[-1]
                citation.range_text = f"{start.target_text}부터 {citation.target_text}"
                start.range_text = citation.range_text
                start.range_end = (citation.target_article or 0, citation.target_article_branch or 0)
                citations.extend(self._expand_range(start, include_end=False))

            citations.append(citation)

        return citations

    def _expand_range(self, start: Citation, include_end: bool) -> List[Citation]:
        """Citations for the articles after ``start`` up to its range end.

        Only whole articles between two plain article numbers (제46조부터 제48조) can be
        listed; branch articles inside the range (제46조의2) are part of the range but are
        not enumerated, which ``range_note`` says on every article taken from a range.
        """
        end_article, end_branch = start.range_end or (None, 0)
        first = start.target_article
        if end_article is None or first is None:
            return []
        start.range_end = None
        branches = bool(start.target_article_branch) or bool(end_branch)
        note = None
        if branches or end_article < first or end_article - first > self.MAX_RANGE_EXPANSION:
            note = ("범위의 시작/끝에 가지조문(의N)이 있거나 범위가 너무 커서 중간 조문을 나열하지 못했습니다. "
                    f"원문 범위: {start.range_text}")
            numbers = [(end_article, end_branch)] if (include_end and end_article >= first) else []
        else:
            numbers = [(n, 0) for n in range(first + 1, end_article + (1 if include_end else 0))]
            note = ("범위 사이의 가지조문(제N조의M)은 나열하지 않았습니다. "
                    f"원문 범위: {start.range_text}")
        start.range_note = note
        clones = []
        for number, branch in numbers:
            label = f"제{number}조" + (f"의{branch}" if branch else "")
            clones.append(Citation(
                target_text=label,
                target_ref_id=None,  # the range link's ref_id belongs to the start article only
                target_type=start.target_type,
                target_article=number,
                target_article_branch=branch or None,
                citation_type=start.citation_type,
                link_class='sfon2',
                gap_before=",",
                range_text=start.range_text,
                range_note=note,
            ))
        return clones

    @staticmethod
    def _family_law(source_law_name: str, word: str) -> Optional[str]:
        """In a 시행령/시행규칙, the law a bare "법"/"영"/"규칙" link names; None when it is the
        source itself or the source is not a 시행령/시행규칙."""
        m = re.match(r'^(.*\S)\s*(시행령|시행규칙)$', (source_law_name or "").strip())
        if not m:
            return None
        parent, kind = m.group(1), m.group(2)
        target = {'법': parent, '영': f"{parent} 시행령", '규칙': f"{parent} 시행규칙"}[word]
        return None if target.endswith(kind) else target

    @staticmethod
    def _gap_before(link) -> str:
        """Plain text between the previous citation link and this one."""
        parts = []
        for sib in link.previous_siblings:
            if getattr(sib, 'name', None) == 'a':
                break
            parts.append(sib.get_text() if hasattr(sib, 'get_text') else str(sib))
        return "".join(reversed(parts))

    def _same_law_suffix(self, link, text: str) -> str:
        """Return ' 시행령'/' 시행규칙' for "같은 법 시행령" forms, else ''."""
        following = ""
        sib = link.next_sibling
        if sib is not None and getattr(sib, 'name', None) != 'a':
            following = str(sib).lstrip()
        for suffix in (" 시행규칙", " 시행령"):
            word = suffix.strip()
            if word in text or following.startswith(word):
                return suffix
        return ""

    def _parse_single_link(
        self,
        link,
        source_law_name: str
    ) -> Optional[Citation]:
        """Parse a single citation link element."""
        onclick = link.get('onclick', '')
        link_text = link.get_text(strip=True)
        classes = link.get('class', [])

        # Extract ref_id and type from onclick="fncLsLawPop('123','JO','')"
        match = self.FNCPOP_PATTERN.search(onclick)
        if not match:
            return None

        ref_id = match.group(1)
        ref_type = match.group(2)

        # Determine link class (sfon1, sfon2, sfon3, sfon4)
        link_class = ""
        for cls in classes:
            if cls.startswith('sfon'):
                link_class = cls
                break

        citation = Citation(
            target_text=link_text,
            target_ref_id=ref_id,
            target_type=ref_type,
            link_class=link_class
        )

        # Parse target details based on link class
        if link_class == 'sfon1':
            # Law name: 「법명」
            law_match = self.LAW_NAME_PATTERN.search(link_text)
            if law_match:
                citation.target_law_name = law_match.group(1)
                citation.citation_type = "external"
            elif '같은 법' in link_text or '이 법' in link_text:
                citation.citation_type = "internal"
                citation.target_law_name = source_law_name
            else:
                citation.target_law_name = link_text
                citation.citation_type = "external"

        elif link_class == 'sfon2':
            # Article: 제N조 or 제N조의M
            citation.citation_type = "internal"
            art_match = self.ARTICLE_PATTERN.search(link_text)
            if art_match:
                citation.target_article = int(art_match.group(1))
                if art_match.group(2):
                    citation.target_article_branch = int(art_match.group(2))
            range_match = self.RANGE_PATTERN.search(link_text)
            if range_match:
                citation.range_text = range_match.group(0)
                citation.range_end = (int(range_match.group(3)), int(range_match.group(4) or 0))

        elif link_class == 'sfon3':
            # Paragraph: 제N항
            citation.citation_type = "internal"
            para_match = self.PARAGRAPH_PATTERN.search(link_text)
            if para_match:
                citation.target_paragraph = int(para_match.group(1))

        elif link_class == 'sfon4':
            # Item: 제N호
            citation.citation_type = "internal"
            item_match = self.ITEM_PATTERN.search(link_text)
            if item_match:
                citation.target_item = int(item_match.group(1))

        return citation

    def consolidate_citations(self, citations: List[Citation]) -> List[Citation]:
        """
        Consolidate sequential citations into complete references.

        Law.go.kr HTML has separate <a> tags for law name, article, paragraph, etc.
        This function merges them into single citation objects.

        Example: 「형법」 + 제20조 + 제1항 → one citation with all fields

        Args:
            citations: List of parsed citations (one per HTML link)

        Returns:
            List of consolidated citations
        """
        if not citations:
            return []

        consolidated = []
        current_external_law = None
        current_internal_article_idx = None  # Index of last internal article citation

        for citation in citations:
            if citation.link_class == 'sfon1':
                # New law reference - resets internal article tracking
                current_internal_article_idx = None
                if citation.citation_type == "external":
                    current_external_law = citation.target_law_name
                else:
                    current_external_law = None
                consolidated.append(citation)

            elif citation.link_class == 'sfon2':
                # Article reference
                if current_external_law and len(consolidated) > 0:
                    last = consolidated[-1]
                    if (last.citation_type == "external" and
                        last.target_law_name == current_external_law):
                        # "같은 조" (no 제N조 in the link): same article as before
                        if (citation.target_article is None and
                                last.target_article is not None):
                            consolidated.append(Citation(
                                target_text=citation.target_text,
                                target_ref_id=citation.target_ref_id,
                                target_type=citation.target_type,
                                target_law_name=last.target_law_name,
                                target_article=last.target_article,
                                target_article_branch=last.target_article_branch,
                                citation_type="external",
                                link_class=citation.link_class
                            ))
                            continue
                        # Check if external law already has an article. An
                        # article-less law only takes an article that follows
                        # it directly, not one from a later clause.
                        gap0 = citation.gap_before.strip()
                        if (last.target_article is None and
                                (gap0 in ('', '시행령', '시행규칙')
                                 or self.ALIAS_GAP_PATTERN.fullmatch(gap0))):
                            # Merge article into external law citation
                            last.target_article = citation.target_article
                            last.target_article_branch = citation.target_article_branch
                            last.target_text += " " + citation.target_text
                            last.range_text = citation.range_text
                            last.range_note = citation.range_note
                            current_internal_article_idx = None
                            continue
                        # "「법」 제14조와 제15조": a bare article joined by a
                        # connector belongs to the same external law
                        gap = citation.gap_before.strip()
                        if gap and self.LIST_CONNECTOR_PATTERN.fullmatch(gap):
                            consolidated.append(Citation(
                                target_text=citation.target_text,
                                target_ref_id=citation.target_ref_id,
                                target_type=citation.target_type,
                                target_law_name=last.target_law_name,
                                target_article=citation.target_article,
                                target_article_branch=citation.target_article_branch,
                                citation_type="external",
                                link_class=citation.link_class,
                                range_text=citation.range_text,
                                range_note=citation.range_note,
                            ))
                            continue
                        # Else: external law already has article, treat as new internal

                # New internal article reference - breaks external law context
                current_external_law = None
                citation.citation_type = "internal"
                consolidated.append(citation)
                current_internal_article_idx = len(consolidated) - 1

            elif citation.link_class in ('sfon3', 'sfon4'):
                # Paragraph (sfon3) or Item (sfon4) reference
                merged = False

                # Try to merge with external law citation
                if current_external_law and len(consolidated) > 0:
                    last = consolidated[-1]
                    if (last.citation_type == "external" and
                        last.target_law_name == current_external_law):
                        # Check if already has paragraph/item
                        if ((citation.target_paragraph and last.target_paragraph) or
                            (citation.target_item and last.target_item)):
                            # Create a copy with same context but new paragraph/item
                            new_citation = Citation(
                                target_text=citation.target_text,
                                target_ref_id=citation.target_ref_id,
                                target_type=citation.target_type,
                                target_law_name=last.target_law_name,
                                target_article=last.target_article,
                                target_article_branch=last.target_article_branch,
                                target_paragraph=citation.target_paragraph,
                                target_item=citation.target_item,
                                citation_type="external",
                                link_class=citation.link_class
                            )
                            consolidated.append(new_citation)
                        else:
                            if citation.target_paragraph:
                                last.target_paragraph = citation.target_paragraph
                            if citation.target_item:
                                last.target_item = citation.target_item
                            last.target_text += " " + citation.target_text
                        merged = True

                # Try to merge with previous internal article citation
                elif current_internal_article_idx is not None:
                    last_article = consolidated[current_internal_article_idx]
                    if (last_article.citation_type == "internal" and
                        last_article.target_article):
                        # Check if already has paragraph/item
                        if ((citation.target_paragraph and last_article.target_paragraph) or
                            (citation.target_item and last_article.target_item)):
                            # Create copy with same article but new paragraph/item
                            new_citation = Citation(
                                target_text=citation.target_text,
                                target_ref_id=citation.target_ref_id,
                                target_type=citation.target_type,
                                target_law_name=last_article.target_law_name,
                                target_article=last_article.target_article,
                                target_article_branch=last_article.target_article_branch,
                                target_paragraph=citation.target_paragraph,
                                target_item=citation.target_item,
                                citation_type="internal",
                                link_class=citation.link_class
                            )
                            consolidated.append(new_citation)
                        else:
                            if citation.target_paragraph:
                                last_article.target_paragraph = citation.target_paragraph
                            if citation.target_item:
                                last_article.target_item = citation.target_item
                            last_article.target_text += " " + citation.target_text
                        merged = True

                if not merged:
                    # Standalone paragraph/item reference
                    citation.citation_type = "internal"
                    consolidated.append(citation)

        return self._dedupe_range_overlaps(consolidated)

    @staticmethod
    def _dedupe_range_overlaps(citations: List[Citation]) -> List[Citation]:
        """Drop an article listed twice when one of the two comes from a range
        ("제46조부터 제48조까지 및 제47조"). Repeated plain citations are kept as written."""
        def key(c: Citation):
            return (c.citation_type, c.target_law_name, c.target_article, c.target_article_branch,
                    c.target_paragraph, c.target_item)

        seen: Dict[tuple, Citation] = {}
        result: List[Citation] = []
        for c in citations:
            k = key(c)
            first = seen.get(k)
            if first is not None and (c.range_text or first.range_text) and c.target_article is not None:
                if c.range_text and not first.range_text:
                    first.range_text = c.range_text
                    first.range_note = first.range_note or c.range_note
                continue
            seen.setdefault(k, c)
            result.append(c)
        return result

    async def extract_citations(
        self,
        mst: str,
        law_name: str,
        article: int,
        article_branch: int = 0
    ) -> CitationResult:
        """
        Extract all citations from a specific law article.

        Args:
            mst: Law MST code (법령일련번호)
            law_name: Law name for display and internal/"이 법" classification (the page is
                found by mst; a different 법령명 on that page only adds a warning)
            article: Article number (조번호)
            article_branch: Article branch number (조가지번호, default 0)

        Returns:
            CitationResult with all extracted citations
        """
        start_time = time.time()
        errors = []
        warnings: List[str] = []
        stats: Dict[str, int] = {"requests": 0}

        # Build article display string
        article_display = f"제{article}조"
        if article_branch > 0:
            article_display += f"의{article_branch}"

        def failed(code: str, message: str, view: Optional[Dict[str, str]] = None) -> CitationResult:
            return CitationResult(
                success=False,
                law_id=mst,
                law_name=law_name,
                article=article_display,
                citation_count=0,
                citations=[],
                processing_time_ms=round((time.time() - start_time) * 1000, 2),
                errors=[f"[{code}] {message}"],
                error_code=code,
                lsi_seq=(view or {}).get("lsiSeq"),
                ef_yd=(view or {}).get("efYd"),
                upstream_requests=stats["requests"],
            )

        # Step 1: the law.go.kr page of this MST (lsiSeq = MST) and the whole pre-linked body,
        # through one client so an anti-bot cookie set on the page also reaches the body
        view: Optional[Dict[str, str]] = None
        try:
            async with self._client() as client:
                view = await self.get_law_view(mst, client, stats)
                body = await self.get_law_body(view, client, stats)
        except CitationFetchError as e:
            return failed(e.code, e.message, view)

        # Step 2: cut out the article
        html = self.article_html(body, article, article_branch)
        if html is None:
            return failed(
                ErrorCode.ARTICLE_NOT_FOUND,
                f"{article_display}이(가) law.go.kr 본문(lsiSeq={view['lsiSeq']}, "
                f"시행일 {view['efYd']})에 없습니다. 조문 번호나 mst(시행일 버전)를 확인하세요",
                view)

        page_name = view.get("law_name") or ""
        if page_name and _name_key(page_name) != _name_key(law_name):
            # not an error: law_name may be a 약칭 (the tool verifies it with an OC)
            warnings.append(
                f"law.go.kr에서 mst={mst}의 법령명은 '{page_name}'입니다(law_name='{law_name}')")
        # the page's own name decides "이 법"/internal and the 시행령 parent (#83 review)
        source_name = page_name or law_name

        version = f"lsiSeq={view['lsiSeq']}, 시행일 {view['efYd']}"
        body_links = body.count("fncLsLawPop")
        body_articles = len(re.findall(r'id="J\d+:\d+"', body))
        if body_links == 0:
            warnings.append(
                f"law.go.kr 본문({version})에 인용 링크가 하나도 없습니다. "
                "이 버전에는 법제처가 링크를 달아 두지 않은 것으로 보이며, 0건은 인용이 없다는 뜻이 아닙니다")
        elif body_links < self.LOW_LINK_DENSITY * body_articles:
            warnings.append(
                f"law.go.kr 본문({version})은 조문 {body_articles}개에 인용 링크가 {body_links}개뿐입니다. "
                "이 버전(연혁·시행예정 등)은 링크가 거의 달려 있지 않아 인용 목록이 크게 빠질 수 있습니다")
        coverage = self.link_coverage(html)
        missing = len(coverage["unlinked"]) + len(coverage["continuations"])
        if missing:
            examples = (coverage["unlinked"] + coverage["continuations"])[:5]
            warnings.append(
                f"{article_display} 본문에 링크 없는 언급이 {missing}개 있습니다"
                f"(조문·법령 언급 {coverage['mentions']}개 중 링크된 것 {coverage['linked']}개"
                + (f"; 링크 뒤 링크 없는 항·호 나열 {len(coverage['continuations'])}개" if coverage["continuations"] else "")
                + f"; 예: {', '.join(examples)}). 링크 없는 언급은 인용 목록에 없으므로 "
                "0건·누락은 인용이 없다는 뜻이 아닙니다. 조문 본문으로 확인하세요")

        # Step 3: Parse citations
        raw_citations = self.parse_citations(html, source_name)

        # Step 4: Consolidate citations
        consolidated = self.consolidate_citations(raw_citations)

        # Step 5: Convert to dict format
        citation_dicts = [c.to_dict() for c in consolidated]

        # Step 6: Count internal vs external
        internal_count = sum(1 for c in consolidated if c.citation_type == "internal")
        external_count = sum(1 for c in consolidated if c.citation_type == "external")

        processing_time = (time.time() - start_time) * 1000  # Convert to ms

        return CitationResult(
            success=True,
            law_id=mst,
            law_name=law_name,
            article=article_display,
            citation_count=len(consolidated),
            citations=citation_dicts,
            internal_count=internal_count,
            external_count=external_count,
            extraction_method="html",
            processing_time_ms=round(processing_time, 2),
            errors=errors,
            lsi_seq=view["lsiSeq"],
            ef_yd=view["efYd"],
            warnings=warnings,
            upstream_requests=stats["requests"],
        )


def _name_key(v: str) -> str:
    """Compare key for law names: drop 「」, parenthetical suffixes and whitespace."""
    v = re.sub(r"[「」『』]", "", v or "")
    v = re.sub(r"[(（][^)）]*[)）]", "", v)
    return re.sub(r"\s+", "", v)


# Module-level extractor instance (reused across requests)
_extractor: Optional[CitationExtractor] = None


def get_extractor() -> CitationExtractor:
    """Get or create the module-level citation extractor."""
    global _extractor
    if _extractor is None:
        _extractor = CitationExtractor()
    return _extractor


async def extract_article_citations(
    mst: str,
    law_name: str,
    article: int,
    article_branch: int = 0
) -> Dict[str, Any]:
    """
    Convenience function to extract citations from an article.

    Args:
        mst: Law MST code
        law_name: Law name
        article: Article number
        article_branch: Article branch number (default 0)

    Returns:
        Citation result as dictionary
    """
    extractor = get_extractor()
    result = await extractor.extract_citations(mst, law_name, article, article_branch)
    out = result.to_dict()
    # for callers that count upstream requests (legal_resolver); article_citation drops it
    out["_upstream_requests"] = result.upstream_requests
    return out
