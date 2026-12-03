"""Ollama and OpenRouter providers with optional authentication."""

import json
import os

import httpx

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = (
    os.getenv("OLLAMA_MODEL") or os.getenv("LOCAL_MODEL") or "qwen2.5:7b"
)

# ngrok otherwise injects an HTML browser-warning page (ERR_NGROK_6024).
NGROK_SKIP_BROWSER_WARNING_HEADERS = {"ngrok-skip-browser-warning": "true"}

OPENROUTER_BASE_URL = (
    os.getenv("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1"
).rstrip("/")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL") or "openrouter/free"


class LLMError(RuntimeError):
    """Raised when the local model cannot be reached or returns an error."""


def provider() -> str:
    """Return the selected LLM provider; Ollama remains the default."""
    value = (os.getenv("LLM_PROVIDER") or "ollama").strip().lower()
    if value not in {"ollama", "openrouter"}:
        raise LLMError("Unsupported LLM_PROVIDER; use 'ollama' or 'openrouter'")
    return value


def active_model() -> str:
    if provider() == "openrouter":
        return os.getenv("OPENROUTER_MODEL") or OPENROUTER_MODEL or "openrouter/free"
    return OLLAMA_MODEL


def active_base_url() -> str:
    if provider() == "openrouter":
        return OPENROUTER_BASE_URL
    return OLLAMA_BASE_URL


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


def _openrouter_headers() -> dict[str, str]:
    api_key = os.getenv("OPENROUTER_API_KEY") or None
    if api_key is None:
        raise LLMError("OPENROUTER_API_KEY is missing for LLM_PROVIDER=openrouter")
    return {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }


def _json_tool_arguments(value) -> str:
    if isinstance(value, str):
        return value or "{}"
    return json.dumps(value or {}, default=str)


def _openrouter_message(message: dict) -> dict:
    """Convert Ollama-shaped history into OpenAI-compatible message fields."""
    converted = {k: v for k, v in message.items() if k in {"role", "content", "name", "tool_call_id"}}
    converted["role"] = message.get("role", "user")
    if converted.get("content") is None:
        converted["content"] = ""

    tool_calls = message.get("tool_calls")
    if tool_calls:
        converted["tool_calls"] = [
            {
                "id": call.get("id") or call.get("tool_call_id") or "call_0",
                "type": "function",
                "function": {
                    "name": (call.get("function") or {}).get("name") or call.get("name", ""),
                    "arguments": _json_tool_arguments(
                        (call.get("function") or {}).get("arguments", call.get("arguments", {}))
                    ),
                },
            }
            for call in tool_calls
        ]
    return converted


def _openrouter_chat(
    messages: list[dict],
    tools: list[dict] | None,
    timeout: float,
    format: str | None,
) -> dict:
    payload: dict = {
        "model": active_model(),
        "messages": [_openrouter_message(message) for message in messages],
        "stream": False,
        "temperature": 0.2,
    }
    if tools:
        payload["tools"] = tools
    if format:
        # `refund_agent` uses Ollama-style format="json"; OpenAI uses response_format.
        payload["response_format"] = {"type": "json_object"}

    try:
        with httpx.Client(timeout=timeout, headers=_openrouter_headers()) as client:
            response = client.post(
                f"{OPENROUTER_BASE_URL}/chat/completions",
                json=payload,
            )
            if response.status_code == 429:
                raise LLMError("OpenRouter rate limit reached; try again later")
            response.raise_for_status()
            body = response.json()
    except LLMError:
        raise
    except httpx.HTTPError as exc:
        raise LLMError(
            f"OpenRouter request failed at {OPENROUTER_BASE_URL}; "
            "check network, timeout, API key, and model availability"
        ) from exc
    except (ValueError, TypeError) as exc:
        raise LLMError("OpenRouter returned an invalid response") from exc

    choices = body.get("choices") if isinstance(body, dict) else None
    if not isinstance(choices, list) or not choices:
        raise LLMError("OpenRouter returned no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise LLMError("OpenRouter returned an unexpected response")

    content = message.get("content")
    if content is not None and not isinstance(content, str):
        content = json.dumps(content, default=str)
    message = dict(message)
    message["role"] = message.get("role") or "assistant"
    message["content"] = content or ""
    return message


def _ollama_chat(
    messages: list[dict],
    tools: list[dict] | None,
    timeout: float,
    format: str | None,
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


def chat(
    messages: list[dict],
    tools: list[dict] | None = None,
    timeout: float = 180.0,
    format: str | None = None,
) -> dict:
    """Send a chat request to the selected provider and return its message."""
    if provider() == "openrouter":
        return _openrouter_chat(messages, tools, timeout, format)
    return _ollama_chat(messages, tools, timeout, format)


def normalize_tool_calls(message: dict) -> list[dict]:
    """Ollama/OpenAI may return arguments as an object or a JSON string."""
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
            calls.append({
                "name": name,
                "arguments": arguments,
                "id": call.get("id") or call.get("tool_call_id"),
            })
    return calls


def is_available() -> bool:
    if provider() == "openrouter":
        return bool(os.getenv("OPENROUTER_API_KEY"))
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
    except (httpx.HTTPError, ValueError, TypeError):
        return False
