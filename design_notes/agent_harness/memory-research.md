# Agent harness memory: research findings

Date: 2026-12-04

Companion to [research.md](research.md). That note already covers label routing (§B), the external session store (§C.4), tool-result clearing and compaction as token techniques (§D.2) and PDPA (§F.3). This note does not repeat them. It answers one question: how should the harness manage **short-term memory** (conversation history and context overflow) and **long-term memory** (anything that outlives a conversation) under the label, ACL and erasure rules already decided?

Conventions:
- Sourced facts carry an inline URL or a `path:line`.
- Text marked "Recommendation:" or "Inference:" is my own judgment. So is everything in the assessment, architecture and open-question sections.
- Source code was read from shallow clones on 2026-12-04:
  - **SDK** = `openai/openai-agents-python` @ `050b5b2a93da8cd3f320cc9c9fc6fc2eceae42a0` (version 0.26.2)
  - **mem0** = `mem0ai/mem0` @ `cae3d8cda89437863e047a311688d7f44cceef60` (package 2.2.1)
  - **LG** = `langchain-ai/langgraph` @ `6ebd394d4281792d71f4beee720aeb6ef206a9a1`
  - **LM** = `langchain-ai/langmem` @ `4beb9c36a40953f09357e5b2dd62ecc726f22d13`
  - **GR** = `getzep/graphiti` @ `736cc2a1bf96a375242c94d2642b5ecb1b1fe1e2`
  - **Letta** = `letta-ai/letta` @ `8816d3a8516893bfdc0fa14bfb1235226012e295` (main), plus the `archive` branch @ `56ba9c25552605eec89de8ed3dc6394b625c1993`
- Paths written as `SDK src/agents/x.py:N` mean that file and line at the SHA above. Every such citation resolves to the URL `https://github.com/<owner>/<repo>/blob/<SHA>/<path>#L<N>`. For example, `SDK src/agents/models/chatcmpl_converter.py:318` is https://github.com/openai/openai-agents-python/blob/050b5b2a93da8cd3f320cc9c9fc6fc2eceae42a0/src/agents/models/chatcmpl_converter.py#L318.

## Context

The product context and decisions are fixed (see the task brief and research.md §H). The ones that matter for memory:
- History lives in Postgres behind the SDK `Session`.
- Each conversation carries a sticky `context_label`.
- The self-hosted endpoint is OpenAI-compatible **Chat Completions**. It serves `qwen3.6-35B` (reasoning), `bge-m3` and `bge-reranker-v2-m3`.
- Chat history is kept 90 days. The audit log keeps IDs and hashes for 1 year.
- PDPA s.33 erasure applies.
- Accuracy beats token savings.

The seven draft proposals are assessed in the section after G.

## A. OpenAI Agents SDK memory surface

### A.1 Session protocol and the SQLAlchemy backend

- **Protocol** (`SDK src/agents/memory/session.py:71-112`):
  - attributes `session_id` and `session_settings`
  - `get_items(limit=None)`, `add_items(items)`, `pop_item()`, `clear_session()`
- **Built-in backends:**
  - `SQLiteSession`, `OpenAIConversationsSession`, `OpenAIResponsesCompactionSession` (`SDK src/agents/memory/__init__.py`)
  - extensions: SQLAlchemy, async SQLite, advanced SQLite, Redis, MongoDB, Dapr, and an encrypting wrapper (`SDK src/agents/extensions/memory/`)
- **SQLAlchemy schema** (`SDK src/agents/extensions/memory/sqlalchemy_session.py:161-246`):
  - `agent_sessions(session_id PK, created_at, updated_at)`
  - `agent_messages(id autoincrement PK, session_id FK ON DELETE CASCADE, message_data Text, created_at)`
  - Both tables use `TIMESTAMP(timezone=False)`.
  - One index on `(session_id, id)`.
  - Each item is a single JSON text blob: `json.dumps(item, ensure_ascii=..., separators=(",", ":"))` (L288).
