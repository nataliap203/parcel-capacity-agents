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
# an exception or a cross-reference was overlooked, two provisions conflict, the unit is wrong, or the
# quote comes from a paragraph that does not apply to this terrain (zly_paragraf).
FeedbackKind = Literal[
    "brak_cytatu",
    "cytat_nie_w_tekscie",
    "cytat_nie_potwierdza_wartosci",
    "pominiety_wyjatek",
    "konflikt",
    "jednostka",
    "zly_paragraf",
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
        # A share of the plot: above 100% is an extraction error (e.g. 250 for 25), so the model is asked to fix it.
        if self.parameter == "min_pbc" and self.value > 100:
            raise ValueError(f"min_pbc is a percentage and must be between 0 and 100, got {self.value:g}")
        return self


def check_unique[T: Constraint | CriticDecision](items: list[T]) -> list[T]:
    """Every parameter at most once: a duplicate would be resolved silently by whoever reads the list."""
    seen: set[Parameter] = set()
    for item in items:
        if item.parameter in seen:
            raise ValueError(f"parameter {item.parameter} occurs more than once")
        seen.add(item.parameter)
    return items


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


class SourcePick(BaseModel):
    """One entry of the Source agent's answer: a § (or one of its ustępy) worth reading."""

    model_config = ConfigDict(extra="forbid")

    paragraf: NonBlank  # "16" or "17a"
    ustep: NonBlank | None = None  # None = the whole §
    powod: NonBlank


class SourceSelection(BaseModel):
    """Answer of the Source agent."""

    model_config = ConfigDict(extra="forbid")

    picks: list[SourcePick]


class CriticDecision(BaseModel):
    """Critic's verdict on one parameter: the status it ends up with and, if it objects, what is wrong."""

    model_config = ConfigDict(extra="forbid")

    parameter: Parameter
    status: Status
    kind: FeedbackKind | None = None
    message: NonBlank | None = None  # required when kind is set

    @model_validator(mode="after")
    def check_message(self) -> CriticDecision:
        if self.kind is not None and self.message is None:
            raise ValueError(f"kind {self.kind} requires a message")
        return self


class CriticReview(BaseModel):
    """Answer of the critic: one decision per parameter, at most."""

    model_config = ConfigDict(extra="forbid")

    decisions: list[CriticDecision]

    @model_validator(mode="after")
    def check_parameters(self) -> CriticReview:
        check_unique(self.decisions)
        return self


class ReportText(BaseModel):
    """Answer of the Report agent."""

    model_config = ConfigDict(extra="forbid")

    podsumowanie: NonBlank
    do_sprawdzenia: list[NonBlank]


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
    podsumowanie: str | None = None  # from the Report agent
    do_sprawdzenia: list[str] = Field(default_factory=list)  # what a human should double-check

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
