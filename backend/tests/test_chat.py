from app.main import get_chat_service
from app.services.chat import ChatService


class FakeChatService(ChatService):
    def generate_reply(self, history):
        assert history[-1] == ("user", "Hello JARVIS")
        return "Hello! I am ready."


def test_chat_creates_conversation_and_persists_both_messages(client, monkeypatch):
    monkeypatch.setattr("app.main.process_conversation_memory", lambda conversation_id: None)
    app = client.app
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()
    try:
        response = client.post("/api/v1/chat", json={"message": "Hello JARVIS"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["reply"] == "Hello! I am ready."
        assert payload["conversation_id"]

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
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()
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
    monkeypatch.setattr("app.main.process_conversation_memory", lambda conversation_id: processed.append(conversation_id))
    app = client.app
    app.dependency_overrides[get_chat_service] = lambda: FakeChatService()
    try:
        response = client.post("/api/v1/chat", json={"message": "Hello JARVIS"})
        assert response.status_code == 200
        assert processed == [response.json()["conversation_id"]]
    finally:
        app.dependency_overrides.pop(get_chat_service, None)
