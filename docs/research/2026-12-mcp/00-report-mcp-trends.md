# 법제처 공식 MCP가 LexLink의 자리를 다시 정한다

조사 기준일 2026-12-12. 이 보고서는 연구 노트 6건(사양, 산업 채택, 법률 MCP, 보안 연구, 도구 사용·법률 인용 연구, UX·성능 연구)을 종합한 것이다. "채택"은 공개된 사양 개정판이나 GA 제품에 들어간 것, "제안·프리뷰"는 초안·SEP·베타·프리뷰·arXiv 프리프린트를 뜻한다. 검색 결과 요약이나 2차 출처로만 확인한 항목은 "미확인"으로 표시했다.

**결론부터 말하면, 2026년 하반기 MCP의 큰 변화는 세 가지다. 법제처가 2026-11-30부터 인증 없이 쓸 수 있는 공식 MCP(도구 24개)를 열었고, 2026-07-28 사양이 MCP를 세션 없는 무상태 프로토콜로 바꿨으며, 연구는 "도구는 적게, 설명은 정확하게, 인용은 단계별로 검증"으로 수렴했다.** 첫째 변화 때문에 "법제처 API를 MCP로 감싼다"는 것은 더 이상 LexLink의 차별점이 아니다. 대신 공식 MCP가 스스로 "하지 않는다"고 밝힌 영역이 남는다. 판례 변경 여부, 항·호·목 단위 인용 검증, 헌재·행정심판·위원회·부처 해석 같은 도메인, 앱 연동 계약(`_meta["lexlink/policy"]`)이다. LexLink는 이 영역을 차별점으로 삼고, LexAgent는 공식 MCP를 대체재가 아니라 교차 검증원이자 폴백으로 쓰는 것이 맞다. 둘째 변화는 우리가 방금 고친 세션 만료 404 처리를 장기적으로 쓸모없게 만든다. 다만 법제처 공식 서버조차 2025-06-18 사양으로 응답하고, 이전 사양으로의 폴백 경로도 사양에 정의돼 있다. 그래서 지금 할 일은 이행이 아니라 404의 의미 충돌을 막아 두는 것이다. 셋째로, 노출 도구 26개와 서버 도구 68개는 Anthropic이 제시한 "도구 10개 이상이면 도구 검색" 기준을 크게 넘는다. 인용 검증 연구는 링크가 있다는 것만으로 신뢰가 부풀려진다는 점을 반복해서 보여 준다. 따라서 바로 효과가 큰 개선은 LexAgent 쪽에 있다. 인용별 판정 단계를 표시하는 UI, 도구 정의 고정, 404 판별 조건 강화가 그것이다.

---

# 1부. 트렌드 요약

## 2026-07-28 사양이 세션·initialize·재개를 없앴다 (채택)

현재 사양은 **2026-07-28**이다. 이 개정판은 하위 호환을 깨는 재설계다. `initialize`/`notifications/initialized` 핸드셰이크와 `Mcp-Session-Id`가 없어졌고, 버전·클라이언트 정보·기능은 모든 요청의 `_meta`에 실려 간다. 서버는 새로 생긴 `server/discover` RPC를 반드시 구현해야 한다(SEP-2575). 서버가 먼저 보내던 elicitation·sampling·roots 요청은 MRTR로 바뀌었다. 서버가 `resultType: "input_required"`를 돌려주면 클라이언트가 응답을 붙여 다시 호출하는 방식이다(SEP-2322). SSE 재개(`Last-Event-ID`)도 없어졌다. 스트림이 끊기면 진행 중이던 요청을 잃고, 클라이언트는 새 ID로 다시 보내야 한다. ([2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog); [MCP blog 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)) HTTP에서는 **응답 SSE 스트림을 닫는 것 자체가 취소 신호**다. 상태 코드의 뜻도 바뀌었다. 404는 이제 JSON-RPC -32601 "method not found"이고, 헤더·본문 불일치는 400 + -32020, 미지원 버전은 400 + -32022다. ([2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http))

우리에게 중요한 것은 이전 사양과의 공존 규칙이다. 2025-11-25에서는 서버가 끝낸 세션 ID로 요청이 오면 **404를 돌려줘야 하고, 클라이언트는 반드시 새 `initialize`를 보내야 했다** ([2025-11-25 Transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)). 2026-07-28에서 두 시대를 모두 지원하는 클라이언트는 새 방식 요청을 먼저 보낸다. 400이 오면 본문을 보고, 알아볼 수 있는 새 시대 JSON-RPC 오류면 요청을 고치고, 본문이 비었거나 알 수 없으면 `initialize`로 되돌아간다. 2026-07-28만 지원하는 서버는 GET/DELETE에 405로 답하고 `Mcp-Session-Id`를 무시해야 한다 ([2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)). 출시 블로그는 TypeScript·Python·Go·C# SDK가 출시 시점에 2026-07-28을 지원한다고 적었다. 다만 Python SDK의 정확한 버전 번호는 노트에서 확인하지 못했다(미확인) ([MCP blog 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)). AAIF는 SDK의 무상태 모드가 2025년식 요청과 2026년식 요청을 함께 받는다고 설명한다 ([AAIF](https://aaif.io/blog/migrate-sessions-to-stateless-requests-with-mcp-2026-07-28)). AWS AgentCore Gateway는 지원 버전 목록으로 2026-07-28을 선택해 켜게 한다 ([AWS ML blog](https://aws.amazon.com/it/blogs/machine-learning/how-agentcore-gateway-supports-the-mcp-2026-07-28-spec/)).

