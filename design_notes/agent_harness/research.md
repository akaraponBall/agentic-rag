# Pluggable agent harness for a multi-tenant SaaS: research findings

Date: 2026-12-04

Scope: this note collects primary-source findings for a pluggable, server-side agent harness in a B2B multi-tenant SaaS that also ships on-prem. The harness must answer questions with citations over documents, tables, live databases and SaaS connectors under per-department ACLs. It must take write actions through external APIs only after the user confirms, compute in a server-side sandbox, and route turns to a self-hosted model when confidential data enters the context, while meeting Thailand PDPA, Thai data residency and full-audit requirements. The note covers the plugin contract (A), classification routing (B), tenancy and ACL (C), token reduction with evals (D), confirmations and sandboxing (E), security and compliance (F), channels (G), and a recommended architecture (H). Sourced facts carry an inline URL. Text marked "Recommendation:" or "Inference:", table columns headed "Recommendation", and all of section H are my own judgment. The reference repo was read for grounding only (§0). This is research, not a build plan.

## 0. Reference code: what transfers and what is missing

Read: `AGENTS.md`, `docs/SPEC.md`, `docs/ROADMAP.md`. Skimmed: `agent_with_tools/cli.py`,
`mcp_connections.py`, `observability.py`, `structured/tools.py`, `structured/query.py`,
`articles/tools.py`. All statements in this section come from those files.

### Ideas that transfer

| Idea in the reference app | Where | Why it transfers |
| --- | --- | --- |
| Typed query instead of free SQL: the model emits a Pydantic `Query` (`select`, `where`, `sort`, `limit`, `extra="forbid"`), compiled to read-only SQL with bound parameters, a 4-second deadline, a 24,000-byte result budget and ≤100 rows | `structured/query.py`, SPEC "Query execution" | Same pattern is the safest contract for live DB/ERP plugins: the model never writes SQL, the plugin owns the compiler, the ACL predicate and the budget. |
| Discover → inspect → query tool chain (`search_csv` → `inspect_csv` → `query_csv`) with opaque column IDs (`c1`, `c2`) | `structured/tools.py`, SPEC "Tool surface" | Keeps schemas out of the prompt until needed (a form of progressive disclosure, see D). |
| Bounded tool arguments (query 1–4,000 chars, limit 1–8, ≤100 document IDs, neighbors ≤2) | `articles/tools.py`, SPEC "Tool surface" | Bounds are the cheapest compact-result control. |
| Citations as data: chunk ID, path, line range, document revision; dataset version + checksum + filters | SPEC "Article ingestion", "Query execution" | Directly needed for "Q&A with citations" and for the audit log. |
| Tool errors returned as safe model-visible messages (`QueryError`, `failure_error_function`) | `structured/tools.py`, `articles/tools.py` | Plugin contract should separate "safe to show the model" from internal errors. |
| Per-turn budgets: 8 model calls, 10 tool calls, 180 s deadline; MCP schemas counted in context estimate | SPEC "Question to answer", "Optional web connections" | Budgets are a harness concern, not a plugin concern. |
| Turn rollback: failed or cancelled turns restore pre-turn history | SPEC "Conversation lifecycle" | Needed for confirmed write actions and for audit consistency. |
| MCP via SDK `MCPServerStdio` / `MCPServerStreamableHttp` with `tool_filter` allowlist and cached tool lists | `mcp_connections.py` | Allowlist + cached list is the right default; extend to per-user filters. |
| Tracing: isolated OpenTelemetry provider, OpenInference → Langfuse, default OpenAI exporter disabled, credential masking | `observability.py`, SPEC "Diagnostics and tracing" | Exactly the pattern needed for data residency (no trace leaves the region). |
| Hybrid dense + English–Thai BM25 with RRF and BM25 fallback on embedding outage | SPEC "English–Thai BM25", "Query behavior" | Thai-aware lexical search is directly reusable. |
| Index fingerprints and atomic snapshot publish | SPEC "Article ingestion" | Reusable for per-tenant re-index without downtime. |

### Gaps for a multi-tenant SaaS

| Gap | Evidence in the reference app |
| --- | --- |
| No tenancy | One embedded Qdrant and one SQLite catalog per process; SPEC states embedded Qdrant holds "a single-process lock". |
| Identity is the OS user | "The operating system UID supplies the principal"; checks "assume a private state directory and a trusted local operator" (SPEC "Access"). |
| No document-level ACL | Article search filters by document IDs only; no principal or group filter. |
| No confidentiality labels or routing | One configured chat model per process (`ModelCaller`). |
| Not stateless | `SQLiteSession` on local disk; embedded Qdrant; session key bound to a local fingerprint. |
| MCP auth missing | "The connector lacks remote OAuth, token refresh, and configurable HTTP authentication headers" (SPEC "Optional web connections"). |
| No confirmation flow for writes | Tool surface is read-only; no approval/interrupt handling. |
| Traces contain content | "Traces can include conversation history, article passages, and CSV results" (SPEC "Diagnostics and tracing"); fine on-prem, needs a policy in SaaS. |
| No audit log | JSONL diagnostics deliberately exclude conversation text and tool payloads; no immutable per-question/per-action record. |

## A. Plugin contract

### A.1 Extension points compared

MCP facts below are from the spec revision **2026-07-28**, which `https://modelcontextprotocol.io/specification/latest` resolved to on 2026-12-04.

