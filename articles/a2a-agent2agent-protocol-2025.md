---
id: a2a-agent2agent-protocol-2025
title: "Announcing the Agent2Agent Protocol (A2A)"
type: article
authors: ["Rao Surapaneni", "Miku Jha", "Michael Vakoc", "Todd Segal"]
organizations: ["Google", "Google Cloud"]
published: 2025-04-09
venue: "Google Developers Blog"
url: "https://developers.googleblog.com/en/a2a-a-new-era-of-agent-interoperability/"
pdf_url: ""
arxiv_id: ""
topics: [ai-agents, multi-agent-systems, interoperability-protocols, open-standards, enterprise-ai]
key_concepts: [agent2agent-protocol, client-agent, remote-agent, agent-card, capability-discovery, task-lifecycle, artifact, message-parts, user-experience-negotiation, long-running-tasks]
models: []
datasets: []
relations:
  - type: related_to
    target: model-context-protocol-2024
    note: "Google explicitly frames A2A as complementary to MCP: MCP gives an agent tools and context, A2A lets agents talk to each other."
  - type: related_to
    target: llm-powered-autonomous-agents-2023
    note: "A2A standardizes communication between the kind of autonomous LLM agents that overview describes, extending them to multi-vendor multi-agent settings."
  - type: related_to
    target: building-effective-agents-2024
    note: "Both deal with composing LLM agents into larger workflows; A2A addresses the cross-vendor interoperability layer."
retrieved: 2026-11-10
---

# Announcing the Agent2Agent Protocol (A2A)

## Summary

In this April 2025 post, Google announced Agent2Agent (A2A), an open protocol that lets AI agents built by different vendors or in different frameworks communicate, exchange information securely, and coordinate actions across enterprise platforms. More than 50 technology and services partners supported the launch, including Atlassian, Salesforce, SAP, ServiceNow, LangChain, MongoDB, PayPal and Workday, and consultancies such as Accenture, Deloitte, KPMG and McKinsey. A2A follows five design principles: embrace agentic capabilities, build on existing standards (HTTP, SSE, JSON-RPC), be secure by default, support long-running tasks, and be modality agnostic. Its core model is a client agent delegating tasks to a remote agent, which it discovers through a JSON "Agent Card"; tasks have a lifecycle, produce "artifacts", and exchange messages made of typed "parts". Google positions A2A as complementary to Anthropic's Model Context Protocol (MCP).

## Problem & Motivation

Enterprises are deploying autonomous agents for tasks such as ordering laptops, assisting customer-service representatives and supporting supply-chain planning. To get full value, these agents need to collaborate in a dynamic multi-agent ecosystem that spans siloed data systems and applications, even when the agents come from different vendors or frameworks. Without a shared protocol, each agent pairing needs custom glue, agents cannot be managed consistently across platforms and clouds, and an agent is often reduced to being a "tool" of another. Google says it designed A2A from its own experience deploying large-scale multi-agent systems for customers. The aim is a standard way for any A2A-speaking agent to connect with any other.

## Key Contributions

- An open, open-source protocol for agent-to-agent communication, released with a draft specification, code samples and example scenarios (GitHub: google/A2A; site: google.github.io/A2A).
- Five explicit design principles aimed at enterprise multi-agent deployments.
- A conceptual model of client and remote agents, Agent Card-based capability discovery, task lifecycle management, artifacts, messages and content parts.
- A UI-aware *user experience negotiation* mechanism that lets agents agree on content formats and display capabilities.
- A launch ecosystem of 50+ technology and service partners, with a stated plan for a production-ready version later in 2025.
- Clear positioning against MCP: A2A handles agent-to-agent interaction, MCP handles agent-to-tool and agent-to-context interaction.

## Method / Approach

**Design principles (from the post).**
1. **Embrace agentic capabilities**: agents collaborate in their natural, unstructured modes even when they share no memory, tools or context, so true multi-agent scenarios are possible without reducing an agent to a "tool".
2. **Build on existing standards**: HTTP, Server-Sent Events (SSE) and JSON-RPC, to ease integration with existing IT stacks.
3. **Secure by default**: enterprise-grade authentication and authorization, at parity with OpenAPI's authentication schemes at launch.
4. **Support for long-running tasks**: from quick tasks to deep research lasting hours or days with humans in the loop, with real-time feedback, notifications and state updates.
5. **Modality agnostic**: support beyond text, including audio and video streaming.

