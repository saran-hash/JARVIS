import logging
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from .repositories import ConversationRepository, MemoryRepository, ToolExecutionRepository
from .schemas import (
    ChatRequest, ChatResponse, ConversationCreate, ConversationDetail, ConversationRead,
    HealthRead, MemoryRead, MemorySearchResult, MemoryUpdate, MessageCreate, MessageRead,
    RetrievedMemoryRead, ToolExecutionRead,
)
from .services.chat import ChatConfigurationError, ChatProviderError, ChatService
from .services.memory_processor import process_conversation_memory
from .services.memory_retrieval import MemoryRetrievalService
from .services.tools import build_jarvis_tools
from .services.workflow import ChatWorkflow

logger = logging.getLogger(__name__)
Base.metadata.create_all(bind=engine)
app = FastAPI(
    title="JARVIS API",
    description="Personal assistant with transparent memory retrieval and LangGraph workflows.",
    version="0.6.0",
)


def get_chat_service() -> ChatService:
    return ChatService()


def get_memory_retrieval_service(db: Session = Depends(get_db)) -> MemoryRetrievalService:
    return MemoryRetrievalService(db)


@app.get("/", tags=["system"])
def root():
    return {"name": "JARVIS API", "status": "running", "docs": "/docs", "health": "/health"}


@app.get("/health", response_model=HealthRead, tags=["system"])
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@app.post("/api/v1/conversations", response_model=ConversationRead, status_code=201, tags=["conversations"])
def create_conversation(payload: ConversationCreate, db: Session = Depends(get_db)):
    return ConversationRepository(db).create(payload.title)


@app.get("/api/v1/conversations", response_model=list[ConversationRead], tags=["conversations"])
def list_conversations(limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0), db: Session = Depends(get_db)):
    return ConversationRepository(db).list(limit, offset)


