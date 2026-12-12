import anthropic
import httpx
import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from projekt_nlp import llm
from projekt_nlp.config import load_config
from projekt_nlp.contract import Extraction
from projekt_nlp.llm import LlmError, MissingApiKeyError, Usage, structured

CFG = load_config()
GOOD = Extraction.model_validate({"constraints": [{"parameter": "przeznaczenie", "status": "missing"}]})


def raw(input_tokens=10, output_tokens=5, stop_reason="end_turn") -> AIMessage:
    return AIMessage(
        content="{}",
        usage_metadata={
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "total_tokens": input_tokens + output_tokens,
        },
        response_metadata={"stop_reason": stop_reason},
    )


def ok(**kw):
    return {"raw": raw(**kw), "parsed": GOOD, "parsing_error": None}


def invalid(**kw):
    try:
        Extraction.model_validate(
            {"constraints": [{"parameter": "min_pbc", "status": "missing", "value": 1.0}]}
        )
    except ValidationError as exc:
        return {"raw": raw(**kw), "parsed": None, "parsing_error": exc}


class FakeModel:
    """Plays back answers (dicts) or exceptions in order and records the messages it was given."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls: list[list] = []

    def invoke(self, messages):
        self.calls.append(list(messages))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def api_error(cls):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    if cls is anthropic.APIConnectionError:
        return cls(request=request)
    status = {anthropic.RateLimitError: 429, anthropic.InternalServerError: 529}.get(cls, 401)
    return cls("x", response=httpx.Response(status, request=request), body=None)


def run(model, sleeps=None):
    sleeps = [] if sleeps is None else sleeps
    return structured("prompt", Extraction, CFG, model=model, sleep=sleeps.append)


def test_returns_parsed_object_and_usage():
    model = FakeModel(ok(input_tokens=100, output_tokens=7))
    result, usage = run(model)
    assert result == GOOD
    assert usage == Usage(input_tokens=100, output_tokens=7)


def test_validation_error_is_sent_back_and_usage_sums_all_attempts():
    model = FakeModel(invalid(input_tokens=100, output_tokens=10), ok(input_tokens=150, output_tokens=8))
    result, usage = run(model)
    assert result == GOOD
    assert usage == Usage(input_tokens=250, output_tokens=18)
    retry = model.calls[1]
    assert [type(m).__name__ for m in retry] == ["HumanMessage", "AIMessage", "HumanMessage"]
    assert "missing" in retry[-1].content  # the text of the validation error reaches the model


def test_gives_up_after_max_retries_and_keeps_usage():
    n = CFG.llm.max_retries + 1
    model = FakeModel(*[invalid(input_tokens=10, output_tokens=1) for _ in range(n)])
    with pytest.raises(LlmError) as info:
        run(model)
    assert len(model.calls) == n
    assert info.value.usage == Usage(input_tokens=10 * n, output_tokens=n)


def test_missing_answer_counts_as_validation_failure():
    model = FakeModel({"raw": raw(), "parsed": None, "parsing_error": None}, ok())
    result, _ = run(model)
    assert result == GOOD and len(model.calls) == 2


def test_truncated_answer_is_an_error_even_if_it_parsed():
    model = FakeModel(ok(stop_reason="max_tokens", output_tokens=4096), ok())
    result, usage = run(model)
    assert result == GOOD and len(model.calls) == 2
    assert usage.output_tokens == 4096 + 5
    assert len(model.calls[1]) == 2  # original prompt plus a note, not the truncated JSON


def test_truncation_every_time_raises():
    model = FakeModel(*[ok(stop_reason="max_tokens") for _ in range(CFG.llm.max_retries + 1)])
    with pytest.raises(LlmError, match="max_tokens"):
        run(model)


@pytest.mark.parametrize(
    "cls", [anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError]
)
def test_api_errors_are_retried_with_growing_delay(cls):
    model = FakeModel(api_error(cls), api_error(cls), ok())
    sleeps: list[float] = []
    result, _ = run(model, sleeps)
    assert result == GOOD
    assert sleeps == [1.0, 2.0]


def test_api_retries_are_limited():
    n = CFG.llm.api_retries + 1
    model = FakeModel(*[api_error(anthropic.RateLimitError) for _ in range(n)])
    sleeps: list[float] = []
    with pytest.raises(LlmError, match="API error"):
        run(model, sleeps)
    assert len(model.calls) == n
    assert len(sleeps) == CFG.llm.api_retries


def test_authentication_error_is_not_retried():
    model = FakeModel(api_error(anthropic.AuthenticationError), ok())
    sleeps: list[float] = []
    with pytest.raises(LlmError):
        run(model, sleeps)
    assert len(model.calls) == 1 and sleeps == []


def test_api_retries_do_not_use_up_validation_retries():
    model = FakeModel(
        api_error(anthropic.RateLimitError), invalid(), api_error(anthropic.RateLimitError), ok()
    )
    result, _ = run(model)
    assert result == GOOD


def test_missing_api_key_stops_immediately(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(MissingApiKeyError):
        structured("prompt", Extraction, CFG, sleep=lambda s: pytest.fail("must not wait"))


def test_build_model_disables_langchain_retries(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    seen = {}

    class Spy:
        def __init__(self, **kwargs):
            seen.update(kwargs)

        def with_structured_output(self, schema, **kwargs):
            return self

    monkeypatch.setattr(llm, "ChatAnthropic", Spy)
    llm.build_model(CFG, Extraction)
    assert seen["max_retries"] == 0
