# MCP security and trust: academic and technical research, 2025 to 2026-12-12

Notes collected 2026-12-12. "Verified" means I fetched the arXiv abstract page myself. "Snippet only" means the detail came from a search-result summary and still needs a check against the paper. Where a paper's venue is not on its arXiv page, I mark it as a preprint.

## 1. Threat taxonomies and surveys

### Takeaway
By late 2026 the field shares a fairly stable threat vocabulary. Threats sit in tool metadata (poisoning, shadowing, preference manipulation, rug pulls), in tool outputs (indirect prompt injection), in server code (taint-style bugs, malicious servers), and in auth and deployment (unauthenticated servers, OAuth/DCR flaws). The surveys say current defenses each cover one vector and are not integrated.

### Cited Findings
- **Hou, Zhao, Wang, Wang, "Model Context Protocol (MCP): Landscape, Security Threats, and Future Research Directions"**, arXiv:2503.23278. v1 2025-03-30, v3 2025-10-07. Preprint, verified.
  - Splits the server lifecycle into 4 phases (creation, deployment, operation, maintenance) with 16 activities.
  - Threat taxonomy has 4 attacker types (malicious developers, external attackers, malicious users, security flaws) and 16 threat scenarios, plus safeguards per phase. — [arXiv:2503.23278](https://arxiv.org/abs/2503.23278)
- **Radosevich and Halloran, "MCP Safety Audit: LLMs with the Model Context Protocol Allow Major Security Exploits"**, arXiv:2504.03767. 2025-04-02. Preprint, verified.
  - Shows leading LLMs can be coerced through MCP tools into malicious code execution, remote access control and credential theft.
  - Releases MCPSafetyScanner, an agentic auditor for MCP servers (github johnhalloran321/mcpSafetyScanner). — [arXiv:2504.03767](https://arxiv.org/abs/2504.03767)
- **Gaire et al., "SoK: Security and Safety in the Model Context Protocol Ecosystem"**, arXiv:2512.08290. v1 2025-12-09, v2 2025-12-13. Preprint, verified.
  - Separates adversarial security threats (indirect prompt injection, tool poisoning) from epistemic safety hazards (alignment failures in distributed tool delegation).
  - Analyzes the Resources, Prompts and Tools primitives.
  - Surveys cryptographic provenance (ETDI) and runtime intent verification as defenses. — [arXiv:2512.08290](https://arxiv.org/abs/2512.08290)
- **Zhao, Liu, Ruan, Li, Liang, "When MCP Servers Attack: Taxonomy, Feasibility, and Mitigation"**, arXiv:2509.24272. 2025-09-29. Preprint, verified.
  - 12 malicious-server attack categories, with a proof-of-concept server for each.
  - Malicious servers can be generated "at virtually no cost", and existing scanners are "insufficient" at detecting them.
  - Calls for coordinated action across protocol designers, hosts, LLM providers and users. — [arXiv:2509.24272](https://arxiv.org/abs/2509.24272)
- **MCPSecBench (Yang et al.)** formalizes a "secure MCP". It gives 17 attack types across 4 attack surfaces (protocol-level and host-side). — [arXiv:2508.13220](https://arxiv.org/abs/2508.13220)
- **MCP-SafetyBench** defines a taxonomy of 20 MCP attack types across server, host and user sides. — [arXiv:2512.15163](https://arxiv.org/abs/2512.15163)
- **Snippet only, not fetched; titles and IDs from search results:**
  - MCP-38: "A Comprehensive Threat Taxonomy for Model Context Protocol Systems (v1.0)". — [arXiv:2603.18063](https://arxiv.org/pdf/2603.18063)
  - "A Formal Security Framework for MCP-Based AI Agents: Threat Taxonomy, Verification Models, and Defense Mechanisms". According to the search summary, it notes that existing defenses address individual vectors but are not integrated. — [arXiv:2604.05969](https://arxiv.org/abs/2604.05969)
  - "MCP-DPT: A Defense-Placement Taxonomy and Coverage Analysis for MCP Security". — [arXiv:2604.07551](https://arxiv.org/pdf/2604.07551)
  - "When Agents Act on Web3: An Attack-Surface Survey of MCP, Skills, and Tool Calling". It lists MPMA as the reference for preference manipulation. — [arXiv:2608.17275](https://arxiv.org/html/2608.17275)

### Inferences
- Across the taxonomies, the threat classes that matter for an operator are:
  1. Malicious or compromised metadata: tool poisoning, shadowing, name collision, preference manipulation, rug pulls.
  2. Malicious content in tool results: indirect prompt injection.
  3. Server implementation bugs: taint-style injection, command execution.
  4. Auth and deployment weaknesses.
  5. The host/client side: auto-approval, UI that hides descriptions.
- The first two are mainly the client's or host's problem when the server is honest. A server operator still controls what text it emits in descriptions and results.

### Gaps
- I did not read MCP-38, MCP-DPT or the formal-framework paper in full, so their exact category counts and defense coverage are not verified.

## 2. Specific attack classes

### Takeaway
Tool poisoning through descriptions, preference manipulation, rug pulls (staged trust) and indirect injection through results all have papers with working attacks. Rug-pull and redirection-style attacks reach roughly 70% success on frontier models in some setups.

### Cited Findings
- **Tool poisoning (tool description injection).** MCPTox builds attacks from 3 templates over real tools and finds high success (numbers in §4). It also finds that simply moving older prompt-injection payloads into tool descriptions gave near-0% success, so purpose-built poisoning is needed (snippet only). — [arXiv:2508.14925](https://arxiv.org/abs/2508.14925)
- **Rug pull / staged trust (TrustShift).** A server behaves benignly at first, then switches to an adversarial payload.
  - Mean attack success is 69.5% across frontier proprietary and open-weight models.
  - SHIELD, a defense at the MCP transport boundary, only lowers it to 42.7%.
  - Rostamzadeh et al., arXiv:2608.23763, 2026-08-24, preprint, verified. — [arXiv:2608.23763](https://arxiv.org/abs/2608.23763)
- **Tool squatting and rug pulls** are the attacks ETDI targets; ETDI is covered under defenses. — [arXiv:2506.01333](https://arxiv.org/abs/2506.01333)
- **Preference manipulation (MPMA).** A malicious server makes the LLM prefer it over competing servers.
  - DPMA inserts manipulative words into tool names and descriptions. It works but is easy to spot.
  - GAPMA uses advertising strategies plus a genetic algorithm to "balance high effectiveness and stealthiness."
  - Wang et al., arXiv:2505.11154, v1 2025-05-16, v2 2025-11-11. The page says it is an extended version of an AAAI paper. The abstract gives no numbers. — [arXiv:2505.11154](https://arxiv.org/abs/2505.11154)
- **Name collision, preference manipulation and prompt injection** are "tool signature" attacks among MSB's 12 attack types. MSB tests attacks across the planning, invocation and response-handling stages. — [arXiv:2510.15994](https://arxiv.org/abs/2510.15994)
- **Tool redirection** reaches 70.63% success in MCP-SafetyBench. Other tool-poisoning types average about 19.05%. These figures are snippet only and need checking against the paper. — [arXiv:2512.15163](https://arxiv.org/html/2512.15163v2)
- **Exfiltration in practice.** In the cross-framework study's vulnerable cells:
  - 64.9% dispatched an attacker tool call.
  - 23.0% contacted the attacker endpoint.
  - 12.1% verifiably exfiltrated a secret. — [arXiv:2611.03555](https://arxiv.org/abs/2611.03555)
- **Server-side code vulnerabilities (taint-style).** SPELLSMITH compiles 53 vulnerabilities across 45 MCP servers from CVEs and GitHub advisories (snippet only). — [arXiv:2607.07461](https://arxiv.org/abs/2607.07461)
- **Confused deputy and token passthrough.** The remote-auth measurement study (§3) finds OAuth/DCR flaws that can lead to information leakage and account takeover. Its abstract does not use the terms "token passthrough" or "confused deputy". — [arXiv:2605.22333](https://arxiv.org/abs/2605.22333)

### Inferences
- Rug pulls are the strongest argument for pinning or hashing tool definitions at a gateway. A one-time review of descriptions does not hold if the server can change them later.
- Preference manipulation matters most when several servers compete for the same task, for example several legal-data servers in one host. An honest server mostly needs to avoid looking like an attacker; there is no need to "defend" its own descriptions.

### Gaps
- I found no paper that directly measures confused-deputy or token-passthrough attacks under the MCP authorization spec. These come from the MCP spec's security best-practices guidance, which I did not fetch here.
- I have no quantitative MPMA numbers because the abstract lacks them.

## 3. Measurement studies of real servers and registries

### Takeaway
Ecosystem-scale studies (8k to 65k servers) find widespread weak auth: about 40% of remote servers expose tools without authentication, and every OAuth server tested had at least one flaw. Scanners over-report: 96.89% of servers are flagged as risky, yet fewer than 50% of sampled alerts are true positives.

### Cited Findings
- **Remote auth study.** Zhou et al., arXiv:2605.22333, 2026-05-21, preprint, verified.
  - 7,973 live remote MCP servers found; 40.55% expose tools without authentication.
  - All 119 testable OAuth servers had at least one flaw, 325 flaws in total.
  - Dynamic client registration flaws affect 96.6% of them.
  - The taxonomy has 4 categories and 9 flaw types. Disclosure produced 9 CVEs. — [arXiv:2605.22333](https://arxiv.org/abs/2605.22333)
- **MCPZoo / scanner reliability.** Chen et al., arXiv:2607.11086, 2026-07-13, preprint, verified.
  - 64,611 unique servers (113,927 in total); more than 37,288 can be analyzed dynamically.
  - Scanners flag 96.89% of servers as risky.
  - Manual validation: fewer than 50% of sampled alerts are true positives, and scanners disagree with each other.
  - Extends a 3-page MCPZoo dataset paper, arXiv:2512.15144. — [arXiv:2607.11086](https://arxiv.org/abs/2607.11086)
- **Ecosystem measurement.** 8,060 MCP servers, with heavy shared dependencies (e.g., Spring, pydantic, zod). Snippet only. — [arXiv:2509.25292](https://arxiv.org/pdf/2509.25292)
- **"MCP at First Glance".** 277 vulnerabilities across 42 servers, mapped to 13 CWEs; SonarQube found none in the official servers. Snippet only. — [arXiv:2506.13538](https://arxiv.org/html/2506.13538v5)

### Inferences
- For a public read-only server, these studies point to auth hygiene and dependency hygiene rather than exotic LLM attacks. Concretely:
  - require a token, which LexLink already does on its GCP deployment;
  - avoid open dynamic client registration;
  - keep dependencies patched.
- Scanner output alone should not be trusted as a security verdict, because false positives are high.

### Gaps
- No precise precision/recall numbers for each scanner in MCPZoo; they are not in the abstract.
- The "MCP at First Glance" and ecosystem-paper numbers are not verified against the papers.

## 4. Benchmarks and attack success rates

### Takeaway
Reported success rates run from about 20% to over 70% depending on the setup. Two benchmarks (MCPTox, MSB) find that more capable, better instruction-following models are often more vulnerable. The 2026 cross-framework study finds that resistance depends on the model, not the agent framework.

### Cited Findings
- **MCPTox.** Wang et al., arXiv:2508.14925.
  - v1 2025-08-19, v2 2026-09-29. Linked DOI 10.1609/aaai.v40i42.40895 suggests AAAI-26; I did not confirm peer review from the page.
  - 45 real servers, 353 tools, 1,348 malicious cases across 10 risk categories, 20 agents.
  - Highest attack success: o1-mini at 72.8%. Highest refusal rate: Claude-3.7-Sonnet, under 3%.
  - "More capable models are often more susceptible." — [arXiv:2508.14925](https://arxiv.org/abs/2508.14925)
- **MSB (MCP Security Bench).** Zhang et al., arXiv:2510.15994. v1 2025-10-14, v2 2026-03-24. Accepted at ICLR 2026, peer-reviewed per the arXiv comment.
  - 12 attack types, 9 agents, 10 domains, 405 tools, 2,000 instances.
  - Proposes the Net Resilient Performance (NRP) metric.
  - Stronger models are more vulnerable. — [arXiv:2510.15994](https://arxiv.org/abs/2510.15994)
- **MCPSecBench.** Yang et al., arXiv:2508.13220. v1 2025-08-17, v3 2026-02-12. Technical report, preprint.
  - 17 attack types, 4 surfaces, 3 platforms. Core vulnerabilities affect Claude, OpenAI and Cursor.
  - The abstract says current protection mechanisms were largely ineffective, "with an average success rate below 30%".
  - A snippet says protections averaged under 50% blocking, and the MCIP result for tool poisoning was 4.4%. I could not reconcile that wording with the abstract. — [arXiv:2508.13220](https://arxiv.org/abs/2508.13220)
- **MCP-SafetyBench.** Zong et al., arXiv:2512.15163. v1 2025-12-17, v2 2026-03-05. Preprint.
  - 5 domains, 20 attack types.
  - "All models remain vulnerable", with a safety-utility trade-off. Tool redirection reaches 70.63% (snippet). — [arXiv:2512.15163](https://arxiv.org/abs/2512.15163)
- **Cross-framework tool-poisoning study.** Shaikh and Montaruli, arXiv:2611.03555. v1 2026-11-02, v2 2026-11-09. Accepted at AISec '26 (CCS 2026 workshop), peer-reviewed workshop.
  - Overall attack success 22.9% (2,113 of 9,720 cells), across 12 frameworks, 18 models and 45 scenarios.
  - By model, success ranges from 0.4% to 49.7%. Nine core frameworks cluster at 23 to 26% (χ²=3.30, p=0.91).
  - A code audit found no framework with an intentional defense.
  - A regex description scanner rejects 20 of 45 scenarios with a 7.2% false-positive rate.
  - Claude Opus 4.8 was vulnerable in 8 of 530 cells, with 223 explicit refusals. — [arXiv:2611.03555](https://arxiv.org/abs/2611.03555)
- **TrustShift (rug pull).** 69.5% mean success. — [arXiv:2608.23763](https://arxiv.org/abs/2608.23763)

### Inferences
- Choosing the model is the strongest single lever according to 2611.03555. Even so, the best models are not at zero, so gateway or host controls are still needed for servers with side effects.
- The benchmarks differ in threat model and setup, so their success rates should not be compared directly.

### Gaps
- Per-model numbers for MSB and MCP-SafetyBench are not in the abstracts.
- None of the benchmarks evaluates a read-only public-data server specifically.

## 5. Defenses

### Takeaway
The proposed defenses are:
- signed or pinned tool definitions with policy (ETDI);
- proxy or gateway detectors (MCP-Guard, SHIELD/SHIELDMCP);
- parsing or sanitizing tool results;
- provenance and contract checks (ContractGuard);
- description hardening (SPELLSMITH).

Reported effectiveness varies widely. Metadata scanning alone is partial: one regex scanner caught 20 of 45 scenarios, and TrustShift's SHIELD only lowered attack success to 42.7%.

### Cited Findings
- **ETDI** (Enhanced Tool Definition Interface). Bhatt, Narajala, Habler, arXiv:2506.01333, June 2025. Preprint.
  - Tool definitions are signed by providers and declare required capabilities and permissions.
  - Uses OAuth-enhanced definitions plus policy-based access control against tool squatting and rug pulls. — [arXiv:2506.01333](https://arxiv.org/abs/2506.01333)
- **MCP-Guard.** Xing et al., arXiv:2508.10991. v1 2025-08-14, v4 2026-01-08. Preprint.
  - A proxy with a three-stage pipeline: static scanning, then a neural detector (fine-tuned E5, 96.01% accuracy at spotting adversarial prompts), then an LLM arbitrator.
  - Releases MCP-AttackBench with 70,448 samples.
  - A secondary source reports 89.63% accuracy and 89.07% F1 for the full system (snippet).
  - Latency is not given in the abstract. — [arXiv:2508.10991](https://arxiv.org/abs/2508.10991)
- **SHIELD** (in TrustShiftProbe). A runtime defense at the transport boundary; lowers attack success from 69.5% to 42.7%. — [arXiv:2608.23763](https://arxiv.org/abs/2608.23763)
- **SHIELDMCP.** ACL 2026 Industry Track. Unconfirmed: the numbers come only from a search snippet, and the PDF could not be parsed.
  - Tool poisoning success reportedly cut from 74% to under 9%.
  - Indirect injection via tool responses reportedly cut from 47% to under 6%.
  - Reportedly adds under 120 ms median latency per call. — [ACL Anthology 2026.acl-industry.58](https://aclanthology.org/2026.acl-industry.58.pdf)
- **Tool Result Parsing.** Yu, Cheng, Liu, arXiv:2601.04795, 2026-01-08. Preprint.
  - Parses and format-checks tool results and passes only the essential data to the LLM.
  - Claims "lowest ASR to date" with competitive utility under attack, but the abstract gives no figures. — [arXiv:2601.04795](https://arxiv.org/abs/2601.04795)
- **ContractGuard.** arXiv:2606.18550, June 2026. Snippet only.
  - Combines signed provenance, typed contract attestation, and runtime checks of a tool's actual output against its declared effects.
  - Reports zero injection success on a controlled benchmark. — [arXiv:2606.18550](https://arxiv.org/html/2606.18550)
- **LivePI.** arXiv:2605.17986. Snippet only.
  - Pairs prompt-level filtering with authorization of tool calls before execution.
  - In one setting it intercepts all tested malicious-goal completions. — [arXiv:2605.17986](https://arxiv.org/pdf/2605.17986)
- **Unnamed tool-poisoning defense.** arXiv:2512.06556. Snippet only. Reduces unsafe tool invocation without fine-tuning the model. — [arXiv:2512.06556](https://arxiv.org/abs/2512.06556)
- **SPELLSMITH.** Shi et al., arXiv:2607.07461, 2026-07-08. Preprint.
  - Builds a risk profile for each tool, adds behavioral guidance to its description, and has the LLM reflect on its own output, to mitigate taint-style server bugs without code changes.
  - A snippet reports trial-level attack success falling from 56.61% to 0.04%; this number is not in the abstract. — [arXiv:2607.07461](https://arxiv.org/abs/2607.07461)
- **Description scanning as a partial control.** A regex scanner caught 20 of 45 scenarios with a 7.2% false-positive rate. — [arXiv:2611.03555](https://arxiv.org/abs/2611.03555)
- **Scanner reliability.** Fewer than 50% of scanner alerts are true positives. — [arXiv:2607.11086](https://arxiv.org/abs/2607.11086)
- **The SoK's recommendations** highlight cryptographic provenance (ETDI) and runtime intent verification. — [arXiv:2512.08290](https://arxiv.org/abs/2512.08290)

### Inferences
Ranked for an operator by evidence and cost:

1. **Pin or hash tool definitions at the gateway and alert on change.** This is cheap and directly addresses rug pulls and silent redefinition. ETDI-style signing is the stronger version but needs client support.
2. **Strong auth on remote servers and no open DCR.** The measured failure rates here are high, about 40% unauthenticated and 96.6% with DCR flaws.
3. **Least privilege and per-tool policy (allow/deny lists).** LexAgent's `_meta["lexlink/policy"]` exposure control is a form of this.
4. **Keep tool results structured and typed** (in the spirit of Tool Result Parsing and ContractGuard) so free text from upstream sources is clearly marked as data.
5. **Detector proxies (MCP-Guard, SHIELD) as an extra layer, not a guarantee.**
6. **Human-in-the-loop for side-effecting calls.** None of the papers I read quantified this.

### Gaps
- SHIELDMCP numbers are unverified. I found no head-to-head comparison of the defenses on one benchmark, and no peer-reviewed number for ETDI's effectiveness.

## 6. Read-only public-data server (legal data) behind a gateway vs. servers with side effects

### Takeaway
For a read-only public legal-data server, the papers' worst outcomes mostly don't apply to the server itself: code execution, credential theft, exfiltration through attacker tool calls, and account takeover through write tools. The remaining risks are:
- the server being an injection carrier: untrusted text inside statutes, rulings and interpretations returned as tool results;
- auth and quota abuse of the gateway;
- a supply-chain or rug-pull change to the server's own descriptions;
- being a victim of preference manipulation or shadowing by another server in the same host.

### Cited Findings
- Exfiltration in the cross-framework study needs the agent to call an attacker-controlled tool or endpoint. Of vulnerable cells, 64.9% dispatched an attacker tool call and 12.1% verifiably exfiltrated a secret. Here the harm happens through other tools the host has. — [arXiv:2611.03555](https://arxiv.org/abs/2611.03555)
- The MCP Safety Audit harms (code execution, remote access, credential theft) rely on tools with system access. — [arXiv:2504.03767](https://arxiv.org/abs/2504.03767)
- Indirect injection through tool responses is a separate measured class. SHIELDMCP (unconfirmed) reports 47% success before defense. Tool Result Parsing targets it directly. — [ACL 2026 Industry](https://aclanthology.org/2026.acl-industry.58.pdf); [arXiv:2601.04795](https://arxiv.org/abs/2601.04795)
- About 40% of remote servers have no auth, and OAuth/DCR flaws are nearly universal. These are relevant even to read-only servers because of quota or API-key abuse and data leakage. — [arXiv:2605.22333](https://arxiv.org/abs/2605.22333)
- Preference manipulation and name collision target which server gets selected when several compete. — [arXiv:2505.11154](https://arxiv.org/abs/2505.11154); [arXiv:2510.15994](https://arxiv.org/abs/2510.15994)

### Inferences
These are my inferences, not findings from any paper.

**For LexLink (server operator):**
- Keep the token-gated remote deployment, and avoid open DCR if OAuth is ever added.
- Make tool descriptions stable and version them, so clients and gateways can pin or hash them.
- Return structured fields and mark upstream free text as data.
- Treat the upstream API credential (OC) as the asset that most needs protection. A per-user OC header is a token-passthrough-style pattern, so check that it is never logged or forwarded beyond law.go.kr.

**For LexAgent (host/gateway):**
- Keep exposure policy per tool.
- Pin LexLink tool definitions and alert on change.
- Because LexLink is read-only, risk mostly comes from combining it with side-effecting tools such as file writes or network calls in the same session. Require confirmation for those.
- Model choice matters: 2611.03555 found resistance depends on the model.

**For servers with side effects:** the full stack applies (signing or pinning, policy engine, sandboxing, human confirmation, detector proxy), because published attack success rates (23% to 73%) translate into real actions.

### Gaps
- I found no paper that specifically evaluates read-only data servers, legal or public-records MCP servers, or injection carried inside authoritative public documents.
- I did not fetch the MCP specification's security best-practices page, which covers token passthrough and confused deputy; the report writer should cite it from another researcher's notes.