| Concern | MCP 2026-07-28 | OpenAI Agents SDK (Python) | Claude Agent SDK + Agent Skills | Pydantic AI (one extra idea) |
| --- | --- | --- | --- | --- |
| Unit of extension | Server exposing **tools** ("functions for the AI model to execute"), **resources** ("context and data"), **prompts** ("templated messages and workflows for users") ([spec](https://modelcontextprotocol.io/specification/2026-07-28)) | `FunctionTool`, hosted tools, agents-as-tools, MCP servers, handoffs ([tools](https://openai.github.io/openai-agents-python/tools/)) | Built-in tools, hooks, subagents, MCP, permissions, sessions, skills, plugins ([SDK overview](https://code.claude.com/docs/en/agent-sdk/overview)) | `AbstractToolset` with `get_tools(ctx)` / `call_tool(...)` ([toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)) |
| Process boundary | Yes: stdio = "client-launched subprocess"; Streamable HTTP = "each message is an HTTP POST to a single MCP endpoint" ([transports](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports)) | In-process (function tools) or MCP | In-process / MCP; the SDK "runs the Claude Code binary" ([overview](https://code.claude.com/docs/en/agent-sdk/overview)) | In-process or MCP |
| Auth | OAuth 2.1-based framework for HTTP; "Implementations using an STDIO transport SHOULD NOT follow this specification, and instead retrieve credentials from the environment" ([authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization)) | Not defined by SDK; `tool_meta_resolver` "injects per-call MCP `_meta` payloads" ([mcp](https://openai.github.io/openai-agents-python/mcp/)) | API-key auth; claude.ai login not allowed for third-party products ([overview](https://code.claude.com/docs/en/agent-sdk/overview)) | Docs show connecting "to an MCP server with per-user credentials" via a dynamic toolset ([toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)) |
| Per-user tool visibility | List endpoints "no longer vary per-connection" in 2026-07-28 ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)) | Dynamic `tool_filter` callable receiving `run_context`, `agent`, `server_name` ([mcp](https://openai.github.io/openai-agents-python/mcp/)) | Permissions "control which tools run automatically, which need approval" | `FilteredToolset` evaluated "ahead of each step of the run" with the run context; `DynamicToolset` built per run ([toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)) |
| Approval | Spec: "there SHOULD always be a human in the loop with the ability to deny tool invocations" ([tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)); elicitation for user input | `needs_approval` → interruptions → serializable `RunState` ([HITL](https://openai.github.io/openai-agents-python/human_in_the_loop/)) | Permissions + hooks | `ApprovalRequiredToolset` ([toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)) |
| Guardrails | — | Input, output, and tool input/output guardrails with tripwires ([guardrails](https://openai.github.io/openai-agents-python/guardrails/)) | Hooks | `WrapperToolset.call_tool` override |
| Memory / sessions | 2026-07-28 removed protocol sessions and `Mcp-Session-Id`; "Servers that need cross-call state use explicit, server-minted handles passed as ordinary tool arguments" ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)) | `Session` protocol; SQLite, Redis, SQLAlchemy, MongoDB, Dapr, OpenAI Conversations backends ([sessions](https://openai.github.io/openai-agents-python/sessions/)) | Sessions: "resume or fork later" | — |
| Observability | Logging feature deprecated; "use OpenTelemetry instead of Logging" ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)) | `add_trace_processor()` / `set_trace_processors()` ([tracing](https://openai.github.io/openai-agents-python/tracing/)) | — | — |
| Instruction packs | Extension "Skills over MCP" ([spec](https://modelcontextprotocol.io/specification/2026-07-28)) | — | Agent Skills with 3-level progressive disclosure ([skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)) | — |
| Model portability | n/a (model-agnostic protocol) | Per agent, per run (`ModelProvider`), global client; Any-LLM/LiteLLM adapters are "best-effort, beta" ([models](https://openai.github.io/openai-agents-python/models/)) | Claude models only (inference from docs: API key auth to Anthropic; no non-Claude provider documented on the overview page) | Multi-provider |

Other MCP 2026-07-28 facts relevant to a plugin platform:
- Roots, Sampling and Logging are deprecated: "new implementations should not add support for them … integrate directly with LLM provider APIs instead of Sampling" ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)). Recommendation: the harness never lets a plugin call a model through the client; this also keeps confidential data from leaving through plugin-initiated sampling.
- SSE resumability was removed: "A broken response stream loses the in-flight request; clients MUST re-issue it as a new request" ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)). Inference: write tools need idempotency keys.
- Extensions listed with the spec: Tasks ("asynchronous execution of long-running operations … durable handles"), Skills over MCP, MCP Apps ([spec](https://modelcontextprotocol.io/specification/2026-07-28)).
- Tool results carry `structuredContent` that conforms to an optional `outputSchema`; "`structuredContent` is server-produced result data and is unrelated to LLM 'structured outputs'" ([tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)).
- "Clients MUST consider tool annotations to be untrusted unless they come from trusted servers" ([tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)). So a marketplace plugin's `readOnlyHint` cannot decide whether confirmation is needed.

MCP authorization (HTTP transports), verbatim requirements from the [authorization spec](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization):
- "MCP servers MUST implement OAuth 2.0 Protected Resource Metadata (RFC9728)."
- Clients "MUST implement Resource Indicators for OAuth 2.0 as defined in RFC 8707"; the `resource` parameter "MUST be included in both authorization requests and token requests" and "MUST identify the MCP server".
- "MCP servers MUST validate that access tokens were issued specifically for them as the intended audience … MCP servers MUST NOT accept or transit any other" tokens.
- Client registration: Client ID Metadata Documents, pre-registration, or Dynamic Client Registration; DCR "is deprecated and retained for backwards compatibility".
- Scopes: clients "SHOULD follow the principle of least privilege", with step-up via `WWW-Authenticate` scope challenges.

### A.2 Recommendation: one plugin contract

Recommendation: **MCP (2026-07-28, Streamable HTTP only) is the single external plugin contract**, wrapped by a thin harness-side manifest. In-house first-party plugins may be in-process for latency but must implement the same manifest and the same tool/resource shapes so they can be moved out of process without change.

Why: MCP is the only option that is (a) language-neutral, so customer developers and third parties can write plugins in any language; (b) a process/network boundary by construction; (c) has a standard OAuth resource-server model with audience binding; (d) is supported as a client by the OpenAI Agents SDK, Claude Agent SDK and Pydantic AI, so it does not lock the harness to one loop library.

Recommendation: the harness manifest (not part of MCP; our own) declares, per plugin:

| Field | Purpose |
| --- | --- |
| `kind` | `tool`, `connector` (data source with ACL sync), `model`, `memory`, `guardrail`, `observer` |
| `tools[].effect` | `read` / `write` / `compute`. Set by our review, not trusted from MCP annotations (spec: annotations untrusted). `write` ⇒ always confirm. |
| `data_classification_max` | Highest confidentiality level the plugin is allowed to receive or return. |
| `output_label` | How results are labelled: `from_source` (connector returns per-item labels) or a fixed level. |
| `egress` | Allowed outbound hosts (used by the sandbox/network policy). |
| `oauth` | Upstream provider and minimal scopes; tokens held by the plugin, never by the model. |
| `residency` | Where it may run (`th-only`, `any`). |
| `evals` | Required eval suite ID (see D). |

Models, memory, guardrails and observers are not MCP concepts. Recommendation: make them **in-process interfaces** of the harness that mirror the SDK seams already documented: model = the SDK `Model`/`ModelProvider` interface ([models](https://openai.github.io/openai-agents-python/models/)); memory = the SDK `Session` protocol with the `wrapper` parameter that passes run context "for tenant routing, authorization, or other app-specific storage decisions" ([sessions](https://openai.github.io/openai-agents-python/sessions/)); guardrails = SDK guardrails/tool guardrails ([guardrails](https://openai.github.io/openai-agents-python/guardrails/)); observability = trace processors / OpenTelemetry ([tracing](https://openai.github.io/openai-agents-python/tracing/)). These are only authored by our team, so they don't need a process boundary.

Recommendation: borrow Pydantic AI's toolset-wrapper idea for the harness internals regardless of loop library: every plugin's tools pass through composable wrappers (`filtered` by user ACL → `approval_required` for writes → `labelled` for classification → `logged` for audit). That makes each policy a small, separately testable unit (principle 4).

### A.3 Isolating marketplace and customer-authored plugins

Sourced requirements:
- Token passthrough is forbidden: "The MCP server MUST NOT use the client's credentials for the third-party service" ([elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation)); the [security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices) explain the confused-deputy and audit-trail risks of passthrough.
- For third-party credentials, URL-mode elicitation: "The third-party credentials MUST NOT transit through the MCP client", "The user MUST authorize the MCP server directly", and the MCP server "must be stateful" for those tokens ([elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation)). Form mode "MUST NOT" be used for passwords, API keys or tokens.
- Local-server risks and mitigations: "Execute MCP server commands in a sandboxed environment with minimal default privileges", "Launch MCP servers with restricted access to the file system, network, and other system resources" ([security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)).
- SSRF: clients "SHOULD block requests to private and reserved IP address ranges", including `169.254.0.0/16` cloud metadata; "Avoid implementing IP validation manually" ([security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)).
- Progressive least-privilege scopes with step-up challenges ([security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices)).
- Skills from untrusted sources: "a malicious Skill can direct Claude to call tools or run code in ways that don't match the Skill's stated purpose" ([skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)).

Recommendation (isolation model):

| Plugin author | Where it runs | Network | Credentials |
| --- | --- | --- | --- |
| Our team | In-process or our MCP services | Our egress policy | Platform service identity + per-user delegated tokens from the token vault |
| Customer developers | Remote MCP server they host (on-prem/hybrid), or a per-tenant container we host | Customer-controlled; from our side only the MCP endpoint is reachable | Their own OAuth AS or our AS; audience-bound tokens per RFC 8707 |
| Marketplace third party | Per-tenant gVisor/Firecracker-class container (see E), no shared filesystem, read-only image | Default-deny egress; only manifest-declared hosts via an egress proxy; private ranges blocked | Never sees platform credentials; receives only an audience-bound token for itself, minted per user per call |

Recommendation (data scoping so a plugin never sees beyond the user's permissions):
1. The harness, not the plugin, authenticates the end user and mints a short-lived token **for that plugin's audience** carrying `tenant_id`, `user_id`, groups and the max classification the user may read. The plugin must validate audience (MCP MUST).
2. Connector plugins that call SaaS APIs use **the user's own delegated OAuth grant** (stored by the plugin or by a vault the plugin calls), so the upstream API enforces the user's real permissions. Never a tenant-wide admin token for query-time reads (admin tokens are allowed only for index-time ACL sync, see C).
3. Results from any plugin pass through the harness `labelled` + `filtered` wrappers, which drop items whose ACL does not include the user and attach classification labels before anything enters the model context.
4. Marketplace plugins are not given write tools unless reviewed; all `write` tools require confirmation regardless of what the plugin declares.

## B. Classification-aware model routing

Requirement restated: every chunk/row carries a confidentiality level; once content above the tenant's threshold enters the context, that model call and every later call that reuses the context must run on a self-hosted model.

### B.1 Prior art: label propagation in a shipping product (Microsoft Purview + Copilot)

| Fact | Source |
| --- | --- |
| "Microsoft Copilot only surfaces organizational data to which individual users have at least view permissions." | [M365 Copilot privacy](https://learn.microsoft.com/en-us/copilot/plan/microsoft-365-copilot-privacy) |
| For encrypted labelled content, "users must have the EXTRACT usage right, as well as VIEW, for the AI apps to return the data." | [Purview for AI](https://learn.microsoft.com/en-us/purview/ai-microsoft-purview) |
| "The highest priority label is displayed in the chat and is used for label inheritance when new AI-generated content is created." | [Purview Copilot considerations](https://learn.microsoft.com/en-us/purview/ai-m365-copilot-considerations) |
| "An inherited label when you create new content will replace a lower priority label that was manually applied." "When an inherited sensitivity label can't be applied, the text won't be added to the destination item." | [Purview Copilot considerations](https://learn.microsoft.com/en-us/purview/ai-m365-copilot-considerations) |
| A DLP policy can block "Microsoft 365 Copilot and agents from processing items with the sensitivity labels selected in this policy." | [DSPM for AI considerations](https://learn.microsoft.com/en-us/purview/dspm-for-ai-considerations) |
| Without labels, apps can still check VIEW/EXTRACT "but there's no automatic inheritance of protection for new items." | [Purview for AI](https://learn.microsoft.com/en-us/purview/ai-microsoft-purview) |

Inference: Purview's model is a **high-water mark**: the output takes the highest-priority label of its inputs, and if the destination can't carry that label, the flow is refused. That is the same rule we need, applied to the *model endpoint* as the destination instead of a document. I found no Microsoft source describing routing to a different model by label; Purview's documented actions are filter/block/inherit.

### B.2 Research: information-flow control for agents

| Paper | Mechanism | Reported result |
| --- | --- | --- |
| CaMeL, Google DeepMind et al., [arXiv:2503.18813](https://arxiv.org/abs/2503.18813) | "explicitly extracts the control and data flows from the (trusted) query; therefore, the untrusted data retrieved by the LLM can never impact the program flow"; uses "a notion of a capability to prevent the exfiltration of private data over unauthorized data flows by enforcing security policies when tools are called." | "solving 77% of tasks with provable security (compared to 84% with an undefended system) in AgentDojo" |
| FIDES, Microsoft, [arXiv:2505.23643](https://arxiv.org/abs/2505.23643) | "a planner that tracks confidentiality and integrity labels, deterministically enforces security policies, and introduces novel primitives for selectively hiding information"; characterises "the class of properties enforceable by dynamic taint-tracking". | "complete a broad range of tasks with security guarantees" in AgentDojo (abstract gives no single number) |
| Design Patterns for Securing LLM Agents against Prompt Injections, [arXiv:2506.08837](https://arxiv.org/abs/2506.08837) | Catalogue of patterns. Only the title and metadata were retrieved; I did not read the body, so I don't cite its contents. | — |

Inference: both papers attach labels to *values* and enforce policy deterministically at a boundary (tool call), outside the LLM. For us the boundary is "send context to model X". Taint is monotone: a label is only ever raised within a context, never lowered, unless the tainted items are removed from the context.

### B.3 What the frameworks support for per-request model switching

| Seam | Granularity | Can it see labels? | Source |
| --- | --- | --- | --- |
| `Agent.model` | Per agent | No (static) | [models](https://openai.github.io/openai-agents-python/models/) |
| `RunConfig.model` / `model_provider` | Per run: "a global LLM model to use, irrespective of what `model` each Agent has"; typed `str | Model | None` ([RunConfig ref](https://openai.github.io/openai-agents-python/ref/run/)) | A string is fixed before the run; a `Model` instance can decide per call (B.4 option a) | [running agents](https://openai.github.io/openai-agents-python/running_agents/) |
| Handoff to an agent bound to a self-hosted model | Per handoff | "Handoffs are represented as tools to the LLM", so the model decides: **not a guarantee**. Also: "Treat the receiving agent and its model provider as recipients of the forwarded history." | [handoffs](https://openai.github.io/openai-agents-python/handoffs/) |
| Custom `Model` implementation | Per model call | `get_response(system_instructions, input, model_settings, tools, output_schema, handoffs, tracing, *, previous_response_id, conversation_id, prompt)`: **no run-context parameter** | [Model interface](https://openai.github.io/openai-agents-python/ref/models/interface/) |
| `call_model_input_filter` | Per model call; receives agent, context and the full prepared input | Yes (has context), but returns only `ModelInputData`, cannot pick the model | [running agents](https://openai.github.io/openai-agents-python/running_agents/) |
| Tool output guardrails | Per tool call; "can replace the output or raise a tripwire" | Yes | [guardrails](https://openai.github.io/openai-agents-python/guardrails/) |

Not documented by any source I fetched: a built-in "route this call to model B if the context contains label L" feature in the OpenAI Agents SDK, the Claude Agent SDK, or Pydantic AI.

### B.4 Recommendation: deterministic high-water-mark routing

Recommendation (mechanism):
1. **Labels at the source.** Every connector returns items as `{content, citation, acl, label}`. Plugins cannot omit `label`. Items with no label get the tenant's default, which should be the *highest* level (fail closed).
2. **Label wrapper on every tool result.** A harness wrapper, implemented as a tool output guardrail or a wrapper around the tool, raises the session's `context_label = max(context_label, item.label)` **before** the result is appended to the context.
3. **Routing at the model seam.** Inference from B.3: because `Model.get_response` has no run context, use one of:
   - (a) **Per-turn router `Model` instance.** `RunConfig.model` is typed `str | Model | None` and is "The model to use for the entire agent run. If set, will override the model set on every agent" ([RunConfig reference](https://openai.github.io/openai-agents-python/ref/run/)).
     - For each turn, the stateless worker builds a fresh router object holding a reference to the same per-turn label state that the label wrapper updates, and passes it as `RunConfig.model`.
     - On every `get_response` call, the router reads the current label and delegates to the cloud or self-hosted backend.
     - This is deterministic, needs no context variable and no re-run, and adds no model decision.
   - (a′) **Fallback: a context variable set in `call_model_input_filter`.** This works only if the SDK calls the filter and `get_response` in the same asyncio task. I haven't verified that, so it is not the primary mechanism.
   - (b) **Tripwire and re-run.** A tool output guardrail trips when a result's label exceeds what the current model allows. The harness then re-runs the turn from the saved state, with `RunConfig.model` set to self-hosted. This is simpler but costs a re-run.
   - (c) **Handoff.** Rejected as the enforcement mechanism, because the model chooses whether to hand off.
   - Recommendation: use (a), with (b) as a defensive backstop. The cloud backend refuses any request whose label exceeds the tenant's cloud ceiling, so a routing bug fails closed.
   - **Required with (a): client-side history only.** Don't use `previous_response_id`, `conversation_id`, `auto_previous_response_id` or `OpenAIConversationsSession`. With server-managed state, the prepared payload "may already represent only the new-turn delta rather than a full replay of earlier history" ([running agents](https://openai.github.io/openai-agents-python/running_agents/)). A switch to the self-hosted model would then lose the earlier context. Server-managed state would also keep tainted history at the cloud provider, which breaks both the label rule and residency.
4. **Sticky and persisted.** Store `context_label` with the session record. Later turns that load this history start at that label. A compaction summary inherits the max label of what it summarised, matching the Purview "highest priority label … used for label inheritance" rule. The label can only drop by starting a new conversation, or by explicitly evicting the tainted items and their derived summaries. Treat eviction as an audited action.
5. **Every model-like call is in scope**, not only chat completions:
   - query embeddings. The reference app embeds raw chunk and query text (SPEC "Article ingestion"), so confidential documents need a self-hosted embedder at index time too.
   - rerankers
   - guardrail and moderation classifiers
   - LLM-as-judge evaluations
   - title and summary generation
   - trace export. The reference app sends traces with passages to Langfuse (SPEC "Diagnostics and tracing").
6. **Egress after taint.** Once `context_label` is above public, tools with external egress (web search, third-party plugins whose `data_classification_max` is lower) are disabled for the rest of the session, or need confirmation that shows the outgoing arguments. Basis: CaMeL's capability check at tool-call time ([arXiv:2503.18813](https://arxiv.org/abs/2503.18813)) and the OWASP 2026 prompt-injection entry's "lethal trifecta": "an agent that can simultaneously access private data, ingest untrusted content, and communicate externally has the conditions for high-impact exploitation, and removing any one leg removes them" ([OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)).
7. **Prompt-cache side effect.** Switching models mid-conversation discards the provider prompt cache, because caches are per model and organization. Expect a cold prefix on the first self-hosted call. See D for self-hosted prefix caching.

Recommendation (MVP alternative, for the user to choose):

| Option | How | Pros | Cons |
| --- | --- | --- | --- |
| **Pre-turn routing by clearance** (MVP) | Before the turn, if the user *could* reach data above the threshold through the enabled connectors, run the whole conversation on self-hosted | No mid-turn switch, trivially correct, easy to audit | Over-routes: most questions from cleared users go to the (likely weaker, GPU-bound) self-hosted model |
| **Dynamic high-water mark** (later) | Steps 1–7 above | Cloud model used until confidential data actually appears | More moving parts; needs a label-propagation test suite |

Eval for either option: a **label-leak suite**. Seed each tenant with canary strings in documents at every level. Script multi-turn conversations that pull confidential content in turn *n*, then ask unrelated questions in turn *n+k*. Assert that no request carrying a canary, or any turn after it, reached a cloud endpoint. Check this from the egress proxy logs, not from the harness's own logs. Also measure the accuracy delta of routed turns against the same questions on the cloud model, so the cost of routing is visible.

## C. Permission-aware retrieval and multi-tenancy

### C.1 Tenant isolation in Qdrant

| Option | Qdrant guidance | Fit |
| --- | --- | --- |
| Collection per tenant | "Creating a separate collection for each tenant is rarely the most efficient approach … Only create multiple collections when you have a limited number of tenants that need strict isolation." Qdrant Cloud limits a cluster to "a maximum of 1000 collections" by default. | MVP (<10 tenants) with strict isolation |
| Payload partitioning | One collection; tenant field indexed as `keyword` with `"is_tenant": true`; every query filters on it. For many tenants, set `payload_m` (e.g. 16) and `m: 0` to build per-tenant graphs instead of a global index. | Many small tenants |
| User-defined sharding / tiered multitenancy | Dedicated shard per large tenant; "trades some resource overhead … for stronger isolation, and works best for a modest number of large tenants"; tiered mode keeps small tenants in a shared shard and lets you "promote" a tenant to a dedicated shard. | Growth phase |

Source for all rows: [Qdrant multitenancy](https://qdrant.tech/documentation/manage-data/multitenancy/).

Recommendation:
- MVP uses one **collection per tenant** in a server-mode Qdrant. The reference app's embedded Qdrant is single-process, so it can't serve a stateless worker pool.
- The collection name is derived from the authenticated tenant in harness code and never from model or tool arguments.
- Inside the collection, store `acl_principals` (users and groups allowed) and `label` as indexed payload fields. Every search adds a mandatory filter `acl_principals ∈ user.principals AND label ≤ user.clearance`.
- Move to tiered multitenancy once tenant count or collection overhead requires it. The filter code doesn't change.

### C.2 Per-user/department ACL at retrieval time, synced from connectors

Facts for ACL sync:
- Google Drive: each permission has a `type` (`user`, `group`, `domain`, `anyone`) and a `role` (`owner`, `organizer`, `fileOrganizer`, `writer`, `commenter`, `reader`). `permissionDetails` "enumerates all inherited and direct file permissions", with `inheritedFrom` ([Drive sharing](https://developers.google.com/workspace/drive/api/guides/manage-sharing)).
- Microsoft Graph: list permissions returns "the effective sharing permissions on a driveItem", which come from the item itself and from "the DriveItem's ancestors" (`inheritedFrom`) ([Graph list permissions](https://learn.microsoft.com/en-us/graph/api/driveitem-list-permissions?view=graph-rest-1.0)).
- Graph delta: `Prefer: deltashowsharingchanges` "requires you to use `Prefer: deltashowremovedasdeleted` and `Prefer: deltatraversepermissiongaps`", and "to process permissions correctly your application will need to request Sites.FullControl.All permissions" ([Graph delta](https://learn.microsoft.com/en-us/graph/api/driveitem-delta?view=graph-rest-1.0)).
- Microsoft's own model for external content ACLs uses entries with `accessType` `grant`/`deny` and `type` `user`, `group`, `everyone`, `everyoneExceptGuests`, `externalGroup` ([Graph connectors acl](https://learn.microsoft.com/en-us/graph/api/resources/externalconnectors-acl?view=graph-rest-1.0)).
- Not fetched or verified: Slack and Notion permission APIs, Google Drive change-notification behaviour for permission changes, and Google group-membership expansion (Admin SDK). The design below assumes connectors can list item ACLs and group memberships. Verify this per connector.

Recommendation (two-layer enforcement):

| Layer | When | What |
| --- | --- | --- |
| Index-time ACL (primary) | Connector sync with an admin/app credential | Store normalised `acl = [{type, id, grant/deny}]` per item, using the Graph connector ACL shape as the model, plus the tenant's group-membership table. Expand groups at query time, not index time, so a membership change doesn't require re-indexing. |
| Query-time re-check (for staleness) | Before an item enters the context | For high labels, or when the item's ACL was synced more than *N* minutes ago, re-check with the **user's delegated token** (e.g. a GET on the item). Drop the item on a 403/404. |

- Inference: the index is always stale by the sync interval. The query-time re-check bounds the leak window for sensitive items at the cost of one API call per item. Make *N* a tenant setting.
- Graph's `Sites.FullControl.All` requirement for permission deltas is a very broad grant. Customers may refuse it, so plan for a lower-privilege periodic full permission scan as the fallback.
- Eval: a **permission-leak suite**. For each tenant fixture, create users in different departments and documents with known ACLs. Assert that retrieval never returns a document outside the user's principals.
  - Include revocation cases: revoke access, then measure the time until the item disappears from results, which is the staleness window.
  - Include deny-overrides-grant cases.
  - Run it on every connector plugin release.

### C.3 Live DB/ERP with least privilege

Facts:
- PostgreSQL row security: "If no policy exists for the table, a default-deny policy is used". "Superusers and roles with the `BYPASSRLS` attribute always bypass the row security system"; "Table owners normally bypass row security as well" unless `FORCE ROW LEVEL SECURITY` is set ([PostgreSQL RLS](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)).
- Policy expressions that consult other tables "can create race conditions that could allow information leakage if care is not taken" (same source).

Recommendation:
1. The model never writes SQL. Reuse the reference app's typed-query compiler (§0) per data source. The DB plugin owns the allowed tables, columns, aggregates, row limit, deadline and byte budget.
2. Connect with a **read-only role that is not the table owner and has no `BYPASSRLS`**. Where the source DB supports it, pass the end user's identity (e.g. a session setting read by an RLS policy) so the DB enforces row scope.
3. Where the ERP can't do row security, the plugin appends a mandatory ACL predicate in the compiler, so it isn't a model-supplied filter. The plugin's eval suite includes "user from dept A asks for dept B rows".
4. Writes to ERP go only through dedicated, confirmed write tools (E), never through the query tool.

### C.4 Stateless workers and an external session store

Facts:
- The OpenAI Agents SDK ships `RedisSession` ("shared memory across workers/services"), `SQLAlchemySession`, `MongoDBSession` and `DaprSession` ([sessions](https://openai.github.io/openai-agents-python/sessions/)).
- A custom session can receive the run context "for tenant routing, authorization, or other app-specific storage decisions" (same source).
- Warning from the same page: "A session ID selects conversation history; the session ID does not authenticate a user or authorize access to that history."
- Paused runs serialize: "`RunState` lets you serialize paused runs and resume them after decisions are made", and resume "could be a different process" ([HITL](https://openai.github.io/openai-agents-python/human_in_the_loop/)).
- MCP 2026-07-28 removed protocol sessions, so remote plugins are stateless per request ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)).

Recommendation:
- Workers hold no conversation state. Per turn they load the session from Postgres and write it back. The session record holds tenant, user, `context_label` and, when paused, the serialized `RunState`.
- The session key is server-generated and always checked against the authenticated `(tenant_id, user_id)`, because the SDK states that the ID is not authentication.
- Use Postgres, not Redis, for the system of record, so session, audit and approvals share one transactional store. Redis is optional for locks and rate limits.

### C.5 Same harness in multi-tenant SaaS and on-prem

Recommendation (inference; no single source covers this):
- Make every external dependency a plugin selected by configuration: model endpoints, vector store, session store, object store, identity provider, trace sink.
- A tenant is a configuration object: a single-tenant on-prem install is "multi-tenant with one tenant".
- On-prem bundles the self-hosted model server, Qdrant, Postgres and the trace store, with no outbound calls by default. SaaS adds the control plane: tenant provisioning, the marketplace and billing.
- Keep one container image and one Helm chart with profiles. Never fork the code by deployment mode.

## D. Token minimization without losing accuracy

### D.0 The portability gap

Several of the strongest techniques are **provider-hosted features**:
- OpenAI: `ToolSearchTool`, `tool_namespace()` and `defer_loading` are "supported only with OpenAI Responses models" ([models](https://openai.github.io/openai-agents-python/models/)).
- Anthropic: tool search, context editing and compaction are Claude API features ([tool search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool), [context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing), [compaction](https://platform.claude.com/docs/en/build-with-claude/compaction)).

The self-hosted path, which is exactly where confidential turns go (B), gets none of them.

Recommendation: implement each technique **harness-side**, so it works on every model plugin, and use the provider-native version only as an optimisation when the turn is on that provider.

### D.1 Common eval harness (applies to every row below)

Recommendation:
- Extend the reference repo's existing pattern (`evaluations/compare_lexical.py` with `lexical_en_th.json` fixtures, and `evaluations/structured/pilot.py`) into a per-tenant **A/B eval**. Each technique is a flag, and each run reports:
  - answer accuracy (exact or judge-graded against reference answers)
  - citation correctness (cited chunk or row actually supports the claim)
  - abstention correctness
  - tool-selection accuracy
  - input, cached and output tokens
  - p50 and p95 latency
- Anthropic's tool-eval guidance supports this shape: "Each evaluation prompt should be paired with a verifiable response or outcome" and avoid "overly strict verifiers" ([writing tools for agents](https://www.anthropic.com/research/writing-tools-for-agents)).
- Rule: a token technique ships only if accuracy and citation correctness stay inside a pre-agreed non-inferiority margin on English, Thai and mixed sets.
- LLM-as-judge runs on confidential fixtures must use the self-hosted judge (B.4 step 5).

### D.2 Techniques

| Technique | Documented conditions (sourced) | Recommendation: harness-side / self-hosted equivalent | Recommendation: eval to verify accuracy |
| --- | --- | --- | --- |
| **Prompt caching: Anthropic** | Prefix order is "`tools`, `system`, then `messages`". "Cache hits require 100 percent identical prompt segments." Default lifetime 5 min, 1 h at extra cost. Writes cost "25 percent more than base input tokens for 5-minute TTL", reads "10 percent of base input token price". Minimum cacheable length is model-dependent: 512 tokens for Opus 5.5, Opus 5, Sonnet 5.5, Haiku 5.5 and some others; 1,024 for Opus 4.8, Sonnet 5, Sonnet 4.6, Opus 4.1, Opus 4 and Sonnet 4; 2,048 for Opus 4.7 and Mythos Preview. Changes to `tool_choice` or adding/removing images invalidate the cache. "Different organizations never share caches", and on the Claude API caches are also isolated per workspace. ([prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)) | Keep a byte-stable prefix: tool list sorted and frozen per tenant/role, then system prompt, then history. Put per-request data (date, user name, retrieved chunks) **after** the breakpoint. | Caching is lossless by construction. Verify that the cache hit rate (`cache_read_input_tokens`) is >X% and that answers are identical with caching on and off on a fixed seed set. |
| **Prompt caching: OpenAI** | For GPT-5.6 and later: "The minimum cacheable prompt length is 1,024 tokens for GPT-5.6 and later"; explicit breakpoints via `prompt_cache_breakpoint`; cache read is "0.1× uncached input (0.05× for GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.1 Sol, and GPT-6.1 Terra)"; cache write "1.25× for \"30m\"; 2.5× for \"12h\"" in the Responses API. `prompt_cache_key` is "optional for separate cache accounting". For earlier models, a stable key helps routing, but "Keys influence routing; they do not pin requests to a machine or guarantee a cache hit." Retention is model-dependent (`in_memory`, `24h`). ([OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)) | Same prefix discipline. Use `prompt_cache_key = tenant_id` for cost attribution. | Same as above, using `cached_tokens`. |
| **Prefix caching: self-hosted (vLLM)** | "APC reuses only the longest run of full blocks at the start of the prompt that is already cached … a prompt that differs at one token recomputes that block and every block after it". Enable with `enable_prefix_caching=True`. ([vLLM APC](https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/)) | Same stable-prefix rule. One self-hosted pool per tenant, or per tenant group, keeps KV cache from crossing tenants. That a shared pool would let tenants share KV reuse is inference; vLLM documents no tenant isolation. | Latency/TTFT A/B; answers identical on/off. |
| **Tool-definition cost → tool search / deferred loading** | "A typical multiserver setup … can consume ~55k tokens in definitions"; tool search "typically reduces this by over 85 percent". Accuracy "degrades once you exceed 30–50 available tools". Use it with ≥10 tools or >10k tokens of definitions. Standard calling is better with "fewer than 10 tools". ([tool search](https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool)). OpenAI hosted tool search lets "models defer large tool surfaces until runtime" ([tools](https://openai.github.io/openai-agents-python/tools/)). | First filter tools by the user's permissions and the tenant's enabled plugins, which is free and also a security control. Then, if more than ~10 remain, a harness `find_tools(query)` tool does BM25 over the tool name and description catalogue, reusing the reference app's English–Thai BM25, and loads the top-k definitions. Caveat: adding tools mid-conversation breaks the prefix cache unless they are appended. Anthropic documents a `tool_addition` mid-conversation system message that keeps the cache ([prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)). | Tool-selection accuracy (expected tool in the calls) and end-task accuracy with all tools loaded vs searched, at 10/30/100 tools. Also track recall@k of `find_tools`. |
| **Skills progressive disclosure** | Level 1 metadata "~100 tokens per Skill" always loaded. Level 2 instructions "Under 5k tokens" loaded when triggered. Level 3 resources "None until accessed" ([skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview)). Skills rely on "Claude's VM environment … with filesystem access" (same page). | Treat a skill as a plugin-provided **instruction pack**: a name and one-line description in the system prompt, with the body fetched through a `load_skill(name)` tool. No filesystem is needed, so it works with any model. MCP now has a "Skills over MCP" extension for distribution ([spec](https://modelcontextprotocol.io/specification/2026-07-28)). | Trigger precision/recall (was the right skill loaded?) and task accuracy with the full instructions inlined vs progressive. |
| **Context editing (tool-result clearing)** | `clear_tool_uses_20250919` with `trigger`, `keep`, `clear_at_least`, `exclude_tools`. Clearing "Invalidates cached prompt prefixes when content is cleared", so use `clear_at_least` to make it worthwhile ([context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)). | `call_model_input_filter` can "trim history" right before each call ([running agents](https://openai.github.io/openai-agents-python/running_agents/)). Replace old tool results with a stub keeping the **citation IDs** (chunk ID, dataset version), so the answer can still cite and `read_article_chunk` can re-fetch. | Long multi-turn fixtures: accuracy and citation correctness at turn 10+ with and without clearing, plus cache-hit loss. |
| **Compaction** | Three modes: on demand, at a token threshold, or your own summariser. Recent turns can be kept word for word ([compaction](https://platform.claude.com/docs/en/build-with-claude/compaction)). The default summary keeps task overview, current state, discoveries, next steps, and "Context to Preserve" ([context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)). | Own summariser through `session_input_callback` / `call_model_input_filter` ([sessions](https://openai.github.io/openai-agents-python/sessions/)). The summary must carry forward citation IDs and the max label (B.4 step 4), and it runs on the model the label requires. The reference roadmap already lists "History compaction … that preserves provenance and rollback" (`docs/ROADMAP.md`). | Follow-up questions that depend on early-turn facts; compare accuracy before and after compaction. Check that no citation in a post-compaction answer points to a non-existent ID. |
| **Code execution with MCP** (server-side sandbox) | Presenting MCP tools as code files in a sandbox reduced a workflow "from 150,000 tokens to 2,000 tokens". "Intermediate results stay in the execution environment by default". The harness "can tokenize sensitive data automatically" so PII flows between tools "but never through the model". Caveat: "Running agent-generated code requires a secure execution environment with appropriate sandboxing, resource limits, and monitoring." ([code execution with MCP](https://www.anthropic.com/research/code-execution-with-mcp)) | Fits the constraints only as a **server-side** sandbox (E.2). Best for bulk table work (CSV/Excel joins, aggregations) where rows never need to enter the context. The PII-tokenisation idea also reduces what a cloud model sees (B). | Numeric-answer fixtures over tables: exact-match accuracy of sandbox code vs the typed-query tool, with tokens and wall time. Watch for silent wrong code: require the sandbox to return the code alongside the result, for the audit log. |
| **Structured outputs** | "Structured Outputs constrains completed, non-refusal model output to your supplied JSON Schema"; "only Structured Outputs ensure schema adherence" vs JSON mode ([OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs)). vLLM supports `json`, `regex`, `choice`, `grammar` constraints on its OpenAI-compatible server ([vLLM structured outputs](https://docs.vllm.ai/en/latest/features/structured_outputs/)). | Use for tool arguments (typed query), routing/classifier calls and the final answer envelope (`answer`, `citations[]`, `confidence`). Saves retry tokens; the token saving is an inference, since the docs claim adherence, not savings. | Schema-valid rate (should reach 100%), plus answer accuracy with constrained vs free-text final answers. Constrained decoding can change content, so this must be measured. |
| **Routing to small models** | SDK supports "a smaller, faster model for triage, while using a larger, more capable model for complex tasks" per agent ([models](https://openai.github.io/openai-agents-python/models/)). Anthropic positions Haiku 5.5 for "classification, extraction, and routing" ([prompt caching pricing table](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)). | Small model for query rewriting, the Thai/English language ID, title generation and connector selection. The answer-writing model stays large. The label rule (B) still applies to the small model. | Per-subtask accuracy vs the large model on the same inputs. Ship only subtasks within the margin. Re-run when either model version changes. |
| **Compact tool results** | "Implementing some combination of pagination, range selection, filtering, and/or truncation"; Claude Code restricts tool responses "to 25,000 tokens by default"; a `response_format` enum (`concise`/`detailed`) used "~⅓ of the tokens" in Anthropic's example ([writing tools for agents](https://www.anthropic.com/research/writing-tools-for-agents)). | Already in the reference app: result limits, a 24,000-byte CSV result budget, opaque IDs (§0). Make "max result tokens" a manifest field enforced by the harness wrapper, not trusted from the plugin. | Accuracy at each result-size cap, to find the knee; plus the "needed ID was truncated" error rate. |

## E. Confirmed actions and the server-side sandbox

### E.1 Human-in-the-loop approval patterns

| Mechanism | How it works (sourced) | Fit |
| --- | --- | --- |
| OpenAI Agents SDK `needs_approval` | "Tools declare when they need approval, run results surface pending approvals as interruptions, and `RunState` lets you serialize paused runs and resume them after decisions are made." Interruptions carry `agent.name`, `tool_name` and `arguments`. They are "run-wide", including after handoffs and nested `Agent.as_tool()`. `needs_approval` can be a callable on the arguments. `always_approve=True` persists decisions, so "review the approval scope warning". ([HITL](https://openai.github.io/openai-agents-python/human_in_the_loop/)) | Primary pattern. The serialized state lets the approval arrive later, through a different channel and on a different worker. |
| OpenAI SDK MCP `require_approval` | "enables human-in-the-loop approval policies on local MCP tools" ([mcp](https://openai.github.io/openai-agents-python/mcp/)) | Same flow for MCP plugins. |
| SDK restriction | With the experimental hosted multi-agent mode, "SDK tool approval interruptions are not supported" and the docs say to "use that call ID as an idempotency key and enforce any required authorization in application code" ([models](https://openai.github.io/openai-agents-python/models/)) | Avoid that mode for write tools. |
| MCP spec | "there SHOULD always be a human in the loop with the ability to deny tool invocations"; applications SHOULD "Present confirmation prompts to the user for operations" ([tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)) | Normative backing. |
| MCP elicitation | Form mode for structured input with a JSON schema. URL mode for sensitive interactions "that must not pass through the MCP client". Responses are accept / decline / cancel ([elicitation](https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation)) | Use for a plugin needing **missing input** or a **third-party OAuth consent**, not as the write confirmation itself (see below). |
| Pydantic AI `ApprovalRequiredToolset` | Approval decided by a function of run context, tool definition and validated arguments ([toolsets](https://pydantic.dev/docs/ai/tools-toolsets/toolsets/)) | Same idea, as a wrapper. |

Recommendation (confirmation flow):
1. **The harness enforces confirmation, not the plugin.** A plugin could skip elicitation. Any tool whose manifest `effect` is `write` gets `needs_approval=True`, whatever its annotations say (annotations are untrusted per the MCP spec).
2. **Bind the approval to exact arguments.** Store `(run_id, tool_call_id, sha256(canonical_args), approver_user_id, expires_at)`. On resume, re-hash the arguments and reject on mismatch. Show the user a rendered preview generated from the arguments by the plugin's `preview` function, not by the model.
3. **The approver must be the invoking user** unless tenant policy names a different role. In group chats in Teams, Slack or LINE, any member can press a button, so check the clicking identity against the invoking user's identity (see G).
4. **Use idempotency keys.** Pass `tool_call_id` as the upstream idempotency key. MCP 2026-07-28 makes clients re-issue requests after a broken stream ([changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog)), so duplicate delivery can happen.
5. **Audit three events:** proposed, approved or rejected (with who), and executed (with the upstream response ID).
6. Don't offer `always_approve` for write tools in MVP. Decide later whether to allow per-tool standing approvals.

### E.2 Server-side sandbox options (first-party docs)

| Option | Isolation guarantee as documented | Data location | Recommendation: fit for this product |
| --- | --- | --- | --- |
| Anthropic code execution tool | "Internet access: Completely disabled"; "Full isolation from host system and other containers"; container data "retained for up to 30 days"; marked "Not ZDR eligible" ([code execution tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool)) | Anthropic cloud | Not usable for confidential or Thailand-resident data. Possibly usable for public data only. |
| OpenAI Code Interpreter | "A container is a fully sandboxed virtual machine"; it "expires if it is not used for 20 minutes" ([code interpreter](https://developers.openai.com/api/docs/guides/tools-code-interpreter)) | OpenAI cloud | Same restriction. |
| gVisor (`runsc`) | "gVisor provides a strong layer of isolation between running applications and the host operating system. It is an application kernel … written in a memory-safe language (Go) and runs in userspace"; its OCI runtime "integrates with Docker and Kubernetes" ([gVisor](https://gvisor.dev/docs/)) | Self-hosted, any region | **MVP sandbox**: runs on standard Kubernetes nodes, on-prem or in a Thai region. |
| Firecracker microVMs | A VMM "that uses the Linux Kernel Virtual Machine (KVM) to create and run microVMs"; "excludes unnecessary devices and guest-facing functionality to reduce the memory footprint and attack surface"; its mission is "secure, multi-tenant, minimal-overhead execution of container and function workloads"; integrated with Kata Containers ([Firecracker README](https://github.com/firecracker-microvm/firecracker/blob/main/README.md)) | Self-hosted; needs KVM (bare metal or nested virtualisation) | Stronger, VM-level boundary for marketplace plugins and untrusted code at scale. |
| Anthropic sandbox runtime (research preview) | Defines "exactly which directories and network hosts your agent can access, without the overhead of spinning up and managing a container" ([Claude Code sandboxing](https://www.anthropic.com/research/claude-code-sandboxing)) | Self-hosted | A process-level layer, not a multi-tenant boundary on its own. |

Sourced principle: "effective sandboxing requires both filesystem and network isolation. Without network isolation, a compromised agent could exfiltrate sensitive files … without filesystem isolation, a compromised agent could easily escape the sandbox and gain network access" ([Claude Code sandboxing](https://www.anthropic.com/research/claude-code-sandboxing)).

Recommendation:
- Each sandbox session is an ephemeral gVisor pod per (tenant, conversation), with these properties:
  - no network by default
  - data mounted read-only from the harness (the files and tables the user is allowed to see)
  - CPU, memory and time limits
  - destroyed at the end of the conversation or after an idle timeout
- The sandbox's labelled outputs inherit the max label of its inputs.
- If code needs to call tools (the "code execution with MCP" pattern in D), the sandbox reaches the harness through a single proxied endpoint. That endpoint applies the same ACL, label and approval wrappers, so code can't bypass confirmation.
- Move marketplace plugins and the sandbox to Firecracker or Kata only if a threat review or a tenant contract requires VM isolation.
- None of this touches the end user's machine. The product has no client-side agent, which satisfies the "never control the user's device" requirement by construction.

## F. Security and compliance

### F.1 Prompt injection through retrieved content and tool output

- OWASP's current list is **Top 10 for LLM Applications 2026** ([OWASP 2026 list](https://genai.owasp.org/top-10-for-llm-applications-2026/)):
  - LLM01 Prompt Injection
  - LLM02 Sensitive Information Disclosure
  - LLM03 Excessive Agency
  - LLM04 Supply Chain
  - LLM05 Data and Model Poisoning
  - LLM06 Unbounded Consumption
  - LLM07 Misinformation
  - LLM08 Hidden Context Exposure
  - LLM09 Vector and Embedding Weaknesses
  - LLM10 Improper Output Handling
- LLM01:2026 defines indirect injection as content from "a web page, a document, an email, a tool response, a retrieved RAG passage, an image, an MCP server's output, a database row, or an issue title" ([LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/)).
- Its example scenario is exfiltration through a rendered markdown image URL (same source).
- The same entry cites Nasr et al. (2025): "static attack success near zero while adaptive attack success exceeded 90% for most of 12 recent defenses". It also recommends baselining with AgentDojo and red-teaming "with the full defense specification disclosed to the testers" (same source).

Mapping to this design (recommendation):

| OWASP 2026 | Control in this design |
| --- | --- |
| LLM01 Prompt Injection | Retrieved content is data. Writes need user confirmation bound to the arguments (E.1). Egress is gated after taint (B.4 step 6). Markdown image and link rendering in every channel goes through an allowlist. Red-team with AgentDojo-style tasks. |
| LLM02 Sensitive Information Disclosure | ACL-filtered retrieval (C.2), label routing (B), and redaction in traces. |
| LLM03 Excessive Agency | Manifest `effect`; per-user tool filtering; no standing approvals in MVP. |
| LLM04 Supply Chain | Marketplace review, signed images, per-tenant sandbox, default-deny egress (A.3). |
| LLM05 Data and Model Poisoning | Connectors index only ACL-scoped sources. Index provenance (source, revision, checksum) is kept, as in the reference app's fingerprints. |
| LLM06 Unbounded Consumption | Per-turn model/tool/time budgets, inherited from the reference app (§0), plus per-tenant quotas. |
| LLM07 Misinformation | Mandatory citations; abstention when evidence is weak; citation-correctness eval (D.1). |
| LLM08 Hidden Context Exposure | Not read in detail. Only the title was fetched. |
| LLM09 Vector and Embedding Weaknesses | Tenant-scoped collections and mandatory ACL filter (C.1). |
| LLM10 Improper Output Handling | Channels render model output as untrusted (escape, link allowlist). |

### F.2 MCP security best practices

These are covered in A.1 and A.3: no token passthrough, audience validation, SSRF blocking, sandboxed local servers, and progressive scopes. All are from [MCP security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices).

Also relevant: server-minted state handles. "For authenticated servers, a handle is a name, not a capability. The server should validate the caller's authorization against the handle on every call" ([tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools)).

### F.3 Thailand PDPA

Source: the English text hosted on the PDPC site, [Personal Data Protection Act B.E. 2562 (2019)](https://www.pdpc.or.th/wp-content/uploads/2023/12/2_Personal-Data-Protection-Act-2019.pdf). It is linked from [pdpc.or.th/en](https://www.pdpc.or.th/en/pdpc-act/), and **the document itself is marked "Unofficial Translation"**. The Thai Royal Gazette site (ratchakitcha.soc.go.th) returned HTTP 403, so the Thai original was not checked.

| Topic | Text (quoted from the translation) | Implication (inference) |
| --- | --- | --- |
| Cross-border transfer (s.28) | "the destination country or international organization that receives such Personal Data shall have adequate data protection standard, and shall be carried out in accordance with the rules … prescribed by the Committee". Exceptions include compliance with law, informed consent, contract performance, and others. | Sending prompts that contain personal data to a cloud model hosted outside Thailand is a cross-border transfer. It needs a s.28 or s.29 basis. Classification routing (B) can treat "contains personal data" as a label that keeps the turn in Thailand. |
| Intra-group / safeguards (s.29) | Transfers under a "Personal Data protection policy" "reviewed and certified by the Office", or with "suitable protection measures which enable the enforcement of the data subject's rights". | Model-vendor DPAs and contractual clauses would fall here. The PDPC's subordinate notifications under s.28/29 were **not fetched** from PDPC. The English notifications page on pdpc.or.th had no linked documents in the fetched HTML. |
| Sensitive data (s.26) | Covers data "pertaining to racial, ethnic origin, political opinions, cult, religious or philosophical beliefs, sexual behavior, criminal records, health data, disability, trade union information, genetic data, biometric data" | These should map to the top confidentiality levels by default. |
| Access (s.30) | Data subjects may "request access to and obtain copy of the Personal Data"; the controller acts "without delay, but shall not exceed thirty days". | Conversation history, audit log and traces must be searchable by data subject. |
| Portability, objection, erasure, restriction (s.31–34) | Rights to receive data in a machine-readable format, to object, to "erase or destroy … or anonymize", and to restrict use. | Need erasure that reaches the vector index, sessions, traces and caches. An immutable audit log needs a documented legal basis for retention. The tension between erasure and audit retention is a legal question for the customer and counsel. |
| Security and breach (s.37) | Controller must "provide appropriate security measures …" and "notify the Office of any Personal Data breach without delay and, where feasible, within 72 hours after having become aware of it" | Audit log and tracing must support breach scoping (who saw what). |
| Records (s.39) | Controller "shall maintain, at least, the following records …" | Supports per-tenant processing records. |
| Processor (s.40) | Processor acts "only pursuant to the instruction given by the Data Controller" | In SaaS mode we are normally the processor and the tenant is the controller (inference). |

- Data residency: the Act text read here regulates cross-border transfer (s.28–29). It is not a blanket localisation rule. The user's "data residency in Thailand" requirement is therefore a **product and contract requirement** that is stricter than s.28 (inference).
- Not verified: any 2025–2026 PDPA amendments. A secondary search result mentioned a public consultation on amendments; I didn't follow it because it wasn't a primary source.

### F.4 Audit logging, OpenTelemetry GenAI conventions, Langfuse

Facts:
- The GenAI semantic conventions moved to a dedicated repository. The opentelemetry.io page shows "Moved: Generative AI semantic conventions" ([OTel GenAI](https://opentelemetry.io/docs/specs/semconv/gen-ai/)).
- The agent-span conventions have "Status: Development". They define create-agent, invoke-agent, plan and execute-tool spans, and attributes such as `gen_ai.agent.name`, `gen_ai.conversation.id` and `gen_ai.request.model` ([GenAI agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md)).
- `gen_ai.request.model` "SHOULD NOT be populated for agents that support multiple models or dynamic selection" (same source). So with classification routing, record the model on each model-call span instead.
- Langfuse accepts OTLP at `/api/public/otel`, HTTP only ("gRPC is not supported yet"). Its documented cloud regions are EU, US, Japan and HIPAA ([Langfuse OTel](https://langfuse.com/integrations/native/opentelemetry)). No Thailand region is listed there.
- Langfuse "is open source and can be self-hosted", running Postgres, Redis/Valkey, ClickHouse and S3/blob storage; "Some add-on features require a license key" ([Langfuse self-hosting](https://langfuse.com/self-hosting)).
- OpenAI Agents SDK trace processors are "independent observers". A redaction processor "does not prevent that exporter from receiving data if redaction fails" ([tracing](https://openai.github.io/openai-agents-python/tracing/)). "Tracing is unavailable for organizations that use OpenAI's APIs under a Zero Data Retention (ZDR) policy" (same source).

Recommendation:
- **Audit log and traces are separate systems.**
  - Trace export is asynchronous and best-effort: the reference SPEC says "Delivery can fail while the conversation still succeeds".
  - The audit log is a **synchronous, append-only write in the same Postgres transaction as the session update**, one record per event: question, retrieval (item IDs + labels, not content), model call (backend, model, label), tool proposal, approval, execution.
  - Make it append-only by database permission and a hash chain per tenant.
  - Audit records keep IDs and hashes. Content stays in the session store, which is erasable. That keeps the s.33 erasure vs audit tension small (inference; confirm with counsel).
- Traces use the OTel GenAI conventions and go to **self-hosted Langfuse in the Thai region** (SaaS) or the customer's own instance (on-prem).
- Redaction happens before the span is created, by not putting content above the trace sink's allowed label into span attributes. Don't rely on a post-hoc redaction processor, which the SDK docs say can fail open.
- Mark the conventions' Development status as a risk: attribute names may change.

## G. Channels

| Channel | Framework (sourced) | Constraints found | Recommendation: identifying the user for ACL |
| --- | --- | --- | --- |
| Slack | Bolt. "you only have 3 seconds to respond before Slack registers a timeout error"; call `ack()` first ([Bolt acknowledge](https://docs.slack.dev/tools/bolt-python/concepts/acknowledge/)) | 3-s acknowledgement ⇒ async: ack, then post the answer later. Message size limits **not verified**. | Map Slack user ID to the corporate IdP user through an account-link step (the mapping mechanism is a recommendation). |
| Microsoft Teams | Teams SDK, "Available for TypeScript, C#, and Python", with "Automatic handling of request validation, user authentication, and token management, including enterprise single sign-on", and "citations and disclosure labels on AI-generated content" ([Teams SDK](https://learn.microsoft.com/en-us/microsoftteams/platform/teams-sdk-overview)) | Whether the older Bot Framework SDK is retired or deprecated was **not verified**. Message size and timeout limits **not verified**. | Entra SSO gives a corporate identity directly. This is the easiest channel for ACL. |
| LINE | Messaging API. Reply with `replyToken` from the webhook, "up to five message objects" per request. A loading animation is available while preparing a reply. Push messages count against a "monthly limit"; "If you try to send more than the limit, delivery will fail" ([LINE sending messages](https://developers.line.biz/en/docs/messaging-api/sending-messages/)) | **Not verified:** reply-token lifetime and single use, and the text length limit. Long agent turns may need push messages, which consume quota (inference). | Account linking: link token + a "single-use and difficult to predict" nonce; LINE sends an `accountLink` event with `result` ok/failed ([LINE account linking](https://developers.line.biz/en/docs/messaging-api/linking-accounts/)). The LINE user must be linked to the tenant IdP account before any non-public data is served. |
| Web chat / API / widget | Our own | Streaming possible, no platform timeout | OIDC to the tenant IdP; API keys bound to a service principal with explicit scopes. |

Recommendation:
- Every channel adapter is a plugin. It does three things:
  - authenticates and maps the platform user to `(tenant_id, user_id)`
  - converts platform events into harness turns and approval decisions
  - renders answers, citations and approval cards
- Before linking, an unlinked user gets public-only answers or a link prompt.
- Approval buttons in group conversations are accepted only from the invoking user (E.1).
- All channels run turns asynchronously: acknowledge, run, then deliver the answer.

## H. Recommended reference architecture

**Everything in this section is a recommendation.** It is derived from the sourced facts above. It is not itself sourced.

### H.1 Core loop

```mermaid
flowchart LR
    ch["Channel adapter plugin\n(web, API, LINE, Teams, Slack)"] --> gw["Gateway: authN, tenant + user resolve"]
    gw --> w["Stateless agent worker"]
    w <--> ss[("Postgres: sessions,\ncontext_label, RunState,\napprovals, audit")]
    w --> pol["Policy wrappers:\nACL filter, label, approval, budget, audit"]
    pol --> tools["Tool / connector plugins\n(in-process or MCP over HTTP)"]
    pol --> sbx["gVisor sandbox per conversation"]
    w --> router["Router Model"]
    router --> cloud["Cloud model plugin\n(OpenAI / Anthropic / OpenRouter)"]
    router --> local["Self-hosted model plugin\n(vLLM, Thai region / on-prem)"]
    tools --> vs[("Qdrant: per-tenant collection,\nACL + label payload")]
    w --> otel["OTel GenAI spans → self-hosted Langfuse"]
```

Per turn (target design; MVP replaces step 6 with pre-turn routing, see H.7):
1. The gateway resolves `(tenant, user, principals, clearance)` from the IdP or channel link.
2. The worker loads the session, including `context_label`.
3. It builds the tool list: tenant-enabled plugins, filtered by user permission, then by `context_label` egress rules, then `find_tools` if more than ~10 remain.
4. It runs the loop with turn budgets (model calls, tool calls, deadline).
5. Every tool result passes through the ACL filter and the label wrapper, which raises `context_label`.
6. The router `Model` picks cloud or self-hosted per call from `context_label` (B.4). The cloud backend refuses requests above its ceiling (fail closed).
7. A write tool raises an interruption. The worker persists `RunState` and the approval request, and returns an approval card. When the decision arrives (any worker), it verifies the approver and the argument hash, then resumes.
8. The final answer is a structured envelope (`answer`, `citations[]`). The session, `context_label` and the audit events commit in one transaction. Traces export asynchronously.

### H.2 Plugin contract (summary of A.2)

- External plugins speak MCP 2026-07-28 over Streamable HTTP. Each is described by our manifest: `kind`, `effect`, `data_classification_max`, `output_label`, `egress`, `oauth`, `residency`, `evals`.
- Internal plugin interfaces cover model (`Model` / `ModelProvider`), memory (`Session` with run context), guardrail, observer, and channel.
- Every plugin ships an eval suite; CI blocks release on regression.
- Loop library: the OpenAI Agents SDK fits best among the evaluated options for a provider-agnostic, Python, self-hosted-capable loop. It has the documented seams this design needs: the `Model` interface with `RunConfig.model` accepting a `Model` instance, `call_model_input_filter`, `needs_approval` + `RunState`, guardrails, `Session` with context, and trace processors. Its Responses-only features (tool search, namespaces) are an optional optimisation. The Claude Agent SDK is "a library that runs the Claude Code binary" ([overview](https://code.claude.com/docs/en/agent-sdk/overview)). That it supports only Claude models is my inference (A.1), and if true it conflicts with model pluggability. The implementation language is still open (see questions).

### H.3 Classification routing (summary of B.4)

- Labels come from the source; unlabelled items get the tenant's highest level.
- The context high-water mark is sticky and persisted.
- A deterministic router picks the model per call.
- The label applies to embeddings, rerankers, judges, summaries and trace sinks.
- Egress tools are gated after taint.
- Proven by a canary-based label-leak suite, checked at the egress proxy.

### H.4 Tenancy and ACL model

| Entity | Holds |
| --- | --- |
| Tenant | Residency, allowed model backends and per-backend label ceiling, enabled plugins, default label, ACL sync interval |
| Principal | User (IdP subject), groups / departments / roles synced from the IdP or connectors |
| Item (chunk / row / record) | `tenant_id`, `source_id`, `acl[]` (grant/deny, user/group/everyone), `label`, `revision`, citation fields |
| Session | `tenant_id`, `user_id`, `context_label`, history, paused `RunState` |
| Approval | `run_id`, `tool_call_id`, `args_hash`, `approver`, `expires_at`, decision |
| Audit event | Append-only, hash-chained per tenant, IDs and hashes only |

Enforcement points (defence in depth):
1. Tenant from the token, never from arguments.
2. Mandatory Qdrant filter (tenant collection + ACL + label).
3. Query-time re-check for high-label or stale items using the user's delegated token.
4. DB row security or a compiler-injected predicate.
5. Router ceiling.
6. Approval binding.

### H.5 Token strategy with evals

Apply in this order (cheapest and lossless first):
1. Stable-prefix discipline with provider and vLLM prefix caching. Lossless; verify cache hits.
2. Permission-based tool filtering. Free, and a security control.
3. Compact, bounded tool results with opaque IDs and a manifest-enforced cap.
4. Structured outputs for tool arguments and the answer envelope.
5. Progressive disclosure: skills as `load_skill`, tools via `find_tools` once more than ~10 tools.
6. Small-model routing for sub-tasks.
7. Tool-result clearing and compaction for long sessions, keeping citation IDs and labels.
8. Sandbox code execution for bulk table work.

Each step ships only if it passes the D.1 non-inferiority eval (accuracy, citation correctness, abstention, tool selection) on English, Thai and mixed fixtures.

### H.6 Deployment: SaaS vs on-prem

| Concern | Central SaaS (Thai region) | On-prem / hybrid |
| --- | --- | --- |
| Workers, gateway | Shared stateless pool, tenant from token | Same image, single-tenant config |
| Self-hosted model | Our GPU pool in Thailand (vLLM) | Customer GPUs (vLLM), or our appliance |
| Cloud models | Allowed per tenant policy up to a label ceiling, subject to PDPA s.28/29 basis | Optional, usually off |
| Vector store | Qdrant server, collection per tenant → tiered sharding later | Qdrant server, one tenant |
| Session / audit | Postgres (Thai region) | Customer Postgres |
| Traces | Self-hosted Langfuse in Thailand | Customer Langfuse or disabled |
| Marketplace plugins | gVisor pods per tenant, egress proxy | Only customer-approved plugins; same sandbox |
| Control plane | Ours (provisioning, marketplace, billing) | Minimal: licence and update channel |

### H.7 MVP (<10 tenants) vs later

| Area | MVP | Later (trigger) |
| --- | --- | --- |
| Routing | Pre-turn routing by user clearance and enabled connectors (B.4 MVP option) | Dynamic high-water-mark router (when self-hosted cost or quality hurts) |
| Vector tenancy | Collection per tenant | Tiered multitenancy (tenant count or collection overhead) |
| Plugins | First-party in-process plus customer MCP servers over HTTP | Marketplace with review, signing, gVisor → Firecracker if required |
| ACL | Index-time ACL from 1–2 connectors (e.g. SharePoint/Drive) + query-time re-check for top label | More connectors, event-driven ACL deltas |
| Writes | 2–3 reviewed write tools, per-call confirmation, idempotency | Per-tenant policy, delegated approvers, standing approvals |
| Sandbox | gVisor pod, no network, read-only inputs | Tool access from sandbox via proxied harness endpoint (code-execution-with-MCP pattern) |
| Token | Caching discipline, permission tool filtering, compact results, structured outputs | Tool search, skills, compaction, small-model routing, each behind its eval |
| Channels | Web + API + one bot (Teams is easiest for identity) | LINE and Slack with account linking |
| Observability | OTel GenAI spans → self-hosted Langfuse; synchronous audit table | SIEM export, per-tenant audit API |
| Scale | Single region, horizontal worker pool, Postgres primary/replica | Multi-cluster, dedicated tenant shards / GPU pools |

## Decisions (2026-12-04)

Agreed with the user in a grilling session after this research and the companion [memory research](memory-research.md). Where a decision differs from a recommendation above, the decision wins. Numbers marked † are placeholders. Each one must pass a load test or legal review before it is used.

**Self-hosted models in use** (from the endpoint's `/v1/models`):

| Role | Model |
| --- | --- |
| Chat / agent (reasoning model) | `qwen3.6-35B` |
| Embedding | `bge-m3-vllm` |
| Reranker | `bge-reranker-v2-m3-2` |

Verified on the endpoint:
- Strict `json_schema` structured output works.
- Reasoning tokens dominate: 750 of 913 completion tokens on a short prompt. With `max_tokens=400`, `content` came back `None`.
- Context length was not exposed (`max_model_len` is `None`).

| Area | Decision |
| --- | --- |
| Language / loop | Python with the OpenAI Agents SDK, used directly. Our own interfaces exist only at the plugin seams: model, tool, channel, guardrail. Pin the SDK at ≥ 0.26.2. |
| Plugins | First-party plugins are Python entry points with `manifest.toml` + `evals/`, tested with `harness plugin test`. Customers use MCP over HTTP. Sub-agents are plugins of `kind: agent`. No marketplace in MVP. |
| Models | Cloud models are option (b): off by default; a tenant enables them only up to a label ceiling, with a PDPA s.28/29 basis per tenant. One self-hosted adapter: an OpenAI-compatible base URL plus a model id. Embedding, reranker and judge are always self-hosted. |
| Routing | Pre-turn routing. If the tenant's cloud is off, use self-hosted. If it is on, use cloud only when both the user's clearance and the user's reachable connectors' max label are within the ceiling. The dynamic high-water-mark router comes later. |
| Retrieval | `bge-m3` dense + Thai/English BM25, then `bge-reranker-v2-m3` (enabled once it passes the eval). |
| Labels | 4 levels: Public / Internal / Confidential / Restricted. Unlabelled data gets the tenant's highest level. The source is connector metadata, with an admin override; no classifier of our own. PII is a separate flag that forces Thai processing. Admins set it per source or folder. An ingest regex (Thai ID, phone, email) can raise it but never lower it. |
| Identity / ACL | OIDC, starting with Entra ID. No SAML or SCIM. ACL staleness ≤ 15 min†. Top-label items are re-checked at query time. No `Sites.FullControl.All`. Conversations cannot be shared. |
| Connectors / channels | File upload (admin sets ACL and label) + SharePoint/OneDrive. Channels: web, API, Teams. Later: LINE, Slack, Notion, Google Drive, DB/ERP. |
| Writes / approvals | Email draft + ticket. The invoking user approves. An approval expires after 15 min† and is bound to the args hash and the approver. Manager or second approvers come later. |
| Sandbox | One gVisor pod per conversation, no network, read-only inputs. 1 vCPU, 2 GB, 60 s per exec†. Python + pandas only. Destroyed after 15 min idle†. |
| Interactive turn | Single agent. Caps: 8 model calls / 10 tool calls / 180 s. No-progress detection: a repeated tool + args, or 3 searches with no new chunk, ends the search and the agent answers or abstains. SLO: p95 first token ≤ 5 s, full answer ≤ 30 s, 20 concurrent turns†. |
| Background jobs | Entry: the agent calls `start_background_job(goal)`, or a turn that hits its cap is escalated automatically. The orchestrator LLM writes a structured plan (subtasks with `depends_on`). Code runs independent subtasks with `gather` and dependent ones in sequence. The orchestrator then synthesizes. Sub-agents are read-only, one level deep, use the user's principals, and raise the job's `context_label`. Only the orchestrator proposes writes, through the normal approval flow, and a job pauses for approval. Caps: 40 model calls / 60 tool calls / 15 min†. The queue is a Postgres table with `SKIP LOCKED`. Concurrency: ≤ 2 jobs system-wide, ≤ 1 per tenant, ≤ 3 sub-agents per job†. Interactive turns take priority. The user sees the plan and progress and can cancel. The finish notification goes to the same channel. |
| Sessions (memory) | Our own Postgres `Session` declaring `wrapper`. `tenant_id`, `user_id`, `conversation_id`, `label`, `citation_ids` and `pii` are real columns, and items stay SDK-clean. Qwen reasoning items are not persisted and not replayed. |
| Context overflow | In `call_model_input_filter`, view only: when `usage.prompt_tokens` is above 70% of the window, clear old tool results to `[cleared: ids, label]` in one batch down to about 40%, and persist the boundary so the prefix cache stays stable. Summarization is ours to write, and comes later behind the eval. |
| Long-term memory | MVP has the IdP profile (explicitly Internal + PII, and dropped from cloud-routed turns) and custom instructions (≤ 1,000 chars, Internal). No automatic extraction. "Remember this" comes later: it comes from the user through UI or a harness-parsed command, never a model-callable tool, and it is labelled with the `context_label` at write time. |
| Memory plugins | A `MemoryStore` interface separate from `Session`, with a conformance suite: mandatory tenant filter, label filter, hard delete with no residual copies, telemetry off. No mem0, Letta or Graphiti in MVP. Documents are the org memory. Feedback enters the eval set only after de-identification. |
| Sub-agent context | Sub-agents have no session. The shared context object holds identity, label and budget only, never raw content. |
| Eval | Fixtures from the reference app + ~100 pilot questions per tenant (Thai, English, mixed, multi-step, should-abstain). Metrics: accuracy, citation correctness, abstention, tool selection. Judge: `qwen3.6-35B` plus a 10% human spot check. Non-inferiority margin: ≤ 2 pp drop per metric†. Job mode must be non-inferior to a single agent on the same budget. Small-model routing (H.5 step 6) is dropped. |
| Deployment | MVP is a central SaaS, all on one server (workers, Postgres, Qdrant, Langfuse, sandbox), calling the DGX over the LAN. No HA. On-prem comes later with the same image. |
| Ops | Per-tenant metering (tokens, tool calls, sandbox-seconds) from OTel, with a hard daily quota. No billing yet. Traces hold metadata only. A tenant may opt in to bodies, but never for Restricted turns. |
| Retention / PDPA | The customer is controller and we are processor. Retention: audit 1 year†, chat 90 days†, uploads until the source is deleted. Erasure (s.33) covers sessions, RunState, approval args, job plans and outputs, traces and memory. Backups age out. The audit log uses a per-tenant HMAC whose key can be destroyed (crypto-shredding)†. |
| Admin UI | Connector setup, label/PII override, cloud toggle + ceiling, audit + usage view. |
| Out of scope (MVP) | Whisper, Flux, marketplace, LINE/Slack/Notion/Drive/DB connectors, SAML/SCIM, billing, HA, dynamic routing, model summarization, "remember this". |

## Open questions for the user

All 11 questions below were resolved in [Decisions (2026-12-04)](#decisions-2026-12-04). They are kept for the record.

1. **Implementation language** (undecided). Python fits the reference code and the OpenAI Agents SDK. TypeScript also has first-party SDKs. This choice also sets the plugin SDK language for first-party plugins; MCP keeps third parties language-neutral.
2. **Timeline and GPU budget** (undecided). Self-hosted model size and throughput set the routing choice: pre-turn routing over-routes to self-hosted.
3. **MVP routing option**: pre-turn by clearance (simple, over-routes) or dynamic high-water mark?
4. **Label taxonomy**: how many levels, the default for unlabelled data (recommendation: highest), and the source of truth (Purview labels, connector metadata, or our own classifier)? Is "contains personal data" a label that forces Thai-region processing?
5. **Cloud models and PDPA**: for each tenant, which s.28/s.29 basis applies to sending personal data to cloud model providers outside Thailand? Is any cloud model acceptable for SaaS tenants, or is everything Thai-region self-hosted?
6. **Who is controller and who is processor** in SaaS and in on-prem, and how does PDPA erasure (s.33) reconcile with the audit-log retention period?
7. **ACL staleness tolerance**: the maximum acceptable delay between a permission revocation in the source and its enforcement in answers. Will customers grant broad scopes such as Graph `Sites.FullControl.All` for permission deltas?
8. **Approval policy**: is the invoking user always the approver, or can a tenant require a manager or second approver for some actions? Is there an approval expiry?
9. **Marketplace scope for MVP**: are third-party plugins in MVP at all? If they are, what is the review process, and who is liable?
10. **Conversation sharing**: can a conversation be shared with a colleague who has lower clearance? (Recommendation: no, because the context label is per conversation.)
11. **Trace content policy**: are prompt and response bodies allowed in traces per tenant, or only metadata?

## Unverified claims and unfetched sources

- **LINE**: reply-token lifetime and single-use rule, and the text message length limit. Not found in the pages fetched.
- **Slack**: message size limits. Not fetched.
- **Teams**: current status of the Bot Framework SDK relative to the Teams SDK, and message size and timeout limits. Not fetched.
- **PDPA**:
  - Only the PDPC-hosted English text marked "Unofficial Translation" was read.
  - The Thai Royal Gazette site returned HTTP 403.
  - PDPC subordinate notifications under s.28/29 were not fetched.
  - No 2025–2026 amendments were checked.
- **Arxiv 2506.08837** (Design Patterns for Securing LLM Agents): only the title and metadata were retrieved; the body was not read.
- **OWASP LLM08:2026** "Hidden Context Exposure": only the title was read.
- **Connector permission APIs** for Slack, Notion, Google group expansion (Admin SDK), and Drive change notifications for permission changes: not fetched.
- **Qdrant**: the 1000-collections limit is stated for Qdrant Cloud only. Self-hosted limits were not checked.
- **Claude Agent SDK**: whether it supports non-Claude models. I found no statement either way on the overview page, so "Claude-only" in A.1 is an inference.
- **Version churn**: the model names and prices in fetched docs (e.g. "Opus 5.5", "GPT-6.2") are as the vendor pages showed them on 2026-12-04, and they change often.
- **Pre-indexed pages**: some pages were already in the local search index from an earlier session, including OpenAI prompt caching, the Anthropic writing-tools post, OTel GenAI agent spans and Pydantic AI toolsets. I re-fetched or re-indexed the core ones in this session, but not all.

## Sources

Reference repo (local, read-only): `AGENTS.md`, `docs/SPEC.md`, `docs/ROADMAP.md`, `agent_with_tools/{cli.py, mcp_connections.py, observability.py, structured/tools.py, structured/query.py, articles/tools.py}`, and the `evaluations/` listing.

MCP
- https://modelcontextprotocol.io/specification/2026-07-28 (resolved from /specification/latest)
- https://modelcontextprotocol.io/specification/2026-07-28/changelog
- https://modelcontextprotocol.io/specification/2026-07-28/basic/transports
- https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- https://modelcontextprotocol.io/specification/2026-07-28/server/tools
- https://modelcontextprotocol.io/specification/2026-07-28/client/elicitation
- https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices

OpenAI
- https://openai.github.io/openai-agents-python/tools/
- https://openai.github.io/openai-agents-python/mcp/
- https://openai.github.io/openai-agents-python/handoffs/
- https://openai.github.io/openai-agents-python/guardrails/
- https://openai.github.io/openai-agents-python/sessions/
- https://openai.github.io/openai-agents-python/tracing/
- https://openai.github.io/openai-agents-python/human_in_the_loop/
- https://openai.github.io/openai-agents-python/models/
- https://openai.github.io/openai-agents-python/running_agents/
- https://openai.github.io/openai-agents-python/ref/models/interface/
- https://openai.github.io/openai-agents-python/ref/run/
- https://developers.openai.com/api/docs/guides/prompt-caching
- https://developers.openai.com/api/docs/guides/structured-outputs
- https://developers.openai.com/api/docs/guides/tools-code-interpreter

Anthropic
- https://code.claude.com/docs/en/agent-sdk/overview
- https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview
- https://www.anthropic.com/research/equipping-agents-for-the-real-world-with-agent-skills
- https://www.anthropic.com/research/code-execution-with-mcp
- https://www.anthropic.com/research/writing-tools-for-agents
- https://www.anthropic.com/research/claude-code-sandboxing
- https://platform.claude.com/docs/en/build-with-claude/prompt-caching
- https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool
- https://platform.claude.com/docs/en/build-with-claude/context-editing
- https://platform.claude.com/docs/en/build-with-claude/compaction
- https://platform.claude.com/docs/en/agents-and-tools/tool-use/code-execution-tool

Other frameworks and infrastructure
- https://pydantic.dev/docs/ai/tools-toolsets/toolsets/
- https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/
- https://docs.vllm.ai/en/latest/features/structured_outputs/
- https://qdrant.tech/documentation/manage-data/multitenancy/
- https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- https://gvisor.dev/docs/
- https://github.com/firecracker-microvm/firecracker/blob/main/README.md

Microsoft and Google
- https://learn.microsoft.com/en-us/copilot/plan/microsoft-365-copilot-privacy
- https://learn.microsoft.com/en-us/purview/ai-microsoft-purview
- https://learn.microsoft.com/en-us/purview/ai-m365-copilot-considerations
- https://learn.microsoft.com/en-us/purview/dspm-for-ai-considerations
- https://learn.microsoft.com/en-us/graph/api/driveitem-list-permissions?view=graph-rest-1.0
- https://learn.microsoft.com/en-us/graph/api/driveitem-delta?view=graph-rest-1.0
- https://learn.microsoft.com/en-us/graph/api/resources/externalconnectors-acl?view=graph-rest-1.0
- https://learn.microsoft.com/en-us/microsoftteams/platform/teams-sdk-overview
- https://developers.google.com/workspace/drive/api/guides/manage-sharing

Research papers
- https://arxiv.org/abs/2503.18813 (CaMeL)
- https://arxiv.org/abs/2505.23643 (FIDES)
- https://arxiv.org/abs/2506.08837 (title only)

Security, compliance, observability
- https://genai.owasp.org/top-10-for-llm-applications-2026/
- https://genai.owasp.org/llm2026/llm012026-prompt-injection/
- https://www.pdpc.or.th/en/pdpc-act/
- https://www.pdpc.or.th/wp-content/uploads/2023/12/2_Personal-Data-Protection-Act-2019.pdf (marked "Unofficial Translation")
- https://opentelemetry.io/docs/specs/semconv/gen-ai/
- https://github.com/open-telemetry/semantic-conventions-genai/blob/main/docs/gen-ai/gen-ai-agent-spans.md
- https://langfuse.com/integrations/native/opentelemetry (redirected from /docs/opentelemetry/get-started)
- https://langfuse.com/self-hosting

Channels
- https://docs.slack.dev/tools/bolt-python/concepts/acknowledge/
- https://developers.line.biz/en/docs/messaging-api/sending-messages/
- https://developers.line.biz/en/docs/messaging-api/linking-accounts/
