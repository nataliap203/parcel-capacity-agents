import dataclasses
from collections import defaultdict

import pytest

from projekt_nlp.dataset import Case, iter_cases, load_case, load_labels


def test_loads_20_cases_with_6_dev_and_14_test():
    cases = list(iter_cases())
    assert len(cases) == 20
    assert len(list(iter_cases("dev"))) == 6
    assert len(list(iter_cases("test"))) == 14


def test_terrains_of_one_resolution_share_a_split():
    splits = defaultdict(set)
    for case in iter_cases():
        splits[case.uchwala_id].add(case.split)
    assert all(len(s) == 1 for s in splits.values())


def test_text_not_empty():
    assert all(case.text.strip() for case in iter_cases())


def test_load_case_fields():
    case = load_case("125146__8214169")
    assert (case.symbol, case.uchwala_id, case.plan, case.split) == ("MW 5", 125146, "XXVI/504/2011", "test")
    assert case.parcel_share == 1.0


def test_case_has_no_labels_and_is_frozen():
    names = {f.name for f in dataclasses.fields(Case)}
    assert not any("label" in n or "z_uchwaly" in n for n in names)
    with pytest.raises(dataclasses.FrozenInstanceError):
        load_case("125146__8214169").symbol = "x"


def test_load_labels():
    assert "z_uchwaly" in load_labels("125146__8214169")


def test_unknown_case():
    with pytest.raises(FileNotFoundError):
        load_case("0__0")
