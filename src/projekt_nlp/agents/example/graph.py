"""Extract, check and correct planning constraints on a sample paragraph."""

import argparse
import re

from langchain_anthropic import ChatAnthropic
from langchain_core.tracers.langchain import wait_for_all_tracers
from langgraph.graph import END, START, StateGraph

from projekt_nlp.agents.example.state import RunState
from projekt_nlp.config import Config, load_config
from projekt_nlp.contract import UNITS, Extraction

SAMPLE_TEXT = """\
§ 12. 1. Dla terenu oznaczonego na rysunku planu symbolem 1MW ustala się przeznaczenie
pod zabudowę mieszkaniową wielorodzinną.
2. Dla terenu, o którym mowa w ust. 1, ustala się:
1) maksymalną wysokość zabudowy: 25 m;
2) maksymalną intensywność zabudowy: 2,5;
3) maksymalną liczbę kondygnacji nadziemnych: 8;
4) minimalny udział powierzchni biologicznie czynnej: 25% powierzchni działki budowlanej.
"""

PROMPT = """Jesteś ekspertem od miejscowych planów zagospodarowania przestrzennego.
Wyodrębnij z poniższego fragmentu uchwały wszystkie parametry planistyczne dla strefy 1MW.
Dla każdego parametru podaj dosłowny cytat (quote) i odwołanie do paragrafu (section),
np. "§ 12 ust. 2 pkt 1". Dla przeznaczenia wypełnij value_text (opis), dla pozostałych parametrów value (liczba).
PBC podawaj w %, wysokość w m, intensywność jako wskaźnik, kondygnacje jako liczbę.
Parametry: przeznaczenie, intensywnosc_max, max_wysokosc, min_pbc, max_kondygnacje.
Status: verified, gdy wartość wprost wynika z cytatu; missing, gdy tekst jej nie podaje (wtedy bez value, value_text, quote i section).
Pole scope: ogolne albo szczegolowe.

{text}"""

FEEDBACK_PROMPT = """

Krytyk odrzucił poprzednią odpowiedź. Popraw wskazane parametry, cytując uchwałę dosłownie:
{items}"""


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def build_graph(cfg: Config, break_quote: bool = False):
    model = None

    # Nodes read shared state and return updates for LangGraph to merge.
    def extract(state: RunState) -> dict:
        nonlocal model
        if model is None:
            model = ChatAnthropic(
                model=cfg.model.name.removeprefix("anthropic:"),
                max_tokens=cfg.model.max_tokens,
                temperature=cfg.model.temperature,
            ).with_structured_output(Extraction, method="json_schema", include_raw=True)
        prompt = PROMPT.format(text=state.text)
        if state.feedback:
            items = "\n".join(f"- {parameter}: {evidence}" for parameter, evidence in state.feedback.items())
            prompt += FEEDBACK_PROMPT.format(items=items)

        out = model.invoke(prompt)
        if out["parsing_error"]:
            raise out["parsing_error"]
        constraints = out["parsed"].constraints

        if break_quote and state.iteration == 0 and constraints:
            constraints[0] = constraints[0].model_copy(update={"quote": "cytat, którego nie ma w uchwale"})

        usage = out["raw"].usage_metadata or {}
        tokens = usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
        return {"extracted": constraints, "tokens": tokens}

    # Check each quote against the sample after normalizing whitespace.
    def check(state: RunState) -> dict:
        # `extracted` holds every pass (append-only), so the latest answer per parameter wins.
        latest = {constraint.parameter: constraint for constraint in state.extracted}
        text = _norm(state.text)
        reviewed, feedback = [], {}
        for parameter, constraint in latest.items():
            if constraint.status == "missing" or _norm(constraint.quote) in text:
                reviewed.append(constraint)
            else:
                feedback[parameter] = f"cytat nie występuje w uchwale: {constraint.quote!r}"
        return {"reviewed": reviewed, "feedback": feedback, "iteration": state.iteration + 1}

    # Give the extractor the critic's feedback while the retry budget lasts.
    def route(state: RunState) -> str:
        if state.feedback and state.iteration <= cfg.max_critic_iterations:
            return "extract"
        return END

    g = StateGraph(RunState)
    g.add_node("extract", extract)
    g.add_node("check", check)
    g.add_edge(START, "extract")
    g.add_edge("extract", "check")
    g.add_conditional_edges("check", route, ["extract", END])

    return g.compile()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--break-quote", action="store_true", help="Corrupt a quote to demonstrate the loop.")
    parser.add_argument("--mermaid", action="store_true", help="Print the graph without using the model.")
    args = parser.parse_args()
    cfg = load_config()
    graph = build_graph(cfg, break_quote=args.break_quote)

    if args.mermaid:
        print(graph.get_graph().draw_mermaid())
        return

    config = {"run_name": "example", "recursion_limit": 3 * (cfg.max_critic_iterations + 1)}
    # Updates show the nodes' writes. The last values event contains the final state.
    final: dict = {}
    try:
        for mode, chunk in graph.stream({"text": SAMPLE_TEXT}, config, stream_mode=["updates", "values"]):
            if mode == "updates":
                for node, update in chunk.items():
                    print(f"[{node}] wrote: {', '.join(sorted(update))}")
            else:
                final = chunk
    finally:
        wait_for_all_tracers()

    state = RunState.model_validate(final)
    print()
    for constraint in state.reviewed:
        unit = UNITS.get(constraint.parameter, "")
        value = constraint.value if constraint.value is not None else constraint.value_text
        print(
            f"{constraint.parameter:<18} {value!s:>8} {unit:<12} {constraint.status:<10} {constraint.section}"
        )
    print(f"\nCritic passes: {state.iteration}, open feedback: {len(state.feedback)}, tokens: {state.tokens}")


if __name__ == "__main__":
    main()
