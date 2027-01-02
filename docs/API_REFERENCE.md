# LexLink API 레퍼런스

> **목적:** (1) LexLink 도구 목록과 인자, (2) 법제처 Open API 195종 카탈로그와 LexLink 도구의 대응.
> **Source:** https://open.law.go.kr/LSO/openApi/guideList.do (카탈로그는 2026-10-25 점검 기준)
> **도구 목록 기준:** v2.2.0 + CHANGELOG Unreleased, 서버에서 직접 생성 (아래 "LexLink 도구 목록")

목차: [도구 목록](#lexlink-도구-목록) / [공통 규칙](#공통-규칙) / [파생 도구](#lexlink-파생-도구) / [알려진 한계](#알려진-한계) / 1~16 업스트림 API 카탈로그 / Appendix A~D

---

## LexLink 도구 목록

도구 74개, 프롬프트 9개, 리소스 2개. 아래 표는 서버의 `list_tools()`에서 생성했습니다(필수 인자, 선택 인자와 기본값). 모든 도구는 선택 인자 `oc`를 받지만 HTTP 모드에서는 무시됩니다. 같은 모양으로 직접 확인하려면 [DEVELOPMENT.md](DEVELOPMENT.md#adding-a-tool)의 스니펫을 쓰세요.

### 법령 (Laws)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `eflaw_search` | query | display=20, page=1, type=JSON, sort, ef_yd, org, knd, nw |
| `law_search` | query | display=20, page=1, type=JSON, sort, date, org, knd |
| `eflaw_service` | - | id, mst, ef_yd, jo, sections, offset, max_chars, chr_cls_cd, lm, type=JSON |
| `law_service` | - | id, mst, lm, ld, ln, jo, sections, offset, max_chars, lang, type=JSON |
| `eflaw_josub` | - | id, mst, ef_yd, jo, hang, ho, mok, type=JSON |
| `law_josub` | - | id, mst, jo, hang, ho, mok, type=JSON |
| `law_as_of` | law_name, as_of | article, article_branch=0, as_of_end, period_after, type=JSON |
| `elaw_search` | - | query=*, display=20, page=1, type=JSON, sort, ef_yd, org, knd |
| `elaw_service` | - | id, mst, lm, ld, ln, type=JSON |

### 행정규칙 · 자치법규 · 연계 (Admin rules, ordinances, linkage)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `admrul_search` | - | query=*, display=20, page=1, type=JSON, nw=1, search=1, org, knd, date, prml_yd, mod_yd, sort |
| `admrul_service` | - | id, lid, lm, type=JSON |
| `ordin_search` | - | query=*, display=20, page=1, type=JSON, nw=1, search=1, sort, date, ef_yd, anc_yd, anc_no, org, sborg, knd, rr_cls_cd, ordin_fd, gana |
| `ordin_service` | - | id, mst, type=JSON, verify_id=false (true면 mst=id도 조회해 `id_collision` 경고, 요청 2회) |
| `ordinLsCon_search` | - | query, law_id, org, display=20, page=1, sort, type=JSON |
| `lnkLs_search` | - | query=*, display=20, page=1, type=JSON, sort |
| `lnkLsOrdJo_search` | - | query=*, display=20, page=1, type=JSON, knd, jo, jobr, sort |
| `lnkDep_search` | org | display=20, page=1, type=JSON, sort |
| `drlaw_search` | - | display=20 (최대 100), page=1 |
| `lsDelegated_service` | - | id, mst, type=JSON, jo |

### 판례 · 결정례 · 해석례 (Case law)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `prec_search` | - | query=*, display=20, page=1, type=JSON, search(기본 2=본문), sort, org, curt, jo, gana, date, prnc_yd, nb, dat_src_nm, pop_yn, case_type |
| `prec_service` | id | lm, sections, offset, max_chars, check_overruled=false, type=JSON |
| `prec_status` | - (case_number 또는 id 중 하나) | case_number, id, max_scan=5 |
| `law_constitutional_check` | law_name, article | article_branch=0, max_scan=8 |
| `citation_verdicts` | - (citations 또는 text 중 하나) | citations(최대 50건), text, as_of=오늘, check_constitutional=true, check_overruling=true |
| `detc_search` | - | query=*, display=20, page=1, type=JSON, search (키워드 기본 2), gana, sort, date, ed_yd, nb (문자열), pop_yn |
| `detc_service` | id | lm, sections, offset, max_chars, type=JSON |
| `expc_search` | - | query=*, display=20, page=1, type=JSON, search (키워드 기본 2), inq, rpl, gana, itmno, reg_yd, expl_yd, sort, pop_yn |
| `expc_service` | id | lm, sections, offset, max_chars, type=JSON |
| `decc_search` | - | query=*, display=20, page=1, type=JSON, search (키워드 기본 2), cls, gana, date, dpa_yd, rsl_yd, sort, pop_yn |
| `decc_service` | id | lm, sections, offset, max_chars, type=JSON |
| `committee_search` | committee | query=*, display=20, page=1, type=JSON, search, sort, gana |
| `committee_service` | committee, id | type=JSON |
| `cgm_expc_search` | ministry | query=*, display=20, page=1, type=JSON, search, sort, gana |
| `cgm_expc_service` | ministry, id | type=JSON |
| `special_decc_search` | tribunal | query=*, display=20, page=1, type=JSON, search, sort, gana, cls, date, dpa_yd, rsl_yd |
| `special_decc_service` | tribunal, id | type=JSON |

### 조약 (Treaties)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `trty_search` | - | query=*, display=20, page=1, type=JSON, search, sort, gana, eft_yd, conc_yd, cls, nat_cd |
| `trty_service` | id | type=JSON |

### AI 검색 · 지식베이스 (AI search, knowledge base)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `aiSearch` | query | search=0, display=7, page=1 (업스트림이 무시, `page_ignored` 경고. 쪽 나누기 없음, 크기 상한을 넘으면 뒤쪽 행을 압축 행으로, #121), type=JSON |
| `aiRltLs_search` | query | search=0, type=JSON |
| `lstrm_ai_search` | - | query=*, display=20, page=1, type=JSON |
| `dlytrm_search` | - | query=*, display=20, page=1, type=JSON |
| `lstrm_rlt_search` | - | query, mst, trm_rlt_cd, type=JSON |
| `dlytrm_rlt_search` | - | query, mst, trm_rlt_cd, type=JSON |
| `lstrm_rlt_jo_search` | - | query, mst, offset=0, limit (연계법령 중첩 목록 쪽 나누기, #118), type=JSON |
| `jo_rlt_lstrm_search` | jo | query, law_id, type=JSON |
| `ls_rlt_search` | - | query=* (정확한 법령명만 일치), display=20, page=1, type=JSON |

### 이력 · 비교 · 별표 · 용어사전 (History, comparison, appendix, dictionary)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `oldAndNew_search` | - | query, display=20, page=1, sort, ef_yd, anc_yd, date, nb, anc_no, rr_cls_cd, org, knd, gana, type=JSON |
| `oldAndNew_service` | - | id, mst, type=JSON |
| `thdCmp_search` | - | query, display=20, page=1, sort, ef_yd, anc_yd, date, nb, anc_no, rr_cls_cd, org, knd, gana, type=JSON |
| `thdCmp_service` | knd | id, mst, jo, type=JSON |
| `lsJoHstInf_search` | - | reg_dt, from_reg_dt, to_reg_dt, id, jo, org, display=20, page=1, type=JSON |
| `lsHstInf_search` | reg_dt | org, display=20, page=1, type=JSON |
| `delHst_search` | - | knd, del_dt, frm_dt, to_dt, display=20, page=1, type=JSON |
| `lsAbrv_search` | - | query, std_dt, end_dt, display=20, page=1 |
| `licbyl_search` | - | query, search, display=20, page=1, sort, org, mul_org, knd, gana, type=JSON |
| `lstrm_search` | - | query, display=20, page=1, sort, reg_dt, gana, dic_knd_cd, type=JSON |
| `lstrm_service` | - | query, trm_seqs |

이 11개 도구의 공통 동작 (2026-10-31 라이브 측정):

- **잘못된 인자는 호출 전에 `VALIDATION_ERROR`.** 업스트림은 존재하지 않는 날짜(`20261301`), 알 수 없는 코드(`knd=99`, `dicKndCd=999999`), 필수 날짜 누락을 조용히 0건으로 응답합니다. 0건이 "변경 없음"으로 읽히지 않도록 날짜는 달력상 실제 날짜인지, 코드는 허용 목록인지 확인하고, `lsJoHstInf_search`/`lsHstInf_search`는 날짜 없이 호출할 수 없습니다.
- **법령명은 정확히 일치해야 합니다(이슈 #78).** `law_as_of`, `law_amendment_summary`, `chain_amendment_track`, `simplify_article`, `chain_law_system`은 법령명(공백··/ㆍ·「」·따옴표 무시)이 법령명한글과 같은 법령만 고릅니다. 이름 검색 첫 쪽(100행, 연혁 포함)에 없으면 현행만 다시 검색(`nw=3`)합니다. 약칭(법령약칭명·등록 약칭)은 안내와 함께 허용합니다. 그 밖에는 포함 일치로 다른 법령을 고르지 않고 `VALIDATION_ERROR` + `reason: LAW_NOT_FOUND`(`hints`와 `candidates`에 가장 가까운 법령명·법령ID; 모든 도구 공통)를 돌려줍니다. `law_as_of`의 `name_match: partial`은 더 이상 나오지 않습니다. 해석 방식은 추가 필드 `name_resolved_from`(`official`|`abbreviation`|`alias`|`id`)으로 알 수 있습니다(`law_as_of`, `law_amendment_summary`, `chain_amendment_track`, `simplify_article`). 법령약칭명(lsAbrv·`target=law` 조회, 서버가 배운 약칭 포함)으로 맞춘 이름은 언제나 `abbreviation`이고, `alias`는 고정 시드 약칭표(근기법 등)에서만 나옵니다. 같은 이름이면 서버 상태와 관계없이 같은 값입니다(이슈 #86). `LAW_NOT_FOUND`의 "그 법령이 맞으면 법령ID X로 호출하세요" 안내는 후보가 표기만 다른 같은 이름(띄어쓰기·따옴표··/ㆍ·가운뎃점 유무)일 때만 붙습니다. "민법 시행령" → 난민법 시행령처럼 이름이 비슷하거나 한쪽이 다른 쪽을 포함하는 후보는 "가장 가까운 후보"와 `candidates`로만 보여 줍니다(이슈 #86).
- **목록은 항상 리스트.** 업스트림은 한 건이면 객체, 없으면 키 생략으로 응답합니다. `ranked_data.<목록키>`(`oldAndNew`, `thdCmp`, `law`, `licbyl`, `lstrm`)는 항상 리스트이고, 0건은 `status: ok` + `warning: "no_results"`입니다. `lsJoHstInf_search`의 `조문정보.jo`도 항상 리스트입니다. 행의 `id`는 `rank`로 바뀝니다.
- **마지막 페이지 너머:** `lsJoHstInf_search`, `lsHstInf_search`, `delHst_search`는 업스트림이 `totalCnt: 0`으로 응답하므로, 실제 전체 건수를 다시 조회해 `warning: "page_out_of_range"`로 알립니다(0건과 구분).
- **존재하지 않는 id**는 `NOT_FOUND`: `oldAndNew_service`, `thdCmp_service`, `lstrm_service`. `oldAndNew_service`는 "ID가 없음"과 "신구법이 없는 개정본"을 업스트림이 구분하지 않습니다.
- `display`는 100으로 제한되고, `SLIM_RESPONSE` 크기 가드가 그대로 적용됩니다.
- 응답의 `*링크` 필드에서 OC는 제거됩니다.
- 숫자 인자(날짜, id, mst, org, nb, anc_no, trm_seqs 등)의 전각 숫자 `０-９`(`２０２５０４０１`)만 ASCII로 바꾼 뒤 검증합니다(`①` 같은 다른 문자는 바꾸지 않고 거부). 코드·열거 인자(`knd`, `search`, `rr_cls_cd`, `sort` 등)는 바꾸지 않고 `VALIDATION_ERROR`입니다.
- `gana`는 로마자 초성 코드(`ga`, `na`, `da`, `ra`, `ma`, `ba`, `sa`, `ah`(ㅇ), `ja`, `cha`, `ka`, `ta`, `pa`, `ha`, `etc`)만 허용하고(업스트림은 다른 값을 무시하고 전체를 반환), `oldAndNew_search`/`thdCmp_search`의 `knd`는 `A0001`(헌법), `A0002`(법률), `A0007`(대통령령), `A0009`(총리령), `A0011`(부령) 형태의 코드(영문 1자 + 숫자 4자리)만 허용합니다. 전체 코드표는 업스트림이 공개하지 않아 형태만 검증하며, 존재하지 않는 코드는 0건이 될 수 있습니다.

도구별 메모:

| 도구 | 메모 |
|---|---|
| `oldAndNew_*` | `query`는 법령명 부분 일치(`민법`은 `난민법`도 반환). 목록 행의 `신구법일련번호` = 본문의 `mst`, `신구법ID` = 법령ID. 본문은 조문 선택 인자가 없지만 작습니다(측정: 민법 10.8KB, 가사소송법 12.2KB, 가족관계법 3.4KB). `versions`에 구·신 개정본의 MST/시행일/공포일을 정리. `id`만 주면 업스트림이 개정본을 고름(관측: 현행). id와 mst가 서로 다른 법령이면 `warning`. **주의(`caution`):** 신구법 대비표는 법제처가 편집한 자료라 실제 법령 조문과 다를 수 있음. 측정: 민법 제379조, mst 284415의 구조문(원본 DRF 응답)이 "연 5분"인데 구 개정본(MST 265307) 조문은 "연 5푼"이고, 구 개정본의 시행일이 `law_as_of`와 다를 수 있음(도구가 만든 차이가 아니라 원본 응답에 있음). 인용 전에 `eflaw_service`/`law_as_of`로 확인. `SLIM_RESPONSE`에서 크기를 넘으면 구조문·신조문 목록을 같은 건수로 잘라 `truncated_notes`에 표시 |
| `thdCmp_*` | 본문 `knd` 필수(1 인용조문, 2 위임조문; 없으면 업스트림이 빈 응답). **`jo` 없이는 매우 큼** (측정, 도구 응답 JSON, knd 1/2): 가사소송법 89/167KB, 가족관계의 등록 등에 관한 법률 204/251KB, 민법 610/592KB; `jo` 지정 시 1~9KB. 업스트림에 조문 인자가 없어 `jo`는 서버가 JSON 본문에서 해당 조문 행만 남깁니다(장·절 제목 행 제외, 한 조문이 여러 행일 수 있음, `selection`에 행 수). 없으면 `ARTICLE_NOT_FOUND`. 시행령·시행규칙 id/mst를 주면 모법을 기준으로 응답하므로 `anchor`/`warning`을 확인. 가사소송법의 `시행령명`처럼 요약 필드가 엉뚱한 값일 수 있어 조문 행을 기준으로 삼을 것. `jo`가 빈 문자열이면 `VALIDATION_ERROR`(전체 반환 아님). 소득세법·법인세법·조세특례제한법처럼 `knd=2`의 법률조문 `조내용`이 조문이 아닌 장·절 제목으로 채워진 법령은 시행령·시행규칙 하위 조문이 붙은 행을 그대로 돌려주되 `selection.own_text_is_heading`과 `warning`으로 표시합니다(제목을 조문 본문으로 인용하지 말고 `knd=1` 또는 `eflaw_service`로 확인). 그런 행이 실제 조문 행과 섞여 있으면 행마다 `own_text_is_heading: true`가 붙고 `selection.heading_rows`가 개수를 셉니다. 장·절 제목 행은 조제목이 없고 조내용이 `제N편/장/절/관`(+ 선택적 `의N`) 뒤에 공백이나 끝이 오는 짧은 제목일 때만 가려냅니다("제3장에 따른 ..." 문장은 제목이 아님). 조제목이 없는 실제 조문(예: "제5조 삭제")은 일치함 |
| `lsJoHstInf_search` | `totalCnt`는 조문이 아닌 법령(개정본) 수. `jo`는 `조문정보`만 거르므로 그 조문이 안 바뀐 개정본도 `조문정보.jo: []`로 나옴(`note`). 한 조문의 전 개정본 이력은 `chain_amendment_track`/`article_amendment_diff`가 쓰는 본문 쪽(`lawService`, ID+JO)이며 공개 도구는 없음. 20개 법령이 한 페이지(최대 약 50KB) |
| `lsHstInf_search` | `regDt`는 법령 변경(등록)일로 공포일·시행일과 다를 수 있음 |
| `delHst_search` | 삭제된 일련번호만 있고 이름·본문은 없음. 필터 없이 약 14,000건. 범위는 `frm_dt`+`to_dt`(문서의 `delDt`는 단일 일자) |
| `lsAbrv_search` | 업스트림은 query·display·page를 무시하고 2,714건 전체(약 2.3MB)를 반환하므로 서버가 필터 없는 목록을 한 번(고정 캐시 키) 가져와 `std_dt`/`end_dt`(등록일, 포함)와 `query`(법령명·약칭, 공백·대소문자 무시)를 직접 적용하고 페이지를 나눕니다. JSON 해석 실패나 빈 목록은 `UPSTREAM_ERROR`이며 캐시하지 않습니다. `totalCnt`와 행 수가 다르면 행은 돌려주되 `warning: upstream_total_mismatch`를 달고 캐시하지 않습니다. `rank`는 문자열, 마지막 페이지 너머는 `warning: "page_out_of_range"`, `request_id`는 호출마다 새로 만듭니다. 현행·연혁·시행예정 개정본이 모두 나와 법령ID가 중복될 수 있고 약칭이 비어 있는 법령도 있음. `type` 인자 없음 |
| `licbyl_search` | 별표/서식의 **링크와 메타데이터만** 반환하며 내용은 가져오지 않음. `별표서식파일링크`(HWP 등), `별표서식PDF파일링크`, `별표법령상세링크`는 `https://www.law.go.kr` 기준 상대 링크. `search`(1 별표명, 2 법령명, 3 본문)·`knd`(1~5)·`mul_org`(OR/AND)·`gana` 검증. 0건이면 현재 `search` 범위를 알리고 다른 범위를 안내 |
| `lstrm_*` | **사전(정의)** 용. `lstrm_ai_search`는 연관 용어·조문 링크용(정의 없음). 목록 행의 `법령용어ID`를 `trm_seqs`로 넘기는 것이 안전합니다(쉼표 목록 가능). 공백·슬래시·괄호가 있는 이름(`재산분할청구/재산분할청구권`, `양육비 채무자`)은 `query`로 `NOT_FOUND`가 되지만 `trm_seqs`로는 조회됩니다(라이브 확인). `query`는 정확한 표제어여야 하며(`선`은 `선의`를 찾지 못함) 여러 사전(법령용어사전, 법령정의사전, 법령한영사전, 생활용어사전, 알법정비사전)의 항목을 `entries[]`로 반환. 업스트림 JSON은 항목을 병렬 배열로 합치고 `출처`/`용례`가 어느 항목 것인지 알 수 없게 만들어서 서버가 XML을 읽어 항목별로 구조화합니다(`type` 인자 없음). `definition`의 `&middot;` 같은 엔티티는 풀어서 반환하고 HTML 태그 조각(`<a>`, `<img>`)은 남아 있을 수 있음. `&reg`처럼 `;`가 없는 엔티티는 풀지 않음. 항목에 `출처`가 여러 개면 줄바꿈으로 이어서 모두 유지 |

### 분석 도구 (Analysis)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `article_citation` | mst, law_name, article | article_branch=0 |
| `check_precedent_odds` | query | display=20, top_n=5, type=JSON |
| `legal_resolver` | situation | display=5, type=JSON |
| `simplify_article` | law_name, article | article_branch=0, type=JSON |
| `law_amendment_summary` | law_name | date_from=20100101, date_to, type=JSON, date_basis=announced |
| `article_amendment_diff` | article + 양쪽마다 MST 또는 기준일(mst_old 또는 as_of_old, mst_new 또는 as_of_new; 기준일이면 law_name) | article_branch=0, type=JSON, law_name, as_of_old, as_of_new |
| `law_info` | law_name 또는 id 또는 mst | reason_offset=0, reason_max_chars=3000 |
| `law_hierarchy` | law_name 또는 law_id 또는 mst | max_items=30 |
| `upcoming_changes` | 공포됐으나 아직 시행되지 않은 개정(`시행일자` > 오늘(Asia/Seoul), 시행일 빠른 순), **개정본(MST)당 한 항목**. `law_amendment_summary`와 같은 이력 조회(eflaw, 법령ID 필터, nw=1,2,3)에서 고른다. 항목: `mst`, `effective_dates`(오늘 이후 시행일자 전부; 단계 시행이면 여러 개), `effective_date`(가장 빠른 것), `date`(공포일), `announcement_no`, `type`, `days_until_effective`. 이미 현행인 MST에 이후 단계가 남았으면 `partially_in_force: true`와 `already_effective_dates`. `total_upcoming`은 개정본 수. `article`을 주면 각 개정본을 **공포일자·공포번호 기준 바로 앞 개정본**과 `article_amendment_diff` 로직으로 비교해 `article_diff {has_changes, summary, changes(최대 20줄, 줄당 400자), old_text/new_text(버전당 2500자, 전체 12000자; `*_chars`는 원래 길이, `truncated`/`note`)}`를 붙인다. 최대 3개 개정본만 비교하고 나머지는 `note`. 공포일·번호가 같거나 시행일 순서가 공포 순서와 어긋나면 `article_diff.skipped`(`ambiguous_promulgation_order`/`inconsistent_order`). 이름이 정확히(또는 약칭으로) 일치하지 않으면 다른 법령 대신 `VALIDATION_ERROR` + `reason: LAW_NOT_FOUND`(약칭이면 `warnings: resolved_name_differs`). 한계: 법령 단위 시행일자만 쓴다. 부칙이 조문별 시행일을 따로 정한 경우는 계산하지 않으니 `law_as_of(article=...)`로 확인한다. 아직 공포되지 않은 개정안은 업스트림에 없다. 없으면 `warning: no_upcoming`. 업스트림 호출 최대 11회(이름 검색 1~2 + 이력 3쪽 + 비교 6) |
| `article_penalties` | law_name 또는 law_id, article("제23조제1항"처럼 항까지 가능, #139) | article_branch=0, source_lines=direct, as_of |
| `annex_as_of` | law_name(법령명 또는 법령ID), annex_no | as_of=오늘, annex_branch=0, view=auto, article, offset=0 |

### 체인 · 운영 (Chains, ops)

| Tool | 필수 인자 | 선택 인자 (기본값) |
|---|---|---|
| `chain_full_research` | query | display=5, type=JSON |
| `chain_amendment_track` | law_name | article=0, date_from=20200101, date_to, article_branch=0, type=JSON |
| `chain_dispute_prep` | query | display=5, type=JSON |
| `chain_law_system` | law_name | type=JSON |
| `cache_stats` | - | - |

프롬프트(`get-law-article`, `get-article-with-citations`의 `article_number`는 int 또는 `"35의5"` 같은 jo 형식 문자열): `search-korean-law`, `get-law-article`, `get-article-with-citations`, `analyze-law-citations`, `search-admin-rules`, `tool-selection-guide`, `analyze-legal-situation`, `explain-legal-document`, `check-legal-precedent`.

리소스: `lexlink://laws/frequently-used`(정적), `lexlink://law/{name}`(템플릿; 예: `lexlink://law/자통법`).

### 업스트림 API와의 대응

| 구분 | 도구 수 | 비고 |
|---|---|---|
| 업스트림 API를 그대로 감싼 도구 | 54 | 신규 11개(`oldAndNew_*`, `thdCmp_*`, `lsJoHstInf_search`, `lsHstInf_search`, `delHst_search`, `lsAbrv_search`, `licbyl_search`, `lstrm_*`) 포함. `committee_*`(위원회 12개), `cgm_expc_*`(부처 39개), `special_decc_*`(심판원 4개)는 인자로 대상을 고르는 도구 |
| LexLink 파생 도구 | 20 | `citation_verdicts`(앱 내부 호출 전용), `prec_status`, `law_constitutional_check`, `law_as_of`, `annex_as_of`, `article_citation`, `check_precedent_odds`, `legal_resolver`, `simplify_article`, `law_amendment_summary`, `article_amendment_diff`, `law_info`, `upcoming_changes`, `law_hierarchy`, `article_penalties`, `chain_*` 4개, `cache_stats` |

업스트림 카탈로그 195종 중 이 도구들이 다루지 않는 API는 각 절에 `NOT IMPLEMENTED`로 표시했습니다.

> 모든 업스트림 target 이름·엔드포인트는 2026-10-25 점검에서 직접 호출로 재검증했습니다(점검 기록: [archive/AUDIT_CHECKLIST_2026-10-25.md](archive/AUDIT_CHECKLIST_2026-10-25.md)). 미구현 API 중 JSON 동작을 확인한 목록은 Appendix D를 보세요.

---

## Response Format Support

- JSON이 기본값입니다(`type="JSON"`, v2.0.0부터).
- `type="XML"`, `type="HTML"`도 선택할 수 있습니다(HTML은 일부 엔드포인트만).
- 캐시 키에 응답 형식이 포함됩니다.

---

## 공통 규칙

- **`statement` (Unreleased, #71):** 핵심 도구 25개의 MCP 성공 응답은 최상위 첫 키로 한국어 한 줄 `statement`를 가진다. 대상은 검색 11개(`law_search`, `eflaw_search`, `prec_search`, `detc_search`, `expc_search`, `decc_search`, `admrul_search`, `cgm_expc_search`, `ordin_search`, `aiSearch`, `lstrm_ai_search`), 본문 11개(`law_service`, `eflaw_service`, `law_josub`, `eflaw_josub`, `prec_service`, `detc_service`, `expc_service`, `decc_service`, `admrul_service`, `cgm_expc_service`, `ordin_service`), 그리고 `article_citation`, `law_amendment_summary`, `article_amendment_diff`다.
  - 검색: `<대상> 검색 "<검색어>"[, <검색 범위>]: 총 N건 중 M건(P쪽). 첫 행: …`. 검색어는 60자까지만 옮긴다. 법령 검색은 `이름이 정확히 일치하는 행: …`(현행, 시행예정, 연혁 순으로 고름) 또는 `이 쪽에 이름이 정확히 일치하는 법령 없음`을 적는다. 전체 0건은 `결과 0건.`, 마지막 쪽을 넘은 page는 `총 N건, P쪽에는 행 없음(마지막 쪽 초과).`이다. `case_type`을 준 `prec_search`는 `사건종류 X 필터: 업스트림 P번째 100행 묶음 중 M건 일치(필터 전 업스트림 총 N건)`이다.
  - 본문: 문서 표시와 본문 양(`전체`, `전체(N자, 한 쪽)`, `N자 제외(sections=summary, 인용 불가)`, `N자 중 일부 쪽(다음 offset=K)`, `N자 중 마지막 쪽`, `N자 중 일부만(truncated…)`, `목차만(조문 N개…)`, `empty_body`). `law_service`·`law_josub`의 날짜는 `기본정보 시행일자`로 표시한다(현재 시행일과 다를 수 있음; 날짜 기준 본문은 `law_as_of`).
  - `SLIM_RESPONSE`: 크기 제한은 statement를 뺀 응답에 먼저 적용되므로 나머지는 statement가 없던 때와 같다. statement는 그 뒤 앞에 붙이고, 20KB를 넘기면 줄이거나 뺀다. 크기 제한이 본문을 잘랐으면 `판례내용 N자 중 M자만 남음(SLIM_RESPONSE 크기 한도로 잘림…)`처럼 남은 양을 적는다(기본 brief이면 `판례내용 34,834자 중 brief 5,252자, 그중 3,546자만 남음…`). 쪽 나눔 응답에서 크기 제한이 `next_offset`이 세는 것(조문단위·`lexlink_toc` 항목, 쪽 본문의 글자)을 잘랐으면 `주의: next_offset은 잘린 부분을 건너뜀 — max_chars를 줄여 다시 호출`을 붙인다. 쪽 나누기는 이런 자름이 없도록 쪽을 줄이므로(#84) 보통은 붙지 않는다. 쪽의 조문 하나가 한도보다 커서 잘렸으면(`조문단위 안 조문내용 N자 중 M자만 남음`) 대신 `주의: 이 조문은 SLIM 크기 한도보다 커서 전부 받을 수 없음(next_offset은 잘린 부분을 건너뜀) — <안내>`를 붙인다. 안내는 잘린 가장 깊은 항·호·목보다 한 단계 아래의 josub 인자다(`jo와 hang을 주어 항 단위로 조회(한 항도 크면 ho까지)`, `jo, hang, ho를 주어 호 단위로 조회`, 번호 있는 항이 없으면 hang 없이 `jo와 ho`, 조문 글자만 잘렸으면 `SLIM_RESPONSE 없이 조회`). 도구 자체의 statement(#64 조문 응답)가 있으면 그 뒤에 경고를 붙이고, 크기 제한이 조문을 잘랐으면 `항 N개, 호 M개…`를 `항·호 수 생략(SLIM_RESPONSE 크기 한도로 조문이 잘림, truncated_fields 참조)`으로 바꾸고 `. 전부 받으려면 <안내>`를 붙인다(쪽이 아닌 `jo` 호출도, 한도 안에 들 때만. 한도에 가까우면 경고를 남기는 짧은 형태를 먼저 시도). 다음 쪽이 있는 brief+`jo` 쪽의 statement에는 `; 목차 N개 중 a~b번째만(다음 offset=…)`을 붙인다. 다음 쪽이 있는 목차 쪽은 `목차만(조문 N개 중 a~b번째, 다음 offset=…; 조문 본문 …자 제외)`로 적는다(`sections`를 뺀 자동 목차는 `다음 sections="brief", offset=…`, #119). 줄일 때는 괄호 밖의 문장·구절 경계에서 자르고 `[SLIM_RESPONSE로 잘림]`과 그 경고를 남기며, 그래도 자리가 없으면 **statement가 없을 수 있다**.
  - 기존 키는 이름·값·형태·순서가 그대로이고 `statement`만 앞에 더한다. 이미 `statement`가 있는 응답(`law_as_of`, `prec_status`, `law_constitutional_check`, `jo`를 준 조문 응답 #64), 오류, HTML, 해석할 수 없는 본문에는 붙이지 않는다. 응답 내용만 요약하며 법적 판단이 아니다. 코드: `src/lexlink/statements.py`.
- 모든 엔드포인트는 **HTTP GET**
- request parameters의 OC parameter는 test 시 **your_oc**로 사용할 것
- **Response format:** Use `type=JSON` (default) - JSON is the default format as of v2.0.0; XML and HTML also supported
- **Base URL:** `http://www.law.go.kr/DRF/`
- **List APIs:** `lawSearch.do?target=<target>`
- **Content APIs:** `lawService.do?target=<target>`

---

## 도구 정책 메타데이터

모든 `tools/call` 결과(오류 결과 포함)의 `_meta["lexlink/upstream_calls"]`는 그 호출이 law.go.kr로 보낸 HTTP 요청 수(정수, 캐시 적중이면 0)입니다. `content`/`structuredContent`는 바뀌지 않습니다.

모든 도구는 `tools/list` 항목의 `_meta["lexlink/policy"]`에 정책(계약 v1)을 싣습니다. 클라이언트가 노출할 도구를 고르는 데 쓰라고 있는 값이며 도구 동작·입력 스키마·annotations는 바꾸지 않습니다. 표는 `src/lexlink/tool_policy.py`의 `TOOL_POLICIES` 한 곳에 있고, 서버에서 바로 읽을 수 있습니다:

```python
import asyncio
from lexlink.server import create_server
for t in asyncio.run(create_server().list_tools()):
    print(t.name, t.meta["lexlink/policy"])
```

| 필드 | 값 | 뜻 |
|---|---|---|
| `version` | `1` | 계약 버전 |
| `category` | `law`, `law_history`, `law_compare`, `admin_rule`, `ordinance`, `treaty`, `precedent`, `constitutional`, `interpretation`, `admin_appeal`, `committee`, `knowledge`, `chain`, `assist`, `meta` | 도구 분류 |
| `evidence` | `primary` / `derived` / `heuristic` / `none` | `primary`: 응답의 법령·결정 본문 필드(조문 본문, 판시사항, 법령명, ID, 날짜 등)가 업스트림 표현을 담는다. primary 텍스트에서 LexLink는 공백 정리와 조·항·호·목 연결(`article_unit_text`)만 할 수 있고 글자는 바꾸지 않는다. 정렬·필터·재페이지, 별도 필드에 담긴 LexLink 계산값(`in_force`, 플래그, diff)은 여전히 `primary`. `derived`: 원문 표현 자체를 편집·재구성해 글자가 원문과 다를 수 있다(`oldAndNew_service`). `heuristic`: 추정·통계·요약(`check_precedent_odds`, `simplify_article`). `none`: 법률 내용 없음(`cache_stats`) |
| `size` | `normal` / `large` | `large`: 대표 측정 크기가 약 100KB 이상이고 제공되는 제어(`jo`, `sections`, `display`, `id` 등)로도 그 아래로 줄일 수 없음 |
| `upstream_calls` | 정수 | 통상적인 법령·질의 1건에서 도구 1회 호출당 law.go.kr 요청 수의 통상 최대(캐시 없음). 안티봇 리다이렉트 홉은 세지 않고, 대형 법령의 이력 페이지 추가 등 더 큰 상한은 `notes`에 적는다 |
| `may_expose_credential` | bool | OC 등 자격 증명이 클라이언트 리댁션 후에도 응답에 있을 수 있으면 true |
| `notes` | 문자열(선택) | 짧은 주의 |

분류 규칙: `*_search`/목록 도구도 업스트림 필드를 그대로 돌려주면 `primary`입니다(원문을 고쳐 쓰는 `elaw_search`(강조 마크업 제거)와 HTML을 표로 재구성하는 `drlaw_search`만 `derived`). `article_citation`(HTML 스크래핑)과 `thdCmp_service`(`eflaw_service`와 개정 표기·따옴표 문자가 다름: 14개 조문 중 8개)도 `derived`입니다. `jo`/`sections`를 안 주면 매우 커도 그 제어로 줄어드는 도구(`eflaw_service`, `law_service`, `prec_service`, `thdCmp_service`)는 `normal`이고 `notes`에 측정 범위와 제어를 적습니다. 값은 코드를 읽고 실제 응답을 측정해 정했습니다. 새 도구는 표에 항목이 없으면 서버가 시작되지 않습니다([DEVELOPMENT.md](DEVELOPMENT.md#adding-a-tool)).

---

## LexLink 파생 도구

업스트림 API 하나에 대응하지 않고 여러 호출이나 HTML 파싱으로 만든 도구입니다. 동작은 도구 설명과 CHANGELOG(Unreleased 포함)에 근거하며, 오프라인 테스트가 있습니다.

| 도구 | 동작 |
|---|---|
| `law_as_of` | 기준일 D에 시행 중이던 개정본을 골라 조문을 반환 (1.2.3절) |
| `annex_as_of` | 기준일 D에 시행 중이던 버전의 별표 하나(#124). law_as_of와 같은 규칙으로 (MST, 시행일)을 고르고(단계 시행 MST는 그 시행일 본문) 그 본문(eflaw, MST + efYd)의 별표를 준다. 위반행위 \| 근거 \| 차수별 금액 표를 확실하게 읽으면 `rows`([{table, label, violation, basis, amounts{열 제목: 금액}, sub_rows?}], `table`에 단위·열 제목), 아니면 원문 줄 `text.lines`. `view`=auto\|rows\|text, `article`(법 제N조를 가리키는 행만), 응답 약 22,000자 이내이고 `next_offset`으로 이어받는다(rows는 행, text는 줄 번호). `version`, `in_force_period`, `staged`(그 MST의 시행일들, 뒤 시행일인지), `promulgated_not_yet_effective`, `not_yet_effective_today`, `annex`{label, title, annex_effective_date, text_available, pdf_url, file_url}, `source_url`(lsInfoP.do?lsiSeq=MST&efYd=시행일). 텍스트가 없는 별표는 `text_available: false`와 링크만(현행 표로 대신하지 않음), 본문 시행일자가 다르면 `BODY_EFFECTIVE_DATE_MISMATCH` 오류, 번호가 없으면 그 버전의 별표 목록과 `ANNEX_NOT_FOUND`, 첫 버전 전·폐지 후는 `in_force: false`. 굵은 선·섞인 선 표(2020년 이전 별표에 많음)도 읽는다. 판은 늘 법령ID 연혁(최신순, history_floor)에서 고르고 법령명은 법령ID를 찾는 데만 쓴다(이름 입력과 법령ID 입력이 같은 판을 고름). 이름 입력이면 같은 이름의 이전 법령ID를 law_as_of처럼 따라간다(`same_name_predecessor`). statement는 기준일의 법령명과 단계 시행 MST 여부를 밝히고, 고른 판이 단계 시행 MST의 뒤 시행일이고 그보다 나중에 공포된 판이 이미 시행 중이었으면 `announced_later_in_force`와 경고를 준다(낡은 단계 시행본일 수 있음). 삭제된 별표는 `annex.deleted: true`. 업스트림 논리 요청 상한 5(넘으면 `CALL_BUDGET`), 보통 3회, 이전 법령ID를 따라가면 5회. "<등록 약칭> 시행령"(정보통신망법 시행령)은 캐시와 관계없이 같은 판을 고른다(캐시가 비면 5회, #129) |
| `citation_verdicts` | **앱 내부 호출 전용**(이슈 #65, LexAgent와 합의). 모델용 도구가 아니며 정책은 `heuristic`·호출 수 20으로 앱의 모델 노출 조건 밖에 둔다(계약 v1에는 숨김 필드가 없음). 구조화된 인용 키 목록(`citations`, 최대 50건, 넘으면 `VALIDATION_ERROR`)을 받아 인용마다 데이터 판정만 한다(출처·근거 기록은 앱 몫). 법령 `{law_name 또는 law_id, article("839의2"), paragraph?, item?, subitem?, quoted_numbers?, quoted_title?, as_of?, id?}`, 판례 `{case_number("94므1713, 1720" 가능), court?, decision_date?, judgment_type?, id?}`. `text`(선택)를 주면 보수적인 정규식으로 인용을 뽑는다(`「민법」 제839조의2 제3항`, `민법 제840조 제6호`, `대법원 1995. 5. 23. 선고 94므1713 판결`; `같은 법`·`동법` 되짚기와 법령명 없는 조문은 뽑지 않음). 결과 `verdict`: `verified` / `mismatch` / `not_found` / `deleted` / `overruled` / `unconstitutional` / `ambiguous` / `unverifiable`. `reasons`(기계용 코드): `staged`(판정은 바꾸지 않음; `checks.staged.article`이 참이거나, `unresolved_scopes`가 있거나, law_as_of의 `effective_date_diff.changes_on`이 있거나, `law_level`이 참인데 이 조문이 바뀌지 않는다는 증거가 없을 때. #91), `staged_law_level_only`(`law_level`은 참이고, `effective_date_diff`가 이후 시행일을 모두 비교해 변화·오류가 없고(`diff_clear`), 부칙 검사도 완전할 때만: `checks.staged.note` "이 개정에는 시행일이 여럿이나, 이 조문을 기준일 이후의 시행일 본문 전부와 비교한 결과 바뀌지 않았고…", 판정 그대로), `deleted`, `repealed`, `name_partial`, `predecessor`, `number_mismatch`, `number_not_in_unit`, `title_mismatch`, `date_mismatch`, `court_mismatch`, `type_mismatch`, `unit_not_found`, `unit_ambiguous`, `number_unparsed`, `law_name_mismatch`, `type_not_provided`, `budget_exhausted`, `constitutional_penal_retroactive`, `constitutional_nonconformity`, `constitutional_limited`, `article_not_found`, `law_not_found`, `case_not_found`, `case_lookup_incomplete`(#153: nb 목록 일부만 읽고 못 찾음, `unverifiable`·reason `unsupported`(다시 호출해도 같은 결과라 재시도 대상 아님), not_found 아님), `multiple_courts`, `overruled`, `overruling_possible`, `overruling_incomplete`, `overruling_unchecked`, `overruling_generic_declaration`(#146: 읽은 전원합의체 판결이 사건을 지목하지 않은 변경 선언을 둠, `cited_without_change_marker[].generic_change`; 판정 그대로), `unconstitutional`, `constitutional_needs_review`, `constitutional_incomplete`, `constitutional_incomplete_other_titles`(#110: 읽지 못한 헌재 후보가 모두 사건명에 다른 법령만 있거나 법령명이 없는 행; `constitutional_incomplete`와 함께, 판정 그대로), `constitutional_unchecked`, `constitutional_decision_before_amendment`, `constitutional_decision_after_as_of`, `invalid_input`. `unverifiable.reason`: `upstream_error` / `timeout` / `rate_limited`(429) / `not_provided`(미수록·본문 미제공) / `unsupported`(입력 오류, 헌재 사건번호). 업스트림 실패는 `not_found`로 쓰지 않는다. `checks.staged`는 `{article`(부칙이 이 조문의 시행일을 기준일 뒤나 계산할 수 없는 날로 정함), `law_level`(고른 개정본의 시행일이 여럿: `partial_effect.mst_effective_dates`, law_as_of가 조문 적중 때도 켜는 `partial_effect.possible`과 다름), `scan_complete`(관련 부칙을 모두 읽음: 부칙 전문 조회 성공, 적중 상한 5건 미만, 계산할 수 없는 시행일 없음; `as_of.article_scan_complete`로 law_as_of와 같은 기준)`, date_unresolved, mst_effective_dates, later_dates, possible, found, unresolved_scopes_count, effective_date_diff`(law_as_of 필드 그대로, 없으면 null)`, diff_changes_on, diff_clear}`. 인용마다 `checks`(법령·버전·조문·단위·제목·숫자·단계 시행, 판례는 색인·법원·선고일·판결유형·본문), `source_text`(인용한 단위의 본문, 최대 1500자; 판례는 판결요지 또는 판시사항), `source_url`(법령은 law.go.kr 한글주소, 판례는 `precInfoP.do?precSeq=`), 법령은 `constitutional`(`law_constitutional_check` 요약: 위헌·헌법불합치 결정의 선고일이 조문의 마지막 개정 표시 뒤이고 기준일 이전이면 `unconstitutional`), 판례는 `hit {case_number, court, decision_date, judgment_type, precedent_id, case_name}`과 `overruled`(`prec_status` 요약, `overruled_by`·원문 인용)를 둔다. 출력 키는 모두 영문이다. 법령: `law_as_of`로 기준일(인용별 `as_of` > 호출 `as_of` > 오늘)의 버전을 고르고 그 버전 본문에서 항·호·목을 찾는다. 항 없이 준 호가 여러 항에 있으면 `ambiguous`. `quoted_numbers`는 인용한 단위의 본문하고만 비교한다(조문 전체가 아님): `2년`=`이년`, `20분의 1`=`1/20`, `5%`=`100분의 5`, 전각 숫자·쉼표 정리, 개정 표시·날짜·`제N조/항/호` 참조는 숫자로 보지 않는다. 같은 종류(년, 시간 등)의 다른 값만 있으면 `number_mismatch`, 그 숫자가 단위에 없으면 `number_not_in_unit`(`ambiguous`; 숫자 해석기의 한계로 틀렸다고 단정하지 않음), 읽지 못한 숫자("2년 6개월")는 `number_unparsed`(`ambiguous`). 단위는 공통 척도로 비교한다(2년 = 24개월, 1주 = 7일). 옛 법령의 `3월내`·`6월,`처럼 기간을 뜻하는 `N월`은 개월로 읽고(날짜는 제외), `2명의`·`1회의`·`1주의`·`30일부터`도 숫자로 읽는다. `징역 3년`처럼 형벌 낱말은 떼고, `3년 이하의 징역`·`100분의 50 이상`의 한정어(이상·초과·이하·이내·미만)는 남겨 비교한다: 같은 숫자가 다른 한정어로 있으면 `bound_mismatch`(`mismatch`), 한정어 없이 있으면 `bound_not_in_unit`(`ambiguous`). `1년 6개월`은 18개월 한 숫자다. 매년·매월·올해·다음 해 뒤의 달과 `N월 N일`은 기간으로 읽지 않는다. 법령명은 law_as_of가 엄격하게 해석하고(#78: 공식 명칭·법령약칭명·등록 약칭만, 아니면 `LAW_NOT_FOUND` → `law_not_found`), `name_partial`(`ambiguous`)은 law_as_of가 부분 일치를 돌려줄 때를 위한 안전장치로만 남았다. `checks.law.name_resolved_from`에 해석 근거가 있다. 해석되지 않는 이름은 언제나 `not_found` + `law_not_found`(적힌 이름의 법령은 없음)이고, 비슷한 후보가 있으면("개인정보법") `closest_law_candidates`를 "혹시 이 법령인지" 안내로만 붙인다(후보는 검색 행과 고정 시드 약칭표에서만, 캐시 상태와 무관). `law_id`와 다른 `law_name`은 `law_name_mismatch`. 빈 응답·`{}`·잘린 본문은 `unverifiable(upstream_error)`이고, `law_not_found`는 law_as_of 오류의 `reason: "LAW_NOT_FOUND"`일 때만, 조문 `not_found`는 기본정보가 있는 본문일 때만 낸다. `BEFORE_EARLIEST_AVAILABLE_VERSION`은 `unverifiable(not_provided)`. 요청한 헌재·판례 변경 확인이 실패하면 verified 대신 `unverifiable(그 사유)`, `needs_review`·`incomplete_search`·변경 가능성은 `ambiguous`. 위헌 결정은 인용 단위 자체의 더 늦은 개정 표시로만 제외하고 조문의 다른 곳만 개정됐으면 `ambiguous`; 기준일 뒤 형벌조항 위헌은 `constitutional_penal_retroactive`(`ambiguous`). 호출당 45초 예산: 이 호출의 모든 law.go.kr 요청(law_as_of·헌재·prec_status 포함)은 남은 예산을 넘지 못하도록 본문 수신까지 포함한 총 시간으로 끊긴다. 1단계에서 판례 색인을 먼저, 이어 법령 핵심 조회를 하고, 2단계에서 헌재·판례 변경 확인을 하므로 느린 조문 하나가 나머지를 굶기지 않는다. 예산을 넘으면 남은 인용·확인은 `unverifiable(timeout)` + `budget_exhausted`(사유와 최상위 표시; 예산 안의 느린 업스트림은 `budget_exhausted` 없이 `timeout`). 모든 도구의 요청은 클라이언트 타임아웃(`LEXLINK_TIMEOUT`, 기본 60초)을 총 시간 상한으로 갖는다(작업 스레드, 멈춘 본문도 끊음). 권장 배치는 호출당 약 25건이다. 재시도: `timeout`·`rate_limited`(잠시 뒤)·`upstream_error`·`budget_exhausted`인 인용만 모아 다시 호출하면 되고 캐시된 조회는 비용이 없다. `not_provided`·`unsupported`는 다시 해도 같다. 최악의 경우는 예산 45초 + 진행 중 응답의 해석 시간(통상 1초 이내)이다. 헌재 확인은 이 도구 안에서 `max_scan` 12(상한)로 읽는다. 전원합의체 판결을 `판결`로만 인용하면 판정은 그대로 두고 `en_banc_not_stated`를 붙인다. `(구) 민법`·`舊 민법`·`구 민법`은 문장 추출에서 건너뛴다. 판례: `nb` 색인 조회(두 자리·네 자리 연도, `서울중앙지방법원-2020-가합-1757` 형식 행 포함) → 인용의 법원·선고일·판결유형(판결/결정/명령 정확히, 전원합의체는 전원합의체와만) 대조 → 본문 1회 → 대법원이면 `prec_status`(그 밖은 `not_applicable`). 같은 사건번호가 여러 법원에 있고 법원을 안 주면 `ambiguous`. 비용: 같은 법령·조문·사건은 호출 안에서 한 번만 조회하고 캐시를 쓴다. 429를 받으면 남은 인용은 조회하지 않고 `unverifiable(rate_limited)`이며, 429·타임아웃은 인용별 `unverifiable`일 뿐 호출 전체를 실패시키지 않는다(`status: ok`). 배치 전체가 `tools/call` 한 번이므로 게이트웨이는 한 번으로 센다(업스트림 호출 수는 배치 합계). 실측(2026-12-13, 캐시 없음): 인용 1건 법령 4~15회(헌재 단서 포함), 판례 1~4회, 16건 일괄 65회(`check_constitutional=false`, `check_overruling=false`면 28회), 같은 호출 반복 0회. 응답 본문 `upstream_calls`와 `_meta["lexlink/upstream_calls"]`에 호출 수가 있다. 아래 법률 예시는 초안(변호사 검토 전)이다: 민법 제839조의2 제3항 `3년` → `mismatch`(본문 2년), 민법 제1112조 제4호 → `deleted`(2024-09-20), 94므1713 → `overruled`(2013므2250), 근로기준법 제53조 기준일 2018-08-01 → `staged`, 형법 제241조 기준일 2015-03-01 → `unconstitutional`(2009헌바17) |
| `prec_status` | 판례 변경(overruling) 확인. 업스트림에 판례 인용·변경 API가 없어, 사건번호를 본문 검색(`prec_search query="사건번호" search=2`, 따옴표 구문 검색)해 **이후의 대법원 전원합의체 판결**만 후보로 삼고(판례 변경은 전원합의체만 가능, 방향이 중요: 옛 판결은 자신을 변경한 판결을 인용하지 않음) 각 후보를 `prec_service`로 읽어 ① `참조판례`의 `대법원 … 선고 94므1713, 1720 판결(공1995하, 2265)(변경)` 표지(`explicit_marker`, high) ② 사건번호를 지목하고 같은 문장에서 변경/폐기하는 문장(`explicit_sentence`, medium; "…변경한다", "…변경하기로 한다", 옛 판결의 "…폐기하는 바이다"·"하는바이다"·"하는 바입니다"·"하기로 하는 바이다"·"폐기키로 한다"(문장 끝일 때만, #151). "…바이다라고 판시", "바이고", 연결형 "…하는바,"는 증거가 아님)을 근거로 반환한다(출처 판결 + 원문 그대로의 인용). 사건번호는 지목하지 않고 일반적인 "견해에 배치되는 범위 내에서 변경한다" 문장만 있으면 `leads`(`possible_overruling_needs_review`)이며 확정이 아니다. 다수의견 문장이 이 사건번호를 적고 그 뒤에 변경·폐기 선언 동사가 있는데 위 규칙으로 근거를 읽지 못하면(목록 사이에 판시 설명이 끼어 있는 "…A 판결 및 … 등과 … 취지의 B 판결 등은 본 판결로서 모두 폐기하는 바이다" 등) 그 판결도 `leads`(`wording: unparsed_change_declaration`, `cited_as`에 동사가 든 문장과 `verb_text`)다(#151 안전장치). 지지 인용(`… 등 참조`), 유지·구별("그대로 유지하되", "적절한 선례가 될 수 없고"), 꾸밈("A 판결을 인용한 판례들은"), 전언("폐기하여야 한다는 것이나"), 부정형은 제외한다. 다만 "변경/폐기 + 하기로/한다/하고/하며"로 증거가 되던 문장을 이 제외 규칙이 막으면 아무것도 남기지 않는 대신 이 `leads`로 남긴다. 결과(`overruling_status`)는 `overruled_found` / `possible_overruling_needs_review` / `case_not_found`(사건번호가 판례 색인에 없음: 결합사건의 뒤 번호 `94므1720`, 존재하지 않는 번호, `2013므3963` 같은 색인 공백 — 아무것도 말할 수 없으며 첫 번호로 다시 조회. nb 목록을 일부만 읽고 못 찾았으면 `target.lookup_complete: false`, `searched_scope.target_lookup.complete: false`이고 statement가 확인한 범위를, `next_step`이 이어 읽을 `prec_search(nb, display=100, sort="dasc", page)`를 적음, #153) / `incomplete_search`(인용 판결 목록이 잘렸거나, `max_scan`을 넘어 읽지 못한 후보 전원합의체, 본문이 제공되지 않거나 200이지만 해석 못한 후보가 있음: 후보 사건번호를 `statement`와 `searched_scope`에 적음) / `no_overruling_found_in_searched_set`이다. 마지막 값은 목록이 완전하고 후보를 모두 읽었으며 변경 표시가 0건일 때만 나오고, 결과는 `searched_scope`(검색 행 수, 읽은/못 읽은 후보, 읽지 않은 비전원합의체 인용 판결 수)에 한정된다. 이때 `statement`는 읽은 판결 수, 이 판례를 지목한 변경 표시 0건, 변경 표시 없이 인용한 판결 수(`cited_without_change_marker`), 본문에서 인용을 확인하지 못한 판결 수, 확인 범위(따로 확인할 것)를 적는다. "확인 필요"는 읽은 판결이 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둘 때(`cited_without_change_marker[].generic_change`: `{field, quote}` 객체 또는 null; 다수의견이 이 판례를 단순 지지 인용하면 `generic_change_cited_as_support: true`이고 문구가 약하다, 판정은 그대로)와 `dataset_check`가 dataset_only·dataset_needs_check·conflict_in_dataset일 때만 붙인다(#146). `leads`(`unparsed_change_declaration`, 출처 id가 있는 다른 lead)나 dataset_only·dataset_needs_check 문장 끝에는 확정할 호출을 적은 문장이 붙고, 같은 호출이 `next_step` `[{tool, args, case_number}]`(최대 3건, 해당 없으면 키 없음; `prec_search` 항목엔 `then`)에 담긴다(#157): 응답에 판례일련번호가 있으면(간선은 사건번호·선고일이 맞는 행, 그런 행으로 id가 하나로 정해지지 않으면 간선의 `overruling.prec_seq`, #159) `prec_service`(확인할 문구가 참조판례·판시사항·판결요지면 `sections="summary"`, 본문이면 `sections="full", max_chars=20000`), 없으면 `prec_search(nb=첫 사건번호)`. 확인할 내용은 변경 선언·간선, 일반·soft lead, 수동 판단 간선마다 다르게 적는다. `live_only`·`conflict_in_dataset`에는 호출을 적지 않는다. 확인 필요는 그대로다. 이미 읽은 판결의 변경 선언 문장은 `declaration_quote {text, truncated, source_id, field, case_number_in_sentence, target_confirmed}`로 붙는다(#160; `possible_overruling_needs_review`의 `leads[]` 항목, 그리고 데이터셋 간선은 이 호출에서 읽은 판결을 여는 `prec_service(id=…)` `next_step[]` 항목에만; 추가 호출 없음). `text`는 판시사항·판결요지·판례내용의 다수의견 문장 그대로(600자, 넘으면 동사 중심으로 잘라 `truncated: true`), 문장은 "다."·")."·"。"와 괄호 제목에서 끊는다. `target_confirmed`는 그 문장 안에서 이 판례의 사건번호 토큰(키 정확히 일치, 연도 정규화, 결합사건 모든 번호) 뒤에 문장 끝 선언형 동사(변경·폐기 + 한다·하기로 한다·하는 바이다·키로 한다·하기로 하는 바이다, 뒤는 문장 끝뿐; 규칙 개정 5부터 "함이 상당하다"·"되어야 한다"는 확인하지 않고, "[n]" 바로 뒤 문장도 확인하지 않으며, `case_number_in_sentence`는 잘리기 전 문장 전체에서 읽음)가 있고, 번호 앞은 접속어·"종전의/위"·인용 머리만, 번호와 동사 사이는 인용 꼬리·목록 맺음말·조사·"이 판결의 견해에 배치되는 범위 내에서"만 있으며(작은 문법), 문장이 필드 첫머리·"다."·【…】·[다수의견] 뒤에서 시작하고, 토큰 앞에 다른 화자(원심·상고이유·소수의견·당사자)가 없을 때만 참이다(설명으로 시작하는 실제 선언도 거짓). 이웃 문장·참조판례·"등" 함축·별개·반대의견(제목 없는 "X는 다음과 같은 반대의견"·"반대의견을 밝힌다" 구간 포함, 정확한 [다수의견] 괄호까지)·잘린 문장·판단할 수 없는 경우는 거짓이다. 앞의 lead 3건에만 붙고, id로 읽은 본문의 사건번호가 맞지 않으면 붙지 않는다. `case_number_in_sentence`(규칙 개정 4)는 인용한 글에 이 판례의 사건번호 토큰(같은 키 함수)이 통째로 있는지라는 사실일 뿐이고(부정·근거·유지 문장에서도 참일 수 있음), `target_confirmed`는 위 엄격한 규칙이며 `case_number_in_sentence`가 거짓이면 늘 거짓이다. 실제 선언은 대개 `case_number_in_sentence: true, target_confirmed: false`다. 사전 점검 갈래: (ㄱ) 확인됨, (ㄴ) 번호 있음·확인 안 됨, (ㄹ) 번호 없음, (ㄷ) 인용 없음. 인용이 붙으면 statement에 가장 강한 인용 하나(인용한 판결이 여럿이면 "X 판결(인용한 판결 N건 중)")에 대해 한 문장이 붙는다: 확인됨 "이번 조회에서 읽은 X 판결에 이 사건번호를 변경·폐기 대상으로 적은 문장(…)이 있으나, 이 문장만으로 변경을 확정하지 않습니다(확인 필요).", 번호 있음 "…이 사건번호와 '변경·폐기' 낱말이 함께 나오는 문장(…)이 있습니다. 부정·조건·근거 인용일 수도 있어 이 판례를 변경한다는 뜻인지는 판단하지 않았습니다(확인 필요).", 번호 없음 "이번 조회에서 읽은 X 판결의 변경·폐기 문장(…)에는 이 사건번호가 적혀 있지 않습니다(확인 필요).". `overruled_found`와 깨끗한 `no_overruling_found_in_searched_set` 응답은 바뀌지 않는다. 증거가 있으면 `incomplete_search`여도 `overruled_found`가 우선하되 부분 확인임을 `statement`에 적는다. 입력은 `94므1713`, `1994므1713`, `대법원 1995. 5. 23. 선고 94므1713 판결`, `94므1713, 1720` 모두 되며(색인과 인용문은 1999년까지 두 자리 연도) 두 연도 표기를 모두 시도한다. `id`는 숫자만 허용(아니면 `VALIDATION_ERROR`). 증거 문장은 다수의견만 인정하고(`[대법관 X의 반대의견]`, `대법관 X의 별개의견`, 보충의견, `대법원판사 X의 소수의견` 구간은 제외), 한 문장에 두 사건이 있으면 변경 서술이 가까운 사건에만 연결한다(`A는 유지하되 B는 변경한다`, 나열 `A, B 판결 등은 변경한다`). `변경함이 상당하다`·`변경하는 것이 타당하다`·`폐기된다`는 180건 전원합의체에서 한 번도 나오지 않아 정밀도를 측정할 수 없으므로 증거가 아니라 `leads`(`wording: soft_change_wording`)로만 낸다. 사건번호 없이 `더 이상 유지하기 어렵다`·`변경한다`만 있어도 `leads`다(2018다248909가 88다카16867을 이렇게만 다룸). 업스트림 호출: 사건번호 확인 1~2(nb는 앞부분 일치라 첫 20건에 정확히 일치하는 행이 없고 목록이 더 있으면 선고일 오름차순 100건씩 최대 2쪽 더, #153; 그래도 없으면 `case_not_found`에 확인한 범위를 적음) + 목록 1~3(+연도 표기가 다르면 1) + 후보 본문 `max_scan`(기본 5, 최대 10). 하급심의 파기, 헌재 결정, 법령 개정은 다루지 않는다 |
| `law_constitutional_check` | 헌법재판소 위헌·헌법불합치 **단서**. `law_as_of`는 시행일 데이터만 보므로 위헌결정으로 효력을 잃은 조문(형법 제241조 2015-02-26)을 감지하지 못한다. 법령명을 공식 명칭으로 확인하고(law_as_of와 같은 #78 엄격 해석: 정확한 법령명 → 법령약칭명 → 등록 약칭, 첫 쪽 100행이 가득 차고 정확한 이름이 없으면 현행(nw=3)으로 한 번 더. 약칭 `가족관계등록법`도 됨; 확인 못 하면 `VALIDATION_ERROR` + `reason: "LAW_NOT_FOUND"` + `candidates`이며 깨끗한 결과로 처리하지 않음; 검색 본문을 해석할 수 없으면 업스트림 오류; `민법`과 `민법 시행령`은 구분. 예전 20행 `law_search` 포함 일치는 `상법`을 찾지 못했다), `detc_search query='"법령명 제N조"' search=2`(따옴표 구문, 1쪽 100건, 최신순)에서 후보를 모은다: ① **사건명에 법령명과 해당 조문이 있는** 결정(`관세법 제241조`, `군형법`, `제241조의2`, `민법 시행령`은 제외) ② 사건명에 법령명만 있는 결정(`민법 제1112조 등 위헌제청`이 제1118조를 판단할 수 있음) ③ (#110, 2026-12-15) 사건명에 다른 법령만 있거나 법령명이 없는 결정(2024헌바22는 사건명이 `감염병의 예방 및 관리에 관한 법률 제49조 제1항 제2호 등 위헌소원`이지만 주문 1항이 집시법 제22조 제2항 헌법불합치) 중 ②·③은 **주문이나 심판대상조문에 그 조문이 있는** 것. ①→②→③ 순으로 `max_scan`까지 읽고, ③ 안에서는 사건명으로 순서를 정한다(같은 조문 번호가 있는 사건명(옛 법령명) → `등`이 있거나 조문이 없는 위헌확인·위헌소원 → 다른 법령 조문 하나 → 기소유예처분취소 같은 그 밖의 사건). 목록에는 주문·심판대상조문이 없어 호출 없이 쓸 수 있는 신호는 사건명과 사건번호뿐이다. 사건번호가 `헌사`(가처분 등 신청)·`헌나`(탄핵)·`헌다`(정당해산)·`헌라`(권한쟁의)인 행은 법률 위헌 판단이 없으므로 후보에서 빼고 `searched_scope.excluded_non_statute_cases`에 적는다. 읽지 못한 후보가 하나라도 있으면(어느 단계든) `incomplete_search`이며 `statement`에 후보 수·읽은 수·못 읽은 수를 쓴다. `searched_scope`에 `other_title_rows_from_phrase_search`(③ 수), `other_title_rows_not_scanned`, `incomplete_only_other_titles`(읽지 못한 후보가 모두 ③), `candidates`(①+②+③)를 더한다. ②·③ 후보에 주문 부분과 심판대상조문이 모두 없으면 빼지 않고 `unscannable`(`reason`)로 두어 `incomplete_search`가 된다. 업스트림 호출 상한은 그대로다(법령명 확인 1~3 + 검색 1 + `max_scan`, 정책 통상 10·최대 16). `detc_service`로 `전문`의 `주문`을 읽고 위헌 / 헌법불합치 / 한정위헌 / 한정합헌 / 합헌 / 각하 / 기각으로 분류한다. **`outcome` 값 추가(#107, 2026-12-15):** 한정위헌(주문이 `…로 해석하는 한` · `…에 적용하는 한` · `해석하에` · `범위 내에서` 바로 뒤에 `헌법에 위반된다`, 또는 `…로 해석하는 것은 헌법에 위반된다`)과 한정합헌(같은 한정어 바로 뒤에 `헌법에 위반되지 아니한다`)을 따로 낸다. 이전에는 `…에 적용하는 한 헌법에 위반된다`(집시법 제10조, 2010헌가2·2011헌가29)를 `위헌`으로, 한정합헌을 `합헌`으로 냈다. 한정어와 `헌법에` 사이에는 공백·쉼표·`각`/`모두`만 허용한다(예전에는 80자까지 허용해 인용된 조문 문구 `‘…범위에서’ 부분은 헌법에 위반된다`나 앞 절의 한정어가 뒤 절의 단순위헌을 한정위헌으로 바꿀 수 있었다). `adverse`는 위헌·헌법불합치·한정위헌이며 한정합헌은 adverse가 아니다. 결정마다 `limited_only`(이 조문에 대한 adverse 결과가 모두 한정위헌: 조문 전체가 효력을 잃은 것이 아님)와 `outcome_note`(한정위헌·한정합헌일 때 효과 설명, 그 밖에는 null)를 둔다. `statement`는 adverse 결정이 모두 한정위헌이면 `한정위헌 단서 N건`, 섞여 있으면 `헌법불합치·한정위헌 단서 N건 (한정위헌 2건, 헌법불합치 1건; 예: …)`처럼 종류별 건수를 쓰고 "조문 전체가 효력을 잃은 것이 아닙니다"를 덧붙인다. `citation_verdicts`는 한정위헌에 `constitutional_limited`를 붙인다(판정은 그대로 `unconstitutional`; `한정합헌`이 같이 적힌 결과에는 붙이지 않음). 검증 후속(#107, 2026-12-15): 한정어는 `…해석하는 한도(내)에서`도 포함하고, 한정어와 `헌법에` 사이에 짧은 군말(`이는`, `그러한 해석은`)이나 조문을 다시 쓴 주어(`…한도내에서, 헌법재판소법 제68조 제1항은`, 96헌마172)를 허용한다. `…에 적용하는 것은/것이 헌법에 위반된다`(89헌가97, 92헌가6)도 한정위헌이다. `헌법에 합치되지 아니함을 확인한다`·`헌법에 합치하지 아니한다`는 헌법불합치, `헌법에 위반됨을 확인한다`는 위헌, `헌법에 위반된다고 선언할 수 없다`(위헌 정족수 미달, 90헌바22)는 합헌(`outcome_note`에 정족수 미달 설명)이며 adverse가 아니다. 주문 문장은 따옴표·괄호 안의 `…다.`에서 나누지 않는다. 결과는 **주어 조문**에만 붙인다: 따옴표·괄호 안, 주어 뒤(`제6조는 같은 법 제2조 …`), `제N조 중 …`·`가운데`·`의 ‘…’` 설명 안에서만 언급된 조문(`제52조 중 "… 제50조 …"는 부분`)은 그 결과를 받지 않고 `needs_review`(`needs_review_reason`에 사유)다. 주문이 조문을 언급하지만 결과를 연결하지 못하면(예전에는 조문을 지목하지 않은 `각하`를 그대로 받아 깨끗한 결과가 됨) 역시 `needs_review`다. `statement`: adverse 종류에 한정위헌이 있으면 머리말이 실제 종류(`헌법불합치·한정위헌 단서 3건 (한정위헌 2건, 헌법불합치 1건; 예: …)`)이고, 결과 없음·검색 불완전에서는 `위헌·헌법불합치·한정위헌 결정`이라 쓰며, 조문에 한정합헌 결정이 있으면 `한정합헌 N건(해석 조건부 합헌, outcome_note 참조)`을 덧붙인다. `needs_review` 문장은 사유를 적는다. `citation_verdicts`의 `constitutional.adverse_decisions[]`에 `limited_only`를 더한다. 한정위헌만 있는 인용의 판정 순위는 #65 그대로(`unconstitutional`이 `mismatch`보다 앞섬)이며 `number_mismatch` 등의 사유 코드는 `reasons`에 함께 남는다. 787건 실측 주문(2026-12-15) 비교에서 바뀐 결과는 모두 위 규칙에 따른 것이다. 2차 검증 후속: 한정 문구 안에서 다시 쓴 주어(`…한도내에서, 갑법 제5조는`)는 그 결과의 주어다(예전에는 버려져 `각하`로 깨끗하게 나옴). 한정어 바로 뒤가 `부분`이면 한정어가 아니다(`제3조 중 대통령령으로 정하는 범위에서 부분, 제5조는`). `헌법에 위반되고,`도 결과다. `포함시킨/해석한/적용한 것은 헌법에 위반된다`(95헌마172)는 한정위헌. `…부분 이외에는 헌법에 위반되지 아니한다`(부분합헌, 96헌바22·96헌마61)는 합헌이지만 `needs_review`(`except_part`). `한정위헌`·`한정합헌` 글자는 `…이다`·`…임을`·`…결정` 앞에서만 결과로 읽는다. `(`와 `）`처럼 섞인 괄호도 짝으로 본다(2010헌바307 관광진흥법 제80조). 안쪽 언급은 그 결과가 adverse일 때만 `needs_review`이고 합헌·각하·기각이면 깨끗한 비특정 결과다. `제N조 중 형법 제129조, 제130조에 관한 부분`처럼 `부분`·인용으로 닫히지 않은 설명 안의 쉼표는 주어 목록을 새로 시작하지 않는다. 조문 언급마다 법령을 가린다: 이 법령 이름 / `시행령`·`시행규칙` / `같은 법`·`동법`·`법 제N조`(시행령 바로 뒤면 불확실 → 결과 대신 `needs_review`). 결정마다 `needs_review_code`(`adverse_unattributed` / `inner_reference` / `named_without_outcome` / `except_part` / `outcome_unknown`)를 둔다. 한 결정이 `한정합헌/위헌`이면 한정합헌 설명은 "adverse 아님"이라 쓰지 않는다. adverse 상태의 `statement`에는 검토 필요 결정이 있으면 `검토 필요(needs_review) N건.`을 덧붙인다. `citation_verdicts`: adverse 상태인데 적용되는 adverse 결정이 없으면(예: 기준일 뒤 결정) 기준일 이전(또는 날짜 없는) `needs_review_decisions`가 있을 때 `ambiguous` + `constitutional_needs_review`. 3차 검증 후속: 조문 언급마다 법령을 가리는 표지는 괄호 밖에서만 읽는다(`갑법(… 같은 법 시행령 부칙 제2조에 따라 시행된 것) 제5조`는 갑법 제5조). 주문에 이 법령 이름이 있을 때 다른 법률 이름 뒤의 같은 번호 조문(`2024헌바22`의 집시법 제22조, `2010헌가10`의 사회복지사업법 제56조)은 이 조문의 결과가 아니며, 그 결과가 adverse이면 `needs_review`(`other_law`, 옛 법령명일 수 있음)다. 이 법령 이름이 주문에 없으면(약칭·옛 이름) 법률 이름 뒤 조문은 `instrument_unsure`다. `instrument_unsure`(시행령 뒤 `법/같은 법 제N조`, `부칙 제N조`, 위 경우)는 그 문장의 결과를 그대로 보여 주되 adverse가 아니며 결과가 adverse일 때만 `needs_review`다. `같은 영 제N조`는 시행령 조문이다. 부분합헌의 제외 부분에 언급된 조문도 `except_part`. `헌법에 위반된다고 볼 수 없다`는 합헌(`…포함한 것이 헌법에 위반된다고 볼 수 없다`가 한정위헌으로 읽히지 않음). 다시 쓴 주어는 `…조/항/호/목/부분…은`처럼 조문 지칭으로 끝나야 한다. 법령명의 가운뎃점 `·`/`ㆍ`는 같은 글자로 본다. `needs_review_code`에 `instrument_unsure`·`other_law`를 더한다. (#115) `hedged_holding`: 주문이 `헌법에 위반된다고 할 것이나/이고/인지 …`처럼 `할 것이다`·`할 것이므로`가 아닌 형태(검토, 결과 불명). 주문은 조문 앞 문맥으로 문장 안에서 나눈다(`제1조는 합헌이나 제2조는 위헌`, `제269조 제1항, 제270조 제1항 … 헌법에 합치되지 아니한다`). 조문을 지목하지 못한 위헌·헌법불합치 주문은 `adverse`가 아니라 `needs_review`다. `decision_status`: `adverse_decision_found` / `needs_review` / `incomplete_search`(목록이 잘렸거나 `max_scan`을 넘어 읽지 못했거나 본문이 없는 후보) / `no_adverse_decision_in_searched_set`(완전하게 읽은 경우만). 사건명만으로 찾던 이전 방식은 형법 제270조(2017헌바127, 사건명 `형법 제269조 제1항 등`), 민법 제1118조(2020헌가4, `민법 제1112조 등`), 민법 제815조(2018헌바115, `민법 제809조 제1항 등`), `가족관계등록법`(약칭이라 0건; 2015헌마924)을 모두 놓쳤고, 지금은 이 4개와 형법 제241조, 민법 제847조·제809조·제844조(총 8개)에서 모두 해당 위헌·헌법불합치 결정을 찾는다(재현율 8/8, 읽은 결정 1~8건). 따옴표 구문 목록과 따옴표 없는 목록은 7개 조문에서 사건명 일치가 같아 따옴표 없는 목록은 쓰지 않는다. 확인한 조문: 형법 제241조(2009헌바17 위헌 2015-02-26, 2007헌가17 합헌 2008-10-30, 나머지 각하), 민법 제847조 제1항(95헌가14 헌법불합치 1997-03-27, 2012헌바357 합헌 2015-03-26), 민법 제809조(95헌가6 헌법불합치 1997-07-16, 2018헌바115 합헌 2022-10-27이며 같은 주문의 제815조 제2호는 헌법불합치로 제809조와 구분됨), 민법 제844조(2013헌마623 헌법불합치 2015-04-30), 집회 및 시위에 관한 법률 제10조(2011헌가29 한정위헌 2014-04-24, 2010헌가2 한정위헌 2014-03-27, 2008헌가25 헌법불합치 2009-09-24; 2026-12-15 실측). `in_force`는 바꾸지 않으며 효력 시점(형벌조항 소급효), 헌법불합치의 잠정적용·개선입법 시한, 이후 개정은 계산하지 않는다. 현행 조문은 결정 이후 개정되었을 수 있다(헌법불합치에 따른 개선입법, 위헌 조문의 삭제 등)는 `caveats`에 적고 `law_as_of`/`law_amendment_summary` 확인을 안내한다. 사건명에 법령명이 없는 결정, 구법 명칭으로만 쓰인 결정은 놓칠 수 있고, 결과 없음은 위헌 판단이 없었다는 뜻이 아니다. 업스트림 호출: 법령명 확인 1 + 검색 1 + 결정 본문 `max_scan`(기본 8, 최대 12). #115 귀속 보완(2026-12-15, 합성 주문만 해당, 788건 실측 코퍼스 결과 변화 0건): `을/를/이/가`로 연 설명은 주어 자신의 `부분`(앞이 `의`·`조`·`항`·`호`·`목`이 아닌 것) 뒤 구분자에서만 닫힌다(`갑법 제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분은 …`의 제4조는 안쪽 언급); 질의한 시행령 이름이 주문에 없으면 `같은 영 제N조`는 `instrument_unsure`; `같은 법`·`위 법률` 같은 되짚기는 앞 문장의 법령을 이어 받는다(`1. 을법 제5조 … 2. 같은 법 제6조`는 을법); 따옴표 안의 `부칙 제N조`·다른 법령 이름은 그 따옴표 안에서만 효력이 있다; `심판청구 중 갑법 제5조에 관한 부분`의 `중`은 조문 설명이 아니다; `헌법에 위반된다고 할 것이다`는 위헌(한정어 뒤면 한정위헌); `부분ㆍ제7조`는 새 주어; 한정 문구 안에서 주어를 다시 쓰면(`갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는`) 앞의 다른 조문(제3조)은 안쪽 언급이다. **#138 보고 방식(2026-12-16, 필드는 추가만):** (1) `statement`는 adverse가 아니면 읽은 결정부터 쓴다: `읽은 결정 8건: 합헌 2·기각 1·각하 5, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건.` 다음에 범위를 긍정형으로 쓴다(`후보 41건 중 8건을 읽었습니다(…). 읽지 않은 후보 33건(사건명에 이 조문 3건, 사건명에 이 법률만 1건, 사건명에 다른 법령의 위헌심사 21건, 사건명에 위헌심사 표시 없음 8건).`), 끝은 `incomplete_search입니다. 결과는 읽은 결정에 한합니다(…)` 또는 `검색 범위 밖의 결정은 확인하지 않았습니다.` `판단할 수 없습니다`·`뜻이 아닙니다`는 쓰지 않는다. 검토 필요 결정은 `검토 필요 N`으로 세고 사유를 뒤에 적는다. adverse 상태의 문장은 그대로다. (2) 사건명에 위헌심사 표시(위헌·違憲·헌법소원)가 없는 ③ 행(기소유예처분취소, 재판취소 등)은 비중 낮음: `max_scan` 안에서 그대로 읽지만, 읽지 못했거나 쓸 수 없어도 그것만으로는 `incomplete_search`가 되지 않는다. 사건번호를 `searched_scope.low_weight_unread`에, `unscannable[]`에는 `low_weight: true`를 적는다. `searched_scope.not_scanned_by_title`(`article_in_title`/`law_in_title`/`other_review_title`/`no_review_title`)은 `not_scanned` 건수를 사건명 단계별로 나눈다. `not_scanned`는 그대로 읽지 못한 후보 전부(비중 낮은 행 포함, 행 모양 같음)이고 `unscannable`·`decision_status` 값의 이름과 뜻도 같다. `incomplete_only_other_titles`의 식과 뜻(읽지 못한 후보가 모두 사건명에 이 법령이 없는 행, 목록 잘림 없음)은 같으며, incomplete일 때만 참이므로 이제는 읽지 못한 ③ 행 중 위헌심사 사건명이 하나라도 있을 때만 참이다. `searched_scope.incomplete`는 status를 따른다. (3) 조문이 다른 조항의 `중 … 부분` 설명 안에서만 나오면(2014헌가16의 `특정범죄가중법 제5조의4 제1항 중 형법 제329조에 관한 부분`, 90헌마82의 `국가보안법 제19조 중 제7조 및 제10조의 죄에 관한 구속기간연장부분`) `outcome: "other_provision"`(adverse 아님, 검토 아님), `decided_provision`(그 조항 문구), `decided_provision_outcome`(그 조항의 결과, 예: `위헌`)을 둔다. `outcome`에는 `위헌`을 쓰지 않는다. 다른 조항 머리(`제5조의4 제1항`)가 이 조문과 다르고, `중`/`가운데` 뒤에서 설명의 `부분`으로 닫히며, 그 사이에 결과·주제 표지·을/를/이/가가 없는 모양만 읽는다. 같은 주문에서 이 조문이 주어로도 나오거나, 이 조문 자신의 결과가 있거나(2024헌바22의 집시법 제6조는 그대로 `inner_reference`), 조문을 지목하지 않은 위헌 주문이 있거나, 그 결과가 `hedged_holding`·부분합헌(`…부분 이외에는`)이면 이전 규칙 그대로다. (4) 업스트림 전문에 주문이 없으면 (2017헌바456, 2016헌바361: 전문 길이 0) 판시사항으로 정한다: 모든 질문이 `(소극)`이고 이 조문을 다룬 질문이 `…에 위반되는지 / 침해하는지 여부`이면 헌가·헌바는 `합헌`, 헌마는 `기각`(또는 위 (3)의 `other_provision`)이고 `outcome_source: "판시사항"`(그 밖은 `"주문"`), `outcome_note`가 `주문 미제공`으로 시작한다. `(적극)`이나 결정요지 다수의견(첫 `재판관 …` 의견 앞)의 위헌·헌법불합치 문구가 있으면 `needs_review`(`outcome_unknown`, 사유 `주문 미제공: …`). 모든 질문이 `(소극)`이고 이 조문을 다룬 질문이 없는 ②·③ 행(2016헌마54)은 관련 없음으로 빼고(`dropped_no_article_in_order[].reason`), 그 밖은 `unscannable`(`reason` `주문 미제공(…)`)이다. 응답 전체의 `needs_review`로 만들지 않는다. 한 칸 띄운 `주 문 … 이 유1.` 형식의 전문(2009헌마468)도 주문으로 읽는다. (5) ②·③ 행에서 주문이 다른 조문만 말하고 이 조문 번호가 없으며 심판대상조문이 이 조문을 다른 조항의 본문(제목 괄호 뒤 `①…`, `중`, 인용부호) 안에서만 인용하면 (99헌바112: 새마을금고법 제20조 본문의 `형법 제355조`) 관련 없음으로 뺀다(`reason` `심판대상조문의 다른 조항 본문에서만 인용`). (6) `단서(lead)` 주의는 adverse·needs_review일 때만 첫 caveat이다. 한정합헌 설명은 `합헌(조건부, 한정합헌)`으로 시작하고 `…위헌일 수 있다`를 뺐다(`outcome` 값 `한정합헌`은 그대로). 리뷰 후속: 판시사항은 `…에 위반되는지 / 위배되는지 / 침해하는지 여부(소극)` 형태만 합헌·기각으로 읽고, `합치되는지 / 부합하는지 / 정당화 / 합헌인지 / 위반되지 않는지 여부(소극)`처럼 극성이 다른 질문은 `주문 미제공`이다. 판시사항 어디든 `(적극)`, 결정요지 다수의견(개별 의견 앞; `재판관 전원의 일치된 의견으로`는 다수의견)의 `헌법에 위배된다`·`헌법에 합치하지 아니한다`·`침해한다`·`위헌…결정`은 `needs_review`. 비교 대상으로만 나온 조문(`…와 비교하여`)은 이 조문의 판단이 아니다. (5)의 제외는 주문에 `내지`·`부터 … 까지` 범위, 조문을 지목하지 않은 adverse 주문, 해석하지 못한 위헌 문구가 있으면 하지 않는다. `…등`으로 끝나는 사건명은 비중 낮음이 아니다(2016헌마33 `…취소 등`). `not_scanned`를 줄이지 않는 이유: 앱(PR #314)이 `not_scanned.length + unscannable.length`로 읽지 못한 수를 센다. |
| `law_amendment_summary` | 법령의 개정 이력. `date_from`/`date_to`는 기본으로 공포일 기준, `date_basis="effective"`면 시행일 기준(`date_from` 당시 시행 중이던 개정본 포함). 같은 MST에 그 행보다 늦은 시행일(단계 시행)이 있으면 행에 `mst_later_effective_dates`를 붙인다(#108). 그 MST의 본문(MST로 조회)에는 아직 시행되지 않은 문구가 들어 있을 수 있다 |
| `article_amendment_diff` | 한 조문(항/호/목 포함)을 두 쪽 사이에서 줄 단위로 비교. 각 쪽은 MST(`mst_old`/`mst_new`) 또는 기준일(`as_of_old`/`as_of_new`, `law_name` 필수, 법령명 또는 법령ID)이다(#108). **기준일 쪽**은 `law_as_of`와 같은 규칙으로 그날 시행 중이던 (MST, 시행일)을 고르고(시행일 <= 기준일 중 가장 늦은 것), 조문시행일자 <= 기준일인 문구를 쓴다: 그 MST의 첫 시행일이면 JO 조회(`text_source: eflaw_jo`), 단계 시행 MST의 이후 시행일이거나(연혁을 끝까지 읽지 않아 그 MST의 앞 시행일을 확인할 수 없을 때 포함) JO 조문의 시행일이 기준일보다 늦으면 그 시행일의 본문 전체(`eflaw_whole_body`). JO가 첫 시행일에 조문이 없다고 답하면 그 답을 쓴다. 쪽마다 `as_of`, `mst`, `effective_date`(고른 시행일), `article_effective`, `text_source`. 기준일에 법령 시행 전·폐지 후·조문 없음이면 그 쪽 `text`는 비고 `note`, `side_status`(`before_first_version`/`repealed`/`article_absent`; 폐지 후 쪽은 `mst`가 비어 있음), `statement`는 "법령 시행 전"/"법령 폐지 후"로 쓴다. 미래 기준일은 `warnings`. 변경 판정(`has_changes`)은 공백과 표기(〈〉/<>, 개정 표시 날짜 구분자)를 무시한다(`law_as_of`의 같은 문구 판정과 같음): 그런 줄은 `changes`에 `whitespace_only: true`(공백만 다름) 또는 `format_only: true`(표기만 다름)로 남고 `whitespace_only_changes`/`format_only_changes`에 수를 센다. 기준일 쪽 조문의 조문시행일자가 기준일보다 늦으면(예: eflaw 본문 API 미신청으로 MST 단위 본문만 읽힘) 그 문구를 시행 문구로 내놓지 않고 `reason: IN_FORCE_TEXT_UNAVAILABLE` 오류(미신청이면 `API_NOT_SUBSCRIBED`)를 돌려준다. 기준일 쪽 본문 조회가 실패하면 업스트림 오류 코드(`TIMEOUT`, `UPSTREAM_ERROR` 등)를 그대로 쓴다. 조회 실패 안내(#120): `hints` 첫 줄은 "조회 실패이지 조문 없음이 아닙니다."이고, 재시도 안내는 `TIMEOUT`·`UPSTREAM_ERROR`에만, 신청 안내는 `API_NOT_SUBSCRIBED`와 `may_be_not_subscribed`인 `UPSTREAM_HTML_ERROR`(업스트림 hints와 `may_be_not_subscribed`도 유지)에 붙는다. 그 밖의 코드(`OC_AUTH_FAILED`: 서버 IP 등록·OC 확인)는 업스트림 `hints`와 `oc_source`를 그대로 넘긴다. 미래 기준일과 mixed의 구/신 역전은 `statement`에도 적는다. **MST 쪽**은 MST 단위 본문(target=law)이라 한 MST에 시행일이 다른 조문이 섞이면 시행예정 문구가 올 수 있다: `article_effective`가 오늘(KST)보다 늦으면 그 쪽에 `not_yet_effective: true`, `warnings`와 `statement`에 "신 쪽은 YYYY-MM-DD 시행 기준 본문(오늘 기준 시행 전, 현재 시행 문구와 다를 수 있음)"(문구가 실제로 다른지는 확인하지 않음). `mode`는 `mst`/`as_of`/`mixed`; MST 모드에서 `law_name`은 무시하고 `warnings`에 적으며, mixed에서 구 쪽 시행일이 신 쪽보다 늦으면 `warnings`. 호출: MST 모드 2회, 기준일 모드 2~5회. 법령명 0~2회(법령ID면 0, `target=law` 검색 1회로 법령명·법령약칭명, 없으면 폐지 법령용 eflaw nw=1,2,3 1회), 이력 1쪽 이상(시행일 내림차순 `sort=efdes`, 이른 기준일의 시행 버전을 읽으면 멈춤, 남은 예산 안에서만), 조문 쪽마다 1회(같은 버전이면 1회), JO 조문이 기준일보다 늦으면 +1. 도구 안에서 **논리 요청**(LexLink가 보내는 lawSearch/lawService 요청, 캐시 적중 포함) 5회 상한을 강제하며, 넘을 상황이면 비교 대신 `reason: CALL_BUDGET` 오류를 돌려준다. 클라이언트가 덧붙이는 미신청 확인 요청과 안티봇 리다이렉트 홉은 이 상한 밖이라 실제 HTTP 요청은 6~7회가 될 수 있다(예: 이력이 길어 이른 기준일 버전까지 못 읽음 → 법령ID로 호출하거나 law_as_of로 기준일별 조회). 예: 주택법 제2조 2024-01-01 → 2026-12-15는 MST 246789(시행 2023-06-28) → MST 289171(시행 2026-09-08)이고 MST 289171의 2027-03-09 단계 문구는 쓰지 않는다 |
| `law_info` | 한 개정본의 소관부처, 연락부서·전화, 제개정구분, 공포번호·일자, 시행일자, **제개정이유**. 업스트림(`lawService.do`, target=law)은 `JO` 없이 법령 전체를 요청할 때만 최상위 `제개정이유`를 주므로(민법 약 1.2MB) 법령 전체를 읽고 위 필드만 돌려준다(조문 제외). 이유는 `reason_max_chars`(200~20000, 기본 3000)자씩 `reason_excerpt`로 나오고 `reason_chars`(전체 길이), `reason_truncated`, `reason_next_offset`(다음 `reason_offset`)을 함께 준다. `law_name`/`id`는 현행본, `mst`는 그 개정본(시행예정 포함). 제정·폐지 등 이유가 없으면 `reason_available: false`. `타법개정`·`타법폐지`는 이유가 이 법이 아니라 고친 다른 법률의 것일 수 있다(`reason_note`). 연락부서가 여럿이면 `contact_depts`에 모두, `contact_dept`/`phone`은 첫째. 기존 도구의 응답은 바꾸지 않았다. 업스트림 호출 최대 3회(`law_name`: 이름 검색 1~2 + 본문 1, `id` 2회, `mst` 1회). 이름이 정확히(또는 약칭으로) 일치하는 법령이 없으면 다른 법령 대신 `NOT_FOUND`. `reason_applies_to_this_law`는 타법개정·타법폐지에서 false. 식별자를 여럿 주면 mst > id > law_name 순이고 `conflicting_identifiers` 경고 |
| `article_penalties` | 조문 하나를 위반하면 따르는 제재(#96). 법령 본문(조문·별표)을 한 번 읽어 **같은 법의 벌칙 장**(편·장·절 제목에 "벌칙"; 없으면 제목에 벌칙·과태료·양벌이 든 조문)에서 그 조문을 가리키는 항·호를 찾는다. `penalties[]`: `article`, `article_title`, `paragraph`, `item`, `penalty_kinds`([{kind 징역·금고·벌금·과태료·과료·구류, max_text, max_value, unit}], 조문 문구에서 읽은 값), `is_fine`, `reference`(가리키는 표기. #139부터 목록을 이어 읽어 항·호를 모두 적음: "제60조제1항ㆍ제2항ㆍ제4항ㆍ제5항"), `article_scope`(#139: 괄호 밖 참조가 모두 일부 항·호만 가리킬 때 그 항·호), `clause_text`(원문 그대로), `clause_header`(호 위 항 문구), `joint_liability`(양벌규정 유무·조문·`covers` true/false/null, 형사벌에만). 제14조는 제14조의2와 구별하고, `제A조부터 제B조까지`·`내지` 범위는 사이의 가지조문을 포함하며, 「다른 법」 인용 안의 조문은 뺀다. 과태료 조항이 걸리면 `<법령명> 시행령`을 찾아 제목에 "과태료"가 든 별표의 개별기준 표에서 위반행위에 `법 제N조`가 있는 행을 `fine_schedule[]`({byeolpyo, label, violation, basis, amounts{열 제목: 금액}, sub_rows?, source_lines, source_lines_truncated})로 주고 `fine_schedule_source`에 별표 번호·제목·PDF 링크(`https://www.law.go.kr` 절대 주소)·금액 단위·열 제목·`header_lines`를 준다. `source_lines`는 그 행(하위 행 포함)이 차지하는 별표 원문 줄(상자 그리기 문자 포함, #104)이고 `header_lines`는 표 머리글·열 제목 원문 줄이어서, 금액은 `source_lines` 원문으로 대조할 수 있다. 기본은 조문을 직접 가리키는 행에만 싣고(선택 인자 `source_lines`=`direct`|`all`|`none`, `all`은 준용·설명·제외 행도, `none`은 원문 줄 없음), `matched_in: sub_row` 행은 부모 행 전체 줄을 받는다. 상한은 행마다 40줄·4,000자, 직렬화한 응답 전체 약 20,000자이며 넘으면 줄 단위로 자르고 `source_lines_truncated`(머리글은 `header_lines_truncated`)를 true로 둔다. 표를 확실하게 읽지 못하면 행을 만들지 않고 링크와 "확인 필요" 경고만 준다. `prosecution_conditions[]`(#109, 형량 행과 따로): 반의사불벌·친고(고소)·고발 필요·기타 공소 제한 항. 벌칙 조항과 제목에 고발·고소·공소가 든 조문(같은 본문)에서, 조문을 가리키거나(벌칙과 같은 참조 규칙·역할·`role_confidence`, 일부 항·호만이면 `article_scope`) 직접 벌칙 항·호를 가리키는("제111조의 죄", "제41조제1항, 제2항제1호ㆍ제2호", "제1호부터 제4호까지"처럼 목록을 이어 읽음) 항, "이 장의 죄"(같은 벌칙 장), 조문 없이 법 전체로 정한 고발·고소 조문(`law_wide`, 확신도 낮음). 과태료는 대상이 아니다. 항목: `article`, `paragraph`, `item`, `kind`(반의사불벌|친고|고발필요|other), `applies`, `matched_via`, `reference`, `reference_role`, `applies_to`, `excepted`, `exceptions`([{type full|conditional, reference, text}]: 단서·"제외" 괄호가 같은 조문·벌칙을 가리킴; full이면 `applies` false), `excepted_parts`(단서가 일부 항·호만 제외), `offence_subset`, `via_mutatis_mutandis`(준용에 의한 전속고발: {law, article}), `clause_text`, `proviso`, `condition_in_proviso`, `nested_in_proviso`, `item_proviso`(#112: 벌칙 항 아래 호의 단서 안 조건, 예: 의료법 제88조제1호 단서. 그 호에만 붙고, 그 호가 응답의 벌칙 항·호일 때만 asserted가 될 수 있다), `via_mutatis_mutandis`의 `same_law`(#112: 같은 법의 조건 조문을 준용하는 조문, 예: 형법 제344조·제354조·제361조·제365조①이 제328조를 준용. `matched_via: mutatis_reference`, `condition_text`는 준용되는 조건 원문, 항상 candidate). #112부터 제목과 관계없이 조건 문구(반의사불벌·고소·고발·공소 제한)가 있는 조문도 읽고(형법 제110조 피해자의 의사, 교통사고처리 특례법 제4조①. 공소시효·재소 금지("같은 범죄사실로 다시 공소를 제기할 수 없다") 문구는 제외, 문구로만 찾은 `other`는 응답의 벌칙 항·호나 조회한 벌칙 조문 자체를 가리킬 때만), "…가 고발하는 경우에만 공소를 제기할 수 있다"를 고발필요로, "전항의 형과 같다"를 벌칙 항으로 본다. 전제 요건 후보 사유는 실제 문구를 주어 뒤부터 적는다(예: "전제 요건(그 수표를 회수한 경우)", "전제 요건(피해자의 친족인 경우)"). 참조가 없는 호 단서는 그 호 자체의 조건이다(약사법 제93조제1항제2호의3). 조건 앞 주어·대상("…자는", "…죄는", "… 중"), 「다른 법」, 전호·전항, 두 번째 절("…으나", "그러하지 아니하다"), kind `other`가 있거나 단서가 참조 없이 "그러하지 아니하다"라고 하면 "단서에 대상 한정·예외 문구" candidate다. 미수범 항목은 statement에 "제344조(제329조부터 제332조까지의 미수범에 준용; …)"처럼 범위를 밝힌다. 준용 조건은 미수범 조문에도 닿는다(형법 제342조·제352조, `attempt: true`). 조회한 조문을 가리키는 호 단서는 `statement`에 "제87조의2제2항제2호 중 제12조제3항 위반(반의사불벌)"처럼 쓴다. 벌칙 조문 자체를 조회하면 그 조문의 형벌 항을 대상으로 자기 조건 항도 본다. 예외는 예외의 주어("…를 위반한 경우", "…의 경우", "…는 제외")만 센다. `assertion`: `asserted`는 조문이나 응답의 벌칙 항·호를 전부 가리키고(장·절 문구는 벌칙이 든 바로 그 장·절), 예외가 없거나 모두 full이며 전제 요건(친족·일정한 경우 등)이 없을 때만이다. 나머지(법 전체 문구·`law_wide`, 조건부·일부 예외, `offence_subset`, 준용, 전제 요건, 단서 안의 조건, 벌칙 조문 자체의 의무 조문 한정)는 `candidate`이고 `candidate_reasons`를 준다. `law_wide`는 장·절을 말하지 않는 고발 조항에만 쓰고, "본장"·"이 장"·"제N장"은 그 장으로 푼다. 최대 10건, `statement` 끝에 asserted는 "처벌 조건 조항 N건(prosecution_conditions): …"(전부 제외되면 "친고 아님(단서로 제외) — 고소 없이 공소 가능"처럼), candidate는 "처벌 조건 후보 조항 N건(원문 확인 필요): …"(종류는 "고소 관련 문구"처럼 중립 표현, "아님 — 공소 가능"·"고소 필요"를 쓰지 않음). 다른 조문만 가리키는 항은 붙이지 않는다. #139: `uncovered_paragraphs`(번호 붙은 항이 있고 직접 조항이 모두 일부 항·호만 가리킬 때, 벌칙 조항 어디에서도 언급하지 않는 항; 준용 괄호·제재를 읽지 못한 조항에서 언급한 항은 넣지 않음). `article`에 항을 주면("제23조제1항") `paragraph`, `penalties`(그 항 또는 조문 전체를 가리키는 직접 조항), `other_paragraph_penalties`(다른 항만 가리키는 직접 조항)를 주고, 없으면 "제23조제1항을 직접 가리키는 벌칙·과태료 조항은 없습니다(제107조제1항은 제23조제2항만 가리킵니다; …)"라고 답한다. 조문에 없는 항이면 `paragraph_not_found:` 경고 후 조문 전체로 답한다. 직접 조항이 없으면 `statement`가 "이 법 벌칙·과태료 조항(제107조~제116조)은 제3조를 가리키지 않습니다."로 시작하고, 괄호 안 언급·처벌 조건만 있으면 "직접 0건: …", 벌칙 조항이 언급하지만 제재를 읽지 못했으면 "직접 0건: … 찾지 못했습니다."와 `other_mentions`({clause, article_title, reference, text_match?}, 최대 10건)를 준다. `text_match: true`는 느슨한 안전장치(제재어가 있는 이 법의 모든 조문을 괄호·「」 처리 없이 검색)에서 조문 번호 표기만 확인한 것이며, "가리키지 않습니다"는 이 검색에서도 0건일 때만 쓰고, 여기서 적힌 항은 `uncovered_paragraphs`에 넣지 않는다. 조회 조문 자체가 벌칙·과태료 조항이거나 제재를 정하는 문장(…에 처한다, 과태료를 부과한다, 과징금을 부과할 수 있다; 조문 단위)이 있으면 `uncovered_paragraphs`를 내지 않고 "그 자체가 벌칙·과태료 조항"이라고 적는다. 본문에 없는 조문은 `article_not_found:` 경고와 "…를 찾지 못했습니다". `reference`·`article_scope`는 띄어 쓴 참조("제13조 제1항")를 하나로 읽고, "같은 항 제N호"는 마지막 항을 이어받고, 괄호를 건너뛰고 목록을 이어 읽으며 괄호 안의 항·호(제외·준용)는 넣지 않는다. 한계: 위반 의무가 아니라 서술로 적힌 항("같은 조 제1항에 따른 목적 외의 용도로")도 범위로 잡히고, 느슨한 검색은 다른 법의 같은 번호 조문도 잡는다. 범위 한계(다른 법률, 준용, 별표, 형법 총칙)는 따로 중립 문장으로 적는다. 다른 법률·시행규칙·형법 일반 규정은 보지 않는다. 업스트림 호출 3~5회(법령 검색 1~2, 본문 1, 과태료일 때 시행령 검색 1 + 본문 1). 기존 도구의 응답은 바꾸지 않았다. `as_of`(#124)를 주면 법·시행령·별표를 그날 시행 중이던 버전(law_as_of 규칙)으로 읽고, `statement` 앞에 기준일과 쓴 버전을, `versions_used`{law, decree}에 version·in_force_period·staged·promulgated_not_yet_effective를 준다. `source_url`은 그 버전 화면이다. 이름 검색 쪽이 기준일에 닿지 않으면 법령ID 연혁을 한 쪽 더 읽고, 시행령에 그럴 호출 여유가 없거나 기준일에 시행령이 없으면 별표를 건너뛰고 "확인 필요"로 알린다(현행 별표로 대신하지 않음). 그 버전 별표에 텍스트가 없으면 `fine_schedule_source.text_available: false`. 법·시행령 모두 법령ID 연혁으로 고르고 시행령의 법령ID는 법의 법령명 검색 쪽에서 얻는다(보통 5회). 법 연혁은 상한이 남기는 쪽까지 읽고, 시행령에 남는 호출이 없으면 별표를 건너뛰고 "확인 필요". as_of 경로는 논리 요청 상한 5(`CALL_BUDGET`)로 묶인다. as_of 조회는 이름 입력이면 같은 이름의 이전 법령ID를 law_as_of처럼 따라가고(`same_name_predecessor`, 상한 안에서 못 하면 `CALL_BUDGET`), 고른 판이 낡은 단계 시행본이면 "확인 필요" 경고를 주며(나중에 공포된 MST는 law_as_of의 announcement_order_inversion과 같은 판), 같은 이름의 다른 법령ID를 기준일 없는 조회처럼 경고로 알린다(최신순 검색 쪽에 없고 호출이 남지 않으면 확인하지 못했다고 적음, #129). 기준일 없는 조회도 굵은 선·섞인 선 표를 읽는다(#126). |
| `upcoming_changes` | 공포됐으나 아직 시행되지 않은 개정(`시행일자` > 오늘, 오래된 순). `law_amendment_summary`와 같은 이력 조회(eflaw, 법령ID 필터, nw=1,2,3)에서 고르므로 업스트림 `현행연혁코드`가 `시행예정`인 행과 같은 집합이다. 각 항목에 `mst`, `effective_date`, `date`(공포일), `announcement_no`, `type`, `days_until_effective`. `article`을 주면 시행예정 버전마다 바로 앞 버전(현행 또는 앞선 시행예정)과 그 조문을 `article_amendment_diff` 로직으로 비교해 `article_diff {has_changes, summary, changes, old_text, new_text}`를 붙인다(최대 5건). 한계: 법령 단위 시행일자만 쓴다. 부칙이 조문별 시행일을 따로 정한 경우는 계산하지 않으니 `law_as_of(article=...)`로 확인한다. 아직 공포되지 않은 개정안은 업스트림에 없다. 없으면 `warning: no_upcoming` |
| `check_precedent_odds` | 판례의 주문만으로 결과를 분류한 분포. 라벨: 파기환송, 파기자판, 파기, 상고기각, 항소기각, 항고기각, 원판결변경, 일부인용, 인용, 기각, 각하, 취소, 무죄, 유죄, 공소기각, 불명. 승소율이 아님(`outcome_note`). 본문이 없는 판례는 건너뛰고 `unavailable_cases`로 보고. 질의의 핵심 단어(흔한 단어 제외)가 사건명·판시사항·판결요지에 있는 판례만 `representative_cases`와 통계에 집계하고 나머지는 결과 없이 `uncounted_cases`에 둠. 집계가 없거나 비교할 단어가 없으면 통계를 비우고 `low_relevance:` 경고, 3건 미만은 `small_sample`, 모두 불명이면 `outcome_unclear:`. `sample`/`statistics_note`가 표본을 밝히며 승소 확률이 아님. 본문 조회는 `type`과 무관하게 JSON/XML로 함 |
| `legal_resolver` | 상황 설명에서 법령, 판례, 해석례, 인용을 한 번에 조회. 인용 실패는 `warnings`. 각 조문에 `matched_query_terms`/`low_relevance`/`upstream_rank`: 질의의 핵심 단어가 법령명·조문제목·본문에 하나도 없다는 참고 표시(`relevance_basis: term_overlap`, 양방향 오류 가능, 관련성 판단 아님). 순서를 바꾸거나 조회를 건너뛰지 않으며 인용은 항상 1순위 조문에 실행. 판례는 질의 단어로 먼저 검색(`search_basis: situation_terms`)하고 3건 미만이면 법령명으로 검색(`law_name`); 법령명으로만 찾고 사건명에 질의 단어가 없으면 `relevance_unverified: true`. 사건번호 중복 제거. 어디에도 없는 질의 단어는 `query_terms_not_found` |
| `simplify_article` | 조문(항/호/목 포함) 원문만 반환. 본문은 쉽게 바꾸지 않고(`text_simplified: false`, `simplified_text`는 `original_text`와 같음) 용어 해설도 주지 않음(`term_glossary`는 항상 빈 목록, `glossary_status: withheld`). 용어 조회를 하지 않음 |
| `article_citation` | 15장 |
| `chain_full_research` | AI 검색, 법령, 판례 결과 분석, 해석례, 인용을 한 번에. `legal_resolver`의 `related_precedents`와 관련성 표시(`low_relevance`), `precedent_analysis.sample`을 그대로 전달 |
| `chain_amendment_track` | 개정 이력과 조문 비교 |
| `chain_dispute_prep` | 판례, 행정심판례, 헌재결정례, 특별행정심판례의 검색 결과 메타데이터(사건명·사건번호·일자·일련번호·링크)만 한 번에. 판시사항·본문은 없음(`content_note`; `*_service`로 조회). 같은 판결의 중복 id는 한 번만(`duplicates_removed`), 각 행의 `title_matches_query`와 `low_relevance:` 경고로 본문 검색 결과의 무관 여부를 가늠 |
| `law_hierarchy` | 짧은 법령 체계도(lsStmd): `statement` 한 줄, `law`, `tree`(단계 `level` 경로 예 `시행령/시행규칙/행정규칙/훈령`, 단계마다 `total`과 `items` `{name, id, mst｜admrul_seq｜ordin_seq, kind, effective_date, parent}`, 같은 단계의 부모가 하나면 단계에 `parent`; 링크는 `url_templates` `{template, key}`로 만들고 키가 빈 항목은 링크 없음; `related_laws`·`system_top_law`는 개별 `url`), `counts`, `related_laws`, OC 없는 `source_url`. 단계마다 `max_items`(기본 30, 자치법규 10, 최대 200)·`max_total_items`(기본 100, 최대 500)로 자르되 조회한 법령(`queried`)은 항상 싣고 `truncation`·`warnings`로 알린다. 시행령을 넣으면 `system_top_law`와 `queried`로 표시한다. 조문별 위임은 없다(그건 `chain_law_system`). 업스트림 호출: law_name 2회(이름 검색 1 + lsStmd 1), law_id·mst 1회 |
| `chain_law_system` | 법령 체계: 위임 트리, `admin_rules`(`{name, id, article}`, 위임행정규칙 항목에서 추출), `linked_ordinances`(`lnkLsOrd` 기준)와 `linked_ordinances_total`. 실패는 빈 목록 대신 `warnings`. `SLIM_RESPONSE`에서 표시 건수가 줄면 `delegation_tree.note`/`truncated_notes`가 실제 표시 건수를 말함 |
| `cache_stats` | 캐시와 resolver 통계 |

입력 검증(호출 전 `VALIDATION_ERROR`): 필수 질의/법령명 인자(`law_search`, `eflaw_search`, `aiSearch`, `legal_resolver`, `check_precedent_odds`, `chain_*`, `law_as_of`, `article_citation` 등)가 빈 문자열·공백이면 거부하고, 기본값이 `*`인 목록 도구는 명시적으로 빈 `query`를 주면 거부합니다(`*`/생략은 그대로 전체 목록). `*_service`의 `id`/`mst`는 숫자만 허용하고(업스트림은 HTTP 500으로 응답), `type`은 JSON/XML/HTML만 허용합니다. `admrul_search`의 `date`는 실제 날짜(YYYYMMDD, 정수·문자열)여야 합니다. `lnkLsOrdJo_search`의 `jo`는 `20`, `"0020"`, `"제20조"`, `"20의2"`, `"002002"`를 받고 가지번호는 `jobr`로 보냅니다. `nw`: `eflaw_search`는 1=연혁 2=시행예정 3=현행, `admrul_search`/`ordin_search`는 1=현행 2=연혁(실측; 3은 업스트림이 1과 같은 결과를 줍니다).

검색 결과가 0건이면 `status: ok`에 `warning: "no_results"`와 한국어 `hints`가 붙습니다. `aiSearch`, `legal_resolver`, `chain_full_research`는 질의와 겹치는 글자가 없으면 `relevance_unverified` 경고를 붙입니다(결과는 지우지 않음). `legal_resolver`, `chain_full_research`, `check_precedent_odds`, `chain_dispute_prep`는 항목별 `low_relevance`/`matched_query_terms`(또는 `title_matches_query`)와 `low_relevance:` 경고도 붙입니다: 질의의 핵심 단어가 결과에 있는지만 보는 참고용 검사로, 순서나 조회를 바꾸지 않으며 맞는 결과임을 보증하지도 틀렸음을 판정하지도 않습니다.

### 응답 크기

- 기본: 이미 가져온 내용은 자르지 않습니다. JSON `raw_content`는 요청한 페이지의 행만 담습니다. 예외는 아래 검색 응답 크기입니다.
- 검색 응답 크기(#106, `*_search`와 `aiSearch`, `SLIM_RESPONSE`와 무관하게 적용). 클라이언트가 받는 최종 텍스트(들여쓰기 2칸 JSON) 기준이며 두 단계입니다. 근거는 Claude Code 같은 범용 MCP 클라이언트가 약 50,000자를 넘는 도구 결과를 대화에 넣지 않고 파일로 빼는 동작입니다. LexAgent 앱은 이유가 아닙니다: 앱은 `ranked_data`(없으면 파싱한 `raw_content`, 그것도 없으면 응답 전체)를 링크 없이 압축 직렬화해 24,000자에서 자릅니다. `ranked_data`가 있는 도구는 `raw_content` 중복을 본 적이 없고 `size_note`·`next`·`statement`도 앱 모델에 가지 않습니다(전달되는 것은 notes, warnings, hints 등). `parsed_data`만 있는 도구는 `raw_content`가 빠지면 응답 전체로 넘어가므로 그때는 `size_note`·`statement`도 앱에 갑니다.
  1. `LEXLINK_SEARCH_MAX_CHARS`(기본 22,000자) 이하: 바이트 단위로 그대로입니다. 넘으면 `ranked_data`/`parsed_data`가 같은 행을 담는 경우 `raw_content`(와 `id_note`, 자치법규 ID 안내는 남김)를 빼고 `raw_content_omitted: true`, `size_note`를 붙입니다. 행은 하나도 빠지지 않습니다. 원문이 필요하면 더 작은 `display`로 받으세요(`display`가 없는 도구의 안내에는 이 말이 없습니다). 기준을 끄고 상한만 켜도 행을 자르기 전에 중복 `raw_content`를 먼저 뺍니다. `prec_search`에서 같은 사건으로 묶인 행(`same_case_ids`)은 이때 `duplicate_groups`의 요약 필드만 남고(상세링크 등은 `raw_content`와 함께 빠짐) `size_note`가 그렇게 적습니다.
  2. 그래도 `LEXLINK_SEARCH_HARD_MAX_CHARS`(기본 45,000자)를 넘을 때만 `display`가 있는 도구의 뒤쪽 행을 뺍니다(앞 N행은 도구가 돌려준 순서 그대로, 최소 1행). 행이 `raw_content`에만 있으면(예: 순위 매기기가 없는 `elaw_search`) 그 JSON 문자열 안에서 자르고 `raw_content_partial: true`를 붙입니다. `warnings`에 한국어 한 줄("이 쪽 M건 중 앞 N건만 표시 ... 다음: page=…, display=…")을 넣고 `rows_returned`, `rows_omitted`, `total_count`, `next`(`{page, display}`, 정확한 쪽 경계가 없으면 `overlap_rows`만큼 겹침)도 붙입니다. `statement`는 남은 행 수로 다시 만들고, `prec_search`의 `duplicate_groups`·`date_warning_rows`·`rows_before_grouping`·`case_type_filter.rows_after_filter`(원래 값은 `rows_after_filter_before_size_cut`)는 남은 행에 맞춥니다. `ranked_data`의 `display`/`numOfRows`는 요청 값 그대로 두고 실린 행 수는 `rows_returned`로 봅니다. 쪽 계산은 도구가 실제로 준 display를 씁니다(`law_search`, `ordin_search`, `lnkLs_search`는 100을 넘는 display도 그대로 받고, `display_capped` 경고가 있으면 100).
  3. `next`가 null인 경우: 한 업스트림 쪽 안에서 관련도 순으로 다시 정렬된 쪽(키워드 검색에서 display=100으로 2쪽 이후, display가 100을 넘는 쪽, over-fetch 창 없이 순위를 매기는 `lnkLs_search`). 작은 display는 다른 묶음(창 안은 첫 100행, 창 밖은 업스트림 순서, `lnkLs_search`는 작은 쪽마다)으로 순위를 매기므로 이어 받으면 행이 빠집니다. 대신 `refetch`(`{page, display, pages, rows_from, rows_to}`)가 같은 업스트림 행(`rows_from`~`rows_to`번째)을 집합으로 다시 담는 연속 쪽을 줍니다. display는 100/50/25/20/10/5/1 중 한도에 드는 가장 큰 값이고 앞뒤 행과 이미 받은 행이 섞일 수 있습니다(97·101 같은 소수 display도 호출 수가 적음). `type="XML"`도 JSON과 같이 쪽을 나누고 같은 `next`/`refetch`를 받습니다(#111 수정 이후). `sort`로 다시 조회하라는 안내는 `sort`가 순위 매기기를 끄는 `prec/detc/expc/decc/special_decc_search`에만 붙습니다(`law`, `eflaw`, `elaw`, `admrul`, `ordin`, `trty`, `committee`, `cgm_expc`, `lnkLs`는 `sort`를 줘도 다시 정렬합니다). `aiSearch`(page 무시)와 `case_type`을 쓴 `prec_search`도 `next: null`이고 `warnings`가 이유를 적습니다. `aiSearch`는 행을 빼기 전에 압축합니다(아래 4). 쪽 계산은 도구가 실제로 준 display를 씁니다: 요청 값, `display_capped` 경고면 100, 마지막 쪽이 아닌데 요청보다 적은 업스트림 행이 오면 그 행 수(대비책, 마지막 쪽 근처는 못 봄). display=150에 말없이 100행을 주던 `cgm_expc`, `oldAndNew`, `thdCmp`, `lstrm`, `licbyl`, `lsHstInf`, `lsJoHstInf`, `delHst`, `lsAbrv_search`는 이제 직접 100으로 제한하고 `display_capped`를 붙입니다. `prec_service`의 `sections="summary"`가 판시사항·판결요지가 비어 본문 전체로 돌아갈 때(`summary_fallback`)도 크면 `size_note`가 `sections="full"`, `offset`/`max_chars`를 안내합니다.
  - 측정(2026-12-15, 전 -> 후, 최종 텍스트 글자 수 / 앱이 보는 크기 = 링크 뺀 압축 `ranked_data`): `prec_search` "자주점유" search=2 display=50 48,471 -> 21,491(50행, 앱 10,111 그대로), display=100 96,469 -> 42,587(100행 모두, 앱 20,316 그대로). `law_search` "법" display=100 119,546 -> 44,707(84행, next page=2 display=84). `elaw_search` "법" display=100 70,832 -> 44,669(88행). 재정렬된 2쪽: `law_search` "시행령"·`admrul_search` "규정" display=100 page=2는 85행·90행에 `next: null`, `refetch` page=3~4 display=50.
  4. 쪽 나누기가 없는 두 도구(#118, #121):
     - `aiSearch`는 업스트림이 `page`를 무시합니다(2026-12-16 다시 확인: page=2·3도 1쪽 행). 상한을 넘으면 행을 먼저 빼지 않고, 앞 `k`행은 전문을 두고 나머지는 압축 행으로 바꿉니다(`k`는 들어가는 가장 큰 값). 압축 행은 `compact: true`이고 메타데이터 일부(법령편장절관코드, 소관부처명·코드, 조문일련번호, 공포번호·공포일자, 제개정구분명)가 빠지며, 조문내용만 앞 60자 `조문내용_발췌`(넘으면 `…`)로 바뀌고 다른 필드는 이름과 값이 그대로입니다. 법령명, 법령ID, 법령일련번호, 조문번호, 조문가지번호, 조문제목, 시행일자, 법령종류명, rank는 남습니다. `rows_compacted`, `rows_omitted: 0`, `next: null`, 경고(압축 범위와 전문 조회 `law_josub(mst=법령일련번호, jo=조문번호, 조문가지번호가 00이 아니면 "번호의가지번호")`), `statement`의 "단, … 조문 발췌만 실었습니다"로 알립니다. 모든 행을 압축해도 넘을 때만 뒤쪽 압축 행을 빼고 두 번째 경고를 붙입니다(그 행은 이 도구로 받을 수 없음). 측정(2026-12-16, "뺑소니 처벌"): display=100은 44,393자에 100행 모두(전문 8, 압축 92), display=200은 118행(모두 압축, 82행 경고와 함께 뺌).
     - `lstrm_rlt_jo_search`(`display` 없음, `법령용어 → 연계법령`에 중첩된 행)는 `offset`(0부터)/`limit`으로 도구가 중첩 목록을 나눕니다(여러 용어면 업스트림 순서로 이어 셈, 업스트림 호출 1회). 나눈 응답에는 `offset`, `rows_returned`, `rows_total`, `next`(`{offset, limit}` 또는 null)가 붙고 `raw_content`는 빠집니다(`raw_content_omitted: true`). 상한을 넘으면 들어가는 앞쪽 행만 남기고 `rows_omitted`, `next`(요청한 `limit`, 없으면 들어간 행 수), `warnings`로 알립니다. `offset`/`limit` 없이 22,000자 이하이면 그대로입니다. 측정(2026-12-16): "계약" 2,362,642자 -> 44,781자 43행, `next`를 따라 59회로 2,275행 모두(제한 없는 응답과 같은 순서).
  - 남은 일: `type="HTML"` 응답은 그대로입니다. `law_service`/`eflaw_service`의 기본 brief/목차 보기는 민법·상법에서 약 25,800자인데 안내가 없습니다. `lsJoHstInf_search`의 행 순서는 display와 관계없이 같고, display에 따라 바뀌는 것은 한 행의 `조문정보.jo` 안에서 조문번호가 같고 조문시행일이 다른 항목의 순서와 `num`뿐입니다.
  - 남은 일: `lstrm_rlt_jo_search`(`display` 없음, 한 용어 아래 중첩된 행)는 `raw_content`만 빠집니다. "계약"은 4,957,660 -> 2,362,669자로 여전히 상한을 크게 넘습니다. `type="HTML"` 응답은 그대로입니다. `lsJoHstInf_search`의 행 순서는 display와 관계없이 같고, display에 따라 바뀌는 것은 한 행의 `조문정보.jo` 안에서 조문번호가 같고 조문시행일이 다른 항목의 순서와 `num`뿐입니다.
- XML 검색 쪽(#111): 다시 정렬하는 검색 도구의 over-fetch 창은 업스트림에 JSON과 XML 모두 `display=100`을 보냅니다. 전에는 JSON에만 보내서 display 100 미만 XML 쪽이 비거나 엉뚱한 행을 돌려줬습니다(`law_search` XML display=33 page=2는 빈 결과). 이제 display 100 미만 XML 응답도 JSON처럼 첫 100행 창에서 관련도 순으로 정렬되고 같은 쪽을 돌려줍니다.
  - 쪽 나누기가 있는 본문 조회(`prec/detc/expc/decc_service`, `law/eflaw_service`)는 자르지 않습니다. 쪽 인자 없이 받은 본문 전체(`sections` 생략 또는 `"full"`, 조문 하나나 목차가 아닌 것)가 22,000자를 넘으면 내용은 그대로 두고 `size_note`로 최종 크기와 `offset=0, max_chars=N`을 안내합니다. N = (22,000 - 3,000) / (1.25 × 최종 텍스트 대 문서 텍스트 글자 비율)이고 max_chars는 문서 텍스트 기준입니다. `law/eflaw_service`에는 조문 하나면 `jo`를 쓰라는 말도 붙습니다. 단 `law/eflaw_service`의 쪽 인자 없는 전체(`sections="full"`, 또는 생략해 전체가 오는 경우)가 45,000자를 넘으면 첫 쪽으로 바뀝니다(#161, 전체는 `max_chars=0`). `law/eflaw_service`에서 `jo`나 `offset`/`max_chars`를 준 호출도 22,000자를 넘으면 내용은 그대로 두고 `size_note`로 크기와 다음 단계(이미 가져온 본문으로 그 값의 쪽을 다시 조립해(도구 재실행·업스트림 호출 없음) 21,000자 이하임을 확인한 `max_chars`와 같은 `offset`, 1,000으로도 넘으면 `jo`, `jo` + `sections="brief"`면 `jo`만)를 안내합니다(#127). 측정(안내값으로 받은 모든 쪽, 2026-12-15): `law_service` 민법 792,748자 -> max_chars=4000, 39쪽 최대 17,640자, 형법 13쪽 15,236자, 상법 62쪽 15,386자; `eflaw_service` 민법 39쪽 19,578자, 형법 16,297자, 상법 63쪽 16,286자; `detc_service` 2016헌나1 84,091자 -> 14000, 첫 4쪽 14,688~14,798자; `prec_service` 2018다248909 30,829자 -> 14000, 14,946/14,437/3,343자.
- `SLIM_RESPONSE=true`: `ranked_data`가 있으면 `raw_content`를 지우고, 압축 상한(발췌 500자, 상위 10/3건, 위임 항목 80건)을 유지하며, 20,000바이트를 넘는 결과는 줄이고 `truncated`, `truncated_notes`(그리고 `truncated_fields`)로 표시합니다. 이 모드에서는 `sections="full"` 전문을 받을 수 없습니다.
- `jo`, `page`/`display`로 나누어 조회하세요. 판례 본문은 `sections`를 생략하거나 `sections="full"`에 `offset`/`max_chars`를 쓰세요(`sections="summary"`는 본문 없는 판시사항·메타데이터만 줍니다).

---

## 알려진 한계

2026-10-31 기준 코드에서 확인한 것만 적었습니다.

- **알 수 없는 인자는 무시됩니다.** 존재하지 않는 인자(`bogus_param`)를 넘겨도 오류가 없고 기본값으로 실행됩니다(`cache_stats(bogus_param=1)`로 확인). 인자 이름을 틀리면 조용히 다른 결과가 나올 수 있습니다.
- **조용히 무시되던 필터 (#45)**: 업스트림은 `prec`/`detc`/`decc`/`special_decc`의 `date`를 무시하므로 도구가 `prnc_yd`/`ed_yd`/`rsl_yd`의 `D~D`로 바꿔 보내고 응답에 `filters_applied`를 표시합니다. `nb`는 사건번호 하나만 받습니다(쉼표 목록은 항상 0건, 표시형 `대법원-2025-두-34754`는 `2025두34754`로 변환, `detc`는 `query`가 있으면 `nb`를 무시하므로 함께 쓰면 오류). expc `inq`는 질의기관코드(숫자)만 받습니다(이름은 오필터). `dpa_yd`(처분일자)는 업스트림 필드가 거의 비어 있어 0건이어도 결정이 없다는 뜻이 아닙니다. 100 초과 `display`는 100으로 제한하고 `display_capped`로 알립니다. 알 수 없는 `sort`/`search`/`gana`/`cls`/`sections`는 `VALIDATION_ERROR`입니다. `*_service`는 `id`가 있으면 `lm`을 보내지 않습니다(응답 `notes`의 `lm_not_sent`). `nb`는 접두 일치라 `2010헌바1`이 `2010헌바125`도 돌려주며, 정확히 일치하지 않는 행이 있으면 `nb_prefix_match`로 알립니다(정확한 1건이 있으면 `ranked_data`는 그 1건만). 키워드 질의에서 `sort`가 없으면 prec/expc 결과는 제목 관련도로 재정렬됩니다(이전 버전은 필드명 오류로 업스트림 순서였음). `ordin_service`의 `id`/`일련번호` 충돌은 모든 ok 응답의 `resolved` 블록으로 확인하고, `verify_id=true`일 때만 `mst=id`를 추가 조회합니다. `aiSearch`의 `page`는 업스트림이 무시합니다(`page_ignored`).
- **일부 `*_service`에는 크기 제어 옵션이 없습니다**: `elaw_service`, `admrul_service`, `ordin_service`, `trty_service`, `committee_service`, `cgm_expc_service`, `special_decc_service` (도구 설명에 같은 경고가 있음). 실제 크기는 법령마다 다릅니다. `eflaw_service`/`law_service`는 `jo` 없이 호출하면 법령 전체를 받고, `lsDelegated_service`는 `jo` 없이 건축법 3.7MB(조문별 중앙값 2.3KB)이며 `jo`는 클라이언트 측 필터입니다(업스트림 파라미터 아님).
- **`article_citation`**: "제33조부터 제37조까지" 같은 범위는 법제처가 한 개의 링크로 걸어 두며, LexLink가 시작~끝의 모든 조문을 나열하고 각 항목에 `range_text`/`range_note`를 붙입니다(범위 사이의 가지조문 `제N조의M`이나 시작·끝에 가지조문이 있는 범위는 나열하지 않으며 `range_note`에 표시). `mst`는 숫자여야 합니다(`VALIDATION_ERROR`). 삭제되었거나 개정으로 사라진 조문을 가리키는 인용도 그대로 추출됩니다. 외부 법령은 이름 텍스트만 주므로 MST가 필요하면 `eflaw_search`를 따로 호출해야 합니다. "같은 법"과 조문 나열은 휴리스틱으로 해석합니다.
- **계정 단위 API 신청**: OC마다 신청한 API 범위가 다릅니다. 신청하지 않은 API는 `API_NOT_SUBSCRIBED` 오류가 됩니다(예: 현행법령 시행일 본문 `eflaw`는 `law_service`/`eflaw_josub`으로 대신할 수 있음). 같은 페이지가 잘못된 인자(없는 id, 해당 MST에 없는 `ef_yd`)와 본문 API만 미신청인 계정에도 나옵니다(바이트 단위로 동일). 그래서 본문(lawService) 호출에서 이 페이지가 오면 같은 target의 목록 조회를 **추가로 1회** 호출합니다(오류 경로에서만, 10초 제한): 목록도 미신청이면 `API_NOT_SUBSCRIBED`, 목록이 정상이면 원인을 알 수 없으므로(인자 거부 또는 본문 API만 미신청) `UPSTREAM_HTML_ERROR` + `may_be_not_subscribed: true`(대안 도구 안내 유지), 확인 불가면 '확인하지 못함' 힌트가 붙은 `API_NOT_SUBSCRIBED`입니다. 잘못된 `type`은 호출 전 `VALIDATION_ERROR`입니다.
- **서버 IP 등록**: law.go.kr은 OC와 호출 IP를 함께 검증합니다. 등록되지 않은 IP에서는 "사용자 정보 검증에 실패하였습니다" 오류가 납니다([OPERATIONS.md](OPERATIONS.md)).
- **`simplify_article`**: 본문을 쉬운 말로 바꾸지 않고(`text_simplified: false`) 용어 해설도 제공하지 않습니다(`glossary_status: withheld`). 법령용어DB는 배우자-반려자, 위법행위-불법행위, 재산관리인-관재인, 피한정후견인-한정치산자처럼 법적 의미가 다른 쌍을 '동의어'로 표시하고, 관계 종류(동의어/연관어 등)로는 이를 정상 쌍과 가려낼 수 없으며 DB에 `채급자` 같은 항목도 있습니다. 용어는 `lstrm_search`/`lstrm_service`로 직접 확인하세요.
- **`prec_search`의 `nb`는 접두 일치이고 결합사건은 첫 번호로만 색인됩니다.** `nb=2013므`는 2013년 므 사건 전체(11건)를, `nb=2013므3`은 `2013므3383`만 돌려줍니다. 결합사건 "94므1713, 1720"은 `nb=94므1713`으로만 찾아지고 `nb=94므1720`은 0건이며, `nb="94므1713, 1720"`처럼 쉼표로 묶으면 LexLink가 `VALIDATION_ERROR`로 거부합니다(번호마다 따로 호출). `query`는 이제 기본이 본문 검색(`search=2`)이고, 번호 하나만 넣은 `query`(`63다131`)는 `nb`로 라우팅됩니다(아래 4.1). 사건번호를 인용한 판결을 본문에서 찾으려면 `search=2`와 따옴표 구문(`query='"94므1713"'`)을 쓰세요(따옴표가 없으면 `70도29`가 6,403건과 맞고 따옴표를 쓰면 3건). 접두 일치라 정확한 행이 뒤로 밀립니다(`nb=85누5`는 62건 중 62번째, 2026-12-29). `nb`를 주면 사건번호가 정확히 일치하는 행(번호로 비교: 두·네 자리 연도, 결합 번호, 띄어쓰기, 국세 표기 `대법원-85-누-5`, 하급심 행도 포함)에 `exact_case_number_match: true`를 붙여 맨 앞으로 옮기고(다른 행은 키 없음, 순서 유지, `rank`는 업스트림 행 번호 그대로), 응답에 `exact_case_number_rows`(정확한 행의 업스트림 위치)와 옮겼을 때 `exact_case_number_moved: true`를 둡니다(옮긴 쪽이 크기 한도로 잘리면 `next` 대신 `refetch`). 이 쪽에 정확한 행이 없고 목록이 더 있으면 `nb_exact_not_on_page` 경고 하나가 다음 쪽(또는 display=100, `sort="dasc"`)을 안내합니다(#153).
- **대법원 2015.6.24. 선고 2013므3963, 3970 판결은 법제처 판례 DB에 없습니다(검색 버그가 아니라 업스트림 공백).** 2026-11-01 직접 확인: `nb`를 `2013므3963` / `2013므3970` / `2013므3963, 3970` / `2013므3963,2013므3970` / `2013므3963ㆍ3970` / `2013므 3963`으로 호출하면 모두 0건, `nb=2013므`(접두)는 11건(2013므4133, 568, 2397, 2441, 4591, 4201, 2250, 1196, 5495, 3383, 1455)에 3963·3970이 없고, 선고일 2015-06-24 전체 57건에도 므 사건이 없으며, LexLink의 검색 계층(`run_search`)을 거치지 않고 HTTP 클라이언트로 `lawSearch.do`를 직접 호출해도 같은 결과입니다. 이런 판결은 `prec_search`/`prec_service`로 찾을 수 없으니 "확인 필요"로 다루세요. 다만 이 번호는 다른 판결 안에서 인용으로는 나옵니다: 대법원 2026.1.29. 선고 2025므10716 판결(판례일련번호 616571)의 본문이 "대법원 2015. 6. 24. 선고 2013므3963, 3970 판결 참조"(민법 제766조 제1항 단기소멸시효 설시에 붙은 인용)라고 적고 있어 `prec_search query='"2013므3963"' search=2`로 인용한 판결은 찾을 수 있습니다(원 판결의 본문은 아님). `prec_status`는 이런 사건번호에 `case_not_found`를 돌려줍니다.
- **`prec_status`**: 변경 표시를 찾은 경우에만 `overruled_found`입니다. `no_overruling_found_in_searched_set`은 읽은 이후 전원합의체 판결에 대한 결과(변경 표시 0건)입니다. 법제처가 본문을 제공하지 않는 판결, 인용 표기가 다른 판결, 목록 상한(3쪽 300건)·`max_scan`을 넘는 후보는 확인 범위 밖입니다(본문 미제공·상한 초과 후보가 남으면 `incomplete_search`). 방식과 측정은 CHANGELOG 참조.
- **`check_precedent_odds`**: 판례 주문의 분포이며 승소율이나 결과 예측이 아닙니다. 집계는 `sample`에 적힌 표본(검색 결과 중 사건명·판시사항·판결요지에 질의의 핵심 단어가 있고 본문 조회가 된 앞쪽 몇 건)에 대한 것이고 무작위·전수 표본이 아닙니다. 관련성 표시(`low_relevance`, `uncounted_cases`)는 질의 단어와의 글자 일치 검사라 약어·바꿔 말한 표현은 맞아도 빠질 수 있고(상간녀 위자료: 찾은 1건이 미집계) 흔한 단어는 무관한 판례도 통과시킵니다.

- **프롬프트/지침 준수는 모델마다 다릅니다.** 서버 지침(`SERVER_INSTRUCTIONS`)을 모든 LLM이 따르는 것은 아닙니다. 모델별 준수율 수치(과거 시험)는 [archive/ISSUES.md](archive/ISSUES.md)에 있으며 현재 버전에서 다시 측정하지 않았습니다.
- **HTTP 서버**: 단일 프로세스 전제, SSE 전송의 로깅/동시성 한계 등은 [OPERATIONS.md](OPERATIONS.md)의 "알려진 한계"를 보세요.

---

# 1. 법령 (Law) APIs — 26 APIs

## 1.1 본문 APIs (6 implemented)

### 1.1.1 현행법령(시행일) 목록 조회 — `eflaw_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=eflaw`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID (g4c@korea.kr → g4c) |
| target | string: eflaw(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태 HTML/XML/JSON (생략시 기본값: XML) |
| search | int | 검색범위 (기본: 1 법령명) 2: 본문검색 |
| query | string | 법령명에서 검색을 원하는 질의 |
| nw | int | 1: 연혁, 2: 시행예정, 3: 현행 (실측: nw=1은 연혁 행만, nw=2는 시행예정만, nw=3은 현행만; 도구에서 생략하면 nw를 보내지 않아 연혁·시행예정·현행이 섞여 온다. 2026-12-13 실측: `근로기준법` 150행, 첫 100행 중 연혁 94, 시행예정 3, 현행 3). 복수: nw=1,2,3 |
| LID | string | 법령ID (LID=830) |
| display | int | 검색된 결과 개수 (default=20, max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| sort | string | 정렬옵션 (기본: lasc). ldes/dasc/ddes/nasc/ndes/efasc/efdes |
| efYd | string | 시행일자 범위 검색 (20090101~20090130) |
| date | string | 공포일자 검색 |
| ancYd | string | 공포일자 범위 검색 (20090101~20090130) |
| ancNo | string | 공포번호 범위 검색 (306~400) |
| rrClsCd | string | 법령 제개정 종류 (300201-제정 등) |
| nb | int | 법령의 공포번호 검색 |
| org | string | 소관부처별 검색 (소관부처코드 제공) |
| knd | string | 법령종류 (코드제공) |
| gana | string | 사전식 검색 (ga,na,da…,etc) |
| popYn | string | 상세화면 팝업창 여부 (popYn=Y) |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=eflaw&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=eflaw&query=자동차관리법
```

**Response Fields:**
| 필드 | 값 | 설명 |
|------|-----|------|
| target | string | 검색서비스 대상 |
| 키워드 | string | 검색어 |
| section | string | 검색범위 |
| totalCnt | int | 검색건수 |
| page | int | 결과페이지번호 |
| law id | int | 결과 번호 |
| 법령일련번호 | int | 법령일련번호 |
| 현행연혁코드 | string | 현행연혁코드 |
| 법령명한글 | string | 법령명한글 |
| 법령약칭명 | string | 법령약칭명 |
| 법령ID | int | 법령ID |
| 공포일자 | int | 공포일자 |
| 공포번호 | int | 공포번호 |
| 제개정구분명 | string | 제개정구분명 |
| 소관부처코드 | string | 소관부처코드 |
| 소관부처명 | string | 소관부처명 |
| 법령구분명 | string | 법령구분명 |
| 시행일자 | int | 시행일자 |
| 법령상세링크 | string | 법령상세링크 |

---

### 1.1.2 현행법령(시행일) 본문 조회 — `eflaw_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=eflaw`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: eflaw(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char | 법령 ID (ID 또는 MST 중 하나는 반드시 입력) |
| MST | char | 법령 마스터 번호 (lsi_seq 값) |
| efYd | int(필수) | 법령의 시행일자 (ID 입력시에는 무시) |
| JO | int | 조번호 6자리숫자 (000200: 2조, 001002: 10조의2) |
| chrClsCd | char | 원문/한글 여부 (010202: 한글, 010201: 원문) |

> **LexLink `jo` 정규화 (v2.2.0):** `eflaw_service`, `law_service`, `eflaw_josub`, `law_josub`은 `35`, `35의5`, `제35조의5`, `35-5`, `003505`를 모두 받아 업스트림용 6자리 코드(`003505`)로 변환한다. 형식이 잘못되면 `VALIDATION_ERROR`, 해당 조문이 응답에 없으면 `ARTICLE_NOT_FOUND`.
> **LexLink `hang`/`ho`/`mok` 정규화 (Unreleased):** `eflaw_josub`, `law_josub`은 항·호·목을 번호 그대로 받는다. `hang`: `2`, `"제2항"`, `"②"`; `ho`: `6`, `"제6호"`, `"2의2"`(= 제2호의2); `mok`: `"가"`, `"가목"`, `"가."`. 6자리 코드(`000200`, `000600`, 제2호의2 = `000202`)도 받는다. 업스트림 실측(2026-12-12): HANG/HO는 6자리(4자리 번호 + 2자리 가지번호)만 인식하고 `HO=6` 같은 값이나 없는 항·호·목은 **오류 없이 무시되어 조문 전체가 `ok`로 온다**(`HANG=②`는 `{}`). MOK은 한 글자이며 UTF-8을 한 번만 퍼센트 인코딩해야 한다(이중 인코딩·`나목`은 무시됨). `mok`은 `ho`와 함께, 항이 번호로 매겨진 조문의 `ho`/`mok`은 `hang`과 함께 써야 한다. 형식 오류·`jo` 없음·`ho` 없는 `mok`은 `VALIDATION_ERROR`, 응답에 요청한 단위만 오지 않은 경우(없는 단위)는 `ARTICLE_NOT_FOUND` + `unit {hang, ho, mok, missing_level, label}`이다(성공 응답 형태는 그대로). 업스트림이 올바른 HANG/HO/MOK를 무시하고 조문 전체를 돌려주는 경우(항 ②~④ 아래 목 등)에는 LexLink가 요청 단위를 직접 골라 `ok`로 주고 `unit_filtered_locally: true`와 `notes`를 붙인다. 항이 하나뿐이거나 없는 조문은 `hang=1`로 조회할 수 있다. `hang` 없이 `ho`만 줬는데 그 호가 여러 항에 있으면 `ARTICLE_UNIT_AMBIGUOUS`(`unit.candidate_hang_labels`에 후보 항)로 `hang` 지정을 요구한다.

> **`raw_content`는 요청할 때만 (Unreleased, #102):** `law_josub`/`eflaw_josub`/`jo`를 준 `law_service`/`eflaw_service`의 성공 응답은 기본으로 `raw_content`를 담지 않는다. 선택 인자 `include_raw`(boolean, 기본 false; 네 도구 같은 이름)를 `true`로 주면 같은 응답에 `raw_content`가 더해진다(예전 응답에 아래 추가 필드가 더해진 것; 예전 응답과 바이트 단위로 같지는 않다). raw에만 있던 정보는 구조화 필드로 옮겼다: `article.reference_notes`(조문참고자료 원문 목록, 헌재 고지 포함), `article.context`(앞선 편·장·절 제목), `article.revision`({type, date_text})·항의 `revision`, `law.ministry`/`law.amendment_type`/`law.law_kind`; `[<결정유형>, <사건번호>, <날짜>, ...]` 괄호 형식의 헌재 결정 고지는 `statement` 끝에 `[조문참고자료: 헌법불합치 2017헌바127(2019.4.11) 고지]`처럼 붙는다(여럿이면 모두, 3개 이상이면 앞의 2개와 `외 N건`; 결정 유형은 원문 그대로, 판정 아님). 개정 연혁만 적힌 노트("…위헌결정된 이 조를 개정함")는 붙이지 않고 `reference_notes`에 원문 그대로 둔다. 남는 raw 전용 정보는 기본정보 전체와, 구조화 필드가 옮기지 못한 필드(있으면 `raw_content`를 그대로 둔다)뿐이다. 이 검사는 기본정보의 새 키와 검사하지 않는 위치의 추가 속성은 잡지 못한다(허용 키 값 안의 중첩 dict는 잡는다). 전문·목차·쪽 넘김·크기 제한 응답, 검색·오류 응답은 바뀌지 않는다. raw 제거는 SLIM 크기 제한보다 먼저라서 `include_raw=true` 응답은 더 커 SLIM 예산을 먼저 다 쓴다(더 많이 잘린다). 이 문서 아래 예시 중 `raw_content`를 보이는 조문 응답은 `include_raw=true`일 때의 모양이다.

> **조문 구조화 필드 (Unreleased, #64):** `jo`를 준 `law_josub`/`eflaw_josub`/`law_service`/`eflaw_service`의 성공 응답(JSON·XML 모두)에 최상위 필드가 더해진다. 기존 필드와 `raw_content`는 그대로이고, 새 필드의 키는 모두 영문이다. `statement`: 한 줄 요약(예: `민법 제840조(재판상 이혼원인), 2026-03-17 시행, 항 0개(번호 없는 본문), 호 6개`; 삭제 단위가 있으면 `, 삭제 N개`). `article`: `{label, title, text, effective_date(그 판본의 시행일자, YYYY-MM-DD), text_effective_date(조문시행일자, 있을 때), deleted, paragraphs:[{label, text, deleted, items:[{label, text, deleted, subitems:[{label, text, deleted}]}]}]}`; 번호 없는 단일 항의 `label`은 `null`, 라벨은 `제1항`, `제2호의2`, `가목`, 가지조문은 `제289조의2`. 삭제 표시("삭제 <2024.9.20>")는 `deleted: true`와 `deleted_on: "2024-09-20"`(날짜가 있을 때)이고 본문 텍스트는 그대로 남는다. `deleted_units`: 삭제된 단위의 경로 라벨(`["제1항 제2호의2"]`). `source_url`: law.go.kr 한글주소 링크(`https://www.law.go.kr/법령/<법령명>/제840조`(현행 호출), `mst`를 지정하면 `https://www.law.go.kr/lsInfoP.do?lsiSeq=<mst>&efYd=<efYd>`(그 판본의 시행일, 조문 위치 이동 없음. `ef_yd` 없이 `mst`만 준 경우 law.go.kr이 다른 시행일을 열 수 있어 `source_url_note`가 붙고 기준 시행일은 `article.effective_date`), 경로 조각별 퍼센트 인코딩; 2026-12-13 실측으로 해당 조문 위치가 열리고 가지조문(`제4조의2`)도 열린다. 없는 법령명은 한글주소 오류 페이지). `hang`/`ho`/`mok`로 단위를 지정한 경우 구조화 필드는 좁혀진 단위만 담고 `article.unit`과 `statement`에 단위 라벨이 붙는다(XML 본문이 조문 전체로 남아도 구조화 필드는 요청 단위만). `jo`가 없는 `law_service`/`eflaw_service`, 오류 응답, HTML, 요청한 조문이 들어 있지 않은 페이지에는 붙지 않는다. 코드: `src/lexlink/article_struct.py`.

> **`ef_yd` 규칙 (LexLink 도구, Unreleased):** `ef_yd`는 해당 MST 자신의 시행일을 고르는 개정본 선택자다. `mst` 없이 `id` + `ef_yd`만 주면 `VALIDATION_ERROR`(업스트림이 무시하거나 `{}`를 돌려줌), `mst` + `ef_yd`면 `id`는 보내지 않는다(`id`를 같이 보내면 업스트림이 현재본을 반환). `mst`를 쓸 때는 `ef_yd` 또는 `id`가 필요하다. 특정 날짜에 시행 중이던 본문은 `law_as_of`를 쓴다(1.2.3절). `ef_yd`는 정수/문자열 모두 허용. `lm`은 업스트림에 대문자 `LM`으로 전송되며 `lm`만으로 조회할 수 있다.
> **계정 신청 주의:** `eflaw` **본문**(`lawService.do?target=eflaw`)은 OC에 해당 API가 신청돼 있지 않으면 "미신청된 목록/본문에 대한 접근입니다" HTML을 반환한다 → LexLink는 `API_NOT_SUBSCRIBED` 오류로 변환하고 `law_service`/`eflaw_josub`을 대안으로 안내한다 (Appendix C). 같은 페이지가 잘못된 인자(없는 id, 해당 MST에 없는 `ef_yd`)와 본문 API만 미신청인 계정에도 나옵니다(바이트 단위로 동일). 그래서 본문(lawService) 호출에서 이 페이지가 오면 같은 target의 목록 조회를 **추가로 1회** 호출합니다(오류 경로에서만, 10초 제한): 목록도 미신청이면 `API_NOT_SUBSCRIBED`, 목록이 정상이면 원인을 알 수 없으므로(인자 거부 또는 본문 API만 미신청) `UPSTREAM_HTML_ERROR` + `may_be_not_subscribed: true`(대안 도구 안내 유지), 확인 불가면 '확인하지 못함' 힌트가 붙은 `API_NOT_SUBSCRIBED`입니다. 잘못된 `type`은 호출 전 `VALIDATION_ERROR`입니다.

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=eflaw&ID=1747&type=HTML
http://www.law.go.kr/DRF/lawService.do?OC=test&target=eflaw&MST=166520&efYd=20151007&type=XML
```

---

### 1.1.3 현행법령(공포일) 목록 조회 — `law_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=law`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: law(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태 HTML/XML/JSON |
| search | int | 검색범위 (기본: 1 법령명) 2: 본문검색 |
| query | string | 법령명에서 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20, max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| sort | string | 정렬옵션 (기본: lasc). ldes/dasc/ddes/nasc/ndes/efasc/efdes |
| date | int | 법령의 공포일자 검색 |
| efYd | string | 시행일자 범위 검색 |
| ancYd | string | 공포일자 범위 검색 |
| org | string | 소관부처별 검색 |
| knd | string | 법령종류 |
| gana | string | 사전식 검색 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=law&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=law&type=XML&query=자동차관리법
```

---

### 1.1.4 현행법령(공포일) 본문 조회 — `law_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=law`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: law(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char | 법령 ID (ID 또는 MST 중 하나는 반드시 입력) |
| MST | char | 법령 마스터 번호 (lsi_seq 값) |
| LM | string | 법령의 법령명 |
| LD | int | 법령의 공포일자 |
| LN | int | 법령의 공포번호 |
| JO | int | 조번호 6자리숫자 |
| LANG | char | 원문/한글 여부 (KO: 한글, ORI: 원문) |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=law&ID=009682&type=HTML
http://www.law.go.kr/DRF/lawService.do?OC=test&target=law&MST=261457&type=XML
```

---

### 1.1.5 법령 연혁 목록 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lsHistory`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lsHistory(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태 HTML |
| query | string | 법령명에서 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20 max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| sort | string | 정렬옵션 (기본: lasc) |
| efYd | string | 시행일자 범위 검색 (20090101~20090130) |
| date | string | 공포일자 검색 |
| ancYd | string | 공포일자 범위 검색 |
| ancNo | string | 공포번호 범위 검색 |
| rrClsCd | string | 법령 제개정 종류 |
| org | string | 소관부처별 검색 |
| knd | string | 법령종류 |
| lsChapNo | string | 법령분류 (01-제1편 ... 44-제44편) |
| gana | string | 사전식 검색 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lsHistory&type=HTML&query=자동차관리법
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lsHistory&type=HTML&org=1741000
```

---

### 1.1.6 법령 연혁 본문 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lsHistory`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lsHistory(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML |
| ID | char | 법령 ID (ID 또는 MST 중 하나는 반드시 입력) |
| MST | char | 법령 마스터 번호 |
| LM | string | 법령의 법령명 |
| LD | int | 법령의 공포일자 |
| LN | int | 법령의 공포번호 |
| chrClsCd | char | 원문/한글 여부 (010202: 한글, 010201: 원문) |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=lsHistory&MST=9094&type=HTML
```

---

## 1.2 조항호목 APIs (2 implemented)

### 1.2.1 현행법령(시행일) 조항호목 조회 — `eflaw_josub` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=eflawjosub`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: eflawjosub(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char | 법령 ID (ID 또는 MST 중 하나는 반드시 입력) |
| MST | char | 법령 마스터 번호 |
| efYd | int(필수) | 법령의 시행일자 |
| JO | char(필수) | 조 번호 6자리 (000200: 제2조, 001002: 제10조의2) |
| HANG | char | 항 번호 6자리 (000200: 제2항). LexLink는 `2`, `제2항`, `②`도 받아 변환 |
| HO | char | 호 번호 6자리 (000600: 제6호, 000202: 제2호의2). LexLink는 `6`, `제6호`, `2의2`도 받아 변환 |
| MOK | char | 목 한자리 문자 (가,나,다,라…) UTF-8 인코딩 필요. LexLink는 `가목`, `가.`도 받음 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=eflawjosub&type=XML&MST=193412&efYd=20171019&JO=000300&HANG=000100&HO=000200&MOK=다
```

---

### 1.2.2 현행법령(공포일) 조항호목 조회 — `law_josub` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lawjosub`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lawjosub(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char | 법령 ID |
| MST | char | 법령 마스터 번호 |
| JO | char(필수) | 조 번호 6자리 |
| HANG | char | 항 번호 6자리 |
| HO | char | 호 번호 6자리 |
| MOK | char | 목 한자리 문자 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=lawjosub&type=XML&ID=001823&JO=000300&HANG=000100&HO=000200&MOK=다
```

---

## 1.2.3 기준일 시점 조회 — `law_as_of` ✅ IMPLEMENTED (LexLink 파생 도구)

법제처 DRF에는 "D일에 시행 중이던 법령" 조회가 없다. `eflaw_search`의 `ef_yd`는 시행일 범위 필터, `eflaw_service`/`eflaw_josub`의
`ef_yd`는 해당 MST 자신의 시행일을 지정하는 개정본 선택자이다. `law_as_of(law_name, as_of, article?, article_branch?, as_of_end?)`는
`lawSearch target=eflaw`(LID, nw=1,2,3)로 (MST, 시행일) 목록을 만들고 시행일 <= D 중 가장 늦은 것을 골라
`lawService target=eflaw`(MST + efYd)로 그 개정본의 조문을 가져온다.

| `in_force` | `reason` | 의미 |
|---|---|---|
| `true` | - | 기준일에 시행 중인 개정본(MST, 시행일, 공포일, 조문). 부칙의 조문별 시행일은 `partial_effect.article_scan`에 인용 |
| `false` | `BEFORE_FIRST_ENFORCEMENT` | 최초 시행 전 (동일 명칭 다른 법령ID가 없을 때만) |
| `false` | `BEFORE_EARLIEST_AVAILABLE_VERSION` | 조회된 연혁 이전: 시행 여부 확인 불가 (동일 명칭 법령ID 존재, 연혁 누락, 조회 실패 등) |
| `false` | `AFTER_REPEAL` | 폐지(`폐지`/`타법폐지`/`일괄폐지`) 이후. `폐지제정`은 폐지가 아님 |
| `null` | `NOT_CURRENT_UPSTREAM` | 업스트림에 현행/시행예정 버전이 없고 폐지 표시도 없는 법령(한시법 종료 등)의 마지막 버전 이후: 시행 중이었는지 알 수 없음 |
| `null` | `ARTICLE_STAGED_DATE_UNRESOLVED` | `article`을 지정했고 부칙이 그 조문의 시행일을 계산할 수 없는 방식(`대통령령으로 정하는 날`, `이 법 시행 후 N개월이 경과한 날`, `공포 후 N개월 이내` 등, 또는 부칙 공포일 없음)으로 정한 경우: 기준일에 그 조문이 시행 중이었는지 알 수 없음. 부칙 원문은 `partial_effect.unresolved`와 `caveats` |

**`partial_effect.article_scan.scan_complete`:** 부칙 스캔이 모든 단위를 읽고 5건 상한·계산 불가 날짜 없이 끝났을 때만 true(그 밖에는 false). `possible`·`article_staged_enforcement_found`는 그대로입니다.

**`transitional_provisions`(이슈 #72, 더하기만):** 선택 인자 `include_transitional=true`(기본 false, 업스트림 +1회)와 `article`을 주면 선택 버전 부칙에 없는 이후 개정의 부칙 중 그 조문을 언급한 적용례·경과조치 원문(`bupchik`, `announced_date`, `announcement_no`, `section`, `kind`, `text` 700자)을 싣습니다. 최신 버전 부칙을 추가 조회하며 실패하면 `null`입니다. `partial_effect`(`possible`, `article_scan.article_staged_enforcement_found`)는 이 필드와 무관하게 선택된 버전의 부칙으로만 계산합니다.

**부칙 상대일(`공포 후 6개월이 경과한 날부터 시행`):** 부칙 단위의 `부칙공포일자`로 계산합니다. 기간은 공포일 다음 날부터 기산(민법 제157조)하고 역(曆)에 따라 계산하며(제160조) 기간이 지난 다음 날이 "경과한 날"입니다(공포 2021-04-20 + 6개월 = 2021-10-21; 말일이 없는 달은 다음 달 1일). 법제처 `eflaw` 시행일자와 대조: 스토킹범죄의 처벌 등에 관한 법률 3건과 가정폭력범죄의 처벌 등에 관한 특례법 13건(공포 후 1~8개월·1년 형태), 총 16건(개정본)에서 계산값이 그 개정본의 `시행일자`와 같았습니다(같은 개정의 다른 시행일 행 1건, MST 115734는 비교 대상이 아니라 제외). `공포 후 1년 6개월이 경과한 날`(연+월)은 합산하고, `경과한 날이 속하는 달의 1일`·`경과한 날의 다음 날`은 그대로 계산하며, 그 밖의 이어지는 말(`…속하는 달의 다음 달 1일`, `…의 전날`), 일과 월·년의 혼합, `공포 6개월 후`, `공포한 날부터 N개월이 경과한 날`(기산일이 하루 다른지 실제 법령으로 확인하지 못함), `공포 후 N개월 이내`는 계산하지 않고 unresolved로 둡니다(평범한 경과일로 잘못 계산하지 않음). `각 호`로 나열한 항목(`1. 제5조: 2024년 1월 1일`)이 조문을 지목하면 그 항목 줄을 따로 평가합니다. **적용 범위:** 계산 불가(`unresolved`) 판정은 **선택된 버전 자신의 개정 부칙**(공포일자·공포번호가 같은 부칙 단위)에만 적용합니다. 더 이전 개정의 부칙에 `대법원규칙으로 정하는 날` 같은 규정이 있어도 그 뒤 개정이 이미 시행되었으므로 `in_force`는 바꾸지 않고 `partial_effect.earlier_amendment_unresolved_dates`와 `caveats`에만 적습니다(가족관계의 등록 등에 관한 법률 제14조·제15조의 2016 부칙이 2018-01-01과 2026-01-01에서 `in_force`를 영구히 null로 만들던 회귀를 막음; 13개 질의에서 null 0건). 절대일·계산된 상대일이 기준일보다 늦은 경우는 이전 개정의 부칙이어도 그대로 보고합니다. 계산된 날짜가 기준일보다 늦으면 `partial_effect.article_scan.matches[].later_dates`와 `computed_from_announcement`에 나옵니다(`in_force`는 그대로 true). 위헌·헌법불합치 단서는 `law_as_of`에 넣지 않고 `law_constitutional_check`로 따로 조회합니다.

**효력 기간 `in_force_period` (Unreleased):** `{start, end, end_inclusive: true, open_ended}`. `start` = 선택된 개정본의 시행일, `end` = 다음 개정본(목록상 시행일이 더 늦은 버전)의 시행일 전날(포함), 다음 버전이 없으면 `end: null`, `open_ended: true`. `in_force: true` 결과, `ARTICLE_NOT_FOUND` 오류, `article.in_force_period`(+ `upstream_article_effective_date`), `period.revisions[]` 각 행에 있다. 기존 `valid_from`/`valid_until`은 같은 값의 별칭이며 기간 조회 행에서는 질의 구간 `[as_of, as_of_end]`로 잘린 값이다(`in_force_period`는 잘리지 않은 전체 기간). 조문별 종료일은 계산하지 않는다(버전 단위: 조문이 다음 버전에서 그대로면 실제 문언의 유효 기간은 더 길다). **시행 중이 아닌 경우:** 기간 조회의 폐지 행은 `in_force_period: null` + `repealed: true` + `not_in_force_from`; `AFTER_REPEAL`은 `in_force_period: null` + `not_in_force_period {start: 폐지 시행일, end: 다음 버전 전날 또는 null, reason}`; 최초 시행 전(`BEFORE_*`)은 `in_force_period: null` + `not_in_force_period {start: null, end: 첫 버전 전날, reason}`; `NOT_CURRENT_UPSTREAM`은 `in_force_period: null` + `in_force_period_unknown_from`(마지막 버전 시행일).

**`data_warnings` / `announcement_order_inversion` (Unreleased):** 공포 순서와 시행 순서가 뒤집힌 버전(A: 공포가 더 이르지만 시행이 더 늦음, B: 먼저 시행되지만 더 늦게 공포됨)은 업스트림이 A의 본문에 B의 개정을 반영하지 못하는 경우가 있다(실측: 민법 MST 60400의 제1019조 제3항 누락(B=58429), MST 79107의 제836조의2·제839조의3 누락과 제837조·제837조의2·제909조 구문언 복귀(B=81988), 가사소송법 제2조 구문언 복귀(MST 78990, 실측 재현됨). 업스트림 `eflaw` 본문 자체가 그렇다: MST 79107 전문에 `제836조의2(이혼의 절차)`가 없음). LexLink 선택 로직(시행일 기준)의 버그가 아니며 본문은 고치지 않는다. 공포일자가 비어 있으면 역전으로 보지 않는다. `announcement_order_inversion`(B 정보, 없으면 `null`)을 항상 싣는다. **판정 근거는 본문의 개정 표시(`<개정|신설|삭제 YYYY.M.D>`, 전각 `〈〉`와 날짜 구분자 `.`/`ㆍ`/`·`는 같은 것으로 비교)다:** `article` 지정 시 B 버전의 같은 조문과 비교해, A 본문이 B 본문에 있는 더 늦은 날짜의 개정 표시를 담고 있지 않을 때만 `SUSPECT_SNAPSHOT_ARTICLE_MISSING`(A에 조문 없음, 오류 응답에도 실림. 공포가 더 늦은 B 버전과 다음 버전에 그 조문이 모두 있을 때만(신설 조문 본문에는 개정 표시가 없어 표시로는 판정하지 못함); `present_in`은 실제로 조문이 있는 버전(`previous`/`next`/`announced_later`), 조회 실패한 이웃은 `unknown_in`에 적고 없음으로 세지 않음). 그렇지 않고 앞 버전과 뒤 버전에 모두 조문이 있으면(역전이 없는 경우, 또는 B는 있으나 다음 버전 조회가 실패한 경우 포함) 근거가 없는 판단 보류 알림 `ARTICLE_MISSING_BUT_PRESENT_IN_NEIGHBOURS`(severity `notice`, 역전 없음은 스냅샷이라고 단정하지 않음)만 적는다. 다음 버전에도 조문이 없으면(영구 삭제 등) 아무것도 적지 않는다, `SUSPECT_SNAPSHOT_DELETED_PLACEHOLDER`('삭제' 자리표시), `SUSPECT_SNAPSHOT_PARAGRAPHS_DROPPED`(항 수 감소), `SUSPECT_SNAPSHOT_WORDING_FLIP`(A는 B와 다르고 다음 버전은 B와 같음)를 적는다. A 자신의 표시(같거나 더 늦은 날짜)로 설명되는 항 삭제·조문 삭제, 문언이 B와 같은 경우, B에 개정 표시가 없는 경우(예: 전부개정 후 조문 재배열)는 경고하지 않는다. 후자 중 조문 제목이 다르거나 A가 삭제 자리표시인 경우에만 판단하지 않는 `ARTICLE_DIFFERS_FROM_INVERTED_VERSION`(severity `notice`)을 적는다. 조문 미지정 시에는 `ANNOUNCEMENT_ORDER_INVERSION`(notice)만. 기간 조회(`as_of_end`)에서는 연속 버전 a, b, c에서 a와 c가 같고 b만 다를 때, **공포 순서가 뒤집힌 행**(위 근거를 충족하는 경우)만 `..._BETWEEN_IDENTICAL_VERSIONS`로 지목하며(바로 앞의 정상 개정본은 지목하지 않음), 세 행 모두 역전이 없으면 어느 쪽이 틀렸는지 판단하지 않는 `ARTICLE_PATTERN_DIFFERS_BETWEEN_IDENTICAL_VERSIONS`(notice)를 적는다(추가 호출 없음). 추가 업스트림 호출: 역전이 있을 때 +1~2회, 조문 없음 오류 때 최대 +3회.

**기간 조회 상한과 이어받기 (Unreleased):** `article` 지정 시 호출당 개정본 최대 20개(개정본마다 1회 호출), 조문 미지정이면 호출당 최대 100행(추가 호출 없음). 넘으면 `period.truncated`, `remaining_revisions`, `next_cursor`(마지막 반환 시행일)가 오고, 같은 인자에 `period_after=<next_cursor>`를 주면 이어서 반환한다. `period_after`는 법령과 무관한 **시행일 날짜**이며 질의한 법령에 그대로 적용된다(`as_of` ~ `as_of_end` 밖이면 `VALIDATION_ERROR`). 페이지마다: `revision_count` = 이번 호출 반환 수, `total_revisions_in_period` = 전체 기간의 개정본 수(페이지와 무관), `skipped_by_cursor` = 커서 이전 행 수, `remaining_revisions` = 이번 페이지 뒤 남은 수(마지막 페이지는 0). `article_changed_within_period`는 `article_changed_scope: "returned_revisions_only"`; 페이지 경계의 이웃 비교는 하지 않는다.

오류는 `status: error` + `error_code` (VALIDATION_ERROR, ARTICLE_NOT_FOUND, 업스트림 코드). 업스트림 실패는 "없음"으로 보고하지 않는다.
동일 명칭의 구법(다른 법령ID)은 법령구분이 같고 (법률/대통령령/헌법이거나 소관부처가 같을 때)에만 대체한다.

---

## 1.3 영문법령 APIs (2 implemented)

### 1.3.1 영문법령 목록 조회 — `elaw_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=elaw`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: elaw(필수) | 서비스 대상 |
| type | char | 출력 형태 HTML/XML/JSON |
| search | int | 검색범위 (기본: 1 법령명) 2: 본문검색 |
| query | string | 검색을 원하는 질의 (default=*) |
| display | int | 검색된 결과 개수 (default=20, max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| sort | string | 정렬옵션 |
| date | int | 공포일자 검색 |
| efYd | string | 시행일자 범위 검색 |
| org | string | 소관부처별 검색 |
| knd | string | 법령종류 |
| gana | string | 사전식 검색 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=elaw&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=elaw&type=XML&query=insurance
```

---

### 1.3.2 영문법령 본문 조회 — `elaw_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=elaw`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: elaw(필수) | 서비스 대상 |
| type | char | 출력 형태: HTML/XML/JSON |
| ID | char | 법령 ID |
| MST | char | 법령 마스터 번호 |
| LM | string | 법령명 |
| LD | int | 공포일자 |
| LN | int | 공포번호 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=elaw&ID=000744&type=HTML
http://www.law.go.kr/DRF/lawService.do?OC=test&target=elaw&MST=127280&type=XML
```

---

## 1.4 이력 APIs (2 implemented, 1 used internally)

### 1.4.1 법령 변경이력 목록 조회 — `lsHstInf_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lsHstInf`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lsHstInf(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태 HTML/XML/JSON |
| regDt | int(필수) | 법령 변경일 검색 (20150101) |
| org | string | 소관부처별 검색 |
| display | int | 검색된 결과 개수 (default=20 max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?target=lsHstInf&OC=test&regDt=20170726&type=HTML
http://www.law.go.kr/DRF/lawSearch.do?target=lsHstInf&OC=test&regDt=20170726&type=XML
```

**Response Fields:**
| 필드 | 값 | 설명 |
|------|-----|------|
| target | string | 검색서비스 대상 |
| totalCnt | int | 검색건수 |
| page | int | 현재 페이지번호 |
| law id | int | 검색 결과 순번 |
| 법령일련번호 | int | 법령일련번호 |
| 현행연혁코드 | string | 현행연혁코드 |
| 법령명한글 | string | 법령명한글 |
| 법령ID | int | 법령ID |
| 공포일자 | int | 공포일자 |
| 공포번호 | int | 공포번호 |
| 제개정구분명 | string | 제개정구분명 |
| 소관부처코드 | string | 소관부처코드 |
| 소관부처명 | string | 소관부처명 |
| 법령구분명 | string | 법령구분명 |
| 시행일자 | int | 시행일자 |
| 자법타법여부 | string | 자법타법여부 |
| 법령상세링크 | string | 법령상세링크 |

---

### 1.4.2 일자별 조문 개정 이력 목록 조회 — `lsJoHstInf_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lsJoHstInf`

요청변수: `regDt`(조문 개정일), `fromRegDt`/`toRegDt`(기간), `ID`(법령ID), `JO`(6자리), `org`, `page`. 출력: 법령 행(`법령정보`) + `조문정보.jo[]`(조문번호, 변경사유, 조문개정일, 조문시행일, 링크). 업스트림 `display`도 동작함(문서에는 없음).

---

### 1.4.3 조문별 변경 이력 목록 조회 — 공개 도구 없음 (내부 사용)
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lsJoHstInf` (`ID` + `JO` 필수)

`chain_amendment_track`과 `article_amendment_diff` 내부에서 호출합니다.

---

## 1.5 연계 APIs (5 implemented)

### 1.5.1 법령 자치법규 연계 목록 조회 — `lnkLs_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lnkLs`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lnkLs(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| query | string | 법령명에서 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20, max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| sort | string | 정렬옵션 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkLs&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkLs&type=XML&query=자동차관리법
```

---

### 1.5.2 연계 법령별 조례 조문 목록 조회 — `lnkLsOrdJo_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lnkLsOrdJo`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lnkLsOrdJo(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| query | string | 법령명에서 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 |
| page | int | 검색 결과 페이지 |
| sort | string | 정렬옵션 |
| knd | string | 법령종류 (코드제공) |
| JO | int | 조번호 4자리숫자 (0023: 23조) |
| JOBR | int | 조가지번호 2자리숫자 (02: 2) |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkLsOrdJo&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkLsOrdJo&type=XML&knd=002118&JO=0020
```

---

### 1.5.3 연계 법령 소관부처별 목록 조회 — `lnkDep_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lnkDep`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lnkDep(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| display | int | 검색된 결과 개수 |
| page | int | 검색 결과 페이지 |
| org | string(필수) | 소관부처별 검색 |
| sort | string | 정렬옵션 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkDep&org=1400000&type=XML
```

---

### 1.5.4 법령-자치법규 연계현황 조회 — `drlaw_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=drlaw`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: drlaw(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: **HTML만 지원** |
| display | int | 페이지당 행 수 (측정: 지원, 최대 100으로 제한) |
| page | int | 페이지 (측정: 지원, 전체 981행) |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=drlaw&type=HTML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=drlaw&type=HTML&display=100&page=2
```

---

### 1.5.5 위임법령 조회 — `lsDelegated_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lsDelegated`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: lsDelegated(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: XML/JSON (**HTML 미지원**) |
| ID | char | 법령 ID |
| MST | char | 법령 마스터 번호 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=lsDelegated&type=XML&ID=000900
```

---

## 1.6 부가서비스 APIs (6 implemented, 4 not implemented)

### 1.6.1 법령 체계도 목록 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=stmd`

### 1.6.2 법령 체계도 본문 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=stmd`

### 1.6.3 신구법 목록 조회 — `oldAndNew_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=oldAndNew`

### 1.6.4 신구법 본문 조회 — `oldAndNew_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=oldAndNew`

### 1.6.5 3단 비교 목록 조회 — `thdCmp_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=thdCmp`

### 1.6.6 3단 비교 본문 조회 — `thdCmp_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=thdCmp`

### 1.6.7 법률명 약칭 조회 — `lsAbrv_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lsAbrv`

### 1.6.8 삭제 데이터 목록 조회 — `delHst_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=delHst`

### 1.6.9 한눈보기 목록 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=oneView`

### 1.6.10 한눈보기 본문 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=oneView`

---

# 2. 행정규칙 (Administrative Rules) APIs — 4 APIs

## 2.1 행정규칙 목록 조회 — `admrul_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=admrul`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: admrul(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| nw | int | (1: 현행, 2: 연혁, 기본값: 현행) |
| search | int | 검색범위 (기본: 1 행정규칙명) 2: 본문검색 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20, max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| org | string | 소관부처별 검색 |
| knd | string | 행정규칙 종류별 (1=훈령/2=예규/3=고시/4=공고/5=지침/6=기타) |
| gana | string | 사전식 검색 |
| sort | string | 정렬옵션 |
| date | int | 발령일자 |
| prmlYd | string | 발령일자 기간검색 |
| modYd | string | 수정일자 기간검색 |
| nb | int | 발령번호 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=admrul&query=학교&type=HTML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=admrul&date=20250501&type=XML
```

---

## 2.2 행정규칙 본문 조회 — `admrul_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=admrul`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: admrul(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char | 행정규칙 일련번호 |
| LID | char | 행정규칙 ID |
| LM | string | 행정규칙명 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=admrul&ID=62505&type=HTML
http://www.law.go.kr/DRF/lawService.do?OC=test&target=admrul&ID=10000005747&type=XML
```

---

## 2.3 행정규칙 신구법 비교 목록 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=admrulOldAndNew`

## 2.4 행정규칙 신구법 비교 본문 조회 — NOT IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=admrulOldAndNew`

---

# 3. 자치법규 (Local Ordinances) APIs — 3 APIs

## 3.1 자치법규 목록 조회 — `ordin_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=ordin`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: ordin(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태 HTML/XML/JSON |
| nw | int | (1: 현행, 2: 연혁, 기본값: 현행) |
| search | int | 검색범위 (기본: 1 자치법규명) 2: 본문검색 |
| query | string | 검색을 원하는 질의 (defalut=*) |
| display | int | 검색된 결과 개수 (default=20 max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| sort | string | 정렬옵션 |
| date | int | 공포일자 검색 |
| efYd | string | 시행일자 범위 검색 |
| ancYd | string | 공포일자 범위 검색 |
| ancNo | string | 공포번호 범위 검색 |
| nb | int | 공포번호 검색 |
| org | string | 지자체별 도·특별시·광역시 검색 (ex. 서울특별시: org=6110000) |
| sborg | string | 지자체별 시·군·구 검색 (필수값: org) |
| knd | string | 법령종류 (30001-조례/30002-규칙/30003-훈령/30004-예규/30006-기타/30010-고시/30011-의회규칙) |
| rrClsCd | string | 제개정 종류 |
| ordinFd | int | 분류코드별 검색 |
| lsChapNo | string | 법령분야별 검색 |
| gana | string | 사전식 검색 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=ordin&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=ordin&query=청소년&type=JSON
```

**Response Fields:**
| 필드 | 값 | 설명 |
|------|-----|------|
| 자치법규일련번호 | int | 자치법규일련번호 |
| 자치법규명 | string | 자치법규명 |
| 자치법규ID | int | 자치법규ID |
| 공포일자 | string | 공포일자 |
| 공포번호 | string | 공포번호 |
| 제개정구분명 | string | 제개정구분명 |
| 지자체기관명 | string | 지자체기관명 |
| 자치법규종류 | string | 자치법규종류 |
| 시행일자 | string | 시행일자 |
| 자치법규상세링크 | string | 자치법규상세링크 |
| 자치법규분야명 | string | 자치법규분야명 |

---

## 3.2 자치법규 본문 조회 — `ordin_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=ordin`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: ordin(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태 HTML/XML/JSON |
| ID | char | 자치법규 ID (ID 또는 MST 중 하나 필수) |
| MST | char | 자치법규 일련번호 |

LexLink 인자: `id`, `mst`, `oc`, `type` (기본 JSON). 본문이 크다(예: mst=2171833 → 72KB).

**Sample URL:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=ordin&MST=2171833&type=JSON
```

---

## 3.3 자치법규 기준 법령 연계 관련 목록 조회 — `ordinLsCon_search` ✅ IMPLEMENTED (redesigned v2.2.0)
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lnkOrd | lnkLsOrd | lnkOrg`

> 이전 버전은 존재하지 않는 target `ordinLsCon`을 호출해 항상 빈 응답(`raw_content: ""`)을 받았다. 업스트림 가이드의 실제 target은 아래 3종이며, LexLink는 **한 도구에서 정확히 하나의 모드 인자**만 받도록 구현했다. 0개 또는 2개 이상이면 `VALIDATION_ERROR`.

| LexLink 인자 | 업스트림 target | 업스트림 파라미터 | 설명 |
|--------------|-----------------|-------------------|------|
| `query` | `lnkOrd` | `query` | 조례명 검색 (예: "주차장") |
| `law_id` | `lnkLsOrd` | `knd` = 법령ID | 해당 법령을 근거로 한 자치법규 (예: 001823) |
| `org` | `lnkOrg` | `org` | 지자체 코드별 (예: 3270000 부산 동구). 항목에 연계 법령ID/법령명한글 포함 |

공통 파라미터: `OC`, `type`, `display` (default 20, max 100), `page`, `sort` (lasc/ldes, dasc/ddes, nasc/ndes, efasc/efdes — `lnkOrd` 문서 기준).

**Response:** 루트 `OrdinSearch` (org 모드는 `lnkOrgSearch`), 리스트 키 `law`. 항목: 자치법규ID, 자치법규일련번호, 자치법규명, 자치법규종류, 공포일자, 공포번호, 시행일자, 제개정구분명. 본문은 `ordin_service(id=자치법규ID)`.

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkOrd&query=주차장&type=JSON&display=2
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkLsOrd&knd=001823&type=JSON&display=2
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=lnkOrg&org=3270000&type=JSON&display=2
```

---

# 4. 판례·결정례·해석례 (Case Law) APIs — 8 APIs (ALL IMPLEMENTED)

## 4.1 판례 목록 조회 — `prec_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=prec`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: prec(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위. 업스트림 기본은 1(판례명)이나 **LexLink `prec_search`는 키워드 query에 기본 2(본문 전문검색)** 를 보낸다(`query="*"`이면 보내지 않음). 1=판례명, 3=참조판례. 응답의 `search_applied`에 값과 `defaulted`가 나온다 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20, max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| org | string | 법원종류 (대법원:400201, 하위법원:400202) |
| curt | string | 법원명 (대법원, 서울고등법원 등) |
| JO | string | 참조법령명 (형법, 민법 등), "민법 제840조"처럼 조문까지 가능. **`query`를 함께 보내면(`*` 포함) 업스트림은 JO를 무시하고 query를 참조법령명으로 읽는다**(2026-12-13 실측: JO="민법 제840조"+query="*" 176,256건, JO만 367건). LexLink는 `jo`가 있고 `query="*"`이면 query를 보내지 않는다. 가지조문은 "민법 제839조의2"가 0건이고 "민법 제839조의 2"(의 뒤 공백)가 203건(`제839조`와 같은 토큰 일치, 정확 일치 아님, 뒤에 `제1항`을 붙이면 0건)이라 LexLink가 공백 형태로 바꿔 보내고 `notes`·`filters_applied.jo`에 적는다 |
| gana | string | 사전식 검색 |
| sort | string | 정렬옵션 (기본: ddes) |
| date | int | 선고일자 |
| prncYd | string | 선고일자 검색 |
| nb | string | 사건번호 |
| datSrcNm | string | 데이터출처명 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=prec&type=XML&query=담보권
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=prec&type=HTML&query=담보권&curt=대법원
```

**LexLink `prec_search` 동작 (2026-11-20, 라이브 확인)**
- **기본 검색범위는 본문(`search=2`).** 사건명(`search=1`) 기본에서는 쟁점어가 거의 0건이었다(가사 쟁점어 93개 중 91개가 0건, legal-research exp 012). `search=1`/`3`을 명시하면 그대로 쓴다. 전문·참조판례 검색은 업스트림 순서(선고일 내림차순)를 유지하고, 사건명 관련도 재정렬은 `search=1`일 때만 한다.
- **사건번호 하나만 `query`로 넣으면 `nb`로 라우팅**(`nb`가 없고 `search`가 생략·1일 때): `query="63다131"`은 사건명 검색이 무관한 약 99행을 돌려주지만 `nb`는 1건이다. 응답에 `query_routed_to_nb: true`, `routed_nb`, 안내 `notes`가 붙는다. `63다131 손해배상`, `"63다131"`(따옴표 인용 검색), `94므1713, 1720`, `search=2/3`는 라우팅하지 않는다.
- **`case_type`(사건종류)**: 업스트림에 사건종류 변수가 없다(알 수 없는 변수는 무시됨; `org`는 법원종류 400201/400202뿐, `curt`는 법원명). 행에는 `사건종류명`/`사건종류코드`가 있다(민사 400101, 형사 400102, 가사 400103, 특허 400106, 일반행정 400107, 세무 400108). `case_type`은 LexLink가 업스트림 한 쪽(100행)을 받아 거르는 후처리다: `page`는 100행 단위 쪽이고 `display`는 무시되며 `totalCnt`는 거르기 전 건수다. `case_type_filter`에 `rows_before_filter`/`rows_after_filter`/`upstream_total`이 나온다(예: 가사 쟁점어 100행 중 22행). 남은 행이 적어도 다음 쪽에 더 있을 수 있다. `type=JSON`만 된다. 가사 법원명(`curt=서울가정법원`)과 함께 쓰면 좁히기 쉽다.
- **같은 사건번호·선고일자·법원명 묶음**: 업스트림은 같은 번호·날짜·법원의 행을 다른 판례일련번호로 여러 번 돌려주기도 한다(92므68 = 602511/123909, 93스6 = 604435/189896/603259). 데이터출처가 다른 사본일 수 있어(예 2024두67238: 대법원 vs 지방세법령정보시스템) 본문·판시사항·판결유형·사건종류가 다를 수 있다. `ranked_data`는 그룹당 한 행(데이터출처명 `대법원` 우선, 다음으로 판시사항이 있는 행, 아니면 업스트림 순서)만 두고 `same_case_ids`에 나머지 번호를 적는다. `duplicate_groups[].members`는 모든 번호의 데이터출처명·판결유형·사건종류명·사건명과 대표 행과 다른 필드(`differs_from_representative`)를 담고, `rows_before_grouping`은 묶기 전 행 수다. `rank`에 빈 번호가 생기고 한 쪽이 `display`보다 적을 수 있다. `raw_content`(있으면)는 업스트림 행 그대로다. 같은 쪽 안에서만 비교한다. 어느 번호를 읽었는지 기록할 것.
- **선고일자 경고**: 선고일자의 연도가 사건번호 연도보다 앞서면(2024므14761, 판례일련번호 609449, 선고일자 2023.12.26) 행에 `date_warning`, 결과에 `date_warning_rows`가 붙는다. 사건번호 연도는 두 자리(63다131 = 1963)와 단기(4294민상1350 = 1961)를 환산한다. `prec_service`는 같은 검사에 더해 본문 `【원심판결】` 뒤의 첫 날짜보다 선고일자가 앞서면 `warnings`에 `date_before_lower_court`를 단다. 업스트림 값은 바꾸지 않는다.

---

## 4.2 판례 본문 조회 — `prec_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=prec`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: prec(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON (* 국세청 판례는 HTML만 가능) |
| ID | char(필수) | 판례 일련번호 |
| LM | string | 판례명 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=prec&ID=228541&type=HTML
http://www.law.go.kr/DRF/lawService.do?OC=test&target=prec&ID=228541&type=XML
```

### 변경 여부 함께 확인 (`check_overruled`)

`prec_service(id, check_overruled=true)`는 응답에 `overruled_check`를 붙인다(기본 false: 응답과 업스트림 호출 수 불변). `prec_status`와 같은 코드(`run_overruled_check` → `run_prec_status`, id 기준)를 쓰므로 호출이 통상 7회(최대 약 18회) 늘어난다.

| 필드 | 설명 |
|------|------|
| `verdict` | `overruled_found` / `possible_overruling_needs_review` / `not_found_in_scan` / `incomplete_search` / `unknown`(사건번호가 색인에 없음) / `unverifiable`(확인 실패, `error` 포함) |
| `evidence_confidence`, `partial` | 근거 문장의 최고 신뢰도(high/medium/low, 근거가 없으면 null; 판정의 확신도가 아님), 스캔이 부분적인지(목록 잘림, 읽지 못한 후보 등) |
| `overruling_cases` | 변경 판결 목록: `case_number`, `id`, `decision_date`, `quote`(원문 그대로), `evidence`, `confidence` |
| `upstream_calls`, `max_scan`, `searched_scope`, `note` | 논리적 호출 수(캐시 적중 포함)와 스캔 한계. `not_found_in_scan`은 읽은 후보에 대한 결과이고, 하급심 파기·헌재 결정·법령 개정은 따로 확인한다 |

전체 30초 제한(대기와 작업 모두, 최악 약 30초 추가 지연)을 넘으면 `incomplete_search`·`partial: true`이고 작업은 다음 업스트림 호출 전에 멈춘다. 동시 확인은 4건까지이며 초과분은 대기 없이 즉시 `incomplete_search`이며, 응답 뒤에도 진행 중인 호출이 끝날 때까지(클라이언트 제한 약 60초까지) 자리가 유지될 수 있다. 기본 조회가 오류이면 `overruled_check`는 붙지 않는다. 모든 결과(`unverifiable` 포함)가 같은 키를 가진다. 확인이 실패해도 판례 본문은 그대로 오고 `overruled_check.verdict`만 `unverifiable`이 된다. 모든 `sections` 모드에서 동작하며, `offset`/`max_chars` 쪽 단위 조회에서는 첫 쪽(offset 생략 또는 0)에만 붙는다.

### 판례 변경 데이터셋 (`dataset_check`, #98·#132)

서버 환경변수 `LEXLINK_OVERRULE_GRAPH`가 읽을 수 있는 JSONL 파일을 가리킬 때만 `prec_status`, `prec_service(check_overruled)`의 `overruled_check`, `citation_verdicts`의 `overruled`에 `dataset_check`가 붙는다(없으면 키 자체가 없음). 로컬 조회라 업스트림 호출은 늘지 않는다. 초안(변호사 미검수, AI 추출) 보조 근거이며 데이터셋만으로 "변경됨"을 정하지 않는다.

| 필드 | 설명 |
|------|------|
| `status` | `agrees` / `agrees_unmatched` / `agrees_different_overruling`(verified 간선과 라이브 변경 확인이 함께) / `dataset_only`(verified 간선, 라이브는 못 찾음) / `dataset_needs_check`(#132: verified·conflict 없이 single_source·manual 간선만 있고 라이브는 못 찾음) / `live_only`(verified 간선 없이 라이브만 변경 확인; 확인 필요 간선이 있어도 이 값) / `conflict_in_dataset`(verified 없이 conflict 간선; 확인 필요 간선이 섞여도 이 값) / `not_in_dataset` |
| `grade` | #132. `verified` / `needs_check`(확인 필요: single_source·manual) / `conflict` / null(간선 없음). 우선순위 verified > conflict > needs_check(`status`와 같음) |
| `needs_check_edges`, `statement` | #132. 확인 필요 간선 수. verified 간선이 없고 확인 필요 간선이 있으면 `statement`에 "검증되지 않은 간선(종류별 건수, 데이터셋이 변경 판결로 추정한 것)이 있으며 이 간선만으로 변경 여부를 정하지 않으니 원문을 확인하라"는 문장(conflict 간선이 함께 있어도), 아니면 null. 수동 간선이 있으면 tags에 따라 "판결문에 '변경·폐기' 표현 없음"(`wording_not_overrule`), "대상 목록이 '등'으로 열려 있음"(`list_open`)과 "변호사 검토 전"을 덧붙임 |
| `edges[]` | `overruling {case_no, decided_on, en_banc, prec_seq?}`(`prec_seq`: 변경한 판결의 판례일련번호, 데이터셋 줄에 0으로 시작하지 않는 1~12자리 숫자가 있을 때만, #159), `scope`, `quote`(400자; 수동 간선은 종래 판결의 효력을 부정하는 문장), `quote_span {field, start, end}`(없으면 null), `status`(`verified`/`manual`/`single_source`/`conflict` 순으로 정렬), `sources`(5개, 문자열 200자), `dataset_version`. #132에서 더함: `grade`, `grade_reason`(`both_paths` / `declaration_only`(변경 선언 문장만) / `reference_only`(참조판례 (변경) 표시만) / `single_source`(경로 정보 없음) / `manual` / `conflict`), `edge_id`, `method`, `paths`, `tags`(12개, 60자), manual 간선만 `manual {by, decided_on, basis, basis_quote, basis_span {field, start, end}, note}` |
| `dataset_version`, `blocked_edges`, `dataset_has_conflict`, `note` | `blocked_edges`(#132): 차단 목록(`LEXLINK_OVERRULE_GRAPH_BLOCK`)으로 로드에서 뺀 간선 수(파일 전체 기준). 차단 목록이 없으면 null |

`citation_verdicts`: `dataset_only`이고 라이브가 변경을 못 찾으면 `ambiguous` + `dataset_overruled_live_unconfirmed`, verified 간선 없이 `needs_check_edges > 0`이면 `ambiguous` + `dataset_unverified_edge`(#132; 상태가 `conflict_in_dataset`이어도 같고, `overruled`가 되지 않음). conflict 간선만 있으면 판정을 바꾸지 않는다. 라이브 확인이 실패하면 두 경우 모두 사유만 붙고 `unverifiable`을 유지한다. 라이브와 verified 간선이 같은 변경 판결이면 `dataset_corroborates_overruling`, 다르면 `dataset_names_different_overruling`(판정은 라이브 근거로 `overruled`).

데이터셋 파일: 한 줄에 간선 하나, 필수 필드는 변경된 사건번호(`overruled.case_no_list`/`case_no_raw`/`case_no`), `overruling.case_no`, `status`. 알 수 없는 `status`(이후 버전의 새 값)는 건너뛰고 값별로 세어 로드마다 한 번 경고한다. 차단 목록은 `edge_id`를 한 줄에 하나 적은 텍스트 파일(`#` 뒤는 주석, `utf-8-sig`)이며, 주석이 아닌 줄은 모두 `ovr-` + 16자리 hex 하나여야 한다. 설정했는데 읽을 수 없거나 형식이 틀리면(쉼표 목록, 따옴표, JSON 배열, 한 줄에 ID 둘) 틀린 간선을 내보내지 않도록 데이터셋을 끈다. 그래프에 없는 목록 ID는 WARNING 로그. 두 파일 모두 바뀌면(mtime·크기) 다음 조회에서 다시 읽는다.

### 크기 인식 응답 (`sections`, `offset`, `max_chars`)

대상: `prec_service`(본문 필드 판례내용), `detc_service`(전문), `expc_service`(이유), `decc_service`(이유), `law_service`, `eflaw_service`. 모든 길이는 **글자(유니코드 코드포인트)** 단위이며 바이트가 아니다. LexAgent는 도구 결과를 24,000자로 제한하므로 긴 판결(30k~110k자)은 나누어 받는다.

| `sections` | 판례 도구 | 법령 도구 |
|---|---|---|
| 생략 | 본문 20,000자 이하: 전문(종전과 동일). 초과: brief | `jo` 지정: 종전과 동일. `jo` 없음: 조문 전체 글자 수 20,000자 이하면 전체(보내는 응답이 45,000자를 넘으면 `full`처럼 첫 쪽, #161), 초과면 brief(목차) |
| `summary` | 본문 제외 + 크기 필드 | `VALIDATION_ERROR` |
| `brief` | 축약본 | 기본정보 + 목차(`jo`가 있으면 목차 + 그 조문) |
| `full` | 종전과 동일한 전문(쪽 나누기 인자 없을 때) | 보내는 응답이 45,000자 이하면 종전과 동일. 넘으면 첫 쪽(#161, 아래). `max_chars=0`이면 항상 전체 |

- `offset`(0 이상 정수), `max_chars`(1000~24000, 기본 20000; 법령 도구는 `0` = 전체, #161): 범위 밖은 `VALIDATION_ERROR`. 판례는 `sections`가 `full`/생략일 때만(`summary`/`brief`와는 오류), `type=JSON`에서만 쓴다. 한 쪽은 `offset`부터 최대 `max_chars`자를 문단 경계(`<br/>`, 줄바꿈, 문장 끝 순)에서 끊고, 본문 필드 맨 앞에 `[판례내용 {시작}~{끝}자 / 전체 {T}자 · {구간}]` 줄을 붙인다. `구간`은 다수의견/반대의견/별개의견/보충의견(필요하면 이름)/불명. 다른 필드(판시사항 등)는 첫 쪽에만 있고, 마지막 쪽이 아니면 최상위 `next_offset`(다음 `offset`)이 있다. 법령은 `offset`이 조문단위 순번이고 `brief`에서는 목차 항목 순번이다.
- brief(판례): 본문 외 필드 전부 + 배너(`[축약본 · 전문 N자 중 M자 · …]`) + 주문 블록 + 앞 6,000자 + `[…중략 N자…]` + 다수의견 끝 3,000자. 다수의견이 9,000자 이하면 통째로. 반대·별개·보충의견은 생략하며 종결 문장("이 판결에는 … 관여 법관의 의견이 일치…")이 없으면 뒤 조각도 뺀다.
- brief(법령): `lexlink_toc`는 조문단위당 문자열 한 줄(원문 표기): `제750조(불법행위의 내용)`, `제839조의2(재산분할청구권)`, 장·편 제목 행은 원문 제목(`제3편 채권`), 삭제 조문은 원문 표기(`제7조 삭제 <날짜>`). `toc_total`, `notice`도 준다. 같은 안내가 `raw_content`의 `법령.lexlink_notice`(기본정보 바로 뒤)에도 있다. 목차 한 쪽의 직렬화 길이(`json.dumps(리스트, ensure_ascii=False)`)가 `max_chars` 이내가 되도록 `offset`/`next_offset`으로 나눈다(민법 규모 약 1,200줄은 1~2쪽). 목차 `offset`이 항목 수 이상이면 `VALIDATION_ERROR`. 목차를 나눴으면 `truncated_detail`에 `lexlink_toc` 항목이 붙는다. **22K 맞춤(#119):** `max_chars` 없이 받은 목차 쪽(`sections` 생략의 자동 목차, `jo` 없는 `sections="brief"`)은 보내는 모양(pretty JSON, `statement` 포함)이 `LEXLINK_SEARCH_MAX_CHARS`(22,000자)를 넘으면 그 안에 드는 가장 큰 쪽으로 앞에서 끊고, 맨 앞(`statement` 다음)에 `size_note`(담은 범위, 다음 호출 `sections="brief", offset=N`, 조문 하나는 `jo`, 본문은 `sections="full"`과 `offset`/`max_chars`)를 붙인다. 빠지는 항목은 없다(`next_offset`으로 이어 받음). 이미 22,000자 이내인 응답과 `max_chars`를 준 호출, 한도를 끈 경우(`off`)는 그대로다. 자동 목차(`sections` 생략)의 이어 받기 안내(`notice`, `lexlink_notice`, `statement`)는 `sections="brief", offset=N`이다: `sections` 없이 `offset`만 주면 조문단위 쪽이 온다. 실측(2026-12-16): 민법·상법 기본 호출 첫 쪽 21,989~22,000자, 2쪽.
- 법령 쪽 나누기: 첫 쪽의 부칙·별표 등 비조문 키는 쪽 예산(`max_chars`)에 조문 하나와 함께 들어갈 때만 포함하고(포함하면 예산에서 뺀다), 아니면 생략하고 `truncated_detail`에 `sections="full", max_chars=0(전체 N자, 클라이언트 한도를 넘을 수 있음)으로만 받을 수 있음`이라고 적는다(#161 전에는 `sections="full"`(쪽 나누기 없이)). `truncated_note` 끝 문장도 `sections="full", max_chars=0이면 전체(N자, 클라이언트 한도를 넘을 수 있음)를 한 번에 받습니다.`이다. N은 `max_chars=0` 호출이 보내는 크기다(`statement`, 22,000자를 넘을 때의 `size_note` 포함). 큰 법령의 부칙·개정문·제개정이유는 클라이언트 한도 안에서 받을 길이 아직 없다(별표만 `annex_as_of`).
- 법령 쪽의 응답 크기(#161): `max_chars`는 조문 글자만 세지만 쪽은 `raw_content`(조문단위마다 메타데이터 키가 붙은 업스트림 JSON을 이스케이프한 문자열)와 다른 필드를 함께 싣는다. 그래서 `max_chars=24000` 쪽이 49,000~58,000자가 되기도 했다(실측 2026-12-31: eflaw mst=238603 첫 쪽 57,966자). 이제 보내는 응답(pretty JSON, `statement` 포함)이 `LEXLINK_SEARCH_HARD_MAX_CHARS`(45,000자) - 1,000자(뒤에 붙는 `size_note` 자리) 이내가 되도록 쪽을 앞에서 끝낸다(조문단위 통째, 최소 1개; 조문 하나도 부칙·별표와 함께 들지 않으면 부칙·별표를 먼저 뺀다). `raw_content`는 그대로 쪽 본문이고 유효한 JSON 문자열이다(빼지 않음: 조문 응답(#102)과 달리 쪽 본문을 담은 다른 필드가 없다). 필드 이름과 `next_offset`의 뜻(다음 조문단위 순번)은 같고, 보내는 크기가 44,000자 이하이던 쪽은 경계가 같다. 0부터 `next_offset`을 따라가면 모든 조문단위가 순서대로 한 번씩 온다. 조문단위 하나가 한도보다 크면 그 하나만 싣는다(자르지 않음). 한도를 끄면(`off`) 쪽은 `max_chars`만으로 정한다.
- 쪽 인자 없는 법령 본문(#161, 결정 A 2026-12-31): `sections="full"`, 또는 `sections` 생략에 조문 글자 수 20,000자 이하(전체를 주는 경우)에서 `jo` 없이 보내는 응답(`statement`와 22,000자를 넘을 때의 `size_note` 포함)이 45,000자를 넘으면, 전체 대신 `offset=0`, 기본 쪽 크기(20,000)로 부른 것과 같은 첫 쪽을 준다(같은 키·같은 순서·같은 값·같은 `statement`, `size_note`만 다름). `size_note`:
  - 다음 쪽이 있으면 `법령 전체가 N자로 크기 기준(45,000자)을 넘어 첫 쪽(offset=0, max_chars=20000)만 실었습니다. 이어 받기: offset=K, max_chars=20000.`
  - 조문이 한 쪽에 다 들면(부칙·별표 때문에 넘은 경우) `법령 전체가 N자로 크기 기준(45,000자)을 넘어 조문만 한 쪽(offset=0, max_chars=20000과 같음)에 실었습니다.` 이때 `statement`는 `조문 본문 전체(M자, 한 쪽)`이다.
  - 부칙·별표를 뺐으면 `부칙·별표 등 조문 외 부분은 생략함(truncated_detail 참조, 별표는 dropped_annexes의 annex_as_of로 하나씩).`
  - 끝은 `조문 하나는 jo, 전체(N자, 클라이언트 한도를 넘을 수 있음)를 한 번에 받으려면 sections="full", max_chars=0.`
  - #155 별표 안내(`dropped_annexes` 등)도 그대로 붙는다. 45,000자 이하인 법령은 종전과 바이트까지 같다. `type="XML"`(또는 HTML) 응답은 상한을 적용하지 않는다(쪽 나누기가 JSON 전용).
  - 실측(2026-12-31): eflaw mst=230855 `full` 874,025 -> 43,777자, law mst=230623 `full` 647,021 -> 43,733자, 근로기준법 시행규칙 `sections` 생략(조문 6,031자, 별표 큼) 219,592 -> 15,796자.
- 전체를 한 번에(`max_chars=0` 또는 `"0"`, 법령만): 종전 `sections="full"`(쪽 인자 없음)과 같은 응답(22,000자를 넘으면 종전 `size_note`). `sections`를 생략해도 `full`로 본다. `offset`이나 `sections="brief"`와 함께 주면 `VALIDATION_ERROR`. 판례 도구의 `max_chars`는 종전대로 1000~24000. `type="XML"`에서도 받는다. `elaw_service`에는 크기 인자가 없어 바뀌지 않았다.
- 법령 쪽 나누기와 `SLIM_RESPONSE`(#84): 조문단위 쪽과 목차(`lexlink_toc`) 쪽은 크기 제한이 쪽의 항목을 하나도 자르지 않을 때까지 항목 단위로 더 줄인다. `next_offset`은 `offset` + 이 쪽의 항목 수이므로, 0부터 `next_offset`을 따라가면 모든 조문단위·목차 항목이 순서대로 한 번씩 온다(쪽 수는 `max_chars`만으로 나눌 때보다 많을 수 있다). 쪽은 최종 응답 모양으로 잰다: `jo`가 있으면 뒤에 붙는 #64 필드(`statement`, `article`, `deleted_units`, `source_url`)까지 넣는다. 조문단위 하나가 한도보다 크면 그 조문은 크기 제한이 자르고(`truncated_fields`), 다음 쪽은 그다음 조문에서 시작한다(그 조문은 `law_josub`/`eflaw_josub`에 `jo`와 `hang`을 주어 항 단위로 받는다). `SLIM_RESPONSE`가 없으면 쪽은 `max_chars`만으로 정한다.
- 쪽 예산(판례): 첫 쪽에서 본문 외 필드 + 머리줄 + 본문 조각이 `max_chars` 안에 들도록 본문 조각을 줄인다. 본문은 최소 1,000자를 보장하므로 **본문 외 필드만으로 `max_chars`를 넘는 경우에만** 첫 쪽이 `max_chars`를 넘을 수 있다(`truncated_note`에 표시). `SLIM_RESPONSE`에서는 SLIM 단계가 쪽을 자르지 않도록 쪽을 더 줄여 `next_offset`과 머리줄이 실제 내용과 맞는다. brief는 전체(본문 외 필드 + 배너 + 본문)가 24,000자 이내가 되도록 앞 조각, 뒤 조각, 그래도 넘으면 주문(`[…주문 중략 N자…]`)을 차례로 줄이며 배너가 이를 밝힌다.
- 구간 표기: 대법원 판결은 다수의견/반대의견/별개의견/보충의견/불명, 종결 문장이 없으면 반대·별개·보충의견 비슷한 줄 이후는 `불명`(`full_opinions: null`, 뒤 조각 생략). 헌재 전문(`detc_service`)은 재판관 의견을 나누지 않는다: 본문에 재판관 의견 언급이 있으면 `full_opinions: null`, 뒤 조각 생략, 배너에 "재판관 의견 구간을 나누지 않음", 머리 조각은 첫 의견 머리줄(`N. 재판관 …의견`)에서 끊고 쪽 머리줄은 `의견 미구분`이다(언급이 "일치된 의견"뿐이면 의견 없음으로 본다). 법령해석례·행정심판례(`expc`/`decc`)는 의견이 없어 `본문`이다.
- 크기 필드(최상위, summary·brief·자동 brief·쪽 나누기 결과): `full_chars`(전문 전체 글자), `full_body_chars`(본문, 법령은 전 조문 글자), `full_opinions`(없음: 별개의견 언급 없음 / 객체 `{"반대의견": n, "별개의견": n, "보충의견": n, "chars": 다수의견 끝 이후 글자 수}` / `null`: 언급은 있으나 구간을 특정 못함).
- 생략이 있으면 `truncated: true`, `truncated_fields`, `truncated_note`, `truncated_detail: [{"field", "original_chars", "shown_chars"}]`(의견을 뺐으면 `separate_opinions_omitted: true`).
- 예(쪽 나누기): `prec_service(id="228541", sections="full", max_chars=20000)` → `next_offset`을 `offset`으로 넘겨 반복.
- 캐시는 전체 응답을 담고 brief·summary·쪽은 사본에서 만든다. `SLIM_RESPONSE`는 그 뒤에 적용된다.

---

## 4.3 헌재결정례 목록 조회 — `detc_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=detc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: detc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위 (업스트림 기본: 1 헌재결정례명, LexLink 기본: 키워드 질의는 2) 2: 본문검색 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 |
| page | int | 검색 결과 페이지 |
| gana | string | 사전식 검색 |
| sort | string | 정렬옵션 |
| date | int | 종국일자 |
| edYd | string | 종국일자 기간 검색 |
| nb | int | 사건번호 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=detc&type=XML&query=벌금
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=detc&type=HTML&date=20150210
```

---

**LexLink `detc_search` 동작 (2026-11-21 기본값 변경, `prec_search`와 같은 규칙)**
- **기본 검색범위는 본문(`search=2`).** 쟁점어는 결정명에 거의 없다(실험 020, 870회 검색: 쟁점어 hit@20 0.00 → 0.82). `search=1`을 명시하면 결정명 검색을 그대로 쓴다. `query="*"`(목록·필터 호출)는 검색범위를 보내지 않는다. 응답에 `search_applied: {"search": n, "scope": "...", "defaulted": bool}`가 붙는다.
- 사건명(안건명) 관련도 재정렬은 `search=1`이고 `sort`가 없을 때만 한다. 본문 검색(`search=2`)은 업스트림 순서(관련도 순; 날짜순 아님)를 유지한다.
- **사건번호 하나만 `query`로 넣으면 `nb`로 라우팅**(`nb`가 없고 `search`가 생략·1일 때): `query="2013헌바1"`(공백은 제거)는 `query="*"`와 `nb`로 바뀌어 조회된다(detc는 `nb`와 `query`를 함께 받지 않음). 응답에 `query_routed_to_nb: true`, `routed_nb`, 안내 `notes`가 붙고 0건이면 `hints`가 붙는다. `nb`는 업스트림에서 접두 일치다. 따옴표 구문(`"2013헌바1"`), 섞인 문장, 명시적 `search=2`는 라우팅하지 않는다.

## 4.4 헌재결정례 본문 조회 — `detc_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=detc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: detc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char(필수) | 헌재결정례 일련번호 |
| LM | string | 헌재결정례명 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=detc&ID=58386&type=HTML
```

---

## 4.5 법령해석례 목록 조회 — `expc_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=expc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: expc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위 (업스트림 기본: 1 법령해석례명, LexLink 기본: 키워드 질의는 2) 2: 본문검색 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 |
| page | int | 검색 결과 페이지 |
| inq | string | 질의기관 |
| rpl | int | 회신기관 |
| gana | string | 사전식 검색 |
| itmno | int | 안건번호 (13-0217 → 130217) |
| regYd | string | 등록일자 검색 |
| explYd | string | 해석일자 검색 |
| sort | string | 정렬옵션 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=expc&type=XML&query=임차
```

---

**LexLink `expc_search` 동작 (2026-11-21 기본값 변경, `prec_search`와 같은 규칙)**
- **기본 검색범위는 본문(`search=2`).** 쟁점어는 안건명에 거의 없다(실험 020, 870회 검색: 쟁점어 hit@20 0.22 → 0.79). `search=1`을 명시하면 안건명 검색을 그대로 쓴다. `query="*"`(목록·필터 호출)는 검색범위를 보내지 않는다. 응답에 `search_applied: {"search": n, "scope": "...", "defaulted": bool}`가 붙는다.
- 사건명(안건명) 관련도 재정렬은 `search=1`이고 `sort`가 없을 때만 한다. 본문 검색(`search=2`)은 업스트림 순서(관련도 순; 날짜순 아님)를 유지한다.
- 사건번호 변수가 없으므로 사건번호 라우팅은 하지 않는다.

## 4.6 법령해석례 본문 조회 — `expc_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=expc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: expc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | int(필수) | 법령해석례 일련번호 |
| LM | string | 법령해석례명 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=expc&ID=334617&type=HTML
```

---

## 4.7 행정심판례 목록 조회 — `decc_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=decc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: decc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위 (업스트림 기본: 1 행정심판례명, LexLink 기본: 키워드 질의는 2) 2: 본문검색 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 |
| page | int | 검색 결과 페이지 |
| cls | string | 재결례유형 |
| gana | string | 사전식 검색 |
| date | int | 의결일자 |
| dpaYd | string | 처분일자 검색 |
| rslYd | string | 의결일자 검색 |
| sort | string | 정렬옵션 |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=decc&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=decc&type=XML&gana=ga
```

---

**LexLink `decc_search` 동작 (2026-11-21 기본값 변경, `prec_search`와 같은 규칙)**
- **기본 검색범위는 본문(`search=2`).** 쟁점어는 사건명에 거의 없다(실험 020, 870회 검색: 쟁점어 hit@20 0.01 → 0.42). `search=1`을 명시하면 사건명 검색을 그대로 쓴다. `query="*"`(목록·필터 호출)는 검색범위를 보내지 않는다. 응답에 `search_applied: {"search": n, "scope": "...", "defaulted": bool}`가 붙는다.
- 사건명(안건명) 관련도 재정렬은 `search=1`이고 `sort`가 없을 때만 한다. 본문 검색(`search=2`)은 업스트림 순서(관련도 순; 날짜순 아님)를 유지한다.
- 사건번호 변수가 없으므로 사건번호 라우팅은 하지 않는다.

## 4.8 행정심판례 본문 조회 — `decc_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=decc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: decc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| ID | char(필수) | 행정심판례 일련번호 |
| LM | string | 행정심판례명 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawService.do?OC=test&target=decc&ID=243263&type=HTML
```

---

# 5. 위원회 결정문 (Committee Decisions) APIs — 24 APIs (2 parametric tools implemented)

## 5.1 개인정보보호위원회 결정문 목록 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=ppc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string(필수) | 서비스 대상 (개인정보보호위원회: ppc) |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위 (1: 안건명, 2: 본문검색) |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20 max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| gana | string | 사전식 검색 |
| sort | string | 정렬옵션 (lasc/ldes/dasc/ddes/nasc/ndes) |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
https://www.law.go.kr/DRF/lawSearch.do?OC=test&target=ppc&type=HTML
https://www.law.go.kr/DRF/lawSearch.do?OC=test&target=ppc&type=XML
```

**Response Fields:**
| 필드 | 값 | 설명 |
|------|-----|------|
| target | string | 검색서비스 대상 |
| 키워드 | string | 검색 단어 |
| section | string | 검색범위 |
| totalCnt | int | 검색 건수 |
| page | int | 현재 페이지번호 |
| 기관명 | string | 위원회명 |
| ppc id | int | 검색 결과 순번 |
| 결정문일련번호 | int | 결정문 일련번호 |
| 안건명 | string | 안건명 |
| 의안번호 | string | 의안번호 |
| 회의종류 | string | 회의종류 |
| 결정구분 | string | 결정구분 |
| 의결일 | string | 의결일 |
| 결정문상세링크 | string | 결정문 상세링크 |

---

## 5.2-5.24 Other Committee Decision APIs

All 12 committees follow the same API pattern:

| Committee | target (목록) | target (본문) |
|-----------|---------------|---------------|
| 개인정보보호위원회 | ppc | ppc |
| 고용보험심사위원회 | eiac | eiac |
| 공정거래위원회 | ftc | ftc |
| 국민권익위원회 | acr | acr |
| 금융위원회 | fsc | fsc |
| 노동위원회 | nlrc | nlrc |
| 방송미디어통신위원회 | kcc | kcc |
| 산업재해보상보험재심사위원회 | iaciac | iaciac |
| 중앙토지수용위원회 | oclt | oclt |
| 중앙환경분쟁조정위원회 | ecc | ecc |
| 증권선물위원회 | sfc | sfc |
| 국가인권위원회 | nhrck | nhrck |

---

# 6. 조약 (Treaties) APIs — 2 APIs (ALL IMPLEMENTED)

## 6.1 조약 목록 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=trty`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: trty(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위 (기본: 1 조약명) 2: 조약본문 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20 max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| gana | string | 사전식 검색 |
| eftYd | string | 발효일자 검색 (20090101~20090130) |
| concYd | string | 체결일자 검색 (20090101~20090130) |
| cls | int | 1: 양자조약, 2: 다자조약 |
| natCd | int | 국가코드 |
| sort | string | 정렬옵션 (lasc/ldes/dasc/ddes/nasc/ndes/rasc/rdes) |
| popYn | string | 상세화면 팝업창 여부 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=trty&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=trty&type=XML&cls=2
```

**Response Fields:**
| 필드 | 값 | 설명 |
|------|-----|------|
| target | string | 검색 대상 |
| 키워드 | string | 키워드 |
| section | string | 검색범위 |
| totalCnt | int | 검색결과갯수 |
| page | int | 출력페이지 |
| trty id | int | 검색결과번호 |
| 조약일련번호 | int | 조약일련번호 |
| 조약명 | string | 조약명 |
| 조약구분코드 | string | 조약구분코드 |
| 조약구분명 | string | 조약구분명 |
| 발효일자 | string | 발효일자 |
| 서명일자 | string | 서명일자 |
| 관보게제일자 | string | 관보게제일자 |
| 조약번호 | int | 조약번호 |
| 국가번호 | int | 국가번호 |
| 조약상세링크 | string | 조약상세링크 |

---

## 6.2 조약 본문 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=trty`

---

# 7. 별표·서식 (Tables & Forms) APIs — 3 APIs (1 implemented)

## 7.1 법령 별표·서식 목록 조회 — `licbyl_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=licbyl` (본문 API 없음; 목록의 링크가 파일/상세 페이지)

## 7.2 행정규칙 별표·서식 목록 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=admrulByl`

## 7.3 자치법규 별표·서식 목록 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=ordinByl`

---

# 8. 학칙·공단·공공기관 APIs — 2 APIs (NOT IMPLEMENTED)

## 8.1 학칙·공단·공공기관 목록 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=schlPubRul`

## 8.2 학칙·공단·공공기관 본문 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=schlPubRul`

---

# 9. 법령용어 (Legal Terms) APIs — 2 APIs

## 9.1 법령 용어 목록 조회 — `lstrm_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lstrm` (AI 조회 `lstrmAI`와 다른 사전 API)

## 9.2 법령 용어 본문 조회 — `lstrm_service` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lstrm` (`query`=정확한 용어; 서버는 XML로 호출)

---

# 10. 모바일 (Mobile) APIs — 22 APIs (NOT IMPLEMENTED)

> **Note:** Mobile APIs mirror the main APIs with mobile-optimized responses. Not implemented due to redundancy.

| API | target |
|-----|--------|
| 법령 목록 조회 | mobLs |
| 법령 본문 조회 | mobLs |
| 행정규칙 목록 조회 | mobAdmrul |
| 행정규칙 본문 조회 | mobAdmrul |
| 자치법규 목록 조회 | mobOrdin |
| 자치법규 본문 조회 | mobOrdin |
| 판례 목록 조회 | mobPrec |
| 판례 본문 조회 | mobPrec |
| 헌재결정례 목록 조회 | mobDetc |
| 헌재결정례 본문 조회 | mobDetc |
| 법령해석례 목록 조회 | mobExpc |
| 법령해석례 본문 조회 | mobExpc |
| 행정심판례 목록 조회 | mobDecc |
| 행정심판례 본문 조회 | mobDecc |
| 조약 목록 조회 | mobTrty |
| 조약 본문 조회 | mobTrty |
| 법령 별표·서식 목록 조회 | mobLsByl |
| 행정규칙 별표·서식 목록 조회 | mobAdmrulByl |
| 자치법규 별표·서식 목록 조회 | mobOrdinByl |
| 법령 용어 목록 조회 | mobLsTrm |

---

# 11. 맞춤형 (Customized) APIs — 6 APIs (NOT IMPLEMENTED)

| API | target |
|-----|--------|
| 맞춤형 법령 목록 조회 | custLs |
| 맞춤형 법령 조문 목록 조회 | custLsJo |
| 맞춤형 행정규칙 목록 조회 | custAdmrul |
| 맞춤형 행정규칙 조문 목록 조회 | custAdmrulJo |
| 맞춤형 자치법규 목록 조회 | custOrdin |
| 맞춤형 자치법규 조문 목록 조회 | custOrdinJo |

---

# 12. 법령정보 지식베이스 (Knowledge Base) APIs — 9 APIs (ALL IMPLEMENTED)

## 12.1 법령용어 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lstrmAI`

## 12.2 일상용어 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=dlytrm`

## 12.3 법령용어-일상용어 연계 조회 — `lstrm_rlt_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lstrmRlt` (v2.2.0: **lawService.do**, 이전엔 lawSearch.do라 0-byte 응답)

| LexLink 인자 | 업스트림 | 설명 |
|--------------|----------|------|
| `query` / `mst` | `query` / `MST` | 법령용어명 또는 용어 일련번호 (둘 중 하나) |
| `trm_rlt_cd` | `trmRltCd` | 140301 동의어, … 140305 연관어 (선택) |

`display`/`page`는 업스트림에 없다. 응답 루트 `lstrmRltService`.

## 12.4 일상용어-법령용어 연계 조회 — `dlytrm_rlt_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=dlytrmRlt` (v2.2.0: lawService.do)

인자는 12.3과 동일 (`query` 또는 `mst`, 선택 `trm_rlt_cd`). 응답 루트 `dlytrmRltService`.

## 12.5 법령용어-조문 연계 조회 — `lstrm_rlt_jo_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=lstrmRltJo` (v2.2.0: lawService.do)

인자: `query` 또는 `mst`, 선택 `offset`(0부터)/`limit`(LexLink가 `연계법령` 중첩 목록을 나눔, #118). 응답 루트 `lstrmRltJoService`. 업스트림 `display`/`page` 없음.

## 12.6 조문-법령용어 연계 조회 — `jo_rlt_lstrm_search` ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawService.do?target=joRltLstrm` (v2.2.0: lawService.do)

| LexLink 인자 | 업스트림 | 설명 |
|--------------|----------|------|
| `jo` (필수) | `JO` | 6자리 조문코드. `35`, `35의5` 등은 자동 정규화 |
| `query` 또는 `law_id` | `query` / `ID` | 법령명 또는 법령ID (둘 중 하나) |

응답 루트 `joRltLstrmService`. 예: `lawService.do?target=joRltLstrm&query=저작권법&JO=003505`.

## 12.7 관련법령 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=lsRlt`

## 12.8 지능형 법령검색 시스템 검색 API 조회 — aiSearch ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=aiSearch`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string(필수) | 서비스 대상 (aiSearch) |
| type | char(필수) | 출력 형태: XML only (JSON not supported) |
| search | int | 검색범위 법령분류 (0:법령조문, 1:법령 별표·서식, 2:행정규칙 조문, 3:행정규칙 별표·서식) |
| query | string | 검색을 원하는 질의 (natural language supported) |
| display | int | 검색된 결과 개수 (default=20) |
| page | int | 검색 결과 페이지 (default=1) |

**Key Feature:** Returns full article text (조문내용) - more comprehensive than eflaw_search.

`page`는 업스트림이 무시합니다(같은 행). 응답이 크기 상한을 넘으면 뒤쪽 행이 압축 행(`compact: true`, `조문내용_발췌`)이 되며 전문은 `law_josub`로 받습니다(#121, 위 "응답 크기" 참조).

**Sample URLs:**
```
https://www.law.go.kr/DRF/lawSearch.do?OC=test&target=aiSearch&type=XML&search=0&query=뺑소니
```

## 12.9 지능형 법령검색 시스템 연관법령 API 조회 — aiRltLs_search ✅ IMPLEMENTED
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=aiRltLs`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string(필수) | 서비스 대상 (aiRltLs) |
| type | char(필수) | 출력 형태: XML/JSON |
| search | int | 검색범위 법령분류 (0:법령조문, 1:행정규칙조문) |
| query | string | 법령명에서 검색을 원하는 질의 |

**Key Feature:** Find semantically related laws (e.g., "민법" → 상법, 의료법, 소송촉진법)

---

# 13. 중앙부처 1차 해석 (Ministry Interpretations) APIs — 76 APIs (2 parametric tools implemented, v2.2.0 fixed)

39 ministries / 76 APIs (37개 부처: 목록+본문, **재정경제부·국세청: 목록만**) follow the same pattern:

**Endpoint Pattern:**
- 목록 조회: `GET http://www.law.go.kr/DRF/lawSearch.do?target={code}CgmExpc`
- 본문 조회: `GET http://www.law.go.kr/DRF/lawService.do?target={code}CgmExpc` (ID 필수)

> v2.2.0: target 형식은 `{code}CgmExpc` (소문자 코드, 예 `moelCgmExpc`). 이전 `cgmExpc{Code}`는 모든 부처에서 빈 응답이었다. 응답 루트 `CgmExpc`, 리스트 키 `cgmExpc`, 제목 필드 `안건명`. 목록 전용 부처(재정경제부, 국세청)에 `cgm_expc_service`를 호출하면 `VALIDATION_ERROR`.

| Ministry | target code |
|----------|-------------|
| 고용노동부 | Moel |
| 국토교통부 | Molit |
| 재정경제부 (구 기획재정부, 별칭 허용) | Moef (목록만) |
| 해양수산부 | Mof |
| 행정안전부 | Mois |
| 기후에너지환경부 | Me |
| 관세청 | Kcs |
| 국세청 | Nts (목록만) |
| 교육부 | Moe |
| 과학기술정보통신부 | Msit |
| 국가보훈부 | Mpva |
| 국방부 | Mnd |
| 농림축산식품부 | Mafra |
| 문화체육관광부 | Mcst |
| 법무부 | Moj |
| 보건복지부 | Mohw |
| 산업통상부 | Motie |
| 성평등가족부 | Mogef |
| 외교부 | Mofa |
| 중소벤처기업부 | Mss |
| 통일부 | Mou |
| 법제처 | Moleg |
| 식품의약품안전처 | Mfds |
| 인사혁신처 | Mpm |
| 기상청 | Kma |
| 국가유산청 | Khs |
| 농촌진흥청 | Rda |
| 경찰청 | Npa |
| 방위사업청 | Dapa |
| 병무청 | Mma |
| 산림청 | Kfs |
| 소방청 | Nfa |
| 재외동포청 | Oka |
| 조달청 | Pps |
| 질병관리청 | Kdca |
| 국가데이터처 | Kostat |
| 지식재산처 | Kipo |
| 해양경찰청 | Kcg |
| 행정중심복합도시건설청 | Naacc |

**Example (고용노동부):**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=moelCgmExpc&type=XML
http://www.law.go.kr/DRF/lawService.do?OC=test&target=moelCgmExpc&ID=123&type=XML
```

---

# 14. 특별행정심판 (Special Administrative Appeals) APIs — 8 APIs (2 parametric tools implemented)

> v2.2.0: `special_decc_search`는 응답 루트 `Decc`/리스트 키 `decc`를 인식해 `display`를 실제로 적용한다 (이전: 100건·59KB 원본 반환).

## 14.1 조세심판원 특별행정심판재결례 목록 조회
**Endpoint**: `GET http://www.law.go.kr/DRF/lawSearch.do?target=ttSpecialDecc`

| 요청변수 | 값 | 설명 |
|----------|-----|------|
| OC | string(필수) | 사용자 이메일의 ID |
| target | string: ttSpecialDecc(필수) | 서비스 대상 |
| type | char(필수) | 출력 형태: HTML/XML/JSON |
| search | int | 검색범위 (기본: 1 특별행정심판재결례명) 2: 본문검색 |
| query | string | 검색을 원하는 질의 |
| display | int | 검색된 결과 개수 (default=20 max=100) |
| page | int | 검색 결과 페이지 (default=1) |
| cls | string | 재결례유형 |
| gana | string | 사전식 검색 |
| date | int | 의결일자 |
| dpaYd | string | 처분일자 검색 |
| rslYd | string | 의결일자 검색 |
| sort | string | 정렬옵션 |
| popYn | string | 상세화면 팝업창 여부 |
| fields | string | 응답항목 옵션 |

**Sample URLs:**
```
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=ttSpecialDecc&type=XML
http://www.law.go.kr/DRF/lawSearch.do?OC=test&target=ttSpecialDecc&type=XML&gana=ga
```

**Response Fields:**
| 필드 | 값 | 설명 |
|------|-----|------|
| target | string | 검색 대상 |
| 키워드 | string | 키워드 |
| section | string | 검색범위 |
| totalCnt | int | 검색결과갯수 |
| page | int | 출력페이지 |
| decc id | int | 검색결과번호 |
| 특별행정심판재결례일련번호 | int | 일련번호 |
| 사건명 | string | 사건명 |
| 청구번호 | string | 청구번호 |
| 처분일자 | string | 처분일자 |
| 의결일자 | string | 의결일자 |
| 처분청 | string | 처분청 |
| 재결청 | int | 재결청 |
| 재결구분명 | string | 재결구분명 |
| 재결구분코드 | string | 재결구분코드 |
| 데이터기준일시 | string | 데이터기준일시 |
| 행정심판재결례상세링크 | string | 상세링크 |

---

## 14.2-14.8 Other Special Administrative Appeal APIs

| Organization | target (목록) | target (본문) |
|--------------|---------------|---------------|
| 조세심판원 | ttSpecialDecc | ttSpecialDecc |
| 해양안전심판원 | kmstSpecialDecc | kmstSpecialDecc |
| 국민권익위원회 | acrSpecialDecc | acrSpecialDecc |
| 인사혁신처 소청심사위원회 | adapSpecialDecc | adapSpecialDecc |

---

# 15. Phase 4: Article Citation Extraction — 1 API (IMPLEMENTED)

## 15.1 조문 인용 추출 API — `article_citation` ✅ IMPLEMENTED

**Method**: HTML Parsing (law.go.kr)
**Purpose**: Extract all legal citations referenced by a specific law article
**Implementation**: `src/lexlink/citation.py`

> ⚠️ This is a **custom tool** using HTML parsing, NOT an official API.

### Technical Approach

Unlike the XML-based tools, this tool parses HTML from law.go.kr and reads the hyperlinked citations. No LLM is involved, so there is no LLM cost. Accuracy is not guaranteed: "같은 법" and article lists are resolved heuristically (see 알려진 한계), so check the article text when it matters.

With an OC, `mst` / `law_name` / `article` are verified with one `lawService` call first: a law-name mismatch gives `VALIDATION_ERROR`, a missing article gives `ARTICLE_NOT_FOUND`. Without an OC the check is skipped and `warnings` says so.

Pages read (since #83, law.go.kr redesign checked 2026-12-13): `LSW/lsInfoP.do?lsiSeq=<mst>` (lsiSeq is the MST; its `setInfoR()` defaults give the 시행일 `efYd` the site shows for that MST), then the whole pre-linked body `LSW/lsInfoR.do` (POST, same parameters as the site; cached per lsiSeq/efYd, at most 3 laws, 6 h), cut at the article anchor `J<조>:<가지>`. The law name never selects the page. The old side panel `LSW/lsSideInfoP.do` now answers 404. Only the version law.go.kr shows carries the links; a body with no link at all adds a `warnings` line ("0건은 인용이 없다는 뜻이 아닙니다"). A bare "법"/"영"/"규칙" link follows the body's own "(이하 "영"이라 한다)" definitions, then the 시행령/시행규칙 name rule (external); internal citations are checked against the source body's articles, and a missing one is reattributed to that related law or warned about.

### Request Parameters
| 요청변수 | 값 | 설명 |
|----------|-----|------|
| mst | string(필수) | 법령일련번호 (eflaw_search 결과에서 획득) |
| law_name | string(필수) | 법령명 (예: "건축법") |
| article | int(필수) | 조문 번호 (예: 3 for 제3조) |
| article_branch | int | 조문 가지번호 (예: 2 for 제3조의2, default: 0) |
| oc | string | 선택. 있으면 위 검증에 사용 (HTTP 모드에서는 서버 OC) |

### Sample Usage (MCP Tool)
```python
# Step 1: Search for the law to get MST
eflaw_search(query="건축법")
# Returns: { "법령일련번호": "268611", "법령명한글": "건축법", ... }

# Step 2: Extract citations from article
article_citation(
    mst="268611",
    law_name="건축법",
    article=3
)
```

### Response Fields
| 필드 | 값 | 설명 |
|------|-----|------|
| success | bool | 성공 여부 |
| law_id | string | MST (법령일련번호, lsiSeq) |
| law_name | string | 법령명 |
| article | string | 조문 표시 (예: "제3조", "제3조의2") |
| citation_count | int | 총 인용 개수 |
| internal_count | int | 내부 인용 개수 (같은 법령 내) |
| external_count | int | 외부 인용 개수 (다른 법령) |
| citations | array | 인용 목록 |
| errors | array | 실패 이유. `[ERROR_CODE] …` 형식 (#83) |
| error_code | string | 실패 시만: `UPSTREAM_ERROR`(law.go.kr 화면·본문을 못 받음: HTTP 상태, 차단 페이지, '기본정보 조회 실패' 등), `TIMEOUT`, `ARTICLE_NOT_FOUND`(본문에 그 조문 없음) (#83, additive) |
| lsi_seq / ef_yd | string | 읽은 law.go.kr 화면의 lsiSeq(=MST)와 시행일 (#83, additive) |
| version_note | string | DRF 기본정보 시행일자와 화면 시행일이 다르지만 정상인 경우(화면=시행 중, DRF=단계 시행 예정)의 안내 (#83, additive). 그 밖의 차이는 `warnings` |
| warnings | array | OC 없음, 화면의 법령명이 law_name과 다름(OC 확인을 통과하면 생략), DRF 기본정보 시행일자와 화면 시행일이 다름, 본문에 인용 링크가 없거나(조문당 0.2개 미만) 조문 본문에 링크 없는 제N조·「법명」 언급·항호 나열이 있음 (#83에서 추가). 연혁·시행예정 버전은 링크가 거의 없다 |

### Citation Object
| 필드 | 값 | 설명 |
|------|-----|------|
| type | string | "internal" | "external" |
| target_law_name | string | 대상 법령명 (예: "「신탁법」") |
| target_article | int | 대상 조번호 |
| target_article_branch | int | 대상 조가지번호 (optional) |
| target_paragraph | int | 대상 항번호 (optional) |
| target_item | int | 대상 호번호 (optional) |
| raw_text | string | 원문 텍스트 |

### Sample Response (illustrative values)
```json
{
    "success": true,
    "law_id": "268611",
    "law_name": "건축법",
    "article": "제3조",
    "citation_count": 12,
    "internal_count": 4,
    "external_count": 8,
    "citations": [
        {
            "type": "external",
            "target_law_name": "「국토의 계획 및 이용에 관한 법률」",
            "target_article": 56,
            "target_paragraph": 1,
            "raw_text": "「국토의 계획 및 이용에 관한 법률」 제56조제1항"
        },
        {
            "type": "internal",
            "target_article": 51,
            "raw_text": "제51조"
        }
    ]
}
```

---

# 16. 사전컨설팅 의견서 (Pre-consulting Opinions) APIs — 2 APIs (NOT IMPLEMENTED, NEW)

감사원 사전컨설팅 의견서. 2026-10-25 가이드에서 신규 확인 (191 → 195).

| 구분 | Endpoint |
|------|----------|
| 목록 | `GET http://www.law.go.kr/DRF/lawSearch.do?target=baiPvcs` |
| 본문 | `GET http://www.law.go.kr/DRF/lawService.do?target=baiPvcs` |

직접 호출 확인: `type=JSON` 정상 (151건, `search=2` 본문검색 지원, 응답 루트 `BaiPvcs`). 도구 추가 후보이나 PlayMCP 컨텍스트 비용 때문에 미정.

---

# Appendix A: 제개정 종류 코드표

| 코드 | 구분명 |
|------|--------|
| 300201 | 제정 |
| 300202 | 일부개정 |
| 300203 | 전부개정 |
| 300204 | 폐지 |
| 300205 | 폐지제정 |
| 300206 | 일괄개정 |
| 300207 | 일괄폐지 |
| 300208 | 기타 |
| 300209 | 타법개정 |
| 300210 | 타법폐지 |

---

# Appendix B: 정렬 옵션 (Sort Options)

| 코드 | 설명 |
|------|------|
| lasc | 법령명 오름차순 (기본값) |
| ldes | 법령명 내림차순 |
| dasc | 공포일자/의결일자 오름차순 |
| ddes | 공포일자/의결일자 내림차순 |
| nasc | 공포번호/사건번호 오름차순 |
| ndes | 공포번호/사건번호 내림차순 |
| efasc | 시행일자 오름차순 |
| efdes | 시행일자 내림차순 |
| rasc | 관보게재일 오름차순 (조약) |
| rdes | 관보게재일 내림차순 (조약) |

---

# Appendix C: LexLink 구조화 오류 코드

모든 도구 오류는 `status: "error"`, `error_code`, `message`, `hints[]`, `request_id` 형태로 반환된다.

| error_code | 의미 | 처리 |
|------------|------|------|
| `VALIDATION_ERROR` | 인자 형식·범위·조합 오류 (잘못된 `jo`, `ordinLsCon_search` 모드 인자 0/2개 이상, 목록 전용 부처의 `cgm_expc_service` 등) | 힌트의 유효값 확인 |
| `TIMEOUT` | law.go.kr 요청 시간 초과 | 재시도 |
| `UPSTREAM_ERROR` | law.go.kr가 오류 응답 반환(HTTP 상태면 `upstream_status`). 완전한 응답을 받기 전에 연결이 깨진 경우(서버가 응답 없이 끊음, 연결 거부·재설정, 읽기·쓰기 실패, 중간 프록시 실패)와 응답을 읽을 수 없는 경우(본문 디코딩 실패, 리다이렉트 반복)도 이 코드이며, 이때는 `upstream_status` 없이 `transport_error`(httpx 예외 이름, 예: `"RemoteProtocolError"`, `"ConnectError"`, `"DecodingError"`)가 붙음(#150, 이전에는 `INTERNAL_ERROR`). 5xx·본문 없는 404·연결 오류는 도구 호출당 한 번 재시도함(#141 규칙). 디코딩 실패·리다이렉트 반복과 안티봇 리다이렉트 홉의 연결 오류는 재시도하지 않음 | 메시지 확인, 일시 장애면 잠시 뒤 재시도 |
| `OC_AUTH_FAILED` | law.go.kr가 "사용자 정보 검증에 실패"로 답함: OC가 틀렸거나 서버 공인 IP가 그 OC에 등록되지 않음. `oc_source`(`"header"`=`X-LexLink-OC`, `"server"`=서버 `OC`) 필드가 있음. 오류는 캐시되지 않음 (이전에는 `UPSTREAM_ERROR`) | open.law.go.kr에서 IP 등록 확인 (docs/OPERATIONS.md 7·7-1장) |
| `INTERNAL_ERROR` | 예상치 못한 서버 오류 | 정상 운영에서는 발생하지 않아야 함 |
| `ARTICLE_NOT_FOUND` | 요청한 조문(`jo`)이 응답에 없음 | 조문 번호·법령 버전 확인 |
| `NOT_FOUND` | 업스트림이 "일치하는 … 없습니다"로 답했거나 본문이 비어 있음 (`prec_service`/`detc_service`/`expc_service`의 없는 ID, `lawService.do`의 빈 본문 등). 오류는 캐시되지 않음 | ID·검색어 확인 |
| `EMPTY_RESPONSE` | HTTP 200이지만 0-byte 본문. 대개 잘못된 target/엔드포인트 | target·엔드포인트 점검 (코드 버그 신호) |
| `API_NOT_SUBSCRIBED` | "미신청된 목록/본문에 대한 접근입니다" — OC 계정이 해당 API 종류를 open.law.go.kr에서 신청하지 않음. 같은 페이지가 잘못된 인자에도 나오므로 본문 호출에서는 목록 조회 1회로 확인합니다: 목록도 미신청이면 이 코드, 목록이 정상이면 `UPSTREAM_HTML_ERROR` + `may_be_not_subscribed: true`(인자 거부와 본문만 미신청을 구분 불가), 확인 불가면 '확인하지 못함' 힌트. 잘못된 `type`은 호출 전 `VALIDATION_ERROR`. `eflaw` 본문이면 `law_service`/`eflaw_josub` 대안 안내 | open.law.go.kr에서 API 신청 추가 |
| `UPSTREAM_HTML_ERROR` | JSON/XML을 요청했는데 HTML 또는 `error500` 페이지가 반환됨 | 재시도, 지속되면 `type=HTML` 가능 여부 확인 |

`status: ok`이지만 본문이 비어 있으면 `warning: "empty_body"`와 `empty_fields`(`prec`/`detc`/`expc`/`decc`/`trty`/`cgm_expc`/`special_decc` `*_service`)가 붙습니다. 업스트림 데이터가 비어 있는 경우이므로(예: `detc_service` id 150756, 150770) 본문이 없다고 단정하지 말고 원 출처로 확인하세요. 본문 필드가 있는데 모두 빈 경우에만 붙으며("일치하는 … 없습니다"류 응답은 `NOT_FOUND`), `type=HTML`에는 적용하지 않습니다(JSON/XML만 검사).

앞의 세 종류(EMPTY_RESPONSE, API_NOT_SUBSCRIBED, UPSTREAM_HTML_ERROR)는 `client.py`에서 감지하며, 이전에는 `status: ok`로 통과했다.

---

# Appendix D: 미구현 API 중 JSON 동작 확인 목록 (2026-10-25)

| target | 분류 | 확인 결과 |
|--------|------|-----------|
| `lsStmd` | 법령 체계도 목록 | JSON 정상 (root `LsStmdSearch`) |
| `oldAndNew` | 신구법 목록 | JSON 정상 (root `OldAndNewLawSearch`) |
| `thdCmp` | 3단 비교 목록 | JSON 정상 (root `thdCmpLawSearch`) |
| `licbyl` | 법령 별표·서식 목록 | JSON 정상 (root `licBylSearch`) |
| `lstrm` | 법령용어 목록 (비AI) | JSON 정상 (root `LsTrmSearch`) |
| `pi` | 학칙·공단·공공기관 목록 | JSON 정상 (root `AdmRulSearch`) |
| `lsHstInf` | 법령 변경이력 (regDt) | JSON 정상 (root `LawSearch`) |
| `lsJoHstInf` | 조문별 변경 이력 (`lawService.do`, ID+JO) | JSON 정상 |
| `lnkOrd` / `lnkLsOrd` / `lnkOrg` | 자치법규 기준 연계 | JSON 정상 (v2.2.0부터 `ordinLsCon_search`로 구현) |
| `baiPvcs` | 감사원 사전컨설팅 의견서 | JSON 정상 (Section 16) |
| `lsAbrv` | 법률명 약칭 | JSON 정상이나 query/display 무시, 2,714건 전체(2.3MB) 반환. `lsAbrv_search`가 서버에서 필터·페이징 |
| `lsHistory` | 법령 연혁 목록/본문 | **HTML 전용** (type=JSON/XML도 HTML 반환) |

미확인: `admrulOldAndNew`, `oneView`, `admrulByl`, `ordinByl`, `lsDayJoRvs`, 모바일 22종, 맞춤형 6종.

---

Catalog of the 195 APIs in the law.go.kr Open API guide (2026-10-25), plus the LexLink-derived tools above.
