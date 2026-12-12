"""Compare extracted constraints with labels.json: one row per parameter, then precision and recall.

All five parameters are critical for H1 (a wrong or missing one makes the screening of a parcel
unreliable), so there is no separate split into critical and other parameters.

Per parameter, "has a value" means a status other than `missing`:
- TP: the agent gave a value, and both the value and the § agree with the label,
- FP: the agent gave a value that is not a TP: wrong value, wrong §, or a value where the label says `missing`,
- FN: the label has a value that the agent did not get as a TP: `missing`, wrong value or wrong §.
A wrong value is therefore both an FP and an FN. precision = TP / (TP + FP), recall = TP / (TP + FN).

The strict variant above is the main metric. `compare(..., require_section=False)` gives the second one,
which looks at the value only: the § in the labels was written by a model and nobody has checked it, so
an answer with the right value and a differently written § may be a mistake of the label, not of the agent.
Comparing the two shows how many errors are wrong numbers and how many only wrong §.

`status_ok` of max_kondygnacje deserves its own report (`rates(rows, "max_kondygnacje")`): in 15 of 20
terrains the right answer is "missing", so it shows whether the agent invents values, which precision
and recall do not see (a correct `missing` is neither TP, FP nor FN).
"""

import math
import re
from dataclasses import dataclass

from projekt_nlp.contract import PARAMETERS, Constraint, Parameter
from projekt_nlp.tools.verify import normalize

SECTION = re.compile(r"§\s*(\d+[a-z]?)(?:\s*ust\.\s*(\d+))?")
RATE_COLUMNS = ("wartosc_ok", "status_ok", "paragraf_ok", "zgodne_z_miastem")


@dataclass(frozen=True)
class Row:
    parametr: Parameter
    wartosc_ok: bool  # the value is the one in the label (both absent counts as equal)
    status_ok: bool  # both give a value or both say `missing` (verified/inferred/conflicting are alike)
    paragraf_ok: bool  # same § (and ustęp, when the label gives one)
    zgodne_z_miastem: bool  # the value agrees with the one in the city's data
    sporny_teren: (
        bool  # the city and the resolution give different numbers for some parameter of this terrain
    )
    sporny_parametr: bool  # ... for this parameter (numbers only; przeznaczenie is a text category)
    tp: bool
    fp: bool
    fn: bool


@dataclass(frozen=True)
class Score:
    precision: float | None  # None when the denominator is 0
    recall: float | None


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


def is_contested(labels: dict) -> bool:
    """The city and the resolution both give a number for some parameter, and the numbers differ.
    (A number only in the resolution, e.g. kondygnacje, is not a dispute.)"""
    return any(_contested_parameter(labels, parameter) for parameter in PARAMETERS)


def _contested_parameter(labels: dict, parameter: Parameter) -> bool:
    city, label = labels["miasto"][parameter], labels["z_uchwaly"][parameter]["value"]
    return city is not None and label is not None and not _same_value(city, label)


def compare(constraints: list[Constraint], labels: dict, require_section: bool = True) -> list[Row]:
    """One row per parameter. A parameter the answer leaves out counts as `missing`.
    Two constraints for one parameter are an error, not something to resolve silently.
    With `require_section=False` a TP needs the right value only, not the right § (see the module docstring)."""
    answer: dict[Parameter, Constraint] = {}
    for constraint in constraints:
        if constraint.parameter in answer:
            raise ValueError(f"parameter {constraint.parameter} occurs more than once")
        answer[constraint.parameter] = constraint

    contested = is_contested(labels)
    rows = []
    for parameter in PARAMETERS:
        predicted = answer.get(parameter) or Constraint(parameter=parameter, status="missing")
        label = labels["z_uchwaly"][parameter]
        expected = label["value"] if label["value"] is not None else label["value_text"]

        wartosc_ok = _same_value(_value(predicted), expected)
        paragraf_ok = _same_section(predicted.section, label["section"])
        gave_value = predicted.status != "missing"
        label_has_value = label["status"] != "missing"
        tp = gave_value and label_has_value and wartosc_ok and (paragraf_ok or not require_section)
        rows.append(
            Row(
                parametr=parameter,
                wartosc_ok=wartosc_ok,
                status_ok=gave_value == label_has_value,
                paragraf_ok=paragraf_ok,
                zgodne_z_miastem=_same_as_city(_value(predicted), labels["miasto"][parameter]),
                sporny_teren=contested,
                sporny_parametr=_contested_parameter(labels, parameter),
                tp=tp,
                fp=gave_value and not tp,
                fn=label_has_value and not tp,
            )
        )
    return rows


def rates(rows: list[Row], parametr: Parameter | None = None) -> dict[str, float]:
    """Share of rows with True, per column; for one parameter when `parametr` is given."""
    if parametr is not None:
        rows = [row for row in rows if row.parametr == parametr]
    return {column: sum(getattr(row, column) for row in rows) / len(rows) for column in RATE_COLUMNS}


def precision_recall(rows: list[Row]) -> dict[str, Score]:
    """Precision and recall per parameter and for all of them together ("wszystkie")."""

    def score(selected: list[Row]) -> Score:
        tp, fp, fn = (sum(getattr(row, flag) for row in selected) for flag in ("tp", "fp", "fn"))
        return Score(tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None)

    result = {
        parameter: score([row for row in rows if row.parametr == parameter]) for parameter in PARAMETERS
    }
    result["wszystkie"] = score(rows)
    return result
