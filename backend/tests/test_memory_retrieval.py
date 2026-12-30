from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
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


def make_session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    return sessionmaker(bind=engine, expire_on_commit=False)()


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
    db = make_session()
    try:
        index = FakeVectorIndex()
        service = MemoryRetrievalService(db, index)
        assert service.build_context("Hello") is None
        assert index.synced is None
    finally:
        db.close()


def test_empty_query_does_not_initialize_or_search_index():
    db = make_session()
    try:
        service = MemoryRetrievalService(db)
        assert service.search("   ") == []
        assert service.vector_index is None
    finally:
        db.close()


def test_retrieval_ignores_stale_vector_ids_not_present_in_sqlite():
    db = make_session()
    try:
        active = add_memory(db, "active_fact", "profile", "A current fact.")
        stale = "deleted-memory-id"
        index = FakeVectorIndex([(stale, 0.99), (active.id, 0.7)])
        results = MemoryRetrievalService(db, index).search("current fact", limit=5)

        assert [item.memory.id for item in results] == [active.id]
    finally:
        db.close()


def test_chroma_sync_removes_stale_ids_and_upserts_new_or_changed_text():
    from types import SimpleNamespace
    from app.services.memory_retrieval import ChromaMemoryVectorIndex

    class FakeCollection:
        def get(self, include):
            assert include == ["documents"]
            return {
                "ids": ["stale-id", "unchanged-id", "changed-id"],
                "documents": ["old stale", "same text", "old text"],
            }

    class FakeStore:
        def __init__(self):
            self._collection = FakeCollection()
            self.deleted = []
            self.added = None

        def delete(self, ids):
            self.deleted.extend(ids)

        def add_texts(self, **kwargs):
            self.added = kwargs

    adapter = object.__new__(ChromaMemoryVectorIndex)
    adapter.store = FakeStore()
    memories = [
        SimpleNamespace(
            id="unchanged-id", content="same text", key="same",
            category="profile", importance=3, confidence=0.9,
        ),
        SimpleNamespace(
            id="changed-id", content="new text", key="changed",
            category="project", importance=5, confidence=0.95,
        ),
        SimpleNamespace(
            id="new-id", content="brand new", key="new",
            category="goal", importance=4, confidence=0.8,
        ),
    ]

    adapter.sync(memories)

    assert adapter.store.deleted == ["stale-id"]
    assert adapter.store.added["ids"] == ["changed-id", "new-id"]
    assert adapter.store.added["texts"] == ["new text", "brand new"]



def test_retrieval_filters_memories_below_configured_relevance_threshold():
    db = make_session()
    try:
        relevant = add_memory(db, "jarvis_project", "project", "Building JARVIS with FastAPI.", importance=5)
        irrelevant = add_memory(db, "user_name", "profile", "The user's name is Saran.", importance=5)
        index = FakeVectorIndex([(relevant.id, 0.80), (irrelevant.id, 0.30)])
        service = MemoryRetrievalService(db, vector_index=index, min_relevance_score=0.60)

        results = service.search("What is the JARVIS architecture?", limit=5)

        assert [item.memory.id for item in results] == [relevant.id]
    finally:
        db.close()
