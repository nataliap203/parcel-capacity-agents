"""State shared by the nodes of the S graph (sources, extraction, critic, report).

LangSmith stores the state at every node, so it must stay small: it never holds the full resolution
(up to 3.4 MB). The text and the parser's units live in a cache keyed by `case_id` and the nodes look
them up there."""

from operator import add
from typing import Annotated

from pydantic import BaseModel, Field

from projekt_nlp.contract import Constraint, Feedback, Report, SourcePick
from projekt_nlp.llm import Usage


class RunState(BaseModel):
    case_id: str
    symbol: str
    seed_sections: list[str] = Field(default_factory=list)  # § numbers chosen by retrieval ("16", "17a")
    selected: list[SourcePick] = Field(default_factory=list)  # the Source agent's choice
    fragments_text: str = ""  # what the extraction agent gets
    extracted: list[Constraint] = Field(default_factory=list)  # before the critic
    reviewed: list[Constraint] = Field(default_factory=list)  # after the critic
    feedback: list[Feedback] = Field(default_factory=list)
    podsumowanie: str | None = None
    do_sprawdzenia: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)  # e.g. "symbol not found in the resolution"
    # Reducer: a node returns the usage of its own calls and LangGraph adds it to the total.
    usage: Annotated[Usage, add] = Field(default_factory=Usage)
    report: Report | None = None
