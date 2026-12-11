"""State shared by extract and check in the example graph."""

import operator
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Parameter = Literal["przeznaczenie", "max_wysokosc", "intensywnosc_max", "max_pow_zabudowy", "min_pbc"]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
UNITS: dict[Parameter, str] = {
    "max_wysokosc": "m",
    "intensywnosc_max": "wskaznik",
    "max_pow_zabudowy": "%",
    "min_pbc": "%",
}


class Constraint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameter: Parameter
    value: Annotated[float, Field(ge=0)] | NonBlank
    quote: NonBlank
    section: NonBlank

    @model_validator(mode="after")
    def check_value_type(self) -> Constraint:
        if self.parameter in UNITS and not isinstance(self.value, float):
            raise ValueError(f"{self.parameter} needs a numeric value in {UNITS[self.parameter]}")
        if self.parameter == "przeznaczenie" and not isinstance(self.value, str):
            raise ValueError("przeznaczenie needs a text value")
        return self


class Extraction(BaseModel):
    constraints: list[Constraint]


class RunState(BaseModel):
    text: str
    extracted: Annotated[list[Constraint], operator.add] = Field(default_factory=list)
    tokens: Annotated[int, operator.add] = 0
    reviewed: list[Constraint] = Field(default_factory=list)
    feedback: dict[Parameter, str] = Field(default_factory=dict)
    iteration: int = 0
