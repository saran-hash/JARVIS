import logging
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.output_parsers import PydanticOutputParser
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import GEMINI_API_KEY, GEMINI_MODEL
from ..database import SessionLocal
from ..repositories import ConversationRepository, MemoryRepository

logger = logging.getLogger(__name__)

MemoryCategory = Literal["profile", "preference", "goal", "project", "experience", "other"]


class ExtractedMemory(BaseModel):
    key: str = Field(description="Stable snake_case identifier; reuse an existing key for the same fact")
    category: MemoryCategory
    content: str = Field(description="A concise, self-contained statement of one durable fact")
    importance: int = Field(ge=1, le=5)
    confidence: float = Field(ge=0.0, le=1.0)
    source_message_ids: list[str] = Field(
        default_factory=list,
        description="Only IDs of USER messages that directly support this exact fact",
    )


class MemoryExtraction(BaseModel):
    memories: list[ExtractedMemory] = Field(default_factory=list)


class MemoryExtractor:
    """Extract durable facts and attach precise user-message provenance."""

    def extract(self, transcript: str, existing_memories: list[dict]) -> list[ExtractedMemory]:
        if not GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        parser = PydanticOutputParser(pydantic_object=MemoryExtraction)
        model = ChatGoogleGenerativeAI(model=GEMINI_MODEL, api_key=GEMINI_API_KEY)
        prompt = [
            SystemMessage(
                content=(
                    "You are the memory extraction component of JARVIS. Extract only durable "
                    "information explicitly supported by USER messages: stable profile facts, "
                    "preferences, long-term goals, projects, and work/learning experience. "
                    "ASSISTANT messages are context only and must never be cited as evidence. "
                    "For each fact, return only the IDs of the USER messages that directly support "
                    "that exact fact. Do not attach every message ID to every memory. "
                    "Do not infer facts. Ignore greetings, one-off questions, temporary states, "
                    "hypotheticals, and information likely to become stale quickly. Never store "
                    "passwords, API keys, authentication tokens, financial account identifiers, "
                    "precise home addresses, or sensitive personal information such as health/medical "
                    "details, religion, political views, or sexual information. Use a short stable "
                    "snake_case key. Compare with existing memories: if a fact is semantically the "
                    "same as an existing fact, reuse its category and key and update its content "
                    "instead of creating another memory. Keep distinct facts separate. "
                    "importance: 5 means essential long-term context; 1 means useful but low priority. "
                    "Return an empty memories list when nothing durable should be remembered. "
                    "Output only data matching the requested schema.\n\n"
                    + parser.get_format_instructions()
                )
            ),
            HumanMessage(
                content=(
                    "EXISTING MEMORIES (deduplicate semantically; reuse matching category/key):\n"
                    f"{existing_memories}\n\n"
                    "TRANSCRIPT. Each message has an ID and role. Cite only supporting USER IDs:\n"
                    f"{transcript}"
                )
            ),
        ]
        response = model.invoke(prompt)
        raw = response.content if isinstance(response.content, str) else "".join(
            str(part.get("text", "")) for part in response.content if isinstance(part, dict)
        )
        extraction = parser.parse(raw)
        return extraction.memories


class MemoryProcessor:
    def __init__(self, db: Session, extractor: MemoryExtractor | None = None):
        self.db = db
        self.extractor = extractor or MemoryExtractor()

    def process(self, conversation_id: str) -> int:
        conversation = ConversationRepository(self.db).get(conversation_id)
        if conversation is None:
            return 0

        messages = [
            message for message in conversation.messages
            if message.role in {"user", "assistant"}
        ][-30:]
        user_messages = [message for message in messages if message.role == "user"]
        if not user_messages:
            return 0

        transcript = "\n".join(
            f"ID={message.id} ROLE={message.role.upper()} CONTENT={message.content}"
            for message in messages
        )
        allowed_user_ids = {message.id for message in user_messages}
        memory_repository = MemoryRepository(self.db)
        existing = [
            {"key": item.key, "category": item.category, "content": item.content}
            for item in memory_repository.list_active(limit=200)
        ]
        extracted = self.extractor.extract(transcript, existing)

        saved = 0
        for item in extracted:
            # Never trust model-provided IDs blindly; keep only actual user messages.
            source_ids = [
                message_id for message_id in item.source_message_ids
                if message_id in allowed_user_ids
            ]
            # Backward-compatible deterministic attribution when there is exactly one user
            # message in this processing batch. For multi-message batches, do not guess.
            if not source_ids and len(user_messages) == 1:
                source_ids = [user_messages[0].id]

            memory_repository.upsert(
                key=item.key,
                category=item.category,
                content=item.content,
                importance=item.importance,
                confidence=item.confidence,
                source_conversation_id=conversation.id,
                source_message_ids=source_ids,
            )
            saved += 1
        return saved


def process_conversation_memory(conversation_id: str) -> None:
    """FastAPI background-task entry point; failures must never fail the chat response."""
    db = SessionLocal()
    try:
        count = MemoryProcessor(db).process(conversation_id)
        logger.info("Processed conversation memory: conversation_id=%s memories=%s", conversation_id, count)
    except Exception:
        logger.exception("Background memory extraction failed for conversation_id=%s", conversation_id)
    finally:
        db.close()
