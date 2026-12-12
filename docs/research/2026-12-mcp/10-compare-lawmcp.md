# 법제처 공식 MCP(`law.go.kr/lawmcp`)와 LexLink 비교

- 조사일: 2026-12-12 (KST 23시 무렵). 조사자: 에이전트(Claude). 상태: **조사 노트(초안)**, 제품 결정 아님.
- 대상: `https://www.law.go.kr/lawmcp` (serverInfo `law-mcp` `1.0.0+20261126.e422963e`), 비교 기준은 LexLink 로컬 체크아웃 main `965c068`(68개 도구).
- 방법: 인증 없이 JSON-RPC로 직접 호출(법제처 서버 도구 호출 약 35회, 호출 사이 1~2초 간격). LexLink는 로컬 체크아웃을 프로세스 안에서 호출(11회, OC는 실행 명령의 환경변수로만 전달). 질의는 모두 합성·공개 자료이고, 실제 사건 사실은 보내지 않았다.
- 원자료(로컬에만 둠, 저장소에 넣지 않음): `tools/list` 원본 `<scratch>/compare/lawmcp_tools.json`(66KB), 호출 응답 `.../compare/out_*.json`, LexLink 응답 `.../compare/lexlink_out/*.json`.
- 공식 문서: open.law.go.kr「OPEN LAW MCP 연결가이드」(`/LSO/mcp/mcpConnectGuide.do`)와「OPEN LAW MCP 릴리즈」(`/LSO/mcp/mcpRelease.do`, v1.0.0, 2026-11-26).

## 1. 요약

- **인증·OC·IP 등록이 없다.** 누구나 URL 하나로 연결한다(공식 가이드: "별도 로그인·인증키 불필요"). LexLink의 가장 큰 진입 장벽(OC 발급과 IP 등록)이 이 서버에는 없다.
- 도구는 24개, 모두 읽기 전용이다. 법령, 조례, 판례만 다룬다. 헌재결정례, 법령해석례, 행정심판, 위원회 결정, 조약, 행정규칙 본문, 영문 법령은 없다.
- 품질이 높은 부분: 도구 설명이 LLM 행동 지침으로 매우 정교하다("확인 불가는 없다는 뜻이 아니다", 원문 인용 규칙, PRESENTATION 지시). 응답은 한국어 키를 쓴 간결한 JSON이고 맨 앞에 `안내`가 붙는다. LexLink에 없는 기능도 많다: `verify_citations`, `get_penalties`(별표의 해당 행까지), `get_upcoming_changes`, `get_law_info`(담당부서·제개정이유), 법령 체계도, 조례 위임·정비 점검, 판례 역인용 검색(`cites`, 변경 표시 포함).
- 약점(실측): `verify_citations`의 숫자 대조가 숫자 부분문자열로만 비교해 놓치는 경우가 있고, 판례 인용은 아예 검사하지 않는다. `ref_law`에 가지조문(`민법 제839조의2`)을 주면 0건이다. `get_precedent`는 변경된 판례라고 알려주지 않는다. 신구대비 짝짓기 오류가 있다. 이용 한도와 약관은 문서에 없다. 응답은 서버에 최대 하루 캐시된다.
- **목표(사용자 지시 2026-12-12, 코디네이터 경유 전달)**: LexLink가 법제처 MCP보다 분명히 나은 **주 서버**가 되어야 한다. 아래 점수표(4.5절) 기준으로 지금은 LexLink 34점, 법제처 MCP 39점(50점 만점, 조사자 판단)이다. LexLink가 확실히 앞서는 영역은 판례 변경, 시점 조회의 엄밀성, 범위(헌재·해석례·행심 등), 응답 계약이다. 뒤지는 영역은 인용 검증(없음), 조문 출력 품질과 크기, 세분화(항·호 버그), 오류 안내·발견성, 벌칙·조례 기능이다.
- 앞서기 위한 핵심 작업(7절): ① `hang`/`ho`/`mok` 정규화(**LexLink 버그**, S), ② 법제처 도구보다 엄격한 인용 검증 `verify_citations`(조·항·호, 판례 실존·변경, 위헌, 단위별 숫자 대조, M), ③ 조문 응답 파싱 구조와 출처 URL(S~M), ④ 판례 역인용 `cites`와 `prec_service`의 변경 경고(M), ⑤ 벌칙·별표 행, 법령 카드, 시행예정 내용(S~L), ⑥ 도구 설명과 `안내` 품질(S). 이 작업이 끝나면 예상 점수는 LexLink 47점, 법제처 MCP 39점이다.
- LexAgent는 LexLink만 주 서버로 쓴다. 법제처 MCP를 LexAgent에 직접 연결하는 것은 권하지 않는다(8절). 쓰더라도 LexLink 내부의 데이터 원천 후보로만 검토한다.