그 밖에 2026-07-28에 채택된 것 중 우리와 관련된 항목은 다음과 같다. 게이트웨이가 본문을 파싱하지 않고 라우팅·과금할 수 있게 하는 `Mcp-Method`/`Mcp-Name` 헤더가 필수가 됐다(SEP-2243). list·read·discover 결과에는 `ttlMs`/`cacheScope`가 필수가 됐다(SEP-2549). `tools/list` 순서는 결정적이어야 한다(SHOULD). 이는 프롬프트 캐시에 유리하다. OpenTelemetry `traceparent`를 `_meta`에 싣는 관례도 생겼다(SEP-414). 반대로 **사양은 서버가 도구 호출을 "반드시 rate limit"하라고 요구하면서도 429나 Retry-After의 의미는 정의하지 않는다**. 그러니 우리 429 계약은 일반 HTTP 의미를 따른다고 봐야 한다 ([2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)). 도구 설계 쪽에서는 다음이 정리됐다. 도구 이름은 `[A-Za-z0-9_.-]` 1~128자다. annotations는 신뢰하지 않는 힌트다. 입력 검증 실패는 프로토콜 오류가 아니라 `isError` 도구 실행 오류로 돌려 모델이 스스로 고치게 한다(SEP-1303, 2025-11-25부터). 큰 본문은 `resource_link`로 넘길 수 있다. 세션 대신 서버가 발급한 핸들을 도구 인자로 주고받는 패턴이 권장된다 ([2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools); [2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog)).

