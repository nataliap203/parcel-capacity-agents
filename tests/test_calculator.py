import math
from pathlib import Path

import pytest

from projekt_nlp.config import KalkulatorConfig, load_config
from projekt_nlp.contract import Constraint
from projekt_nlp.tools.calculator import pum_per_1000m2

CFG = KalkulatorConfig(wysokosc_kondygnacji_m=3.0, wspolczynnik_pum=0.75)
LABELS = sorted(Path(__file__).parents[1].glob("dataset/tereny/*/labels.json"))


def c(parameter, value, status="verified"):
    if status in ("missing", "conflicting") and value is None:
        return Constraint(parameter=parameter, status="missing")
    return Constraint(parameter=parameter, status=status, value=value, quote="q", section="§ 1")


def given(intensity=2.0, height=15.0, pbc=40.0, floors=None, **status):
    """The four numeric constraints; a parameter set to None is left out (as missing)."""
    items = {"intensywnosc_max": intensity, "max_wysokosc": height, "min_pbc": pbc, "max_kondygnacje": floors}
    return [c(p, v, status.get(p, "verified")) for p, v in items.items() if v is not None]


def test_intensity_is_the_lower_limit():
    # n = 6, A_z = 750: 4500 m² by height and PBC against 2200 m² by intensity
    result = pum_per_1000m2(given(intensity=2.2, height=20, pbc=25), CFG)
    assert result.pum_m2 == pytest.approx(2200 * 0.75)
    assert result.ograniczenie == "intensywnosc" and result.brakuje == []


def test_height_and_pbc_are_the_lower_limit():
    # n = 3, A_z = 500: 1500 m² against 4000 m²
    result = pum_per_1000m2(given(intensity=4.0, height=10, pbc=50), CFG)
    assert result.pum_m2 == pytest.approx(1500 * 0.75)
    assert result.ograniczenie == "wysokosc_i_pbc"


def test_floors_cap_the_height():
    # height allows 6 storeys, the plan only 4
    result = pum_per_1000m2(given(intensity=9.0, height=20, pbc=0, floors=4), CFG)
    assert result.pum_m2 == pytest.approx(1000 * 4 * 0.75)


def test_missing_floors_are_computed_from_height_with_a_floor():
    assert pum_per_1000m2(given(intensity=9.0, height=11.9, pbc=0), CFG).pum_m2 == pytest.approx(3000 * 0.75)
    assert pum_per_1000m2(given(intensity=9.0, height=12.0, pbc=0), CFG).pum_m2 == pytest.approx(4000 * 0.75)


def test_missing_height_with_floors_uses_n_max():
    result = pum_per_1000m2(given(intensity=9.0, height=None, pbc=50, floors=5), CFG)
    assert result.pum_m2 == pytest.approx(500 * 5 * 0.75)
    assert any("n = n_max" in line for line in result.zalozenia)


def test_conflicting_height_with_floors_also_uses_n_max():
    items = given(floors=5)
    items[1] = Constraint(
        parameter="max_wysokosc", status="conflicting", value=99.0, quote="q", section="§ 1"
    )
    assert pum_per_1000m2(items, CFG).pum_m2 == pum_per_1000m2(given(height=None, floors=5), CFG).pum_m2


def test_no_height_and_no_floors_lists_both():
    result = pum_per_1000m2(given(height=None), CFG)
    assert result.pum_m2 is None and result.ograniczenie is None
    assert result.brakuje == ["max_wysokosc", "max_kondygnacje"]


@pytest.mark.parametrize("status", ["missing", "conflicting"])
def test_intensity_missing_or_conflicting_gives_none_and_the_gap(status):
    items = given()
    items[0] = (
        Constraint(parameter="intensywnosc_max", status="missing")
        if status == "missing"
        else Constraint(parameter="intensywnosc_max", status=status, value=2.0, quote="q", section="§ 1")
    )
    result = pum_per_1000m2(items, CFG)
    assert result.pum_m2 is None and result.brakuje == ["intensywnosc_max"] and result.zalozenia == []


def test_missing_pbc_gives_none_but_zero_pbc_is_a_value():
    assert pum_per_1000m2(given(pbc=None), CFG).brakuje == ["min_pbc"]
    zero = pum_per_1000m2(given(intensity=9.0, height=9, pbc=0), CFG)
    assert zero.pum_m2 == pytest.approx(1000 * 3 * 0.75) and zero.brakuje == []


def test_everything_missing_lists_all_gaps_in_order():
    assert pum_per_1000m2([], CFG).brakuje == [
        "intensywnosc_max",
        "max_wysokosc",
        "min_pbc",
        "max_kondygnacje",
    ]


def test_zero_storeys_give_zero_with_a_warning():
    result = pum_per_1000m2(given(height=2.0), CFG)  # 2 m < one storey
    assert result.pum_m2 == 0 and any(line.startswith("Ostrzeżenie") for line in result.zalozenia)
    assert pum_per_1000m2(given(height=20, floors=0), CFG).pum_m2 == 0


def test_inferred_values_are_used():
    assert pum_per_1000m2(given(min_pbc="inferred"), CFG).pum_m2 is not None


def test_tie_names_the_intensity_limit():
    # 1000 × 3.0 = 3000 = 1000 × 3 storeys
    assert pum_per_1000m2(given(intensity=3.0, height=9, pbc=0), CFG).ograniczenie == "intensywnosc"


