# MCP tool-use quality and legal AI citation accuracy (research notes, collected 2026-12-12)

Scope: 2025 through 2026-12-12. Status labels: [preprint] = arXiv only, [peer-reviewed] = venue confirmed, [vendor] = company engineering blog (not peer-reviewed), [unconfirmed] = from search snippets or secondary sources and not checked against the primary text. Items from 2024 are included only as baselines and are marked as such.

## A1. MCP benchmarks: what they measure, best scores, failure modes

### Takeaway
Real-server MCP benchmarks put frontier models at roughly 40-60% task success on hard multi-step tasks. Harder tasks put them below 50%. The main failures are finding the right tool among many, wrong or invalid arguments (especially domain codes and IDs), and context that grows quickly across steps. Most failures in the newest benchmark are reasoning failures, not call-syntax failures.

### Cited Findings
- **MCP-Universe** (arXiv 2508.14704, submitted 2025-08-20, [preprint]). It has 231 tasks across 6 domains on 11 real MCP servers. Best overall scores: GPT-5 43.72%, Grok-4 33.33%, Claude-4.0-Sonnet 29.44%. The authors name a "long-context challenge": input tokens grow rapidly with the number of interaction steps. They also name an "unknown-tools challenge": agents are not familiar with how to use specific MCP servers. Enterprise agents such as Cursor did not beat a plain ReAct loop. — [arXiv 2508.14704](https://arxiv.org/abs/2508.14704)
- **MCPMark** (arXiv 2509.24002, Sept 2025, [preprint]). The best model, gpt-5-medium, reaches 52.56% pass@1 and 33.86% pass^4. Claude-sonnet-4 and o3 score below 30% pass@1 and below 15% pass^4. Tasks average 16.2 turns and 17.4 tool calls. The pass^4 gap shows run-to-run inconsistency. — [arXiv 2509.24002](https://arxiv.org/html/2509.24002) (numbers from search snippet; [unconfirmed] against full text)
- **MCP-Atlas** (arXiv 2602.00933, Feb 2026, Scale AI, [preprint]). It covers 36 real servers, 220 tools and 1,000 tasks. In v1, the top pass rates were Claude Opus 4.5 62.3%, Gemini 3 Pro 54.1% and GPT-5 44.5%. A later version reports up to 82.2% at a 0.75 claim-coverage threshold across 20 models. The two versions use different thresholds and are not comparable. 63.3% of diagnosed failures are "cognitive" (reasoning or planning) rather than tool-call errors. — [arXiv 2602.00933](https://arxiv.org/abs/2602.00933); [Scale PDF](https://static.scale.com/uploads/674f4cc7a74e35bcaae1c29a/MCP_Atlas.pdf) (from search snippet; [unconfirmed] in detail)
- **MCP-Bench** (arXiv 2508.20453, submitted 2025-08-28, Accenture and UC Berkeley, [peer-reviewed: ICLR 2026 poster]). It uses 28 live MCP servers and 250 tools, with tasks given as vague, fuzzy instructions. It scores tool-schema compliance, trajectory planning and task completion using rules plus an LLM judge, across 20 LLMs. Model-level scores were not retrieved. A third-party summary says weak models averaged about 17.3 rounds and more than 155 tool calls per task, against fewer than 40 calls for strong models ([unconfirmed]). — [arXiv 2508.20453](https://arxiv.org/abs/2508.20453v1); [ICLR 2026](https://iclr.cc/virtual/2026/poster/10008216)
- **LiveMCPBench** (arXiv 2508.01780, Aug 2025, [preprint]). It has 527 candidate tools. Failure breakdown: retrieval errors (right tool not found) 50%, tool-parameter errors 18.33%, query errors 13.33%, other (timeouts, giving up early) 18.33%. Claude-Sonnet-4 reached 78.95% success, and most models scored 30-50%. — [arXiv 2508.01780](https://arxiv.org/html/2508.01780v2) (from search snippet; [unconfirmed] in detail)
- **MCPToolBench++** (arXiv 2508.07575, Aug 2025, [preprint]). Parameter errors and API errors are the leading failure categories, each about 30-50% of failures, followed by empty results and session/runtime errors. The paper flags generating domain-specific codes and identifiers as a major challenge. In one case a server returned a success status while the body reported a parameter error. — [arXiv 2508.07575](https://arxiv.org/html/2508.07575v1) (from search snippet; [unconfirmed] in detail)
- MCP-RADAR and MCPEval were not checked in this pass (see Gaps).

### Inferences
- For a legal MCP server with code-like IDs (law serial numbers, article codes, case numbers), the most likely failures are retrieving the wrong tool and passing badly formatted IDs. This matches MCPToolBench++'s "domain codes/identifiers" finding.
- A server should never return success when the body contains an error. Errors should be machine-detectable (MCP `isError`) and actionable.
- Evaluation should report pass^k (consistency across repeated runs), not only pass@1, because MCPMark shows large gaps between the two.

### Gaps
- MCP-RADAR, MCPEval and MCP-AgentBench (arXiv 2509.09734; AAAI per an ojs.aaai.org listing, [unconfirmed]) were not examined.
- No MCP-Bench per-model numbers were retrieved.
- No 2026-H2 leaderboard snapshot for frontier models (e.g., Claude 4.5/5-series) was checked beyond MCP-Atlas v1.

## A2. Large tool sets: retrieval, dynamic loading, tool count vs accuracy, vendor "tool search"

### Takeaway
Loading every tool definition up front costs tens of thousands of tokens and lowers selection accuracy. Retrieval or deferred loading cuts token use by more than 50-85% and raises accuracy substantially. Anthropic's guidance is to use tool search above about 10 tools or 10K tokens of definitions, and to keep 3-5 core tools always loaded.

### Cited Findings
- **Anthropic "Advanced tool use"** (2025-11-24, [vendor]):
  - Tool Search Tool: 50+ MCP tools take about 72K tokens of definitions (up to 134K seen internally). Total context use falls from about 77K to about 8.7K tokens (-85%). The search tool itself costs about 500 tokens, and 3-5 discovered tools add about 3K.
  - Accuracy on internal MCP evals: Opus 4 rose from 49% to 74%, and Opus 4.5 from 79.5% to 88.1%.
  - When to use it: tool definitions above 10K tokens, 10 or more tools, or selection accuracy problems. It helps less with fewer than 10 tools, or when every tool is used in every session. Keep 3-5 most-used tools with `defer_loading: false`. A whole MCP server can be deferred while some tools stay loaded. Deferred tools do not break prompt caching.
  - Programmatic Tool Calling: average tokens fell from 43,588 to 27,297 (-37%). Internal knowledge retrieval rose from 25.6% to 28.5%, and GIA from 46.5% to 51.2%. In one example, 200KB+ of raw data became about 1KB in context.
  - Tool Use Examples (1-5 examples per tool): complex parameter handling rose from 72% to 90% on internal tests.
  - Source: [Anthropic Engineering](https://www.anthropic.com/engineering/advanced-tool-use)
- **Anthropic "Code execution with MCP"** (2025-11-04, Adam Jones and Conor Kelly, [vendor]):
  - Two named problems: tool definitions overload the context, and intermediate results pass through the model. A 2-hour transcript passed twice adds about 50K tokens.
  - Presenting tools as code files with progressive disclosure, and filtering data in the sandbox, cut one Drive-to-Salesforce workflow from about 150,000 to 2,000 tokens (98.7%).
  - Also suggested: a `search_tools` tool with adjustable detail levels.
  - Caveat: sandboxing and operational overhead.
  - Source: [Anthropic Engineering](https://www.anthropic.com/engineering/code-execution-with-mcp)
- **RAG-MCP** (arXiv 2505.03275, May 2025, Gan and Sun, [preprint]). The method retrieves the relevant MCPs from an external index before calling the LLM. It cuts prompt tokens by more than 50%. Reported selection accuracy is 43.13% against a 13.62% all-tools baseline (this figure is from secondary sources, [unconfirmed]). Retrieval precision degrades as the pool grows. — [arXiv 2505.03275](https://arxiv.org/abs/2505.03275)
- LiveMCPBench: with 527 tools, 50% of failures are retrieval failures, so the tool-search step is the main bottleneck at scale. — [arXiv 2508.01780](https://arxiv.org/html/2508.01780v2)
- Related, not examined in detail: Dynamic ReAct (arXiv 2509.20386) on scalable tool selection; ComplexMCP (arXiv 2605.10787); "Semantic Tool Discovery... Vector-Based MCP Tool Selection" (arXiv 2603.20313). — [Dynamic ReAct](https://arxiv.org/pdf/2509.20386), [ComplexMCP](https://arxiv.org/pdf/2605.10787), [2603.20313](https://arxiv.org/pdf/2603.20313)

### Inferences
- A server exposing about 60 tools, as LexLink does, is far above Anthropic's 10-tool / 10K-token threshold. It should (a) keep a small core set that is always loaded, (b) make the rest discoverable through deferral, tool search or policy-based exposure, and (c) carry tool descriptions with strong retrievable keywords, because retrieval is the first failure point.
- One-call "chain" tools resemble programmatic tool calling: they keep intermediate results out of context. Their benefit is largest when the steps are dependent and only aggregates are needed.

### Gaps
- No peer-reviewed study was found that gives a clean accuracy-versus-tool-count curve with a recommended maximum. Vendor thresholds (10 tools / 10K tokens) are the only concrete guidance found.
- OpenAI's equivalent guidance (e.g., tool-count recommendations) was not checked in this pass.

## A3. Tool description quality, smells, optimization, argument-format errors

### Takeaway
Almost all real MCP tool descriptions have quality defects ("smells"), and fixing them measurably improves tool selection and task success. The cost is more steps and tokens, and compact rewrites keep most of the benefit. Examples in descriptions sharply improve complex-parameter accuracy.

### Cited Findings
- **"MCP Tool Descriptions Are Smelly!"** (arXiv 2602.14878, Hasan, Li, Rajbahadur, Adams and Hassan; v1 2026-02-16, v3 2026-05-31; [preprint]).
  - Dataset: 856 tools across 103 servers. 97.1% of descriptions have at least one smell, and 56% fail to state their purpose clearly.
  - Augmented descriptions improved median task success by +5.85 percentage points and partial goal completion by +15.12%.
  - Costs: execution steps rose by +67.46%, and performance regressed in 16.67% of cases.
  - Compact variants with selected components kept reliability while cutting tokens.
  - Source: [arXiv 2602.14878](https://arxiv.org/abs/2602.14878)
- **"From Docs to Descriptions: Smell-Aware Evaluation of MCP Server Descriptions"** (arXiv 2602.18914, Wang et al., 2026-02-21, [preprint]).
  - Dataset: 10,831 MCP servers, judged on 4 dimensions (accuracy, functionality, information completeness, conciseness) covering 18 smell categories.
  - 73% of servers have repeated tool names. Incorrect parameter semantics and missing return descriptions are common; the authors call this a "code-first, description-last" pattern.
  - Mutation study: functionality fixes improved selection by +11.6% and accuracy fixes by +8.8% (both p<0.001).
  - In competition among equivalent servers, standard-compliant descriptions were selected 72% of the time against a 20% baseline.
  - Source: [arXiv 2602.18914](https://arxiv.org/abs/2602.18914v1)
- Anthropic Tool Use Examples: complex parameter accuracy rose from 72% to 90%. Examples matter most for nested structures, many optional parameters, or similar-looking tools. — [Anthropic](https://www.anthropic.com/engineering/advanced-tool-use)
- MCPToolBench++: generating domain-specific codes and IDs is a major parameter-error source. — [arXiv 2508.07575](https://arxiv.org/html/2508.07575v1)
- ToolGate (arXiv 2601.04688, [preprint], not examined in detail) proposes contract-grounded, verified tool execution. — [arXiv 2601.04688](https://arxiv.org/pdf/2601.04688)

### Inferences
- In descriptions, state the purpose first, then when to use the tool versus its sibling tools, the parameter semantics and format with an example, and what the tool returns. Avoid near-duplicate tool names (e.g., `law_*` vs `eflaw_*` must be clearly disambiguated).
- For ID or code arguments, accept natural forms and normalize them on the server, validate early, and return an error that includes a suggested corrected value. This targets the 18-30%+ of failures that are parameter errors. (This is a design inference; no paper directly measured "suggestion-in-error" effects.)
- Measure description changes with an eval. Augmentation regressed 16.67% of cases and increased steps.

### Gaps
- No study was found that directly quantifies enums, JSON-schema constraints or corrective error messages as separate interventions for MCP argument accuracy.
- Automatic description optimization papers beyond the "augmented descriptions" study were not examined.

## A4. Response size and token efficiency

### Takeaway
Large tool outputs inflate context step by step and pass through the model repeatedly. Agents almost never request page 2 of a paginated response, so whatever matters must be in the first chunk. Filtering or summarizing on the server or in code gives the largest token savings.

### Cited Findings
- **"Agents Don't Paginate: First-Chunk Selection for LLM Tool Responses"** (arXiv 2608.26130, Petrova, Mazniak and State, 2026-06-23, [preprint]).
  - In session logs from a public MCP middleware, the authors found no agent-initiated requests for a second chunk.
  - Probe on 500 SWE-bench Verified tasks with five models: a keyword scorer raised first-chunk precision@1 from 24.2% to 35.0% (+10.8 percentage points, p=3.9e-8), but downstream accuracy did not change (deltas under 3 points, not significant).
  - Conclusion: what drives accuracy is whether the right item is included in the first chunk, not its rank within it.
  - Source: [arXiv 2608.26130](https://arxiv.org/abs/2608.26130)
- **"Solving Context Window Overflow in AI Agents"** (arXiv 2511.22729, [preprint]). It proposes storing large tool outputs in runtime memory behind a path (a "mirrored tool") instead of truncating or summarizing them, which lose information. It estimates about 20.8M tokens across 50 runs for the conventional approach. — [arXiv 2511.22729](https://arxiv.org/html/2511.22729v1) (from search snippet; [unconfirmed])
- MCP-Universe: input tokens grow rapidly with interaction steps (the long-context challenge). — [arXiv 2508.14704](https://arxiv.org/abs/2508.14704)
- Anthropic: in-code filtering took 10,000 spreadsheet rows down to the 5 needed. 200KB+ of raw data became about 1KB in context. — [code execution](https://www.anthropic.com/engineering/code-execution-with-mcp), [advanced tool use](https://www.anthropic.com/engineering/advanced-tool-use)
- "Notation Matters: token-optimized formats in agentic systems" (arXiv 2605.29676, [preprint], not examined). — [arXiv 2605.29676](https://arxiv.org/pdf/2605.29676)

### Inferences
- Default to summary or section-level responses with an explicit option for full text, as LexLink's `sections="summary"` does. Put the most decision-relevant items first, and state the total count and how to get more, since agents will not page.
- For full judgment text, return a handle or section selector rather than inlining 100KB+ of text.

### Gaps
- No peer-reviewed measurement was found of accuracy versus tool-response size in MCP specifically.

## A5. Reliability: retries, errors, latency, parallel calls

### Takeaway
Evidence here is thin. Benchmarks report timeouts, empty results and runtime errors as a meaningful share of failures, and large run-to-run variance.

### Cited Findings
- LiveMCPBench: "other" errors (timeouts, giving up early) are 18.33% of failures. — [arXiv 2508.01780](https://arxiv.org/html/2508.01780v2)
- MCPToolBench++: empty results and session/runtime errors are top failure causes after parameter and API errors. A success status code was returned with an error body. — [arXiv 2508.07575](https://arxiv.org/html/2508.07575v1)
- MCPMark: pass@1 of 52.56% against pass^4 of 33.86% for the best model shows inconsistency across runs. — [arXiv 2509.24002](https://arxiv.org/html/2509.24002)
- Anthropic: running control flow such as loops, retries and error handling in code reduces latency and round trips. — [Anthropic](https://www.anthropic.com/engineering/code-execution-with-mcp)

### Gaps
- No academic study was found that quantifies retry policies or parallel tool calls in MCP settings.

## B1. Hallucinated citations in legal AI tools

### Takeaway
Even retrieval-grounded commercial legal research tools hallucinated in 17-33% of queries in the Stanford study (tools tested May 2024, published 2025). 2026 work shows that detecting citation errors is still hard: the best agentic detector reaches only about 55% F1.

### Cited Findings
- **Magesh et al., "Hallucination-Free? Assessing the Reliability of Leading AI Legal Research Tools"** ([peer-reviewed]: Journal of Empirical Legal Studies, 2025, 22 JELS 216; preprint arXiv 2405.20362, May 2024).
  - Lexis+ AI and Westlaw AI-Assisted Research / Ask Practical Law AI each hallucinate 17-33% of the time.
  - Lexis+ AI: about 65% accurate and 17% hallucinated. Westlaw AI-AR: about 42% accurate and 33% hallucinated. These per-tool figures come from secondary summaries ([unconfirmed]).
  - All tools did better than GPT-4. The tools were tested in May 2024.
  - Sources: [Wiley JELS](https://onlinelibrary.wiley.com/doi/full/10.1111/jels.12413); [arXiv 2405.20362](https://arxiv.org/abs/2405.20362)
- **"Who Checks the Citations? Benchmarking Legal Hallucination Detection" / LePhantomCite** (arXiv 2606.21155, Liu, Stammbach and Henderson; v1 2026-06-19, v3 2026-10-04; [preprint]).
  - Dataset: 1,300 brief excerpts with injected citation errors.
  - Best result: agentic GPT-5 with 84.4% recall and 55.0% F1, averaging 15.3 steps per excerpt.
  - All models struggle with subtle errors. Restricted database access limits verification.
  - The paper notes more than 1,000 court filings with fabricated citations, rising year over year. Citation hallucination rates across ChatGPT versions from late 2023 to late 2025 did not consistently fall (per search snippet).
  - Source: [arXiv 2606.21155](https://arxiv.org/abs/2606.21155)
- Other 2026 preprints, not examined in depth: [LegalCiteBench, arXiv 2605.10186](https://arxiv.org/pdf/2605.10186); [PARCEL claim-level support benchmark, arXiv 2610.10971](https://arxiv.org/pdf/2610.10971), which uses NY Court of Appeals 2024-25 and frames verification as NLI; ["Is this Citation on Point?", arXiv 2608.12571](https://arxiv.org/pdf/2608.12571), which reports that checkers are weakest on wrong pincites and content misrepresentation ([unconfirmed]); and a [position paper, arXiv 2609.17546](https://arxiv.org/html/2609.17546v1) proposing a hallucination taxonomy of existence, authority status, jurisdiction and temporality.

### Inferences
- Linking to a real source does not make an answer hallucination-free. Content misrepresentation and wrong pincites are the hard residual errors, so verification must compare the claimed proposition against the retrieved text, not just check that the citation exists.

### Gaps
- No 2025-2026 Stanford re-test of current Lexis or Westlaw versions was found.

## B2. Court sanctions trend (Charlotin database)

### Takeaway
Damien Charlotin's AI Hallucination Cases database passed about 2,200-2,400 decisions worldwide by late 2026, about two-thirds of them in the US. The quarterly rate may have plateaued in 2026.

### Cited Findings
- Live database page. A search snippet from about 2026-12-08 shows 2,417 cases ([unconfirmed]; the page changes continually). — [damiencharlotin.com/hallucinations](https://www.damiencharlotin.com/hallucinations/)
- Snapshots reported by secondary sources ([unconfirmed]):
  - 2,184 cases (1,492 US) as of 2026-10-12
  - 2,202 as of 2026-10-19
  - 2,305 (1,565 US) as of 2026-11-16
  - 2,028 as of 2026-09-09
  - Sources: [haqq.ai](https://www.haqq.ai/blog/ai-legal-hallucination-audit), [Inside Legal AI](https://www.insidelegalai.com/articles/2026-09-09-legal-ai-hallucination-database-2028-cases), [vaquill.ai](https://www.vaquill.ai/blog/hallucination-tracker-charlotin-risk-manager)
- One analysis reports about 460 decisions in Q1 2026 against 372 in Q3 2026, a modest decline or plateau. Recent quarters are still being filled in ([unconfirmed]). The database includes some matters where AI use was alleged but not confirmed. — [vaquill.ai](https://www.vaquill.ai/blog/hallucination-tracker-charlotin-risk-manager)

### Gaps
- No Korea-specific count was found. Exact December 2026 figures need a direct page check.

## B3. Benchmarks for legal retrieval and citation, including Korean

### Takeaway
Legal retrieval is far from solved. On CLERC (2024 baseline), zero-shot retrievers reach only 48.3% recall@1000. Korean benchmarks (KBL, KCL, TriBench-Ko) exist, and open models score near chance on the Korean bar exam portion of KBL.

### Cited Findings
- **LegalBench-RAG** (arXiv 2408.10343, Aug 2024, baseline, [preprint]). It has 6,858 query-answer pairs over about 79M characters and tests retrieval of exact legal passages. Recall numbers were not retrieved. — [arXiv 2408.10343](https://arxiv.org/abs/2408.10343)
- **CLERC** (arXiv 2406.17186, 2024 baseline; [peer-reviewed] per a later version, venue [unconfirmed]). It covers case-citation retrieval and analysis generation. Zero-shot retrievers reach 48.3% recall@1000. GPT-4o hallucinated the most while getting the highest ROUGE scores. — [arXiv 2406.17186](https://arxiv.org/pdf/2406.17186)
- **KBL** (arXiv 2410.08731; [peer-reviewed] Findings of EMNLP 2024, baseline). It has 7 knowledge tasks (510 examples), 4 reasoning tasks (288) and the Korean bar exam (2,510 examples across 53 tasks). Open-source models scored near the 20-25% random baseline on the bar exam portion. — [ACL Anthology](https://aclanthology.org/2024.findings-emnlp.319.pdf)
- **KCL, Korean Canonical Legal Benchmark** (arXiv 2512.24572, Dec 2025, v2 Jan 2026, [preprint]). It provides question-level supporting precedents to separate reasoning from memorized knowledge. KCL-MCQA uses 2024-2025 bar exam items, and KCL-Essay is scored with a rubric-based LLM judge. — [arXiv 2512.24572](https://arxiv.org/html/2512.24572v1)
- **TriBench-Ko** (arXiv 2605.03792, 2026, [preprint]): LLM deployment risks in Korean judicial workflows. — [arXiv 2605.03792](https://arxiv.org/html/2605.03792v1). **CALRK-Bench** (arXiv 2603.26332, [preprint]): context-aware Korean legal reasoning; details not retrieved. — [arXiv 2603.26332](https://arxiv.org/pdf/2603.26332)
- LRAGE (arXiv 2504.01840, [preprint]) is a legal RAG evaluation tool that covers Korean data. — [arXiv 2504.01840](https://arxiv.org/html/2504.01840v1)

### Gaps
- KCL and TriBench-Ko model scores were not retrieved.
- LBox Open (2022) was not rechecked.
- No Korean benchmark specifically for citation existence or accuracy was found.

## B4. Citation verification methods: grounding, negative treatment, temporal versioning

### Takeaway
Verification needs separate checks for existence, the content-to-claim match (pincite), authority status (overruled or changed) and temporal validity (the law version in force on the relevant date). LLMs are weak at open-ended recall of overruling relationships but much better at closed-form verification when given the text.

### Cited Findings
- **"Do LLMs Truly 'Understand' When a Precedent Is Overruled?"** (arXiv 2510.20941, Oct 2025, [preprint]). It uses 236 US Supreme Court overruling pairs from 1789 to 2025. Models often invent cases absent from the opinion and do poorly on open-ended "which case was overruled" questions, but much better on reversed, closed-form verification. — [arXiv 2510.20941](https://arxiv.org/html/2510.20941)
- **Position paper on legal warrant** (arXiv 2609.17546, 2026, [preprint]). It argues that hallucination should be scored by failure type: existence, authority status, jurisdiction, and temporality (overruled, amended or stayed). It cites LegalHalBench (1,988 Chinese legal QA items) and CitaLaw as resources. — [arXiv 2609.17546](https://arxiv.org/html/2609.17546v1)
- PARCEL (arXiv 2610.10971) treats claim-support verification as zero-shot NLI against the cited authority. — [arXiv 2610.10971](https://arxiv.org/pdf/2610.10971)
- LePhantomCite: agentic verification works best but is expensive (15.3 steps per excerpt) and is limited by database access. — [arXiv 2606.21155](https://arxiv.org/abs/2606.21155)
- "Fenced Citation-Context Retrieval for Case Law: Temporal Leakage..." (arXiv 2607.17142, [preprint], not examined) addresses temporal leakage in case-law retrieval. — [arXiv 2607.17142](https://arxiv.org/pdf/2607.17142)

### Inferences
- For a Korean legal MCP, this maps to the following checks:
  - Existence: resolve the case or law ID with a service lookup.
  - Proposition match: fetch the summary or full text and compare it with the claim.
  - Authority status: check reference-case "(변경)" markers and later en banc changes.
  - Temporality: an as-of-date law version lookup (e.g., `law_as_of`, amendment diffs).
- Give the model closed-form verification tools ("does case X hold Y?" with text supplied) rather than relying on recall, because closed-form verification is where LLMs perform well.

### Gaps
- No Korean-specific study was found on verifying overruled precedents or amended statutes.
- No study was found that measures the accuracy gain from as-of-date statute versioning.

---
Not covered in this pass: MCP-RADAR, MCPEval, OpenAI tool-search/tool-count guidance, MCP-Bench per-model scores, LegalBench-RAG recall numbers. Several numbers above come from search snippets and are marked [unconfirmed]. Check them against the primary PDFs before external use.