**How it works (from the post).**
- **Roles.** A *client agent* formulates and communicates tasks. A *remote agent* acts on them to provide information or take action.
- **Capability discovery.** Agents advertise their capabilities in a JSON *Agent Card*, which the client uses to choose the best agent for a task.
- **Task management.** Interaction is oriented around a protocol-defined *task* object with a lifecycle. A task may complete immediately, or for long-running work the agents keep each other in sync on status. A task's output is an *artifact*.
- **Collaboration.** Agents send each other *messages* carrying context, replies, artifacts or user instructions.
- **User experience negotiation.** Each message contains *parts*: fully formed pieces of content, such as a generated image, each with a content type. Agents use these types to negotiate formats and the user's UI capabilities, such as iframes, video or web forms.

**Worked example: candidate sourcing.** In a unified interface such as Google Agentspace, a hiring manager asks their agent to find candidates matching a job listing, location and skill set. That agent works with specialized remote agents to source candidates. The manager then directs it to schedule interviews, and after interviews another agent can handle background checks.

**Details from the current specification site (a2a-protocol.org), not from the 2025 blog post:**
- The latest released specification is version 1.0.0 (earlier versions: 0.1.0, 0.2.6, 0.3.0). The normative data model is defined in a protobuf file (`spec/a2a.proto`).
- **Data model.** A *Task* has an id, an optional contextId, a status, artifacts, a message history and metadata. A *Message* has a role (user or agent) and parts. *Parts* hold text, file or structured data. *Artifacts* are task outputs made of parts, and the spec says results should go in artifacts rather than messages.
- **Task states.** Submitted, working and completed. Terminal states are completed, failed, canceled and rejected. Interrupted states are input-required and auth-required.
- **Operations.** SendMessage, SendStreamingMessage, GetTask, ListTasks, CancelTask, SubscribeToTask, push-notification config management, and GetExtendedAgentCard.
- **Bindings.** JSON-RPC, gRPC and HTTP+JSON/REST. Streaming delivers ordered task, message, status-update and artifact-update events. Push notifications are sent as HTTP POSTs to a client webhook.
- **Security schemes.** API key, HTTP auth, OAuth2, OpenID Connect and mutual TLS.
- **Agent Card contents.** Identity, provider, capabilities, skills, service endpoint, authentication requirements, extensions and optional signatures.
- **Governance.** The A2A home page says the protocol was donated by Google to the Linux Foundation and is maintained by a Technical Steering Committee with representatives from AWS, Cisco, Google, IBM Research, Microsoft, Salesforce, SAP and ServiceNow. A banner announces that A2A has joined the Agentic AI Foundation. SDKs are listed for Python, JavaScript, Java, C#/.NET, Go and Rust.

## Results & Findings

The post is a protocol announcement and reports no experiments or benchmarks. Its concrete outcomes are:
- an open-source draft specification and samples
- support from more than 50 partners at launch:
  - technology partners named in the text: Atlassian, Box, Cohere, Intuit, LangChain, MongoDB, PayPal, Salesforce, SAP, ServiceNow, UKG and Workday
  - service providers: Accenture, BCG, Capgemini, Cognizant, Deloitte, HCLTech, Infosys, KPMG, McKinsey, PwC, TCS and Wipro
- partner testimonials. For example, Atlassian said A2A will help agents "discover, coordinate, and reason with one another" (in the context of its Rovo agents), and Articul8 said its ModelMesh "Agent-of-Agents" will treat A2A as a first-class citizen. Arize AI, Ask-AI, SAP (Joule) and services firms including BCG, Capgemini, EPAM, KPMG and Wipro also contributed quotes.
- a commitment to a production-ready release with partners later in 2025

## Key Concepts