## 2. 프로토콜·운영 관찰 (실측)

| 항목 | 관찰 |
|---|---|
| 전송 | POST 하나로 JSON 응답(`application/json`)만 준다. SSE 스트림은 쓰지 않는다. `GET /lawmcp`는 405(`Allow: POST`)다. 서버 헤더는 `BaseHTTP/0.6 Python/3.12.14`(앞단은 Apache) |
| 프로토콜 버전 | `2025-06-18`, `2025-11-25`, `2026-07-28`을 각각 보내면 **보낸 값을 그대로 돌려준다**. 버전별 협상 없이 무엇이든 받는 것으로 보인다 |
| 세션 | `Mcp-Session-Id`를 발급하지 않는다(무상태). `initialize` 없이 바로 `tools/call`을 보내도 된다 |
| capabilities | `{"tools":{"listChanged":false}}`만 있다. `resources/list`, `prompts/list` → `-32601 지원하지 않는 메서드` |
| 기타 | `ping` 정상. 알림은 202. **JSON-RPC 배치 요청을 받는다**(2025-06-18 스펙에서 배치가 빠졌는데도 둘 다 응답). `Accept` 헤더가 없어도 200 |
| CORS | `OPTIONS` 사전 요청에 Apache가 403을 준다. 브라우저 렌더러에서는 직접 부를 수 없고 Electron 메인 프로세스나 서버에서 불러야 한다 |
| 인증 | 없음. 헤더, 토큰, OC 모두 필요 없다 |
| 한도 | 약 35회 호출에서 429, 속도 제한 헤더, 지연 증가를 보지 못했다. 공식 페이지에도 한도·약관 문구가 없다(문의처 02-2109-6446만 있음) |
| 지연 | 대부분 0.07~0.7초(캐시 적중으로 보임). `get_penalties` 4.5초, `explain_legal_term` 6.3초, `get_law_as_of_date` 첫 호출 1.4초 |
| 신선도 | `get_upcoming_changes` 응답 원문: "이 서버는 법제처 응답을 하루까지 보관하므로 그사이 새로 공포된 개정은 아직 보이지 않을 수 있다." 가이드에도 "막 공포·시행된 개정은 검색에 늦게 반영될 수 있습니다"라고 적혀 있다 |
| 도구 메타데이터 | 24개 모두 `name`/`description`/`inputSchema`만 있다. `title`, `outputSchema`, `annotations`(`readOnlyHint` 포함), `_meta`가 없다 |
| 결과 형식 | `content[0].text`에 한국어 키 JSON 문자열 하나. `structuredContent`가 없다 |
| 오류 형식 | 인자 오류와 찾지 못함은 **JSON-RPC error**로 온다(`isError` 도구 결과가 아님). 예: `{"code":-32602,"message":"알 수 없는 도구: nope_tool"}`, `{"code":-32602,"message":"잘못된 인자 — no: 정수여야 한다 (받은 값 'abc') — 가지번호는 branch 로 줄 것 (제76조의3 → no=76, branch=\"3\")"}`, `{"code":-32001,"message":"찾지 못했다: '가상의존재하지않는법' 이라는 법령을 찾지 못했다. … 법령 내용을 추측해 답하지 말 것."}`. 한편 없는 조문(민법 제9999조)은 정상 결과 `{"결과":"없음","안내":"…API 장애가 아니라 실제로 없는 조문이다…"}`로 온다 |

참고: 연결가이드의 Claude 절에는 "도구 10개가 나타납니다"라고 적혀 있지만 실제로는 24개다. 문서가 갱신되지 않은 것으로 보인다. 웹의 2차 자료에 있는 "시행 이력이 대부분 최신판 하나만 담겨 있다"는 주장은 이번 실측과 맞지 않는다. 민법 2015-01-01 시점 조회에서 이후 시행본이 15개로 나왔고 연혁 MST도 정상이었다.

## 3. 도구 목록 (24개)

