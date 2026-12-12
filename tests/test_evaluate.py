import pytest

from projekt_nlp.contract import PARAMETERS, Constraint
from projekt_nlp.dataset import iter_cases, load_labels
from projekt_nlp.evaluate import Row, Score, compare, precision_recall, rates

CASES = [case.case_id for case in iter_cases()]
# Terrains on which the city and the resolution give different numbers (B.32.MWU, D.11.MW(U), A3.MW/U, C8 MW/U).
CONTESTED = {"130247__8196225", "130247__8203557", "130600__8194199", "130852__8198204"}


def answer_from(labels: dict) -> list[Constraint]:
    """The perfect answer: the constraints written down in labels.json."""
    return [
        Constraint(
            parameter=parameter,
            status=item["status"],
            value=item["value"],
            value_text=item["value_text"],
            quote=item["quote"],
            section=item["section"],
            note=item["note"],
        )
        for parameter, item in labels["z_uchwaly"].items()
    ]


def rows_for(case_id: str) -> list[Row]:
    labels = load_labels(case_id)
    return compare(answer_from(labels), labels)


def modified(case_id: str, parameter: str, **update) -> list[Row]:
    labels = load_labels(case_id)
    answer = [c.model_copy(update=update) if c.parameter == parameter else c for c in answer_from(labels)]
    return compare(answer, labels)


def row(rows: list[Row], parameter: str) -> Row:
    return next(r for r in rows if r.parametr == parameter)


@pytest.mark.parametrize("case_id", CASES)
def test_answer_built_from_labels_is_100_percent(case_id):
    rows = rows_for(case_id)
    assert [r.parametr for r in rows] == list(PARAMETERS)
    for r in rows:
        assert (r.wartosc_ok, r.status_ok, r.paragraf_ok) == (True, True, True), r
        assert not r.fp and not r.fn


def test_total_over_all_cases():
    rows = [r for case_id in CASES for r in rows_for(case_id)]
    assert len(rows) == 100
    total = rates(rows)
    assert total["wartosc_ok"] == total["status_ok"] == total["paragraf_ok"] == 1.0
    scores = precision_recall(rows)
    assert scores["wszystkie"] == Score(1.0, 1.0)
    assert all(scores[parameter] == Score(1.0, 1.0) for parameter in PARAMETERS)


def test_contested_terrains_are_flagged_in_every_row():
    flagged = {case_id for case_id in CASES if all(r.sporny_teren for r in rows_for(case_id))}
    assert flagged == CONTESTED
    assert not any(r.sporny_teren for case_id in set(CASES) - CONTESTED for r in rows_for(case_id))


def test_contested_terrains_can_be_reported_separately():
    rows = [r for case_id in CASES for r in rows_for(case_id) if r.sporny_teren]
    assert len(rows) == 4 * 5
    assert rates(rows)["zgodne_z_miastem"] < 1.0


def test_agreement_with_the_city_is_not_100_percent_because_the_data_differ():
    # Numeric parameters on which the resolution differs from the city's data (labels vs "miasto"),
    # including the three where only the resolution has a number (kondygnacje).
    differing = {
        ("125146__8215631", "max_kondygnacje"),
        ("125401__8213873", "max_kondygnacje"),
        ("125401__8215664", "max_kondygnacje"),
        ("130247__8196225", "intensywnosc_max"),
        ("130247__8196225", "max_kondygnacje"),
        ("130247__8203557", "intensywnosc_max"),
        ("130247__8203557", "max_kondygnacje"),
        ("130600__8194199", "max_wysokosc"),
        ("130852__8198204", "max_wysokosc"),
    }
    found = {
        (case_id, r.parametr)
        for case_id in CASES
        for r in rows_for(case_id)
        if r.parametr != "przeznaczenie" and not r.zgodne_z_miastem
    }
    assert found == differing


def test_wrong_value_status_and_section_are_caught():
    case_id = "131594__8213989"
    r = row(modified(case_id, "max_wysokosc", value=12.0), "max_wysokosc")
    assert not r.wartosc_ok and r.status_ok and r.paragraf_ok
    r = row(modified(case_id, "min_pbc", section="§ 99 ust. 1"), "min_pbc")
    assert not r.paragraf_ok and r.wartosc_ok and r.status_ok


