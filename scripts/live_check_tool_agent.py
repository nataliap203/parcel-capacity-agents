"""LIVE CHECK, COSTS MONEY: tool_agent() with the real API on one case.

Does the model call the tools, does it end with `odpowiedz`, and how does it react to the message
"Limit narzędzi wyczerpany"? Are its quotes in the resolution?

Nothing is sent without --yes. Run:
    uv run python scripts/live_check_tool_agent.py                       # estimate only
    uv run python scripts/live_check_tool_agent.py --yes                 # 2 tool calls, only `paragraf`
    uv run python scripts/live_check_tool_agent.py --yes --max-tool-calls 10
    uv run python scripts/live_check_tool_agent.py --yes --tools all     # znajdz_teren + szukaj + paragraf

Cost grows quickly: the whole conversation is sent again at every step and one tool result can be
8000 characters (~2.7k tokens). The estimate below is an upper bound.
"""

import argparse
import os
import sys

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tracers.langchain import wait_for_all_tracers
from langsmith import traceable

from projekt_nlp.config import load_config
from projekt_nlp.contract import Extraction
from projekt_nlp.llm import LlmError, tool_agent
from projekt_nlp.prompts import render_prompt
from projekt_nlp.tools.plan_tools import make_tools, plan_index
from projekt_nlp.tools.verify import verify_constraint

CHARS_PER_TOKEN = 3.0  # rough estimate for Polish legal text
BASE_IN, STEP_OUT, ANSWER_OUT = 3_000, 300, 700


def estimate_tokens(max_tool_calls: int, output_chars: int) -> tuple[int, int]:
    """Upper bound of (input, output) tokens when every call returns the longest possible output."""
    per_call = int(output_chars / CHARS_PER_TOKEN)
    steps = max_tool_calls + 1
    tokens_in = steps * BASE_IN + per_call * steps * max_tool_calls // 2 + per_call * max_tool_calls
    return tokens_in, steps * STEP_OUT + ANSWER_OUT


def short(text: object, limit: int = 160) -> str:
    text = str(text).replace("\n", " ")
    return text if len(text) <= limit else text[:limit] + "…"


def print_conversation(messages) -> None:
    print("\n--- conversation ---")
    for i, message in enumerate(messages):
        if isinstance(message, HumanMessage):
            print(f"[{i}] HUMAN: {short(message.content)}")
        elif isinstance(message, AIMessage):
            if message.content:
                print(f"[{i}] AI text: {short(message.content)}")
            for call in message.tool_calls:
                print(f"[{i}] AI calls {call['name']}({short(call['args'], 100)})")
        elif isinstance(message, ToolMessage):
            print(
                f"[{i}] TOOL {message.name} status={message.status} chars={len(str(message.content))}: {short(message.content, 80)}"
            )


@traceable(name="live_check_tool_agent", run_type="chain", tags=["live-check"])
def run(cfg, case_id: str, tools_mode: str, max_tool_calls: int):
    idx = plan_index(case_id)
    tools = make_tools(idx, cfg)
    if tools_mode == "paragraf":
        tools = [t for t in tools if t.name == "paragraf"]
    prompt = render_prompt(
        "baseline", cfg.prompt_version, symbol=idx.case.symbol, max_tool_calls=max_tool_calls
    )
    print(
        f"case: {case_id}, symbol: {idx.case.symbol}, tools: {[t.name for t in tools]}, limit: {max_tool_calls}"
    )
    try:
        result, usage, messages = tool_agent(prompt, tools, Extraction, cfg, max_tool_calls=max_tool_calls)
    except LlmError as exc:
        cost = cfg.model.cost_usd(exc.usage.input_tokens, exc.usage.output_tokens)
        print(
            f"\nFAILED: {exc}\ntokens in/out: {exc.usage.input_tokens}/{exc.usage.output_tokens}  cost: {cost:.4f} USD"
        )
        return

    print_conversation(messages)
    calls = [
        c for m in messages if isinstance(m, AIMessage) for c in m.tool_calls if c["name"] != "odpowiedz"
    ]
    print(f"\n--- result ---\ntool calls made: {len(calls)} of {max_tool_calls}")
    for c in result.constraints:
        value = c.value if c.value is not None else c.value_text
        line = f"{c.parameter:<18} {c.status:<10} {value!s:<30} {c.section or '-'}"
        if c.status != "missing" and c.quote:
            check = verify_constraint(c, idx.joined_text)
            line += f"  quote_in_text={check.in_text} has_value={check.has_value}"
        print(line)
    cost = cfg.model.cost_usd(usage.input_tokens, usage.output_tokens)
    print(f"tokens in/out: {usage.input_tokens}/{usage.output_tokens}  cost: {cost:.4f} USD")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--yes", action="store_true", help="really call the API (it costs money)")
    parser.add_argument("--case", default="125401__8213873")
    parser.add_argument("--max-tool-calls", type=int, default=2)
    parser.add_argument("--tools", choices=["paragraf", "all"], default="paragraf")
    args = parser.parse_args()
    cfg = load_config()

    tokens_in, tokens_out = estimate_tokens(args.max_tool_calls, cfg.narzedzia.max_tool_output_chars)
    print(f"model: {cfg.model.name}, prompt: {cfg.prompt_version}")
    print(
        f"estimated at most {tokens_in:,} tokens in, {tokens_out:,} out = "
        f"{cfg.model.cost_usd(tokens_in, tokens_out):.3f} USD"
    )
    if not args.yes:
        print("Dry run: nothing was sent. Add --yes to make the real calls.")
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set (see .env.example)")

    try:
        run(cfg, args.case, args.tools, args.max_tool_calls)
    finally:
        wait_for_all_tracers()  # flush the traces before the process ends
    print("\nTraces: LangSmith'")


if __name__ == "__main__":
    main()
