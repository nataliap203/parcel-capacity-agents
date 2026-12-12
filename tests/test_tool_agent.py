import anthropic
import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import tool

from projekt_nlp.config import load_config
from projekt_nlp.contract import Extraction
from projekt_nlp.llm import LIMIT_NOTE, LlmError, Usage, tool_agent

BASE = load_config()
CFG = BASE.model_copy(update={"llm": BASE.llm.model_copy(update={"force_answer_tool": True})})
NO_FORCE = BASE.model_copy(update={"llm": BASE.llm.model_copy(update={"force_answer_tool": False})})
GOOD_ARGS = {"constraints": [{"parameter": "przeznaczenie", "status": "missing"}]}
BAD_ARGS = {"constraints": [{"parameter": "min_pbc", "status": "missing", "value": 1.0}]}
REQUEST = httpx.Request("POST", "https://api.anthropic.com/v1/messages")


def reply(*calls, text="", tokens=(10, 5), stop_reason="tool_use") -> AIMessage:
    """calls: (name, args) pairs. Their ids are t1, t2, ... in the order given."""
    return AIMessage(
        content=text,
        tool_calls=[
            {"name": n, "args": a, "id": f"t{i}", "type": "tool_call"} for i, (n, a) in enumerate(calls, 1)
        ],
        usage_metadata={"input_tokens": tokens[0], "output_tokens": tokens[1], "total_tokens": sum(tokens)},
        response_metadata={"stop_reason": stop_reason},
    )


