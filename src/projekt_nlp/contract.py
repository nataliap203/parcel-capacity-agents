"""Data contract shared by all strategies, the critic, the report and the benchmark."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Parameter = Literal["przeznaczenie", "intensywnosc_max", "max_wysokosc", "min_pbc", "max_kondygnacje"]
Status = Literal["verified", "inferred", "missing", "conflicting"]
Scope = Literal["ogolne", "szczegolowe"]
Strategy = Literal["B", "S"]
NonBlank = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

# Units of the numeric parameters, as in labels.json. przeznaczenie has no unit (text value).
UNITS: dict[Parameter, str] = {
    "intensywnosc_max": "wskaznik",
    "max_wysokosc": "m",
    "min_pbc": "%",
    "max_kondygnacje": "kondygnacje",
}


class Constraint(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parameter: Parameter
    status: Status
    scope: Scope | None = None
    value: Annotated[float, Field(ge=0)] | None = None
    value_text: NonBlank | None = None
    quote: NonBlank | None = None
    section: NonBlank | None = None
    note: NonBlank | None = None

    @model_validator(mode="after")
    def check_consistency(self) -> Constraint:
        if self.status == "missing":
            if self.value is not None or self.value_text is not None:
                raise ValueError("a missing constraint must not have a value")
            return self

        if self.quote is None or self.section is None:
            raise ValueError(f"status {self.status} requires quote and section")
        if self.parameter == "przeznaczenie":
            if self.value_text is None or self.value is not None:
                raise ValueError("przeznaczenie needs value_text and no numeric value")
        elif self.value is None or self.value_text is not None:
            raise ValueError(
                f"{self.parameter} needs a numeric value in {UNITS[self.parameter]} and no value_text"
            )
        return self


class Extraction(BaseModel):
    constraints: list[Constraint]


class Feedback(BaseModel):
    """Critic's remark on a single parameter."""

    model_config = ConfigDict(extra="forbid")

    parameter: Parameter
    message: NonBlank


class Report(BaseModel):
    """Minimal report: the constraints after verification and the critic's remarks."""

    model_config = ConfigDict(extra="forbid")

    constraints: list[Constraint]
    feedback: list[Feedback] = Field(default_factory=list)


class RunTrace(BaseModel):
    """Cost and provenance of a single run, for the benchmark."""

    model_config = ConfigDict(extra="forbid")

    strategy: Strategy
    model: NonBlank
    prompt_version: NonBlank
    input_tokens: Annotated[int, Field(ge=0)]
    output_tokens: Annotated[int, Field(ge=0)]
    duration_s: Annotated[float, Field(ge=0)]
