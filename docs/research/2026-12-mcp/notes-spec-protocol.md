# MCP Specification and Protocol Changes, 2025–2026 (state as of 2026-12-12)

Notes compiled 2026-12-12. Primary sources: modelcontextprotocol.io spec pages and changelogs, blog.modelcontextprotocol.io, SEP pages. All pages fetched 2026-12-12. Each item is marked **[adopted]** (in a released spec revision), **[draft]** (in the unreleased draft spec), **[extension]** (official extension, outside the core), or **[proposed/unconfirmed]**.

## 1. Spec versions and headline changes; current version; draft/SEPs

### Takeaway
The current revision is **2026-07-28** (released 2026-07-28). It is a breaking redesign: MCP became stateless. The `initialize` handshake and `Mcp-Session-Id` were removed, SSE resumability was removed, and server-initiated requests were replaced by Multi Round-Trip Requests (MRTR). Earlier revisions in the window are 2025-03-26, 2025-06-18 and 2025-11-25. The draft accumulated since then holds only minor fixes.

### Cited Findings
- Version identifiers use the `YYYY-MM-DD` format and mark "the last date backwards incompatible changes were made". Revision states are Draft, Current and Final. "The **current** protocol version is **2026-07-28**." — [Versioning](https://modelcontextprotocol.io/specification/versioning)
- Under 2026-07-28, every request declares its version via `_meta["io.modelcontextprotocol/protocolVersion"]`, and on HTTP also via the `MCP-Protocol-Version` header. The server accepts or rejects each request independently, and returns `UnsupportedProtocolVersionError` listing the versions it supports. `server/discover` is a mandatory server RPC, but clients are not required to call it. — [Versioning](https://modelcontextprotocol.io/specification/versioning)
- Release blog dated July 28, 2026 (David Soria Parra, Den Delimarsky). It describes MCP moving to "a request/response stateless protocol". Headlines: header routing (`Mcp-Method`/`Mcp-Name`), MRTR, cacheable lists (`ttlMs`/`cacheScope`), RFC 9207 issuer validation, DCR deprecated in favour of CIMD, Roots/Sampling/Logging deprecated. It also says TypeScript, Python, Go and C# SDKs support 2026-07-28 at release, with Rust in beta. — [MCP blog 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)

**2025-03-26** **[adopted]**, from the [2025-03-26 changelog](https://modelcontextprotocol.io/specification/2025-03-26/changelog):
- OAuth 2.1 authorization framework (PR #133).
- Streamable HTTP replaces HTTP+SSE (PR #206).
- JSON-RPC batching added (PR #228). It was removed again in 2025-06-18.
- Tool annotations such as read-only and destructive (PR #185).
- `message` field on progress notifications.
- Audio content.
- `completions` capability.

**2025-06-18** **[adopted]**, from the [2025-06-18 changelog](https://modelcontextprotocol.io/specification/2025-06-18/changelog):
- JSON-RPC batching removed (#416).
- Structured tool output (#371).
- MCP servers classified as OAuth Resource Servers, with Protected Resource Metadata (#338).
- Clients MUST implement RFC 8707 Resource Indicators (#734).
- Security best-practices page.
- Elicitation (#382).
- Resource links in tool results (#603).
- `MCP-Protocol-Version` header required on HTTP after negotiation (#548).
- `_meta` added to more types (#710).
- `title` field for display names (#663).
- `context` added to `CompletionRequest` (#598).

**2025-11-25** **[adopted]**, from the [2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog):
- OIDC Discovery support (#797).
- Icons on tools, resources, templates and prompts (SEP-973).
- Incremental scope consent via `WWW-Authenticate` (SEP-835).
- Tool-name guidance (SEP-986).
- Standards-based enum schemas for elicitation (SEP-1330).
- URL-mode elicitation (SEP-1036).
- Tool calling in sampling via `tools`/`toolChoice` (SEP-1577).
- Client ID Metadata Documents (CIMD) as the recommended registration (SEP-991).
- **Experimental tasks** (SEP-1686).
- HTTP 403 for an invalid `Origin` (#1439).
- Input-validation errors returned as Tool Execution Errors, not protocol errors (SEP-1303).
- SSE polling: servers may disconnect at will (SEP-1699, clarified in #1847).
- PRM discovery aligned to RFC 9728, with `WWW-Authenticate` optional and a `.well-known` fallback (SEP-985).
- JSON Schema 2020-12 as the default dialect (SEP-1613).
- Governance SEPs: SEP-932, SEP-994, SEP-1302, and SDK tiering (SEP-1730).

**2026-07-28** **[adopted]**, from the [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog). Major changes:
1. Protocol-level sessions and `Mcp-Session-Id` removed. List endpoints no longer vary per connection. Cross-call state uses server-minted handles passed as tool arguments (SEP-2567).
2. `initialize`/`notifications/initialized` removed. Version and client capabilities travel in every request's `_meta`. Clients SHOULD send `io.modelcontextprotocol/clientInfo`, and servers SHOULD return `io.modelcontextprotocol/serverInfo` in each result's `_meta` (SEP-2575).
3. New `server/discover` RPC, which servers MUST implement (SEP-2575).
4. The HTTP GET endpoint and `resources/subscribe`/`unsubscribe` are replaced by `subscriptions/listen`, a long-lived POST-response stream (SEP-2575).
5. `ping`, `logging/setLevel` and `notifications/roots/list_changed` removed. Log level is now set per request via `_meta` `io.modelcontextprotocol/logLevel` (SEP-2575).
6. Tasks moved out of core into the `io.modelcontextprotocol/tasks` extension. Polling uses `tasks/get`, `tasks/update` is new, and `tasks/result` and `tasks/list` are removed (SEP-2663).
7. MRTR replaces server-initiated `roots/list`, `sampling/createMessage` and `elicitation/create`: the server returns `InputRequiredResult` (SEP-2322).
8. Every result carries a required `resultType` (`"complete"` or `"input_required"`). Results without it are treated as `"complete"` (SEP-2322).
9. SSE resumability (`Last-Event-ID`) removed. A broken stream loses the in-flight request, and the client MUST re-issue it with a new ID (SEP-2575).

2026-07-28 minor changes, from the same changelog:
- `extensions` field added to capabilities.
- OpenTelemetry `traceparent`/`tracestate`/`baggage` `_meta` conventions (SEP-414).
- Deterministic `tools/list` order (SHOULD).
- `Mcp-Method`/`Mcp-Name` headers required, plus `x-mcp-header` (SEP-2243).
- `ttlMs` + `cacheScope` required on list/read/discover results (SEP-2549).
- Resource-not-found error code changed from -32002 to -32602 (SEP-2164).
- RFC 9207 `iss` (SEP-2468).
- DCR `application_type` (SEP-837).
- Client credentials keyed by issuer (SEP-2352).
- Any JSON Schema 2020-12 keyword allowed in input/outputSchema, and `structuredContent` may be any JSON value (SEP-2106).
- URL-elicitation `elicitationId` and `notifications/elicitation/complete` removed.
- Error-code allocation policy.

Deprecated in 2026-07-28 (registry):
- Roots, Sampling and Logging (SEP-2577). Earliest removal is "first revision released on or after 2027-07-28".
- DCR (PR #2858), same timing.
- HTTP+SSE transport, eligible for removal "three months after SEP-2596 reaches Final".
- `includeContext` values `thisServer`/`allServers`.
- No feature has been Removed yet.
- Source: [Deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated)

**Draft (post-2026-07-28)** **[draft]**. The draft changelog lists only:
- CIMD reference bumped to draft-03 (MUST follow).
- Optional `_meta` restored on `CreateMessageRequestParams`, `ElicitRequest*Params`, `ElicitResult` and `ListRootsResult`. It had been dropped by accident (#3468).
- Source: [Draft changelog](https://modelcontextprotocol.io/specification/draft/changelog)

### Inferences
- A server that today implements 2025-11-25 (sessions, `initialize`) is one revision behind. Clients and SDKs that speak 2026-07-28 will first try a modern request and then fall back to `initialize` (see section 2). Servers can therefore stay on 2025-11-25 for now, but they will meet both eras.
- The draft holds no major changes yet, so no next revision appears imminent as of 2026-12-12.

### Gaps
- Release date of the 2026-07-28 RC: 미확인. The RC blog URL exists (https://blog.modelcontextprotocol.io/posts/2026-07-28-release-candidate/) but was not fetched.
- Exact SDK version numbers for 2026-07-28 support (TS/Python): not confirmed from release notes.
- No list of open, in-review SEPs was retrieved.

## 2. Streamable HTTP: sessions, 404, resumability, statelessness, SSE deprecation, 404/429 handling

### Takeaway
Under **2025-11-25** the rules were:
- Sessions were optional, via `MCP-Session-Id`.
- On an expired session the server returned 404, and the client MUST re-initialize.
- Streams could resume via GET + `Last-Event-ID`.

Under **2026-07-28**:
- There are no sessions and no GET stream.
- There is no resumability. A broken stream means the client re-issues the request.
- A 404 now means "method not found", with JSON-RPC -32601.

No spec text found defines 429 or Retry-After semantics.

### Cited Findings
- **2025-11-25 session rules:**
  - Servers MAY assign `MCP-Session-Id` on the `InitializeResult` response. If one is assigned, clients MUST send it on all later requests.
  - Servers requiring a session SHOULD return 400 to requests that lack it.
  - "The server MAY terminate the session at any time, after which it MUST respond to requests containing that session ID with HTTP 404 Not Found."
  - "When a client receives HTTP 404 in response to a request containing an MCP-Session-Id, it MUST start a new session by sending a new InitializeRequest without a session ID attached."
  - Clients SHOULD send DELETE to end a session, and servers MAY answer 405.
  - Source: [2025-11-25 Transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- **2025-11-25 resumability/polling:**
  - The server SHOULD prime each SSE stream with an event ID and empty data.
  - It MAY close the connection without ending the stream, and SHOULD send `retry` first. The client MUST respect `retry`.
  - Resume is always via GET with `Last-Event-ID`.
  - Event IDs are unique per session and SHOULD encode the stream identity.
  - Disconnection SHOULD NOT be read as cancellation. To cancel, the client sends `CancelledNotification`.
  - A missing `MCP-Protocol-Version` header means the server SHOULD assume 2025-03-26. An invalid or unsupported version MUST get 400.
  - Source: [2025-11-25 Transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
- **2026-07-28 transport:**
  - The server exposes a single POST endpoint. Each request gets either a single JSON object or a request-scoped SSE stream.
  - The server "MUST NOT send independent JSON-RPC requests" on the stream.
  - "Resumable SSE streams via Last-Event-ID are not supported."
  - Closing the SSE response stream MUST be treated as cancellation.
  - Servers SHOULD send `X-Accel-Buffering: no` and are encouraged to send `:` keep-alive comments on long-lived streams.
  - Source: [2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
- **2026-07-28 status codes:**
  - A header/body mismatch or a missing required header gets 400 + `HeaderMismatch` (-32020).
  - An unsupported version gets 400 + `UnsupportedProtocolVersionError` (code -32022 per the changelog).
  - An unimplemented method gets 404 + JSON-RPC -32601.
  - An accepted notification gets 202.
  - An invalid `Origin` gets 403.
  - Intermediaries that rate-limit or route on mirrored headers SHOULD reject requests whose version does not require header-body validation.
  - Source: [2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
- **Backward compatibility (2026-07-28):**
  - A dual-era client tries a modern request first. On 400 it inspects the body. A recognized modern JSON-RPC error means it should retry or correct the request; an empty or unrecognized body means it should fall back to `initialize`.
  - A server that supports only 2026-07-28 SHOULD answer GET/DELETE with 405, ignore `Mcp-Session-Id` ("do not mint or echo session IDs"), and ignore `Last-Event-ID`.
  - Source: [2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
- **HTTP+SSE (2024-11-05)** has been deprecated since 2025-03-26 and was formally reclassified as Deprecated by SEP-2596. "New implementations SHOULD NOT adopt it." — [2026-07-28 Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http); [Deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated)
- Tools security: servers **MUST** "Rate limit tool invocations". Clients SHOULD implement timeouts for tool calls. — [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- The stateless model lets any request land on any instance behind a round-robin load balancer. This is a secondary-source description. — [Google Developers Blog](https://developers.googleblog.com/scaling-ai-agent-infrastructure-with-the-mcp-stateless-updates/); [WorkOS](https://workos.com/blog/mcp-stateless-spec-2026-07-28) (both not fetched; search-snippet level)

### Inferences
- For a gateway-fronted server on 2025-11-25: a 404 for an unknown or expired session is the spec-mandated signal for the client to re-initialize. It must not be reused for other "not found" cases, because a 2026-07-28 client reads 404 + -32601 as method-not-found. Use the JSON-RPC error body to tell the two apart.
- Under 2026-07-28, gateways can route and rate-limit on `Mcp-Method`/`Mcp-Name`/`Mcp-Param-*` without parsing the body. The MCP server itself MUST still validate that the headers match the body.

### Gaps
- No official text found on HTTP 429 or `Retry-After` handling for MCP clients. The spec requires servers to rate-limit tools but does not define the signal. This is 미확인 and should be treated as plain HTTP semantics.

## 3. Authorization

### Takeaway
As of 2026-07-28, an MCP server is an OAuth 2.1 resource server. It MUST publish RFC 9728 Protected Resource Metadata (PRM) and MUST validate token audience (RFC 8707). Clients SHOULD use CIMD; DCR is deprecated but still allowed. Clients MUST validate a present `iss` (RFC 9207). Enterprise-Managed Authorization and Client Credentials are Stable official extensions.

### Cited Findings
- **Overview requirements:**
  - Authorization servers MUST implement OAuth 2.1.
  - Authorization servers and clients SHOULD support CIMD. They MAY support DCR, which is deprecated.
  - MCP servers MUST implement RFC 9728 PRM, and clients MUST use it.
  - Authorization servers MUST offer RFC 8414 or OIDC Discovery, and clients MUST support both.
  - STDIO implementations SHOULD NOT follow this spec and should use environment credentials instead.
  - Source: [2026-07-28 Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- **Client registration:** the client obtains a client ID via CIMD, pre-registration or DCR, "following the requirements and selection priority" on the client-registration page. — [2026-07-28 Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- **Scopes:**
  - On 401, servers SHOULD include `scope` in `WWW-Authenticate` along with `resource_metadata`.
  - Clients use the challenged scope, falling back to `scopes_supported`.
  - Runtime insufficient scope gets 403 with `error="insufficient_scope"`, and servers SHOULD list all required scopes in one challenge.
  - In step-up, the client requests the union of old and new scopes and limits retries.
  - Source: [2026-07-28 Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- **Audience binding:**
  - Clients MUST send `resource` (the canonical MCP server URI) in both the authorization and token requests, "regardless of whether authorization servers support it".
  - Servers MUST validate that tokens were issued for them as audience.
  - Servers "MUST NOT accept or transit any other tokens" (no token passthrough).
  - Invalid or expired tokens get 401. The token goes in the `Authorization: Bearer` header on every request and never in the query string.
  - Source: [2026-07-28 Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- **RFC 9207:**
  - Authorization servers SHOULD include `iss`.
  - Clients MUST record the expected issuer and validate a present `iss` with simple string comparison.
  - A future revision is "expected to upgrade" this to MUST.
  - Source: [2026-07-28 Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- **Refresh tokens:** clients MAY request `offline_access`. Servers SHOULD NOT put `offline_access` in their challenge or in `scopes_supported`. — [2026-07-28 Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)
- Client credentials are bound to the issuing authorization server and keyed by issuer. A client re-registers when the authorization server changes (SEP-2352). DCR clients MUST send `application_type` (SEP-837). — [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **Official auth extensions** ([ext-auth](https://github.com/modelcontextprotocol/ext-auth)): OAuth Client Credentials (Stable, machine-to-machine) and Enterprise-Managed Authorization (Stable, centralized enterprise access control). — [Extensions overview](https://modelcontextprotocol.io/extensions/overview)
- The draft bumps the CIMD reference to draft-ietf-oauth-client-id-metadata-document-03. — [Draft changelog](https://modelcontextprotocol.io/specification/draft/changelog)

### Inferences
- A custom static-token gateway (bearer token in a header, with no PRM and no OAuth) is outside the MCP authorization spec. Authorization is OPTIONAL, so this is permitted. However, spec-compliant clients that see a 401 will look for `WWW-Authenticate`/PRM, and generic MCP clients will not auto-discover such a gateway.
- Forwarding a per-user upstream credential in a custom header is an application pattern. The spec does not address it, beyond requiring that MCP access tokens are not passed through.

### Gaps
- EMA internals (for example, whether it uses ID-JAG/token exchange) were not fetched: 미확인.
- The exact registration selection-priority text lives on the client-registration subpage, which was not fetched.

## 4. Tool features, elicitation, sampling, tasks, progress/cancellation, resources, prompts

### Takeaway
In 2026-07-28:
- `outputSchema` and `structuredContent` are mature. Any JSON value is allowed, and a text-serialized copy is still recommended.
- Tool names SHOULD be 1–128 characters from `[A-Za-z0-9_.-]`.
- Annotations are untrusted hints.
- Icons exist.
- Elicitation and sampling now flow through MRTR. Sampling is deprecated.
- Tasks are an extension (Beta, headed for Core).
- Cancellation on HTTP is done by closing the stream.

### Cited Findings
- **Tool definition:**
  - Fields are `name`, `title`, `description`, `icons`, `inputSchema` (MUST be a valid JSON Schema object, default 2020-12), optional `outputSchema` and `annotations`.
  - Clients "MUST consider tool annotations to be untrusted unless they come from trusted servers."
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **Tool names:** SHOULD be 1–128 characters, case-sensitive, using only A–Z, a–z, 0–9, `_`, `-` and `.`, and unique within a server. Aggregators SHOULD disambiguate, for example by prefixing. `serverInfo.name` "SHOULD NOT be relied upon for disambiguation". — [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **`tools/list`:**
  - It MUST NOT vary per connection. It MAY vary by the authorization presented, "since credentials are per-request input".
  - Order SHOULD be deterministic, which helps prompt caching.
  - It supports pagination (`cursor`/`nextCursor`) and caching (`ttlMs`, `cacheScope`).
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **Structured output:**
  - `structuredContent` may be any JSON value.
  - If an `outputSchema` exists, servers MUST conform to it and clients SHOULD validate against it.
  - For backward compatibility, a server SHOULD also return the serialized JSON as TextContent.
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **Resource links and embedded resources:**
  - Tools MAY return `resource_link` items (uri, name, description, mimeType). These are not guaranteed to appear in `resources/list`.
  - Embedded resources are allowed, and servers using them SHOULD implement the `resources` capability.
  - Content annotations are `audience`, `priority` and `lastModified`.
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **Errors:**
  - Protocol errors (unknown tool, malformed request) are JSON-RPC errors, for example -32602.
  - Tool execution errors (API failures, input validation, business logic) use `isError: true`, and clients SHOULD give them to the LLM for self-correction.
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **Stateful tools (non-normative):**
  - Return an opaque handle from a creation tool and accept it as an argument on later calls.
  - Validate authorization against the handle on every call.
  - State the handle's lifetime in the tool description.
  - An expired handle should produce a tool execution error.
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **`x-mcp-header`:**
  - A server MAY mirror primitive, statically reachable params into `Mcp-Param-{Name}` headers. Clients MUST support this.
  - Non-ASCII values are Base64-encoded with the `=?base64?…?=` sentinel.
  - Servers SHOULD NOT mark secrets or PII with it.
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools); [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
- **MRTR:**
  - `tools/call` MAY return `resultType: "input_required"` with `inputRequests` (for example, `elicitation/create` form mode) and an opaque `requestState`.
  - The client retries with `inputResponses` + `requestState` under a new JSON-RPC id.
  - Source: [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- **Elicitation history:**
  - Added in 2025-06-18 (#382).
  - 2025-11-25 added URL mode (SEP-1036), enum schemas (SEP-1330) and defaults (SEP-1034).
  - 2026-07-28 removed `elicitationId` and `notifications/elicitation/complete`.
  - Sources: [2025-06-18 changelog](https://modelcontextprotocol.io/specification/2025-06-18/changelog); [2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog); [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **Sampling:** tool calling was added in 2025-11-25 (SEP-1577). Sampling was deprecated in 2026-07-28 (SEP-2577); "integrate directly with LLM provider APIs". — [2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog); [Deprecated features](https://modelcontextprotocol.io/specification/2026-07-28/deprecated)
- **Tasks:**
  - Experimental in core in 2025-11-25 (SEP-1686).
  - In 2026-07-28 tasks became the extension `io.modelcontextprotocol/tasks`, with `tasks/get` polling and `tasks/update`, and without `tasks/result` or `tasks/list`. Servers can return task handles unsolicited (SEP-2663).
  - Extension stage: "Beta, to Core".
  - Sources: [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog); [Extensions overview](https://modelcontextprotocol.io/extensions/overview)
- **Progress/cancellation (2026-07-28):**
  - `notifications/progress` and `notifications/message` flow on the request's own response stream.
  - On HTTP, closing the SSE stream is the cancel signal. `notifications/cancelled` is used only on stdio.
  - Source: [Streamable HTTP](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http)
- **Logging:** the server MUST NOT emit `notifications/message` unless the request carried `io.modelcontextprotocol/logLevel`. Logging is deprecated in favour of stderr or OpenTelemetry. — [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **Resources:** `resources/subscribe` was replaced by `subscriptions/listen` with `resourceSubscriptions`. Resource not found is now -32602 (SEP-2164). — [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **`_meta` conventions:**
  - Reserved `io.modelcontextprotocol/*` keys carry protocolVersion, clientInfo, clientCapabilities, serverInfo, logLevel and subscriptionId.
  - OpenTelemetry keys are `traceparent`/`tracestate`/`baggage`.
  - Third-party extension identifiers should use a reversed domain prefix, for example `com.example/…`.
  - Sources: [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog); [Extensions overview](https://modelcontextprotocol.io/extensions/overview)
- **Other extensions:**
  - MCP Apps (`io.modelcontextprotocol/ui`, Stable).
  - Skills over MCP (Beta).
  - Events (Beta).
  - Experimental repositories: tool-annotations ("action metadata and trust"), interceptors, variants, file-uploads, filesystems.
  - Source: [Extensions overview](https://modelcontextprotocol.io/extensions/overview)

### Inferences
- A vendor-specific per-tool policy in `_meta` (for example `_meta["lexlink/policy"]`) is consistent with the spec's namespaced-`_meta` model. A reversed-domain prefix would be more conventional than a bare `lexlink/` prefix. The experimental tool-annotations extension may later standardize some of this metadata.
- Sending large judgment texts as `resource_link` items, rather than inline, aligns with the spec. Plain text also remains the compatibility baseline when `structuredContent` is used.

### Gaps
- The individual annotation hint names (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) were not visible in the fetched 2026-07-28 Tools page text. They come from the 2025-03-26 addition (PR #185), but the exact current names are 미확인 in this pass.
- No official guidance found on maximum result size or on a client-side limit for the number of tools exposed. The spec only offers pagination, caching and deterministic order.

## 5. Server discovery: Registry, server.json, Server Cards, .well-known

### Takeaway
The official MCP Registry is still in **preview**. It holds metadata only, uses `server.json`, and has namespaces verified via GitHub, DNS or HTTP. It is meant for aggregators and not for direct consumption by hosts. Pre-connection HTTP discovery is the **Server Cards** extension: SEP-2127 is Final, and the extension is at Beta. Its recommended location is `<streamable-http-url>/server-card`, with domain-level discovery through an AI Catalog at `/.well-known/ai-catalog.json`.

### Cited Findings
- **Registry preview:** "currently in preview. Breaking changes or data resets may occur before general availability."
  - Names use reverse DNS, for example `io.github.user/server-name`, verified via GitHub, DNS or HTTP challenges.
  - The Registry does not support private servers; for those, host your own registry that implements the OpenAPI spec.
  - Host applications should consume downstream registries, not the official one directly.
  - Source: [Registry about](https://modelcontextprotocol.io/registry/about)
- **SEP-2127 Server Cards:**
  - Status Final, Extensions Track, created 2026-01-21.
  - A card describes remote connectivity only: identity, transport endpoints, headers and supported protocol versions.
  - It deliberately excludes tools, resources, prompts and capabilities.
  - It is hosted at any URI, with `<streamable-http-url>/server-card` recommended. An AI Catalog at `/.well-known/ai-catalog.json` can link to cards.
  - If a card disagrees with live `server/discover`, clients SHOULD prefer `server/discover`.
  - Cards MUST NOT contain credentials or internal topology.
  - Source: [SEP-2127](https://modelcontextprotocol.io/seps/2127-mcp-server-cards)
- Server Cards are listed as "Beta, destination not yet stated" in `ext-server-card`. — [Extensions overview](https://modelcontextprotocol.io/extensions/overview)
- **Competing IETF individual drafts** (not MCP-adopted): draft-serra-mcp-discovery-uri (`/.well-known/mcp-server`, `mcp:` URI scheme) and draft-morrison-mcp-dns-discovery. — [IETF datatracker](https://datatracker.ietf.org/doc/draft-serra-mcp-discovery-uri/) (search-result level only, **[proposed]**)
- **`server/discover`** is the in-protocol runtime discovery: supported versions, capabilities and identity, with `ttlMs`/`cacheScope`. — [Extensions overview](https://modelcontextprotocol.io/extensions/overview); [Versioning](https://modelcontextprotocol.io/specification/versioning)

### Inferences
- A private, auth-gated server, such as one restricted to app users, does not qualify for the public Registry. A Server Card is optional, and it is useful only if third-party clients need to auto-configure.

### Gaps
- Registry API version and freeze status, and current `server.json` schema version: not fetched (미확인).

## 6. Governance and SEP process

### Takeaway
MCP was donated by Anthropic to the **Agentic AI Foundation (AAIF)**, a directed fund under the Linux Foundation, announced 2025-12-09. The technical direction stays with the MCP maintainers. SEPs are PR-based files in `seps/` (SEP-1850). A feature lifecycle policy with a deprecation window of at least 12 months was adopted in 2026-07-28 (SEP-2596).

### Cited Findings
- **AAIF:**
  - Anthropic donated MCP to the AAIF (LF directed fund), announced 2025-12-09. MCP is a founding project alongside Block's goose and OpenAI's AGENTS.md.
  - Per Anthropic, the existing governance model continues and the LF "will not dictate the technical direction".
  - Sources: [MCP blog 2025-12-09](https://blog.modelcontextprotocol.io/posts/2025-12-09-mcp-joins-agentic-ai-foundation/); [Linux Foundation press release](https://www.linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-agentic-ai-foundation) (search-snippet level)
- The 2026-07-28 blog footer reads "Model Context Protocol a Series of LF Projects, LLC". — [MCP blog 2026-07-28](https://blog.modelcontextprotocol.io/posts/2026-07-28/)
- **Governance SEPs in 2025-11-25:** governance structure (SEP-932), communication (SEP-994), Working and Interest Groups (SEP-1302), SDK tiering (SEP-1730). — [2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog)
- **2026-07-28 process changes:**
  - PR-based SEP workflow, with PR-derived numbering and sponsors (SEP-1850).
  - Feature lifecycle Active → Deprecated → Removed, with at least 12 months in Deprecated or 90 days under expedited removal (SEP-2596).
  - Source: [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog); [Versioning](https://modelcontextprotocol.io/specification/versioning)
- **Extension lifecycle (SEP-3392):**
  - Stages are Experimental → Beta → Stable, or promotion to core.
  - Stable requires two interoperating implementations and a conformance scenario.
  - Extensions are always opt-in.
  - Source: [Extensions overview](https://modelcontextprotocol.io/extensions/overview)

### Gaps
- Exact AAIF membership, the date MCP became an LF project, and the current Core Maintainer list were not verified beyond search snippets.

## 7. Official guidance: rate limiting, error codes, large responses/pagination, client tool limits

### Takeaway
The spec mandates server-side rate limiting of tools but defines no 429 contract. It has a formal error-code allocation, plus pagination and caching for lists. It sets no limits on response size or on the number of tools.

### Cited Findings
- Servers **MUST** "Rate limit tool invocations". Clients SHOULD time out tool calls and log usage. — [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)
- Server Card discovery endpoints SHOULD be rate-limited. — [SEP-2127](https://modelcontextprotocol.io/seps/2127-mcp-server-cards)
- **Error codes (2026-07-28):**
  - -32000..-32019 are implementation-defined, with existing SDK usage grandfathered. -32020..-32099 are reserved for MCP.
  - `HeaderMismatch` = -32020, `MissingRequiredClientCapability` = -32021, `UnsupportedProtocolVersion` = -32022.
  - Resource not found = -32602.
  - Source: [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **Pagination and caching:** `tools/list` supports a `cursor`/`nextCursor` pair. Required `ttlMs`/`cacheScope` (`public`|`private`) on discover, list and read results (SEP-2549). — [2026-07-28 Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools); [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)
- **Input validation:** failures are tool execution errors (`isError`), not protocol errors (SEP-1303, 2025-11-25). — [2025-11-25 changelog](https://modelcontextprotocol.io/specification/2025-11-25/changelog)

### Inferences
- Because `tools/list` MAY vary by authorization, a server can filter tools by caller. The client still decides what to expose to the model; the spec only says applications SHOULD make the exposed tools clear in their UI.

### Gaps
- No official guidance found on 429/Retry-After, maximum payload size, or recommended per-client tool-count limits. These are 미확인 and could be covered by client-vendor docs, which are outside this scope.
