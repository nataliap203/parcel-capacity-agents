import re

import pytest

from projekt_nlp.dataset import iter_cases, load_labels
from projekt_nlp.tools.paragraphs import Unit, parse_paragraphs
from projekt_nlp.tools.retrieval import (
    bm25_rank,
    format_fragments,
    fragments_for,
    normalize,
    select_fragments,
    symbol_pattern,
)

CASES = list(iter_cases())
SECTION = re.compile(r"§ (\d+[a-z]?)(?: ust\. (\d+))?")


def test_normalize():
    assert normalize("24 MW") == "24mw"
    assert normalize(" MW\n5 ") == "mw5"


@pytest.mark.parametrize(
    "symbol, text, matches",
    [
        ("1MW", "dla terenu 1MW.", True),
        ("1MW", "dla terenu 1 MW,", True),
        ("1MW", "(1MW)", True),
        ("1MW", "tereny 11MW", False),
        ("1MW", "teren A1MW", False),
        ("1MW", "teren 1MW/U", False),
        ("1MW", "teren 1MWU", False),
        ("1MW", "teren 1MW(U)", False),
        ("1MW/U", "teren 1 MW/U ustala", True),
        ("1MW/U", "teren 1MW", False),
        ("24 MW", "Dla terenu 24MW:", True),
        ("MW 5", "terenu MW5", True),
        ("MW 5", "terenu MW 55", False),
        ("8.MW", "teren 18.MW", False),
        ("8.MW", "teren D.8.MW", False),
        ("D.11.MW(U)", "Dla terenu D.11.MW(U):", True),
    ],
)
def test_symbol_boundaries(symbol, text, matches):
    assert bool(symbol_pattern(symbol).search(text)) is matches


def unit(paragraf, ustep, text, naglowek="Rozdział 1. Ustalenia ogólne", strona=1):
    return Unit(paragraf, ustep, strona, naglowek, text)


DETAILED = "Rozdział 2. Ustalenia szczegółowe dla terenów"


def test_symbol_in_paragraph_lead_takes_whole_paragraph():
    units = [
        unit("5", None, "Ustalenia szczegółowe dla terenu 1MW", DETAILED),
        unit("5", "1", "1. przeznaczenie", DETAILED),
        unit("5", "2", "2. wysokość", DETAILED),
        unit("6", None, "Ustalenia szczegółowe dla terenu 2MW", DETAILED),
    ]
    assert select_fragments(units, "1MW") == [0, 1, 2]


def test_symbol_in_ustep_takes_it_and_the_first_ustep():
    units = [
        unit("5", "1", "1. Ustala się dla obszaru:", DETAILED),
        unit("5", "2", "2. Dla terenu 1MW2:", DETAILED),
        unit("5", "3", "3. Dla terenu 1MW:", DETAILED),
        unit("5", "4", "4. Dla terenu 1MW3:", DETAILED),
    ]
    assert select_fragments(units, "1MW") == [0, 2]


def test_first_ustep_of_another_terrain_is_not_added():
    units = [
        unit("5", "1", "1. Dla terenu 1ZC-p:\n1) Przeznaczenie terenu", DETAILED),
        unit("5", "2", "2. Dla terenu 2 UU:", DETAILED),
        unit("5", "3", "3. Dla terenu 1MW:", DETAILED),
    ]
    assert select_fragments(units, "1MW") == [2]


def test_lead_in_without_ustep_is_added_even_if_it_says_for_the_area():
    units = [
        unit("5", None, "Ustalenia dla obszaru C:", DETAILED),
        unit("5", "1", "1. Dla terenu C1 U:", DETAILED),
        unit("5", "2", "2. Dla terenu C8 MW/U:", DETAILED),
    ]
    assert select_fragments(units, "C8 MW/U") == [0, 2]


def test_other_terrains_detailed_chapters_are_not_searched_generally():
    units = [
        unit("5", None, "Dla terenu 1MW", DETAILED),
        unit("6", None, "wysokość zabudowy 99 m", DETAILED),
        unit("7", None, "wysokość zabudowy 12 m"),
    ]
    assert select_fragments(units, "1MW") == [0, 2]


def test_definitions_paragraph_always_included_with_all_its_units():
    units = [
        unit("2", "1", "Ilekroć w uchwale jest mowa o: 1) planie"),
        unit("2", "2", "2. inne określenia"),
        unit("3", None, "zupełnie inny temat"),
        unit("5", None, "Dla terenu 1MW", DETAILED),
    ]
    assert select_fragments(units, "1MW") == [0, 1, 3]


def test_bm25_prefers_the_unit_about_the_keywords():
    docs = [
        "Ustala się zasady ogrodzeń i zieleni.",
        "Maksymalna wysokość zabudowy wynosi 12 m.",
        "Wysokość budynków i wysokość zabudowy: 15 m, wysokości zabudowy nie przekraczać.",
    ]
    ranking = [index for index, _ in bm25_rank("wysokość zabudowy maksymalna", docs)]
    assert ranking[0] in (1, 2) and 0 not in ranking[:1]
    assert bm25_rank("kondygnacje", docs) == []


def test_top_k_per_parameter():
    units = [unit(str(n), None, f"wysokość zabudowy {n} m") for n in range(1, 11)]
    assert len(select_fragments(units, "XYZ", top_k=3)) == 3


def test_format_fragments():
    fragments = [unit("24", "2", "2. tekst", strona=40474), unit("24", None, "Wstęp", strona=3)]
    assert format_fragments(fragments) == "[§ 24 ust. 2, s. 40474]\n2. tekst\n\n[§ 24, s. 3]\nWstęp"
    assert format_fragments([]) == ""


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_fragments_contain_labelled_sections(case):
    fragments = fragments_for(case)
    found = {(u.paragraf, u.ustep) for u in fragments}
    for parameter, item in load_labels(case.case_id)["z_uchwaly"].items():
        if item["section"] is None:
            continue
        paragraf, ustep = SECTION.match(item["section"]).groups()
        if ustep:
            assert (paragraf, ustep) in found, (parameter, item["section"])
        else:
            assert any(p == paragraf for p, _ in found), (parameter, item["section"])


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_fragments_are_in_resolution_order_with_definitions(case):
    units = parse_paragraphs(case.text, case.plan)
    fragments = fragments_for(case)
    positions = [units.index(u) for u in fragments]
    assert positions == sorted(set(positions))
    assert any("ilekroć" in u.tekst.lower() for u in fragments)
    assert sum(len(u.tekst) for u in fragments) < len(case.text) / 4


def test_other_terrains_of_a_shared_paragraph_are_left_out():
    case = next(c for c in CASES if c.case_id == "125276__8214143")
    found = {(u.paragraf, u.ustep) for u in fragments_for(case)}
    assert ("16", "26") in found
    assert ("16", "25") not in found and ("16", "27") not in found
    assert ("16", "1") not in found  # "1. Dla terenu 1ZC-p:" is a block of another terrain
