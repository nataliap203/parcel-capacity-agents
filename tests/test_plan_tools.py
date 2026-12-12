import pytest

from projekt_nlp.config import load_config
from projekt_nlp.dataset import load_case
from projekt_nlp.tools.paragraphs import Unit
from projekt_nlp.tools.plan_tools import (
    TRUNCATED,
    PlanIndex,
    paragraf,
    plan_index,
    szukaj,
    znajdz_teren,
)

DETAILED = "Rozdział 2. Ustalenia szczegółowe dla terenów"
CASE = load_case("125276__8214211")  # any case: the synthetic index only needs a Case object


def unit(paragraf, ustep, text, strona=1, naglowek="Rozdział 1. Ustalenia ogólne"):
    return Unit(paragraf, ustep, strona, naglowek, text)


def index(units):
    return PlanIndex(case=CASE, units=units, joined_text="\n".join(u.tekst for u in units))


IDX = index(
    [
        unit("1", None, "Ilekroć w uchwale jest mowa o terenie, należy przez to rozumieć teren."),
        unit("16", None, "Ustalenia dla terenów", 7, DETAILED),
        unit("16", "1", "1. Dla terenu 5MW ustala się maksymalną wysokość zabudowy 25 m.", 7, DETAILED),
        unit("16", "26", "26. Dla terenu 24MW ustala się intensywność zabudowy 2,2.", 8, DETAILED),
        unit("17a", None, "Parametry dla terenów mieszkaniowych: powierzchnia biologicznie czynna 25%.", 9),
        unit("22", None, "Przepisy końcowe, wejście w życie.", 10),
    ]
)


def test_znajdz_teren_ignores_spacing_and_uses_the_resolution_headers():
    spaced, joined = znajdz_teren(IDX, "24 MW"), znajdz_teren(IDX, "24MW")
    assert spaced == joined
    assert "[§ 16 ust. 26, s. 8]" in spaced and "intensywność zabudowy 2,2" in spaced
    assert "5MW" not in spaced  # another terrain of the same §


def test_znajdz_teren_without_a_match_says_so():
    assert znajdz_teren(IDX, "99 ZZ") == "Brak paragrafów dla symbolu '99 ZZ'."


def test_szukaj_returns_best_matches_with_headers():
    out = szukaj(IDX, "powierzchnia biologicznie czynna", 1)
    assert out.startswith("[§ 17a, s. 9]") and out.count("[§") == 1


def test_szukaj_without_results_says_so():
    assert szukaj(IDX, "zzzzzz qqqqqq") == "Brak paragrafów dla zapytania 'zzzzzz qqqqqq'."
    assert szukaj(IDX, "") == "Brak paragrafów dla zapytania ''."


@pytest.mark.parametrize("k", [-5, 0, 1000, "abc", None])
def test_szukaj_clamps_k(k):
    many = index([unit(str(i), None, f"wysokość zabudowy wariant {i}") for i in range(1, 30)])
    out = szukaj(many, "wysokość zabudowy", k)
    assert 1 <= out.count("[§") <= 10


def test_szukaj_k_is_capped_at_ten():
    many = index([unit(str(i), None, f"wysokość zabudowy wariant {i}") for i in range(1, 30)])
    assert szukaj(many, "wysokość zabudowy", 1000).count("[§") == 10
    assert szukaj(many, "wysokość zabudowy", 0).count("[§") == 1


@pytest.mark.parametrize("numer", ["§ 16", "16", "16.", " § 16. ", 16, "§16"])
def test_paragraf_accepts_forms_of_the_number(numer):
    out = paragraf(IDX, numer)
    assert out.count("[§ 16") == 3 and "[§ 16 ust. 26, s. 8]" in out


def test_paragraf_with_a_letter_suffix():
    assert paragraf(IDX, "17a").startswith("[§ 17a, s. 9]")
    assert paragraf(IDX, "§ 17A.") == paragraf(IDX, "17a")


@pytest.mark.parametrize(
    "args", [("16 ust. 26", None), ("16", "26"), ("16", 26), ("§ 16", "ust. 26"), ("16", "26.")]
)
def test_paragraf_with_an_ustep(args):
    out = paragraf(IDX, *args)
    assert out.startswith("[§ 16 ust. 26, s. 8]") and out.count("[§") == 1


def test_missing_paragraph_names_the_range():
    assert paragraf(IDX, "99") == "Nie ma § 99. Uchwała ma § 1–22."
    assert paragraf(IDX, "17b") == "Nie ma § 17b. Uchwała ma § 1–22."


def test_missing_ustep_lists_the_available_ones():
    assert paragraf(IDX, "16", "5") == "§ 16 nie ma ustępu 5. Ustępy: 1, 26."
    assert paragraf(IDX, "22", "1") == "§ 22 nie ma ustępu 1. Ten § nie ma ustępów."


def test_garbage_input_is_a_message_not_an_exception():
    assert "Niepoprawny numer paragrafu" in paragraf(IDX, "abc")
    assert "Niepoprawny numer ustępu" in paragraf(IDX, "16", "xyz")
    assert paragraf(index([]), "1") == "Uchwała nie zawiera paragrafów."


def test_long_output_is_cut_on_an_ustep_boundary():
    units = [unit("17", str(i), f"{i}. " + "x" * 100) for i in range(1, 11)]
    out = paragraf(index(units), "17", max_chars=450)
    assert out.endswith(TRUNCATED)
    body = out.removesuffix("\n\n" + TRUNCATED)
    assert body.count("[§ 17") == 3 and len(body) <= 450
    assert all(block.endswith("x" * 100) for block in body.split("\n\n"))  # no half-cut ustęp


def test_one_ustep_longer_than_the_limit_is_cut_hard():
    out = paragraf(index([unit("1", "1", "y" * 1000)]), "1", max_chars=100)
    assert out.endswith(TRUNCATED) and out.count("y") < 100


def test_default_limit_comes_from_the_config():
    limit = load_config().narzedzia.max_tool_output_chars
    out = paragraf(index([unit("1", str(i), "z" * 1000) for i in range(1, 30)]), "1")
    assert out.endswith(TRUNCATED)
    assert len(out.removesuffix("\n\n" + TRUNCATED)) <= limit


def test_plan_index_on_real_data_is_cached_and_consistent():
    idx = plan_index("125276__8214211")
    assert plan_index("125276__8214211") is idx
    assert idx.joined_text == "\n".join(u.tekst for u in idx.units)
    assert idx.case.symbol == "20 MW/U"


def test_long_paragraph_of_a_real_resolution_is_truncated():
    idx = plan_index("125276__8214211")
    full = "\n\n".join(u.tekst for u in idx.units if u.paragraf == "17")
    assert len(full) > 30_000  # the case the limit exists for
    out = paragraf(idx, "17")
    assert out.endswith(TRUNCATED) and len(out) < 9000


def test_znajdz_teren_on_real_data():
    idx = plan_index("125276__8214143")
    out = znajdz_teren(idx, "24 MW")
    assert out == znajdz_teren(idx, "24MW") and out.startswith("[§")
