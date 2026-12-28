"""Per-tool policy metadata (contract v1) published as MCP ``_meta["lexlink/policy"]``.

Every tool must have exactly one entry in ``TOOL_POLICIES``; ``create_server()`` refuses to
register a tool without one. The values come from reading each tool's code and measuring
live responses, and consumers use them to decide what to expose. The contract is described
in docs/API_REFERENCE.md ("도구 정책 메타데이터").

Rules used to fill the table:

* ``evidence``: ``primary`` = the response's statute or decision text fields (조문 본문,
  판시사항, 법령명, ID, 날짜 ...) carry the upstream wording; in primary text LexLink may
  only tidy whitespace and join 조/항/호/목 units (``article_unit_text``), and never changes
  characters. Sorting, filtering, repaging, or LexLink-computed values in separate fields
  (``in_force``, flags, diffs) still count as primary. ``derived`` = the original wording
  itself is edited or reconstructed, so its characters may differ from the original
  (``oldAndNew_service``). ``heuristic`` = estimates, statistics, summaries. ``none`` = no
  legal content. A list/search tool is ``primary`` unless it rewrites wording
  (``elaw_search`` strips markup, ``drlaw_search`` rebuilds an HTML page as a table).
* ``size``: ``large`` = the representative measured size is about 100KB or more AND the
  provided controls (``jo``, ``sections``, ``display``, ``id`` ...) cannot bring it below
  that. A tool that is huge only when called without its control (``eflaw_service`` without
  ``jo``) is ``normal``; ``notes`` says what the control is and the measured range.
* ``upstream_calls``: the usual maximum number of law.go.kr requests per tool call for a
  typical law or query (cold cache). Anti-bot redirect hops are not counted; extra history
  pages on large laws and other larger caps are in ``notes``. 일시 오류 재시도는 도구 호출당 최대 1회이며
  upstream_calls 상한 안에서만(상한 없는 도구는 +1) (#141: law.go.kr 5xx·본문 없는 404를 한 번 다시 보냄).
* ``may_expose_credential``: true only if a response can contain the OC after client redaction.
"""

from typing import Any, Optional

META_KEY = "lexlink/policy"
POLICY_VERSION = 1

CATEGORIES = frozenset({
    "law", "law_history", "law_compare", "admin_rule", "ordinance", "treaty", "precedent",
    "constitutional", "interpretation", "admin_appeal", "committee", "knowledge", "chain",
    "assist", "meta",
})
EVIDENCE = frozenset({"primary", "derived", "heuristic", "none"})
SIZES = frozenset({"normal", "large"})
FIELDS = frozenset({
    "version", "category", "evidence", "size", "upstream_calls", "may_expose_credential", "notes",
})
NOTES_MAX = 300


def validate_policy(policy: Any) -> dict:
    """Return ``policy`` if it satisfies contract v1, else raise ``ValueError``."""
    if not isinstance(policy, dict):
        raise ValueError("policy must be a dict")
    extra = set(policy) - FIELDS
    missing = (FIELDS - {"notes"}) - set(policy)
    if extra or missing:
        raise ValueError(f"policy fields: unexpected {sorted(extra)}, missing {sorted(missing)}")
    v = policy["version"]
    if type(v) is not int or v != POLICY_VERSION:
        raise ValueError(f"version must be {POLICY_VERSION}, got {v!r}")
    for key, allowed in (("category", CATEGORIES), ("evidence", EVIDENCE), ("size", SIZES)):
        if policy[key] not in allowed:
            raise ValueError(f"{key} must be one of {sorted(allowed)}, got {policy[key]!r}")
    n = policy["upstream_calls"]
    if type(n) is not int or n < 0:
        raise ValueError(f"upstream_calls must be a non-negative integer, got {n!r}")
    if type(policy["may_expose_credential"]) is not bool:
        raise ValueError("may_expose_credential must be a bool")
    if "notes" in policy:
        notes = policy["notes"]
        if not isinstance(notes, str) or not notes.strip() or len(notes) > NOTES_MAX:
            raise ValueError(f"notes must be a non-empty string of at most {NOTES_MAX} characters")
    return policy