@app.get("/api/v1/conversations/{conversation_id}", response_model=ConversationDetail, tags=["conversations"])
def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    item = ConversationRepository(db).get(conversation_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return item


@app.post("/api/v1/conversations/{conversation_id}/messages", response_model=MessageRead, status_code=201, tags=["messages"])
def add_message(conversation_id: str, payload: MessageCreate, db: Session = Depends(get_db)):
    repo = ConversationRepository(db)
    item = repo.get(conversation_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return repo.add_message(item, payload.role, payload.content, payload.metadata)


@app.get("/api/v1/memories", response_model=list[MemoryRead], tags=["memory"])
def list_memories(category: str | None = Query(default=None), limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    return MemoryRepository(db).list_active(limit=limit, category=category)


@app.get("/api/v1/memories/search", response_model=list[MemorySearchResult], tags=["memory"])
def search_memories(q: str = Query(min_length=1, max_length=2_000), limit: int = Query(default=5, ge=1, le=20), retrieval: MemoryRetrievalService = Depends(get_memory_retrieval_service)):
    try:
        results = retrieval.search(q, limit=limit)
    except Exception as exc:
        logger.exception("Semantic memory search failed")
        raise HTTPException(status_code=503, detail="Semantic memory search is unavailable. Check embedding and Chroma configuration.") from exc
    return [
        MemorySearchResult(
            memory_id=x.memory.id, key=x.memory.key, category=x.memory.category,
            content=x.memory.content, importance=x.memory.importance,
            confidence=x.memory.confidence, relevance_score=x.relevance_score,
        ) for x in results
    ]


@app.patch("/api/v1/memories/{memory_id}", response_model=MemoryRead, tags=["memory"])
def update_memory(memory_id: str, payload: MemoryUpdate, db: Session = Depends(get_db)):
    repo = MemoryRepository(db)
    item = repo.get(memory_id)
    if item is None or item.status != "active":
        raise HTTPException(status_code=404, detail="Memory not found")
    return repo.correct(item, content=payload.content, importance=payload.importance)


@app.delete("/api/v1/memories/{memory_id}", status_code=204, tags=["memory"])
def delete_memory(memory_id: str, db: Session = Depends(get_db)):
    repo = MemoryRepository(db)
    item = repo.get(memory_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    repo.delete(item)
    return Response(status_code=204)


@app.get("/api/v1/tools/executions", response_model=list[ToolExecutionRead], tags=["tools"])
def list_tool_executions(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    return ToolExecutionRepository(db).list_recent(limit)


@app.post("/api/v1/chat", response_model=ChatResponse, tags=["chat"])
def chat(
    payload: ChatRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    chat_service: ChatService = Depends(get_chat_service),
    memory_retrieval: MemoryRetrievalService = Depends(get_memory_retrieval_service),
):
    repo = ConversationRepository(db)
    if payload.conversation_id:
        conversation = repo.get(payload.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conversation = repo.create(payload.message.strip().replace("\n", " ")[:60] or "New conversation")

    history = [(m.role, m.content) for m in conversation.messages if m.role in {"user", "assistant"}][-19:]
    user_message = repo.add_message(conversation, "user", payload.message)
    history.append(("user", payload.message))
    tool_memory_hits = []

    def record_memory_retrieval(results):
        tool_memory_hits.extend(results)

    tools = build_jarvis_tools(db, memory_retrieval, on_memory_retrieval=record_memory_retrieval)

    def record_tool(name: str, status: str, duration_ms: float, error: str | None):
        ToolExecutionRepository(db).record(
            conversation_id=conversation.id, tool_name=name, status=status,
            duration_ms=duration_ms, error_message=error,
        )

    workflow = ChatWorkflow(memory_retrieval, chat_service)
    try:
        state = workflow.run(
            conversation_id=conversation.id, query=payload.message,
            history=history, tools=tools, on_tool_execution=record_tool,
        )
    except ChatConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ChatProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    retrieved = list(state.get("retrieved_memories", []))
    # Include additional memories explicitly searched by the model through its memory tool.
    known_ids = {item["memory_id"] for item in retrieved}
    for hit in tool_memory_hits:
        if hit.memory.id not in known_ids:
            memory = hit.memory
            retrieved.append({
                "memory_id": memory.id, "key": memory.key, "category": memory.category,
                "content": memory.content, "importance": memory.importance,
                "confidence": memory.confidence, "relevance_score": hit.relevance_score,
                "source_conversation_id": memory.source_conversation_id,
                "source_message_ids": memory.source_message_ids or [],
            })
            known_ids.add(memory.id)
    retrieval_error = state.get("retrieval_error")
    visible_memories = []
    for item in retrieved:
        source_title, source_messages = repo.get_source_details(
            item.get("source_conversation_id"), item.get("source_message_ids", [])
        )
        # Expose only original user statements as evidence; assistant acknowledgements
        # are not provenance, even for memories created before Phase 6.1.
        source_messages = [message for message in source_messages if message.role == "user"]
        item["source_message_ids"] = [message.id for message in source_messages]
        visible_memories.append(RetrievedMemoryRead(
            **item,
            source_conversation_title=source_title,
            source_messages=[{
                "message_id": message.id,
                "role": message.role,
                "content": message.content[:1000],
                "created_at": message.created_at.isoformat(),
            } for message in source_messages],
        ))

    assistant_message = repo.add_message(
        conversation, "assistant", state["reply"],
        metadata={
            "retrieved_memories": [
                {
                    "memory_id": item.memory_id,
                    "relevance_score": item.relevance_score,
                    "source_conversation_id": item.source_conversation_id,
                    "source_message_ids": item.source_message_ids,
                } for item in visible_memories
            ],
            "memory_retrieval_error": retrieval_error,
        },
    )
    background_tasks.add_task(process_conversation_memory, conversation.id)
    return ChatResponse(
        conversation_id=conversation.id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        reply=state["reply"],
        retrieved_memories=visible_memories,
        memory_retrieval_error=retrieval_error,
    )
