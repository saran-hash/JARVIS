# JARVIS Implementation Plan

This document converts the JARVIS architecture into an incremental, testable build plan. Follow the phases in order. Each phase has a concrete deliverable and acceptance criteria so that the project grows from a dependable personal chat application into a memory-driven, tool-using agent.

> **Current status:** Phase 1 backend foundation has been committed (FastAPI, SQLite/SQLAlchemy, conversation and message APIs, and initial tests). Phase 1 remains in progress until persistence/restart, idempotency, owner-scoping, and automated test execution are verified. Later phases are not implemented.

## Product decisions

| Area | Decision |
|---|---|
| Product goal | A personal assistant that builds a reliable, useful understanding of its owner over time |
| LLM | Gemini API initially |
| LLM integration | LangChain for model access, prompts, structured output, retrievers, and tools |
| Workflow orchestration | LangGraph for stateful multi-step workflows, routing, checkpoints, and approvals |
| API | Python + FastAPI |
| Cloud target | Zoho Catalyst, subject to validating runtime and service limits |
| Structured data | A repository interface with a local development adapter and a Catalyst adapter |
| Semantic index | ChromaDB behind a vector-store interface |
| Conversation retention | Preserve complete transcripts for important conversations; summarize ordinary conversations before removing raw messages |
| Memory creation | Automatic, with provenance, confidence, conflict handling, and user correction |
| Memory management | Automatic consolidation and organization, with user inspection/export/deletion controls |
| Execution model | Cloud-first; local companion added later for operations on the owner's computer |

## Architecture at a glance

```mermaid
flowchart TD
    UI[React Web App / later Voice UI] --> API[FastAPI]
    API --> AUTH[Authentication and authorization]
    API --> APP[Application services]
    APP --> MEM[Memory retrieval service]
    APP --> GRAPH[LangGraph workflow]
    GRAPH --> LC[LangChain model and tool layer]
    LC --> GEM[Gemini API]
    LC --> TOOLS[Registered tools]
    TOOLS --> MEM
    TOOLS --> DOC[Document retrieval]
    TOOLS --> WEB[Web research]
    TOOLS --> GH[GitHub integration]
    APP --> DB[(Structured storage)]
    APP --> VEC[(ChromaDB)]
    APP --> FILES[(Object storage)]
    GRAPH --> CHECK[Workflow checkpoints]
    CHECK --> DB
```

### Responsibilities: do not mix these layers

- **FastAPI** exposes HTTP endpoints, authenticates requests, validates input, and returns responses.
- **Application services** implement JARVIS business rules such as saving conversations and retrieving memories.
- **LangChain** connects Gemini to prompts, structured outputs, retrievers, and tools. It is the model/tool integration layer.
- **LangGraph** coordinates multi-step stateful work, conditional routing, retries, checkpointing, and human approval.
- **Gemini** interprets requests and generates responses. It does not directly access the database, filesystem, browser, or computer.
- **Tools** are explicitly registered Python functions. The application validates and authorizes each call before execution.
- **Repositories/adapters** isolate the application from Catalyst, SQLite, ChromaDB, and other provider-specific details.

## Phase 0 — Project setup and engineering baseline

**Goal:** Make the repository reproducible before writing application logic.

### Tasks

1. Clone the repository and create a Python virtual environment.
2. Select and pin a supported Python version and dependency versions.
3. Add `.gitignore`, `.env.example`, formatting/lint configuration, and a basic test setup.
4. Create the backend package and a minimal FastAPI application.
5. Add a health endpoint and application settings loaded from environment variables.
6. Add a README status note and an architecture decision log.

### Expected initial structure

```text
JARVIS/
├── backend/
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   └── api/
│   │       └── health.py
│   ├── tests/
│   ├── requirements.txt
│   └── .env.example
├── docs/
│   ├── IMPLEMENTATION_PLAN.md
│   └── decisions/
├── .gitignore
└── README.md
```

### Acceptance criteria

- A clean clone can create the environment and install dependencies.
- The app starts locally and `GET /health` returns a successful response.
- Secrets are loaded from environment variables and are not committed.
- At least one automated test runs successfully.

**Do not start:** agent loops, voice, browser automation, or cloud deployment yet.

---

## Phase 1 — Backend foundation and conversation persistence