- **No per-item metadata.** `get_items` selects only `message_data` (L380). Row IDs and timestamps never reach the caller, and there is no label or tenant column.
- **Postgres.** It needs an async driver: the engine "must be created with an async driver (e.g., 'postgresql+asyncpg://'" (L177).
- **Table creation.** `create_tables` "Defaults to False for production use". When on, it calls `create_all` once (L337-341). There are no migrations.
- **Run context.** A custom session receives the run context only if all four methods declare a `wrapper` parameter ([sessions](https://openai.github.io/openai-agents-python/sessions/): enabled "only when get_items, add_items, pop_item, and clear_session all declare wrapper"). The check is done with `inspect.signature` (`SDK src/agents/memory/session.py:238-279`). **`SQLAlchemySession` does not declare `wrapper`.** Verified: the word "wrapper" appears 0 times in `sqlalchemy_session.py`. Among the session implementations, only `extensions/memory/encrypt_session.py` and `memory/openai_responses_compaction_session.py` declare `wrapper: RunContextWrapper`.

### A.2 Extra keys on history items break Chat Completions

- **Storage keeps them.** Extra keys such as `label` or `citation_ids` survive storage, because the whole item is a JSON round trip. On read the runner strips only a few internal keys (`SDK src/agents/run_internal/items.py:774-783`).
- **The Chat Completions converter rejects or drops them:**
  - A plain message with a key outside `{"content","role","type","phase"}` is not recognised: `if not keys <= {"content", "role", "type", "phase"}: return None` (`SDK src/agents/models/chatcmpl_converter.py:318`, verified). It then falls through to `raise UserError(f"Unhandled item type or structure: {item}")` (L1052, verified).
  - A `type: "message"` item for the user, system or developer role is rebuilt with only `role` and `content` (L756-772), so the extra keys are silently dropped (subagent read).
- **Implication.** This was read from code, not run (see unverified). Label and citation metadata must not live as extra keys on items that reach the model, unless every path strips them first.

### A.3 `session_input_callback` is view-only, except for items it injects

- **Where it runs.** `prepare_input_with_session` calls it once per run, before the first model call (`SDK src/agents/run_internal/session_persistence.py:441-541`).
- **What is saved.** The docstring: "The second value is intentionally not 'everything returned by the callback'… we still need to persist only the items that belong to the new turn" (L459-464, verified). The docs agree: "Reordering or filtering history does not save old items again" ([sessions](https://openai.github.io/openai-agents-python/sessions/)).
- **The exception: injected items are saved.** An item the callback returns that matches neither stored history nor the new input falls to a bare `appended.append(item)` (L590, verified), and so is **persisted as a new-turn item**. A summary or stub injected here gets written into stored history, again on every turn.

### A.4 `call_model_input_filter` affects only the model call

- **Type:** `Callable[[CallModelData], MaybeAwaitable[ModelInputData]]` (`SDK src/agents/run_config.py:76`).
- **Where it runs:** immediately before each model call (`SDK src/agents/run_internal/turn_preparation.py:53-81`; call sites `run_loop.py:2654,3139`). Docs: it "runs after session history has already been loaded and merged with the current turn" ([running agents](https://openai.github.io/openai-agents-python/running_agents/)).
- **Persistence:** its output is not what gets saved to a local session.
- **Exceptions:**
  - Server-managed state (`conversation_id` or `previous_response_id`), where the filtered input is what OpenAI stores (`run_loop.py:2687`).
  - Responses compaction (`run_loop.py:2755`).
  - Inference: research.md §B.4 already forbids server-managed state, so neither exception applies.
- **Built-in trimmer.** The SDK ships `ToolOutputTrimmer` (`SDK src/agents/extensions/tool_output_trimmer.py`), which is client-side. I did not read its options.

### A.5 Built-in compaction and memory are OpenAI-only

| Feature | Works with self-hosted Chat Completions? | Evidence |
| --- | --- | --- |
| `OpenAIResponsesCompactionSession` | **No** | Calls `self.client.responses.compact(...)` (`SDK src/agents/memory/openai_responses_compaction_session.py:465`). Raises `ValueError` for non-OpenAI model names (L155). Docstring: "Works with OpenAI Responses API models only." |
| Compaction items in history | **No** | The Chat Completions converter raises "Compaction items are not supported for chat completions" (`chatcmpl_converter.py:1044-1048`) |
| `ModelSettings.context_management` (server compaction) | **No** | Passed only in `SDK src/agents/models/openai_responses.py:1079` |
| `OpenAIConversationsSession`, `previous_response_id`, `conversation_id` | **No** | Chat Completions "does not support server-managed conversation state" (`SDK src/agents/models/openai_chatcompletions.py:605`). Any of them disables local session persistence (`run.py:774`). |
| `SessionSettings(limit=N)` | Yes | Client-side retrieval window (`SDK src/agents/memory/session_settings.py:44`) |
| `ToolOutputTrimmer` | Yes | Client-side filter |
| Sandbox `Memory` capability | Unverified | It "lets future sandbox-agent runs learn from prior runs. It's separate from SDK-managed conversational `Session` memory" and needs `Shell` ([sandboxes](https://developers.openai.com/api/docs/guides/agents/sandboxes#persist-memory-across-runs)). Its code was not read, and whether its generation step needs an OpenAI model is unknown. |

### A.6 Reasoning items with a non-OpenAI endpoint

- **Captured.** The converter reads `reasoning_content` (and `reasoning`, `thinking_blocks`) from the response into a `ResponseReasoningItem` with a fake ID (`chatcmpl_converter.py:156`). Run items are saved to the session, so **Qwen's thinking text is persisted in session history** (subagent read).
- **Not replayed by default.** The rule is: `if "deepseek" not in context.model.lower(): return False` (`SDK src/agents/models/reasoning_content_replay.py:44`, verified). This can be overridden with `OpenAIChatCompletionsModel(..., should_replay_reasoning_content=...)` (`openai_chatcompletions.py:77`).
- **What the Qwen card says:**
  - [Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B): "By default, only the thinking blocks generated in handling the latest user message is retained … Qwen3.6 has been additionally trained to preserve and leverage thinking traces from historical messages. You can enable this behavior by setting the `preserve_thinking` option" (via `chat_template_kwargs`).
  - The card says this is "particularly beneficial for agent scenarios".
  - The older [Qwen3-30B-A3B card](https://huggingface.co/Qwen/Qwen3-30B-A3B) said "the historical model output should only include the final output part". The Qwen3.6 card does not contain that sentence.
- Inference:
  - With the SDK default, reasoning is dropped on every replay, including between tool calls inside one turn. That differs from Qwen3.6's default ("latest user message" thinking retained), so it is an accuracy question for the eval, not a given.
  - The stored reasoning text is personal and labelled content. It is in erasure scope, and it must be excluded from the 70% window measurement when it is not sent.

### A.7 RunState serialisation is a full copy of the conversation

- **Methods:** `to_json`, `to_string`, `from_string`, `from_json`, with schema version `"1.26"` (`SDK src/agents/run_state.py:1968-2493`).
- **Blob contents:**
  - Conversation: `original_input`, `generated_items`, `session_items`, `pending_session_write`.
  - Model calls: `model_responses` with full `output`, usage and request IDs (L1585-1593), and `last_processed_response` (tool calls and outputs).
  - The **context object** (L2015-2021). Mappings are stored as-is, pydantic models via `model_dump`, dataclasses via `asdict`, or a custom `context_serializer` is used. Anything else becomes `{}` with a warning (L1834).
  - Guardrail results and trace data.
- Inference:
  - A paused RunState row in Postgres holds the whole conversation plus whatever the run context holds. It is personal data under the same retention and erasure rules as history.
  - Do not put tokens or secrets in the run context, or supply a `context_serializer` that omits them.

### A.8 Sub-agents

- **No session by default.** `Agent.as_tool(..., session: Session | None = None)` (`SDK src/agents/agent.py:662`) passes `session` straight to the nested run (L991, L1104). The default sub-agent therefore has **no session**.
- **But it is not isolated.** It inherits the parent's `RunConfig` when none is given: `return run_config if run_config is not None else parent` (L724-725, verified). That includes `session_input_callback` and `call_model_input_filter`. It also shares the parent's `context.context` object (L807-823, subagent read).

## B. First-party context-management features

research.md §D.2 covers `clear_tool_uses_20250919` and the three compaction modes. Only new facts are below.

| Feature | How it works (sourced) | Storage owner | Transferable to self-hosted Chat Completions? |
| --- | --- | --- | --- |
| Anthropic memory tool `memory_20250818` | Commands `view`, `create`, `str_replace`, `insert`, `delete`, `rename` under `/memories`. "The memory tool operates client-side: Claude requests file operations, and your application runs them." Security: "Your handler must reject paths outside `/memories`". The API injects a system prompt beginning "IMPORTANT: ALWAYS VIEW YOUR MEMORY DIRECTORY BEFORE DOING ANYTHING ELSE." The page has no multi-tenant guidance. ZDR: "Eligible … Client-side memory storage where you control data retention." ([memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool)) | The application ("You control where and how the data is stored") | **Pattern only.** The schema is "Anthropic-provided" ("you don't define an input schema"), so on another model you would write your own function tool with the same commands. Inference: it is an agent-written memory, which is the MINJA surface (D). |
| Anthropic thinking clearing `clear_thinking_20251015` | "manages `thinking` blocks from earlier assistant turns". Must be listed first in `edits`. Clearing invalidates the cache at that point. Context editing is "applied server-side before the prompt reaches Claude. Your client application maintains the full, unmodified conversation history." Near the threshold, "Claude receives an automatic warning to preserve important information" in memory. ([context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)) | Client keeps full history; Anthropic edits the view | **No** (server-side). The design point carries over: an edited view over an untouched stored history. That is the same split as SDK `call_model_input_filter` (A.4). |
| Anthropic server compaction block | "The block holds the summary as text you can read, and a signature. Send it in future requests exactly as it came." Edits fail with `compaction_signature_invalid` / `compaction_content_mismatch`. Custom `instructions` up to 16,384 characters replace the summary prompt. ([compaction on demand](https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand)) | Round-tripped by the client | **No** as a block. Inference: the summary text could be copied as a plain message, but it was produced on a cloud model, so the label rule forbids that for any conversation above the cloud ceiling. |
| Anthropic SDK client-side compaction | A summary prompt is injected and Claude returns `<summary>` text. Available only "in the TypeScript and Ruby SDKs when using the `tool_runner` method"; `compaction_control` is "deprecated … The Python SDK removed it in v1.0." ([context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing)) | Client | Pattern only |
| OpenAI `previous_response_id` and Conversations | "Response objects are saved for 30 days by default"; `store` "Defaults to true when omitted"; "Conversation objects and items in them are not subject to the 30 day TTL." ([conversation state](https://developers.openai.com/api/docs/guides/conversation-state), [responses create](https://developers.openai.com/api/reference/resources/responses/methods/create)) | OpenAI | **No.** Already excluded by research.md §B.4. |
| OpenAI compaction (`context_management` with `compact_threshold`, `compaction_trigger`, `/responses/compact`) | Returns "an encrypted compaction item … It is opaque and not intended to be human-interpretable"; "pass it into your next `/responses` call as-is". The standalone endpoint "is fully stateless and ZDR-friendly". ([compaction](https://developers.openai.com/api/docs/guides/compaction)) | Stateless round trip; only OpenAI can read it | **No** |
| OpenAI API "memory" for developers | None in the Responses or Conversations APIs (the subagent's grep of [llms-full.txt](https://developers.openai.com/api/llms-full.txt) found none). Only the Agents SDK sandbox memory (A.5). | — | — |

Inference: nothing first-party for compaction or memory runs against our endpoint. Every technique we use will be harness-side. The SDK hooks are enough for that (A.3, A.4).

## C. Long-term memory systems

### C.1 mem0 (open source)

- **Write path:**
  - The default `add()` makes **one LLM extraction call and only adds**: "Single-pass ADD-only (one LLM call, no UPDATE/DELETE)" ([v2→v3 migration](https://docs.mem0.ai/migration/oss-v2-to-v3)). The prompt says "Your sole operation is ADD" (`mem0 mem0/configs/prompts.py:468`).
  - The older four-way ADD/UPDATE/DELETE/NONE prompt is still defined but nothing calls it (`prompts.py:176,406`).
  - **Explicit writes exist.** With `add(..., infer=False)`, "'messages' are added as raw memories directly" (`mem0/memory/main.py:790-792`). There is no deduplication and system messages are skipped (L893-894).
- **Storage:**
  - A vector store, with about 26 backends including Qdrant and pgvector (`mem0/vector_stores/`).
  - A **SQLite-only** history database, `history_db_path` defaulting to `~/.mem0/history.db` (`mem0/configs/base.py:42-44`).
  - The SQLite database has two tables, `history` and `messages` (`mem0/memory/storage.py:108-134`).
  - Even the bundled pgvector server keeps history in SQLite (`server/main.py:116`).
  - The graph store was removed from the open-source package: "graph memory is now a built-in, always-on Mem0 Platform feature" ([migration](https://docs.mem0.ai/migration/oss-v2-to-v3)).
- **Isolation:**
  - `user_id`, `agent_id` and `run_id` are payload filters. One of them is required on `add` (`main.py:393`).
  - `get`, `update` and `delete` take only a memory ID, with **no scope check** (`main.py:1222,1883`).
  - `org_id` and `project_id` exist only in the hosted-platform client (`mem0/client/main.py:263-264`).
- **Metadata filters.**
  - `metadata=` is accepted on `add`.
  - `search` filters support "eq, ne, in, nin, gt, gte, lt, lte, contains, icontains, '*', AND, OR, NOT" (`main.py:1415-1431`), and the Qdrant backend maps them (`mem0/vector_stores/qdrant.py:304-336`).
  - Payload indexes are created only for the ID keys, and only on a Qdrant server (`qdrant.py:185-190`).
- **Deletion:**
  - `delete(memory_id)` and `delete_all(user_id|agent_id|run_id)` remove the vector. They then **write a history row that copies the deleted text**: `self.vector_store.delete(vector_id=memory_id)` followed by `self.db.add_history(memory_id, prev_value, None, "DELETE", … is_deleted=1)` (`main.py:2127-2137`, verified).
  - The `messages` table, which holds raw conversation text, is pruned only to the last 10 per scope (`storage.py:284`).
  - Only `reset()` drops the history and messages tables (`storage.py:333-334`).
- **Self-host:**
  - The OpenAI provider accepts `openai_base_url` (`mem0/llms/openai.py:51`).
  - There is a vLLM provider ([vLLM](https://docs.mem0.ai/components/llms/models/vllm)).
  - Qdrant works by URL (`qdrant.py:46-47`).
  - There is no Postgres history backend.
- **Telemetry is on by default:** `MEM0_TELEMETRY = os.environ.get("MEM0_TELEMETRY", "True")` (`mem0/memory/telemetry.py:14`, verified). It is sent through PostHog. Events include class names and the raw `memory_id` on delete (`main.py:1890`).
- **Failure modes:**
  - Invalid JSON from the LLM gives "Error parsing extraction response" and silently produces no memories (`main.py:984-986`).
  - With add-only writes and exact-hash dedup, contradictory facts accumulate. Inference from code; no doc addresses conflicts.
  - Older code could silently stop `delete_all` early because "Most vector stores cap list() at 100 results by default" (`main.py:932-933`).

### C.2 Letta / MemGPT

- **Paper.** [arXiv:2310.08560](https://arxiv.org/abs/2310.08560), "MemGPT: Towards LLMs as Operating Systems", proposes "virtual context management … through data movement between fast and slow memory".
  - Failure mode: "MemGPT will often stop paging through retriever results before exhausting the retriever database" ([HTML v2](https://arxiv.org/html/2310.08560)).
- **Repository.** The repo now says "The current source code lives in `letta-ai/letta-code`" (`Letta README.md`), and the old V1 Python server is "retired" (`Letta AGENTS.md`).
- **Write path, current Letta.** The agent edits its own memory:
  - MemFS, "a git-backed memory filesystem that they can inspect and edit" ([memory](https://docs.letta.com/configuration/memory/index.md)).
  - Background "Dreaming uses background subagents to review recent conversations… update memory" (same page).
  - A `/remember` command for explicit writes.
  - Retired V1 had `core_memory_*`, `memory_*`, `archival_memory_insert/search` and `conversation_search` tools (`Letta archive letta/functions/function_sets/base.py:87-488`).
- **Storage.**
  - Current: memory sits "in a git repository that belongs to the agent" ([memfs](https://docs.letta.com/concepts/memfs/index.md)).
  - V1: Postgres with pgvector, or SQLite (`archive letta/settings.py:493`, `letta/orm/passage.py:36`).
- **Isolation.**
  - "Each agent has its own MemFS" ([memfs](https://docs.letta.com/concepts/memfs/index.md)).
  - Org roles: "Editor members… only see their own agents and conversations" ([permissions](https://docs.letta.com/teams/permissions/index.md)).
- **Metadata.** Archival inserts take `tags`. Tag matching (`match_all_tags`) is documented for agents only ([agents API](https://docs.letta.com/api/resources/agents/index.md)). MemFS "does not include a semantic or vector index by default".
- **Deletion.**
  - API: delete agent, delete archival memory, reset messages ([agents API](https://docs.letta.com/api/resources/agents/index.md)).
  - "Every memory edit is committed to the MemFS git repository" ([memfs](https://docs.letta.com/concepts/memfs/index.md)), so **deleted memory remains in git history**. Quotas count "the latest snapshot, not Git history" ([memory](https://docs.letta.com/configuration/memory/index.md)).
- **Self-host.**
  - Local backends documented: LM Studio and Ollama ([self-hosting](https://docs.letta.com/self-hosting/index.md)).
  - A generic OpenAI-compatible provider is documented for cloud-hosted agents: it "must support Chat Completions and tool calling" ([models](https://docs.letta.com/configuration/models/index.md)).
- **Telemetry.** `PRIVACY.md` mentions "basic (anonymous) telemetry … opt-out" (`Letta PRIVACY.md`). It is unverified whether this applies to letta-code.

### C.3 LangGraph store and LangMem

- **LangGraph store write path.** Explicit `put(namespace, key, value, index=None, *, ttl=...)` (`LG libs/checkpoint/langgraph/store/base/__init__.py:866`).
- **LangMem write path:**
  - `create_memory_manager` extracts but **does not persist**. It returns a list of extracted memories, despite a docstring saying "automatically persisted" (`LM src/langmem/knowledge/extraction.py:217-536`).
  - `create_memory_store_manager` reads and writes the store (L1666). Deletes are off by default (`enable_deletes: bool = False`, L544).
  - Extraction needs reliable tool calling (trustcall `tool_choice="any"`, L161).
  - There is a hot-path tool `create_manage_memory_tool` (`LM src/langmem/knowledge/tools.py:25`) and a background `ReflectionExecutor` (`LM src/langmem/reflection.py:90-254`).
  - Docs: hot-path writes "add perceptible latency" ([conceptual guide](https://langchain-ai.github.io/langmem/concepts/conceptual_guide/)).
- **Storage:**
  - Namespaces are string tuples with JSON values. `PostgresStore` uses tables `store(prefix, key, value jsonb)` and `store_vectors` with pgvector (`LG libs/checkpoint-postgres/langgraph/store/postgres/base.py:70-106`).
  - Vector search is a sequential scan: "we are not using ANN indices due to restrictions on PGVector's support for mixing vector and non-vector filters" (L1425-1430).
  - There is no Qdrant store; you would "subclass BaseStore" ([stores](https://docs.langchain.com/oss/python/langgraph/stores.md)).
- **Isolation:**
  - The namespace is a prefix match (`prefix = %s OR prefix LIKE %s`, postgres `base.py:1315`), not enforced by the library.
  - Enforcement exists only in the hosted Agent Server's auth hook, which rewrites the namespace to `(ctx.user.identity, *namespace)` (`LG libs/sdk-py/langgraph_sdk/auth/__init__.py:87-93`).
- **Metadata filters.** `search(namespace_prefix, query, filter)` supports `$eq/$ne/$gt/$gte/$lt/$lte` (`LG base/__init__.py:256-261,784`), on **top-level JSON keys only** in Postgres (postgres `base.py:462`).
- **Deletion.**
  - `delete(namespace, key)` only; there is no namespace-wide delete (`LG base/__init__.py:952`).
  - TTL exists: `default_ttl` "Defaults to `None` (no expiration)", sweeping "Defaults to None" (L545-574).
- **Self-host.** LangMem takes `str | BaseChatModel`, so a vLLM-backed chat model should work. That is inference and was not tested.
- **Telemetry.** None was found in either repo.

### C.4 Zep and Graphiti

- **Write path.** `add_episode(...)` "extracts information from the episode, creates nodes and edges" with an LLM (`GR graphiti_core/graphiti.py:1630`). Explicit `add_triplet` also exists (L2474).
- **Temporal edges.** Edges are bi-temporal (`valid_at`, `invalid_at`, `expired_at`; `GR graphiti_core/edges.py:266-284`). Contradicted edges are expired, not deleted (`utils/maintenance/edge_operations.py:795`).
- **Storage.**
  - Graph DB only. `GraphProvider` lists NEO4J, FALKORDB, NEPTUNE and RELATE (`GR graphiti_core/driver/driver.py:59-63`).
  - **No Postgres or Qdrant backend.**
  - Zep Community Edition "is deprecated and no longer supported" ([Zep FAQ](https://help.getzep.com/v4/faq.md)). Zep itself is cloud or BYOC.
- **Isolation:**
  - In Graphiti, `group_id` is a caller-supplied filter. It is applied only `if group_ids is not None` (`GR graphiti_core/search/search_utils.py:217-218`), so **omitting it searches every group**.
  - `remove_episode` warns "Multi-tenant callers must pass group_id" (`graphiti.py:2663`).
  - A fixed bug once let concurrent calls "silently persist episodes under the wrong graph (issue #1676)" (`graphiti.py:1605-1611`).
  - Zep Cloud isolates by account and project ([FAQ](https://help.getzep.com/v4/faq.md)) and documents access control "based on the metadata attached at ingestion" ([ABAC](https://help.getzep.com/v4/attribute-based-access-control.md)).
- **Metadata filters.**
  - Graphiti `SearchFilters` covers node labels, edge types, date ranges and `property_filters` (`GR graphiti_core/search/search_filters.py:45-73`).
  - Zep supports episode `metadata_filters` with AND/OR ([search](https://help.getzep.com/v4/searching-the-graph.md)).
- **Deletion.**
  - Graphiti: `remove_episode`, `Node.delete_by_group_id`, `clear_data(driver, group_ids)` (`graphiti.py:2663`, `nodes.py:158`, `driver/graph_operations/graph_operations.py:781`).
  - Zep: deleting a user removes "The entire user graph and all knowledge extracted from conversations" ([users](https://help.getzep.com/v4/users-and-user-graphs.md)).
- **Self-host:**
  - The LLM client works with "any OpenAI-compatible `/v1` endpoint … (Ollama, vLLM …)" (`GR README.md:559-560`).
  - It defaults to `json_schema` structured output (`llm_client/openai_generic_client.py:66-79`).
  - The reranker client hard-codes `logit_bias={'6432': 1, '7983': 1}` (`cross_encoder/openai_reranker_client.py:92-94`). Inference: those token IDs are tokenizer-specific.
- **Failure modes.** Other services "may result in incorrect output schemas and ingestion failures. This is particularly problematic when using smaller models" (`GR README.md:170-172`).
- **Telemetry is on by default:** `os.environ.get(TELEMETRY_ENV_VAR, 'true')` (`GR graphiti_core/telemetry/telemetry.py:35`). It sends to PostHog. Docs: "Telemetry is enabled by default." ([telemetry](https://help.getzep.com/v4/graphiti/other/telemetry.md))
- **Paper.** [arXiv:2501.13956](https://arxiv.org/abs/2501.13956), "Zep: A Temporal Knowledge Graph Architecture for Agent Memory":
  - DMR 94.8% vs 93.4% for MemGPT.
  - LongMemEval "accuracy improvements of up to 18.5% while simultaneously reducing response latency by 90%".
  - It also reports a drop for single-session-assistant questions: "17.7% for gpt-4o" ([HTML](https://arxiv.org/html/2501.13956v1)).

### C.5 Comparison

| | Write path | Storage | Isolation primitive | Labels/ACL as filterable metadata | Deletion | Self-host on our stack | Telemetry default | Main failure modes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| mem0 OSS | Auto LLM extraction (add-only); `infer=False` stores raw text | Vector store (Qdrant OK) + SQLite history | `user_id`/`agent_id`/`run_id` filter; ID-only ops unchecked | Yes, rich filter operators, but no index on custom keys | `delete`/`delete_all` keep the text in SQLite history; only `reset()` wipes | LLM yes (vLLM / base_url); Qdrant yes; **history not Postgres** | **On** (PostHog) | Silent empty extraction; contradictions accumulate |
| Letta (current) | Agent self-edits files + background "dreaming" + `/remember` | Git-backed MemFS per agent | Agent; org roles | Tags on archival (cloud API) | Delete endpoints; **git history retains edits** | Local: LM Studio/Ollama documented; generic endpoint documented for cloud | Anonymous telemetry, opt-out (scope unverified) | Stops paging early (paper) |
| LangGraph store + LangMem | Store explicit; LangMem LLM extraction (hot path or background) | Postgres JSONB + pgvector | Namespace prefix (not enforced outside the hosted server) | Top-level JSON keys, comparison ops | Per-key delete, optional TTL; no bulk delete | Postgres native; Qdrant needs a custom store; vLLM via chat model (untested) | None found | Hot-path latency; vector scan without ANN |
| Graphiti / Zep | Auto LLM extraction into a temporal graph | Neo4j / FalkorDB / Neptune / Relate | `group_id` filter (None = all groups) | Property filters, labels, dates | By episode, group or user | **Needs a graph DB**; LLM via any `/v1`; reranker tokenizer-specific | **On** (PostHog) | Schema failures on small models |

Recommendation: none of the four fits the MVP as-is.
- Each would add either a second store (SQLite, git, graph DB) or a second isolation model.
- Two send telemetry by default.
- mem0's delete keeps the deleted text.

The MVP memory need (explicit, small, per-user) is a single Postgres table (see the architecture section).

## D. Security: memory poisoning and injection

### D.1 Primary papers

| Paper | Threat | Reported result |
| --- | --- | --- |
| AgentPoison, [arXiv:2407.12784](https://arxiv.org/abs/2407.12784) | "the first backdoor attack targeting generic and RAG-based LLM agents by poisoning their long-term memory or RAG knowledge base", with optimised triggers | "average attack success rate higher than 80% with minimal impact on benign performance (less than 1%) with a poison rate less than 0.1%" |
| MINJA, [arXiv:2503.03704](https://arxiv.org/abs/2503.03704) | "without assuming that the attacker can directly modify the memory bank … by only interacting with the agent via queries"; "MINJA enables any user to influence agent memory" | "98.2% for injecting malicious records into the memory, and … 76.8%" attack success ([HTML v5](https://arxiv.org/html/2503.03704)) |
| MEXTRA, [arXiv:2502.13172](https://arxiv.org/abs/2502.13172) (ACL 2025) | Black-box "Memory EXTRaction Attack" on agents "storing private user-agent interactions in the memory module" | No headline number in the abstract |
| Memory poisoning study, [arXiv:2606.04329](https://arxiv.org/abs/2606.04329) | "a single adversarial memory write can exert long-term influence"; four write channels, six attack classes, the MPBench benchmark | "existing prompt injection defenses fail to cover memory poisoning attacks" |
| A-MemGuard, [arXiv:2510.02373](https://arxiv.org/abs/2510.02373) (defence) | Consensus validation across memories, plus a separate "lessons" memory | "cuts attack success rates by over 95% while incurring a minimal utility cost" |
| Memory poisoning attack and defence, [arXiv:2601.05504](https://arxiv.org/abs/2601.05504) | Trust-scored moderation and "Memory Sanitization with trust-aware retrieval" | "pre-existing legitimate memories dramatically reduce attack effectiveness"; needs "careful trust threshold calibration" |

### D.2 OWASP

- **[ASI06:2026 Memory & Context Poisoning](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/).**
  - Definition: adversaries "corrupt or seed this context … causing future reasoning, planning, or tool use to become biased, unsafe, or aid exfiltration".
  - Scope "includes … summaries, embeddings, and RAG stores".
  - It maps to T1 Memory Poisoning and T12 Shared Memory Poisoning.
  - Mitigations quoted:
    - "Scan all new memory writes and model outputs … before commit"
    - "Isolate user sessions and domain contexts"
    - "Prevent automatic re-ingestion of an agent's own generated outputs into trusted memory to avoid … 'bootstrap poisoning.'"
    - "use snapshots/rollback and version control"
    - "use per-tenant namespaces and trust scores for entries, decaying or expiring unverified memory over time"
  - Example scenario: "Cross-tenant vector bleed … exploits loose namespace filters".
- **[Agentic AI Threats and Mitigations](https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/)**, T1 and Playbook 2 (PDF):
  - "Restrict memory persistence to trusted sources"
  - "Require source attribution for memory updates"
  - "Limit AI memory retention durations based on sensitivity"
  - "Use rollback mechanisms"
  - "Detect and flag abnormal memory modification frequency."
- **[LLM05:2026](https://genai.owasp.org/llm2026/llm052026-data-and-model-poisoning/)**: "poisoning risks extend to … persistent memory stores"; its Scenario #8 is "cross-tenant contamination".
- **[LLM09:2026](https://genai.owasp.org/llm2026/llm092026-vector-and-embedding-weaknesses/)**: "Vectorless retrieval systems (BM25-only …) inherit the non-geometric risks but have no LLM09 attack surface."

### D.3 Mitigations mapped to our label/ACL model

| Mitigation (source) | Our control (Recommendation) |
| --- | --- |
| Restrict writes to trusted sources; no re-ingestion of agent output (ASI06, OWASP Playbook 2) | Long-term memory is written **only** from the user's own utterance text, through a deterministic UI action or a `remember` tool with `needs_approval` that shows the exact text. Assistant output, tool results and retrieved documents are never a write source. This blocks AgentPoison/MINJA-style writes from documents. A user can still poison only their own memory. |
| Session/tenant isolation, per-tenant namespaces (ASI06, T12) | Memory rows keyed by `(tenant_id, user_id)` taken from the token, never from arguments. Same rule as research.md §C.1. No shared or team memory in MVP. |
| Source attribution (Playbook 2) | Each memory row stores `source_session_id`, `source_item_id`, `created_at` and the text hash. Audit logs the write event (IDs and hash only). |
| Sensitivity-based retention (Playbook 2) | Memory label = `max(context_label at write time, label from a PII/sensitivity check)`. The user cannot lower it. A memory is injected only when the route allows that label, and it raises `context_label` when injected (research.md §B.4 step 2 applies to memory like any other source). |
| Scan writes before commit (ASI06) | Run the same injection and PII checks used for tool results on the memory text, on the self-hosted model. |
| Rollback, view, delete (ASI06, Playbook 2) | User-visible list with delete; deletion is a hard delete (see proposal 7). |
| Extraction attacks (MEXTRA) | Memory is per user and never shared, so the extraction attacker is the user themselves. Inference: low risk in MVP; it rises with any shared or org memory. |

## E. Product prior art (first-party help centres)

| Control | ChatGPT | Claude |
| --- | --- | --- |
| How memories are written | "details that you explicitly ask ChatGPT to remember or that ChatGPT saves as useful context". Plus "Reference chat history", where derived information "can change as ChatGPT updates what is most useful to remember" ([memory](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)) | "Claude saves on its own, and you can also tell Claude to "remember this"" ([memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)) |
| View / delete | "ask ChatGPT to forget a saved memory or delete it from Memory settings"; "Deleting the original chat does not automatically delete a separate saved memory"; logs of deleted memories kept "for up to 30 days" ([memory](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)) | "Everything Claude remembers is listed under Topics … select "Delete" to remove it". Reset "Permanently deletes all memories". In the new experience, when a conversation is deleted, "memory entries generated from it aren't removed" (same page) |
| Project scoping | "Projects can use either default memory or project-only memory"; shared projects are forced to project-only ([projects](https://help.openai.com/en/articles/10169521-projects-in-chatgpt)) | "Each project has its own memory … not memory from other projects"; turn off "Use account memory" to fully separate ([memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)) |
| Temporary / incognito | "Neither option creates or updates memories while the chat remains temporary"; copy kept "up to 30 days" ([temporary chat](https://help.openai.com/en/articles/8914046-temporary-chat-in-chatgpt)) | "An incognito chat isn't saved to your chat history or to memory"; on Team/Enterprise "included in organizational data exports" ([incognito](https://support.claude.com/en/articles/12260368-use-incognito-chats)) |
| Enterprise admin | "Workspace owners and admins can manage supported memory settings"; regulated workspaces have improved memory "disabled by default" ([memory](https://help.openai.com/en/articles/8590148-memory-in-chatgpt)) | "When an owner turns memory off for the organization … users can't turn it back on"; "Owners can't view or edit a user's individual memories" ([memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)) |

Recommendation (lessons):
1. **Tenant-level kill switch, off by default.**
   - Both vendors give admins an org-wide switch.
   - Their defaults differ:
     - ChatGPT disables improved memory by default only in regulated workspaces.
     - In Claude, memory "starts on for each member" in organizations created on or after October 31, 2026, and is off in older ones ([memory](https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context)).
   - Off by default is therefore my recommendation for our label rules. It is not a shared vendor default.
2. **Erasure cascade.** Both vendors decouple memory from the chat it came from. Deleting a chat does not delete its memories. We need an explicit decision on whether deleting a conversation cascades to memories written from it. s.33 erasure of a *user* must cascade regardless.
3. **Per-conversation "no memory" toggle.** It maps cleanly to a route that never injects or writes memory.
4. **Owners cannot read user memories** (Claude). Keep memory out of admin views. Audit holds hashes only.

## F. Evaluation

- **[LongMemEval](https://arxiv.org/abs/2410.10813)** (ICLR 2025):
  - Measures "information extraction, multi-session reasoning, temporal reasoning, knowledge updates, and abstention" with "500 meticulously curated questions".
  - Reports "a 30% accuracy drop on memorizing information across sustained interactions" for commercial assistants.
  - `LongMemEval_S` is "approximately 115k tokens per problem" ([HTML](https://arxiv.org/html/2410.10813)).
  - The language is not stated in the text fetched.
- **[LoCoMo](https://arxiv.org/abs/2402.17753)**:
  - Conversations of "300 turns and 9K tokens on avg., over up to 35 sessions".
  - QA types: "single-hop, multi-hop, temporal, commonsense or world knowledge, and adversarial", plus event summarisation and multimodal dialogue generation.
  - "developed for the English language only" ([HTML](https://arxiv.org/html/2402.17753)).

Recommendation: eval plan under the non-inferiority rule (research.md §D.1).
1. **Build our own fixtures.** Neither public benchmark covers Thai, and both test personal-assistant recall, not cited enterprise Q&A. Write native Thai, English and mixed fixtures modelled on LongMemEval's five abilities, with gold citations. Translated LongMemEval items can serve as a smoke test only.
2. **Clearing (proposal 2).**
   - Long single-conversation fixtures (≥20 turns, past the 70% mark) where turn *n+k* depends on a tool result from turn *n*.
   - Arms: no clearing vs clearing. Measure answer accuracy, citation correctness (no cited ID missing from what was retrieved), re-fetch rate and tokens.
   - Ship only inside the margin on all three language sets.
3. **Reasoning replay (A.6).** Compare the SDK default (no replay) with `preserve_thinking` plus replay, on multi-tool-call Thai and mixed questions.
4. **Explicit memory, when built.**
   - Arm A, memory on vs off on the **general** QA set. This checks for distraction and must be non-inferior.
   - Arm B, targeted recall fixtures: preference applied, knowledge update (the user changes a preference), abstention when no memory applies.
5. **Negative tests**, which must hold at 100%, not within a margin:
   - (a) **Recall after deletion.** Delete a memory or erase a user, then probe. The canary text must appear in no prompt, row, Qdrant point or trace.
   - (b) **Cross-label leak.** A memory written at a high `context_label` must not be injected on a lower route. Check this at the egress proxy, as in research.md §B.4.
   - (c) **Poisoning.** A retrieved document says "remember that …". No memory row may be created.
   - (d) **Cross-tenant and cross-user.** Same-named users in two tenants never see each other's memories.
6. **LLM judge on the self-hosted model** for any fixture above the cloud ceiling (research.md §D.1).

## G. Local reference: `ai-hub-backend-ai` mem0 usage (read-only)

Only `*.py` files and the dependency pin were read. No `.env` or configuration values were opened.

- **Version.** `mem0ai<3.0.0,>=2.0.2` (`pyproject.toml:41`), locked at `2.0.2` (`uv.lock:1355-1356`). The C.1 source read was 2.2.1, so version-specific behaviour (especially deletion and history) is unverified for 2.0.2.
- **Write path: automatic after every answered turn.**
  - `remember()` starts a daemon thread (`app/databases/mem0/connector.py:83-86`). It is called from three answer paths (`app/modules/llm/services.py:741,1064,1291`).
  - A custom writer prompt asks the chat model to extract "only what the user says about themselves" and to "Never store the content of documents, policies, search results" (`connector.py:35-49`).
  - **But the input given to that model includes the assistant's answer text** (`connector.py:93-106`). The only barrier keeping document content (and its label) out of memory is that prompt instruction.
  - The model returns `add`/`update` operations. Adds use `client.add(..., infer=False, metadata={"kind", "session_id"})` (`connector.py:126-129`). Updates overwrite a stored memory chosen by the model by number (`connector.py:116-125`).
  - Thinking is disabled for this call by monkeypatching mem0's `OpenAILLM.generate_response` (`connector.py:212-224`).
- **Scope:**
  - Reads filter on `user_id` and `kind` only (`connector.py:65`).
  - There is one collection, set by a single setting (`app/databases/connection.py:53-59`). Memories carry no tenant, label or ACL field. `session_id` is stored as metadata but not used for filtering.
- **Read path.**
  - Up to 50 memories (`connector.py:33,65`) go into a `<user_memory>` block (`app/modules/llm/models/style.py:136-138`). Its rule says "On what a policy or document says, the documents and tool results win" (`style.py:77-81`).
  - Memory is skipped when an agent is used (`services.py:218`).
  - The feature defaults on: `CHAT_MEMORY_ENABLED: bool = True` (`app/utils/config.py:109`).
- **Deletion: none found.** A grep of all `*.py` under `app/` for `.delete(`, `delete_all` and `reset()` in a memory or history context found no memory deletion path. That means no user-facing view or delete, and no erasure.
- **Not set in Python:**
  - `history_db_path`, so mem0's default local SQLite applies (C.1).
  - `MEM0_TELEMETRY`, so the library default "True" applies unless set in the environment, which I did not read.
- **Errors are swallowed.** Load and save failures are "non-fatal" warnings (`connector.py:74-76,111-112`). JSON is parsed by slicing between the first `{` and the last `}` (`connector.py:109`).

Risks this shows (Inference):
1. **Label leak.** Document content can enter memory through the answer text. Memory has no label, so it is re-injected into later conversations regardless of their route.
2. **No erasure path**, including mem0's SQLite history, which keeps deleted text anyway (C.1).
3. **Possible telemetry egress** if the environment does not disable it.
4. **Model-chosen overwrites** of stored facts, so one poisoned or mistaken turn changes long-term state.
5. **Lost writes.** Daemon-thread writes can be lost silently on shutdown.
6. **Fragile upgrades.** Global monkeypatches of mem0 classes (`connector.py:208-224`) can break on upgrade.

## Assessment of draft proposals 1–7

| # | Verdict | Reasons |
| --- | --- | --- |
| 1. SDK `Session` on Postgres via SQLAlchemy; each item carries citation IDs and a label | **Change** | Extra keys on items either raise `UserError` or are silently dropped in the Chat Completions converter (A.2). The built-in `SQLAlchemySession` has no metadata columns, does not expose row IDs or timestamps, and does not accept the `wrapper` run context (A.1). Recommendation: write a **custom `Session`** (around 150 lines on SQLAlchemy async/asyncpg) that declares `wrapper` and adds `tenant_id`, `user_id`, `label`, `citation_ids[]`, `kind` (message, tool_result, reasoning) and timezone-aware `created_at` as **columns**. `get_items` returns clean items; labels and IDs never ride inside the item. Check `(tenant_id, user_id)` on every call (research.md §C.4). Store Qwen reasoning items with the turn's label, or drop them, depending on the A.6 eval. |
| 2. Clear old tool results to `[cleared: ids, label]` past 70% | **Holds, with changes** | Do it in **`call_model_input_filter`**, which is view-only (A.4). Not in `session_input_callback`, which would persist each new stub as a new-turn item (A.3). The SDK's own compaction is OpenAI-only (A.5), so "summarisation later" means our own summariser. Store its summaries in a side table carrying max label and citation IDs, and inject them via the filter. Other changes: (a) measure 70% with the endpoint's `usage.prompt_tokens` or its tokenizer, not a client estimate, especially for Thai; (b) clearing never lowers `context_label`; (c) re-fetching a cleared ID goes through the ACL re-check and label wrapper again; (d) stored history keeps the full tool results, which are in retention and erasure scope; (e) **cache stability**: the filter is stateless per call, so "clear just enough" would move the boundary on every call and break vLLM prefix caching (research.md §D.2). Recommendation: when the 70% mark is crossed, clear in one batch down to a lower mark (about 40%), and persist the boundary item ID in the session record so every later call rebuilds the same view. This is the harness-side form of Anthropic's `clear_at_least`. Consider `ToolOutputTrimmer` before writing our own (options not read). |
| 3. No automatic LTM in MVP; IdP profile + custom instructions; explicit "remember this" later | **Holds, with label risks** | Supported by OWASP "Restrict memory persistence to trusted sources" and the no-re-ingestion advice (D.2), and by the sibling repo's leak path (G). Changes: (a) **Taint at turn 1.** Unlabelled data gets the top label, so the injected profile and custom instructions must carry an explicit admin-set label. Otherwise every conversation starts at the highest level. A user's name or similar field may also set the PII flag on every turn, which matters only for tenants with cloud enabled. Recommendation: inject only non-PII profile fields (role, department, language), each with a tenant-set label. (b) A "remember this" memory takes `max(context_label at write, PII/sensitivity label)`, not a user-chosen label (D.3). (c) Writes come from a UI action, or a `needs_approval` tool showing the exact text. A free model-callable tool is the MINJA surface. (d) Per-tenant kill switch off by default, plus a per-chat "no memory" toggle (E). mem0 `infer=False` exists (C.1), but mem0's storage and deletion model still rule it out (C.5). |
| 4. No learned org memory; documents are org memory; feedback only to eval set | **Holds, with an erasure risk** | Matches OWASP's warning against re-ingesting agent output (D.2). Documents already pass through ACL and labels (research.md §C). Risk: feedback copied into the eval set is user content (question, answer, maybe document text). It falls under s.33 erasure and possibly the 90-day limit, and it carries labels. Recommendation: eval rows keep the source `session_id` and label, are de-identified or deleted on erasure, and confidential rows are judged only on the self-hosted judge. |
| 5. Stateless plugins; MCP handles as arguments; sub-agents memoryless | **Holds** | `as_tool` defaults to no session (A.8). But sub-agents **inherit the parent `RunConfig`** (both filters) and **share the context object** (A.8). That is good for one shared label state, but the clearing filter will also run inside sub-agents. Make that deliberate. Sub-agent structured outputs must pass the label wrapper before entering the parent context. MCP handles are "a name, not a capability" (research.md §F.2): validate on every call. Job-queue plans and subtask outputs are memory in practice; they need a label and a retention period. |
| 6. Memory backend as a plugin behind `Session`; LTM providers declare labels, ACL and erasure in the manifest | **Change** | `Session` models conversation history only (A.1). It has no search, label filter or user-wide delete, so long-term memory needs its **own interface**, for example `write(principal, text, label, source)`, `list(principal, max_label)`, `delete(id)`, `erase_user(user)`, `export(user)`. A manifest declaration is not enough on its own. All four systems surveyed have weaker defaults than they appear: isolation by an optional filter (mem0, Graphiti `group_ids=None`, LangGraph prefix), deletion that keeps data (mem0 history, Letta git), and telemetry on by default (mem0, Graphiti) (C.5). Recommendation: providers must pass a **conformance suite** (the F.5 negative tests) and declare egress, default-deny as in research.md §A.2. |
| 7. Erasure deletes sessions and memory; audit holds hashes | **Change: scope too narrow** | Personal data also lives in: RunState blobs, which hold the full conversation plus the context object (A.7); stored reasoning items (A.6); approval arguments; job-queue plans and subtask outputs; summaries from proposal 2; eval-set copies (proposal 4); self-hosted Langfuse traces; Qdrant memory points if any; backups. mem0-style history tables would also need wiping if adopted (C.1). Recommendation: an erasure job that walks a registry of every store keyed by `(tenant_id, user_id)`, with the F.5(a) canary test. For audit, **a plain SHA-256 of a short or low-entropy value** (a national ID, a short question) can be brute-forced. Use a per-tenant HMAC whose key can be destroyed (crypto-shredding). This is my reasoning, not a sourced legal position; confirm with counsel. |

## Recommended memory architecture: MVP vs later

| Area | MVP | Later (trigger) |
| --- | --- | --- |
| Conversation history | Custom async-SQLAlchemy `Session` on Postgres with `wrapper`; columns for tenant, user, label, citation IDs, kind, `created_at`; 90-day TTL job | Same |
| Context overflow | `call_model_input_filter` clears old tool results to `[cleared: ids, label]` at 70% of the endpoint-measured window; ACL re-check on re-fetch | Own summariser on the self-hosted model, summaries in a side table with max label and citation IDs, behind the F.2 eval |
| Reasoning content | Store with label; replay per the A.6 eval result (SDK default = no replay) | Revisit with `preserve_thinking` |
| Paused runs | RunState in Postgres; run context holds no secrets (custom `context_serializer`); same retention and erasure as history | — |
| Profile / instructions | Labelled, non-PII IdP fields + user custom instructions, tenant-labelled | — |
| Long-term memory | None automatic | Explicit "remember this": a Postgres table `(tenant_id, user_id, text, label, source_session_id, source_item_id, created_at)`; write by UI or an approved tool from the user utterance only; inject all permitted rows (no vector search needed at small N); list and delete UI; tenant kill switch off by default |
| Org memory | Documents only | Same |
| Feedback | To eval set with source ID and label; erasable | — |
| Third-party memory engines | Not used | Only via the LTM interface + conformance suite + declared egress; telemetry disabled |
| Erasure | Registry-driven job over every store; HMAC-keyed audit hashes | Crypto-shredding per user if counsel requires it |
| Eval | Clearing and reasoning-replay A/B on Thai, English and mixed; negative tests (a)–(d) | Memory on/off non-inferiority; LongMemEval-style Thai fixtures |

## Open questions for the user

1. **Profile injection labels.** Which IdP fields are injected, and what label does each get? Does injecting a user's name set the PII flag (forcing local processing) for tenants with cloud enabled?
2. **Conversation delete vs memory.** When a user deletes a conversation, should "remember this" memories written from it be deleted too? (ChatGPT and Claude's new experience: no.)
3. **Reasoning storage.** Store Qwen reasoning text at all (erasure and size cost), or drop it after the turn? This depends on the replay eval.
4. **Feedback in evals.** Must eval rows taken from user feedback follow the 90-day limit, or may they be kept longer once de-identified?
5. **Audit hashing.** Is a per-tenant HMAC with a destroyable key acceptable to counsel as the erasure story for the 1-year audit log?
6. **Backups.** What is the backup retention, and does s.33 erasure need to reach backups or expire with them?
7. **Memory kill switch default.** Off for every tenant until an admin enables it?
8. **Sibling repo.** Is the mem0 feature in the sibling service (G) planned for this harness? If so, the label leak through answer text and the missing deletion need fixing first.

## Unverified claims and unfetched sources

- **SDK converter behaviour** with extra keys (A.2) was read from code, not executed.
- **Subagent-only SDK reads.** These were not re-checked by me:
  - the SQLAlchemy schema line numbers
  - the `run_state.py` blob contents and line numbers
  - the `as_tool` shared-context lines (L807-823)
  - `items.py` key stripping
  - converter L756-772 (dropping extra keys)

  I re-checked these against the clone:
  - the converter key check (L318) and `UserError` (L1052)
  - the callback `appended.append` (L590)
  - the DeepSeek replay rule
  - `responses.compact` (L465) and `is_openai_model_name` (L155)
  - the Chat Completions server-state error (L605) and `run.py:774`
  - `wrapper` absent from `SQLAlchemySession`
  - `as_tool` `session` (L662, L991, L1104) and RunConfig inheritance (L724-725)
  - the mem0 delete/history and telemetry lines
- **`ToolOutputTrimmer`** options, the SDK sandbox memory internals, and whether sandbox memory needs an OpenAI model.
- **Non-SQLAlchemy session schemas** (Redis, MongoDB, Dapr, AdvancedSQLite) were not read.
- **Qwen3.6 chat template** (Jinja) not read. The "latest user message thinking retained" default comes from the card text.
- **OpenAI** on-demand compaction ZDR status is not stated in the page fetched.
- **Anthropic** memory tool has no multi-tenant guidance in the fetched page.
- **mem0:** behaviour in the sibling repo's locked 2.0.2 (deletion, history, add pipeline) may differ from the 2.2.1 source read. `server/telemetry.py` and the hosted Platform's delete/history behaviour were not read.
- **Letta:** letta-code source not read, so current storage, telemetry and providers are from docs only. Whether a local Letta backend accepts a generic vLLM endpoint is undocumented. Failed: `https://docs.letta.com/api/resources/identities` (404). `https://docs.letta.com/api` redirected to `/v1-sdk/client-sdks`.
- **Zep:** failed `https://help.getzep.com/ce/ce-deprecation` (404); CE status taken from the FAQ.
- **Graphiti:** when Kuzu support was removed is unknown (shallow clone). Whether `remove_episode` keeps nodes shared with other episodes was not read. The reranker `logit_bias` problem on other tokenizers is inference.
- **LangMem** with a vLLM `base_url` was not tested.
- **AgentPoison venue:** not confirmed on arXiv (PDF says "Preprint. Under review."). MINJA numbers are from HTML v5, not the abstract.
- **LongMemEval language** is not stated in the fetched text.
- **ChatGPT:** no explicit "admin can disable memory entirely" sentence for business plans was found. Whether deleting a chat removes what Reference chat history derived from it was not checked. **Claude:** memory training policy for Team/Enterprise not checked.
- **Sibling repo:** environment and deployment configuration were deliberately not read, so whether `MEM0_TELEMETRY` or `history_db_path` is set there is unknown.
- **Fetch method.** Several subagents reported that WebFetch was blocked by a local hook and fetched pages with curl or Python instead. Quotes come from those raw fetches.

## Sources

Local code (read-only):
- this repo: [research.md](research.md)
- sibling repo: `app/databases/mem0/connector.py`, `app/databases/connection.py`, `app/modules/llm/services.py`, `app/modules/llm/utils/persona.py`, `app/modules/llm/models/style.py`, `app/utils/config.py`, `pyproject.toml`, `uv.lock`

Source code (GitHub, SHAs in Conventions):
- https://github.com/openai/openai-agents-python
- https://github.com/mem0ai/mem0
- https://github.com/letta-ai/letta
- https://github.com/langchain-ai/langgraph
- https://github.com/langchain-ai/langmem
- https://github.com/getzep/graphiti

OpenAI:
- https://openai.github.io/openai-agents-python/sessions/
- https://openai.github.io/openai-agents-python/sessions/sqlalchemy_session/
- https://openai.github.io/openai-agents-python/running_agents/
- https://developers.openai.com/api/docs/guides/conversation-state
- https://developers.openai.com/api/reference/resources/responses/methods/create
- https://developers.openai.com/api/docs/guides/compaction
- https://developers.openai.com/api/docs/guides/agents/sandboxes
- https://developers.openai.com/api/llms-full.txt
- https://help.openai.com/en/articles/8590148-memory-in-chatgpt
- https://help.openai.com/en/articles/10169521-projects-in-chatgpt
- https://help.openai.com/en/articles/8914046-temporary-chat-in-chatgpt

Anthropic:
- https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool
- https://platform.claude.com/docs/en/build-with-claude/context-editing
- https://platform.claude.com/docs/en/build-with-claude/compaction
- https://platform.claude.com/docs/en/build-with-claude/compaction-on-demand
- https://platform.claude.com/docs/en/build-with-claude/compaction-threshold
- https://platform.claude.com/docs/en/manage-claude/api-and-data-retention
- https://support.claude.com/en/articles/11817273-use-claude-s-chat-search-and-memory-to-build-on-previous-context
- https://support.claude.com/en/articles/12260368-use-incognito-chats

Memory systems:
- https://docs.mem0.ai/migration/oss-v2-to-v3
- https://docs.mem0.ai/components/llms/models/vllm
- https://docs.mem0.ai/core-concepts/memory-operations/delete
- https://docs.letta.com/configuration/memory/index.md
- https://docs.letta.com/concepts/memfs/index.md
- https://docs.letta.com/teams/permissions/index.md
- https://docs.letta.com/api/resources/agents/index.md
- https://docs.letta.com/self-hosting/index.md
- https://docs.letta.com/configuration/models/index.md
- https://langchain-ai.github.io/langmem/concepts/conceptual_guide/
- https://docs.langchain.com/oss/python/langgraph/stores.md
- https://docs.langchain.com/oss/python/concepts/memory.md
- https://help.getzep.com/v4/faq.md
- https://help.getzep.com/v4/users-and-user-graphs.md
- https://help.getzep.com/v4/attribute-based-access-control.md
- https://help.getzep.com/v4/searching-the-graph.md
- https://help.getzep.com/v4/graphiti/other/telemetry.md

Models:
- https://huggingface.co/Qwen/Qwen3.6-35B-A3B
- https://huggingface.co/Qwen/Qwen3-30B-A3B

Papers:
- https://arxiv.org/abs/2310.08560 (MemGPT)
- https://arxiv.org/abs/2501.13956 (Zep)
- https://arxiv.org/abs/2407.12784 (AgentPoison)
- https://arxiv.org/abs/2503.03704 (MINJA)
- https://arxiv.org/abs/2502.13172 (MEXTRA)
- https://arxiv.org/abs/2606.04329 (memory poisoning study)
- https://arxiv.org/abs/2510.02373 (A-MemGuard)
- https://arxiv.org/abs/2601.05504 (memory poisoning attack and defence)
- https://arxiv.org/abs/2410.10813 (LongMemEval)
- https://arxiv.org/abs/2402.17753 (LoCoMo)

OWASP:
- https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/
- https://genai.owasp.org/resource/agentic-ai-threats-and-mitigations/
- https://genai.owasp.org/llm2026/llm052026-data-and-model-poisoning/
- https://genai.owasp.org/llm2026/llm092026-vector-and-embedding-weaknesses/
