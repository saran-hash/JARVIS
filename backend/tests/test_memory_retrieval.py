from app.models import Memory
from app.repositories import ConversationRepository, MemoryRepository
from app.services.memory_retrieval import MemoryRetrievalService


class FakeVectorIndex:
    def __init__(self, hits=None):
        self.hits = hits or []
        self.synced = None
        self.search_query = None

    def sync(self, memories):
        self.synced = list(memories)

    def search(self, query, limit):
        self.search_query = query
        return self.hits[:limit]


def add_memory(db, key, category, content, importance=3, confidence=0.9):
    conversation = ConversationRepository(db).create("Memory test")
    return MemoryRepository(db).upsert(
        key=key,
        category=category,
        content=content,
        importance=importance,
        confidence=confidence,
        source_conversation_id=conversation.id,
        source_message_ids=[],
    )


def test_retrieval_syncs_sqlite_memories_and_returns_semantic_hits():
    from test_memory_processor import make_session

    db = make_session()
    try:
        project = add_memory(
            db, "jarvis_stack", "project",
            "JARVIS uses Python, FastAPI, Gemini and SQLite.", importance=5,
        )
        preference = add_memory(
            db, "response_style", "preference",
            "The owner prefers concise, practical explanations.", importance=4,
        )
        index = FakeVectorIndex([(project.id, 0.92), (preference.id, 0.71)])
        service = MemoryRetrievalService(db, vector_index=index)

        results = service.search("What stack does my assistant use?", limit=2)

        assert index.synced is not None
        assert {item.id for item in index.synced} == {project.id, preference.id}
        assert index.search_query == "What stack does my assistant use?"
        assert results[0].memory.id == project.id
        assert results[0].relevance_score > results[1].relevance_score
    finally:
        db.close()


def test_retrieval_builds_prompt_context_from_relevant_memories():
    from test_memory_processor import make_session

    db = make_session()
    try:
        memory = add_memory(
            db, "jarvis_goal", "goal",
            "The owner wants JARVIS to become a personal AI assistant.", importance=5,
        )
        index = FakeVectorIndex([(memory.id, 0.88)])
        context = MemoryRetrievalService(db, index).build_context("What is my goal?")

        assert context is not None
        assert "personal AI assistant" in context
        assert "importance 5/5" in context
    finally:
        db.close()


def test_retrieval_returns_no_context_when_no_active_memories():
    from test_memory_processor import make_session

    db = make_session()
    try:
        index = FakeVectorIndex()
        service = MemoryRetrievalService(db, index)
        assert service.build_context("Hello") is None
        assert index.synced == []
    finally:
        db.close()


def test_empty_query_does_not_initialize_or_search_index():
    from test_memory_processor import make_session

    db = make_session()
    try:
        service = MemoryRetrievalService(db)
        assert service.search("   ") == []
        assert service.vector_index is None
    finally:
        db.close()
