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
