"""Data contract shared by all strategies, the critic, the report and the benchmark."""

from datetime import datetime
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Parameter = Literal["przeznaczenie", "intensywnosc_max", "max_wysokosc", "min_pbc", "max_kondygnacje"]
PARAMETERS: tuple[Parameter, ...] = get_args(Parameter)
Status = Literal["verified", "inferred", "missing", "conflicting"]
Scope = Literal["ogolne", "szczegolowe"]
Strategy = Literal["B", "S"]
# What the critic found wrong: the quote is absent or not in the resolution, it does not show the value,
# an exception or a cross-reference was overlooked, two provisions conflict, or the unit is wrong.
FeedbackKind = Literal[
    "brak_cytatu",
    "cytat_nie_w_tekscie",
    "cytat_nie_potwierdza_wartosci",
    "pominiety_wyjatek",
    "konflikt",
    "jednostka",
]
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


def check_unique(constraints: list[Constraint]) -> list[Constraint]:
    """Every parameter at most once: a duplicate would be resolved silently by whoever reads the list."""
    seen: set[Parameter] = set()
    for constraint in constraints:
        if constraint.parameter in seen:
            raise ValueError(f"parameter {constraint.parameter} occurs more than once")
        seen.add(constraint.parameter)
    return constraints


class Extraction(BaseModel):
    constraints: list[Constraint]

    @model_validator(mode="after")
    def check_parameters(self) -> Extraction:
        check_unique(self.constraints)
        return self


class Feedback(BaseModel):
    """Critic's remark on a single parameter."""

    model_config = ConfigDict(extra="forbid")

    parameter: Parameter
    kind: FeedbackKind
    message: NonBlank


class Report(BaseModel):
    """Result for one terrain: the constraints before and after the critic, so that H2 can be counted.

    Strategy B has no critic: there `constraints_before_critic` is a copy of `constraints`. Leave B out
    when counting what the critic changed (H2), or it would show a critic that changes nothing."""

    model_config = ConfigDict(extra="forbid")

    case_id: NonBlank
    symbol: NonBlank
    constraints_before_critic: list[Constraint]
    constraints: list[Constraint]  # after the critic
    missing: list[Parameter]  # parameters without a value in `constraints`
    pum_per_1000m2: Annotated[float, Field(ge=0)] | None = None  # None when it cannot be calculated
    feedback: list[Feedback] = Field(default_factory=list)

    @model_validator(mode="after")
    def check_consistency(self) -> Report:
        check_unique(self.constraints_before_critic)
        check_unique(self.constraints)
        with_value = {c.parameter for c in self.constraints if c.status != "missing"}
        if len(set(self.missing)) != len(self.missing) or set(self.missing) != set(PARAMETERS) - with_value:
            raise ValueError("missing must list exactly the parameters without a value in constraints")
        return self


class RunTrace(BaseModel):
    """Cost and provenance of a single run, for the benchmark."""

    model_config = ConfigDict(extra="forbid")

    case_id: NonBlank
    run_id: NonBlank
    repetition: Annotated[int, Field(ge=1)]
    started_at: datetime
    strategy: Strategy
    model: NonBlank
    prompt_version: NonBlank
    input_tokens: Annotated[int, Field(ge=0)]
    output_tokens: Annotated[int, Field(ge=0)]
    duration_s: Annotated[float, Field(ge=0)]
    cost_usd: Annotated[float, Field(ge=0)]
