def test_create_and_list_conversation(client):
    created = client.post("/api/v1/conversations", json={"title": "JARVIS session"})
    assert created.status_code == 201
    conversation = created.json()
    assert conversation["title"] == "JARVIS session"
    assert conversation["status"] == "active"

    listed = client.get("/api/v1/conversations")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["id"] == conversation["id"]


def test_append_and_retrieve_messages_in_order(client):
    conversation = client.post("/api/v1/conversations", json={}).json()
    conversation_id = conversation["id"]

    first = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"role": "user", "content": "Hello JARVIS"},
    )
    second = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"role": "assistant", "content": "Hello. How can I help?"},
    )
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["sequence_number"] == 1
    assert second.json()["sequence_number"] == 2

    detail = client.get(f"/api/v1/conversations/{conversation_id}")
    assert detail.status_code == 200
    assert [message["role"] for message in detail.json()["messages"]] == ["user", "assistant"]


def test_missing_conversation_returns_404(client):
    response = client.post(
        "/api/v1/conversations/not-a-real-id/messages",
        json={"role": "user", "content": "Hello"},
    )
    assert response.status_code == 404


def test_empty_message_is_rejected(client):
    conversation_id = client.post("/api/v1/conversations", json={}).json()["id"]
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        json={"role": "user", "content": ""},
    )
    assert response.status_code == 422


def test_health_check(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "connected"}