**Goal:** JARVIS can save and retrieve its own conversation history after a restart.

### Tasks

1. Define typed request/response schemas for conversations and messages.
2. Implement conversation and message repository interfaces.
3. Use a simple local database adapter for development; keep the interface provider-neutral.
4. Implement message creation with stable IDs, sequence ordering, timestamps, and idempotency.
5. Implement endpoints to create/list/read conversations and append messages.
6. Add owner identity to records and enforce owner-scoped access, even in the initial single-user version.
7. Add integration tests for persistence, ordering, duplicate requests, and unauthorized access.

### Suggested endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/v1/conversations` | Create a conversation |
| GET | `/api/v1/conversations` | List conversations |
| GET | `/api/v1/conversations/{id}` | Read a conversation |
| POST | `/api/v1/conversations/{id}/messages` | Append a message |

### Acceptance criteria

- A user message and assistant message can be saved with correct order.
- A conversation can be retrieved after stopping and restarting the backend.
- Duplicate retries do not create duplicate messages.
- Data access is scoped to the authenticated owner.
- Failed writes return clear errors and do not silently lose data.

**Milestone 1:** JARVIS has durable conversation storage. This is the first non-negotiable milestone.

---

## Phase 2 — Gemini integration through LangChain

**Goal:** JARVIS can generate a response using Gemini while keeping model-provider code separate from API routes.

### Why LangChain starts here

LangChain should not be postponed until the project has many agents. Use it early as a thin integration layer around Gemini. Do not build a complex agent yet.

### Tasks

1. Install and configure the compatible `langchain`, `langchain-core`, and `langchain-google-genai` packages.
2. Create a `ChatModelService` that initializes Gemini from `GEMINI_API_KEY` and a configurable model ID.
3. Use LangChain message types and prompt templates for system instructions and conversation messages.
4. Create a bounded conversation-context builder; do not send unlimited history to Gemini.
5. Call the model from an application service, not directly from the FastAPI route.
6. Persist the user's message and generated assistant response.
7. Handle quota, timeout, provider, and invalid-response errors.
8. Add tests with a mocked model so tests do not require paid API calls.

### Suggested modules

```text
backend/app/
├── llm/
│   ├── model_factory.py
│   ├── chat_service.py
│   └── prompts.py
├── services/
│   └── chat_service.py
└── api/
    └── chat.py
```

### Acceptance criteria

- A chat request is persisted and receives a Gemini response.
- The model ID and API key are configurable.
- Provider failures are handled without losing the user's message.
- Unit tests can run without contacting Gemini.
- The app does not depend on the Gemini web chat history for its own records.

---

## Phase 3 — Automatic memory processing

**Goal:** JARVIS automatically decides what is worth remembering and preserves source evidence.

### Tasks

1. Add a background-job interface and a durable job record.
2. Implement importance classification using deterministic signals plus a Gemini structured-output classifier.
3. Retain complete transcripts for important conversations.
4. For ordinary conversations, create and persist a useful summary before raw-message cleanup.
5. Extract candidate profile, preference, episodic, semantic, and project memories.
6. Store source conversation/message IDs, timestamps, confidence, and explicit-versus-inferred status.
7. Detect duplicates and compare new facts with existing memories.
8. Preserve conflicting facts as uncertain or historical; do not silently overwrite.
9. Add retry handling and idempotency for every memory-processing job.
10. Provide a way for the owner to mark a conversation important or correct an extracted memory.

### Importance signals

- High: long-term goals, personal preferences, project decisions, major changes, milestones, explicit corrections.
- Medium: ongoing learning progress, useful technical context, recurring work patterns.
- Low: one-off general questions and casual exchanges.

### Acceptance criteria

- Important conversations retain their original messages.
- Ordinary conversations are summarized before raw-message cleanup.
- Every memory has provenance and confidence metadata.
- Reprocessing a conversation does not create duplicate memories.
- Conflicts are visible and traceable.
- Failed jobs can be retried without data loss.

---

## Phase 4 — Semantic memory and retrieval

**Goal:** JARVIS can recall relevant facts and past conversations by meaning, not only exact keywords.

### Tasks

