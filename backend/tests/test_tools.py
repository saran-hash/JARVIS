from app.services.tools import _safe_calculate

def test_calculator_handles_basic_arithmetic():
    assert _safe_calculate("(1200 + 800) * 1.18") == 2360

def test_calculator_rejects_python_code():
    import pytest
    with pytest.raises((ValueError, SyntaxError)):
        _safe_calculate("__import__('os').system('whoami')")

def test_calculator_rejects_large_exponents():
    import pytest
    with pytest.raises(ValueError): _safe_calculate("2 ** 100")

def test_calculator_rejects_long_expression():
    import pytest
    with pytest.raises(ValueError): _safe_calculate("1+" * 110 + "1")

def test_tool_execution_endpoint_returns_empty_list(client):
    response = client.get("/api/v1/tools/executions")
    assert response.status_code == 200
    assert response.json() == []


def test_personal_memory_tool_reports_retrieved_items_to_trace_callback():
    from types import SimpleNamespace
    from app.services.tools import build_jarvis_tools

    memory = SimpleNamespace(
        id="memory-123", key="project", category="project",
        content="JARVIS is built with FastAPI.", importance=5,
        confidence=0.9, source_conversation_id="conversation-1",
        source_message_ids=["message-1"],
    )
    hit = SimpleNamespace(memory=memory, relevance_score=0.91)

    class FakeRetrieval:
        def search(self, query, limit=5):
            assert query == "JARVIS backend stack"
            return [hit]

    captured = []
    tools = build_jarvis_tools(
        db=None,
        memory_retrieval=FakeRetrieval(),
        on_memory_retrieval=lambda results: captured.extend(results),
    )
    result = next(tool for tool in tools if tool.name == "search_personal_memory").invoke(
        {"query": "JARVIS backend stack"}
    )

    assert "JARVIS is built with FastAPI." in result
    assert captured == [hit]
