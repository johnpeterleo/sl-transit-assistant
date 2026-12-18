"""Call a vLLM server that speaks the OpenAI chat API.

vLLM itself runs on Linux with an NVIDIA GPU. This client only needs the
server URL, so the Gradio app can stay on any machine.
"""

import os
from threading import Lock
from time import monotonic

import httpx


DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"
DEFAULT_MODEL = "Qwen/Qwen2.5-3B-Instruct"

_lock = Lock()
_down_until = 0.0


class LLMError(RuntimeError):
    """The language model could not return a routing decision."""

    def __init__(self, message, *, unreachable=False, status=None):
        super().__init__(message)
        self.unreachable = unreachable
        self.status = status


def api_base():
    base = os.environ.get("SL_LLM_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    if not base.endswith("/v1"):
        base += "/v1"
    return base


def model_name():
    return os.environ.get("SL_LLM_MODEL", DEFAULT_MODEL)


def _mark_unreachable(seconds=30):
    global _down_until
    with _lock:
        _down_until = monotonic() + seconds


def _unreachable_now():
    with _lock:
        return monotonic() < _down_until


def _timeout():
    return httpx.Timeout(45.0, connect=3.0)


def list_models():
    """Return model ids from the server, or raise LLMError."""
    url = f"{api_base()}/models"
    try:
        response = httpx.get(url, timeout=_timeout())
        response.raise_for_status()
        payload = response.json()
    except httpx.HTTPStatusError as error:
        raise LLMError(
            f"Language model server returned HTTP {error.response.status_code}",
            status=error.response.status_code,
        ) from error
    except httpx.ConnectError as error:
        raise LLMError(f"Could not reach the language model at {api_base()}", unreachable=True) from error
    except httpx.RequestError as error:
        raise LLMError(f"Could not reach the language model at {api_base()}: {error}") from error
    except ValueError as error:
        raise LLMError("Language model server returned invalid JSON") from error

    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise LLMError("Language model server returned no model list")
    return [item.get("id") for item in data if isinstance(item, dict) and item.get("id")]


def probe_message():
    """One startup line for the terminal, not for the traveler."""
    try:
        models = list_models()
    except LLMError as error:
        if error.unreachable:
            _mark_unreachable()
        return (
            f"Language model is not reachable ({error}). "
            "Straightforward questions still use the live SL APIs. "
            f"Start vLLM, then set SL_LLM_BASE_URL (now {api_base()}) "
            f"and SL_LLM_MODEL (now {model_name()})."
        )
    available = ", ".join(models) if models else "no models reported"
    return f"Language model is reachable at {api_base()} ({available}). Routing with {model_name()}."


def _message_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
        return "".join(parts)
    return ""


def _send(messages, *, json_mode):
    payload = {
        "model": model_name(),
        "messages": messages,
        "temperature": 0,
        "max_tokens": 300,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    url = f"{api_base()}/chat/completions"
    try:
        response = httpx.post(url, json=payload, timeout=_timeout())
        response.raise_for_status()
        body = response.json()
    except httpx.HTTPStatusError as error:
        detail = error.response.text[:300]
        raise LLMError(
            f"Language model returned HTTP {error.response.status_code}: {detail}",
            status=error.response.status_code,
        ) from error
    except httpx.ConnectError as error:
        _mark_unreachable()
        raise LLMError(
            f"Could not reach the language model at {api_base()}", unreachable=True
        ) from error
    except httpx.RequestError as error:
        raise LLMError(f"Language model request failed: {error}") from error
    except ValueError as error:
        raise LLMError("Language model returned invalid JSON") from error

    choices = body.get("choices") if isinstance(body, dict) else None
    if not isinstance(choices, list) or not choices:
        raise LLMError("Language model returned no choices")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    text = _message_text(message.get("content") if isinstance(message, dict) else None).strip()
    if not text:
        raise LLMError("Language model returned an empty routing decision")
    return text


def complete(messages):
    """Ask the model for one completion. Connection failures are cached briefly."""
    if _unreachable_now():
        raise LLMError("Language model is not reachable.", unreachable=True)
    try:
        return _send(messages, json_mode=True)
    except LLMError as error:
        if error.status == 400:
            return _send(messages, json_mode=False)
        raise