def test_assumptions_state_the_pbc_simplification_and_the_config_values():
    lines = pum_per_1000m2(given(), CFG).zalozenia
    assert any("A_z = A × (1 − PBC), bez w_z" in line for line in lines)
    assert any("h_k = 3 m" in line for line in lines) and any("k_PUM = 0.75" in line for line in lines)


def out_of_range_pbc(value):
    """Constraint rejects such a value, so build it around the validator: the calculator is the safety net."""
    bad = Constraint.model_construct(
        parameter="min_pbc", status="verified", value=value, quote="q", section="§ 1"
    )
    return [item for item in given() if item.parameter != "min_pbc"] + [bad]


@pytest.mark.parametrize("value", [100.5, 150, 250])
def test_pbc_above_100_gives_none_not_a_clamped_zero(value):
    result = pum_per_1000m2(out_of_range_pbc(value), CFG)
    assert result.pum_m2 is None and result.ograniczenie is None
    assert result.brakuje == ["min_pbc"] and result.zalozenia == ["PBC poza zakresem 0–100%"]


def test_pbc_negative_gives_none():
    assert pum_per_1000m2(out_of_range_pbc(-1), CFG).pum_m2 is None


def test_pbc_100_is_valid_and_gives_zero():
    result = pum_per_1000m2(given(pbc=100), CFG)
    assert result.pum_m2 == 0 and result.brakuje == []


def test_constraint_rejects_pbc_above_100_but_not_other_parameters():
    with pytest.raises(ValueError, match="between 0 and 100"):
        c("min_pbc", 250.0)
    c("min_pbc", 100.0)
    c("max_wysokosc", 250.0)  # a height of 250 m is not a percentage


@pytest.mark.parametrize(
    ("height", "expected"),
    [(12.0, 4), (10.5, 3), (11.99, 3), (2.0, 0)],
)
def test_storeys_from_height(height, expected):
    result = pum_per_1000m2(given(intensity=99.0, height=height, pbc=0), CFG)
    assert result.pum_m2 == pytest.approx(1000 * expected * 0.75)


def test_height_below_one_storey_warns():
    result = pum_per_1000m2(given(intensity=99.0, height=2.0, pbc=0), CFG)
    assert result.pum_m2 == 0 and "Ostrzeżenie: liczba kondygnacji wynosi 0, więc PUM = 0" in result.zalozenia


def conflicting(parameter, value):
    return Constraint(parameter=parameter, status="conflicting", value=value, quote="q", section="§ 1")


def replace(items, new):
    return [i for i in items if i.parameter != new.parameter] + [new]


def test_conflicting_floors_fall_back_to_height_and_say_so():
    items = replace(given(intensity=9.0, height=12.0, pbc=0), conflicting("max_kondygnacje", 2.0))
    result = pum_per_1000m2(items, CFG)
    assert result.pum_m2 == pytest.approx(1000 * 4 * 0.75)  # 4 storeys from the height, not the 2 in dispute
    assert any("Kondygnacje: sprzeczne, użyto wysokości" in line for line in result.zalozenia)


def test_missing_floors_say_which_value_was_used():
    result = pum_per_1000m2(given(), CFG)
    assert any("Kondygnacje: brak, użyto wysokości" in line for line in result.zalozenia)


def test_conflicting_height_falls_back_to_floors_and_says_so():
    items = replace(given(intensity=9.0, pbc=0, floors=5), conflicting("max_wysokosc", 99.0))
    result = pum_per_1000m2(items, CFG)
    assert result.pum_m2 == pytest.approx(1000 * 5 * 0.75)
    assert any("Wysokość: sprzeczna, użyto liczby kondygnacji z planu" in line for line in result.zalozenia)


def test_height_and_floors_both_conflicting_give_none():
    items = replace(replace(given(), conflicting("max_wysokosc", 15.0)), conflicting("max_kondygnacje", 4.0))
    result = pum_per_1000m2(items, CFG)
    assert result.pum_m2 is None and result.brakuje == ["max_wysokosc", "max_kondygnacje"]


def test_config_values_are_used():
    cfg = load_config().kalkulator
    assert pum_per_1000m2(given(intensity=9.0, height=cfg.wysokosc_kondygnacji_m, pbc=0), cfg).pum_m2 == (
        pytest.approx(1000 * cfg.wspolczynnik_pum)
    )


def labels_to_constraints(z_uchwaly: dict) -> list[Constraint]:
    out = []
    for parameter in ("intensywnosc_max", "max_wysokosc", "min_pbc", "max_kondygnacje"):
        item = z_uchwaly.get(parameter) or {}
        if item.get("value") is None:
            out.append(Constraint(parameter=parameter, status="missing"))
        else:
            out.append(c(parameter, item["value"], item["status"]))
    return out


def test_all_20_terrains_of_the_dataset_give_numbers():
    assert len(LABELS) == 20
    import json

    for path in LABELS:
        labels = json.loads(path.read_text(encoding="utf-8"))
        result = pum_per_1000m2(labels_to_constraints(labels["z_uchwaly"]), load_config().kalkulator)
        assert result.brakuje == [], path.parent.name
        assert result.pum_m2 is not None and math.isfinite(result.pum_m2) and result.pum_m2 > 0, (
            path.parent.name
        )
        assert result.ograniczenie in ("intensywnosc", "wysokosc_i_pbc")
        # never above the plain intensity limit
        intensity = labels["z_uchwaly"]["intensywnosc_max"]["value"]
        assert result.pum_m2 <= 1000 * intensity * load_config().kalkulator.wspolczynnik_pum + 1e-9
