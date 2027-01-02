# Changelog / 변경 로그

All notable changes to LexLink are documented here in both English and Korean.

---

## English

### Unreleased

#### `prec_status`: a 확인 필요 answer quotes the change-declaration sentence already read (issue #160)
- Why: after #157 the statement names the call that settles a 확인 필요 answer, but weaker models rarely make it. The decision text that answer depends on has usually been read by the scan already (a lead's `source`, or a scanned decision behind a dataset edge), while the response carried only `cited_as` / `generic_change` fragments.
- New additive field `declaration_quote: {text, truncated, source_id, field, case_number_in_sentence, target_confirmed}`. Where it goes (one rule: next to the object that names the decision): on each `leads[]` item of a `possible_overruling_needs_review` result, and, for a dataset edge (`dataset_needs_check`, or `dataset_only` for the verified edges) of a clean or unfinished result, on its `next_step[]` entry when that entry is `prec_service(id=…)` of a decision this call already read. A lead's quote is never repeated on `next_step`. Only the first 3 leads and the 3 shown steps get one. No quote when the decision has no majority change-declaration sentence, when the step has no id or names a decision not read in this call (the duplicate-row caveat of #159 included), or when the body read under that id does not carry the lead's or step's case number (`사건번호` sharing no case key). No upstream call is added.
  - `text`: the sentence verbatim from 판시사항, 판결요지 or 판례내용 (the upstream string with `<br/>` removed and whitespace collapsed; never 참조판례). `field`: which of these. `source_id`: the decision's 판례일련번호.
  - Sentence: ends at "다." followed by a space (the status rules' splitter), and also at a citation's closing ")." (with or without a space after it, a 」 before the period, or "참조)」") and at "。", so "…왔다(A 판결 등 참조). 이러한 견해는 폐기한다." is two sentences here. A heading (`【이유】`, a `[1]` group marker, a bracketed opinion heading such as `[대법관 X의 반대의견]`) starts a new sentence.
  - Which sentence: candidates are majority sentences with a declaring 변경/폐기 verb (the fail-safe forms of #151 and the soft forms; not negated, not reported speech, a precedent word such as 판결/견해/이를 shortly before it) or a generic declaration as for `generic_change`. The quote is the first that names this case, else the one holding the lead's own fragment (`cited_as` of an unparsed or soft lead, `generic_change` of a generic lead), else the first holding this case's number, else the first. Majority: the status rules' `opinion_role` (text after a 반대/별개/보충/소수의견 heading is minority until a `[다수의견]` heading), plus, for this field only, sections opened without such a heading ("X는 다음과 같은/같이 반대·별개·보충·소수의견", "아래와 같은 … 의견", "… 의견을 밝힌다/개진한다/표시한다/낸다", a bare "반대의견은/는/:" at the start of the field or right after a heading or a number such as "6.", "【대법관 … 의견】", "대법관 X(의) 의견:", "대법관 X의 의견" used as a heading). Such a section stays minority until a bracket that is exactly `[다수의견]`; "[다수의견의 문제점]" inside a dissent does not end it. A majority rebuttal sentence ("…다. 반대의견은 …하나 받아들일 수 없다") does not open a section. `opinion_role` itself and the status are unchanged.
  - Length: at most 600 characters. A longer sentence is cut around the verb (`…` marks a cut) and `truncated` is true. Any truncation forces `target_confirmed` to false, whatever the cut kept.
  - `target_confirmed` (rule fixed before implementation, issue #160 comment, tightened by review): true only when all of these hold. (a) The quoted sentence contains a case-number token whose parsed key equals this precedent's key exactly (the status rules' `CASE_RE` / `parse_case_numbers`; 2010다1 ≠ 2010다12; 2- and 4-digit years normalised; any number of a joined case counts, the second one included; the keys are the typed case, its joined numbers and the index row's own numbers). (b) The verb after it is a sentence-final declaration: 변경/폐기 + 한다 / 하기로 한다 / 하는 바이다 / 하기로 하는 바이다 / 키로 한다 / 함이 상당(타당)하다 / 되어야 한다, then only the end of the sentence. A negation, condition or question after the verb ("…하여야 하는지 여부(소극)", "…할 것은 아니다", "…보기 어렵다", "…하여야 한다면", "…되어야 하나,", "…함에도") is false. (c) The sentence around the number follows a small grammar. Before the number's run (numbers joined by citation filler only): at most a sentence-initial connective (그러므로, 따라서, 그렇다면, 이와 달리, 결국, 이에, 그리고, optionally with ","), then 종전의/기존의/위, then a citation head (대법원/대판/당원/헌법재판소, a date, 자, 선고). Between numbers of the run: a citation tail (판결/결정, 전원합의체, a 공보 parenthesis) and separators (",", ";", 및, 과/와, 또는, 내지, 등). After the last number: a citation tail, then at most one list closer ("등", "등의 판례", "을 비롯한 같은 취지의 판결들", "등(과) 같은 취지의 판결들", "및 이와(그와) 같은 취지의 판결들", "과 그 밖에 이 판결의 견해와 다른 판결들"), then a particle 은/는/을/를/도 (required), then optionally "본(이) 판결로서", 모두, the scope clause "이(본) 판결의 견해에 배치(저촉)되는 범위 (내/안)에서", 이를, 모두. Anything else makes it false: a condition, another speaker or another decision before the number ("학설에 따르면", "위 견해에 의하면", "만일 그렇게 본다면", "참가인은", "헌법재판소는", "2015다3 판결이 2010다1 판결을 변경한다", "2015다3 판결에서 대법원은 …"), and negation, keep, basis, standard or exception wording between number and verb ("…과 배치되는", "…에 저촉되는", "…의 견해와 다른", "…과 달리 판단한", "…을 제외한", "…취지를 좇아", "…을 따른", "…은 그대로 두고", "…전원합의체 판결로", "…판결과 같은 취지의"). This also makes some real declarations false, such as those that open with a description ("이와 달리 판단한 대법원 A 판결은 …", "위 견해와 저촉되는 A 판결 등은 …", "이에 저촉되는 A 판결은 폐기하기로 한다"). (d) The sentence starts at the field start, after "다.", "。", a 【…】 heading or `[다수의견]`; a sentence cut at a citation's ")." or "참조)」" or at a "[n]" marker may be the tail of a longer one and never names the case. The blacklist of other speakers (원심, 상고이유, 논지, 반대·별개·보충·소수의견, a party) before the number is kept as well. (e) Token and verb are in the majority opinion as above. It is also false when the number is only in a neighbouring sentence, in 참조판례 or implied by "등", and when `truncated` is true. Anything the rule cannot decide is false.
- Rule revision 5 (adversarial review probes, unrelated to the used items):
  - The soft final forms "…함이 상당(타당)하다" and "…되어야 한다" never confirm; such sentences give `case_number_in_sentence` only. Reported content can span two sentences ("상고이유의 요지는 다음과 같다. A 판결은 폐기되어야 한다."), which the sentence grammar cannot see. The confirming forms are now 변경/폐기 + 한다 / 합니다 / 하기로 한다 / 하는 바이다 / 하기로 하는 바이다 / 키로 한다.
  - `case_number_in_sentence` is read over the full sentence (token boundaries as before), not only the shown part. A truncated quote whose cut dropped the number says `case_number_in_sentence: true, target_confirmed: false`, so its statement never says "적혀 있지 않습니다" unless the full sentence lacks the number.
  - More minority openings for this field: 대법원장 among the judge titles, names of 1 to 4 letters joined by , ㆍ 과 와 및 ("대법관 X의 반대의견" as `opinion_role` reads it, with shorter names), "…의견을 (다음과 같이) 밝힌다/개진한다/표시한다/낸다", and "…의 의견은 다음과 같다". "대법관 X의 의견이 있다" (a mention, not a heading) does not open one.
  - The neutral wording for a number in the sentence that is not confirmed (below), and "X 판결(인용한 판결 N건 중)" instead of "X 판결 등".
  - The 공보 parenthesis of a citation tail must be a reference: "(공2010상, 123)", "(집 12 ①)", not "(공 원심 유지)".
  - A declaration right after a "[n]" marker (as in 판결요지 and 판시사항) never confirms, since such a sentence may be the tail of a longer one; it can still give `case_number_in_sentence`.
- Rule revision 4 (DESIGN (89), a design request unrelated to the used items): the single `names_this_case` is replaced by two fields, so that "the strict rule could not confirm it" no longer reads as "this declaration does not name the precedent". `case_number_in_sentence`: the quoted text contains a whole case-number token whose key equals this precedent's key (the same key functions: token-exact, year-normalised, any key of a joined number); a plain fact about the text, so it is true for a negation, basis, keep or dissent sentence too. `target_confirmed`: the strict rule below (exactly the former `names_this_case`); always false when `case_number_in_sentence` is false. `names_this_case` is not in the output. Real declarations usually give `case_number_in_sentence: true, target_confirmed: false` (all 5 real explicit overrulings checked live: they open with a description of the old view). The pre-check classes are derivable per target: (ㄱ) a quote with `target_confirmed: true`; (ㄴ) a quote with `case_number_in_sentence: true, target_confirmed: false`; (ㄹ) a quote with `case_number_in_sentence: false`; (ㄷ) no `declaration_quote`.
- Statement: when a quote is attached, one sentence is added, before " 변경 여부는 확인 필요입니다." for leads and after "원문을 확인하세요(확인 필요)." for a dataset note (`next_step[].declaration_quote`). It speaks for the strongest quote (confirmed > number in the sentence > number absent; the first of a class), names that decision, writes "X 판결(인용한 판결 N건 중)" when N > 1 decisions are quoted, and says what that quote's fields say:
  - `target_confirmed: true`: `이번 조회에서 읽은 X 판결에 이 사건번호를 변경·폐기 대상으로 적은 문장(leads[].declaration_quote)이 있으나, 이 문장만으로 변경을 확정하지 않습니다(확인 필요).`
  - `case_number_in_sentence: true`, not confirmed (neutral wording, rule revision 5): `이번 조회에서 읽은 X 판결에 이 사건번호와 '변경·폐기' 낱말이 함께 나오는 문장(…)이 있습니다. 부정·조건·근거 인용일 수도 있어 이 판례를 변경한다는 뜻인지는 판단하지 않았습니다(확인 필요).`
  - number absent (e.g. a generic declaration): `이번 조회에서 읽은 X 판결의 변경·폐기 문장(…)에는 이 사건번호가 적혀 있지 않습니다(확인 필요).`
  Every form keeps 확인 필요 and none reads as a confirmation. These responses are all 확인 필요 paths (`possible_overruling_needs_review` leads, and the dataset note of `dataset_needs_check` / `dataset_only`); the byte-identical paths (`overruled_found`, clean `no_overruling_found_in_searched_set`, `generic_change_cited_as_support`) carry no quote and no sentence.
- Where `target_confirmed: true` comes with a status other than `overruled_found` (the status rules declined; this field effectively widens what they accept, which is why the status never changes on it): (1) a soft lead ("A 판결은 변경함이 상당하다"); (2) a dataset edge with no live evidence whose read decision names this case, e.g. by the joined number the live scan does not search ("94므1713, 1720" typed, the decision names 94므1720); (3) an `unparsed_change_declaration` lead only where its sentence fits the grammar. The #151 form itself ("…판결 및 … 판결 등과 … 취지의 … 판결 등은 … 모두 폐기하는 바이다", 62다836) has a description of another decision's holding in it, so every number of that sentence is false.
- Unchanged: `status`/`overruling_status`, grades, evidence rules, the block list and every existing field value. `overruled_found` (its leads included) and clean `no_overruling_found_in_searched_set` responses are byte-identical, as are `generic_change` / `generic_change_cited_as_support` items of `cited_without_change_marker` (no quote there). Tool descriptions, parameters and policies are unchanged. `prec_service(check_overruled)` carries the leads' quotes (it copies `leads`); `citation_verdicts` carries the statement (with the added sentence when there is one) but no quote field.

#### Overrule graph: the edge's own 판례일련번호 names the next call (issue #159)
- Why: every edge of the overrule graph v0.2 carries `overruling.prec_seq`, the 판례일련번호 of the overruling decision, but the loader dropped it. So the #157 hint for a dataset edge could name `prec_service(id=…)` only when a row of the same response happened to carry that case number and date; otherwise it fell back to `prec_search(nb=…)` and then `prec_service`, one more call for the agent, which can also miss a joined case number. legal-db checked 48 such ids live through `prec_service(id=…)` on 2026-12-29: all returned the decision whose case number matches the edge.
- Now: the loader keeps `overruling.prec_seq` when it is a string or integer of 1 to 12 digits without a leading zero, and `dataset_check.edges[].overruling` gains the key `prec_seq` (additive; absent when the line has no usable value). The next-step hint (`next_step`, the `dataset_check.statement` sentence and the `dataset_note` sentence) uses it as the id when no row of the response resolves the decision uniquely, before falling back to `prec_search(nb=…)`. A response-resolved id keeps priority, and the #157 rule (the rows of the same case number, filtered by the decision date, must leave exactly one id) is unchanged. When the edge id is a row the live scan already read in full, the body is opened, as for a response-resolved id. A missing, empty or non-numeric `prec_seq` falls back to `prec_search` as before, and so does an edge id that the response gives to other case numbers only (the id and the edge disagree; the case number stays the key).
- Caveat (legal-db): some judgments have duplicate rows in the source collection; the edge names one of them. The case number stays the key; `prec_seq` only names the call.
- Unchanged: `status`/`overruling_status`, grades, evidence rules, the block list and every other field value. No upstream call is added. Tool descriptions, parameters and policies are unchanged.

#### `law_service`/`eflaw_service`: answers within 45,000 chars; an unpaged `sections="full"` of a large law is its first page (issue #161, decision A 2026-12-31)
- Why: benchmark run logs showed tool results the agent client could not read: unpaged `sections="full"` answers of 52K-874K chars (238 calls, e.g. `eflaw_service(mst=230855, ef_yd=20210406, sections="full")` 874,025 chars) and `max_chars=24000` pages of 49K-55K chars (12 calls). `max_chars` counts article text only, while a page carries `raw_content` (the upstream JSON with every unit's metadata keys, as an escaped string) and the other fields.
- Paged (`offset`/`max_chars`, bug): the page ends earlier so that the whole answer as sent (pretty JSON, `statement` included) stays within 45,000 chars (`LEXLINK_SEARCH_HARD_MAX_CHARS`, the hard limit of #106) minus 1,000 (room for `size_note`); whole 조문단위, at least one. `raw_content` is counted, not dropped: a page's body lives only in `raw_content` (unlike the article answers of #102, no structured field carries the same text). Field names and the meaning of `next_offset` are unchanged, and a page whose answer was within 44,000 chars keeps its boundaries. Measured 2026-12-31: eflaw mst=238603 `offset=0, max_chars=24000` 57,966 -> 44,050 chars (89 -> 70 units), law mst=230623 53,119 -> 43,563.
- Unpaged `sections="full"` (decision A): without `jo`, an answer over 45,000 chars comes back as the same first page as `offset=0` with the default page size, plus a `size_note` naming the next `offset` and `max_chars=0`. The #155 annex hints stay. Measured: eflaw mst=230855 874,025 -> 43,777 chars, law mst=230623 647,021 -> 43,733. A law within 45,000 chars is byte-identical (checked live on 대한민국국기법).
- The size checked is the answer as sent (statement and the whole-text `size_note` included). `sections` omitted is capped the same way when it would return the whole law (article text within 20,000 chars) and that is over 45,000: measured 근로기준법 시행규칙 (6,031 article chars, large 별표) 219,592 -> 15,796 chars. When the articles fit one page and only 부칙/별표 push it over, there is no `next_offset`, the statement is the `offset=0` call's (`조문 본문 전체(N자, 한 쪽)`) and the `size_note` says the parts outside the articles were left out. XML/HTML answers are never capped (paging is JSON only).
- The whole law in one answer: `max_chars=0` (or `"0"`; law tools only, no new parameter; the default is capped). It gives the previous unpaged `sections="full"` answer. With `offset` or `sections="brief"` it is a `VALIDATION_ERROR`.
- Wording: the last sentence of a page's `truncated_note` and the note on left-out 부칙/별표 now name `sections="full", max_chars=0` with the whole size and a warning (`전체(N자, 클라이언트 한도를 넘을 수 있음)`) instead of `sections="full"` without offset/max_chars. The server instructions say the same in one clause. The tool descriptions are 30 bytes shorter (tools/list 244,155 -> 244,125 bytes).
- Follow-up (open): the 부칙, 개정문 and 제개정이유 of a large law have no path within client limits (only 별표 have `annex_as_of`).
- Unchanged: tool names, status values, `_meta["lexlink/policy"]`, `jo` answers, the TOC views, the case-law tools. `elaw_service` has no size arguments and is unchanged.

#### Case-number search is a prefix match: `prec_status` reads further, `prec_search` marks the exact row (issue #153)
- Why: law.go.kr's `nb` search matches the case number as a prefix. Measured 2026-12-29: `nb=83누38` lists 8 rows with 83누38 8th; `nb=85누5` lists 62 rows with 85누5 last (62nd). `prec_status` read one page of 20 rows to find its target, so for 85누5, 85누1 (67 rows, 64th), 88누11 (38, 38th) and 86누3 (54, 34th) it answered `case_not_found` ("법제처 판례 목록에서 이 사건번호를 찾지 못했습니다") although the case is in the index. `prec_search(nb=…)` returned the rows in upstream order without saying which one is the case asked for.
- `prec_status`: when the first page (`display=20`, the same request as before) has no exact row and the list holds more rows, up to 2 more pages of 100 rows are read, sorted by decision date ascending (`sort=dasc`; a short number is usually decided before the longer numbers it prefixes: 85누5 1st, 85누1 2nd, 88누11 1st). The 2 extra calls are shared by the two year forms (94므1713 / 1994므1713) and stay within the documented maximum of about 18 calls (lookup 4 + citing list 4 + bodies 10); the time limit of `prec_service(check_overruled)` applies as before. Live: 85누5, 85누1, 88누11 and 86누3 now resolve with one extra call and get a real scan result.
- When the target is still not found and part of the list was not read, the status stays `case_not_found` but the statement states the scope instead of saying the case is not in the index, and names where to continue: `92누1: 사건번호 검색(nb=92누1, 앞부분 일치) 목록 374건 중 220건을 확인했지만 정확히 일치하는 사건번호가 없습니다(일부만 확인). 읽지 않은 행에 있을 수 있어 이 사건이 목록에 없다고 단정하지 않습니다. 이어서 보려면 prec_search(nb="92누1", display=100, sort="dasc", page=3)부터 읽고 판례일련번호를 찾으면 prec_status(id=…)로 다시 조회하세요(결합사건의 뒤 번호이면 첫 번호로 다시 조회).` The first caveat says the same, `target.lookup_complete: false` is added, and `next_step` (#157) holds that `prec_search` call with `then: prec_status(id=<판례일련번호>)`. A wide page that comes back short or empty while the list says more rows exist does not count as the end of the list (`rows_checked` counts the distinct rows read; an empty page is named in the statement). Rows without a 판례일련번호 are counted once across pages (사건번호 + 선고일자 + 법원명).
- New additive field `searched_scope.target_lookup` {forms [{nb, rows_total, rows_checked, complete, next_page, empty_page?}], calls, widened, complete, found_with and multiple_courts (on a wider page)}: present only when the first page did not settle the target. On a wider page a 대법원 row is preferred when several courts share the number; on the first page the first exact row is the target, as before. The target lookup keeps reading the plain 사건번호 (it does not take the 국세 copy "대법원-85-누-5" as the target, whose body is often not served); `prec_search` marks rows by number, so it counts that form and a lower court's row as exact.
- `prec_search` with `nb` (also a query routed to `nb`): exact rows get `exact_case_number_match: true` (absent on the other rows) and move to the front; the others keep their order and `rank` (the upstream row number) stays on every row (`upstream_rank` is added only to a row without `rank`). Response fields: `exact_case_number_rows` (the upstream positions of the exact rows on the page, `[]` when none) and `exact_case_number_moved: true` when a row was moved. The match reads the case number, not the string: two- and four-digit years (85누5 = 1985누5), any number of a joined case number ("2010다1, 2010다2" matches nb=2010다2), spaces and the 국세 form "대법원-85-누-5". When the page has no exact row and the list goes on, one warning `nb_exact_not_on_page` (it replaces the `nb_prefix_match` "없습니다" warning for that page) gives the total, the rows this page held and the next page; it suggests `display=100` only below 100 and on page 2+ says the row may be on an earlier page. The size limits (#106) are unchanged: a page at main's size still fits (live: nb=92누1, display=100 keeps the same 99 rows); a page with moved rows cut by the hard limit gets `next: null` and `refetch`, decided by `exact_case_number_moved` (grouped duplicates alone keep `next`).
- `citation_verdicts` uses the same lookup for a cited case number (the first request and its cache key are unchanged; the wide pages go through the call's time budget and rate-limit stop). A case past the first 20 rows (e.g. "대법원 1985. 3. 12. 선고 85누5 판결") is now found instead of `not_found`. When the list was read only in part the verdict is `unverifiable` with reason code `case_lookup_incomplete` (`unverifiable.reason: unsupported`: no existing reason fits better, and retrying gives the same result, so it is not one of the retryable reasons; the scope is in `unverifiable.message`, `checks.index.complete: false`), never `not_found`. On a wider page the 대법원 row is preferred by the court parsed from the row (법원명, else the dash prefix), so a lower court's dash row with an empty 법원명 does not count as 대법원. An index row in the two-digit dash form ("대법원-85-누-565", a 국세 copy listed for nb=85누5) is now read as a case number; on main it made such a citation `unverifiable`/`upstream_error` ("사건번호 형식을 해석하지 못했습니다"). As a result `checks.index.same_case_rows` can rise on the first page when such a copy is listed (live: 85누565 went from 1 to 2; the verdict stays `verified`).
- Unchanged: when the exact row is on the first page (83누38, 2000다72572), `prec_status` and `citation_verdicts` make the same single call and return the same result; `prec_search` keeps the single exact row as before (`nb_prefix_match`), with one row field and the response fields only. Status values, verdicts, tool names and parameters are unchanged; `prec_status`'s policy notes say `사건번호 확인 1~4` (was 1~2); the `prec_status` and `prec_search` descriptions each gained one short line (tools/list stays under the 3,300-byte-per-tool ceiling of the description test: 244,155 bytes for 74 tools); `citation_verdicts`' policy notes say 판례 1~6회(#153 산정) (derived, was 1~4); `prec_status`'s notes drop the change-history remark on call counts. `detc_search` is unchanged.

#### `prec_status`: a 확인 필요 answer names the call that settles it (issue #157)
- Why: `prec_status` said 확인 필요 for a dataset edge that needs checking ("…데이터셋이 변경 판결로 추정한 것: X … 원문을 확인하세요") and for an unparsed change declaration (#151), but not what to read next, although the response already holds the decision that would settle it. Some agents stopped at 확인 필요 without opening that decision.
- Now: these statements end with one sentence naming the call, e.g. `확정하려면 prec_service(id="213805", sections="full", max_chars=20000)로 75다634 판결을 열어 이 판례를 변경·폐기 대상으로 적었는지 확인하세요. 본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요.` It covers `dataset_check.statement` (needs_check edges, only for `dataset_needs_check`), the `dataset_note` sentence added to a clean or unfinished statement (`dataset_needs_check`, and `dataset_only` for the verified edges), and `possible_overruling_needs_review` leads (`unparsed_change_declaration` leads, and other leads only when their source has an id). No call is named when the live scan already found the overruling (`live_only`) or next to a conflicting edge (`conflict_in_dataset`). At most 3 calls are named; the number of hidden checks (also those of a decision already named) is given with where to find them (`leads` or `dataset_check.edges`).
- What to check depends on the hint: a change declaration or a dataset edge asks whether the decision names this precedent as changed (`…적었는지 확인하세요`); a generic lead asks whether its undirected declaration reaches this precedent (`그 일반 변경 선언이 이 판례에 미치는지(이 판례와 같은 견해인지) 확인하세요`); a soft lead (a sentence naming this case with "변경함이 상당하다" and the like) asks whether that sentence is the majority's change declaration (`그 문장(변경함이 상당하다 등)이 다수의견에서 이 판례를 변경하는 선언인지 확인하세요`); a manual edge asks whether its basis means a change (`수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요`). A manual edge whose `manual.basis_span` is in the 참조판례 list (`referenced_precedents_raw`) opens the summary; in the body, the page starts a little before `basis_span.start` (`offset`) and the sentence adds "이 쪽에 basis_quote가 없으면 offset 없이 처음부터 읽으세요". Different kinds of hint for the same decision stay separate calls, so an offset page is never the only call for a decision.
- Which call: an id already in the response gives `prec_service(id=…)`: the lead's own `source.id`, or for a dataset edge the rows of the same response with the same case number, filtered by the decision date (a row with no date, or an edge with no date, passes), only when exactly one id is left. Otherwise `prec_search(nb="<first case number, index form>")` and then `prec_service`, with "nb로 찾지 못하면(결합사건의 뒤 번호일 수 있음) 그 결합사건의 첫 번호로 검색하세요". No extra upstream call is made to find an id. Joined overruling numbers ("2010다1, 2010다2" and "2010다2") are one decision, named by the first number; an overruling decision without a readable case number gets no call. `sections="summary"` when the wording to check is in 참조판례/판시사항/판결요지 (a lead's field, or a dataset edge with the `ref_mark` path whose decision the live scan did not already read); otherwise one body page (`sections="full", max_chars=20000`), since a declaration in 판례내용 is not in the summary. `sections="brief"` is not used: it left out the declaration of a 10,319-character decision in the live check.
- New additive field `next_step` on the `prec_status` result: `[{tool, args, case_number}]` with the same calls as the statement (at most 3); a `prec_search` entry also has `then: {tool: "prec_service", args}`. Absent when the statement names no call.
- Unchanged: `status`/`overruling_status` values, grades, evidence rules, the block list, every other field. 확인 필요 stays and the wording never says the change is confirmed. `overruled_found` and clean `no_overruling_found_in_searched_set` statements are byte-identical. Tool descriptions, parameters and policies are unchanged. `prec_service(check_overruled)` and `citation_verdicts` carry the longer statements but no `next_step`.

#### Paged `law_service`/`eflaw_service`: the note for left-out 별표 points to `annex_as_of` (issue #155)
- Why: a page (`offset`/`max_chars`) leaves the parts outside 조문단위 (부칙, 별표 ...) out of the first page, and the note said only that `sections="full"` returns them. For a 시행령 with large 별표 that is hundreds of thousands of characters, which clients with an output-size limit cannot take, so the model never saw the 별표. Since 5a61418 `annex_as_of` returns one 별표 as in force on a date (about 22,000 chars).
- Now: when the left-out parts include 별표, the note (`truncated_detail[].note` and `truncated_note`) also names `annex_as_of(law_name="<this law>", annex_no="<n>", as_of="YYYY-MM-DD")`, with the law's name and the shown version's own 시행일자 (else the requested `ef_yd`) filled in: `annex_as_of` reads the version in force on that date, so the hint names the version shown. A new field `dropped_annexes` lists `{annex_no, title}` of the left-out 별표 (at most 10; when there are more, `dropped_annexes_total` gives the count and `dropped_annex_nos_more` the remaining numbers, at most 60); `annex_no` is in the form `annex_as_of` takes ("7", "7의2"). Deleted 별표, 서식 and 별표 without a number are not listed. The `sections="full"` alternative stays in the note.
- Unchanged: when 별표 is not among the left-out parts (none in the law, or it fits the first page) the note is as before; paging, statuses, tool descriptions, parameters and policies.

#### A broken connection to law.go.kr is an upstream failure, retried once (issue #150)
- Why: a `prec_status` call ended in `INTERNAL_ERROR` ("This is an internal server error … Report this issue"); the log showed law.go.kr had closed the connection without sending a response, and the same call worked right after. `LawAPIClient.get` classified only HTTP status errors as upstream failures, so a dropped connection looked like a LexLink bug and was not covered by the #141 retry.
- Now: when the connection breaks before a complete answer (the server disconnects, refuses or resets the connection, a read or write fails, a proxy fails), the result is `UPSTREAM_ERROR` with retry hints, and a new field `transport_error` naming the kind of failure (e.g. `"RemoteProtocolError"`, `"ConnectError"`). There is no `upstream_status`, since no HTTP answer came back. Timeouts stay `TIMEOUT`. Errors in a request LexLink itself built (and any other code error) stay `INTERNAL_ERROR`.
- Retry: such a failure gets the one #141 retry under the same rules (one per tool call, shared with HTTP failures; only within the tool's upstream_calls cap, retry ceiling and reserve; not when the time budget is nearly used up; counted like any other retry). If the retry fails too (connection error, timeout, 5xx or empty-body 404), the first connection error comes back; a retry that gets another HTTP error reports that answer. A failed answer is never cached; a recovered one is.
- Downstream: tools that pass on a failed sub-request (`failed_sources`, failure hints, `prec_status`, `law_constitutional_check`, `citation_verdicts`) now see `UPSTREAM_ERROR`, so they give the "try again later" guidance (`citation_verdicts`: reason `upstream_error` with that code) instead of an internal error. The message and the log keep the OC redacted.
- Not retried, still `UPSTREAM_ERROR` with `transport_error`: an answer that could not be read (`DecodingError`: a body that does not decode; `TooManyRedirects`: a redirect loop), and a connection failure during the anti-bot redirect hops. `ProxyError` (a proxy between LexLink and law.go.kr) is treated as a connection failure, with neutral hints.
- Time budget: `prec_service(check_overruled)` now runs its scan under its time budget as the context deadline too, so a retry (or any request) is never sent from its worker after the tool has returned. A request cut by that budget still gives `incomplete_search`, as before (not `unverifiable`).
- Docs: API_REFERENCE Appendix C describes the new `UPSTREAM_ERROR` cases and `transport_error`.
- Unchanged: tool descriptions, parameters and policies; every other error code and message.

#### `prec_status`: "…폐기하는 바이다" declarations are read, and an unread declaration naming the case is a lead (issue #151)
- Why: older 전원합의체 decisions declare a change as "…판결 등은 본 판결로서 모두 폐기하는 바이다" (75다634 on 62다836, 1978). The change wording only knew "변경/폐기 + 하기로/한다/하고/하며", so `prec_status(62다836)` found no evidence and no lead, listed 75다634 as "cited without a change marker", and since #146 the statement read as a clean "변경 표시 0건".
- Declaration forms: the "…하는 바이다" family now counts in the same places as "…한다": 변경·폐기하는 바이다 (also with a space, "변경 하는 바이다", or glued, "하는바이다"), 하는 바입니다, 하기로 하는 바(이다), 하는바 followed by a comma or the end of the sentence, and 폐기키로 한다. This covers the same-sentence evidence rule, the "(… 참조), 이러한 견해는 …" rule and the undirected `generic_change` declaration. "하는 바와 같이", "하는 바 있다" and negated forms ("변경할 필요가 없는 바이다", "폐기하지 아니하는 바이다") do not count. The list rule that ties one declaration to every case of a list ("A 판결, B 판결 등은 … 폐기한다") also accepts "본 판결로서/이 판결로써", "등의 판례", ";" between entries, dates written without the last dot ("1970.5.26 선고") and "고지" (for 결정). "변경하고자" is no longer read as "변경하고".
- Fail-safe: when a read 전원합의체 decision has a majority sentence that names this case and, after it, a change/폐기 declaration verb (a broader set of present-tense forms, not negated, with a precedent word such as 판결, 견해, 판시 or 이를 just before it) but no evidence was read for this case, that decision becomes a lead (`leads[].wording: "unparsed_change_declaration"`, `cited_as` holds the sentence and `verb_text`) and the status is `possible_overruling_needs_review`. Example: in 75다634 the list runs through a description of the other decisions' holding ("…판결 등과 … 재심사유가 된다는 취지의 … 판결 등은"), so the list rule does not tie the declaration to 62다836; it is now a lead instead of a clean result. The statement for such leads says the sentence has this case number and a change declaration but whether it targets this case was not settled, and asks to check it. A lead was chosen over a `generic_change`-style hint because the sentence names this case: the status itself, not a sentence appended to a clean result, has to say "확인 필요". Minority-opinion sentences are not leads (as for evidence). Evidence always wins: a decision with evidence never becomes a lead, and `overruled_found` is never replaced.
- Unchanged: tool descriptions and parameters, status values, existing fields; `find_evidence` output gets the additive `unparsed_change` list.
- Review follow-ups (review of cd469be):
  - Narrower fail-safe. No lead for a supporting citation ("… 등 참조"; "…이다(… 참조). 이와 달리 …" was read as one sentence), past a citation's closing "…)." , when the case is kept or set apart before the verb ("그대로 유지하되", "유지하기로 하고", "변경할 필요를 느끼지 않으며", "적절한 선례가 될 수 없고", "사안을 달리"), when a clause ends between this case and the next case number before the verb ("… 수 없고, B 판결은 폐기"; list filler such as "판결 및" or "판결을 비롯하여," does not end one, and prior views cited in parentheses then discarded as "이러한 견해는 …" stay leads), when the case only qualifies the subject ("위 A 판결을 인용한 판례들은"), and when the verb is reported speech or a question ("폐기하여야 한다는 것이나", "…바이라고 할 수는 없다", "변경함이 없이", "변경하여야 할 것인지").
  - Tighter evidence. The "…하는 바이다" forms count only at the end of a sentence (or before ","): not "…바이다라고 판시하였다", "바이고", "바이며", and a connective "…하는바, …" is at most a lead. "키로" needs "한다". A case that only qualifies the subject, a case set apart or kept before the verb, and reported wording ("…폐기한다고 하나", "…변경한다고 판시하였다", "…폐기하기로 한 견해") are not evidence any more (the last ones were evidence on main too). "본/이 판결로서" is list filler only after the last case number. "변경/폐기하고자 한다" is evidence again, as on main ("변경하고자 하는 경우" is not).
  - Opinion headings: "대법원판사 X의 소수의견" (and "[… 소수의견]") starts a minority opinion, as "대법관 X의 반대의견" does; the "…하는 바이다" forms are typical of the decisions that use it.
  - Second review (of 4a3b707), design rule: a new exclusion never turns what main read as evidence into nothing. When a keep, set-apart, modifier, reported-speech or clause-gap check, the "…판례인 바(…)" support form or the 대법원판사/소수의견 heading suppresses a sentence that main's wording ("변경/폐기 + 하기로/한다/하고/하며") read as evidence, that decision becomes an `unparsed_change_declaration` lead. Silence is left only for candidates main never read as evidence. Negated keeps are not keeps ("그대로 유지할 수 없으므로", "유지될 수 없어", "유지할 필요가 없다 하여", "유지하기 어려우므로" stay evidence); "적절하지 아니" sets a case apart only as "적절하지 아니하고"; "사안을 달리하지 아니하는" does not set it apart. "…변경한다는 것이 관여 법관 전원의 일치된 의견이다" is evidence. A citation opened by "…판례인 바(" / "…판례이다(" / "…견해이다(" is support (the court follows it), and "…정당하다고 할 것이고" ends a clause, so 78다58's followed precedents are not leads.
  - Wording: the statement names the verb read ("변경·폐기 선언 동사(폐기하는 바이다)"); with both kinds of lead it describes each kind; `cited_as.quote` keeps the verb when the sentence is longer than the quote limit.
- Live check 2026-12-26, main 94b29a6 vs this branch on the same upstream answers: the precedents named only by a declaration (no `(변경)` marker) in the local overruling dataset, plus 20 cited but not overruled precedents (2000다72572, 2010다28604, 92다17754 and later 전원합의체 decisions). No `overruled_found` was lost and the 20 controls are unchanged (status and statement). Many clean or `case_not_found` results for declaration-only precedents became `overruled_found` (the "…하는 바이다", ";" list and "폐기키로" forms) or `possible_overruling_needs_review` (62다836 among them); each was read against the decision text. Re-run after the review follow-ups, with a further control group of precedents that modern 전원합의체 decisions cite as support (2001다78256, 2001다73183, 78다1811, 79다2141, 85누883, 87누438 and others): no `overruled_found` lost, every control unchanged; 68도754 (set apart in 85도1367) and 63후45 (only a modifier in 81후56) are clean again, while 62다836, 67다874 and 70후19 stay leads. After the second review: the precedents 78다58 follows (4291민상577, 65다1043, 67다1640, 68다490, 68다1005, 70다53, 71다1897) give no lead, and 77다268, which it discards, stays `overruled_found`. Still missed: precedents cited in 단기 or "제…호" spelling, which the full-text search does not find.

#### law.go.kr transient failures retried once; `article_penalties` by 약칭 reaches the 시행령 별표 (issue #141)
- Why: `article_penalties(정보통신망 이용촉진 및 정보보호 등에 관한 법률, 44의7)` answered "확인 필요: 시행령 본문을 읽지 못해 … (UPSTREAM_ERROR)" because lawService gave an empty-body 404 once; the same URL answered normally right after. `LawAPIClient.get` failed on the status at once.
- Retry: `LawAPIClient.get` sends a request once more, after a short pause, when law.go.kr answers 5xx or 404 with an empty body (lawService and lawSearch). Not retried: other 4xx (a 404 with a page included), 200 bodies (auth failure "사용자 정보 검증에 실패", 미신청, no match) and timeouts. A failed answer is still never cached; a recovered one is.
- Limits: at most one retry per tool call (nested tools share it), and only inside the tool's upstream_calls limit; a tool without one makes at most its declared upstream_calls + 1 requests. A tool with a limit (hard cap `set_call_cap`: article_penalties(as_of), annex_as_of, article_amendment_diff, law_hierarchy's name step; ceiling `set_retry_ceiling`: article_penalties 5, law_hierarchy 5, law_as_of 8 outside the period mode) retries only where the caller says how many requests must still follow (`retry_reserve`) and the retry plus those fit: the body reads of article_penalties and annex_as_of, the 시행령 search of article_penalties (one left for its body), law_hierarchy's lsStmd request and law_as_of's later-시행일 bodies (the planned ones after it, and the current-version comparison). Elsewhere (name searches, history paging, the rest of law_as_of, article_amendment_diff) no retry is sent: it could take a slot a later step needs (CALL_BUDGET, or a request past the ceiling), so the first error comes back as before. A retried 법률 body in article_penalties uses one of its 5 calls, so the 시행령 별표 (or, with as_of, the extra same-name search) may then not fit; the response says so ("호출 상한" warning). No retry either when the time budget (context deadline) is nearly used up; one that times out or cannot connect gives back the first answer.
- Counting: a retry that is sent counts as a request in the request log, in the logical count (`upstream_calls`), and in the `upstream_calls` of prec_status and law_constitutional_check. A retry that is not sent counts nothing. The failure is logged as an error once, not again for the retry.
- 약칭: `article_penalties("정보통신망법", …)` spent 3 name searches (eflaw: 0 rows, 약칭 lookup on target=law, eflaw by the official name) before the law body, so the 시행령 search and body did not fit and were skipped with "호출 상한". When the calls left have no room for the 시행령 search, its 현행 row is now taken from the law's own name search page (it lists "<law> 시행령" too; only when exactly one 법령ID of that name is 현행 there), and only its body is read. Checked live: 정보통신망법 제44조의7 now reaches the 시행령 과태료 별표; official names and articles without a 과태료 clause take the same path as before.
- Unchanged: tool descriptions, parameters and policies; error codes, messages and `failed_sources` of every error (a retry that fails again, or is not sent, gives the same error as before). Not covered: `article_penalties(as_of)` by 약칭 still uses its 5 calls before the 시행령 and says so; call it with the official name.
#### `prec_status`: the clean result leads with what was read, in positive wording (issue #146)
- Why: for a precedent that later 전원합의체 decisions cite without any change marker, with every candidate read (`no_overruling_found_in_searched_set`), the statement ended "…변경 표시를 찾지 못했습니다. 변경되지 않았다는 뜻이 아닙니다 — 확인 필요." Models then withheld the answer even when "not overruled within the scope read" was the right one. Same fix as #138 for `law_constitutional_check`. The user decided (2026-12-25) to revisit this wording, which had been left as it was.
- `no_overruling_found_in_searched_set`: the statement now says what was read, then the scope as a separate positive sentence, e.g. "2000다72572: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 2건(후보 2건 전부)을 읽었고, 이 판례를 지목한 변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)는 0건입니다. 그중 2건은 이 판례를 변경 표시 없이 인용합니다(cited_without_change_marker). 전원합의체가 아닌 이후 인용 판결 34건은 읽지 않았습니다(later_non_en_banc_citing_count). 확인 범위는 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결의 변경 표시입니다. 사건번호를 적지 않고 변경한 판결, 검색 색인에 없는 판결, 표기가 다른 인용·결합사건 뒤 번호만 인용한 판결, 하급심 파기·취소, 헌재 결정, 법령 개정에 따른 실효는 따로 확인해야 합니다." With no later 전원합의체 candidate: "이 사건번호를 본문에 적은 판결 6건 중 이후 대법원 전원합의체 판결이 없어 읽을 전원합의체 후보 0건입니다." No double negative, and no "확인 필요" unless a read decision has an undirected change declaration or the local dataset disagrees (review follow-ups below).
- `incomplete_search`: the statement also leads with what was read ("후보 2건 중 1건을 읽었고, 읽은 판결에서 이 판례를 지목한 변경 표시(…)는 0건입니다."), then "일부만 확인한 결과입니다: <reasons>." and ends "읽지 않은 부분의 변경 여부는 확인 필요(incomplete_search)." It no longer says "판단할 수 없습니다".
- Unchanged: `overruled_found`, `possible_overruling_needs_review` and `case_not_found` statements (the last two keep "확인 필요"), and the `prec_service(check_overruled)` time-budget and busy statements.
- Caveat: the last item now reads "no_overruling_found_in_searched_set은 읽은 전원합의체 판결에 대한 결과입니다(후보가 0건이면 읽은 판결이 없습니다). 검색 범위 밖은 확인하지 않았습니다." The prec_status description drops "treat as 확인 필요" for that value (3 bytes shorter). `citation_verdicts` copies the prec_status statement as is, so it follows.
- No logic change: status values, fields and their meanings, `searched_scope`, policy and upstream calls are unchanged. Additive keys only (below).
- Review follow-ups (each bullet names the commit that made the change):
  - e0aa336 (review of e89c767): an undirected change declaration ("…판결들은 이 판결의 견해에 배치되는 범위 내에서 모두 변경하기로 한다", naming no case) in a read decision that cites this case only in 참조판례 or not at all was dropped, and the statement read fully clean. Each `cited_without_change_marker[]` item now has `generic_change` (an object `{"field": <field name>, "quote": <the declaration text>}`, or null), and the statement adds "읽은 판결 중 1건(2008다1)은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다 — 이 판례가 대상인지 확인 필요(cited_without_change_marker[].generic_change)." The status stays `no_overruling_found_in_searched_set`.
  - e0aa336: a disagreeing local `dataset_check` (dataset_only, dataset_needs_check, conflict_in_dataset) on a clean or unfinished scan appends "로컬 데이터셋(dataset_check, 초안)에는 이 판례의 … 기록이 있습니다(status …) — 원문을 확인하세요(확인 필요)."
  - e0aa336, wording: the marker phrase is "이 판례를 지목한 변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)", as in the first caveat; read decisions are "이 사건번호를 본문에 적은" ones; read decisions without a citation of this case are counted ("나머지 1건은 본문에서 이 사건번호 인용을 확인하지 못했습니다."), and an item with no citation is never called "인용"; the scope sentence adds 사건번호를 적지 않고 변경한 판결 and 검색 색인에 없는 판결; 0 rows found gives "이 사건번호를 본문에 적은 판결을 검색에서 찾지 못해 읽을 전원합의체 후보 0건입니다(인용 표기가 다르면 검색되지 않습니다)."; an unfinished scan with no candidate in the listed rows gives "조회한 목록(…판결 300건)에는 이후 대법원 전원합의체 판결 후보가 없습니다." and the non-전원합의체 count; an unknown 선고일 adds "'이후'는 사건번호 연도로 판단했습니다".
  - 978fe61 (review of e0aa336): a supporting citation hid the `generic_change` hint only when it is the majority's (`opinion: "majority"`; a dissent's "… 등 참조" no longer does) and its sentence does not describe prior case law. Each cited item in `find_evidence` output (`cited_as`) gets `prior_view` (additive): true when the citing sentence has a past-view word (판시하여 왔다, 견지하여 왔다, 판단하여 왔다, 해석하여 왔다, 설시하여 왔다, 종래, 기존, 그동안, 이와 달리) or the cited view is rejected right after it (그러나 … 유지하기 어렵다 / 따르기 어렵다 / 유지할 수 없다 / 따를 수 없다 / 타당하지 않다). (Superseded by the next bullet: the hint is no longer hidden.) The dataset sentence names the kind of record: "검증된 변경 기록" (dataset_only), "확인 전 변경 기록(등급 …)" (dataset_needs_check), "서로 다른 기록" (conflict_in_dataset).
  - e0aa336, `prec_service(check_overruled)`: the note now reads "'not_found_in_scan'은 읽은 후보에 대한 결과이며, 하급심 파기·헌재 결정·법령 개정은 따로 확인해야 합니다." The prec_service description says "is for the candidates read" (same length). tools/list is 3 bytes under main.
  - da81948 and 4842086 (review of 978fe61): the hint is fail-safe. Opinion headings the parser does not read (an old title such as 대법원판사, a heading with no name, a long name) count as the majority, and past-view wording varies too much for a word list, so the hint was still dropped in such cases. Now every read decision with an undirected declaration that is in `cited_without_change_marker` has `generic_change` set and the statement always carries a 확인 필요 sentence. New additive bool `generic_change_cited_as_support`: true when the majority cites this case as plain support (`supporting`, `opinion: "majority"`, `prior_view` false); then the wording is softer: "읽은 판결 중 1건(…)은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다. 이 판례는 그 판결에서 근거로 인용된 것으로 보이나, 변경 대상인지 확인 필요(cited_without_change_marker[].generic_change)." The wording does not name the opinion, since a dissent the parser does not recognise also gets it. Otherwise the stronger "… — 이 판례가 대상인지 확인 필요(…)" stays. `prior_view` only chooses the wording; it also matches 보아 왔다, 판시한 바, 판시하였다, 취지로 판시, and after the citation 유지될 수 없다, 찬성할 수 없다, 재검토, 변경되어야. Trade-off: more clean results now carry a 확인 필요 sentence, including a genuine supporting citation such as 2013므2250's of 92다17754 (soft wording; status unchanged). A missed check of an overruled case costs more than an extra check.
  - Review of 4842086: `citation_verdicts` adds the reason code `overruling_generic_declaration` when any `cited_without_change_marker[].generic_change` is set (additive; the verdict is unchanged). With two or more such decisions the soft sentence says "각 판결에서" instead of "그 판결에서".
- Live check 2026-12-25, main c274564 vs this branch, 8 public case numbers (77다268, 72누207, 94므1713, 88다카16867, 2000다72572, 2000다72572 with `max_scan` 1, 2010다28604, 2099다99999): `overruling_status`, `upstream_calls` and scope counts identical; only the statement of the clean and incomplete results changed. Re-run after each review follow-up: the same. After the fail-safe change, 92다17754 (also checked, same status and calls as main) shows the soft hint for 2013므2250, as expected; none of the 8 cases above shows a hint.

#### `article_penalties`: every 항·호 of the clause, uncovered 항, one-항 queries, plain wording (issue #139)
- The 항 scope was lost: a clause naming "제60조제1항ㆍ제2항ㆍ제4항 및 제5항" gave `reference` "제60조제1항" and a statement without any 항, so 제60조제6항·제7항 read as punished; 근로기준법 제23조 read "제107조제1항(징역 5년 이하·벌금 5천만원 이하)" although 제107조 names only 제23조제2항 (제1항, 부당해고, has no penalty in that law). `reference` is now read with list carry-over and lists every 항·호 ("제60조제1항ㆍ제2항ㆍ제4항ㆍ제5항", "제76조의3제2항ㆍ제4항ㆍ제5항ㆍ제7항"; "같은 조 제4항 본문ㆍ제7항" keeps 제7항); a hit that names only some 항·호 gets `article_scope` and the statement says so ("제107조제1항(제23조제2항 위반; 징역 5년 이하·벌금 5천만원 이하)").
- New field `uncovered_paragraphs` (only when the article has numbered 항, every direct hit names some 항·호 of it, and some 항 are left): the 항 that no clause of the law's 벌칙 provisions names at all ("직접 가리키는 벌칙·과태료 조항이 없는 항: 제1항(uncovered_paragraphs)"). A 항 named anywhere in those provisions is never listed: inside a 준용 parenthesis, in a 과태료 clause under a "부과ㆍ징수" title, in "…제74조제1항을 위반하여 … 제1항과 같은 형에 처한다", in a 가중 or 공무원 의제 clause. 삭제된 항 are left out.
- One 항: `article` accepts "제23조제1항" (also "23조 2항"). `penalties` then holds the direct clauses for that 항 (or for the whole article), `other_paragraph_penalties` the direct clauses for other 항 only, and `paragraph` the 항. When none names it: "근로기준법 제23조제1항을 직접 가리키는 벌칙·과태료 조항은 없습니다(제107조제1항은 제23조제2항만 가리킵니다; other_paragraph_penalties)." A 항 the article does not have (삭제, or no numbered 항) gives a `paragraph_not_found:` warning and the whole-article answer. A separate `paragraph` parameter does not fit the tools/list size ceiling: it costs 98 bytes in its smallest form (`paragraph: int = 0` + one Args line), the headroom was 58; this change adds 3 bytes (the second docstring example is now `article="23조1항"`), headroom 55 (3 after merging with #130's `as_of` and `annex_as_of`).
- Wording: with no direct hit the statement starts "이 법 벌칙·과태료 조항(제107조~제116조)은 제3조를 가리키지 않습니다." (the scanned 벌칙 chapter, then titled articles outside it); with only parenthetical hits or a 처벌 조건 naming the article, "직접 0건: … 중 제X조를 직접 가리키며 형벌·과태료를 정한 조항은 없습니다."; when a clause of the 벌칙 provisions names the article but no sanction was read from it, "직접 0건: …에서 제X조를 직접 가리키는 형벌·과태료 조항을 찾지 못했습니다." plus those clauses (`other_mentions`, at most 10). The scope limit is its own sentence ("확인 범위는 이 법의 벌칙·과태료 조항입니다. 다른 법률의 벌칙, 다른 조문의 준용, 별표(…), 형법 총칙·일반 규정은 따로 확인해야 합니다."); no "\"벌칙 없음\"이 아닙니다" double negative.
- Additive only: `penalties`, `indirect_penalties`, `prosecution_conditions` (and their assertion rule), `fine_schedule` and every existing field keep their names and meanings; without a 항 in `article` the lists are as before. `reference` is the fuller text of the same references. The `not_found_in_this_law:` warning is unchanged.
- Checked: offline sweep of every article of the 204 saved law bodies (21,569 articles), main 65da8a8 vs this branch: penalties lost 0, added 0 (article, 항, 호, role, kinds); `prosecution_conditions` changed 0; `reference` changed on 1,001 of 7,964 hits (784 gain a 항, 129 gain a 호, 83 complete a range with "까지", 5 merge one list: "제70조제1항, 제70조제2항" -> "제70조제1항ㆍ제2항"); `uncovered_paragraphs` on 2,431 articles, (review follow-up numbers below). Live 2026-12-16, main vs branch: 근로기준법 3·4·11·15·19·23·28·36·43·60·76·76의3·97·107, 개인정보 보호법 3·5·28의11, 도로교통법 2·61, 건축법 2, 식품위생법 2·22의3 (penalties, fine_schedule and prosecution_conditions identical; 23 → 제2항 only, 60 → 제1·2·4·5항, 76의3 → 제109조 제6항 + 제116조 제2·4·5·7항, checked against the 벌칙 chapter text) and six one-항 queries. 도로교통법 제2조 now reads "직접 0건: … 찾지 못했습니다" with `other_mentions` 제158조의2(형의 감면), which names 제2조제22호.

- Review follow-up (5dd39d5 review): the first version's own two text checks missed real cases; the reviewer's independent check found 17 punished 항 listed as uncovered. Fixed:
  - A list goes on after a parenthesis ("제79조제2항(제3호는 제외한다)ㆍ제7항", "제155조제1항(…) 또는 제2항(…)", "제249조의18제1항(…) …, 같은 조 제3항(…)"): `reference`, `article_scope` and coverage read the clause with every parenthesis blanked. What a parenthesis names (제외, 준용) is no longer in `reference` ("제47조제1항ㆍ제4항ㆍ제7항", not "…제47조제1항제3호"); a hit named only inside a parenthesis keeps that mention as its `reference`. "같은 항 제3호" continues the 항 named last; "같은 조" right after 「another law」 is that law's.
  - Loose safety net: every article of the law (the queried one aside) whose text holds a sanction word (징역, 벌금, 과태료, 금고, 구류, 과료, 처벌, 처한다, 형에 처, 부과, 죄) is read line by line with no parenthesis or 「」 handling. A 항 written after the article there is never `uncovered_paragraphs`; the article written without a 항 removes them all. The same matches go to `other_mentions` (`text_match: true`, "조문 번호 표기만 확인"), so "…가리키지 않습니다" is said only when this search finds nothing (관세법 제264조의8 ← 제264조의9 처벌, 상법 제20조 ← 제28조 과태료 now read "직접 0건: … 찾지 못했습니다"), and a one-항 query answers "…찾지 못했습니다" instead of "…없습니다" when the 항 is written there. Missing an uncovered 항 is preferred to a false one.
  - The queried article itself a 벌칙/과태료 provision (철도안전법 제78조·제79조, 관세법 제277조), or holding a sanction word: no `uncovered_paragraphs`; the statement says "제N조는 그 자체가 벌칙·과태료 조항입니다".
  - An article not in the body (근로기준법 제999조, 제23조의1): `article_not_found:` warning and "근로기준법에서 제999조를 찾지 못했습니다(이 본문에 없는 조문 번호)." `paragraph_not_found` gives the reason "(조문이 본문에 없음)" then.
  - Re-checked: the reviewer's indep2.py on the 32 laws (5dd39d5: 418 rows, 20 in 벌칙 articles) gives 0 rows; lead.py (5dd39d5: 374 flags) gives 0; 하도급법 제3조⑥⑦⑫ are covered. 204-law sweep vs main 65da8a8: penalties lost 0, added 0, `prosecution_conditions` changed 0; `reference` changed on 1,022 of 7,964 hits; `uncovered_paragraphs` on 2,007 articles (2,431 before the net).
  - Known limits: a 항 written as description, not as the duty violated ("같은 조 제1항에 따른 목적 외의 용도로"), still counts as covered; the loose net also matches another law's article of the same number and non-sanction articles that hold a word such as 부과 or 죄, so `other_mentions` can list clauses that are not about this article, and `uncovered_paragraphs` is given less often; a 항 written only as "같은 항" across sentences is not followed.
- Second review (86315a0): spaced references are one reference ("제13조 제1항 또는 제3항", "제1항 제2호"; before, the whole article); "같은 항 제2호" after other wording takes the 항 named last (공직선거법 제256조제1항제5호: 제108조제11항제2호); a label named twice is listed once (식품위생법 제97조제7호: "제75조제1항, 제75조제2항"). `uncovered_paragraphs` is held back only for an article that imposes a sanction itself (…에 처한다, 과태료를 부과한다, 과징금·이행강제금을 부과할 수 있다), judged on the whole article, no longer for any article that mentions 부과·죄·과태료 (정보통신망법 제44조의7, 공직선거법 제108조⑬⑭ get theirs back; 관세법 제116조 still gets none, because 제110조 and 제116조의2 write 제116조 without a 항). "그 자체가 벌칙·과태료 조항" is said also when the article has hits (철도안전법 제78조·제79조).
#### `law_constitutional_check`: reporting articles with only 합헌·각하·기각 decisions (issue #138)
- Why: for an article whose decisions were all 합헌, 각하 or 기각, the answer read as "cannot tell". The statement gave the counts of candidates but not the outcomes of what was read. Rows titled for no law (재판취소 등, 기소유예처분 등 취소) with no 주문 made the result `incomplete_search` even with nothing unread. A 위헌 of another provision showed `outcome: "위헌"`, and an empty upstream 전문 made the whole answer `needs_review`.
- Statement: unless a decision is adverse, it now opens with what was read, then gives the scope in positive wording, e.g. "형법 제307조: 읽은 결정 8건: 합헌 2·기각 1·각하 5, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건. 후보 41건 중 8건을 읽었습니다(…). 읽지 않은 후보 33건(사건명에 이 조문 3건, 사건명에 이 법률만 1건, 사건명에 다른 법령의 위헌심사 21건, 사건명에 위헌심사 표시 없음 8건)." It ends with "결과 판정에 넣는 후보 중 읽지 않았거나 쓸 수 없는 것이 있습니다(incomplete_search). 결과는 읽은 결정에 한합니다(…)" or "검색 범위 밖의 결정은 확인하지 않았습니다." The statement no longer says "판단할 수 없습니다" or "…뜻이 아닙니다". Review decisions are counted as "검토 필요 N" and their reason follows. The adverse statement is unchanged.
- Low-weight candidates: a tier-3 row whose 사건명 has no statute-review mark (no 위헌, 違憲 or 헌법소원; e.g. 기소유예처분취소, 재판취소 등) is still read within `max_scan`. If it is unread or unusable, it no longer makes the result `incomplete_search` on its own. It is listed in `searched_scope.low_weight_unread` (case numbers), and its `unscannable[]` entry gets `low_weight: true`. A row read with an adverse 주문 is still adverse.
- Contract kept: `not_scanned` is still every unread candidate (low-weight rows included) with the same row shape. `unscannable`, `decision_status` and its values keep their names and meanings. `incomplete_only_other_titles` keeps its formula and meaning: every unread candidate is a row whose 사건명 does not name this law, and the list was not truncated. It is true only together with `incomplete_search`, so it is now true only when at least one unread tier-3 row has a statute-review 사건명. `searched_scope.incomplete` follows the status. The app's N (`not_scanned.length + unscannable.length`) still counts all unread and unusable rows.
- `other_provision`: when the article appears only inside another provision's "중 … 부분" description in the 주문, the record is `outcome: "other_provision"`. It is not adverse and not review. `decided_provision` gives the provision as written, and `decided_provision_outcome` gives that provision's outcome. Examples: 2014헌가16 for 형법 제329조 is 특정범죄가중법 제5조의4 제1항 중 형법 제329조에 관한 부분, 위헌. 90헌마82 for 국가보안법 제7조 is 제19조 중 제7조 및 제10조의 죄에 관한 구속기간연장부분. 2002헌가5 for 국가보안법 제7조 is 제13조 중 "…" 부분. `outcome` never says 위헌 for these. Only this clear shape is read: a different head article, then 중/가운데, then the article (or a quote holding it), then the description's own "부분", with no outcome, topic marker or 을/를/이/가 in between. The parts of one description may be listed ("중 ‘A’에 관한 부분 및 ‘B’에 관한 부분"). Every mention of the article in the 주문 must have this shape. If the article is also a subject, has its own outcome (2024헌바22 for 집시법 제6조 stays `inner_reference` review), sits next to an unattributed adverse 주문, or the outcome is hedged or a 부분합헌 ("…부분 이외에는"), the earlier rules apply.
- No 주문 upstream (2017헌바456, 2016헌바361: 전문 length 0): the outcome is read from 판시사항 only when that is unambiguous. Every question must be marked (소극), and each question on the article must ask whether it violates the Constitution ("…에 위반되는지 / 침해하는지 여부"). Then the outcome is 합헌 (헌가, 헌바), 기각 (헌마) or `other_provision`, with `outcome_source: "판시사항"` (otherwise `"주문"`) and an `outcome_note` starting "주문 미제공". A (적극) mark, or 위헌·헌법불합치 wording in the majority part of 결정요지 (before the first "재판관 …" opinion), stays `needs_review` (`outcome_unknown`, reason "주문 미제공: …"). A tier-2/3 row whose questions are all (소극) and none is on the article is dropped as unrelated (2016헌마54 for 민법 제839조의2). Anything else is `unscannable` with reason "주문 미제공(…)". None of these makes the whole answer review. A 전문 with single-spaced headings ("…주 문이 사건 심판청구를 각하한다.이 유1.", 2009헌마468) is now read.
- Item 5: a tier-2/3 row is dropped as unrelated when three things hold: the 주문 names other articles but never this number, the 심판대상조문 names the article only inside another provision's own text (after its heading "(제목)" and then "①…"/"1."/"…다.", or in its "중"/quote), and no other field ties it (`dropped_no_article_in_order[].reason`). This covers 99헌바112 for 형법 제355조, where 새마을금고법 제20조 quotes the article, and 93헌바59 for 형법 제329조.
- Wording: the "단서(lead)" caveat comes first only for adverse and needs_review results. Otherwise the first caveat is "law_as_of의 in_force는 이 결과와 별개입니다. …". The last caveat now reads "no_adverse_decision_in_searched_set은 읽은 결정에 대한 결과입니다. 검색 범위 밖의 결정은 확인하지 않았습니다." The 한정합헌 note starts with "합헌(조건부, 한정합헌)" and no longer says "…위헌일 수 있다". The `outcome` value `한정합헌` is unchanged.
- New fields, additive only: per decision `outcome_source`, plus `decided_provision` and `decided_provision_outcome` on other_provision records. In `searched_scope`: `not_scanned_by_title` (`article_in_title` / `law_in_title` / `other_review_title` / `no_review_title`, counts of `not_scanned`), `low_weight_unread`, `unscannable[].low_weight`, and `dropped_no_article_in_order[].reason` (#138 drops only). The tool description, parameters, policy and upstream calls are unchanged.
- Live check 2026-12-16, main 65da8a8 vs this branch. The 주문 of every changed classification was read.
  - The 11 public articles (형법 제314·307·311·250·355·347·30·329조, 국가보안법 제7조, 근로기준법 제11조, 민법 제1000조):
    - With every candidate read: main gave no_adverse 4, incomplete 3 and needs_review 4. The branch gives no_adverse 11.
    - At the default `max_scan` 8: main gave incomplete 10 and needs_review 1. The branch gives incomplete 11, because tier-1, tier-2 or statute-review tier-3 rows remain unread. The statement now leads with the outcomes read.
  - The 48-article adverse and control list at `max_scan` 12:
    - adverse 29 → 29, with the same adverse decisions for every article.
    - needs_review 5 → 1: 근로기준법 제23조 stays review.
    - incomplete 7 → 9 and no_adverse 7 → 9.
    - Upstream calls are the same (at most 14).
    - 국가배상법 제2조 and 특정범죄가중법 제5조의4 moved from review to incomplete. 2013헌바22 and 2018헌바209 are now read from 판시사항 (합헌), and unread candidates remain.
  - Adverse controls are unchanged: 집시법 제10조 (2008헌가25 헌법불합치, 2010헌가2 and 2011헌가29 한정위헌), 제11조 and 제22조; 형법 제241조; 민법 제809조 and 제815조.
- Corpus check (787 live 주문, every article × law reading, main vs branch): 1,017 pairs, of which 151 change.
  - All 151 go to `other_provision`: 89 from review and 62 from a clean non-specific 합헌/각하.
  - None goes from adverse to anything else.
  - Most are 양벌규정 decisions ("제91조 중 '… 제87조 … 위반행위를 하면 … 벌금형' 부분"), where the underlying offence article is not decided.
- `not_scanned` is kept complete on purpose (issue item 6). The LexAgent app (PR #314) counts unread candidates as `not_scanned.length + unscannable.length` when `incomplete_only_other_titles` is true. A shortened list would undercount it without an app change, so only the statement collapses the list into counts by title tier.
- Review follow-ups (986853d review):
  - 판시사항 polarity: a question asked in the positive or negated form is never read as 합헌. This covers "헌법에 합치되는지 / 부합하는지 / 정당화되는지 / 합헌인지 여부(소극)" (2002헌바104 is 헌법불합치) and "위반되지 않는지". Such a row becomes `unscannable` "주문 미제공".
  - Only "…에 위반되는지 / 위배되는지 / 침해하는지 여부(소극)" (also 반하는지, 어긋나는지, 과잉형벌에 해당하는지) reads as 합헌 or 기각.
  - A (적극) mark anywhere in 판시사항 (also not after "여부") is adverse.
  - The 결정요지 guard also catches "헌법에 위배된다", "헌법에 합치하지 아니한다", "침해한다", "위헌…결정", "위헌으로 선언" and "…위반된다고 할 것이다". The majority part now ends only at an individual opinion ("재판관 갑, 을의 반대의견", "[반대의견]"); "재판관 전원의 일치된 의견으로" is the majority itself.
  - A 판시사항 that names the article only as a point of comparison ("…와 비교하여", "…에 비하여", "…와 달리") is not this article's holding: "주문 미제공".
  - The item-5 drop no longer applies when the 주문 has a range ("내지", "부터 … 까지"), an unattributed adverse 주문 or an unparsed 위헌 wording. Those rows take the main path.
  - A rank-3 사건명 ending in "등" ("…취소 등") is not low weight. 2016헌마33, titled "…취소 등", holds 헌법재판소법 제68조 제1항 한정위헌.
  - The statement says "다른 조항 결정 N건(그중 다른 조항 위헌·헌법불합치·한정위헌 M건)…이 조문 자체에 대한 결정이 아닙니다". `decided_provision` drops a leading "청구인 …의" (2021헌마1192).
  - Re-checked live 2026-12-16, 58 articles at `max_scan` 8, main 65da8a8 vs this branch:
    - adverse 28 → 28, with the same adverse decisions for every article.
    - needs_review 4 → 1, incomplete 20 → 21, no_adverse 6 → 8.
  - Effect of the "등" exception:
    - 군형법 제92조의6 at `max_scan` 8 goes from incomplete to no_adverse; its 3 unread rows are 기소유예처분취소.
    - 형법 제307조, 제250조 and 제347조 stay incomplete at 8, with 7, 2 and 4 low-weight rows.
    - With every candidate read, 군형법 제92조의6 and 형법 제307·250·347조 are no_adverse.
  - The corpus check is unchanged: 151 changes, all to other_provision, none from adverse.
- Second review (73bf200):
  - A claim or a citation in 결정요지 is not a holding: "침해한다고 / 침해한다는 / 침해한다거나" (2003헌마601), "침해하여 위헌이라고 볼 수 없다" and a cited earlier "위헌결정" no longer count as adverse wording.
  - The majority part of 결정요지 ends only at a 반대·별개·보충·소수 opinion heading, or at "재판관 …의 위헌의견" (2016헌바361). It does not end at "재판관 N인의 합헌의견", "법정의견" (2021헌바329) or a mention such as "반대의견이 지적하는".
  - The comparison rule applies only when another article is the question's subject. "형법 제311조가 갑법 제5조와 비교하여 …" is still about 제311조.
  - `not_scanned_by_title.no_review_title_etc` (additive) counts rank-3 rows with no statute-review mark whose 사건명 ends in "등". These are counted, not low weight.
  - "(그중 다른 조항 위헌·헌법불합치·한정위헌 M건)" is written only when M ≥ 1.
- `citation_verdicts` (live, 18 articles: the 11 public articles, 민법 제839조의2 and the adverse controls): 2 change.
  - 형법 제311조 goes from `constitutional_needs_review` to `constitutional_incomplete`; the verdict stays `ambiguous`.
  - 민법 제839조의2 goes from `ambiguous` (`constitutional_needs_review`) to `verified`.
  - Every adverse verdict and reason is the same.
  - In the replay fixture, 민법 제839조의2 제3항 "3년" keeps the verdict `mismatch` but loses `constitutional_needs_review`.

#### Overruling dataset v0.2: `manual` status, 확인 필요 grade, evidence fields, block list (issue #132)
- `LEXLINK_OVERRULE_GRAPH` (#98) now loads graph v0.2 (legal-db ae7a799, edges.jsonl sha256 e3888690…, 1,088 lines): 1,088 loaded, 0 skipped (v0.1 code: 1,085, the 3 `manual` lines skipped silently). Status `manual` (paths `["manual"]`, method `manual:user_decision`, a `manual` rationale object) is read. Any other unknown status is still skipped, but now counted per value and logged once per load (a later dataset version cannot vanish silently).
- `single_source` and `manual` edges are grade `needs_check` (확인 필요). They never decide like `verified`: without a verified edge they give the new `dataset_check.status` `dataset_needs_check` (`live_only` when the live scan found the overruling), plus a `statement` saying the dataset holds an unverified (single-source or manual) edge and the original text must be checked. This replaces `not_in_dataset` for those cases (the one intended change on a v0.1 file: 542 of 3,309 key x live-state lookups; everything else is identical, measured against main 65da8a8). Precedence for `status` and `grade` is verified > conflict > needs_check: a verified edge still decides, a conflict edge keeps `conflict_in_dataset` next to needs_check edges, and `needs_check_edges` / `statement` still report those (no such mixed key in v0.1 or v0.2).
- Additive fields. `dataset_check`: `grade` (`verified` / `needs_check` / `conflict` / null), `needs_check_edges`, `statement`, `blocked_edges`. Each edge: `grade`, `grade_reason` (`both_paths` / `declaration_only` / `reference_only` / `single_source` / `manual` / `conflict`), `edge_id`, `method`, `paths`, `tags`, and on manual edges `manual {by, decided_on, basis, basis_quote, basis_span, note}` (bounded like the quote). legal-db measured that edges where both paths agreed were all right (72 of 72) and declaration-only edges were wrong 2 of 24; v0.2 has 138 declaration-only and 112 reference-only single_source edges, so `grade_reason` keeps them apart.
- `citation_verdicts`: `needs_check_edges > 0` with no verified edge and a live scan that did not find the overruling gives `ambiguous` + reason `dataset_unverified_edge` (never `overruled`), also when the status is `conflict_in_dataset`; a failed live check stays `unverifiable` with the reason added. A key with only a conflict edge still does not change the verdict (v0.1 meaning; making it `ambiguous` is a follow-up).
- Block list: `LEXLINK_OVERRULE_GRAPH_BLOCK` names a text file of `edge_id`s (one per line, `#` comments). Listed lines are left out at load time and counted (`blocked_edges`; null without a list), so the frozen dataset file is not edited. The file is read as `utf-8-sig` (a BOM does not hide the first id); every non-comment line must be exactly one `ovr-` + 16 hex id. A list that is set but unreadable or malformed (comma list, quotes, JSON array, two ids on a line) turns the dataset off rather than serve the edges it was meant to hide; listed ids not found in the graph are logged as a warning, and so is a list that is set but holds no id (empty, comments only, a lone BOM; nothing is blocked). In `quote_span` and `manual.basis_span`, `start`/`end` are kept only as non-bool integers (else null) and `field` only as a string. Targets known now: ovr-bb89a7e8827832a7 (77다2427 → 4293민상30, the judgment keeps that precedent) and ovr-8724572e16820df3 (85도1367 → 68도754, only distinguished); the server file is made after the user's approval.
- Live check 2026-12-16 with v0.2 (`prec_status`): 97누7820 `case_not_found` live, `dataset_needs_check` (manual, 2007다27670); 77다268 live `overruled_found` (78다58), `live_only` with one declaration-only edge; 72누207 `agrees` (verified, 84누572); 65다1043 (removed in v0.2) `not_in_dataset`; added edges 81다카545 `live_only` (declaration-only, 88다카33619), 2002다36303 and 76다2476 `agrees`. 4293민상30 and 68도754: `dataset_needs_check` (declaration-only) without the block list, `not_in_dataset` with it (`blocked_edges` 2, 1,086 loaded); `citation_verdicts` for 68도754 `ambiguous` → `verified`. Upstream calls unchanged (the dataset is local).
- Every edge also carries `quote_span` (null when the line has none). For the 3 manual edges `quote` holds the sentence that denies the earlier judgments' effect as case law; `manual.basis_quote` only identifies which judgments. With a manual edge the `statement` adds, by its tags, "판결문에 '변경·폐기' 표현 없음" (`wording_not_overrule`), "대상 목록이 '등'으로 열려 있음" (`list_open`) and always "변호사 검토 전". The statement now says "데이터셋이 변경 판결로 추정한 것".
- `prec_status` description names the new status, `grade` and `statement` (2 bytes shorter). API_REFERENCE gains a "판례 변경 데이터셋" section; OPERATIONS lists both variables.

#### `article_penalties`: narrower demotion of prosecution conditions (issue #122)
- A 호 단서 whose `경우에만` belongs to the condition's own trigger is the condition itself, not a narrowing: "다만, 고소가 있는 경우에만 공소를 제기할 수 있다", "…공정거래위원회가 고발하는 경우에만 …", "…피해자가 고소한 경우에만 …" are `asserted` again (고소, 고발, 고발을 요청, 청구 + 있는/하는/한 + "경우에만 공소를 제기할 수 있다"). Any other `경우에만` still demotes ("협박의 경우에만 공소 제기에 피해자의 고소가 있어야 한다", "폭행의 경우에만 공소를 제기할 수 있다").
- An exception mark in the condition text itself (그러하지 아니하다, 예외로 한다, 제외한다, 적용하지 아니한다) still demotes in every shape, as on main, including 「형사소송법」 provisions ("「형사소송법」 제230조제1항은 적용하지 아니한다" stays a candidate: "제327조는 적용하지 아니한다" would undo the condition). Marks in a 단서 are unchanged.
- When that mark is in the condition text and not in a 단서, the candidate reason is "대상 한정·예외 문구" (before: "단서에 대상 한정·예외 문구").
- Checked offline: every synthetic case demoted by #112 is still a candidate; of the reviewers' 152 synthetic cases (59 + 38 + 55) only the three trigger 호 단서 above turn asserted; the 204-law sweep of saved bodies (21,569 articles, 350 conditions) has 0 changes in `prosecution_conditions` or `penalties`.
- Follow-ups (not in this change):
  - The opposite wording "고소가 없어도 / 고소 없이도 공소를 제기할 수 있다" is not detected (asserted since before #122), nor other sentences with no exception mark that narrow the condition ("「형법」 제260조제1항은 피해자의 명시한 의사에 반하여도 공소를 제기할 수 있다", the 제외하고 form "제1항의 죄는 「형법」 제257조제1항은 제외하고 …").
  - Switching off 형사소송법 complaint-procedure provisions (제230조, 제232조) is left a candidate; a precise reading waits for a real case (none in the 204-law corpus).

#### Search size limit follow-ups: `lstrm_rlt_jo_search` paging (issue #118) and `aiSearch` compact rows (issue #121)
- #118: `lstrm_rlt_jo_search` has no upstream `display`/`page` and its rows are nested under one term (`법령용어 → 연계법령`), so the #106 limits only dropped `raw_content`: "계약" was still 2,362,642 chars. The tool now takes optional `offset` (0-based) and `limit` and pages the nested list itself (rows concatenated over the terms in upstream order; still one upstream call). A paged answer has `offset`, `rows_returned`, `rows_total`, `next` (`{offset, limit}` or null) and no `raw_content` (it holds every row; `raw_content_omitted: true`); an offset past the end warns. Over the hard limit (45,000) the first nested rows that fit stay, with `rows_omitted`, `next` (the requested `limit`, else the number of rows that fit) and a Korean line in `warnings`. Without `offset`/`limit` and within 22,000 the answer is unchanged byte for byte (checked live: "공정한이용", same text as origin/main apart from `request_id`).
- #121: `aiSearch` ignores `page` upstream (checked again: page=2 returns the page 1 rows), so rows cut by the hard limit could not be fetched. Rows are no longer dropped first: the first `k` rows keep full text and the rest become compact (verbose metadata such as 소관부처, 공포번호, 조문일련번호 left out; only 조문내용 is replaced, by `조문내용_발췌`, its first 60 characters; 법령명, 조문제목, the ids and other fields keep their names and values; `compact: true`), with the largest `k` that fits. `rows_compacted` (compact rows actually returned), `rows_omitted: 0`, `next: null`, a warning and the `statement` say so. The warning names the compacted range (rows `k+1`-N) and the full-text call `law_josub(mst=법령일련번호, jo=조문번호)`, with jo written "번호의가지번호" when 조문가지번호 is not 00. Only if every row compact is still over the limit are trailing compact rows dropped (second warning; those rows cannot be fetched with this tool; `rows_compacted` is then the rows left). The description says the tool cannot page.
- Live before -> after (2026-12-16; chars of final text):
  - `lstrm_rlt_jo_search` "계약": 2,362,642 chars, 2,275 rows -> 44,781 chars, 43 rows, `next {offset: 43, limit: 43}`; following `next` took 59 calls (largest page 44,990 chars) and returned all 2,275 rows, identical to the unlimited answer in order. `offset=2270, limit=10`: 5,075 chars, rows 2,271-2,275, `next: null`. "선의": 46,647 (over the hard limit, not cut) -> 44,135.
  - `aiSearch` "뺑소니 처벌" display=30: 38,065 -> 38,065 (all 30 rows full text, no compaction). display=100: 44,827 chars with 34 of 100 rows (66 unreachable) -> 44,393 chars with all 100 rows in upstream order (8 full text, 92 compact); 3 sampled compact rows fetched with `law_josub(mst, jo)`, each ok with the excerpt's start in the article. display=200: 34 of 200 rows -> 118 of 200 (all compact; 82 dropped with a warning).
- Not changed: tool names, `upstream_calls` (1 each), `size` (`lstrm_rlt_jo_search` stays `large`; its `notes` now name `offset`/`limit`). tools/list stays under its size ceiling (the `aiSearch` `display`/`page` lines and the `lstrm_rlt_jo_search` description were shortened; `lstrm_rlt_search`, `dlytrm_rlt_search` and `jo_rlt_lstrm_search` drop the Args line for `ctx`, which the server injects and which is not in their input schema).

#### `law_service`/`eflaw_service`: the TOC view stays within 22K (issue #119)
- Without `sections` (and with `sections="brief"` without `max_chars`), 민법 and 상법 came back as a TOC page of about 25.8K characters, over LexAgent's 24,000-character cut, with no `size_note` (#106 left the brief view out). The TOC page is now measured as sent (pretty JSON, statement included) and, when over `LEXLINK_SEARCH_MAX_CHARS` (22,000), ends earlier; the answer gains a leading `size_note` (after `statement`) that names the range, the next call (`sections="brief", offset=N`), `jo` for one article and `sections="full"` + `offset`/`max_chars` for bodies. No entry is dropped: `next_offset`, `truncated_detail` and the walk deliver every entry once.
- The automatic view's continuation now says `sections="brief", offset=N` in `notice`, `lexlink_notice`, `statement` and `size_note`: with sections omitted, `offset` pages 조문단위 instead of the TOC, so the old "이어 받기 offset=N" led to the wrong view.
- Unchanged: answers already within 22K (형법 12,134, 근로기준법 5,871 characters: byte-identical to main apart from `request_id`), explicit `max_chars`, `jo` + brief, and everything with the limit off (`LEXLINK_SEARCH_MAX_CHARS=off`). No new argument, no tool description change, upstream_calls unchanged.
- Measured live 2026-12-16 (default call, first page / pages): `law_service` 민법 25,887 -> 21,990 (2 pages, 1,337 entries once), 상법 25,815 -> 21,991; `eflaw_service` 민법 25,812 -> 21,989, 상법 25,710 -> 22,000.

#### `article_amendment_diff`: side failure hints follow the error code (issue #120)
- A side whose text could not be read got "잠시 후 다시 시도하세요" for every code but API_NOT_SUBSCRIBED, and the upstream's `hints` and `oc_source` were dropped. Now the retry hint is given only for TIMEOUT and UPSTREAM_ERROR; API_NOT_SUBSCRIBED and UPSTREAM_HTML_ERROR with `may_be_not_subscribed` give the subscription hint (the latter keeps the upstream hints and the flag); every other code (OC_AUTH_FAILED: server IP registration, OC check) keeps the client's hints and `oc_source`. The error code and `failed_side` are unchanged. Live 2026-12-16 with a wrong OC: hints were "retry", now the IP/OC hints with `oc_source: "server"`.

#### `law_service`/`eflaw_service`: calls with `max_chars` or `jo` get a `size_note` over 22K (issue #127)
- A call that names `jo` or `offset`/`max_chars` had no `size_note` even when the final answer (pretty JSON) was over 22,000 characters. Such an answer now gains a leading `size_note` (after `statement`) with its size and the next step: for a paged call a smaller `max_chars` and the same `offset`; for `jo` + `sections="brief"`, to drop sections and pass `jo` alone. The suggested `max_chars` is measured, not estimated: the page is rebuilt with it from the body already fetched for this answer (a pure function: the tool is not run again, so no upstream call and no cache lookup) and must come to 21,000 characters or less, else a lower value is tried down to 1,000. A proportional estimate was not enough because the first page takes 부칙/별표 only when they fit its budget (review: 형법 offset=0 34,907 -> suggested 10000 -> 33,258). When even 1,000 does not fit, the note says to read articles one by one with `jo`. The content is never cut or changed, because the caller asked for it. Answers within 22K are byte-identical.
- Key order: a noted answer starts with `statement`, `size_note`; in a `jo` answer `statement` used to come after `status`/`request_id`/`upstream_type` (e.g. `jo` + `sections="brief"` over 22K). Other keys keep their order.
- Measured live 2026-12-16: `law_service(mst=284389, jo="000300", sections="brief")` 32,695 -> 32,820 (+ `size_note`; `jo` alone is 5,595), `law_service(mst=284415, sections="brief", offset=100, max_chars=24000)` 30,487 -> 30,616 (the suggested `max_chars=15000`: 19,890), `law_service(mst=284415, offset=0, max_chars=8000)` 26,908 -> 27,034 (the suggested `max_chars=6000`: 20,288). Following the suggestion once (re-measured 2026-12-17 after the rebuild change): 193/193 noted pages within 21,000 over 형법 (law/eflaw), 개인정보 보호법, 근로기준법, 민사소송법 and 지방세법 (offset 0/10/60/200, max_chars 8000-24000, sections omitted/brief/full), and 160/160 chains over 민법/상법/형법 (largest 20,998). The suggestion fits that one page only; the next page (`next_offset`) carries its own `size_note` when it is over. Upstream calls, HTTP requests and cache hits/misses equal the plain call, also with the cache off.

#### Law-name lookup failure hints follow the error code (issue #128)
- When `article_amendment_diff`'s date mode failed to resolve the law name (`_upstream_failure_response`), OC_AUTH_FAILED got "잠시 후 다시 시도하세요" and `oc_source` and the client's hints were dropped. The same rules as #120 now apply through a shared helper (`failure_guidance`): the retry hint only for TIMEOUT and UPSTREAM_ERROR; API_NOT_SUBSCRIBED or `may_be_not_subscribed` get the list-API subscription hint; other codes keep the client's hints and `oc_source` (or, without hints, the OC/API-subscription check). Other callers of the same function (law-name and history lookups of `law_as_of`, `law_amendment_summary` and the rest) follow the same rules. Error code, message and `failed_sources` are unchanged.
- Measured live 2026-12-16 with a wrong `oc` argument (`article_amendment_diff(law_name="근로기준법", as_of_old="20250101", as_of_new="20261215", article=2)`): before, the retry hints and no `oc_source`; now the server IP/OC hints and `oc_source: "server"`.

#### `article_penalties`: heavy-line 별표 tables read without `as_of` too (issue #126)
- Decision (2026-12-16, user): the table reading #124 turned on for as_of reads (`normalize_box` for heavy/mixed box lines, a "법조문" 근거 column, a table continued from the previous page) is used on the current path as well. Current 별표 drawn with heavy lines were read as 0 tables (link + "확인 필요"): 도로교통법 시행령 별표 6, 정보통신망법 시행령 별표 9, 국민건강증진법 시행령 별표 5, 건축법 시행령 별표 16, 건설산업기본법 시행령 별표 7, 물환경보전법 시행령 별표 18, 전기사업법 시행령 별표 4.
- Rows of heavy-line tables are set apart by blank lines, not separators. A line without a row label after a blank line that brings a second amount or 근거 to a cell that already has one is now a reason not to read the table (it would have joined two rows: "300300"). The one such line found (정보통신망법 시행령 별표 9, "푸 법 제64조제3항…" whose label lost its ".") is read as its own row only because it is the very next label in order ("투." → "푸"), set apart by a blank line, with its own amounts and 근거 on that line, and no "푸." later in the table; the label stays as printed ("푸").
- Changed current outputs (main 65da8a8 vs this branch): the 333-query set replayed from the 2026-12-16 recording changes in 2 answers (정보통신망법 제44조의7, two spellings: `fine_schedule` 0 → 1 row, 파. 300/600/1,000만원; the "표를 확실하게 읽지 못해" warning gives way to the 일반기준·비고 note); the 204 saved law bodies (21,569 articles, `find_penalties`) do not change; over the 50 과태료 별표 of the recorded and current 시행령 bodies, 6 tables change, all from "not read" to read (109 (별표, article) pairs, 0 → 152 rows in all), and no table that was read before changes. 도로교통법 시행령 별표 6 stays not read: its shared "1) 승합 2) 승용 3) 이륜" amount lists cannot be placed (#130 review M1). Every amount of every changed row lies in its own column of one blank-line-delimited block of that row's published lines (independent cell split): 0 exceptions.
#### `annex_as_of` / `article_penalties(as_of)` follow-ups (issue #129)
- A stale staged version now gives a "확인 필요" warning in `article_penalties(as_of)` as well (law and 시행령; 성폭력처벌법 제42조 on 2014-01-01). One rule names the version announced later and already in force: law_as_of's `announcement_order_inversion` (the latest (공포일자, 공포번호) among the versions in force before the chosen 시행일); annex_as_of and article_penalties used (공포일자, 시행일) and named MST 138766 where law_as_of names 138754. Flagged only for a later date of a staged MST, as before.
- `article_penalties(as_of)` follows an older 법령ID of the same name, as law_as_of and annex_as_of (by name only; 근로기준법 before 1997-03-13 is 법령ID 001769): `same_name_predecessor`, a warning, and the current 법령ID listed in same_name_laws. Its newest-first name page rarely lists the old 법령ID, so one search limited to 시행일 before the first version is used; 5 requests in all (the 별표 of that date is then skipped with the usual "호출 상한" warning). When the cap does not allow it: `CALL_BUDGET` with the hint to call again with the 법령ID law_as_of gives. The helper is shared with annex_as_of.
- `same_name_laws` on the as_of name path: the newest-first page can hold no row of an older same-name 법령ID (근로기준법 001769, 방송법 014463). When that page was full, one default (name-ordered) search adds them while the cap leaves a call; otherwise the answer says the check was not made ("호출 상한 때문에 확인하지 못했습니다"). With a 과태료 and its 별표 read the five calls are used, so the note is what such an answer gets.
- "<registered 약칭> 시행령/시행규칙" that is not itself registered (정보통신망법 시행령, 성폭력처벌법 시행령, 집시법 시행령): the search rewrites it only when the 약칭 is already learned. Cold, it is now derived from the 약칭's official name right after the first search (one 약칭 lookup), so annex_as_of resolves it within 5 calls (measured cold 5, warm 3) and the answer is the same either way (version, rows and warnings).
- Wording: a same-name predecessor already repealed on D is "도 그날 이미 폐지된 뒤였습니다", not "시행 중이었습니다" (방송법 on 1985-01-01); `ANNEX_NOT_FOUND` names the predecessor 법령ID when the version is the old law's (방송법 on 1975-01-01; also `same_name_predecessor` in the error); before the first version the statement no longer says no same-name law was in force when one of another 법령구분/소관부처 was, it names it (해양수산부와 그 소속기관 직제 시행규칙 on 2000-01-01: 008676, 농림수산식품부령). A predecessor already repealed is not called the "현행" 법령ID's. A `CALL_BUDGET` answer of a call that resolved a 약칭 adds a hint to call again with the official name (named when known).
#### 별표 as in force on a past date: `annex_as_of`, `article_penalties(as_of)` (issue #124)
- Why: the 시행령 별표 (과태료 tables) of a past date could not be read; `article_penalties` read only the current 별표 (KR-FeatureCheck D2: 0/15 on pre-amendment dates).
- What law.go.kr gives (measured 2026-12-16): the whole body of one (MST, 시행일) (`lawService target=eflaw`, MST + efYd) carries every 별표 of that version as text (`별표단위.별표내용`) with its `별표시행일자` and PDF/HWP links, back to 1954 for 근로기준법 시행령. Older tables are drawn with heavy and mixed box lines (┏━┯┓ ┃ ┠─┼┨ ┗━┷┛; e.g. 근로기준법 시행령 별표 7 until 2020, 도로교통법 시행령 별표 6 and 정보통신망법 시행령 별표 9 still today) that the table reader did not see. The name search lists only the rows under the queried name (a renamed law keeps its 법령ID: 물환경보전법 시행령 has 33 of its 93 versions under that name), and one name can cover two stretches of a history (시설물의 안전 및 유지관리에 관한 특별법 시행령).
- New tool `annex_as_of(law_name, annex_no, as_of, annex_branch, view, article, offset)`: picks the version in force on D from the 법령ID history with law_as_of's rule (latest 시행일 <= D, a staged MST read at that 시행일; a name is only resolved to its 법령ID, so a name and its 법령ID always give the same version), follows an older 법령ID of the same name (`same_name_predecessor`, as law_as_of, by name only) and returns that version's 별표: `rows` when the table is a 위반행위 | 근거 | 차수별 금액 table read with certainty, otherwise the published lines (`text`). It names `version`, `in_force_period`, `staged`, `promulgated_not_yet_effective`, `not_yet_effective_today`, the 별표's `annex_effective_date`, `pdf_url`/`file_url` and a version `source_url`. A 별표 without text (image/HWP/PDF only) gives `text_available: false` and the links, never the current table; a body whose 시행일자 is not the one asked is an error (`BODY_EFFECTIVE_DATE_MISMATCH`); a missing number is `ANNEX_NOT_FOUND` with the 별표 of that version; before the first version or after repeal is `in_force: false`. The answer is held to about 22,000 characters (`next_offset`). Policy: `law_history`, `derived`, `upstream_calls` 5, enforced as a hard logical-request cap (`CALL_BUDGET`, as `article_amendment_diff`). Usual cost 3 requests (name search, the 법령ID history newest first down to D with every page the cap leaves, the body); a predecessor adds 2.
- `article_penalties` takes `as_of`: the law (벌칙), its 시행령 and the 과태료 별표 are read as in force on D; the statement starts with the date and the versions used and `versions_used` gives them (staged and not-yet-effective marked). Law and 시행령 versions come from their 법령ID histories; the 시행령's 법령ID is taken from the law's own name search page (it lists "<law> 시행령" rows too), so the usual path is 5 requests (law name search, law history, law body, 시행령 history, 시행령 body). The law history may use every page the cap leaves; when nothing is left for the 시행령, the 별표 is skipped with a "확인 필요" warning (never the current one). Without `as_of` the answer is unchanged.
- Review of 2a39f84 and eb0f695: the name rows never pick a version (a renamed law has gaps, and a name used for two stretches hides the gap between them: 시설물의 안전 및 유지관리에 관한 특별법 시행령 on 2018-06-01 got the table from before its 전부개정). Statements name the law under its name on D ("수질 및 수생태계 보전에 관한 법률(현재 물환경보전법)") and say when the version is a staged MST ("단계 시행 MST(시행일 20180118·20190314)의 20180118 본문": law_as_of's rule picks the listed (MST, 시행일), also when a later date of that MST changes the text; when the chosen one is a later date of a staged MST and a version announced after it was already in force, `announced_later_in_force` names it and a warning says the chosen text may be a stale staged one). When a name's 법령ID starts after D, an older 법령ID of the same name is followed as law_as_of does (`same_name_predecessor`; its rows are taken from the name search page when they are there, else one search). `article_penalties(as_of)` runs under a hard logical-request cap of 5 (`CALL_BUDGET`); its `upstream_calls` then counts logical requests. A deleted 별표 (title "삭제 <date>") is `annex.deleted: true`, not "no text"; titles have HTML entities resolved; a 별표 without a number is "별표"; tables of one 별표 with other columns or units give a warning (`table.columns` is the first table's).
- Table reading for as_of reads only (annex_as_of, article_penalties with as_of): heavy/mixed box lines are mapped one-for-one to light ones (`normalize_box`; `source_lines`/`header_lines` stay the published lines), a column titled "해당 법조문" counts as the 근거 column, and a table continued from the previous page that starts with a 하위 행 ("1)") reads the next "2)" as its sibling. The current-text path (no `as_of`) does not use them, so its answers stay as they were.
- Review M1/M1b (table reading, every path): a table whose amounts cannot be placed with certainty is not read (link + "확인 필요"): a row and one of its 하위 행 both carry amounts, only some 하위 행 do (a deleted 하위 행, or one under a 하위 행 that has the amount, is fine), or an amount cell holds an "N)" list that does not run from 1) (도로교통법 시행령 별표 6: the "1) 승합 2) 승용 3) 이륜" list shared by every 목 sits on the lines of the first 목s, so 4의2 나. gave only "3) 이륜자동차등: 5만원"). A line that adds a number to a whole amount ("100", "1,000", "200만원") or another "법 제…" to a whole citation is not read either ("100150"; a wrapped "1,0" + "00" is still joined). Labels such as "1의2." are row labels. Nesting is judged by label style ("가." under a numbered row is above "1)", then "가)", "(1)": 식품위생법 시행령 별표 2 of 2015 reads, "2." › "가." with an amount › "1)" with amounts does not); an unspaced "1)승합" list counts as a list; only "삭제" alone or "삭제 <date>" is a deleted 하위 행. Over 50 swept 과태료 별표, no current-path reading changes.

#### `law_constitutional_check`: candidates titled for another law (issue #110) and attribution follow-ups (issue #115)
- #110, false clean: only phrase-search rows whose 사건명 names the queried law were read. 2024헌바22 (2026-03-26) is titled "감염병의 예방 및 관리에 관한 법률 제49조 제1항 제2호 등 위헌소원" but its 주문 1항 is 헌법불합치 for 집회 및 시위에 관한 법률 제22조 제2항, so `law_constitutional_check(집회 및 시위에 관한 법률, 22)` was `no_adverse_decision_in_searched_set`. The other rows of the quoted-phrase list (사건명 with no law or another law) are now a third candidate tier, read after the two existing tiers within `max_scan` and kept only when their 주문 or 심판대상조문 names the article. Any unread candidate of any tier makes the result `incomplete_search`; the statement gives "후보 N건 중 읽은 결정 M건, 읽지 못한 후보 K건".
- The list rows carry no 주문, snippet or 심판대상조문 (keys: id, 사건명, 사건번호, 종국일자, 링크, 일련번호), so the only free signals are used: 사건번호 types 헌사 (가처분 등 신청), 헌나 (탄핵), 헌다 (정당해산), 헌라 (권한쟁의) never hold a statute 위헌 and are left out (`searched_scope.excluded_non_statute_cases`); inside the new tier the 사건명 sets the order (same article number, e.g. an old law name "공직선거및선거부정방지법 제93조" → statute-review titles with "등" or no provision → one provision of another law → anything else such as 기소유예처분취소).
- `searched_scope` adds `other_title_rows_from_phrase_search`, `other_title_rows_not_scanned`, `excluded_non_statute_cases` and `candidates`. Another law's article in the same 주문 still never becomes adverse (감염병예방법 제22조 from 2024헌바22 is `instrument_unsure` review; live, its phrase search returns no row).
- Policy unchanged: upstream_calls 10 usual / 16 max (name 1~3 + search 1 + `max_scan`, default 8, max 12). Measured live 2026-12-15 on 50 articles (the rv107e list of 43 adverse articles + 7), main 706d354 vs this branch: default `max_scan` 306 → 356 calls in total, at most 10 per article on both; `max_scan=12` 362 → 440, at most 14 on both. Every adverse decision main found is still found at both settings; 집시법 제22조 is now adverse (2024헌바22, 헌법불합치). Statuses at the default: adverse 26 → 27, clean 12 → 7, incomplete 9 → 12, needs_review 1 → 2. New incomplete: 형법 제10조 (24 unread rows titled for other laws), 형법 제250조 (21), 군형법 제92조의6 (3 unread 기소유예처분취소 rows; clean at `max_scan=12`). New needs_review: 민법 제839조의2 (2016헌마54 has no 전문 upstream and its 심판대상조문 quotes 민법 제839조의2; 96헌바14 struck a 상속세법 description that quotes it, an inner reference). `citation_verdicts` (max_scan 12) gives such citations `constitutional_needs_review` / `constitutional_incomplete`; the replay fixture gained the 16 detc bodies it now reads (주문 section only).
- #115, two false adverse results on synthetic 주문 (no live 주문 of these shapes in the 788-decision corpus): a description opened by 을/를/이/가 now closes only at the subject's own "부분" + separator, not at a quote or at "제3조의 ‘영업’ 부분" ("갑법 제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분은 헌법에 위반된다": 제4조 is an inner reference, review, not adverse); "같은 영 제N조" is the queried 시행령's own only when its name is in the 주문 ("을법 시행령 제2조는 …. 같은 영 제3조는 헌법에 위반된다" for 갑법 시행령 제3조: `instrument_unsure` review).
- #115 fail-safe items fixed: a back-reference ("같은 법", "위 법률", "같은 영") keeps the scope across sentences ("1. 을법 제5조 … 2. 같은 법 제6조" is 을법's; 91헌가1 "2. 위 법률 제31조" stays 구 지방세법's); a designator inside a quote whose article is in the same quote ("‘부칙 제3조에 따른’ 부분, 제9조", "‘을법 제3조에 따른’") scopes only that quote; "심판청구 중 갑법 제5조에 관한 부분" is a subject (the 중 splits the 청구); "헌법에 위반된다고 할 것이다" is 위헌 (한정위헌 after a qualifier); "부분ㆍ제7조" starts a new subject; in "갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다" only the restated 제5조 is the subject (제3조 is an inner reference; 96헌마172, where the same article is described and restated, stays 한정위헌).
- #115 left as is (all give review, never a false adverse or clean): another law's 위헌 next to this law's 합헌 for the same number ("갑법 제5조는 위헌. 을법 제5조는 합헌" for 을법 제5조) stays `other_law` review, because a renamed law reads as another law; "중 A, 제9조" (N5) stays an inner reference (closing it would also close "중 형법 제129조, 제130조에 관한 부분"); the literal 한정위헌/한정합헌 lookahead (N9) is unchanged (no literal holding in the corpus).
- Corpus check (788 live 주문, reviewer's cmp.py and sweep.py, main 706d354 vs this branch): 0 decisions change (classification only); adverse→clean 0.
- Review follow-up: a tier-2/3 candidate with no 주문 section and an empty 심판대상조문 (2003헌마127 for 형법 제43조, live) was dropped as unrelated (a clean result); it is now `unscannable` (`reason` "주문·심판대상조문 없음") and the result is `incomplete_search`. An adverse outcome that is inner only by a #115 rule (an open 을/를/이/가 description, a restated 한정 subject, "부분, 제N조에 관한 부분") is review (`inner_reference`) next to the article's own 합헌, never clean. "위반된다고 할 것" is a holding only as "…할 것이다 / 것이므로 / 것이나" (not "할 것은 아니다", "할 것인지 여부"). "중 제3조에 관한 부분ㆍ제4조에 관한 부분" (also "," / "및") is one description (제4조 inner; "부분ㆍ제7조 중 ‘B’ 부분" still starts a subject). "같은 법 제N조" after the queried 시행령 is `instrument_unsure` (also across sentences); "심판청구  중" with two spaces is not a part marker. The incomplete statement reads "후보 N건 중 읽은 후보 R건(이 조문을 다룬 결정 M건), 읽지 못한 후보 K건" (rows read and dropped count as read). `searched_scope.incomplete_only_other_titles` is true when every unread candidate is a row titled for another law (or no law); `citation_verdicts` then adds the reason `constitutional_incomplete_other_titles` next to `constitutional_incomplete` (verdict unchanged). Corpus vs main 706d354 and vs 1f0ab29: 0 changes.
- Final review: "헌법에 위반된다고 할 것" is a holding only as "…할 것이다" / "…할 것이므로". Any other continuation ("할 것이나 … 기각/각하/선언할 수 없다", "할 것이고,", "할 것이지만", "할 것인바", "할 것은 아니다", "할 것인지") is a new review code `hedged_holding` for its subjects (outcome "불명"): never adverse, never clean, and the next clause's outcome is not inherited. A quote that named the queried law no longer hands the bare article after it to the 시행령 named before it ("갑법 시행령 제3조 중 ‘갑법 제5조’ 부분 및 제7조": 제7조 is `instrument_unsure`; main read it as 갑법 제7조, the 83c7113 restore as the 시행령's). With no 주문 section, a tier-2/3 row whose 참조조문 or 결정요지 names the article is kept (`outcome_unknown` review); otherwise it is unscannable. The statement and the `not_scanned` caveat use one count: "후보 N건 중 읽은 후보 R건(이 조문을 다룬 결정 M건, 쓸 수 없는 후보 U건), 읽지 못한 후보 K건" (unscannable rows are read but not usable). Corpus vs main, 1f0ab29 and 1a8bffe: 0 changes.
- Third review: the quote check also covers the queried law as a later designator in one quote ("갑법 시행령 제3조 중 ‘을법 제6조 및 갑법 제5조’ 부분 및 제7조": 제7조 is `instrument_unsure` review; 9be4753 read it as the 시행령's, a clean result). A designator inside a "중 … 부분" description no longer scopes the next subject item ("갑법 제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조": 갑법 제7조); after the description the scope is the one before it when that was this law or another law, otherwise unsure. Leaving a quote or such a description with no designator before it keeps "no scope", so a back-reference after it takes the scope carried from the previous sentence ("1. 을법 제2조 …. 2. 제3조 중 ‘갑법 제5조’ 부분 및 같은 법 제6조": 을법's, `other_law` review; 9be4753 used this law by default). When the 주문 section is missing, or names no article but holds an adverse or hedged outcome ("위 법률조항은 헌법에 위반된다"), 참조조문 / 결정요지 naming the article keep a tier-2/3 row (`outcome_unknown` / `adverse_unattributed` review); a 주문 with no article and no such outcome is dropped as before, so 기소유예처분 취소 decisions whose 참조조문 lists the article (2017헌마1033 for 군형법 제92조의6, 2011헌마651 for 의료법 제56조, 2009헌마205 for 의료법 제91조) are not review. Only a clearly harmless 주문 drops such a row: a 위헌·헌법·합치·효력 token outside every recognized outcome ("헌법에 위배된다", "위헌이다", "헌법불합치 결정을 선고한다", "효력을 상실한다", "헌 법에 위반된다") keeps it as `outcome_unknown` review (c9b52c4 had dropped these as clean). Procedural names are not such tokens ("위헌법률심판제청", "위헌확인", "위헌소원", "헌법소원", "헌법재판소"), and the fallback applies only to rows kept through 참조조문 / 결정요지 (a tier-1 "이 사건 위헌법률심판제청을 각하한다", 2022헌가21 for 국가배상법 제2조, stays a clean 각하). The fallback applies on every tier (a tier-1 or 심판대상조문 row with "위 법률조항은 위헌이다. 나머지 심판청구를 기각한다" was a clean 기각); "위헌확인한다" / "위헌 확인한다" (a verb) is a token, the noun "위헌확인" is not. Follow-ups (not in this change): an article-less "…부분 이외에는 헌법에 위반되지 아니한다" (`except_part`) is dropped like other 합헌 주문; the token check runs only on a 주문 with no "제N조" ("헌법재판소법 제47조 제2항에 따라 위 법률조항은 효력을 상실한다" is dropped); wordings with no token stay unread: hanja ("憲法에 違反된다", "違憲이다"), "…청구를 인용한다", "무효로 한다", "실효된다", "위반되지 아니한다고 볼 수 없다". The read count adds "관련 없는 후보 D건" so the parts add up.
- Third review, never hide an inner adverse outcome: an adverse (or hedged) outcome that reaches the article only as an inner reference is review (`inner_reference`) next to the article's own non-adverse outcome, whatever made it inner (before: only when a #115 rule made it inner; the "부분ㆍ제N조 own 합헌" shape kept by the final review is now review too). One real decision changes, clean → review: 2024헌바22 for 집시법 제6조 (합헌 on its own, and inside the 헌법불합치 description "제22조 제2항 중 제6조 제1항 본문 가운데 ‘옥외집회’에 관한 부분").

#### XML search pages of `display` < 100 (issue #111)
- Bug in LexLink, not upstream: the over-fetch window of the re-ranked search tools (`run_ranked_paging`) asked the upstream for 100 rows with `numOfRows=100`, and set `display=100` only for JSON. The upstream sizes pages by `display` in both formats, so an XML window page kept the caller's display and was then sliced as if it held 100 rows: `law_search` "시행령" XML display=33 page=2 was empty, display=10 page=11 returned rows 11-20, display=60 page=3 rows 81-120. The window now sends `display=100` for XML as well.
- Behaviour change: XML answers with `display` < 100 are now relevance-ranked over the same first-100 window as JSON, and page like JSON. Checked live 2026-12-15 on `law`, `eflaw`, `elaw`, `admrul`, `ordin_search`: XML and JSON row sets are equal at (display, page) (7,1) (7,40) (10,11) (33,1) (33,2) (50,3) (60,3) (97,3) (99,2) (99,3).

#### Search tools: response-size limits (issue #106)
- Why: a search with `display=100` was 60,000-320,000 characters of pretty JSON (`prec_search` "자주점유" `search=2`: 96,469), and generic MCP clients do not read that in place: Claude Code moves a tool result of about 50,000 characters or more to a file. (The LexAgent app is not the reason: it reads `ranked_data`, else the parsed `raw_content`, else the whole answer, serializes it compactly without links and cuts that at 24,000 characters. For tools with `ranked_data` it never saw the duplication below and does not receive `size_note`, `next` or `statement`; for `parsed_data`-only tools it falls back to the whole answer once `raw_content` is gone, so it then does.)
- What made them large (measured 2026-12-15): the same rows twice. In the 96,469-char answer `raw_content` (the upstream JSON as one escaped string) is 53,938 chars and `ranked_data` (pretty-printed) 39,024; per row the detail link (62 chars) and 사건명 lead. Other search tools at `display=100` have the same shape: `law_search` "법" 119,546, `expc_search` 93,162, `elaw_search` 99,214, `aiSearch` 321,952 (full article text per row).
- Two thresholds on the final text, applied to every `*_search` tool and `aiSearch`, with or without `SLIM_RESPONSE`:
  - `LEXLINK_SEARCH_MAX_CHARS` (default 22,000): within it the answer is unchanged byte for byte. Over it, `raw_content` (and the `id_note` explaining it; the ordin_service id hint stays) is left out when `ranked_data`/`parsed_data` carries the same rows: `raw_content_omitted: true` plus a Korean `size_note`. No row is lost. The duplicated `raw_content` also goes first when only the hard limit is on. For `prec_search` with `duplicate_groups`, grouped-away rows keep only their summary fields there (the note says so).
  - `LEXLINK_SEARCH_HARD_MAX_CHARS` (default 45,000, under the ~50K spill): only if the answer is still over it, trailing rows are dropped (tools with `display`; the first N rows stay in the tool's order; a body that only exists as `raw_content`, e.g. unranked `elaw_search`, is cut inside the JSON string with `raw_content_partial`). The cut is reported in `warnings` (a channel clients such as LexAgent forward), plus `rows_returned`, `rows_omitted`, `total_count`, `next` (`{page, display}`, `overlap_rows` when no exact boundary exists) and `size_note`; `statement` is rebuilt; `duplicate_groups`, `date_warning_rows`, `rows_before_grouping` and `case_type_filter.rows_after_filter` follow the kept rows; `ranked_data.display/numOfRows` keep the requested values. Offsets use the display the tool served (`law_search`, `ordin_search`, `lnkLs_search` serve more than 100; a `display_capped` warning means 100).
  - `next` is null when following it could skip rows: a page re-ranked within one upstream page (keyword search with display=100 on page 2+, display > 100, or `lnkLs_search`, which ranks without the over-fetch window), where smaller pages rank another set; `refetch` then gives consecutive pages of a display of 100/50/25/20/10/5/1 (the largest that fits) that hold the same upstream rows again as a set, with `rows_from`/`rows_to` and the exact page numbers in the warning (a prime display such as 97 or 101 no longer means ~100 calls of display 1). `type="XML"` pages like JSON and gets the same `next`/`refetch` (see the #111 fix). The `sort` advice appears only for `prec/detc/expc/decc/special_decc_search`, where `sort` turns the re-ranking off. Also null for `aiSearch` (`page` ignored: the dropped rows cannot be fetched with this tool) and `prec_search` with `case_type`.
  - Offsets use the display the tool served: the requested one (`law_search`, `ordin_search`, `lnkLs_search` serve more than 100), 100 with a `display_capped` warning, or, when a page that is not the last holds fewer upstream rows than requested, that row count (silent upstream caps, only a fallback: it cannot see a cap near the last page). The tools that served 100 for display=150 without saying so now cap `display` at 100 themselves and add the usual `display_capped` warning: `cgm_expc_search`, `oldAndNew_search`, `thdCmp_search`, `lstrm_search`, `licbyl_search`, `lsHstInf_search`, `lsJoHstInf_search`, `delHst_search`, `lsAbrv_search` (the third review lost 4, 30 and 84 rows on lsHstInf p4, licbyl p48 and lsJoHstInf p30 at default limits before this). Under SLIM_RESPONSE the warning counts the rows left after SLIM ("(SLIM_RESPONSE 적용 후)").
- No new parameter (a `raw_content` opt-in on 30 tools did not fit the tools/list size ceiling; `raw_content` still comes whenever the answer is within 22,000). Tool names, parameters, descriptions, `_meta["lexlink/policy"]` and upstream calls are unchanged; internal callers (chain/composite tools) get whole pages as before.
- Service tools are not cut. A whole-text answer of the paged service tools (`prec/detc/expc/decc_service`, `law/eflaw_service`; `sections` omitted or `"full"`, no `offset`/`max_chars`, not one article or a TOC) over 22,000 keeps everything and gains a `size_note` with its final size and `offset=0, max_chars=N` (N = (22,000 - 3,000) / (1.25 x this answer's ratio of final-text characters to document-text characters); `law/eflaw_service` also suggest `jo`). `prec_service` `sections="summary"` that falls back to the whole text (`summary_fallback`, empty 판시사항·판결요지; 538,366 chars for id 220037) gets the same note, naming `sections="full"`. Every page with the suggested N, measured 2026-12-15: `law_service` 민법 (792,748 chars, max_chars=4000) 39 pages, largest 17,640; 형법 13 pages, 15,236; 상법 62 pages, 15,386; `eflaw_service` 민법 39 pages, 19,578; 형법 16,297; 상법 63 pages, 16,286. `detc_service` 2016헌나1 (84,091) 14000: first four 14,688-14,798; `prec_service` 2018다248909 (30,829) 14000: 14,946 / 14,437 / 3,343.
- Live before -> after (2026-12-15; chars of final text; "app" = compact `ranked_data` without links):
  - `prec_search` "자주점유" search=2: display 50: 48,471 -> 21,491, 50 rows (app 10,111 both); display 100: 96,469 -> 42,587, all 100 rows (app 20,316 both).
  - `law_search` "법" display 100: 119,546 -> 44,707, 84 rows, next page=2 display=84; following it covered all 100 rows.
  - Re-ranked page 2 (the review's repros, which lost 17-18 rows with the first version): `law_search` "시행령" 95,340 -> 44,543 (85 rows) and `admrul_search` "규정" 90,848 -> 44,915 (90 rows), each `next: null` + `refetch` page 3-4 display 50; the refetch pages returned every row of the original page (0 lost). `prec_search` "손해배상" search=1 page=2: 79,793 -> 44,479, all 96 rows (no cut).
  - `elaw_search` "법" display 100 (raw only): 70,832 -> 44,669, 88 rows, next followed with 0 lost.
  - `detc_service` 2016헌나1 `sections="full"`: 83,950 -> 84,091 (unchanged + note).
  - Display > 100 at forced limits (soft 4,000 / hard 8,000; the second review's repros that lost 97/88/17 rows): `law_search` "시행령", `ordin_search` "조례", `lnkLs_search` "법률" display=150 page=2 now give `next: null` and a `refetch` over upstream rows 151-300 (0 lost); `law_search` "*" display=150 page=2 gives next page=13 display=13 overlap 7, followed with 0 rows lost; `trty_search` "협정" sort=lasc page=2 gets no `sort` advice.
  - Third review (2026-12-15): `cgm_expc_search` 고용노동부 "근로" display=150 page=2 at hard 30,000 (lost 12 rows before): 29,802 chars, 71 rows, `display_capped`, refetch page 3-4 display 50, 0 lost; at forced limits display 101/150 pages 2-4: 0 lost each. Silent caps (`oldAndNew`, `thdCmp`, `lstrm`, `licbyl` display=150 page=2, forced): `next` followed with 0 lost. `law_search`, `ordin_search` display 101/150 pages 1-3 and `lnkLs_search` display 101/150, forced: refetch with 0 lost.
  - Verified `next`/`refetch` only on those calls and in the offline tests (upstream-order, re-ranked and silently capped fakes), not in general.
- Not covered (follow-up): `lstrm_rlt_jo_search` (no `display`, rows nested under one term) only loses `raw_content`: "계약" 4,957,660 -> 2,362,669 chars, still far over the hard limit (fixed by #118 above). HTML answers (`type="HTML"`) are unchanged. The default brief/TOC views of `law_service`/`eflaw_service` (no `sections`, no `jo`) are about 25,800 chars for 민법/상법 with no note (unchanged here). In `lsJoHstInf_search` the rows come in the same order for every `display` (raw crawl of all 3,693 rows for 2024 at display 100/33/10/7: identical at every position); only tied entries inside one row's `조문정보.jo` (same 조문번호, different 조문시행일) swap places and get another `num`. No row is lost or repeated.

#### `article_penalties`: prosecution conditions follow-ups (issue #112)
- 호 단서: a condition in the 단서 of an offence 호 under a sanction clause is read (의료법 제88조제1호 단서 "제19조, 제21조제2항 … 또는 제69조제3항을 위반한 자에 대한 공소는 고소가 있어야 한다"; 제87조의2제2항제2호 단서, 제12조제3항 반의사불벌). It covers only that 호 (`applies_to`, never 제87조의2제1항제1호), sets `item_proviso`, and is asserted only when that 호 is one of the answer's direct penal clauses and the usual rule holds; otherwise a candidate ("호 단서의 조건(그 호가 응답의 벌칙 항·호가 아님)", e.g. 의료법 제40조의2 named only in a 준용 parenthesis). An 호 under a condition clause is still read with that clause.
- Wording: "…가 고발하는 경우에만 공소를 제기할 수 있다" is `고발필요` (대규모유통업법 제42조①) and "고소가 있는 경우에만 …" is `친고`. "공소시효 … 공소를 제기할 수 없다" is no condition.
- Titles: articles outside the 벌칙 provisions are also read when their wording is a condition, whatever the title (형법 제110조 피해자의 의사 for 제107조~제109조; 교통사고처리 특례법 제4조① for 제3조, a candidate with "전제 요건(보험 또는 공제에 가입된 경우)").
- 준용: an article that applies a condition article of the same law ("제328조의 규정은 제329조 내지 제332조의 죄 또는 미수범에 준용한다", "…본장의 죄에 준용한다", "…피해자의 친족인 경우에는 제328조를 준용한다") gives `matched_via: mutatis_reference` with `via_mutatis_mutandis` {article, same_law: true}, `condition_text` (the applied condition) and the prerequisite. Always a candidate ("제328조 준용", "전제 요건(피해자의 친족인 경우)"): 형법 제329조·제330조·제331조의2 (제344조), 제347조·제350조 (제354조), 제355조·제357조·제360조 (제361조), 제362조 (제365조①). 제333조 (강도) gets none.
- "…때에도 전항의 형과 같다" is a sanction clause of the article itself (형법 제317조②), so 제318조 "본장의 죄" covers 제317조제1항 and 제2항.
- The prerequisite reason names the real wording: "전제 요건(그 수표를 회수한 경우)" (부정수표 단속법 제2조④, was "친족·일정한 경우 등"), "전제 요건(피해자의 친족인 경우)" (형법 제328조).
- The 반의사불벌 inside 저작권법 제140조 단서 제1호 ("제136조제3항제3호 및 제4호(제124조제1항제3호의 경우에는 …)") now also attaches to 제136조제3항제4호 when 제136조 is queried (candidate, `nested_in_proviso`).
- Review follow-up: "…같은 범죄사실로 다시 공소를 제기할 수 없다" (재소 금지, 가정폭력처벌법 제16조, 아동학대처벌법 제33조) is no condition. An `other` condition found only by its wording (no 고발/고소/공소 title) attaches only when it names a penal clause of the answer or the penal article queried itself, never through a duty or procedure article (가정폭력처벌법 제40조, 아동학대처벌법 제36조 no longer get one). A 호 단서 that names nothing is about that 호 itself: 약사법 제93조제1항제2호의3 "다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다" is asserted 반의사불벌 for 제22조의2; 주민등록법 제37조제1항제10호 단서 is a candidate with "전제 요건(직계혈족ㆍ배우자ㆍ동거친족 또는 그 배우자 간)". The 준용 of 제328조 also reaches the 미수범 articles (형법 제342조 via 제344조 "…또는 미수범에 준용한다", `reference` "제329조부터 제332조까지의 미수범", `attempt: true`; 제352조 via 제354조 "본장의 죄"), always as candidates. The prerequisite wording starts after the subject ("피해자의 친족인 경우", "보험 또는 공제에 가입된 경우"). The `article_scope` of a penal article's own condition leaves out references inside parentheses (의료법 제88조: 제19조, 제21조제2항, 제69조제3항; no 제40조의2제4항). An 호 단서 naming the queried article reads "제87조의2제2항제2호 중 제12조제3항 위반(반의사불벌)" in `statement`.
- Second review: a 호 단서 that names nothing is asserted only when it is the bare condition ("다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다", 약사법 제93조제1항제2호의3; "다만, 고소가 있어야 공소를 제기할 수 있다", 응급의료법 제60조제3항제2호). A subject or object before the condition ("…자는", "…자에 대하여는", "…죄는", "… 중"), another law (「…」), 전호/전항, a second clause ("…으나", "그러하지 아니하다"), "…사람은", "…경우에만", an exception ("예외로 한다", "제외한다", "적용하지 아니한다") or kind `other` makes it a candidate with "단서에 대상 한정·예외 문구". The same reason is given when a condition or its 단서 carries an exception without a reference the parser can tie ("다만, 상습적으로 범한 자는 그러하지 아니하다", "제1항의 죄(상습범은 제외한다)는 …", "…이를 적용하지 아니한다"). Checked on the 204-law offline sweep: the asserted set (167) is unchanged. The statement of an attempt entry names how far the 준용 goes: "제344조(제329조부터 제332조까지의 미수범에 준용; 고소 관련 문구; …)" for 형법 제342조.
- Re-checked live 2026-12-15 on 485 queries (the #109 151-query set, the 153-query review set, 29 #112 queries and the 152-query #112 review set; main 706d354 vs this branch): `penalties`, `fine_schedule`, `indirect_penalties`, `fine_schedule_source` and `status` identical in all 485; none over 22,000 chars; at most 4 upstream calls. Asserted statements: 14 distinct queries gain or change one (의료법 제19조·제21조·제69조 -> "제88조제1호 중 제N조 위반(친고)"; 의료법 제12조 -> "제87조의2제2항제2호 중 제12조제3항 위반(반의사불벌)"; 대규모유통업법 제13조·제14조·제18조·제39조 -> 제42조제1항 고발 필요; 약사법 제22조의2·제93조 -> 제93조제1항제2호의3 반의사불벌; 형법 제107조·제108조·제109조 -> 제110조 반의사불벌; 형법 제317조 -> 제318조 now for 제317조제1항·제2항), each checked against the law.go.kr text; every other asserted statement is unchanged. No candidate says "고소 필요" or "공소 가능".
- Known limits: 교통사고처리 특례법 제4조① is reported as `article_scope` 제3조제2항 ("제3조제2항 위반에 한함"), which reads loosely for a 항 that is itself a condition; it is a candidate only.

#### `article_penalties`: prosecution conditions (`prosecution_conditions`) (issue #109)
- New optional field `prosecution_conditions[]`, kept apart from `penalties` (no penalty row changes). It lists clauses that limit prosecution: `kind` = `반의사불벌` (피해자의 명시적 의사에 반하여 공소를 제기할 수 없다), `친고` (고소가 있어야/없으면), `고발필요` (고발이 있어야/없으면), `other` (공소를 제기할 수 없다). Read from the law's own 벌칙 provisions and, from the same body (no extra call), articles titled 고발/고소/공소 outside them (하도급법 제32조, 관세법 제284조, 출입국관리법 제101조). Each entry: `article`, `article_title`, `paragraph`, `item`, `kind`, `applies`, `names_article`, `matched_via` (`article` | `penal_article` | `chapter_wording` | `law_wide` | `exception_only`), `reference`, `reference_role`, `role_confidence?`, `article_scope?` (only some 항/호 of the article, e.g. `제52조제2항제2호`), `applies_to?` (the penal clauses it covers), `excepted?`, `exceptions?` [{`type` full|conditional, `reference`, `text`}], `clause_text`, `proviso?` (the 단서, published text, with the 호 under "다만, 다음 각 호"), `condition_in_proviso?`, `nested_in_proviso?` + `condition_text?`.
- Matching: the clause names the article (same reference rules and roles as the penalties, `role_confidence` kept); or names a direct penal clause of the answer, read with list carry-over ("제41조제1항, 제2항제1호ㆍ제2호 및 제3항의 죄", "제137조제1항제1호부터 제4호까지, 제6호", "제3호의2부터 제3호의7까지", same-article "제1항의 죄"/"제1호 및 제2호의 경우"); or says "이 장의 죄"/"이 절의 죄" while the penal clause is in that same 벌칙 장/절, or "이 법에 규정된 죄"/"이 법에 따른 범칙행위"; or (an article titled 고발/고소 naming no article) speaks for the whole law (`law_wide`, `role_confidence: low`). 과태료 clauses are never covered. Clauses naming only other articles are not attached.
- Exceptions: a 단서 or "(… 제외한다)" that names the same article or penal clause (same parser) is `full` when nothing qualifies it ("2. 제136조제3항제2호 …의 경우"): the condition does not apply (`applies: false`, or the clause moves to `excepted` when others stay). It is `conditional` when it is qualified ("영리를 목적으로 …", "명단 공개된 체불사업주가 …"). A clause named only in the exception is reported with `applies: false`. A condition written inside the 단서 ("(제124조제1항제3호의 경우에는 … 처벌하지 못한다)") is its own entry (`nested_in_proviso`).
- `statement` ends with one sentence, e.g. "처벌 조건 조항 1건(prosecution_conditions): 제107조제2항(반의사불벌; 단서·괄호에 따라 일정한 경우 적용 제외)." or "제140조(친고(고소 필요); 적용되지 않음: 단서가 제137조제1항제1호부터 제4호까지를 제외)". At most 10 entries (`prosecution_conditions_total` when more). When direct criminal penalties are found and no condition, a warning says that an empty field is not "no condition".
- Size budget (~22,000 chars of pretty JSON, #104): after the indirect rows/penalties, a condition's `clause_text` is cut (`clause_text_omitted`), then whole conditions. The cut warnings are added after the cuts as before; only if the final answer is still over the target is one more item cut (so shapes main already held within budget lose nothing extra; the 4 synthetic shapes main overshot by up to 38 chars are now within). Key order: before `fine_schedule`.
- Second review: a penal article queried itself (특허법 제225조, 실용신안법 제45조, 정보통신망법 제70조, 저작권법 제136조, also one outside the 벌칙 chapter such as 조세범 처벌법 제3조 or 교통사고처리 특례법 제3조) brings its own sanction clauses, so its own condition paragraph ("제1항과 제2항의 죄는 …") and "이 장의 죄" attach; `statement` says the article is itself a penal provision. A 단서 that names only some 항/호 of the covered clause puts them in `excepted_parts` instead of turning the whole condition off (저작권법 제136조: 친고 except 제136조제3항제2호, 제3호의2~제3호의7). Only the subject of an exception counts ("…를 위반한 경우", "…의 경우", "…는 제외"); a qualifier ("제43조의2에 따라 명단 공개된 …") does not (근로기준법 제43조의2 no longer reported). 전속고발 by 준용 ("이 법 제17조에 따른 죄의 고발에 관하여는 「독점규제 및 공정거래에 관한 법률」 제129조를 준용한다", 표시광고법 제16조③) is `고발필요` with `via_mutatis_mutandis` {law, article} and low confidence; such articles are found by their wording. "제1항의 죄 중 업무상과실치상죄" sets `offence_subset`. Parser: "같은 조 제2항", "제2항(제1호는 제외한다)", "제1항의 죄 중 제3호", ranges across articles, hanja glosses ("공소(公訴)"), "이 절에 따른 범칙행위". Wording: an excepted condition reads "제140조(친고 아님(단서로 제외: …) — 고소 없이 공소 가능)", a conditional one "단서·괄호에 따라 일정한 경우 반의사불벌 아님". Re-checked live on 78 queries over 27 laws: penalties and fine_schedule identical to main in all 78, none over 22,000 chars, upstream calls at most 4.
- Third review, safety rule: every entry has `assertion`. It is `asserted` only when the clause names the article or one of the answer's penal 항/호 in full (chapter wording only for the exact numbered 장/절 that holds the penal clause), every exception is full or there is none, and no prerequisite (친족, 일정한 경우 …) is present. Everything else is a `candidate` with `candidate_reasons`: law-wide wording or `law_wide`, conditional or partial exceptions, `offence_subset`, 준용, prerequisites (`prerequisite` text), conditions inside a 단서, the own condition of a penal article limited to some duty articles (`own_article_duties`, 근로기준법 제107조②). The statement lists them as "처벌 조건 후보 조항 N건(원문 확인 필요): …" with neutral labels ("고소 관련 문구"); "…아님 — 공소 가능" appears only for an asserted full exception. `law_wide` is now 고발 only and never for wording that names a 장/절; "본장", "이 장", "제N장" resolve to that chapter (형법 제318조 no longer reaches 살인·폭행 etc.; 형법 제316조 gets it). A penal article queried itself counts its own sanction clause per 호 when the main sentence lists 호 (근퇴법 제43조: 제1호·제2호 반의사불벌, candidate), and "…경우에도 제1항과 같다"/"제1항의 형과 같다" are sanction clauses (부정수표 단속법 제2조②, 형법 제316조②). "의사에 반하는 경우 공소를 제기할 수 없다" is 반의사불벌. An exception-only entry is `applies: false` only when a full exception covers the clause, otherwise `applies: null`. Re-checked live on 151 queries (the 78 + 43 sets, the 형법 set and 10 own-article shapes): penalties, fine_schedule, indirect_penalties and fine_schedule_source identical to main in all 151; 68 asserted statements and 31 candidates reviewed; no candidate uses "고소 필요" or "공소 가능"; none over 22,000 chars; at most 4 upstream calls.
- Known limits (not handled here; all three handled in #112): 교통사고처리 특례법 제4조① (보험 가입 시 공소 제기 불가) is not read as a condition; 친족상도례 by 준용 (형법 제344조·제354조·제361조·제365조 -> 제328조) is not followed; the 반의사불벌 written inside 저작권법 제140조 단서 제1호 is attached to 제124조제1항제3호 but not to 제136조제3항제4호.
- Checked live 2026-12-15, 44 queries over 16 laws (before: first implementation 9c63c81; main d75d591 had no field): 근로기준법 제36조 -> 제107조제2항 반의사불벌, conditional 단서 (명단 공개된 체불사업주); 제52조 -> same, `article_scope` 제52조제2항제2호; 가맹사업법 제12조의5/제33조/제6조의5 -> 제44조제1항 고발 필요 (was missed), 제29조의2 -> none; 저작권법 제14조, 제104조의6, 제104조의4, 제103조의3, 제55조의5, 제104조의7, 제104조의2, 제53조, 제105조 -> 제140조 친고 `applies: false` (단서 제2호 excepts them; was reported as 친고), 제133조 and 제35조 -> 친고 applies (과태료 제142조 no longer in `applies_to`); 저작권법 제124조 -> nested 반의사불벌 for 제124조제1항제3호 + 친고 with conditional exception; 하도급법 제13조 -> 제32조제1항 고발 필요; 관세법 제241조, 출입국관리법 제17조 -> 고발 필요 (law-wide, low confidence).

#### `law_constitutional_check`: 한정위헌 and 한정합헌 outcomes (issue #107)
- `outcome` gains two values: `한정위헌` (the 주문 says "…로 해석하는 한" / "…에 적용하는 한" / "해석하에" / "범위 내에서" right before "헌법에 위반된다", or "…로 해석하는 것은 헌법에 위반된다") and `한정합헌` (the same qualifier right before "헌법에 위반되지 아니한다"). Before, "…에 적용하는 한 헌법에 위반된다" (집회 및 시위에 관한 법률 제10조: 2010헌가2, 2011헌가29) came back as plain `위헌`, and 한정합헌 as `합헌`.
- Only spaces, a comma and 각/모두 may sit between the qualifier and "헌법에" (the old pattern allowed 80 characters, so a quoted "‘…범위에서’ 부분은 헌법에 위반된다" or a qualifier in an earlier clause could turn a plain 위헌 into 한정위헌).
- `adverse` stays 위헌 / 헌법불합치 / 한정위헌; 한정합헌 is not adverse. Each decision adds `limited_only` (every adverse outcome for the article is 한정위헌) and `outcome_note` (plain-language effect for 한정위헌 / 한정합헌, else null). `statement` says "한정위헌 단서 N건" when all adverse decisions are 한정위헌, "헌법불합치·한정위헌 단서 N건 (한정위헌 2건, 헌법불합치 1건; 예: …)" (counts per kind) when mixed, and then that the article is not wholly void. A caveat lists the outcome values.
- `citation_verdicts` adds `constitutional_limited` only for 한정위헌 (not for an outcome string that merely carries 한정합헌); the verdict is still `unconstitutional`.
- Checked live 2026-12-15, 집회 및 시위에 관한 법률 제10조: 2011헌가29 and 2010헌가2 `위헌` -> `한정위헌`, 2008헌가25 `헌법불합치` unchanged.
- Review follow-up: the qualifier also covers "…해석하는 한도(내)에서", and a short filler ("이는", "그러한 해석은") or a restated subject that names the article ("…한도내에서, 헌법재판소법 제68조 제1항은", 96헌마172) may sit before "헌법에" (the first commit had turned 96헌마172 and 2002헌바1 into plain 위헌). "…에 적용하는 것은/것이 헌법에 위반된다" (89헌가97, 92헌가6) is 한정위헌. "헌법에 합치되지 아니함을 확인한다" / "헌법에 합치하지 아니한다" are 헌법불합치 and "헌법에 위반됨을 확인한다" is 위헌 (2024헌바22, 집시법 제22조 제2항, came back as an unattributed 각하: a false clean). "헌법에 위반된다고 선언할 수 없다" (위헌 정족수 미달, 90헌바22) is 합헌 with an `outcome_note`, never adverse.
- Outcomes go only to the subject articles of a 주문 sentence. An article named only inside quotes or parentheses, after the subject ("제6조는 같은 법 제2조 …"), or inside a "제N조 중 … / 가운데 / 의 ‘…’" description ("제52조 중 \"… 제50조 …\"는 부분") gets `needs_review` (with `needs_review_reason`) instead of the outcome. An article the 주문 names but no outcome can be tied to is also `needs_review` (before, it took an unattributed 각하 and read as clean). Sentences are no longer split at a "…다." inside quotes.
- Statements: the heading names the adverse kinds when 한정위헌 is among them ("헌법불합치·한정위헌 단서 3건 (한정위헌 2건, 헌법불합치 1건; 예: …)"); the no-result and incomplete statements say "위헌·헌법불합치·한정위헌"; "한정합헌 N건(해석 조건부 합헌, outcome_note 참조)" is appended when the article has 한정합헌 decisions; the `needs_review` statement gives the reason. `citation_verdicts` rows add `limited_only`; a 한정위헌-only citation keeps the #65 ranking (`unconstitutional` before `mismatch`) and still lists `number_mismatch` etc. in `reasons`.
- Corpus check: 787 live 주문 (plus the review cases), main vs this branch: 111 decisions change, every change one of the above.
- Second review: a subject restated inside a 한정 phrase ("…한도내에서, 갑법 제5조는") is a subject of that outcome (it was dropped and took an unattributed 각하, a false clean); a qualifier directly followed by "부분" is not a qualifier ("제3조 중 대통령령으로 정하는 범위에서 부분, 제5조는"); "헌법에 위반되고," is an outcome; "포함시킨/해석한/적용한 것은 헌법에 위반된다" (95헌마172) is 한정위헌; "…부분 이외에는 헌법에 위반되지 아니한다" (96헌바22, 96헌마61) is 합헌 with `needs_review` (`except_part`); the literal "한정위헌"/"한정합헌" counts only as a holding ("…이다", "…임을", "…결정"); mixed "(" / "）" pair up (2010헌바307, 관광진흥법 제80조 is 위헌/합헌 again, not review).
- Inner references are `needs_review` only when the inner outcome is adverse (a 합헌/각하/기각 one stays a clean, non-specific result); a comma inside a "중 …" description that is not yet closed by "부분" or a quote does not start a new subject ("중 형법 제129조, 제130조에 관한 부분"). Each reference is tied to its instrument: this law's name, "시행령"/"시행규칙", or a "같은 법"/"동법"/"법 제N조" back-reference (right after a 시행령 provision: unsure, so `needs_review` instead of an outcome).
- `decisions[].needs_review_code` (`adverse_unattributed`, `inner_reference`, `named_without_outcome`, `except_part`, `outcome_unknown`); the 한정합헌 note no longer says "adverse 아님" when the same decision is adverse for the article; the adverse statement appends "검토 필요(needs_review) N건." when there are review decisions. `citation_verdicts`: with an adverse status whose adverse decisions do not apply (e.g. decided after as_of), needs_review decisions dated on or before as_of make the citation `ambiguous` (`constitutional_needs_review`).
- Corpus check after the second review (788 decisions): vs main 85 decisions change, vs 92697b1 43 (48 noisy inner reviews become clean, 2010헌바307 and 95헌마172 fixed, 96헌바22/96헌마61 become review, 2007헌마106 각하 instead of 기각).
- Third review: instrument markers are read outside parentheses only ("갑법(… 같은 법 시행령 부칙 제2조에 따라 시행된 것) 제5조" stays 갑법 제5조; it had turned into a false clean). When the 주문 names the queried law, an article after another law's name is that law's (2024헌바22: 집시법 제22조 is not 감염병예방법 제22조; 2010헌가10: 사회복지사업법 제56조); under an adverse outcome it is `needs_review` with `other_law` (a renamed law, 구 공직선거및선거부정방지법 / 공직선거법, also reads as another law). When the queried law's name is not in the 주문 (abbreviation, old name), such an article is `instrument_unsure`. `instrument_unsure` (also "법/같은 법 제N조" after a 시행령 and "부칙 제N조") keeps the sentence's outcome, is never adverse, and is review only under an adverse outcome. "같은 영 제N조" is a 시행령 article; an article named in the excluded part of a 부분합헌 is `except_part`; "헌법에 위반된다고 볼 수 없다" is 합헌; a restated subject must end like a provision ("…조/항/호/목/부분은"); "·" and "ㆍ" in law names are interchangeable.
- Corpus check after the third review (788 decisions, reviewer's cmp.py): vs main 92 decisions change, adverse→clean only 90헌바22; vs 5b3157a 21 decisions change, all adverse→review for another law's / 부칙 / unsure-instrument article (2010헌가10, 2010헌가52, 2009헌가23, 2010헌가55, 2010헌가73, 2011헌가7, 2012헌마409, 2009헌마256, 2010헌마278, 2001헌마614, 2005헌바20, 2009헌바123, 2009헌바35, 94헌바12, 2011헌바117, 2024헌바22, 2004헌마644 with its old law name), plus 95헌마172 제13조 inner review and 2007헌마106 제4조 각하.
- Resolved by the third-review commit: a subject marked by 을/를/이/가 now ends the subject, so the article described after it is an inner reference, not a subject ("갑법 제5조를 제3조의 A에 … 해석하는 한", "제5조가 제3조에 규정된 자에게도 적용되는 것으로 해석하는 한": 제3조 is review, not adverse). The subject-in-한정 rule no longer promotes an object written after the qualifier, because a restated subject must end like a provision ("갑법 제10조는 이를 적용하는 한, 같은 법 제3조에 규정된 자는 헌법에 위반된다": 제10조 위헌, 제3조 inner review). A queried 시행령 no longer takes the parent law's article ("고용보험법 제12조는 헌법에 위반된다" for 고용보험법 시행령 제12조: `instrument_unsure` review, not adverse).
- Fourth review: an 을/를/이/가 particle inside one subject item no longer hides the later subjects of the same list; like a "중" description it closes at "… 부분, / 부분 및 / 부분과" ("갑법 제12조 중 제4조를 위반한 자에 관한 부분과 제13조 …", "제3조 제1항 제2호가 정하는 ‘영업’ 부분 및 제7조 …", and the 2006헌바112 shape "제7조 제1항 전문 중 괄호 부분을 제외한 부분, 제8조 제1항, 제9조 …" are adverse again for the later articles). When the queried instrument is a 시행령, "같은 영 제N조" is its own article.
- Follow-ups (not in this change; addressed in issue #115 above, except the `other_law` case, which stays review):
  - "부칙" inside quotes ("제7조 중 ‘부칙 제3조에 따른’ 부분, 제9조는") makes the later subject `instrument_unsure` review (safe).
  - "심판청구 중 갑법 제5조에 관한 부분은 헌법에 위반된다" reads 제5조 as an inner reference (review, safe).
  - Another law's 합헌 next to this law's article gives `other_law` review where clean is expected (safe).
  - "헌법에 위반된다고 할 것이다" is not recognized and gives review (safe).
  - In "갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다", 제3조 (the described provision before the qualifier) still gets the adverse 한정위헌 as well as 제5조.
  - Commas inside a "중" description are over-conservative: "갑법 제7조 중 A, 제9조는 헌법에 위반된다" gives 제9조 review instead of adverse (safe direction).
  - The literal-label anchor makes "갑법 제5조에 대하여 한정위헌결정을 한다" (and "…는 한정위헌.") 불명/review where main gave adverse; safe, and not a real 주문 form.
  - Scoping across sentences ("1. 을법 제5조 … 2. 같은 법 제6조").
  - 2024헌바22 is not a candidate for 집시법 제22조 because its 사건명 names only 감염병예방법 (candidate selection).

#### `article_penalties`: 별표 source lines on fine rows (`source_lines`) (issue #104)
- Additive only (no existing field and no `statement` change). Every `fine_schedule[]` row gets `source_lines` (the verbatim 별표 lines, box-drawing characters included, that the row and its sub-rows occupy) and `source_lines_truncated`; the table's header and column-title lines come once per table in `fine_schedule_source.header_lines` instead of being repeated per row. The model can check violation, basis and amounts against the published text on the spot (tool description: "금액은 source_lines 원문으로 대조할 수 있음").
- Line spans are recorded while the table is parsed (no second search). Caps: 40 lines or 4,000 chars per row, 20,000 chars for the whole answer (header lines included). Whole lines are dropped when over; `source_lines_truncated` (`header_lines_truncated` for the header) is then true.
- Checked live 2026-12-14: 근로기준법 제14조 (별표 7 나.), 개인정보 보호법 제26조 (20 rows), 주민등록법 제20조, 의료법 제82조: in every row the 위반행위, 근거 and every amount number sit inside its `source_lines`. Response bytes before -> after: 2,887 -> 3,865; 27,070 -> 37,098; 5,508 -> 9,607; 10,312 -> 13,051.
- Follow-up (size, from review): `source_lines` is now attached only to rows that directly name the article (`reference_role: direct`) by default; new optional argument `source_lines` = `"direct"` (default) | `"all"` (also 준용·설명·제외 rows) | `"none"` (no source lines, no header lines). The 20,000-char cap now counts the whole serialized answer (the lines get what is left after everything else), and a row that does not fit is marked `source_lines_truncated`. Key order only: `fine_schedule_source` and `warnings` now come right after `article`, `fine_schedule` last, so a size cut of the tail loses rows first. A `matched_in: sub_row` row gets its parent's whole span (`source_lines_note` says other sub-rows' amounts may be included). Live 2026-12-14 (chars): 개인정보 보호법 26: 18,620 without lines, 20,086 default, 20,396 with `"all"`; 식품위생법 88: 15,355 / 19,556 / 20,208; 근로기준법 14: 2,041 / 2,835 / 2,776; 의료법 82: 7,143 / 7,902 / 9,267 (no direct row, so default adds only the header).
- Size, second pass: the answer is now held to about 22,000 chars of pretty JSON (what is sent; the app cuts at 24,000), counted with the 별표 lines. Over that, the tail is cut: indirect `fine_schedule` rows first, then the `clause_text` of indirect penalties (`clause_text_omitted`), then indirect penalties; direct rows, `statement`, unit and warnings are never cut, and a warning names the count (`fine_schedule_total` / `indirect_penalties_total` keep the full numbers). When no returned row carries source lines, no `header_lines` and only a one-line hint to use `source_lines="all"`.

#### `raw_content` is opt-in on article answers (issue #102)
- `law_josub`, `eflaw_josub`, and `law_service` / `eflaw_service` with `jo` no longer include `raw_content` by default (it is the upstream body as an escaped string). New optional parameter `include_raw` (boolean, default false, same name on all four tools); `include_raw=true` adds `raw_content` to the answer: it is the previous response plus the added fields below, not byte-identical to it.
- What only `raw_content` carried is now in additive structured fields, so nothing is lost by default: `article.reference_notes` (조문참고자료 verbatim, incl. 헌재 위헌/헌법불합치 notices and 본조신설/전문개정 notes), `article.context` (편/장/절 headings just before the article), `article.revision` (`type`, `date_text` from 조문제개정유형/조문제개정일자문자열) and `revision` on a 항, and `law.ministry`, `law.amendment_type`, `law.law_kind`. A 헌재 decision notice written in the bracket form `[<결정유형>, <사건번호>, <날짜>, ...]` is also named at the end of `statement`, e.g. `[조문참고자료: 헌법불합치 2017헌바127(2019.4.11) 고지]` (every notice, the first two and `외 N건` when more; the decision type is copied as written; only that the original text has the notice, no verdict). A note that merely records an amendment after a decision ("…위헌결정된 이 조를 개정함") is not flagged; it stays verbatim in `reference_notes`. Only the full 기본정보 and fields unknown to the structured view stay raw-only: if the upstream article carries a non-empty field the structured view does not map, `raw_content` is kept. Blind spots of that check: a new key under 기본정보 and extra attributes in places it does not look are not detected (nested dicts inside known text keys are).
- The raw drop happens before the SLIM_RESPONSE size guard, so SLIM measures what is sent (소득세법 제52조 `law_service`: 14,661 bytes cut with `truncated` before; 10,167 bytes whole now). With `include_raw=true` the answer is larger (it carries `raw_content` and the added fields), so under SLIM_RESPONSE its budget is used up sooner and more of it is cut than in the default answer; a call that needs the full article under SLIM should not set it.
- Only a successful article answer that carries the structured `article` is slimmed. Whole-law, TOC (`lexlink_toc`), paged/size-limited views, search answers and error answers keep `raw_content` / their shape unchanged, as do `_meta["lexlink/policy"]` and the error message prefixes. Tools that read articles internally (`citation_verdicts`, `law_as_of`, `article_citation`, ...) still use the full upstream body.
- Measured 2026-12-14 (JSON, bytes of the response): 민법 제840조 5,055 -> 1,766 (`law_josub`), 근로기준법 제23조 4,059 -> 1,631, 형법 제250조 3,466 -> 1,076.
- Deploy note: LexAgent 0.1.1 reads `raw_content`; deploy to production after 0.1.2 is confirmed installed.

#### New tool `article_penalties`: what follows from violating one article (issue #96)
- Additive (the tool count goes 71 -> 72). Input `law_name` or `law_id`, `article` (14, "76의3"). It reads the law's whole text once and lists the clauses of the same law's 벌칙 chapter (a 편/장/절 title with "벌칙"; otherwise articles titled 벌칙/과태료) that name the article: penal article, 항/호, penalty kinds with the maxima read from the wording (징역/금고/벌금/과태료), the clause text as published, and whether a 양벌규정 names that penal article (`covers` true/false/null; never overclaimed).
- References match the exact 조 and 가지조문 (제14조 is not 제14조의2), follow "제A조부터 제B조까지" / 내지 ranges (the 가지조문 in between belong to the range) and ignore articles inside 「other law」 quotes.
- When a clause is a 과태료, the 시행령 (`<name> 시행령`) is read and the rows of its 별표 whose title contains "과태료" and whose 위반행위 names "법 제N조" come back as `fine_schedule` with 근거 법조문 and the amount per 차수 (column labels from the table header; merged amount cells are copied to every 차수 and flagged). A table that cannot be read with certainty returns no rows, only the 별표 number, title and absolute PDF link with a "확인 필요" warning.
- Nothing found says so as "no clause in this law's 벌칙 chapter directly names the article" (not "no penalty") and that other laws, the 시행규칙 and 형법 general provisions are not checked.
- Review fixes (#96): a 항 that names the article while the sanctions sit in its 호 ("…다음 각 호에 따른다") yields those 호; clauses that only mention a penalty ("과태료를 부과할 수 없다", 부과ㆍ징수, 재판, 특례) are not hits; kinds now include 자격정지, minimum (`min_text`), 무기 (`life_imprisonment`) and 병과 (`concurrent`); each hit has `reference_role` (direct, applied_mutatis_mutandis, descriptor, exception) and non-direct hits go to `indirect_penalties`; lists are capped (20 / 10 / 20 rows); 시행령 lookup is one name search (no abbreviation/candidate search); 별표 row fixes (근거 cell wrapped onto a 하위 행 line, only the matching 하위 행 returned, 숫자 행 아래 가./나., 다의2., amounts missing and unit warnings, 일반기준·비고 warning).
- Policy: `article_penalties` upstream_calls 5 (law search 1~2 + body 1 + 시행령 search 1 + body 1, only when a 과태료 clause is hit). Checked live 2026-12-13: 근로기준법 제14조 (제116조제2항제2호 -> 별표 7 row 나, 30/50/100 만원), 제36조 (제107조제1항), 제76조의3 (제109조제1항, 제116조제2항제2호 -> 4 rows), 가정폭력범죄의 처벌 등에 관한 특례법 제40조/제44조, 가족관계의 등록 등에 관한 법률 제14조, 개인정보 보호법 시행령 별표 2 (merged amount cells).

#### `article_citation`: works again after the law.go.kr redesign (issue #83)
- Bug: every call failed with "Could not get lsiSeq for <law>. Law may not exist or name may be incorrect.", so `legal_resolver` (and `chain_full_research`) always returned `citations: []`. Cause, checked live 2026-12-13 from a dev PC: law.go.kr was redesigned. The 한글주소 page `/법령/<name>` no longer contains a literal `lsiSeq=<digits>` (the value is now in `<input id="lsiSeq" value="284415">` and built in JS as `"lsiSeq=" + el("lsiSeq").value`), and the per-article side panel `LSW/lsSideInfoP.do` now answers HTTP 404 for every input. No anti-bot page and no name-matching issue was involved.
- Fix: the page is found by `mst`, not by name: lsiSeq is the MST (`LSW/lsInfoP.do?lsiSeq=<mst>` shows that MST for current, past and staged MSTs; checked on 민법 284415 and 265307, 건축법 288701, 근로기준법 286771). Its `setInfoR()` defaults give the 시행일 (`efYd`) and display parameters the site itself uses; the whole pre-linked body comes from `LSW/lsInfoR.do` (POST, those parameters) and the article is cut at its anchor `J<조>:<가지>`. Two requests per law as before (page + body); the body is cached (3 laws, 6 h), so another article of the same law costs no request. The official DRF `시행일자` is not used for `efYd`: `lsInfoR.do` needs the exact date the site shows (another date gives a 438-byte "기본정보 조회 실패" page), and for an MST with staged dates the DRF date can be a later one whose body has no citation links (근로기준법 286771: 20261210 has 377 links, 20270610 none). `ancYnChk=0`/`nwJoYnInfo=Y` are needed for the links.
- Failures now say why, as upstream errors (`errors: ["[UPSTREAM_ERROR] law.go.kr 법령 본문(lsInfoR.do): HTTP 503"]`, plus additive `error_code`): page without law data, page showing another lsiSeq, '기본정보 조회 실패', HTTP status, timeout (`TIMEOUT`), anti-bot page that cannot be followed; the article missing from the body is `ARTICLE_NOT_FOUND`. The JS anti-bot hop is followed like `LawAPIClient` does (each request counted). Additive fields `lsi_seq`, `ef_yd` and extractor `warnings`: the page's 법령명 differs from `law_name` (a 약칭 is fine), or the body has no citation link at all (then 0 does not mean "no citations"). `legal_resolver` adds those warnings as "인용 관계: …".
- Policy: `article_citation` `upstream_calls` 3 -> 4 (OC check 1 + 법령약칭명 lookup up to 1 + page 1 + body 1; anti-bot hops extra); notes updated. Response shape is otherwise unchanged.
- Past (연혁) and staged versions carry few links on law.go.kr (건축법 MST 261475: 17 links for 166 articles; 근로기준법 265959: none), so a 0 there is not "no citations". Text cross-check per article (review of #83): the article text without its heading, `<개정 …>`/`[…]` notes and the unlinked staged copy (`div.babl`) is compared with its links; 제N조 / 「법명」 mentions without a link, and 항/호 listed right after a link without their own ("제1026조제1호 및 제2호"), give a `warnings` line with the counts and examples. A body with fewer than 0.2 links per article gets a low-density warning. The current 건축법/근로기준법/민법 bodies flag only a few articles, where the text really has unlinked references.
- 시행령/시행규칙 (pre-existing parser bug, visible again now that the tool works): a bare "법" link was classified as the decree itself ("internal 제116조" for 근로기준법 시행령 제60조, which has no 제116조). In a 시행령/시행규칙, "법" is now the parent law (the name without the suffix) and "영"/"규칙" the parent's 시행령/시행규칙, as external citations; "이 영"/the decree's own word stays internal. "「근로기준법」(이하 "법"이라 한다) 제2조제1항제6호" is one external citation (the alias note no longer splits it). The page's own 법령명 decides internal citations and the parent law (an abbreviated `law_name` gives the same result).
- The page and body requests share one client (anti-bot cookies), and after an anti-bot hop the original request is sent again with its method and form data (the body is a POST). A retry that stays blocked says so. The page cache is keyed by the KST day. With an OC, a `warnings` line names both dates when the DRF 기본정보 시행일자 differs from the 시행일 law.go.kr shows (citations are read from the shown version, `ef_yd`), and the page-name warning is dropped when lawService already accepted `law_name`. `legal_resolver` `api_calls_made` counts the citation step's real requests (0 when cached).
- Subordinate laws (second review): a bare "법"/"영"/"규칙" link (also "영 별표 1") is mapped from the body's own definitions (「건축법 시행령」(이하 "영"이라 한다), also "같은 법 시행령(이하 …)"), then by the 시행령/시행규칙 name rule; a …규칙/…규정 such as 건축물의 설비기준 등에 관한 규칙 (MST 289011) now gives "영 제91조의3제2항" as 건축법 시행령, not internal. An unmappable bare word stays internal with a warning; in a 시행령 the own word is labelled "이 영". A list gap such as "단서, 같은 조 제2항 단서, 같은 조 제5항 단서, " keeps the external law (근로기준법 시행령 제8조의2·제22조: 제52조 … 제62조 are 근로기준법, not the 시행령). "법률 제6974호 …개정법률 부칙 제2조" is an external citation of that 부칙, never internal 제2조. Every internal citation is checked against the source body's articles: a missing one is reattributed to the related law named before it in the article (with a warning), or warned about. A bare article after "법 제N조" in the same sentence that does exist in the source stays internal with a warning (measured on 건축법 시행령: e.g. 제110조의7 "… 제86조제3항제1호" is the 시행령's own 제86조). "제216조 내지 제244조" ranges are now listed like "부터".
- Warnings: the low-density warning only appears when the article itself has unlinked mentions (헌법: 14 links over 130 articles, none missing); a 항/호 continuation counts only after a link of the same unit (민법 제290조 "… 및 제1항" is its own ①), also after 본문/단서; examples are deduplicated. The DRF-vs-page date note is a warning only when the page shows a future 시행일 or the DRF date is already in force; otherwise (the usual staged case) it is the additive `version_note` field.
- Third review: articles expanded from a range keep the sentence context, and an article inside the related law's articles just cited stays with that law (근로기준법 시행령 제7조의2 ③ "법 제60조부터 제62조까지의 규정(제60조제2항에 따른 …)": 근로기준법 제60조제2항, not the 시행령's). "「민법」 부칙 제3조", "같은 법 부칙 제2조" and, in a 시행령, "법 부칙 제2조" are that law's 부칙 (one citation, `target_law_name` "민법 부칙"). A staged article shown only in the unlinked 시행 예정 box (근로기준법 제44조의4) counts as existing, and asking for it gives `ARTICLE_NOT_FOUND` saying it is a staged new article without links (use the 시행예정 MST). A "준용" anchor before or right after the article ("제61조를 준용한다") keeps it the source's own and skips the same-sentence warning; an article put into the related law's just-cited range is flagged when the source has that article too. "「민법」 제1조 및 부칙 제3조" is 민법 부칙. Two-link "내지" ranges read "제1조 내지 제5조".
- Live 2026-12-13 (draft check, 초안): 민법 제840조 0 citations (the article has no links on law.go.kr), 건축법 제11조 44 (e.g. 「건축기본법」 제25조), 근로기준법 제23조 1 (제84조); 건축법 제11조 on MST 261475: 0 with the low-density and "73 unlinked mentions" warnings; 근로기준법 시행령 제2조 10 external (근로기준법 제2조제1항제6호, 제46조, 제74조, 제78조, ...), 제60조 근로기준법 제116조제1항·제2항; 민법 제1019조 제1026조제1호 with a warning for the unlinked 제2호.

#### Law paging under `SLIM_RESPONSE`: `next_offset` no longer skips articles (issue #84)
- Bug: with `SLIM_RESPONSE`, a `law_service` / `eflaw_service` page (`offset`/`max_chars`) was cut by the 20 KB size guard after `next_offset` had been set from the uncut page, so the dropped 조문단위 were never delivered. Measured 2026-12-13: `law_service(id="001872", sections="full", max_chars=8000)` kept 18 units but said `next_offset=38`; walking to the end delivered 64 of 146 units. The TOC brief (`lexlink_toc`) had the same gap: 민법 (`id="001706"`) kept 330 entries with `next_offset=967`.
- Fix (`sizing.page_law`, `sizing.brief_law`): under `SLIM_RESPONSE` the page is shrunk (whole units / TOC entries) until the guard keeps every item of it whole, the same idea as case-law paging (`page_case`). `next_offset` = `offset` + items on the page, and `truncated_fields` / `truncated_note` / `truncated_detail` describe that smaller page. Following `next_offset` from 0 now delivers every unit exactly once, in order (live 2026-12-13: 001872 at `max_chars=8000` gives 146 of 146 in 12 pages, eflaw 145 of 145; 민법 TOC 1,337 of 1,337 in 5 pages). A single unit larger than the limit is still cut by the guard (a page cannot hold less than one unit).
- The fit is tried on the final response shape: with `jo` (`sections="brief"` + `jo`, or paging with `jo`) the #64 fields (`statement`, `article`, `deleted_units`, `source_url`) that `law_service` / `eflaw_service` add afterwards are included (`run_service(slim_finish=...)`). Found in review of the first fix: `law_service(id="001706", jo="000200", sections="brief", offset=648)` said `next_offset=970` while the guard dropped 12 TOC entries; 민법 delivered 1,305 of 1,337 entries, 형법 450 of 463, 자본시장법 648 of 685.
- Statement (#71): a skip warning is added whenever the final guard still cut what `next_offset` counts past: whole 조문단위 or `lexlink_toc` items dropped, or text cut inside the page body ("주의: next_offset은 잘린 부분을 건너뜀 — max_chars를 줄여 다시 호출"). When the cut is inside the only article on the page (one article larger than the limit, e.g. 자본시장법 제9조), a smaller `max_chars` cannot help and the line says "주의: 이 조문은 SLIM 크기 한도보다 커서 전부 받을 수 없음(next_offset은 잘린 부분을 건너뜀) — <hint>". The hint names the josub arguments one level below the deepest 항/호/목 list the guard cut: "law_josub/eflaw_josub에 jo와 hang을 주어 항 단위로 조회(한 항도 크면 ho까지)", "… jo, hang, ho를 주어 호 단위로 조회", or without numbered 항 "… jo와 ho를 …" (no hang), and "조문 본문 자체가 한도보다 큼 — SLIM_RESPONSE 없이 조회" when only the article text was cut. Live: `law_josub(id="010513", jo="9", hang="1")` is 3.5 KB and uncut; `law_josub(id="010513", jo="449", hang="1")` is still cut to 37 of 83 호, `hang="1", ho="1"` is 4 KB and uncut; 민법 `law_josub(id="001706", jo="840", ho="6")` works without hang. This also applies to a tool's own statement (the #64 article view): the warning is appended to it, and when the guard cut the article its "항 N개, 호 M개…" counts are replaced by "항·호 수 생략(SLIM_RESPONSE 크기 한도로 조문이 잘림, truncated_fields 참조)" (before, 자본시장법 제9조 said "항 31개" with 15 left), followed by ". 전부 받으려면 <hint>" (also for a plain `jo` call). Only the statement value changes, and only when it still fits the limit; near the limit, shorter variants that keep the skip warning (counts shortened, then the law/article name, then the warning alone) are tried before any variant without it. On a brief+`jo` page with a next page the own statement also says "; 목차 N개 중 a~b번째만(다음 offset=…)" (also without SLIM).
- TOC pages: the statement of a TOC page with a next page now says "목차만(조문 N개 중 a~b번째, 다음 offset=…; 조문 본문 …자 제외)" instead of "조문 본문 …자 중 일부 쪽" (also without SLIM), and the list of other cut fields drops list indexes ("참조", not "0").
- Unchanged: without `SLIM_RESPONSE` every key except that TOC-page statement is byte-identical to before (test hashes recorded from main 8be6a6e and 135455f). No key added, renamed or removed. `law_josub` / `eflaw_josub` do not page and are unchanged.

#### Law names: no "call this 법령ID" for a merely similar law; stable `name_resolved_from` (issue #86)
- Bug: `LAW_NOT_FOUND` from `law_as_of` / `law_info` / `upcoming_changes` added "그 법령이 맞으면 법령ID X로 호출하세요." whenever the closest candidate's name was similar (difflib ratio >= 0.75), e.g. "민법 시행령" -> 난민법 시행령 (011878), which invited the very 민법 -> 난민법 mix-up #78 blocks. Fix: that line is added only when the candidate is the same name spelled differently (spacing, quotes/brackets, ·/ㆍ, a middle dot present or absent). "가장 가까운 후보: ..." and `candidates` ({law_name, law_id, law_type}) are unchanged. The same rule applies to the defensive name check's "id/law_id=X로 호출하세요" sentence.
- Bug: `name_resolved_from` depended on process state: a 법령약칭명 (성폭력처벌법) was `abbreviation` on the first call and `alias` once the resolver had learned it. Now a name matched through a 법령약칭명 (lsAbrv / `target=law` lookup or a learned alias) is always `abbreviation` with the 법령약칭명 caveat; only the static seed alias table gives `alias`. Values stay `official` / `abbreviation` / `alias` / `id`.
- Bug: a quoted alias ("「근기법」") was `LAW_NOT_FOUND` while "근기법" resolved. The alias table, the seed check and the 법령약칭명 lookup now get the cleaned name (quotes/brackets stripped, as the exact-name search already did), so quoting never changes the result. The "약칭표에 없습니다" hint ignores ㆍ too, so a name that only drops a middle dot no longer gets it next to the ID hint.
- Fix: the `AI기본법` seed alias pointed at a non-existent name ("인공지능산업 육성 및 신뢰 기반 조성 등에 관한 법률"); it now points at "인공지능 발전과 신뢰 기반 조성 등에 관한 기본법". Every other seed target was checked live (2026-12-13, lawSearch target=law, exact 법령명한글): all 46 exist. An offline test checks every seed target against that recorded list.

#### Core tools: one-line `statement`, clearer descriptions (issue #71)
- New, additive: the successful MCP response of 25 core tools now starts with a top-level `statement`, one Korean line that says what the response holds. The search tools (`law_search`, `eflaw_search`, `prec_search`, `detc_search`, `expc_search`, `decc_search`, `admrul_search`, `cgm_expc_search`, `ordin_search`, `aiSearch`, `lstrm_ai_search`) give the query (at most 60 characters echoed), scope, total, rows on this page and the first row; the two law searches name the row whose 법령명한글 equals the query (현행 before 시행예정 before 연혁), or say that no row on this page does. A page past the end says "총 N건, P쪽에는 행 없음(마지막 쪽 초과)", not "결과 0건"; `prec_search` with `case_type` counts the matches in that 100-row upstream window (`rows_after_filter`). Example: `판례 검색 "재산분할 기여도", 본문 전문검색: 총 162건 중 3건(1쪽). 첫 행: 대법원 2026-06-05 2026므10105 판결(상속회복등청구의소).` The service tools (`prec_service`, `detc_service`, `expc_service`, `decc_service`, `admrul_service`, `cgm_expc_service`, `ordin_service`, and `law_service` / `eflaw_service` / `*_josub` when #64 built no statement) name the document and say how much of the body this response holds (whole, summary without the body, one page with `next_offset`, last page, brief, TOC only, `empty_body`). For `law_service`/`law_josub` the date is labelled "기본정보 시행일자" (that 공포본's 기본정보 date can be a later staged date, e.g. 근로기준법 2027-06-10 while 2026-12-10 is in force). Example: `대법원 2022-08-19 선고 2021도3451 판결(강제추행): 판례내용 9,624자 제외(sections=summary, 인용 불가).` `article_citation`, `law_amendment_summary` and `article_amendment_diff` summarize their counts, first revision row, or the change (changed lines by kind, an article only in the new or old version, and the response's `warning`).
- Contract: every existing key keeps its name, value, shape and order (`statement` is inserted first; removing it gives the old response). A response that already has a `statement` (`law_as_of`, `prec_status`, `law_constitutional_check`, the #64 article view) is unchanged, and so are errors, HTML and bodies that cannot be read. The line reports only what the response holds (no legal conclusion). It is added on the MCP-facing call only (`src/lexlink/statements.py`, applied by the registration wrapper), so a tool that reuses another tool's result internally is unchanged. A failure while building it never fails the call. With `SLIM_RESPONSE` the size guard runs on the response without the statement, so the rest is byte-identical to before; the statement (built from the full result) is then prepended, shortened or left out so it never pushes the response over 20 KB. When the guard cut the body the line says how much is left ("판례내용 N자 중 M자만 남음(SLIM_RESPONSE 크기 한도로 잘림…)"), never "전체"; for a default brief it also names the full body ("판례내용 34,834자 중 brief 5,252자, 그중 3,546자만 남음…"), and on a paged response it adds "주의: next_offset은 잘린 부분을 건너뜀 — max_chars를 줄여 다시 호출" (since #84, above, only when the guard still cut what `next_offset` counts past). When there is no room, the statement is shortened at a sentence/clause boundary outside parentheses, keeping "[SLIM_RESPONSE로 잘림]" and that warning when they fit, or left out entirely.
- Descriptions of 25 tools: the app's 26 allowlisted tools except `article_amendment_diff` (its description already led with the purpose; so did the app-internal `prec_status` and `law_constitutional_check`, also unchanged). The first sentence states the purpose; a "Which tool:" line gives the choice between `law_*` (공포일 기준) and `eflaw_*` (시행일 기준), `*_search` / `*_service` / `*_josub`, and `law_as_of` (text in force on a date), and points to related tools (`prec_status`, `law_constitutional_check`, `expc_*` vs `cgm_expc_*`); argument examples lead with the human form (`law_as_of` `as_of`: "2016-05-03" before 20160503). Fix: the `lstrm_ai_search` description said it returns definitions; its rows carry term names and relation links only (definitions: `lstrm_search` + `lstrm_service`). Fix: `eflaw_search` said that omitting `nw` lists 현행 rows only; `nw` is then not sent and every status comes back (measured 2026-12-13: "근로기준법" 150 rows, the first 100 were 94 연혁, 3 시행예정, 3 현행), and `ef_yd` is not limited to 현행 rows. The description and the `nw` schema description now say so (`nw="3"` = 현행 only). tools/list grows from 220,090 to 222,801 bytes (limit 234,300); no tool, argument, type, default or policy changed.

#### Law names: registered 법령약칭명 outside the local alias table (issue #81)
- Bug (after #78): `target=eflaw` name searches ignore the 법령약칭명 column, so a registered 약칭 that is not in LexLink's alias table (성폭력처벌법, 집시법) became `LAW_NOT_FOUND` in `law_as_of`, `law_constitutional_check`, `citation_verdicts` and the other tools using the shared resolver.
- Fix in the shared resolver (`_resolve_law_versions`): before `LAW_NOT_FOUND`, the name is looked up as a 법령약칭명 in the lsAbrv list when it is already cached (no call), else with one `lawSearch target=law` (that target matches 법령약칭명; exact match only). When found, the official name is resolved instead, with `name_resolved_from: "abbreviation"` and the 약칭 caveat. An unknown name is still `LAW_NOT_FOUND`; an unreadable lookup body is an upstream error. The extra call is counted (policy notes updated; `law_constitutional_check` max 16).
- A 약칭 shared by several laws (6 in the lsAbrv list, e.g. 부동산거래신고법: 012480 시행예정 and 012004 연혁) resolves to the 현행/시행예정 row with the newest 공포일자, in the 약칭 lookup and in the resolver's learned aliases (a learned alias is replaced by a better row; seed aliases never are), whatever order the rows arrive in.
- `citation_verdicts`: a name that does not resolve is always `not_found` + `law_not_found` (the name as written does not exist). When there are near matches ("개인정보법"), `closest_law_candidates` (law_name, law_id, law_type) is attached as "did you mean" information only; the verdict stays `not_found`.
- When the name search returns no row at all ("개인정보법"), `LAW_NOT_FOUND.candidates` comes from the static seed alias table only (never the lsAbrv cache or learned aliases, so the same name always gets the same candidates; difflib ratio >= 0.8, at most 3; no extra upstream call). Shared-약칭 ranking is 현행, then 시행예정, then 연혁. The resolver's alias learning is locked (worker threads).
- Value change: `law_constitutional_check` reports `searched_scope.law_name_resolved_by: "abbreviation"` for a registered alias such as "근기법" (main reported `exact`).

#### `law_constitutional_check`: strict law-name resolution (#78 resolver)
- The law name is now resolved with the same strict resolver as `law_as_of` (#78): exact 법령명, then 법령약칭명 or registered alias, a 현행-only retry (nw=3) when the first 100-row page is full without an exact name, otherwise `VALIDATION_ERROR` with `reason: "LAW_NOT_FOUND"` and `candidates`; an unreadable search body is an upstream error. The old 20-row `law_search` containment lookup missed 상법 (hidden behind longer names). Response shape unchanged (`searched_scope.law_name_resolved_by` stays `exact` / `abbreviation`); `upstream_calls` includes the name search.

#### `citation_verdicts`: per-citation data verdicts for the app (issue #65)
- New tool, app-internal only (agreed with LexAgent 2026-12-13; the app's model-facing `verify_citations` is a different tool). Policy `assist` / `heuristic` / `upstream_calls` 20: contract v1 has no visibility field, so it is kept outside the app's model-exposure rule (primary/derived, normal, <= 5 calls). Tool count 70 -> 71 (with #68's `law_info` and `upcoming_changes`).
- Input: `citations`, a list of structured keys (no sentence text needed; at most 50, more is a `VALIDATION_ERROR`). Statute `{law_name or law_id, article ("839의2"), paragraph?, item?, subitem?, quoted_numbers? (["3년", "20분의 1"]), quoted_title?, as_of?, id?}`, precedent `{case_number ("94므1713, 1720" works), court?, decision_date?, judgment_type?, id?}`; `as_of` for the whole call (default today). Optional `text`: citations are extracted with a conservative regex (back-references such as "같은 법" and article numbers without a law name are skipped).
- Output per citation (English keys only): `verdict` verified / mismatch / not_found / deleted / overruled / unconstitutional / ambiguous / unverifiable; `reasons` codes (`staged` and `staged_law_level_only`, see `checks.staged` below, `deleted`, `name_partial`, `predecessor`, `number_mismatch`, `number_not_in_unit`, `title_mismatch`, `date_mismatch`, `court_mismatch`, `type_mismatch`, `unit_ambiguous`, ... listed in docs/API_REFERENCE.md); `unverifiable.reason` upstream_error / timeout / rate_limited / not_provided / unsupported (an upstream failure is never `not_found`); `checks`; `source_text` (the cited unit, at most 1500 chars) and `source_url`. Statutes add `constitutional` (law_constitutional_check summary; `unconstitutional` only when an adverse decision is dated after the article's last amendment tag and not after as_of), precedents add `hit {case_number, court, decision_date, judgment_type, precedent_id, case_name}` and `overruled` (prec_status summary).
- Statutes go through `law_as_of` (version in force on as_of) and the #64 `article_struct` of that version; quoted numbers are compared with the cited unit only (2년 = 이년, 20분의 1 = 1/20, 5% = 100분의 5, full-width digits and commas folded; amendment tags, dates and 제N조/항/호 references are not quantities). A 호 given without 항 that exists under several 항 is `ambiguous`.
- `checks.staged` is explicit (app feedback): `{article` (the 부칙 ties this article to a later or uncomputable date), `law_level` (the selected revision has several 시행일, i.e. `partial_effect.mst_effective_dates`; not `partial_effect.possible`, which law_as_of also sets on an article hit), `scan_complete` (the article scan read every relevant 부칙 unit: body read, under the 5-hit cap, no uncomputable date; shared helper `as_of.article_scan_complete` for law_as_of's `partial_effect.article_scan.scan_complete`)`}`. Reason `staged` only when `article`, or `law_level` and not `scan_complete`; a law-level revision whose complete scan never names the article gives `staged_law_level_only` with the note "이 법에는 단계 시행 부칙이 있으나 이 조문은 언급되지 않음" and an unchanged verdict (e.g. 근로기준법 제52조 today).
- Cost: the same law/article/case is fetched once per call and cached; after an upstream 429 the remaining citations are `unverifiable(rate_limited)` without calling upstream. A 429 or timeout never fails the whole call (`status: ok`); the batch is a single `tools/call` for the gateway, with the batch total in `upstream_calls`. Measured live 2026-12-13 (cold cache): one statute citation 4-15 calls (including the 헌재 lead), one precedent 1-4, 16 citations in one call 65 (28 with `check_constitutional=false, check_overruling=false`), the same call again 0. `upstream_calls` is in the body and in `_meta["lexlink/upstream_calls"]`.
- Live regression set (draft legal examples, not reviewed by a lawyer): 민법 제839조의2 제3항 quoted "3년" -> mismatch (2년); 민법 제840조 제6호 -> verified; "5년" vs 제840조 제5호 -> mismatch (3년) and vs 제6호 (no number) -> ambiguous + `number_not_in_unit`; 민법 제1112조 제4호 -> deleted (2024-09-20); 민법 제9999조 -> not_found; 근로기준법 제52조 제1호 (no 항) -> ambiguous + `staged_law_level_only`; 근로기준법 제53조 as_of 2018-08-01 -> staged (부칙: 제53조제3항 2021-07-01); 형법 제241조 as_of 2015-03-01 -> unconstitutional (2009헌바17); 94므1713, 1720 -> overruled by 2013므2250; 2013므2250 dated 2014-07-17 -> date_mismatch; 2019므99999 -> not_found. Offline tests replay these recorded responses (`tests/fixtures/citation_verdicts_upstream.json.gz`).
- Review fixes (adversarial review 2026-12-13): a law name that is neither the official name nor a registered abbreviation is never verified / deleted / not_found but `ambiguous` + `name_partial` (no 헌재 search; covers law_as_of resolving 민법 시행령 to 난민법 시행령 or 상법 to 국가배상법, issue #78); `law_id` with a different `law_name` is `mismatch` + `law_name_mismatch`. A quoted number of the same kind with another value is `mismatch` (3개월 vs 3년); one absent from the cited unit is `ambiguous` (`number_not_in_unit`, see below); an unreadable one ("2년 6개월") is `ambiguous` + `number_unparsed`. Empty / `{}` / truncated / string-root bodies are `unverifiable(upstream_error)`, never not_found: `not_found` for an article needs a body with 기본정보, `law_not_found` only comes from law_as_of's new `reason: "LAW_NOT_FOUND"` (other `VALIDATION_ERROR` -> `unsupported`), a prec index body needs a root with `totalCnt`, and law_as_of's name search treats an unreadable body as an upstream failure. `BEFORE_EARLIEST_AVAILABLE_VERSION` -> `unverifiable(not_provided)` (not_found only for `BEFORE_FIRST_ENFORCEMENT`). A requested 헌재 / overruling check that fails turns a would-be `verified` into `unverifiable(<its reason>)`; `needs_review`, `incomplete_search` and `possible_overruling_needs_review` give `ambiguous`; after one 헌재 timeout the remaining 헌재 checks are skipped. An adverse decision is excluded only when the cited 항/호/목 itself carries a later amendment tag; a later tag elsewhere in the article gives `ambiguous`; a penal 위헌 decision after as_of gives `ambiguous` + `constitutional_penal_retroactive`; `constitutional_nonconformity` / `constitutional_limited` mark 헌법불합치 / 한정위헌. Index rows written `서울중앙지방법원-2020-가합-1757` are read (court from the prefix; overruling only for 대법원, else `not_applicable`); rows that do not parse give `unverifiable`. `judgment_type` compares 판결/결정/명령 exactly, 전원합의체 only matches 전원합의체, " : 확정/항소" suffixes are dropped, and an empty upstream type adds `type_not_provided`. Also: 「」 stripped from law names, a deleted article cited with a unit is `deleted`, a 45-second budget per call (`budget_exhausted`, remaining citations `unverifiable(timeout)`), text extraction accepts unbracketed names only when known (resolver aliases, also with the previous word: "개인정보 보호법") and skips "구 민법", keeps "전원합의체 판결"; quantity units are not read inside words (1세대, 1분기) and "이십일" is 20일.
- Re-review fixes: a quoted number absent from the cited unit is now `ambiguous` (`number_not_in_unit`), not mismatch, until the number reader is proven; another value of the same kind stays `mismatch` (`number_mismatch`). Units are compared on one scale (2년 = 24개월, 12개월 = 1년, 1주 = 7일); old statutes' "N월" periods ("3월내", "6월,") read as months (dates excluded); "2명의", "1회의", "1주의", "30일부터" are read; quoted "3년 이하의 징역", "징역 3년", "5년 이상의 징역", "100분의 50 이상" compare the number only. "판결" cited for a 전원합의체 decision stays verified with the info reason `en_banc_not_stated`. "(구) 민법", "舊 민법" are skipped by text extraction like "구 민법". A `VALIDATION_ERROR` from law_as_of other than `LAW_NOT_FOUND` (inputs are validated first, so it is an unreadable body) maps to `upstream_error`; law_as_of's history (LID) pages get the same unreadable-body check as the name search. The 헌재 check runs with `max_scan` 12 inside this tool (fewer `constitutional_incomplete`).
- Time budget (see the cross-tool behaviour change below): every law.go.kr request now has a real total deadline in `LawAPIClient` (connect + the whole body; httpx read timeouts alone let a trickling body run 57 s): the client timeout (`LEXLINK_TIMEOUT`, default 60 s) for every tool, and for `citation_verdicts` the remaining 45-second budget, passed through a context deadline to law_as_of, the 헌재 check and prec_status. Phase 1 judges precedents first, then the statute core lookups; phase 2 runs the 헌재 and overruling checks, so one slow statute cannot starve the rest. Worst case per call: 45 s plus parsing of the response in flight.
- **Behaviour change for every tool:** each law.go.kr request now has a hard total time cap in `LawAPIClient` (the client timeout, `LEXLINK_TIMEOUT`, default 60 s, covering connect, a trickling body and a stall after it; before, only per-read timeouts applied, so one call could run past the timeout). The request runs in a worker thread and is abandoned at the cap with `TIMEOUT`; a request whose context deadline has already passed is not sent and not counted in `upstream_calls`. A queued request whose caller already gave up is never sent, and a worker's per-read timeout is at most 30 s (was 60 s per read before; the total cap still bounds every caller), so an abandoned, stalled request frees its thread and connection within that bound. A tool-set context deadline (`citation_verdicts`) gives `TIMEOUT` with `deadline: "context"` and a message naming it.
- Re-review 2: quoted qualifiers are kept and compared: the same number with another qualifier in the cited unit is `mismatch` + `bound_mismatch` ("5년 이하의 징역" against 형법 제250조 "5년 이상의 징역"), the number without any qualifier in the unit is `ambiguous` + `bound_not_in_unit` (이내/내 count as 이하). "N년 M개월" is one quantity (18개월 = 1년 6개월; 1년 does not match it). Calendar months after 매년/매월/올해/다음 해 and "N월 N일" are not periods. "개정 전 민법 제N조" is skipped like 구 민법. A timeout after the 45-second budget is spent adds `budget_exhausted` (reason and top-level flag), so the app can tell it from a slow upstream.
- Recommended use: batches of about 25 citations per call (16 took 65 upstream calls / 18 s cold; 50 can reach the budget). Retry rule: `unverifiable` with `timeout`, `rate_limited` (after a pause), `upstream_error` or `budget_exhausted` may be retried in a later call with only those citations (cached lookups cost nothing); `not_provided` and `unsupported` will not change on retry.
- After merging #78 (strict law-name resolution in law_as_of): statute names rely on law_as_of (`LAW_NOT_FOUND` -> `law_not_found`; ARTICLE_NOT_FOUND now names the cited law), `name_partial` is only a guard, and `checks.law.name_resolved_from` is passed through. 상법 citations resolve to 상법 again. The 헌재 check inside `citation_verdicts` takes the official name from law_as_of (`run_constitutional_check(official=True)`, one law_search call less); its own 20-row name lookup could not find 상법, which made every 상법 citation `unverifiable(unsupported)`. The public `law_constitutional_check` now uses the #78 resolver as well (see its own entry).
- Also: a failed search's `upstream_status` (e.g. 429) is now kept in `failed_sources` and in law_as_of's body-fetch error, so callers can tell a rate limit from other failures.

#### Law-name resolution: no more silent containment matches (issue #78)
- Measured live 2026-12-13: the eflaw name search returns 연혁 rows too and stops at 100, so `주택법` came back as 공영주택법 (`law_as_of` `name_match: partial`) and `상법` as 국가배상법 (ARTICLE_NOT_FOUND). Affects `law_as_of`, `law_amendment_summary`, `chain_amendment_track`, `simplify_article`, `chain_law_system` (shared `_resolve_law_versions` / `select_law_rows`).
- Now the name must equal a 법령명한글 after normalization (whitespace, ·/・ → ㆍ, 「」『』 and quotes ignored). If the first page (100 rows) is full and has no exact row, the search is repeated for 현행 laws only (`nw=3`, a handful of rows; verified live). A registered alias or 법령약칭명 (자본시장법) is accepted with a note (`caveats` in `law_as_of`, `warnings` elsewhere). Otherwise the call fails with `VALIDATION_ERROR` + `reason: "LAW_NOT_FOUND"` (same mechanism as #65: `ToolValidationError(extra=...)`), `hints` with the closest names and 법령ID, and `candidates`. Every caller gets this same error, including `law_info`/`upcoming_changes` (they returned `NOT_FOUND` for a name mismatch in #68). A malformed or empty name-search body is an upstream failure (UPSTREAM_ERROR), not LAW_NOT_FOUND. `legal_resolver` also matches the official name strictly (nw=3 retry) and skips the citation step with `citations_skipped` when no exact row exists.
- Additive `name_resolved_from` (`official`|`abbreviation`|`alias`|`id`) in `law_as_of`, `law_amendment_summary`, `chain_amendment_track` and `simplify_article`; `name_match` is unchanged.
- Decision for `law_as_of`: `name_match: "partial"` is no longer produced (it silently answered for another law); the enum is unchanged. `exact`/`id` as before; an abbreviation is `exact`.
- Exact names: responses and name-search calls are unchanged (checked live for 민법, 형법, 근로기준법, 도로교통법 시행령, 개인정보 보호법). `law_amendment_summary` and `chain_amendment_track` use the seeded 법령명→법령ID cache (entries with a 법령구분) and skip the name search (-1 call); `law_as_of` does not (it needs the name search's same-name 법령ID list). The retry adds 1 call only when the name is not found on page 1 (`law_as_of` 상법: 6 calls, policy note updated; declared `upstream_calls` stays 5).

#### New: `law_info` and `upcoming_changes` (issue #68)
- `law_info(law_name | id | mst, reason_offset, reason_max_chars)`: 소관부처 (name, code), contact department and phone (`contact_depts` lists all), 제개정구분, 공포번호/일자, 시행일자 and the 제개정이유 of one revision. law.go.kr returns the top-level `제개정이유` only on a whole-law `lawService.do` request (absent once `JO` is given; measured 2026-12-13 on 민법, 저작권법, 119구조ㆍ구급에 관한 법률), so the tool reads the whole law but returns only these fields. The reason is bounded (`reason_max_chars` 200..20000, default 3000) with `reason_chars`, `reason_truncated`, `reason_next_offset`. For a 타법개정 the reason can belong to the amending act (`reason_note`). A new tool rather than an option on `law_service`/`eflaw_service`: those are `jo`-driven and size-controlled, and an opt-in field would force a whole-law read behind a small request. Existing responses are unchanged.
- `upcoming_changes(law_name | law_id, article, article_branch)`: revisions promulgated but not yet in force (시행일자 later than today), from the same history lookup as `law_amendment_summary`, with `days_until_effective`. One entry per MST (`effective_dates[]` for staged revisions; `partially_in_force` when the MST is already the one in force). With `article`, each is compared with the revision promulgated just before it (by 공포일자/번호) using the `article_amendment_diff` logic (at most 3, text and change lists bounded). "Today" is Asia/Seoul (this also applies to `law_as_of`'s default date). A law name that matches no law exactly (or by 약칭) is NOT_FOUND instead of another law. Article-level staged dates set by 부칙 are not computed (use `law_as_of`).
- Both carry `_meta["lexlink/policy"]`. The tool count is 70.

#### Structured article fields: `statement`, `article`, `deleted_units`, `source_url` (issue #64)
- New, additive: successful `law_josub`, `eflaw_josub`, `law_service` and `eflaw_service` responses that were given a `jo` (JSON and XML) carry four more top-level fields; `raw_content` and every existing field are unchanged, and the new keys are English only. `statement` is one Korean line ("민법 제840조(재판상 이혼원인), 2026-03-17 시행, 항 0개(번호 없는 본문), 호 6개"). `article` is `{label, title, text, effective_date, deleted, paragraphs[{label, text, deleted, items[{label, text, deleted, subitems[...]}]}]}` with the upstream dict-or-list shapes normalized: an unnumbered single 항 has `label: null`, labels read `제1항` / `제2호의2` / `가목` / `제289조의2`, and a "삭제 <2024.9.20>" placeholder gives `deleted: true` and `deleted_on: "2024-09-20"` (text kept). `deleted_units` lists the deleted units by path (`["제1항 제2호의2"]`). `source_url` is the human law.go.kr link `https://www.law.go.kr/법령/<law>/제840조` (percent-encoded; checked live 2026-12-13: it opens the law at that article, also for 가지조문; an unknown law name gives the 한글주소 error page).
- `article.effective_date` and the statement's "시행" date are the version's 시행일자 (기본정보); the article's own 조문시행일자 is `article.text_effective_date`. `source_url` is `https://www.law.go.kr/법령/<law>/제840조` for current-version calls (id only); when `mst` is named (with `ef_yd` for the eflaw tools) it is `https://www.law.go.kr/lsInfoP.do?lsiSeq=<mst>&efYd=<efYd>`, which renders that 시행일 (no article jump; with `mst` but no explicit `ef_yd` law.go.kr may open another 시행일 of that MST, so a top-level `source_url_note` points to `article.effective_date` as the date read; the 공포번호/공포일자 form opens only the earliest 시행일 of a promulgation). `mok` labels with a branch read `가목의2`. A size-limited view that cannot hold the whole article gets a `notes` entry instead of silently lacking the fields.
- Responses grow with these fields (about +56% median) until `raw_content` is removed from the default (separate issue).
- With `hang`/`ho`/`mok` the structured fields hold only the selected unit (also when an XML body stays whole), with `article.unit` and the unit in `statement`. Not added without `jo`, on errors, on HTML, or when the page does not contain the requested article. Parsing lives in `src/lexlink/article_struct.py` (reused by the planned citation verifier, #65).

#### `law_as_of`: `transitional_provisions` (issue #72)
- New opt-in `include_transitional=true` (default false: no extra call, response identical to before). With `article` it adds the field: 적용례 and 경과조치 passages from the 부칙 of amendments promulgated after the 기준일 that name the queried article (가지조문, "제A조부터 제C조까지", 각 호 lists; article matching shared with `scan_bupchik`). Each item: `bupchik`, `announced_date`, `announcement_no`, `amendment_effective_date` (earliest) / `amendment_effective_dates` (all 시행일 of that amendment), `pending` (true when any is after today; null when the amendment is not in the version list), `section` (e.g. `제2조(적용례)`), `kind`, original `text` (700 characters, `text_truncated`). Newest first, up to 8 (3 in slim) with `transitional_total` / `transitional_truncated` and a caveat when capped. Units already in the chosen version's own 부칙 (same 공포일자+공포번호) are skipped, so an amendment promulgated before D but effective after D is kept. Later 부칙 use post-amendment article numbering (caveat); with numbering-doubt data_warnings the list is withheld. Pure 시행일 clauses and "다음과 같이 개정한다" passages are not listed. Law-wide provisions that do not name the article are left out (the official MCP attaches them all, e.g. 13 items about 4KB).
- Source: with the flag, one extra `lawService` call for the law's latest version (skipped when it is the chosen MST; the declared `upstream_calls` stays 5, the flag adds 1) (its 부칙 holds every amendment). Best effort: on failure `transitional_provisions` is `null` with a caveat. A caveat notes when items exist; slim mode keeps 3.
- Additive only: `partial_effect.possible`, `partial_effect.article_scan.article_staged_enforcement_found` and all other fields are computed as before from the chosen version's own 부칙 (regression tests compare them with and without later 부칙). Live: 주택임대차보호법 제6조 @2019-01-01 gives the 2020 계약갱신 적용례 (부칙 제17363호); 소득세법 제55조 @2022-01-01 gives a 경과조치 (제19196호); 민법 제840조 and 근로기준법 제53조 @2018-08-01 give none.
- New additive `partial_effect.article_scan.scan_complete` (bool): true only when the 부칙 scan of the chosen version read every unit (at least one unit, every unit has text), stayed under the 5-hit cap and met no date it cannot compute (`unresolved` / `settled_unresolved`); false otherwise, also when the scan could not run. `possible` and `article_staged_enforcement_found` are unchanged. Live: 근로기준법 제53조 @2018-08-01 found=true, complete=true; 근로기준법 제56조 @2026-01-01 possible=true, found=false, complete=true.

#### `prec_search`: `jo` (참조법령) filter was a silent no-op, and 가지조문 returned 0 (issue #66)
- Measured live 2026-12-13 (`lawSearch.do?target=prec`): `JO` filters only when no `query` is sent. With any `query`, even `*`, the upstream ignores `JO` and reads the query as a law name (`JO="민법 제840조"` + `query="*"` -> all 176,256 rows; `JO` alone -> 367). LexLink always sent `query="*"`, so `jo` never filtered. It now omits `query` when `jo` is given and `query` is `*`. With a keyword `query` the upstream cannot AND the two; the result carries a `warnings` entry saying `jo` was not applied.
- A 가지조문 in `jo` ("민법 제839조의2", "민법 839조의2", "제839조의2") returns 0 upstream although 200+ rows cite it; a space after 의 ("민법 제839조의 2") works (203 rows). LexLink sends that form, records `filters_applied.jo` {requested, sent, branch_article, match} and a `notes` entry, and drops a trailing 항/호/목 (it turns the 가지 form back into 0 rows). The upstream matches tokens, not the exact article (e.g. 상법 제542조의 8 also returned rows that cite 제542조의6), so rows can cite another article: the note says to check 참조조문 via `prec_service` or cross-check with `query='"제839조의2"', search=2`. A 0-row result gets a `hints` entry. Live after: 민법 제839조의2 203, 제1008조의2 65, 제840조 367 (was 176,256 for 제840조 through LexLink, 0 for the 가지조문 directly).
- A trailing 항 on a plain article ("민법 제840조 제1항" -> 0 rows live) is dropped too, as is a second article (only the first is used); a trailing 호 still returns rows and is kept. `filters_applied.jo` = {requested, sent, applied, branch_article, match} is recorded for every `jo`; with a keyword `query` `jo` is not rewritten (`applied: false`) and only the warning is added. Zero rows give a `hints` entry. Bare law names and plain articles are sent unchanged.

#### `prec_service(check_overruled=true)`: overruling check in the same call (issue #67)
- New optional `check_overruled: bool = False`. Default false: the response is identical to before and no extra upstream call is made. When true, the `prec_status` scan (same code, `run_overruled_check` wraps `run_prec_status` by id; the case number comes from the fetched body) adds an `overruled_check` object: `verdict` (`overruled_found`, `possible_overruling_needs_review`, `not_found_in_scan`, `incomplete_search`, `unknown`, `unverifiable`), `evidence_confidence` (null without evidence; not a confidence in the verdict), `partial`, `overruling_cases` (case number, id, date, exact quote, evidence kind), `leads`, `statement`, `upstream_calls` (logical count, cache hits included), `max_scan` (5) and `searched_scope`; every outcome, including `unverifiable`, has the same keys, and a `note` that `not_found_in_scan` is not "never overruled".
- Cost: about 7 extra upstream calls, up to ~18 (see `prec_status`). Works with every `sections` mode; with `offset`/`max_chars` paging only the first page (offset omitted or 0) carries it.
- The check has a 30 s total budget (worst case about 30 s extra latency); the 30 s covers both waiting and work: past it the result is `incomplete_search` with `partial: true`, the body is kept, and the worker stops before its next upstream call (no unbounded background fetching). At most 4 checks run at once; more get `incomplete_search` immediately (no queueing); a slot can stay held up to the client timeout (~60 s) after the response while a worker finishes its in-flight call. The worker copies the request context (upstream-call counter, per-request OC). No `overruled_check` is added when the base fetch itself errors.
- A failed check (upstream error, timeout, unreadable response) never fails the call: the precedent body is returned with `overruled_check: {verdict: "unverifiable", error: ...}`. `_meta["lexlink/policy"]` is unchanged except for the note on the extra calls.

#### `law_josub` / `eflaw_josub`: plain `hang`/`ho`/`mok` and no silent whole-article answers (issue #61)
- Bug: `eflaw_josub(id="001706", jo="840", ho="6")` (민법 제840조 제6호) returned `status: ok` with the whole article, because law.go.kr only understands the 6-digit code (`HO=000600`) and silently ignores anything else, and also ignores a unit that does not exist. Measured live 2026-12-12: HANG/HO = 4-digit number + 2-digit branch (`000600` = 제6호, `000202` = 제2호의2, `000200` as HANG = 제2항); `HANG=②` gives `{}`; MOK is one Hangul letter percent-encoded once; MOK without HO, or HO/MOK without HANG on an article with numbered 항, is ignored.
- New: `hang` accepts `2`, `"2"`, `"2항"`, `"제2항"`, `"②"`..`"㊿"`, `"000200"`; `ho` accepts `6`, `"6호"`, `"제6호"`, `"2의2"`, `"제2호의2"`, `"000600"`/`"000202"`; `mok` accepts `"가"`, `"가목"`, `"가."`, `"(가)"`. Full-width digits work. Bad values, a `hang`/`ho`/`mok` without `jo`, or a `mok` without `ho` are a `VALIDATION_ERROR` with hints, before any upstream call.
- New: after the fetch the requested unit must be the only one returned at each level (항 -> 호 -> 목; JSON and XML). Otherwise the result is `ARTICLE_NOT_FOUND` with a `unit {hang, ho, mok, missing_level, label}` field and a Korean+English message such as "민법 제840조에는 제9호에 해당하는 단위가 없습니다" instead of a silent `ok`. A successful response is unchanged. HTML is not checked.
- Upstream may also ignore a valid `HANG`/`HO`/`MOK` (seen: a 목 under 항 ②-④; `eflawjosub` answering a 항 filter with a header-only unit). LexLink then selects the unit locally from the returned (or, once, re-fetched) article and returns `status: ok` with only that unit, `unit_filtered_locally: true` and a `notes` entry. `ARTICLE_NOT_FOUND` is only for a unit really absent from the article. An article with a single unnumbered 항 (or none, e.g. 민법 제750조) counts as 제1항, so `hang=1` works there. Also accepted: `"①항"`, `"제①항"`, `"나목."`.
- `ho` without `hang` where that 호 exists under several 항 returns `ARTICLE_UNIT_AMBIGUOUS` ("제1호가 여러 항(②, ③)에 있습니다. hang을 지정하세요", `unit.candidate_hang_labels`) instead of a misleading not-found. 목 labels are matched exactly (`가` never picks `가의2`).
- Fix: `mok` was percent-encoded twice (`%25EB%2582%2598`) and therefore ignored upstream; it is now encoded once.
- Docstrings lead with the plain forms; the 6-digit codes stay accepted.

#### MCP 2026-07-28 support: `mcp` 2.3 (phase 1)
- Dependency: `mcp==2.3.0`, pinned exactly (was `>=1.26.0,<1.27`). The SDK now pulls in `mcp-types`, `httpx2`, `opentelemetry-api`, `pyjwt[crypto]`; `python-dotenv`, `pydantic-settings` and `httpx-sse` are no longer installed. LexLink's own `httpx` use is unchanged.
- One `/mcp` endpoint serves both protocol eras (the SDK routes on `MCP-Protocol-Version`): 2025-11-25 and older keep `initialize` + `Mcp-Session-Id` exactly as before (LexAgent's TS SDK 1.32.2 is unaffected); 2026-07-28 clients use sessionless single POSTs (`server/discover`, `Mcp-Method`/`Mcp-Name` headers checked against the body -> `400 -32020` on mismatch, `GET`/`DELETE` -> `405`). stdio is dual-era too.
- Listed surface unchanged: every tool name, schema, description, annotation and `_meta["lexlink/policy"]`, the prompts, resources and templates, `serverInfo` and the instructions are identical over the 2025-11-25 wire (`tests/test_surface_snapshot.py` against 965c068). Only `initialize.capabilities.experimental: {}` is no longer sent. 2026-07-28 results add the protocol's envelope fields (`resultType`, `ttlMs`/`cacheScope`, `_meta["io.modelcontextprotocol/serverInfo"]`). `subscriptions/listen` is not served (LexLink never sends change events), so the capabilities say `listChanged: false` in both eras.
- The four 1.26 SDK monkeypatches are replaced by one `ServerMiddleware` (`_helpers.LexLinkRequestMiddleware`) that runs in both eras and on stdio: per-request `X-LexLink-OC` for `tools/call`/`resources/read`/`prompts/get`, `result._meta["lexlink/upstream_calls"]`, the caller's OC masked in results and in JSON-RPC errors. The SDK runs sync tools in worker threads itself. SDK log records (2.x logs `str(exc)` of failed tools) get an OC-masking filter.
- Request log: the upstream count is handed over per HTTP request (not per session id + JSON-RPC id), so sessionless requests are counted; `client_name`/`client_version` also come from `params._meta["io.modelcontextprotocol/clientInfo"]`; new `protocol_version` field (from the header); `server/discover` and `subscriptions/listen` are known methods.
- Sessions: 2026-07-28 requests bypass session binding (no reservation, no `503 too_many_sessions`, no session 404; an `Mcp-Session-Id` on them is ignored); SSE never bypasses. The SDK's own idle timer and session cap are disabled, so `LEXLINK_SESSION_IDLE_TTL_SEC` and `LEXLINK_MAX_SESSIONS` stay the only ones. The `session_not_found` 404 body is now recognised by content (the 2.x SDK sends `"id": null`).
- New `LEXLINK_MAX_REQUEST_BODY_BYTES` (default 8 MiB, same as mcp-gateway's limit): mcp 2.x answers larger bodies with 413 (1.26 had no limit).
- `lexlink://law/{name}`: the SDK percent-decodes the template value once; LexLink no longer decodes it a second time, and the not-found body no longer has `decoded_from`.
- Other 2025-era wire differences (measured against 965c068 on the same requests): `lexlink://law/` (empty name) returns the `invalid_name` result (was error code 0 "Unknown resource"); an unknown resource is `-32602` with `data.uri` (was code 0); an unknown method is `-32601 Method not found` (was `-32602`); transport-level errors (parse error, bad request) have `"id": null` and different message text; a missing `Accept` or `Accept: */*` is now served (was 406); an `MCP-Protocol-Version` that is not an initialize-handshake version on a session request now takes the 2026-07-28 path and gets HTTP 400 `-32602` (was 400 `-32600` "Unsupported protocol version"). `resources/read` still echoes the URI exactly as sent. A `tools/call` rejected before the tool runs (e.g. no params) still logs no `upstream_calls`.
- Hardening: an `Mcp-Session-Id` header on a 2026-07-28 request is removed before the SDK sees it; the SDK's default OpenTelemetry middleware is removed (LexLink exports no traces); the 2.x loggers that log caller-supplied resource URIs and tool error text at INFO (`mcp.server.mcpserver.server`, `mcp.server.mcpserver.resolve`) are set to WARNING in HTTP mode, and the `lexlink://law/{name}` fallback log line no longer contains the name.
- Shared response cache (fixes a cross-caller leak that existed before this port): a successful upstream body in which the caller's own `X-LexLink-OC` occurs literally (e.g. echoed in free text, which the structural `OC=` masking does not catch) is returned to that caller (masked) but no longer stored in the shared cache, so it can never be served to another caller. Such calls are not cached.
- Learned law names (also a pre-existing cross-caller leak): a search-result row in which the server OC or the caller's own OC occurs literally is no longer learned into the process-global law-name cache (`lexlink://laws/frequently-used`, `lexlink://law/{name}`) or the resolver alias map.
- Request log: `oc_source` is `"invalid"` (was `"server"`) when an `X-LexLink-OC` header was present but rejected.

#### Ops-log follow-ups (issue #58)
- Wrong 6-digit `jo` (`law_service`, `eflaw_service`, `law_josub`, `eflaw_josub`): when the decoded article is missing and a conservative alternative reading exists in the same law (e.g. `005680` = 제56조의80 -> 제568조 = `056800`/`"568"`), the `ARTICLE_NOT_FOUND` error gains a hint "뜻한 조문이 제568조라면 jo=\"056800\" 또는 jo=\"568\"" and `suggested_jo`. One extra upstream call, only on this error path, and only when the caller passed a bare 6-digit string. Lookups are never changed.
- Request log: `tools/call` rows add value-free result summaries when present: `result_total`, `result_rows`, `warning_codes`, `note_codes`, `search_scope`, `search_defaulted`, `query_routed_to_nb`, plus `gateway_request_id` from a valid `X-Request-Id` header. No query text, argument values, OC or tokens.
- HTTP 404 for an unknown/expired MCP session keeps its status but the JSON-RPC error body now carries `error.data.error_code: "session_not_found"` and an English+Korean message to re-initialize (new `initialize` without `Mcp-Session-Id`) and resend.

#### detc/expc/decc_search default to full-text scope (+ detc case-number routing)
- **Default change:** `detc_search`, `expc_search` and `decc_search` with a keyword `query` now search the body text (`search=2`) instead of the decision/title name (`search=1`), exactly like `prec_search`. Measured in experiment 020 (870 searches), hit@20 for issue-term queries: detc 0.00 -> 0.82, expc 0.22 -> 0.79, decc 0.01 -> 0.42; statute/article queries were not worse (detc 0.33 -> 0.50, expc 0.61 -> 0.75, decc 0.00 -> 0.09). `search` is now `Optional[int] = None`; pass `search=1` for the old name-only search. `query="*"` sends no search scope. The response carries `search_applied {search, scope, defaulted}`.
- Ranking: title re-ranking (사건명/안건명) only for `search=1` without `sort`; full-text results keep the upstream order (relevance order, not date order for these three tools).
- `detc_search`: a `query` that is exactly one Constitutional Court case number (`2013헌바1`, `2022 헌마 1312`) is routed to `nb` with `query="*"` when `nb` is not given and `search` is omitted or 1; the response has `query_routed_to_nb: true`, `routed_nb` and a `notes` entry (0 rows add `hints`). Quoted phrases, mixed text and an explicit `search=2` are not routed. `expc_search`/`decc_search` have no case-number parameter and are not routed.
- Internal callers (`law_constitutional_check`, `legal_resolver`, `chain_dispute_prep`, `check_precedent_odds`) always pass their own `search` and are unchanged.

#### `law_as_of`: in-force period, data warnings, period paging
- New `in_force_period {start, end, end_inclusive: true, open_ended}` on every `in_force: true` result, on the `ARTICLE_NOT_FOUND` error, on `article.in_force_period` (plus `upstream_article_effective_date`) and on every `period.revisions[]` row. `end` is the day before the next listed version's 시행일 (`null` = no later version). `valid_from`/`valid_until` stay as aliases (in period rows they are clipped to the query range; `in_force_period` is the version's full run).
- New `data_warnings` (list, always present) and `announcement_order_inversion`. When a version is promulgated before an earlier-in-force one (공포 order != 시행 order), law.go.kr can serve a body that lacks the intermediate amendment (measured: 민법 MST 60400, 79107). With an article, LexLink compares the article with that earlier version (and the next one) and warns `SUSPECT_SNAPSHOT_ARTICLE_MISSING` / `_PARAGRAPHS_DROPPED` / `_WORDING_FLIP`; period queries warn `..._BETWEEN_IDENTICAL_VERSIONS` when one version differs from identical neighbours. Without an article only a `notice` (`ANNOUNCEMENT_ORDER_INVERSION`). Text is never altered; an article missing in the chosen version is still `ARTICLE_NOT_FOUND` but now carries the warning. Extra upstream calls only when an inversion exists or the article is missing.
- Period queries: with `article`, up to 20 revisions per call (was 12), header-only up to 100 rows (no per-row call); then `truncated`, `remaining_revisions`, `next_cursor`. New parameter `period_after` (a 시행일 date within as_of..as_of_end, else `VALIDATION_ERROR`) continues from that cursor; pages report `total_revisions_in_period` / `skipped_by_cursor` / `remaining_revisions`.
- Warning evidence: a body is only suspect when it lacks a later-dated amendment tag (`<개정|신설|삭제 YYYY.M.D>`) that the earlier-effective, later-promulgated version carries; differences explained by the body's own tag (legitimate delayed amendments, deletions) do not warn. Untagged differences (title change, 삭제 placeholder) give a neutral `ARTICLE_DIFFERS_FROM_INVERTED_VERSION` notice. In period mode only the out-of-order row is blamed; a pattern without any inversion is a neutral `ARTICLE_PATTERN_DIFFERS_BETWEEN_IDENTICAL_VERSIONS` notice. An empty 공포일자 is never an inversion.
- Repeal rows and `AFTER_REPEAL` / `BEFORE_*` results carry `in_force_period: null` with `not_in_force_period` / `not_in_force_from`; `NOT_CURRENT_UPSTREAM` carries `in_force_period_unknown_from`.

#### `prec_status` misses from experiment 014 (more overrulings found, same call budget)
- Case numbers: `4290민재항고58` and other kinds not in the kind list now parse (`민재항고` and other real kinds are in the kind whitelist; a kind that is not listed is accepted only for the typed target, glued form, never when scanning prose, so statute numbers like `제92조의6` cannot become case keys; it was a `VALIDATION_ERROR` before, now `case_not_found` when the index has no such row); one space between a multi-letter kind and the number (`4294민상 1350`) and a number glued to 판결/결정 (`93누21255판결은`) are read as that case.
- 참조판례 markers: besides `(변경)`/`(폐기)`: `[폐기]`, `(일부폐기)` (confidence `medium`, `partial: true`), `(공1993하, 3120, 변경)` (marker last in an info list), `: 본결정으로 변경`, and the heading form (`【변경된 판례】`, `변경된 판결`, `[본판결에 의하여 변경된 판결]`: the heading must be bracketed or on a line of its own and the entries must follow it directly; the list ends at any `/`, `[n]` group marker or other heading, marker text `(변경된 판례 목록)`); entries listed before the heading stay unmarked. Evidence items now carry `marker_text` and `partial`.
- Sentences: a list declaration whose case numbers are followed by a closing clause (`… 판결 등을 비롯한 같은 취지의 판결들은 이 판결의 견해에 배치되는 범위 내에서 이를 모두 변경하기로 한다`, `… 판결과 그 밖에 이 판결의 견해와 다른 대법원 판결들은 … 이를 변경하기로 한다`) is tied to every listed case; `(… 81다카545 판결 각 참조), 이러한 견해는 폐기한다` (same sentence, directly after the parenthesis) is `explicit_sentence` with `pattern: cited_in_parenthesis_then_view_changed`, confidence `medium`. A citation in an earlier parenthesis that ends its sentence is never tied to a later one.
- Measured live: the five misses (71누196, 81다카545, 95도1035, 4294민상1350, 93누21255) are now `overruled_found` (all `explicit_sentence`, `medium`) in 3 upstream calls each; the three #182 pairs and the earlier controls are unchanged. Unchanged limit: a declaration that names no case ("… 판결 등은 … 변경한다") cannot be matched to a case that is not cited by number; no search by legal issue was added (it would need extra upstream calls per candidate and cannot be made precise).

#### prec_search defaults, case-number routing, case_type, duplicates, date warnings
- **Default change:** `prec_search` with a keyword `query` now searches the judgment text (`search=2`) instead of case names (`search=1`); issue keywords returned 0 rows under the old default (91 of 93 family-law issue terms, exp 012). `search=1`/`3` still work when passed. `search_applied` shows the scope and `defaulted`. Full-text and 참조판례 searches keep the upstream order (the 사건명 re-ranking applies to `search=1` only). `query="*"` sends no scope. Internal callers (chain tools, `check_precedent_odds`, `legal_resolver`, `prec_status`) do not use the tool function and keep their explicit `search` values.
- `query` that is exactly one case number (`63다131`, `2013다61381`, `4294민상1350`) is routed to `nb` when `nb` is not given and `search` is omitted or 1 (`query_routed_to_nb: true`, `routed_nb`, a note). Mixed text, quoted phrases, joined numbers and explicit `search=2/3` are not routed.
- New `case_type` (민사/형사/가사/특허/일반행정/세무 or the 6-digit 사건종류코드): the upstream has no such parameter, so it is a post-filter over one 100-row upstream page (`display` ignored, `totalCnt` unfiltered, `case_type_filter` with `rows_before_filter`/`rows_after_filter`/`upstream_total`). JSON only.
- Rows with the same 사건번호, 선고일자 and 법원명 but different 판례일련번호 (possibly copies from different sources with different content) are grouped in `ranked_data` (`same_case_ids`, `duplicate_groups`, `rows_before_grouping`); `raw_content` is untouched.
- `date_warning` on search rows and `warnings` (`date_before_case_year`, `date_before_lower_court`) in `prec_service` when the upstream 선고일자 is impossible; the date is never changed.
- Server instructions and docstrings no longer present `sections="summary"` as the way to read case law (it has no body); omit `sections` for the size-based default.

#### Size-aware responses for long texts (default behaviour change)
- `prec_service`, `detc_service`, `expc_service`, `decc_service`, `law_service`, `eflaw_service` gain `sections="brief"` and the paging parameters `offset` (int >= 0) and `max_chars` (int 1000..24000, default 20000 when paging). `law_service`/`eflaw_service` also gain `sections` (`"brief"`|`"full"`; `"summary"` is a `VALIDATION_ERROR`). All lengths are characters (Unicode code points), not bytes.
- **Default change:** when `sections` is omitted, a body of **20,000 characters or less** (case law: the body field 판례내용/전문/이유/이유; laws: the rendered article text of all 조문단위, and only when `jo` is not given) is returned whole exactly as before; a **longer** one comes back as the brief view with `truncated: true`, `truncated_fields`, `truncated_note`, `truncated_detail` and the size fields. `sections="full"` without paging returns everything exactly as before (citation verification relies on it). Threshold: `sizing.AUTO_BRIEF_THRESHOLD = 20000` (strictly greater than 20,000 triggers brief).
- Case-law brief: all non-body fields, the 주문 block, the first 6,000 body characters after it, `[…중략 N자…]`, and the last 3,000 characters of the majority opinion (the part before the closing sentence "이 판결에는 … 관여 법관의 의견이 일치…"); a majority of 9,000 characters or less is kept whole. Separate opinions (반대/별개/보충의견) are omitted and counted in `full_opinions`; without a closing sentence the tail is omitted and the banner says so. A banner line `[축약본 · 전문 N자 중 M자 · …]` starts the body field.
- Paging (`sections="full"` or omitted, with `offset`/`max_chars`): one page of the body, cut back to a paragraph break, under a `[판례내용 a~b자 / 전체 N자 · 다수의견|반대의견|…|불명]` line, `next_offset` until the last page; the other fields only on the first page. Laws page over whole 조문단위 (`next_offset` = next unit index). Law brief (no `jo`): 기본정보 + `lexlink_toc` (strings in source notation, e.g. `제839조의2(재산분할청구권)`) (+ `toc_total`, `notice`, TOC paging via `offset`/`max_chars`); the notice is also inside raw_content as `lexlink_notice` right after 기본정보. With `jo`, brief adds the TOC (one more upstream call) to the unchanged article.
- New top-level size fields `full_chars`, `full_body_chars`, `full_opinions` (absent / object / `null`) in summary, brief, auto-brief and paged results. `sections="summary"` now uses the cache (derived from a copy of the full response). `SLIM_RESPONSE` applies afterwards and keeps earlier `truncated_*` entries.
- Follow-up fixes: `detc_service` bodies that mention 재판관 opinions are treated as unmapped (`full_opinions: null`, no tail, head cut at the first `N. 재판관 …의견` line, page label `의견 미구분`); `expc`/`decc` page label is `본문`; a 대법원 body without a closing sentence but with a 대법관 …의견 header-like line is `null` and pages after it are `불명`. Under `SLIM_RESPONSE` pages are sized so the slim step leaves them intact (`next_offset` never skips). The first page fits `max_chars` unless the non-body fields alone exceed it (body floor 1,000 chars, noted in `truncated_note`). Brief also stays within 24,000 chars (head, tail, then 주문 with `[…주문 중략 N자…]`). Law: `lexlink_toc` is a list of strings in source notation paged by serialized size, TOC `offset` past the end is `VALIDATION_ERROR`, first-page 부칙/별표 are included only when they fit.
- Internal callers (chain/composite tools, `prec_status`, citation, as-of, constitutional check) pass `sections="full"` explicitly; other tools' output is unchanged. The server instructions no longer recommend `sections="summary"` as the default.

#### Per-request OC (HTTP mode, opt-in)
- `LEXLINK_ACCEPT_OC_HEADER=true` (default off): a `tools/call` whose HTTP request carries a valid `X-LexLink-OC` (`^[A-Za-z0-9._-]{1,64}$`) uses that OC for every law.go.kr request of the call (composite/chain tools and citation verification included); otherwise the server `OC`. An invalid value is a `VALIDATION_ERROR` (value not echoed). The `oc` tool argument stays ignored in HTTP mode; stdio is unchanged. The value is carried in a contextvar set in the per-call wrapper (`oc_context.py`).
- The per-request OC is masked wherever the env OC is (`redact_oc` now also masks the env OC and the current request OC; request log incl. `LOG_ARGUMENTS`/`LOG_BODIES`, errors, hints, `OC=` links, exception text). `tools/call` log entries carry `oc_source` (`"header"` / `"server"`, never the value). Cache keys never contain the OC, errors are never cached, successes are shared between callers (public data). The user OC works only if the user registered the server IP at open.law.go.kr.
- New error code `OC_AUTH_FAILED` (was `UPSTREAM_ERROR`) for "사용자 정보 검증에 실패", with `oc_source` and, for a header OC, a hint that the caller's own OC needs the server's public IP registered.

#### HTTP request log
- Each entry now carries `user_agent`, `client_name` / `client_version` (from the session's `initialize` `clientInfo`, remembered per `mcp-session-id` in a bounded LRU and dropped on DELETE; values truncated, control chars stripped) and, for `tools/call`, `upstream_calls` (law.go.kr requests that call made; 0 for a cache hit). The count is taken in `client.py` / `citation.py` through a contextvar set in the tool-call wrapper and handed to the logger by (session id, JSON-RPC id).
- `LEXLINK_LOG_ARGUMENTS=true` logs argument values (OC and oc/token/authorization keys removed) without result bodies; `LEXLINK_LOG_BODIES=true` still logs both. Logged strings also mask the literal `OC` env value.
- Every `tools/call` result (errors included, HTTP and stdio) carries `result._meta["lexlink/upstream_calls"]`, the same count, so a gateway that only sees MCP traffic can read it. Added by wrapping the lowlevel `CallToolRequest` handler; `content`, `structuredContent` and `tools/list` are unchanged.

#### Status labels and error classification
- `eflaw_search` `nw` is 1=연혁, 2=시행예정, 3=현행 (measured live; the docs and error text said 2=현행, 3=시행예정, so `nw="2"` returned scheduled rows labelled 현행). `admrul_search` / `ordin_search` `nw` 1=현행, 2=연혁 re-measured and unchanged (3 behaves like 1).
- `article_amendment_diff`: an unknown MST (`NOT_FOUND` upstream) is now a `NOT_FOUND` error; "Article added/deleted" is only reported when both versions exist and the article is really absent from one. `chain_amendment_track` reports a failed diff in `warnings` as well as in `article_diff.error`.
- `*_service` tools (`prec`, `detc`, `expc`, `decc`, `trty`, `cgm_expc`, `special_decc`): an ok response whose body fields are all empty (e.g. `detc_service` id 150756, 150770) carries `warning: "empty_body"`, `empty_fields`, `message`, `hints`.
- The upstream shows the "미신청" page for a wrong `ef_yd`, an unknown id and an invalid `type` too. An invalid `type` is `VALIDATION_ERROR` before the call (on every tool); for a lawService call the client now checks one list request of the same target: list also 미신청 -> `API_NOT_SUBSCRIBED`, list works -> `UPSTREAM_HTML_ERROR` with `may_be_not_subscribed: true` (cause unknowable: rejected parameters or only the 본문 API unapplied; the alternatives stay in the hints; one extra request on the error path only), no answer -> `API_NOT_SUBSCRIBED` with an "unconfirmed" hint.
- Blank or whitespace `query` / `law_name` / `situation` is `VALIDATION_ERROR` before any upstream call (`chain_law_system`, `legal_resolver`, `check_precedent_odds` and 11 more; the 16 list tools whose query defaults to `*` reject an explicit blank).
- `lnkLsOrdJo_search` `jo` accepts `20`, `"0020"`, `"제20조"`, `"20의2"`, `"002002"` (was `int()` error on `"제11조"`); a branch in `jo` fills `jobr`, a conflict is an error.
- `article_citation`: non-numeric `mst` is `VALIDATION_ERROR`; ranges such as 「신탁법」 제46조부터 제48조 list every article from start to end (`range_text`, `range_note`; branch articles inside a range are not enumerated); docstring example fixed (제35조의5; 제37조의2 does not exist) and the Quick Reference states "000300" = 제3조, not 제300조 ("030000").
- Non-numeric `id`/`mst` is `VALIDATION_ERROR` (was a 500-class "not your fault" hint). `admrul_search` `date` accepts int or str and a bad value is a structured `VALIDATION_ERROR`. The missing-OC message in HTTP mode no longer tells callers to pass `oc` (it is ignored there).
- Review follow-ups: ids may have up to 30 digits (행정규칙일련번호 has 13); `cgm_expc_service` / `special_decc_service` "일치하는 고용노동부 법령해석이 없습니다" is `NOT_FOUND` in JSON and XML; `empty_body` needs the body fields to be present, is case-insensitive on `type` (`xml`), survives the cache and `sections="full"`, and is not checked for `type=HTML`; `article_amendment_diff` gives no added/deleted verdict (error) when the two MSTs belong to different 법령ID (renames keep the ID); range citations are de-duplicated against explicit repeats and expanded articles carry `ref_id: null`; non-numeric `jobr` is `VALIDATION_ERROR`.
#### Filters that did nothing, size control, id collision (#45)
- `date` on `prec_search` / `detc_search` / `decc_search` / `special_decc_search` was ignored upstream (prec `date=20240111`: 175,598 rows, no filter). It is now sent as the guide's range parameter `D~D` (`prnc_yd` / `ed_yd` / `rsl_yd`; measured 52 / 31 / 24 / 3 rows) and echoed as `filters_applied`; a `date` that disagrees with an explicit range is `VALIDATION_ERROR`. `dpa_yd` works upstream but the 처분일자 field is almost always empty (decc 7 of 35,255, ttSpecialDecc 0), so it now carries a `dpa_yd_sparse` warning.
- `nb`: a comma list returned 0 rows even when every number exists, so it is `VALIDATION_ERROR` (one call per number); the display form `대법원-2025-두-34754` (0 rows upstream) is converted to `2025두34754`. `detc_search` `nb` is now a string (`2022헌마1312`; the old `int` could not carry it); the upstream ignores `nb` whenever `query` is sent (even `*`: 38,739 rows), so `detc_search` omits `query` for `nb` and rejects a real query with `nb`. A digits-only `nb` is a substring match upstream and warns (`nb_substring`).
- `expc_search` `inq` takes a 질의기관코드 (digits, e.g. 1290000 = 국방부, 132 rows); a name returned 3,805 unrelated rows and is `VALIDATION_ERROR`.
- Ranking fields: `prec_search` ranked on `판례명` and `expc_search` on `사건명`, keys that do not exist in the rows (no-op); now `사건명` / `안건명`. An explicit `sort` is no longer re-ordered by relevance.
- `display` above 100 is capped to 100 on prec/detc/expc/decc/special_decc with a `display_capped` warning (it was sent as is; expc `display=500` was 474 KB). Unknown `sort` / `search` / `gana` / `cls` (numeric 재결구분코드) and `sections` values are `VALIDATION_ERROR` (the upstream ignores them or returns partial counts, e.g. `cls=zz` 716 rows). The `*_service` tools no longer send `lm` together with `id` (a non-exact title made the upstream answer "일치하는 … 없습니다" for a valid id; neutral `notes` entry `lm_not_sent`) and a blank `id` is `VALIDATION_ERROR` (the guides make `ID` required; lm-only returns a 0-byte body).
- `drlaw_search` gains `display` (max 100) and `page` (the upstream honours them; 981 rows in total); `parse_drlaw_html` no longer mislabels the second and later article rows of a law (rowspan cells), which used to give `법령명 "4"`.
- `lsDelegated_service` gains `jo` (client-side filter of the JSON body; `selection` reports articles in the law and matches): 건축법 3.69 MB -> 5 KB (제2조) / 61 KB (제11조); a body over 1 MB warns `large_response`. Policy `size` large -> normal (per-article median 2.3 KB, 5 of 140 articles over 100 KB, max 제80조 283 KB).
- `ordin_service`: every ok response carries a `resolved` block (자치법규명, 지자체기관명, 자치법규ID, 일련번호) because a number can be one ordinance's 자치법규ID and another's 일련번호 (`id=2116749` returns 정읍시립도서관 ... 시행규칙, `mst=2116749` is 서울특별시 건축 조례). New opt-in `verify_id` (default false) also looks up `mst=<id>` (a second request) and reports `id_collision` / `id_is_serial_number` neutrally (both are true; the result is what the id resolved to); with type=HTML it reports `id_check_undetermined`. Policy `upstream_calls` stays 1 (2 with `verify_id`). Take the key from `ordin_search`.
- `aiSearch`: docstring default fixed (display 7, not 20); `page` > 1 warns `page_ignored` (the upstream returns page 1 again); the colloquial `뺑소니` no longer triggers `relevance_unverified` (short alias list `COLLOQUIAL_LEGAL_TERMS`). `ls_rlt_search` documents exact-name matching and adds a hint to zero-result responses.
- Synchronous tool functions now run in worker threads (`install_threaded_tool_calls`, `tool.fn` stays sync) and `ResponseCache` has a lock. Measured over Streamable HTTP with `lsDelegated_service(id=001823)` (4.4-5.1 s): 6 concurrent `cache_stats` pings waited 1.56-4.07 s before and 0.00-0.02 s after.
- Behaviour change: `prec_search` and `expc_search` rows of a keyword query without `sort` are now re-ranked by title relevance (the old ranking field never matched, so they came back in upstream order, 선고일자 descending for prec); pass `sort` to keep upstream order. `nb` is a prefix match upstream (`2010헌바1` returns 109 rows, first 2010헌바125): non-exact rows give `nb_prefix_match` and a single exact row is kept alone in `ranked_data`; whitespace-joined numbers are `VALIDATION_ERROR`. The `*_service` `lm` note is a neutral `notes` entry `lm_not_sent` (not a warning). `aiSearch` page>1 drops the contradicting `no_more_results` hint. Docs: 40-worker limit and cancelled calls in OPERATIONS.
- Tests: `tests/test_filters_and_size.py`, fixture `tests/fixtures/drlaw_page_rowspan_trimmed.html`.
#### Composite tools: term-overlap flags, sample statements, no glossary (issues #43, #31)
- `legal_resolver` / `chain_full_research`: `aiSearch` returns unrelated laws first for colloquial questions (measured: 교통사고 합의금 과실비율 -> 법인세법 시행령 제61조 first). Each `applicable_laws` entry has `matched_query_terms` (the query's words found in its law name, title or text), `low_relevance` (none of the query's distinctive words found) and `upstream_rank`. The flag is an advisory literal word check (`relevance_basis: "term_overlap"`) that errs both ways; it never reorders or drops anything and never skips the precedent or citation lookup (the citation step always runs on the top upstream article). A `low_relevance:` warning says so, `low_relevance: true` is set on the result when every article is flagged, and `query_terms_not_found` lists the query words no article contains.
- Matching: verb endings and particles are cut from query words (이혼하고 -> 이혼, 외도를 -> 외도; `해서`, `싶어요`, `돌려줘요` alone are ignored), a 3+ character word also matches by its stem without the last character (양육권 ~ 양육, 퇴직금 ~ 퇴직급여), a 4+ character word by both halves (공정이용 ~ "공정한 이용"), and 집주인/세입자/남편/아내 by their statute word. Generic words (재산, 청구, 보증금, 손해배상, 합의금) never count as overlap on their own unless the query has nothing else.
- `legal_resolver` precedents: searched first by the situation's distinctive words (`search_basis: "situation_terms"`, retried once with the longest word, a 3-character one cut by its last character), then, if fewer than 3, by law name (`search_basis: "law_name"`). Each has `matched_query_terms` on its 사건명; a law-name hit with no shared word is `relevance_unverified: true` and warned. Repeated ids and 사건번호 are skipped (2024노3424 appeared twice for 근로기준법 퇴직금).
- `chain_full_research` carries `related_precedents` (before, the 집주인 보증금 case showed 0 precedents), `precedent_analysis.sample`/`statistics_note`/`uncounted_cases`, the flags, and an `api_calls_made` that counts every request.
- `check_precedent_odds`: a case is counted in `outcome_summary`/`key_factors` only when a distinctive query word is in its 사건명, 판시사항 or 판결요지 (the 본문 is not used: every 본문-search hit contains the words by construction). Other fetched cases go to `uncounted_cases` without an outcome; `representative_cases` holds counted cases only. Cases with a distinctive word in the 사건명 are fetched first, and body fetches stop after top_n counted or top_n+4 attempts. A query with no comparable word (ㅋㅋㅋㅋㅋ) or no related case returns empty statistics and a `low_relevance:` warning; fewer than 3 counted cases is `small_sample`; all-불명 counts get an `outcome_unclear:` warning. `type="HTML"` fetches the body as JSON (before, every case was 불명). `sample` and `statistics_note` say the counts are the sample's only, not a win probability; there are no percentages. Real queries keep usable counts (measured: 이혼 위자료 5, 재산분할 기여도 5, 유책배우자 이혼청구 5 (+1 uncounted), 양육권자 변경 3 (+2), 상간녀 위자료 0 counted of 1 found).
- #31 `check_precedent_odds(type="XML")` returned empty `holding`/`summary`/`key_factors`: `strip_html` removed the `<![CDATA[...]]>` wrapper together with the text. `strip_html` now unwraps CDATA first and strips only real tags, so text such as `a < b ... c > d` survives.
- `simplify_article`: the description, server instructions and output say the text is not simplified (`text_simplified: false`, `simplified_text` equals `original_text`) and that there is no glossary: `term_glossary` is always empty (`glossary_status: "withheld"`) and no term lookup is made (requests: 2 instead of 4-22). The 법령용어 database marks as 동의어 pairs that differ in law (배우자 -> 반려자, 피한정후견인 -> 한정치산자, 재산관리인 -> 관재인, 위법행위 -> 불법행위, 사용자 -> 경영자, 채무자 -> 부채자) and its relation labels do not separate them from sound pairs, so no safe rule exists. `extract_legal_terms` now works on word boundaries (no 지방자, 특별자, 지방자치단체인).
- `chain_dispute_prep` returns search metadata only (no holdings or text) and says so (`content_note`, description). Rows of the same judgment (same 사건번호, court and date, several ids; measured 개인정보 유출 과징금: 2024구합70753 twice) are returned once (`search_modes[...].duplicates_removed`). `title_matches_query` uses the same distinctive-word rule; a `low_relevance:` warning counts the rows without a match.
- `chain_law_system` under `SLIM_RESPONSE`: the note said 80 entries while the 20KB guard left 22 (건축법). `delegation_tree.note`, `truncated_notes`, `truncated_fields` and `truncated_note` now state the number really shown ("337건 중 22건만 표시") and point to `lsDelegated_service`.
- Prompts `get-law-article` and `get-article-with-citations` take `article_number` as int or str in the repo's jo style (`"35의5"`, `"제35조의5"`, `"35-5"`, `"003505"`) and pass `article` + `article_branch`; `analyze-law-citations` accepts the same forms. A bool and an explicit branch 0 (`"35의0"`) are rejected.
- Policy metadata `upstream_calls`: check_precedent_odds 7 -> 11 (measured 3-11), legal_resolver 8 -> 10 (measured 5-9), chain_full_research 16 -> 20 (measured 13-14), simplify_article 6 -> 3 (measured 2).
- Tests: `tests/test_composite_tools.py` (real query shapes: 아이 양육권, 남편이 외도를 해서 이혼하고 싶어요, 집주인 보증금, 교통사고 합의금 과실비율, 이혼 위자료); three existing tests were adapted to the new output.
#### Precedent citator, 헌재 leads, 부칙 relative dates
- New tool `prec_status` (68 tools in total; #35): has a later Supreme Court en banc decision overruled this precedent? There is no upstream citator, so it searches the case number as a quoted phrase in the full text (`prec_search query='"94므1713"' search=2`, newest first), keeps the later 전원합의체 decisions, reads each (`prec_service`, at most `max_scan` = 5, max 10) and reports evidence with the source decision and the verbatim quote: a `(변경)`/`(폐기)` marker after the case in the overruling decision's 참조판례 (`explicit_marker`) or a sentence naming the case with 변경/폐기 (`explicit_sentence`). Direction matters (an old decision never names its overruler). A generic "견해에 배치되는 범위 내에서 변경한다" sentence without the case number is only a `leads` entry (`possible_overruling_needs_review`). Status values: `overruled_found`, `possible_overruling_needs_review`, `no_overruling_found_in_searched_set` (never "not overruled"; `searched_scope` lists rows, scanned and unscanned candidates). Upstream calls: 1 (target) + 1-3 (citing list) + `max_scan`. Measured live on 32 known overrulings (mined from the `(변경)` markers of 180 en banc decisions, plus 94므1713 -> 2013므2250 and 88다카16867 -> 2018다248909) and 20 controls (cases cited by en banc decisions without a marker): 31/32 reported `overruled_found` with the right source decision, 1/32 (88다카16867, whose overruler does not mark it) only as a lead; 0/20 false `overruled_found` (final numbers in the review-fix item below). Limits: ground truth for 31 pairs is the same marker field the tool reads, so this measures discovery, not marker accuracy; 3 of 52 runs hit an upstream timeout and were reported as errors.
- New tool `law_constitutional_check` (#37): 헌재 위헌/헌법불합치 leads for one article. `law_as_of` is unchanged (`in_force` is never touched; its caveat now points to this tool). Finds decisions whose 사건명 names the law and article (`detc_search search=2`, one page of 100), reads up to `max_scan` = 6 (max 10) `detc_service` bodies and classifies the 주문 (위헌, 헌법불합치, 한정위헌, 합헌, 각하, 기각; a multi-provision 주문 is matched sentence by sentence). Checked: 형법 제241조 (2009헌바17 위헌 2015-02-26 found; 2007헌가17 합헌), 민법 제847조 (95헌가14 헌법불합치 1997-03-27; 2012헌바357 합헌 2015), 민법 제809조 (95헌가6 헌법불합치 1997-07-16; the 2018헌바115 주문 keeps 제809조 합헌 apart from 제815조 헌법불합치), 민법 제844조 (2013헌마623 헌법불합치). Limits: decisions whose 사건명 does not name the article are missed; effect dates (소급효, 잠정적용 시한) and later amendments are not computed.
- `law_as_of`: 부칙 relative dates ("공포 후 6개월이 경과한 날부터 시행") are computed from the 부칙's 공포일자 (민법 제157조/제160조: the period starts the day after 공포, elapsed date = next day; 공포 2021-04-20 + 6개월 = 2021-10-21) and reported in `partial_effect.article_scan.matches[].later_dates` / `computed_from_announcement`. The rule gave the `시행일자` of all 16 amendments checked (스토킹범죄의 처벌 등에 관한 법률 3, 가정폭력범죄의 처벌 등에 관한 특례법 13). A date that cannot be computed (대통령령으로 정하는 날, 시행일 기준 상대일, 공포 후 N개월 이내, no 공포일) gives `in_force: null` with reason `ARTICLE_STAGED_DATE_UNRESOLVED` for that article. Tests use the real 부칙 of the 2023-07-11 스토킹범죄의 처벌 등에 관한 법률 amendment.
- Investigated 2013므3963·3970 (2015-06-24, #36): not a search bug. The case is not in the upstream 판례 DB: `nb` variants (single, joined, comma, 공백, ㆍ), `nb=2013므` (11 decisions, none of them), the decision-date filter (57 decisions on 2015-06-24, no 므) and direct `lawSearch.do` calls all return nothing. Documented in API_REFERENCE ("알려진 한계"), together with how `nb` really works (prefix match; a joined case is indexed under its first number only).
- Review fixes for the three tools above (PR #47). `prec_status`: `94므1713`, `1994므1713` and `대법원 1995. 5. 23. 선고 94므1713 판결` all resolve (the index writes pre-2000 numbers with two-digit years; both spellings are tried); new statuses `case_not_found` (number not in the index, e.g. the joined case's second number `94므1720`, `2099다99999`, `2013므3963`: nothing can be said) and `incomplete_search` (citing list truncated, candidates beyond `max_scan`, a body not served or a 200 body that does not parse; the candidates are named), so `no_overruling_found_in_searched_set` now means everything was read; the statement counts decisions, `id=abc` is `VALIDATION_ERROR`; a sentence in a 반대의견/별개의견/보충의견 section is never evidence; a sentence naming two cases ties 변경 to the right one; `변경함이 상당하다` / `변경하는 것이 타당하다` / `폐기된다` give a lead only (0 occurrences in 180 en banc decisions, precision unmeasurable) while the explicit wording matched a marker for the same case in 135 of 137 sentences; "더 이상 유지하기 어렵다" in the majority opinion is a lead (this is how 2018다248909 treats 88다카16867; 80므60 -> 2015므8351 is found the same way). Re-measured: 31/32 `overruled_found` with the right source, 88다카16867 as a lead, 0 false `overruled_found` in 20 controls (4 controls are not in the index: `case_not_found`; 1 control turned out to be a real overruling, 80므60, reported as a lead).
- `law_constitutional_check`: the law name is resolved to the official name through `law_search` (abbreviations such as `가족관계등록법` work, an unknown name is a `VALIDATION_ERROR`, `민법` is kept apart from `민법 시행령`); candidates come from the quoted-phrase full-text search (`"형법 제270조"`), not only from the 사건명, and a decision titled for another article is kept when its 주문 or 심판대상조문 names this one; the 주문 is split per article (`제1조는 합헌이나 제2조는 위헌`); an adverse 주문 that cannot be tied to the article is `needs_review`, never adverse; a truncated list or unread candidates give `incomplete_search`; every result carries the note that the current text may have been amended since. Found 8 of 8 (형법 제270조 2017헌바127, 민법 제1118조 2020헌가4, 민법 제815조 2018헌바115, 가족관계등록법 제14조 2015헌마924, plus 형법 제241조, 민법 제847조/제809조/제844조), where title-only search found none of the first four. Defaults: `max_scan` 8 (max 12), policy 10 usual / 14 max upstream calls.
- `law_as_of`: an uncomputable 부칙 date now makes `in_force` null only when it comes from the chosen version's own amendment; an older amendment's `대법원규칙으로 정하는 날` is a caveat (`partial_effect.earlier_amendment_unresolved_dates`) because a later revision has taken effect (the 2016 부칙 of 가족관계의 등록 등에 관한 법률 had made 제14조/제15조 null at 2018-01-01 and 2026-01-01; 13 queries over 7 laws now give no null from this path). More forms: `공포 후 1년 6개월이 경과한 날`, `…경과한 날이 속하는 달의 1일`, `…의 다음 날` are computed; other continuations, `공포 6개월 후`, `공포한 날부터 N개월이 경과한 날` (one-day offset unverified) and `공포 후 N개월 이내` stay unresolved; item lines under a `각 호` head that name the article are evaluated.

#### Integration review fixes
- Term matching (`legal_resolver`, `chain_full_research`, `check_precedent_odds`, `chain_dispute_prep`): a query word must start a word of the text, no longer match in the middle of one (측정: `legal_resolver("남편 외도")` listed 재산국외도피 cases because 외도 sits inside 국외도피). 양육권~양육, 이혼하고~이혼, 퇴직금~퇴직급여 still match. A criminal case (사건번호 도/노/고합 ...) that shares only one query word is `relevance_unverified` (`unverified_reason: criminal_case_single_term`; 2012도14788 matched only 남편). When the citation step ran on a top article flagged `low_relevance`, a `citations_low_relevance:` warning names that article.
- `check_precedent_odds`: with two or more distinctive query words a case is counted only if a word of 3+ characters is in its 사건명 or 판시사항 (not only the 판결요지); `아이 양육권` no longer counts 부당해고구제재심판정취소, 미성년자입양허가, 친생자관계부존재확인. The results are re-sorted so cases with a query word in the 사건명 come first (`sample.selection` says so), and `statistics_note` says the relevance check is rough. Re-measured live: 이혼 위자료 5 counted, 재산분할 기여도 5, 유책배우자 이혼청구 5 (+1 uncounted), 아이 양육권 1 (+8 uncounted), 양육권자 변경 1 (+4; was 3 +2, the two dropped cases name neither 양육권자 in the 사건명 nor in the 판시사항).
- `law_constitutional_check`: the older 전문 form without brackets (`주           문이 사건 ...이           유`, e.g. 2009헌바106) is parsed. A decision whose outcome stays 불명 is now `needs_review` (`needs_review_reason`), so the status can no longer be `no_adverse_decision_in_searched_set` while a title-matched decision was unreadable (민법 제1008조).
- `law_as_of`: a 부칙 sentence naming the article with 공포-relative wording that is not computed ("공포 후 1년 6개월이 되는 날", "공포 후 1년 6개월 후", "공포한 날이 속하는 달의 다음 달 1일", "공포일부터 1년이 경과한 날", "공포한 날이 속하는 해의 다음 해 1월 1일") is reported as `unresolved` instead of being ignored. "공포한 날부터" and "공포한 날의 다음 날부터" are computed.
- `article_amendment_diff` with two MSTs of different 법령ID is `VALIDATION_ERROR` even when the article exists on both sides (renamed laws keep their 법령ID and still work).
- Prompt `explain-legal-document` no longer builds a 법률 용어/쉬운 말 table from `dlytrm_rlt_search` / `lstrm_rlt_search` (those links include pairs that differ in law); it uses `lstrm_search` definitions and says no verified plain-language mapping exists.
- `prec_status`: "변경하고 있는 것이 아니다" (and 변경한/하는 것이 아니다) is negated wording, not evidence. `prec_search nb="1994므1713"` finds nothing (pre-2000 cases are indexed with a two-digit year); a zero-row result now carries an `nb_year_form` hint to use `94므1713`. `simplify_article` policy evidence is `primary` (it returns the raw article text).
- Operations note: #46 monkey-patches `FuncMetadata.call_fn_with_arg_validation` of the mcp SDK to run tool functions in worker threads, so the dependency stays pinned to `mcp>=1.26.0,<1.27`; re-check the patch before raising the pin.

#### Clean stdio shutdown
- Closing stdio while a tool call ran (tool functions run in worker threads since #46) ended the process with return code 1 and an `anyio.ClosedResourceError` traceback (the response was written to a stream the SDK had already closed). `lexlink.stdio_server.main` now treats a run that fails only with closed-stream errors as a normal disconnect (exit 0, no traceback); every other error still propagates. Test: `tests/test_stdio_shutdown.py`.

#### Tool policy metadata
- Every tool's `tools/list` entry now carries `_meta["lexlink/policy"]` (contract v1): `version`, `category`, `evidence` (primary / derived / heuristic / none), `size` (normal / large), `upstream_calls` (usual maximum law.go.kr requests per call), `may_expose_credential` and optional `notes`. The table is `TOOL_POLICIES` in `src/lexlink/tool_policy.py`, filled from the code and live measurements; it is registered through the existing `server.tool` wrapper (FastMCP 1.26 `meta=`). A tool without an entry makes `create_server()` fail. Tool behaviour, input schemas and annotations are unchanged. Contract: `docs/API_REFERENCE.md`; tests: `tests/test_tool_policy.py` (real clients over stdio and Streamable HTTP).

#### Amendment history, old/new and 3단 comparison, appendices, term dictionary
- 11 new tools (66 total), each validated before the call because the upstream answers wrong input with a silent "0 results": `oldAndNew_search` / `oldAndNew_service` (신구법 대비), `thdCmp_search` / `thdCmp_service` (3단 비교, `knd` 1 인용조문 / 2 위임조문), `lsJoHstInf_search` (laws with amended articles by date or period), `lsHstInf_search` (laws changed on a day), `delHst_search` (deleted-data log), `lsAbrv_search` (law-name abbreviations), `licbyl_search` (별표/서식 list), `lstrm_search` / `lstrm_service` (legal-term dictionary; `lstrm_ai_search` stays the related-term link tool and has no definitions).
- Bad dates (`20261301`), unknown codes (`sort`, `rr_cls_cd`, `dic_knd_cd`, `search`, `gana`, `del`/`licbyl` `knd`), a 법령종류 `knd` that is not of the form `A0002` (A0001 헌법, A0002 법률, A0007 대통령령, A0009 총리령, A0011 부령 ...), and a missing required date or `knd` are `VALIDATION_ERROR` (full-width digits ０-９ in numeric arguments such as dates, id, mst, org, nb, anc_no, trm_seqs are folded to ASCII first, nothing else is; code/enum arguments such as `knd`, `search`, `rr_cls_cd`, `sort` are not folded and give `VALIDATION_ERROR`; `gana` uses the guide's codes `ga na da ra ma ba sa ah ja cha ka ta pa ha etc`; the full 법령종류 code list is not published, so only its shape is checked); an unknown id/mst is `NOT_FOUND`; zero rows is `ok` with `warning: "no_results"` and an empty list. List rows are always lists (upstream sends a bare object for one row). A page past the end of `lsJoHstInf_search` / `lsHstInf_search` / `delHst_search` is `warning: "page_out_of_range"` with the real total (upstream says `totalCnt: 0`).
- `thdCmp_service` is very large without `jo` (tool response, 인용조문/위임조문: 가사소송법 89/167 KB, 가족관계의 등록 등에 관한 법률 204/251 KB, 민법 610/592 KB; with `jo` 1-9 KB). The upstream has no article parameter, so `jo` keeps only that article's rows of the JSON body (`selection`, `ARTICLE_NOT_FOUND`); the result carries `anchor` (the law the upstream answered for) and warns when a 시행령/시행규칙 id returns its 모법. The `SLIM_RESPONSE` guard applies and points to `jo`.
- `lsAbrv_search`: the upstream ignores query/display/page and returns all 2,714 rows (2.3 MB); the tool fetches the unfiltered list once (one cache key; an incomplete list is an error and is not cached), applies the 등록일 range and the name/abbreviation filter, and pages itself.
- `lstrm_service` takes `trm_seqs` (the 법령용어ID from `lstrm_search`, comma list allowed) because the name lookup is NOT_FOUND for names with spaces, slashes or parentheses; it reads the XML form: the JSON form merges entries into parallel arrays and cannot say which 출처/용례 belongs to which entry. `licbyl_search` returns links and metadata only (documented), never file contents.
- `oldAndNew_service` returns a `caution`: the comparison table is upstream-edited and can differ from the statute (measured: 민법 제379조, mst 284415, raw DRF 구조문 "연 5분" vs old revision "연 5푼"); verify with `eflaw_service` / `law_as_of`. A mismatched id and mst warns.
- `thdCmp_service` `jo` on a knd=2 body whose 법률조문 rows carry a chapter heading as 조내용 (측정: 소득세법) keeps the rows that have delegated 시행령/시행규칙 children and warns (`selection.own_text_is_heading`) instead of a false ARTICLE_NOT_FOUND. `lsAbrv_search` with a `totalCnt` that disagrees with the rows returns the rows with a warning and does not cache them. `&reg`-style entities without `;` are not decoded.
- Fixtures (trimmed real responses; the OC is replaced by the public sample `OC=test`) and offline tests: `tests/test_history_compare.py`.

#### Leftover fixes and operations checks (#39)
- `thdCmp_service` `jo`: a kept row whose own 조내용 is a chapter/section heading (it carries delegated children) is marked per row with `own_text_is_heading: true`, also when real rows share its 조번호; `selection.heading_rows` counts them and the warning says how many of the returned rows; `selection.own_text_is_heading` stays true only when all are. A heading must look like one: the unit word ends the token (`제3장 총칙`, `제2장의2 ...`), the title is short and not a clause, and the row has no 조제목, so a titled article whose text starts "제3장에 따른 ..." is no longer a heading.
- `lsAbrv_search`: `upstream_total_mismatch` no longer replaces `no_results` / `page_out_of_range` (warnings are joined with " / "); a missing or non-numeric totalCnt reads "(missing or not a number)" instead of "None".
- `redact_oc`: an OC under 6 characters is replaced only directly after an ASCII-delimited `OC` label (`OC g4c 는`, `oc: g4c`, `(OC=g4c,`) or after `=` / `&` as before; Korean text next to it is kept. Other forms are NOT redacted: an unlabelled short value (`legal g4c text`), `DOC g4c`, `OC g4cx`.
- `normalize_jo`, `linkage.normalize_jo_code` and the `*_yd` date-range check share one helper: full-width digits are folded to ASCII (and ASCII is what is sent upstream, e.g. `eflaw_search` `ef_yd="２０２００１０１~２０２４１２３１"`); Arabic-Indic and other Unicode digits are rejected, as in `ascii_digits`.
- A JSON body that starts with `{` or `[` (after an optional BOM) but does not parse (typically a cut-off transfer, HTTP 200; also text such as `[공지] ...` and over-deep nesting) is an `UPSTREAM_ERROR` ("invalid JSON body") and is not cached; before it was returned as `ok` and cached.
- A `lawService` HTML page whose visible text is only "일치하는 … 없습니다" (e.g. `oldAndNew_service` `type=HTML` with an unknown mst) is `NOT_FOUND`, as the XML form already was.
- XML/HTML of oldAndNew, thdCmp, lsJoHstInf, lsHstInf, delHst, lsAbrv, licbyl, lstrm compared live with raw DRF: `raw_content` equals the raw body except that the upstream's `OC=...&amp;` inside result links is removed by the redaction; 0-row answers stay `ok` + `no_results` (XML); `lsJoHstInf` / `delHst` accept JSON and XML only and `thdCmp_service` `jo` needs JSON (`VALIDATION_ERROR`, checked before any call).
- Checked and unchanged (see docs/OPERATIONS.md): 503 at `LEXLINK_MAX_SESSIONS`, rate-limit key under a spoofed `X-Forwarded-For`, `LEXLINK_LOG_BODIES` content, log retention and file modes, upstream 500 / timeout / empty body.

#### As-of-date lookup (hypeproof-legal #59)
- New tool `law_as_of(law_name, as_of, article?, article_branch?, as_of_end?)`: the law (or one article) in force on date D. It lists every (MST, 시행일) of the law, picks the latest 시행일 <= D and fetches that exact revision (`lawService target=eflaw`, MST + efYd). Returns MST, 시행일, 공포일, article text, difference from the current text, later/scheduled/promulgated-not-yet-effective versions, a period mode (`as_of_end`) and a plain statement. `in_force` is true / false / null: false has `BEFORE_FIRST_ENFORCEMENT`, `BEFORE_EARLIEST_AVAILABLE_VERSION`, `AFTER_REPEAL` (`폐지제정` is not a repeal); null is `NOT_CURRENT_UPSTREAM` (law with no 현행/시행예정 row and no repeal). Same-name older 법령ID is used only within one lineage (same 법령구분명 and a 법률/대통령령/헌법 or the same ministry). 부칙 clauses that delay an article are quoted in `partial_effect.article_scan`. Upstream failures are never reported as "not found". Tool count 54 -> 55.
- `eflaw_search` gets optional `nw` (1=연혁, 2=시행예정, 3=현행); default unchanged. Its `ef_yd` doc now says it is a 시행일 range filter.
- `law_amendment_summary` gets `date_basis` ("announced" default = 공포일, or "effective" = 시행일 and always includes the revision in force at `date_from`); schema descriptions added to the date arguments and to `chain_amendment_track`.
- `eflaw_service` / `eflaw_josub`: `ef_yd` without `mst` (id + ef_yd) is a `VALIDATION_ERROR` (upstream ignores it or returns `{}`); with `mst` + `ef_yd` the `id` is dropped (with `id` upstream returns the current text). `ef_yd` accepts int or str.
- Schema-level `Field` descriptions on `id` / `mst` / `ef_yd` of the service tools point to `law_as_of`. `article="007602"` with a conflicting `article_branch` is an error.

#### Issue fixes (#10-#20)
- #10 `law_amendment_summary` / `chain_amendment_track` returned one revision: the eflaw LID history query now sends `nw=1,2,3` (민법: 1 -> 37 revisions). Upstream failures while resolving versions are returned as errors instead of "law not found".
- #11 `lm` is sent upstream as `LM` (lowercase matched nothing); `law_service`, `eflaw_service` (new `lm` parameter), `elaw_service` accept `lm` alone.
- #12 `article_citation` resolves "같은 법" (and "같은 법 시행령/시행규칙") to the most recently named law as an external citation; "이 법" stays internal. "100% accurate" wording softened.
- #13 `check_precedent_odds` classifies the outcome from the 주문 only (new `extract_order` / `classify_order`) and returns the 주문 text as `order`. Labels: 파기환송, 파기자판, 파기, 상고기각, 항소기각, 항고기각, 원판결변경, 일부인용, 인용, 기각, 각하, 취소, 무죄, 유죄, 공소기각, 불명. Not a win rate (see `outcome_note`). `extract_outcome` is removed.
- #14 `eflaw_service` with `mst` now requires `ef_yd` or `id`; otherwise it fails fast with a `VALIDATION_ERROR` instead of the misleading API_NOT_SUBSCRIBED page.
- #15 `aiSearch`, `legal_resolver`, `chain_full_research` add a `relevance_unverified` warning when no result shares a character bigram with the query (lexical hint only, nothing is dropped).
- #16 `chain_law_system`: `admin_rules` schema changed to `{name, id, article}` taken from the 위임행정규칙 entries of the delegation tree; `linked_ordinances` now comes from `lnkLsOrd` (real 자치법규) with `linked_ordinances_total`. Failures are reported in `warnings` instead of empty lists.
- #17 `SLIM_RESPONSE=true` is guarded centrally (wrapper around `server.tool`): responses over 20,000 bytes are trimmed and flagged with `truncated` / `truncated_notes`. Default mode is unchanged.
- #18 Zero-result guidance for `lstrm_ai_search`, `dlytrm_search`, `ls_rlt_search`, `lstrm_rlt_jo_search`; JSON `raw_content` is trimmed to the requested page's rows (e.g. `prec_search` display=5: 47 KB -> 1.6 KB).
- #19 Misc: `id_note` separates 자치법규ID / 일련번호; `committee_service` all-"null" body is `NOT_FOUND`; `simplify_article` maps terms from the correct `연계용어` level (동의어/상위어) and its text is unchanged; `drlaw_search` parsed rows; `elaw_search` markup stripped; OC no longer appears in HTTP debug logs.
- #20 `legal_resolver` citations verified working after #7; regression test added (no code change).

#### Idle session expiry
- `LEXLINK_SESSION_IDLE_TTL_SEC` (default 3600, `0` disables): Streamable HTTP sessions with no activity for that long are terminated by the server (internal DELETE sent straight to the inner app) and their binding removed, freeing the `LEXLINK_MAX_SESSIONS` slot (also after a 503 at the cap). Sessions with a request in flight or an open GET stream are never idle. Expiry is done by a sweep task (interval min(ttl/4, 60) s, started and cancelled with the app lifespan) and lazily on a request for an idle session. The session is marked expiring first (requests get the standard unknown-session 404), the binding is removed only after the terminate succeeded (2xx/404), otherwise it is kept and retried at the next sweep. Requests for an expired id get the byte-identical unknown-session 404 for every token, so clients open a new session. Works in no-auth mode. SSE sessions end with their stream. mcp 1.26 keeps terminated transports in its session table, so the entry is dropped via one guarded `_server_instances.pop` (also on explicit owner DELETE).

#### Session binding hardening
- Every Streamable HTTP request without `mcp-session-id` (any method, any query) reserves a cap slot before the app runs (503 at the cap, no overshoot under concurrency) and any `mcp-session-id` in its response is bound and counted; a session whose creating response is not 2xx is terminated and released right away (retried by the sweeper on failure, also with TTL 0). Query `session_id` is only enforced on the SSE `/messages/` path. Requests naming several different session ids get the unknown-session 404.
- A 404 from the app no longer frees a binding or the mcp instance; only a confirmed terminate or an owner DELETE 2xx does. The Host used for the internal DELETE is only taken from requests answered other than 421/404 (default: first `LEXLINK_ALLOWED_HOSTS` entry). The SSE foreign-id 404 is byte-identical to mcp's (no content-type). Ended SSE streams are tombstoned (404 for every token). Failed terminates back off exponentially per session (sweep interval up to 15 min) with one warning line (no traceback, no session id). `mcp.server.streamable_http_manager`, `mcp.server.streamable_http` and `mcp.server.sse` loggers are raised so session ids stay out of logs.

#### Session binding
- New pure ASGI `SessionBindingMiddleware` (order Auth > Logging > RateLimit > SessionBinding > app): MCP sessions (Streamable HTTP `mcp-session-id`, SSE `session_id` from the `endpoint` event) are bound to the creating token. Another token gets the same 404 an unknown session gets and never reaches the app; owner DELETE / SSE close removes the binding. `LEXLINK_MAX_SESSIONS` (default 10000) caps bindings; at the cap new sessions get 503 rather than evicting (eviction would leave an unbound, usable session). No-auth mode shares one id, so binding is a no-op.

#### HTTP hardening follow-up
- Default logs no longer contain client-controlled strings: `tool_name` only for registered tools (else `<unknown>`), argument keys only if declared in the tool schema (others counted in `unknown_arg_keys`), `method` limited to known MCP methods. `create_app` passes tool names/schemas to `LoggingMiddleware`.
- `LEXLINK_LOG_BODIES` now drops oc/token/authorization-like keys recursively (dicts, lists, JSON inside `result` text).
- `uvicorn.run(..., proxy_headers=False)`; documented factory command uses `--no-proxy-headers` so `LEXLINK_TRUSTED_PROXIES` is the only X-Forwarded-For authority.
- `BearerAuthMiddleware` closes websocket scopes with 1008; only lifespan passes unchecked.
- `LEXLINK_ALLOWED_ORIGINS` without `LEXLINK_ALLOWED_HOSTS` raises at startup.
- Log retention runs at writer start; log files 0600, directory 0700; dropped log entries are counted and warned about at most once a minute.
- SSE transport logs a startup warning (per-request log status and concurrency cannot see results on the GET stream). Docs: DEPLOYMENT_GUIDE commands now include tokens, allowed hosts, Authorization and Host headers; OPERATIONS.md documents SSE limits, per-process oc override, http-only factory, unbound sessions, unlogged 401s, delayed 429s.

#### Security
- HTTP/SSE mode is now authenticated and fail-closed: `LEXLINK_AUTH_TOKENS="name:token,..."` (Bearer, constant-time compare, 401 + `WWW-Authenticate: Bearer`). Startup raises without tokens unless `LEXLINK_ALLOW_NO_AUTH=true` (PlayMCP no-auth registration only; loud warning). In HTTP mode the tool `oc` argument is ignored (`params.set_ignore_oc_override`); stdio is unchanged.
- New `http_security.py` (pure ASGI): per-token concurrency (`LEXLINK_MAX_CONCURRENCY`, default 8) and per-minute (`LEXLINK_RATE_LIMIT_PER_MIN`, default 60) limits with 429 + `Retry-After`; Host/Origin validation via `LEXLINK_ALLOWED_HOSTS`/`LEXLINK_ALLOWED_ORIGINS` (DNS-rebinding protection is never disabled).
- Traffic log is now privacy-preserving by default (argument key names only, no values/results/tokens; `LEXLINK_LOG_BODIES=true` opts in, OC redacted), written by a background thread, with `LEXLINK_LOG_RETENTION_DAYS` (default 30) retention. `X-Forwarded-For` is honoured only from `LEXLINK_TRUSTED_PROXIES`.

#### Changed
- Responses no longer cut content that was already fetched: `check_precedent_odds` (holding/summary excerpts, `key_factors`), `legal_resolver` (`article_text`, `citations`), `chain_full_research` (`representative_cases`), and `chain_law_system` (delegation tree entries and references) return everything by default. `compact_delegation_tree` has no entry cap unless `max_entries` is given. The one exception: `simplify_article` looks up at most 20 legal terms upstream (`extract_legal_terms` cap).
- `SLIM_RESPONSE=true` (also `1`, `yes`, `on`; case-insensitive) additionally keeps those compact caps (500 chars, top 10/3, 80 delegation entries), so PlayMCP output is unchanged. Fan-out caps and `display` limits are unaffected.
- `RawLoggingMiddleware` (BaseHTTPMiddleware that buffered whole responses, hung GET streams and dropped multi-value headers) replaced by pure ASGI `LoggingMiddleware` that forwards every message immediately. `log_mcp_call`/`log_raw` removed.
- Module-level `_server`/`_sse_app`/`app` removed; use `create_app(transport)` (single `create_server()` call; `uvicorn --factory lexlink.http_server:create_app`, single worker). `create_server(transport_security=None)` accepts FastMCP transport security settings.
- New Korean operations guide: `docs/OPERATIONS.md`.

#### Fixed
- `prec_service` / `detc_service` / `expc_service`: an upstream "일치하는 … 없습니다" answer (unknown id, or a case whose body the API does not provide, e.g. 국세법령정보시스템 precedents) now returns the new `NOT_FOUND` error instead of `status: ok`. Errors are never cached.
- `prec_service(sections="summary")` falls back to including 판례내용 (`sections: "summary_fallback"` plus a warning) when both 판시사항 and 판결요지 are empty.
- `prec_search` marks 국세법령정보시스템 items with `본문제공: "API 미제공"`; use `dat_src_nm="대법원"` to search only sources whose body is served.
- Section filtering (`sections="summary"`) no longer mutates the cached full response, which a later full call used to return stripped.
- `check_precedent_odds` skips cases without a body, moves on to the next candidate, and reports `unavailable_cases`.
- `legal_resolver` citations were always empty (coroutine run on FastMCP's already running event loop, error swallowed, and wrong citation keys read). It now runs the extraction in a worker thread, reads `target_law_name` / `type`, and reports failures in a `warnings` list (also carried by `chain_full_research`).
- `lawService.do` bodyless successes (blank body, `{}`, or only empty values) and "일치하는 법령이 없습니다" now return `NOT_FOUND` instead of `status: ok`. `article_amendment_diff` still tries the other MST when one version is missing.
- `elaw_service`, `admrul_search`, `admrul_service`, `lnkLs_search`, `lnkLsOrdJo_search`, `lnkDep_search`, `lsDelegated_service` now send `type`, so the cache key includes the response format.
- `check_precedent_odds` no longer falls back to the search row number when 판례일련번호 is missing.
- Generic `NOT_FOUND` hint no longer builds a nonexistent `<target>_search` tool name.
- `article_citation` verifies `mst` / `law_name` / article with one `lawService` call (`target=law`, `MST`, `JO` incl. branch) when an OC is available: a name mismatch returns `VALIDATION_ERROR` naming both laws, a missing article returns `ARTICLE_NOT_FOUND`, upstream `NOT_FOUND` passes through (all with `success: false`). Without an OC it skips verification and adds a `warnings` entry. The lsiSeq cache is keyed by `(mst, law_name)`, no longer by `mst` alone.
- Ranked searches (over-fetch of 100 rows) returned an empty page 2+. When `page * display <= 100` the first 100 rows are fetched, ranked, and sliced for the requested page (also `elaw_search`); beyond that ranking is skipped, `page`/`display` are forwarded unchanged and `ranking_applied: false` is set.
- Zero-result searches (`run_search`, `elaw_search`) and empty `legal_resolver` / `check_precedent_odds` / `chain_dispute_prep` results keep `status: ok` but add `warning: "no_results"`, `message` and Korean `hints` (shorten query, use the formal name, `search=2` where the tool has it).
- `extract_outcome` checks specific outcomes first (일부인용, 일부기각, 파기환송 ...) and requires disposition context for 기각/각하/인용/취소, so "일부인용" is no longer "인용" and "원심판결 인용" / "인용하지" / "인용된" are `불명`. `check_precedent_odds` adds `outcome_note` (heuristic, not a citable result).
- `ordin_search` `knd` docstring: official codes are 30001 조례, 30002 규칙, 30003 훈령, 30004 예규, 30006 기타, 30010 고시, 30011 의회규칙 (source: open.law.go.kr ordinListGuide); 1/2/3 are not valid.
- `lawService.do` "일치하는 … 없습니다" is `NOT_FOUND` only when the whole body is that message (short real bodies quoting the phrase pass); query-keyed linkage targets get a "연계 정보가 없거나 검색어를 확인하세요" hint. `id_note` is dropped with `raw_content` under `SLIM_RESPONSE`. `legal_resolver` reports `success: false` citation extractions in `warnings`.
- Search cache: `ResponseCache.get`/`put` now return/store shallow copies, and `enforce_display` no longer edits its input. `cgm_expc_search` / `special_decc_search` pages 2+ were empty and a larger `display` after a smaller one still returned the smaller page.
- Paging across the 100-row ranking window: row order is the ranked first 100 upstream rows, then upstream rows 101+ in upstream order. Pages inside the window are ranked, pages beyond it fetch the covering size-100 upstream page(s) (`ranking_applied: false`), and straddling pages combine the ranked tail with the head of upstream page 2 (`ranking_applied: "partial"`, at most 2 upstream calls). No duplicate or missing rows for display 1-100, JSON and XML, `run_search` and `elaw_search`, both over-fetch keys; `ranked_data` is present on every page (also elaw beyond the window).
- `page < 1` or `display < 1` raise a validation error (was silently page 1 / odd slices); `display > 100` still clamps. `ranked_data.page` is the requested page. A page past the last result adds the hint `no_more_results`.
- `legal_resolver`, `check_precedent_odds`, `chain_dispute_prep`, `chain_full_research`: when every sub-search failed they return the upstream error code (or `UPSTREAM_ERROR` for mixed codes) with hints instead of `ok` + `no_results`; when only some failed they return `ok` with `warnings` naming the source and code and never claim `no_results`.
- `article_citation` name check also accepts the body's `법령명약칭` (or, on mismatch only, one `law_search` for the official name's `법령약칭명`), ignores `「」`, parenthetical suffixes such as `(법률)` and whitespace; 법/시행령/시행규칙 mismatches are still rejected.
- `article_citation`: only `NOT_FOUND`, `ARTICLE_NOT_FOUND` and a name mismatch block (all with `success: false`); TIMEOUT, API_NOT_SUBSCRIBED, UPSTREAM_ERROR etc. continue the scrape with a `warnings` entry naming the code.
- `extract_outcome` is position-based (earliest genuine disposition). Negations and modals (`하지 아니`, `할 수 없`, `될 수 없`, `될 것`, `되어야`, `사유가 없`) no longer count, bare 파기 needs a disposition ending, `파기하고 … 환송` within 40 characters is 파기환송, `일부를 인용/기각` is 일부인용/일부기각, and 취소 only counts as a disposition (not 취소소송 / 취소를 구하는). The unused `OUTCOME_KEYWORDS` constant was removed.
- `ordin_search` `rr_cls_cd` docstring now says 제개정 종류, matching the API reference.

#### Changed (behaviour)
- Search responses: in `ranked_data`, each row's `id` (upstream row number 1, 2, 3, not a key) is renamed to `rank`. `raw_content` is unchanged and, when kept, a new `id_note` explains that its `id` is a row number. Use 판례일련번호, 법령ID, 법령일련번호(MST) etc. for service calls.

#### Docs
- `docs/ISSUES.md` lists `*_service` tools without a size-control option; their docstrings now warn that responses can be large.
- Docs refresh and restructure: README/README_kr slimmed to overview and quick start; `docs/API_REFERENCE.md` now starts with the tool list generated from the server (55 tools) and has derived-tool, response-size and known-limitation sections; `docs/DEPLOYMENT_GUIDE.md` merged into `docs/OPERATIONS.md`; new `docs/DEVELOPMENT.md` and `docs/README.md` index; `ROADMAP.md`, `STATUS.md`, `ISSUES.md` and the audit checklist moved to `docs/archive/`; AGENTS.md and `.env.example` corrected (9 prompts, `law_as_of`, `.env` is not read by the server, removed unused `LOG_LEVEL`).

#### Security
- The OC credential is removed from upstream response bodies (e.g. `판례상세링크`), error messages, and debug/request logs (`has_oc` flag only); the `httpx` logger is limited to WARNING. The client's generic error path logs a redacted message plus traceback frames only. Encoded forms (`%3FOC%3D`, `&#38;OC=`, `\x26OC=`, `<OC>..</OC>`) are removed; redaction is linear-time and leaves legal text alone (`OC: "Office of Command"`, `"law" means`).
- OC removal is now structural (hidden `name="OC"` form fields, `OC = '...'` / `"OC":"..."` assignments) regardless of the value; short literal values are replaced only when quote/`=`/`&`-delimited. Tool error messages and logs are redacted too (no `logger.exception`).

---

### v2.2.0 (2026-10-25)

#### Fixed (P0)
- `cgm_expc_search` / `cgm_expc_service`: upstream target names were inverted (`cgmExpcMoel` → `moelCgmExpc`); all 39 ministries returned empty results.
- Knowledge-base linkage tools (`lstrm_rlt_search`, `dlytrm_rlt_search`, `lstrm_rlt_jo_search`, `jo_rlt_lstrm_search`) called `lawSearch.do` instead of `lawService.do` and returned nothing. They now take `query`/`mst` and an optional `trm_rlt_cd`; `jo_rlt_lstrm_search` requires `jo`.
- `ordinLsCon_search` used a nonexistent upstream target; redesigned with three modes: `query` → lnkOrd, `law_id` → lnkLsOrd, `org` → lnkOrg.

#### Fixed (P1)
- `special_decc_search` ignored `display` and returned 100 rows (~59KB).
- `jo` arguments now accept `35`, `35의5`, `제35조의5`, and `003505` (normalized to 6 digits); `ARTICLE_NOT_FOUND` is returned when the article is missing.
- Upstream HTML/empty-body responses now become structured errors (`API_NOT_SUBSCRIBED`, `EMPTY_RESPONSE`, `UPSTREAM_HTML_ERROR`) instead of `status: ok`.
- Resource `lexlink://law/{name}` now URL-decodes the name and resolves aliases (e.g. 자통법).
- `serverInfo.version` now reports LexLink's version instead of the mcp library version.
- Cache key now includes the response format (a JSON body was being served to XML requests).
- Ministry rename 기획재정부 → 재정경제부 (old name kept as alias). 재정경제부 and 국세청 have a list API only.

#### Planned in this release (being merged)
- `law_amendment_summary` builds revision history from `eflaw_search` filtered by 법령ID (previously it listed current laws from `law_search`).
- `simplify_article`, `article_amendment_diff`, `chain_amendment_track` extract full article text (항/호/목) via the new `article_text.py` instead of the heading only.
- The current (현행) version is preferred over the scheduled (시행예정) version.
- Precedent tools fall back to body-text search (`search=2`).
- The stale `date_to="20261231"` default is replaced by the computed end of the current year.

#### Infrastructure
- New modules: `agency_codes.py`, `linkage.py`, `article_text.py`.
- `tests/` is now tracked (122+ offline tests).
- Audit document: `docs/AUDIT_CHECKLIST_2026-10-25.md`.

---

### v2.1.0 (2026-03-30)

#### Added
- **Intelligent Caching** (`cache.py`): Per-tool TTL caching with semantic query normalization. Search results cached 1hr, articles 24hr, AI search 30min. Inspired by [korean-law-mcp](https://github.com/chrisryugj/korean-law-mcp).
- **Law Name Resolution** (`resolver.py`): Auto-resolves Korean law abbreviations (자통법→자본시장과 금융투자업에 관한 법률). 52 seed aliases + dynamic learning from API responses. Inspired by [korean-law-mcp](https://github.com/chrisryugj/korean-law-mcp).
- **Phase 9: Chain Tools** (5 new tools): Multi-step research workflows in one call. Inspired by [korean-law-mcp](https://github.com/chrisryugj/korean-law-mcp).
  - chain_full_research: Complete legal research (statutes + precedent analysis + interpretations)
  - chain_amendment_track: Revision history + article-level diff
  - chain_dispute_prep: All case law sources across 4 databases
  - chain_law_system: Full law hierarchy (delegation tree + admin rules + ordinances)
  - cache_stats: Cache and resolver performance monitoring

#### Infrastructure
- New module: `src/lexlink/cache.py` (~183 lines)
- New module: `src/lexlink/resolver.py` (~225 lines)
- Caching integrated into `run_search` and `run_service` helpers
- Law name resolution integrated into `run_search`
- Total tools: 54 (was 49)

---

### v2.0.0 - 2026-03-30

#### Added
- **Phase 7: Extended Legal Information (18 new tools)**
  - 자치법규 (Local Ordinances): ordin_search, ordin_service, ordinLsCon_search
  - 조약 (Treaties): trty_search, trty_service
  - 법령정보 지식베이스 (Knowledge Base): 7 legal term search and linkage tools (lstrm_ai_search, dlytrm_search, lstrm_rlt_search, dlytrm_rlt_search, lstrm_rlt_jo_search, jo_rlt_lstrm_search, ls_rlt_search)
  - 위원회 결정문 (Committee Decisions): committee_search/service (12 committees)
  - 중앙부처 1차 해석 (Ministry Interpretations): cgm_expc_search/service (39 ministries)
  - 특별행정심판 (Special Appeals): special_decc_search/service (4 tribunals)

#### Changed
- **Phase 6: Code Refactoring** — extracted shared helpers to `_helpers.py`, reducing server.py by ~38%
  - TOOL_ANNOTATIONS, handle_tool_error, run_search, run_service helpers
  - All 26 existing tools refactored as thin wrappers
- **Issue #10 resolved**: Upgraded mcp dependency to >=1.26.0

#### Infrastructure
- New module: `src/lexlink/_helpers.py` (~211 lines)
- New parameter mappings: eft_yd, conc_yd, nat_cd, sborg, ordin_fd
- Total tools: 44 (was 26)

---

### v1.5.2 - 2026-03-02
**Fix: slim_response() redesign — safety guard + no field stripping**

- **Bug fix (empty responses):** `slim_response()` unconditionally removed `raw_content` even when `ranked_data` was missing (ranking chain failure), leaving empty responses `{status, request_id, upstream_type}` on PlayMCP
- **Bug fix (aiSearch oversized):** `list_keys` whitelist didn't include `법령조문`, so field filtering silently skipped for `aiSearch` — responses remained ~46KB
- **Redesign:** Removed all field filtering and truncation logic. `slim_response()` now only removes `raw_content` (redundant raw XML) when `ranked_data` exists as replacement
  - **Rationale:** Real API testing showed search tools already return slim identifier-only data (~5-13KB). The old field-filtering approach was stripping useful fields (사건종류명, 상세링크, etc.) from already-small responses
  - Service tools (`_service`) don't set `ranked_data`, so `raw_content` is correctly preserved (full text is the response)
- **aiSearch default display:** Changed from 20 → 7 to stay under 20KB (조문내용 ~600 chars/item × 7 = ~15KB)
- **Verified:** All search tools under 20KB; service tools preserve full text

### v1.5.1 - 2026-03-01
**Fix: Anti-Bot Bypass & Embedded Law IDs**

- **Anti-bot bypass:**
  - law.go.kr returns HTML pages with JavaScript redirects (`window.location.assign()`) instead of API data from cloud server IPs (GCP, AWS)
  - Added `_follow_antibot()` method in `client.py` that detects and follows JS redirects (up to 3 hops)
  - Added `_parse_antibot_url()` parser handling two known JS patterns:
    - Pattern A (concat): `x={t:'...', h:'...', o:'...'}; return x.t+x.h+x.o`
    - Pattern B (substr): `x={o:'...', c:N}; z=M; return o.substr(0,c)+o.substr(c+z)`
  - Enabled `follow_redirects=True` on httpx client (anti-bot token URLs return HTTP 302)
- **Embedded law IDs in SERVER_INSTRUCTIONS:**
  - MCP resources (`lexlink://laws/frequently-used`) are not surfaced to LLMs by PlayMCP or Smithery proxy clients
  - Embedded 20 verified 법령ID mappings directly in `SERVER_INSTRUCTIONS` so LLMs can skip `eflaw_search` for common laws regardless of client resource support
  - All 20 IDs verified against live law.go.kr API (2026-03-01)
- **Impact:** API calls work through anti-bot protection; common law lookups work on all MCP clients

### v1.5.0 - 2026-02-28
**Refactor: Remove Smithery Dependency**

- **Removed:** `smithery` package dependency and 8 transitive dependencies (art, rich, typer, etc.)
- **Removed:** `config.py` (`LexLinkConfig` schema), `smithery.yaml`
- **Simplified:** OC resolution from 3-tier (tool arg > session config > env) to 2-tier (tool arg > env var)
- **Simplified:** `create_server()` no longer takes `session_config` parameter
- **Simplified:** `http_server.py` no longer unwraps `SmitheryFastMCP` wrapper
- **Added:** `stdio_server.py` entry point replacing `smithery.cli.start:main`
- **Updated:** `_get_client()` reads from `LEXLINK_BASE_URL` and `LEXLINK_TIMEOUT` env vars
- **Scripts:** Removed `dev`, `start`, `playground`; added `stdio` for stdio transport
- **Impact:** Cleaner dependency tree, simpler codebase (~80 lines removed across 26 tools)

### v1.4.0 - 2026-02-28
**Feature: MCP Resources - Law ID Cache**

- **New MCP Resources:**
  - `lexlink://laws/frequently-used` (static) - Cached list of ~20 frequently-used Korean law names mapped to stable 법령ID codes
  - `lexlink://law/{name}` (template) - Look up a specific law's 법령ID by Korean name or abbreviation
- **Implementation:**
  - In-memory cache seeded with 20 verified law entries (IDs verified against live law.go.kr API)
  - Dynamic caching: `eflaw_search` and `law_search` auto-cache top 3 ranked results after each search
  - Both full names and abbreviations are matchable (e.g., "자본시장법" → 자본시장과 금융투자업에 관한 법률)
  - Template resource returns fallback message directing to `eflaw_search` or `law_search` when law is not cached
- **LLM Preference Test (100 runs):**
  - Both Gemini 2.5 Flash and Gemini 3 Flash Preview showed 100% resource adoption (0% search tool fallback)
  - Template resource preferred over static: 92% (2.5-flash) / 70% (3-flash-preview)
- **Other Changes:**
  - Fixed `__init__.py` version: `0.1.0` → `1.3.2`
  - Updated `SERVER_INSTRUCTIONS` with resources section and MST requirement for `article_citation`
- **Impact:**
  - Eliminates redundant `eflaw_search` calls for frequently-used laws
  - LLMs can look up 법령ID directly via resources, skipping the search step

### v1.3.2 - 2026-01-13
**Fix: Smithery Build npm Detection Error**

- **Issue:** Smithery build system incorrectly detected npm as package manager, failing with "npm error path /home/repo/package.json"
- **Root Cause:** Previous `smithery.yaml` only had `runtime: python` which is insufficient for Smithery's current build system
- **Solution:**
  - Rewrote `smithery.yaml` with proper `startCommand` configuration
  - Added `type: stdio` to declare stdio-based MCP server
  - Added `configSchema` for optional `oc` parameter in Smithery UI
  - Added `commandFunction` to run `uv run start` with `OC` env var
- **Files Changed:**
  - `smithery.yaml` - Complete rewrite with `startCommand` configuration
- **Reference:**
  - [perplexity-mcp smithery.yaml](https://github.com/jsonallen/perplexity-mcp/blob/main/smithery.yaml) - Working Python MCP example

### v1.3.1 - 2025-12-25
**Feature: PlayMCP Traffic Logging**

- **New Modules:**
  - `raw_logger.py` - Dashboard-compatible MCP traffic logger
  - `log_processor.py` - Log format converter utility
- **Implementation:**
  - `RawLoggingMiddleware` in HTTP server for request/response capture
  - JSONL format with merged request/response pairs
  - Daily log rotation at `logs/playmcp/YYYY-MM-DD.jsonl`
  - SSE streaming response parsing
- **Log Schema:**
  - `request_id`, `timestamp`, `duration_ms`
  - `method`, `tool`, `arguments`, `result`
  - `status_code`, `client_ip`, `headers`
- **Impact:**
  - Enables traffic analysis for PlayMCP deployments
  - Dashboard-compatible format for monitoring

### v1.3.0 - 2025-12-24
**Feature: Phase 5 - AI-Powered Search Tools**

- **New Tools:**
  - `aiSearch` - AI-powered semantic law search (Tool 25)
  - `aiRltLs_search` - AI-powered related laws search (Tool 26)
- **Implementation:**
  - Uses law.go.kr's intelligent search system (지능형 법령검색)
  - Semantic search for natural language queries
  - Returns full article text (조문내용) for comprehensive results
  - XML parsing with ranked_data for LLM consumption
- **LLM Guidance:**
  - Added ⭐ PREFERRED TOOL hints in tool descriptions
  - Added `tool-selection-guide` MCP prompt for tool selection guidance
  - Tools marked as preferred for vague/unclear queries
- **Impact:**
  - Tool count: 24 → 26 tools
  - MCP prompts: 5 → 6 prompts
  - Better handling of natural language legal queries

### v1.2.9 - 2025-12-09
**Fix: Case-insensitive item key matching for API inconsistency**

- **Issue:** law.go.kr API uses inconsistent XML tag casing
  - `prec` search → `<prec>` (lowercase)
  - `detc` search → `<Detc>` (capitalized)
  - `expc` search → `<Expc>` (capitalized)
- **Fix:** Made `extract_items_list`, `update_items_list`, and `slim_response` case-insensitive

### v1.2.8 - 2025-12-09
**Fix: Case-sensitive item key extraction for non-law searches**

- **Issue:** `extract_items_list()` used capitalized keys ('Prec', 'Detc', 'Expc', 'Decc') but XML parser outputs lowercase ('prec', 'detc', etc.)
- **Result:** `ranked_data` never set → empty responses for all non-law searches
- **Fix:** Changed all 8 calls to use lowercase keys

### v1.2.7 - 2025-12-09
**Refactor: Pattern-based essential field detection**

- **Issue:** Manual field definitions per data type required maintenance for each new API
- **Solution:** Regex pattern matching for automatic field detection
- **Patterns:** `*일련번호` (IDs), `*명한글/*명` (names), `*일자` (dates), etc.
- **Benefit:** Works automatically for any data type without manual definitions

### v1.2.6 - 2025-12-09
**Fix: Data-type-specific essential fields for slim response**

- **Issue:** `slim_response()` used law-specific field names for all data types
  - Precedent searches (`prec_search`) returned empty results
  - Fields like `판례일련번호`, `사건명` were filtered out because they didn't match law fields
- **Solution:**
  - Implemented `essential_fields_by_type` dictionary with correct fields per data type
  - Each API type (law, prec, detc, expc, decc, admrul, elaw) now has its own essential fields

### v1.2.5 - 2025-12-09
**Fix: Add 법령ID to essential fields for correct parameter usage**

- **Issue:** LLM was confusing `법령일련번호` (MST) with `법령ID` in slimmed responses
  - Example: Calling `eflaw_service(id="235555")` when 235555 is MST, not 법령ID
  - Correct usage should be `eflaw_service(mst=235555)` or `eflaw_service(id="001624")`
- **Solution:**
  - Added `법령ID` back to `essential_fields` in `slim_response()`
  - Now LLM can see both fields and use correct parameter
- **Essential fields:** 법령명한글, 법령일련번호, **법령ID**, 현행연혁코드, 시행일자
- **Note:** If ranking not working, ensure EC2 has latest code with relevance ranking

### v1.2.4 - 2025-12-09
**Fix: Slim response mode for PlayMCP size limits**

- **Issue:** v1.2.3's truncation approach was insufficient because `ranked_data` still contained full data (~25KB per 50 results)
- **Solution:**
  - Replaced `truncate_response()` with `slim_response()` function
  - When `SLIM_RESPONSE=true`: removes `raw_content` entirely and keeps only essential fields in `ranked_data`
  - Essential fields kept: 법령명한글, 법령일련번호, 현행연혁코드, 시행일자
  - Fields removed: 법령약칭명, 공포일자, 공포번호, 제개정구분명, 소관부처코드, 소관부처명, 법령구분명, 공동부령정보, 자법타법여부, 법령상세링크
- **Configuration:**
  - Smithery: No change needed (full response)
  - PlayMCP: Set `SLIM_RESPONSE=true` in systemd service
- **Impact:**
  - Response size reduced from ~50KB to ~3-5KB for 50 results
  - PlayMCP works reliably without size errors

### v1.2.3 - 2025-12-08
**Fix: Response truncation for PlayMCP size limits**

- **Issue:** PlayMCP has response size limits (~50KB), causing "Tool call returned too large content part" errors
- **Solution:**
  - Added `truncate_response()` helper function for optional response size limiting
  - Applied truncation to all 11 search tools (eflaw_search, law_search, elaw_search, admrul_search, lnkLs_search, lnkLsOrdJo_search, lnkDep_search, prec_search, detc_search, expc_search, decc_search)
  - Added `MAX_RESPONSE_SIZE` environment variable (only truncates when set)
- **Configuration:**
  - Smithery: No change needed (no size limit)
  - PlayMCP: Set `MAX_RESPONSE_SIZE=50000` in systemd service
- **Impact:**
  - Smithery keeps full functionality (unlimited responses)
  - PlayMCP avoids size errors with truncated responses + Korean message

### v1.2.2 - 2025-12-06
**Feature: HTTP/SSE Server for Kakao PlayMCP**

- **New Feature:**
  - Added HTTP/SSE server support for Kakao PlayMCP deployment
  - New `uv run serve` command to start HTTP server
  - OCHeaderMiddleware extracts OC from HTTP headers (Key/Token auth)
  - Supports both SSE (`/sse`) and Streamable HTTP (`/mcp`) transports
- **Breaking Changes:**
  - Renamed `LAW_OC` environment variable to `OC` (matches official law.go.kr API naming)
- **Configuration Changes:**
  - Removed `base_url` from Smithery UI config (kept as internal field only)
  - Updated default timeout from 15s to 60s
  - Timeout range extended to 5-120s
- **Documentation:**
  - Added Kakao PlayMCP deployment guide (`docs/DEPLOYMENT_GUIDE.md`)
  - Updated README with PlayMCP deployment section
  - Added `http_server.py` to project structure
- **Impact:**
  - LexLink can now be deployed to Kakao PlayMCP and similar HTTP-based platforms
  - Each PlayMCP user provides their own OC via HTTP header (uses their own API quota)

### v1.2.1 - 2025-11-30
**Fix: Improve LLM guidance for specific article queries**

- **Issue:** LLMs were fetching entire laws (1MB+ for 자본시장법) instead of using `jo` parameter for specific articles like "제174조"
- **Solution:**
  - Added **IMPORTANT** notices in `eflaw_service` and `law_service` docstrings about using `jo` parameter
  - Added **BEST TOOL** guidance in `eflaw_josub` and `law_josub` docstrings
  - Added practical examples: `jo="017400"` for 제174조, `jo="000300"` for 제3조
  - Warned about large response sizes (400+ articles, 1MB+ responses)
- **Impact:**
  - LLMs now correctly use `jo` parameter for specific article queries
  - LLMs prefer `law_josub`/`eflaw_josub` for article queries
  - Faster responses and cleaner output for specific article requests

### v1.2.0 - 2025-11-30
**Feature: Phase 4 - Article Citation Extraction**

- **New Tool:**
  - `article_citation` - Extract legal citations from any law article (Tool 24)
- **Implementation:**
  - HTML parsing approach for 100% accuracy (no LLM hallucination risk)
  - CSS class-based citation type detection (sfon1-4 classes)
  - MST ↔ lsiSeq ID mapping between XML API and HTML pages
  - Zero external API costs (no LLM calls required)
  - ~350ms average extraction time
- **Features:**
  - Distinguishes internal vs external citations
  - Extracts article, paragraph, and sub-item references
  - Consolidates duplicate citations with citation counts
  - Preserves raw citation text for context
- **MCP Prompts Added:**
  - `extract-law-citations` - Extract and explain citations from a law article
  - `analyze-citation-network` - Analyze legal citation network for a law
- **Test Coverage:**
  - Unit tests: Citation module 100% coverage
  - Integration tests: End-to-end extraction validated
  - LLM workflow tests: Gemini 2.0 Flash validated
- **Known Limitations:**
  - Range references (e.g., "제88조 내지 제93조") return first article only
  - External law names require separate search for MST lookup
- **Impact:**
  - Tool count: 23 → 24 tools
  - MCP prompts: 3 → 5 prompts
  - Enables citation network analysis workflows

### v1.1.0 - 2025-11-14
**Feature: Phase 3 - Case Law & Legal Research APIs**

- **Changes:**
  - Added 8 new tools for case law and legal research (15 → 23 tools)
  - `prec_search`, `prec_service` - Court precedents (판례)
  - `detc_search`, `detc_service` - Constitutional Court decisions (헌재결정례)
  - `expc_search`, `expc_service` - Legal interpretations (법령해석례)
  - `decc_search`, `decc_service` - Administrative appeal decisions (행정심판례)
- **Implementation:**
  - Added generic parser functions (`extract_items_list`, `update_items_list`) that work with any XML tag
  - Added 13 new Phase 3 parameters: `prnc_yd`, `dat_src_nm`, `ed_yd`, `reg_yd`, `expl_yd`, `dpa_yd`, `rsl_yd`, `curt`, `inq`, `rpl`, `itmno`, `cls`
  - All ranking and validation functions compatible with Phase 3 tools
  - Zero breaking changes to existing Phase 1 & 2 tools
- **Impact:**
  - Tool count increased by 53% (15 → 23 tools)
  - API coverage increased from ~10% to ~15%
  - Legal research categories expanded by 133% (3 → 7 categories)
  - All 23 tools validated and working in production

### v1.0.8 - 2025-11-13
**Fix: Complete parameter type consistency across all tools**

- **Issue:** v1.0.2 fixed 7 tools but missed 2 additional tools (`eflaw_josub`, `law_josub`), creating inconsistency where same parameters had different types across tools
- **Root Cause:**
  - `eflaw_josub` and `law_josub` still had `id: Optional[str]` and `mst: Optional[str]` instead of `Union[str, int]`
  - `lnkLsOrdJo_search` had `jo: Optional[int]` instead of `Union[str, int]`
  - Caused validation errors when LLMs passed integers to these specific tools
- **Solution:**
  - Fixed `eflaw_josub`: `id` and `mst` now accept `Union[str, int]`
  - Fixed `law_josub`: `id` and `mst` now accept `Union[str, int]`
  - Fixed `lnkLsOrdJo_search`: `jo` now accepts `Union[str, int]`
- **Verification:**
  - All 7 tools with `id` parameter now consistently `Optional[Union[str, int]]`
  - All 6 tools with `mst` parameter now consistently `Optional[Union[str, int]]`
  - All 5 tools with `jo` parameter now consistently `Optional[Union[str, int]]`
- **Impact:**
  - 100% parameter type consistency achieved
  - No validation errors regardless of which tool LLMs choose
  - Better developer experience - same parameters work identically everywhere

### v1.0.7 - 2025-11-10
**Fix: Improve search reliability and LLM guidance**

- **Issue:** LLMs often failed to find common laws like "민법" (Civil Code) because:
  1. Ranking fetch limit (50 results) was too small for large result sets (e.g., 77 results for "민법")
  2. LLMs defaulted to small `display` values (e.g., 5), missing exact matches
  3. `jo` parameter rejected integers, causing validation errors and retry loops
- **Root Cause:**
  - v1.0.5 ranking fetched only 50 results; "민법" was beyond position 50 alphabetically
  - Tool descriptions didn't guide LLMs to use larger display values
  - Parameter type strictness caused UX friction
- **Solution:**
  - Increased ranking fetch limit from 50 to **100 results** (API maximum)
  - Updated `jo` parameter to accept `Union[str, int]` with auto-conversion
  - Added guidance in tool descriptions: **"Recommend 50-100 for law searches (법령 검색) to ensure exact matches are found"**
- **Changes:**
  - All 4 search tools now fetch up to 100 results for ranking
  - All 4 tools with `jo` parameter (`eflaw_service`, `law_service`, `eflaw_josub`, `law_josub`) now accept integers
  - All 7 search tool descriptions updated with display recommendations
- **Impact:**
  - LLMs now find "민법" correctly even with small initial display values
  - No more validation errors when LLMs pass article numbers as integers
  - Better guidance leads to more efficient searches

### v1.0.6 - 2025-11-10
**Enhancement: Improve MCP server quality score (Smithery.ai optimization)**

- **Changes:**
  - Set OC configuration default value to "test" for easier onboarding
  - Added tool annotations to all 15 tools (readOnlyHint=True, destructiveHint=False, idempotentHint=True)
  - Enhanced parameter descriptions in docstrings for all tools
  - Implemented 3 MCP prompts for common use cases
- **Prompts Added:**
  - `search-korean-law`: Search for a Korean law by name and provide a summary
  - `get-law-article`: Retrieve and explain a specific article from a law
  - `search-admin-rules`: Search administrative rules by keyword
- **Impact:** Expected Smithery quality score improvement from 47/100 to ~73/100 (+26 points)
  - Tool annotations: +9pts
  - Parameter descriptions: +12pts
  - MCP prompts: +5pts

### v1.0.5 - 2025-11-10
**Fix: Improve ranking by fetching more results before ranking**

- **Issue:** v1.0.4 ranking was not working properly because it only ranked the limited results returned by the API (e.g., with `display=5`, only 5 alphabetically-ordered results were fetched). If "민법" wasn't in those first 5 results, ranking couldn't help.
- **Root Cause:** Ranking logic was applied AFTER API returned limited results, so relevant matches outside the initial page were never considered.
- **Solution:**
  - When ranking is enabled and `display < 50`, automatically fetch up to 50 results from API
  - Apply ranking to the larger result set (50 results)
  - Trim back to original requested `display` amount after ranking
  - Update `numOfRows` in response to reflect actual number of results returned
- **Implementation:**
  - Updated all 4 search tools: `eflaw_search`, `law_search`, `elaw_search`, `admrul_search`
  - Added `original_display` tracking and `ranking_enabled` flag
  - Fetch 50 results when ranking applies, then trim to requested amount
- **Examples:**
  - User requests `display=5` for query "민법"
  - System fetches 50 results (includes "민법" even if it's not in first 5 alphabetically)
  - Ranking places "민법" first
  - System returns top 5 ranked results (now "민법" appears first)
- **Impact:** Ranking now actually works - exact matches appear first regardless of alphabetical position in API results

### v1.0.4 - 2025-11-10
**Feature: Add relevance ranking to search results**

- **Issue:** law.go.kr API returns results in alphabetical order, causing irrelevant matches to appear first (e.g., searching "민법" returned "난민법" first instead of exact match "민법")
- **Solution:**
  - Added intelligent relevance ranking that prioritizes exact matches over alphabetical ordering
  - Ranking applies automatically to XML responses for keyword searches
  - Results are reordered: exact match → starts with query → contains query → other matches
- **Implementation:**
  - Added `ranking.py` module with `rank_search_results()`, `should_apply_ranking()`, and `detect_query_language()` functions
  - Added `parser.py` module for XML parsing and structured data extraction
  - Updated 4 major search tools: `eflaw_search`, `law_search`, `elaw_search`, `admrul_search`
  - Ranking preserves raw XML while adding `ranked_data` field for LLM consumption
  - Special handling for `elaw_search`: Detects query language (Korean vs English) and ranks by matching name field
- **Examples:**
  - Query "민법" now returns: "민법" (exact) → "민법 시행령" (starts with) → "난민법" (alphabetical)
  - Query "insurance" ranks: "Insurance Act" → "Insurance Business Act" → other matches
- **Impact:** Significantly improves search relevance, reducing LLM confusion and providing better user experience

### v1.0.3 - 2025-11-10
**Fix: Clarify article number format in tool descriptions**

- **Issue:** LLMs misinterpreted the 6-digit article number format (`jo` parameter), generating "000200" for Article 20 (제20조) instead of correct "002000", resulting in wrong article retrieval
- **Root Cause:** Tool descriptions used ambiguous example "000200" for "Article 2", leading LLMs to incorrectly pattern-match Article 20 → "000200"
- **Solution:**
  - Added comprehensive article number format documentation with multiple examples
  - Added `format_article_number()` helper function in `validation.py` for future use
  - Clarified that XXXXXX format = first 4 digits (article number, zero-padded) + last 2 digits (branch article suffix)
- **Changes:**
  - Updated 4 tools: `eflaw_service`, `law_service`, `eflaw_josub`, `law_josub`
  - Updated `lnkLsOrdJo_search` which uses separate 4+2 digit format
  - Added clear examples: "000200" (Art. 2), "002000" (Art. 20), "001502" (Art. 15-2)
- **Impact:** LLMs will now correctly format article numbers, preventing queries from returning wrong articles

### v1.0.2 - 2025-11-10
**Fix: Accept both string and integer for id/mst parameters**

- **Issue:** LLMs extract numeric values from XML responses as integers (e.g., `<법령일련번호>188376</법령일련번호>` → `mst=188376`), but tools expected strings, causing Pydantic validation errors
- **Solution:** Changed parameter types to accept both strings and integers with automatic conversion
- **Changes:**
  - Updated 7 tool signatures: `id: Optional[str]` → `id: Optional[Union[str, int]]`
  - Added automatic string conversion at start of each affected tool
  - Applied to: `eflaw_service`, `law_service`, `eflaw_josub`, `law_josub`, `elaw_service`, `admrul_service`, `lsDelegated_service`
- **Impact:** LLMs can now pass numeric IDs as integers without validation errors

### v1.0.1 - 2025-11-10
**Fix: Remove JSON format option from all tools**

- **Issue:** LLMs were selecting JSON format, but law.go.kr API does not support JSON despite documentation (returns HTML error pages with "미신청된 목록/본문" message)
- **Solution:** Removed JSON as an option from all 14 tool descriptions
- **Changes:**
  - Updated `type` parameter documentation to explicitly state "JSON not supported by API"
  - Added warning in module docstring about JSON format limitation
  - Tool defaults remain XML (working format)
- **Impact:** Prevents LLMs from requesting JSON format and receiving error pages

### v1.0.0 - 2025-11-10
**Initial Release**

- 15 MCP tools for Korean law information access
- 6 core law APIs (eflaw/law search and retrieval)
- 9 extended APIs (English laws, administrative rules, law-ordinance linkage)
- Session configuration via Context injection
- 100% semantic validation
- Production-ready for Smithery deployment

---

## 한국어 (Korean)

### 미배포 (Unreleased)

#### `prec_status`: 확인 필요 답에 이미 읽은 변경 선언 문장을 그대로 붙임(이슈 #160)
- 배경: #157 이후 statement는 확인 필요 답을 확정할 호출을 적지만, 약한 모델은 그 호출을 잘 하지 않는다. 답이 달린 판결 본문은 대개 스캔이 이미 읽었다(lead의 `source`, 데이터셋 간선 뒤의 스캔한 판결). 그런데 응답에는 `cited_as`·`generic_change` 조각만 있었다.
- 새 필드(추가만) `declaration_quote: {text, truncated, source_id, field, case_number_in_sentence, target_confirmed}`. 위치(규칙 하나: 그 판결을 가리키는 객체 옆): `possible_overruling_needs_review` 결과의 각 `leads[]` 항목, 그리고 깨끗하거나 덜 끝난 결과의 데이터셋 간선(`dataset_needs_check`, 또는 verified 간선의 `dataset_only`)은 그 `next_step[]` 항목이 이 호출에서 이미 읽은 판결의 `prec_service(id=…)`일 때 그 항목에 붙는다. lead의 인용은 `next_step`에 되풀이하지 않는다. 앞의 lead 3건과 보이는 3단계에만 붙는다. 다수의견 변경 선언 문장이 없거나, 단계에 id가 없거나 이 호출에서 읽지 않은 판결이면(#159의 중복 행 주의 포함), 그 id로 읽은 본문의 `사건번호`가 lead·단계의 사건번호와 키를 공유하지 않으면 붙지 않는다. 업스트림 호출은 늘지 않는다.
  - `text`: 판시사항·판결요지·판례내용의 문장 그대로(`<br/>` 제거, 공백만 정리; 참조판례는 쓰지 않음). `field`: 그 필드. `source_id`: 그 판결의 판례일련번호.
  - 문장: 공백 앞의 "다."(상태 규칙의 문장 나누기)에서 끝나고, 인용 괄호를 닫는 ")."(뒤 공백 유무, 마침표 앞의 」, "참조)」" 포함)와 "。"에서도 끝난다. 그래서 "…왔다(A 판결 등 참조). 이러한 견해는 폐기한다."는 여기서 두 문장이다. 제목(`【이유】`, `[1]` 같은 묶음 표시, `[대법관 X의 반대의견]` 같은 괄호 의견 제목)에서 새 문장이 시작한다.
  - 고르는 문장: 후보는 선언하는 변경·폐기 동사(#151 안전장치 형태와 soft 형태; 부정·전언이 아니고 바로 앞에 판결·견해·이를 같은 판례어가 있음)나 `generic_change`와 같은 일반 변경 선언이 있는 다수의견 문장이다. 이 판례를 지목하는 첫 문장, 없으면 lead 자신의 조각(unparsed·soft lead의 `cited_as`, 일반 lead의 `generic_change`)이 든 문장, 없으면 이 사건번호가 든 첫 문장, 없으면 첫 문장. 다수의견 판단은 상태 규칙의 `opinion_role`(반대·별개·보충·소수의견 제목 뒤는 `[다수의견]` 제목까지 소수의견)에, 이 필드에서만 그런 제목 없이 시작하는 구간("X는 다음과 같은/같이 반대·별개·보충·소수의견", "아래와 같은 … 의견", "… 의견을 밝힌다·개진한다·표시한다·낸다", 필드 첫머리나 제목·"6." 같은 번호 바로 뒤의 "반대의견은/는/:", "【대법관 … 의견】", "대법관 X(의) 의견:", 제목으로 쓴 "대법관 X의 의견")을 더한다. 이 구간은 정확히 `[다수의견]`인 괄호가 나올 때까지 소수의견이고, 반대의견 안의 "[다수의견의 문제점]"은 구간을 끝내지 않는다. 다수의견의 반박 문장("…다. 반대의견은 …하나 받아들일 수 없다")은 구간을 열지 않는다. `opinion_role`과 상태는 그대로다.
  - 길이: 600자까지. 더 긴 문장은 동사를 중심으로 자르고(`…`로 표시) `truncated`가 참이다. 잘리면 무엇이 남았든 `target_confirmed`는 거짓이다.
  - `target_confirmed`(구현 전에 고정한 규칙, 이슈 #160 댓글, 검토로 좁힘): 다음을 모두 만족할 때만 참이다. (a) 인용한 문장에 이 판례의 키와 정확히 같은 사건번호 토큰이 있다(상태 규칙의 `CASE_RE`·`parse_case_numbers`; 2010다1 ≠ 2010다12; 두·네 자리 연도 정규화; 결합사건은 둘째 번호도 포함; 키는 입력한 사건, 결합 번호, 색인 행의 번호). (b) 그 뒤의 동사가 문장 끝 선언형이다: 변경/폐기 + 한다·하기로 한다·하는 바이다·하기로 하는 바이다·키로 한다·함이 상당(타당)하다·되어야 한다, 그 뒤는 문장 끝뿐. 동사 뒤의 부정·조건·의문("…하여야 하는지 여부(소극)", "…할 것은 아니다", "…보기 어렵다", "…하여야 한다면", "…되어야 하나,", "…함에도")은 거짓이다. (c) 번호 둘레의 문장이 작은 문법에 맞는다. 번호 묶음(인용 채움말로만 이어진 번호들) 앞: 문장 첫머리 접속어(그러므로, 따라서, 그렇다면, 이와 달리, 결국, 이에, 그리고, 쉼표 가능) 하나, 종전의·기존의·위, 인용 머리(대법원·대판·당원·헌법재판소, 날짜, 자, 선고)만. 묶음 안 번호 사이: 인용 꼬리(판결·결정, 전원합의체, 공보 괄호)와 구분자(",", ";", 및, 과·와, 또는, 내지, 등). 마지막 번호 뒤: 인용 꼬리, 목록 맺음말 하나("등", "등의 판례", "을 비롯한 같은 취지의 판결들", "등(과) 같은 취지의 판결들", "및 이와(그와) 같은 취지의 판결들", "과 그 밖에 이 판결의 견해와 다른 판결들"), 조사 은·는·을·를·도(필수), 그 뒤 "본(이) 판결로서", 모두, 범위 문구 "이(본) 판결의 견해에 배치(저촉)되는 범위 (내·안)에서", 이를, 모두. 그 밖의 말은 모두 거짓이다: 번호 앞의 조건·다른 화자·다른 판결("학설에 따르면", "위 견해에 의하면", "만일 그렇게 본다면", "참가인은", "헌법재판소는", "2015다3 판결이 2010다1 판결을 변경한다", "2015다3 판결에서 대법원은 …"), 번호와 동사 사이의 부정·유지·근거·기준·예외("…과 배치되는", "…에 저촉되는", "…의 견해와 다른", "…과 달리 판단한", "…을 제외한", "…취지를 좇아", "…을 따른", "…은 그대로 두고", "…전원합의체 판결로", "…판결과 같은 취지의"). 설명으로 시작하는 실제 선언도 거짓이 된다("이와 달리 판단한 대법원 A 판결은 …", "위 견해와 저촉되는 A 판결 등은 …", "이에 저촉되는 A 판결은 폐기하기로 한다"). (d) 문장은 필드 첫머리, "다.", "。", 【…】 제목, `[다수의견]` 뒤에서 시작해야 한다. 인용의 ")."·"참조)」"나 "[n]" 표시에서 끊긴 문장은 더 긴 문장의 끝일 수 있어 지목하지 않는다. 토큰 앞 다른 화자(원심, 상고이유, 논지, 반대·별개·보충·소수의견, 당사자) 금지 목록도 그대로 둔다. (e) 토큰과 동사가 위의 다수의견 구간에 있다. 번호가 이웃 문장·참조판례에만 있거나 "등"으로만 함축될 때, `truncated`가 참일 때도 거짓이다. 규칙으로 정할 수 없으면 거짓이다.
- 규칙 개정 5(적대적 검토 탐침, 사용한 문항과 무관):
  - 부드러운 끝맺음 "…함이 상당(타당)하다"·"…되어야 한다"는 확인하지 않는다. 그런 문장은 `case_number_in_sentence`만 준다. 전언 내용이 두 문장에 걸칠 수 있어서다("상고이유의 요지는 다음과 같다. A 판결은 폐기되어야 한다."). 확인하는 끝맺음은 변경/폐기 + 한다·합니다·하기로 한다·하는 바이다·하기로 하는 바이다·키로 한다다.
  - `case_number_in_sentence`는 보여 준 부분이 아니라 문장 전체에서 읽는다(토큰 경계는 그대로). 잘려서 번호가 빠진 인용도 `case_number_in_sentence: true, target_confirmed: false`이므로, 문장 전체에 번호가 없을 때만 "적혀 있지 않습니다"라고 한다.
  - 이 필드의 소수의견 시작 표지를 더한다: 대법원장 직함, 1~4자 이름을 , ㆍ 과 와 및 으로 이은 "대법관 X의 반대의견"(`opinion_role`은 2~4자), "…의견을 (다음과 같이) 밝힌다·개진한다·표시한다·낸다", "…의 의견은 다음과 같다". "대법관 X의 의견이 있다"(언급일 뿐 제목이 아님)는 구간을 열지 않는다.
  - 번호는 있으나 확인 안 된 경우의 중립 문구(아래), "X 판결 등" 대신 "X 판결(인용한 판결 N건 중)".
  - 인용 꼬리의 공보 괄호는 참조 표시여야 한다: "(공2010상, 123)", "(집 12 ①)"는 되고 "(공 원심 유지)"는 안 된다.
  - "[n]" 표시 바로 뒤의 선언(판결요지·판시사항처럼)은 더 긴 문장의 끝일 수 있어 확인하지 않는다. `case_number_in_sentence`는 줄 수 있다.
- 규칙 개정 4(DESIGN (89), 사용한 문항과 무관한 설계 요청): `names_this_case` 하나를 두 필드로 나눈다. "엄격한 규칙으로 확인하지 못함"이 "이 선언은 이 판례를 지목하지 않음"으로 읽히지 않게 하려는 것이다. `case_number_in_sentence`: 인용한 글에 이 판례의 키와 정확히 같은 사건번호 토큰이 통째로 있다(같은 키 함수: 토큰 단위, 연도 정규화, 결합 번호의 모든 키). 글에 대한 사실일 뿐이라 부정·근거·유지·반대의견 문장에서도 참일 수 있다. `target_confirmed`: 아래의 엄격한 규칙(예전 `names_this_case`와 같음). `case_number_in_sentence`가 거짓이면 늘 거짓이다. 출력에 `names_this_case`는 없다. 실제 선언은 대개 `case_number_in_sentence: true, target_confirmed: false`다(실제로 확인한 명시적 변경 5건 모두; 옛 견해를 설명하는 말로 시작한다). 사전 점검의 네 갈래는 대상마다 필드로 가린다: (ㄱ) `target_confirmed: true`인 인용, (ㄴ) `case_number_in_sentence: true, target_confirmed: false`인 인용, (ㄹ) `case_number_in_sentence: false`인 인용, (ㄷ) `declaration_quote` 없음.
- statement: 인용이 붙으면 한 문장을 더한다. lead는 " 변경 여부는 확인 필요입니다." 앞에, 데이터셋 안내는 "원문을 확인하세요(확인 필요)." 뒤에(`next_step[].declaration_quote`). 가장 강한 인용(확인됨 > 번호 있음 > 번호 없음, 같은 갈래면 처음 것)을 말하고, 그 판결을 적으며 인용한 판결이 N(>1)건이면 "X 판결(인용한 판결 N건 중)"으로 적어, 그 인용의 필드와 같은 말을 한다:
  - `target_confirmed: true`: `이번 조회에서 읽은 X 판결에 이 사건번호를 변경·폐기 대상으로 적은 문장(leads[].declaration_quote)이 있으나, 이 문장만으로 변경을 확정하지 않습니다(확인 필요).`
  - `case_number_in_sentence: true`, 확인 안 됨(중립 문구, 규칙 개정 5): `이번 조회에서 읽은 X 판결에 이 사건번호와 '변경·폐기' 낱말이 함께 나오는 문장(…)이 있습니다. 부정·조건·근거 인용일 수도 있어 이 판례를 변경한다는 뜻인지는 판단하지 않았습니다(확인 필요).`
  - 번호 없음(일반 변경 선언 등): `이번 조회에서 읽은 X 판결의 변경·폐기 문장(…)에는 이 사건번호가 적혀 있지 않습니다(확인 필요).`
  어느 문장도 확인 필요를 유지하며 확정으로 읽히지 않는다. 이 응답들은 모두 확인 필요 경로다(`possible_overruling_needs_review` lead, `dataset_needs_check`·`dataset_only`의 데이터셋 안내). 바이트 동일 경로(`overruled_found`, 깨끗한 `no_overruling_found_in_searched_set`, `generic_change_cited_as_support`)에는 인용도 문장도 없다.
- `overruled_found`가 아닌 상태에서 `target_confirmed: true`가 나오는 형태(상태 규칙이 받지 않은 것; 이 필드가 사실상 받는 범위를 넓히므로 상태는 이 필드로 바뀌지 않는다): (1) soft lead("A 판결은 변경함이 상당하다"), (2) 라이브 근거 없이 데이터셋 간선만 있고 읽은 판결이 이 판례를 지목하는 경우(예: 라이브 스캔이 찾지 않는 결합 번호, "94므1713, 1720" 입력, 판결은 94므1720을 적음), (3) 문장이 문법에 맞는 `unparsed_change_declaration` lead. #151 형태 자체("…판결 및 … 판결 등과 … 취지의 … 판결 등은 … 모두 폐기하는 바이다", 62다836)는 다른 판결의 판시 설명이 끼어 있어 그 문장의 모든 번호가 거짓이다.
- 바뀌지 않음: `status`/`overruling_status`, 등급, 증거 규칙, 차단 목록, 기존 필드 값. `overruled_found`(그 leads 포함)와 깨끗한 `no_overruling_found_in_searched_set` 응답은 바이트 단위로 같고, `cited_without_change_marker`의 `generic_change`·`generic_change_cited_as_support` 항목도 같다(인용을 붙이지 않음). 도구 설명, 매개변수, 정책은 그대로다. `prec_service(check_overruled)`는 `leads`를 옮기므로 lead의 인용도 담고, `citation_verdicts`는 statement(더한 문장이 있으면 포함)만 담고 인용 필드는 없다.

#### 판례 변경 그래프: 간선의 판례일련번호로 다음 호출을 적음(이슈 #159)
- 배경: 판례 변경 그래프 v0.2의 모든 간선에는 변경한 판결의 판례일련번호 `overruling.prec_seq`가 있지만 로더가 이를 버렸다. 그래서 #157의 데이터셋 간선 안내는 같은 응답의 행에 그 사건번호·선고일이 우연히 있을 때만 `prec_service(id=…)`를 적을 수 있었고, 아니면 `prec_search(nb=…)` 뒤 `prec_service`로 넘어가 에이전트가 한 번 더 호출해야 했다(결합사건 번호는 놓칠 수도 있다). legal-db가 2026-12-29에 이런 id 48건을 `prec_service(id=…)`로 실제 조회해 보니 모두 간선의 사건번호와 같은 판결이었다.
- 이제: 로더가 `overruling.prec_seq`를 0으로 시작하지 않는 1~12자리 숫자(문자열 또는 정수)일 때 보관하고, `dataset_check.edges[].overruling`에 `prec_seq` 키가 붙는다(추가만; 쓸 수 있는 값이 없으면 키 없음). 다음 호출 안내(`next_step`, `dataset_check.statement`·`dataset_note` 문장)는 응답의 행으로 판결 id가 하나로 정해지지 않으면 `prec_search(nb=…)`로 넘어가기 전에 이 값을 id로 쓴다. 응답의 행으로 정해진 id가 우선이고, #157 규칙(같은 사건번호의 행을 선고일로 걸러 id가 정확히 하나 남을 때만)은 그대로다. 간선 id가 라이브 스캔이 이미 전부 읽은 행이면 응답의 행으로 정한 id와 같이 본문을 연다. `prec_seq`가 없거나 비었거나 숫자가 아니면 예전처럼 `prec_search`다. 응답이 그 id를 다른 사건번호의 행으로만 갖고 있어도(id와 간선이 어긋남; 열쇠는 사건번호) `prec_search`다.
- 주의(legal-db): 원천 자료에 같은 판결이 중복 행으로 있는 경우가 있고 간선은 그중 하나를 적는다. 열쇠는 여전히 사건번호이며 `prec_seq`는 호출을 적는 데만 쓴다.
- 바뀌지 않음: `status`/`overruling_status`, 등급, 증거 규칙, 차단 목록, 다른 필드 값. 업스트림 호출은 늘지 않는다. 도구 설명, 매개변수, 정책은 그대로다.

#### `law_service`/`eflaw_service`: 응답이 45,000자 안에 듦, 큰 법령의 `sections="full"`은 첫 쪽(이슈 #161, 결정 A 2026-12-31)
- 이유: 벤치마크 실행 기록에서 클라이언트가 읽지 못한 도구 결과가 나왔다. 쪽 인자 없는 `sections="full"`이 52K~874K자(238회, 예: `eflaw_service(mst=230855, ef_yd=20210406, sections="full")` 874,025자)였고, `max_chars=24000` 쪽도 49K~55K자였다(12회). `max_chars`는 조문 글자만 세는데 쪽은 `raw_content`(조문단위마다 메타데이터 키가 붙은 업스트림 JSON 문자열)와 다른 필드를 함께 싣기 때문이다.
- 쪽(`offset`/`max_chars`, 결함): 보내는 응답 전체(pretty JSON, `statement` 포함)가 45,000자(`LEXLINK_SEARCH_HARD_MAX_CHARS`, #106과 같은 상한) - 1,000자(`size_note` 자리) 이내가 되도록 쪽을 앞에서 끝낸다(조문단위 통째, 최소 1개). `raw_content`는 빼지 않고 센다: 쪽 본문이 `raw_content`에만 있기 때문이다(#102 조문 응답과 달리 같은 내용을 담은 구조화 필드가 없다). 필드 이름·`next_offset`의 뜻은 같고, 보내는 크기가 44,000자 이하이던 쪽은 경계가 같다. 실측(2026-12-31): eflaw mst=238603 `offset=0, max_chars=24000` 57,966 -> 44,050자(89 -> 70조문단위), law mst=230623 53,119 -> 43,563자.
- 쪽 인자 없는 `sections="full"`(결정 A): `jo` 없이 응답이 45,000자를 넘으면 `offset=0`·기본 쪽 크기로 부른 것과 같은 첫 쪽에 `size_note`(이어 받기 `offset`, 전체는 `max_chars=0`)를 붙여 준다. #155 별표 안내는 그대로다. 실측: eflaw mst=230855 874,025 -> 43,777자, law mst=230623 647,021 -> 43,733자. 45,000자 이하인 법령은 바이트까지 같다(대한민국국기법 실측 확인).
- 재는 크기는 보내는 응답(`statement`와 전체 응답의 `size_note` 포함)이다. `sections` 생략도 전체를 주는 경우(조문 글자 20,000자 이하)에 45,000자를 넘으면 같은 방식으로 첫 쪽을 준다. 실측: 근로기준법 시행규칙(조문 6,031자, 별표 큼) 219,592 -> 15,796자. 조문은 한 쪽에 다 들고 부칙·별표 때문에만 넘으면 `next_offset`이 없고, `statement`는 `offset=0` 호출과 같은 `조문 본문 전체(N자, 한 쪽)`이며, `size_note`가 조문 외 부분을 뺐다고 알린다. XML/HTML 응답은 상한을 적용하지 않는다(쪽 나누기가 JSON 전용).
- 전체를 한 번에: 새 인자 없이 `max_chars=0`(또는 `"0"`, 법령 도구만; 기본은 상한 적용). 종전 `sections="full"`과 같은 응답이다. `offset`이나 `sections="brief"`와 함께 주면 `VALIDATION_ERROR`.
- 문구: 쪽의 `truncated_note` 끝 문장과 생략된 부칙·별표 안내가 `offset/max_chars 없이 sections="full"` 대신 전체 크기와 경고를 붙인 `sections="full", max_chars=0`(`전체(N자, 클라이언트 한도를 넘을 수 있음)`)을 가리킨다. 서버 안내문도 한 구절로 같은 내용을 적는다. 도구 설명은 30바이트 줄었다(tools/list 244,155 -> 244,125바이트).
- 후속(미해결): 큰 법령의 부칙·개정문·제개정이유는 클라이언트 한도 안에서 받을 길이 없다(별표만 `annex_as_of`).
- 그대로: 도구 이름, 상태값, `_meta["lexlink/policy"]`, `jo` 응답, 목차 보기, 판례 도구. `elaw_service`는 크기 인자가 없어 바뀌지 않았다.

#### 사건번호 검색은 앞부분 일치: `prec_status`는 더 읽고, `prec_search`는 정확히 일치하는 행을 표시(이슈 #153)
- 배경: law.go.kr의 `nb` 검색은 사건번호를 앞부분 일치로 찾는다. 2026-12-29 측정: `nb=83누38`은 8건 중 83누38이 8번째, `nb=85누5`는 62건 중 85누5가 맨 끝(62번째)이었다. `prec_status`는 대상을 찾을 때 20건 한 쪽만 읽어서, 85누5, 85누1(67건 중 64번째), 88누11(38건 중 38번째), 86누3(54건 중 34번째)에 색인에 있는 사건인데도 `case_not_found`("법제처 판례 목록에서 이 사건번호를 찾지 못했습니다")로 답했다. `prec_search(nb=…)`는 업스트림 순서 그대로 돌려주고 어느 행이 찾는 사건인지 표시하지 않았다.
- `prec_status`: 첫 쪽(`display=20`, 예전과 같은 요청)에 정확히 일치하는 행이 없고 목록이 더 있으면, 선고일 오름차순(`sort=dasc`)으로 100건씩 최대 2쪽을 더 읽는다. 짧은 번호는 그 번호로 시작하는 긴 번호보다 먼저 선고되는 일이 많다(85누5 1번째, 85누1 2번째, 88누11 1번째). 추가 호출 2회는 두 연도 표기(94므1713 / 1994므1713)가 나눠 쓰고, 문서에 적힌 최대 약 18회(대상 확인 4 + 인용 목록 4 + 본문 10) 안에 든다. `prec_service(check_overruled)`의 시간 제한도 그대로 적용된다. 실측: 85누5, 85누1, 88누11, 86누3이 호출 1회를 더 써서 대상을 찾고 실제 스캔 결과를 낸다.
- 그래도 찾지 못했고 목록 일부를 읽지 못했으면 상태값은 `case_not_found` 그대로지만, 색인에 없다고 하지 않고 확인한 범위와 이어 볼 곳을 적는다: `92누1: 사건번호 검색(nb=92누1, 앞부분 일치) 목록 374건 중 220건을 확인했지만 정확히 일치하는 사건번호가 없습니다(일부만 확인). 읽지 않은 행에 있을 수 있어 이 사건이 목록에 없다고 단정하지 않습니다. 이어서 보려면 prec_search(nb="92누1", display=100, sort="dasc", page=3)부터 읽고 판례일련번호를 찾으면 prec_status(id=…)로 다시 조회하세요(결합사건의 뒤 번호이면 첫 번호로 다시 조회).` 첫 caveat도 같은 내용이고, `target.lookup_complete: false`가 붙으며, `next_step`(#157)에 그 `prec_search` 호출과 `then: prec_status(id=<판례일련번호>)`가 들어간다. 목록 건수로는 행이 더 있는데 넓힌 쪽이 짧거나 비어 오면 목록 끝으로 보지 않는다(`rows_checked`는 실제로 읽은 서로 다른 행 수, 빈 쪽은 statement에 적음). 판례일련번호가 없는 행은 사건번호·선고일자·법원명으로 쪽 사이 중복을 한 번만 센다.
- 새 필드(추가만) `searched_scope.target_lookup` {forms [{nb, rows_total, rows_checked, complete, next_page, empty_page?}], calls, widened, complete, found_with·multiple_courts(넓힌 쪽에서 찾았을 때)}: 첫 쪽으로 대상이 정해지지 않았을 때만 있다. 넓힌 쪽에서는 같은 번호를 여러 법원이 쓰면 대법원 행을 고르고, 첫 쪽에서는 예전처럼 첫 정확 행이 대상이다. 대상 확인은 계속 사건번호를 그대로 읽는다(국세 사본 "대법원-85-누-5"는 본문이 제공되지 않는 경우가 많아 대상으로 삼지 않음). `prec_search`는 번호로 표시하므로 그 표기와 하급심 행도 정확 일치로 센다.
- `nb`를 준 `prec_search`(`nb`로 라우팅된 query 포함): 정확히 일치하는 행에 `exact_case_number_match: true`를 붙여 맨 앞으로 옮긴다(다른 행에는 키 없음, 순서 유지). `rank`(업스트림 행 번호)는 모든 행에 그대로 있고 `upstream_rank`는 `rank`가 없는 행에만 붙는다. 응답 필드: `exact_case_number_rows`(이 쪽 정확 행의 업스트림 위치, 없으면 `[]`), 행을 옮겼으면 `exact_case_number_moved: true`. 문자열이 아니라 사건번호로 비교한다: 두 자리·네 자리 연도(85누5 = 1985누5), 결합 사건번호의 어느 번호든("2010다1, 2010다2"는 nb=2010다2와 일치), 띄어쓰기, 국세 표기 "대법원-85-누-5". 이 쪽에 정확한 행이 없고 목록이 더 있으면 경고 `nb_exact_not_on_page` 하나가(그 쪽의 `nb_prefix_match` "없습니다" 경고를 대신함) 전체 건수, 이 쪽의 범위, 다음 쪽을 안내한다. `display=100`은 100 미만일 때만 권하고, 2쪽 이후에는 앞 쪽에 있었을 수도 있다고 적는다. 크기 한도(#106)는 그대로다: main에서 들어가던 쪽은 그대로 들어간다(실측: nb=92누1, display=100이 같은 99행). 행을 옮긴 쪽이 하드 한도로 잘리면 `next: null`과 `refetch`를 받으며, 이는 `exact_case_number_moved`로 정한다(중복 묶기만으로는 `next`가 그대로).
- `citation_verdicts`도 인용된 사건번호를 같은 방식으로 찾는다(첫 요청과 캐시 키는 그대로, 넓힌 쪽은 호출의 시간 예산과 429 중단을 따름). 첫 20건 밖의 사건(예: "대법원 1985. 3. 12. 선고 85누5 판결")을 이제 `not_found`가 아니라 찾는다. 목록을 일부만 읽고 못 찾으면 `not_found`가 아니라 `unverifiable`, 사유 코드 `case_lookup_incomplete`(`unverifiable.reason: unsupported`: 더 맞는 기존 사유가 없고 다시 호출해도 같은 결과라 재시도 대상 사유가 아님. 범위는 `unverifiable.message`, `checks.index.complete: false`)다. 넓힌 쪽에서는 행에서 읽은 법원(법원명, 없으면 대시 앞부분)으로 대법원 행을 고르므로, 법원명이 빈 하급심 대시 행을 대법원으로 보지 않는다. 두 자리 연도 대시 표기 행("대법원-85-누-565", nb=85누5 목록의 국세 사본)도 이제 사건번호로 읽는다. main에서는 이 행 때문에 그런 인용이 `unverifiable`/`upstream_error`("사건번호 형식을 해석하지 못했습니다")였다. 그래서 그런 사본이 목록에 있으면 첫 쪽에서도 `checks.index.same_case_rows`가 늘 수 있다(실측: 85누565가 1에서 2로, 판정은 `verified` 그대로).
- 바뀌지 않음: 정확한 행이 첫 쪽에 있으면(83누38, 2000다72572) `prec_status`와 `citation_verdicts`는 같은 호출 1회로 같은 결과를 낸다. `prec_search`는 예전처럼 정확한 한 행만 남기고(`nb_prefix_match`) 행 필드 하나와 응답 필드만 더한다. 상태값, 판정값, 도구 이름, 매개변수는 그대로다. `prec_status` 정책 notes는 `사건번호 확인 1~4`(예전 1~2)이고, `prec_status`·`prec_search` 설명에 짧은 줄이 하나씩 늘었다(tools/list는 설명 시험의 도구당 3,300바이트 상한 안: 74개 도구 244,155바이트). `citation_verdicts` 정책 notes는 판례 1~6회(#153 산정, 예전 1~4)이고 `prec_status` notes의 호출 수 변경 이력 문구는 뺐다. `detc_search`는 그대로다.

#### `prec_status`: 확인 필요 답에 확정할 호출을 적음(이슈 #157)
- 배경: `prec_status`는 확인이 필요한 데이터셋 간선("…데이터셋이 변경 판결로 추정한 것: X … 원문을 확인하세요")과 읽지 못한 변경 선언(#151)에 확인 필요라고만 하고, 다음에 무엇을 읽을지는 적지 않았다. 응답에는 이미 그 문제를 정할 판결이 들어 있었다. 일부 에이전트는 그 판결을 열지 않고 확인 필요에서 멈췄다.
- 이제: 이 statement 끝에 호출을 적은 한 문장이 붙는다. 예: `확정하려면 prec_service(id="213805", sections="full", max_chars=20000)로 75다634 판결을 열어 이 판례를 변경·폐기 대상으로 적었는지 확인하세요. 본문이 길면 응답의 next_offset을 offset으로 넘겨 다음 쪽을 읽으세요.` 대상은 `dataset_check.statement`(needs_check 간선, `dataset_needs_check`일 때만), 깨끗하거나 덜 끝난 statement에 붙는 `dataset_note` 문장(`dataset_needs_check`, 그리고 `dataset_only`는 검증된 간선), `possible_overruling_needs_review`의 lead(`unparsed_change_declaration` lead, 다른 lead는 출처 id가 있을 때만)다. 라이브 검사가 이미 변경을 찾았거나(`live_only`) 충돌 간선이 있으면(`conflict_in_dataset`) 호출을 적지 않는다. 호출은 최대 3건까지 적고, 적지 않은 확인(이미 적은 판결의 다른 종류 안내 포함)은 개수와 있는 곳(`leads` 또는 `dataset_check.edges`)을 적는다.
- 무엇을 확인할지는 안내 종류마다 다르다. 변경 선언·데이터셋 간선은 그 판결이 이 판례를 변경·폐기 대상으로 적었는지, 일반 lead는 사건을 지목하지 않은 그 선언이 이 판례에 미치는지(`그 일반 변경 선언이 이 판례에 미치는지(이 판례와 같은 견해인지) 확인하세요`), soft lead(이 사건을 적고 "변경함이 상당하다" 같은 문구를 쓴 문장)는 그 문장이 다수의견의 변경 선언인지(`그 문장(변경함이 상당하다 등)이 다수의견에서 이 판례를 변경하는 선언인지 확인하세요`), 수동 판단 간선은 그 근거가 변경 취지인지(`수동 판단 근거(manual.basis_quote)가 이 판례를 변경한 취지인지 확인하세요`)를 묻는다. 수동 판단 간선의 `manual.basis_span`이 참조판례 목록(`referenced_precedents_raw`)에 있으면 summary를 열고, 본문에 있으면 그 시작보다 조금 앞을 `offset`으로 주며 "이 쪽에 basis_quote가 없으면 offset 없이 처음부터 읽으세요"를 붙인다. 같은 판결의 다른 종류 안내는 호출을 따로 두어, offset 쪽이 그 판결의 유일한 호출이 되지 않게 한다.
- 어떤 호출인가: 응답에 이미 있는 id면 `prec_service(id=…)`다. lead는 자기 `source.id`, 데이터셋 간선은 사건번호가 같은 같은 응답의 행을 선고일로 거른 뒤(날짜 없는 행이나 날짜 없는 간선은 통과) id가 정확히 하나 남을 때만 쓴다. 아니면 `prec_search(nb="<첫 사건번호, 색인 표기>")` 뒤 `prec_service`이고 "nb로 찾지 못하면(결합사건의 뒤 번호일 수 있음) 그 결합사건의 첫 번호로 검색하세요"를 붙인다. id를 찾으려고 업스트림을 더 부르지 않는다. 결합 사건번호("2010다1, 2010다2"와 "2010다2")는 한 판결로 보고 첫 번호로 적는다. 사건번호를 읽을 수 없는 변경 판결에는 호출을 적지 않는다. 확인할 문구가 참조판례·판시사항·판결요지에 있으면(lead의 field, 또는 라이브 검사가 아직 읽지 않은 판결의 `ref_mark` 경로 간선) `sections="summary"`, 아니면 본문 한 쪽(`sections="full", max_chars=20000`)이다. 판례내용의 선언은 summary에 없기 때문이다. `sections="brief"`는 쓰지 않는다. 라이브 확인에서 10,319자 판결의 선언을 빠뜨렸다.
- 새 필드(추가만) `next_step`: `prec_status` 결과에 `[{tool, args, case_number}]`로 statement와 같은 호출(최대 3건)을 담는다. `prec_search` 항목에는 `then: {tool: "prec_service", args}`도 있다. statement가 호출을 적지 않으면 키가 없다.
- 그대로: `status`/`overruling_status` 값, 등급, 증거 규칙, 차단 목록, 다른 모든 필드. 확인 필요는 그대로이고, 문구는 변경이 확정됐다고 말하지 않는다. `overruled_found`와 깨끗한 `no_overruling_found_in_searched_set` statement는 바이트 단위로 같다. 도구 설명·매개변수·정책도 그대로다. `prec_service(check_overruled)`와 `citation_verdicts`는 길어진 statement를 싣지만 `next_step`은 없다.

#### 쪽 나눈 `law_service`/`eflaw_service`: 생략된 별표 안내가 `annex_as_of`를 가리킴(이슈 #155)
- 배경: 쪽 나누기(`offset`/`max_chars`)는 조문단위 밖의 부분(부칙, 별표 등)을 첫 쪽에서 뺐고, 안내는 `sections="full"`로만 받을 수 있다고만 했다. 별표가 큰 시행령은 수십만 자라 출력 크기 제한이 있는 클라이언트는 받지 못했고, 모델이 별표를 보지 못했다. 5a61418부터 `annex_as_of`가 기준일에 시행 중인 별표 하나(약 22,000자)를 돌려준다.
- 이제: 생략된 부분에 별표가 있으면 안내(`truncated_detail[].note`, `truncated_note`)에 `annex_as_of(law_name="<이 법령명>", annex_no="<번호>", as_of="YYYY-MM-DD")`도 적는다. 법령명과 보여 준 판의 시행일자(없으면 요청한 `ef_yd`)를 채운다. `annex_as_of`는 그날 시행 중인 판을 읽으므로, 안내가 보여 준 판을 가리킨다. 새 필드 `dropped_annexes`가 생략된 별표의 `{annex_no, title}`을 담고(최대 10개, 더 있으면 `dropped_annexes_total`에 개수, `dropped_annex_nos_more`에 나머지 번호 최대 60개), `annex_no`는 `annex_as_of`가 받는 꼴("7", "7의2")이다. 삭제된 별표, 서식, 번호 없는 별표는 싣지 않는다. 안내에 `sections="full"` 대안은 그대로 둔다.
- 그대로: 생략된 부분에 별표가 없으면(법령에 없거나 첫 쪽에 담긴 경우) 안내는 이전과 같다. 쪽 나누기, 상태, 도구 설명·매개변수·정책도 그대로다.

#### law.go.kr 연결 끊김은 업스트림 오류로 보고, 한 번 재시도(이슈 #150)
- 이유: `prec_status` 호출 하나가 `INTERNAL_ERROR`("This is an internal server error … Report this issue")로 끝났다. 로그를 보면 law.go.kr이 응답 없이 연결을 끊었고, 같은 호출은 직후 정상이었다. `LawAPIClient.get`은 HTTP 상태 오류만 업스트림 실패로 분류해서, 연결 끊김이 LexLink 내부 오류로 보였고 #141 재시도 대상에도 들지 않았다.
- 이제: 완전한 응답을 받기 전에 연결이 깨지면(서버가 연결을 끊거나 거부·재설정, 읽기·쓰기 실패, 프록시 실패) `UPSTREAM_ERROR`와 재시도 안내를 돌려주고, 새 필드 `transport_error`에 실패 종류(예: `"RemoteProtocolError"`, `"ConnectError"`)를 적는다. HTTP 응답이 없으므로 `upstream_status`는 없다. 시간 초과는 그대로 `TIMEOUT`이다. LexLink가 잘못 만든 요청의 오류와 그 밖의 코드 오류는 그대로 `INTERNAL_ERROR`이다.
- 재시도: 이 실패도 #141 재시도를 같은 규칙으로 받는다(도구 호출당 1회, HTTP 실패와 같은 1회를 나눠 씀, upstream_calls 상한·재시도 상한·예약 안에서만, 시간 예산이 거의 남지 않으면 보내지 않음, 다른 재시도처럼 셈). 재시도도 실패하면(연결 오류, 시간 초과, 5xx, 본문 없는 404) 첫 연결 오류를 돌려준다. 재시도가 다른 HTTP 오류를 받으면 그 응답을 보고한다. 실패 응답은 캐시하지 않고, 회복한 응답은 캐시한다.
- 하위 소비자: 실패한 하위 요청을 넘기는 도구(`failed_sources`, 실패 안내, `prec_status`, `law_constitutional_check`, `citation_verdicts`)가 이제 `UPSTREAM_ERROR`를 받으므로 내부 오류 대신 "잠시 뒤 다시 시도" 안내를 준다(`citation_verdicts`: 사유 `upstream_error`, 그 코드). 메시지와 로그의 OC 가림은 그대로다.
- 재시도하지 않지만 `UPSTREAM_ERROR`와 `transport_error`로 보고하는 경우: 읽을 수 없는 응답(`DecodingError`: 디코딩되지 않는 본문, `TooManyRedirects`: 리다이렉트 반복), 안티봇 리다이렉트 홉 중의 연결 실패. `ProxyError`(LexLink와 law.go.kr 사이 프록시)는 연결 실패로 보고 중립적인 안내를 준다.
- 시간 예산: `prec_service(check_overruled)`는 이제 변경 확인을 시간 예산을 context deadline으로도 걸고 돌린다. 도구가 답을 돌려준 뒤 작업 스레드가 재시도(나 다른 요청)를 보내지 않는다. 그 예산에 잘린 요청은 전처럼 `incomplete_search`이다(`unverifiable`이 아님).
- 문서: API_REFERENCE 부록 C에 새 `UPSTREAM_ERROR` 경우와 `transport_error`를 적었다.
- 그대로인 것: 도구 설명, 매개변수, 정책, 다른 모든 오류 코드와 메시지.

#### `prec_status`: "…폐기하는 바이다" 꼴의 변경 선언을 읽고, 이 사건번호를 적은 채 읽지 못한 선언은 lead로 남김(이슈 #151)
- 이유: 오래된 전원합의체 판결은 변경을 "…판결 등은 본 판결로서 모두 폐기하는 바이다"로 선언한다(75다634가 62다836을, 1978). 변경 문구는 "변경/폐기 + 하기로/한다/하고/하며"만 알았다. 그래서 `prec_status(62다836)`는 evidence도 lead도 없이 75다634를 "변경 표시 없이 인용"으로 넣었고, #146 이후 statement는 깔끔한 "변경 표시 0건"으로 읽혔다.
- 선언 꼴: "…하는 바이다" 꼴을 "…한다"와 같은 자리에서 센다. 변경·폐기하는 바이다(띄어 쓴 "변경 하는 바이다", 붙여 쓴 "하는바이다" 포함), 하는 바입니다, 하기로 하는 바(이다), 쉼표나 문장 끝이 뒤따르는 하는바, 폐기키로 한다. 같은 문장 evidence 규칙, "(… 참조), 이러한 견해는 …" 규칙, 사건을 지목하지 않은 `generic_change` 선언에 모두 적용한다. "하는 바와 같이", "하는 바 있다", 부정형("변경할 필요가 없는 바이다", "폐기하지 아니하는 바이다")은 세지 않는다. 한 선언을 목록의 모든 사건에 잇는 목록 규칙("A 판결, B 판결 등은 … 폐기한다")은 "본 판결로서/이 판결로써", "등의 판례", 항목 사이의 ";", 끝 점이 없는 날짜("1970.5.26 선고"), "고지"(결정)도 받아들인다. "변경하고자"는 더 이상 "변경하고"로 읽지 않는다.
- 안전장치: 읽은 전원합의체 판결의 다수의견 문장에 이 사건번호가 있고 그 뒤에 변경·폐기 선언 동사(현재형 꼴을 더 넓게 봄, 부정 아님, 바로 앞에 판결·견해·판시·이를 같은 판례 낱말)가 있는데 이 사건에 대한 evidence를 읽지 못했으면, 그 판결을 lead로 올린다(`leads[].wording: "unparsed_change_declaration"`, `cited_as`에 문장과 `verb_text`). 상태는 `possible_overruling_needs_review`다. 예: 75다634는 목록 사이에 다른 판결의 판시 설명("…판결 등과 … 재심사유가 된다는 취지의 … 판결 등은")이 끼어 있어 목록 규칙이 선언을 62다836에 잇지 못한다. 이제 깨끗한 결과 대신 lead가 된다. 이 lead의 statement는 "이 사건번호와 변경·폐기 선언이 한 문장에 있지만 이 판례를 대상으로 한 선언인지 확정하지 못했다"고 쓰고 확인 필요를 붙인다. `generic_change` 같은 안내 문장 대신 lead를 고른 이유: 문장이 이 사건을 지목하므로, 깨끗한 결과에 붙인 문장이 아니라 상태 자체가 "확인 필요"여야 한다. 소수의견 문장은 lead가 아니다(evidence와 같음). evidence가 언제나 우선한다. evidence가 있는 판결은 lead가 되지 않고, `overruled_found`는 바뀌지 않는다.
- 그대로: 도구 설명·파라미터, 상태 값, 기존 필드. `find_evidence` 출력에 `unparsed_change` 목록을 더했다(추가만).
- 리뷰 반영(cd469be 리뷰):
  - 안전장치를 좁혔다. 다음은 lead가 아니다: 지지 인용("… 등 참조"; "…이다(… 참조). 이와 달리 …"가 한 문장으로 읽혔다), 인용 괄호가 "…)."로 닫힌 뒤, 동사 앞에서 이 판례를 유지·구별할 때("그대로 유지하되", "유지하기로 하고", "변경할 필요를 느끼지 않으며", "적절한 선례가 될 수 없고", "사안을 달리"), 이 사건번호와 동사 앞 다음 사건번호 사이에서 절이 끝날 때("… 수 없고, B 판결은 폐기". "판결 및", "판결을 비롯하여," 같은 목록 연결은 절의 끝이 아니고, 괄호로 인용한 종전 견해들을 "이러한 견해는 …"으로 폐기하면 lead로 남는다), 이 판례가 주어를 꾸밀 뿐일 때("위 A 판결을 인용한 판례들은"), 동사가 전언·의문일 때("폐기하여야 한다는 것이나", "…바이라고 할 수는 없다", "변경함이 없이", "변경하여야 할 것인지").
  - 증거를 좁혔다. "…하는 바이다" 꼴은 문장 끝(또는 "," 앞)일 때만 센다. "…바이다라고 판시하였다", "바이고", "바이며"는 세지 않고, 연결형 "…하는바, …"는 lead까지다. "키로"는 "한다"가 따라야 한다. 주어를 꾸밀 뿐인 판례, 동사 앞에서 유지·구별된 판례, 전언("…폐기한다고 하나", "…변경한다고 판시하였다", "…폐기하기로 한 견해")은 더 이상 증거가 아니다(뒤의 것들은 main에서도 증거였다). "본/이 판결로서"는 마지막 사건번호 뒤에서만 목록 연결어다. "변경/폐기하고자 한다"는 main처럼 다시 증거다("변경하고자 하는 경우"는 아님).
  - 의견 표제: "대법원판사 X의 소수의견"("[… 소수의견]" 포함)도 "대법관 X의 반대의견"처럼 소수의견의 시작이다. "…하는 바이다" 꼴은 이 표제를 쓰던 시기 판결에 많다.
  - 2차 리뷰(4a3b707) 설계 원칙: 새로 더한 제외 규칙이 main이 증거로 읽은 것을 없애지 않는다. 유지·구별·꾸밈·전언·절 경계 검사, "…판례인 바(…)" 지지 꼴, 대법원판사/소수의견 표제가 main의 문구("변경/폐기 + 하기로/한다/하고/하며")로 증거였던 문장을 막으면 그 판결은 `unparsed_change_declaration` lead가 된다. 아무 신호도 남기지 않는 것은 main이 증거로 읽지 않던 후보뿐이다. 부정된 유지는 유지가 아니다("그대로 유지할 수 없으므로", "유지될 수 없어", "유지할 필요가 없다 하여", "유지하기 어려우므로"는 증거로 남음). "적절하지 아니"는 "적절하지 아니하고"일 때만 구별이고, "사안을 달리하지 아니하는"은 구별이 아니다. "…변경한다는 것이 관여 법관 전원의 일치된 의견이다"는 증거다. "…판례인 바(" / "…판례이다(" / "…견해이다("로 연 인용은 지지 인용이고(법원이 따르는 판례), "…정당하다고 할 것이고"는 절의 끝이다. 그래서 78다58이 따른 판례들은 lead가 아니다.
  - 문구: statement가 읽은 동사를 밝히고("변경·폐기 선언 동사(폐기하는 바이다)"), 두 종류의 lead가 섞이면 각각을 적는다. 문장이 인용 한도보다 길어도 `cited_as.quote`에 동사가 남는다.
- 실데이터 확인 2026-12-26, 같은 업스트림 응답으로 main 94b29a6 대 이 브랜치: 로컬 변경 데이터셋에서 선언으로만(`(변경)` 표시 없이) 지목된 판례와, 인용되지만 변경되지 않은 판례 20건(2000다72572, 2010다28604, 92다17754와 이후 전원합의체 판결). `overruled_found`는 하나도 줄지 않았고 대조군 20건은 상태와 statement가 그대로다. 선언으로만 지목된 판례의 깨끗한 결과나 `case_not_found` 여럿이 `overruled_found`("…하는 바이다", ";" 목록, "폐기키로" 꼴)나 `possible_overruling_needs_review`(62다836 포함)로 바뀌었고, 모두 판결 원문과 대조했다. 리뷰 반영 뒤 다시 돌렸고, 최근 전원합의체 판결이 근거로 인용한 판례 대조군(2001다78256, 2001다73183, 78다1811, 79다2141, 85누883, 87누438 등)을 더했다. `overruled_found`는 줄지 않았고 대조군은 모두 그대로다. 68도754(85도1367에서 구별됨)와 63후45(81후56에서 꾸밈말일 뿐)는 다시 깨끗한 결과이고, 62다836·67다874·70후19는 lead로 남는다. 2차 리뷰 뒤: 78다58이 따른 판례(4291민상577, 65다1043, 67다1640, 68다490, 68다1005, 70다53, 71다1897)는 lead가 없고, 이 판결이 폐기한 77다268은 `overruled_found` 그대로다. 아직 못 잡는 것: 단기 연도나 "제…호"로 인용된 판례(본문 검색이 찾지 못함).

#### law.go.kr 일시 장애 한 번 재시도, 약칭으로 부른 `article_penalties`도 시행령 별표까지(이슈 #141)
- 이유: `article_penalties(정보통신망 이용촉진 및 정보보호 등에 관한 법률, 44의7)`가 "확인 필요: 시행령 본문을 읽지 못해 …(UPSTREAM_ERROR)"로 답했다. lawService가 한 번 본문 없는 404를 줬고, 같은 URL은 직후 정상이었다. `LawAPIClient.get`이 상태 코드에서 바로 실패했다.
- 재시도: law.go.kr가 5xx나 본문 없는 404로 답하면 `LawAPIClient.get`이 잠시 뒤 한 번 더 보낸다(lawService·lawSearch). 다른 4xx(페이지가 있는 404 포함), 200 본문(인증 실패 "사용자 정보 검증에 실패", 미신청, 검색 0건), 시간 초과는 재시도하지 않는다. 실패 응답은 전처럼 캐시하지 않고, 재시도로 받은 정상 응답은 캐시한다.
- 한도: 일시 오류 재시도는 도구 호출당 최대 1회이며(안에서 부르는 도구도 같은 1회를 쓴다) upstream_calls 상한 안에서만 한다. 상한 없는 도구는 선언한 upstream_calls +1회까지다. 상한이 있는 도구(고정 상한 `set_call_cap`: article_penalties(as_of), annex_as_of, article_amendment_diff, law_hierarchy 이름 단계; 재시도 상한 `set_retry_ceiling`: article_penalties 5, law_hierarchy 5, law_as_of 기간 모드 밖 8)는 호출하는 쪽이 뒤에 남은 요청 수를 밝히고(`retry_reserve`) 재시도와 그 요청이 상한에 들어갈 때만 재시도한다: article_penalties·annex_as_of 본문 조회, article_penalties 시행령 검색(본문 1회를 남김), law_hierarchy lsStmd 요청, law_as_of 이후 시행일 본문(뒤에 남은 계획 본문과 현행본 비교를 남김). 그 밖(이름 검색, 연혁 페이지, law_as_of의 나머지, article_amendment_diff)에서는 뒤 단계가 쓸 자리를 빼앗을 수 있어(CALL_BUDGET 또는 상한 초과) 재시도하지 않고 전처럼 첫 오류를 돌려준다. article_penalties에서 법률 본문을 재시도하면 5회 중 1회를 쓰므로 시행령 별표(as_of면 동명 법령 추가 검색)가 상한에 들어가지 않을 수 있고, 그때는 응답에 그렇게 적는다("호출 상한" 경고). 시간 예산(context deadline)이 거의 남지 않았을 때도 보내지 않고, 재시도가 시간 초과·연결 실패면 첫 응답을 돌려준다.
- 세기: 보낸 재시도는 요청 로그, 논리 호출 수(`upstream_calls`), prec_status·law_constitutional_check의 `upstream_calls`에 한 번으로 들어간다. 보내지 않은 재시도는 세지 않는다. 실패는 오류 로그에 한 번만 남는다.
- 약칭: `article_penalties("정보통신망법", …)`은 법률 본문 전에 이름 검색 3회(eflaw 0건, target=law 약칭 조회, 정식 이름 eflaw 검색)를 써서 시행령 검색과 본문이 상한에 들어가지 않아 "호출 상한"으로 건너뛰었다. 이제 남은 호출로 시행령 검색을 할 수 없으면 법률 이름 검색 페이지("<법률> 시행령" 행도 나온다)에서 시행령의 현행 행을 가져오고(그 이름의 현행 법령ID가 하나일 때만) 본문만 읽는다. 실측: 정보통신망법 제44조의7이 시행령 과태료 별표까지 닿는다. 정식 이름과 과태료 조항이 없는 조문은 전과 같은 경로다.
- 그대로인 것: 도구 설명·인자·정책, 모든 오류의 코드·메시지·`failed_sources`(재시도가 또 실패하거나 보내지 않으면 전과 같은 오류). 남은 한계: 약칭으로 부른 `article_penalties(as_of)`는 시행령 전에 5회를 다 써서 여전히 시행령을 건너뛰고 그렇게 알린다. 정식 이름으로 부르면 된다.
#### `prec_status`: 변경 표시 없는 판례의 statement를 읽은 것 중심의 긍정형으로(이슈 #146)
- 이유: 이후 전원합의체 판결이 변경 표시 없이 인용만 하고 후보를 모두 읽은 판례(`no_overruling_found_in_searched_set`)의 statement가 "…변경 표시를 찾지 못했습니다. 변경되지 않았다는 뜻이 아닙니다 — 확인 필요."로 끝나, "읽은 범위에서 변경되지 않음"이 맞는 답일 때도 모델이 판단을 보류했다. #138(`law_constitutional_check`)과 같은 방식으로 고쳤다. 사용자 결정(2026-12-25): 그대로 두기로 했던 이 문구를 다시 보기로 했다.
- `no_overruling_found_in_searched_set`: 읽은 것을 먼저 쓰고 범위는 긍정형 문장으로 따로 쓴다. 예: "2000다72572: 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결 2건(후보 2건 전부)을 읽었고, 이 판례를 지목한 변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)는 0건입니다. 그중 2건은 이 판례를 변경 표시 없이 인용합니다(cited_without_change_marker). 전원합의체가 아닌 이후 인용 판결 34건은 읽지 않았습니다(later_non_en_banc_citing_count). 확인 범위는 이 사건번호를 본문에 적은 이후 대법원 전원합의체 판결의 변경 표시입니다. 사건번호를 적지 않고 변경한 판결, 검색 색인에 없는 판결, 표기가 다른 인용·결합사건 뒤 번호만 인용한 판결, 하급심 파기·취소, 헌재 결정, 법령 개정에 따른 실효는 따로 확인해야 합니다." 이후 전원합의체 후보가 없으면 "이 사건번호를 본문에 적은 판결 6건 중 이후 대법원 전원합의체 판결이 없어 읽을 전원합의체 후보 0건입니다."로 쓴다. 이 경우 이중 부정을 쓰지 않고, 읽은 판결에 사건을 지목하지 않은 변경 선언이 있거나 로컬 데이터셋이 다른 결과를 적은 경우(아래 검토 후속)가 아니면 "확인 필요"도 붙이지 않는다.
- `incomplete_search`: 읽은 것을 먼저 쓰고("후보 2건 중 1건을 읽었고, 읽은 판결에서 이 판례를 지목한 변경 표시(…)는 0건입니다.") "일부만 확인한 결과입니다: <이유>."와 "읽지 않은 부분의 변경 여부는 확인 필요(incomplete_search)."로 끝난다. "판단할 수 없습니다"는 쓰지 않는다.
- 그대로: `overruled_found`, `possible_overruling_needs_review`, `case_not_found`의 statement(뒤의 둘은 "확인 필요" 유지), `prec_service(check_overruled)`의 시간 초과·동시 실행 statement.
- caveat: 마지막 항목을 "no_overruling_found_in_searched_set은 읽은 전원합의체 판결에 대한 결과입니다(후보가 0건이면 읽은 판결이 없습니다). 검색 범위 밖은 확인하지 않았습니다."로 바꿨다. 도구 설명에서 이 값의 "treat as 확인 필요"를 뺐다(3바이트 짧아짐). `citation_verdicts`는 prec_status의 statement를 그대로 옮기므로 함께 바뀐다.
- 판정 로직은 그대로: 상태 값, 필드와 의미, `searched_scope`, policy, upstream 호출이 같다. 추가 키만 있다(아래).
- 검토 후속(항목마다 바꾼 커밋을 적는다):
  - e0aa336(e89c767 검토): 읽은 판결이 이 판례를 참조판례에만 적거나 아예 적지 않으면서 사건을 지목하지 않은 변경 선언("…판결들은 이 판결의 견해에 배치되는 범위 내에서 모두 변경하기로 한다")을 두면, 그 선언이 버려지고 statement가 완전히 깨끗하게 읽혔다. `cited_without_change_marker[]` 항목마다 `generic_change`(객체 `{"field": 필드 이름, "quote": 선언 문장}` 또는 null)를 두고, statement에 "읽은 판결 중 1건(2008다1)은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다 — 이 판례가 대상인지 확인 필요(cited_without_change_marker[].generic_change)."를 붙인다. 상태는 `no_overruling_found_in_searched_set` 그대로다.
  - e0aa336: 깨끗하거나 불완전한 결과에 로컬 `dataset_check`가 다른 결과(dataset_only, dataset_needs_check, conflict_in_dataset)를 적으면 "로컬 데이터셋(dataset_check, 초안)에는 이 판례의 … 기록이 있습니다(status …) — 원문을 확인하세요(확인 필요)."를 붙인다.
  - e0aa336, 문구: 변경 표시는 첫 caveat처럼 "이 판례를 지목한 변경 표시((변경)/(폐기) 또는 같은 문장의 변경한다)"로 쓴다. 읽은 판결은 "이 사건번호를 본문에 적은" 판결이라고 쓴다. 이 판례 인용이 확인되지 않은 판결은 따로 센다("나머지 1건은 본문에서 이 사건번호 인용을 확인하지 못했습니다."). 인용이 없는 항목을 "인용"이라 부르지 않는다. 범위 문장에 "사건번호를 적지 않고 변경한 판결"과 "검색 색인에 없는 판결"을 더했다. 검색 결과 0건이면 "이 사건번호를 본문에 적은 판결을 검색에서 찾지 못해 읽을 전원합의체 후보 0건입니다(인용 표기가 다르면 검색되지 않습니다)."로 쓴다. 조회한 목록에 후보가 없는 불완전 결과는 "조회한 목록(…판결 300건)에는 이후 대법원 전원합의체 판결 후보가 없습니다."와 비전원합의체 수를 쓴다. 선고일을 모르면 "'이후'는 사건번호 연도로 판단했습니다"를 붙인다.
  - 978fe61(e0aa336 검토): 지지 인용이 `generic_change` 안내를 숨긴 것은 다수의견의 인용(`opinion: "majority"`; 반대의견의 "… 등 참조"는 숨기지 않음)이면서 그 문장이 종래 판례를 서술하지 않을 때뿐이다. `find_evidence`의 인용 항목(`cited_as`)에 `prior_view`(추가 키)를 둔다. 인용 문장에 종래 판례 서술어(판시하여 왔다, 견지하여 왔다, 판단하여 왔다, 해석하여 왔다, 설시하여 왔다, 종래, 기존, 그동안, 이와 달리)가 있거나 바로 뒤에서 그 견해를 배척하면(그러나 … 유지하기 어렵다 / 따르기 어렵다 / 유지할 수 없다 / 따를 수 없다 / 타당하지 않다) true다. (다음 항목으로 대체: 안내를 더는 숨기지 않는다.) 데이터셋 문장은 기록 종류를 적는다: "검증된 변경 기록"(dataset_only), "확인 전 변경 기록(등급 …)"(dataset_needs_check), "서로 다른 기록"(conflict_in_dataset).
  - e0aa336, `prec_service(check_overruled)`: note를 "'not_found_in_scan'은 읽은 후보에 대한 결과이며, 하급심 파기·헌재 결정·법령 개정은 따로 확인해야 합니다."로 바꿨다. prec_service 도구 설명은 "is for the candidates read"로 바꿨다(길이 같음). tools/list는 main보다 3바이트 작다.
  - da81948·4842086(978fe61 검토): 안내는 숨기지 않는다(fail-safe). 파서가 읽지 못하는 의견 표제(대법원판사 같은 옛 직함, 이름 없는 표제, 긴 이름)는 다수의견으로 보이고, 종래 판례 서술 표현은 낱말 목록으로 다 잡을 수 없어 이런 경우 안내가 여전히 빠졌다. 이제 사건을 지목하지 않은 변경 선언을 둔 읽은 판결이 `cited_without_change_marker`에 있으면 항상 `generic_change`를 두고 statement에 확인 필요 문장을 붙인다. 추가 bool `generic_change_cited_as_support`: 다수의견이 이 판례를 단순 지지 인용하면(`supporting`, `opinion: "majority"`, `prior_view` false) true이고, 이때는 약한 문구 "읽은 판결 중 1건(…)은 사건을 지목하지 않은 변경 선언(…변경하기로 한다)을 둡니다. 이 판례는 그 판결에서 근거로 인용된 것으로 보이나, 변경 대상인지 확인 필요(cited_without_change_marker[].generic_change)."를 쓴다. 파서가 알아보지 못한 반대의견에도 이 문구가 붙으므로 의견 종류는 적지 않는다. 그 밖에는 강한 문구 "… — 이 판례가 대상인지 확인 필요(…)"를 쓴다. `prior_view`는 문구 선택에만 쓰고, 보아 왔다, 판시한 바, 판시하였다, 취지로 판시와 인용 뒤의 유지될 수 없다, 찬성할 수 없다, 재검토, 변경되어야도 잡는다. 절충: 확인 필요 문장이 붙는 깨끗한 결과가 늘어난다. 2013므2250이 92다17754를 인용한 것 같은 진짜 지지 인용에도 약한 문구가 붙는다(상태는 그대로). 변경된 판례를 놓치는 비용이 확인 한 번 더 하는 비용보다 크다.
  - 4842086 검토: `citation_verdicts`는 `cited_without_change_marker[].generic_change`가 하나라도 있으면 사유 코드 `overruling_generic_declaration`을 더한다(추가; 판정은 그대로). 그런 판결이 2건 이상이면 약한 문장은 "그 판결에서" 대신 "각 판결에서"라고 쓴다.
- 실조회 2026-12-25, main c274564와 이 브랜치, 공개 사건번호 8건(77다268, 72누207, 94므1713, 88다카16867, 2000다72572, `max_scan` 1의 2000다72572, 2010다28604, 2099다99999): `overruling_status`, `upstream_calls`, 범위 수치가 같고 깨끗한 결과와 불완전 결과의 statement만 바뀌었다. 검토 후속마다 다시 조회해도 같다. fail-safe 변경 뒤 92다17754(함께 조회, 상태·호출 수 main과 같음)는 2013므2250에 대한 약한 안내를 예상대로 보이고, 위 8건에는 안내가 붙지 않는다.

#### `article_penalties`: 벌칙 조항의 항·호 전부, 가리키지 않는 항, 한 항 질의, 이중 부정 없는 문구(이슈 #139)
- 항 범위가 사라졌음: "제60조제1항ㆍ제2항ㆍ제4항 및 제5항"을 가리키는 조항의 `reference`가 "제60조제1항"이고 statement에 항이 없어 제60조제6항·제7항도 벌칙 대상처럼 읽혔고, 근로기준법 제23조는 제107조가 제23조제2항만 가리키는데도 "제107조제1항(징역 5년 이하·벌금 5천만원 이하)"로 나왔음(제1항 부당해고는 이 법에 벌칙 없음). 이제 `reference`를 목록을 이어 읽어 항·호를 모두 적고("제60조제1항ㆍ제2항ㆍ제4항ㆍ제5항", "제76조의3제2항ㆍ제4항ㆍ제5항ㆍ제7항", "같은 조 제4항 본문ㆍ제7항"의 제7항 포함), 일부 항·호만 가리키는 조항에는 `article_scope`를 주며 statement에도 적음("제107조제1항(제23조제2항 위반; 징역 5년 이하·벌금 5천만원 이하)").
- 새 필드 `uncovered_paragraphs`(조문에 번호 붙은 항이 있고, 직접 조항이 모두 일부 항·호만 가리키며, 남는 항이 있을 때만): 이 법 벌칙 조항 어디에서도 언급하지 않는 항("직접 가리키는 벌칙·과태료 조항이 없는 항: 제1항(uncovered_paragraphs)"). 벌칙 조항 어디에서든 언급한 항은 넣지 않음: 준용 괄호, 제목에 "부과ㆍ징수"가 든 과태료 조항, "…제74조제1항을 위반하여 … 제1항과 같은 형에 처한다", 가중·공무원 의제 조항. 삭제된 항은 뺌.
- 한 항 질의: `article`에 "제23조제1항"("23조 2항"도)을 받음. `penalties`는 그 항(또는 조문 전체)을 가리키는 직접 조항, `other_paragraph_penalties`는 다른 항만 가리키는 직접 조항, `paragraph`는 그 항. 없으면 "근로기준법 제23조제1항을 직접 가리키는 벌칙·과태료 조항은 없습니다(제107조제1항은 제23조제2항만 가리킵니다; other_paragraph_penalties)."라고 답함. 조문에 없는 항(삭제, 번호 붙은 항 없음)이면 `paragraph_not_found:` 경고와 함께 조문 전체로 답함. 별도 `paragraph` 인자는 tools/list 크기 상한에 들어가지 않아 넣지 않았음: 가장 작은 형태(`paragraph: int = 0` + Args 한 줄)가 98바이트, 여유는 58바이트. 이 변경은 3바이트 늘림(두 번째 예시를 `article="23조1항"`으로), 여유 55바이트(#130의 `as_of`·`annex_as_of`와 합치면 3바이트).
- 문구: 직접 조항이 없으면 "이 법 벌칙·과태료 조항(제107조~제116조)은 제3조를 가리키지 않습니다."로 시작(살핀 벌칙 장, 그 밖의 제목 조문). 괄호 안 언급이나 조문을 가리키는 처벌 조건만 있으면 "직접 0건: … 중 제X조를 직접 가리키며 형벌·과태료를 정한 조항은 없습니다.", 벌칙 조항이 조문을 언급하지만 제재를 읽지 못했으면 "직접 0건: …에서 제X조를 직접 가리키는 형벌·과태료 조항을 찾지 못했습니다."와 그 조항(`other_mentions`, 최대 10건). 범위 한계는 따로 중립 문장("확인 범위는 이 법의 벌칙·과태료 조항입니다. 다른 법률의 벌칙, 다른 조문의 준용, 별표(…), 형법 총칙·일반 규정은 따로 확인해야 합니다.")으로 적고 "\"벌칙 없음\"이 아닙니다" 이중 부정은 쓰지 않음.
- 추가만 함: `penalties`, `indirect_penalties`, `prosecution_conditions`(asserted 규칙 포함), `fine_schedule` 등 기존 필드의 이름과 뜻은 그대로. `article`에 항이 없으면 목록도 그대로. `reference`는 같은 참조를 더 온전히 적은 것. `not_found_in_this_law:` 경고 그대로.
- 확인: 저장한 법령 본문 204개의 모든 조문(21,569개) 오프라인 sweep, main 65da8a8 대 이 브랜치: penalties 빠짐 0·추가 0(조·항·호·역할·형종), `prosecution_conditions` 변경 0, `reference` 변경 7,964건 중 1,001건(항 추가 784, 호 추가 129, 범위 "까지" 보완 83, 한 목록 합침 5: "제70조제1항, 제70조제2항" -> "제70조제1항ㆍ제2항"), `uncovered_paragraphs` 2,431개 조문. (리뷰 후속 수치는 아래). 2026-12-16 실측 main 대 브랜치: 근로기준법 3·4·11·15·19·23·28·36·43·60·76·76의3·97·107, 개인정보 보호법 3·5·28의11, 도로교통법 2·61, 건축법 2, 식품위생법 2·22의3(penalties·fine_schedule·prosecution_conditions 동일. 23은 제2항만, 60은 제1·2·4·5항, 76의3은 제109조 제6항 + 제116조 제2·4·5·7항, 벌칙 장 원문과 대조)과 한 항 질의 6건. 도로교통법 제2조는 제158조의2(형의 감면)가 제2조제22호를 언급해 "직접 0건: … 찾지 못했습니다"와 `other_mentions`로 답함.

- 리뷰 후속(5dd39d5 리뷰): 첫 버전의 자체 대조 두 가지가 놓친 경우가 있었고, 리뷰어의 독립 대조에서 실제로 벌칙이 걸린 항 17개가 uncovered로 나왔음. 고친 것:
  - 괄호 뒤에도 목록을 이어 읽음("제79조제2항(제3호는 제외한다)ㆍ제7항", "제155조제1항(…) 또는 제2항(…)", "…, 같은 조 제3항(…)"): `reference`·`article_scope`·범위를 괄호를 지운 문장으로 읽음. 괄호 안의 항·호(제외, 준용)는 `reference`에 넣지 않음("제47조제1항ㆍ제4항ㆍ제7항"). 괄호 안에서만 언급한 조항은 그 언급을 `reference`로 유지. "같은 항 제3호"는 앞 항을 이어받고, 「다른 법」 바로 뒤의 "같은 조"는 그 법의 조문으로 봄.
  - 느슨한 안전장치: 이 법의 모든 조문(조회 조문 제외) 중 제재어(징역, 벌금, 과태료, 금고, 구류, 과료, 처벌, 처한다, 형에 처, 부과, 죄)가 있는 조문을 괄호·「」 처리 없이 줄 단위로 검색. 거기서 조문 뒤에 적힌 항은 `uncovered_paragraphs`에 넣지 않고, 항 없이 조문만 적혀 있으면 모두 뺌. 같은 결과를 `other_mentions`(`text_match: true`, "조문 번호 표기만 확인")로 주어, "…가리키지 않습니다"는 이 검색에서도 0건일 때만 씀(관세법 제264조의8 ← 제264조의9 처벌, 상법 제20조 ← 제28조 과태료는 "직접 0건: … 찾지 못했습니다"). 한 항 질의도 그 항이 적혀 있으면 "없습니다" 대신 "찾지 못했습니다". 거짓 uncovered보다 덜 내보내는 쪽을 택함.
  - 조회 조문 자체가 벌칙·과태료 조항(철도안전법 제78조·제79조, 관세법 제277조)이거나 제재어가 있으면 `uncovered_paragraphs`를 내지 않고 "제N조는 그 자체가 벌칙·과태료 조항입니다"를 statement에 적음.
  - 본문에 없는 조문(근로기준법 제999조, 제23조의1): `article_not_found:` 경고와 "근로기준법에서 제999조를 찾지 못했습니다(이 본문에 없는 조문 번호)." `paragraph_not_found` 사유는 "(조문이 본문에 없음)".
  - 재확인: 리뷰어 indep2.py(32개 법, 5dd39d5: 418행·벌칙 조문 20행) 0행, lead.py(5dd39d5: 374건) 0건, 하도급법 제3조⑥⑦⑫ 포함. 204개 법 sweep, main 65da8a8 대비: penalties 빠짐 0·추가 0, `prosecution_conditions` 변경 0, `reference` 변경 7,964건 중 1,022건, `uncovered_paragraphs` 2,007개 조문(안전장치 전 2,431).
  - 알려진 한계: 위반 의무가 아니라 서술로 적힌 항("같은 조 제1항에 따른 목적 외의 용도로")도 범위로 잡힘. 느슨한 검색은 다른 법의 같은 번호 조문, 부과·죄 같은 말만 있는 비제재 조문도 잡으므로 `other_mentions`에 이 조문과 무관한 조항이 나올 수 있고 `uncovered_paragraphs`는 덜 나옴. 문장을 넘는 "같은 항"은 따라가지 않음.
- 2차 리뷰(86315a0): 띄어 쓴 참조를 하나로 읽음("제13조 제1항 또는 제3항", "제1항 제2호"; 전에는 조문 전체). 다른 말 뒤의 "같은 항 제2호"는 앞에서 마지막으로 나온 항을 이어받음(공직선거법 제256조제1항제5호: 제108조제11항제2호). 두 번 나온 라벨은 한 번만 적음(식품위생법 제97조제7호: "제75조제1항, 제75조제2항"). `uncovered_paragraphs`를 내지 않는 경우는 조문 자체가 제재를 정할 때(…에 처한다, 과태료를 부과한다, 과징금·이행강제금을 부과할 수 있다, 조문 단위로 판정)로 좁힘. 부과·죄·과태료라는 말만 있는 의무 조문은 다시 나옴(정보통신망법 제44조의7, 공직선거법 제108조⑬⑭. 관세법 제116조는 제110조·제116조의2가 항 없이 제116조를 적어 여전히 없음). 조회 조문에 hit이 있어도 "그 자체가 벌칙·과태료 조항"을 적음(철도안전법 제78조·제79조).
#### `law_constitutional_check`: 합헌·각하·기각만 있는 조문의 보고(이슈 #138)
- 문제:
  - 결정이 모두 합헌·각하·기각인 조문도 응답이 "판단할 수 없다"로 읽혔다. statement는 후보 수만 쓰고, 읽은 결정의 결과는 쓰지 않았다.
  - 사건명에 법령명이 없는 행(재판취소 등, 기소유예처분 등 취소)에 주문이 없으면, 읽지 못한 후보가 0건이어도 `incomplete_search`였다.
  - 다른 조항에 대한 위헌이 `outcome: "위헌"`으로 나왔다.
  - 업스트림 전문이 비어 있으면 응답 전체가 `needs_review`가 됐다.
- statement:
  - adverse가 아니면 읽은 결정부터 쓰고, 이어서 범위를 긍정형으로 쓴다. 예: "형법 제307조: 읽은 결정 8건: 합헌 2·기각 1·각하 5, 이 조문에 대한 위헌·헌법불합치·한정위헌 0건. 후보 41건 중 8건을 읽었습니다(…). 읽지 않은 후보 33건(사건명에 이 조문 3건, 사건명에 이 법률만 1건, 사건명에 다른 법령의 위헌심사 21건, 사건명에 위헌심사 표시 없음 8건)."
  - 끝맺음은 "결과 판정에 넣는 후보 중 읽지 않았거나 쓸 수 없는 것이 있습니다(incomplete_search). 결과는 읽은 결정에 한합니다(…)" 또는 "검색 범위 밖의 결정은 확인하지 않았습니다." 중 하나다.
  - "판단할 수 없습니다", "…뜻이 아닙니다"는 쓰지 않는다.
  - 검토 필요 결정은 "검토 필요 N"으로 세고, 사유를 뒤에 쓴다.
  - adverse 문장은 그대로다.
- 비중 낮은 후보:
  - 대상은 사건명에 위헌심사 표시(위헌·違憲·헌법소원)가 없는 3단계 행이다(기소유예처분취소, 재판취소 등).
  - `max_scan` 안에서 그대로 읽는다. 읽지 못했거나 쓸 수 없어도, 그것만으로는 `incomplete_search`가 되지 않는다.
  - 사건번호는 `searched_scope.low_weight_unread`에 적고, `unscannable[]`에는 `low_weight: true`를 붙인다.
  - 읽은 행의 주문이 adverse면 그대로 adverse다.
- 계약 유지:
  - `not_scanned`는 여전히 읽지 못한 후보 전부다(비중 낮은 행 포함, 행 모양 같음).
  - `unscannable`, `decision_status`와 그 값들의 이름과 뜻은 그대로다.
  - `incomplete_only_other_titles`의 식과 뜻도 같다: 읽지 못한 후보가 모두 사건명에 이 법령이 없는 행이고, 목록이 잘리지 않았다.
  - 이 값은 `incomplete_search`일 때만 참이다. 그래서 이제는 읽지 못한 3단계 행 중 위헌심사 사건명이 하나라도 있을 때만 참이다.
  - `searched_scope.incomplete`는 status를 따른다.
  - 앱의 N(`not_scanned.length + unscannable.length`)은 그대로 읽지 못했거나 쓸 수 없는 행 전부다.
- `other_provision`:
  - 주문에서 이 조문이 다른 조항의 "중 … 부분" 설명 안에서만 나오면 `outcome: "other_provision"`이다. adverse도, 검토 대상도 아니다.
  - `decided_provision`에 그 조항 문구를, `decided_provision_outcome`에 그 조항의 결과를 적는다. `outcome`에는 위헌을 쓰지 않는다.
  - 예: 형법 제329조의 2014헌가16은 특정범죄가중법 제5조의4 제1항 중 형법 제329조에 관한 부분, 위헌이다. 국가보안법 제7조의 90헌마82는 제19조 중 제7조 및 제10조의 죄에 관한 구속기간연장부분이고, 2002헌가5는 제13조 중 "…" 부분이다.
  - 분명한 모양만 읽는다: 다른 머리 조문 → 중/가운데 → 이 조문(또는 이를 담은 인용) → 설명 자신의 "부분". 그 사이에 결과·주제 표지·을/를/이/가가 없어야 한다.
  - 한 설명의 부분 나열("중 ‘A’에 관한 부분 및 ‘B’에 관한 부분")도 이 모양으로 본다.
  - 주문 안의 이 조문 언급이 모두 이 모양일 때만 적용한다.
  - 다음 경우에는 이전 규칙을 그대로 쓴다:
    - 이 조문이 주어로도 나온다.
    - 이 조문 자신의 결과가 있다. 예: 2024헌바22의 집시법 제6조는 `inner_reference` 검토로 남는다.
    - 조문을 지목하지 않은 adverse 주문이 함께 있다.
    - 결과가 hedged이거나 부분합헌("…부분 이외에는")이다.
- 주문 미제공(2017헌바456, 2016헌바361: 전문 길이 0):
  - 판시사항이 분명할 때만 결과를 정한다. 조건은 둘이다: 모든 질문이 (소극)이고, 이 조문을 다룬 질문이 "…에 위반되는지 / 침해하는지 여부"이다.
  - 그러면 헌가·헌바는 합헌, 헌마는 기각이다. 조문이 다른 조항의 설명 안에서만 나오면 `other_provision`이다.
  - 이때 `outcome_source: "판시사항"`이다(그 밖은 `"주문"`). `outcome_note`는 "주문 미제공"으로 시작한다.
  - (적극) 표시가 있거나, 결정요지 다수의견(첫 "재판관 …" 의견 앞)에 위헌·헌법불합치 문구가 있으면 `needs_review`다(`outcome_unknown`, 사유 "주문 미제공: …").
  - 2·3단계 행에서 질문이 모두 (소극)이고 이 조문을 다룬 질문이 없으면 관련 없음으로 뺀다(2016헌마54, 민법 제839조의2).
  - 그 밖에는 `unscannable`이고 사유는 "주문 미제공(…)"이다. 어느 경우에도 응답 전체를 검토 필요로 만들지 않는다.
  - 한 칸 띄운 제목의 전문("…주 문이 사건 심판청구를 각하한다.이 유1.", 2009헌마468)도 이제 주문으로 읽는다.
- 항목 5: 2·3단계 행은 다음 셋이 모두 맞으면 관련 없음으로 뺀다(`dropped_no_article_in_order[].reason`).
  - 주문이 다른 조문만 말하고 이 조문 번호가 없다.
  - 심판대상조문이 이 조문을 다른 조항의 본문 안에서만 인용한다: 제목 괄호 뒤 "①…/1./…다." 본문, 또는 "중"·인용 안.
  - 다른 필드가 이 조문과 잇지 않는다.
  - 예: 99헌바112(형법 제355조, 새마을금고법 제20조 본문이 인용), 93헌바59(형법 제329조).
- 문구:
  - "단서(lead)" 주의는 adverse·needs_review일 때만 첫 caveat다. 그 밖에는 "law_as_of의 in_force는 이 결과와 별개입니다. …"가 첫 caveat다.
  - 마지막 caveat는 "no_adverse_decision_in_searched_set은 읽은 결정에 대한 결과입니다. 검색 범위 밖의 결정은 확인하지 않았습니다."다.
  - 한정합헌 설명은 "합헌(조건부, 한정합헌)"으로 시작하고, "…위헌일 수 있다"를 뺐다. `outcome` 값 `한정합헌`은 그대로다.
- 새 필드(추가만):
  - 결정마다 `outcome_source`. other_provision 결정에는 `decided_provision`, `decided_provision_outcome`도 붙는다.
  - `searched_scope.not_scanned_by_title`: `not_scanned` 건수를 `article_in_title` / `law_in_title` / `other_review_title` / `no_review_title`로 나눈다.
  - `searched_scope.low_weight_unread`, `unscannable[].low_weight`.
  - `dropped_no_article_in_order[].reason`: #138로 뺀 행에만 붙는다.
  - 도구 설명, 매개변수, 정책, 업스트림 호출 수는 그대로다.
- 실호출 재확인(2026-12-16, main 65da8a8 대 이 브랜치). 분류가 바뀐 결정은 모두 주문을 직접 읽었다.
  - 공개 조문 11개(형법 제314·307·311·250·355·347·30·329조, 국가보안법 제7조, 근로기준법 제11조, 민법 제1000조):
    - 후보를 모두 읽으면 main은 no_adverse 4·incomplete 3·needs_review 4였고, 이 브랜치는 no_adverse 11이다.
    - 기본 `max_scan` 8에서는 main incomplete 10·needs_review 1에서 incomplete 11이 된다. 1·2단계나 위헌심사 3단계 행이 남기 때문이다. statement는 이제 읽은 결과부터 쓴다.
  - adverse·대조 48개(`max_scan` 12):
    - adverse는 29 → 29이고, 조문마다 adverse 결정이 같다.
    - needs_review는 5 → 1이다(근로기준법 제23조는 그대로 검토).
    - incomplete는 7 → 9, no_adverse는 7 → 9다.
    - 업스트림 호출은 같다(최대 14).
    - 국가배상법 제2조와 특정범죄가중법 제5조의4는 검토에서 incomplete로 바뀌었다. 2013헌바22와 2018헌바209를 판시사항으로 읽어 합헌이 됐지만, 읽지 못한 후보가 남아 있다.
  - adverse 대조는 그대로다: 집시법 제10조(2008헌가25 헌법불합치, 2010헌가2·2011헌가29 한정위헌)·제11조·제22조, 형법 제241조, 민법 제809조·제815조.
- 코퍼스(실측 주문 787건, 조문×법령 해석 1,017쌍, main 대 브랜치):
  - 바뀐 것은 151쌍이고, 모두 `other_provision`으로 바뀌었다. 검토에서 89쌍, 깨끗한 비특정 합헌·각하에서 62쌍이다.
  - adverse에서 다른 결과로 바뀐 것은 0쌍이다.
  - 대부분 양벌규정 결정이다("제91조 중 '… 제87조 … 위반행위를 하면 … 벌금형' 부분"). 이 경우 처벌 조문 자체는 판단 대상이 아니다.
- `not_scanned`는 일부러 전체 목록으로 둔다(이슈 항목 6). LexAgent 앱(PR #314)은 `incomplete_only_other_titles`가 참일 때 `not_scanned.length + unscannable.length`로 읽지 못한 수를 센다. 목록을 줄이면 앱을 바꾸지 않는 한 이 수가 줄어든다. 그래서 statement에서만 사건명 단계별 건수로 줄여 쓴다.
- 리뷰 후속(986853d 리뷰):
  - 판시사항 극성: 긍정형이나 부정형으로 묻는 질문은 합헌으로 읽지 않는다. 대상은 "헌법에 합치되는지 / 부합하는지 / 정당화되는지 / 합헌인지 여부(소극)"(2002헌바104는 헌법불합치)와 "위반되지 않는지"다. 이런 행은 `unscannable` "주문 미제공"이 된다.
  - "…에 위반되는지 / 위배되는지 / 침해하는지 여부(소극)"(반하는지, 어긋나는지, 과잉형벌에 해당하는지 포함)만 합헌이나 기각으로 읽는다.
  - 판시사항 어디든 (적극)이 있으면 adverse다("여부" 뒤가 아니어도 같다).
  - 결정요지 검사에 "헌법에 위배된다", "헌법에 합치하지 아니한다", "침해한다", "위헌…결정", "위헌으로 선언", "…위반된다고 할 것이다"를 더했다. 다수의견 부분은 개별 의견("재판관 갑, 을의 반대의견", "[반대의견]")에서만 끝난다. "재판관 전원의 일치된 의견으로"는 다수의견 그 자체다.
  - 판시사항이 이 조문을 비교 대상으로만 언급하면("…와 비교하여", "…에 비하여", "…와 달리") 이 조문의 판단이 아니다. 이 경우 "주문 미제공"이다.
  - 항목 5의 제외 규칙은 다음 경우에 쓰지 않고 main 경로대로 처리한다: 주문에 범위("내지", "부터 … 까지")가 있거나, 조문을 지목하지 않은 adverse 주문이 있거나, 해석하지 못한 위헌 문구가 있을 때.
  - "등"으로 끝나는 3순위 사건명("…취소 등")은 비중 낮음에서 뺀다. 예: 2016헌마33("…취소 등")은 헌법재판소법 제68조 제1항 한정위헌이다.
  - statement는 "다른 조항 결정 N건(그중 다른 조항 위헌·헌법불합치·한정위헌 M건)…이 조문 자체에 대한 결정이 아닙니다"라고 쓴다. `decided_provision`은 앞의 "청구인 …의"를 뺀다(2021헌마1192).
  - 2026-12-16 실호출 재확인, 58개 조문 `max_scan` 8, main 65da8a8 대 이 브랜치:
    - adverse는 28 → 28이고, 조문마다 adverse 결정이 같다.
    - needs_review 4 → 1, incomplete 20 → 21, no_adverse 6 → 8이다.
  - "등" 예외의 효과:
    - 군형법 제92조의6은 `max_scan` 8에서 incomplete → no_adverse가 됐다. 읽지 못한 3건은 기소유예처분취소다.
    - 형법 제307조·제250조·제347조는 8에서 incomplete 그대로이고, 비중 낮은 행은 각각 7건·2건·4건이다.
    - 후보를 모두 읽으면 군형법 제92조의6과 형법 제307·250·347조 모두 no_adverse다.
  - 코퍼스 결과는 그대로다: 151건이 바뀌었고 모두 other_provision으로 바뀌었으며, adverse에서 바뀐 것은 0건이다.
- 2차 리뷰 후속(73bf200):
  - 결정요지의 주장·인용은 판단이 아니다. "침해한다고 / 침해한다는 / 침해한다거나"(2003헌마601), "침해하여 위헌이라고 볼 수 없다", 인용된 이전 "위헌결정"은 adverse 문구로 보지 않는다.
  - 결정요지의 다수의견 부분은 반대·별개·보충·소수 의견 표제나 "재판관 …의 위헌의견"(2016헌바361)에서만 끝난다. "재판관 N인의 합헌의견", "법정의견"(2021헌바329), "반대의견이 지적하는" 같은 언급에서는 끝나지 않는다.
  - 비교 규칙은 다른 조문이 질문의 주어일 때만 쓴다. "형법 제311조가 갑법 제5조와 비교하여 …"는 그대로 제311조에 대한 질문이다.
  - `not_scanned_by_title.no_review_title_etc`(추가)는 위헌심사 표시 없이 "등"으로 끝나는 3순위 행의 수다. 이 행은 비중 낮음이 아니고 결과 판정에 넣는다.
  - "(그중 다른 조항 위헌·헌법불합치·한정위헌 M건)"은 M이 1 이상일 때만 쓴다.
- `citation_verdicts`(실호출 18개: 공개 조문 11개, 민법 제839조의2, adverse 대조): 바뀐 것은 2건이다.
  - 형법 제311조는 `constitutional_needs_review`에서 `constitutional_incomplete`로 바뀌었고, 판정은 `ambiguous` 그대로다.
  - 민법 제839조의2는 `ambiguous`(`constitutional_needs_review`)에서 `verified`가 됐다.
  - adverse 판정과 사유는 모두 같다.
  - 재생 픽스처에서 민법 제839조의2 제3항 "3년"은 판정 `mismatch` 그대로이고 `constitutional_needs_review`만 빠졌다.

#### 판례 변경 데이터셋 v0.2: `manual` 상태, 확인 필요 등급, 근거 필드, 차단 목록(이슈 #132)
- `LEXLINK_OVERRULE_GRAPH`(#98)가 그래프 v0.2(legal-db ae7a799, edges.jsonl sha256 e3888690…, 1,088줄)를 읽음: 1,088줄 로드, 건너뜀 0(v0.1 코드는 1,085줄, `manual` 3줄을 조용히 건너뜀). `manual` 상태(paths `["manual"]`, method `manual:user_decision`, 근거 객체 `manual`)를 읽음. 그 밖의 모르는 상태는 여전히 건너뛰지만 값별로 세고 로드마다 한 번 경고함(이후 버전의 새 상태가 조용히 사라지지 않음).
- `single_source`·`manual` 간선은 `needs_check`(확인 필요) 등급. verified처럼 결론을 정하지 않음: verified 간선이 없으면 새 `dataset_check.status` `dataset_needs_check`(라이브가 변경을 찾았으면 `live_only`)와, 데이터셋에 검증되지 않은(단일 출처 또는 수동 판단) 간선이 있으니 원문을 확인하라는 `statement`를 냄. 이 경우의 `not_in_dataset`을 대신함(v0.1 파일에서 의도한 유일한 변화: 키×라이브 상태 3,309건 중 542건, 나머지는 main 65da8a8과 동일). `status`·`grade` 우선순위는 verified > conflict > needs_check: verified 간선은 그대로 결론을 정하고, conflict 간선이 확인 필요 간선과 섞여도 `conflict_in_dataset`을 유지하며 `needs_check_edges`·`statement`는 그대로 냄(v0.1·v0.2에 그렇게 섞인 키 없음).
- 더한 필드. `dataset_check`: `grade`(`verified`/`needs_check`/`conflict`/null), `needs_check_edges`, `statement`, `blocked_edges`. 간선마다 `grade`, `grade_reason`(`both_paths`/`declaration_only`/`reference_only`/`single_source`/`manual`/`conflict`), `edge_id`, `method`, `paths`, `tags`, 수동 간선은 `manual {by, decided_on, basis, basis_quote, basis_span, note}`(인용문처럼 길이 제한). legal-db 측정: 두 경로가 일치한 간선 72개는 모두 맞았고 선언 경로 단독은 24개 중 2개가 틀림. v0.2의 single_source는 선언 단독 138개, 참조 단독 112개라 `grade_reason`으로 나눔.
- `citation_verdicts`: verified 간선 없이 `needs_check_edges > 0`이고 라이브가 변경을 못 찾으면 `ambiguous` + 사유 `dataset_unverified_edge`(`overruled`가 되지 않음). 상태가 `conflict_in_dataset`이어도 같음. 라이브 확인이 실패하면 사유만 붙고 `unverifiable` 유지. conflict 간선만 있는 키는 여전히 판정을 바꾸지 않음(v0.1 의미; `ambiguous`로 하는 것은 후속 과제).
- 차단 목록: `LEXLINK_OVERRULE_GRAPH_BLOCK`이 `edge_id` 목록 텍스트 파일(한 줄에 하나, `#` 주석)을 가리킴. 목록의 줄은 로드에서 빼고 셈(`blocked_edges`, 목록이 없으면 null). 동결 파일은 고치지 않음. `utf-8-sig`로 읽고(BOM이 첫 ID를 가리지 않음), 주석이 아닌 줄은 모두 `ovr-` + 16자리 hex 하나여야 함. 설정했는데 읽을 수 없거나 형식이 틀리면(쉼표 목록, 따옴표, JSON 배열, 한 줄에 ID 둘) 숨기려던 간선을 내보내지 않도록 데이터셋을 끔. 그래프에 없는 목록 ID는 WARNING 로그. 설정했는데 ID가 하나도 없는 목록(빈 파일, 주석만, BOM만)도 WARNING(차단 없음). `quote_span`·`manual.basis_span`의 `start`·`end`는 bool이 아닌 정수일 때만 남기고 아니면 null, `field`는 문자열일 때만. 현재 대상: ovr-bb89a7e8827832a7(77다2427 → 4293민상30, 판결은 그 판례를 유지함), ovr-8724572e16820df3(85도1367 → 68도754, 구별했을 뿐). 서버용 파일은 사용자 승인 뒤 만듦.
- 2026-12-16 v0.2 라이브 확인(`prec_status`): 97누7820 라이브 `case_not_found`, `dataset_needs_check`(manual, 2007다27670). 77다268 라이브 `overruled_found`(78다58), 선언 단독 간선으로 `live_only`. 72누207 `agrees`(verified, 84누572). 65다1043(v0.2에서 제거) `not_in_dataset`. 추가 간선 81다카545 `live_only`(선언 단독, 88다카33619), 2002다36303·76다2476 `agrees`. 4293민상30·68도754: 차단 목록 없이 `dataset_needs_check`(선언 단독), 있으면 `not_in_dataset`(`blocked_edges` 2, 1,086줄 로드). 68도754의 `citation_verdicts`는 `ambiguous` → `verified`. 업스트림 호출 수 변화 없음(로컬 조회).
- 간선마다 `quote_span`도 실음(없으면 null). 수동 간선 3개의 `quote`는 종래 판결의 판례법 효력을 부정하는 문장이고, `manual.basis_quote`는 그 판결이 어느 것인지 특정하는 문장일 뿐임. 수동 간선이 있으면 `statement`에 tags에 따라 "판결문에 '변경·폐기' 표현 없음"(`wording_not_overrule`), "대상 목록이 '등'으로 열려 있음"(`list_open`)과 늘 "변호사 검토 전"을 덧붙임. 문구는 "데이터셋이 변경 판결로 추정한 것"으로 바꿈.
- `prec_status` 설명에 새 상태·`grade`·`statement`를 적음(2바이트 줄어듦). API_REFERENCE에 "판례 변경 데이터셋" 절, OPERATIONS에 두 환경변수를 더함.

#### `article_penalties`: 처벌 조건 강등 규칙 축소(이슈 #122)
- 호 단서의 `경우에만`이 조건 자체의 촉발 문구이면 대상 한정이 아닙니다. "다만, 고소가 있는 경우에만 공소를 제기할 수 있다", "…공정거래위원회가 고발하는 경우에만 …", "…피해자가 고소한 경우에만 …"은 다시 `asserted`입니다(고소·고발·고발을 요청·청구 + 있는/하는/한 + "경우에만 공소를 제기할 수 있다"). 그 밖의 `경우에만`은 그대로 강등합니다("협박의 경우에만 공소 제기에 피해자의 고소가 있어야 한다", "폭행의 경우에만 공소를 제기할 수 있다").
- 조건 본문 안의 예외 표지(그러하지 아니하다, 예외로 한다, 제외한다, 적용하지 아니한다)는 main처럼 모든 문형에서 강등합니다. 「형사소송법」 조항도 마찬가지입니다("「형사소송법」 제230조제1항은 적용하지 아니한다"도 후보. "제327조는 적용하지 아니한다"는 조건 자체를 없앨 수 있음). 단서 안의 표지는 바뀌지 않았습니다.
- 그 표지가 단서가 아니라 조건 본문에 있으면 후보 사유는 "대상 한정·예외 문구"입니다(이전: "단서에 대상 한정·예외 문구").
- 오프라인 확인: #112에서 강등한 합성 사례는 모두 여전히 후보입니다. 리뷰어 합성 152건(59 + 38 + 55) 중 asserted로 바뀌는 것은 위 촉발 문구 호 단서 3건뿐입니다. 저장 본문 204개 법률 sweep(21,569개 조문, 조건 350건)에서 `prosecution_conditions`·`penalties` 변화 0건.
- 후속(이번 변경 범위 밖):
  - "고소가 없어도 / 고소 없이도 공소를 제기할 수 있다" 같은 반대 문구를 직접 감지하지 못합니다(#122 전부터 asserted). 예외 표지 없이 조건을 좁히는 다른 문장도 같습니다("「형법」 제260조제1항은 피해자의 명시한 의사에 반하여도 공소를 제기할 수 있다", 제외하고 활용형 "제1항의 죄는 「형법」 제257조제1항은 제외하고 …").
  - 형사소송법 고소 절차 조항(제230조, 제232조) 배제는 후보로 둡니다. 정밀한 처리는 실제 사례가 나오면 다시 다룹니다(204개 법률 코퍼스에는 없음).

#### 검색 크기 제한 후속: `lstrm_rlt_jo_search` 쪽 나누기(이슈 #118), `aiSearch` 압축 행(이슈 #121)
- #118: `lstrm_rlt_jo_search`는 업스트림 `display`/`page`가 없고 행이 용어 하나 아래(`법령용어 → 연계법령`)에 중첩되어, #106 제한으로는 `raw_content`만 빠졌음("계약" 2,362,642자). 이제 선택 인자 `offset`(0부터)과 `limit`으로 도구가 중첩 목록을 직접 나눔(여러 용어면 업스트림 순서로 이어 셈, 업스트림 호출은 그대로 1회). 나눈 응답에는 `offset`, `rows_returned`, `rows_total`, `next`(`{offset, limit}` 또는 null)가 붙고 `raw_content`는 빠짐(모든 행을 담으므로, `raw_content_omitted: true`). offset이 끝을 넘으면 경고. 상한(45,000자)을 넘으면 들어가는 앞쪽 중첩 행만 남기고 `rows_omitted`, `next`(요청한 `limit`, 없으면 들어간 행 수), `warnings`의 한국어 한 줄로 알림. `offset`/`limit` 없이 22,000자 이하이면 바이트 단위로 그대로(운영 확인: "공정한이용"은 `request_id`만 빼면 origin/main과 같은 텍스트).
- #121: `aiSearch`는 업스트림이 `page`를 무시하므로(다시 확인: page=2도 1쪽 행) 상한으로 잘린 행을 받을 길이 없었음. 이제 행을 먼저 빼지 않음: 앞 `k`행은 전문을 두고 나머지는 압축 행(소관부처·공포번호·조문일련번호 같은 메타데이터 제외, 조문내용만 앞 60자 `조문내용_발췌`로 바꾸고 법령명·조문제목·ID 등 다른 필드는 이름과 값 그대로, `compact: true`)으로 바꾸며 들어가는 가장 큰 `k`를 고름. `rows_compacted`(실제로 돌려준 압축 행 수), `rows_omitted: 0`, `next: null`, 경고, `statement`로 알림. 경고는 압축한 범위(`k+1`~N번째)와 전문 조회 방법을 적음: `law_josub(mst=법령일련번호, jo=조문번호)`, 조문가지번호가 00이 아니면 jo는 "번호의가지번호". 모든 행을 압축해도 넘을 때만 뒤쪽 압축 행을 뺌(두 번째 경고, 그 행은 이 도구로 받을 수 없음, `rows_compacted`는 남은 행 수). 도구 설명에 쪽 나누기가 없음을 적음.
- 운영 데이터 전후(2026-12-16, 최종 텍스트 글자 수):
  - `lstrm_rlt_jo_search` "계약": 2,362,642자, 2,275행 -> 44,781자, 43행, `next {offset: 43, limit: 43}`. `next`를 따라 59회 호출(가장 큰 쪽 44,990자)로 2,275행을 모두 받았고 제한 없는 응답과 순서까지 같음. `offset=2270, limit=10`: 5,075자, 2,271~2,275번째 행, `next: null`. "선의": 46,647자(상한 초과인데 안 잘림) -> 44,135자.
  - `aiSearch` "뺑소니 처벌" display=30: 38,065 -> 38,065(30행 모두 전문, 압축 없음). display=100: 44,827자에 100행 중 34행(66행 받을 길 없음) -> 44,393자에 100행 모두 업스트림 순서(전문 8행, 압축 92행). 압축 행 3개를 `law_josub(mst, jo)`로 조회해 모두 ok, 발췌 앞부분이 조문에 있음. display=200: 200행 중 34행 -> 118행(모두 압축, 82행은 경고와 함께 뺌).
- 그대로: 도구 이름, `upstream_calls`(각 1), `size`(`lstrm_rlt_jo_search`는 `large` 유지, `notes`에 `offset`/`limit` 안내). tools/list 크기 상한 안(`aiSearch`의 `display`/`page` 줄과 `lstrm_rlt_jo_search` 설명을 줄임. `lstrm_rlt_search`, `dlytrm_rlt_search`, `jo_rlt_lstrm_search`는 서버가 넣어 주고 입력 스키마에 없는 `ctx`의 Args 줄을 뺌).

#### `law_service`/`eflaw_service`: 목차 보기를 22K 이내로(이슈 #119)
- `sections` 없이(그리고 `max_chars` 없는 `sections="brief"`로) 부르면 민법·상법이 약 25.8K자 목차 쪽으로 와 LexAgent의 24,000자 한도를 넘었고 `size_note`도 없었음(#106은 brief 보기를 뺐음). 이제 목차 쪽을 보내는 모양(pretty JSON, statement 포함)으로 재고, `LEXLINK_SEARCH_MAX_CHARS`(22,000)를 넘으면 쪽을 앞에서 끊음. 응답 앞(`statement` 다음)에 `size_note`를 붙여 담은 범위, 다음 호출(`sections="brief", offset=N`), 조문 하나는 `jo`, 본문은 `sections="full"`과 `offset`/`max_chars`를 안내함. 빠지는 항목 없음: `next_offset`, `truncated_detail`, 이어 받기로 모든 항목이 한 번씩 옴.
- 자동 보기의 이어 받기 안내를 `notice`, `lexlink_notice`, `statement`, `size_note` 모두 `sections="brief", offset=N`으로 바꿈. sections를 빼고 `offset`만 주면 목차가 아니라 조문단위 쪽이 오므로 예전 "이어 받기 offset=N"은 다른 보기로 이끌었음.
- 그대로인 것: 이미 22K 이내인 응답(형법 12,134자, 근로기준법 5,871자: `request_id` 외 main과 바이트 단위로 같음), `max_chars`를 준 호출, `jo` + brief, 한도를 끈 경우(`LEXLINK_SEARCH_MAX_CHARS=off`). 새 인자·도구 설명 변경 없음, upstream_calls 그대로.
- 2026-12-16 실측(기본 호출, 첫 쪽 / 쪽 수): `law_service` 민법 25,887 -> 21,990자(2쪽, 1,337항목 한 번씩), 상법 25,815 -> 21,991자; `eflaw_service` 민법 25,812 -> 21,989자, 상법 25,710 -> 22,000자.

#### `article_amendment_diff`: 한쪽 조회 실패 안내를 오류 코드에 맞춤(이슈 #120)
- 본문을 읽지 못한 쪽은 API_NOT_SUBSCRIBED 말고는 모두 "잠시 후 다시 시도하세요"를 받았고 업스트림 `hints`와 `oc_source`는 버려졌음. 이제 재시도 안내는 TIMEOUT과 UPSTREAM_ERROR에만 붙음. API_NOT_SUBSCRIBED와 `may_be_not_subscribed`인 UPSTREAM_HTML_ERROR는 신청 안내를 받음(뒤의 것은 업스트림 hints와 그 표시도 유지). 나머지 코드(OC_AUTH_FAILED: 서버 IP 등록, OC 확인)는 클라이언트의 hints와 `oc_source`를 그대로 넘김. 오류 코드와 `failed_side`는 그대로. 2026-12-16 잘못된 OC로 실측: 예전 "재시도" 안내, 지금 IP/OC 안내와 `oc_source: "server"`.

#### `law_service`/`eflaw_service`: `max_chars`·`jo`를 준 호출도 22K를 넘으면 `size_note`(이슈 #127)
- `jo`나 `offset`/`max_chars`를 준 호출은 최종 응답(pretty JSON)이 22,000자를 넘어도 `size_note`가 없었음. 이제 넘으면 앞(`statement` 다음)에 `size_note`를 붙여 크기와 다음 단계를 안내함: 쪽 나누기 호출은 더 작은 `max_chars`와 같은 `offset`, `jo` + `sections="brief"`는 sections를 빼고 `jo`만 주라고 안내함. 안내하는 `max_chars`는 추정이 아니라 실측값: 이 응답을 위해 이미 가져온 본문으로 그 값의 쪽을 다시 조립해(순수 함수: 도구를 다시 실행하지 않으므로 업스트림 호출·캐시 조회 없음) 21,000자 이하인지 확인하고, 넘으면 1,000까지 낮춰 다시 확인함. 첫 쪽은 부칙·별표를 예산 안에 들 때만 넣으므로 비례 추정은 맞지 않았음(리뷰: 형법 offset=0 34,907 -> 안내 10000 -> 33,258자). 1,000으로도 넘으면 `jo`로 조문을 하나씩 받으라고 안내함. 요청한 호출이므로 내용은 자르거나 바꾸지 않음. 22K 이내 응답은 바이트 단위로 그대로.
- 키 순서: 안내가 붙은 응답은 `statement`, `size_note`로 시작함. `jo` 응답에서는 원래 `statement`가 `status`/`request_id`/`upstream_type` 뒤에 있었음(예: 22K를 넘는 `jo` + `sections="brief"`). 다른 키 순서는 그대로.
- 2026-12-16 실측: `law_service(mst=284389, jo="000300", sections="brief")` 32,695 -> 32,820자(+ `size_note`; `jo`만 주면 5,595자), `law_service(mst=284415, sections="brief", offset=100, max_chars=24000)` 30,487 -> 30,616자(안내한 `max_chars=15000`: 19,890자), `law_service(mst=284415, offset=0, max_chars=8000)` 26,908 -> 27,034자(안내한 `max_chars=6000`: 20,288자). 안내를 한 번 따르면(2026-12-17 재측정): 형법(law/eflaw), 개인정보 보호법, 근로기준법, 민사소송법, 지방세법(offset 0/10/60/200, max_chars 8000~24000, sections 생략/brief/full)에서 안내가 붙은 193쪽 모두 21,000자 이하, 민법·상법·형법 160개 체인 모두 이하(최대 20,998자). 안내값은 그 쪽에만 맞춘 것이며, 다음 쪽(`next_offset`)은 넘으면 각자 `size_note`를 따름. 업스트림 호출·HTTP 요청·캐시 적중/실패 수는 캐시를 끈 경우에도 일반 호출과 같음.

#### 법령명 조회 실패 안내를 오류 코드에 맞춤(이슈 #128)
- `article_amendment_diff` 기준일 모드에서 법령명 해석이 실패하면(`_upstream_failure_response`) OC_AUTH_FAILED에도 "잠시 후 다시 시도하세요"를 붙이고 `oc_source`와 클라이언트 hints를 버렸음. #120과 같은 규칙(공용 `failure_guidance`)으로 바꿈: 재시도 안내는 TIMEOUT과 UPSTREAM_ERROR에만, API_NOT_SUBSCRIBED나 `may_be_not_subscribed`는 목록 API 신청 안내, 나머지는 클라이언트 hints와 `oc_source`(hints가 없으면 OC·API 신청 확인 안내). 같은 함수를 쓰는 `law_as_of`, `law_amendment_summary` 등 법령명·연혁 조회 실패도 같음. 오류 코드, 메시지, `failed_sources`는 그대로.
- 2026-12-16 잘못된 `oc` 인자로 실측(`article_amendment_diff(law_name="근로기준법", as_of_old="20250101", as_of_new="20261215", article=2)`): 예전 재시도 안내와 `oc_source` 없음, 지금 서버 IP/OC 안내와 `oc_source: "server"`.

#### `article_penalties`: 기준일 없는 조회도 굵은 선 별표 표를 읽음(이슈 #126)
- 결정(2026-12-16, 사용자): #124가 기준일 조회에만 켠 표 읽기(굵은 선·섞인 선의 `normalize_box`, "법조문" 근거 열, 앞 쪽에서 이어진 표)를 현행 경로에도 쓴다. 굵은 선으로 그린 현행 별표는 표 0개로 읽혀 링크와 "확인 필요"만 나갔다: 도로교통법 시행령 별표 6, 정보통신망법 시행령 별표 9, 국민건강증진법 시행령 별표 5, 건축법 시행령 별표 16, 건설산업기본법 시행령 별표 7, 물환경보전법 시행령 별표 18, 전기사업법 시행령 별표 4.
- 굵은 선 표는 행을 구분선이 아니라 빈 줄로 나눈다. 빈 줄 뒤에 행 번호 없는 줄이 이미 금액·근거가 있는 칸에 금액·근거를 또 보태면 그 표는 읽지 않는다(두 행이 붙어 "300300"이 됨). 실제로 찾은 한 줄(정보통신망법 시행령 별표 9의 "푸 법 제64조제3항…", "."가 빠짐)은 바로 다음 순서의 번호("투." 다음 "푸")이고 빈 줄로 떨어져 있으며 그 줄에 자기 금액과 근거가 있고 표 뒤쪽에 "푸."가 없을 때만 따로 행으로 읽고, 번호는 원문대로("푸") 둔다.
- 바뀐 현행 출력(main 65da8a8 대 이 브랜치): 333개 질의(2026-12-16 녹화 재생)에서 2건(정보통신망법 제44조의7, 표기 두 가지: `fine_schedule` 0 → 1행, 파. 300/600/1,000만원; "표를 확실하게 읽지 못해" 경고 대신 일반기준·비고 안내)이 바뀌고, 저장한 법 본문 204개(조문 21,569개, `find_penalties`)는 바뀌지 않는다. 녹화본과 현행 시행령 본문의 과태료 별표 50개 중 6개가 "읽지 못함"에서 읽음으로 바뀌고((별표, 조문) 109쌍, 모두 합쳐 0 → 152행), 전에 읽던 표는 하나도 바뀌지 않는다. 도로교통법 시행령 별표 6은 목 전체에 공통인 "1) 승합 2) 승용 3) 이륜" 금액 목록을 놓을 수 없어 계속 읽지 않는다(#130 리뷰 M1). 바뀐 모든 행의 모든 금액이 그 행 원문 줄의 빈 줄로 나뉜 한 덩어리 안 자기 열에 있음을 따로 칸을 나눠 확인했다(예외 0).
#### `annex_as_of`·`article_penalties(as_of)` 후속(이슈 #129)
- 낡은 단계 시행본을 고르면 `article_penalties(as_of)`도 "확인 필요" 경고를 준다(법·시행령 모두; 성폭력처벌법 제42조, 2014-01-01). 나중에 공포되어 이미 시행 중이던 판은 law_as_of의 `announcement_order_inversion` 규칙 하나로 정한다(고른 시행일 전에 시행된 판 중 (공포일자, 공포번호)가 가장 늦은 판). annex_as_of와 article_penalties는 (공포일자, 시행일)로 골라 law_as_of가 138754라 할 때 138766이라 했다. 단계 시행 MST의 뒤 시행일일 때만 알리는 것은 그대로다.
- `article_penalties(as_of)`도 law_as_of·annex_as_of처럼 같은 이름의 이전 법령ID를 따라간다(이름 입력만; 근로기준법 1997-03-13 전은 법령ID 001769): `same_name_predecessor`, 경고, same_name_laws에 현행 법령ID. 최신순 이름 검색 쪽에는 이전 법령ID가 거의 없어 첫 판 시행일 전으로 좁힌 검색 1회를 쓰며 모두 5회다(그날 별표는 평소의 "호출 상한" 경고와 함께 건너뜀). 상한 안에서 못 하면 `CALL_BUDGET`과 law_as_of가 주는 법령ID로 다시 호출하라는 안내. annex_as_of와 같은 helper를 쓴다.
- 기준일 조회의 `same_name_laws`: 최신순 쪽에는 같은 이름의 이전 법령ID 행이 없을 수 있다(근로기준법 001769, 방송법 014463). 그 쪽이 꽉 찼으면 호출이 남을 때 기본(이름순) 검색 1회로 채우고, 남지 않으면 확인하지 못했다고 적는다("호출 상한 때문에 확인하지 못했습니다"). 과태료와 별표를 읽으면 5회를 다 쓰므로 그런 응답은 이 안내를 받는다.
- 등록되지 않은 "<등록 약칭> 시행령/시행규칙"(정보통신망법 시행령, 성폭력처벌법 시행령, 집시법 시행령): 검색이 이름을 바꿔 주는 것은 약칭을 이미 배운 뒤(캐시가 데워진 뒤)뿐이다. 이제 캐시가 비어도 첫 검색 직후 약칭의 정식 법령명에서 시행령명을 만들어(약칭 조회 1회) annex_as_of가 5회 안에 푼다(측정: 빈 캐시 5회, 데워진 캐시 3회). 판·행·경고는 어느 쪽이든 같다.
- 문구: 기준일에 이미 폐지된 이전 법령ID는 "시행 중이었습니다"가 아니라 "도 그날 이미 폐지된 뒤였습니다"(방송법, 1985-01-01). 고른 판이 이전 법령의 것이면 `ANNEX_NOT_FOUND`가 그 법령ID를 밝힌다(방송법, 1975-01-01; 오류에 `same_name_predecessor`도). 첫 판 전이면 법령구분·소관부처가 다른 같은 이름 법령이 시행 중이었을 때 "시행 중이지 않았습니다"로 끝내지 않고 그 법령ID를 적는다(해양수산부와 그 소속기관 직제 시행규칙, 2000-01-01: 008676, 농림수산식품부령). 이미 폐지된 이전 법령ID를 말할 때는 "현행"을 쓰지 않는다. 약칭을 해석한 호출이 `CALL_BUDGET`으로 끝나면 정식 법령명(알면 그 이름)으로 다시 호출하라는 안내를 붙인다.
#### 기준일 시점 별표: `annex_as_of`, `article_penalties(as_of)` (이슈 #124)
- 이유: 과거 기준일의 시행령 별표(과태료 표)를 읽을 수 없었고 `article_penalties`는 현행 별표만 읽었다(KR-FeatureCheck D2: 개정 전 기준일 0/15).
- law.go.kr이 주는 것(2026-12-16 측정): (MST, 시행일) 하나의 본문 전체(`lawService target=eflaw`, MST + efYd)에 그 버전의 별표가 모두 텍스트(`별표단위.별표내용`)와 `별표시행일자`, PDF/HWP 링크로 들어 있다(근로기준법 시행령은 1954년본까지). 오래된 표는 굵은 선·섞인 선(┏━┯┓ ┃ ┠─┼┨ ┗━┷┛)으로 그려져 있어(근로기준법 시행령 별표 7은 2020년까지, 도로교통법 시행령 별표 6·정보통신망법 시행령 별표 9는 지금도) 표 읽기가 보지 못했다. 법령명 검색은 그 이름의 행만 주고(이름이 바뀌어도 법령ID는 같음: 물환경보전법 시행령은 93판 중 33판), 한 이름이 연혁의 두 구간에 걸쳐 쓰이기도 한다(시설물의 안전 및 유지관리에 관한 특별법 시행령).
- 새 도구 `annex_as_of(law_name, annex_no, as_of, annex_branch, view, article, offset)`: 법령ID 연혁에서 law_as_of와 같은 규칙(시행일 <= D 중 가장 늦은 것, 단계 시행 MST는 그 시행일 본문)으로 D에 시행 중이던 버전을 골라(법령명은 법령ID를 찾는 데만 쓰므로 이름과 법령ID가 늘 같은 판을 고름, 같은 이름의 이전 법령ID는 law_as_of처럼 이름 입력일 때 `same_name_predecessor`로 따라감) 그 버전의 별표를 준다. 위반행위 | 근거 | 차수별 금액 표를 확실하게 읽으면 `rows`, 아니면 원문 줄(`text`). `version`, `in_force_period`, `staged`, `promulgated_not_yet_effective`, `not_yet_effective_today`, 별표의 `annex_effective_date`, `pdf_url`/`file_url`, 버전 `source_url`을 밝힌다. 텍스트가 없는 별표(이미지·HWP·PDF만)는 `text_available: false`와 링크를 주고 현행 표로 대신하지 않는다. 본문 시행일자가 요청한 시행일과 다르면 오류(`BODY_EFFECTIVE_DATE_MISMATCH`), 번호가 없으면 그 버전의 별표 목록과 함께 `ANNEX_NOT_FOUND`, 첫 버전 전·폐지 후는 `in_force: false`. 응답은 약 22,000자 이내(`next_offset`). 정책: `law_history`, `derived`, `upstream_calls` 5이며 논리 요청 상한으로 강제한다(`CALL_BUDGET`, `article_amendment_diff`와 같음). 보통 3회(법령명 검색, 상한이 남기는 쪽만큼 법령ID 연혁 최신순, 본문), 이전 법령ID를 따라가면 +2.
- `article_penalties`에 `as_of` 추가: 법(벌칙)·시행령·과태료 별표를 D에 시행 중이던 버전으로 읽고, statement 앞에 기준일과 쓴 버전을 적으며 `versions_used`에 준다(단계 시행·시행 전 표시). 법과 시행령 모두 법령ID 연혁으로 고르고, 시행령의 법령ID는 법의 법령명 검색 쪽("<법> 시행령" 행도 나옴)에서 얻어 보통 5회(법 이름 검색, 법 연혁, 법 본문, 시행령 연혁, 시행령 본문)다. 법 연혁은 상한이 남기는 쪽까지 읽고, 시행령에 남는 호출이 없으면 별표를 건너뛰고 "확인 필요"로 알린다(현행 별표로 대신하지 않음). `as_of`가 없으면 응답은 그대로다.
- 2a39f84·eb0f695 검증: 법령명 검색 행으로는 판을 고르지 않는다(이름이 바뀐 법령은 중간이 비고, 한 이름이 두 구간에 쓰이면 그 사이를 볼 수 없음: 시설물의 안전 및 유지관리에 관한 특별법 시행령 2018-06-01이 전부개정 전 별표를 냈음). statement는 기준일의 법령명으로 쓰고("수질 및 수생태계 보전에 관한 법률(현재 물환경보전법)"), 단계 시행 MST면 밝힌다("단계 시행 MST(시행일 20180118·20190314)의 20180118 본문": law_as_of 규칙은 나열된 (MST, 시행일)을 고르며 그 MST의 뒤 시행일에 문구가 바뀌어도 같다. 고른 판이 단계 시행 MST의 뒤 시행일이고 그보다 나중에 공포된 판이 이미 시행 중이었으면 `announced_later_in_force`와 경고로 낡은 단계 시행본일 수 있다고 알린다). 그 법령ID의 첫 판이 기준일 뒤면 law_as_of처럼 같은 이름의 이전 법령ID를 따라간다(`same_name_predecessor`, 법령명 검색 쪽에 그 행이 있으면 추가 호출 없음, 없으면 검색 1회). `article_penalties(as_of)`는 논리 요청 상한 5(`CALL_BUDGET`) 안에서 돌며 이때 `upstream_calls`는 논리 요청 수다. 삭제된 별표(제목 "삭제 <날짜>")는 텍스트 없음이 아니라 `annex.deleted: true`, 제목의 HTML 엔티티는 풀고, 번호 없는 별표는 "별표"로 쓰며, 한 별표의 표마다 열·단위가 다르면 경고한다(`table.columns`는 첫 표 값).
- 기준일 조회(annex_as_of, as_of를 준 article_penalties)에서만: 굵은 선·섞인 선을 가는 선으로 한 글자씩 바꿔 읽고(`normalize_box`; `source_lines`·`header_lines`는 원문 줄 그대로), "해당 법조문" 열도 근거 열로 보며, 앞 쪽에서 이어진 표가 하위 행("1)")으로 시작하면 다음 "2)"를 그 하위 행이 아닌 같은 단계 행으로 읽는다. 현행 경로(`as_of` 없음)는 이를 쓰지 않아 응답이 바뀌지 않는다.
- 리뷰 M1/M1b(모든 경로의 표 읽기): 금액을 확실하게 놓을 수 없는 표는 읽지 않는다(링크와 "확인 필요"). 행과 그 하위 행이 둘 다 금액을 가지거나, 하위 행 일부만 금액을 가지거나(삭제된 하위 행, 금액이 있는 하위 행 아래의 하위 행은 예외), 한 금액 칸의 "N)" 목록이 1)부터 이어지지 않을 때다(도로교통법 시행령 별표 6: 목 전체에 공통인 "1) 승합 2) 승용 3) 이륜" 목록이 앞 목들의 줄에 걸쳐 있어 4의2의 나.가 "3) 이륜자동차등: 5만원"만 냈음). 이미 완결된 금액("100", "1,000", "200만원")에 숫자로 시작하는 줄이 붙거나 완결된 근거("법 제90조")에 다른 "법 제…"가 붙어도 읽지 않는다("100150"; 줄바꿈된 "1,0"+"00"은 그대로 잇는다). "1의2." 같은 번호도 행 번호로 읽는다. 단계는 번호 모양으로 정한다(번호 행 아래 "가."가 "1)"보다 위, 그다음 "가)", "(1)": 식품위생법 시행령 별표 2(2015)는 읽고, "2." › 금액 있는 "가." › 금액 있는 "1)"은 읽지 않음). 띄어 쓰지 않은 "1)승합" 목록도 목록으로 보고, "삭제"만 있거나 "삭제 <날짜>"인 하위 행만 삭제된 행으로 본다. 과태료 별표 50개 sweep에서 기준일 없는 경로의 읽기는 하나도 바뀌지 않았다.

#### `law_constitutional_check`: 다른 법령 사건명의 후보(이슈 #110), 귀속 규칙 후속(이슈 #115)
- #110, false clean: 구문 검색 행 중 사건명에 질의 법령이 있는 행만 읽었음. 2024헌바22(2026-03-26)는 사건명이 "감염병의 예방 및 관리에 관한 법률 제49조 제1항 제2호 등 위헌소원"이지만 주문 1항이 집회 및 시위에 관한 법률 제22조 제2항 헌법불합치여서 `law_constitutional_check(집회 및 시위에 관한 법률, 22)`가 `no_adverse_decision_in_searched_set`이었음. 이제 따옴표 구문 목록의 나머지 행(사건명에 법령명이 없거나 다른 법령만 있는 행)을 세 번째 후보 단계로 두고, 기존 두 단계 다음에 `max_scan` 안에서 읽으며, 주문이나 심판대상조문에 조문이 있을 때만 남김. 어느 단계든 읽지 못한 후보가 있으면 `incomplete_search`이고, statement에 "후보 N건 중 읽은 결정 M건, 읽지 못한 후보 K건"을 씀.
- 목록 행에는 주문·요약·심판대상조문이 없음(키: id, 사건명, 사건번호, 종국일자, 링크, 일련번호). 호출 없이 쓸 수 있는 신호만 씀: 사건번호가 헌사(가처분 등 신청)·헌나(탄핵)·헌다(정당해산)·헌라(권한쟁의)인 행은 법률 위헌 판단이 없으므로 빼고(`searched_scope.excluded_non_statute_cases`), 새 단계 안에서는 사건명으로 순서를 정함(같은 조문 번호, 예: 옛 법령명 "공직선거및선거부정방지법 제93조" → "등"이 있거나 조문이 없는 위헌소원·위헌확인 → 다른 법령 조문 하나 → 기소유예처분취소 같은 그 밖의 사건).
- `searched_scope`에 `other_title_rows_from_phrase_search`, `other_title_rows_not_scanned`, `excluded_non_statute_cases`, `candidates`를 더함. 같은 주문의 다른 법령 조문은 여전히 adverse가 되지 않음(2024헌바22의 감염병예방법 제22조는 `instrument_unsure` 검토; 실제로는 그 구문 검색에 행이 없음).
- 정책 그대로: upstream_calls 통상 10·최대 16(법령명 1~3 + 검색 1 + `max_scan` 기본 8·최대 12). 2026-12-15 실측 50개 조문(rv107e의 adverse 43개 + 7개), main 706d354 대 이 브랜치: 기본 `max_scan` 합계 306 → 356회, 조문당 최대 둘 다 10회; `max_scan=12` 362 → 440회, 최대 둘 다 14회. main이 찾은 adverse 결정은 두 설정 모두 그대로 찾음. 집시법 제22조는 이제 adverse(2024헌바22 헌법불합치). 기본 설정의 상태: adverse 26 → 27, 결과 없음 12 → 7, 불완전 9 → 12, 검토 필요 1 → 2. 새로 불완전: 형법 제10조(다른 법령 사건명 미독 24건), 형법 제250조(21건), 군형법 제92조의6(기소유예처분취소 미독 3건; `max_scan=12`면 결과 없음). 새로 검토 필요: 민법 제839조의2(2016헌마54는 업스트림 전문이 비어 있고 심판대상조문이 민법 제839조의2를 인용; 96헌바14는 그 조문을 인용한 상속세법 문구를 위헌으로 판단, 안쪽 언급). `citation_verdicts`(max_scan 12)는 이런 인용에 `constitutional_needs_review`·`constitutional_incomplete`를 붙임. 재생 픽스처에 새로 읽는 헌재 본문 16건(주문 부분만)을 더함.
- #115, 합성 주문의 false adverse 2건(788건 실측 코퍼스에는 이 형태 없음): 을/를/이/가로 연 설명은 이제 주어 자신의 "부분"+구분자에서만 닫힘(따옴표나 "제3조의 ‘영업’ 부분"으로는 닫히지 않음). "갑법 제5조가 ‘제3조’, 제4조를 위반한 자에게 적용되는 부분은 헌법에 위반된다"의 제4조는 안쪽 언급(검토, adverse 아님). "같은 영 제N조"는 질의한 시행령 이름이 주문에 있을 때만 그 시행령 조문("을법 시행령 제2조는 …. 같은 영 제3조는 헌법에 위반된다"를 갑법 시행령 제3조로 질의: `instrument_unsure` 검토).
- #115 보수적 항목 중 고친 것: 되짚기("같은 법", "위 법률", "같은 영")는 문장을 넘어 앞 법령을 이어 받음("1. 을법 제5조 … 2. 같은 법 제6조"는 을법; 91헌가1 "2. 위 법률 제31조"는 그대로 구 지방세법). 따옴표 안의 표지가 같은 따옴표 안 조문을 가리키면("‘부칙 제3조에 따른’ 부분, 제9조", "‘을법 제3조에 따른’") 그 따옴표 안에서만 효력. "심판청구 중 갑법 제5조에 관한 부분"은 주어(중이 청구를 나눔). "헌법에 위반된다고 할 것이다"는 위헌(한정어 뒤면 한정위헌). "부분ㆍ제7조"는 새 주어. "갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다"에서는 다시 쓴 제5조만 주어(제3조는 안쪽 언급; 같은 조문을 설명하고 다시 쓴 96헌마172는 그대로 한정위헌).
- #115 그대로 둔 것(모두 검토로 나오며 false adverse·false clean 아님): 같은 번호의 다른 법률 위헌과 이 법률 합헌("갑법 제5조는 위헌. 을법 제5조는 합헌"을 을법 제5조로 질의)은 옛 이름의 같은 법률일 수 있어 `other_law` 검토로 둠. "중 A, 제9조"(N5)는 안쪽 언급으로 둠(닫으면 "중 형법 제129조, 제130조에 관한 부분"도 닫힘). 한정위헌·한정합헌 글자 판단(N9)은 그대로(코퍼스에 글자 그대로의 주문 없음).
- 코퍼스 대조(실측 주문 788건, 검증자 cmp.py·sweep.py, main 706d354 대 이 브랜치): 바뀐 결정 0건(분류 기준), adverse→clean 0건.
- 검증 후속: 주문 부분이 없고 심판대상조문도 빈 2·3단계 후보(형법 제43조의 2003헌마127, 실측)는 무관한 결정으로 빠져 깨끗한 결과가 되었음. 이제 `unscannable`(`reason` "주문·심판대상조문 없음")이며 결과는 `incomplete_search`. #115 규칙(열린 을/를/이/가 설명, 한정 문구의 다시 쓴 주어, "부분, 제N조에 관한 부분")으로만 안쪽 언급이 된 adverse 결과는 그 조문 자신의 합헌 옆에서도 검토(`inner_reference`)이며 깨끗한 결과가 되지 않음. "위반된다고 할 것"은 "…할 것이다·것이므로·것이나"일 때만 결과("할 것은 아니다", "할 것인지 여부"는 아님). "중 제3조에 관한 부분ㆍ제4조에 관한 부분"(","·"및"도)은 한 설명(제4조는 안쪽 언급; "부분ㆍ제7조 중 ‘B’ 부분"은 그대로 새 주어). 질의한 시행령 뒤의 "같은 법 제N조"는 `instrument_unsure`(문장을 넘어도). 공백 두 칸의 "심판청구  중"도 부분 표지가 아님. 불완전 statement는 "후보 N건 중 읽은 후보 R건(이 조문을 다룬 결정 M건), 읽지 못한 후보 K건"(읽고 뺀 후보도 읽은 것으로 셈). 읽지 못한 후보가 모두 다른 법령(또는 법령명 없는) 사건명 행이면 `searched_scope.incomplete_only_other_titles`가 참이고, `citation_verdicts`는 `constitutional_incomplete` 옆에 `constitutional_incomplete_other_titles`를 더함(판정은 그대로). 코퍼스 main 706d354·1f0ab29 대비 바뀐 결정 0건.
- 최종 검증 후속: "헌법에 위반된다고 할 것"은 "…할 것이다"·"…할 것이므로"일 때만 결과. 다른 이어짐("할 것이나 … 기각/각하/선언할 수 없다", "할 것이고,", "할 것이지만", "할 것인바", "할 것은 아니다", "할 것인지")은 그 주어에 새 검토 코드 `hedged_holding`(outcome "불명")이며 adverse도 깨끗한 결과도 아니고 다음 절의 결과를 물려받지 않음. 질의 법령을 적은 따옴표 뒤의 단독 조문을 앞의 시행령 조문으로 넘기지 않음("갑법 시행령 제3조 중 ‘갑법 제5조’ 부분 및 제7조"의 제7조는 `instrument_unsure`; main은 갑법 제7조, 83c7113은 시행령 조문으로 읽었음). 주문 부분이 없을 때 참조조문·결정요지에 조문이 있는 2·3단계 후보는 남김(`outcome_unknown` 검토), 없으면 쓸 수 없는 후보. statement와 `not_scanned` 주의문은 같은 셈을 씀: "후보 N건 중 읽은 후보 R건(이 조문을 다룬 결정 M건, 쓸 수 없는 후보 U건), 읽지 못한 후보 K건"(쓸 수 없는 후보는 읽었으나 쓸 수 없는 것). 코퍼스 main·1f0ab29·1a8bffe 대비 바뀐 결정 0건.
- 3차 검증 후속: 한 따옴표 안에서 질의 법령이 둘째 표지여도 따옴표 검사가 적용됨("갑법 시행령 제3조 중 ‘을법 제6조 및 갑법 제5조’ 부분 및 제7조"의 제7조는 `instrument_unsure` 검토; 9be4753은 시행령 조문으로 읽어 깨끗한 결과). "중 … 부분" 설명 안의 표지는 다음 주어 항목의 범위를 정하지 않음("갑법 제5조 중 갑법 시행령 제5조 제1항에 관한 부분ㆍ제7조"는 갑법 제7조). 설명 뒤의 범위는 설명 앞이 이 법령·다른 법령이면 그대로, 아니면 unsure. 앞에 표지가 없던 따옴표·설명을 벗어나면 "범위 없음"을 유지해 뒤의 되짚기가 앞 문장에서 이어 받은 범위를 씀("1. 을법 제2조 …. 2. 제3조 중 ‘갑법 제5조’ 부분 및 같은 법 제6조"는 을법, `other_law` 검토; 9be4753은 기본값으로 이 법령). 주문 부분이 없거나, 주문에 조문은 없지만 adverse·판단 보류 결과가 있을 때("위 법률조항은 헌법에 위반된다") 참조조문·결정요지에 조문이 있는 2·3단계 후보는 남김(`outcome_unknown`·`adverse_unattributed` 검토). 조문도 그런 결과도 없는 주문은 예전처럼 뺌: 참조조문에 조문이 있는 기소유예처분 취소 결정(군형법 제92조의6의 2017헌마1033, 의료법 제56조의 2011헌마651, 의료법 제91조의 2009헌마205)은 검토가 아님. 분명히 해가 없는 주문만 이런 후보를 뺌: 인식한 결과 밖에 위헌·헌법·합치·효력 토큰이 남으면("헌법에 위배된다", "위헌이다", "헌법불합치 결정을 선고한다", "효력을 상실한다", "헌 법에 위반된다") `outcome_unknown` 검토로 남김(c9b52c4는 깨끗한 결과로 뺐음). 절차 명칭("위헌법률심판제청", "위헌확인", "위헌소원", "헌법소원", "헌법재판소")은 토큰이 아니며, 이 대체 검토는 참조조문·결정요지로 남긴 후보에만 적용(1단계 "이 사건 위헌법률심판제청을 각하한다", 국가배상법 제2조의 2022헌가21은 그대로 깨끗한 각하). 이 대체 검토는 모든 단계에 적용(1단계나 심판대상조문으로 남긴 행의 "위 법률조항은 위헌이다. 나머지 심판청구를 기각한다"가 깨끗한 기각이었음). 동사형 "위헌확인한다"·"위헌 확인한다"는 토큰, 명사 "위헌확인"은 아님. 후속(이번 변경 밖): 조문 없는 "…부분 이외에는 헌법에 위반되지 아니한다"(`except_part`)는 다른 합헌 주문처럼 뺌; 토큰 검사는 "제N조"가 없는 주문에만 적용("헌법재판소법 제47조 제2항에 따라 위 법률조항은 효력을 상실한다"는 뺌); 토큰이 없는 문형은 여전히 읽지 못함: 한자("憲法에 違反된다", "違憲이다"), "…청구를 인용한다", "무효로 한다", "실효된다", "위반되지 아니한다고 볼 수 없다". 읽은 수에 "관련 없는 후보 D건"을 더해 합계가 맞음.
- 3차 검증 후속, 안쪽 adverse 결과를 가리지 않음: 조문에 안쪽 언급으로만 닿는 adverse(또는 판단 보류) 결과는, 그 조문 자신의 adverse 아닌 결과 옆에서도 안쪽 언급이 된 이유와 상관없이 검토(`inner_reference`)(전에는 #115 규칙으로 안쪽 언급이 된 때만; 최종 검증에서 그대로 두었던 "부분ㆍ제N조 자신의 합헌" 형태도 이제 검토). 실제 결정 1건이 바뀜(깨끗한 결과 → 검토): 2024헌바22의 집시법 제6조(그 자체는 합헌이며, 헌법불합치 주문 "제22조 제2항 중 제6조 제1항 본문 가운데 ‘옥외집회’에 관한 부분" 안에 있음).

#### display 100 미만 XML 검색 쪽 (이슈 #111)
- 업스트림이 아니라 LexLink 결함: 다시 정렬하는 검색 도구의 over-fetch 창(`run_ranked_paging`)이 업스트림에 `numOfRows=100`으로 100행을 요청하면서 `display=100`은 JSON에만 붙였음. 업스트림은 두 형식 모두 `display`로 쪽 크기를 정하므로 XML 창 쪽은 호출자의 display 그대로 오고, 그것을 100행으로 보고 잘랐음: `law_search` "시행령" XML display=33 page=2는 빈 결과, display=10 page=11은 11~20행, display=60 page=3은 81~120행. 이제 XML에도 `display=100`을 보냄.
- 동작 변경: `display` 100 미만 XML 응답도 JSON처럼 첫 100행 창에서 관련도 순으로 정렬되고 같은 방식으로 쪽을 나눔. 2026-12-15 `law`, `eflaw`, `elaw`, `admrul`, `ordin_search`에서 (display, page) (7,1) (7,40) (10,11) (33,1) (33,2) (50,3) (60,3) (97,3) (99,2) (99,3)의 XML·JSON 행 집합이 같음을 확인.

#### 검색 도구: 응답 크기 제한 (이슈 #106)
- 이유: `display=100` 검색은 들여쓰기 JSON으로 60,000~320,000자였고(`prec_search` "자주점유" `search=2`: 96,469자), 범용 MCP 클라이언트는 이를 그대로 읽지 못합니다. Claude Code는 약 50,000자를 넘는 도구 결과를 파일로 뺍니다. (LexAgent 앱은 이유가 아닙니다. 앱은 `ranked_data`(없으면 파싱한 `raw_content`, 그것도 없으면 응답 전체)를 링크 없이 압축 직렬화해 24,000자에서 자릅니다. `ranked_data`가 있는 도구는 아래 중복을 본 적이 없고 `size_note`·`next`·`statement`도 받지 않습니다. `parsed_data`만 있는 도구는 `raw_content`가 빠지면 응답 전체로 넘어가므로 그때는 받습니다.)
- 크기 원인(2026-12-15 측정): 같은 행이 두 번 실림. 96,469자 중 `raw_content`(업스트림 JSON을 이스케이프한 문자열) 53,938자, `ranked_data`(들여쓰기) 39,024자. 행마다 상세 링크(62자)와 사건명이 가장 큼. 다른 검색 도구도 `display=100`에서 같은 모양: `law_search` "법" 119,546자, `expc_search` 93,162자, `elaw_search` 99,214자, `aiSearch` 321,952자(행마다 조문 전문).
- 최종 텍스트 기준 두 단계, 모든 `*_search`와 `aiSearch`에 `SLIM_RESPONSE`와 무관하게 적용:
  - `LEXLINK_SEARCH_MAX_CHARS`(기본 22,000): 이하이면 바이트 단위로 그대로. 넘으면 `ranked_data`/`parsed_data`에 같은 행이 있는 `raw_content`(와 그것을 설명하는 `id_note`, 자치법규 ID 안내는 남김)를 빼고 `raw_content_omitted: true`와 한국어 `size_note`를 붙임. 행 손실 없음. 상한만 켜도 행을 자르기 전에 중복 `raw_content`를 먼저 뺌. `duplicate_groups`가 있는 `prec_search`에서는 묶인 행이 요약 필드만 남는다고 `size_note`에 적음.
  - `LEXLINK_SEARCH_HARD_MAX_CHARS`(기본 45,000, 약 50,000자 파일 빼기 아래): 그래도 넘을 때만 뒤쪽 행을 뺌(`display`가 있는 도구, 앞 N행은 도구 순서 그대로. 행이 `raw_content`에만 있으면(순위 없는 `elaw_search` 등) 그 JSON 문자열 안에서 자르고 `raw_content_partial`). 잘림은 `warnings`(LexAgent 같은 클라이언트가 모델에 전달하는 필드)와 `rows_returned`, `rows_omitted`, `total_count`, `next`(`{page, display}`, 정확한 경계가 없으면 `overlap_rows`), `size_note`로 알림. `statement`는 다시 만들고 `duplicate_groups`, `date_warning_rows`, `rows_before_grouping`, `case_type_filter.rows_after_filter`는 남은 행에 맞춤. `ranked_data.display/numOfRows`는 요청 값 그대로. 쪽 계산은 도구가 실제로 준 display를 씀(`law_search`, `ordin_search`, `lnkLs_search`는 100 초과도 그대로, `display_capped` 경고면 100).
  - `next`가 행을 건너뛸 수 있으면 null: 한 업스트림 쪽 안에서 다시 정렬된 쪽(키워드 검색 display=100의 2쪽 이후, display 100 초과, over-fetch 창 없이 순위를 매기는 `lnkLs_search`)은 작은 display가 다른 묶음으로 순위를 매기므로, 대신 같은 업스트림 행을 집합으로 다시 담는 연속 쪽(`refetch`, display는 100/50/25/20/10/5/1 중 들어가는 가장 큰 값, `rows_from`/`rows_to`, 경고에 정확한 쪽 번호)을 줌(97·101 같은 소수 display도 display 1로 백 번 부르지 않음). `type="XML"`도 JSON처럼 쪽을 나누고 같은 `next`/`refetch`를 받음(#111 수정 참조). `sort` 안내는 `sort`가 순위 매기기를 끄는 `prec/detc/expc/decc/special_decc_search`에만. `aiSearch`(page 무시: 빠진 행은 이 도구로 받을 수 없음)와 `case_type`을 쓴 `prec_search`도 null.
  - 쪽 계산은 도구가 실제로 준 display를 씀: 요청 값(`law_search`, `ordin_search`, `lnkLs_search`는 100 초과도 그대로), `display_capped` 경고면 100, 마지막 쪽이 아닌데 요청보다 적은 업스트림 행이 오면 그 행 수(대비책일 뿐, 마지막 쪽 근처의 상한은 못 봄). display=150에 말없이 100행을 주던 도구는 이제 직접 `display`를 100으로 제한하고 `display_capped` 경고를 붙임: `cgm_expc_search`, `oldAndNew_search`, `thdCmp_search`, `lstrm_search`, `licbyl_search`, `lsHstInf_search`, `lsJoHstInf_search`, `delHst_search`, `lsAbrv_search`(3차 검증에서 기본 한도로 lsHstInf p4·licbyl p48·lsJoHstInf p30이 4·30·84행을 잃던 문제). SLIM_RESPONSE에서는 경고의 행 수가 SLIM 이후 값임("(SLIM_RESPONSE 적용 후)").
- 새 인자 없음(30개 도구에 `raw_content` 선택 인자를 붙이면 tools/list 크기 상한을 넘음. 22,000자 이하이면 `raw_content`는 그대로 옴). 도구 이름·인자·설명·`_meta["lexlink/policy"]`·업스트림 호출 수 그대로. 내부 호출(체인·복합 도구)은 쪽 전체를 받음.
- 본문 조회는 자르지 않음. 쪽 나누기가 있는 본문 조회(`prec/detc/expc/decc_service`, `law/eflaw_service`)가 쪽 인자 없이 본문 전체(`sections` 생략 또는 `"full"`, 조문 하나·목차 제외)를 돌려주며 22,000자를 넘으면 내용은 그대로 두고 최종 크기와 `offset=0, max_chars=N`(N = (22,000 - 3,000) / (1.25 x 최종 텍스트 대 문서 텍스트 글자 비율), `law/eflaw_service`는 `jo` 안내도)을 적은 `size_note`만 붙임. `prec_service` `sections="summary"`가 판시사항·판결요지가 비어 본문 전체로 돌아가는 경우(`summary_fallback`, id 220037은 538,366자)도 같은 안내(`sections="full"`)를 붙임. 안내값으로 받은 모든 쪽(2026-12-15): `law_service` 민법(792,748자, max_chars=4000) 39쪽 최대 17,640자, 형법 13쪽 15,236자, 상법 62쪽 15,386자, `eflaw_service` 민법 39쪽 19,578자, 형법 16,297자, 상법 63쪽 16,286자. `detc_service` 2016헌나1(84,091자) 14000: 첫 4쪽 14,688~14,798자, `prec_service` 2018다248909(30,829자) 14000: 14,946·14,437·3,343자.
- 운영 데이터 전후(2026-12-15, 최종 텍스트 글자 수, "앱" = 링크 뺀 압축 `ranked_data`):
  - `prec_search` "자주점유" search=2: display 50: 48,471 -> 21,491, 50행(앱 10,111 동일). display 100: 96,469 -> 42,587, 100행 모두(앱 20,316 동일).
  - `law_search` "법" display 100: 119,546 -> 44,707, 84행, next page=2 display=84. 따라가서 100행 모두 받음.
  - 다시 정렬된 2쪽(첫 버전에서 17~18행을 잃던 검증 재현): `law_search` "시행령" 95,340 -> 44,543(85행), `admrul_search` "규정" 90,848 -> 44,915(90행), 모두 `next: null`과 `refetch` page 3~4 display 50. refetch로 원래 쪽의 행을 모두 받음(손실 0). `prec_search` "손해배상" search=1 page=2: 79,793 -> 44,479, 96행 모두(자르지 않음).
  - `elaw_search` "법" display 100(raw만 있음): 70,832 -> 44,669, 88행, next를 따라 손실 0.
  - `detc_service` 2016헌나1 `sections="full"`: 83,950 -> 84,091(내용 그대로 + 안내).
  - display 100 초과, 강제 한도(기준 4,000 / 상한 8,000, 2차 검증에서 97·88·17행을 잃던 재현): `law_search` "시행령", `ordin_search` "조례", `lnkLs_search` "법률" display=150 page=2는 `next: null`과 업스트림 151~300번째 행을 다시 담는 `refetch`(손실 0). `law_search` "*" display=150 page=2는 next page=13 display=13 겹침 7, 따라가서 손실 0. `trty_search` "협정" sort=lasc page=2에는 `sort` 안내 없음.
  - 3차 검증(2026-12-15): `cgm_expc_search` 고용노동부 "근로" display=150 page=2, 상한 30,000(전에는 12행 손실): 29,802자, 71행, `display_capped`, refetch page 3~4 display 50, 손실 0. 강제 한도 display 101/150 page 2~4 모두 손실 0. 조용한 상한(`oldAndNew`, `thdCmp`, `lstrm`, `licbyl` display=150 page=2, 강제): next를 따라 손실 0. `law_search`, `ordin_search` display 101/150 page 1~3과 `lnkLs_search` display 101/150, 강제: refetch로 손실 0.
  - `next`/`refetch`는 위 호출과 오프라인 테스트(업스트림 순서·재정렬·조용한 상한 가짜 업스트림)에서만 확인했고 일반적으로 검증한 것은 아님.
- 남은 일: `lstrm_rlt_jo_search`(`display` 없음, 한 용어 아래 중첩된 행)는 `raw_content`만 빠짐: "계약" 4,957,660 -> 2,362,669자로 여전히 상한을 크게 넘음(위 #118에서 해결). HTML 응답(`type="HTML"`)은 그대로. `law_service`/`eflaw_service`의 기본 brief/목차 보기(`sections`·`jo` 없음)는 민법·상법에서 약 25,800자인데 안내가 없음(여기서는 바꾸지 않음). `lsJoHstInf_search`의 행 순서는 display와 관계없이 같음(2024년 3,693행 전체를 display 100/33/10/7로 받아 모든 위치에서 일치). display에 따라 바뀌는 것은 한 행의 `조문정보.jo` 안에서 조문번호가 같고 조문시행일이 다른 항목의 순서와 `num`뿐이고 행이 빠지거나 겹치지 않음.

#### `article_penalties`: 처벌 조건 후속 보완 (이슈 #112)
- 호 단서: 벌칙 항 아래 범죄 호의 단서에 있는 조건을 읽습니다(의료법 제88조제1호 단서 "제19조, 제21조제2항 … 또는 제69조제3항을 위반한 자에 대한 공소는 고소가 있어야 한다", 제87조의2제2항제2호 단서의 제12조제3항 반의사불벌). 그 호에만 붙고(`applies_to`, 제87조의2제1항제1호에는 붙지 않음) `item_proviso`를 둡니다. 그 호가 응답의 직접 벌칙 항·호이고 기존 규칙을 만족할 때만 asserted이고, 아니면 candidate입니다("호 단서의 조건(그 호가 응답의 벌칙 항·호가 아님)", 예: 준용 괄호에서만 나오는 의료법 제40조의2). 조건 항 아래의 호는 예전처럼 그 항과 함께 읽습니다.
- 문구: "…가 고발하는 경우에만 공소를 제기할 수 있다"는 `고발필요`(대규모유통업법 제42조①), "고소가 있는 경우에만 …"은 `친고`입니다. "공소시효 … 공소를 제기할 수 없다"는 조건이 아닙니다.
- 제목: 벌칙 조항 밖의 조문도 제목과 관계없이 문구가 조건이면 읽습니다(형법 제110조 피해자의 의사 → 제107조~제109조, 교통사고처리 특례법 제4조① → 제3조, "전제 요건(보험 또는 공제에 가입된 경우)" candidate).
- 준용: 같은 법의 조건 조문을 준용하는 조문("제328조의 규정은 제329조 내지 제332조의 죄 또는 미수범에 준용한다", "…본장의 죄에 준용한다", "…피해자의 친족인 경우에는 제328조를 준용한다")은 `matched_via: mutatis_reference`, `via_mutatis_mutandis` {article, same_law: true}, `condition_text`(준용되는 조건 원문), 전제 요건과 함께 냅니다. 항상 candidate입니다("제328조 준용", "전제 요건(피해자의 친족인 경우)"): 형법 제329조·제330조·제331조의2(제344조), 제347조·제350조(제354조), 제355조·제357조·제360조(제361조), 제362조(제365조①). 제333조(강도)에는 붙지 않습니다.
- "…때에도 전항의 형과 같다"를 그 조문의 벌칙 항으로 봅니다(형법 제317조②). 제318조 "본장의 죄"가 제317조제1항과 제2항에 붙습니다.
- 전제 요건 후보 사유에 실제 문구를 적습니다: "전제 요건(그 수표를 회수한 경우)"(부정수표 단속법 제2조④, 전에는 "친족·일정한 경우 등"), "전제 요건(피해자의 친족인 경우)"(형법 제328조).
- 저작권법 제140조 단서 제1호 안의 반의사불벌("제136조제3항제3호 및 제4호(제124조제1항제3호의 경우에는 …)")이 제136조 조회 때 제136조제3항제4호에도 붙습니다(candidate, `nested_in_proviso`).
- 검토 반영: "…같은 범죄사실로 다시 공소를 제기할 수 없다"(재소 금지, 가정폭력처벌법 제16조, 아동학대처벌법 제33조)는 조건이 아닙니다. 제목(고발·고소·공소)이 아니라 문구로만 찾은 `other` 조건은 응답의 벌칙 항·호나 조회한 벌칙 조문 자체를 가리킬 때만 붙고, 의무·절차 조문을 가리키는 것만으로는 붙지 않습니다(가정폭력처벌법 제40조, 아동학대처벌법 제36조에는 이제 붙지 않음). 참조가 없는 호 단서는 그 호 자체의 조건으로 읽습니다: 약사법 제93조제1항제2호의3 "다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다"는 제22조의2 조회에서 asserted 반의사불벌, 주민등록법 제37조제1항제10호 단서는 "전제 요건(직계혈족ㆍ배우자ㆍ동거친족 또는 그 배우자 간)" candidate입니다. 제328조 준용이 미수범 조문에도 닿습니다(형법 제342조는 제344조 "…또는 미수범에 준용한다"로 `reference` "제329조부터 제332조까지의 미수범", `attempt: true`, 제352조는 제354조 "본장의 죄"로). 항상 candidate입니다. 전제 요건 문구는 주어 뒤에서 시작합니다("피해자의 친족인 경우", "보험 또는 공제에 가입된 경우"). 벌칙 조문 자체 조건의 `article_scope`에서 괄호 안 참조를 뺍니다(의료법 제88조: 제19조, 제21조제2항, 제69조제3항. 제40조의2제4항 없음). 조회한 조문을 가리키는 호 단서는 `statement`에 "제87조의2제2항제2호 중 제12조제3항 위반(반의사불벌)"처럼 씁니다.
- 2차 검토 반영: 참조가 없는 호 단서는 맨 조건문일 때만 asserted입니다("다만, 피해자의 명시한 의사에 반하여 공소를 제기할 수 없다", 약사법 제93조제1항제2호의3. "다만, 고소가 있어야 공소를 제기할 수 있다", 응급의료법 제60조제3항제2호). 조건 앞의 주어·대상("…자는", "…자에 대하여는", "…죄는", "… 중"), 다른 법(「…」), 전호·전항, 두 번째 절("…으나", "그러하지 아니하다"), "…사람은", "…경우에만", 예외 문구("예외로 한다", "제외한다", "적용하지 아니한다"), kind `other` 중 하나라도 있으면 "단서에 대상 한정·예외 문구" candidate입니다. 조건 본문이나 단서에 참조 없는 예외가 있으면("다만, 상습적으로 범한 자는 그러하지 아니하다", "제1항의 죄(상습범은 제외한다)는 …", "…이를 적용하지 아니한다") 같은 사유로 candidate입니다. 오프라인 204개 법 sweep에서 asserted 집합(167건)은 그대로입니다. 미수범 항목의 statement는 준용 범위를 밝힙니다: 형법 제342조는 "제344조(제329조부터 제332조까지의 미수범에 준용; 고소 관련 문구; …)".
- 2026-12-15 실호출 재확인, 485건(#109의 151건, 검증용 153건, #112 29건, #112 검토용 152건; main 706d354 대 이 브랜치): `penalties`, `fine_schedule`, `indirect_penalties`, `fine_schedule_source`, `status` 485건 모두 동일, 22,000자 초과 없음, 업스트림 호출 최대 4회. asserted 문장은 서로 다른 질의 14건에서 새로 생기거나 바뀌었습니다(의료법 제19조·제21조·제69조 → "제88조제1호 중 제N조 위반(친고)", 의료법 제12조 → "제87조의2제2항제2호 중 제12조제3항 위반(반의사불벌)", 대규모유통업법 제13조·제14조·제18조·제39조 → 제42조제1항 고발 필요, 약사법 제22조의2·제93조 → 제93조제1항제2호의3 반의사불벌, 형법 제107조·제108조·제109조 → 제110조 반의사불벌, 형법 제317조 → 제318조가 제317조제1항·제2항 모두에). 모두 law.go.kr 원문과 대조했고 나머지 asserted 문장은 그대로입니다. candidate에 "고소 필요"·"공소 가능"은 없습니다.
- 알려진 한계: 교통사고처리 특례법 제4조①은 `article_scope` 제3조제2항("제3조제2항 위반에 한함")으로 나와, 그 자체가 조건인 항에 대해서는 표현이 느슨합니다. candidate로만 냅니다.

#### `article_penalties`: 처벌 조건(`prosecution_conditions`) 추가 (이슈 #109)
- 새 선택 필드 `prosecution_conditions[]`. `penalties`와 섞지 않습니다(형량 행 불변). 공소를 제한하는 항을 싣습니다: `kind` = `반의사불벌`, `친고`(고소가 있어야/없으면), `고발필요`(고발이 있어야/없으면), `other`(공소를 제기할 수 없다). 같은 법의 벌칙 조항과, 같은 본문에서(추가 호출 없음) 벌칙 장 밖의 제목에 고발·고소·공소가 든 조문(하도급법 제32조, 관세법 제284조, 출입국관리법 제101조)을 봅니다. 항목: `article`, `article_title`, `paragraph`, `item`, `kind`, `applies`, `names_article`, `matched_via`(`article`|`penal_article`|`chapter_wording`|`law_wide`|`exception_only`), `reference`, `reference_role`, `role_confidence?`, `article_scope?`(조문 일부만, 예: `제52조제2항제2호`), `applies_to?`, `excepted?`, `exceptions?`[{`type` full|conditional, `reference`, `text`}], `clause_text`, `proviso?`(단서 원문, "다만, 다음 각 호"면 그 호 포함), `condition_in_proviso?`, `nested_in_proviso?`+`condition_text?`.
- 붙이는 경우: 조회한 조문을 가리킬 때(벌칙과 같은 참조 규칙·역할·`role_confidence`), 응답의 직접 벌칙 항·호를 가리킬 때(목록 이어 읽기: "제41조제1항, 제2항제1호ㆍ제2호 및 제3항의 죄", "제137조제1항제1호부터 제4호까지, 제6호", "제3호의2부터 제3호의7까지", 같은 조의 "제1항의 죄"·"제1호 및 제2호의 경우"), "이 장의 죄"·"이 절의 죄"이고 벌칙이 같은 장·절에 있을 때, "이 법에 규정된 죄"·"이 법에 따른 범칙행위"일 때, 제목에 고발·고소가 든 조문이 조문을 가리키지 않고 법 전체로 정할 때(`law_wide`, 확신도 낮음). 과태료 조항은 대상이 아닙니다. 다른 조문만 가리키는 항은 붙이지 않습니다.
- 예외: 단서나 "(… 제외한다)"가 같은 조문·벌칙 항·호를 가리키면, 앞에 다른 조건이 없을 때("2. 제136조제3항제2호 …의 경우") `full`로 보아 조건이 적용되지 않는다고 표시합니다(`applies: false`, 다른 벌칙은 남으면 `excepted`). 조건이 붙은 경우("영리를 목적으로 …", "명단 공개된 체불사업주가 …")는 `conditional`입니다. 예외에서만 언급되면 `applies: false`로 싣습니다. 단서 안에 적힌 조건("(제124조제1항제3호의 경우에는 … 처벌하지 못한다)")은 따로 싣습니다(`nested_in_proviso`).
- `statement` 끝에 한 문장, 예: "처벌 조건 조항 1건(prosecution_conditions): 제107조제2항(반의사불벌; 단서·괄호에 따라 일정한 경우 적용 제외)." / "제140조(친고(고소 필요); 적용되지 않음: 단서가 제137조제1항제1호부터 제4호까지를 제외)". 최대 10건(넘으면 `prosecution_conditions_total`). 직접 형사 벌칙은 있는데 조건이 없으면 "없음이 아니다"라는 경고를 붙입니다.
- 응답 크기(#104, pretty JSON 약 22,000자): 간접 행·간접 penalties 다음으로 조건의 `clause_text`(`clause_text_omitted`), 그다음 조건 항목을 줄입니다. 줄임 경고는 예전처럼 줄인 뒤에 더하고, 최종 응답이 그래도 넘을 때만 하나씩 더 줄입니다(main이 크기 안에 두던 모양은 더 잃지 않고, main이 최대 38자 넘던 합성 모양 4개는 이제 안에 듦). 키 순서: `fine_schedule` 앞.
- 2차 검증 반영: 벌칙 조문 자체를 조회하면(특허법 제225조, 실용신안법 제45조, 정보통신망법 제70조, 저작권법 제136조, 벌칙 장 밖의 조세범 처벌법 제3조·교통사고처리 특례법 제3조) 그 조문의 형벌 항을 대상으로 삼아 자기 조건 항("제1항과 제2항의 죄는 …")과 "이 장의 죄"가 붙고, `statement`가 그 조문이 벌칙 조항임을 알립니다. 단서가 해당 항의 일부 호만 제외하면 조건 전체를 끄지 않고 `excepted_parts`에 둡니다(저작권법 제136조: 친고, 다만 제136조제3항제2호·제3호의2~제3호의7은 제외). 예외의 주어("…를 위반한 경우", "…의 경우", "…는 제외")만 예외로 보고, 한정어("제43조의2에 따라 명단 공개된 …")는 보지 않습니다(근로기준법 제43조의2는 더 이상 표시하지 않음). 준용에 의한 전속고발("이 법 제17조에 따른 죄의 고발에 관하여는 「독점규제 및 공정거래에 관한 법률」 제129조를 준용한다", 표시광고법 제16조③)은 `고발필요`, `via_mutatis_mutandis`{law, article}, 확신도 낮음이며 문구로 찾습니다. "제1항의 죄 중 업무상과실치상죄"는 `offence_subset`. 참조 해석: "같은 조 제2항", "제2항(제1호는 제외한다)", "제1항의 죄 중 제3호", 조를 넘는 범위, 한자 병기("공소(公訴)"), "이 절에 따른 범칙행위". 문구: 제외된 조건은 "제140조(친고 아님(단서로 제외: …) — 고소 없이 공소 가능)", 조건부는 "단서·괄호에 따라 일정한 경우 반의사불벌 아님". 27개 법 78건 재확인: 78건 모두 penalties·fine_schedule이 main과 같음, 22,000자 초과 없음, 업스트림 호출 최대 4회.
- 3차 검증 반영(안전 규칙): 모든 항목에 `assertion`. `asserted`는 그 항이 조문이나 응답의 벌칙 항·호를 전부 가리키고(장·절 문구는 벌칙이 든 바로 그 장·절), 예외가 없거나 모두 full이며 전제 요건(친족·일정한 경우 등)이 없을 때만입니다. 나머지는 `candidate`(`candidate_reasons`): 법 전체 문구·`law_wide`, 조건부·일부 예외, `offence_subset`, 준용, 전제 요건(`prerequisite`), 단서 안의 조건, 벌칙 조문 자체의 조건 항이 일부 의무 조문만 가리킬 때(`own_article_duties`, 근로기준법 제107조②). `statement`는 "처벌 조건 후보 조항 N건(원문 확인 필요): …"로 적고 종류는 "고소 관련 문구"처럼 중립 표현을 씁니다. "…아님 — 공소 가능"은 asserted인 full 예외에만 씁니다. `law_wide`는 고발에만, 장·절을 말하지 않을 때만 씁니다. "본장"·"이 장"·"제N장"은 그 장으로 풉니다(형법 제318조가 살인·폭행 등에 붙지 않고 제316조에는 붙음). 벌칙 조문 자체를 조회하면 본문이 호를 나열할 때 호마다 따로 셉니다(근퇴법 제43조: 제1호·제2호 반의사불벌, candidate). "…경우에도 제1항과 같다"·"제1항의 형과 같다"도 형벌 항입니다(부정수표 단속법 제2조②, 형법 제316조②). "의사에 반하는 경우 공소를 제기할 수 없다"는 반의사불벌. 예외에서만 언급되면 full 예외가 그 항을 전부 덮을 때만 `applies: false`, 아니면 `applies: null`. 151건(78+43, 형법 세트, 벌칙 조문 자체 10건) 실제 재확인: penalties·fine_schedule·indirect_penalties·fine_schedule_source 모두 main과 같음, asserted 68건·candidate 31건 확인, candidate에 "고소 필요"·"공소 가능" 없음, 22,000자 초과 없음, 업스트림 최대 4회.
- 알려진 한계(여기서는 미처리, 세 가지 모두 #112에서 처리): 교통사고처리 특례법 제4조①(보험 가입 시 공소 제기 불가)은 조건으로 읽지 않습니다. 준용에 의한 친족상도례(형법 제344조·제354조·제361조·제365조 → 제328조)는 따라가지 않습니다. 저작권법 제140조 단서 제1호 안의 반의사불벌은 제124조제1항제3호에는 붙지만 제136조제3항제4호에는 붙지 않습니다.
- 2026-12-15 실제 호출 16개 법 44건(전: 첫 구현 9c63c81, main d75d591에는 필드 없음): 근로기준법 제36조 → 제107조제2항 반의사불벌·조건부 단서; 제52조 → 같은 항, `article_scope` 제52조제2항제2호; 가맹사업법 제12조의5·제33조·제6조의5 → 제44조제1항 고발 필요(전에는 놓침), 제29조의2 → 없음; 저작권법 제14조·제104조의6·제104조의4·제103조의3·제55조의5·제104조의7·제104조의2·제53조·제105조 → 제140조 친고 `applies: false`(단서 제2호가 제외; 전에는 친고로 표시), 제133조·제35조 → 친고 적용(과태료 제142조는 `applies_to`에서 빠짐); 저작권법 제124조 → 제124조제1항제3호 반의사불벌(단서 안) + 조건부 예외가 있는 친고; 하도급법 제13조 → 제32조제1항 고발 필요; 관세법 제241조·출입국관리법 제17조 → 고발 필요(법 전체, 확신도 낮음).

#### `law_constitutional_check`: 한정위헌·한정합헌 분류 (이슈 #107)
- `outcome`에 두 값을 더합니다: `한정위헌`(주문에서 "…로 해석하는 한" / "…에 적용하는 한" / "해석하에" / "범위 내에서" 바로 뒤에 "헌법에 위반된다", 또는 "…로 해석하는 것은 헌법에 위반된다")과 `한정합헌`(같은 한정어 바로 뒤에 "헌법에 위반되지 아니한다"). 이전에는 "…에 적용하는 한 헌법에 위반된다"(집회 및 시위에 관한 법률 제10조: 2010헌가2, 2011헌가29)를 `위헌`으로, 한정합헌을 `합헌`으로 냈습니다.
- 한정어와 "헌법에" 사이에는 공백·쉼표·각/모두만 허용합니다(예전에는 80자까지 허용해, 인용된 문구 "‘…범위에서’ 부분은 헌법에 위반된다"나 앞 절의 한정어가 단순위헌을 한정위헌으로 바꿀 수 있었습니다).
- `adverse`는 위헌·헌법불합치·한정위헌 그대로이며 한정합헌은 adverse가 아닙니다. 결정마다 `limited_only`(이 조문에 대한 adverse 결과가 모두 한정위헌)와 `outcome_note`(한정위헌·한정합헌의 효과 설명, 그 밖에는 null)를 더합니다. `statement`는 adverse 결정이 모두 한정위헌이면 "한정위헌 단서 N건", 섞이면 "헌법불합치·한정위헌 단서 N건 (한정위헌 2건, 헌법불합치 1건; 예: …)"처럼 종류별 건수를 쓰고 조문 전체가 효력을 잃은 것이 아니라고 덧붙입니다. caveats에 결과 값 설명을 더합니다.
- `citation_verdicts`는 한정위헌일 때만 `constitutional_limited`를 붙입니다(한정합헌이 함께 적힌 결과에는 붙이지 않음). 판정은 그대로 `unconstitutional`입니다.
- 2026-12-15 운영 데이터 확인, 집회 및 시위에 관한 법률 제10조: 2011헌가29·2010헌가2 `위헌` → `한정위헌`, 2008헌가25 `헌법불합치` 그대로.
- 검증 후속: 한정어에 "…해석하는 한도(내)에서"를 더하고, "헌법에" 앞에 짧은 군말("이는", "그러한 해석은")이나 조문을 다시 쓴 주어("…한도내에서, 헌법재판소법 제68조 제1항은", 96헌마172)를 허용합니다(첫 커밋은 96헌마172·2002헌바1을 단순위헌으로 바꿨음). "…에 적용하는 것은/것이 헌법에 위반된다"(89헌가97, 92헌가6)는 한정위헌. "헌법에 합치되지 아니함을 확인한다" / "헌법에 합치하지 아니한다"는 헌법불합치, "헌법에 위반됨을 확인한다"는 위헌(2024헌바22 집시법 제22조 제2항이 조문 없는 각하로 나와 깨끗한 결과가 되던 문제). "헌법에 위반된다고 선언할 수 없다"(위헌 정족수 미달, 90헌바22)는 합헌이며 `outcome_note`로 설명하고 adverse가 아닙니다.
- 결과는 주문 문장의 주어 조문에만 붙입니다. 따옴표·괄호 안, 주어 뒤("제6조는 같은 법 제2조 …"), "제N조 중 … / 가운데 / 의 ‘…’" 설명 안에서만 언급된 조문("제52조 중 \"… 제50조 …\"는 부분")은 결과 대신 `needs_review`(`needs_review_reason`에 사유)입니다. 주문이 언급하지만 결과를 연결하지 못한 조문도 `needs_review`입니다(예전에는 조문 없는 각하를 받아 깨끗한 결과). 따옴표 안의 "…다."에서는 문장을 나누지 않습니다.
- 문장: adverse 종류에 한정위헌이 있으면 머리말에 실제 종류를 씁니다("헌법불합치·한정위헌 단서 3건 (한정위헌 2건, 헌법불합치 1건; 예: …)"). 결과 없음·검색 불완전 문장은 "위헌·헌법불합치·한정위헌", 조문에 한정합헌 결정이 있으면 "한정합헌 N건(해석 조건부 합헌, outcome_note 참조)"을 덧붙이고, `needs_review` 문장은 사유를 씁니다. `citation_verdicts` 행에 `limited_only`를 더하고, 한정위헌만 있는 인용은 #65 순위(`unconstitutional`이 `mismatch`보다 앞)를 유지하되 `number_mismatch` 등은 `reasons`에 남습니다.
- 실측 주문 787건(+검증 사례)을 main과 비교: 111건이 바뀌었고 모두 위 규칙에 따른 변화입니다.
- 2차 검증 후속: 한정 문구 안에서 다시 쓴 주어("…한도내에서, 갑법 제5조는")는 그 결과의 주어입니다(버려져 조문 없는 각하를 받던 거짓 깨끗한 결과). 한정어 바로 뒤가 "부분"이면 한정어가 아닙니다("제3조 중 대통령령으로 정하는 범위에서 부분, 제5조는"). "헌법에 위반되고,"도 결과입니다. "포함시킨/해석한/적용한 것은 헌법에 위반된다"(95헌마172)는 한정위헌. "…부분 이외에는 헌법에 위반되지 아니한다"(96헌바22, 96헌마61)는 합헌이지만 `needs_review`(`except_part`). "한정위헌"/"한정합헌" 글자는 "…이다"·"…임을"·"…결정" 앞에서만 결과로 읽습니다. 섞인 괄호 "(" / "）"도 짝으로 봅니다(2010헌바307 관광진흥법 제80조가 다시 위헌/합헌).
- 안쪽 언급은 그 결과가 adverse일 때만 `needs_review`이고 합헌·각하·기각이면 깨끗한 비특정 결과입니다. "부분"이나 인용으로 닫히지 않은 "중 …" 설명 안의 쉼표는 새 주어를 시작하지 않습니다("중 형법 제129조, 제130조에 관한 부분"). 조문 언급마다 법령을 가립니다: 이 법령 이름, "시행령"/"시행규칙", "같은 법"/"동법"/"법 제N조"(시행령 바로 뒤면 불확실해 결과 대신 `needs_review`).
- `decisions[].needs_review_code`(`adverse_unattributed`, `inner_reference`, `named_without_outcome`, `except_part`, `outcome_unknown`)를 더합니다. 같은 결정이 이 조문에 adverse이면 한정합헌 설명에 "adverse 아님"을 쓰지 않습니다. adverse 상태 문장에 검토 필요 결정이 있으면 "검토 필요(needs_review) N건."을 덧붙입니다. `citation_verdicts`: adverse 상태인데 적용되는 adverse 결정이 없으면(기준일 뒤 결정 등) 기준일 이전 needs_review 결정이 있을 때 `ambiguous`(`constitutional_needs_review`).
- 2차 후속 뒤 말뭉치(788건) 비교: main 대비 85건, 92697b1 대비 43건 변화(안쪽 언급 잡음 48건이 깨끗해짐, 2010헌바307·95헌마172 수정, 96헌바22·96헌마61 검토 필요, 2007헌마106 기각 대신 각하).
- 3차 검증 후속: 법령 표지는 괄호 밖에서만 읽습니다("갑법(… 같은 법 시행령 부칙 제2조에 따라 시행된 것) 제5조"는 갑법 제5조; 거짓 깨끗한 결과였음). 주문에 이 법령 이름이 있으면 다른 법률 이름 뒤의 조문은 그 법률의 조문입니다(2024헌바22의 집시법 제22조는 감염병예방법 제22조가 아님, 2010헌가10의 사회복지사업법 제56조). 그 결과가 adverse이면 `needs_review`(`other_law`; 옛 이름 구 공직선거및선거부정방지법 / 공직선거법도 다른 법률로 읽힘). 이 법령 이름이 주문에 없으면(약칭·옛 이름) `instrument_unsure`. `instrument_unsure`(시행령 뒤 "법/같은 법 제N조", "부칙 제N조"도)는 그 문장의 결과를 보여 주되 adverse가 아니며 결과가 adverse일 때만 검토 필요입니다. "같은 영 제N조"는 시행령 조문, 부분합헌의 제외 부분에 언급된 조문은 `except_part`, "헌법에 위반된다고 볼 수 없다"는 합헌, 다시 쓴 주어는 조문 지칭("…조/항/호/목/부분은")으로 끝나야 하고, 법령명의 "·"와 "ㆍ"는 같게 봅니다.
- 3차 후속 뒤 말뭉치(788건, 검증 cmp.py) 비교: main 대비 92건(adverse→clean은 90헌바22뿐), 5b3157a 대비 21건(모두 다른 법률·부칙·불확실 조문의 adverse→검토 필요, 95헌마172 제13조 안쪽 검토, 2007헌마106 제4조 각하).
- 3차 검증 커밋으로 해결: 을/를/이/가로 끝나는 주어도 주어의 끝으로 보아, 그 뒤에 설명된 조문은 주어가 아니라 안쪽 언급입니다("갑법 제5조를 제3조의 A에 … 해석하는 한", "제5조가 제3조에 규정된 자에게도 적용되는 것으로 해석하는 한": 제3조는 adverse가 아니라 검토 필요). 다시 쓴 주어가 조문 지칭으로 끝나야 하므로 한정어 뒤의 목적어를 주어로 올리지 않습니다("갑법 제10조는 이를 적용하는 한, 같은 법 제3조에 규정된 자는 헌법에 위반된다": 제10조 위헌, 제3조 안쪽 검토). 조회 대상이 시행령이면 모법 조문을 받지 않습니다(고용보험법 시행령 제12조 조회에 "고용보험법 제12조는 헌법에 위반된다": adverse가 아니라 `instrument_unsure` 검토).
- 4차 검증 후속: 주어 항목 하나 안의 을/를/이/가가 같은 목록의 뒤 주어를 가리지 않습니다. "중" 설명처럼 "… 부분, / 부분 및 / 부분과"에서 닫힙니다("갑법 제12조 중 제4조를 위반한 자에 관한 부분과 제13조 …", "제3조 제1항 제2호가 정하는 ‘영업’ 부분 및 제7조 …", 2006헌바112 형태 "제7조 제1항 전문 중 괄호 부분을 제외한 부분, 제8조 제1항, 제9조 …"의 뒤 조문이 다시 adverse). 조회 대상이 시행령이면 "같은 영 제N조"는 그 시행령의 조문입니다.
- 후속 과제(이번 변경 밖; 위 이슈 #115에서 처리, `other_law` 검토 경우만 그대로):
  - 인용 부분 안의 "부칙"("제7조 중 ‘부칙 제3조에 따른’ 부분, 제9조는")이 뒤 주어를 `instrument_unsure` 검토로 만듭니다(안전).
  - "심판청구 중 갑법 제5조에 관한 부분은 헌법에 위반된다"에서 제5조를 안쪽 언급으로 읽습니다(검토, 안전).
  - 다른 법률의 합헌이 이 법률 조문 옆에 있으면 깨끗한 결과 대신 `other_law` 검토가 됩니다(안전).
  - "헌법에 위반된다고 할 것이다"를 인식하지 못해 검토가 됩니다(안전).
  - "갑법 제3조의 ‘A’를 B로 해석하는 한도내에서, 갑법 제5조는 헌법에 위반된다"에서 한정어 앞의 설명 대상 제3조도 제5조와 함께 adverse 한정위헌을 받습니다.
  - "중" 설명 안의 쉼표 처리가 지나치게 보수적입니다: "갑법 제7조 중 A, 제9조는 헌법에 위반된다"에서 제9조가 adverse가 아니라 검토 필요(안전한 방향).
  - 글자 표지 고정 때문에 "갑법 제5조에 대하여 한정위헌결정을 한다"("…는 한정위헌.")가 main의 adverse 대신 불명/검토 필요가 됩니다. 안전하며 실제 주문 형식이 아닙니다.
  - 문장을 넘는 법령 지칭("1. 을법 제5조 … 2. 같은 법 제6조").
  - 2024헌바22는 사건명에 감염병예방법만 있어 집시법 제22조의 후보가 되지 않음(후보 선정 문제).

#### `article_penalties`: 과태료 표 행에 별표 원문 줄(`source_lines`) 추가 (이슈 #104)
- 추가만 합니다(기존 필드·`statement` 불변). `fine_schedule[]` 각 행에 `source_lines`(그 행과 하위 행이 차지하는 별표 원문 줄, 상자 그리기 문자 포함)와 `source_lines_truncated`를 붙이고, 표 머리글·열 제목 줄은 행마다 되풀이하지 않도록 `fine_schedule_source.header_lines`에 한 번 줍니다. 위반행위·근거·금액을 모델이 그 자리에서 원문과 대조할 수 있습니다(도구 설명: "금액은 source_lines 원문으로 대조할 수 있음").
- 줄 범위는 표를 읽는 중에 기록한 값이라 다시 검색하지 않습니다. 상한: 행마다 40줄·4,000자, 응답 전체(머리글 포함) 20,000자. 넘으면 줄 단위로 잘라 내고 `source_lines_truncated`(머리글은 `header_lines_truncated`)를 true로 둡니다.
- 2026-12-14 운영 데이터 확인: 근로기준법 제14조(별표 7 나.), 개인정보 보호법 제26조(20행), 주민등록법 제20조, 의료법 제82조 모두 행마다 위반행위·근거·금액 숫자가 `source_lines` 안에 들어 있음. 응답 크기(바이트) 2,887→3,865, 27,070→37,098, 5,508→9,607, 10,312→13,051.
- 후속(응답 크기, 검증 지적): `source_lines`는 기본적으로 조문을 직접 가리키는 행(`reference_role: direct`)에만 붙입니다. 새 선택 인자 `source_lines` = `"direct"`(기본) | `"all"`(준용·설명·제외 행도) | `"none"`(원문 줄·머리글 줄 없음). 20,000자 상한은 직렬화한 응답 전체 기준이며(나머지를 뺀 만큼만 원문 줄에 배정) 들어가지 않는 행은 `source_lines_truncated`로 표시합니다. 키 순서만 바꿨습니다: `fine_schedule_source`와 `warnings`는 `article` 바로 뒤, `fine_schedule`은 맨 끝이라 뒤쪽이 잘려도 행부터 잃습니다. `matched_in: sub_row` 행은 부모 span 전체를 받고 `source_lines_note`가 다른 하위 행의 금액도 포함될 수 있음을 알립니다. 2026-12-14 실제 호출(글자): 개인정보 보호법 26 줄 없음 18,620 / 기본 20,086 / all 20,396; 식품위생법 88 15,355 / 19,556 / 20,208; 근로기준법 14 2,041 / 2,835 / 2,776; 의료법 82 7,143 / 7,902 / 9,267(직접 행 없음, 기본은 머리글만 추가).
- 크기 2차: 응답을 전송 형식인 pretty JSON 기준 약 22,000자(앱은 24,000자에서 자름)로 맞춥니다. 원문 줄도 이 크기에 포함합니다. 넘으면 꼬리부터 줄입니다: 간접 `fine_schedule` 행, 간접 penalties의 `clause_text`(`clause_text_omitted`), 간접 penalties 순이며 직접 행·`statement`·단위·경고는 줄이지 않습니다. 줄인 개수는 경고에 적고 `fine_schedule_total`·`indirect_penalties_total`은 전체 수를 유지합니다. 돌려준 행에 원문 줄이 하나도 없으면 `header_lines`는 넣지 않고 `source_lines="all"` 안내 한 줄만 넣습니다.

#### 조문 단위 응답의 `raw_content`는 요청할 때만 (이슈 #102)
- `law_josub`, `eflaw_josub`, `jo`를 준 `law_service`/`eflaw_service`는 기본 응답에 `raw_content`(업스트림 본문을 이스케이프한 문자열)를 담지 않는다. 선택 인자 `include_raw`(boolean, 기본 false, 네 도구 같은 이름)를 `true`로 주면 `raw_content`가 더해진다. 예전 응답에 아래 추가 필드가 더해진 것이라 바이트 단위로 같지는 않다.
- `raw_content`에만 있던 정보는 구조화 필드(추가)로 옮겼다: `article.reference_notes`(조문참고자료 원문 목록; 헌재 위헌·헌법불합치 고지, 본조신설·전문개정 주석 포함), `article.context`(조문 바로 앞 편·장·절 제목), `article.revision`(`type`, `date_text`: 조문제개정유형·조문제개정일자문자열)과 항의 `revision`, `law.ministry`, `law.amendment_type`, `law.law_kind`. `[<결정유형>, <사건번호>, <날짜>, ...]` 괄호 형식의 헌재 결정 고지는 `statement` 끝에 `[조문참고자료: 헌법불합치 2017헌바127(2019.4.11) 고지]`처럼 표시한다(고지가 여럿이면 모두, 너무 많으면 앞의 2개와 `외 N건`; 결정 유형은 원문 그대로; 원문에 고지가 있다는 사실만, 판정 아님). "…위헌결정된 이 조를 개정함"처럼 개정 연혁만 적힌 노트는 표시하지 않고 `reference_notes`에 원문 그대로 둔다. 기본정보 전체와 구조화 필드가 모르는 필드만 raw 전용으로 남고, 업스트림 조문에 구조화 필드가 옮기지 못한 비어 있지 않은 필드가 있으면 `raw_content`를 남긴다. 이 검사의 사각지대: 기본정보의 새 키와 검사하지 않는 위치의 추가 속성은 잡지 못한다(허용 키 값 안의 중첩 dict는 잡는다).
- raw 제거는 SLIM_RESPONSE 크기 제한보다 먼저 이루어져 실제로 나가는 크기를 잰다(소득세법 제52조 `law_service`: 전: 14,661바이트로 잘리고 `truncated`, 후: 10,167바이트 전체). `include_raw=true`는 응답이 더 커서(raw_content와 추가 필드 포함) SLIM 예산을 먼저 다 써 기본 응답보다 더 많이 잘리고, 예전 응답과 잘리는 모양도 다를 수 있다.
- 구조화 필드 `article`이 붙은 성공 응답만 줄어든다. 전문, 목차(`lexlink_toc`), 쪽 넘김·크기 제한 응답, 검색 응답, 오류 응답은 `raw_content`와 모양이 그대로이고 `_meta["lexlink/policy"]`, 오류 메시지 접두어도 같다. `citation_verdicts`, `law_as_of`, `article_citation` 등 내부에서 조문을 읽는 도구는 계속 원본 전체를 쓴다.
- 2026-12-14 실측(JSON, 응답 바이트): 민법 제840조 5,055 -> 1,766(`law_josub`), 근로기준법 제23조 4,059 -> 1,631, 형법 제250조 3,466 -> 1,076.
- 배포 조건: LexAgent 0.1.1은 `raw_content`를 읽으므로 0.1.2 설치를 확인한 뒤 운영에 반영한다.

#### `article_citation`: law.go.kr 개편 뒤 다시 동작 (이슈 #83)
- 결함: 모든 호출이 "Could not get lsiSeq for <법령>. Law may not exist or name may be incorrect."로 실패했고, 그래서 `legal_resolver`(와 `chain_full_research`)의 `citations`가 늘 `[]`였다. 원인(2026-12-13 개발 PC에서 실측): law.go.kr이 개편되었다. 한글주소 화면 `/법령/<이름>`에 `lsiSeq=<숫자>` 문자열이 더는 없고(값은 `<input id="lsiSeq" value="284415">`에 있고 JS가 `"lsiSeq=" + el("lsiSeq").value`로 만든다), 조문별 사이드 패널 `LSW/lsSideInfoP.do`는 어떤 입력에도 HTTP 404를 준다. 자동요청 차단 페이지나 이름 매칭 문제는 아니었다.
- 수정: 화면을 이름이 아니라 `mst`로 찾는다. lsiSeq는 MST다(`LSW/lsInfoP.do?lsiSeq=<mst>`가 현행·연혁·시행예정 MST 모두 그 MST를 보여 줌. 민법 284415·265307, 건축법 288701, 근로기준법 286771로 확인). 그 화면의 `setInfoR()` 기본값에서 사이트가 쓰는 시행일(`efYd`)과 표시 인자를 읽고, 링크가 달린 법령 본문 전체를 `LSW/lsInfoR.do`(POST, 같은 인자)로 받아 조문 앵커 `J<조>:<가지>`에서 잘라 낸다. 법령당 요청은 전처럼 2회(화면 + 본문)이고, 본문은 캐시한다(3개 법령, 6시간). 같은 법령의 다른 조문은 요청이 없다. `efYd`에 DRF `시행일자`를 쓰지 않는 이유: `lsInfoR.do`는 사이트가 보여 주는 바로 그 날짜가 필요하고(다른 날짜는 438바이트 '기본정보 조회 실패' 페이지), 단계 시행일이 있는 MST는 DRF 날짜가 뒤의 날짜여서 본문에 인용 링크가 없다(근로기준법 286771: 20261210은 링크 377개, 20270610은 0개). 링크를 받으려면 `ancYnChk=0`·`nwJoYnInfo=Y`가 필요하다.
- 실패하면 이유를 업스트림 오류로 적는다(`errors: ["[UPSTREAM_ERROR] law.go.kr 법령 본문(lsInfoR.do): HTTP 503"]`, 추가 필드 `error_code`): 화면에 법령 정보 없음, 화면이 다른 lsiSeq를 보여 줌, '기본정보 조회 실패', HTTP 상태, 시간 초과(`TIMEOUT`), 따라갈 수 없는 차단 페이지. 본문에 그 조문이 없으면 `ARTICLE_NOT_FOUND`. JS 차단 우회는 `LawAPIClient`처럼 따라가고 요청마다 센다. 추가 필드 `lsi_seq`, `ef_yd`, 추출기 `warnings`: 화면의 법령명이 `law_name`과 다름(약칭이면 정상), 본문에 인용 링크가 하나도 없음(이때 0건은 인용이 없다는 뜻이 아님). `legal_resolver`는 이 경고를 "인용 관계: …"로 붙인다.
- 정책: `article_citation` `upstream_calls` 3 -> 4(OC 확인 1 + 법령약칭명 조회 최대 1 + 화면 1 + 본문 1, 차단 우회 시 추가). notes 갱신. 그 밖의 응답 형태는 그대로다.
- 연혁·시행예정 버전은 law.go.kr에 링크가 거의 없다(건축법 MST 261475: 조문 166개에 링크 17개, 근로기준법 265959: 0개). 그래서 그 버전의 0건은 인용이 없다는 뜻이 아니다. 조문별 본문 대조(#83 리뷰): 제목, `<개정 …>`·`[…]` 표기, 링크 없는 시행예정 사본(`div.babl`)을 뺀 조문 본문을 링크와 비교한다. 링크 없는 제N조·「법명」 언급과, 링크 바로 뒤에 나열되었는데 링크가 없는 항·호("제1026조제1호 및 제2호")가 있으면 개수와 예를 `warnings`에 적는다. 조문당 링크가 0.2개 미만인 본문은 링크가 적다는 경고를 붙인다. 현행 건축법·근로기준법·민법 본문에서는 실제로 링크 없는 언급이 있는 몇 조문만 걸린다.
- 시행령·시행규칙(기존 파서 결함, 도구가 다시 동작하면서 드러남): 단독 "법" 링크를 시행령 자신으로 분류했다(근로기준법 시행령 제60조에서 "internal 제116조", 시행령에는 제116조가 없음). 이제 시행령·시행규칙에서 "법"은 상위 법률(접미어를 뺀 이름), "영"·"규칙"은 상위 법률의 시행령·시행규칙으로 보고 외부 인용으로 적는다. 자기 자신을 가리키는 말("이 영" 등)은 내부 인용이다. "「근로기준법」(이하 "법"이라 한다) 제2조제1항제6호"는 외부 인용 하나다(약칭 주석이 인용을 끊지 않음). 내부 인용과 상위 법률은 화면의 법령명으로 정한다(`law_name`이 약칭이어도 같은 결과).
- 화면과 본문 요청은 한 클라이언트를 쓴다(차단 우회 쿠키 공유). 차단 우회 뒤에는 원래 요청을 같은 메서드·폼 데이터로 다시 보낸다(본문은 POST). 계속 막히면 그렇다고 적는다. 화면 캐시 키에 KST 날짜를 넣었다. OC가 있으면 DRF 기본정보 시행일자와 law.go.kr 화면의 시행일이 다를 때 두 날짜를 `warnings`에 적고(인용은 화면 버전 `ef_yd`에서 읽음), lawService가 `law_name`을 이미 받아들였으면 법령명 경고는 뺀다. `legal_resolver`의 `api_calls_made`는 인용 단계의 실제 요청 수를 센다(캐시면 0).
- 하위 법령(2차 리뷰): 단독 "법"·"영"·"규칙" 링크("영 별표 1" 포함)를 본문의 정의(「건축법 시행령」(이하 "영"이라 한다), "같은 법 시행령(이하 …)")로 먼저 정하고, 없으면 시행령·시행규칙 이름 규칙을 쓴다. 이름이 …규칙·…규정인 법령(건축물의 설비기준 등에 관한 규칙, MST 289011)의 "영 제91조의3제2항"은 이제 내부가 아니라 건축법 시행령이다. 정할 수 없는 단독 낱말은 내부로 두고 경고한다. 시행령의 자기 낱말은 "이 영"으로 적는다. "단서, 같은 조 제2항 단서, 같은 조 제5항 단서, " 같은 나열 사이 글은 외부 법령을 이어 간다(근로기준법 시행령 제8조의2·제22조의 제52조…제62조는 시행령이 아니라 근로기준법). "법률 제6974호 …개정법률 부칙 제2조"는 그 부칙의 외부 인용이며 내부 제2조가 아니다. 내부 인용은 모두 원 법령 본문의 조문과 대조한다. 없으면 그 조문 앞에 나온 관련 법령(법·영)으로 옮기고 경고하거나, 경고만 한다. 같은 문장에서 "법 제N조" 뒤에 나온 조문이 원 법령에 있으면 내부로 두고 경고한다(건축법 시행령 실측: 제110조의7 "… 제86조제3항제1호"는 시행령 자신의 제86조). "제216조 내지 제244조" 범위도 "부터"처럼 나열한다.
- 경고: 링크 밀도 경고는 그 조문에 링크 없는 언급이 있을 때만 붙인다(헌법: 조문 130개에 링크 14개, 빠진 언급 없음). 항·호 나열은 같은 단위의 링크 뒤에서만 센다(민법 제290조 "… 및 제1항"은 자기 ①). 본문·단서 뒤도 센다. 예는 중복 없이 적는다. DRF와 화면의 시행일 차이는 화면이 미래 시행일이거나 DRF 날짜가 이미 시행 중일 때만 경고이고, 그 밖(흔한 단계 시행)에는 추가 필드 `version_note`에 적는다.
- 3차 리뷰: 범위에서 펼친 조문도 문장 맥락을 유지하고, 같은 문장에서 방금 인용한 관련 법령 조문 범위 안의 조문은 그 법령으로 본다(근로기준법 시행령 제7조의2 ③ "법 제60조부터 제62조까지의 규정(제60조제2항에 따른 …)": 시행령이 아니라 근로기준법 제60조제2항). "「민법」 부칙 제3조", "같은 법 부칙 제2조", 시행령의 "법 부칙 제2조"는 그 법령의 부칙이다(인용 하나, `target_law_name` "민법 부칙"). 링크 없는 시행 예정 상자에만 있는 신설 조문(근로기준법 제44조의4)은 있는 조문으로 보고, 그 조문을 조회하면 링크 없는 시행 예정 신설 조문이라고 밝힌 `ARTICLE_NOT_FOUND`를 준다(시행예정 MST로 조회). 조문 앞이나 바로 뒤의 "준용"("제61조를 준용한다")이 있으면 원 법령 자신의 조문으로 보고 같은 문장 경고를 생략한다. 방금 인용한 관련 법령 범위로 본 조문은 원 법령에도 같은 조문이 있으면 경고한다. "「민법」 제1조 및 부칙 제3조"는 민법 부칙이다. 링크 두 개로 된 "내지" 범위는 "제1조 내지 제5조"로 적는다.
- 실측 2026-12-13(초안 확인): 민법 제840조 인용 0건(law.go.kr에서 이 조문에 링크가 없음), 건축법 제11조 44건(예: 「건축기본법」 제25조), 근로기준법 제23조 1건(제84조). MST 261475의 건축법 제11조는 0건과 함께 링크 밀도 경고·"링크 없는 언급 73개" 경고. 근로기준법 시행령 제2조 외부 10건(근로기준법 제2조제1항제6호, 제46조, 제74조, 제78조 등), 제60조 근로기준법 제116조제1항·제2항. 민법 제1019조 제1026조제1호, 링크 없는 제2호 경고.

#### `SLIM_RESPONSE`에서 법령 쪽 나누기: `next_offset`이 조문을 건너뛰지 않음 (이슈 #84)
- 결함: `SLIM_RESPONSE`에서 `law_service`·`eflaw_service`의 한 쪽(`offset`/`max_chars`)은 자르기 전 쪽으로 `next_offset`을 정한 뒤 20KB 크기 제한이 쪽을 잘랐다. 그래서 잘린 조문단위는 끝내 오지 않았다. 측정(2026-12-13): `law_service(id="001872", sections="full", max_chars=8000)`은 18개만 남기고 `next_offset=38`이었고, 끝까지 따라가도 146개 중 64개만 왔다. 목차 brief(`lexlink_toc`)도 같았다: 민법(`id="001706"`)은 330개만 남기고 `next_offset=967`.
- 수정(`sizing.page_law`, `sizing.brief_law`): `SLIM_RESPONSE`에서는 크기 제한이 쪽의 항목을 하나도 자르지 않을 때까지 쪽을 조문단위·목차 항목 단위로 줄인다(판례 쪽 나누기 `page_case`와 같은 방식). `next_offset`은 `offset` + 이 쪽의 항목 수이고, `truncated_fields`·`truncated_note`·`truncated_detail`도 줄인 쪽을 적는다. 이제 0부터 `next_offset`을 따라가면 모든 조문단위가 순서대로 한 번씩 온다(실측 2026-12-13: 001872 `max_chars=8000`은 12쪽에 146개 중 146개, eflaw는 145개 중 145개, 민법 목차는 5쪽에 1,337개 중 1,337개). 조문단위 하나가 한도보다 크면 여전히 크기 제한이 그 조문을 자른다(한 쪽은 조문단위 하나보다 작아질 수 없다).
- 쪽 맞추기는 최종 응답 모양으로 한다: `jo`가 있으면(`sections="brief"` + `jo`, 또는 `jo`와 쪽 나누기) `law_service`·`eflaw_service`가 뒤에 더하는 #64 필드(`statement`, `article`, `deleted_units`, `source_url`)까지 넣고 잰다(`run_service(slim_finish=...)`). 첫 수정의 검토에서 찾은 결함: `law_service(id="001706", jo="000200", sections="brief", offset=648)`은 `next_offset=970`인데 크기 제한이 목차 12개를 뺐고, 민법은 1,337개 중 1,305개, 형법은 463개 중 450개, 자본시장법은 685개 중 648개만 왔다.
- statement(#71): 최종 크기 제한이 `next_offset`이 세는 것을 여전히 잘랐으면 경고를 붙인다. 조문단위나 `lexlink_toc` 항목을 통째로 뺐거나 쪽 본문의 글자를 잘랐으면 "주의: next_offset은 잘린 부분을 건너뜀 — max_chars를 줄여 다시 호출". 쪽에 조문이 하나뿐인데 그 안이 잘렸으면(한도보다 큰 조문, 예: 자본시장법 제9조) `max_chars`를 줄여도 소용없으므로 "주의: 이 조문은 SLIM 크기 한도보다 커서 전부 받을 수 없음(next_offset은 잘린 부분을 건너뜀) — law_josub/eflaw_josub에 jo와 hang을 주어 항 단위로 조회"라고 적는다. 안내는 크기 제한이 자른 가장 깊은 항·호·목 목록보다 한 단계 아래의 josub 인자를 적는다: "law_josub/eflaw_josub에 jo와 hang을 주어 항 단위로 조회(한 항도 크면 ho까지)", "… jo, hang, ho를 주어 호 단위로 조회", 번호 있는 항이 없으면 hang 없이 "… jo와 ho를 …", 조문 본문 글자만 잘렸으면 "조문 본문 자체가 한도보다 큼 — SLIM_RESPONSE 없이 조회". 실측: `law_josub(id="010513", jo="9", hang="1")`은 3.5KB로 잘리지 않고, `law_josub(id="010513", jo="449", hang="1")`은 여전히 83호 중 37호로 잘리며 `hang="1", ho="1"`은 4KB로 잘리지 않는다. 민법 `law_josub(id="001706", jo="840", ho="6")`은 hang 없이 된다. 도구 자체의 statement(#64 조문 응답)에도 적용한다: 경고를 뒤에 붙이고, 크기 제한이 조문을 잘랐으면 "항 N개, 호 M개…"를 "항·호 수 생략(SLIM_RESPONSE 크기 한도로 조문이 잘림, truncated_fields 참조)"으로 바꾼다(전에는 자본시장법 제9조가 15개만 남았는데 "항 31개"라고 했다). 그 뒤에 ". 전부 받으려면 <안내>"를 붙인다(쪽이 아닌 `jo` 호출도). statement 값만 바꾸고, 한도 안에 들 때만 바꾼다. 한도에 가까우면 경고를 남기는 짧은 형태(개수 축약, 법령·조문 이름만, 경고만)를 경고 없는 형태보다 먼저 시도한다. 다음 쪽이 있는 brief+`jo` 쪽에서는 도구 자체의 statement에 "; 목차 N개 중 a~b번째만(다음 offset=…)"을 붙인다(SLIM이 아니어도).
- 목차 쪽: 다음 쪽이 있는 목차 쪽의 statement는 "조문 본문 …자 중 일부 쪽" 대신 "목차만(조문 N개 중 a~b번째, 다음 offset=…; 조문 본문 …자 제외)"이다(SLIM이 아니어도). 잘린 다른 필드 목록에는 목록 순번 대신 필드 이름을 적는다("0"이 아니라 "참조").
- 그대로인 것: `SLIM_RESPONSE`가 없으면 그 목차 쪽 statement 말고는 모든 키가 이전과 바이트 단위로 같다(main 8be6a6e와 135455f에서 기록한 해시로 시험). 키를 더하거나 바꾸거나 빼지 않았다. `law_josub`·`eflaw_josub`는 쪽을 나누지 않아 바뀌지 않는다.

#### 법령명: 비슷하기만 한 법령의 "법령ID로 호출" 안내 제거, `name_resolved_from` 고정 (이슈 #86)
- 버그: `law_as_of`·`law_info`·`upcoming_changes`의 `LAW_NOT_FOUND`에 가장 가까운 후보의 이름이 비슷하기만 하면(difflib 비율 0.75 이상) "그 법령이 맞으면 법령ID X로 호출하세요."가 붙었다. 예: "민법 시행령" → 난민법 시행령(011878). #78이 막은 민법 → 난민법 오연결을 다시 부를 수 있었다. 수정: 후보가 표기만 다른 같은 이름(띄어쓰기, 따옴표·낫표, ·/ㆍ, 가운뎃점 유무)일 때만 이 줄을 붙인다. "가장 가까운 후보: ..."와 `candidates`({law_name, law_id, law_type})는 그대로다. 방어용 이름 확인의 "id/law_id=X로 호출하세요" 문장에도 같은 규칙을 적용했다.
- 버그: `name_resolved_from`이 프로세스 상태에 따라 달랐다. 법령약칭명(성폭력처벌법)이 첫 호출에는 `abbreviation`, 해석기가 배운 뒤에는 `alias`였다. 이제 법령약칭명으로 맞춘 이름(lsAbrv·`target=law` 조회 또는 배운 별칭)은 언제나 `abbreviation`이고 법령약칭명 안내가 붙는다. `alias`는 고정 시드 약칭표에서만 나온다. 값은 `official`·`abbreviation`·`alias`·`id` 그대로다.
- 버그: 따옴표·낫표로 감싼 약칭("「근기법」")은 `LAW_NOT_FOUND`였고 "근기법"은 해석됐다. 약칭표, 시드 확인, 법령약칭명 조회에 정리한 이름(따옴표·낫표 제거, 정확한 이름 검색이 이미 쓰던 것)을 넘겨, 따옴표가 결과를 바꾸지 않는다. "약칭표에 없습니다" 안내도 ㆍ를 무시해, 가운뎃점만 빠진 이름에 ID 안내와 함께 붙지 않는다.
- 수정: 시드 약칭 `AI기본법`이 없는 법령명("인공지능산업 육성 및 신뢰 기반 조성 등에 관한 법률")을 가리켰다. 이제 "인공지능 발전과 신뢰 기반 조성 등에 관한 기본법"을 가리킨다. 다른 시드 대상도 실측했다(2026-12-13, lawSearch target=law, 법령명한글 정확 일치): 46개 모두 있다. 오프라인 테스트가 시드 대상을 이 기록 목록과 대조한다.

#### 핵심 도구: 한 줄 `statement`, 설명 정리 (이슈 #71)
- 신규(추가만): 핵심 도구 25개의 MCP 성공 응답 맨 앞에 최상위 `statement`를 더한다. 응답에 무엇이 들어 있는지 말하는 한국어 한 줄이다. 검색 도구(`law_search`, `eflaw_search`, `prec_search`, `detc_search`, `expc_search`, `decc_search`, `admrul_search`, `cgm_expc_search`, `ordin_search`, `aiSearch`, `lstrm_ai_search`)는 검색어(최대 60자), 검색 범위, 전체 건수, 이 쪽의 행 수, 첫 행을 적는다. 법령 검색 두 도구는 법령명한글이 검색어와 같은 행을 적고(현행, 시행예정, 연혁 순), 이 쪽에 없으면 없다고 적는다. 마지막 쪽을 넘은 page는 "결과 0건"이 아니라 "총 N건, P쪽에는 행 없음(마지막 쪽 초과)"이다. `case_type`을 준 `prec_search`는 업스트림 100행 묶음 안에서 일치한 수(`rows_after_filter`)를 적는다. 예: `판례 검색 "재산분할 기여도", 본문 전문검색: 총 162건 중 3건(1쪽). 첫 행: 대법원 2026-06-05 2026므10105 판결(상속회복등청구의소).` 본문 도구(`prec_service`, `detc_service`, `expc_service`, `decc_service`, `admrul_service`, `cgm_expc_service`, `ordin_service`, 그리고 #64가 statement를 만들지 않은 `law_service`·`eflaw_service`·`*_josub`)는 문서를 밝히고 이 응답에 본문이 얼마나 있는지 적는다(전체, 본문 없는 summary, `next_offset`이 있는 한 쪽, 마지막 쪽, brief, 목차만, `empty_body`). `law_service`·`law_josub`의 날짜는 "기본정보 시행일자"로 적는다. 그 공포본의 기본정보 날짜는 뒤의 단계 시행일일 수 있다(예: 근로기준법은 2026-12-10이 시행 중인데 2027-06-10). 예: `대법원 2022-08-19 선고 2021도3451 판결(강제추행): 판례내용 9,624자 제외(sections=summary, 인용 불가).` `article_citation`, `law_amendment_summary`, `article_amendment_diff`는 건수, 첫 개정 행, 변경 내용(종류별 바뀐 줄 수, 한쪽 판에만 있는 조문, 응답의 `warning`)을 요약한다.
- 계약: 기존 키의 이름·값·형태·순서는 그대로다. `statement`만 맨 앞에 끼우며, 빼면 이전 응답과 같다. 이미 `statement`가 있는 응답(`law_as_of`, `prec_status`, `law_constitutional_check`, #64 조문 응답)과 오류, HTML, 해석할 수 없는 본문은 바꾸지 않는다. 응답에 있는 것만 말하고 법적 결론은 쓰지 않는다. MCP로 들어온 호출에만 붙인다(`src/lexlink/statements.py`, 등록 래퍼에서 적용). 그래서 다른 도구의 결과를 안에서 재사용하는 도구는 바뀌지 않는다. 만들다 실패해도 호출은 실패하지 않는다. `SLIM_RESPONSE`에서는 statement를 뺀 응답에 크기 제한을 적용하므로 나머지는 이전과 바이트 단위로 같다. 그다음 전체 결과로 만든 statement를 앞에 붙이되, 20KB를 넘기면 줄이거나 뺀다. 크기 제한이 본문을 잘랐으면 "전체"라고 하지 않고 남은 양을 적는다("판례내용 N자 중 M자만 남음(SLIM_RESPONSE 크기 한도로 잘림…)"). 기본 brief이면 전체 본문도 적고("판례내용 34,834자 중 brief 5,252자, 그중 3,546자만 남음…"), 쪽 나눔 응답이면 "주의: next_offset은 잘린 부분을 건너뜀 — max_chars를 줄여 다시 호출"을 붙인다(#84 이후에는 크기 제한이 `next_offset`이 세는 것을 여전히 잘랐을 때만, 위 참조). 자리가 모자라면 괄호 밖의 문장·구절 경계에서 줄이고, 들어가면 "[SLIM_RESPONSE로 잘림]"과 그 경고는 남긴다. 그래도 자리가 없으면 statement를 아예 붙이지 않는다.
- 도구 25개의 설명을 정리했다. 앱 허용 목록 26개 중 `article_amendment_diff`는 이미 목적이 먼저 와서 그대로 두었다. 앱 내부 호출 도구 `prec_status`, `law_constitutional_check`도 같은 이유로 그대로다.
  - 첫 문장이 목적을 말한다.
  - "Which tool:" 줄에 선택 기준을 적었다: `law_*`(공포일 기준)와 `eflaw_*`(시행일 기준), `*_search`·`*_service`·`*_josub`, `law_as_of`(기준일 시점 본문). 관련 도구(`prec_status`, `law_constitutional_check`, `expc_*` 대 `cgm_expc_*`)도 안내한다.
  - 인자 예시는 사람 표기를 먼저 둔다(`law_as_of`의 `as_of`: 20160503보다 "2016-05-03"을 먼저).
  - 수정: `lstrm_ai_search` 설명은 정의를 돌려준다고 했으나 실제 행에는 용어명과 관계 링크만 있다(정의는 `lstrm_search` + `lstrm_service`).
  - 수정: `eflaw_search`는 `nw`를 생략하면 현행만 나온다고 했으나, 실제로는 `nw`를 보내지 않아 모든 상태가 섞여 온다(2026-12-13 실측: "근로기준법" 150행, 첫 100행 중 연혁 94, 시행예정 3, 현행 3). `ef_yd`도 현행 행으로 한정되지 않는다. 설명과 `nw` 스키마 설명을 실제대로 고쳤다(`nw="3"`이 현행만).
  - tools/list는 220,090바이트에서 222,801바이트가 됐다(상한 234,300). 도구, 인자, 타입, 기본값, 정책은 바뀌지 않았다.

#### 법령명: 로컬 약칭표에 없는 법령약칭명 (이슈 #81)
- 버그(#78 이후): `target=eflaw` 법령명 검색은 법령약칭명 열을 보지 않아, LexLink 약칭표에 없는 등록 약칭(성폭력처벌법, 집시법)이 `law_as_of`, `law_constitutional_check`, `citation_verdicts` 등 공용 해석기를 쓰는 도구에서 `LAW_NOT_FOUND`가 됐다.
- 수정(공용 해석기 `_resolve_law_versions`): `LAW_NOT_FOUND` 전에 이름을 법령약칭명으로 찾는다. lsAbrv 목록이 캐시에 있으면 그것으로(호출 없음), 없으면 `lawSearch target=law` 1회(이 target은 법령약칭명을 맞춤, 정확히 일치할 때만). 찾으면 정식 법령명으로 해석하고 `name_resolved_from: "abbreviation"`과 약칭 안내를 붙인다. 모르는 이름은 그대로 `LAW_NOT_FOUND`, 조회 본문을 해석할 수 없으면 업스트림 오류다. 추가 호출은 센다(정책 notes 갱신, `law_constitutional_check` 최대 16회).
- 여러 법령이 함께 쓰는 약칭(lsAbrv 목록에 6개, 예: 부동산거래신고법 → 012480 시행예정, 012004 연혁)은 행 순서와 관계없이 현행·시행예정이고 공포일자가 가장 늦은 행으로 해석한다. 약칭 조회와 resolver가 배우는 별칭 모두 같다(배운 별칭은 더 나은 행이 오면 바뀌고, 시드 별칭은 바뀌지 않음).
- `citation_verdicts`: 해석되지 않는 법령명은 언제나 `not_found` + `law_not_found`다(적힌 이름의 법령은 없음). 비슷한 후보가 있으면("개인정보법") `closest_law_candidates`(law_name, law_id, law_type)를 "혹시 이 법령인지" 안내로만 붙이고 판정은 `not_found` 그대로다.
- 법령명 검색 결과가 0행이면("개인정보법") `LAW_NOT_FOUND.candidates`를 고정된 시드 약칭표에서만 만든다(lsAbrv 캐시·배운 별칭은 쓰지 않아 같은 이름은 언제나 같은 후보; difflib 비율 0.8 이상, 최대 3개, 추가 업스트림 호출 없음). 공유 약칭의 순위는 현행, 시행예정, 연혁 순이다. resolver의 별칭 학습은 잠금으로 보호한다(작업 스레드).
- 값 변경: `law_constitutional_check`는 "근기법" 같은 등록 약칭에 `searched_scope.law_name_resolved_by: "abbreviation"`을 준다(main은 `exact`).

#### `law_constitutional_check`: 법령명 엄격 해석(#78 해석기)
- 법령명을 `law_as_of`와 같은 #78 엄격 해석기로 확인한다: 정확한 법령명, 이어 법령약칭명·등록 약칭, 첫 쪽 100행이 정확한 이름 없이 가득 차면 현행(nw=3)으로 한 번 더, 그래도 없으면 `VALIDATION_ERROR` + `reason: "LAW_NOT_FOUND"` + `candidates`. 검색 본문을 해석할 수 없으면 업스트림 오류다. 예전 20행 `law_search` 포함 일치는 긴 이름 뒤에 가려진 상법을 찾지 못했다. 응답 형태는 그대로이고(`searched_scope.law_name_resolved_by`는 `exact`/`abbreviation`), `upstream_calls`에 법령명 검색이 포함된다.

#### `citation_verdicts`: 앱용 인용 판정 (이슈 #65)
- 신규 도구, 앱 내부 호출 전용(2026-12-13 LexAgent와 합의, 앱의 모델용 `verify_citations`와 다른 도구). 정책 `assist`·`heuristic`·`upstream_calls` 20: 계약 v1에는 숨김 필드가 없어 앱의 모델 노출 조건(primary/derived, normal, 호출 5회 이하) 밖에 두었다. 도구 수 70 -> 71(#68의 `law_info`, `upcoming_changes` 포함).
- 입력: 구조화된 인용 키 목록 `citations`(문장 원문 불필요, 최대 50건, 넘으면 `VALIDATION_ERROR`). 법령 `{law_name 또는 law_id, article("839의2"), paragraph?, item?, subitem?, quoted_numbers?(["3년", "20분의 1"]), quoted_title?, as_of?, id?}`, 판례 `{case_number("94므1713, 1720" 가능), court?, decision_date?, judgment_type?, id?}`, 호출 단위 `as_of`(기본 오늘). 선택 `text`를 주면 보수적인 정규식으로 인용을 뽑는다(`같은 법` 같은 되짚기와 법령명 없는 조문은 건너뜀).
- 인용별 출력(키는 모두 영문): `verdict` verified / mismatch / not_found / deleted / overruled / unconstitutional / ambiguous / unverifiable, `reasons` 코드(`staged`·`staged_law_level_only`는 아래 `checks.staged` 참조, `deleted`, `name_partial`, `predecessor`, `number_mismatch`, `number_not_in_unit`, `title_mismatch`, `date_mismatch`, `court_mismatch`, `type_mismatch`, `unit_ambiguous` 등, 전체 목록은 docs/API_REFERENCE.md), `unverifiable.reason` upstream_error / timeout / rate_limited / not_provided / unsupported(업스트림 실패는 `not_found`가 아님), `checks`, `source_text`(인용한 단위 본문, 최대 1500자), `source_url`. 법령은 `constitutional`(law_constitutional_check 요약; 위헌·헌법불합치 결정일이 조문의 마지막 개정 표시 뒤이고 기준일 이전일 때만 `unconstitutional`), 판례는 `hit {case_number, court, decision_date, judgment_type, precedent_id, case_name}`와 `overruled`(prec_status 요약)를 더한다.
- 법령은 `law_as_of`(기준일 시행 버전)와 그 버전의 #64 `article_struct`로 판정한다. 인용한 숫자는 인용한 단위의 본문하고만 비교한다(2년 = 이년, 20분의 1 = 1/20, 5% = 100분의 5, 전각 숫자·쉼표 정리, 개정 표시·날짜·제N조/항/호 참조는 숫자로 보지 않음). 항 없이 준 호가 여러 항에 있으면 `ambiguous`.
- `checks.staged`를 명시적으로 나눴다(앱 피드백): `{article`(부칙이 이 조문의 시행일을 기준일 뒤나 계산할 수 없는 날로 정함), `law_level`(고른 개정본의 시행일이 여럿: `partial_effect.mst_effective_dates`; law_as_of가 조문 적중 때도 켜는 `partial_effect.possible`이 아님), `scan_complete`(관련 부칙을 모두 읽음: 전문 조회 성공, 적중 상한 5건 미만, 계산할 수 없는 시행일 없음; law_as_of의 `partial_effect.article_scan.scan_complete`와 같은 공용 함수 `as_of.article_scan_complete`)`}`. `staged` 사유는 `article`이 참이거나 `law_level`이 참이고 `scan_complete`가 거짓일 때만 붙는다. 완전한 검사에서 조문이 언급되지 않은 법령 단위 단계 시행은 `staged_law_level_only`와 메모 "이 법에는 단계 시행 부칙이 있으나 이 조문은 언급되지 않음"을 붙이고 판정은 그대로 둔다(예: 오늘 기준 근로기준법 제52조).
- 비용: 같은 법령·조문·사건은 호출 안에서 한 번만 조회하고 캐시를 쓴다. 업스트림 429 이후 남은 인용은 조회하지 않고 `unverifiable(rate_limited)`. 429·타임아웃은 호출 전체를 실패시키지 않으며(`status: ok`), 게이트웨이에는 배치 전체가 `tools/call` 한 번이다(`upstream_calls`는 배치 합계). 2026-12-13 실측(캐시 없음): 법령 인용 1건 4~15회(헌재 단서 포함), 판례 1건 1~4회, 16건 일괄 65회(`check_constitutional=false, check_overruling=false`면 28회), 같은 호출 반복 0회. 호출 수는 본문 `upstream_calls`와 `_meta["lexlink/upstream_calls"]`에 있다.
- 실측 회귀 세트(법률 예시는 초안, 변호사 검토 전): 민법 제839조의2 제3항 "3년" -> mismatch(2년), 민법 제840조 제6호 -> verified, "5년"을 제840조 제5호와 비교하면 mismatch(3년)이고 제6호(숫자 없음)와 비교하면 ambiguous + `number_not_in_unit`, 민법 제1112조 제4호 -> deleted(2024-09-20), 민법 제9999조 -> not_found, 근로기준법 제52조 제1호(항 없음) -> ambiguous + `staged_law_level_only`, 근로기준법 제53조 기준일 2018-08-01 -> staged(부칙: 제53조제3항 2021-07-01), 형법 제241조 기준일 2015-03-01 -> unconstitutional(2009헌바17), 94므1713, 1720 -> overruled(2013므2250), 2013므2250 선고일 2014-07-17 -> date_mismatch, 2019므99999 -> not_found. 오프라인 테스트는 이 기록 응답(`tests/fixtures/citation_verdicts_upstream.json.gz`)을 재생한다.
- 리뷰 반영(2026-12-13 적대적 검증): 공식 법령명도 등록 약칭도 아닌 이름은 verified/deleted/not_found가 되지 않고 `ambiguous` + `name_partial`(헌재 검색 안 함; law_as_of가 민법 시행령을 난민법 시행령으로, 상법을 국가배상법으로 고르는 문제 #78 포함). `law_id`와 다른 `law_name`은 `mismatch` + `law_name_mismatch`. 같은 종류의 다른 값(3개월 대 3년)은 `mismatch`, 인용한 단위에 없는 숫자는 `ambiguous`(`number_not_in_unit`, 아래 참조), 읽지 못한 숫자("2년 6개월")는 `ambiguous` + `number_unparsed`. 빈 응답·`{}`·잘린 응답·문자열 루트는 not_found가 아니라 `unverifiable(upstream_error)`: 조문 not_found는 기본정보가 있는 본문일 때만, `law_not_found`는 law_as_of의 새 `reason: "LAW_NOT_FOUND"`일 때만(그 밖의 `VALIDATION_ERROR`는 `unsupported`), 판례 색인 본문은 `totalCnt`가 있는 루트가 필요하고, law_as_of의 법령명 검색도 해석할 수 없는 본문을 업스트림 실패로 본다. `BEFORE_EARLIEST_AVAILABLE_VERSION`은 `unverifiable(not_provided)`(not_found는 `BEFORE_FIRST_ENFORCEMENT`만). 요청한 헌재·판례 변경 확인이 실패하면 verified 대신 `unverifiable(그 사유)`, `needs_review`·`incomplete_search`·`possible_overruling_needs_review`는 `ambiguous`, 헌재 조회가 한 번 시간 초과되면 남은 헌재 확인은 건너뛴다. 위헌·헌법불합치 결정은 인용한 항·호·목 자체에 더 늦은 개정 표시가 있을 때만 제외하고, 조문의 다른 곳에만 있으면 `ambiguous`, 기준일 뒤의 형벌조항 위헌 결정은 `ambiguous` + `constitutional_penal_retroactive`, 헌법불합치·한정위헌은 `constitutional_nonconformity`·`constitutional_limited`. `서울중앙지방법원-2020-가합-1757` 형식의 색인 행을 읽고(법원은 앞부분, 판례 변경은 대법원만 확인하고 그 밖은 `not_applicable`), 해석 못 하는 행만 있으면 `unverifiable`. `judgment_type`은 판결/결정/명령을 정확히 비교하고 전원합의체는 전원합의체와만 맞으며 " : 확정/항소" 꼬리는 버리고, 업스트림 판결유형이 비면 `type_not_provided`. 그 밖에 법령명의 「」 제거, 단위를 붙인 삭제 조문은 `deleted`, 호출당 45초 예산(`budget_exhausted`, 남은 인용은 `unverifiable(timeout)`), 문장 추출은 괄호 없는 법령명을 알려진 이름(resolver 별칭, 앞 단어와 합친 "개인정보 보호법" 포함)일 때만 받고 "구 민법"은 건너뛰며 "전원합의체 판결"을 유지, 단위가 단어 안이면 숫자로 읽지 않고(1세대, 1분기) "이십일"은 20일로 읽는다.
- 재검증 반영: 인용한 단위에 없는 숫자는 숫자 해석기가 검증될 때까지 mismatch가 아니라 `ambiguous`(`number_not_in_unit`)이고, 같은 종류의 다른 값은 그대로 `mismatch`(`number_mismatch`)다. 단위는 공통 척도로 비교한다(2년 = 24개월, 12개월 = 1년, 1주 = 7일). 옛 법령의 기간 "N월"("3월내", "6월,")은 개월로 읽고(날짜 제외), "2명의", "1회의", "1주의", "30일부터"도 읽는다. "3년 이하의 징역", "징역 3년", "5년 이상의 징역", "100분의 50 이상"으로 인용하면 숫자만 비교한다. 전원합의체 판결을 "판결"로 인용하면 verified를 유지하고 안내 사유 `en_banc_not_stated`를 붙인다. 문장 추출은 "구 민법"처럼 "(구) 민법", "舊 민법"도 건너뛴다. law_as_of의 `LAW_NOT_FOUND`가 아닌 `VALIDATION_ERROR`(입력은 먼저 검증하므로 해석할 수 없는 본문)는 `upstream_error`로 보고, law_as_of의 연혁(LID) 쪽에도 법령명 검색과 같은 본문 검사를 한다. 헌재 확인은 이 도구 안에서 `max_scan` 12로 읽는다(`constitutional_incomplete` 감소).
- 시간 예산(아래 모든 도구의 동작 변경 참조): `LawAPIClient`의 모든 law.go.kr 요청에 실제 총 시간 상한을 둔다(연결 + 본문 전체; httpx 읽기 타임아웃만으로는 조금씩 오는 본문이 57초까지 갔다). 모든 도구는 클라이언트 타임아웃(`LEXLINK_TIMEOUT`, 기본 60초), `citation_verdicts`는 남은 45초 예산을 문맥 마감으로 law_as_of·헌재 확인·prec_status에 넘긴다. 1단계는 판례 먼저, 이어 법령 핵심 조회, 2단계는 헌재·판례 변경 확인이어서 느린 조문 하나가 나머지를 굶기지 않는다. 호출당 최악의 경우는 45초 + 진행 중 응답의 해석 시간이다.
- **모든 도구의 동작 변경:** `LawAPIClient`의 모든 law.go.kr 요청에 총 시간 상한을 강제한다(클라이언트 타임아웃 `LEXLINK_TIMEOUT`, 기본 60초. 연결, 조금씩 오는 본문, 그 뒤의 멈춤까지 포함; 전에는 읽기마다의 타임아웃뿐이라 호출이 타임아웃을 넘길 수 있었다). 요청은 작업 스레드에서 돌고 상한에서 `TIMEOUT`으로 버린다. 문맥 마감이 이미 지난 요청은 보내지 않고 `upstream_calls`에도 세지 않는다. 호출한 쪽이 이미 포기한 대기 요청은 보내지 않고, 작업 스레드의 읽기 타임아웃은 최대 30초여서(전에는 읽기마다 60초, 호출하는 쪽은 총 상한이 막음) 버려진 채 멈춘 요청도 그 안에 스레드와 연결을 놓는다. 도구가 정한 문맥 마감(`citation_verdicts`)이면 `TIMEOUT`에 `deadline: "context"`와 그 원인을 밝힌 메시지가 붙는다.
- 재검증 2: 인용한 숫자의 한정어를 남겨 비교한다. 인용 단위에 같은 숫자가 다른 한정어로 있으면 `mismatch` + `bound_mismatch`(형법 제250조 "5년 이상의 징역"에 "5년 이하의 징역"), 한정어 없이 숫자만 있으면 `ambiguous` + `bound_not_in_unit`(이내·내는 이하와 같게 봄). "N년 M개월"은 한 숫자다(18개월 = 1년 6개월, 1년은 맞지 않음). 매년/매월/올해/다음 해 뒤의 달과 "N월 N일"은 기간이 아니다. "개정 전 민법 제N조"는 구 민법처럼 건너뛴다. 45초 예산을 다 쓴 뒤의 시간 초과에는 `budget_exhausted`(사유와 최상위 표시)를 붙여 느린 업스트림과 구분한다.
- 권장 사용: 호출당 인용 약 25건(16건이 캐시 없이 업스트림 65회·18초, 50건은 예산에 닿을 수 있음). 재시도 규칙: `unverifiable` 중 `timeout`, `rate_limited`(잠시 뒤), `upstream_error`, `budget_exhausted`는 그 인용만 모아 다음 호출에서 다시 판정할 수 있고(캐시된 조회는 비용 없음), `not_provided`, `unsupported`는 다시 해도 바뀌지 않는다.
- #78(law_as_of 법령명 엄격 해석) 병합 뒤: 법령명은 law_as_of에 맡긴다(`LAW_NOT_FOUND` -> `law_not_found`, ARTICLE_NOT_FOUND는 인용한 법령을 가리킴). `name_partial`은 안전장치로만 남고 `checks.law.name_resolved_from`을 전달한다. 상법 인용은 다시 상법으로 판정된다. `citation_verdicts` 안의 헌재 확인은 law_as_of가 준 공식 법령명을 그대로 쓴다(`run_constitutional_check(official=True)`, law_search 1회 감소). 그 자체의 20행 법령명 조회가 상법을 찾지 못해 상법 인용이 모두 `unverifiable(unsupported)`가 되던 문제다. 공개 도구 `law_constitutional_check`도 이제 #78 해석기를 쓴다(별도 항목 참조).
- 함께: 실패한 검색의 `upstream_status`(예: 429)를 `failed_sources`와 law_as_of 본문 조회 오류에 남겨 요청 한도와 다른 실패를 구분할 수 있게 했다.

#### 법령명 해석: 포함 일치로 조용히 넘어가지 않음 (이슈 #78)
- 2026-12-13 실측: eflaw 이름 검색은 연혁 행까지 100건에서 끊어, `주택법`이 공영주택법(`law_as_of`의 `name_match: partial`)으로, `상법`이 국가배상법(ARTICLE_NOT_FOUND)으로 연결됐다. 공용 `_resolve_law_versions`/`select_law_rows`를 쓰는 `law_as_of`, `law_amendment_summary`, `chain_amendment_track`, `simplify_article`, `chain_law_system`이 영향을 받았다.
- 이제 이름이 정규화(공백, ·/・→ㆍ, 「」『』·따옴표 무시) 후 법령명한글과 같아야 한다. 첫 쪽(100행)이 가득 찼는데 정확한 행이 없으면 현행 법령만 다시 검색한다(`nw=3`, 몇 행, 실측 확인). 등록된 약칭·법령약칭명(자본시장법)은 안내와 함께 허용한다(`law_as_of`는 `caveats`, 나머지는 `warnings`). 그 밖에는 `VALIDATION_ERROR` + `reason: "LAW_NOT_FOUND"`(#65와 같은 방식, `ToolValidationError(extra=...)`)로 실패하며 `hints`에 가장 가까운 이름과 법령ID, `candidates`를 준다. `law_info`/`upcoming_changes`를 포함해 모든 호출자가 같은 오류를 받는다(#68에서는 이름 불일치가 `NOT_FOUND`였음). 이름 검색 본문이 비었거나 깨졌으면 LAW_NOT_FOUND가 아니라 업스트림 실패(UPSTREAM_ERROR)다. `legal_resolver`도 공식 법령명을 엄격히 맞추고(nw=3 재검색) 정확한 행이 없으면 `citations_skipped` 경고와 함께 인용 조회를 건너뛴다.
- 추가 필드 `name_resolved_from`(`official`|`abbreviation`|`alias`|`id`)을 `law_as_of`, `law_amendment_summary`, `chain_amendment_track`, `simplify_article`에 싣는다. `name_match`는 그대로다.
- `law_as_of` 결정: `name_match: "partial"`은 더 이상 나오지 않는다(다른 법령으로 조용히 답했기 때문). 값 목록은 그대로. `exact`/`id`는 이전과 같고 약칭은 `exact`.
- 정확한 이름: 응답과 이름 검색 호출은 변하지 않는다(민법, 형법, 근로기준법, 도로교통법 시행령, 개인정보 보호법 실측 확인). `law_amendment_summary`, `chain_amendment_track`은 시드된 법령명→법령ID 캐시(법령구분이 있는 항목)를 써서 이름 검색을 건너뛴다(-1회). `law_as_of`는 동명 법령ID 목록이 필요해 쓰지 않는다. 이름이 첫 쪽에 없을 때만 재검색 +1회(`law_as_of` 상법 6회, 정책 notes 갱신, 선언 `upstream_calls`는 5 유지).

#### 신규: `law_info`, `upcoming_changes` (이슈 #68)
- `law_info(law_name | id | mst, reason_offset, reason_max_chars)`: 한 개정본의 소관부처(이름·코드), 연락부서·전화(`contact_depts`에 전부), 제개정구분, 공포번호·일자, 시행일자, 제개정이유. law.go.kr은 최상위 `제개정이유`를 법령 전체를 요청한 `lawService.do`에서만 준다(`JO`를 주면 없음; 2026-12-13 민법·저작권법·119구조ㆍ구급에 관한 법률로 확인). 그래서 법령 전체를 읽되 위 필드만 돌려준다. 이유는 `reason_max_chars`(200~20000, 기본 3000)자까지만 주고 `reason_chars`, `reason_truncated`, `reason_next_offset`을 함께 준다. 타법개정이면 이유가 고친 다른 법률의 것일 수 있다(`reason_note`). `law_service`/`eflaw_service`의 선택 인자가 아니라 새 도구로 둔 이유: 두 도구는 `jo` 중심이고 크기 제어가 있어, 선택 필드를 얹으면 작은 요청 뒤에서 법령 전체를 읽게 된다. 기존 응답은 그대로다.
- `upcoming_changes(law_name | law_id, article, article_branch)`: 공포됐으나 아직 시행되지 않은(시행일자가 오늘 이후) 개정 목록. `law_amendment_summary`와 같은 이력 조회에서 고르고 `days_until_effective`를 붙인다. 개정본(MST)당 한 항목(단계 시행이면 `effective_dates[]`, 이미 현행인 MST는 `partially_in_force`). `article`을 주면 각 개정본을 공포일자·번호 기준 바로 앞 개정본과 `article_amendment_diff` 로직으로 비교한다(최대 3건, 본문·변경 목록 길이 제한). "오늘"은 한국 시간(Asia/Seoul)이며 `law_as_of`의 기본 날짜에도 적용된다. 이름이 정확히(또는 약칭으로) 일치하는 법령이 없으면 다른 법령 대신 NOT_FOUND다. 부칙이 조문별로 따로 정한 시행일은 계산하지 않는다(`law_as_of` 사용).
- 두 도구 모두 `_meta["lexlink/policy"]`를 싣는다. 도구는 70개가 된다.

#### 조문 구조화 필드: `statement`, `article`, `deleted_units`, `source_url` (이슈 #64)
- 신규(추가만): `jo`를 준 `law_josub`, `eflaw_josub`, `law_service`, `eflaw_service` 성공 응답(JSON·XML)에 최상위 필드 4개를 더한다. `raw_content`와 기존 필드는 그대로이고 새 키는 모두 영문이다. `statement`는 한국어 한 줄 요약("민법 제840조(재판상 이혼원인), 2026-03-17 시행, 항 0개(번호 없는 본문), 호 6개"), `article`은 `{label, title, text, effective_date, deleted, paragraphs[{label, text, deleted, items[{label, text, deleted, subitems[...]}]}]}`이며 업스트림의 dict/list 혼용 형태를 정규화한다. 번호 없는 단일 항은 `label: null`, 라벨은 `제1항`/`제2호의2`/`가목`/`제289조의2`, "삭제 <2024.9.20>"은 `deleted: true`와 `deleted_on: "2024-09-20"`(본문 텍스트 유지)이다. `deleted_units`는 삭제 단위의 경로(`["제1항 제2호의2"]`), `source_url`은 사람용 law.go.kr 링크 `https://www.law.go.kr/법령/<법령명>/제840조`(퍼센트 인코딩; 2026-12-13 실측으로 해당 조문 위치가 열리고 가지조문도 열림, 없는 법령명은 한글주소 오류 페이지)이다.
- `article.effective_date`와 `statement`의 시행일은 그 판본의 시행일자(기본정보)이고, 조문 자체의 조문시행일자는 `article.text_effective_date`다. `source_url`은 현행 호출(id만)이면 `https://www.law.go.kr/법령/<법령명>/제840조`, `mst`를 지정하면(eflaw 도구는 `ef_yd`와 함께) 그 판본의 시행일을 보여주는 `https://www.law.go.kr/lsInfoP.do?lsiSeq=<mst>&efYd=<efYd>`이다(조문 위치 이동 없음. `mst`만 주고 `ef_yd`가 없으면 law.go.kr이 그 MST의 다른 시행일을 열 수 있어 최상위 `source_url_note`가 `article.effective_date`를 기준 시행일로 안내한다. 공포번호/공포일자 형식은 그 공포본의 가장 이른 시행일만 연다). 가지 있는 목은 `가목의2`로 표기한다. 크기 제한 응답에 조문 전체가 없어 구조화 필드를 만들지 못하면 `notes`에 사유를 적는다.
- 이 필드들 때문에 응답이 커진다(중앙값 약 +56%). 기본값에서 `raw_content`를 빼기 전까지 유지된다(별도 이슈).
- `hang`/`ho`/`mok`를 주면 구조화 필드는 고른 단위만 담고(XML 본문이 전체로 남아도 동일) `article.unit`과 `statement`에 단위가 표시된다. `jo`가 없거나 오류·HTML이거나 요청한 조문이 없는 페이지에는 붙지 않는다. 파싱은 `src/lexlink/article_struct.py`에 있고 인용 검증기(#65)가 재사용할 예정이다.

#### `law_as_of`: `transitional_provisions` (이슈 #72)
- 선택 인자 `include_transitional=true`(기본 false: 추가 호출 없음, 응답은 이전과 동일)와 `article`을 주면 새 필드가 붙습니다. 기준일 이후 공포된 개정의 부칙 가운데 조회한 조문을 언급한 적용례·경과조치 원문입니다(가지조문, "제A조부터 제C조까지", 각 호 인식은 `scan_bupchik`과 같은 매칭). 항목: `bupchik`, `announced_date`, `announcement_no`, `amendment_effective_date`(가장 이른 시행일)/`amendment_effective_dates`(그 개정의 모든 시행일), `pending`(하나라도 오늘 이후면 true, 개정본 목록에 없으면 null), `section`(예: `제2조(적용례)`), `kind`, 원문 `text`(700자, `text_truncated`). 최신순 최대 8건(slim 3건), 넘으면 `transitional_total`/`transitional_truncated`와 caveat. 선택 버전 자신의 부칙에 이미 있는 단위(공포일자+공포번호 같음)만 제외하므로 기준일 전 공포·후 시행 개정은 남습니다. 이후 부칙은 개정 후 조문 번호를 쓰므로 caveat로 알리고, 번호 의심 data_warnings가 있으면 목록을 싣지 않습니다. 시행일 조항과 "다음과 같이 개정한다" 부분은 싣지 않고, 조문을 언급하지 않은 법 전체 규정도 싣지 않습니다(공식 MCP는 13건, 약 4KB를 모두 붙임).
- 출처: 플래그를 켠 때만 그 법의 최신 버전 `lawService` 1회 추가 호출(선언된 `upstream_calls`는 5 그대로, 플래그가 +1; 선택 MST가 최신이면 생략)(부칙에 모든 개정이 들어 있음). 실패하면 `transitional_provisions`는 `null`이고 caveat가 붙습니다. 항목이 있으면 caveat로 알리며 slim 모드는 3건만 둡니다.
- 더하기만 합니다. `partial_effect.possible`, `partial_effect.article_scan.article_staged_enforcement_found`와 그 밖의 필드는 이전과 같이 선택된 버전 자신의 부칙으로 계산합니다(이후 부칙 유무에 따른 회귀 테스트). 실측: 주택임대차보호법 제6조 @2019-01-01은 2020년 계약갱신 적용례(부칙 제17363호), 소득세법 제55조 @2022-01-01은 경과조치(제19196호), 민법 제840조와 근로기준법 제53조 @2018-08-01은 없음.
- `partial_effect.article_scan.scan_complete`(bool) 추가(더하기만): 선택 버전의 부칙 단위를 모두 읽었고(부칙 1건 이상, 모든 단위에 본문), 5건 상한에 닿지 않았고, 계산할 수 없는 날짜(`unresolved`/`settled_unresolved`)가 없을 때만 true. 그 밖에, 스캔을 못 돌렸을 때도 false입니다. `possible`과 `article_staged_enforcement_found`는 바뀌지 않습니다. 실측: 근로기준법 제53조 @2018-08-01 found=true·complete=true, 근로기준법 제56조 @2026-01-01 possible=true·found=false·complete=true.

#### `prec_search`: `jo`(참조법령) 필터가 조용히 무시되던 문제와 가지조문 0건 (이슈 #66)
- 2026-12-13 라이브 실측(`lawSearch.do?target=prec`): `JO`는 `query`를 보내지 않을 때만 적용됩니다. `query`가 있으면(`*`도) 업스트림은 `JO`를 무시하고 query를 법령명으로 읽습니다(`JO="민법 제840조"`+`query="*"` -> 전체 176,256건, `JO`만 -> 367건). LexLink는 항상 `query="*"`를 보내 `jo`가 걸러 주지 않았습니다. 이제 `jo`가 있고 `query`가 `*`이면 query를 보내지 않습니다. 키워드 `query`와는 업스트림이 AND 검색을 못 하므로 `warnings`에 `jo`가 적용되지 않았다고 적습니다.
- `jo`의 가지조문("민법 제839조의2", "민법 839조의2", "제839조의2")은 200건 넘게 인용되는데도 업스트림이 0건을 돌려줍니다. 의 뒤에 공백을 둔 "민법 제839조의 2"는 203건입니다. LexLink가 이 형태로 보내고 `filters_applied.jo`{requested, sent, branch_article, match}와 `notes`를 남기며, 뒤에 붙은 항·호·목은(가지조문과 함께면 0건이 되어) 보내지 않습니다. 업스트림은 정확한 조문이 아니라 토큰으로 일치시키므로(상법 제542조의 8이 제542조의6만 인용한 판결도 돌려줌) 다른 조문을 인용한 행이 섞일 수 있습니다. 노트가 `prec_service`의 참조조문 확인 또는 `query='"제839조의2"', search=2` 교차 확인을 안내하고, 0건이면 `hints`가 붙습니다. 라이브 수정 후: 민법 제839조의2 203건, 제1008조의2 65건, 제840조 367건(수정 전 LexLink 경유 제840조는 176,256건, 가지조문 직접 호출은 0건).
- 일반 조문 뒤의 항("민법 제840조 제1항"은 라이브에서 0건)과 두 번째 조문도 보내지 않으며(첫 조문만 사용), 호는 여전히 행을 돌려주므로 유지합니다. 모든 `jo`에 `filters_applied.jo`{requested, sent, applied, branch_article, match}를 남기고, 키워드 `query`가 있으면 `jo`를 고치지 않고(`applied: false`) 경고만 붙입니다. 0건이면 `hints`가 붙습니다. 법령명만 있는 값과 일반 조문은 그대로 보냅니다.

#### `prec_service(check_overruled=true)`: 같은 호출에서 판례 변경 확인 (이슈 #67)
- 선택 인자 `check_overruled: bool = False` 추가. 기본 false이면 응답은 이전과 같고 업스트림 호출도 늘지 않는다. true이면 `prec_status` 스캔(같은 코드: `run_overruled_check`가 id로 `run_prec_status`를 호출하며 사건번호는 가져온 본문에서 얻는다)을 돌려 `overruled_check` 객체를 붙인다: `verdict`(`overruled_found`, `possible_overruling_needs_review`, `not_found_in_scan`, `incomplete_search`, `unknown`, `unverifiable`), `evidence_confidence`(근거가 없으면 null, 판정의 확신도가 아님), `partial`, `overruling_cases`(사건번호·id·선고일·원문 인용·근거 종류), `leads`, `statement`, `upstream_calls`(논리적 호출 수, 캐시 적중 포함), `max_scan`(5), `searched_scope`. `unverifiable`을 포함해 모든 결과가 같은 키를 가진다, 그리고 `not_found_in_scan`이 "변경된 적 없음"이 아니라는 `note`.
- 비용: 업스트림 호출이 통상 7회, 최대 약 18회 늘어난다(`prec_status` 참조). 모든 `sections` 모드에서 동작하고, `offset`/`max_chars` 쪽 단위 조회에서는 첫 쪽(offset 생략 또는 0)에만 붙는다.
- 확인에는 전체 30초 제한이 있어(최악 약 30초 추가 지연) 30초는 대기와 작업 모두의 한도이며, 넘기면 `incomplete_search`, `partial: true`이고 본문은 그대로 오고 작업은 다음 업스트림 호출 전에 멈춘다(백그라운드 무한 호출 없음). 동시에 4건까지만 확인하고 초과분은 대기 없이 즉시 `incomplete_search`이며, 응답 뒤에도 작업이 진행 중인 호출을 마칠 때까지(클라이언트 제한 약 60초까지) 자리가 유지될 수 있다. 작업 스레드는 요청 컨텍스트(호출 수 카운터, 요청별 OC)를 복사해 쓴다. 기본 조회 자체가 오류이면 `overruled_check`는 붙지 않는다.
- 확인이 실패해도(업스트림 오류·시간 초과·해석 불가) 호출은 실패하지 않는다. 판례 본문은 그대로 오고 `overruled_check: {verdict: "unverifiable", error: ...}`가 붙는다. `_meta["lexlink/policy"]`는 추가 호출 안내 문구만 바뀐다.

#### `law_josub` / `eflaw_josub`: `hang`/`ho`/`mok` 번호 그대로 입력, 조용한 조문 전체 응답 제거 (이슈 #61)
- 버그: `eflaw_josub(id="001706", jo="840", ho="6")`(민법 제840조 제6호)이 `status: ok`로 조문 전체를 돌려줬다. law.go.kr은 6자리 코드(`HO=000600`)만 알아듣고 그 밖의 값은 오류 없이 무시하며, 존재하지 않는 항·호·목도 똑같이 무시한다. 2026-12-12 실측: HANG/HO = 4자리 번호 + 2자리 가지번호(`000600` = 제6호, `000202` = 제2호의2, HANG `000200` = 제2항), `HANG=②`는 `{}`, MOK은 한 글자를 한 번만 퍼센트 인코딩, HO 없는 MOK이나 항이 번호로 매겨진 조문에서 HANG 없는 HO/MOK는 무시된다.
- 신규: `hang`은 `2`, `"2"`, `"2항"`, `"제2항"`, `"②"`~`"㊿"`, `"000200"`, `ho`는 `6`, `"6호"`, `"제6호"`, `"2의2"`, `"제2호의2"`, `"000600"`/`"000202"`, `mok`은 `"가"`, `"가목"`, `"가."`, `"(가)"`를 받는다. 전각 숫자도 처리한다. 잘못된 값, `jo` 없는 `hang`/`ho`/`mok`, `ho` 없는 `mok`은 업스트림 호출 전에 힌트와 함께 `VALIDATION_ERROR`다.
- 신규: 가져온 뒤 각 단계(항 -> 호 -> 목)에서 요청한 단위 하나만 왔는지 확인한다(JSON·XML). 아니면 조용한 `ok` 대신 `ARTICLE_NOT_FOUND` + `unit {hang, ho, mok, missing_level, label}`와 "민법 제840조에는 제9호에 해당하는 단위가 없습니다" 같은 한국어·영어 메시지를 준다. 성공 응답은 그대로이고 HTML은 확인하지 않는다.
- 업스트림은 올바른 `HANG`/`HO`/`MOK`도 무시할 수 있다(항 ②~④ 아래 목, `eflawjosub`가 항 조건에 조문 머리만 돌려주는 경우). 이때 LexLink는 돌려받은(또는 한 번 다시 읽은) 조문에서 요청 단위를 직접 골라 그 단위만 `status: ok`, `unit_filtered_locally: true`, `notes`와 함께 준다. `ARTICLE_NOT_FOUND`는 조문에 그 단위가 실제로 없을 때만이다. 항이 하나뿐인(번호 없는) 조문이나 항이 없는 조문(민법 제750조 등)은 제1항으로 보므로 `hang=1`이 통한다. `"①항"`, `"제①항"`, `"나목."`도 받는다.
- `hang` 없이 `ho`만 줬는데 그 호가 여러 항에 있으면 "없음" 대신 `ARTICLE_UNIT_AMBIGUOUS`("제1호가 여러 항(②, ③)에 있습니다. hang을 지정하세요", `unit.candidate_hang_labels`)를 돌려준다. 목 라벨은 정확히 일치할 때만 고른다(`가`가 `가의2`를 고르지 않음).
- 수정: `mok`이 두 번 퍼센트 인코딩(`%25EB%2582%2598`)되어 업스트림이 무시했다. 한 번만 인코딩한다.
- docstring은 번호 그대로의 형식을 먼저 보이고, 6자리 코드도 계속 받는다.

#### MCP 2026-07-28 지원: `mcp` 2.3 (1단계)
- 의존성: `mcp==2.3.0` 정확히 고정(이전 `>=1.26.0,<1.27`). SDK가 `mcp-types`, `httpx2`, `opentelemetry-api`, `pyjwt[crypto]`를 함께 설치하고 `python-dotenv`, `pydantic-settings`, `httpx-sse`는 더 이상 설치되지 않습니다. LexLink 자체의 `httpx` 사용은 그대로입니다.
- `/mcp` 하나가 두 프로토콜 세대를 모두 받습니다(SDK가 `MCP-Protocol-Version`으로 분기). 2025-11-25 이하는 지금처럼 `initialize` + `Mcp-Session-Id`(LexAgent의 TS SDK 1.32.2는 영향 없음), 2026-07-28 클라이언트는 세션 없는 단일 POST(`server/discover`, `Mcp-Method`/`Mcp-Name` 헤더를 본문과 대조해 다르면 `400 -32020`, `GET`/`DELETE`는 `405`). stdio도 두 세대를 모두 받습니다.
- 목록 표면은 그대로입니다. 도구 이름·스키마·설명·annotations·`_meta["lexlink/policy"]`, 프롬프트·리소스·템플릿, `serverInfo`, instructions가 2025-11-25 전송에서 965c068과 같습니다(`tests/test_surface_snapshot.py`). `initialize.capabilities.experimental: {}`만 더 이상 보내지 않습니다. 2026-07-28 결과에는 프로토콜 봉투 필드(`resultType`, `ttlMs`/`cacheScope`, `_meta["io.modelcontextprotocol/serverInfo"]`)가 붙습니다. LexLink는 변경 알림을 보내지 않으므로 `subscriptions/listen`을 제공하지 않고, 두 세대 모두 capabilities가 `listChanged: false`입니다.
- 1.26용 SDK 몽키패치 4개를 `ServerMiddleware` 하나(`_helpers.LexLinkRequestMiddleware`)로 바꿨습니다. 두 세대와 stdio에서 모두 동작합니다: `tools/call`/`resources/read`/`prompts/get`의 요청별 `X-LexLink-OC`, `result._meta["lexlink/upstream_calls"]`, 결과와 JSON-RPC 오류 안의 호출자 OC 마스킹. 동기 도구는 SDK가 직접 워커 스레드에서 실행합니다. SDK 로그(2.x는 실패한 도구의 `str(exc)`를 기록)에는 OC 마스킹 필터를 붙였습니다.
- 요청 로그: 업스트림 호출 수를 세션 id + JSON-RPC id가 아니라 HTTP 요청 단위로 넘기므로 세션 없는 요청도 셉니다. `client_name`/`client_version`은 `params._meta["io.modelcontextprotocol/clientInfo"]`에서도 읽고, `protocol_version` 필드(헤더 값)를 추가했으며, `server/discover`와 `subscriptions/listen`을 알려진 메서드로 기록합니다.
- 세션: 2026-07-28 요청은 세션 바인딩을 거치지 않습니다(슬롯 예약 없음, `503 too_many_sessions` 없음, 세션 404 없음, 붙어 온 `Mcp-Session-Id`는 무시). SSE는 우회하지 않습니다. SDK 자체의 유휴 타이머와 세션 상한은 껐으므로 `LEXLINK_SESSION_IDLE_TTL_SEC`와 `LEXLINK_MAX_SESSIONS`만 적용됩니다. `session_not_found` 404 본문 교체는 바이트가 아니라 내용으로 판별합니다(2.x SDK는 `"id": null`).
- 새 `LEXLINK_MAX_REQUEST_BODY_BYTES`(기본 8 MiB, mcp-gateway 상한과 같음): mcp 2.x는 더 큰 본문에 413을 돌려줍니다(1.26은 제한 없음).
- `lexlink://law/{name}`: SDK가 템플릿 값을 한 번 퍼센트 디코딩하므로 LexLink는 다시 디코딩하지 않고, 찾지 못함 응답에 `decoded_from`이 더 이상 없습니다.
- 그 밖의 2025 세대 전송 차이(965c068과 같은 요청으로 측정): `lexlink://law/`(빈 이름)는 `invalid_name` 결과(이전 오류 코드 0 "Unknown resource"), 없는 리소스는 `data.uri`가 붙은 `-32602`(이전 코드 0), 없는 메서드는 `-32601 Method not found`(이전 `-32602`), 전송 단계 오류(파싱 오류, 잘못된 요청)는 `"id": null`이고 메시지 문구가 다름, `Accept`가 없거나 `Accept: */*`이면 이제 처리함(이전 406), 세션 요청에 initialize 핸드셰이크 버전이 아닌 `MCP-Protocol-Version`을 붙이면 2026-07-28 경로로 가서 HTTP 400 `-32602`(이전 400 `-32600` "Unsupported protocol version"). `resources/read`는 지금처럼 보낸 URI를 그대로 돌려줍니다. 도구 실행 전에 거절된 `tools/call`(예: params 없음)은 지금처럼 `upstream_calls`를 기록하지 않습니다.
- 보강: 2026-07-28 요청에 붙은 `Mcp-Session-Id` 헤더는 SDK에 넘기기 전에 지웁니다. SDK 기본 OpenTelemetry 미들웨어를 뺐습니다(LexLink는 트레이스를 내보내지 않음). HTTP 모드에서 호출자가 보낸 리소스 URI와 도구 오류 문구를 INFO로 남기는 2.x 로거(`mcp.server.mcpserver.server`, `mcp.server.mcpserver.resolve`)는 WARNING으로 올렸고, `lexlink://law/{name}` 대체 경로 로그에는 이름을 남기지 않습니다.
- 공유 응답 캐시(이번 이전 전부터 있던 사용자 간 노출 수정): 호출자 자신의 `X-LexLink-OC`가 그대로 들어 있는 성공 응답(예: 자유 문장 속 반향. 구조적 `OC=` 마스킹이 잡지 못함)은 그 호출자에게만 마스킹해 돌려주고 공유 캐시에 저장하지 않으므로 다른 호출자에게 나갈 수 없습니다. 이런 호출은 캐시되지 않습니다.
- 학습되는 법령명(이전부터 있던 사용자 간 노출): 서버 OC나 호출자 자신의 OC가 그대로 들어 있는 검색 결과 행은 프로세스 공용 법령명 캐시(`lexlink://laws/frequently-used`, `lexlink://law/{name}`)와 resolver 약칭 맵에 학습하지 않습니다.
- 요청 로그: `X-LexLink-OC` 헤더가 있었지만 거절된 경우 `oc_source`가 `"invalid"`(이전 `"server"`)입니다.

#### 운영 로그 후속 (이슈 #58)
- 잘못된 6자리 `jo`(`law_service`, `eflaw_service`, `law_josub`, `eflaw_josub`): 해석한 조문이 없고 같은 법령에 보수적 대안 해석이 존재하면(예: `005680` = 제56조의80 -> 제568조 = `056800`/`"568"`) `ARTICLE_NOT_FOUND` 오류에 "제568조를 와 `suggested_jo`가 붙습니다. 호출자가 6자리 숫자 문자열을 그대로 넘긴 경우의 이 오류 경로에서만 업스트림 호출이 1회 늘며, 조회 자체는 바뀌지 않습니다.
- 요청 로그: `tools/call` 행에 값이 아닌 결과 요약을 추가합니다(있을 때만): `result_total`, `result_rows`, `warning_codes`, `note_codes`, `search_scope`, `search_defaulted`, `query_routed_to_nb`, 유효한 `X-Request-Id` 헤더의 `gateway_request_id`. 검색어·인자 값·OC·토큰은 기록하지 않습니다.
- 알 수 없거나 만료된 MCP 세션의 HTTP 404는 상태 코드는 그대로 두고, JSON-RPC 오류 본문에 `error.data.error_code: "session_not_found"`와 재초기화(`Mcp-Session-Id` 없이 새 `initialize` 후 요청 재전송) 안내(영어+한국어)를 담습니다.

#### detc/expc/decc_search 기본 검색범위를 본문 전문검색으로 변경 (+ detc 사건번호 라우팅)
- **기본값 변경:** `detc_search`, `expc_search`, `decc_search`는 키워드 `query`일 때 결정명·안건명(`search=1`) 대신 본문(`search=2`)을 검색합니다(`prec_search`와 같은 규칙). 실험 020(870회 검색)의 쟁점어 hit@20: detc 0.00 -> 0.82, expc 0.22 -> 0.79, decc 0.01 -> 0.42. 조문·법령 질의도 나빠지지 않았습니다(detc 0.33 -> 0.50, expc 0.61 -> 0.75, decc 0.00 -> 0.09). `search`는 `Optional[int] = None`이며 이전 동작은 `search=1`로 지정합니다. `query="*"`는 검색범위를 보내지 않습니다. 응답에 `search_applied {search, scope, defaulted}`가 붙습니다.
- 순위: 사건명/안건명 재정렬은 `search=1`이고 `sort`가 없을 때만 합니다. 본문 검색은 업스트림 순서(이 세 도구는 날짜순이 아닌 관련도 순)를 유지합니다.
- `detc_search`: `query`가 헌재 사건번호 하나뿐이면(`2013헌바1`, `2022 헌마 1312`) `nb`가 없고 `search`가 생략·1일 때 `query="*"`와 `nb`로 바꿔 조회합니다. 응답에 `query_routed_to_nb: true`, `routed_nb`, `notes`가 붙고 0건이면 `hints`가 붙습니다. 따옴표 구문, 섞인 문장, 명시적 `search=2`는 라우팅하지 않습니다. `expc_search`/`decc_search`는 사건번호 변수가 없어 라우팅하지 않습니다.
- 내부 호출(`law_constitutional_check`, `legal_resolver`, `chain_dispute_prep`, `check_precedent_odds`)은 항상 자기 `search`를 명시하므로 변하지 않습니다.

#### 실험 014에서 나온 `prec_status` 누락 보완 (찾는 변경 판결 증가, 호출 수 동일)
- 사건번호: `4290민재항고58`처럼 종류 목록에 없는 사건 종류도 해석합니다(실제 종류를 목록에 추가; 목록에 없는 종류는 입력한 대상 사건번호에만 붙여 쓴 형태로 허용하고 본문 스캔에는 쓰지 않아 `제92조의6` 같은 조문 번호가 사건번호가 되지 않음). 전에는 `VALIDATION_ERROR`였고 이제 색인에 없으면 `case_not_found`입니다. 두 글자 이상 종류와 번호 사이의 공백 한 칸(`4294민상 1350`)과 판결·결정에 붙여 쓴 번호(`93누21255판결은`)도 그 사건으로 읽습니다.
- 참조판례 표지: `(변경)`/`(폐기)` 외에 `[폐기]`, `(일부폐기)`(신뢰도 `medium`, `partial: true`), `(공1993하, 3120, 변경)`(정보 목록 끝의 표지), `: 본결정으로 변경`, 제목 목록 형식(`【변경된 판례】`, `변경된 판결`, `[본판결에 의하여 변경된 판결]`: 제목은 괄호 또는 한 줄 단독이어야 하고 항목이 바로 이어져야 하며 `/`, `[n]` 묶음 표시, 다른 제목에서 목록이 끝남, 표지 문구 `(변경된 판례 목록)`). 제목 앞에 적힌 항목은 표지가 없는 것으로 봅니다. 근거 항목에 `marker_text`, `partial`이 붙습니다.
- 문장: 사건번호를 나열한 뒤 맺음절이 오는 선언(`… 판결 등을 비롯한 같은 취지의 판결들은 이 판결의 견해에 배치되는 범위 내에서 이를 모두 변경하기로 한다`, `… 판결과 그 밖에 이 판결의 견해와 다른 대법원 판결들은 … 이를 변경하기로 한다`)은 나열된 모든 사건에 연결합니다. `(… 81다카545 판결 각 참조), 이러한 견해는 폐기한다`(같은 문장, 괄호 바로 뒤)는 `explicit_sentence`(`pattern: cited_in_parenthesis_then_view_changed`, 신뢰도 `medium`)입니다. 문장을 끝내는 앞 괄호의 인용은 뒤 괄호의 선언과 연결하지 않습니다.
- 실제 호출 측정: 누락 5건(71누196, 81다카545, 95도1035, 4294민상1350, 93누21255)이 각 3회 호출로 `overruled_found`(모두 `explicit_sentence`, `medium`)가 되었고, #182의 3건과 기존 대조군은 그대로입니다. 한계는 그대로입니다: 사건을 지목하지 않는 선언("… 판결 등은 … 변경한다")은 번호로 인용되지 않은 사건과 연결할 수 없습니다. 쟁점별 검색은 추가하지 않았습니다(후보마다 호출이 늘고 정밀도를 보장할 수 없음).

#### prec_search 기본값, 사건번호 라우팅, case_type, 중복 묶음, 날짜 경고
- **기본 동작 변경:** `prec_search`는 키워드 `query`를 이제 판결 본문(`search=2`)에서 찾는다(종전 사건명 `search=1`에서는 쟁점어가 0건: 가사 쟁점어 93개 중 91개, exp 012). `search=1`/`3`을 명시하면 그대로 동작한다. `search_applied`에 범위와 `defaulted`가 나온다. 본문·참조판례 검색은 업스트림 순서를 유지한다(사건명 재정렬은 `search=1`만). `query="*"`는 범위를 보내지 않는다. 내부 호출자(chain 도구, `check_precedent_odds`, `legal_resolver`, `prec_status`)는 이 도구 함수를 거치지 않고 명시한 `search`를 그대로 쓴다.
- `query`가 사건번호 하나(`63다131`, `2013다61381`, `4294민상1350`)이면 `nb`가 없고 `search`가 생략·1일 때 `nb`로 라우팅한다(`query_routed_to_nb: true`, `routed_nb`, 안내). 혼합 문장, 따옴표 인용, 결합 번호, 명시 `search=2/3`는 라우팅하지 않는다.
- 새 `case_type`(민사/형사/가사/특허/일반행정/세무 또는 6자리 사건종류코드): 업스트림에 해당 변수가 없어 100행 한 쪽을 받아 거르는 후처리다(`display` 무시, `totalCnt`는 거르기 전 값, `case_type_filter`에 `rows_before_filter`/`rows_after_filter`/`upstream_total`). JSON만.
- 사건번호·선고일자·법원명이 같고 판례일련번호가 다른 행(출처가 달라 내용이 다를 수 있음)은 `ranked_data`에서 묶는다(`same_case_ids`, `duplicate_groups`, `rows_before_grouping`). `raw_content`는 그대로.
- 선고일자가 불가능하면 검색 행에 `date_warning`, `prec_service`에 `warnings`(`date_before_case_year`, `date_before_lower_court`)를 단다. 날짜는 바꾸지 않는다.
- 서버 안내와 도구 설명이 더는 `sections="summary"`를 판례를 읽는 방법으로 권하지 않는다(본문이 없다). 크기 기본값을 쓰려면 `sections`를 생략한다.

#### 긴 본문의 크기 인식 응답 (기본 동작 변경)
- `prec_service`, `detc_service`, `expc_service`, `decc_service`, `law_service`, `eflaw_service`에 `sections="brief"`와 쪽 나누기 `offset`(0 이상 정수), `max_chars`(1000~24000, 쪽 나누기 기본 20000)를 추가했다. `law_service`/`eflaw_service`에는 `sections`(`"brief"`|`"full"`, `"summary"`는 `VALIDATION_ERROR`)도 생겼다. 길이 단위는 바이트가 아니라 글자(유니코드 코드포인트)다.
- **기본값 변경:** `sections`를 생략하면 본문(판례: 판례내용/전문/이유; 법령: `jo` 없이 호출했을 때 전 조문단위의 조문 글자 수)이 **20,000자 이하**면 종전과 똑같이 전문을, **초과**하면 축약본(brief)을 돌려주고 `truncated`, `truncated_fields`, `truncated_note`, `truncated_detail`, 크기 필드를 붙인다. `sections="full"`(쪽 나누기 없음)은 종전과 똑같이 전부 돌려준다(인용 검증이 이에 의존). 임계값은 `sizing.AUTO_BRIEF_THRESHOLD = 20000`이며 20,000자를 넘을 때만 brief다.
- 판례 brief: 본문 외 필드 전부, 주문 블록, 그 뒤 본문 앞 6,000자, `[…중략 N자…]`, 다수의견 끝 3,000자(종결 문장 "이 판결에는 … 관여 법관의 의견이 일치…" 앞까지). 다수의견이 9,000자 이하면 통째로 넣는다. 반대·별개·보충의견은 생략하고 `full_opinions`에 개수를 적는다. 종결 문장이 없으면 뒤 조각을 빼고 배너에 밝힌다.
- 쪽 나누기(`sections="full"` 또는 생략 + `offset`/`max_chars`): 본문 한 쪽을 문단 경계에서 끊어 `[판례내용 a~b자 / 전체 N자 · 구간]` 줄과 함께 돌려주고 마지막 쪽까지 `next_offset`을 준다. 법령은 조문단위 단위로 나눈다. 법령 brief(`jo` 없음): 기본정보 + `lexlink_toc`(조문단위당 원문 표기 문자열, 직렬화 길이로 쪽 나눔)(+ `toc_total`, `notice`); 같은 안내가 raw_content의 `lexlink_notice`(기본정보 바로 뒤)에도 들어간다. `jo`와 함께 brief면 조문은 그대로 두고 목차를 붙인다(업스트림 1회 추가).
- 최상위 크기 필드 `full_chars`, `full_body_chars`, `full_opinions`(없음 / 객체 / `null`)를 summary·brief·자동 brief·쪽 나누기 결과에 붙인다. `sections="summary"`도 캐시를 쓴다. `SLIM_RESPONSE`는 그 뒤에 적용되며 앞선 `truncated_*`를 유지한다.
- 내부 호출(chain·복합 도구, `prec_status`, 인용, as-of, 헌재 확인)은 `sections="full"`을 명시한다. 다른 도구의 출력은 그대로다.

#### 요청별 OC (HTTP 모드, 선택)
- `LEXLINK_ACCEPT_OC_HEADER=true`(기본 꺼짐): 유효한 `X-LexLink-OC`(`^[A-Za-z0-9._-]{1,64}$`) 헤더가 있는 `tools/call`은 그 호출의 모든 law.go.kr 요청(복합·chain 도구, 인용 검증 포함)에 그 OC를 쓰고, 없으면 서버 `OC`를 씁니다. 형식 오류는 `VALIDATION_ERROR`(값은 되돌려 주지 않음). 도구 인자 `oc`는 HTTP 모드에서 계속 무시되고 stdio는 그대로입니다. 값은 호출별 래퍼가 설정하는 contextvar로 전달됩니다(`oc_context.py`).
- 요청별 OC는 서버 OC와 같은 곳에서 마스킹됩니다(`redact_oc`가 서버 OC와 현재 요청 OC를 함께 마스킹: 요청 로그(`LOG_ARGUMENTS`/`LOG_BODIES` 포함), 오류·힌트, `OC=` 링크, 예외 문자열). `tools/call` 로그에 `oc_source`(`"header"`/`"server"`, 값은 기록하지 않음)가 추가됩니다. 캐시 키에 OC는 없고 오류는 캐시하지 않으며 성공 응답은 공개 데이터이므로 호출자 사이에 공유합니다. 사용자 OC는 그 사용자가 서버 IP를 open.law.go.kr에 등록한 경우에만 동작합니다.
- "사용자 정보 검증에 실패"는 새 오류 코드 `OC_AUTH_FAILED`(이전 `UPSTREAM_ERROR`)로 돌려주며 `oc_source`가 붙고, 헤더 OC일 때는 호출자 본인 OC에 서버 공인 IP 등록이 필요하다는 힌트를 줍니다.

#### HTTP 요청 로그
- 각 항목에 `user_agent`, `client_name` / `client_version`(세션 `initialize`의 `clientInfo`를 `mcp-session-id`별 제한된 LRU에 기억, DELETE 시 삭제; 길이 제한, 제어문자 제거), `tools/call`의 `upstream_calls`(그 호출이 law.go.kr로 보낸 요청 수, 캐시 적중이면 0)를 추가. 도구 호출 래퍼가 설정한 contextvar로 `client.py` / `citation.py`에서 세고, (세션 id, JSON-RPC id)로 로거에 넘김.
- `LEXLINK_LOG_ARGUMENTS=true`는 결과 본문 없이 인자 값만 기록(OC와 oc/token/authorization 키 제거). `LEXLINK_LOG_BODIES=true`는 기존대로 둘 다 기록. 기록되는 문자열에서 환경변수 `OC` 값 자체도 마스킹.
- 모든 `tools/call` 결과(오류 포함, HTTP·stdio 공통)에 같은 값이 `result._meta["lexlink/upstream_calls"]`로 실려, MCP 트래픽만 보는 게이트웨이가 읽을 수 있음. lowlevel `CallToolRequest` 핸들러를 감싸서 구현했고 `content`, `structuredContent`, `tools/list`는 그대로.

#### 상태 표기와 오류 분류
- `eflaw_search` `nw`는 1=연혁, 2=시행예정, 3=현행(실측). 문서와 오류 문구가 2=현행, 3=시행예정으로 적혀 있어 `nw="2"`가 시행예정 행을 현행으로 오인하게 했음. `admrul_search` / `ordin_search`의 `nw` 1=현행, 2=연혁은 재측정해 그대로(3은 1과 동일 동작).
- `article_amendment_diff`: 없는 MST(업스트림 `NOT_FOUND`)는 `NOT_FOUND` 오류. "조문 신설/삭제"는 두 버전이 모두 존재하고 조문이 실제로 한쪽에 없을 때만 보고. `chain_amendment_track`은 비교 실패를 `article_diff.error`와 함께 `warnings`에도 보고.
- `*_service`(`prec`, `detc`, `expc`, `decc`, `trty`, `cgm_expc`, `special_decc`): ok 응답이어도 본문 필드가 모두 비어 있으면(예: `detc_service` id 150756, 150770) `warning: "empty_body"`, `empty_fields`, `message`, `hints`를 반환.
- 업스트림은 잘못된 `ef_yd`, 없는 id, 잘못된 `type`에도 "미신청" 페이지를 반환. 잘못된 `type`은 모든 도구에서 호출 전에 `VALIDATION_ERROR`. lawService 호출에서 이 페이지가 오면 같은 target의 목록 조회를 한 번 확인: 목록도 미신청이면 `API_NOT_SUBSCRIBED`, 목록이 정상이면 `UPSTREAM_HTML_ERROR` + `may_be_not_subscribed: true`(원인 불명: 인자 거부 또는 본문 API만 미신청; 대안 안내 유지; 오류 경로에서만 요청 1회 추가), 응답이 없으면 '확인하지 못함' 힌트가 붙은 `API_NOT_SUBSCRIBED`.
- 빈 문자열·공백 `query` / `law_name` / `situation`은 업스트림 호출 전에 `VALIDATION_ERROR`(`chain_law_system`, `legal_resolver`, `check_precedent_odds` 외 11개; 기본값이 `*`인 목록 도구 16개는 명시적 빈 값을 거부).
- `lnkLsOrdJo_search`의 `jo`는 `20`, `"0020"`, `"제20조"`, `"20의2"`, `"002002"`를 받음(`"제11조"`는 `int()` 오류였음). `jo`의 가지번호는 `jobr`로 전달하고 충돌하면 오류.
- `article_citation`: 숫자가 아닌 `mst`는 `VALIDATION_ERROR`. 「신탁법」 제46조부터 제48조 같은 범위는 시작~끝 모든 조문을 나열(`range_text`, `range_note`; 범위 사이의 가지조문은 나열하지 않음). docstring 예시 수정(제35조의5; 제37조의2는 없음), Quick Reference에 "000300" = 제3조(제300조는 "030000") 명시.
- 숫자가 아닌 `id`/`mst`는 `VALIDATION_ERROR`(기존: 500계열 "not your fault" 힌트). `admrul_search`의 `date`는 정수/문자열을 받고 잘못된 값은 구조화된 `VALIDATION_ERROR`. HTTP 모드의 OC 누락 메시지가 더 이상 `oc` 인자 전달을 안내하지 않음(HTTP에서는 무시됨).
- 리뷰 후속: id는 30자리까지 허용(행정규칙일련번호는 13자리); `cgm_expc_service` / `special_decc_service`의 "일치하는 고용노동부 법령해석이 없습니다"는 JSON·XML 모두 `NOT_FOUND`; `empty_body`는 본문 필드가 실제로 있을 때만, `type` 대소문자(`xml`) 무관, 캐시·`sections="full"`에서도 유지, `type=HTML`은 검사하지 않음; `article_amendment_diff`는 두 MST의 법령ID가 다르면 신설/삭제 판단 없이 오류(개명은 같은 ID라 영향 없음); 범위 인용은 명시 반복과 중복 제거, 범위에서 펼친 조문의 `ref_id`는 `null`; 숫자가 아닌 `jobr`는 `VALIDATION_ERROR`.
#### 동작하지 않던 필터, 크기 제어, id 충돌 (#45)
- `prec_search` / `detc_search` / `decc_search` / `special_decc_search`의 `date`는 업스트림이 무시했습니다(prec `date=20240111`: 175,598건, 필터 없음). 이제 가이드의 범위 파라미터 `D~D`(`prnc_yd` / `ed_yd` / `rsl_yd`, 측정 52 / 31 / 24 / 3건)로 보내고 `filters_applied`로 표시합니다. 명시한 범위와 `date`가 다르면 `VALIDATION_ERROR`입니다. `dpa_yd`는 동작하지만 처분일자 필드가 거의 비어 있어(decc 35,255건 중 7건, ttSpecialDecc 0건) `dpa_yd_sparse` 경고가 붙습니다.
- `nb`: 쉼표 목록은 번호가 모두 있어도 0건이라 `VALIDATION_ERROR`(번호마다 따로 호출)이고, 표시형 `대법원-2025-두-34754`(업스트림 0건)는 `2025두34754`로 변환합니다. `detc_search`의 `nb`는 문자열입니다(`2022헌마1312`, 기존 `int`로는 입력 불가). 업스트림은 `query`가 있으면(`*` 포함, 38,739건) `nb`를 무시하므로 `detc_search`는 `nb`가 있으면 `query`를 보내지 않고, 실제 질의어와 `nb`를 함께 쓰면 오류입니다. 숫자만 넣은 `nb`는 부분일치라 `nb_substring` 경고가 붙습니다.
- `expc_search`의 `inq`는 질의기관코드(숫자, 예 1290000=국방부, 132건)만 받습니다. 이름은 관련 없는 3,805건을 돌려주므로 `VALIDATION_ERROR`입니다.
- 랭킹 필드: `prec_search`는 `판례명`, `expc_search`는 `사건명`으로 재정렬해 행에 없는 키라 no-op이었습니다. 이제 `사건명` / `안건명`입니다. 명시한 `sort`는 관련도로 다시 정렬하지 않습니다.
- prec/detc/expc/decc/special_decc의 100 초과 `display`는 100으로 제한하고 `display_capped` 경고를 붙입니다(기존에는 그대로 전송, expc `display=500`은 474KB). 알 수 없는 `sort` / `search` / `gana` / `cls`(숫자 재결구분코드) / `sections` 값은 `VALIDATION_ERROR`입니다(업스트림은 무시하거나 부분 건수를 반환, 예 `cls=zz` 716건). `*_service`는 `id`와 함께 `lm`을 보내지 않고(제목이 정확하지 않으면 유효한 id도 "일치하는 … 없습니다", 중립 `notes` 항목 `lm_not_sent`), 빈 `id`는 `VALIDATION_ERROR`입니다(가이드상 `ID` 필수, lm만 보내면 0바이트 응답).
- `drlaw_search`에 `display`(최대 100)와 `page`를 추가했습니다(업스트림 지원, 전체 981행). `parse_drlaw_html`은 법령의 두 번째 이후 조문 행(rowspan 셀 없음)을 잘못 읽어 `법령명 "4"`가 나오던 문제를 고쳤습니다.
- `lsDelegated_service`에 `jo`를 추가했습니다(JSON 본문 클라이언트 측 필터, `selection`에 법령의 조문 수와 일치 수): 건축법 3.69MB -> 5KB(제2조) / 61KB(제11조). 1MB 초과 본문은 `large_response` 경고를 붙입니다. 정책 `size`를 large에서 normal로 바꿨습니다(조문별 중앙값 2.3KB, 140개 중 5개가 100KB 초과, 최대 제80조 283KB).
- `ordin_service`: 모든 ok 응답에 `resolved` 블록(자치법규명, 지자체기관명, 자치법규ID, 일련번호)을 붙입니다. 같은 숫자가 한 자치법규의 자치법규ID이자 다른 자치법규의 일련번호일 수 있기 때문입니다(`id=2116749`는 정읍시립도서관 ... 시행규칙, `mst=2116749`는 서울특별시 건축 조례). 새 옵트인 `verify_id`(기본 false)는 `mst=<id>`를 추가로 조회(요청 2회)해 `id_collision` / `id_is_serial_number`를 중립적으로 알립니다(둘 다 사실이며 본문은 id를 그대로 조회한 결과). type=HTML이면 `id_check_undetermined`입니다. 정책 `upstream_calls`는 1 유지(`verify_id` 시 2). 키는 `ordin_search`에서 가져오세요.
- `aiSearch`: docstring 기본값을 바로잡았고(display 7, 20 아님), `page` > 1은 `page_ignored` 경고를 붙이며(업스트림이 1페이지를 다시 반환), 구어 `뺑소니`가 `relevance_unverified`를 일으키지 않습니다(짧은 별칭 목록 `COLLOQUIAL_LEGAL_TERMS`). `ls_rlt_search`는 정확한 법령명만 일치함을 문서화하고 0건 응답에 힌트를 붙입니다.
- 동기 도구 함수는 이제 워커 스레드에서 실행되고(`install_threaded_tool_calls`, `tool.fn`은 동기 그대로) `ResponseCache`에 락이 있습니다. Streamable HTTP에서 `lsDelegated_service(id=001823)`(4.4-5.1초) 동안 `cache_stats` 핑 6개를 측정: 수정 전 1.56-4.07초 대기, 수정 후 0.00-0.02초.
- 동작 변경: 키워드 질의에서 `sort` 없는 `prec_search`/`expc_search`는 이제 제목 관련도로 재정렬됩니다(이전 랭킹 필드가 맞지 않아 업스트림 순서, prec는 선고일자 내림차순이었음). 유지하려면 `sort`를 지정하세요. `nb`는 업스트림에서 접두 일치입니다(`2010헌바1`은 109건, 첫 행 2010헌바125): 정확하지 않은 행은 `nb_prefix_match`로 알리고 정확한 행이 1건이면 `ranked_data`에 그 1건만 남깁니다. 공백으로 이은 여러 번호는 `VALIDATION_ERROR`입니다. `*_service`의 `lm` 안내는 경고가 아닌 중립 `notes` 항목 `lm_not_sent`입니다. `aiSearch` page>1은 모순되는 `no_more_results` 힌트를 제거합니다. OPERATIONS에 워커 40개 한계와 취소된 호출 설명을 추가했습니다.
- 테스트: `tests/test_filters_and_size.py`(50개), 픽스처 `tests/fixtures/drlaw_page_rowspan_trimmed.html`.
#### 복합 도구: 단어 일치 표시, 표본 명시, 용어 해설 제거 (이슈 #43, #31)
- `legal_resolver` / `chain_full_research`: 구어체 질의에서 `aiSearch`가 무관한 법령을 앞세웁니다(측정: 교통사고 합의금 과실비율 -> 법인세법 시행령 제61조가 1순위). `applicable_laws`의 각 항목에 `matched_query_terms`(질의 단어 중 법령명·조문제목·본문에 있는 것), `low_relevance`(질의의 핵심 단어가 하나도 없음), `upstream_rank`를 추가했습니다. 이 표시는 참고용 글자 일치 검사(`relevance_basis: "term_overlap"`)로 양방향 오류가 있을 수 있으며, 순서를 바꾸거나 결과를 빼거나 판례·인용 조회를 건너뛰는 데 쓰지 않습니다(인용은 항상 upstream 1순위 조문에 대해 실행). `low_relevance:` 경고가 그렇게 알리고, 모든 조문이 표시되면 결과에 `low_relevance: true`, 어느 조문에도 없는 질의 단어는 `query_terms_not_found`로 나옵니다.
- 단어 비교: 질의 단어 끝의 어미·조사를 자르고(이혼하고 -> 이혼, 외도를 -> 외도; `해서`, `싶어요`, `돌려줘요`만 있는 경우는 무시), 3자 이상은 끝 글자를 뗀 어간으로도(양육권 ~ 양육, 퇴직금 ~ 퇴직급여), 4자 이상은 앞뒤 절반이 모두 있으면(공정이용 ~ "공정한 이용"), 집주인/세입자/남편/아내는 법령 용어로도 일치로 봅니다. 흔한 단어(재산, 청구, 보증금, 손해배상, 합의금)는 질의에 다른 단어가 있으면 그것만으로는 일치로 치지 않습니다.
- `legal_resolver` 판례: 먼저 질의의 핵심 단어로 검색(`search_basis: "situation_terms"`, 안 나오면 가장 긴 단어로 한 번 더, 3자 단어는 끝 글자를 뗌), 3건 미만이면 법령명으로 검색(`search_basis: "law_name"`). 각 판례의 사건명에 `matched_query_terms`가 붙고, 법령명으로만 찾아 겹치는 단어가 없으면 `relevance_unverified: true`와 경고가 나옵니다. 중복 id와 사건번호는 건너뜁니다(근로기준법 퇴직금에서 2024노3424가 두 번 나옴).
- `chain_full_research`는 `related_precedents`(전에는 집주인 보증금 사례의 판례가 0건), `precedent_analysis.sample`/`statistics_note`/`uncounted_cases`, 표시를 전달하며 `api_calls_made`가 모든 요청을 셉니다.
- `check_precedent_odds`: 질의의 핵심 단어가 사건명·판시사항·판결요지에 있는 판례만 `outcome_summary`/`key_factors`에 집계합니다(본문은 쓰지 않음: 본문 검색 결과는 구조상 모든 건에 단어가 있음). 나머지는 결과 없이 `uncounted_cases`에 두고 `representative_cases`에는 집계한 판례만 넣습니다. 사건명에 핵심 단어가 있는 판례를 먼저 조회하고, 본문 조회는 집계가 top_n건이 되거나 top_n+4회 시도하면 멈춥니다. 비교할 단어가 없는 질의(ㅋㅋㅋㅋㅋ)나 관련 판례가 없는 질의는 통계를 비우고 `low_relevance:` 경고, 집계 3건 미만은 `small_sample`, 모두 '불명'이면 `outcome_unclear:` 경고. `type="HTML"`은 본문을 JSON으로 조회합니다(전에는 모든 건이 불명). `sample`/`statistics_note`는 집계가 표본에 대한 것일 뿐 승소 확률이 아님을 밝히며 퍼센트는 없습니다. 실제 질의 측정: 이혼 위자료 5건, 재산분할 기여도 5건, 유책배우자 이혼청구 5건(+미집계 1), 양육권자 변경 3건(+2), 상간녀 위자료는 찾은 1건 중 집계 0건.
- #31 `check_precedent_odds(type="XML")`에서 `holding`/`summary`/`key_factors`가 비던 문제: `strip_html`이 `<![CDATA[...]]>`를 본문과 함께 지웠습니다. 이제 CDATA를 먼저 벗기고 실제 태그만 지우므로 `a < b ... c > d` 같은 글도 남습니다.
- `simplify_article`: 설명·서버 지침·출력이 본문을 쉬운 말로 바꾸지 않으며(`text_simplified: false`, `simplified_text`는 `original_text`와 같음) 용어 해설이 없다고 밝힙니다: `term_glossary`는 항상 비어 있고(`glossary_status: "withheld"`) 용어 조회를 하지 않습니다(요청 4~22회 -> 2회). 법령용어DB가 법적 의미가 다른 쌍(배우자 -> 반려자, 피한정후견인 -> 한정치산자, 재산관리인 -> 관재인, 위법행위 -> 불법행위, 사용자 -> 경영자, 채무자 -> 부채자)을 동의어로 표시하고 관계 표시로는 정상 쌍과 가려낼 수 없어 안전한 규칙이 없습니다. `extract_legal_terms`는 단어 경계 기준입니다(지방자, 특별자, 지방자치단체인이 나오지 않음).
- `chain_dispute_prep`는 검색 메타데이터만 돌려주며(판시사항·본문 없음) 설명과 `content_note`에 그렇게 적었습니다. 같은 판결(같은 사건번호·법원·일자, 여러 id; 측정: 개인정보 유출 과징금의 2024구합70753이 두 번)은 한 번만 나옵니다(`search_modes[...].duplicates_removed`). `title_matches_query`는 같은 핵심 단어 규칙을 쓰고, 일치하지 않는 행은 `low_relevance:` 경고로 셉니다.
- `SLIM_RESPONSE`의 `chain_law_system`: 20KB 가드가 항목을 22건으로 줄였는데 안내는 80건이라고 했습니다(건축법). `delegation_tree.note`, `truncated_notes`, `truncated_fields`, `truncated_note`가 실제 표시한 건수("337건 중 22건만 표시")를 말하고 `lsDelegated_service`를 안내합니다.
- 프롬프트 `get-law-article`, `get-article-with-citations`의 `article_number`가 int 또는 str로 저장소의 jo 형식(`"35의5"`, `"제35조의5"`, `"35-5"`, `"003505"`)을 받고 `article`과 `article_branch`를 안내합니다. `analyze-law-citations`도 같은 형식을 받습니다. bool과 가지번호 0(`"35의0"`)은 거부합니다.
- 정책 메타데이터 `upstream_calls`: check_precedent_odds 7 -> 11(측정 3~11), legal_resolver 8 -> 10(측정 5~9), chain_full_research 16 -> 20(측정 13~14), simplify_article 6 -> 3(측정 2).
- 테스트: `tests/test_composite_tools.py`(실제 질의 형태: 아이 양육권, 남편이 외도를 해서 이혼하고 싶어요, 집주인 보증금, 교통사고 합의금 과실비율, 이혼 위자료). 기존 테스트 3개를 새 출력에 맞게 고쳤습니다.
#### 판례 변경 확인, 헌재 단서, 부칙 상대일
- 새 도구 `prec_status`(총 68개, #35): 이후의 대법원 전원합의체 판결이 이 판례를 변경했는지 확인합니다. 업스트림에 인용 API가 없어, 사건번호를 따옴표 구문으로 본문 검색(`prec_search query='"94므1713"' search=2`, 최신순)해 이후의 전원합의체 판결만 남기고 각각을 읽어(`prec_service`, 최대 `max_scan` 기본 5, 최대 10) 출처 판결과 원문 그대로의 인용을 근거로 돌려줍니다: 변경하는 판결의 `참조판례`에서 해당 사건 뒤의 `(변경)`/`(폐기)` 표지(`explicit_marker`) 또는 사건번호를 지목하며 변경/폐기하는 문장(`explicit_sentence`). 방향이 중요합니다(옛 판결은 자신을 변경한 판결을 거의 인용하지 않음). 사건번호 없이 "견해에 배치되는 범위 내에서 변경한다"만 있으면 `leads`(`possible_overruling_needs_review`)일 뿐입니다. 상태: `overruled_found`, `possible_overruling_needs_review`, `no_overruling_found_in_searched_set`("변경되지 않음"이라고 하지 않으며 `searched_scope`에 행 수, 읽은/못 읽은 후보를 표시). 업스트림 호출: 대상 확인 1 + 인용 목록 1~3 + `max_scan`. 실제 호출로 측정: 알려진 변경 32건(180건의 전원합의체 판결 참조판례 `(변경)` 표지에서 추출 + 94므1713 -> 2013므2250, 88다카16867 -> 2018다248909)과 대조 20건(표지 없이 전원합의체에 인용만 된 판례): 31/32가 올바른 출처 판결과 함께 `overruled_found`, 1/32(88다카16867: 변경한 판결이 표지를 달지 않음)는 단서로만 나옴, 대조 20건 중 잘못된 `overruled_found` 0건(최종 수치는 아래 리뷰 수정 항목). 한계: 31건의 정답이 도구가 읽는 것과 같은 표지 필드에서 나왔으므로 표지 해석의 정확도가 아니라 후속 판결을 찾아내는 능력을 잰 것이고, 52회 실행 중 3회는 업스트림 타임아웃으로 오류로 보고되었습니다.
- 새 도구 `law_constitutional_check`(#37): 한 조문에 대한 헌재 위헌/헌법불합치 단서. `law_as_of`는 바꾸지 않습니다(`in_force` 불변, 주의 문구가 이 도구를 안내). 사건명에 법령명과 조문이 있는 결정을 찾고(`detc_search search=2`, 100건 1쪽) `detc_service` 본문을 최대 `max_scan` 기본 6(최대 10)건 읽어 주문을 분류합니다(위헌, 헌법불합치, 한정위헌, 합헌, 각하, 기각; 여러 조항의 주문은 문장 단위로 연결). 확인: 형법 제241조(2009헌바17 위헌 2015-02-26 발견, 2007헌가17 합헌), 민법 제847조(95헌가14 헌법불합치 1997-03-27, 2012헌바357 합헌 2015), 민법 제809조(95헌가6 헌법불합치 1997-07-16, 2018헌바115 주문의 제809조 합헌과 제815조 헌법불합치를 구분), 민법 제844조(2013헌마623 헌법불합치). 한계: 사건명에 조문이 없는 결정은 놓치고, 효력 시점(소급효, 잠정적용 시한)과 이후 개정은 계산하지 않습니다.
- `law_as_of`: 부칙 상대일("공포 후 6개월이 경과한 날부터 시행")을 부칙의 공포일자로 계산해 `partial_effect.article_scan.matches[].later_dates` / `computed_from_announcement`로 보고합니다(민법 제157조·제160조: 공포 다음 날부터 기산, 기간이 지난 다음 날이 경과한 날; 공포 2021-04-20 + 6개월 = 2021-10-21). 확인한 개정 16건(스토킹범죄의 처벌 등에 관한 법률 3, 가정폭력범죄의 처벌 등에 관한 특례법 13) 모두 계산값이 `시행일자`와 같았습니다. 계산할 수 없는 날짜(대통령령으로 정하는 날, 시행일 기준 상대일, 공포 후 N개월 이내, 공포일 없음)는 그 조문에 대해 `in_force: null`, reason `ARTICLE_STAGED_DATE_UNRESOLVED`입니다. 테스트는 2023-07-11 스토킹범죄의 처벌 등에 관한 법률 개정의 실제 부칙을 씁니다.
- 2013므3963·3970(2015-06-24) 조사(#36): 검색 버그가 아닙니다. 업스트림 판례 DB에 없는 판결입니다. `nb` 변형(단독, 결합, 쉼표, 공백, ㆍ), `nb=2013므`(11건, 해당 없음), 선고일 필터(2015-06-24 57건에 므 사건 없음), `lawSearch.do` 직접 호출이 모두 0건입니다. API_REFERENCE "알려진 한계"에 `nb`의 실제 동작(접두 일치, 결합사건은 첫 번호로만 색인)과 함께 기록했습니다.
- 위 세 도구의 리뷰 수정(PR #47). `prec_status`: `94므1713`, `1994므1713`, `대법원 1995. 5. 23. 선고 94므1713 판결` 모두 조회됩니다(색인은 2000년 이전 번호를 두 자리 연도로 적으므로 두 표기를 모두 시도). 새 상태 `case_not_found`(색인에 없는 번호: 결합사건의 뒤 번호 `94므1720`, `2099다99999`, `2013므3963` — 아무것도 말할 수 없음)와 `incomplete_search`(인용 목록이 잘림, `max_scan`을 넘은 후보, 본문 미제공 또는 200이지만 해석 불가한 본문; 후보 사건번호를 표시)를 추가해 `no_overruling_found_in_searched_set`은 모두 읽은 경우만 뜻합니다. statement는 증거 항목이 아니라 판결 수를 세고, `id=abc`는 `VALIDATION_ERROR`입니다. 반대의견·별개의견·보충의견 구간의 문장은 증거가 아니고, 한 문장에 두 사건이 있으면 변경 서술을 맞는 사건에만 연결합니다. `변경함이 상당하다`·`변경하는 것이 타당하다`·`폐기된다`는 180건 전원합의체에서 0회라 정밀도를 측정할 수 없어 단서로만 냅니다(명시적 표현은 같은 사건의 표지가 있는 경우가 137문장 중 135). 다수의견의 "더 이상 유지하기 어렵다"는 단서입니다(2018다248909가 88다카16867을 다루는 방식이며 80므60 -> 2015므8351도 이렇게 찾음). 재측정: 31/32가 올바른 출처와 함께 `overruled_found`, 88다카16867은 단서, 대조 20건에서 잘못된 `overruled_found` 0건(4건은 색인에 없어 `case_not_found`, 1건은 실제 변경(80므60)이라 단서로 보고).
- `law_constitutional_check`: 법령명을 `law_search`로 공식 명칭으로 확인합니다(`가족관계등록법` 같은 약칭 가능, 확인 못 하면 `VALIDATION_ERROR`, `민법`과 `민법 시행령` 구분). 후보는 사건명만이 아니라 따옴표 구문 본문 검색(`"형법 제270조"`)에서도 모으고, 다른 조문 이름의 사건이라도 주문이나 심판대상조문에 이 조문이 있으면 포함합니다. 주문은 조문별로 나누고(`제1조는 합헌이나 제2조는 위헌`), 조문에 연결하지 못한 위헌·헌법불합치 주문은 `needs_review`이며, 목록이 잘리거나 후보를 못 읽으면 `incomplete_search`입니다. 결과마다 "현행 조문은 결정 이후 개정되었을 수 있음"을 적습니다. 8개 조문 모두에서 찾았습니다(형법 제270조 2017헌바127, 민법 제1118조 2020헌가4, 민법 제815조 2018헌바115, 가족관계등록법 제14조 2015헌마924 + 형법 제241조, 민법 제847조·제809조·제844조); 사건명만 쓰던 이전 방식은 앞의 4개를 모두 놓쳤습니다. 기본 `max_scan` 8(최대 12), 정책 통상 10회·최대 14회.
- `law_as_of`: 계산할 수 없는 부칙 날짜는 선택된 버전 자신의 개정 부칙에서 나온 경우에만 `in_force`를 null로 만듭니다. 이전 개정의 `대법원규칙으로 정하는 날`은 그 뒤 개정이 이미 시행되었으므로 주의 문구(`partial_effect.earlier_amendment_unresolved_dates`)로만 남깁니다(가족관계의 등록 등에 관한 법률 제14조·제15조의 2016 부칙이 2018-01-01과 2026-01-01에서 null로 만들던 문제; 7개 법령 13개 질의에서 이 경로의 null 0건). `공포 후 1년 6개월이 경과한 날`, `…경과한 날이 속하는 달의 1일`, `…의 다음 날`은 계산하고, 그 밖의 이어지는 말, `공포 6개월 후`, `공포한 날부터 N개월이 경과한 날`(하루 차이 여부 미확인), `공포 후 N개월 이내`는 unresolved로 둡니다. `각 호` 아래에서 조문을 지목하는 항목 줄도 평가합니다.

#### 통합 리뷰 수정
- 단어 일치(`legal_resolver`, `chain_full_research`, `check_precedent_odds`, `chain_dispute_prep`): 질의 단어는 본문 단어의 시작에서만 일치하고 단어 중간은 일치로 치지 않습니다(측정: `legal_resolver("남편 외도")`가 국외도피 안의 외도로 재산국외도피 사건을 나열). 양육권~양육, 이혼하고~이혼, 퇴직금~퇴직급여는 그대로 일치합니다. 질의 단어 하나만 공유하는 형사 사건(사건번호 도/노/고합 등)은 `relevance_unverified`(`unverified_reason: criminal_case_single_term`; 2012도14788은 남편만 일치). 인용 단계가 `low_relevance`로 표시된 1순위 조문에서 실행되면 그 조문을 밝히는 `citations_low_relevance:` 경고가 붙습니다.
- `check_precedent_odds`: 핵심 단어가 둘 이상이면 사건명 또는 판시사항에 3글자 이상 단어가 있어야 집계합니다(판결요지만으로는 안 됨). `아이 양육권`이 부당해고구제재심판정취소, 미성년자입양허가, 친생자관계부존재확인을 더 이상 집계하지 않습니다. 사건명에 질의 단어가 있는 판례를 앞으로 재정렬하며(`sample.selection`에 명시), `statistics_note`는 관련성 검사가 거칠다고 밝힙니다. 실측 재확인: 이혼 위자료 5건 집계, 재산분할 기여도 5, 유책배우자 이혼청구 5(+미집계 1), 아이 양육권 1(+8), 양육권자 변경 1(+4; 이전 3+2, 빠진 2건은 사건명·판시사항에 양육권자가 없음).
- `law_constitutional_check`: 괄호 없는 옛 전문 형식(`주           문이 사건 ...이           유`, 예: 2009헌바106)을 읽습니다. 결과가 불명으로 남은 결정은 `needs_review`(`needs_review_reason`)가 되어, 사건명이 일치하는 결정을 읽지 못했는데 `no_adverse_decision_in_searched_set`이 나오는 일이 없습니다(민법 제1008조).
- `law_as_of`: 조문을 지목한 부칙 문장의 계산하지 못하는 공포 기준 표현("공포 후 1년 6개월이 되는 날", "공포 후 1년 6개월 후", "공포한 날이 속하는 달의 다음 달 1일", "공포일부터 1년이 경과한 날", "공포한 날이 속하는 해의 다음 해 1월 1일")을 무시하지 않고 `unresolved`로 보고합니다. "공포한 날부터", "공포한 날의 다음 날부터"는 계산합니다.
- `article_amendment_diff`: 두 MST의 법령ID가 다르면 조문이 양쪽에 있어도 `VALIDATION_ERROR`입니다(개명된 법령은 법령ID가 같아 그대로 동작).
- 프롬프트 `explain-legal-document`는 `dlytrm_rlt_search` / `lstrm_rlt_search`로 법률 용어/쉬운 말 표를 만들지 않고(그 연결에는 법적 의미가 다른 쌍이 있음) `lstrm_search` 정의를 쓰며, 검증된 쉬운 말 대응이 없다고 밝힙니다.
- `prec_status`: "변경하고 있는 것이 아니다"(및 변경한/하는 것이 아니다)는 부정 표현이라 근거가 아닙니다. `prec_search nb="1994므1713"`은 찾지 못합니다(2000년 이전 사건은 두 자리 연도로 색인). 0건이면 `94므1713` 형식을 쓰라는 `nb_year_form` 힌트가 붙습니다. `simplify_article` 정책의 evidence는 `primary`(조문 원문 반환)입니다.
- 운영 참고: #46은 도구 함수를 워커 스레드에서 실행하려고 mcp SDK의 `FuncMetadata.call_fn_with_arg_validation`을 몽키패치하므로 의존성을 `mcp>=1.26.0,<1.27`로 고정합니다. 올리기 전에 이 패치를 다시 확인하세요.

#### stdio 종료 정리
- 도구 호출이 실행 중일 때 stdio를 닫으면(#46 이후 도구 함수는 워커 스레드에서 실행) 이미 닫힌 스트림에 응답을 쓰려다 반환 코드 1과 `anyio.ClosedResourceError` 트레이스백으로 끝났습니다. `lexlink.stdio_server.main`은 닫힌 스트림 오류만으로 실패한 경우를 정상 연결 종료로 처리합니다(종료 코드 0, 트레이스백 없음). 다른 오류는 그대로 전파됩니다. 테스트: `tests/test_stdio_shutdown.py`.

#### 도구 정책 메타데이터
- 모든 도구의 `tools/list` 항목에 `_meta["lexlink/policy"]`(계약 v1)가 실립니다: `version`, `category`, `evidence`(primary / derived / heuristic / none), `size`(normal / large), `upstream_calls`(호출당 law.go.kr 요청 수 통상 최대), `may_expose_credential`, 선택 `notes`. 표는 `src/lexlink/tool_policy.py`의 `TOOL_POLICIES`이며 코드 분석과 라이브 측정으로 채웠습니다. 기존 `server.tool` 래퍼로 등록합니다(FastMCP 1.26 `meta=`). 항목이 없는 도구가 있으면 `create_server()`가 실패합니다. 도구 동작, 입력 스키마, annotations는 그대로입니다. 계약: `docs/API_REFERENCE.md`, 테스트: `tests/test_tool_policy.py`(stdio와 Streamable HTTP 실제 클라이언트).

#### 개정 이력, 신구법·3단 비교, 별표, 용어사전
- 새 도구 11개(총 66개). 업스트림이 잘못된 입력을 조용히 "0건"으로 응답하므로 호출 전에 검증합니다: `oldAndNew_search` / `oldAndNew_service`(신구법 대비), `thdCmp_search` / `thdCmp_service`(3단 비교, `knd` 1 인용조문 / 2 위임조문), `lsJoHstInf_search`(날짜·기간별 조문 개정 법령), `lsHstInf_search`(특정일 변경 법령), `delHst_search`(삭제 데이터 로그), `lsAbrv_search`(법령 약칭), `licbyl_search`(별표·서식 목록), `lstrm_search` / `lstrm_service`(법령용어 사전; `lstrm_ai_search`는 연관 용어 링크용이고 정의가 없음).
- 잘못된 날짜(`20261301`), 알 수 없는 코드(`sort`, `rr_cls_cd`, `dic_knd_cd`, `search`, `gana`, `delHst`/`licbyl`의 `knd`), `A0002` 형태(A0001 헌법, A0002 법률, A0007 대통령령, A0009 총리령, A0011 부령 ...)가 아닌 법령종류 `knd`, 필수 날짜·`knd` 누락은 `VALIDATION_ERROR`(날짜·id·mst·org·nb·anc_no·trm_seqs 같은 숫자 인자의 전각 숫자 ０-９만 ASCII로 정규화하고 그 밖의 문자는 바꾸지 않음; `knd`·`search`·`rr_cls_cd`·`sort` 같은 코드 인자는 정규화하지 않고 `VALIDATION_ERROR`; `gana`는 `ga na da ra ma ba sa ah ja cha ka ta pa ha etc`; 법령종류 전체 코드표는 비공개라 형태만 검증), 없는 id/mst는 `NOT_FOUND`, 0건은 `ok` + `warning: "no_results"` + 빈 리스트. 목록 행은 항상 리스트(업스트림은 1건이면 객체). `lsJoHstInf_search` / `lsHstInf_search` / `delHst_search`의 마지막 페이지 너머는 `warning: "page_out_of_range"`와 실제 전체 건수(업스트림은 `totalCnt: 0`).
- `thdCmp_service`는 `jo` 없이는 매우 큽니다(도구 응답 기준 인용조문/위임조문: 가사소송법 89/167KB, 가족관계의 등록 등에 관한 법률 204/251KB, 민법 610/592KB; `jo` 지정 시 1~9KB). 업스트림에 조문 인자가 없어 `jo`는 JSON 본문에서 해당 조문 행만 남기며(`selection`, `ARTICLE_NOT_FOUND`), 결과에 `anchor`(업스트림이 응답한 법령)를 싣고 시행령/시행규칙 id가 모법을 반환하면 경고합니다. `SLIM_RESPONSE` 가드가 적용되며 `jo`를 안내합니다.
- `lsAbrv_search`: 업스트림은 query/display/page를 무시하고 2,714건 전체(2.3MB)를 반환하므로 필터 없는 목록을 한 번(캐시 키 하나) 가져와 등록일 범위와 법령명·약칭 필터를 적용하고 직접 페이지를 나눕니다. 불완전한 목록은 오류이며 캐시하지 않습니다.
- `lstrm_service`는 `trm_seqs`(`lstrm_search`의 법령용어ID, 쉼표 목록 가능)를 받습니다(공백·슬래시·괄호가 있는 이름은 이름 조회가 NOT_FOUND). XML을 읽습니다. JSON은 항목을 병렬 배열로 합쳐 출처/용례가 어느 항목 것인지 알 수 없습니다. `licbyl_search`는 링크와 메타데이터만 반환하며 파일 내용은 가져오지 않습니다.
- `oldAndNew_service`는 `caution`을 반환합니다: 신구법 대비표는 법제처 편집본이라 법령 조문과 다를 수 있습니다(측정: 민법 제379조, mst 284415, 원본 DRF 구조문 "연 5분" vs 구 개정본 "연 5푼"). `eflaw_service` / `law_as_of`로 확인하세요. id와 mst가 다르면 경고합니다.
- 소득세법처럼 `knd=2` 법률조문 행의 `조내용`이 장·절 제목인 본문에서 `thdCmp_service`의 `jo`는 시행령·시행규칙 하위 조문이 붙은 행을 남기고 `selection.own_text_is_heading`/경고를 달아 돌려줍니다(거짓 ARTICLE_NOT_FOUND 아님). `totalCnt`가 행 수와 다른 `lsAbrv_search`는 행을 돌려주되 경고하고 캐시하지 않습니다. `;` 없는 `&reg` 같은 엔티티는 풀지 않습니다.
- 픽스처(실제 응답을 줄인 것; OC는 공개 샘플 `OC=test`로 치환)와 오프라인 테스트: `tests/test_history_compare.py`.

#### 남은 수정과 운영 확인 (#39)
- `thdCmp_service` `jo`: 조내용이 장·절 제목이면서 위임 하위 조문이 붙은 행은 같은 조번호의 실제 조문 행이 섞여 있어도 행마다 `own_text_is_heading: true`로 표시하고, `selection.heading_rows`에 개수를, `warning`에 반환 행 중 몇 행인지 알립니다. `selection.own_text_is_heading`은 모든 행이 제목일 때만 true입니다. 제목은 제목처럼 생겨야 합니다: 단위어(편/장/절/관)에서 토큰이 끝나고(`제3장 총칙`, `제2장의2 ...`), 짧은 제목이며 문장이 아니고, 조제목이 없어야 합니다. 그래서 "제3장에 따른 ..."으로 시작하는 조제목 있는 실제 조문은 더 이상 제목으로 취급되지 않습니다.
- `lsAbrv_search`: `upstream_total_mismatch`가 `no_results` / `page_out_of_range`를 덮어쓰지 않고 " / "로 함께 표시합니다. totalCnt가 없거나 숫자가 아니면 "None" 대신 "(missing or not a number)"로 표시합니다.
- `redact_oc`: 6자 미만 OC는 ASCII 경계의 `OC` 표지 바로 뒤(`OC g4c 는`, `oc: g4c`, `(OC=g4c,`) 또는 기존처럼 `=` / `&` 뒤에서만 치환하며 옆의 한글은 보존합니다. 그 밖의 형태는 치환하지 않습니다: 표지 없는 짧은 값(`legal g4c text`), `DOC g4c`, `OC g4cx`.
- `normalize_jo`와 `linkage.normalize_jo_code`, `*_yd` 날짜 범위 검사는 하나의 공통 함수를 씁니다: 전각 숫자는 ASCII로 바꿔 검사하고 업스트림에도 ASCII로 보냅니다(예: `eflaw_search` `ef_yd="２０２００１０１~２０２４１２３１"`). 아랍-인도 숫자 등 다른 유니코드 숫자는 거절하며 `ascii_digits`와 같은 정책입니다.
- (선택적 BOM 뒤) `{` 또는 `[`로 시작하지만 해석되지 않는 JSON 본문(대개 HTTP 200으로 중간에 끊긴 응답이며 `[공지] ...` 같은 텍스트나 지나치게 깊은 중첩 포함)은 `UPSTREAM_ERROR`("invalid JSON body")이며 캐시하지 않습니다. 이전에는 `ok`로 반환되고 캐시되었습니다.
- 보이는 텍스트가 "일치하는 … 없습니다"뿐인 `lawService` HTML 페이지(예: 없는 mst의 `oldAndNew_service` `type=HTML`)는 XML과 같이 `NOT_FOUND`입니다.
- oldAndNew, thdCmp, lsJoHstInf, lsHstInf, delHst, lsAbrv, licbyl, lstrm의 XML/HTML을 raw DRF와 실제로 비교: `raw_content`는 원본과 같고, 결과 링크 안의 `OC=...&amp;`만 마스킹으로 제거됩니다. 0건 응답은 `ok` + `no_results`(XML), `lsJoHstInf` / `delHst`는 JSON·XML만, `thdCmp_service`의 `jo`는 JSON만 지원합니다(호출 전 `VALIDATION_ERROR`).
- 확인만 하고 바꾸지 않은 것(docs/OPERATIONS.md 참고): `LEXLINK_MAX_SESSIONS`의 503, 위조 `X-Forwarded-For`에서의 속도 제한 키, `LEXLINK_LOG_BODIES` 내용, 로그 보존과 파일 권한, 업스트림 500 / 타임아웃 / 빈 본문.

#### 기준일 시점 조회 (hypeproof-legal #59)
- 새 도구 `law_as_of(law_name, as_of, article?, article_branch?, as_of_end?)`: D일에 시행 중이던 법령(또는 한 조문). 법령의 (MST, 시행일) 목록에서 시행일 <= D 중 가장 늦은 것을 골라 그 개정본을 `lawService target=eflaw`(MST + efYd)로 조회한다. MST, 시행일, 공포일, 조문, 현행과의 차이, 이후/시행예정/공포 후 미시행 버전, 기간 조회(`as_of_end`), 설명문을 반환. `in_force`는 true / false / null: false의 `reason`은 `BEFORE_FIRST_ENFORCEMENT`, `BEFORE_EARLIEST_AVAILABLE_VERSION`, `AFTER_REPEAL`(`폐지제정`은 폐지 아님); null은 `NOT_CURRENT_UPSTREAM`(현행/시행예정 행도 폐지 표시도 없는 법령). 동일 명칭의 구법(다른 법령ID)은 같은 계통(같은 법령구분명이고 법률/대통령령/헌법이거나 소관부처가 같음)일 때만 사용. 조문 시행을 늦추는 부칙은 `partial_effect.article_scan`에 인용. 업스트림 실패를 "없음"으로 보고하지 않는다. 도구 수 54 -> 55.
- `eflaw_search`에 선택 인자 `nw`(1=연혁, 2=시행예정, 3=현행) 추가(기본 동작 동일). `ef_yd`는 시행일 범위 필터임을 명시.
- `law_amendment_summary`에 `date_basis`("announced" 기본 = 공포일, "effective" = 시행일이며 `date_from` 당시 시행 중이던 개정본도 항상 포함) 추가. 날짜 인자와 `chain_amendment_track`에 스키마 설명 추가.
- `eflaw_service` / `eflaw_josub`: `mst` 없이 `ef_yd`만(id + ef_yd)은 `VALIDATION_ERROR`(upstream이 무시하거나 `{}` 반환). `mst` + `ef_yd`가 있으면 `id`는 제거(id가 있으면 upstream이 현재본 반환). `ef_yd`는 int/str 모두 허용.
- 서비스 도구의 `id` / `mst` / `ef_yd` 스키마 설명에서 `law_as_of`를 안내. `article="007602"`와 충돌하는 `article_branch`는 오류.

#### 이슈 수정 (#10-#20)
- #10 `law_amendment_summary` / `chain_amendment_track`이 개정 1건만 반환: eflaw LID 이력 조회에 `nw=1,2,3`을 보냄(민법 1건 -> 37건). 버전 조회 중 업스트림 실패는 "법령을 찾을 수 없습니다" 대신 오류로 반환.
- #11 `lm`을 업스트림 `LM`으로 전송(소문자는 매칭 안 됨). `law_service`, `eflaw_service`(`lm` 파라미터 추가), `elaw_service`는 `lm`만으로 조회 가능.
- #12 `article_citation`이 "같은 법"(및 "같은 법 시행령/시행규칙")을 가장 최근에 언급된 법령의 외부 인용으로 해석. "이 법"은 내부 유지. "100% 정확" 문구 완화.
- #13 `check_precedent_odds`가 주문만으로 결과 분류(`extract_order` / `classify_order` 추가), 주문 원문을 `order`로 반환. 라벨: 파기환송, 파기자판, 파기, 상고기각, 항소기각, 항고기각, 원판결변경, 일부인용, 인용, 기각, 각하, 취소, 무죄, 유죄, 공소기각, 불명. 승소율이 아님(`outcome_note`). `extract_outcome` 제거.
- #14 `eflaw_service`는 `mst` 사용 시 `ef_yd` 또는 `id` 필수. 없으면 오해를 부르는 API_NOT_SUBSCRIBED 대신 `VALIDATION_ERROR`로 즉시 실패.
- #15 `aiSearch`, `legal_resolver`, `chain_full_research`: 어떤 결과도 질의와 글자 bigram을 공유하지 않으면 `relevance_unverified` 경고 추가(어휘 기반 힌트일 뿐, 결과는 삭제하지 않음).
- #16 `chain_law_system`: `admin_rules` 스키마를 위임 조문 트리의 위임행정규칙 항목에서 만든 `{name, id, article}`로 변경, `linked_ordinances`는 `lnkLsOrd`(실제 자치법규)와 `linked_ordinances_total` 사용. 실패는 빈 목록 대신 `warnings`로 보고.
- #17 `SLIM_RESPONSE=true`를 `server.tool` 래퍼로 중앙 제어: 20,000바이트 초과 응답은 줄이고 `truncated` / `truncated_notes`로 표시. 기본 모드는 변경 없음.
- #18 `lstrm_ai_search`, `dlytrm_search`, `ls_rlt_search`, `lstrm_rlt_jo_search` 결과 없음 안내 추가. JSON `raw_content`를 요청 페이지의 행으로 축소(`prec_search` display=5: 47KB -> 1.6KB).
- #19 기타: `id_note`에서 자치법규ID / 일련번호 구분, `committee_service` 전부 "null" 본문은 `NOT_FOUND`, `simplify_article`은 올바른 `연계용어` 단계(동의어/상위어)로 용어를 매핑하며 본문은 변경하지 않음, `drlaw_search` 파싱 행 제공, `elaw_search` 마크업 제거, HTTP 디버그 로그에 OC 미노출.
- #20 `legal_resolver` 인용은 #7 이후 정상 동작을 확인, 회귀 테스트 추가(코드 변경 없음).

#### 유휴 세션 만료
- `LEXLINK_SESSION_IDLE_TTL_SEC`(기본 3600, `0`이면 끔): Streamable HTTP 세션이 해당 시간 동안 활동이 없으면 서버가 세션을 종료(내부 앱에 직접 DELETE)하고 바인딩을 제거해 `LEXLINK_MAX_SESSIONS` 슬롯을 반환(상한 503 이후에도 새 세션 허용). 처리 중인 요청이나 열린 GET 스트림이 있는 세션은 유휴가 아님. 스윕 태스크(간격 min(ttl/4, 60)초, 앱 lifespan과 함께 시작/취소)와 유휴 세션에 요청이 올 때의 지연 만료로 처리. 먼저 `expiring`으로 표시(그동안 요청은 표준 unknown-session 404)하고, 종료가 성공(2xx/404)한 뒤에만 바인딩을 제거하며 실패하면 유지하고 다음 스윕에서 재시도. 만료된 id는 모든 토큰(소유자 포함)에게 바이트 단위로 동일한 unknown-session 404이므로 클라이언트는 새 세션을 엽니다. 인증 없음 모드에서도 동작. SSE 세션은 스트림과 함께 종료. mcp 1.26은 종료된 transport를 세션 테이블에 남기므로 보호된 `_server_instances.pop` 한 곳에서 제거(소유자 DELETE 시에도).

#### 세션 바인딩 보강
- 세션 헤더 없는 모든 Streamable HTTP 요청(메서드/쿼리 무관)은 앱 호출 전에 상한 슬롯을 예약하고(상한 시 503, 동시 요청에도 초과 없음), 응답의 `mcp-session-id`는 항상 바인딩·집계합니다. 생성 응답이 2xx가 아니면 세션을 즉시 종료·해제하며 실패 시 스위퍼가 재시도합니다(TTL 0에서도). 쿼리 `session_id`는 SSE `/messages/` 경로에서만 검사합니다. 서로 다른 세션 id를 여러 개 보내면 unknown-session 404입니다.
- 앱의 404는 더 이상 바인딩/인스턴스를 해제하지 않으며, 종료 확인 또는 소유자 DELETE 2xx 이후에만 해제합니다. 내부 DELETE의 Host는 421/404가 아닌 응답을 받은 요청에서만 저장하고 기본값은 `LEXLINK_ALLOWED_HOSTS` 첫 항목입니다. SSE 타 토큰 404는 mcp와 바이트 단위로 동일합니다(content-type 없음). 종료된 SSE 스트림 id는 모든 토큰에 404. 종료 실패는 세션별 지수 백오프(스윕 간격~15분), 경고는 한 줄(트레이스백/세션 id 없음). 세션 id를 출력하는 mcp 로거 레벨을 올렸습니다.

#### 세션 바인딩
- 순수 ASGI `SessionBindingMiddleware` 추가(순서 Auth > Logging > RateLimit > SessionBinding > app): MCP 세션(Streamable HTTP `mcp-session-id`, SSE `endpoint` 이벤트의 `session_id`)을 만든 토큰에 묶음. 다른 토큰은 존재하지 않는 세션과 같은 404를 받고 앱까지 도달하지 못하며, 소유자 DELETE/SSE 종료 시 바인딩 제거. `LEXLINK_MAX_SESSIONS`(기본 10000) 상한에서는 오래된 항목을 쫓아내지 않고(바인딩 없는 세션이 생기므로) 새 세션을 503으로 거절. 인증 없음 모드는 모든 요청이 같은 id라 효과 없음.

#### HTTP 보강
- 기본 로그에 클라이언트가 제어하는 문자열이 남지 않음: 등록된 도구만 `tool_name`, 스키마에 선언된 인자 키만 기록(나머지는 `unknown_arg_keys` 개수), 알려진 MCP 메서드만 `method`.
- `LEXLINK_LOG_BODIES`가 oc/token/authorization 계열 키를 중첩 구조와 `result` 안에서도 제거.
- `uvicorn.run(..., proxy_headers=False)`, 팩토리 명령에 `--no-proxy-headers`. 웹소켓 스코프는 1008로 종료. `LEXLINK_ALLOWED_ORIGINS`만 설정하면 기동 실패.
- 로그 보존 정리를 기록 스레드 시작 시 실행, 파일 0600/디렉터리 0700, 버려진 로그 개수 집계 및 분당 1회 경고. SSE 전송 시작 경고 및 한계 문서화. DEPLOYMENT_GUIDE 명령에 토큰/호스트/Authorization/Host 헤더 반영.

#### 보안
- HTTP/SSE 모드에 인증 추가 및 fail-closed 적용: `LEXLINK_AUTH_TOKENS="이름:토큰,..."` (Bearer, 상수 시간 비교, 401 + `WWW-Authenticate: Bearer`). 토큰이 없으면 `LEXLINK_ALLOW_NO_AUTH=true`(PlayMCP 인증 없음 등록 전용, 강한 경고 로그)가 아닌 한 기동 시 오류. HTTP 모드에서는 도구의 `oc` 인자를 무시(`params.set_ignore_oc_override`)하며 stdio는 변경 없음.
- 신규 `http_security.py`(순수 ASGI): 토큰별 동시 요청(`LEXLINK_MAX_CONCURRENCY`, 기본 8) 및 분당(`LEXLINK_RATE_LIMIT_PER_MIN`, 기본 60) 제한(429 + `Retry-After`), `LEXLINK_ALLOWED_HOSTS`/`LEXLINK_ALLOWED_ORIGINS` 기반 Host/Origin 검증(DNS 리바인딩 보호는 끄지 않음).
- 트래픽 로그는 기본적으로 개인정보 최소화(인자 키 이름만 기록, 값/결과/토큰 없음; `LEXLINK_LOG_BODIES=true`로 선택 기록, OC 마스킹), 백그라운드 스레드로 기록, `LEXLINK_LOG_RETENTION_DAYS`(기본 30) 보존 정책 적용. `X-Forwarded-For`는 `LEXLINK_TRUSTED_PROXIES`의 피어에서만 신뢰.

#### 변경
- 이미 가져온 내용을 더 이상 자르지 않음: `check_precedent_odds`(판시사항·판결요지 발췌, `key_factors`), `legal_resolver`(`article_text`, `citations`), `chain_full_research`(`representative_cases`), `chain_law_system`(위임 트리 항목·참조)이 기본적으로 전체를 반환. `compact_delegation_tree`는 `max_entries`를 지정하지 않으면 항목 상한이 없음. 예외: `simplify_article`은 업스트림 조회를 최대 20개 법률 용어로 제한(`extract_legal_terms` 상한).
- `SLIM_RESPONSE=true`는 위 압축 상한(500자, 상위 10/3건, 위임 항목 80건)도 함께 유지하므로 PlayMCP 출력은 그대로. 팬아웃 상한과 `display` 제한은 영향 없음.
- 응답 전체를 버퍼링하고 GET 스트림을 멈추게 하며 다중 값 헤더를 잃던 `RawLoggingMiddleware`(BaseHTTPMiddleware)를 모든 메시지를 즉시 전달하는 순수 ASGI `LoggingMiddleware`로 교체. `log_mcp_call`/`log_raw` 제거.
- 모듈 수준 `_server`/`_sse_app`/`app` 제거. `create_app(transport)` 사용(`create_server()` 1회 호출, `uvicorn --factory lexlink.http_server:create_app`, 워커 1개). `create_server(transport_security=None)`가 FastMCP 전송 보안 설정을 받음.
- 한국어 운영 가이드 `docs/OPERATIONS.md` 추가.

#### 수정
- `prec_service` / `detc_service` / `expc_service`: 업스트림이 "일치하는 … 없습니다"로 답하는 경우(존재하지 않는 ID, 또는 국세법령정보시스템 판례처럼 API가 본문을 제공하지 않는 경우) `status: ok` 대신 새 `NOT_FOUND` 오류를 반환. 오류는 캐시되지 않음.
- `prec_service(sections="summary")`에서 판시사항·판결요지가 모두 비어 있으면 판례내용을 포함해 반환(`sections: "summary_fallback"` 및 경고).
- `prec_search`가 국세법령정보시스템 항목에 `본문제공: "API 미제공"`을 표시. `dat_src_nm="대법원"`으로 본문 제공 출처만 검색 가능.
- `sections="summary"` 필터링이 캐시된 전체 응답을 변형하여, 이후 전체 조회가 잘린 본문을 반환하던 문제 수정.
- `check_precedent_odds`가 본문이 없는 판례를 건너뛰고 다음 후보로 넘어가며 `unavailable_cases`를 보고.
- `legal_resolver`의 인용(citations)이 항상 비어 있던 문제 수정(이미 실행 중인 FastMCP 이벤트 루프에서 코루틴 실행 실패 + 오류 은폐 + 잘못된 인용 키 사용). 이제 작업 스레드에서 실행하고 `target_law_name` / `type` 키를 읽으며, 실패 시 `warnings` 목록으로 보고(`chain_full_research`도 전달).
- `lawService.do`의 본문 없는 성공 응답(빈 본문, `{}`, 값이 모두 빈 객체)과 "일치하는 법령이 없습니다"가 `status: ok` 대신 `NOT_FOUND`를 반환. `article_amendment_diff`는 한 버전이 없어도 다른 MST를 계속 조회.
- `elaw_service`, `admrul_search`, `admrul_service`, `lnkLs_search`, `lnkLsOrdJo_search`, `lnkDep_search`, `lsDelegated_service`가 `type`을 전달하여 캐시 키에 응답 형식이 포함됨.
- `check_precedent_odds`가 판례일련번호가 없을 때 검색 행 번호를 대신 쓰지 않음.
- 일반 `NOT_FOUND` 안내가 존재하지 않는 `<target>_search` 도구 이름을 만들지 않음.
- `article_citation`: OC가 있으면 `lawService` 1회 호출(`target=law`, `MST`, 가지번호 포함 `JO`)로 `mst`/`law_name`/조문을 검증. 법령명 불일치는 두 법령명을 담은 `VALIDATION_ERROR`, 조문 없음은 `ARTICLE_NOT_FOUND`, 업스트림 `NOT_FOUND`는 그대로 전달(모두 `success: false`). OC가 없으면 검증을 건너뛰고 `warnings`에 안내. lsiSeq 캐시 키를 `mst` 단독에서 `(mst, law_name)`으로 변경.
- 순위화(100건 over-fetch) 검색에서 2페이지 이상이 비어 있던 문제 수정. `page * display <= 100`이면 상위 100건을 받아 순위화한 뒤 요청 페이지를 잘라 반환(`elaw_search` 포함). 초과하면 순위화를 건너뛰고 `page`/`display`를 그대로 전달하며 `ranking_applied: false` 표시.
- 결과 0건 검색(`run_search`, `elaw_search`)과 빈 `legal_resolver` / `check_precedent_odds` / `chain_dispute_prep` 결과는 `status: ok`를 유지하되 `warning: "no_results"`, `message`, 한국어 `hints`(검색어 축소, 정식 명칭, 해당 도구는 `search=2` 본문 검색)를 추가.
- `extract_outcome`이 일부인용·일부기각·파기환송 등 구체적 결과를 먼저 확인하고 기각/각하/인용/취소는 주문 맥락을 요구. "일부인용"이 "인용"으로, "원심판결 인용"/"인용하지"/"인용된"이 인용으로 잡히지 않고 `불명` 처리. `check_precedent_odds`에 `outcome_note`(휴리스틱이며 인용 가능한 결과 아님) 추가.
- `ordin_search` `knd` docstring 정정: 공식 코드는 30001 조례, 30002 규칙, 30003 훈령, 30004 예규, 30006 기타, 30010 고시, 30011 의회규칙(출처: open.law.go.kr ordinListGuide). 1/2/3은 유효하지 않음.

#### 변경 (동작)
- 검색 응답의 `ranked_data`에서 각 행의 `id`(키가 아닌 업스트림 행 번호 1, 2, 3)를 `rank`로 이름 변경. `raw_content`는 그대로이며, 유지되는 경우 새 `id_note`가 `id`가 행 번호임을 안내. service 호출에는 판례일련번호·법령ID·법령일련번호(MST) 등을 사용.

#### 문서
- `docs/ISSUES.md`에 크기 제어 옵션이 없는 `*_service` 도구를 정리하고, 해당 도구 docstring에 응답이 클 수 있다는 경고를 추가.
- 문서 정리 및 구조 개편: README/README_kr은 개요와 빠른 시작만 남김. `docs/API_REFERENCE.md`는 서버에서 생성한 도구 목록(55개)으로 시작하며 파생 도구, 응답 크기, 알려진 한계 절을 추가. `docs/DEPLOYMENT_GUIDE.md`를 `docs/OPERATIONS.md`로 통합. `docs/DEVELOPMENT.md`와 `docs/README.md`(목차) 신설. `ROADMAP.md`, `STATUS.md`, `ISSUES.md`, 점검 체크리스트는 `docs/archive/`로 이동. AGENTS.md와 `.env.example` 정정(프롬프트 9개, `law_as_of`, 서버는 `.env`를 읽지 않음, 사용하지 않는 `LOG_LEVEL` 제거).

#### 보안
- 업스트림 응답 본문(`판례상세링크` 등), 오류 메시지, 디버그/요청 로그에서 OC 인증값을 제거(로그에는 `has_oc` 플래그만 기록). `httpx` 로거는 WARNING 이상으로 제한.
- OC 제거를 값과 무관한 구조 기반으로 확장(숨김 `name="OC"` 폼 필드, `OC = '...'` / `"OC":"..."` 할당). 짧은 값은 따옴표/`=`/`&`로 구분된 경우만 치환. 도구 오류 메시지와 로그도 마스킹(`logger.exception` 제거).

---

### v2.2.0 (2026-10-25)

#### 수정 (P0)
- `cgm_expc_search` / `cgm_expc_service`: 업스트림 target 이름이 뒤집혀 있었음(`cgmExpcMoel` → `moelCgmExpc`). 39개 부처 전부 빈 결과를 반환하던 문제 수정.
- 지식베이스 연계 도구(`lstrm_rlt_search`, `dlytrm_rlt_search`, `lstrm_rlt_jo_search`, `jo_rlt_lstrm_search`)가 `lawService.do`가 아닌 `lawSearch.do`를 호출해 결과가 없던 문제 수정. 이제 `query`/`mst`와 선택 인자 `trm_rlt_cd`를 받으며, `jo_rlt_lstrm_search`는 `jo`가 필수.
- `ordinLsCon_search`가 존재하지 않는 target을 사용하던 문제 수정. `query`→lnkOrd, `law_id`→lnkLsOrd, `org`→lnkOrg 세 가지 모드로 재설계.

#### 수정 (P1)
- `special_decc_search`가 `display`를 무시하고 100건(약 59KB)을 반환하던 문제 수정.
- `jo` 인자가 `35`, `35의5`, `제35조의5`, `003505`를 모두 받아 6자리로 정규화. 조문이 없으면 `ARTICLE_NOT_FOUND` 반환.
- 업스트림 HTML/빈 본문 응답을 `status: ok`로 통과시키지 않고 구조화 오류(`API_NOT_SUBSCRIBED`, `EMPTY_RESPONSE`, `UPSTREAM_HTML_ERROR`)로 반환.
- 리소스 `lexlink://law/{name}`이 URL 디코딩과 약칭(자통법 등) 해석을 수행.
- `serverInfo.version`이 mcp 라이브러리 버전 대신 LexLink 버전을 표시.
- 캐시 키에 응답 형식을 포함(JSON 본문이 XML 요청에 반환되던 문제 수정).
- 부처명 기획재정부 → 재정경제부 변경(기존 이름은 별칭으로 유지). 재정경제부·국세청은 목록 API만 제공.

#### 이번 릴리스에 포함 예정 (병합 중)
- `law_amendment_summary`가 `law_search`의 현행 법령 목록 대신 법령ID로 필터링한 `eflaw_search` 결과로 개정 이력을 구성.
- `simplify_article`, `article_amendment_diff`, `chain_amendment_track`이 제목만이 아니라 신규 `article_text.py`로 항/호/목을 포함한 조문 전문을 추출.
- 시행예정 버전보다 현행 버전을 우선 선택.
- 판례 도구가 본문 검색(`search=2`)으로 폴백.
- 고정된 `date_to="20261231"` 기본값을 현재 연도 말일 계산값으로 교체.

#### 인프라
- 신규 모듈: `agency_codes.py`, `linkage.py`, `article_text.py`
- `tests/` 디렉터리 추적 시작(오프라인 테스트 122개 이상)
- 점검 문서: `docs/AUDIT_CHECKLIST_2026-10-25.md`

---

### v2.1.0 (2026-03-30)

#### 추가
- **지능형 캐싱** (`cache.py`): 의미론적 쿼리 정규화를 포함한 도구별 TTL 캐싱. 검색 결과 1시간, 조문 24시간, AI 검색 30분 캐싱. [korean-law-mcp](https://github.com/chrisryugj/korean-law-mcp)에서 영감.
- **법령약칭 해석** (`resolver.py`): 한국 법령 약칭 자동 해석 (자통법→자본시장과 금융투자업에 관한 법률). 52개 기본 별칭 + API 응답으로부터 동적 학습. [korean-law-mcp](https://github.com/chrisryugj/korean-law-mcp)에서 영감.
- **Phase 9: 체인 도구** (5개 신규 도구): 한 번의 호출로 다단계 조사 워크플로 실행. [korean-law-mcp](https://github.com/chrisryugj/korean-law-mcp)에서 영감.
  - chain_full_research: 완전한 법령 조사 (법령 + 판례 분석 + 해석례)
  - chain_amendment_track: 개정 이력 + 조문별 개정 비교
  - chain_dispute_prep: 4개 데이터베이스에서 모든 판례 조회
  - chain_law_system: 전체 법령 체계 (위임 체계 + 행정규칙 + 자치법규)
  - cache_stats: 캐시 및 법령약칭 해석기 성능 모니터링

#### 인프라
- 신규 모듈: `src/lexlink/cache.py` (~183줄)
- 신규 모듈: `src/lexlink/resolver.py` (~225줄)
- `run_search` 및 `run_service` 헬퍼에 캐싱 통합
- `run_search`에 법령약칭 해석 통합
- 총 도구 수: 54개 (기존 49개)

---

### v2.0.0 - 2026-03-30
**주요 릴리스: Phase 7 도구, JSON 기본 형식, sections 파라미터**

- 18개의 Phase 7 도구 추가 (자치법규, 조약, 법령정보 지식베이스, 위원회 결정문, 중앙부처 해석, 특별행정심판)
- JSON이 기본 응답 형식으로 변경 (기존: XML)
- 판례 서비스 도구에 `sections="summary"` 파라미터 추가
- 공통 로직을 `_helpers.py`로 리팩토링
- 총 도구 수: 44개 (기존 26개)

---

### v1.5.2 - 2026-03-02
**수정: slim_response() 재설계 — 안전 가드 + 필드 제거 폐지**

- **버그 수정 (빈 응답):** `slim_response()`가 `ranked_data` 없이도 `raw_content`를 무조건 제거하여, 랭킹 체인 실패 시 PlayMCP에서 빈 응답 `{status, request_id, upstream_type}` 반환
- **버그 수정 (aiSearch 과대):** `list_keys` 화이트리스트에 `법령조문` 누락, `aiSearch` 필드 필터링이 무시되어 응답 ~46KB 유지
- **재설계:** 모든 필드 필터링 및 트렁케이션 로직 제거. `slim_response()`는 이제 `ranked_data`가 존재할 때만 `raw_content`(중복 raw XML)를 제거
  - **근거:** 실제 API 테스트 결과 검색 도구는 이미 식별자 위주의 소형 데이터 반환 (~5-13KB). 기존 필드 필터링은 이미 작은 응답에서 유용한 필드(사건종류명, 상세링크 등)를 제거하고 있었음
  - 서비스 도구(`_service`)는 `ranked_data`를 설정하지 않으므로 `raw_content` 올바르게 보존 (본문 자체가 응답)
- **aiSearch 기본 display:** 20 → 7로 변경하여 20KB 이내 유지 (조문내용 ~600자/항목 × 7 = ~15KB)
- **검증:** 모든 검색 도구 20KB 미만; 서비스 도구는 전체 텍스트 보존

### v1.5.1 - 2026-03-01
**수정: 안티봇 우회 및 법령ID 내장**

- **안티봇 우회:**
  - law.go.kr가 클라우드 서버 IP(GCP, AWS 등)에서 API 데이터 대신 JavaScript 리다이렉트(`window.location.assign()`) HTML 페이지를 반환하는 문제
  - `client.py`에 JS 리다이렉트를 감지하고 따라가는 `_follow_antibot()` 메서드 추가 (최대 3홉)
  - 두 가지 알려진 JS 패턴을 처리하는 `_parse_antibot_url()` 파서 추가:
    - 패턴 A (문자열 결합): `x={t:'...', h:'...', o:'...'}; return x.t+x.h+x.o`
    - 패턴 B (부분 문자열): `x={o:'...', c:N}; z=M; return o.substr(0,c)+o.substr(c+z)`
  - httpx 클라이언트에 `follow_redirects=True` 활성화 (안티봇 토큰 URL이 HTTP 302 반환)
- **SERVER_INSTRUCTIONS에 법령ID 내장:**
  - MCP 리소스(`lexlink://laws/frequently-used`)가 PlayMCP, Smithery 프록시 클라이언트에서 LLM에 전달되지 않는 문제
  - 20개 검증된 법령ID 매핑을 `SERVER_INSTRUCTIONS`에 직접 내장하여 클라이언트 리소스 지원 여부와 무관하게 LLM이 주요 법령의 검색 단계를 건너뛸 수 있도록 함
  - 모든 20개 ID를 law.go.kr 실시간 API로 검증 (2026-03-01)
- **영향:** 안티봇 보호를 통과하여 API 호출 가능; 모든 MCP 클라이언트에서 주요 법령 조회 지원

### v1.5.0 - 2026-02-28
**리팩토링: Smithery 의존성 제거**

- **제거:** `smithery` 패키지 의존성 및 8개 전이 의존성 (art, rich, typer 등)
- **제거:** `config.py` (`LexLinkConfig` 스키마), `smithery.yaml`
- **단순화:** OC 해석 3단계 (도구 인자 > 세션 설정 > 환경변수) → 2단계 (도구 인자 > 환경변수)
- **단순화:** `create_server()`에서 `session_config` 매개변수 제거
- **단순화:** `http_server.py`에서 `SmitheryFastMCP` 래퍼 해제 불필요
- **추가:** `stdio_server.py` 진입점 (`smithery.cli.start:main` 대체)
- **업데이트:** `_get_client()`가 `LEXLINK_BASE_URL`, `LEXLINK_TIMEOUT` 환경변수 사용
- **스크립트:** `dev`, `start`, `playground` 제거; stdio 전송용 `stdio` 추가
- **영향:** 의존성 트리 정리, 코드베이스 단순화 (26개 도구에서 ~80줄 제거)

### v1.4.0 - 2026-02-28
**기능: MCP 리소스 - 법령 ID 캐시**

- **신규 MCP 리소스:**
  - `lexlink://laws/frequently-used` (정적) - 자주 사용되는 ~20개 한국 법령명과 안정적인 법령ID 매핑 캐시
  - `lexlink://law/{name}` (템플릿) - 한글 법령명 또는 약칭으로 특정 법령의 법령ID 조회
- **구현:**
  - 20개 검증된 법령 항목으로 시드된 인메모리 캐시 (실제 law.go.kr API로 ID 검증)
  - 동적 캐싱: `eflaw_search`와 `law_search`가 검색 후 상위 3개 결과를 자동 캐시
  - 정식명칭과 약칭 모두 검색 가능 (예: "자본시장법" → 자본시장과 금융투자업에 관한 법률)
  - 캐시에 없는 법령은 `eflaw_search` 또는 `law_search` 사용 안내 메시지 반환
- **LLM 선호도 테스트 (100회):**
  - Gemini 2.5 Flash와 Gemini 3 Flash Preview 모두 100% 리소스 채택 (검색 도구 폴백 0%)
  - 템플릿 리소스 선호: 92% (2.5-flash) / 70% (3-flash-preview)
- **기타 변경:**
  - `__init__.py` 버전 수정: `0.1.0` → `1.3.2`
  - `SERVER_INSTRUCTIONS`에 리소스 섹션 및 `article_citation`의 MST 요구사항 추가
- **영향:**
  - 자주 사용되는 법령에 대한 불필요한 `eflaw_search` 호출 제거
  - LLM이 리소스를 통해 법령ID를 직접 조회하여 검색 단계 생략 가능

### v1.3.2 - 2026-01-13
**수정: Smithery 빌드 npm 감지 오류**

- **문제:** Smithery 빌드 시스템이 npm을 패키지 매니저로 잘못 감지하여 "npm error path /home/repo/package.json" 오류 발생
- **원인:** 기존 `smithery.yaml`에 `runtime: python`만 있어 현재 Smithery 빌드 시스템에 부족함
- **해결책:**
  - `smithery.yaml`을 적절한 `startCommand` 설정으로 재작성
  - stdio 기반 MCP 서버 선언을 위해 `type: stdio` 추가
  - Smithery UI에서 선택적 `oc` 파라미터를 위한 `configSchema` 추가
  - `OC` 환경변수와 함께 `uv run start`를 실행하는 `commandFunction` 추가
- **변경된 파일:**
  - `smithery.yaml` - `startCommand` 설정으로 전면 재작성
- **참조:**
  - [perplexity-mcp smithery.yaml](https://github.com/jsonallen/perplexity-mcp/blob/main/smithery.yaml) - 작동하는 Python MCP 예시

### v1.3.1 - 2025-12-25
**기능: PlayMCP 트래픽 로깅**

- **신규 모듈:**
  - `raw_logger.py` - 대시보드 호환 MCP 트래픽 로거
  - `log_processor.py` - 로그 형식 변환 유틸리티
- **구현:**
  - HTTP 서버에 `RawLoggingMiddleware` 추가로 요청/응답 캡처
  - 요청/응답 쌍이 병합된 JSONL 형식
  - `logs/playmcp/YYYY-MM-DD.jsonl` 일별 로그 로테이션
  - SSE 스트리밍 응답 파싱
- **로그 스키마:**
  - `request_id`, `timestamp`, `duration_ms`
  - `method`, `tool`, `arguments`, `result`
  - `status_code`, `client_ip`, `headers`
- **영향:**
  - PlayMCP 배포 환경의 트래픽 분석 가능
  - 모니터링을 위한 대시보드 호환 형식

### v1.3.0 - 2025-12-24
**기능: Phase 5 - AI 기반 검색 도구**

- **신규 도구:**
  - `aiSearch` - AI 기반 의미론적 법령 검색 (도구 25)
  - `aiRltLs_search` - AI 기반 연관법령 검색 (도구 26)
- **구현:**
  - law.go.kr의 지능형 법령검색 시스템 활용
  - 자연어 쿼리를 위한 의미론적 검색
  - 포괄적인 결과를 위한 전체 조문 텍스트(조문내용) 반환
  - LLM 소비를 위한 ranked_data가 포함된 XML 파싱
- **LLM 가이드:**
  - 도구 설명에 ⭐ 우선 사용 도구 힌트 추가
  - 도구 선택 안내를 위한 `tool-selection-guide` MCP 프롬프트 추가
  - 모호하거나 불명확한 쿼리에 우선 사용 도구로 표시
- **영향:**
  - 도구 개수: 24 → 26개
  - MCP 프롬프트: 5 → 6개
  - 자연어 법령 쿼리 처리 개선

### v1.2.9 - 2025-12-09
**수정: API 대소문자 불일치 대응 - 대소문자 무관 키 매칭**

- **문제:** law.go.kr API의 XML 태그 대소문자 불일치
  - `prec` 검색 → `<prec>` (소문자)
  - `detc` 검색 → `<Detc>` (대문자)
  - `expc` 검색 → `<Expc>` (대문자)
- **수정:** `extract_items_list`, `update_items_list`, `slim_response` 대소문자 무관 처리

### v1.2.8 - 2025-12-09
**수정: 비법령 검색의 대소문자 구분 키 추출 오류**

- **문제:** `extract_items_list()`가 대문자 키('Prec', 'Detc', 'Expc', 'Decc') 사용하나 XML 파서는 소문자('prec', 'detc' 등) 출력
- **결과:** `ranked_data` 미설정 → 모든 비법령 검색 빈 응답
- **수정:** 8개 호출 모두 소문자 키로 변경

### v1.2.7 - 2025-12-09
**리팩토링: 패턴 기반 필수 필드 자동 감지**

- **문제:** 데이터 유형별 필드 수동 정의는 새 API 추가 시 유지보수 필요
- **해결책:** 정규식 패턴 매칭으로 필수 필드 자동 감지
- **패턴:** `*일련번호` (ID), `*명한글/*명` (이름), `*일자` (날짜) 등
- **장점:** 새 데이터 유형도 수동 정의 없이 자동 작동

### v1.2.6 - 2025-12-09
**수정: 데이터 유형별 필수 필드 분리**

- **문제:** `slim_response()`가 모든 데이터 유형에 법령 전용 필드명 사용
  - 판례 검색(`prec_search`)이 빈 결과 반환
  - `판례일련번호`, `사건명` 등 필드가 법령 필드와 맞지 않아 필터링됨
- **해결책:**
  - `essential_fields_by_type` 딕셔너리로 데이터 유형별 필드 정의
  - 각 API 유형(law, prec, detc, expc, decc, admrul, elaw)별 필수 필드 지정

### v1.2.5 - 2025-12-09
**수정: 올바른 파라미터 사용을 위한 법령ID 필드 추가**

- **문제:** LLM이 슬림 응답에서 `법령일련번호` (MST)와 `법령ID`를 혼동
  - 예시: MST인 235555를 `eflaw_service(id="235555")`로 호출 (잘못된 사용)
  - 올바른 사용: `eflaw_service(mst=235555)` 또는 `eflaw_service(id="001624")`
- **해결책:**
  - `slim_response()`의 `essential_fields`에 `법령ID` 추가
  - LLM이 두 필드를 모두 확인하고 올바른 파라미터 사용 가능
- **필수 필드:** 법령명한글, 법령일련번호, **법령ID**, 현행연혁코드, 시행일자
- **참고:** 랭킹이 작동하지 않으면 EC2에 최신 코드 배포 필요

### v1.2.4 - 2025-12-09
**수정: PlayMCP용 슬림 응답 모드**

- **문제:** v1.2.3의 트렁케이션 방식은 `ranked_data`에 여전히 전체 데이터가 포함되어 있어 부족함 (50개 결과당 ~25KB)
- **해결책:**
  - `truncate_response()`를 `slim_response()` 함수로 대체
  - `SLIM_RESPONSE=true` 설정 시: `raw_content` 완전 제거 및 `ranked_data`에서 필수 필드만 유지
  - 유지 필드: 법령명한글, 법령일련번호, 현행연혁코드, 시행일자
  - 제거 필드: 법령약칭명, 공포일자, 공포번호, 제개정구분명, 소관부처코드, 소관부처명, 법령구분명, 공동부령정보, 자법타법여부, 법령상세링크
- **설정:**
  - Smithery: 변경 불필요 (전체 응답)
  - PlayMCP: systemd 서비스에 `SLIM_RESPONSE=true` 설정
- **영향:**
  - 응답 크기 50개 결과 기준 ~50KB에서 ~3-5KB로 감소
  - PlayMCP에서 크기 오류 없이 안정적으로 작동

### v1.2.3 - 2025-12-08
**수정: PlayMCP 응답 크기 제한 대응**

- **문제:** PlayMCP가 응답 크기 제한(~50KB)이 있어 "Tool call returned too large content part" 오류 발생
- **해결책:**
  - 선택적 응답 크기 제한을 위한 `truncate_response()` 헬퍼 함수 추가
  - 11개 검색 도구 모두에 트렁케이션 적용 (eflaw_search, law_search, elaw_search, admrul_search, lnkLs_search, lnkLsOrdJo_search, lnkDep_search, prec_search, detc_search, expc_search, decc_search)
  - `MAX_RESPONSE_SIZE` 환경 변수 추가 (설정 시에만 트렁케이션 적용)
- **설정:**
  - Smithery: 변경 불필요 (크기 제한 없음)
  - PlayMCP: systemd 서비스에 `MAX_RESPONSE_SIZE=50000` 설정
- **영향:**
  - Smithery는 전체 기능 유지 (무제한 응답)
  - PlayMCP는 한글 안내 메시지와 함께 트렁케이션된 응답으로 크기 오류 방지

### v1.2.2 - 2025-12-06
**기능: Kakao PlayMCP용 HTTP/SSE 서버**

- **신규 기능:**
  - Kakao PlayMCP 배포를 위한 HTTP/SSE 서버 지원 추가
  - HTTP 서버 시작을 위한 `uv run serve` 명령어 추가
  - HTTP 헤더에서 OC를 추출하는 OCHeaderMiddleware (Key/Token 인증)
  - SSE (`/sse`) 및 Streamable HTTP (`/mcp`) 전송 방식 지원
- **주요 변경사항:**
  - `LAW_OC` 환경 변수를 `OC`로 변경 (공식 law.go.kr API 명명과 일치)
- **설정 변경:**
  - Smithery UI 설정에서 `base_url` 제거 (내부 필드로만 유지)
  - 기본 타임아웃을 15초에서 60초로 변경
  - 타임아웃 범위를 5-120초로 확장
- **문서:**
  - Kakao PlayMCP 배포 가이드 추가 (`docs/DEPLOYMENT_GUIDE.md`)
  - README에 PlayMCP 배포 섹션 추가
  - 프로젝트 구조에 `http_server.py` 추가
- **영향:**
  - LexLink를 Kakao PlayMCP 및 유사한 HTTP 기반 플랫폼에 배포 가능
  - 각 PlayMCP 사용자가 HTTP 헤더를 통해 자신의 OC를 제공 (자체 API 할당량 사용)

### v1.2.1 - 2025-11-30
**수정: 특정 조문 조회를 위한 LLM 가이드 개선**

- **문제:** LLM이 "제174조" 같은 특정 조문 요청 시 `jo` 매개변수를 사용하지 않고 전체 법령(자본시장법의 경우 1MB 이상)을 가져옴
- **해결책:**
  - `eflaw_service`와 `law_service` 문서에 `jo` 매개변수 사용에 대한 **중요** 안내 추가
  - `eflaw_josub`와 `law_josub` 문서에 **최적화된 도구** 안내 추가
  - 실용적인 예시 추가: 제174조는 `jo="017400"`, 제3조는 `jo="000300"`
  - 큰 응답 크기(400개 이상 조문, 1MB 이상)에 대한 경고 추가
- **영향:**
  - LLM이 이제 특정 조문 조회 시 `jo` 매개변수를 올바르게 사용
  - LLM이 조문 조회 시 `law_josub`/`eflaw_josub`를 선호
  - 특정 조문 요청에 대해 더 빠른 응답과 깔끔한 출력

### v1.2.0 - 2025-11-30
**기능: Phase 4 - 조문 인용 추출**

- **신규 도구:**
  - `article_citation` - 법령 조문에서 인용된 법률 추출 (도구 24)
- **구현:**
  - HTML 파싱 방식으로 100% 정확도 (LLM 환각 위험 없음)
  - CSS 클래스 기반 인용 유형 감지 (sfon1-4 클래스)
  - XML API와 HTML 페이지 간 MST ↔ lsiSeq ID 매핑
  - 외부 API 비용 없음 (LLM 호출 불필요)
  - 평균 추출 시간 ~350ms
- **기능:**
  - 내부 인용과 외부 인용 구분
  - 조문, 항, 호목 참조 추출
  - 중복 인용 통합 및 인용 횟수 집계
  - 맥락 파악을 위한 원문 인용 텍스트 보존
- **MCP 프롬프트 추가:**
  - `extract-law-citations` - 법령 조문에서 인용 추출 및 설명
  - `analyze-citation-network` - 법령의 인용 네트워크 분석
- **테스트 커버리지:**
  - 단위 테스트: 인용 모듈 100% 커버리지
  - 통합 테스트: 엔드투엔드 추출 검증
  - LLM 워크플로우 테스트: Gemini 2.0 Flash 검증
- **알려진 제한사항:**
  - 범위 참조(예: "제88조 내지 제93조")는 첫 번째 조문만 반환
  - 외부 법령명은 MST 조회를 위해 별도 검색 필요
- **영향:**
  - 도구 개수: 23 → 24개
  - MCP 프롬프트: 3 → 5개
  - 인용 네트워크 분석 워크플로우 지원

### v1.1.0 - 2025-11-14
**기능: Phase 3 - 판례 및 법령연구 API**

- **변경사항:**
  - 판례 및 법령연구를 위한 8개 신규 도구 추가 (15 → 23 도구)
  - `prec_search`, `prec_service` - 법원 판례 (판례)
  - `detc_search`, `detc_service` - 헌법재판소 결정례 (헌재결정례)
  - `expc_search`, `expc_service` - 법령해석례 (법령해석례)
  - `decc_search`, `decc_service` - 행정심판 재결례 (행정심판례)
- **구현:**
  - 모든 XML 태그와 호환되는 범용 파서 함수 추가 (`extract_items_list`, `update_items_list`)
  - 13개 Phase 3 매개변수 추가: `prnc_yd`, `dat_src_nm`, `ed_yd`, `reg_yd`, `expl_yd`, `dpa_yd`, `rsl_yd`, `curt`, `inq`, `rpl`, `itmno`, `cls`
  - 모든 순위 지정 및 검증 함수가 Phase 3 도구와 호환
  - 기존 Phase 1 & 2 도구에 대한 하위 호환성 완벽 유지
- **영향:**
  - 도구 개수 53% 증가 (15 → 23 도구)
  - API 커버리지 ~10%에서 ~15%로 증가
  - 법령연구 카테고리 133% 확장 (3 → 7 카테고리)
  - 모든 23개 도구 검증 완료 및 프로덕션 준비 완료

### v1.0.8 - 2025-11-13
**수정: 모든 도구에서 매개변수 타입 일관성 완성**

- **문제:** v1.0.2에서 7개 도구를 수정했지만 2개 추가 도구(`eflaw_josub`, `law_josub`)를 누락하여 동일한 매개변수가 도구마다 다른 타입을 가지는 불일치 발생
- **해결책:**
  - `eflaw_josub`, `law_josub`, `lnkLsOrdJo_search` 수정으로 `Union[str, int]` 허용
- **영향:** 100% 매개변수 타입 일관성 달성

### v1.0.7 - 2025-11-10
**수정: 검색 안정성 및 LLM 가이드 개선**

- 순위 지정 가져오기 제한을 50에서 100개로 증가
- `jo` 매개변수가 `Union[str, int]` 허용으로 자동 변환
- 도구 설명에 display 권장 사항 추가

### v1.0.6 - 2025-11-10
**개선: MCP 서버 품질 점수 향상 (Smithery.ai 최적화)**

- OC 설정 기본값을 "test"로 설정
- 모든 15개 도구에 도구 주석 추가
- 3개 MCP 프롬프트 구현: `search-korean-law`, `get-law-article`, `search-admin-rules`
- Smithery 품질 점수 47/100 → ~73/100 예상

### v1.0.5 - 2025-11-10
**수정: 순위 지정 전 더 많은 결과 가져오기로 순위 개선**

- 순위 활성화 시 `display < 50`이면 API에서 최대 50개 자동 가져오기
- 4개 검색 도구 모두 업데이트

### v1.0.4 - 2025-11-10
**기능: 검색 결과에 관련성 순위 추가**

- `ranking.py`, `parser.py` 모듈 추가
- 결과 재정렬: 정확한 일치 → 시작 일치 → 포함 → 기타

### v1.0.3 - 2025-11-10
**수정: 도구 설명에서 조문 번호 형식 명확화**

- XXXXXX = 앞 4자리(조문 번호) + 뒤 2자리(가지조문)
- 예시: "000200" (제2조), "002000" (제20조), "001502" (제15조의2)

### v1.0.2 - 2025-11-10
**수정: id/mst 매개변수에 문자열과 정수 모두 허용**

- 7개 도구 서명을 `Optional[Union[str, int]]`로 업데이트

### v1.0.1 - 2025-11-10
**수정: 모든 도구에서 JSON 형식 옵션 제거**

- law.go.kr API가 JSON을 지원하지 않음 (문서와 다름)
- 14개 도구 설명에서 JSON 옵션 제거

### v1.0.0 - 2025-11-10
**최초 릴리스**

- 한국 법령 정보 접근을 위한 15개 MCP 도구
- 6개 핵심 법령 API + 9개 확장 API
- Context 주입을 통한 세션 설정
- 100% 의미론적 검증
- Smithery 배포 준비 완료
