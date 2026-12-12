# UX and performance of tool-using / MCP agents (2025 to 2026-12-12)

Scope: (A) UI/UX of tool-using/MCP agents and (B) efficiency of agent tool calling. MCP benchmarks, tool retrieval over large tool sets, tool-description quality, and legal citation hallucination are deliberately excluded (another researcher covers them).

Evidence labels: **[peer-reviewed]** = accepted venue stated on the arXiv page or proceedings; **[preprint]** = arXiv only; **[vendor]** = company engineering blog/docs (self-reported, not independently verified); **[unconfirmed]** = seen only in a search snippet or secondary source, not checked against the primary text.

Research date: 2026-12-12. About 25 searches and fetches. Abstract pages were fetched for the main papers; full PDFs were not read, so where an abstract gives no numbers, none are reported.

---

## A1. Interactive UI in agent protocols (MCP Apps, Apps SDK, elicitation, HITL approval)

### Takeaway
Interactive UI is now part of the MCP standard: MCP Apps (tool → UI resource → sandboxed iframe) became the first official extension on 2026-01-26. In the 2026-07-28 spec, elicitation became a stateless "input_required, then retry" round trip. No peer-reviewed user study of MCP Apps or elicitation UX was found. The closest evidence is a preprint on consent fatigue (ConLeash).

