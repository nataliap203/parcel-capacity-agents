import pytest

from projekt_nlp.contract import Constraint
from projekt_nlp.dataset import iter_cases, load_labels
from projekt_nlp.evaluate import PARAMETERS, Row, compare, rates

CASES = [case.case_id for case in iter_cases()]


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


@pytest.mark.parametrize("case_id", CASES)
def test_answer_built_from_labels_is_100_percent(case_id):
    rows = rows_for(case_id)
    assert [row.parametr for row in rows] == list(PARAMETERS)
    for row in rows:
        assert (row.wartosc_ok, row.status_ok, row.paragraf_ok) == (True, True, True), row


def test_total_over_all_cases():
    rows = [row for case_id in CASES for row in rows_for(case_id)]
    assert len(rows) == 100
    total = rates(rows)
    assert total["wartosc_ok"] == total["status_ok"] == total["paragraf_ok"] == 1.0


def test_agreement_with_the_city_is_not_100_percent_because_the_data_differ():
    # Numeric parameters on which the resolution differs from the city's data (labels vs "miasto").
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
        (case_id, row.parametr)
        for case_id in CASES
        for row in rows_for(case_id)
        if row.parametr != "przeznaczenie" and not row.zgodne_z_miastem
    }
    assert found == differing


def test_wrong_value_status_and_section_are_caught():
    labels = load_labels("131594__8213989")
    answer = {c.parameter: c for c in answer_from(labels)}
    answer["max_wysokosc"] = answer["max_wysokosc"].model_copy(update={"value": 12.0})
    answer["min_pbc"] = answer["min_pbc"].model_copy(update={"status": "inferred"})
    answer["intensywnosc_max"] = answer["intensywnosc_max"].model_copy(update={"section": "§ 99 ust. 1"})
    rows = {row.parametr: row for row in compare(list(answer.values()), labels)}
    assert not rows["max_wysokosc"].wartosc_ok and rows["max_wysokosc"].status_ok
    assert not rows["min_pbc"].status_ok and rows["min_pbc"].wartosc_ok
    assert not rows["intensywnosc_max"].paragraf_ok and rows["intensywnosc_max"].wartosc_ok
    assert rows["przeznaczenie"] == Row("przeznaczenie", True, True, True, True)


def test_section_compares_paragraph_and_ustep_but_not_pkt():
    labels = load_labels("131594__8213989")  # § 29 pkt ... (no ustęp in the label)
    answer = [c for c in answer_from(labels) if c.parameter != "max_wysokosc"]
    section = labels["z_uchwaly"]["max_wysokosc"]["section"]
    assert section.startswith("§ 29")
    answer.append(
        Constraint(parameter="max_wysokosc", status="verified", value=10.5, quote="q", section="§ 29 ust. 4")
    )
    row = next(r for r in compare(answer, labels) if r.parametr == "max_wysokosc")
    assert row.paragraf_ok


def test_missing_parameter_in_the_answer_counts_as_missing():
    labels = load_labels("130247__8196225")  # max_kondygnacje is missing in the label
    answer = [c for c in answer_from(labels) if c.parameter != "max_kondygnacje"]
    row = next(r for r in compare(answer, labels) if r.parametr == "max_kondygnacje")
    assert (row.wartosc_ok, row.status_ok, row.paragraf_ok) == (True, True, True)

    labels = load_labels("131594__8213989")  # intensywnosc_max is verified in the label
    answer = [c for c in answer_from(labels) if c.parameter != "intensywnosc_max"]
    row = next(r for r in compare(answer, labels) if r.parametr == "intensywnosc_max")
    assert (row.wartosc_ok, row.status_ok, row.paragraf_ok) == (False, False, False)


def test_rates():
    rows = [Row("min_pbc", True, False, True, True), Row("min_pbc", True, True, True, False)]
    assert rates(rows) == {"wartosc_ok": 1.0, "status_ok": 0.5, "paragraf_ok": 1.0, "zgodne_z_miastem": 0.5}
