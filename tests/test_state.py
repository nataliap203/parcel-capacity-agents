import json
from itertools import pairwise

from langgraph.graph import END, START, StateGraph

from projekt_nlp.agents.state import RunState, merge_usage_by_node, node_usage
from projekt_nlp.contract import Constraint, Feedback, SourcePick
from projekt_nlp.llm import Usage

START_STATE = {"case_id": "x", "symbol": "MW 1"}


def run_chain(*updates: dict) -> RunState:
    """A graph whose nodes a, b, c... each return the given update."""
    g = StateGraph(RunState)
    names = [chr(ord("a") + i) for i in range(len(updates))]
    for name, update in zip(names, updates, strict=True):
        g.add_node(name, lambda state, update=update: update)
    g.add_edge(START, names[0])
    for left, right in pairwise(names):
        g.add_edge(left, right)
    g.add_edge(names[-1], END)
    return RunState.model_validate(g.compile().invoke(START_STATE))


def missing(parameter):
    return Constraint(parameter=parameter, status="missing")


def test_defaults_are_not_shared_between_instances():
    a, b = RunState(case_id="x", symbol="MW 1"), RunState(case_id="x", symbol="MW 1")
    a.warnings.append("w")
    a.selected.append(SourcePick(paragraf="1", powod="p"))
    a.seed_sections.append(("16", "26"))
    assert b.warnings == [] and b.selected == [] and b.seed_sections == [] and b.usage == Usage()


def test_empty_state_is_small_and_has_no_resolution_text_field():
    state = RunState(case_id="125146__8214169", symbol="MW 5")
    assert len(json.dumps(state.model_dump(mode="json"))) < 1000
    assert {"text", "units", "fragments"}.isdisjoint(RunState.model_fields)


def test_seed_sections_keep_the_ustep():
    state = RunState(case_id="x", symbol="24 MW", seed_sections=[("2", None), ("16", "26")])
    assert RunState.model_validate_json(state.model_dump_json()).seed_sections == [("2", None), ("16", "26")]
    final = run_chain({"seed_sections": [("16", "26"), ("17a", None)]})
    assert final.seed_sections == [("16", "26"), ("17a", None)]


def test_warnings_from_every_node_are_kept():
    final = run_chain(
        {"warnings": ["źródła"]}, {"warnings": ["krytyk 1"]}, {"warnings": []}, {"warnings": ["raport"]}
    )
    assert final.warnings == ["źródła", "krytyk 1", "raport"]


def test_feedback_of_both_critic_stages_is_kept():
    first = Feedback(parameter="min_pbc", kind="cytat_nie_w_tekscie", message="a")
    second = Feedback(parameter="max_wysokosc", kind="pominiety_wyjatek", message="b")
    final = run_chain({"feedback": [first]}, {"feedback": [second]})
    assert final.feedback == [first, second]


def test_reviewed_and_after_code_check_are_overwritten_and_kept_apart():
    stage1 = [missing("min_pbc")]
    final = run_chain(
        {"extracted": [missing("min_pbc"), missing("max_wysokosc")]},
        {"after_code_check": stage1, "reviewed": stage1},
        {"reviewed": [missing("max_wysokosc")]},
    )
    assert final.after_code_check == stage1  # the state after stage 1 survives stage 2 (H2)
    assert [c.parameter for c in final.reviewed] == ["max_wysokosc"]  # overwritten, as intended
    assert len(final.extracted) == 2


def test_usage_is_summed_across_nodes():
    final = run_chain(
        {"usage": Usage(input_tokens=100, output_tokens=10)},
        {"usage": Usage(input_tokens=50, output_tokens=5)},
    )
    assert final.usage == Usage(input_tokens=150, output_tokens=15)


def test_usage_by_node_gives_the_cost_of_each_agent():
    final = run_chain(
        node_usage("zrodla", Usage(input_tokens=100, output_tokens=10)),
        node_usage("ekstrakcja", Usage(input_tokens=500, output_tokens=50)),
        node_usage("krytyk", Usage(input_tokens=300, output_tokens=30)),
    )
    assert set(final.usage_by_node) == {"zrodla", "ekstrakcja", "krytyk"}
    assert final.usage_by_node["ekstrakcja"] == Usage(input_tokens=500, output_tokens=50)
    assert final.usage == Usage(input_tokens=900, output_tokens=90)
    total = sum(final.usage_by_node.values(), Usage())
    assert total == final.usage  # the breakdown adds up to the total


def test_a_node_that_runs_twice_has_its_usage_summed():
    merged = merge_usage_by_node(
        {"ekstrakcja": Usage(input_tokens=500, output_tokens=50)},
        {"ekstrakcja": Usage(input_tokens=400, output_tokens=40), "krytyk": Usage(input_tokens=1)},
    )
    assert merged["ekstrakcja"] == Usage(input_tokens=900, output_tokens=90)
    assert merged["krytyk"] == Usage(input_tokens=1)
