# JARVIS Implementation Plan

This document tracks implementation milestones and their acceptance criteria.

> **Current status:** Phase 1 conversation storage and Phase 2 Gemini + LangChain chat are implemented and locally verified by the project owner. Phase 3 automatic memory processing is now implemented in the repository and awaits local installation and test verification.

## Product decisions

| Area | Decision |
|---|---|
| Product goal | A personal assistant that builds a reliable, useful understanding of its owner over time |
| LLM | Gemini API initially |
| LLM integration | LangChain for model access, prompts, structured output, retrievers, and tools |
| Workflow orchestration | LangGraph for stateful multi-step workflows, routing, loops, checkpoints, and approvals |
| API | Python + FastAPI |
| Cloud target | Zoho Catalyst, subject to validating runtime and service limits |
| Structured data | SQLAlchemy repository abstraction; SQLite locally, cloud adapter later |
| Semantic index | ChromaDB behind a vector-store interface |
| Conversation retention | Preserve complete transcripts for important conversations; summarize ordinary conversations before removing raw messages |
| Memory creation | Automatic, with provenance, confidence, conflict handling, and user correction |
| Memory management | Automatic consolidation and organization, with user inspection/export/deletion controls |
| Execution model | Cloud-first; local companion added later for operations on the owner's computer |

## Implemented phases

### Phase 1 — Conversation foundation
- FastAPI application and SQLite/SQLAlchemy persistence.
- Conversation and message models and repositories.
- Conversation CRUD/read APIs.
- Initial automated API tests; owner confirmed the initial five tests passed.

### Phase 2 — Gemini + LangChain chat
- ChatGoogleGenerativeAI integration.
- Recent conversation history passed to Gemini.
- User and assistant messages persisted.
- Chat API creates a conversation when no ID is supplied.
- Owner confirmed local chat testing works.

### Phase 3 — Automatic personal memory
- Memory and memory-revision database models.
- Gemini-powered extraction using a Pydantic-validated output schema.
- Automatic extraction scheduled as a FastAPI background task after successful chat responses.
- Durable categories: profile, preference, goal, project, experience, and other.
- Importance and confidence scores.
- Source conversation and source message IDs stored for provenance.
- Existing category/key pairs are updated instead of duplicated; content changes create revision records.
- Memory inspection, correction, and deletion APIs.
- Sensitive information and secrets are explicitly excluded by the extraction prompt.
- Local automated tests added; owner verification is pending.

## Phase 3 API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | /api/v1/memories | List active memories; optional category and limit |
| PATCH | /api/v1/memories/{id} | Correct memory content and optionally importance |
| DELETE | /api/v1/memories/{id} | Delete a memory and its revision history |

Memory extraction runs after a successful /api/v1/chat response. The background task opens its own database session and logs failures without changing the already-completed chat response.

## Next phases

### Phase 4 — Semantic memory retrieval
- Add an embedding provider interface.
- Add ChromaDB persistence and indexing.
- Retrieve relevant memories by semantic similarity and importance.
- Inject only relevant memory into the chat context.
- Add tests for relevance, stale facts, and retrieval limits.

### Phase 5 — LangChain tool calling
- Add typed, permission-checked tools.
- Start with calculator and read-only memory search.
- Connect tools to Gemini using LangChain.
- Record tool requests and outcomes.

### Phase 6 — LangGraph workflows
- Stateful multi-step agent workflows.
- Checkpointing, retry handling, and approval gates.

### Phase 7 — Personal document knowledge base
- Secure upload, chunking, indexing, retrieval, and source-grounded answers.

### Phase 8 — Web application
- Chat UI, memory controls, project views, and approvals.

### Phase 9 — Cloud deployment
- Validate Zoho Catalyst AppSail, durable database/storage, secrets, monitoring, and backups.

### Phase 10 — Voice, local companion, and safe evolution
- Voice interaction, scoped local browser/computer actions, and evaluation-driven improvements.

## Development and safety principles

1. Keep business logic separate from provider integrations.
2. Use typed request and response schemas.
3. Make background jobs retryable and idempotent.
4. Do not store secrets or sensitive personal details as automatic memories.
5. Preserve provenance and correction history.
6. Provide owner inspection, correction, and deletion controls.
7. Never allow self-improvement workflows to deploy code or change permissions without owner approval.
8. Run automated tests after each phase and do not mark a phase verified until the project owner confirms local results.
