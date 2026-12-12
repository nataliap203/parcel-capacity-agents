"""Compare extracted constraints with labels.json: one row per parameter."""

import math
import re
from dataclasses import dataclass, fields
from typing import get_args

from projekt_nlp.contract import Constraint, Parameter
from projekt_nlp.tools.verify import normalize

SECTION = re.compile(r"§\s*(\d+[a-z]?)(?:\s*ust\.\s*(\d+))?")
PARAMETERS: tuple[Parameter, ...] = get_args(Parameter)


@dataclass(frozen=True)
class Row:
    parametr: Parameter
    wartosc_ok: bool  # the value is the one in the label (both absent counts as equal)
    status_ok: bool  # same status as in the label
    paragraf_ok: bool  # same § (and ustęp, when the label gives one)
    zgodne_z_miastem: bool  # the value agrees with the one in the city's data


def _value(constraint: Constraint) -> float | str | None:
    return constraint.value if constraint.value is not None else constraint.value_text


def _stems(text: str) -> set[str]:
    # Words of 4+ letters cut to 5: "wielorodzinna" = "wielorodzinne", "zab." and "dop." are dropped.
    return {word[:5] for word in re.findall(r"\w+", normalize(text)) if len(word) >= 4}


def _same_text(a: str, b: str) -> bool:
    a, b = normalize(a), normalize(b)
    return a in b or b in a


def _same_value(predicted: float | str | None, expected: float | str | None) -> bool:
    if predicted is None or expected is None:
        return predicted is expected
    if isinstance(predicted, str) and isinstance(expected, str):
        return _same_text(predicted, expected)
    if isinstance(predicted, str) or isinstance(expected, str):
        return False
    return math.isclose(predicted, expected, abs_tol=1e-9)


def _same_section(predicted: str | None, expected: str | None) -> bool:
    if predicted is None or expected is None:
        return predicted is expected
    p, e = SECTION.search(predicted), SECTION.search(expected)
    if p is None or e is None:
        return False
    return p.group(1) == e.group(1) and (e.group(2) is None or p.group(2) == e.group(2))


def _same_as_city(predicted: float | str | None, city: float | str | None) -> bool:
    """The city's przeznaczenie is a short category ("zabudowa wielorodzinna"), so every word of it
    must occur in the predicted text instead of being equal to it."""
    if isinstance(predicted, str) and isinstance(city, str):
        return _stems(city) <= _stems(predicted)
    return _same_value(predicted, city)


def compare(constraints: list[Constraint], labels: dict) -> list[Row]:
    """One row per parameter. A parameter the answer leaves out counts as `missing`."""
    answer = {constraint.parameter: constraint for constraint in constraints}
    rows = []
    for parameter in PARAMETERS:
        predicted = answer.get(parameter) or Constraint(parameter=parameter, status="missing")
        label = labels["z_uchwaly"][parameter]
        expected = label["value"] if label["value"] is not None else label["value_text"]
        rows.append(
            Row(
                parametr=parameter,
                wartosc_ok=_same_value(_value(predicted), expected),
                status_ok=predicted.status == label["status"],
                paragraf_ok=_same_section(predicted.section, label["section"]),
                zgodne_z_miastem=_same_as_city(_value(predicted), labels["miasto"][parameter]),
            )
        )
    return rows


def rates(rows: list[Row]) -> dict[str, float]:
    """Share of rows with True, per column."""
    columns = [field.name for field in fields(Row) if field.name != "parametr"]
    return {column: sum(getattr(row, column) for row in rows) / len(rows) for column in columns}
