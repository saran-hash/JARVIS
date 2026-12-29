import logging

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from .repositories import ConversationRepository, MemoryRepository
from .schemas import (
    ChatRequest,
    ChatResponse,
    ConversationCreate,
    ConversationDetail,
    ConversationRead,
    HealthRead,
    MemoryRead,
    MemorySearchResult,
    MemoryUpdate,
    MessageCreate,
    MessageRead,
)
from .services.chat import ChatConfigurationError, ChatProviderError, ChatService
from .services.memory_processor import process_conversation_memory
from .services.memory_retrieval import MemoryRetrievalService

logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="JARVIS API",
    description="Personal AI assistant backend with persistent conversations, Gemini chat, and semantic memory retrieval.",
    version="0.4.0",
)


def get_chat_service() -> ChatService:
    return ChatService()


def get_memory_retrieval_service(
    db: Session = Depends(get_db),
) -> MemoryRetrievalService:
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
def list_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
):
    return ConversationRepository(db).list(limit, offset)


@app.get("/api/v1/conversations/{conversation_id}", response_model=ConversationDetail, tags=["conversations"])
def get_conversation(conversation_id: str, db: Session = Depends(get_db)):
    conversation = ConversationRepository(db).get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation


@app.post(
    "/api/v1/conversations/{conversation_id}/messages",
    response_model=MessageRead,
    status_code=201,
    tags=["messages"],
)
def add_message(conversation_id: str, payload: MessageCreate, db: Session = Depends(get_db)):
    repository = ConversationRepository(db)
    conversation = repository.get(conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return repository.add_message(conversation, payload.role, payload.content, payload.metadata)


@app.get("/api/v1/memories", response_model=list[MemoryRead], tags=["memory"])
def list_memories(
    category: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return MemoryRepository(db).list_active(limit=limit, category=category)


@app.get(
    "/api/v1/memories/search",
    response_model=list[MemorySearchResult],
    tags=["memory"],
)
def search_memories(
    q: str = Query(min_length=1, max_length=2_000),
    limit: int = Query(default=5, ge=1, le=20),
    retrieval: MemoryRetrievalService = Depends(get_memory_retrieval_service),
):
    try:
        results = retrieval.search(q, limit=limit)
    except Exception as exc:
        logger.exception("Semantic memory search failed")
        raise HTTPException(
            status_code=503,
            detail="Semantic memory search is unavailable. Check the embedding and Chroma configuration.",
        ) from exc

    return [
        MemorySearchResult(
            memory_id=item.memory.id,
            key=item.memory.key,
            category=item.memory.category,
            content=item.memory.content,
            importance=item.memory.importance,
            confidence=item.memory.confidence,
            relevance_score=item.relevance_score,
        )
        for item in results
    ]


@app.patch("/api/v1/memories/{memory_id}", response_model=MemoryRead, tags=["memory"])
def update_memory(memory_id: str, payload: MemoryUpdate, db: Session = Depends(get_db)):
    repository = MemoryRepository(db)
    memory = repository.get(memory_id)
    if memory is None or memory.status != "active":
        raise HTTPException(status_code=404, detail="Memory not found")
    return repository.correct(memory, content=payload.content, importance=payload.importance)


@app.delete("/api/v1/memories/{memory_id}", status_code=204, tags=["memory"])
def delete_memory(memory_id: str, db: Session = Depends(get_db)):
    repository = MemoryRepository(db)
    memory = repository.get(memory_id)
    if memory is None:
        raise HTTPException(status_code=404, detail="Memory not found")
    repository.delete(memory)
    return Response(status_code=204)


@app.post("/api/v1/chat", response_model=ChatResponse, tags=["chat"])
def chat(
    payload: ChatRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    chat_service: ChatService = Depends(get_chat_service),
    memory_retrieval: MemoryRetrievalService = Depends(get_memory_retrieval_service),
):
    repository = ConversationRepository(db)

    if payload.conversation_id:
        conversation = repository.get(payload.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        title = payload.message.strip().replace("\\n", " ")[:60] or "New conversation"
        conversation = repository.create(title)

    history = [
        (message.role, message.content)
        for message in conversation.messages
        if message.role in {"user", "assistant"}
    ][-19:]

    user_message = repository.add_message(conversation, "user", payload.message)
    history.append(("user", payload.message))

    memory_context = None
    try:
        memory_context = memory_retrieval.build_context(payload.message, limit=5)
    except Exception:
        # Memory is an enhancement, not a hard dependency for answering a chat.
        logger.exception("Could not retrieve semantic memories; continuing without memory context")

    try:
        reply = chat_service.generate_reply(history, memory_context=memory_context)
    except ChatConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ChatProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    assistant_message = repository.add_message(conversation, "assistant", reply)

    # Extract newly stated durable facts after returning the response.
    background_tasks.add_task(process_conversation_memory, conversation.id)

    return ChatResponse(
        conversation_id=conversation.id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        reply=reply,
    )
