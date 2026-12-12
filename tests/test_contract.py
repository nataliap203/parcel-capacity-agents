import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from projekt_nlp.contract import UNITS, Constraint, Feedback, Report, RunTrace

LABELS = sorted(Path(__file__).parents[1].glob("dataset/tereny/*/labels.json"))


def numeric(**kw):
    base = {
        "parameter": "max_wysokosc",
        "status": "verified",
        "value": 15.0,
        "quote": "15 m",
        "section": "§ 1",
    }
    return Constraint(**{**base, **kw})


def test_valid_numeric_and_text():
    assert numeric().value == 15.0
    c = Constraint(
        parameter="przeznaczenie",
        status="inferred",
        value_text="MW",
        quote="MW",
        section="§ 1",
        scope="ogolne",
    )
    assert c.scope == "ogolne"


def test_missing_without_value_and_quote():
    c = Constraint(parameter="max_kondygnacje", status="missing", note="brak w planie")
    assert c.quote is None and c.value is None


@pytest.mark.parametrize("extra", [{"value": 3.0}, {"value_text": "x"}])
def test_missing_rejects_value(extra):
    with pytest.raises(ValidationError):
        Constraint(parameter="max_kondygnacje", status="missing", **extra)


@pytest.mark.parametrize("status", ["verified", "inferred", "conflicting"])
@pytest.mark.parametrize("drop", ["quote", "section"])
def test_non_missing_requires_quote_and_section(status, drop):
    with pytest.raises(ValidationError):
        numeric(status=status, **{drop: None})


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_quote_rejected(blank):
    with pytest.raises(ValidationError):
        numeric(quote=blank)


def test_numeric_parameter_needs_numeric_value():
    with pytest.raises(ValidationError):
        numeric(value=None)
    with pytest.raises(ValidationError):
        numeric(value=None, value_text="piętnaście")
    with pytest.raises(ValidationError):
        numeric(value_text="15 m")  # both value and value_text


def test_przeznaczenie_needs_text_only():
    base = {"parameter": "przeznaczenie", "status": "verified", "quote": "q", "section": "§ 1"}
    with pytest.raises(ValidationError):
        Constraint(**base)
    with pytest.raises(ValidationError):
        Constraint(**base, value=1.0)
    with pytest.raises(ValidationError):
        Constraint(**base, value=1.0, value_text="MW")


def test_negative_value_rejected():
    with pytest.raises(ValidationError):
        numeric(value=-1.0)


@pytest.mark.parametrize(
    "field, bad", [("parameter", "max_pow_zabudowy"), ("status", "ok"), ("scope", "inne"), ("zbedne", 1)]
)
def test_unknown_values_rejected(field, bad):
    with pytest.raises(ValidationError):
        numeric(**{field: bad})


def test_units_match_labels():
    assert UNITS == {
        "intensywnosc_max": "wskaznik",
        "max_wysokosc": "m",
        "min_pbc": "%",
        "max_kondygnacje": "kondygnacje",
    }


@pytest.mark.skipif(not LABELS, reason="dataset not downloaded")
def test_all_labels_fit_the_contract():
    for path in LABELS:
        for parameter, item in json.loads(path.read_text())["z_uchwaly"].items():
            c = Constraint(
                parameter=parameter,
                status=item["status"],
                value=item["value"],
                value_text=item["value_text"],
                quote=item["quote"],
                section=item["section"],
                note=item["note"],
            )
            if c.status != "missing":
                assert UNITS.get(c.parameter) == item["unit"]


def test_feedback_report_trace():
    report = Report(
        constraints=[numeric()], feedback=[Feedback(parameter="max_wysokosc", message="sprawdź jednostkę")]
    )
    assert Report.model_validate_json(report.model_dump_json()) == report
    trace = RunTrace(
        strategy="S", model="m", prompt_version="v1", input_tokens=10, output_tokens=5, duration_s=1.2
    )
    assert trace.strategy == "S"
    with pytest.raises(ValidationError):
        RunTrace(strategy="X", model="m", prompt_version="v1", input_tokens=1, output_tokens=1, duration_s=0)
    with pytest.raises(ValidationError):
        Feedback(parameter="min_pbc", message=" ")
