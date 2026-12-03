import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.assistant import llm
from app.main import app

OPENROUTER_KEY = "test-openrouter-key"


def clear_provider_env(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_MODEL", raising=False)
    monkeypatch.delenv("OPENROUTER_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("OLLAMA_AUTH_PASSWORD", raising=False)


def mock_openrouter(monkeypatch, requests, response_factory):
    transport = httpx.MockTransport(response_factory)
    real_client = httpx.Client

    def client_factory(**kwargs):
        return real_client(transport=transport, **kwargs)

    monkeypatch.setattr(llm.httpx, "Client", client_factory)
    monkeypatch.setattr(llm, "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")


def test_openrouter_chat_completion_preserves_tools_format_timeout_and_basic_model_fields(monkeypatch):
    clear_provider_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)
    monkeypatch.setenv("OPENROUTER_MODEL", "openrouter/free")
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert request.url.path == "/api/v1/chat/completions"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "ok",
                            "tool_calls": [
                                {
                                    "id": "call_123",
                                    "type": "function",
                                    "function": {
                                        "name": "list_tests",
                                        "arguments": "{\"test_id\": 1}",
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        )

    mock_openrouter(monkeypatch, requests, handler)
    tools = [{"type": "function", "function": {"name": "list_tests", "parameters": {"type": "object"}}}]

    message = llm.chat(
        [{"role": "user", "content": "hello"}],
        tools=tools,
        timeout=7.5,
        format="json",
    )

    assert message["role"] == "assistant"
    assert message["content"] == "ok"
    assert llm.normalize_tool_calls(message) == [
        {"name": "list_tests", "arguments": {"test_id": 1}, "id": "call_123"}
    ]

    assert len(requests) == 1
    request = requests[0]
    assert request.method == "POST"
    assert request.headers["authorization"] == f"Bearer {OPENROUTER_KEY}"
    assert request.headers["content-type"] == "application/json"
    assert "ngrok-skip-browser-warning" not in request.headers

    payload = json.loads(request.read())
    assert payload["model"] == "openrouter/free"
    assert payload["messages"] == [{"role": "user", "content": "hello"}]
    assert payload["tools"] == tools
    assert payload["stream"] is False
    assert payload["temperature"] == 0.2
    assert payload["response_format"] == {"type": "json_object"}
    assert "format" not in payload
    assert "num_ctx" not in payload


def test_openrouter_missing_api_key_fails_safely_without_request(monkeypatch):
    clear_provider_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    requests: list[httpx.Request] = []
    mock_openrouter(monkeypatch, requests, lambda request: httpx.Response(200, json={}))

    with pytest.raises(llm.LLMError, match="OPENROUTER_API_KEY"):
        llm.chat([{"role": "user", "content": "hello"}])

    assert llm.is_available() is False
    assert requests == []
    assert OPENROUTER_KEY not in "OPENROUTER_API_KEY is missing for LLM_PROVIDER=openrouter"


def test_openrouter_rate_limit_is_graceful(monkeypatch):
    clear_provider_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    mock_openrouter(monkeypatch, requests, handler)

    with pytest.raises(llm.LLMError, match="rate limit") as exc_info:
        llm.chat([{"role": "user", "content": "hello"}])

    assert OPENROUTER_KEY not in str(exc_info.value)
    assert len(requests) == 1


def test_openrouter_unavailable_model_is_graceful(monkeypatch):
    clear_provider_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)
    monkeypatch.setenv("OPENROUTER_MODEL", "not-a-real-model")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"message": "model not found"}})

    mock_openrouter(monkeypatch, [], handler)

    with pytest.raises(llm.LLMError) as exc_info:
        llm.chat([{"role": "user", "content": "hello"}])

    assert OPENROUTER_KEY not in str(exc_info.value)


def test_openrouter_timeout_is_graceful(monkeypatch):
    clear_provider_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("slow", request=request)

    mock_openrouter(monkeypatch, [], handler)

    with pytest.raises(llm.LLMError, match="timeout"):
        llm.chat([{"role": "user", "content": "hello"}], timeout=0.01)


def test_openrouter_invalid_or_empty_choices_are_not_success(monkeypatch):
    clear_provider_env(monkeypatch)
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": []})

    mock_openrouter(monkeypatch, [], handler)

    with pytest.raises(llm.LLMError, match="no choices"):
        llm.chat([{"role": "user", "content": "hello"}])


def test_provider_selection_defaults_to_ollama_and_does_not_expose_key(monkeypatch):
    clear_provider_env(monkeypatch)
    assert llm.provider() == "ollama"
    assert llm.active_model() == llm.OLLAMA_MODEL
    assert llm.active_base_url() == llm.OLLAMA_BASE_URL

    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("OPENROUTER_API_KEY", OPENROUTER_KEY)
    monkeypatch.setenv("OPENROUTER_MODEL", "openrouter/free")
    monkeypatch.setattr(llm, "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    assert llm.provider() == "openrouter"
    assert llm.active_model() == "openrouter/free"
    assert llm.active_base_url() == "https://openrouter.ai/api/v1"
    assert llm.is_available() is True

    response = TestClient(app).get("/assistant/config")
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "openrouter"
    assert body["model"] == "openrouter/free"
    assert body["available"] is True
    assert OPENROUTER_KEY not in response.text
    assert "OPENROUTER_API_KEY" not in response.text
