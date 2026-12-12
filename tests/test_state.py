import json

from langgraph.graph import END, START, StateGraph

from projekt_nlp.agents.state import RunState
from projekt_nlp.contract import SourcePick
from projekt_nlp.llm import Usage


def test_defaults_are_not_shared_between_instances():
    a, b = RunState(case_id="x", symbol="MW 1"), RunState(case_id="x", symbol="MW 1")
    a.warnings.append("w")
    a.selected.append(SourcePick(paragraf="1", powod="p"))
    assert b.warnings == [] and b.selected == [] and b.usage == Usage()


def test_empty_state_is_small_and_has_no_resolution_text_field():
    state = RunState(case_id="125146__8214169", symbol="MW 5")
    assert len(json.dumps(state.model_dump(mode="json"))) < 1000
    assert {"text", "units", "fragments"}.isdisjoint(RunState.model_fields)


def test_usage_is_summed_across_nodes():
    def node(tokens_in: int, tokens_out: int):
        return lambda state: {"usage": Usage(input_tokens=tokens_in, output_tokens=tokens_out)}

    g = StateGraph(RunState)
    g.add_node("a", node(100, 10))
    g.add_node("b", node(50, 5))
    g.add_edge(START, "a")
    g.add_edge("a", "b")
    g.add_edge("b", END)
    final = RunState.model_validate(g.compile().invoke({"case_id": "x", "symbol": "MW 1"}))
    assert final.usage == Usage(input_tokens=150, output_tokens=15)


def test_other_fields_are_overwritten_not_appended():
    g = StateGraph(RunState)
    g.add_node("a", lambda state: {"warnings": ["a"]})
    g.add_node("b", lambda state: {"warnings": ["b"]})
    g.add_edge(START, "a")
    g.add_edge("a", "b")
    g.add_edge("b", END)
    final = RunState.model_validate(g.compile().invoke({"case_id": "x", "symbol": "MW 1"}))
    assert final.warnings == ["b"]
