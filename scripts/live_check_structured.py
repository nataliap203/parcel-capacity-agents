"""LIVE CHECK, COSTS MONEY: structured() with the real API on the Extraction schema.

Two calls, about 0.02 USD together:
  1. empty text      -> does the API accept the JSON schema, does the answer validate (expect all `missing`),
  2. the SAMPLE_TEXT -> are value (with a dot), quote and section filled in, and is the quote in the text.

Nothing is sent without --yes. Run:
    uv run python scripts/live_check_structured.py          # prints the estimate only
    uv run python scripts/live_check_structured.py --yes    # makes the 2 real calls
"""

import argparse
import os
import sys

# Group the traces of these checks in their own LangSmith project (set before the tracer is created).
# os.environ.setdefault("LANGSMITH_PROJECT", "live-checks")

from langchain_core.tracers.langchain import wait_for_all_tracers
from langsmith import traceable

from projekt_nlp.agents.example.graph import SAMPLE_TEXT
from projekt_nlp.config import load_config
from projekt_nlp.contract import Extraction
from projekt_nlp.llm import LlmError, Usage, structured
from projekt_nlp.prompts import render_prompt
from projekt_nlp.tools.verify import verify_constraint

# Rough upper bound per call: rules + schema ~3k tokens in (+ the text), answer ~0.6k tokens out.
EST_IN, EST_OUT = 4_000, 600


def show(label: str, result: Extraction, usage: Usage, text: str, cost: float) -> None:
    print(f"\n=== {label} ===")
    for c in result.constraints:
        value = c.value if c.value is not None else c.value_text
        line = f"{c.parameter:<18} {c.status:<10} {value!s:<30} {c.section or '-'}"
        if c.status != "missing" and c.quote:
            check = verify_constraint(c, text)
            line += f"  quote_in_text={check.in_text} has_value={check.has_value}"
        print(line)
    print(f"tokens in/out: {usage.input_tokens}/{usage.output_tokens}  cost: {cost:.4f} USD")


@traceable(name="live_check_structured", run_type="chain", tags=["live-check"])
def run(cfg) -> float:
    total = 0.0
    for label, text in (("1. empty text", ""), ("2. SAMPLE_TEXT", SAMPLE_TEXT)):
        prompt = render_prompt("ekstrakcja", cfg.prompt_version, symbol="1MW", tekst=text)
        try:
            result, usage = structured(prompt, Extraction, cfg)
        except LlmError as exc:
            cost = cfg.model.cost_usd(exc.usage.input_tokens, exc.usage.output_tokens)
            print(
                f"\n=== {label} FAILED: {exc}\ntokens in/out: {exc.usage.input_tokens}/{exc.usage.output_tokens}  cost: {cost:.4f} USD"
            )
            total += cost
            continue
        cost = cfg.model.cost_usd(usage.input_tokens, usage.output_tokens)
        show(label, result, usage, text, cost)
        total += cost
    return total


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--yes", action="store_true", help="really call the API (it costs money)")
    args = parser.parse_args()
    cfg = load_config()

    estimate = 2 * cfg.model.cost_usd(EST_IN, EST_OUT)
    print(f"model: {cfg.model.name}, prompt: {cfg.prompt_version}")
    print(f"2 calls, estimated at most {estimate:.3f} USD")
    if not args.yes:
        print("Dry run: nothing was sent. Add --yes to make the real calls.")
        return
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ANTHROPIC_API_KEY is not set (see .env.example)")

    try:
        total = run(cfg)
    finally:
        wait_for_all_tracers()  # flush the traces before the process ends
    print(f"\nTotal: {total:.4f} USD. Traces: LangSmith'")


if __name__ == "__main__":
    main()
