from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import text
from sqlalchemy.orm import Session

from .database import Base, engine, get_db
from .repositories import ConversationRepository
from .schemas import ConversationCreate, ConversationDetail, ConversationRead, HealthRead, MessageCreate, MessageRead

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="JARVIS API",
    description="Personal AI assistant backend — conversation persistence milestone.",
    version="0.1.0",
)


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