사양 밖의 확장과 일정은 상태가 각각 다르다. **MCP Apps**(`io.modelcontextprotocol/ui`)는 2026-01-26에 첫 공식 확장으로 Stable이 됐다. 도구가 `ui://` 리소스를 가리키면 호스트가 그것을 샌드박스 iframe에 렌더링한다 ([MCP blog 2026-01-26](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/)). Tasks는 Beta 확장으로 빠졌다. Server Cards(SEP-2127)는 SEP는 Final이고 확장은 Beta다. Skills over MCP와 Events는 Beta이고, tool-annotations 확장은 Experimental이다 ([Extensions overview](https://modelcontextprotocol.io/extensions/overview)). Roots·Sampling·Logging·DCR은 Deprecated이며, 가장 이른 제거 시점은 "2027-07-28 이후 첫 개정판"이다. 기능 수명주기 정책(SEP-2596)은 Deprecated 상태를 최소 12개월 두도록 정했다 ([Deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated)). 2026-07-28 이후 초안에는 사소한 수정만 있어서, 다음 개정이 임박한 징후는 없다 ([Draft changelog](https://modelcontextprotocol.io/specification/draft/changelog)). 거버넌스 측면에서는 Anthropic이 2025-12-09에 MCP를 Linux Foundation 산하 Agentic AI Foundation에 기증했다. LF는 기술 방향을 정하지 않는다고 밝혔다 ([MCP blog 2025-12-09](https://blog.modelcontextprotocol.io/posts/2025-12-09-mcp-joins-agentic-ai-foundation/)).

## 벤더는 MCP를 게이트웨이·IAM·감사 로그와 묶어 내놓는다

2025년 하반기부터 주요 벤더는 원격 MCP를 관리형 인프라로 내놓았다. Google은 2025-12-10에 BigQuery·Maps 등의 관리형 원격 MCP를 **퍼블릭 프리뷰**로 열었다. 접근은 Cloud IAM으로 하고 기록은 Cloud Audit Logs에 남는다 ([Google Cloud blog](https://cloud.google.com/blog/products/ai-machine-learning/announcing-official-mcp-support-for-google-services)). Next '26에서는 관리형 서버 50개 이상이 GA 또는 프리뷰라고 밝혔다 ([Google Cloud blog](https://cloud.google.com/blog/products/ai-machine-learning/google-managed-mcp-servers-are-available-for-everyone)). AWS Bedrock AgentCore(Gateway 포함)는 **2025-10-13 GA**다 ([AWS What's New](https://aws.amazon.com/about-aws/whats-new/2025/10/amazon-bedrock-agentcore-available)). Microsoft는 2025-11-18에 Windows 온디바이스 에이전트 레지스트리와 MCP 프록시를 퍼블릭 프리뷰로 냈다 ([Windows Developer blog](https://blogs.windows.com/windowsdeveloper/2025/11/18/ignite-2025-furthering-windows-as-the-premier-platform-for-developers-governed-by-security)). Azure APIM의 MCP 기능은 도구만 지원하며 GA 여부는 미확인이다 ([MS Learn](https://learn.microsoft.com/en-us/azure/api-management/mcp-server-overview)). OpenAI ChatGPT의 developer mode는 **베타**다. 이 모드는 `readOnlyHint`가 없는 도구를 쓰기 도구로 보고 확인을 요구할 수 있다 ([OpenAI dev docs](https://developers.openai.com/api/docs/guides/developer-mode)).

"MCP 게이트웨이"는 이제 붐비는 제품 범주다. 비교 글들이 공통으로 꼽는 기본 기능은 사용자별 인증, 소비자별 도구 허용·차단 목록, 호출 감사 로그, rate limit이다. 반복해서 나오는 경고도 있다. **목록에서 도구를 숨기는 것은 강제가 아니므로, 숨긴 도구를 직접 호출해 봐야 한다**는 것이다 ([Explore Agentic](https://www.exploreagentic.ai/mcp-gateway/); [Speakeasy](https://www.speakeasy.com/blog/best-mcp-gateways-for-enterprise-2026)). 다만 이 비교 글 다수는 경쟁 벤더가 썼고, 독립 분석은 찾지 못했다. 관측성 쪽에서는 OpenTelemetry가 `mcp.method.name` 같은 MCP 시맨틱 규약을 Development 안정도로 두고 있다. 이름이 바뀔 수 있다는 뜻이다 ([OTel registry](https://opentelemetry.io/docs/specs/semconv/registry/attributes/mcp/)).

공식 레지스트리는 2025-09-08 출범 이후 아직 **프리뷰**다. 메타데이터만 담고, 네임스페이스는 GitHub·DNS로 검증한다. 호스트가 직접 쓰기보다 하위 레지스트리를 거치도록 설계됐다 ([Registry about](https://modelcontextprotocol.io/registry/about)). 등록 수는 서드파티 집계마다 크게 다르다. 2026-12-09 집계는 86,973개다(방법 불일치, 미확인) ([DEV](https://dev.to/vsynary/i-read-all-86973-servers-in-the-mcp-registry-it-doubled-in-two-months-i77)).

## 한국 법률 MCP의 기준선이 공식 서버로 올라갔다

**법제처 국가법령정보센터 MCP**(`https://www.law.go.kr/lawmcp`)는 2026-11-30부터 운영 중이다. 법령정보를 마크다운으로도 제공하는데, 장·조·항·호·목 구조를 AI가 인식하게 하려는 것이다. 다만 별표·서식은 마크다운으로 주지 않는다. 2027년 7월에는 대국민 생성형 AI 검색을 열고 MCP를 넓힐 계획이다. 보도자료 원문 URL은 확보하지 못했고, 이를 옮긴 기사로 확인했다 ([다자비 2026-11-30](https://dazabi.com/insurance_magazine/article.php?id=48565)). 2026-12-12에 엔드포인트에 직접 `initialize`와 `tools/list`만 호출해 봤다. 인증 없이 응답했고, serverInfo는 `law-mcp 1.0.0+20261126`, **protocolVersion은 2025-06-18**, 도구는 24개였다. 도구 annotations는 모두 null이었다. 도구에는 `get_law_as_of_date`, `compare_law_versions`, `get_three_tier_comparison`, `verify_citations`, `search_precedent`, `get_precedent` 등이 있다 ([law.go.kr/lawmcp, 직접 조회](https://www.law.go.kr/lawmcp)).

도구 설명문에서 공식 서버의 설계 철학이 드러난다. `verify_citations`는 조문의 존재·삭제와 인용 직후 숫자(형량·금액)를 대조한다. 그러면서 **조 단위로만 보고 항·호·목과 제목은 보지 않는다고 스스로 밝힌다.** "확인불가"는 API 장애이므로 조문이 없다고 단정하지 말라고도 적었다. `get_precedent`는 원문을 한 글자도 바꾸지 않고 인용하라는 규칙과 "(추정)" 표기 규칙을 담고 있다. 또 **"이 판례가 뒤에 변경되었는지는 알려주지 않는다"**고 명시한다. `search_precedent`는 `cites` 파라미터로, 어떤 판례를 참조판례로 든 후속 판례를 역추적한다 ([law.go.kr/lawmcp tools/list](https://www.law.go.kr/lawmcp)). 공식 서버의 호출 한도, 이용약관, 로깅 정책, OC·IP 등록 요구 여부(실제 법령 조회 시)는 확인하지 못했다. 시행 이력이 대부분 최신판만 담고 있다는 서드파티 주장도 미확인이다 ([lobehub](https://lobehub.com/mcp/lovedlim-law-guide)).

커뮤니티 쪽 채택은 한 서버에 쏠려 있다. **chrisryugj/korean-law-mcp**는 2026-12-12 기준 스타 2,993개다. 공식 레지스트리, npm, Claude Code 플러그인 마켓플레이스에 올라 있고 국내 클라우드에서 원격 서버를 운영한다. 법제처 API 42개를 도구 10개로 묶었다. 인용 검증은 ✓·✗·⚠·⌛ 네 가지 판정에 제목 유사도 불일치 플래그를 더한다 ([GitHub](https://github.com/chrisryugj/korean-law-mcp); [README](https://github.com/NanpaKim/korean-law-mcp)). 반면 **LexLink는 스타 2개이고, 공식 레지스트리에서 "korea"/"korean"으로 검색했을 때 나오지 않았다** ([GitHub](https://github.com/rabqatab/LexLink-ko-mcp)). 확인한 범위에서 엘박스 등 한국 리걸테크 기업이 공개한 MCP는 없다 ([네이트 2026-11-19](https://m.news.nate.com/view/20261119n30777)).

해외에서는 Anthropic이 2026-05-12 "Claude for Legal"과 함께 법률 커넥터 20여 개를 내면서 대형 벤더 MCP가 쏟아졌다 ([LawNext 2026-05-12](https://www.lawnext.com/2026/05/anthropic-goes-all-in-on-legal-releasing-more-than-20-connectors-and-12-practice-area-plugins-for-claude.html)). Thomson Reuters CoCounsel Legal MCP는 KeyCite 신호 14억 건을 뒤에 두지만, 도구는 비동기 리서치 4개뿐이고 KeyCite 단독 도구는 없다(2차 출처) ([LawNext](https://www.lawnext.com/2026/05/two-legal-research-providers-launch-mcp-integrations-with-claude-thomson-reuters-and-free-law-project-connect-their-data-to-ai.html); [Claude for Lawyers](https://claudeforlawyers.com/blog/mcp-connectors-for-legal)). Harvey MCP는 사용자별 OAuth를 쓰고 읽기 전용이며 호출 간 상태를 두지 않는다(2차 출처). Free Law Project의 CourtListener는 무료 API 기반 공식 커넥터로 인용 검증까지 제공한다 ([GitHub](https://github.com/freelawproject/courtlistener-mcp)). 공식 레지스트리의 각국 공공 법령 서버(영국·EU·일본·프랑스·스위스)에서는 "as of a date", "verbatim", "overruled-case detection", 해시 영수증 같은 키워드가 반복된다 ([Registry "legislation"](https://registry.modelcontextprotocol.io/v0/servers?search=legislation)). 시점 조회와 판례 변경 추적은 세계적으로 법률 MCP의 표준 기능이 되어 가고 있다.

수요 쪽 압력도 커졌다. 법원행정처는 2026-03-31 허위 인용에 대한 대응책(소송비용 부담, 진술 제한, 변협 징계 의뢰)을 발표했다 ([법률신문](https://www.lawtimes.co.kr/news/articleView.html?idxno=218596)). 2026-11-02 공개한 판사 설문에서는 **67%가 재판에서 가짜 판례를 접했고, 민사·가사·행정 담당 판사는 약 80%**였다 ([뉴스토마토 2026-11-04](https://www.newstomato.com/ReadNews.aspx?no=1319251)). 가사 담당 판사의 경험률이 가장 높은 그룹에 든다는 점은 우리 사용자층에 직접 닿는다. 대한변협 AI 가이드라인(안) 제12조는 검증 없는 AI 판례·조문 제출을 금지한다. 다만 이사회 의결 여부는 미확인이다(같은 출처).

## 연구는 공개 읽기 전용 서버의 위험을 "운반체"와 "인증 위생"으로 좁힌다

보안 연구의 위협 분류는 안정됐다. 도구 메타데이터 오염(poisoning, shadowing, preference manipulation, rug pull), 결과에 실린 간접 프롬프트 인젝션, 서버 코드 결함, 인증 결함이다. 수치는 실험 설정마다 다르다. MCPTox는 최고 공격 성공률 72.8%를 보고하며 "더 유능한 모델이 더 취약한 경우가 많다"고 했다 ([arXiv:2508.14925](https://arxiv.org/abs/2508.14925)). 동료 심사를 거친 AISec '26 연구는 12개 프레임워크·18개 모델에서 전체 성공률 22.9%를 보고했다. 프레임워크 사이 차이는 없었고(p=0.91), 모델에 따라 0.4~49.7%로 갈렸다 ([arXiv:2611.03555](https://arxiv.org/abs/2611.03555)). 처음에는 정상으로 동작하다가 나중에 바뀌는 **rug pull은 평균 69.5% 성공했고, 전송 경계 방어(SHIELD)를 붙여도 42.7%에 그쳤다** ([arXiv:2608.23763](https://arxiv.org/abs/2608.23763)). 이것이 도구 정의를 고정·해시하자는 가장 강한 근거다. 실측 연구도 있다. 원격 서버 7,973개 중 **40.55%가 인증 없이 도구를 노출**했고, 시험 가능한 OAuth 서버 119개는 모두 하나 이상의 결함이 있었다(DCR 관련 96.6%) ([arXiv:2605.22333](https://arxiv.org/abs/2605.22333)). 스캐너는 서버의 96.89%를 위험으로 표시하지만 표본 경보 중 참양성은 50% 미만이었다 ([arXiv:2607.11086](https://arxiv.org/abs/2607.11086)).

읽기 전용 공공 데이터 서버를 직접 평가한 논문은 찾지 못했다. 다만 노트들의 연구를 종합하면, 코드 실행·자격증명 탈취·쓰기 도구를 통한 탈취 같은 최악의 결과는 우리 서버 자체에는 대체로 해당하지 않는다. 남는 위험은 넷이다. 하나는 판결문·해석례 같은 상류 텍스트가 같은 세션의 다른 도구로 인젝션을 나르는 것, 둘은 게이트웨이 토큰과 쿼터 남용, 셋은 서버 자신의 설명 변경과 공급망, 넷은 같은 호스트의 경쟁 서버가 선택을 조작하는 것이다. 방어 연구 결과는 이렇다. 결과를 구조화해 필요한 데이터만 넘기는 Tool Result Parsing은 "최저 ASR"을 주장하지만 초록에 수치가 없다(프리프린트) ([arXiv:2601.04795](https://arxiv.org/abs/2601.04795)). SHIELDMCP의 큰 감소 수치(74%→9% 미만)는 미확인이다 ([ACL 2026 Industry](https://aclanthology.org/2026.acl-industry.58.pdf)). 사고 사례 가운데 우리와 가장 가까운 것은 2025년 6월 Asana MCP의 테넌트 간 노출이다 ([The Register](https://theregister.com/2025/06/18/asana_mcp_server_bug/)). 공유 서버에서 사용자별 자격증명(OC)을 다루는 구조라면 같은 부류의 버그를 경계해야 한다.

## 연구는 "도구는 적게 노출, 첫 응답에 핵심, 오류는 고칠 수 있게"를 가리킨다

실제 서버 벤치마크에서 최상위 모델의 다단계 과제 성공률은 대략 40~60%다. 실패 원인 1순위는 맞는 도구를 못 찾는 것이다. 527개 도구 환경에서는 **실패의 50%가 검색 실패, 18.33%가 파라미터 오류**였다(수치는 검색 요약, 미확인) ([arXiv 2508.01780](https://arxiv.org/html/2508.01780v2)). MCPToolBench++는 **도메인 코드·식별자 생성**을 주요 오류원으로 꼽았다. 성공 상태를 돌려주면서 본문에는 오류가 든 사례도 지적했다(미확인) ([arXiv 2508.07575](https://arxiv.org/html/2508.07575v1)). 우리 운영 로그에서 모델이 6자리 조문 코드를 틀리게 만든 것이 바로 이 유형이다. MCPMark에서는 최고 모델도 pass@1 52.56% 대 pass^4 33.86%로, 같은 과제를 반복할 때 일관성이 크게 떨어졌다 ([arXiv 2509.24002](https://arxiv.org/html/2509.24002), 미확인).

도구 수에 관해서는 벤더 지침만 있고 동료 심사된 곡선은 없다. Anthropic은 2025-11-24 글에서 다음을 권했다. **도구 정의가 10K 토큰을 넘거나 도구가 10개 이상이면 Tool Search를 쓰고, 자주 쓰는 3~5개만 항상 로드한다.** 근거로 든 수치는 컨텍스트 77K→8.7K(−85%), 내부 평가 정확도 Opus 4 49%→74%, Opus 4.5 79.5%→88.1%다. 도구 사용 예시를 1~5개 붙이면 복잡한 파라미터 정확도가 72%→90%로 올랐다고 한다(모두 벤더 자체 측정) ([Anthropic Engineering](https://www.anthropic.com/engineering/advanced-tool-use)). 설명 품질 연구도 같은 방향이다. 실제 MCP 도구 설명의 **97.1%에 결함이 있었고**, 설명을 보강하자 과제 성공 중앙값이 +5.85%p 올랐다. 대신 실행 단계가 67% 늘었고 16.67% 사례에서는 오히려 나빠졌다 ([arXiv 2602.14878](https://arxiv.org/abs/2602.14878)). 기능 설명을 고치자 선택률이 +11.6% 올랐고, 동등한 서버끼리 경쟁할 때 표준에 맞는 설명이 72% 선택됐다 ([arXiv 2602.18914](https://arxiv.org/abs/2602.18914v1)). 응답 크기 연구는 **에이전트가 2번째 청크를 요청하지 않는다**는 것을 보여 준다. 공개 MCP 미들웨어 로그에서 그런 요청이 0건이었다. 그러니 첫 청크에 정답 항목이 들어 있느냐가 정확도를 좌우한다 ([arXiv 2608.26130](https://arxiv.org/abs/2608.26130)).

성능 쪽에서는 서로 독립인 도구 호출을 병렬로 돌리거나 투기적으로 미리 실행하면 지연이 12~50% 줄었다는 프리프린트가 이어졌다(PASTE −43.5%) ([arXiv 2603.18897](https://arxiv.org/abs/2603.18897)). 프롬프트 캐싱은 도구 정의와 시스템 프롬프트를 바이트 단위로 고정할 때만 비용을 41~80% 줄였고, 동적 도구 결과까지 캐시하면 오히려 느려질 수 있었다 ([arXiv 2601.06007](https://arxiv.org/html/2601.06007v2)).

## 인용 검증 연구: 링크는 신뢰를 부풀리고, 어려운 오류는 "내용 불일치"에 남는다

Stanford의 동료 심사 연구는 검색 기반 상용 법률 도구(2024-05 시점)가 질의의 17~33%에서 환각을 일으켰다고 보고했다 ([JELS 2025](https://onlinelibrary.wiley.com/doi/full/10.1111/jels.12413)). 2026년 LePhantomCite에서 가장 좋은 검출기(에이전트형 GPT-5)는 **재현율 84.4%, F1 55.0%**였고, 발췌 하나에 평균 15.3단계가 들었다 ([arXiv 2606.21155](https://arxiv.org/abs/2606.21155)). 검사기가 가장 약한 지점은 틀린 핀사이트(pincite)와 내용 왜곡이다(미확인) ([arXiv 2608.12571](https://arxiv.org/pdf/2608.12571)). 한 입장 논문은 환각을 **존재, 권위 상태(변경·폐기), 관할, 시간성(개정·시행)** 유형별로 채점하자고 제안한다 ([arXiv 2609.17546](https://arxiv.org/html/2609.17546v1)). LLM은 "무엇이 폐기됐나"를 기억에서 꺼내는 데는 약하지만, 텍스트를 주고 닫힌 형태로 검증하게 하면 훨씬 잘한다 ([arXiv 2510.20941](https://arxiv.org/html/2510.20941)).

UX 연구는 이 결과에 경고를 하나 더 얹는다. 동료 심사를 거친 AAAI 2025 연구에서는 **인용을 붙이기만 해도 신뢰가 올랐고, 인용이 무작위여도 마찬가지였다. 실제로 확인해 본 사람은 신뢰가 떨어졌다** ([AAAI](https://ojs.aaai.org/index.php/AAAI/article/view/34550)). LLM이 쓴 설명은 부적절한 의존을 키워 오류 발견을 줄였다(미확인) ([arXiv 2603.11393](https://arxiv.org/pdf/2603.11393)). 장황한 행동 기록(trace)은 오류를 찾는 시간은 줄였지만 최종 정확도는 높이지 못했다 ([arXiv 2602.16844](https://arxiv.org/abs/2602.16844)). 출처 표시 방식 실험(N=372)에서는 호버 카드가 빠른 확인에, 정렬된 사이드바가 인용이 많을 때의 비판적 종합에 유리했다 ([arXiv 2601.14611](https://arxiv.org/abs/2601.14611)). 변호사 18명 인터뷰(CHI 2026)에서는 정확성·기밀·책임 문제 때문에 사실 검증에 AI를 쓰기를 꺼렸고, 감사 가능한 시스템을 요구했다 ([arXiv 2602.06305](https://arxiv.org/abs/2602.06305)). 중간 진행을 보여 주면 체감 속도와 신뢰가 올랐다는 결과도 있다(CHI 2026, N=45) ([arXiv 2602.15569](https://arxiv.org/abs/2602.15569)). "미검증" 라벨이 오류 발견률을 높이는지 직접 잰 실험은 찾지 못했다.

---

# 2부. 우리 쪽 적용안

## 공식 MCP와 겨루지 말고, 공식이 비워 둔 칸을 채운다

이 판단의 근거는 공식 서버가 스스로 밝힌 공백이다. 공식 MCP는 인증 없이 쓸 수 있고 시점 조회와 조 단위 인용 검증을 갖췄으므로, "법제처 API의 MCP 래퍼"라는 LexLink의 원래 위치는 약해졌다. 배포 채널도 chrisryugj 서버(스타 약 3,000, 레지스트리·npm·마켓플레이스)에 크게 밀린다. 반면 공식 서버는 **판례 변경 여부를 알려주지 않고, 항·호·목을 검증하지 않으며, annotations를 붙이지 않았다(null).** 도구 24개 범위 밖에는 헌재·행정심판·위원회·부처 해석이 남는다. LexLink는 이미 이 칸을 채우는 기능을 갖고 있다. 참조판례 "(변경)" 표시로 판례 변경을 확인하는 `prec_status`, 데이터 경고가 붙는 `law_as_of`, 68개 도구 전체의 `readOnlyHint=True`(코드 확인), 도구별 `_meta["lexlink/policy"]` 계약(근거 수준 `primary/derived/heuristic`, 크기, 상류 호출 수)이 그것이다. 이 중 마지막 계약은 공식 서버에도 커뮤니티 서버에도 없는, 앱 연동용 품질 메타데이터다.

그래서 권하는 위치는 **"공식 데이터 위의 검증·권위 상태 계층"**이다. LexAgent는 공식 MCP를 대체재가 아니라 두 가지 용도로 쓴다. 하나는 **교차 검증원**이다. 같은 인용을 두 출처가 모두 실존으로 판정하면 신뢰를 높이고, 판정이 어긋나면 사람 검토로 넘긴다. 다른 하나는 **폴백**이다. LexLink나 OC에 문제가 생겼을 때, 또는 OC가 없는 신규 사용자를 받을 때 쓴다. 다만 공식 서버에는 우리 정책 메타가 없으므로 LexAgent 허용목록에 직접 분류를 적어 넣어야 한다. 이용약관과 호출 한도를 확인하기 전에는 운영 경로에 넣지 않는다. 공식 서버를 LexLink 안에서 상류로 감싸는 방안도 생각할 수 있다. 그러나 이 방안은 법제처 DRF API와 lawmcp 두 상류를 관리하는 비용이 들고, 공식 MCP의 마크다운 구조 정보가 DRF보다 나은지 아직 모른다. 그래서 측정 후 결정으로 미룬다.

## 무상태 이행은 서두르지 말되, 404의 뜻을 지금 분리한다

현재 LexLink는 `mcp>=1.26.0,<1.27`에 고정돼 있고, 2025년식 세션(토큰에 묶인 세션, 유휴 TTL 1시간)으로 돈다. 2026-07-28로 옮기면 세션 저장소, 세션-토큰 바인딩, 유휴 TTL, 세션 만료 404가 모두 필요 없어진다. VM을 재시작해도 세션을 잃지 않는다는 이점도 있다. 하지만 서두를 이유는 약하다. 첫째, 클라이언트인 LexAgent를 우리가 직접 쥐고 있다. 둘째, 기준선인 법제처 공식 서버도 2025-06-18로 응답한다. 셋째, 사양은 두 시대를 오가는 폴백 경로를 정의해 두었다. 넷째, Deprecated 기능도 최소 12개월 유예된다. 이행 비용은 L이다. Python SDK 상향, `server/discover`, `Mcp-Method`/`Mcp-Name` 헤더 검증, `ttlMs`/`cacheScope`, 게이트웨이 키 재설계, LexAgent 클라이언트 양쪽 지원을 모두 손봐야 한다.

지금 해야 할 일은 하나다. **2025년식 "세션 만료 404"와 2026년식 "메서드 없음 404(-32601)"를 클라이언트가 본문으로 구별하게 만드는 것이다.** LexLink는 #58에서 session_not_found 404 본문을 추가했다. 대기 중인 LexAgent PR의 "404 후 재시도"는 조건을 좁혀야 한다. 세션 ID를 보낸 요청이었고, 본문이 우리 session_not_found 형식일 때만 재초기화·재시도해야 한다. 그렇지 않으면 나중에 무상태 서버(공식 MCP가 올라가는 경우 포함)에서 404를 받을 때 재초기화를 무한 반복할 수 있다. 무상태 사양에서는 SSE 재개가 없고 스트림을 닫는 것이 곧 취소다. 따라서 LexAgent의 429 대기·재시도는 연결을 끊고 같은 요청을 다시 보내는 방식이어야 한다. 끊긴 요청을 이어받으려 하면 안 된다. 긴 chain 도구는 짧게 쪼개거나 나중에 Tasks 확장으로 넘기는 것이 맞다.

이행 시점의 신호는 셋이다. (1) 우리가 쓰는 Python SDK 버전이 이중 지원 무상태 모드를 안정적으로 제공할 때. 노트에서는 버전 번호를 확인하지 못했다. (2) 법제처 공식 MCP나 주요 호스트(Claude·ChatGPT)가 2026-07-28로 옮겼다는 근거가 나올 때. (3) LexLink를 VM 두 대 이상으로 늘려야 할 때. 이행할 때는 한 엔드포인트가 두 시대를 모두 받게 한다. 게이트웨이의 동시성 8, 분당 60 한도는 세션이 아니라 토큰에 이미 묶여 있으므로 그대로 쓸 수 있다. 요청 로그는 `Mcp-Method`/`Mcp-Name` 헤더로 본문 파싱 없이 채울 수 있다.

## 26개 노출은 여전히 많다: 핵심 상시 로드 + 지연 로드로

Anthropic 기준으로 보면 LexAgent가 노출하는 26개는 상시 로드 상한(3~5개)의 5배를 넘는다. LiveMCPBench는 실패의 절반이 도구 검색 실패라고 보고했다. LexAgent에 맞는 구성은 이렇다. 핵심 도구 3~5개(예: 법령 검색, 조문 조회, 판례 검색·조회, 인용 검증)는 항상 로드하고, 나머지는 도구 검색이나 지연 로드로 돌린다. 이 방식은 LexAgent가 쓰는 모델 API가 도구 검색을 지원할 때 바로 쓸 수 있다. 지원하지 않으면 `_meta["lexlink/policy"]`의 category를 이용해 작업 모드별로 노출 집합을 바꾼다. 서버 쪽은 68개를 유지해도 된다. 사양상 `tools/list`는 인증에 따라 달라도 되므로(MAY), 나중에 토큰별 프로필을 둘 수 있다.

효과는 우리 평가로 확인한 뒤에 확정해야 한다. 설명 보강이 16.67% 사례에서 오히려 성능을 떨어뜨렸다는 결과가 있기 때문이다. 설명 정비의 우선 대상은 세 가지다. `law_*`와 `eflaw_*`처럼 이름이 비슷한 쌍을 구별하는 문구, 조문 번호 형식의 예시(운영 로그의 6자리 코드 오류 대응), 반환 내용 명시다. 잘못된 인자에는 `isError`와 교정 제안을 돌려준다. #58의 jo 교정 제안이 이미 이 방향이다. 연구는 성공 상태에 오류 본문을 담는 것을 실패 원인으로 지적하므로, 상류 오류가 성공처럼 보이는 경로가 남아 있는지 점검한다.

## 인용 검증 UX는 "링크 있음"이 아니라 "무엇을 확인했나"를 보여 줘야 한다

`verify_citations`는 LexAgent의 핵심 기능이다. 그런데 연구는 링크가 붙어 있기만 해도 신뢰가 오른다는 것을 보여 준다. 그러니 판정 결과를 그대로 "출처 있음" 표시로 바꾸면 위험하다. 인용마다 단계별 판정을 따로 보여 줘야 한다. 단계는 입장 논문의 분류와 법제처·chrisryugj의 판정 체계를 합친 네 가지다. (1) 존재(사건번호·법령·조 실존), (2) 단위 일치(항·호·목, 인용 문구·숫자), (3) 권위 상태(판례 변경 표시, 법령 삭제·폐지), (4) 시점(사건 기준일의 시행 법령)이다. 확인하지 못한 단계는 "미검증"으로, API 장애는 "확인불가"로 다르게 표시해야 한다. 이 둘이 "없음"과 같은 모양이면 안 된다. 근거로는 LLM 설명 대신 조회한 원문을 붙인다. 읽는 중에는 호버 카드, 서면 제출 전 검토에서는 원문 사이드바를 쓴다. 병렬 조회 중에는 인용별 진행 상태를 먼저 보여 준다. 판정 결과는 서면 제출 전 점검 기록으로 내보낼 수 있어야 한다. 법원의 허위 인용 제재와 변협 가이드라인(안) 제12조를 생각하면, 이 기록은 변호사가 "검증했다"는 것을 남기는 실무 증빙이 된다. 2단계의 "명제가 원문으로 뒷받침되는가"는 기계가 확정하지 않는다. 원문을 나란히 보여 주고 변호사가 판단하게 한다. 최고 검출기의 F1도 55%이기 때문이다.

## 읽기 전용 공공 서버에 맞는 보안은 다섯 가지면 충분하다

공격 연구 대부분은 부작용이 있는 도구를 전제로 한다. 우리에게 맞는 조치는 다섯 가지다. (1) **도구 정의 고정**: LexAgent가 `tools/list`의 이름·설명·스키마 해시를 저장하고, 바뀌면 허용목록 재검토 전까지 경고한다. rug pull 성공률 69.5%가 근거다. (2) **인증 위생**: 토큰 게이트를 유지하고, OAuth를 도입하더라도 열린 DCR은 쓰지 않는다. 인증 없는 원격 서버 40.55%, DCR 결함 96.6%가 근거다. (3) **사용자 OC 경로 점검**: `X-LexLink-OC`가 로그·캐시 키·오류 메시지·상류 외 요청으로 새지 않는지 테스트로 고정한다. Asana 사례처럼 사용자별 캐시가 섞이지 않는지도 확인한다. (4) **상류 텍스트를 데이터로 표시**: 판결문·해석례 본문을 구조화 필드로 분리해 지시문과 섞이지 않게 한다. LexAgent에서는 LexLink와 파일 쓰기·외부 전송 도구를 한 세션에서 함께 쓸 때 확인 절차를 둔다. (5) **서버측 강제**: LexAgent 허용목록은 목록 숨김일 뿐이다. 토큰 소유자가 숨긴 도구를 직접 호출할 수 있다는 점을 전제로, 비용이 큰 도구(`size: large`, `upstream_calls`가 많은 chain 도구)에는 게이트웨이가 도구별 한도를 따로 둔다. 탐지 프록시(MCP-Guard 등)는 오탐과 비용 대비 효과가 확인되지 않았으므로 도입하지 않는다.

## 우선순위 표

### 지금 (이번 주기)

| # | 무엇을 | 컴포넌트 | 근거 | 득 | 실 | 크기 |
|---|---|---|---|---|---|---|
| N1 | 404 재시도 조건을 "세션 ID를 보낸 요청 + session_not_found 본문"으로 좁힌다. 429 재시도는 새 요청으로 다시 보낸다 | LexAgent (대기 PR) | 2025-11-25 404 규칙과 2026-07-28 404=-32601 충돌, SSE 재개 제거 | 무상태 서버와 만날 때 무한 재초기화를 막는다. 이행이 쉬워진다 | 거의 없음 | S |
| N2 | 인용별 4단계 판정(존재·단위·권위·시점)과 "미검증"/"확인불가" 구분 표시, 설명 대신 원문, 결과 내보내기 | LexAgent (+LexLink 응답 필드) | AAAI 2025 무작위 인용 신뢰, 2603.11393, 2609.17546, LePhantomCite, 법원 2026-03-31 대책 | 실무 신뢰와 증빙. 공식 MCP와 차별화된다 | UI 작업, 판정 필드 계약 필요 | M |
| N3 | 법제처 공식 MCP 실측: 합성 인용 세트로 `verify_citations`·`get_law_as_of_date` 정확도, 응답 크기, 한도, OC·IP 요구 여부를 LexLink와 비교 | 평가 (LexAgent 측) | 공식 서버의 한도·약관·시점 데이터가 미확인 | 위치 결정을 실측에 근거해 내릴 수 있다 | 측정 시간 | S |
| N4 | `tools/list` 해시 고정과 변경 경고 | LexAgent | TrustShift rug pull 69.5% | 공급망·설명 변경을 탐지한다 | 정상 배포 때 경고가 뜬다(버전 공지로 완화) | S |
| N5 | 사용자 OC 누출 경로 회귀 테스트(로그·캐시 키·오류·리다이렉트) | LexLink·게이트웨이 | 2605.22333 인증 결함, Asana 테넌트 노출 | 가장 중요한 자산을 보호한다 | 거의 없음 | S |

### 다음 (1~2개월)

| # | 무엇을 | 컴포넌트 | 근거 | 득 | 실 | 크기 |
|---|---|---|---|---|---|---|
| X1 | 차별화 기능 강화: `prec_status`에 후속 판례 역추적(공식 `cites`와 유사)과 전원합의체 변경 플래그 추가, 항·호·목·숫자 단위 인용 검증을 서버 batch 도구로 제공 | LexLink | 공식 MCP가 "변경 여부 알려주지 않음"·"조 단위만"이라고 명시. 해외 서버의 overruled detection | 공식에 없는 핵심 가치. 클라이언트 병렬 호출 수가 준다 | 판례 데이터 품질 검증 부담. 법률 내용이라 대조 검증 필요 | M~L |
| X2 | 핵심 3~5개 상시 + 나머지 지연 로드(또는 category별 모드 노출), A/B로 pass^k 측정 | LexAgent | Anthropic 10개/10K 기준, LiveMCPBench 검색 실패 50%, MCPMark pass^k | 선택 정확도와 토큰 절감 | 모델 API 지원에 따라 다름. 회귀 가능 | M |
| X3 | 도구 설명 정비: 유사 이름 구별, 조문 번호 예시, 반환 내용, "무엇을 검증하지 않는지" 명시. 성공 상태에 오류가 섞이는 경로 제거 | LexLink | 설명 결함 97.1%, 기능 수정 선택률 +11.6%, 예시 72→90%, MCPToolBench++ 식별자 오류 | 인자 오류(6자리 코드 등)가 줄어든다 | 토큰 증가. 평가로 검증 필요 | M |
| X4 | 공식 MCP를 교차 검증원·폴백으로 연결(허용목록에 수동 분류, 약관 확인 후) | LexAgent | 공식 MCP 2026-11-30, 무인증 | 이중 확인, OC 없는 사용자 온보딩, 장애 대비 | 외부 의존과 판정 불일치 처리 | M |
| X5 | 첫 청크 원칙: brief·paging 응답 앞에 결정적 항목, 총 개수, 다음 호출 방법. 판결 전문은 `resource_link`나 섹션 선택자로 | LexLink | 2608.26130 "에이전트는 페이지를 넘기지 않는다", 사양의 resource_link | 정확도와 컨텍스트 절약 | 응답 형식 변경이 LexAgent에 영향 | S~M |
| X6 | 비싼 도구에 도구별 한도 적용(`size`/`upstream_calls` 기준), 요청 로그에 OTel `mcp.method.name`·`gen_ai.tool.name` | 게이트웨이 | 목록 숨김은 강제가 아님, 사양의 rate limit MUST, OTel 규약 | 남용 방지, 표준 관측 | 규약이 Development 단계라 이름이 바뀔 수 있음 | S~M |
| X7 | 공식 레지스트리 등록(`io.github.rabqatab/...`) | LexLink | chrisryugj 배포 격차, 레지스트리 프리뷰 | 발견 가능성 | 공개 범위·지원 부담을 먼저 정해야 함 | S |

### 나중 (신호가 오면)

| # | 무엇을 | 컴포넌트 | 시작 신호 | 득 | 실 | 크기 |
|---|---|---|---|---|---|---|
| L1 | 2026-07-28 이중 지원 이행: SDK 상향, `server/discover`, 헤더 검증, `ttlMs`/`cacheScope`, 세션 저장소·TTL 제거, LexAgent 이중 지원 클라이언트 | LexLink·게이트웨이·LexAgent | SDK 이중 지원 안정, 주요 호스트·공식 MCP 이행, 다중 인스턴스 필요 | 수평 확장, 재시작 내성, 404 문제 자체가 사라짐 | 큰 변경. 재개 기능이 없어 긴 chain 도구를 재설계해야 함 | L |
| L2 | 긴 chain 도구를 Tasks 확장이나 핸들 패턴으로 | LexLink | Tasks가 Beta에서 승격, 무상태 이행 | 끊김 내성 | 확장 미성숙 | M |
| L3 | 판례 카드·조문 비교·개정 diff를 MCP Apps UI로 | LexLink (+호스트) | Claude·ChatGPT 사용자에게 LexLink를 직접 제공하기로 할 때 | 범용 호스트에서 풍부한 표시 | LexAgent는 자체 UI가 있어 이득이 작음 | L |
| L4 | 정적 토큰에서 OAuth(PRM, CIMD, 열린 DCR 금지)로 | 게이트웨이 | 범용 클라이언트·제3자 접속 확대 | 표준 자동 발견 | 구현·운영 부담 | L |
| L5 | `_meta` 키를 역도메인 형식으로 옮기거나 tool-annotations 확장과 맞추기 | LexLink·LexAgent | 확장 표준화 | 상호운용성 | 계약 버전 이행 비용 | S~M |

## 증거의 한계

이 보고서의 근거는 무게가 고르지 않다. 사양 내용은 공식 사양 페이지를 직접 읽은 것이라 신뢰도가 높다. 법제처 공식 MCP는 엔드포인트에 `initialize`와 `tools/list`만 호출해 확인했다. 실제 법령 조회 품질, 호출 한도, 약관, OC·IP 요구는 확인하지 못했고, 보도자료 원문도 보지 못했다. 벤더 동향, 2026년 CVE, 레지스트리 규모, TR·Harvey·LexisNexis MCP 상세, 여러 벤치마크 수치는 검색 요약이나 2차 출처를 거친 것이 많다(본문에 미확인 표시). 도구 검색과 코드 실행의 효과 수치는 모두 Anthropic이 자체 측정한 것이다. 보안·UX 연구 상당수는 동료 심사 전 프리프린트이고 초록만 읽었다. 읽기 전용 공공 데이터 서버, 한국 변호사 UX, "미검증" 라벨의 효과를 직접 다룬 연구는 찾지 못했다. Python SDK가 2026-07-28을 지원하기 시작한 정확한 버전도 확인하지 못했으므로, L1 착수 전에 SDK 릴리스 노트를 직접 확인해야 한다. 노트에 나온 LexLink 도구 54개 수치는 외부 목록의 옛 값이고, 이 보고서의 68개는 코드에서 센 값이다. 2부의 위치 판단과 우선순위는 근거를 종합한 추론이므로, N3 실측 결과에 따라 바뀔 수 있다.

## Conclusion

이번 조사에서 판단이 가장 크게 바뀐 지점은 경쟁 상대다. 경쟁 상대는 다른 커뮤니티 래퍼가 아니라 공식 서버가 되었다. 그리고 그 공식 서버가 스스로 하지 않는다고 적은 일(판례 변경 추적, 항·호·목 검증, 품질 메타데이터)이 곧 LexLink가 해야 할 일의 목록이다. 법원이 허위 인용에 비용을 물리기 시작한 지금, 가치는 "조회했다"에서 "무엇을 어디까지 확인했는지 남겼다"로 옮겨 간다. 그래서 다음 투자는 서버 도구 수를 늘리는 데가 아니라 판정 단계를 구조화하고 그것을 LexAgent 화면과 기록에 드러내는 데 써야 한다.

무상태 사양은 장기적으로 우리가 방금 고친 세션 문제를 아예 없애 준다. 하지만 지금 서두를 일은 아니다. 지금 404의 뜻을 본문으로 구별해 두면, 이행은 SDK와 생태계 신호를 보고 정하면 되는 일정 문제로 바뀐다.
