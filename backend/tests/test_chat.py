from app.main import get_chat_service
from app.services.chat import ChatService


class FakeChatService(ChatService):
    def __init__(self):
        self.received_memory_context = None

    def generate_reply(self, history, memory_context=None, document_context=None, tools=None, on_tool_execution=None):
        assert history[-1] == ("user", "Hello JARVIS")
        self.received_memory_context = memory_context
        return "Hello! I am ready."


def test_chat_creates_conversation_and_persists_both_messages(client, monkeypatch):
    monkeypatch.setattr("app.main.process_conversation_memory", lambda conversation_id: None)
    app = client.app
    fake_service = FakeChatService()
    app.dependency_overrides[get_chat_service] = lambda: fake_service
    try:
        response = client.post("/api/v1/chat", json={"message": "Hello JARVIS"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["reply"] == "Hello! I am ready."
        assert payload["conversation_id"]
        assert fake_service.received_memory_context is None

        detail = client.get(f"/api/v1/conversations/{payload['conversation_id']}")
        assert detail.status_code == 200
        messages = detail.json()["messages"]
        assert [message["role"] for message in messages] == ["user", "assistant"]
        assert [message["content"] for message in messages] == ["Hello JARVIS", "Hello! I am ready."]
    finally:
        app.dependency_overrides.pop(get_chat_service, None)


def test_chat_continues_existing_conversation(client, monkeypatch):
    monkeypatch.setattr("app.main.process_conversation_memory", lambda conversation_id: None)
    app = client.app
    app.dependency_overrides[get_chat_service] = FakeChatService
    try:
        conversation = client.post("/api/v1/conversations", json={"title": "Existing"}).json()
        response = client.post(
            "/api/v1/chat",
            json={"conversation_id": conversation["id"], "message": "Hello JARVIS"},
        )
        assert response.status_code == 200
        assert response.json()["conversation_id"] == conversation["id"]
    finally:
        app.dependency_overrides.pop(get_chat_service, None)


def test_chat_rejects_unknown_conversation(client):
    response = client.post(
        "/api/v1/chat",
        json={"conversation_id": "missing-id", "message": "Hello"},
    )
    assert response.status_code == 404


def test_root_endpoint_reports_api_status(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["status"] == "running"


def test_memory_list_endpoint_starts_empty(client):
    response = client.get("/api/v1/memories")
    assert response.status_code == 200
    assert response.json() == []


def test_memory_update_returns_404_for_unknown_id(client):
    response = client.patch(
        "/api/v1/memories/missing-id",
        json={"content": "Corrected memory", "importance": 4},
    )
    assert response.status_code == 404


def test_memory_delete_returns_404_for_unknown_id(client):
    response = client.delete("/api/v1/memories/missing-id")
    assert response.status_code == 404


def test_chat_schedules_memory_processing(client, monkeypatch):
    processed = []
    monkeypatch.setattr(
        "app.main.process_conversation_memory",
        lambda conversation_id: processed.append(conversation_id),
    )
    app = client.app
    app.dependency_overrides[get_chat_service] = FakeChatService
    try:
        response = client.post("/api/v1/chat", json={"message": "Hello JARVIS"})
        assert response.status_code == 200
        assert processed == [response.json()["conversation_id"]]
    finally:
        app.dependency_overrides.pop(get_chat_service, None)


def test_chat_passes_retrieved_memory_to_chat_service(client, monkeypatch):
    from types import SimpleNamespace
    from app.main import get_memory_retrieval_service

    class FakeRetrieval:
        def search(self, query, limit=5):
            assert query == "Hello JARVIS"
            memory = SimpleNamespace(
                id="memory-1", key="jarvis_project", category="project",
                content="The owner is building JARVIS with Gemini.",
                importance=5, confidence=0.95, source_conversation_id=None,
                source_message_ids=[],
            )
            return [SimpleNamespace(memory=memory, relevance_score=0.93)]

        def format_context(self, results):
            return "The owner is building JARVIS with Gemini."

    monkeypatch.setattr("app.main.process_conversation_memory", lambda conversation_id: None)
    app = client.app
    fake_chat = FakeChatService()
    app.dependency_overrides[get_chat_service] = lambda: fake_chat
    app.dependency_overrides[get_memory_retrieval_service] = lambda: FakeRetrieval()
    try:
        response = client.post("/api/v1/chat", json={"message": "Hello JARVIS"})
        assert response.status_code == 200
        assert fake_chat.received_memory_context == "The owner is building JARVIS with Gemini."
        retrieved = response.json()["retrieved_memories"]
        assert len(retrieved) == 1
        assert retrieved[0]["memory_id"] == "memory-1"
        assert retrieved[0]["content"] == "The owner is building JARVIS with Gemini."
        assert retrieved[0]["relevance_score"] == 0.93
        assert retrieved[0]["source_message_ids"] == []
    finally:
        app.dependency_overrides.pop(get_chat_service, None)
        app.dependency_overrides.pop(get_memory_retrieval_service, None)


def test_semantic_memory_search_endpoint_returns_empty_list_without_memories(client):
    response = client.get("/api/v1/memories/search", params={"q": "JARVIS"})
    assert response.status_code == 200
    assert response.json() == []
