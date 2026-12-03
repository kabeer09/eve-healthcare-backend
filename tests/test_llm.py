import base64
import json

import httpx
import pytest

from app.assistant import llm


def mock_ollama(monkeypatch, requests):
    """Use real httpx.BasicAuth with an in-memory transport."""

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/api/chat":
            return httpx.Response(200, json={"message": {"role": "assistant", "content": "ok"}})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": llm.OLLAMA_MODEL}]})
        return httpx.Response(404, json={})

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def client_factory(**kwargs):
        return real_client(transport=transport, **kwargs)

    monkeypatch.setattr(llm.httpx, "Client", client_factory)


def clear_ollama_auth(monkeypatch):
    monkeypatch.delenv("OLLAMA_AUTH_USERNAME", raising=False)
    monkeypatch.delenv("OLLAMA_AUTH_PASSWORD", raising=False)


def test_ollama_without_credentials_preserves_local_compatibility(monkeypatch):
    clear_ollama_auth(monkeypatch)
    requests: list[httpx.Request] = []
    mock_ollama(monkeypatch, requests)

    message = llm.chat([{"role": "user", "content": "hello"}], tools=[{"type": "function"}], timeout=12.5)
    assert message == {"role": "assistant", "content": "ok"}
    assert llm.is_available() is True

    assert [request.url.path for request in requests] == ["/api/chat", "/api/tags"]
    assert all(request.headers.get("authorization") is None for request in requests)
    assert requests[0].read()  # request body was sent through the preserved httpx path


def test_ollama_with_credentials_uses_basic_auth_for_chat_and_tags(monkeypatch):
    clear_ollama_auth(monkeypatch)
    monkeypatch.setenv("OLLAMA_AUTH_USERNAME", "ollama-user")
    monkeypatch.setenv("OLLAMA_AUTH_PASSWORD", "ollama-pass")
    requests: list[httpx.Request] = []
    mock_ollama(monkeypatch, requests)

    expected = "Basic " + base64.b64encode(b"ollama-user:ollama-pass").decode()

    message = llm.chat([{"role": "user", "content": "hello"}], timeout=12.5)
    assert message == {"role": "assistant", "content": "ok"}
    assert llm.is_available() is True

    assert [request.url.path for request in requests] == ["/api/chat", "/api/tags"]
    assert all(request.headers.get("authorization") == expected for request in requests)
    assert all(
        request.headers.get("ngrok-skip-browser-warning") == "true"
        for request in requests
    )


def test_ollama_with_only_one_credential_fails_safely(monkeypatch):
    clear_ollama_auth(monkeypatch)
    monkeypatch.setenv("OLLAMA_AUTH_USERNAME", "ollama-user")
    requests: list[httpx.Request] = []
    mock_ollama(monkeypatch, requests)

    with pytest.raises(llm.LLMError, match="OLLAMA_AUTH_USERNAME and OLLAMA_AUTH_PASSWORD"):
        llm.chat([{"role": "user", "content": "hello"}])
    with pytest.raises(llm.LLMError, match="both be set"):
        llm.is_available()

    assert requests == []


def test_ollama_with_only_password_fails_safely(monkeypatch):
    clear_ollama_auth(monkeypatch)
    monkeypatch.setenv("OLLAMA_AUTH_PASSWORD", "ollama-pass")
    requests: list[httpx.Request] = []
    mock_ollama(monkeypatch, requests)

    with pytest.raises(llm.LLMError, match="OLLAMA_AUTH_USERNAME and OLLAMA_AUTH_PASSWORD"):
        llm.chat([{"role": "user", "content": "hello"}])

    assert requests == []


def test_err_ngrok_6024_warning_response_is_not_treated_as_ollama_success(monkeypatch):
    clear_ollama_auth(monkeypatch)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            text="<!doctype html><html><title>ERR_NGROK_6024</title>ngrok browser warning</html>",
            headers={"content-type": "text/html"},
        )

    transport = httpx.MockTransport(handler)
    real_client = httpx.Client

    def client_factory(**kwargs):
        return real_client(transport=transport, **kwargs)

    monkeypatch.setattr(llm.httpx, "Client", client_factory)

    with pytest.raises(json.JSONDecodeError):
        llm.chat([{"role": "user", "content": "hello"}])
    assert llm.is_available() is False

    assert [request.url.path for request in requests] == ["/api/chat", "/api/tags"]
    assert all(
        request.headers.get("ngrok-skip-browser-warning") == "true"
        for request in requests
    )
