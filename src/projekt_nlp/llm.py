"""The single entry point for LLM calls: validation retries, API retries and token accounting.

Everything that talks to the model goes through `structured`, so tests can pass a fake `model`
instead of the real API."""

import os
import time
from collections.abc import Callable
from typing import Any

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from pydantic import BaseModel, ConfigDict, Field

from projekt_nlp.config import Config

# Errors worth repeating: rate limit, overload (529 is a 5xx), timeouts and dropped connections.
# Everything else (401, 400, 404, ...) will fail again, so it is not retried.
RETRYABLE_API_ERRORS = (
    anthropic.RateLimitError,
    anthropic.InternalServerError,
    anthropic.APIConnectionError,  # includes APITimeoutError
)
BACKOFF_BASE_S = 1.0
BACKOFF_MAX_S = 30.0


class Usage(BaseModel):
    """Tokens of one or more model calls."""

    model_config = ConfigDict(frozen=True)

    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
        )


class LlmError(RuntimeError):
    """The call failed for good. `usage` still holds the tokens spent on the failed attempts."""

    def __init__(self, message: str, usage: Usage):
        super().__init__(message)
        self.usage = usage


class MissingApiKeyError(LlmError):
    """No ANTHROPIC_API_KEY. Not retried: another attempt cannot help."""


def build_model(cfg: Config, schema: type[BaseModel]) -> Any:
    """Chat model with structured output. Its own retries are off: `structured` counts them itself."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise MissingApiKeyError("ANTHROPIC_API_KEY is not set (see .env.example)", Usage())
    model = ChatAnthropic(
        model=cfg.model.name.removeprefix("anthropic:"),
        max_tokens=cfg.model.max_tokens,
        temperature=cfg.model.temperature,
        max_retries=0,
    )
    return model.with_structured_output(schema, method="json_schema", include_raw=True)


def _usage_of(raw: BaseMessage | None) -> Usage:
    meta = getattr(raw, "usage_metadata", None) or {}
    return Usage(input_tokens=meta.get("input_tokens", 0), output_tokens=meta.get("output_tokens", 0))


def _invoke_with_api_retries(
    model: Any, messages: list[BaseMessage], cfg: Config, sleep: Callable[[float], None], usage: Usage
) -> dict:
    """One model call; rate limits, overload and timeouts are repeated with a growing delay."""
    for attempt in range(cfg.llm.api_retries + 1):
        try:
            return model.invoke(messages)
        except RETRYABLE_API_ERRORS as exc:
            if attempt == cfg.llm.api_retries:
                raise LlmError(f"API error after {attempt + 1} attempts: {exc!r}", usage) from exc
            sleep(min(BACKOFF_BASE_S * 2**attempt, BACKOFF_MAX_S))
        except anthropic.APIError as exc:  # not retryable: 400, 401, 403, 404, ...
            raise LlmError(f"API error: {exc!r}", usage) from exc
    raise AssertionError("unreachable")


def structured[T: BaseModel](
    prompt: str,
    schema: type[T],
    cfg: Config,
    *,
    model: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[T, Usage]:
    """Ask the model for `schema` and return the validated object with the tokens of ALL attempts.

    The JSON schema sent to the model lacks the validators' rules (e.g. a missing constraint with a value),
    so an answer that fails Pydantic validation, or was cut off at max_tokens, goes back to the model with
    the error text. After `cfg.llm.max_retries` such repeats the call raises LlmError.

    `model` replaces the real API in tests: an object whose `invoke(messages)` returns the dict
    {"raw": AIMessage, "parsed": ..., "parsing_error": ...} (LangChain's `include_raw=True` shape)."""
    if model is None:
        model = build_model(cfg, schema)

    messages: list[BaseMessage] = [HumanMessage(prompt)]
    usage = Usage()
    for attempt in range(cfg.llm.max_retries + 1):
        out = _invoke_with_api_retries(model, messages, cfg, sleep, usage)
        raw = out.get("raw")
        usage += _usage_of(raw)  # failed attempts cost tokens too

        stop_reason = (getattr(raw, "response_metadata", None) or {}).get("stop_reason")
        if stop_reason == "max_tokens":
            error = f"the answer was cut off at max_tokens={cfg.model.max_tokens}"
            # A truncated JSON is useless as context, so ask again from the original prompt.
            follow_up = [
                HumanMessage("Poprzednia odpowiedź została ucięta (limit tokenów). Odpowiedz krócej.")
            ]
            next_messages = messages[:1] + follow_up
        elif out.get("parsing_error") is not None or out.get("parsed") is None:
            error = str(out.get("parsing_error") or "the model returned no structured answer")
            follow_up = [
                HumanMessage(
                    f"Odpowiedź jest niepoprawna. Popraw ją i zwróć całość od nowa.\nBłąd walidacji:\n{error}"
                )
            ]
            next_messages = messages + ([raw] if isinstance(raw, AIMessage) else []) + follow_up
        else:
            return out["parsed"], usage

        if attempt == cfg.llm.max_retries:
            raise LlmError(f"no valid answer after {attempt + 1} attempts: {error}", usage)
        messages = next_messages
    raise AssertionError("unreachable")