- **Agent2Agent (A2A) protocol**: an open standard for communication and task delegation between independent, possibly opaque, AI agents.
- **Client agent**: the agent that formulates tasks and sends them to other agents on the user's behalf.
- **Remote agent**: the agent that receives a task and acts on it.
- **Agent Card**: a JSON document in which an agent advertises its identity, capabilities, skills, endpoint and auth requirements for discovery.
- **Capability discovery**: using Agent Cards to find the agent best suited to a task.
- **Task**: a protocol-defined unit of work with a lifecycle and status, from immediate completion to long-running work.
- **Artifact**: the output produced by a task.
- **Message**: a communication turn between agents carrying context, replies, artifacts or instructions.
- **Part**: a typed, fully formed piece of content inside a message or artifact (text, file or data).
- **User experience negotiation**: agents agreeing on content types and UI affordances (iframes, video, web forms).
- **Long-running task support**: status updates, streaming and notifications for tasks lasting hours or days, possibly with humans in the loop.
- **Opaque agents**: agents that collaborate without exposing internal memory, tools or proprietary logic.
- **Agent-to-agent vs agent-to-tool**: the division of labor in which A2A connects agents to each other and MCP connects agents to tools and context.
- **Modality agnosticism**: support for audio, video and other non-text content.

## Limitations & Open Questions

- At announcement, A2A was a draft specification. The production-ready version was promised for later in 2025, and the spec has since gone through several released versions (0.1.0 through 1.0.0), so early implementations may not match the current spec.
- The post gives no performance, reliability or security evaluation. Interoperability claims depend on adoption.
- Security at launch rested on parity with OpenAPI authentication schemes. Trust, authorization scoping and safety across organizational boundaries remain implementation concerns.
- How A2A and MCP are best combined in one system (for example, when an agent should be exposed as a tool versus a peer agent) is left to architects.
- Partner testimonials are endorsements, not evidence of production deployment.

## Impact & Legacy

A2A became a leading open standard for agent-to-agent interoperability. It complements MCP's agent-to-tool layer, and the two are now commonly presented as layers of an agent interoperability stack. According to the protocol site, governance moved from Google to the Linux Foundation, with a multi-vendor steering committee (AWS, Cisco, Google, IBM Research, Microsoft, Salesforce, SAP, ServiceNow), and A2A later joined the Agentic AI Foundation. The current site lists official SDKs in six languages. Its Agent Card, task, artifact and part vocabulary became a reference model for describing multi-agent delegation in enterprise systems.

## Entities

- **People**: Rao Surapaneni (VP and GM, Business Application Platform), Miku Jha (Director, AI/ML Partner Engineering, Google Cloud), Michael Vakoc (Product Manager, Google Cloud), Todd Segal (Principal Engineer, Business Application Platform); quoted partners include Brendan Haire (Atlassian), Arun Subramaniyan (Articul8), Jason Lopatecki (Arize AI), Alon Talmor (Ask-AI), Djon Kleine (BCG)
- **Organizations**: Google, Google Cloud, Anthropic (MCP), Atlassian, Box, Cohere, Intuit, LangChain, MongoDB, PayPal, Salesforce, SAP, ServiceNow, UKG, Workday, Accenture, BCG, Capgemini, Cognizant, Deloitte, HCLTech, Infosys, KPMG, McKinsey, PwC, TCS, Wipro, EPAM, Articul8, Arize AI, Ask-AI; Linux Foundation and Agentic AI Foundation (governance, per spec site)
- **Models**: none named
- **Datasets/Benchmarks**: none
- **Tools/Frameworks**: A2A specification and SDKs (Python, JavaScript, Java, C#/.NET, Go, Rust), Agent Card, HTTP, Server-Sent Events, JSON-RPC 2.0, gRPC, OpenAPI authentication schemes, OAuth2, OpenID Connect, Google Agentspace, Model Context Protocol, Atlassian Rovo, SAP Joule, Articul8 ModelMesh

## Source

Surapaneni, R., Jha, M., Vakoc, M., & Segal, T. (Google). "Announcing the Agent2Agent Protocol (A2A)." Google Developers Blog, 9 April 2025. https://developers.googleblog.com/en/a2a-a-new-era-of-agent-interoperability/. Specification, data-model and governance details are from the A2A protocol site, https://a2a-protocol.org/latest/ and https://a2a-protocol.org/latest/specification/ (v1.0.0), accessed 2026-11-10.
