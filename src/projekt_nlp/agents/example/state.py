"""State shared by extract and check in the example graph."""

import operator
from typing import Annotated

from pydantic import BaseModel, Field

from projekt_nlp.contract import Constraint, Parameter


class RunState(BaseModel):
    text: str
    extracted: Annotated[list[Constraint], operator.add] = Field(default_factory=list)
    tokens: Annotated[int, operator.add] = 0
    reviewed: list[Constraint] = Field(default_factory=list)
    feedback: dict[Parameter, str] = Field(default_factory=dict)
    iteration: int = 0