class FakeChat:
    """Plays back replies (AIMessage or exception) and records what each call was given."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[tuple[list, list[str], str | None]] = []

    def bind_tools(self, tools, tool_choice=None):
        outer = self

        class Bound:
            def invoke(self, messages):
                outer.calls.append((list(messages), [t.name for t in tools], tool_choice))
                nxt = outer.replies.pop(0)
                if isinstance(nxt, Exception):
                    raise nxt
                return nxt

        return Bound()


RAN: list[str] = []


@tool
def szukaj(zapytanie: str) -> str:
    """Szukaj w uchwale."""
    RAN.append(zapytanie)
    return f"wynik: {zapytanie}"


@tool
def zepsute(x: str) -> str:
    """Narzędzie, które zawsze zgłasza wyjątek."""
    raise RuntimeError("boom")


@pytest.fixture(autouse=True)
def clear_ran():
    RAN.clear()


def run(model, max_tool_calls=5, tools=None, sleeps=None):
    sleeps = [] if sleeps is None else sleeps
    return tool_agent(
        "prompt", tools or [szukaj, zepsute], Extraction, CFG,
        max_tool_calls=max_tool_calls, model=model, sleep=sleeps.append,
    )  # fmt: skip


def tool_messages(messages):
    return [m for m in messages if isinstance(m, ToolMessage)]


def test_plain_path_two_tools_then_answer():
    model = FakeChat(
        reply(("szukaj", {"zapytanie": "a"}), tokens=(100, 10)),
        reply(("szukaj", {"zapytanie": "b"}), tokens=(150, 12)),
        reply(("odpowiedz", GOOD_ARGS), tokens=(200, 30)),
    )
    result, usage, messages = run(model)
    assert result == Extraction.model_validate(GOOD_ARGS)
    assert usage == Usage(input_tokens=450, output_tokens=52)  # all three steps
    assert RAN == ["a", "b"]
    assert isinstance(messages[0], HumanMessage) and messages[0].content == "prompt"
    assert [m.content for m in tool_messages(messages)[:2]] == ["wynik: a", "wynik: b"]
    # the model sees the tools and the extra answer tool, not forced while there is budget
    assert model.calls[0][1:] == (["szukaj", "zepsute", "odpowiedz"], None)


def test_several_tool_calls_in_one_reply_are_all_answered_and_counted():
    model = FakeChat(
        reply(("szukaj", {"zapytanie": "a"}), ("szukaj", {"zapytanie": "b"})),
        reply(("odpowiedz", GOOD_ARGS)),
    )
    _, _, messages = run(model, max_tool_calls=2)
    answers = tool_messages(messages)
    assert [m.tool_call_id for m in answers[:2]] == ["t1", "t2"]
    assert model.calls[1][2] == "odpowiedz"  # two calls used the whole budget of 2


def test_calls_over_the_limit_inside_one_reply_do_not_run():
    model = FakeChat(
        reply(*[("szukaj", {"zapytanie": str(i)}) for i in range(3)]),
        reply(("odpowiedz", GOOD_ARGS)),
    )
    _, _, messages = run(model, max_tool_calls=2)
    assert RAN == ["0", "1"]
    third = tool_messages(messages)[2]
    assert third.status == "error" and third.tool_call_id == "t3" and LIMIT_NOTE in third.content


def test_exception_in_a_tool_goes_back_as_an_error_message():
    model = FakeChat(reply(("zepsute", {"x": "1"})), reply(("odpowiedz", GOOD_ARGS)))
    result, _, messages = run(model)
    error = tool_messages(messages)[0]
    assert error.status == "error" and "boom" in error.content
    assert result is not None


def test_unknown_tool_is_an_error_message():
    model = FakeChat(reply(("nie_ma", {})), reply(("odpowiedz", GOOD_ARGS)))
    _, _, messages = run(model)
    assert tool_messages(messages)[0].status == "error" and "Nieznane" in tool_messages(messages)[0].content


def test_invalid_answer_is_sent_back_and_retried():
    model = FakeChat(
        reply(("odpowiedz", BAD_ARGS), tokens=(100, 10)),
        reply(("odpowiedz", GOOD_ARGS), tokens=(150, 8)),
    )
    result, usage, messages = run(model)
    assert result == Extraction.model_validate(GOOD_ARGS)
    assert usage == Usage(input_tokens=250, output_tokens=18)
    error = tool_messages(messages)[0]
    assert error.status == "error" and "missing" in error.content and error.tool_call_id == "t1"


def test_invalid_answers_every_time_raise_with_usage():
    n = CFG.llm.max_retries + 1
    model = FakeChat(*[reply(("odpowiedz", BAD_ARGS), tokens=(10, 1)) for _ in range(n)])
    with pytest.raises(LlmError) as info:
        run(model)
    assert info.value.usage == Usage(input_tokens=10 * n, output_tokens=n)


def test_answer_together_with_other_tools_ends_the_run():
    model = FakeChat(reply(("szukaj", {"zapytanie": "a"}), ("odpowiedz", GOOD_ARGS)))
    result, _, messages = run(model)
    assert result is not None and RAN == ["a"]  # the tool ran, the answer ended the loop
    assert len(model.calls) == 1 and len(tool_messages(messages)) == 2


def test_invalid_answer_with_other_tools_continues():
    model = FakeChat(
        reply(("szukaj", {"zapytanie": "a"}), ("odpowiedz", BAD_ARGS)), reply(("odpowiedz", GOOD_ARGS))
    )
    result, _, _ = run(model)
    assert result is not None and RAN == ["a"]


def test_exhausted_limit_forces_the_answer_and_keeps_all_tools():
    model = FakeChat(reply(("szukaj", {"zapytanie": "a"})), reply(("odpowiedz", GOOD_ARGS)))
    run(model, max_tool_calls=1)
    first, second = model.calls
    assert first[2] is None
    assert second[2] == "odpowiedz" and second[1] == ["szukaj", "zepsute", "odpowiedz"]


def test_forcing_switched_off_in_config_sends_only_the_message():
    model = FakeChat(reply(("szukaj", {"zapytanie": "a"})), reply(("odpowiedz", GOOD_ARGS)))
    _, _, messages = tool_agent(
        "prompt", [szukaj], Extraction, NO_FORCE, max_tool_calls=1, model=model, sleep=lambda s: None
    )
    assert [c[2] for c in model.calls] == [None, None]  # never forced, no refused call
    assert [m.content for m in messages if isinstance(m, HumanMessage)][-1] == LIMIT_NOTE


def test_config_default_matches_what_the_model_supports():
    assert BASE.llm.force_answer_tool is False  # claude-sonnet-5-5 refuses tool_choice (HTTP 400)


def test_zero_tool_budget_forces_the_answer_at_once():
    model = FakeChat(reply(("odpowiedz", GOOD_ARGS)))
    run(model, max_tool_calls=0)
    assert model.calls[0][2] == "odpowiedz"


def test_when_forcing_is_refused_a_message_asks_for_the_answer():
    refused = anthropic.BadRequestError(
        "thinking may not be enabled when tool_choice forces tool use",
        response=httpx.Response(400, request=REQUEST),
        body=None,
    )
    model = FakeChat(reply(("szukaj", {"zapytanie": "a"})), refused, reply(("odpowiedz", GOOD_ARGS)))
    result, _, messages = run(model, max_tool_calls=1)
    assert result is not None
    assert [c[2] for c in model.calls] == [None, "odpowiedz", None]  # forced, refused, not forced
    assert any(isinstance(m, HumanMessage) and m.content == LIMIT_NOTE for m in messages)


def test_tools_called_despite_the_limit_are_refused_and_cost_a_retry():
    model = FakeChat(
        reply(("szukaj", {"zapytanie": "a"})),
        reply(("szukaj", {"zapytanie": "b"})),  # forcing was ignored
        reply(("odpowiedz", GOOD_ARGS)),
    )
    run(model, max_tool_calls=1)
    assert RAN == ["a"]


def test_endless_tool_calls_after_the_limit_raise():
    n = CFG.llm.max_retries + 1
    model = FakeChat(
        reply(("szukaj", {"zapytanie": "a"})), *[reply(("szukaj", {"zapytanie": "b"})) for _ in range(n)]
    )
    with pytest.raises(LlmError):
        run(model, max_tool_calls=1)
    assert RAN == ["a"]


def test_text_only_reply_asks_for_the_tool_and_costs_a_retry():
    model = FakeChat(reply(text="Gotowe."), reply(("odpowiedz", GOOD_ARGS)))
    result, _, messages = run(model)
    assert result is not None
    contents = [m.content for m in messages]
    assert contents[1:3] == ["Gotowe.", "Zakończ wywołaniem narzędzia odpowiedz."]


def test_text_only_every_time_raises():
    model = FakeChat(*[reply(text="Gotowe.") for _ in range(CFG.llm.max_retries + 1)])
    with pytest.raises(LlmError, match="did not call odpowiedz"):
        run(model)


def test_truncated_reply_is_dropped_and_retried_shorter():
    cut = reply(("odpowiedz", {"constraints": []}), tokens=(100, 4096), stop_reason="max_tokens")
    model = FakeChat(cut, reply(("odpowiedz", GOOD_ARGS), tokens=(150, 8)))
    result, usage, messages = run(model)
    assert result is not None
    assert usage == Usage(input_tokens=250, output_tokens=4104)  # the cut-off reply cost tokens
    assert cut not in messages  # a tool call without a result must not stay in the history
    assert any(isinstance(m, HumanMessage) and "ucięta" in m.content for m in messages)


def test_api_errors_are_retried_inside_the_loop():
    rate = anthropic.RateLimitError("x", response=httpx.Response(429, request=REQUEST), body=None)
    model = FakeChat(rate, reply(("odpowiedz", GOOD_ARGS)))
    sleeps: list[float] = []
    result, _, _ = run(model, sleeps=sleeps)
    assert result is not None and sleeps == [1.0]


def test_non_retryable_api_error_raises():
    auth = anthropic.AuthenticationError("x", response=httpx.Response(401, request=REQUEST), body=None)
    with pytest.raises(LlmError):
        run(FakeChat(auth))