def _p(category: str, evidence: str, size: str, upstream_calls: int,
       notes: Optional[str] = None, *, credential: bool = False) -> dict:
    policy = {
        "version": POLICY_VERSION,
        "category": category,
        "evidence": evidence,
        "size": size,
        "upstream_calls": upstream_calls,
        "may_expose_credential": credential,
    }
    if notes:
        policy["notes"] = notes
    return validate_policy(policy)


TOOL_POLICIES: dict[str, dict] = {
    "eflaw_search": _p("law", "primary", "normal", 1),
    "law_search": _p("law", "primary", "normal", 1),
    "eflaw_service": _p("law", "primary", "normal", 2, "sections 생략·jo 없음: 조문 2만자 이하는 전체, 초과는 목차(brief). full=전체(민법 1.28MB), offset/max_chars=조문단위 쪽. jo 지정 시 2~4KB. sections=brief+jo는 목차용 전체 조회로 2회"),
    "law_service": _p("law", "primary", "normal", 2, "sections 생략·jo 없음: 조문 2만자 이하는 전체, 초과는 목차(brief). full=전체(민법 1.19MB), offset/max_chars=조문단위 쪽. jo 지정 시 2~3KB. sections=brief+jo는 목차용 전체 조회로 2회"),
    "eflaw_josub": _p("law", "primary", "normal", 1),
    "law_josub": _p("law", "primary", "normal", 1),
    "elaw_search": _p("law", "derived", "normal", 1, "업스트림이 법령명에 넣은 강조 마크업을 제거함(문자가 원문과 다를 수 있음)"),
    "elaw_service": _p("law", "primary", "large", 1, "영문 법령 본문, 크기 제어 없음. 측정 77KB, 상법 1.1MB"),
    "lsDelegated_service": _p("law", "primary", "normal", 1, "jo 없으면 민법 17KB, 법령ID 000900 392KB, 건축법 3.9MB(업스트림 3.69MB). jo는 클라이언트 측 필터: 건축법 조문별 중앙값 2.3KB, 100KB 초과 5/140조(최대 제80조 283KB)"),
    "article_citation": _p("law", "derived", "normal", 4, "OC 있으면 인용 대상 확인 1회(+법령약칭명 조회 1회), 법령 화면(mst) 1회 + 법령 본문 HTML 1회(같은 법령은 캐시, 차단 우회 시 추가). 스크래핑으로 재구성한 인용 목록"),
    "lsAbrv_search": _p("law", "primary", "normal", 1, "업스트림 2.3MB 목록을 서버가 걸러 요청한 페이지만 반환"),
    "licbyl_search": _p("law", "primary", "normal", 1, "별표서식 링크만 반환"),
    "admrul_search": _p("admin_rule", "primary", "normal", 1),
    "admrul_service": _p("admin_rule", "primary", "normal", 1, "측정 1.4~122KB(표본 소수), 크기 제어 없음"),
    "ordin_search": _p("ordinance", "primary", "normal", 1),
    "ordin_service": _p("ordinance", "primary", "normal", 1, "verify_id=true는 mst=id 요청 1회를 더해 2회. 측정 44건 중앙값 약 18KB, 범위 1.7~292KB, 100KB 이상 6건(대도시 도시계획·건축 조례). 크기 제어 없음"),
    "ordinLsCon_search": _p("ordinance", "primary", "normal", 1),
    "lnkLs_search": _p("ordinance", "primary", "normal", 1),
    "lnkLsOrdJo_search": _p("ordinance", "primary", "normal", 1),
    "lnkDep_search": _p("ordinance", "primary", "normal", 1),
    "drlaw_search": _p("ordinance", "derived", "normal", 1, "업스트림 HTML에 OC가 포함될 수 있고 클라이언트가 제거함(may_expose_credential=false는 이 제거에 의존). HTML을 표로 재구성. 기본 20행 약 16KB, display=100 약 78KB"),
    "trty_search": _p("treaty", "primary", "normal", 1),
    "trty_service": _p("treaty", "primary", "normal", 1, "측정 5KB~약 970KB(id 7297), 중앙값 약 50KB, 크기 제어 없음"),
    "prec_search": _p("precedent", "primary", "normal", 1, "키워드 기본 search=2(본문). case_type은 업스트림 한 쪽 100행을 LexLink가 거른 결과(display 무시, totalCnt는 거르기 전). 같은 판결의 중복 판례일련번호는 ranked_data에서 same_case_ids로 묶음(raw_content는 그대로). 사건번호 하나인 query는 nb로 라우팅. 선고일자 이상은 date_warning으로만 표시"),
    "prec_service": _p("precedent", "primary", "normal", 1, "전문 측정 10~110KB. sections 생략 시 본문 2만자 이하는 전문, 초과는 brief(축약본). full=전문 그대로, offset/max_chars=쪽 단위. 본문 미제공 판례는 NOT_FOUND. 호출 수 1은 check_overruled=false(기본) 기준. true이면 prec_status 스캔을 더해 통상 7회, 최대 약 18회로 늘고 최대 30초까지 걸리며 overruled_check는 휴리스틱 추정(본문은 primary 그대로). 기본 응답은 불변"),
    "prec_status": _p("precedent", "heuristic", "normal", 7, "변경 여부 추정. 사건번호 확인 1~4(연도 두 표기, 앞부분 일치라 첫 20건에 없으면 100건씩 2쪽까지) + 인용 판결 목록 1~3쪽(100건/쪽, 표기가 다르면 한 번 더) + 후보 전원합의체 본문 max_scan(기본 5, 최대 10)회. 통상 7회 이내, 최대 약 18회(표지 형식·사건번호 해석 보완으로 호출 수는 불변). 인식: (변경)·(폐기)·[폐기]·(…, 변경)·'변경된 판례' 목록·'… 판결 등 … 변경하기로 한다' 문장. 사건을 지목하지 않는 '등' 선언은 연결 못 함. '변경 없음'을 단정하지 않음"),
    "law_constitutional_check": _p("constitutional", "heuristic", "normal", 10, "헌재 결정 주문 분류, 단서일 뿐 효력 판단 아님. 법령명 확인 1(#78 해석기: 첫 쪽에 없으면 현행 재검색 +1, 약칭표 밖 법령약칭명이면 target=law +1) + 본문 검색 1 + 결정 본문 max_scan(기본 8, 최대 12)회, 통상 10회 이내 최대 16회. law_as_of(8회 상한)와 분리"),
    "detc_search": _p("constitutional", "primary", "normal", 1),
    "detc_service": _p("constitutional", "primary", "normal", 1),
    "expc_search": _p("interpretation", "primary", "normal", 1),
    "expc_service": _p("interpretation", "primary", "normal", 1),
    "cgm_expc_search": _p("interpretation", "primary", "normal", 1),
    "cgm_expc_service": _p("interpretation", "primary", "normal", 1),
    "decc_search": _p("admin_appeal", "primary", "normal", 1),
    "decc_service": _p("admin_appeal", "primary", "normal", 1),
    "special_decc_search": _p("admin_appeal", "primary", "normal", 1),
    "special_decc_service": _p("admin_appeal", "primary", "normal", 1),
    "committee_search": _p("committee", "primary", "normal", 1),
    "committee_service": _p("committee", "primary", "normal", 1, "크기 제어 없음. 대부분 45KB 이하, 공정거래위원회 사건은 50~345KB"),
    "aiSearch": _p("knowledge", "primary", "normal", 1, "조문 전문 포함. 기본 측정 24~47KB(3개 질의), display=50은 174~351KB"),
    "aiRltLs_search": _p("knowledge", "primary", "normal", 1),
    "lstrm_ai_search": _p("knowledge", "primary", "normal", 1),
    "dlytrm_search": _p("knowledge", "primary", "normal", 1),
    "lstrm_rlt_search": _p("knowledge", "primary", "normal", 1),
    "dlytrm_rlt_search": _p("knowledge", "primary", "normal", 1, "대체로 40KB 내외(직접 측정 9~97KB), 공무원은 약 207KB. trm_rlt_cd로 일부 축소 가능"),
    "lstrm_rlt_jo_search": _p("knowledge", "primary", "large", 1, "offset/limit로 연계법령을 나눔(#118). 업스트림 원문 측정 계약 9.8MB, 선의 181KB"),
    "jo_rlt_lstrm_search": _p("knowledge", "primary", "normal", 1, "대부분 3~30KB, 소득세법 제12조는 약 390KB"),
    "ls_rlt_search": _p("knowledge", "primary", "normal", 1, "측정 4~49KB(3개 질의), 질의에 따라 더 클 수 있음"),
    "lstrm_search": _p("knowledge", "primary", "normal", 1),
    "lstrm_service": _p("knowledge", "primary", "normal", 1),
    "law_as_of": _p("law_history", "primary", "normal", 8, "조문 지정 3~4회(검색·이력·본문 전체, 현재본 비교 +1). 단계 시행 MST면 이후 시행일마다 전문 +1회, 예산 안에서(#91, 나머지는 not_compared). 본문 전체에 조문 없으면 JO 확인 +1, 공포일 역전 +1~2, 조문 없음 이웃 확인 +최대 3, 이름 재검색·약칭 +1, 긴 이력 페이지 추가. 기간 모드: 개정본 20개(약 20~26회, period_after). include_transitional +1"),
    "law_amendment_summary": _p("law_history", "primary", "normal", 2, "통상 2회, 대형 법령은 이력 페이지 추가로 2~4회. 법령명이 첫 쪽에 정확히 없으면 현행 재검색 +1회"),
    "article_amendment_diff": _p("law_history", "primary", "normal", 5, "MST 2회, 날짜(#108) 통상 4회(법령명·이력·조문 2). 논리 요청 상한 5(넘으면 CALL_BUDGET, 법령명+eflaw 미신청 포함), 미신청 확인·안티봇 홉은 별도"),
    "law_info": _p("law", "primary", "normal", 3, "제개정이유·소관부처·연락부서만 반환(조문 제외). 업스트림은 법령 전체 조회로만 제개정이유를 주므로 민법 약 1.2MB를 읽음. 이유는 reason_max_chars(기본 3000)로 쪽 단위. law_name은 법령명 검색 1~2(재검색 포함) + 본문 1 = 최대 3회, id는 mst 확인 1 + 본문 1, mst는 1회"),
    "upcoming_changes": _p("law_history", "primary", "normal", 11, "법령명 검색 1~2(정확한 이름이 첫 검색에 없으면 현행 한정 재검색 1회 추가) + 이력 최대 3쪽(300행, 최신순; 넘으면 warnings) + article 지정 시 시행예정 버전당 2회, 최대 3버전(+6). 최대 11회. 응답: 버전당 본문 2500자·변경 20줄, 전체 본문 12000자로 제한"),
    "article_penalties": _p("law", "derived", "normal", 5, "법령명 검색 1~3 + 본문 1 + 과태료 조항이 걸릴 때만 시행령 검색 1 + 본문 1. 앞 단계가 3회를 넘으면 시행령은 조회하지 않고 확인 필요로 알림(최대 5회). as_of: 법·시행령 연혁 각 +1(통상 5), 상한 5(CALL_BUDGET). 형종·상한·별표 행은 LexLink가 해석한 값이고 원문 clause_text가 1차 근거"),
    "annex_as_of": _p("law_history", "derived", "normal", 5, "법령명 검색 1 + 법령ID 연혁 최신순 1~3 + 기준일 시행본 본문 1, 통상 3회(동명 구법 +2). 논리 요청 상한 5(넘으면 CALL_BUDGET). rows는 LexLink가 별표 표를 해석한 값이고 text(원문 줄)가 1차 근거. 응답 약 22,000자 이내, offset으로 이어받기"),
    "law_hierarchy": _p("law", "primary", "normal", 5, "lsStmd 체계도(항상 현행, 이름·ID만). law_name은 이름 해석 최대 4회(넘으면 구조화 오류)+lsStmd 1=최대 5회, 통상 2회, law_id/mst 1회. 업스트림 최대 1MB(건축법)를 단계당 30건(자치법규 10)·전체 100건(최대 500)으로 잘라 반환(실측 5~57KB, 최대 약 130KB)"),
    "oldAndNew_search": _p("law_history", "primary", "normal", 1),
    "oldAndNew_service": _p("law_history", "derived", "normal", 1, "가공물, 원문 대조는 eflaw_service/law_as_of"),
    "lsJoHstInf_search": _p("law_history", "primary", "normal", 1, "id/display/jo로 줄임. reg_dt만 주면 기본 display=20에서 측정 97~141KB, id+기간 지정 시 40KB"),
    "lsHstInf_search": _p("law_history", "primary", "normal", 1, "기본 29KB, display=50이면 72KB"),
    "delHst_search": _p("law_history", "primary", "normal", 1),
    "thdCmp_search": _p("law_compare", "primary", "normal", 1),
    "thdCmp_service": _p("law_compare", "derived", "normal", 1, "jo 없이 호출하면 측정 89~610KB. jo 지정 시 대개 2~17KB, 건축법 제2조 약 158KB. eflaw_service와 개정 표기·따옴표 문자가 다름(14개 조문 중 8개)"),
    "check_precedent_odds": _p("assist", "heuristic", "normal", 11, "주문 분포 추정, 승률 아님. 검색 최대 2회 + 본문 조회 최대 top_n+4회(조회 불가 건 포함). 측정 3~11회, 보통 7~11회"),
    "legal_resolver": _p("assist", "heuristic", "normal", 10, "상황 -> 법령·판례·해석례 묶음. 측정 5~9회(조문 인용 포함), 최대 10회: 판례는 질의 단어로 먼저 검색하고(안 나오면 한 단어로 재검색) 3건 미만이면 법령명으로 최대 4개 조회"),
    "simplify_article": _p("assist", "primary", "normal", 3, "조문 원문만 반환, 용어 사전은 제공하지 않음(withheld). 법령 검색 1~2회 + 조문 1회, 측정 2회"),
    "chain_full_research": _p("chain", "heuristic", "normal", 20, "legal_resolver + check_precedent_odds 묶음. 측정 13~14회, 최대 약 20회(resolver 10 + odds 11 중 겹치는 검색 제외)"),
    "chain_amendment_track": _p("chain", "primary", "normal", 5, "대형 법령은 이력 페이지 추가로 최대 7회(건축법 6, 소득세법 7)"),
    "chain_dispute_prep": _p("chain", "primary", "normal", 8, "4개 출처, 결과가 적으면 출처마다 본문 검색 1회 추가(5~8회)"),
    "chain_law_system": _p("chain", "primary", "normal", 3, "크기 제어 없음. 측정 8건 4~154KB(4, 4, 32, 61, 80, 89, 124, 154), 중앙값 약 70KB. 업스트림 응답은 최대 3.8MB"),
    "citation_verdicts": _p("assist", "heuristic", "normal", 20, "앱 내부 호출 전용(hidden: heuristic·호출 수로 모델 노출 조건 밖). 실측 2026-12-13 캐시 없음: 인용 1건 법령 4~15회(헌재 단서 포함), 판례 1~4회, 16건 일괄 65회(헌재·변경 확인 끄면 28회), 반복 0회. 같은 법령·조문·사건은 1회, 최대 50건, 429 이후 조회 중단"),
    "cache_stats": _p("meta", "none", "normal", 0),
}


def policy_for(tool_name: str) -> dict:
    """Policy for ``tool_name``; ``KeyError`` with a fix hint if the tool has none."""
    try:
        return TOOL_POLICIES[tool_name]
    except KeyError:
        raise KeyError(
            f"tool {tool_name!r} has no entry in lexlink.tool_policy.TOOL_POLICIES "
            "(add one: see docs/DEVELOPMENT.md, 'Adding a tool')"
        ) from None


def policy_meta(tool_name: str) -> dict:
    """The ``meta=`` value to register ``tool_name`` with."""
    return {META_KEY: dict(policy_for(tool_name))}
