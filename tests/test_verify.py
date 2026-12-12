import pytest

from projekt_nlp.contract import Constraint
from projekt_nlp.dataset import iter_cases, load_labels
from projekt_nlp.tools.verify import (
    QuoteCheck,
    normalize,
    numbers,
    quote_has_value,
    quote_in_text,
    verify_constraint,
    verify_quote,
)

# (case, parameter, label) of every quote that the labels mark as correct.
GOLD = [
    (case, parameter, item)
    for case in iter_cases()
    for parameter, item in load_labels(case.case_id)["z_uchwaly"].items()
    if item["quote_ok"] is True
]


def ids(params):
    return f"{params[0].case_id}-{params[1]}"


def test_there_is_gold_data():
    assert len(GOLD) == 85


@pytest.mark.parametrize("case, parameter, item", GOLD, ids=[ids(g) for g in GOLD])
def test_gold_quotes_pass(case, parameter, item):
    check = verify_quote(item["quote"], case.text, item["value"])
    assert check.in_text
    # przeznaczenie has a text value, which cannot be matched literally
    assert check.has_value is (True if item["value"] is not None else None)


@pytest.mark.parametrize("case, parameter, item", GOLD, ids=[ids(g) for g in GOLD])
def test_changed_quote_is_rejected(case, parameter, item):
    assert not quote_in_text(item["quote"] + " oraz coś, czego nie ma w uchwale", case.text)
    assert not quote_in_text("zupełnie inny cytat " + item["quote"], case.text)


@pytest.mark.parametrize(
    "case, parameter, item",
    [g for g in GOLD if g[2]["value"] is not None],
    ids=[ids(g) for g in GOLD if g[2]["value"] is not None],
)
def test_good_quote_with_other_value_is_rejected(case, parameter, item):
    check = verify_quote(item["quote"], case.text, item["value"] * 2 + 7)
    assert check == QuoteCheck(in_text=True, has_value=False)


def test_hyphenated_words_are_joined():
    assert quote_in_text("dla terenu MW 5", "Ustalenia dla te-\nrenu MW 5")
    assert quote_in_text("dla te-\nrenu MW 5", "Ustalenia dla terenu MW 5")
    assert quote_in_text("terenu", "te- \n renu")


def test_hyphen_of_a_compound_is_kept():
    assert normalize("Warszawa-\nBielany") == "warszawa-bielany"
    assert quote_in_text("Warszawa-Bielany", "w Warszawa-\nBielany")


def test_dashes_quotes_and_case():
    assert quote_in_text("wysokość – 20 m", "Wysokość - 20 M")
    assert quote_in_text("„plan”", 'i "plan"')


@pytest.mark.parametrize(
    "value, quote",
    [
        (2.5, "intensywność 2,5"),
        (2.5, "intensywność 2.5"),
        (25.0, "udział 25,0"),
        (25.0, "udział 25%"),
        (25.0, "udział 25 %"),
        (20.0, "wysokość 20 m"),
        (1200.0, "działka 1200 m 2"),
        (1200.0, "działka 1 200 m"),
        (1200.0, "działka 1.200 m"),
        (5.0, "liczba kondygnacji nadziemnych – 5"),
    ],
)
def test_number_notations(value, quote):
    assert quote_has_value(quote, value)


@pytest.mark.parametrize(
    "value, quote",
    [
        (2.5, "intensywność 25"),
        (2.5, "intensywność 2,0"),
        (25.0, "udział 2,5"),
        (9.0, "wysokość 10,5 m, z zastrzeżeniem § 9 ust. 9,"),
        (2.0, "działka 800 m 2"),
    ],
)
def test_number_mismatch(value, quote):
    assert not quote_has_value(quote, value)


def test_numbers_ignore_references_and_area_units():
    assert numbers("§ 9 ust. 2 pkt 3 lit. a: 10,5 m, 800 m²") == {10.5, 800.0}


def test_quote_must_not_be_empty():
    assert not quote_in_text("   ", "dowolny tekst")


def test_verify_constraint():
    text = "maksymalna wysokość zabudowy: 15,0 m"
    ok = Constraint(
        parameter="max_wysokosc",
        status="verified",
        value=15.0,
        quote="wysokość zabudowy: 15,0 m",
        section="§ 1",
    )
    assert verify_constraint(ok, text) == QuoteCheck(True, True)
    wrong = ok.model_copy(update={"value": 12.0})
    assert verify_constraint(wrong, text) == QuoteCheck(True, False)
    with pytest.raises(ValueError):
        verify_constraint(Constraint(parameter="max_wysokosc", status="missing"), text)
