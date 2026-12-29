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
    MemoryUpdate,
    MessageCreate,
    MessageRead,
)
from .services.chat import ChatConfigurationError, ChatProviderError, ChatService
from .services.memory_processor import process_conversation_memory

logger = logging.getLogger(__name__)

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="JARVIS API",
    description="Personal AI assistant backend with persistent conversations, Gemini chat, and automatic memory.",
    version="0.3.0",
)


def get_chat_service() -> ChatService:
    return ChatService()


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
):
    repository = ConversationRepository(db)

    if payload.conversation_id:
        conversation = repository.get(payload.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        title = payload.message.strip().replace("\n", " ")[:60] or "New conversation"
        conversation = repository.create(title)

    history = [
        (message.role, message.content)
        for message in conversation.messages
        if message.role in {"user", "assistant"}
    ][-19:]

    user_message = repository.add_message(conversation, "user", payload.message)
    history.append(("user", payload.message))

    try:
        reply = chat_service.generate_reply(history)
    except ChatConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ChatProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    assistant_message = repository.add_message(conversation, "assistant", reply)

    # Memory extraction runs after the response is sent and cannot fail the chat request.
    background_tasks.add_task(process_conversation_memory, conversation.id)

    return ChatResponse(
        conversation_id=conversation.id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        reply=reply,
    )
