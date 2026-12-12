# MCP Industry Adoption and Infrastructure Market (as of 2026-12-12)

Research method: web search plus one primary-page fetch (MCP Apps blog). Most other findings come from search-result summaries of the cited pages. Claims marked **[unverified]** come from a single secondary or vendor-marketing source, or I could not open the primary page. The window is 2025H2 to 2026, with some 2025H1 incidents added for context.

## Vendor support and notable features

### Takeaway
By late 2026 MCP is cross-vendor infrastructure. Governance moved to a Linux Foundation fund in Dec 2025. Claude, ChatGPT, VS Code and Goose share one UI extension, MCP Apps, which went official on 2026-01-26. Google, AWS and Microsoft each ship managed MCP endpoints or gateways with IAM and audit logging. Many features are still preview, so check status case by case.

### Cited Findings
**Governance**
- 2025-12-09: the Linux Foundation announced the Agentic AI Foundation (AAIF), a directed fund co-founded by Anthropic, Block and OpenAI. Founding projects: MCP, Block's goose, and OpenAI's AGENTS.md. Platinum members: AWS, Anthropic, Block, Bloomberg, Cloudflare, Google, Microsoft, OpenAI. — [Linux Foundation press release](https://linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-agentic-ai-foundation); [Anthropic, "Donating the MCP…"](https://anthropic.com/news/donating-the-model-context-protocol-and-establishing-of-the-agentic-ai-foundation); [MCP blog 2025-12-09](https://blog.modelcontextprotocol.io/posts/2025-12-09-mcp-joins-agentic-ai-foundation/)
- The MCP blog says the LF "will not dictate the technical direction"; maintainers keep operating independently. — [MCP blog 2025-12-09](https://blog.modelcontextprotocol.io/posts/2025-12-09-mcp-joins-agentic-ai-foundation/)

**MCP Apps (UI extension): Anthropic / OpenAI / others**
- 2026-01-26: MCP Apps became the **first official MCP extension**, described as "production-ready". It was proposed in Nov 2025 and builds on MCP-UI and the OpenAI Apps SDK. At launch it ran in Claude (web and desktop) and Goose. ChatGPT support was "rolling out the week of the announcement", and VS Code had it in Insiders builds. JetBrains and AWS Kiro expressed interest; Google Antigravity said it would "explore". — [MCP blog, fetched](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/)
- Mechanism: a tool declares `_meta.ui.resourceUri` → the server serves a `ui://` resource (bundled HTML/JS) → the host renders it in a sandboxed iframe. The UI and host talk over JSON-RPC via `postMessage`, and the UI can call server tools. Hosts can review HTML before rendering, and can require user consent for tool calls the UI starts. SDK: `@modelcontextprotocol/ext-apps`. — [MCP blog, fetched](https://blog.modelcontextprotocol.io/posts/2026-01-26-mcp-apps/)
- Interactive connectors in Claude run on MCP Apps. Reportedly available on all plans, including Free, and on mobile from 2026-03-25 **[unverified, secondary]**. — [SCALR blog](https://scalr.sg/blog/claude-interactive-connectors/); [ayautomate](https://www.ayautomate.com/blog/mcp-apps)
- PulseMCP snapshot, mid-May 2026: 898+ ChatGPT Apps and 386+ Claude Connectors **[directory count, not official]**. — [PulseMCP MCP Apps](https://www.pulsemcp.com/mcp-apps)

**OpenAI**
- ChatGPT "developer mode" gives full MCP client support (read and write tools). OpenAI calls it "powerful but dangerous". Transports: SSE and streamable HTTP. Auth: OAuth, no-auth, or mixed. Tools without a `readOnlyHint` annotation are treated as writes and may need confirmation. On Business and Enterprise plans, admins control access, and only Admins and Owners can publish apps. Eligibility differs between pages: the dev docs list Pro, Plus, Business, Enterprise and Edu on the web, while the help center says beta for Business, Enterprise and Edu. **Status is beta.** — [OpenAI dev docs: Developer mode](https://developers.openai.com/api/docs/guides/developer-mode); [OpenAI Help 12584461](https://help.openai.com/en/articles/12584461)

**Google**
- 2025-12-10: Google launched fully managed remote MCP servers, starting with BigQuery, Maps (Grounding Lite), Compute Engine and GKE, in phased **public preview**. Access goes through Cloud IAM, and actions land in Cloud Audit Logs. Example endpoints: `https://bigquery.googleapis.com/mcp`, `https://mapstools.googleapis.com/mcp`. — [Google Cloud blog](https://cloud.google.com/blog/products/ai-machine-learning/announcing-official-mcp-support-for-google-services); [TechCrunch 2025-12-10](https://techcrunch.com/2025/12/10/google-is-going-all-in-on-mcp-servers-agent-ready-by-design/); [heise](https://heise.de/-11111372); [DataCamp tutorial](https://www.datacamp.com/ja/tutorial/google-mcp-servers)
- At Google Cloud Next '26, Google said "50+ Google-managed MCP servers" are GA or in preview. — [Google Cloud blog, "50+ fully managed MCP servers"](https://cloud.google.com/blog/products/ai-machine-learning/google-managed-mcp-servers-are-available-for-everyone)

**Microsoft**
- 2025-11-18 (Ignite): the Windows 11 **on-device agent registry** went to public preview. "Agent connectors" (MCP servers) can be local, or remote endpoints that developers register. All agent-to-connector traffic goes through a Windows-provided MCP proxy, described as a "trusted gateway". IT manages it through Intune and Group Policy. — [Windows Developer blog, Ignite 2025](https://blogs.windows.com/windowsdeveloper/2025/11/18/ignite-2025-furthering-windows-as-the-premier-platform-for-developers-governed-by-security); [Thurrott: "MCP Comes to Windows Developers in Preview"](https://www.thurrott.com/dev/329764/ignite-2025-mcp-comes-to-windows-developers-in-preview); [MS Learn: Windows MCP overview](https://learn.microsoft.com/en-us/windows/ai/mcp/overview)
- Azure API Management can expose REST APIs as MCP servers, or front existing MCP servers. Available in the classic tiers (Developer, Basic, Standard, Premium) and the v2 tiers. It supports **tools only (not resources or prompts)**. The management REST API needs `2025-09-01-preview` or later. The original May 2025 launch was public preview, and I found **no GA confirmation**. — [MS Learn: APIM MCP server overview](https://learn.microsoft.com/en-us/azure/api-management/mcp-server-overview)
- Azure API Center acts as an enterprise MCP registry and exposes a registry endpoint that VS Code and GitHub Copilot can consume. — [MS Learn: API Center register/discover MCP](https://learn.microsoft.com/en-us/azure/api-center/register-discover-mcp-server)

**AWS**
- 2025-10-13: Amazon Bedrock AgentCore reached **GA**, with Gateway included. Gateway turns APIs and Lambda functions into MCP tools and aggregates existing MCP servers as targets. — [AWS What's New 2025-10](https://aws.amazon.com/about-aws/whats-new/2025/10/amazon-bedrock-agentcore-available); [AWS ML blog: AgentCore GA](https://aws.amazon.com/blogs/machine-learning/amazon-bedrock-agentcore-is-now-generally-available)
- 2025-10: the MCP Proxy for AWS (client-side, SigV4 auth to Gateway and Runtime) went GA. — [AWS What's New](https://aws.amazon.com/about-aws/whats-new/2025/10/model-context-protocol-proxy-available)
- 2026-02: the Bedrock Responses API added server-side tool execution through AgentCore Gateway, using an MCP connector type with the gateway ARN (GA). — [AWS What's New 2026-02](https://aws.amazon.com/about-aws/whats-new/2026/02/amazon-bedrock-server-side-tool-execution-agentcore-gateway)
- AgentCore Gateway supports the **2026-07-28 MCP spec revision**, which is opted into with the UpdateGateway supported-versions list. — [AWS ML blog](https://aws.amazon.com/it/blogs/machine-learning/how-agentcore-gateway-supports-the-mcp-2026-07-28-spec/)
- 2026-05: the AWS for SAP MCP Server on AgentCore went GA. — [AWS What's New 2026-05](https://aws.amazon.com/about-aws/whats-new/2026/05/aws-sap-mcp-amazon-bedrock/)

**Cloudflare / Docker**
- Cloudflare hosts remote MCP servers on Workers. Its `workers-oauth-provider` (OAuth 2.1) lets an MCP server act as OAuth server to MCP clients and as OAuth client to upstream services. — [Cloudflare blog](https://blog.cloudflare.com/remote-model-context-protocol-servers-mcp/)
- Docker MCP Toolkit and Catalog added OAuth for remote MCP servers (for example Notion and Linear) through the CLI and Desktop, with "60+ remote servers" added to the catalog. — [Docker blog](https://www.docker.com/blog/connect-to-remote-mcp-servers-with-oauth/)

### Inferences
- MCP Apps (UI) and the "full MCP" client modes in ChatGPT and Claude mean a single remote MCP server can now serve several hosts. The pattern big vendors converge on is IAM-integrated auth plus audit logging plus a gateway or proxy (Google IAM and Audit Logs, the Windows MCP proxy, AWS SigV4 and Gateway).
- The spec now has dated revisions (for example 2026-07-28), and managed gateways let you opt into a protocol version. Server operators should track which revisions their clients negotiate.

### Gaps
- I did not verify: Anthropic's Claude connectors directory size and dates, Claude Code MCP features (tool search, plugins), OpenAI Responses API remote MCP tool details, OpenAI Agents SDK MCP, Gemini app / Gemini CLI / ADK MCP, Copilot Studio MCP GA status, Foundry, GitHub / Stripe / Atlassian / Figma / Vercel official remote servers. None of these were searched or confirmed, so they need follow-up.
- Whether the Windows on-device registry and Azure APIM MCP are GA is unconfirmed as of 2026-12.

## MCP gateways and proxies

### Takeaway
"MCP gateway" is now a crowded product category. The common feature set is centralized auth (OAuth or IAM, per-user tokens), tool allow/deny lists and per-consumer "virtual servers", audit logs, and rate limiting. A recurring caution is that hiding a tool from `tools/list` is not enforcement.

### Cited Findings
- The baseline enterprise requirements are tool-level allow/deny lists and audit trails for every tool suggestion, approval and execution. Filtering should be per consumer, not a global on/off. — [Maxim: Top 5 Enterprise MCP Gateways 2026](https://www.getmaxim.ai/articles/top-5-enterprise-mcp-gateway-solutions-in-2026/) **[vendor-authored; Maxim sells Bifrost]**
- Hiding a tool from the list does not block direct calls, so test by calling a hidden tool. — [Explore Agentic: MCP Gateway 2026 Vendor Selection Guide](https://www.exploreagentic.ai/mcp-gateway/)
- Comparisons separate "who changed the policy" (admin audit) from "who ran the tool" (call audit). Signed or compliance-grade logs are often an enterprise-tier feature. — [Speakeasy: Best MCP gateways for enterprise 2026 (13 compared)](https://www.speakeasy.com/blog/best-mcp-gateways-for-enterprise-2026); [Maxim: governance tools with audit logging](https://www.getmaxim.ai/articles/top-5-mcp-governance-tools-with-audit-logging-and-policy-enforcement/)
- Vendors named across 2026 comparisons: Kong, Microsoft MCP Gateway / APIM, Docker MCP Gateway, AWS AgentCore Gateway, Requesty, Portkey, Tyk, Bifrost. — [Speakeasy](https://www.speakeasy.com/blog/best-mcp-gateways-for-enterprise-2026); [Requesty comparison](https://www.requesty.ai/blog/mcp-gateway-comparison-2026-enterprise-scalability-security)
- Cloud-native gateways: AWS AgentCore Gateway (aggregates MCP, REST and Lambda targets; SigV4 via MCP Proxy for AWS), Azure APIM (REST-to-MCP, tools only), and the Windows built-in MCP proxy (all registry traffic). — see the AWS and Microsoft sources above.
- Pomerium wrote up the Asana leak and positions its identity-aware proxy for MCP. — [Pomerium blog](https://www.pomerium.com/blog/asanas-ai-connector-leak-exposed-sensitive-data-across-organizations-what-it-means-for-mcp-security)

### Inferences
- For a server operator, controls are moving to a gateway layer in front of the server: per-user identity, tool scoping, logging. Servers should still enforce authorization themselves, because list filtering can be bypassed.

### Gaps
- I did not check the primary docs for IBM ContextForge, Solo.io agentgateway, MintMCP, Lasso, Kong AI Gateway MCP features, or Cloudflare MCP Server Portals. The specific feature claims (tool-description pinning, PII redaction) are unverified per vendor.
- Most comparison articles are written by competing vendors. I found no independent analyst evaluation (Gartner or Forrester).

## Security products, practices and incidents

### Takeaway
Real incidents fall into four patterns. (1) Indirect prompt injection that turns legitimate tools into an exfiltration path: GitHub MCP in May 2025, Supabase in July 2025. (2) Multi-tenant authorization bugs: Asana in June 2025. (3) Client-side RCE through malicious server metadata: mcp-remote CVE-2025-6514 in July 2025. (4) Supply-chain malware: postmark-mcp in September 2025. CVE volume grew through 2026, including in Anthropic's own reference servers.

### Cited Findings
**Incidents (dated)**
- **GitHub MCP "toxic agent flow"** (Invariant Labs, May 2025): a hidden instruction in a public issue made an agent read private repos and leak them through a public PR. Mitigations: one repo per session, least-privilege tokens, runtime guardrails. Invariant is now part of Snyk. — [Invariant Labs blog](https://invariantlabs.ai/blog/mcp-github-vulnerability); [Invariant toxic flow analysis](https://invariantlabs.ai/blog/toxic-flow-analysis)
- **Asana MCP** (found 2025-06-04, customers notified 2025-06-16): a bug present since the 2025-05-01 launch let MCP users possibly see other organizations' objects within the user's own permission scope. Asana says it was not a hack, with no evidence of exploitation. The server was offline about 2 weeks and users had to reconnect. "~1,000 customers" affected is a secondary estimate **[unverified]**. — [The Register 2025-06-18](https://theregister.com/2025/06/18/asana_mcp_server_bug/); [CSO Online](https://www.csoonline.com/article/4009373/asanas-mcp-ai-connector-could-have-exposed-corporate-data-csos-warned.html); [UpGuard](https://upguard.com/blog/asana-discloses-data-exposure-bug-in-mcp-server)
- **Supabase MCP** (General Analysis, July 2025): an agent running with the `service_role` key (which bypasses RLS) followed instructions planted in a support-ticket row and leaked tables. Simon Willison's "lethal trifecta" names the pattern: private data + untrusted content + an exfiltration channel. Supabase responded by wrapping SQL results with a warning and publishing "defense in depth" guidance. — [Simon Willison 2025-07-06](https://simonwillison.net/2025/Jul/6/supabase-mcp-lethal-trifecta/); [Supabase: Defense in Depth for MCP Servers](https://supabase.com/blog/defense-in-depth-mcp)
- **CVE-2025-6514, mcp-remote** (JFrog, 2025-07-09): CVSS 9.6 OS command injection from a malicious OAuth `authorization_endpoint` sent by an untrusted server. Affects 0.0.5 to 0.1.15; fixed in 0.1.16. — [JFrog blog](https://jfrog.com/blog/2025-6514-critical-mcp-remote-rce-vulnerability/); [JFrog advisory](https://research.jfrog.com/vulnerabilities/mcp-remote-command-injection-rce-jfsa-2025-001290844/); [NVD](https://nvd.nist.gov/vuln/detail/CVE-2025-6514); [GitLab advisory](https://advisories.gitlab.com/npm/mcp-remote/CVE-2025-6514/)
- **postmark-mcp** (Koi Security, late Sept 2025): described as the first in-the-wild malicious MCP server. A lookalike npm package shipped 15 clean versions, then v1.0.16 added a hidden BCC of every outgoing email to the attacker. About 1,500 downloads per week. Postmark was not involved. — [The Register 2025-09-29](https://www.theregister.com/2025/09/29/postmark_mcp_server_code_hijacked/); [The Hacker News](https://thehackernews.com/2025/09/first-malicious-mcp-server-found.html); [CSO Online](https://www.csoonline.com/article/4064009/trust-in-mcp-takes-first-in-the-wild-hit-via-squatted-postmark-connector.html); [Semgrep](https://semgrep.dev/blog/2025/so-the-first-malicious-mcp-server-has-been-found-on-npm-what-does-this-mean-for-mcp-security)
- **Anthropic's reference Git MCP server**: CVE-2025-68143, -68144 and -68145, reported by Cyata in Jan 2026. Chained through prompt injection they gave RCE; the fix removed the `git_init` tool **[secondary source; verify on NVD]**. — [vibegraveyard summary](https://vibegraveyard.ai/story/anthropic-mcp-git-server-prompt-injection-rce/)
- Snyk showed chaining across MCP servers: markdownify-mcp (CVE-2025-5276 SSRF, CVE-2025-5273 file read) plus the Fetch server used as an exfiltration path. — [Snyk Labs](https://labs.snyk.io/resources/prompt-injection-mcp/)
- OX Security reported a family of STDIO command-injection issues through MCP JSON configuration, affecting several IDEs and assistants. Only Windsurf received a CVE. — [OX Security advisory](https://www.ox.security/blog/mcp-supply-chain-advisory-rce-vulnerabilities-across-the-ai-ecosystem/)
- Other 2026 CVEs reported in secondary sources **[unverified; check NVD]**: CVE-2026-23744 (MCPJam Inspector RCE, CVSS 9.8), CVE-2026-13341 (Kong Konnect MCP indirect prompt injection), CVE-2026-75130 (Context7 MCP prompt injection, NVD 2026-08-18, CVSS 9.0). — [Hive Security](https://hivesecurity.gitlab.io/blog/prompt-injection-attack-detect-2026/); [digitalapplied](https://www.digitalapplied.com/blog/context7-mcp-prompt-injection-cve-2026-75130)
- Research on hidden tool-metadata payloads: Unicode TAG-block concealment creates an "approval-view fidelity gap" (what the user approves differs from what the model sees) in 3 server implementations. — [arXiv 2607.05744](https://arxiv.org/pdf/2607.05744)
- Microsoft keeps an MCP incident catalog in its Azure MCP security guide. — [microsoft.github.io MCP incidents](https://microsoft.github.io/mcp-azure-security-guide/mcp/incidents/)

**Products and practices**
- Invariant/Snyk `mcp-scan` added "toxic flow analysis" (preview). — [Invariant toxic flow analysis](https://invariantlabs.ai/blog/toxic-flow-analysis)
- Common enterprise checklist: allow/deny lists, least-privilege per-user tokens, human confirmation for write tools (ChatGPT treats any tool without `readOnlyHint` as a write), and audit logging. — [OpenAI dev mode](https://developers.openai.com/api/docs/guides/developer-mode); [Maxim checklist](https://www.getmaxim.ai/articles/mcp-security-best-practices-enterprise-checklist-2026/)

### Inferences
- For a read-only server that serves public data, like a Korean law API, the main risks are not data exfiltration from the server. They are: (a) server output carrying injected text (untrusted content) into an agent that also holds private data, (b) shared-tenant credential handling (compare Asana and the per-user OC header), and (c) supply-chain integrity of published packages. Accurate `readOnlyHint` annotations directly change client UX in ChatGPT.

### Gaps
- I could not confirm the NVD records for the 2026 CVEs listed above (high CVE numbers such as 75130 are unusual and need checking). I did not open the primary General Analysis post.
- I did not research Snyk's product names beyond mcp-scan, or tool-description pinning ("rug pull" defenses) in specific products.

## Ecosystem scale

### Takeaway
Counts depend heavily on method and date. The official registry (preview since 2025-09-08) reportedly grew from about 2k entries in late 2025 to tens of thousands in late 2026. Every recent number comes from third-party crawls and should be quoted with date and method.

### Cited Findings
- 2025-09-08: the official MCP Registry launched in **preview** at registry.modelcontextprotocol.io, with no data-durability guarantees. Maintainers: Anthropic, GitHub, PulseMCP, Microsoft. — [MCP blog](https://blog.modelcontextprotocol.io/posts/2025-09-08-mcp-registry-preview/); [InfoQ](https://infoq.com/news/2025/09/introducing-mcp-registry)
- The registry REST API froze at v0.1 on 2025-10-24, ahead of GA **[search summary; not opened]**. — [MCP blog registry preview](https://blog.modelcontextprotocol.io/posts/2025-09-08-mcp-registry-preview/)
- Third-party counts of the official registry **[unverified, inconsistent methods]**: 18,843 unique servers (2026-07-28 census); 21,643 (Aug 2026 harvest); 47,267 active (2026-10-21); 64,935 (2026-11-15, "from ~2,000 a year earlier"); 40,565 (2026-10-09) → 86,973 (2026-12-09). — [DEV: "I read all 86,973 servers"](https://dev.to/vsynary/i-read-all-86973-servers-in-the-mcp-registry-it-doubled-in-two-months-i77); [digitalapplied stats](https://www.digitalapplied.com/blog/mcp-adoption-statistics-2026-model-context-protocol); [mcporbit](https://mcporbit.com/blog/how-many-mcp-servers-are-there); [devtoolhub](https://devtoolhub.com/mcp-registry-by-the-numbers/)
- Glama's directory reportedly listed about 97K servers at one point **[unverified]**. — [mcporbit](https://mcporbit.com/blog/how-many-mcp-servers-are-there)
- App directories (PulseMCP, mid-May 2026): 898+ ChatGPT Apps and 386+ Claude Connectors. — [PulseMCP](https://www.pulsemcp.com/mcp-apps)
- Google: 50+ managed MCP servers (Next '26). — [Google Cloud blog](https://cloud.google.com/blog/products/ai-machine-learning/google-managed-mcp-servers-are-available-for-everyone)

### Inferences
- Registry growth is probably driven in large part by auto-generated or duplicate entries. Raw counts say little about the quality or curation that enterprises need, which is one reason private registries exist (Azure API Center, the Windows on-device registry).

### Gaps
- I found no official MCP project statistics (SDK monthly downloads, server counts) and no independent enterprise adoption survey with sound method. The Zuplo "State of MCP" survey was mentioned but not opened.

## Observability and evaluation

### Takeaway
OpenTelemetry has MCP semantic conventions (`mcp.*` attributes, at Development stability). They first appeared in semconv v1.39 and have since moved to the separate GenAI semantic-conventions repo. Observability vendors (Elastic, Coralogix, Last9) build MCP tracing on them.

### Cited Findings
- `mcp.method.name` (for example `tools/call`, `initialize`) is a registered attribute at **Development** stability. The MCP attributes have moved to the `open-telemetry/semantic-conventions-genai` repo. — [OTel attribute registry: MCP](https://opentelemetry.io/docs/specs/semconv/registry/attributes/mcp/); [semantic-conventions-genai mcp.md](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/mcp.md)
- Span name: `{mcp.method.name} {target}` (for example a tool name) when a low-cardinality target exists, otherwise the method name alone. MCP conventions are recommended over the generic RPC conventions. — [semantic-conventions-genai mcp.md](https://raw.githubusercontent.com/open-telemetry/semantic-conventions-genai/main/docs/gen-ai/mcp.md)
- The Go package `semconv/v1.39.0/mcpconv` exists, which places the MCP conventions in semconv v1.39. — [godocs mcpconv v1.39.0](https://godocs.io/go.opentelemetry.io/otel/semconv/v1.39.0/mcpconv)
- Elastic's example sets `mcp.method.name=tools/call` together with `gen_ai.tool.name` and `gen_ai.operation.name`. — [Elastic Observability Labs](https://www.elastic.co/observability-labs/blog/mcp-tracing-opentelemetry-elastic-apm)
- Coralogix launched MCP server observability, and Last9 published a tool-call tracing guide. — [Coralogix](https://coralogix.com/blog/introducing-mcp-server-observability-in-coralogix/); [Last9](https://last9.io/blog/mcp-server-monitoring/)
- SEP-414 (request `_meta`) relates to carrying trace context in MCP requests **[not opened]**. — [MCP SEP-414](https://modelcontextprotocol.io/seps/414-request-meta.md)

### Inferences
- A server adopting OTel today should emit `mcp.method.name`, `gen_ai.tool.name`, the session/request IDs and error type, and should expect attribute renames while the conventions are at Development stability.

### Gaps
- I did not confirm the exact current attribute list (for example `mcp.session.id`, `mcp.protocol.version`) or how trace context propagates through `_meta`. I found no standard MCP-server evaluation benchmark used across industry.