| 도구 | 하는 일 | 주요 인자 | LexLink 대응 |
|---|---|---|---|
| `search_law_name` | 법령명·약칭 검색 | query, include_history | `law_search`/`eflaw_search` |
| `search_law_text` | 본문 키워드가 든 법령 목록 | query | `eflaw_search search=2` 계열 |
| `search_situation` | 자연어 의미검색, 조문 발췌 포함(25~35건) | query(원문 그대로), terms | `aiSearch`, `legal_resolver` |
| `get_article_list` | 기본정보와 조문 목차(100개씩) | law_id/mst/law_name, offset, limit | 없음(`eflaw_service` 전체) |
| `get_law_info` | 법령 카드: 담당부서별 연락처, 현행·시행예정, 제개정이유 | law_id/mst/law_name | 부분(`eflaw_search`); 제개정이유·담당부서 없음 |
| `get_article` | 현행 조문 전문(항·호·목 구조), 삭제 경고, 출처 URL | no, branch | `eflaw_josub` |
| `get_law_as_of_date` | 기준일 시행 조문, 항·호·목 발췌, 이후 부칙의 적용례·경과조치 | date, no, hang, ho, mok | `law_as_of` |
| `get_upcoming_changes` | 시행예정 개정과 바뀌는 조의 구·신 | ef_yd | 부분(`law_as_of`의 scheduled_versions) |
| `compare_law_versions` | 한 번의 개정(신구대비) 또는 두 시점 비교, 사이에 시행된 개정 | date / from_date, to_date, no | `oldAndNew_*`, `article_amendment_diff`, `chain_amendment_track` |
| `get_three_tier_comparison` | 법·령·규칙 3단 비교(이름이 다른 하위법령 포함), 시행예정 변경 대조 | no | `thdCmp_*` |
| `get_law_hierarchy` | 법령 체계도와 연결된 행정규칙·조례 건수 | region | 없음(체계도 API 미구현). `chain_law_system`이 일부 |
| `get_delegated_ordinances` | 조례에 위임한 조문과 연결 조례 | no, region | `lsDelegated_service`, `lnkLs*` 일부 |
| `get_penalties` | 벌칙·과태료 조, 의무 조문, 부과기준 별표의 해당 행 | duty, no | 없음 |
| `explain_legal_term` | 일상어↔법령용어, 정의사전, 한영, 본문 사용 건수 | term | `lstrm_*`, `dlytrm_*` 조합 |
| `search_ordinances` / `get_ordinance` | 자치법규 검색·본문(조 단위) | query, mst, no | `ordin_search`/`ordin_service` |
| `check_ordinance_updates` | 조례 근거법 개정 추종 점검(조·항 단위) | query/mst | 없음 |
| `compare_ordinance_with_law` | 조례 조와 근거법 조 나란히(별표 포함) | no(최대 5) | `lnkLsOrdJo_search` 일부 |
| `search_articles_in_law` | 한 법령 안 조문 키워드 검색 | query, title_only | 없음(클라이언트 측 처리) |
| `get_structure` | 편·장·절 구조 | – | 없음 |
| `get_attached_form` | 별표·서식 목록과 본문(표 모양) | no, query | `licbyl_search`(목록만) |
| `verify_citations` | 문장 속 조문 인용의 실존, 삭제 여부, 숫자 대조 | text | 없음(`article_citation`은 다른 기능) |
| `search_precedent` | 판례 검색: 사건명/본문/사건번호/법원/참조법령/**cites(역인용, 변경 플래그)** | query, full_text, case_no, ref_law, cites | `prec_search` (+ `prec_status`) |
| `get_precedent` | 판례 본문(판례내용 잘라 주고 offset으로 이어 받음) | prec_id/case_no, court, offset | `prec_service` |

## 4. 같은 질문 비교 (실측)

| 질문 | 법제처 MCP | LexLink(로컬) |
|---|---|---|
| 민법 제840조 현행 | `get_article` 0.12s, 1.6KB. `항[0].호[1..6]` 구조, `출처: https://www.law.go.kr/법령/민법/제840조` | `eflaw_josub(id=001706, jo=840)` 0.34s, 3.7KB. 업스트림 JSON이 이스케이프된 문자열(`raw_content`)로 와서 토큰이 약 2배 |
| 제840조 제6호만 | `get_article`에는 항·호 자르기가 없다. `get_law_as_of_date(..., ho="6")`은 `발췌_범위: 제6호`로 6호만 준다 | **`eflaw_josub(jo=840, ho="6")`이 호 없이 조문 머리 단위만 주고 오류도 없다**(2.1KB). `ho`는 6자리(`000600`)만 받는데 검증과 정규화가 없다. → LexLink 버그 |
| 민법 제840조, 2015-01-01 시점 | 1.41s, 8.4KB. 적용버전 MST 165484(시행 2014-12-30), 현행 시행본, `기준일_이후_시행본_수: 15`. 단, 그 조와 관계없는 **법 전체의 이후 부칙 적용례·경과조치 13건 발췌**가 붙어 약 4KB가 잡음이다 | `law_as_of` 1.83s, 5.1KB. 같은 MST 165484, `in_force_period 20141230~20150630`, `neighbors`, `partial_effect.article_scan`, `announcement_order_inversion`, `data_warnings`. 부칙 경과조치는 없다 |
| 가지조문 제839조의2 | `no=839, branch="2"` 또는 `no="839의2"`/`"제839조의2"` 모두 된다 | `jo="839의2"` 된다(기존 정규화) |
| 없는 조문 민법 제9999조 | 정상 결과 `결과: 없음` + "이 법의 조문 수는 1193개" + 예시 조문(583B) | `ARTICLE_NOT_FOUND` + hints 4줄(1.1KB) |
| 삭제 조문 형법 제241조 | `"삭제": true`, `경고`, `참고자료: "[2016.1.6 법률 제13719호에 의하여 2015.2.26 헌법재판소에서 위헌 결정된 이 조를 삭제함.]"` | `eflaw_josub`는 `조문내용: "제241조 삭제 <2016.1.6>"`를 원문 그대로 줄 뿐 플래그가 없다. 위헌 경위는 `law_constitutional_check`(2.2s, 11KB)가 결정별 주문까지 준다 |
| 판례 검색 "재산분할 기여도"(대법원, 본문) | 31건, 0.28s, 1.9KB(5건), 최신순 | `prec_search` 0.26s, 7.9KB(5건, `raw_content` 포함) |
| 판례 본문 2024므13669 | 32.9KB(판례내용 11,113자 포함). 요약 모드는 없고 `offset`만 있다 | `sections="summary"` 7.4KB, 전문 34KB |
| 판례 변경: 96므1533(퇴직연금 재산분할, 2014 전원합의체가 변경) | `get_precedent(96므1533)`에는 **변경 표시가 없다**(설명에 "알려주지 않는다"고 명시). `search_precedent(cites="96므1533")` 0.52s → 4건 중 `2012므2888 … "변경": true` | `prec_status(case_number="96므1533")` 0.64s, 업스트림 3회 → `overruled_found`, 인용 원문 `"대법원 1997. 3. 14. 선고 96므1533, 1540 판결(공1997상, 1107)(변경)"`, 출처 판결, 검색 범위·주의사항 |
| 참조조문으로 판례 찾기 | `ref_law="민법 제840조"` → 211건. **`ref_law="민법 제839조의2"` → 0건**(가지조문 실패로 보임) | `prec_search`의 `jo` 인자가 있다(이번에 비교 호출은 하지 않음) |

### `verify_citations` 실측 (합성 문장)

입력(합성): `민법 제840조 제6호…`, `민법 제9999조에 따라 위자료는 5천만원…`, `형법 제241조는 간통을 처벌한다`, `같은 법 제250조 … 3년 이상의 징역`, `대법원 2013다61381 판결도 같은 취지`, `민법 제839조의2 제3항 … 3년이 지나면 소멸`.

- 잡아낸 것: 제9999조 `실존: false`, 형법 제241조 `실존: "삭제됨"`, 형법 제250조 `"주의": "인용문의 숫자 ['3'] 가 원문에 없다"`, `같은 법` 해석 성공.
- 놓친 것:
  - `민법 제839조의2 … 3년`(원문 2년)을 놓쳤다. 다시 시험한 `민법 제840조 … 생사가 5년 이상`(원문 3년)도 놓쳤다(`요약: "2건 중 확인 2건"`). 조번호 `839`의 `3`, 호번호 `5.`처럼 **원문 어딘가에 같은 숫자가 있으면 통과**하는 부분문자열 비교로 보인다(추정).
  - `대법원 2013다61381`(판례 인용)은 검증 목록에 아예 나오지 않는다. 판례 인용은 대상이 아니다.
  - 조 단위로만 본다. `제6호`, `제3항`이 맞는지는 보지 않는다(설명에도 그렇게 적혀 있음).

### 그 밖의 약점 증거

- `search_law_name("민법")`: 결과 순서가 `난민법`, `난민법 시행규칙`, `난민법 시행령`, `민법` 순이다(설명에 "순서는 관련도가 아니다"라고 명시).
- `compare_law_versions(law_name="가사소송법")`(신구대비 방식): 같은 `22) … → 22)의2 …` 짝이 두 번 나온다. 새로 생긴 `22)의2`가 기존 `22)`의 "개정"으로 짝지어졌다(실제로는 신설).
- `get_penalties(가사소송법, duty=67)`: 제목에 "과태료"가 들어간 절차 조문 `제69조(과태료 사건의 절차)`를 벌칙 조로 골랐다(`연결: "조문 언급"`). 설명이 인정한 휴리스틱 한계다.
- `search_precedent("재산분할")` 사건명 검색 첫 페이지가 국세법령정보시스템 하급심 판결(`본문조회: "불가"`)로 채워진다.

## 4.5 항목별 점수표 (현재, 각 5점 만점)

점수는 이번 실측(4절)과 도구 설명에 근거한 조사자 판단이다. 같은 질의 세트로 측정한 정량 벤치마크가 아니다. "목표"는 7절 작업을 마친 뒤 LexLink의 예상 점수다(제안).

| 항목 | 법제처 MCP | LexLink 현재 | LexLink 목표 | 근거 |
|---|---|---|---|---|
| 정확성(원문 그대로, 오탐·누락) | 4 | 4 | 5 | 둘 다 조문 원문을 그대로 준다. 법제처 쪽 결함: 신구대비 짝 오류, `ref_law` 가지조문 0건, 벌칙 오검출. LexLink 쪽 결함: `ho="6"`이면 조용히 빈 결과 |
| 범위(자료 종류·도구 수) | 3 | 5 | 5 | 24개 대 68개. 법제처 MCP에는 헌재, 해석례, 행심, 위원회, 조약, 행정규칙 본문, 영문이 없다. 대신 조례 점검과 벌칙 기능은 법제처 쪽에만 있다 |
| 세분화(조·항·호·목, 가지조문) | 4 | 3 | 5 | 법제처: `get_law_as_of_date`의 `hang`/`ho`/`mok`이 유연하지만 `get_article`에는 없다. LexLink: `jo` 정규화는 되지만 `ho`는 6자리만 받고 검증도 없다 |
| 판례 변경 처리 | 3 | 5 | 5 | 법제처: `cites` 역검색에 `변경` 플래그는 있지만 `get_precedent`에는 경고가 없다. LexLink: `prec_status`가 인용 원문, 출처 판결, 검색 범위를 주고 위헌 확인도 있다 |
| 시점 조회 | 4 | 5 | 5 | 법제처: 부칙 적용례를 발췌하지만 법 전체라 잡음이다. LexLink: `in_force_period`, 기간 조회, 공포·시행 역전 경고, 부칙 상대일 계산 |
| 인용 검증 | 3 | 0 | 5 | 법제처: 있지만 숫자 대조를 놓치고 판례 인용은 검사하지 않는다. LexLink: 해당 도구 없음 |
| 출력 품질·크기 | 5 | 3 | 5 | 같은 조문이 1.6KB 대 3.7KB. LexLink `eflaw_josub`·`prec_search`는 이스케이프된 `raw_content`를 준다. LexLink 장점: 판례 `sections="summary"` |
| 지연 | 4 | 4 | 4 | 대부분 둘 다 0.1~0.7초. 법제처는 하루 캐시라 빠르지만 신선도를 희생한다. LexLink `law_as_of` 1.8초, 법제처 `get_penalties` 4.5초 |
| 오류·안내 | 4 | 4 | 5 | 법제처: `안내`가 맨 앞이고 상태 어휘가 명확하지만 오류가 JSON-RPC error로 온다. LexLink: 구조화 오류 코드와 hints가 있지만 조용히 빈 결과가 나오는 경우가 있다 |
| 문서·발견성(연결 난이도 포함) | 5 | 1 | 3 | 법제처: 무인증 URL 하나, 공식 가이드, ChatGPT·Claude·Gemini 안내. LexLink: OC 발급, IP 등록, 서버 운영이 필요하다. API 레퍼런스는 충실하다. 목표 3점은 GCP 원격 서버(토큰, 서버 OC) 연결 가이드를 한 페이지로 정리한 경우다. OC 장벽은 구조적이라 5점은 어렵다 |
| **합계(50점)** | **39** | **34** | **47** | |

## 5. 법제처 MCP가 LexLink보다 나은 점

1. **진입 장벽이 없다**: OC, IP 등록, 서버 운영이 필요 없다. 사용자별 OC(#98)나 GCP 서버 같은 운영 부담이 없다.
2. **LLM 지향 설계**: 모든 응답 맨 앞에 `안내`가 있고, 결과 상태가 명시적이다(`없음`/`확인 불가`/`시행 전`/`같은 버전`). "확인 불가는 없다는 뜻이 아니다", "인용은 '>' 블록에 원문 그대로", "응답에 없는 날짜를 지어내지 말 것" 같은 지침이 도구 설명에 들어 있다.
3. **간결한 파싱 응답**: 조문을 `항[].호[]` 구조로 주고, 삭제 플래그, 사람이 여는 출처 URL(`/법령/민법/제840조`)을 붙인다. LexLink `eflaw_josub`보다 약 2배 작다.
4. **유연한 인자**: `44`·`제44조`·`44의2`·`004400`, 날짜는 `2023.5.10`·`2023년 5월 10일`, `hang`/`ho`/`mok`은 `①`·`제1항`·`2의2`·`가목`을 받는다.
5. LexLink에 없는 기능: `verify_citations`, `get_penalties`, `get_upcoming_changes`, `get_law_info`(담당부서·제개정이유), `get_law_hierarchy`(체계도), `get_delegated_ordinances`, `check_ordinance_updates`, `compare_ordinance_with_law`, `search_articles_in_law`, `get_structure`, `get_attached_form` 본문(표), `search_precedent(cites=…)` 역인용과 `변경` 플래그, 시점 조회의 부칙 적용례·경과조치 발췌.
6. 두 시점 비교를 한 번의 호출로 한다(사이에 시행된 개정 목록 포함, 조 단위 대조, 날짜 표시와 띄어쓰기 차이는 무시).

## 6. LexLink만 하는 것

1. 범위: 68개 도구. 헌재결정례, 법령해석례, 행정심판, 위원회(12곳), 중앙부처 해석, 특별행정심판, 조약, 행정규칙 본문, 영문 법령, 법령용어 관계, prompts 9개, resources 2개.
2. 판례 변경 확인이 근거를 갖춘 단일 도구다: `prec_status`가 인용 원문, 출처 판결, 검색 범위, 확인하지 못한 후보까지 준다. `law_constitutional_check`는 위헌·헌법불합치 주문을 조문 단위로 분류한다.
3. 시점 조회의 엄밀성: `in_force_period`, 기간 조회(`as_of_end`, 커서), 공포·시행 순서 역전 경고(`announcement_order_inversion`), 부칙 상대일 계산, `ARTICLE_STAGED_DATE_UNRESOLVED`.
4. 판례 응답 크기 제어: `sections="summary"`, `max_chars`.
5. 계약과 운영 메타: `_meta["lexlink/policy"]`(evidence/size/upstream_calls), `_meta["lexlink/upstream_calls"]`, 구조화 오류 코드와 hints, `request_id`. LexAgent의 도구 노출 결정이 이 계약에 기대고 있다.
6. 직접 운영: 캐시 정책, 신선도, 가용성, 로그, 사용자별 OC를 우리가 정한다. 질의 내용이 제3자(정부 서버)로 나가지 않는다(LexLink도 law.go.kr DRF에는 질의를 보낸다. 다만 `search_situation`처럼 사용자 문장을 그대로 보내도록 유도하지는 않는다).

## 7. LexLink가 앞서기 위한 작업 (제안, 우선순위순)

### 7.1 법제처 MCP와 같거나 뒤지는 기능: 무엇을 바꿔야 앞서는가

| 순위 | 기능 | 지금 상태(근거) | LexLink가 할 일 | 앞서는 이유 | 노력 |
|---|---|---|---|---|---|
| 1 | 항·호·목 세분화 | LexLink `eflaw_josub(jo=840, ho="6")`이 호 없이 조문 머리만 주고 오류도 없음. 법제처 `get_law_as_of_date`는 `ho="6"`, `제6호`, `2의2`, `가목`을 받음 | `eflaw_josub`/`law_josub`/`law_as_of`에서 `hang`/`ho`/`mok`을 `jo`처럼 정규화(`①`, `제1항`, `6`, `2의2`, `가`). 해당 단위가 없으면 `ARTICLE_NOT_FOUND`. `get_article` 상당 경로에도 같은 발췌를 적용 | 법제처 `get_article`에는 항·호 자르기가 없음. 현행·시점 양쪽에서 같은 인자를 쓰면 앞섬 | S |
| 2 | 인용 검증 | LexLink에는 도구가 없음. 법제처 `verify_citations`는 조 단위만 보고, 숫자를 부분문자열로 비교해 `3년`(원문 2년), `5년`(원문 3년)을 놓쳤고, `대법원 2013다61381` 같은 판례 인용은 검사하지 않음 | `verify_citations`(가칭) 신설. ① 조·**항·호·목** 실존 확인 ② 삭제 확인과 `law_constitutional_check`로 위헌 확인 ③ 판례 인용의 실존 확인(사건번호와 선고일 대조)과 `prec_status`로 변경 확인 ④ 숫자를 단위(년·개월·일·원·징역·벌금) 토큰으로 묶어 같은 항·호 문맥에서 대조 ⑤ 기준일을 주면 `law_as_of`로 그날 문구와 대조. 결과 행마다 근거 원문과 출처를 붙임 | 법제처가 못 하는 판례 인용, 항·호, 시점, 위헌 확인을 한 번에 함. 법제처가 놓친 합성 사례 3건을 회귀 테스트로 고정 | M |
| 3 | 조문 출력 품질·크기 | 같은 조문이 법제처 1.6KB, LexLink 3.7KB(이스케이프된 `raw_content`). 삭제 플래그·출처 URL 없음 | 단일 조문 응답을 `{조문, 제목, 본문, 항[{번호, 내용, 호[{번호, 내용, 목[]}]}], 삭제, 참고자료, 시행일자, 출처}`로 파싱하고 `raw_content`는 `include_raw=true`일 때만 줌. 출처는 `https://www.law.go.kr/법령/<법령명>/제N조` 형식. `prec_search`도 `ranked_data`만 기본 반환 | 크기는 법제처와 같아지고, `evidence=primary`와 `_meta` 계약은 그대로 유지됨 | S~M |
| 4 | 판례 역인용 | 법제처 `search_precedent(cites=96므1533)`가 1회 호출로 `2012므2888 "변경": true`를 줌. LexLink는 `prec_status`로만 확인(업스트림 3회) | `prec_search`에 `cites` 추가(참조판례 필드 기준, 행별 `변경` 플래그). `prec_service` 응답에 변경 여부 경고를 넣음(캐시된 `prec_status` 결과나 "확인 안 함" 표시). 결합사건 뒤 번호도 인식 | 법제처 `get_precedent`는 변경을 알리지 않음. 본문을 읽는 순간 경고를 주면 확실히 앞섬 | M |
| 5 | 참조조문 판례 검색 | 법제처 `ref_law="민법 제839조의2"`는 0건, `"민법 제840조"`는 211건 | `prec_search`의 `jo` 인자가 가지조문(`839의2`)을 정확히 거르는지 시험하고, 부분일치 법령명(민법↔난민법)은 걸러 냄 | 법제처의 실측 약점을 그대로 이김 | S |
| 6 | 벌칙·과태료 | LexLink 없음. 법제처 `get_penalties`는 별표의 해당 행까지 주지만 제목 휴리스틱이라 `제69조(과태료 사건의 절차)`를 벌칙 조로 오검출 | `penalties`(가칭): 의무 조 → 벌칙 조의 해당 항·호(“제N조를 위반” 파싱) → 시행령 별표의 해당 행. 결과 행마다 매칭 근거(`위반 열거`/`조문 언급`)를 붙이고, 절차 조는 제외 규칙으로 거름 | 같은 기능을 근거 표시와 정확도로 이김 | M~L |
| 7 | 법령 카드·시행예정 | 법제처 `get_law_info`(담당부서별 연락처, 제개정이유), `get_upcoming_changes`(바뀌는 조의 구·신) | `law_as_of`/`eflaw_search` 결과에 제개정이유·담당부서를 추가. 시행예정 버전과 현행을 조 단위로 대조(`article_amendment_diff` 재사용) | 이미 있는 시행예정 목록과 diff를 엮으면 됨 | S~M |
| 8 | 시점 조회의 부칙 | 법제처는 이후 부칙의 적용례·경과조치를 발췌하지만 **법 전체 13건**(약 4KB)이 조와 무관하게 붙음 | `law_as_of`에 `transitional_provisions`를 추가하되 **그 조를 언급한 부칙만** 싣고 원문을 인용 | 같은 정보를 잡음 없이 줌 | M |
| 9 | 두 시점 비교 | 법제처 `compare_law_versions(from_date, to_date, no)`는 1회 호출. 다만 신구대비 짝 오류가 있음(`22)`→`22)의2`를 개정으로 짝짓고 두 번 출력) | `chain_amendment_track`/`article_amendment_diff`에 `from_date`/`to_date` 인자를 추가해 내부에서 `law_as_of` 두 번 + 조 단위 diff를 수행. 신설·삭제 판정에 호 번호(`22)의2`)를 반영 | 1회 호출 UX를 맞추고 짝 오류는 이김 | M |
| 10 | 도구 설명·`안내` | 법제처: 모든 응답 맨 앞에 `안내`, 상태 어휘 `없음`/`확인 불가`/`시행 전`, 원문 인용 규칙 | 응답 맨 앞에 `statement`를 두고, 상태 어휘를 통일하고, 도구 설명에 "확인 불가 ≠ 없음"과 인용 규칙을 넣음. `annotations.readOnlyHint=true`, `title` 추가 | 법제처 서버에는 annotations가 없음 | S |
| 11 | 법령 체계도·조례 | 법제처: `get_law_hierarchy`, `get_delegated_ordinances`, `check_ordinance_updates`, `compare_ordinance_with_law`. LexLink는 체계도 API 미구현(API 레퍼런스 1.6.1/1.6.2) | 체계도(`lsStmd`) 구현. 조례 정비 점검은 LexAgent 사용 사례(가사·민사)와 거리가 있어 뒤로 미룸 | 범위 우위를 유지하려는 목적 | M (조례 점검 L) |
| 12 | 연결 난이도 | 법제처는 무인증 URL 하나. LexLink는 OC와 IP 등록이 필요 | GCP 원격 서버의 연결 가이드를 한 페이지로 정리(토큰 발급 절차 포함). 서버 OC로 바로 쓰고, 사용자 OC는 선택으로 둠 | 구조적 열세를 줄임(완전히 없앨 수는 없음) | S |

### 7.2 LexLink가 확실히 이길 수 있는 법제처 MCP의 약점

1. **판례 인용 검증과 변경 경고**: 법제처는 판례 인용을 검증하지 않고, `get_precedent`에 변경 경고가 없다. LexLink는 `prec_status`가 이미 있으므로 7.1의 2번과 4번 작업만으로 결정적으로 앞선다.
2. **위헌·헌법불합치**: 법제처는 삭제 플래그만 준다. 위헌 결정 뒤 아직 삭제되지 않은 조문이나 헌법불합치 잠정 적용은 알 수 없다. LexLink에는 `law_constitutional_check`가 있다.
3. **헌재·해석례·행심·위원회·조약·영문**: 법제처 MCP에는 이 자료 종류가 없다.
4. **신선도**: 법제처는 응답을 하루까지 캐시한다고 스스로 밝힌다. LexLink는 캐시 TTL을 우리가 정하고, `fresh=true` 같은 우회 옵션을 줄 수 있다(제안).
5. **기계가 읽는 계약**: 법제처에는 `outputSchema`, `structuredContent`, `_meta`, `annotations`가 없고, 오류는 JSON-RPC error로 온다. LexLink는 `_meta["lexlink/policy"]`, `upstream_calls`, 구조화 오류 코드가 있다. `structuredContent`와 `outputSchema`를 추가하면 격차가 더 커진다(M).
6. **시점 조회의 엄밀성**: 기간 조회, `in_force_period`, 공포·시행 역전 경고, 부칙 상대일 계산은 법제처에 없다.
7. **검증 가능한 품질**: LexLink는 오프라인 테스트가 있다(`tests/` 45개 파일 이상). 4절의 실측 사례(840조 6호, 839조의2, 9999조, 형법 241조, 96므1533, 가지조문 `ref_law`)를 LexLink 회귀 테스트와 비교 벤치마크로 고정하면 "더 낫다"를 수치로 보일 수 있다(S~M).

## 8. LexAgent의 연결 방침 (제안)

- **LexLink만 주 서버로 쓴다.** 법제처 MCP를 LexAgent에 두 번째 MCP로 연결하는 안(이전 초안의 보조 연결안)은 철회한다. 이유는 다음과 같다.
  1. 이용 한도, 약관, SLA가 문서에 없다.
  2. 하루 캐시라 막 공포된 개정이 늦게 보인다.
  3. `_meta["lexlink/policy"]` 계약이 없어 LexAgent의 노출 결정 체계와 맞지 않는다.
  4. `search_situation`은 사용자 문장을 그대로 보내라고 지시하므로 사건 사실이 외부 서버로 나갈 위험이 있다.
  5. 오류 형식이 다르다.
- 법제처 MCP의 쓸모는 두 가지다. **LexLink 내부의 데이터 원천 후보**(예: OC 없는 사용자를 위한 대체 업스트림이나, 신구대비·체계도처럼 LexLink가 아직 구현하지 않은 자료를 받아 LexLink 계약으로 감싸는 경로), 그리고 **개발 중 비교 기준**(7.2의 7번 벤치마크)이다. 내부 원천으로 쓰려면 이용 조건을 먼저 법제처(02-2109-6446)에 확인해야 한다(미확인).

## 9. 출처

- 공식 연결가이드: https://open.law.go.kr/LSO/mcp/mcpConnectGuide.do (커넥터 주소, 무인증, 24개 도구 소개, 2026-11-05 확인 예시)
- 공식 릴리즈: https://open.law.go.kr/LSO/mcp/mcpRelease.do (v1.0.0, 2026-11-26)
- 2차 자료(사실 확인용 아님): 웹 검색 결과 중 lobehub 등 MCP 목록 페이지. 공개일 2026-11-30은 2차 자료에만 있는 표기이고, 공식 릴리즈 날짜는 2026-11-26이다. 정책브리핑 보도자료 원문은 찾지 못했다.