### Cited Findings
- SEP-1865 (MCP Apps proposal) was published 2025-11-21 to standardize interactive UIs in MCP. It merges the community MCP-UI project with OpenAI's Apps SDK — [MCP blog, 2025-11-21](https://blog.modelcontextprotocol.io/posts/2025-11-21-mcp-apps/)
- MCP Apps was announced on 2026-01-26 as the first official MCP extension, described as production-ready. A tool points to a UI resource via metadata and the host renders it in a sandboxed iframe. The extension id is `io.modelcontextprotocol/ui` and it is opt-in. Launch clients were Claude (web and desktop) and Goose. Later secondary sources also list ChatGPT, VS Code Copilot, M365 Copilot and Cursor **[vendor; host list beyond Claude/Goose unconfirmed]** — [MCP blog, 2026-01-26](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/); [WorkOS](https://workos.com/blog/2026-01-27-mcp-apps); [Thoughtworks Radar](https://www.thoughtworks.com/en-au/radar/platforms/mcp-apps)
- MCP spec 2026-07-28 (previous major release: 2025-11-25) changes server-to-client requests. Server-initiated `elicitation/create`, `sampling/createMessage` and `roots/list` are replaced by Multi Round-Trip Requests (MRTR): the server returns `resultType: "input_required"` and the client retries the call with `inputResponses`. Roots, Sampling and Logging are deprecated, with at least 12 months of support. MCP Apps is listed under the new extensions framework, alongside Tasks and Enterprise Managed Authorization — [MCP blog, 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- Critics (WorkOS, Better Stack) argue that elicitation, sampling and roots "do not survive" a stateless transport in their old form — [WorkOS](https://workos.com/blog/mcp-stateless-spec-2026-07-28); [Better Stack](https://betterstack.com/community/guides/ai/mcp-stateless/)
- ConLeash (arXiv 2605.11360, **[preprint]**) targets consent fatigue in MCP tool use. Each user decision becomes a scoped, reusable permission rule. On a 984-trace benchmark it auto-permits 98.3% of benign invocations and catches 99.4% of escalations. It includes a within-subject user study (N=16) whose results we did not read — [arXiv 2605.11360](https://arxiv.org/pdf/2605.11360)
- arXiv 2605.24309 (**[preprint]**, position paper) found that all 21 production agent systems it analyzed keep a human in the security loop through approval, scope configuration or policy. It frames the design problem as cognitive burden versus security guarantees — [arXiv 2605.24309](https://arxiv.org/html/2605.24309v1)
- Practitioner claims that Claude Code users accept 93% of manual permission prompts, and that sandboxing cut prompts by 84%, are attributed to Anthropic **[unconfirmed: secondary source only]** — [Towards AI](https://pub.towardsai.net/human-in-the-loop-or-human-in-the-way-how-to-design-ai-agent-approvals-that-mean-something-67c5848a2437)

### Inferences
- The LexAgent desktop app can render LexLink results (case cards, statute comparison tables, amendment diffs) as MCP App UI resources instead of plain text. Because the iframe is sandboxed, the host must allow UI-resource rendering.
- If LexLink moves to the 2026-07-28 stateless spec, any "ask the user" step (for example, choosing between two cases with the same name) should use MRTR (`input_required`), not server-initiated elicitation.
- Read-only lookups (search, retrieval) should not need per-call approval; scoped, persistent rules are the documented way to avoid approval fatigue.

### Gaps
- No peer-reviewed user study of MCP Apps, Apps SDK or elicitation UX was found.
- The Claude Code "93% acceptance" figure was not found in a primary Anthropic source.

---

## A2. Trust, transparency, progress display, and over-reliance in agent tool use

### Takeaway
Showing intermediate steps raises perceived speed and trust, and lowers task load (CHI '26). But raw, verbose action traces do not help users catch errors: confidence rises while accuracy stays flat. LLM explanations can even increase inappropriate reliance. Progress display helps perception; error detection needs purpose-built verification UI.

### Cited Findings
- Kirmayr et al., "What Are You Doing? Effects of Intermediate Feedback from Agentic LLM In-Car Assistants During Multi-Step Processing", arXiv 2602.15569, submitted 2026-02-17 (v2 2026-03-03), **[peer-reviewed: CHI 2026]**. N=45, dual-task design. Feedback describing planned steps and intermediate results, compared with a silent final-only response, significantly improved perceived speed, trust and UX, and reduced task load. Participants wanted detailed feedback at first and less once they trusted the system. The abstract gives no effect sizes — [arXiv 2602.15569](https://arxiv.org/abs/2602.15569); [CHI '26 PDF](https://www.mmi.ifi.lmu.de/pubdb/publications/pub/kirmayr2026chi/kirmayr2026chi.pdf)
- Grunde-McLaughlin, Mozannar, Murad, Chen, Amershi, Fourney (Microsoft), "Overseeing Agents Without Constant Oversight", arXiv 2602.16844, 2026-02-18 **[preprint]**. Three user studies on a computer-use agent with QA tasks. Basic action traces were cumbersome and of limited use. A redesigned trace interface cut the time to find errors and raised confidence, but final accuracy did not meaningfully improve. Participants missed small but consequential errors in verbose step-by-step traces — [arXiv 2602.16844](https://arxiv.org/abs/2602.16844)
- arXiv 2603.11393, "To Believe or Not To Believe: Comparing Supporting Information Tools to Aid Human Judgments of AI Veracity" **[preprint; details from snippet only]**. LLM explanations fostered inappropriate reliance and trust, so participants were less likely to detect errors in a GenAI data-extraction task. The authors name biomedical and legal work as sectors where this matters — [arXiv 2603.11393](https://arxiv.org/pdf/2603.11393)
- arXiv 2604.20070, "Auditing and Controlling AI Agent Actions in Spreadsheets" **[preprint; snippet only]**. Showing agent steps improved users' ability to spot the agent's changes and raised reported trust — [arXiv 2604.20070](https://arxiv.org/pdf/2604.20070)
- He, Demartini, Gadiraju, "Plan-Then-Execute: user trust and team performance with LLM agents" **[peer-reviewed: CHI 2025; findings not retrieved]** — [TU Delft repository](https://repository.tudelft.nl/file/File_2ec586e0-3350-46b3-8a33-86d7f8c5041f)
- Microsoft Research, "Explaining Too Much? How LLM reasoning traces influence performance and metacognition" **[venue/numbers not retrieved]** — [MSR](https://www.microsoft.com/en-us/research/?p=1174705)

### Inferences
- A status line or progress UI ("searching cases → retrieving full text → checking against statute") is supported as a perceived-speed and trust lever. Let users collapse it as they gain experience, matching the "detailed early, less later" preference.
- Do not rely on a raw tool-call log as the verification mechanism. Surface the verification outcome per citation (verified / mismatch / not found) so errors are hard to miss.
- Avoid long LLM-written explanations of why a citation is correct. Show the retrieved source text instead, since explanations raised over-reliance in 2603.11393.

### Gaps
- No study of tool-call or progress display specifically with lawyers or doctors was found.
- Effect sizes for 2602.15569 and 2602.16844 were not in the abstracts; the full PDFs were not read.

---

## A3. Citation presentation and source verification UX

### Takeaway
Citations raise trust even when they are random, and checking them lowers trust. Citation layout changes how people verify: hover cards favor quick checks, and an aligned sidebar favors deeper synthesis as citation density rises. No study was found showing that a citation UI alone substantially raises error-catch rates.

### Cited Findings
- Ding et al., "Citations and Trust in LLM Generated Responses" **[peer-reviewed: AAAI 2025, published 2025-04-11]**. Including citations significantly raised self-reported trust even when the citations were random. Trust dropped significantly when participants checked the citations — [AAAI](https://ojs.aaai.org/index.php/AAAI/article/view/34550)
- He & Liu, "Seeing to Think? How Source Transparency Design Shapes Interactive Information Seeking and Evaluation in Conversational AI", arXiv 2601.14611, 2026-01-21 **[preprint]**. N=372 (a search snippet said 394; the abstract says 372), between-subjects comparison of Collapsible, Hover Card, Footer and Aligned Sidebar.
  - Interface design had limited effects on UX and perception measures, but did affect knowledge, interest and agreement change, as well as exploration and evidence integration.
  - Hover Card supported quick, on-demand verification.
  - Aligned Sidebar was associated with higher critical-thinking and synthesis scores as citation density increased.
  - The authors describe a trade-off between workflow fluency and reflective verification.
  - [arXiv 2601.14611](https://arxiv.org/abs/2601.14611)
- arXiv 2512.12207 **[preprint; snippet only]**. A within-subjects study with 26 creative professionals tested color-coded confidence indicators on inline quotes; the full result was not retrieved — [arXiv 2512.12207](https://arxiv.org/html/2512.12207)
- PaperTrail (26 researchers) **[snippet only, arXiv 2602.21045]**. Claim-level argument-grounding information was judged helpful, but it cluttered the interface and reduced usability compared with plain source citations — [arXiv 2602.21045](https://arxiv.org/pdf/2602.21045v1)
- A 2025 KAIST HCAI workshop pilot (N=6) studied verbalized uncertainty and citation match **[workshop, preliminary]** — [paper 29](https://xai.kaist.ac.kr/static/files/2025_hcai_workshop/paper_29.pdf)

### Inferences
- The mere presence of citations raises trust, so for a legal app a citation is only a positive signal after it has been machine-verified. Unverified citations need a visible "unverified" state rather than looking like verified ones.
- Two layouts fit two jobs: hover cards for quick checks while reading a draft, and an aligned sidebar with the source text for review mode.

### Gaps
- No experiment was found that measures error-catch rate with an "unverified" label in AI answers. This remains an open design question that LexAgent could test itself.

---

## A4. Legal-professional UX research and surveys

### Takeaway
Lawyers use GenAI widely for drafting and research but hold back on verification-critical work because of accuracy, confidentiality and liability concerns. They ask for auditable systems that keep professional judgment in the loop.

### Cited Findings
- Han, Zhang, Huang, Li, Liu, Guo, "Reimagining Legal Fact Verification with GenAI: Toward Effective Human-AI Collaboration", arXiv 2602.06305, 2026-02-06 (v2 2026-02-09) **[peer-reviewed: CHI 2026, DOI 10.1145/3772318.3791088]**. Semi-structured interviews with 18 (non-litigation) lawyers.
  - Lawyers use GenAI for low-risk work such as drafting and language polishing.
  - Use for fact verification is limited by "concerns over accuracy, confidentiality, and liability".
  - The authors call for auditable systems that balance efficiency with professional judgment and preserve accountability.
  - [arXiv 2602.06305](https://arxiv.org/abs/2602.06305)
- arXiv 2409.07871 **[peer-reviewed: CHI '25]**. Lay people (not lawyers) could tell LLM-written from lawyer-written legal advice but still preferred the LLM advice — [arXiv 2409.07871](https://arxiv.org/pdf/2409.07871v2)
- Thomson Reuters, Future of Professionals 2025 **[industry survey]**. Online survey of 2,275 professionals, Feb–Mar 2025. Among legal professionals using AI: 77% use it for document review, 74% for legal research, 74% for summarization and 59% for drafting briefs/memos. TR estimates about 240 hours freed per legal professional per year — [TR blog](https://legal.thomsonreuters.com/blog/how-ai-is-transforming-the-legal-profession/)
- TR 2025 GenAI in Professional Services report **[industry]**: 89% of law-firm respondents believe AI can be applied to their work, and 48% lack formal GenAI policies. Concerns center on accuracy and misinformation — [TR exec summary](https://legal.thomsonreuters.com/blog/genai-report-executive-summary-for-legal-professionals/)
- Clio Legal Trends 2025 **[industry]**. N=1,702 US legal professionals. 79% use AI (same as 2024). Only 40% use legal-specific AI, down from 58% in 2024 — [Clio](https://www.clio.com/resources/legal-trends/read-online/)

### Inferences
- Design priorities that follow from this: an audit trail (which source, which retrieval time, which version of the statute), local or confidential handling, and keeping the lawyer as the final decision-maker.

### Gaps
- No Korean-lawyer UX study was found.
- No quantitative study was found of how long lawyers spend verifying AI citations.

---

## A5. Latency perception, streaming and progressive disclosure

### Takeaway
Evidence on agent wait-time tolerance is thin. Intermediate feedback measurably improves perceived speed (A2). Controlled studies of time to first token (TTFT) show user behavior is fairly robust across 2–20 s latency and depends on task type, while pauses late in a response hurt satisfaction more. Streaming faster than people read adds nothing.

### Cited Findings
- Tan et al., "The Impact of Response Latency and Task Type on Human-LLM Interaction and Perception", arXiv 2604.06183 **[preprint]**. TTFT was varied across 2, 9 and 20 s on two knowledge-task types. Interaction behavior was largely robust to latency but varied by task type. The authors argue latency is a tunable design variable — [arXiv 2604.06183](https://arxiv.org/pdf/2604.06183)
- QoNext, arXiv 2509.21889 **[preprint]**. Tested pauses of 3, 5 and 7 s. A fast first token signals responsiveness, and pauses late in a response hurt satisfaction more — [arXiv 2509.21889](https://arxiv.org/pdf/2509.21889)
- Andes, arXiv 2404.16283 **[preprint, 2024; background]**. Separates the initial wait (TTFT) from the consumption phase. Delivering tokens faster than the user's reading speed brings no QoE benefit — [arXiv 2404.16283](https://arxiv.org/pdf/2404.16283)
- Kirmayr et al. (CHI '26): intermediate feedback improved perceived speed — [arXiv 2602.15569](https://arxiv.org/abs/2602.15569)

### Inferences
- For citation verification that takes several seconds, show partial results first (for example, the statute text as soon as it arrives, then a case-by-case verification status). Avoid a long silent gap late in the answer.

### Gaps
- No peer-reviewed study of acceptable wait times for multi-minute agent tasks was found. Blog claims (for example, "a 3 s stream feels faster than a 1 s batch") are not research evidence.

---

## B1. Parallel, asynchronous and speculative tool execution

### Takeaway
Running independent tool calls in parallel and executing likely next calls speculatively consistently cut end-to-end latency by about 12–50% in 2025–2026 preprints. Gains are largest when tool time is a large share of total latency.

### Cited Findings
- LLMCompiler, arXiv 2312.04511 **[peer-reviewed: ICML 2024; baseline]**. Up to 3.7× latency, 6.7× cost and about 9% accuracy improvement over ReAct. Up to 1.35× faster than OpenAI's native parallel function calling — [arXiv 2312.04511](https://arxiv.org/abs/2312.04511)
- PASTE, "Parallelizing Tool Execution and LLM Generation for Low-Latency Agent Serving", arXiv 2603.18897, v1 2026-03-19, v3 2026-06-16 **[preprint]**. Predicts tool calls from recurring patterns and pre-executes them in isolation until the LLM confirms. Average task completion time fell by 43.5% and observed tool latency by 1.8×. (A Microsoft Research page titled "Act While Thinking" and a search snippet gave 48.5%; the v3 abstract says 43.5%. Use 43.5%.) Tool execution is reported as 35–61% of total latency in representative agents **[that share figure is from a snippet]** — [arXiv 2603.18897](https://arxiv.org/abs/2603.18897); [MSR](https://www.microsoft.com/en-us/research/publication/act-while-thinking-accelerating-llm-agents-via-pattern-aware-speculative-tool-execution/)
- Other preprints **[all from abstract snippets, not verified]**:
  - AOSpec, arXiv 2608.00881: 11.8–32.5% end-to-end latency savings on Terminal-Bench — [arXiv](https://arxiv.org/pdf/2608.00881)
  - Speculate with Memory, arXiv 2607.12236: over 50% reduction on ALFWorld, versus about 28% for a stateless speculator — [arXiv](https://arxiv.org/pdf/2607.12236)
  - TomasuLLM, arXiv 2609.38201: out-of-order tool execution, 1.31× speedup on SWE-bench Verified and 1.35× on Terminal-Bench 2.0 — [arXiv](https://arxiv.org/pdf/2609.38201)
  - Speculative Macro Commit, arXiv 2609.03236: 18.59% latency reduction on a τ²-bench Telecom subset — [arXiv](https://arxiv.org/pdf/2609.03236)
  - ETA, arXiv 2611.23239: argues that overlapping tool calls has limited upside for reasoning-heavy agents, and exits reasoning early once the speculated call stabilizes — [arXiv](https://arxiv.org/pdf/2611.23239)
  - Dynamic Speculative Agent Planning, arXiv 2509.01920 — [arXiv](https://arxiv.org/pdf/2509.01920)
- Anthropic Programmatic Tool Calling: orchestration code can run independent calls in parallel (for example with `asyncio.gather`). Twenty or more tool calls in one code block remove 19 or more inference passes. No timing figures are given **[vendor, 2025-11-24]** — [Anthropic Engineering](https://www.anthropic.com/engineering/advanced-tool-use)

### Inferences
- Citation verification fits these patterns well. After an answer draft, the calls that look up each cited case or statute are independent, so they can run in parallel, either on the client or as a batch tool on the server. Predictable follow-ups (for example, fetching full text after a search hit) are candidates for speculative prefetch.

### Gaps
- Most 2026 speculative-execution results are unreviewed preprints and were checked only through abstracts or snippets.
- No study measured these techniques with a remote MCP server in the loop.

---

## B2. Caching: prompt caching with tools, tool-result caching, plan caching

### Takeaway
Prompt caching saves 41–80% cost and improves TTFT by 13–31% on long agent sessions, but only if the stable prefix (system prompt and tool definitions) is kept stable. Caching dynamic tool results can make latency worse. Plan caching saves about 50% cost and about 27% latency. MCP 2026-07-28 adds TTL and cache-scope hints for list/read responses.

### Cited Findings
- Lumer et al. (PwC), "Don't Break the Cache: An Evaluation of Prompt Caching for Long-Horizon Agentic Tasks", arXiv 2601.06007 **[preprint]**. OpenAI, Anthropic and Google, 4 models, DeepResearchBench, 10K-token system prompts.
  - Cost savings: 41–80% in v2 (45–80% in v1). TTFT improved 13–31%.
  - Caching the full context, including dynamic tool calls and results, can worsen latency because of cache writes for content that is never reused.
  - System-prompt-only caching was the most consistent.
  - The v2 ablation (500–50K token prompts, 3–50 tool calls) shows roughly linear benefits above the provider's minimum cache threshold.
  - [arXiv 2601.06007](https://arxiv.org/html/2601.06007v2)
- Anthropic docs: context editing (tool-result clearing) invalidates cached prompt prefixes because it changes the prompt structure **[vendor]** — [Claude docs, context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)
- Agentic Plan Caching, arXiv 2506.14852 (Stanford) **[peer-reviewed: NeurIPS 2025 per arXiv comments]**. Across 5 agent workloads: 50.31% cost savings and 27.28% latency savings at 96.61% of optimal accuracy. The authors argue standard context and semantic caching fall short when outputs depend on external data — [arXiv 2506.14852](https://arxiv.org/abs/2506.14852); [NeurIPS poster](https://nips.cc/virtual/2025/poster/116166)
- AgenticCache, arXiv 2604.24039 **[preprint, embodied agents]**: up to 86% latency reduction and 79% cost savings with GPT-5 on one benchmark, and about 97% average success across four benchmarks — [arXiv 2604.24039](https://arxiv.org/pdf/2604.24039)
- MCP 2026-07-28: `tools/list`, `prompts/list`, `resources/list` and `resources/read` responses carry `ttlMs` and `cacheScope` hints, and list results have a deterministic order — [MCP blog](https://blog.modelcontextprotocol.io/posts/2026-07-28/)

### Inferences
- Keep LexAgent's system prompt and the LexLink tool list byte-stable and ordered at the start of the prompt. The deterministic order in the 2026 spec helps here.
- Tool-result caching fits statute and case text: a case's full text is immutable, and a statute is immutable for a given effective date. Cache these on the LexLink server or client, not in the LLM prompt cache.

### Gaps
- No academic measurement of semantic caching for MCP tool results was found.

---

## B3. Token efficiency: code execution with MCP, output compression, context management

### Takeaway
Vendors report large token reductions when the model writes code that calls tools instead of passing intermediate results through context. The figures range from 37% on average to 98.7% in a best-case example. Server-side clearing of old tool results is the main context-management lever. All headline numbers are self-reported by vendors.

### Cited Findings
- Anthropic, "Code execution with MCP" (Nov 2025) **[vendor]**. Presents MCP servers as code APIs. A Google Drive → Salesforce workflow went from about 150,000 to about 2,000 tokens (98.7%) — a single best-case example. Running agent-written code needs sandboxing, resource limits and monitoring. Cloudflare reported similar results under the name "Code Mode" — [Anthropic Engineering](https://www.anthropic.com/engineering/code-execution-with-mcp); [Marktechpost, 2025-11-08](https://www.marktechpost.com/2025/11/08/anthropic-turns-mcp-agents-into-code-first-systems-with-code-execution-with-mcp-approach/)
- Anthropic, "Advanced tool use", 2025-11-24 **[vendor]**:
  - Programmatic Tool Calling: average tokens on complex research tasks fell from 43,588 to 27,297 (−37%). Internal knowledge retrieval accuracy went from 25.6% to 28.5%, and GIA from 46.5% to 51.2%. One example reduced 200 KB of raw data to 1 KB.
  - Tool Use Examples raised complex-parameter accuracy from 72% to 90%.
  - Tool Search (out of scope here, noted for completeness) cut tool-definition tokens by 85% (77K → 8.7K).
  - [Anthropic Engineering](https://www.anthropic.com/engineering/advanced-tool-use)
- Claude docs: Programmatic Tool Calling requires `code_execution_20260120` or later and reports an average 11% gain on agentic search benchmarks (BrowseComp, DeepSearchQA). Haiku 4.5 is not supported **[vendor; from search snippet]** — [Claude docs PTC](https://platform.claude.com/docs/en/agents-and-tools/tool-use/programmatic-tool-calling)
- Anthropic context editing (`clear_tool_uses_20250919`, beta header `context-management-2025-06-27`) clears the oldest tool results once input exceeds a threshold (default 100K tokens) **[vendor]**. An 84% token reduction on a 100-turn web-search eval, and a 39% performance gain when combined with the memory tool, are Anthropic self-reports seen only through secondary sources **[unconfirmed]** — [Claude docs](https://platform.claude.com/docs/en/build-with-claude/context-editing); [Towards AI](https://pub.towardsai.net/what-context-editing-actually-clears-and-what-it-costs-53f580a7e62e); [Anthropic, Effective context engineering](https://anthropic.com/engineering/effective-context-engineering-for-ai-agents)

### Inferences
- For LexLink, the server-side equivalent of programmatic calling is returning compact, structured results by default, with the full text available on request (LexLink's existing `sections="summary"` vs `"full"` pattern). Composite "chain" tools also avoid many model round trips.
- In long research sessions, clear old full-text case results once they have been verified, keeping only the verification verdict and a pointer. Note that this breaks the prompt cache (B2).

### Gaps
- No independent, peer-reviewed replication of the code-execution-with-MCP token savings was found.

---

## B4. Server/transport-side performance (stateless MCP, scaling, SSE vs streamable HTTP)

### Takeaway
The 2026-07-28 spec makes MCP stateless: there is no initialize handshake and no session id, so any instance behind a round-robin load balancer can serve any request. This removes sticky sessions and session stores but also drops stream resumability. No rigorous published latency benchmarks exist; only vendor testimonials do.

### Cited Findings
- 2026-07-28 spec (released 2026-07-28) **[official]**:
  - The `initialize`/`initialized` handshake and the `Mcp-Session-Id` header are retired. Each request carries its version, client identity and capabilities in `_meta`. An optional `server/discover` call fetches capabilities up front.
  - Streamable HTTP must send `Mcp-Method` and `Mcp-Name` headers, so gateways can route and meter without parsing the body.
  - The legacy HTTP+SSE transport is deprecated, with a one-year transition.
  - Tasks notifications move to `subscriptions/listen`.
  - For state, the recommended pattern is that a tool returns an explicit handle, which the model passes back.
  - [MCP blog](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- Secondary sources report that `Last-Event-ID` and SSE event IDs were removed, so a broken response stream loses the in-flight request, and that servers reject requests whose headers and body disagree (SEP-2243) **[unconfirmed against spec text]** — [WorkOS](https://workos.com/blog/mcp-stateless-spec-2026-07-28); [InfoQ, 2026-08](https://infoq.com/news/2026/08/mcp-stateless-gateway); [Google Developers Blog](https://developers.googleblog.com/scaling-ai-agent-infrastructure-with-the-mcp-stateless-updates/); [Cloudflare](https://blog.cloudflare.com/mcp-v2/)
- AAIF reports that SDKs in stateless mode can accept both 2025-era and 2026-era requests — [AAIF](https://aaif.io/blog/migrate-sessions-to-stateless-requests-with-mcp-2026-07-28)
- The only performance numbers found are partner testimonials **[vendor]**: Manufact SDK v2 package about 83% smaller and about 25% faster; Honeycomb reports nearly 20% of monthly interactive queries come from agents; about 0.5 billion monthly downloads across Tier 1 SDKs — [MCP blog](https://blog.modelcontextprotocol.io/posts/2026-07-28/)

### Inferences
- LexLink (one GCP VM behind ngrok) gains from statelessness mainly in simpler horizontal scaling and no session loss on restart. Because stream resumption is gone, long tools (full-research chains) should be short or task-based, so a dropped connection does not lose a long-running request.

### Gaps
- No academic or independent measurement of SSE vs streamable HTTP overhead, cold-start cost or connection reuse for MCP was found.

---

## B5. Small models, routing and fine-tuning for tool use

### Takeaway
Fine-tuned small models (0.35–3B) can beat older large-model baselines on tool-calling benchmarks. The recommended pattern is to route bounded or structured tool calls and verification steps to a small specialist and keep frontier models for hard reasoning. The evidence is benchmark-only and early.

### Cited Findings
- arXiv 2512.15943, "Small Language Models for Efficient Agentic Tool Calling", Dec 2025, revised Mar 2026 **[peer-reviewed workshop: AAAI 2026 workshop]**. A fine-tuned OPT-350M reached a 77.55% pass rate on ToolBench, versus ChatGPT-CoT 26.00%, ToolLLaMA-DFS 30.18% and ToolLLaMA-CoT 16.27%. These baselines are older, not current frontier models — [arXiv 2512.15943](https://arxiv.org/abs/2512.15943)
- TinyLLM, arXiv 2511.22138 **[preprint]**. On BFCL, 1–3B models clearly beat models under 1B. The best reached about 65.74% overall accuracy and 55.62% multi-turn accuracy with hybrid optimization — [arXiv 2511.22138](https://arxiv.org/pdf/2511.22138)
- "Verifying Tool-Using Agent Interventions: When Do Training and Runtime Controls Help?" **[NeurIPS 2026 listing; snippet only]**. SFT of Qwen2.5-1.5B produced a useful tool-calling specialist. The authors recommend routing bounded tool calls to a small specialist — [NeurIPS 2026](https://neurips.cc/virtual/2026/loc/sydney/173060)

### Inferences
- Deterministic steps such as extracting citation strings from a draft, normalizing them (case number, statute name and article), and checking exact matches are better done by rules or a small model, without involving the large model. The large model is then used only to judge semantic support between claim and source.

### Gaps
- No routing study specific to legal citation verification was found, and no head-to-head comparison of small and frontier models on current (2026) frontier baselines.
