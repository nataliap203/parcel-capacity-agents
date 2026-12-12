"""State shared by the nodes of the S graph (sources, extraction, critic, report).

LangSmith stores the state at every node, so it must stay small: it never holds the full resolution
(up to 3.4 MB). The text and the parser's units live in a cache keyed by `case_id` and the nodes look
them up there.

A field without a reducer is overwritten by every write. Fields that several nodes write to have a
reducer, and such a node returns only what is NEW (its own warnings, its own usage)."""

from operator import add
from typing import Annotated

from pydantic import BaseModel, Field

from projekt_nlp.contract import Constraint, Feedback, Report, SourcePick
from projekt_nlp.llm import Usage

# Exact key of one unit of the resolution: (§ number, ustęp). Here ustep None is the unit of the § that
# stands outside any ustęp (its lead-in), NOT "the whole §" as in SourcePick.
UnitKey = tuple[str, str | None]


def merge_usage_by_node(left: dict[str, Usage], right: dict[str, Usage]) -> dict[str, Usage]:
    """Combine two per-node dicts; a node that appears in both (it ran twice) has its usage summed."""
    merged = dict(left)
    for node, usage in right.items():
        merged[node] = merged[node] + usage if node in merged else usage
    return merged


def node_usage(node: str, usage: Usage) -> dict:
    """The state update for the tokens a node spent: the total and the per-node breakdown."""
    return {"usage": usage, "usage_by_node": {node: usage}}


class RunState(BaseModel):
    case_id: str
    symbol: str
    # The units retrieval chose, exact to the ustęp: for 24 MW only ("16", "26"), not all of § 16 (34 ustępy
    # of other terrains). Storing just "16" would bring them all back when the units are rebuilt.
    seed_sections: list[UnitKey] = Field(default_factory=list)
    selected: list[SourcePick] = Field(default_factory=list)  # the Source agent's choice
    fragments_text: str = ""  # what the extraction agent gets
    extracted: list[Constraint] = Field(default_factory=list)  # before the critic
    after_code_check: list[Constraint] = Field(
        default_factory=list
    )  # after critic stage 1, before stage 2 (H2)
    reviewed: list[Constraint] = Field(default_factory=list)  # after the critic
    feedback: Annotated[list[Feedback], add] = Field(default_factory=list)  # both critic stages write
    podsumowanie: str | None = None
    do_sprawdzenia: list[str] = Field(default_factory=list)
    # Source agent, both critic stages and Report agent write warnings, e.g. "symbol not found".
    warnings: Annotated[list[str], add] = Field(default_factory=list)
    # Reducers: a node returns the usage of its own calls and LangGraph adds it to the total.
    usage: Annotated[Usage, add] = Field(default_factory=Usage)
    usage_by_node: Annotated[dict[str, Usage], merge_usage_by_node] = Field(default_factory=dict)
    report: Report | None = None
