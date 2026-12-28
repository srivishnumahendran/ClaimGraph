"""The one model integration: the Anthropic Messages API through the official SDK.

`CLAIMGRAPH_LLM_BASE_URL` can point the same client at any server that speaks
the Messages API, such as a local Ollama. No other provider code exists.
"""

import json
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any
from uuid import uuid4

import anthropic

from ..config import get_settings

MESSAGES = {
    "not_configured": "No AI model is configured on this server. Search, comparison and saved"
                      " evidence still work.",
    "auth": "The AI service rejected this server's credentials. The operator needs to fix this.",
    "billing": "The AI service account cannot accept requests at the moment.",
    "rate_limited": "The AI service is busy. Wait a minute and try again.",
    "timeout": "The AI service took too long to respond. Try again.",
    "unavailable": "The AI service could not be reached. Try again shortly.",
    "declined": "The AI service declined to process this request.",
    "bad_request": "The AI service could not process this request.",
}


class ProviderError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code, self.message = code, MESSAGES[code]


@dataclass
class ToolCall:
    id: str
    name: str
    input: Any


@dataclass
class Reply:
    content: list[Any]
    tool_calls: list[ToolCall]
    text: str
    complete: bool
    model: str
    usage: dict[str, int] = field(default_factory=dict)
    ms: int = 0


@lru_cache
def _client() -> anthropic.Anthropic:
    s = get_settings()
    key = s.anthropic_api_key.get_secret_value() if s.anthropic_api_key else "not-required"
    kwargs: dict[str, Any] = {"base_url": s.llm_base_url} if s.llm_base_url else {}
    return anthropic.Anthropic(api_key=key, max_retries=s.llm_max_retries, **kwargs)


def written_call(text: str, names: set[str]) -> ToolCall | None:
    """Read a tool call that a small local model wrote as JSON text instead of making it."""
    start, end = text.find("{"), text.rfind("}")
    try:
        data = json.loads(text[start:end + 1]) if start >= 0 else None
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    name, args = data.get("name"), data.get("arguments")
    if "status" in data and "statements" in data:
        name, args = "submit_answer", data
    if name not in names or not isinstance(args, dict):
        return None
    return ToolCall(f"toolu_{uuid4().hex}", name, args)


def complete(system: str, messages: list[Any], tools: list[dict[str, Any]], timeout: float,
             max_tokens: int) -> Reply:
    s = get_settings()
    if not s.llm_configured:
        raise ProviderError("not_configured")
    extra: dict[str, Any] = {}
    if not s.llm_is_local:
        extra["cache_control"] = {"type": "ephemeral"}
        if s.effort:
            extra["output_config"] = {"effort": s.effort}
    started = time.monotonic()
    try:
        r = _client().with_options(timeout=max(5.0, min(timeout, s.llm_timeout_s))).messages.create(
            model=s.model, max_tokens=max_tokens, system=system, messages=messages,
            tools=tools, **extra)  # type: ignore[arg-type]
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError):
        raise ProviderError("auth") from None
    except anthropic.PaymentRequiredError:
        raise ProviderError("billing") from None
    except (anthropic.RateLimitError, anthropic.OverloadedError):
        raise ProviderError("rate_limited") from None
    except anthropic.APITimeoutError:
        raise ProviderError("timeout") from None
    except anthropic.APIConnectionError:
        raise ProviderError("unavailable") from None
    except anthropic.APIStatusError as e:
        if "credit balance" in str(e).lower():
            raise ProviderError("billing") from None
        raise ProviderError("unavailable" if e.status_code >= 500 else "bad_request") from None
    if r.stop_reason == "refusal":
        raise ProviderError("declined")
    u = r.usage
    content: list[Any] = list(r.content)
    text = "".join(b.text for b in r.content if b.type == "text")
    calls = [ToolCall(b.id, b.name, b.input) for b in r.content if b.type == "tool_use"]
    if not calls and s.llm_is_local and (c := written_call(text, {t["name"] for t in tools})):
        # It goes through the same checks as any other call.
        calls = [c]
        content = [{"type": "tool_use", "id": c.id, "name": c.name, "input": c.input}]
    return Reply(
        content=content,
        tool_calls=calls,
        text=text,
        # Tool inputs are only trustworthy when the turn ended normally.
        complete=r.stop_reason in ("tool_use", "end_turn", "stop_sequence"),
        model=r.model,
        usage={"input_tokens": u.input_tokens, "output_tokens": u.output_tokens,
               "cache_read_tokens": u.cache_read_input_tokens or 0,
               "cache_write_tokens": u.cache_creation_input_tokens or 0},
        ms=round((time.monotonic() - started) * 1000),
    )
