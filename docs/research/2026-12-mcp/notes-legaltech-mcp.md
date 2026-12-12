# 법률 분야 MCP 동향 (한국·해외), 2026-12-12 기준

조사일: 2026-12-12. GitHub 수치는 `gh api`로 2026-12-12에 조회했다. 공식 MCP 레지스트리는 `registry.modelcontextprotocol.io/v0/servers?search=…`로 같은 날 조회했다. 법제처 MCP 도구 목록은 공개 엔드포인트에 인증 없이 `initialize`와 `tools/list`만 호출해 확인했다. 법령 데이터는 조회하지 않았다. 출처가 2차 블로그이거나 서로 어긋나는 항목에는 "미확인"이라고 표시했다.

## Q1. 한국 법령·판례 MCP 서버: 어떤 서버가 있고, 무엇이 다르고, 얼마나 쓰이는가

### 요약
가장 큰 변화는 법제처가 2026-11-30부터 공식 국가법령정보센터 MCP(`https://www.law.go.kr/lawmcp`)를 운영한다는 점이다. 인증 없이 쓸 수 있고 도구는 24개다. 시점 조회(`get_law_as_of_date`), 조 단위 인용 검증(`verify_citations`), 판례 검색·본문 도구가 들어 있다. 이 때문에 LexLink 같은 커뮤니티 래퍼가 무엇으로 차별화할지를 다시 정해야 한다. 커뮤니티 서버는 10개가 넘는다. 채택 규모는 chrisryugj/korean-law-mcp가 압도적이다(스타 2,993개, 공식 레지스트리 등록, 원격 서버 운영). 확인한 범위에서 한국 리걸테크 기업(엘박스 등)이 공개한 MCP는 없다.

