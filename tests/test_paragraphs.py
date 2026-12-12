import re

import pytest

from projekt_nlp.dataset import iter_cases, load_labels
from projekt_nlp.tools.paragraphs import parse_paragraphs

CASES = list(iter_cases())
SECTION = re.compile(r"§ (\d+[a-z]?)(?: ust\. (\d+))?")

SAMPLE = """\
UCHWAŁA Nr I/1/2020
Rozdział 1
Ustalenia ogólne
§ 1.1. Uchwala się plan.
2. Plan obejmuje obszar.
§ 2.1. Zgodnie z
§ 6. wysokość wynosi 10 m.
Dziennik Urzędowy Województwa Mazowieckiego
– 2 –
Poz. 77
2. Drugi ustęp.
§ 3. Uchwała wchodzi w życie.
Przewodnicząca Rady m.st. Warszawy
Jan Kowalski
Załącznik nr 1
§ 4. To nie jest przepis.
"""


def test_new_paragraph_only_when_numbers_follow():
    units = parse_paragraphs(SAMPLE)
    assert [u.paragraf for u in units] == ["1", "1", "2", "2", "3"]
    # "§ 6." in the middle of § 2 is a reference, not a new paragraph
    assert any("§ 6. wysokość" in u.tekst for u in units if u.paragraf == "2")


def test_ustep_in_the_same_line_and_following_lines():
    units = parse_paragraphs(SAMPLE)
    assert [(u.paragraf, u.ustep) for u in units] == [
        ("1", "1"),
        ("1", "2"),
        ("2", "1"),
        ("2", "2"),
        ("3", None),
    ]
    assert units[0].tekst == "Uchwala się plan."


def test_page_header_removed_and_page_remembered():
    units = parse_paragraphs(SAMPLE)
    text = "\n".join(u.tekst for u in units)
    assert "Dziennik" not in text and "Poz." not in text and "– 2 –" not in text
    assert [u.strona for u in units] == [1, 1, 1, 2, 2]


def test_tail_after_last_paragraph_cut():
    text = "\n".join(u.tekst for u in parse_paragraphs(SAMPLE))
    assert "Kowalski" not in text and "Załącznik" not in text and "nie jest przepis" not in text


def test_chapter_heading():
    assert parse_paragraphs(SAMPLE)[0].naglowek == "Rozdział 1 Ustalenia ogólne"


def test_signature_stamp_removed():
    text = """UCHWAŁA Nr I/1/2020
§ 1. Pierwszy.
DZIENNIK URZĘDOWY
WOJEWÓDZTWA MAZOWIECKIEGO
Warszawa, dnia 16 kwietnia 2012 r.
Poz. 3344
Elektronicznie podpisany przez:
2012.04.16 12:31:39
ARTUR CZABAN
dalszy ciąg
§ 2. Drugi.
"""
    first = parse_paragraphs(text)[0].tekst
    assert first == "Pierwszy.\ndalszy ciąg"


def test_plan_selects_one_resolution_of_a_journal():
    text = (
        "uchwała nr I/1/2020 spis treści\nUCHWAŁA Nr I/1/2020\n§ 1. Jeden.\nUCHWAŁA Nr I/2/2020\n§ 1. Inny.\n"
    )
    assert [u.tekst for u in parse_paragraphs(text, "I/1/2020")] == ["Jeden."]
    with pytest.raises(ValueError):
        parse_paragraphs(text, "X/9/2020")


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_label_sections_are_among_units(case):
    units = parse_paragraphs(case.text, case.plan)
    assert units
    found = {(u.paragraf, u.ustep) for u in units}
    for parameter, item in load_labels(case.case_id)["z_uchwaly"].items():
        if item["section"] is None:
            continue
        m = SECTION.match(item["section"])
        assert any(p == m.group(1) for p, _ in found), (parameter, item["section"])
        if m.group(2):
            assert (m.group(1), m.group(2)) in found, (parameter, item["section"])


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_units_are_clean(case):
    units = parse_paragraphs(case.text, case.plan)
    assert all(u.tekst.strip() and u.strona >= 1 for u in units)
    assert not any(re.search(r"^(– \d+ –|Dziennik Urz.dowy)", u.tekst, re.MULTILINE) for u in units)
    assert not any(
        re.search(r"^(Załącznik|Uzasadnienie)\b", u.tekst, re.MULTILINE | re.IGNORECASE) for u in units
    )


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.case_id)
def test_labelled_paragraphs_are_in_a_detailed_chapter(case):
    units = parse_paragraphs(case.text, case.plan)
    for parameter, item in load_labels(case.case_id)["z_uchwaly"].items():
        if item["section"] is None:
            continue
        number = SECTION.match(item["section"]).group(1)
        headings = {u.naglowek for u in units if u.paragraf == number}
        assert all(h and "szczegół" in h.lower() for h in headings), (parameter, item["section"], headings)