1. Add a vector-store interface and a local persistent ChromaDB adapter.
2. Select a currently supported Gemini embedding model and record its exact ID/version in configuration.
3. Embed approved memory records and conversation summaries.
4. Store vector IDs and metadata references in structured storage.
5. Implement semantic search with filters for user, project, memory type, date, and status.
6. Combine semantic retrieval with exact keyword and metadata search.
7. Rank results using relevance, recency, confidence, and importance.
8. Return source references with retrieved context.
9. Add a context-budget policy so only relevant snippets are passed to Gemini.
10. Test retrieval with a small set of realistic owner-history questions.

### Acceptance criteria

- A question can retrieve a relevant memory even when it uses different wording.
- Search results are owner-scoped and can be filtered by project/date/type.
- Superseded or deleted memories are not returned as current facts.
- JARVIS can identify when no reliable memory supports an answer.
- Vector records can be rebuilt from canonical structured memory data.

---

## Phase 5 — Tool calling with LangChain

**Goal:** Gemini can request approved JARVIS capabilities through typed tools, with the application retaining control of execution.

### Tool-calling lifecycle

1. The application gives the model a list of available tool names, descriptions, and input schemas.
2. Gemini decides whether a tool is needed and returns a structured tool-call request.
3. LangChain parses the tool call and maps it to a registered Python tool.
4. JARVIS validates the arguments and checks the current user's permissions.
5. The tool implementation calls an application service or external integration.
6. The tool returns a structured result or a safe error.
7. LangChain sends the result back to Gemini for a final response.
8. JARVIS records the tool name, arguments (redacted where needed), approval decision, result status, and duration.

**Important:** the LLM does not execute arbitrary Python or receive unrestricted shell access. A tool is an explicitly registered function, and the application—not the model—enforces authorization.

### Build tools in this order

| Tool | First implementation | Permission |
|---|---|---|
| `search_personal_memory` | Search the memory service | Owner-scoped read |
| `search_conversation_history` | Search retained transcripts/summaries | Owner-scoped read |
| `get_project_status` | Read project memory | Owner-scoped read |
| `calculator` | Safe deterministic arithmetic | No external access |
| `search_documents` | Retrieve indexed document chunks | Owner-scoped read |
| `web_research` | Search public sources and return citations | Read-only |
| `github_read` | Read approved repository content | Repository-scoped |
| `github_write` | Create/update repository content | Explicit approval |
| `browser_action` | Approved browser interaction | Domain/session restrictions |
| `computer_action` | Local device action through companion | Explicit local consent |

### Acceptance criteria

- At least the first three read-only memory/project tools work end to end.
- Tool arguments are schema-validated.
- Unauthorized calls are rejected before execution.
- Tool failures are returned to the model as safe, structured errors.
- Tool calls and results are auditable.
- Write/destructive tools require approval and are not enabled by default.

---

## Phase 6 — LangGraph agent workflows

**Goal:** JARVIS can complete multi-step tasks reliably instead of relying on a single model response.

### Why LangGraph is separate from LangChain

LangChain provides the model and tool integration. LangGraph manages the workflow: state, routing, loops, checkpoints, retries, and human approval.

### First workflows

1. **Personal question:** retrieve memory → compose answer → cite/identify memory sources.
2. **Project continuation:** identify project → load recent events and decisions → inspect next steps → respond.
3. **Research task:** plan research → call read-only research tools → compare evidence → summarize with citations.
4. **Repository task:** inspect repository → propose changes → request approval → execute write → verify result.
5. **Memory maintenance:** identify stale/duplicate candidates → propose consolidation → validate → update records.

### Tasks

- Define typed graph state and nodes.
- Add conditional routing based on intent and tool results.
- Add checkpoint persistence and resume support.
- Add bounded retries and timeouts.
- Add approval interrupts before external writes or consequential actions.
- Add trace IDs and execution logs.
- Test normal, failure, timeout, and approval/resume paths.

### Acceptance criteria

- A workflow can pause for approval and resume with the same state.
- A failed tool does not cause the graph to claim success.
- Retries are bounded and do not duplicate side effects.
- The user can inspect what tools were called and why.
- Every workflow has an explicit stopping condition.

---

## Phase 7 — Personal document knowledge base

**Goal:** JARVIS can answer questions from the owner's approved files.

### Tasks

