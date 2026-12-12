"""The single entry point for LLM calls: validation retries, API retries and token accounting.

Everything that talks to the model goes through `structured`, so tests can pass a fake `model`
instead of the real API."""

import os
import time
from collections.abc import Callable
from typing import Any

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, ConfigDict, Field, ValidationError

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


def build_chat_model(cfg: Config) -> Any:
    """Plain chat model. Its own retries are off: `structured` and `tool_agent` count them themselves."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise MissingApiKeyError("ANTHROPIC_API_KEY is not set (see .env.example)", Usage())
    return ChatAnthropic(
        model=cfg.model.name.removeprefix("anthropic:"),
        max_tokens=cfg.model.max_tokens,
        temperature=cfg.model.temperature,
        max_retries=0,
    )


def build_model(cfg: Config, schema: type[BaseModel]) -> Any:
    """Chat model with structured output."""
    return build_chat_model(cfg).with_structured_output(schema, method="json_schema", include_raw=True)


def _usage_of(raw: BaseMessage | None) -> Usage:
    meta = getattr(raw, "usage_metadata", None) or {}
    return Usage(input_tokens=meta.get("input_tokens", 0), output_tokens=meta.get("output_tokens", 0))


def _invoke_with_api_retries(
    model: Any, messages: list[BaseMessage], cfg: Config, sleep: Callable[[float], None], usage: Usage
) -> Any:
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


ANSWER_TOOL = "odpowiedz"
LIMIT_NOTE = "Limit narzędzi wyczerpany, wywołaj odpowiedz."


def _tool_error(call: dict, text: str) -> ToolMessage:
    return ToolMessage(content=text, tool_call_id=call["id"], name=call["name"], status="error")


def tool_agent[T: BaseModel](
    prompt: str,
    tools: list[BaseTool],
    final_schema: type[T],
    cfg: Config,
    *,
    max_tool_calls: int,
    model: Any = None,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[T, Usage, list[BaseMessage]]:
    """Let the model call `tools` until it ends the run with the extra tool `odpowiedz(final_schema)`.

    Returns the validated answer, the tokens of ALL steps and the whole conversation (for debugging and
    the LangSmith trace).

    - Several tool calls in one reply are all answered, each with a ToolMessage of its own id, and each
      counts towards `max_tool_calls`. A call over the limit gets an error message instead of running.
    - An exception in a tool goes back to the model as an error ToolMessage and the run continues.
    - An invalid `odpowiedz`, a text-only reply and a reply cut off at max_tokens use up
      `cfg.llm.max_retries`; after that the call raises LlmError. A valid `odpowiedz` ends the run even
      when other tools were called in the same reply.
    - Once the limit is used up the next call forces `odpowiedz` (tool_choice). The other tools stay in the
      list, because the API needs their definitions while they occur in the history. Forcing is off by
      default (`llm.force_answer_tool`): claude-sonnet-5-5 answers HTTP 400 to it. When it is on and the
      API refuses anyway, or when it is off, a message asks for `odpowiedz` instead.

    `model` replaces the real API in tests: an object with `bind_tools(tools, tool_choice=...)` that
    returns something with `invoke(messages) -> AIMessage`, like ChatAnthropic."""
    if model is None:
        model = build_chat_model(cfg)

    answer_tool = StructuredTool.from_function(
        func=lambda **_: "",
        name=ANSWER_TOOL,
        description="Zakończ zadanie: zwróć ostateczną odpowiedź w wymaganym formacie.",
        args_schema=final_schema,
    )
    registry = {tool.name: tool for tool in tools}
    all_tools = [*tools, answer_tool]

    messages: list[BaseMessage] = [HumanMessage(prompt)]
    usage = Usage()
    used = 0  # tool calls made
    retries = 0  # validation errors, text-only replies and truncations
    can_force = cfg.llm.force_answer_tool
    note_sent = False

    def spend_retry(reason: str) -> None:
        nonlocal retries
        retries += 1
        if retries > cfg.llm.max_retries:
            raise LlmError(f"no valid answer after {retries} failed attempts: {reason}", usage)

    while True:
        forced = used >= max_tool_calls
        if forced and can_force:
            bound = model.bind_tools(all_tools, tool_choice=ANSWER_TOOL)
        else:
            bound = model.bind_tools(all_tools)
            if forced and not note_sent:
                messages.append(HumanMessage(LIMIT_NOTE))
                note_sent = True

        try:
            reply = _invoke_with_api_retries(bound, messages, cfg, sleep, usage)
        except LlmError as exc:
            # The API refused to force the tool: ask for the answer in words instead (no retry spent).
            if forced and can_force and isinstance(exc.__cause__, anthropic.BadRequestError):
                can_force = False
                continue
            raise
        usage += _usage_of(reply)

        if (reply.response_metadata or {}).get("stop_reason") == "max_tokens":
            # A cut-off tool call is not valid JSON and must not enter the history without a result.
            spend_retry(f"the answer was cut off at max_tokens={cfg.model.max_tokens}")
            messages.append(
                HumanMessage("Poprzednia odpowiedź została ucięta (limit tokenów). Odpowiedz krócej.")
            )
            continue

        if reply.content or reply.tool_calls:  # the API rejects an empty assistant message
            messages.append(reply)

        if not reply.tool_calls:
            spend_retry("the model answered with text and did not call odpowiedz")
            messages.append(HumanMessage("Zakończ wywołaniem narzędzia odpowiedz."))
            continue

        result: T | None = None
        failed = False
        for call in reply.tool_calls:
            if call["name"] == ANSWER_TOOL:
                try:
                    parsed = final_schema.model_validate(call["args"])
                except ValidationError as exc:
                    failed = True
                    messages.append(_tool_error(call, f"Odpowiedź jest niepoprawna. Popraw ją.\n{exc}"))
                    continue
                messages.append(ToolMessage(content="OK", tool_call_id=call["id"], name=ANSWER_TOOL))
                result = result or parsed
                continue

            tool = registry.get(call["name"])
            if used >= max_tool_calls:
                failed = True
                messages.append(_tool_error(call, LIMIT_NOTE))
            elif tool is None:
                used += 1
                messages.append(_tool_error(call, f"Nieznane narzędzie {call['name']!r}."))
            else:
                used += 1
                try:
                    output = str(tool.invoke(call["args"]))
                    messages.append(ToolMessage(content=output, tool_call_id=call["id"], name=call["name"]))
                except Exception as exc:  # noqa: BLE001 - any tool failure goes back to the agent
                    messages.append(_tool_error(call, f"Błąd narzędzia: {exc}"))

        if result is not None:
            return result, usage, messages
        if failed:
            spend_retry("invalid odpowiedz or tool calls over the limit")
