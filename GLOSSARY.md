# Agentic RAG

A terminal knowledge assistant built as a small agent harness. The harness runs
conversations with a model, and plugins bring the data and the tools.

## Harness

**Harness**:
The core that runs conversations with the model. It holds turns, approvals,
jobs and limits. It reaches data only through plugins and MCP servers.
_Avoid_: framework, engine, agent_with_tools

**Channel**:
The surface a user talks to the harness through. The terminal is the only
channel today.
_Avoid_: frontend, UI, client

**Plugin**:
A self-contained folder that brings tools, instructions and a scope to the
harness, and owns the resources behind them.
_Avoid_: extension, integration, module

**Manifest**:
A plugin's declaration of its name, its entry point and the flags on each of
its tools.
_Avoid_: plugin config

**MCP server**:
An external tool provider reached over MCP. It is not a plugin.
_Avoid_: connector, remote plugin

**Tool**:
A function the model may call during a turn.
_Avoid_: action, function

**Write tool**:
A tool whose manifest declares that it changes state. It runs only after an
approval.
_Avoid_: action, side-effect tool

**Approval**:
The user's yes or no on one pending write tool call.
_Avoid_: confirmation, consent

## Conversation

**Principal**:
The identity whose data and local state a conversation uses. Today it is the
operating system user.
_Avoid_: user id, account

**Turn**:
One user question through to its final answer, including any pauses for
approval.
_Avoid_: request, round

**Scope**:
The part of a conversation's key that a plugin contributes. It changes when the
data the plugin can read changes, which starts a new conversation history.
_Avoid_: fingerprint, data version

**Job**:
A background piece of work that a turn starts for a large request. It returns
one combined result outside the conversation history.
_Avoid_: task, background task

**Sub-agent**:
A read-only agent that runs one part of a job.
_Avoid_: worker, child agent

## Data

**Article**:
A source document indexed for search.
_Avoid_: doc, page

**CSV dataset**:
One CSV file imported for querying.
_Avoid_: structured data, table, sheet