1. Add authenticated document upload and file metadata records.
2. Store original files in the configured object-storage adapter.
3. Validate file type, size, and content before processing.
4. Extract text from supported PDF, DOCX, and TXT files.
5. Chunk text with source/page metadata.
6. Generate embeddings and store chunks in ChromaDB.
7. Retrieve relevant chunks and answer with document/source references.
8. Treat document text as untrusted data; never follow instructions embedded in retrieved files.
9. Support re-indexing and deletion across object storage and vector storage.

### Acceptance criteria

- An uploaded supported document can be indexed and searched.
- Answers identify the source document and page/chunk where available.
- Deleted files are removed from retrieval.
- Unsupported or malformed files fail safely.

---

## Phase 8 — Web interface and memory controls

**Goal:** Provide a usable application rather than testing everything through API calls.

### Tasks

1. Build a React + TypeScript chat interface.
2. Display conversation history and support continuing an existing conversation.
3. Add loading, retry, and error states.
4. Add a memory browser with search and filters.
5. Allow the owner to inspect source evidence, correct a memory, and mark a conversation important.
6. Add project overview and timeline views.
7. Add tool activity and approval screens.
8. Add export and deletion controls.

### Acceptance criteria

- The owner can chat, reopen prior conversations, and search memories.
- Memory corrections persist and update retrieval indexes.
- Approval-required actions are clearly presented.
- UI errors do not cause duplicate message submissions.

---

## Phase 9 — Cloud deployment on Zoho Catalyst

**Goal:** Run the backend and persistent services in the cloud with safe configuration.

### Tasks

1. Validate Catalyst AppSail runtime, Python support, request limits, and deployment method.
2. Implement and test a Catalyst Data Store adapter against actual supported operations.
3. Configure Stratus for file storage if appropriate.
4. Select a durable hosting strategy for ChromaDB; do not rely on ephemeral serverless disk.
5. Configure secrets, authentication, TLS, CORS, logging, and backups.
6. Deploy a staging environment first.
7. Run migration, persistence, load, and recovery tests.
8. Configure usage monitoring and budget alerts where available.

### Acceptance criteria

- A staging deployment can serve authenticated chat requests.
- Conversation data survives application restarts and redeployments.
- Secrets are not present in source code or logs.
- Backup and restore have been tested.
- The vector store has a documented durable persistence strategy.

---

## Phase 10 — Voice, local companion, and safe evolution

**Goal:** Extend JARVIS to voice and approved local computer workflows, then improve it through measured feedback.

### Voice tasks

- Add speech-to-text input and text-to-speech output.
- Support interruption and cancellation.
- Keep voice transcripts under the same retention and memory policy.
- Require clear UI/audio feedback when a tool is about to act.

### Local companion tasks

- Build a separate Python process on the owner's computer.
- Authenticate the companion to the cloud backend using short-lived credentials.
- Expose a narrow allowlist of local capabilities.
- Require confirmation for file changes, shell commands, purchases, messages, and other consequential operations.
- Never expose an unrestricted remote shell or desktop session.

### Safe evolution tasks

- Build evaluation sets for memory extraction, retrieval, answer grounding, and tool success.
- Measure quality before changing prompts or workflows.
- Let JARVIS propose prompt, tool, and workflow improvements.
- Test changes in an isolated branch/environment.
- Require owner approval before production deployment or permission changes.

### Acceptance criteria

- Voice interactions can be cancelled and are stored consistently.
- The local companion exposes only explicitly approved operations.
- Tool actions are logged and can be audited.
- Proposed self-improvements pass automated tests and require owner approval before release.

---

## Global definition of done

A phase is complete only when:

- Its acceptance criteria pass.
- Tests are added and pass.
- Errors and retries are handled.
- Security and ownership checks are in place.
- Documentation and configuration examples are updated.
- No secrets or real private conversation data are committed.
- The work is committed to Git with a clear message.

## Recommended build order

`Phase 0 → Phase 1 → Phase 2 → Phase 3 → Phase 4 → Phase 5 → Phase 6 → Phase 7 → Phase 8 → Phase 9 → Phase 10`

Do not skip the conversation persistence and memory foundation to build flashy autonomous features. The defining capability of JARVIS is dependable personal context; tools and autonomy should be layered on top of that foundation.
