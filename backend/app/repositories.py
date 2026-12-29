from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .models import Conversation, Message, utc_now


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
        statement = select(Conversation).where(Conversation.id == conversation_id).options(selectinload(Conversation.messages))
        return self.db.scalar(statement)

    def add_message(self, conversation: Conversation, role: str, content: str, metadata: dict | None = None) -> Message:
        next_sequence = self.db.scalar(
            select(func.coalesce(func.max(Message.sequence_number), 0) + 1)
            .where(Message.conversation_id == conversation.id)
        )
        message = Message(
            conversation_id=conversation.id,
            role=role,
            content=content,
            sequence_number=next_sequence or 1,
            metadata_json=metadata,
        )
        conversation.updated_at = utc_now()
        self.db.add(message)
        self.db.commit()
        self.db.refresh(message)
        return message
