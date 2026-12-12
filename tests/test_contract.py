import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from projekt_nlp.contract import (
    UNITS,
    Constraint,
    CriticDecision,
    CriticReview,
    Extraction,
    Feedback,
    Report,
    ReportText,
    RunTrace,
    SourcePick,
    SourceSelection,
)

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


def test_extraction_rejects_duplicate_parameters():
    Extraction(constraints=[numeric(), numeric(parameter="min_pbc", value=25.0)])
    with pytest.raises(ValidationError, match="more than once"):
        Extraction(constraints=[numeric(), numeric(value=20.0)])


def report(**kw):
    base = {
        "case_id": "125146__8214169",
        "symbol": "MW 5",
        "constraints_before_critic": [numeric()],
        "constraints": [numeric()],
        "missing": ["przeznaczenie", "intensywnosc_max", "min_pbc", "max_kondygnacje"],
    }
    return Report(**{**base, **kw})


def test_report_roundtrip_and_optional_pum():
    r = report(
        pum_per_1000m2=1250.5,
        feedback=[Feedback(parameter="max_wysokosc", kind="jednostka", message="sprawdź jednostkę")],
    )
    assert Report.model_validate_json(r.model_dump_json()) == r
    assert report().pum_per_1000m2 is None
    with pytest.raises(ValidationError):
        report(pum_per_1000m2=-1.0)


def test_report_missing_must_match_the_constraints():
    with pytest.raises(ValidationError, match="missing must list"):
        report(missing=["przeznaczenie"])
    with pytest.raises(ValidationError, match="missing must list"):
        report(missing=["max_wysokosc", "przeznaczenie", "intensywnosc_max", "min_pbc", "max_kondygnacje"])
    # a parameter marked missing counts the same as one that is left out
    gap = Constraint(parameter="min_pbc", status="missing")
    report(
        constraints=[numeric(), gap],
        missing=["przeznaczenie", "intensywnosc_max", "min_pbc", "max_kondygnacje"],
    )


def test_report_rejects_duplicates_before_and_after_the_critic():
    with pytest.raises(ValidationError, match="more than once"):
        report(constraints=[numeric(), numeric(value=20.0)])
    with pytest.raises(ValidationError, match="more than once"):
        report(constraints_before_critic=[numeric(), numeric(value=20.0)])


def test_feedback_kind():
    assert Feedback(parameter="min_pbc", kind="konflikt", message="dwa przepisy").kind == "konflikt"
    with pytest.raises(ValidationError):
        Feedback(parameter="min_pbc", kind="inne", message="x")
    with pytest.raises(ValidationError):
        Feedback(parameter="min_pbc", kind="konflikt", message=" ")


def trace(**kw):
    base = {
        "case_id": "125146__8214169",
        "run_id": "run-1",
        "repetition": 1,
        "started_at": datetime(2026, 12, 12, 10, 0, tzinfo=UTC),
        "strategy": "S",
        "model": "m",
        "prompt_version": "v1",
        "input_tokens": 10,
        "output_tokens": 5,
        "duration_s": 1.2,
        "cost_usd": 0.003,
    }
    return RunTrace(**{**base, **kw})


def test_run_trace():
    t = trace()
    assert RunTrace.model_validate_json(t.model_dump_json()) == t
    for bad in ({"strategy": "X"}, {"repetition": 0}, {"cost_usd": -0.1}, {"run_id": " "}):
        with pytest.raises(ValidationError):
            trace(**bad)


def test_zly_paragraf_is_a_feedback_kind():
    assert Feedback(parameter="min_pbc", kind="zly_paragraf", message="inny teren").kind == "zly_paragraf"


def test_source_pick_and_selection():
    pick = SourcePick(paragraf="17a", powod="ustalenia dla terenu")
    assert pick.ustep is None
    assert SourceSelection.model_validate_json(SourceSelection(picks=[pick]).model_dump_json()).picks == [
        pick
    ]
    with pytest.raises(ValidationError):
        SourcePick(paragraf=" ", powod="x")
    with pytest.raises(ValidationError):
        SourcePick(paragraf="16", ustep=" ", powod="x")
    with pytest.raises(ValidationError):
        SourcePick(paragraf="16", powod="x", extra=1)


def test_critic_decision_needs_a_message_with_a_kind():
    CriticDecision(parameter="min_pbc", status="verified")
    CriticDecision(parameter="min_pbc", status="conflicting", kind="konflikt", message="dwa przepisy")
    with pytest.raises(ValidationError, match="requires a message"):
        CriticDecision(parameter="min_pbc", status="conflicting", kind="konflikt")
    with pytest.raises(ValidationError):
        CriticDecision(parameter="min_pbc", status="verified", kind="inne", message="x")


def test_critic_review_allows_each_parameter_once():
    ok = CriticDecision(parameter="min_pbc", status="verified")
    CriticReview(decisions=[ok, CriticDecision(parameter="max_wysokosc", status="verified")])
    with pytest.raises(ValidationError, match="more than once"):
        CriticReview(decisions=[ok, CriticDecision(parameter="min_pbc", status="missing")])


def test_report_text():
    assert ReportText(podsumowanie="ok", do_sprawdzenia=[]).do_sprawdzenia == []
    with pytest.raises(ValidationError):
        ReportText(podsumowanie="ok", do_sprawdzenia=[" "])
    with pytest.raises(ValidationError):
        ReportText(podsumowanie="ok")


def test_report_has_optional_summary_and_checklist():
    r = report()
    assert r.podsumowanie is None and r.do_sprawdzenia == []
    r = report(podsumowanie="Brak PBC.", do_sprawdzenia=["PBC"])
    assert Report.model_validate_json(r.model_dump_json()) == r
