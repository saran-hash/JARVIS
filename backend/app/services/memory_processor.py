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
    key: str = Field(description="Stable snake_case identifier, reused when updating the same fact")
    category: MemoryCategory
    content: str = Field(description="A concise, self-contained statement of the durable fact")
    importance: int = Field(ge=1, le=5)
    confidence: float = Field(ge=0.0, le=1.0)


class MemoryExtraction(BaseModel):
    memories: list[ExtractedMemory] = Field(default_factory=list)


class MemoryExtractor:
    """Extract durable, non-sensitive memories using Gemini and a validated schema."""

    def extract(self, transcript: str, existing_memories: list[dict]) -> list[ExtractedMemory]:
        if not GEMINI_API_KEY:
            raise RuntimeError("GEMINI_API_KEY is not configured")

        parser = PydanticOutputParser(pydantic_object=MemoryExtraction)
        model = ChatGoogleGenerativeAI(model=GEMINI_MODEL, api_key=GEMINI_API_KEY)
        prompt = [
            SystemMessage(
                content=(
                    "You are the memory extraction component of JARVIS. Extract only durable "
                    "information that is explicitly supported by the conversation: stable profile "
                    "facts, preferences, long-term goals, projects, and work/learning experience. "
                    "Do not infer facts. Ignore greetings, one-off questions, temporary states, "
                    "hypotheticals, and information that is likely to become stale quickly. "
                    "Never store passwords, API keys, authentication tokens, financial account "
                    "identifiers, precise home addresses, or sensitive personal information such "
                    "as health/medical details, religion, political views, or sexual information. "
                    "Use a short stable snake_case key. If a new statement updates an existing fact, "
                    "reuse that fact's key and return the corrected current value. Do not create "
                    "duplicate keys. importance: 5 means essential long-term context; 1 means "
                    "useful but low priority. Return an empty memories list when nothing durable "
                    "should be remembered. Output only data matching the requested schema.\n\n"
                    + parser.get_format_instructions()
                )
            ),
            HumanMessage(
                content=(
                    "EXISTING MEMORIES (for deduplication and updates):\n"
                    f"{existing_memories}\n\n"
                    "CONVERSATION TRANSCRIPT:\n"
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
        if not messages:
            return 0

        transcript = "\n".join(
            f"{message.role.upper()}: {message.content}" for message in messages
        )
        memory_repository = MemoryRepository(self.db)
        existing = [
            {"key": item.key, "category": item.category, "content": item.content}
            for item in memory_repository.list_active(limit=100)
        ]
        extracted = self.extractor.extract(transcript, existing)
        source_message_ids = [message.id for message in messages]

        saved = 0
        for item in extracted:
            memory_repository.upsert(
                key=item.key,
                category=item.category,
                content=item.content,
                importance=item.importance,
                confidence=item.confidence,
                source_conversation_id=conversation.id,
                source_message_ids=source_message_ids,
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
