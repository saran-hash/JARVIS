from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload
from .models import Conversation, Memory, MemoryRevision, Message, ToolExecution, utc_now


class ConversationRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, title: str | None = None) -> Conversation:
        conversation = Conversation(title=title)
        self.db.add(conversation)
        self.db.commit()
        self.db.refresh(conversation)
        return conversation

    def list(self, limit: int = 50, offset: int = 0) -> list[Conversation]:
        statement = select(Conversation).order_by(Conversation.updated_at.desc()).limit(limit).offset(offset)
        return list(self.db.scalars(statement).all())

    def get(self, conversation_id: str) -> Conversation | None:
        return self.db.scalar(
            select(Conversation).where(Conversation.id == conversation_id)
            .options(selectinload(Conversation.messages))
        )

    def get_source_details(self, conversation_id: str | None, message_ids: list[str]) -> tuple[str | None, list[Message]]:
        title = None
        if conversation_id:
            conversation = self.db.get(Conversation, conversation_id)
            title = conversation.title if conversation else None
        messages = []
        if message_ids:
            statement = select(Message).where(Message.id.in_(message_ids)).order_by(Message.created_at.asc())
            messages = list(self.db.scalars(statement).all())
        return title, messages

    def search_messages(self, query: str, limit: int = 5) -> list[Message]:
        statement = select(Message).where(
            Message.role.in_({"user", "assistant"}),
            Message.content.ilike(f"%{query}%"),
        ).order_by(Message.created_at.desc()).limit(limit)
        return list(self.db.scalars(statement).all())

    def add_message(self, conversation: Conversation, role: str, content: str, metadata: dict | None = None) -> Message:
        next_sequence = self.db.scalar(
            select(func.coalesce(func.max(Message.sequence_number), 0) + 1)
            .where(Message.conversation_id == conversation.id)
        )
        message = Message(
            conversation_id=conversation.id, role=role, content=content,
            sequence_number=next_sequence or 1, metadata_json=metadata,
        )
        conversation.updated_at = utc_now()
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message


class MemoryRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_active(self, limit: int = 100, category: str | None = None) -> list[Memory]:
        statement = select(Memory).where(Memory.status == "active")
        if category:
            statement = statement.where(Memory.category == category)
        statement = statement.order_by(Memory.importance.desc(), Memory.updated_at.desc()).limit(limit)
        return list(self.db.scalars(statement).all())

    def get(self, memory_id: str) -> Memory | None:
        return self.db.scalar(
            select(Memory).where(Memory.id == memory_id).options(selectinload(Memory.revisions))
        )

    def upsert(self, *, key: str, category: str, content: str, importance: int, confidence: float,
               source_conversation_id: str | None, source_message_ids: list[str]) -> Memory:
        normalized_key = key.strip().lower()
        memory = self.db.scalar(
            select(Memory).where(Memory.category == category, Memory.key == normalized_key)
        )
        if memory is None:
            memory = Memory(
                key=normalized_key, category=category, content=content.strip(),
                importance=importance, confidence=confidence,
                source_conversation_id=source_conversation_id,
                source_message_ids=list(dict.fromkeys(source_message_ids)),
            )
            self.db.add(memory)
        else:
            if memory.content != content.strip():
                self.db.add(MemoryRevision(
                    memory_id=memory.id, previous_content=memory.content, new_content=content.strip(),
                    change_reason="automatic_update", source_conversation_id=source_conversation_id,
                ))
                memory.content = content.strip()
            memory.importance = max(memory.importance, importance)
            memory.confidence = confidence
            memory.source_conversation_id = source_conversation_id
            # Keep provenance restricted to real user messages. This also cleans legacy
            # records that previously included assistant acknowledgements as evidence.
            candidate_ids = list(dict.fromkeys((memory.source_message_ids or []) + source_message_ids))
            if candidate_ids:
                valid_ids = set(self.db.scalars(
                    select(Message.id).where(
                        Message.id.in_(candidate_ids), Message.role == "user"
                    )
                ).all())
                memory.source_message_ids = [
                    message_id for message_id in candidate_ids if message_id in valid_ids
                ][-100:]
            else:
                memory.source_message_ids = []
            memory.status = "active"
            memory.updated_at = utc_now()
        self.db.commit()
        self.db.refresh(memory)
        return memory

    def correct(self, memory: Memory, *, content: str, importance: int | None = None) -> Memory:
        cleaned = content.strip()
        if memory.content != cleaned:
            self.db.add(MemoryRevision(
                memory_id=memory.id, previous_content=memory.content, new_content=cleaned,
                change_reason="owner_correction", source_conversation_id=None,
            ))
            memory.content = cleaned
        if importance is not None:
            memory.importance = importance
        memory.updated_at = utc_now()
        self.db.commit()
        self.db.refresh(memory)
        return memory

    def delete(self, memory: Memory) -> None:
        self.db.delete(memory)
        self.db.commit()


class ToolExecutionRepository:
    def __init__(self, db: Session):
        self.db = db

    def record(self, *, conversation_id: str | None, tool_name: str, status: str,
               duration_ms: float, error_message: str | None = None) -> ToolExecution:
        item = ToolExecution(
            conversation_id=conversation_id, tool_name=tool_name, status=status,
            duration_ms=duration_ms, error_message=error_message[:500] if error_message else None,
        )
        self.db.add(item)
        self.db.commit()
        return item

    def list_recent(self, limit: int = 50) -> list[ToolExecution]:
        return list(self.db.scalars(
            select(ToolExecution).order_by(ToolExecution.created_at.desc()).limit(limit)
        ).all())
