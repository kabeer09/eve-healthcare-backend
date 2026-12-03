"""Thin client for a local Ollama model with optional HTTP Basic Auth."""

import os

import httpx

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = (
    os.getenv("OLLAMA_MODEL") or os.getenv("LOCAL_MODEL") or "qwen2.5:7b"
)

# ngrok otherwise injects an HTML browser-warning page (ERR_NGROK_6024).
NGROK_SKIP_BROWSER_WARNING_HEADERS = {"ngrok-skip-browser-warning": "true"}


class LLMError(RuntimeError):
    """Raised when the local model cannot be reached or returns an error."""


def _ollama_auth() -> httpx.Auth | None:
    """Return HTTP Basic Auth when both Ollama credentials are configured."""
    username = os.getenv("OLLAMA_AUTH_USERNAME") or None
    password = os.getenv("OLLAMA_AUTH_PASSWORD") or None

    if username is None and password is None:
        return None
    if username is None or password is None:
        raise LLMError(
            "OLLAMA_AUTH_USERNAME and OLLAMA_AUTH_PASSWORD must both be set "
            "or both be unset"
        )
    return httpx.BasicAuth(username, password)


def chat(
    messages: list[dict],
    tools: list[dict] | None = None,
    timeout: float = 180.0,
    format: str | None = None,
) -> dict:
    """Send one chat request and return Ollama's `message` object."""
    payload: dict = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_ctx": 16384,
        },
    }
    if tools:
        payload["tools"] = tools
    if format:
        payload["format"] = format

    try:
        with httpx.Client(timeout=timeout, auth=_ollama_auth()) as client:
            response = client.post(
                f"{OLLAMA_BASE_URL}/api/chat",
                json=payload,
                headers=NGROK_SKIP_BROWSER_WARNING_HEADERS,
            )
            response.raise_for_status()
            body = response.json()
    except httpx.HTTPError as exc:
        raise LLMError(
            f"Cannot reach local model at {OLLAMA_BASE_URL}. "
            "Make sure Ollama is running and the model is pulled."
        ) from exc

    message = body.get("message")
    if not isinstance(message, dict):
        raise LLMError("Local model returned an unexpected response")
    return message


def normalize_tool_calls(message: dict) -> list[dict]:
    """Ollama may return arguments as an object or a JSON string."""
    import json

    calls: list[dict] = []
    for call in message.get("tool_calls") or []:
        function = call.get("function") or {}
        name = function.get("name") or call.get("name")
        arguments = function.get("arguments", call.get("arguments", {}))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments or "{}")
            except json.JSONDecodeError:
                arguments = {}
        if not isinstance(arguments, dict):
            arguments = {}
        if name:
            calls.append({"name": name, "arguments": arguments})
    return calls


def is_available() -> bool:
    try:
        with httpx.Client(timeout=3.0, auth=_ollama_auth()) as client:
            response = client.get(
                f"{OLLAMA_BASE_URL}/api/tags",
                headers=NGROK_SKIP_BROWSER_WARNING_HEADERS,
            )
            response.raise_for_status()
            models = response.json().get("models", [])
        return any(item.get("name", "").split(":")[0] == OLLAMA_MODEL.split(":")[0]
                   for item in models)
    except httpx.HTTPError:
        return False
