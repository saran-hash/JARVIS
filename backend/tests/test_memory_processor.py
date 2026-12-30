from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Conversation
from app.repositories import ConversationRepository, MemoryRepository
from app.services.memory_processor import ExtractedMemory, MemoryProcessor


class FakeMemoryExtractor:
    def __init__(self, memories):
        self.memories = memories
        self.calls = 0

    def extract(self, transcript, existing_memories):
        self.calls += 1
        assert "ROLE=USER" in transcript
        return self.memories


def make_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


def test_processor_saves_extracted_memory_with_source():
    db = make_session()
    try:
        repository = ConversationRepository(db)
        conversation = repository.create("JARVIS project")
        user_message = repository.add_message(
            conversation, "user", "I am building JARVIS with FastAPI and Gemini."
        )
        repository.add_message(conversation, "assistant", "That sounds useful.")
        extractor = FakeMemoryExtractor([
            ExtractedMemory(
                key="current_project",
                category="project",
                content="The user is building JARVIS with FastAPI and Gemini.",
                importance=5,
                confidence=0.98,
            )
        ])

        count = MemoryProcessor(db, extractor).process(conversation.id)
        memories = MemoryRepository(db).list_active()

        assert count == 1
        assert len(memories) == 1
        assert memories[0].key == "current_project"
        assert memories[0].source_conversation_id == conversation.id
        assert user_message.id in memories[0].source_message_ids
    finally:
        db.close()


def test_upsert_updates_existing_memory_and_records_revision():
    db = make_session()
    try:
        conversation_repo = ConversationRepository(db)
        conversation = conversation_repo.create("Preferences")
        message_one = conversation_repo.add_message(conversation, "user", "I prefer detailed explanations.")
        message_two = conversation_repo.add_message(conversation, "user", "I now prefer concise, practical explanations.")
        repository = MemoryRepository(db)
        first = repository.upsert(
            key="response_style",
            category="preference",
            content="Prefers detailed explanations.",
            importance=3,
            confidence=0.8,
            source_conversation_id=conversation.id,
            source_message_ids=[message_one.id],
        )
        updated = repository.upsert(
            key="response_style",
            category="preference",
            content="Prefers concise, practical explanations.",
            importance=4,
            confidence=0.95,
            source_conversation_id=conversation.id,
            source_message_ids=[message_two.id],
        )

        assert first.id == updated.id
        assert updated.content == "Prefers concise, practical explanations."
        assert updated.source_message_ids == [message_one.id, message_two.id]
        assert len(updated.revisions) == 1
        assert updated.revisions[0].previous_content == "Prefers detailed explanations."
    finally:
        db.close()


def test_owner_correction_records_revision_and_delete_removes_memory():
    db = make_session()
    try:
        conversation = ConversationRepository(db).create("Owner correction")
        repository = MemoryRepository(db)
        memory = repository.upsert(
            key="learning_style",
            category="preference",
            content="Prefers long explanations.",
            importance=3,
            confidence=0.9,
            source_conversation_id=conversation.id,
            source_message_ids=["message-1"],
        )

        corrected = repository.correct(
            memory, content="Prefers practical step-by-step explanations.", importance=5
        )
        assert corrected.content == "Prefers practical step-by-step explanations."
        assert corrected.importance == 5
        assert corrected.revisions[-1].change_reason == "owner_correction"

        repository.delete(corrected)
        assert repository.get(memory.id) is None
    finally:
        db.close()


def test_processor_keeps_only_model_cited_user_message_as_source():
    db = make_session()
    try:
        repository = ConversationRepository(db)
        conversation = repository.create("Multiple facts")
        first_user = repository.add_message(conversation, "user", "I am building JARVIS with FastAPI.")
        assistant = repository.add_message(conversation, "assistant", "I can help with that.")
        second_user = repository.add_message(conversation, "user", "I also enjoy gardening.")
        extractor = FakeMemoryExtractor([
            ExtractedMemory(
                key="jarvis_stack",
                category="project",
                content="The user is building JARVIS with FastAPI.",
                importance=5,
                confidence=0.98,
                source_message_ids=[first_user.id, assistant.id, "not-a-real-message-id"],
            )
        ])

        MemoryProcessor(db, extractor).process(conversation.id)
        memory = MemoryRepository(db).list_active()[0]

        assert memory.source_message_ids == [first_user.id]
        assert second_user.id not in memory.source_message_ids
        assert assistant.id not in memory.source_message_ids
    finally:
        db.close()
