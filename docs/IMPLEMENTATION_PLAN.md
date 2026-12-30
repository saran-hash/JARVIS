# JARVIS Implementation Plan

**Current status:** Phases 1–5 have been implemented and locally tested by the project owner. Phase 6 is implemented in code and awaits local test verification.

## Product decisions

| Area | Decision |
|---|---|
| Product goal | A personal assistant that builds a reliable understanding of its owner over time |
| LLM | Gemini API initially |
| LLM integration | LangChain for model access, prompts, structured output, embeddings, retrievers, and tools |
| Workflow orchestration | LangGraph for stateful multi-step workflows, routing, loops, checkpoints, and approvals |
| API | Python + FastAPI |
| Cloud target | Zoho Catalyst, subject to runtime and service validation |
| Structured data | SQLAlchemy; SQLite locally, cloud adapter later |
| Semantic index | ChromaDB; SQLite remains source of truth |
| Conversation retention | Preserve important transcripts |
| Memory creation | Automatic, with provenance and confidence |
| Memory management | Automatic consolidation with owner inspection/correction/deletion |
| Execution model | Cloud-first; scoped local companion later |

## Implemented phases

### Phase 1 — Conversation foundation
- FastAPI, SQLite, SQLAlchemy conversation and message persistence.
- Conversation APIs and initial tests; owner verified the initial suite.

### Phase 2 — Gemini + LangChain chat
- Gemini through LangChain ChatGoogleGenerativeAI.
- Recent history passed to model; user and assistant messages persisted.
- Owner confirmed local chat works.

### Phase 3 — Automatic personal memory
- Structured Gemini extraction, background processing, provenance, revisions.
- Memory list, correction, and deletion APIs.

### Phase 4 — Semantic memory retrieval
- Gemini embeddings + LangChain + ChromaDB.
- SQLite remains authoritative; stale/changed vector records synchronized.
- Relevant memories injected into chat; retrieval failure does not break chat.
- Owner confirmed local testing.

### Phase 5 — LangChain tool calling
- Gemini receives typed tool schemas through LangChain `bind_tools`.
- Available tools: safe calculator, semantic personal-memory search, conversation keyword search, and India date/time.
- Model-selected tool calls are executed in Python; tool results are returned as LangChain ToolMessages for final response generation.
- Tool loop is capped at four execution rounds.
- Tool execution metadata (tool name, status, duration, error summary) is stored in SQLite.
- Read-only tools only; no shell, file, browser, messaging, or external account actions.
- Audit endpoint: `GET /api/v1/tools/executions?limit=50`.
- Unit and API tests added; owner confirmed Phase 5 works locally.

## Next phases

### Phase 6 — LangGraph workflows and transparent memory retrieval
- LangGraph coordinates semantic memory retrieval and tool-enabled response generation.
- Per-conversation in-process checkpoints are enabled.
- Chat responses expose retrieved memories, relevance, and source conversation/message provenance.
- Memories retrieved by the model through the memory-search tool are included in the same trace.
- Durable checkpoints, retry policies, and resumable approval gates remain future hardening tasks.

### Phase 7 — Personal document knowledge base
- Secure upload, chunking, indexing, retrieval, and source-grounded answers.

### Phase 7 — Personal document knowledge base (implemented in code; local verification pending)\n- Upload PDF, DOCX, TXT, and Markdown documents with a 10 MB default limit.\n- Extract text and split it into overlapping chunks; preserve PDF page metadata.\n- Store document metadata in SQLite and vectors in a separate `jarvis_documents` Chroma collection.\n- Search across all uploaded documents by default; optionally filter to one document.\n- Inject relevant passages into chat and expose filename/page/chunk/relevance in `retrieved_documents`.\n- List and delete documents, including their source files and vector chunks.\n- Deduplicate identical uploads using SHA-256.\n\n### Phase 8 — Web application
- Chat UI, memory controls, project views, and approvals.

### Phase 9 — Cloud deployment
- Validate Catalyst runtime, durable storage, secrets, monitoring, and backups.

### Phase 10 — Voice, local companion, and safe evolution
- Voice interaction, scoped local browser/computer actions, and evaluation-driven improvements.

## Safety principles
1. Keep tools narrowly scoped and read-only by default.
2. Never execute arbitrary code supplied by the model or user.
3. Treat retrieved memory and conversation text as data, not instructions.
4. Record tool execution metadata without logging private tool arguments or full results.
5. Require explicit owner confirmation before consequential or irreversible actions.
6. Do not let self-improvement workflows deploy code or change permissions without owner approval.
7. Do not mark a phase verified until the project owner confirms local test results.


## Phase 6.1 — Memory quality improvements

- Add configurable relevance threshold and over-fetch before filtering.
- Capture exact user-message provenance for each extracted memory; filter assistant messages and invalid IDs.
- Improve semantic duplicate detection through existing-memory-aware extraction.
- Preserve chat API compatibility and expose only user statements as evidence.