### 근거
**법제처 공식 MCP**
- 법제처는 2026-11-30부터 국가법령정보센터 법령정보를 생성형 AI가 쓸 수 있도록 MCP를 제공한다. 기존 HTML·XML에 마크다운(MD) 형식도 더했다. 마크다운은 장·조·항·호·목 구조를 AI가 인식하게 하려는 것이다. 표·그림이 복잡한 별표·별지서식은 마크다운으로 주지 않는다. 센터 자료는 약 777만 건, 하루 평균 이용자는 약 106만 명이다. 2027년 7월 대국민 생성형 AI 법령검색을 열고, 법령 간 관계 조회와 별표·서식 상세 검색으로 MCP를 넓힐 계획이다. 조원철 법제처장 발언이 실려 있다. 이 기사는 정책브리핑 보도자료를 옮긴 것이고, 보도자료 원문 URL은 확보하지 못했다. — [다자비 보험매거진 2026-11-30](https://dazabi.com/insurance_magazine/article.php?id=48565)
- 엔드포인트를 직접 확인했다(2026-12-12). `POST https://www.law.go.kr/lawmcp`에 인증 없이 `initialize`를 보내면 `serverInfo: {name: "law-mcp", version: "1.0.0+20261126.e422963e"}`, protocolVersion 2025-06-18, tools 기능만 응답한다. `tools/list`의 도구는 24개다: search_law_name, search_law_text, search_situation, get_article_list, get_law_info, get_article, get_law_as_of_date, get_upcoming_changes, compare_law_versions, get_three_tier_comparison, get_law_hierarchy, get_delegated_ordinances, get_penalties, explain_legal_term, search_ordinances, get_ordinance, check_ordinance_updates, compare_ordinance_with_law, search_articles_in_law, get_structure, get_attached_form, verify_citations, search_precedent, get_precedent. 도구 annotations는 모두 null이다. — [law.go.kr/lawmcp (직접 조회)](https://www.law.go.kr/lawmcp)
- 법제처 MCP의 설계 특징이다. 아래 내용은 도구 설명문에서 확인했다.
  - `verify_citations`: 조문이 있는지, 삭제됐는지, 인용 바로 뒤 문장의 숫자(형량·금액)가 원문과 맞는지 대조한다. 조 단위로만 본다. 항·호·목이 맞는지, 인용한 제목이 맞는지는 보지 않는다. 결과가 "확인불가"이면 API 장애이므로 조문이 없다고 단정하지 말라고 적혀 있다. 법령 내용을 답한 뒤에는 반드시 부르라고 한다.
  - `get_precedent`: 프롬프트 수준의 인용 규율을 담고 있다. 원문은 `>` 인용 블록에 한 글자도 바꾸지 않고, 생략은 `…`로 표시하고, 응답에 없는 평가에는 "(추정)"을 붙이라고 한다. 또 "이 판례가 뒤에 변경되었는지는 알려주지 않는다 — 현재도 유효하다고 단정하지 말 것"이라고 적혀 있다.
  - `search_precedent`: `cites` 파라미터를 받는다. 사건번호를 주면 그 판례를 참조판례로 든 후속 판례를 돌려준다. 결과의 '변경'이 true면 변경한 판례로 본다. 하급심만 보고 판례의 입장이라고 단정하지 말라는 경고도 있다. 국세법령정보시스템 판례는 목록만 있고 본문이 없다. — [law.go.kr/lawmcp tools/list](https://www.law.go.kr/lawmcp)
- 한 서드파티 안내에 따르면 공식 MCP는 인증이 "없음"이다. 2026년 12월 기준 시행 이력은 대부분 최신판만 담고 있어 개정 비교와 과거 시점 조회에 한계가 있다고 한다. 미확인이다. `get_law_as_of_date`와 `compare_law_versions`가 있다는 점과 어긋날 수 있다. — [lobehub lovedlim law guide](https://lobehub.com/mcp/lovedlim-law-guide)
- 배경이다. 법제처 2025-12-19 업무보고에 "AI 대전환을 통한 법제플랫폼 완성"이 있다. 법령 특화 sLLM 도입과 2027년 대국민 AI 검색 목표가 들어 있고, MCP는 언급되지 않는다. — [정책브리핑 2025-12-19](https://www.korea.kr/multi/visualNewsView.do?newsId=148956776)
- 국가법령정보센터 웹사이트는 2026-11-14에 개편됐다(접근성·반응형). — [법제처 보도자료 2026-11-13](https://m.korea.kr/briefing/pressReleaseView.do?newsId=156789202)

**커뮤니티 서버** (GitHub 수치는 2026-12-12 조회. 형식: 스타/포크, 생성일, 최근 push)
- **chrisryugj/korean-law-mcp**: 2,993/608, 2025-12-19 생성, 2026-12-12 push, MIT. 법제처 API 42개를 도구 10개로 묶었다. 판례류 23개 도메인을 다룬다. 공식 레지스트리에 `io.github.chrisryugj/korean-law-mcp`로 올라 있다(2026-12-12 게시분). npm 패키지와 Claude Code 플러그인 마켓플레이스로도 배포한다. 원격 서버는 2026-11-17에 `korean-law-mcp.fly.dev`에서 "국내 공공 클라우드"의 `https://mcp.gomdori.app/law`로 옮겼다. 사용자 OC는 `?oc=`로 넘긴다. — [GitHub](https://github.com/chrisryugj/korean-law-mcp); [MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.chrisryugj/korean-law-mcp)
  - 인용 검증 설계: `legal_analysis`의 `verify_citations`와 `cite_check` 모드다. 정규식으로 조문 인용을 찾고, 앞쪽 약 30자에서 법령명을 역추적한 뒤 법제처 DB와 병렬로 대조한다. 판정은 ✓ 실존, ✗ 없음(존재 범위 표시), ⚠ 법령명 불명확, ⌛ 폐지 네 가지다. 제목이 다르면 `[CONTENT_MISMATCH]`를 단다(정규화 공통 부분문자열과 bigram Jaccard 사용). 판례 본문이 비면 국세청 taxlaw.nts.go.kr에서 보강한다. OC는 `?oc=`, `apikey` 헤더, `LAW_OC` 환경변수, 도구 파라미터 중 하나로 받는다. 키 없이 쓰는 공용 서버에는 폴백 쿼터가 걸려 있다. 한 소개 글은 이 프로젝트를 "7년 차 지방공무원이 개발"했고 도구가 64개라고 소개하지만, 이는 이전 버전 수치로 보인다. — [NanpaKim 포크 README(원본 내용 동일)](https://github.com/NanpaKim/korean-law-mcp); [wikidocs 소개글](https://wikidocs.net/blog/@jaehong/10281/)
- **SeoNaRu/korean-law-mcp**: 74/18, 2025-11-17 생성, 2026-01-20 push. 법령·판례·행정규칙 검색. — [GitHub](https://github.com/SeoNaRu/korean-law-mcp)
- **finalchild/law-mcp**: 30/1, 2025-07-07(그 뒤 push 없음). 실험적이며 Claude Code에서만 동작한다고 적혀 있다. — [GitHub](https://github.com/finalchild/law-mcp)
- **ChangooLee/mcp-kr-legislation**: 9/4, 2025-07-22 생성, 2026-04-28 push. 도구 "130개 이상"(법령·부가서비스·행정규칙·자치법규·조약·별표서식). — [GitHub](https://github.com/ChangooLee/mcp-kr-legislation)
- **rabqatab/LexLink-ko-mcp** (우리 프로젝트): 2/1, 2025-11-10 생성, 2026-12-12 push. 검색 결과 요약에 따르면 도구 54개와 리소스 2개다. Glama에 목록이 있다. 공식 레지스트리를 "korea"/"korean"으로 검색했을 때는 나오지 않았다. — [GitHub](https://github.com/rabqatab/LexLink-ko-mcp); [Glama](https://glama.ai/mcp/servers/@rabqatab/LexLink-ko-mcp/blob/351d54058dad2ce82abddd0cdfa53db65f45a9c2/README_kr.md)
- **rubatoyd/law-openapi-mcp**: 0/0, 2026-09-07 생성, 2026-12-11 push, MIT. MCP와 CLI를 함께 제공한다. 72종을 다루고 xlsx·csv·json·sqlite로 내보낸다. — [GitHub](https://github.com/rubatoyd/law-openapi-mcp)
- 소규모·특화 서버:
  - dikehomme/kr-law-mcp: 도구 9개, 2026-03-27 — [GitHub](https://github.com/dikehomme/kr-law-mcp)
  - xavierchae/kr-law-mcp: 현행 법령만, stdio, 호출 IP 등록 필요, 2026-11-10 — [GitHub](https://github.com/xavierchae/kr-law-mcp)
  - RAY9808/qwer: 원격 배포와 접근 토큰, 2026-08-19 — [GitHub](https://github.com/RAY9808/qwer)
  - conoc612-a11y/airealty-lawmcp: 부동산 — [GitHub](https://github.com/conoc612-a11y/airealty-lawmcp)
  - DrMoony/koregx: 의약·보건 규제, 2026-05-08 — [GitHub](https://github.com/DrMoony/koregx)
  - seung23/lawtutor-mcp: 7급 공무원 시험용 행정법·헌법 RAG — [GitHub](https://github.com/seung23/lawtutor-mcp)
  - hollobit/assembly-api-mcp: 국회 API 276개와 국민참여입법센터 API 8개, 96/34 — [GitHub](https://github.com/hollobit/assembly-api-mcp)
  - korean-law-alio-mcp, korea-public-data-mcp — [awesome-mcp-korea](https://github.com/darjeeling/awesome-mcp-korea)
- 공식 레지스트리에 있는 그 밖의 한국 법률 관련 서버(게시일):
  - `com.mumulbo/korean-law`: 일상 법률, 조문, 세금 계산기(2026-11-27)
  - `io.github.prsky99/rag-city-korean-law`: 읽기 전용 조문·위임·정의 조회(2026-12-08)
  - `com.koreanics/korea-law-acts-and-bills`: 국회 법안을 영문으로 매시간 추적(2026-10-04)
  - `io.github.UpstageAI/korean-tax-mcp`: 국세청 해석, 판례, 조세조약(2026-12-04). 한국 AI 기업 Upstage가 냈다.
  - `io.github.didrod205/korean-patent-mcp`: 특허 존속 판정(2026-09-17)
  - — [MCP Registry 검색 "korean"](https://registry.modelcontextprotocol.io/v0/servers?search=korean); [검색 "korea"](https://registry.modelcontextprotocol.io/v0/servers?search=korea)
- 큐레이션 목록 awesome-mcp-korea의 Legal & Government 항목에는 서버 9개가 있다. 이 중 7개가 법제처 Open API 기반이다. — [awesome-mcp-korea](https://github.com/darjeeling/awesome-mcp-korea)

**한국 리걸테크 기업**
- 엘박스: 2026년 6월 "엘박스 3.0"을 냈다(작업·프로젝트·워크플로). 에이전트 기반이고, 2026-11 공소청에 공급했다. MCP 서버나 커넥터를 공개했다는 근거는 찾지 못했다. — [다음 2026-07-28](https://v.daum.net/v/20260728164951181); [네이트 2026-11-19](https://m.news.nate.com/view/20261119n30777)
- 로톡·슈퍼로이어·인텔리콘: MCP 관련 공개 자료를 찾지 못했다(아래 Gaps 참고).

### 추론
- 법제처 공식 MCP는 인증이 필요 없고 시점 조회·인용 검증·판례 도구를 갖췄다. 그래서 "법제처 API를 MCP로 감싼다"는 것만으로는 차별점이 되지 않는다. LexLink가 차별화할 수 있는 영역은 다음과 같다.
  - (a) 판례 변경 여부 추적: 공식 MCP는 "알려주지 않는다"고 명시했다. 참조판례 "(변경)" 표시와 cites 역추적으로 KeyCite·Shepard's 비슷한 플래그를 만들 수 있다.
  - (b) 항·호·목 단위 인용 검증: 공식은 조 단위까지만 본다.
  - (c) 헌재·행정심판·위원회 결정·부처 해석처럼 공식 24개 도구 밖의 도메인
  - (d) 도구별 `_meta` 정책 같은 앱 연동 계약
  - (e) 판례 전문 무결성
- 공식 MCP의 도구 설명은 길고 규범적이다(원문 인용 규칙, "(추정)" 표시, 하급심 경고). 이 정도 프롬프트 수준 가드레일이 한국 법률 MCP의 사실상 기준선이 될 수 있다.
- chrisryugj/korean-law-mcp는 레지스트리 등록, npm, 플러그인 마켓플레이스, VS Code·Cursor 원클릭 설치, 국내 클라우드 원격 서버를 모두 갖췄다. 반면 LexLink는 공식 레지스트리에 없다. 배포 채널 격차가 채택 격차(스타 약 3,000 대 2)로 이어졌을 가능성이 크다.
- law.go.kr 공식 MCP는 OC·IP 등록이 필요 없다는 보고가 있다(미확인). 이것이 맞으면 OC·IP 등록이 필요한 자체 래퍼보다 온보딩이 훨씬 쉽다.

### Gaps
- 법제처 보도자료 원문 URL(정책브리핑)을 확보하지 못했다. 날짜와 내용은 그것을 옮긴 기사로 확인했다.
- 공식 MCP의 호출 한도·이용약관·로깅 정책과 OC·IP 요구 여부(직접 호출에서는 initialize와 tools/list만 인증 없이 응답했다)는 확인하지 못했다.
- 대법원 종합법률정보나 헌법재판소가 직접 MCP를 제공한다는 자료는 찾지 못했다.
- 로앤컴퍼니(로톡)·슈퍼로이어·인텔리콘의 MCP 관련 발표는 찾지 못했다. 영문·국문으로 1회씩 검색한 결과다.
- 커뮤니티 서버의 실제 사용량은 스타 수 외에 확인하지 못했다. npm 다운로드는 배지만 있고 수치는 조회하지 않았다.

## Q2. 해외 법률 MCP: 주요 벤더와 공공 데이터 서버

### 요약
Anthropic은 2026-05-12에 "Claude for Legal"을 내놓으며 MCP 커넥터 20여 개와 플러그인 12개를 공개했다. 이때부터 Thomson Reuters(CoCounsel Legal), Harvey, iManage, NetDocuments, Free Law Project(CourtListener) 등이 공식 MCP를 낸다. LexisNexis는 공식 MCP를 내지 않고, 반대로 Claude 플러그인을 자사 Protégé 안에서 돌린다(2차 출처). 공공 법령·판례 쪽은 공식 레지스트리에 국가별 서버가 많다(UK·EU·일본·스위스·브라질 등).

### 근거
- **Anthropic Claude for Legal (2026-05-12)**: MCP 커넥터 "20개 이상"과 플러그인 12개를 냈다. 플러그인은 Commercial, Corporate, Employment, Privacy, Product, Regulatory, AI Governance, IP, Litigation과 법학생·리걸클리닉·Legal Builder Hub다.
  - 기사에 이름이 나온 커넥터: Ironclad, DocuSign, Definely, iManage, NetDocuments, Relativity, Everlaw, Consilio, Box, Datasite, Midpage, Trellis, Legal Data Hunter(160개 이상 법역, 문서 3,100만 건 이상), Harvey, Solve Intelligence, Thomson Reuters CoCounsel Legal, Courtroom5, BoardWise
  - 플러그인은 처음에 팀의 플레이북과 하우스 스타일을 묻는 setup interview로 시작한다. 법률구조기관에는 Claude for Nonprofits 할인이 있다. — [LawNext 2026-05-12](https://www.lawnext.com/2026/05/anthropic-goes-all-in-on-legal-releasing-more-than-20-connectors-and-12-practice-area-plugins-for-claude.html); [GitHub anthropics/claude-for-legal](https://github.com/anthropics/claude-for-legal)
  - Clio 커넥터 포함 여부는 출처마다 다르다(미확인). — [ChatForest 가이드](https://chatforest.com/guides/claude-connectors-legal/)
- **Thomson Reuters CoCounsel Legal MCP**
  - 자료: Westlaw·Practical Law 문서 19억 건, KeyCite 유효성 신호 14억 건, "patent-pending citation ledger"
  - 차세대 CoCounsel Legal은 Claude Agent SDK로 만들었다(당시 베타). — [LawNext 2026-05-12](https://www.lawnext.com/2026/05/two-legal-research-providers-launch-mcp-integrations-with-claude-thomson-reuters-and-free-law-project-connect-their-data-to-ai.html)
  - 이용 조건: MCP가 켜진 CoCounsel Legal 구독이 필요하다.
  - 도구는 4개다. 미국 법역을 최대 3개까지 지정해 리서치를 시작하고, 진행을 확인하고, Westlaw 링크가 달린 마크다운 보고서를 받고, 후속 질문을 한다. 보고서는 수 분에서 20분 넘게 걸린다.
  - KeyCite 단독 도구는 없다. — [Claude for Lawyers](https://claudeforlawyers.com/blog/mcp-connectors-for-legal) (2차 출처. TR 문서 `legal-mcp.thomsonreuters.com/docs/connector-guide`를 인용)
- **Harvey MCP**
  - 대상 클라이언트: Claude, Gemini, Microsoft 365 Copilot
  - 도구: 일반 법률 질문, Vault 문서 질의, 지식 소스 질의, Vault 목록
  - 인증과 권한: 사용자별 OAuth이며 그 사용자가 이미 볼 수 있는 데이터만 접근한다. 호출 간 상태는 저장하지 않는다.
  - 할 수 없는 것: 쓰기·업로드·워크플로 실행
  - 문서: `developers.harvey.ai/guides/harvey_mcp` — [Claude for Lawyers](https://claudeforlawyers.com/blog/mcp-connectors-for-legal)
- **Free Law Project / CourtListener**
  - 공식 Claude 커넥터다. 계정마다 무료 API가 있어 누구나 무료로 쓸 수 있다. 높은 사용량에는 멤버십이나 상업 계약이 필요하다.
  - 제공 범위: 판결, PACER 도켓, 인용 네트워크, 구두변론 오디오, 판사 재산공개, 시맨틱 검색, 알림, 인용 검증("Verify every citation in this brief and flag any unknown citations") — [LawNext 2026-05-12](https://www.lawnext.com/2026/05/two-legal-research-providers-launch-mcp-integrations-with-claude-thomson-reuters-and-free-law-project-connect-their-data-to-ai.html)
  - 저장소 `freelawproject/courtlistener-mcp`(BSD-2, 2026-11-10 생성, 2026-12-11 push). 공식 레지스트리에는 커뮤니티 CourtListener 서버도 4개 있다. — [GitHub](https://github.com/freelawproject/courtlistener-mcp); [Registry](https://registry.modelcontextprotocol.io/v0/servers?search=courtlistener)
- **LexisNexis**
  - 확인된 공식 MCP 서버가 없다. 2026년 5월부터 Anthropic 법률 플러그인을 Lexis+ with Protégé 안에서 돌린다. Shepard's API는 공개 문서가 없다. — [cases.ai](https://cases.ai/lexisnexis-claude-connector); [oktopeak](https://oktopeak.com/blog/lexisnexis-api-law-firm-claude/) (모두 2차 출처, 미확인)
  - 2026년 5월에 Protégé를 확장했다. 에이전트 스킬, 협업 Workrooms, 고객 보유 암호화 키가 추가됐다. — [LawNext 2026-05](https://www.lawnext.com/2026/05/lexisnexis-expands-lexis-with-protege-adding-agentic-skills-collaboration-workrooms-and-customer-held-encryption-keys.html)
  - LexisNexis와 Harvey는 2025-06-18에 전략 제휴를 발표했다. — [GlobeNewswire 재게재](https://markets.financialcontent.com/minyanville/article/gnwcq-2025-6-18-lexisnexis-and-harvey-announce-strategic-alliance-to-integrate-trusted-high-quality-ai-technology-and-legal-content-and-develop-advanced-workflows)
- **Clio**: 공식 MCP는 확인하지 못했다. 공식 레지스트리에 커뮤니티 또는 서드파티 서버가 3개 있다. `io.github.oktopeak/clio-mcp`(도구 37개, 2026-11-03), `io.usefulapi/clio`(2026-12-07), `dev.cotlet/clio`(2026-11-10). — [Registry "clio"](https://registry.modelcontextprotocol.io/v0/servers?search=clio)
- **공공 법령·판례 MCP (공식 레지스트리, 게시일)**
  - UK: `io.github.cyanheads/uk-legislation-mcp-server`(특정 시점 조회, 인용 해석, 개정 목록, 2026-12-10), `io.github.busybusybussiness/uk-legislation-changes`(조항 528개의 시점별 개정 이력)
  - EU: `io.github.cyanheads/eur-lex-mcp-server`(CJEU 판례, CELLAR 그래프, 2026-12-09), `com.acquislaw/acquis`("verbatim, signed provisions with EUR-Lex links"), `com.exploreworldai.legal/novacopilot`(SHA-256 receipts)
  - 일본·덴마크·이탈리아·노르웨이·브라질: cyanheads가 e-Gov 등 공식 법령 DB 서버를 냈다. 일본 서버는 "read provisions as of a date"를 지원한다(2026-12).
  - 판례: `ch.opencaselaw/swiss-caselaw`(판결 100만 건 이상, 인용 그래프, CC0, 도구 45개), `ai.smartlawyer/legal-graph`(프랑스 판결 120만 건, "overruled-case detection"), `ai.dayanak/turkish-legal-research`(citation and quote verification)
  - 미국 의회·주 입법: `com.delilahusa/legislation`, `io.github.BetaNYC/nys-openlegislation-mcp`
  - — [Registry "legislation"](https://registry.modelcontextprotocol.io/v0/servers?search=legislation); [Registry "legal"](https://registry.modelcontextprotocol.io/v0/servers?search=legal); [Registry "eur-lex"](https://registry.modelcontextprotocol.io/v0/servers?search=eur-lex)
- 범용 커뮤니티 서버 `agentic-ops/legal-mcp`: 43/9, AGPL-3.0, 2025-07 생성. — [GitHub](https://github.com/agentic-ops/legal-mcp)

### 추론
- 대형 벤더 MCP는 두 가지 형태로 나뉜다. 하나는 "질의 브리지"다. TR은 리서치 세션을 비동기로 돌려 보고서를 받는 4개 도구이고, Harvey는 Q&A 4개 도구다. 다른 하나는 데이터 API 래퍼다(CourtListener, 국가 법령 DB). 벤더는 원문을 대량으로 노출하지 않고 자사 에이전트의 결과물(인용 링크가 달린 보고서)을 넘긴다.
- 해외 공공 법령 서버에서 반복되는 설계 키워드는 "as of a date"(시점 조회), "resolve citations", "verbatim", "receipts·hash", "overruled-case detection"이다. LexLink의 `law_as_of`와 판례 변경 추적은 이 흐름과 맞는다.
- 접근 제어는 사용자별 OAuth와 기존 권한 상속(Harvey), 그리고 구독 게이팅(TR)이 표준이다. LexLink의 사용자별 OC 헤더 방식은 이와 다르다. 데이터 소스 인증을 사용자에게 넘기는 방식이다.

### Gaps
- Anthropic 원문 발표문과 정확한 커넥터 수는 확인하지 못했다. 2차 출처에는 9개, 20개 이상으로 서로 다른 수치가 있다.
- TR와 Harvey의 공식 문서를 직접 열지 않았다(2차 출처 경유).
- iManage·NetDocuments MCP의 도구 상세, vLex(Clio가 인수)·Justia·GovInfo·Congress.gov의 공식 MCP 여부, Caselaw Access Project MCP는 조사하지 못했다.

## Q3. MCP와 맞닿은 법률 AI 기능: 인용 검증, 변경 플래그, 환각 방지, 감사·기밀

### 요약
인용 검증은 법률 MCP의 표준 기능이 되어 가고 있다. CourtListener, 법제처 공식, chrisryugj, 터키·EU 서버가 갖췄다. 다만 대부분은 "존재·삭제 여부" 수준에 머문다. 판례가 뒤에 변경·폐기됐는지(KeyCite·Shepard's 같은 기능)는 상용(TR KeyCite 신호, Lexis Shepard's Verify)과 일부 서버(프랑스 legal-graph)만 제공한다. 감사 로그와 사건 단위 통제를 MCP 수준에서 다룬 공개 자료는 드물다.

### 근거
- LexisNexis "Shepard's Verify Trust Markers"(2026년 5월): AI 초안과 변호사 초안의 인용을 식별해 권위 자료와 대조하고, 확인되지 않는 인용을 표시한다. "인용이 주장을 실제로 뒷받침하는지"까지 보는지는 출처마다 다르다(미확인). 2026-10-27 미국 확대 보도가 있다. — [cases.ai](https://cases.ai/lexisnexis-claude-connector); [LawNext 2026-05](https://www.lawnext.com/2026/05/lexisnexis-expands-lexis-with-protege-adding-agentic-skills-collaboration-workrooms-and-customer-held-encryption-keys.html)
- TR: KeyCite 유효성 신호 14억 건과 "citation ledger"를 MCP 뒤에서 쓴다. — [LawNext 2026-05-12](https://www.lawnext.com/2026/05/two-legal-research-providers-launch-mcp-integrations-with-claude-thomson-reuters-and-free-law-project-connect-their-data-to-ai.html)
- 법제처 MCP `verify_citations`: 조 단위로 실존·삭제·숫자를 대조한다. `get_precedent`는 판례 변경 여부를 알려주지 않는다고 스스로 밝힌다. — [law.go.kr/lawmcp](https://www.law.go.kr/lawmcp)
- chrisryugj `verify_citations`/`cite_check`: ✓, ✗, ⚠, ⌛ 판정과 CONTENT_MISMATCH 유사도 검사. — [GitHub](https://github.com/NanpaKim/korean-law-mcp)
- Anthropic 커넥터 설계 지침(2차 출처):
  - 읽기 위주 도구로 만든다.
  - 쓰기 전에는 클라이언트에서 명시적으로 확인받는다.
  - 결과에 출처 provenance를 붙인다.
  - 반환 데이터에 숨은 지시(프롬프트 인젝션)에 저항한다.
  - 계약상 no-training이 보장되는 비즈니스 워크스페이스를 권장한다.

  감사 로그와 사건 단위 통제는 그 글에 다뤄지지 않았다. — [Claude for Lawyers](https://claudeforlawyers.com/blog/mcp-connectors-for-legal)
- LexisNexis Protégé는 고객 보유 암호화 키(CMK)를 추가했다(2026년 5월). — [LawNext](https://www.lawnext.com/2026/05/lexisnexis-expands-lexis-with-protege-adding-agentic-skills-collaboration-workrooms-and-customer-held-encryption-keys.html)
- 대한변협 가이드라인(안) 제11조는 AI에 입력하기 전에 의뢰인 정보를 익명·가명 처리하라고 권고한다. — [뉴스토마토 2026-11-04](https://www.newstomato.com/ReadNews.aspx?no=1319251)

### 추론
- 한국 판례에서 "변경 여부" 플래그는 공식 MCP와 chrisryugj 모두 공백이다. 법제처 `search_precedent`의 `cites`가 참조판례 기반 역추적을 제공하므로, LexLink가 이를 조합해 "전원합의체 변경 판례" 플래그를 결정론적으로 내면 가장 뚜렷한 차별점이 된다.
- 인용 검증의 정밀도 단계(조 → 항·호·목 → 인용문 일치 → 명제 지지)를 명시해 보고하는 것이 신뢰 설계의 핵심이다. 법제처 도구 설명처럼 "무엇을 검증하지 않는지"를 밝히는 방식이 좋은 참고가 된다.

### Gaps
- 공개 법률 MCP 서버 중 감사 로그나 사건 단위 접근 통제를 문서화한 사례는 찾지 못했다.

## Q4. 법원·변호사단체의 AI 도구·인용 검증 정책 (2025–2026)

### 요약
한국 법원은 2026-03-31 허위 인용에 대한 대응책(소송비용 부담, 진술 제한, 판결문 기재, 변협 징계 의뢰)을 발표했다. 2026-11-02에는 판사 설문을 공개하고 과태료 입법을 추진하고 있다. 대한변협은 "변호사 인공지능 가이드라인(안)"(제12조: 검증 없는 AI 판례·조문 제출 금지)을 2026년 11월 이사회에 올릴 예정이었으나, 확정 여부는 확인하지 못했다.

### 근거
- 법원행정처 2026-03-31 발표 내용(TF 결과)이다.
  - 검증하지 않은 허위 법령·판례 인용으로 비용이나 지연이 생기면 소송비용의 전부나 일부를 당사자에게 부담시킬 수 있다.
  - 그런 서면은 변론에서 진술이 제한될 수 있다.
  - 판결문에 그 내용이 허위라고 적을 수 있다.
  - 변호사가 검증 없이 인용했으면 대한변협에 징계를 의뢰할 수 있다.
  - 제안 단계인 것: 과태료 부과를 위한 소송법 개정, AI 활용 사실을 상대방과 법원에 고지하도록 하는 민사소송규칙 개정, 인용 법령·판례 존재 자동 검사, 대국민 판례 실존 확인 도구
  - 사법부는 2026년 2월부터 법원 정보 포털에서 가짜 사건번호 확인 기능을 제공한다. — [법률신문 2026-03-31](https://www.lawtimes.co.kr/news/articleView.html?idxno=218596)
- 법원행정처 판사 360명 설문(2026-11-02 공개)이다.
  - 67%가 재판에서 가짜 판례를 접했다.
  - 민사·가사·행정 담당 판사는 약 80%가 접했다.
  - 91.7%가 제도적 대책이 필요하다고 답했다.
  - 제출자는 당사자 본인 69.5%, 변호사 57.6%였다.
  - 민사소송법·형사소송법을 고쳐 과태료 근거를 만드는 방안을 법무부와 협의한 뒤 국회에 의견을 내기로 했다. — [뉴스토마토 2026-11-04](https://www.newstomato.com/ReadNews.aspx?no=1319251)
- 대한변협 "변호사 인공지능 가이드라인(안)"이다.
  - 2026년 1월 "리걸 AI 가이드라인 소위원회"를 만들었다.
  - 2026-10-29 회원 공지(정책 제2106호)를 냈고, 11-04까지 설문했다.
  - 조항: 제5조(AI가 독자적 판단을 대체하지 않음), 제11조(익명·가명 처리), 제12조(AI가 생성한 판례·조문·사실·통계를 검증 없이 제출하지 않음)
  - 최종안은 "내주"(2026년 11월 둘째 주 무렵) 이사회에 올릴 예정이었다. 김정욱 회장은 "11월 초쯤 발표"하겠다고 했다. — [뉴스토마토 2026-11-04](https://www.newstomato.com/ReadNews.aspx?no=1319251)
- 법원 인공지능연구회는 2025년 2월 "사법에서의 인공지능 활용에 관한 가이드라인"을 만들었다. 법적 효력은 없고, 당사자에게 AI 사용 여부와 쓴 도구·프롬프트 설명을 요구할 수 있게 했다. 검색 결과 요약을 거쳐 확인한 것이라 원문은 보지 못했다. — [세계일보 2026-02-06](https://www.segye.com/newsView/20260206513824)
- 관련 보도:
  - 한경 2026-08-02 "AI가 만든 유령 판례에 법조계 골머리" — [한경](https://www.hankyung.com/article/2026080200981)
  - 뉴스핌 2026-08-10 연재 — [뉴스핌](https://www.newspim.com/news/view/20260810001117)

### 추론
- 법원은 인용 법령·판례의 존재를 자동으로 검사하고 공개 실존 확인 도구를 운영하는 방향으로 가고 있다. 따라서 법률 MCP가 내는 "검증 결과와 원문 링크"는 서면 제출 전 점검 기록으로서 실무적 가치가 커진다. 앞으로 AI 사용 고지가 의무화되면 도구·질의 기록(감사 로그) 수요도 생길 수 있다.

### Gaps
- 대한변협 가이드라인의 이사회 의결 여부와 최종 시행일은 확인하지 못했다(2026-11-04 이후 보도를 찾지 못했다).
- 민사소송규칙 개정이 실제로 시행됐는지 확인하지 못했다.
- 해외 법원·변호사단체 정책(미국 ABA Formal Opinion 512(2024-07), 영국 판사 가이드 개정 등)은 이번 범위에서 따로 조사하지 않았다.