def test_status_only_distinguishes_value_from_missing():
    case_id = "131594__8213989"
    for status in ("inferred", "conflicting"):
        r = row(modified(case_id, "min_pbc", status=status), "min_pbc")
        assert r.status_ok and r.tp, status
    # a value where the label says missing, and missing where the label has a value
    r = row(
        modified(
            "130247__8196225", "max_kondygnacje", status="verified", value=4.0, quote="q", section="§ 1"
        ),
        "max_kondygnacje",
    )
    assert not r.status_ok
    r = row(modified(case_id, "min_pbc", status="missing", value=None, quote=None, section=None), "min_pbc")
    assert not r.status_ok


def test_section_compares_paragraph_and_ustep_but_not_pkt():
    labels = load_labels("131594__8213989")  # § 29 pkt ... (no ustęp in the label)
    assert labels["z_uchwaly"]["max_wysokosc"]["section"].startswith("§ 29")
    r = row(modified("131594__8213989", "max_wysokosc", section="§ 29 ust. 4"), "max_wysokosc")
    assert r.paragraf_ok


def test_tp_fp_fn():
    case_id = "131594__8213989"
    r = row(rows_for(case_id), "min_pbc")
    assert (r.tp, r.fp, r.fn) == (True, False, False)
    # wrong value: FP and FN
    r = row(modified(case_id, "min_pbc", value=40.0), "min_pbc")
    assert (r.tp, r.fp, r.fn) == (False, True, True)
    # right value, wrong §: not a TP either
    r = row(modified(case_id, "min_pbc", section="§ 99"), "min_pbc")
    assert (r.tp, r.fp, r.fn) == (False, True, True)
    # missing although the label has a value: FN only
    r = row(modified(case_id, "min_pbc", status="missing", value=None, quote=None, section=None), "min_pbc")
    assert (r.tp, r.fp, r.fn) == (False, False, True)
    # a value where the label says missing: FP only
    r = row(
        modified(
            "130247__8196225", "max_kondygnacje", status="verified", value=4.0, quote="q", section="§ 1"
        ),
        "max_kondygnacje",
    )
    assert (r.tp, r.fp, r.fn) == (False, True, False)
    # missing where the label says missing: nothing
    r = row(rows_for("130247__8196225"), "max_kondygnacje")
    assert (r.tp, r.fp, r.fn) == (False, False, False)


def test_precision_recall():
    case_id = "131594__8213989"
    rows = (
        rows_for(case_id)
        + modified(case_id, "min_pbc", value=40.0)
        + modified(case_id, "max_wysokosc", status="missing", value=None, quote=None, section=None)
    )
    scores = precision_recall(rows)
    # min_pbc: right in answers 1 and 3 (2 TP), wrong value in answer 2 (1 FP and 1 FN)
    assert scores["min_pbc"].precision == pytest.approx(2 / 3)
    assert scores["min_pbc"].recall == pytest.approx(2 / 3)
    # max_wysokosc: right in answers 1 and 2 (2 TP), missing in answer 3 (1 FN, no FP)
    assert scores["max_wysokosc"].precision == 1.0
    assert scores["max_wysokosc"].recall == pytest.approx(2 / 3)
    assert precision_recall([row(rows_for("130247__8196225"), "max_kondygnacje")])[
        "max_kondygnacje"
    ] == Score(None, None)


def test_missing_parameter_in_the_answer_counts_as_missing():
    labels = load_labels("130247__8196225")  # max_kondygnacje is missing in the label
    answer = [c for c in answer_from(labels) if c.parameter != "max_kondygnacje"]
    r = row(compare(answer, labels), "max_kondygnacje")
    assert (r.wartosc_ok, r.status_ok, r.paragraf_ok) == (True, True, True)

    labels = load_labels("131594__8213989")  # intensywnosc_max is verified in the label
    answer = [c for c in answer_from(labels) if c.parameter != "intensywnosc_max"]
    r = row(compare(answer, labels), "intensywnosc_max")
    assert (r.wartosc_ok, r.status_ok, r.paragraf_ok) == (False, False, False)
    assert (r.tp, r.fp, r.fn) == (False, False, True)


def test_duplicate_parameters_are_an_error():
    labels = load_labels("131594__8213989")
    answer = answer_from(labels)
    with pytest.raises(ValueError, match="more than once"):
        compare(answer + [answer[0]], labels)


def test_rates():
    rows = [
        Row("min_pbc", True, False, True, True, False, True, False, False),
        Row("min_pbc", True, True, True, False, False, True, False, False),
    ]
    assert rates(rows) == {"wartosc_ok": 1.0, "status_ok": 0.5, "paragraf_ok": 1.0, "zgodne_z_miastem": 0.5}
