"""Deterministic estimate of the usable floor area (PUM) for 1000 m² of land. No LLM.

Formula (documentation § 3.5), for a plot of area A:
    A_z = A × (1 − PBC/100)               footprint limit, w_z left out (see the assumptions)
    n   = min(⌊H / h_k⌋, ⌊n_max⌋)         storeys; whichever of the two the plan gives
    P_c = min(A × I_max, A_z × n)         total floor area
    PUM = P_c × k_PUM

Design decisions (not obvious, so written down; they are repeated in the README):
1. A value with status missing or conflicting is never replaced by a default: the result is None and
   `brakuje` says what is lacking. Zero is a value (PBC = 0 is valid), None is not.
   Intensity has nothing to replace it, so intensity missing or conflicting always gives None.
2. Height and storeys stand in for each other, both ways. Height missing or conflicting with a usable
   number of storeys gives n = n_max; storeys missing or conflicting with a usable height gives
   n = ⌊H / h_k⌋. Neither of them usable gives None. `zalozenia` names the value that was used.
3. PBC outside 0–100% is an extraction error (e.g. 250 instead of 25), not a value to clamp: clamping to
   100% would give PUM = 0, a believable number that comes from a mistake. The result is None. PBC = 100
   is valid and gives PUM = 0. `Constraint` rejects such a value earlier; this check is the safety net.
4. H / h_k gets a tolerance of 1e-9 added before rounding down, so 12 m / 3 m is 4 and not 3.999..., while
   10.5 m / 3 m (3.5) and 11.99 m / 3 m stay 3.
5. On a tie between the two limits the intensity limit is named."""

import math
from dataclasses import dataclass, field
from typing import Literal

from projekt_nlp.config import KalkulatorConfig
from projekt_nlp.contract import PARAMETERS, Constraint, Parameter

AREA_M2 = 1000.0  # base scenario: A = 1000 m²
USABLE = ("verified", "inferred")
PBC_OUT_OF_RANGE = "PBC poza zakresem 0–100%"


@dataclass(frozen=True)
class PumResult:
    pum_m2: float | None  # None when it cannot be calculated
    ograniczenie: Literal["intensywnosc", "wysokosc_i_pbc"] | None  # which limit was the lower one
    brakuje: list[Parameter] = field(default_factory=list)
    # Assumptions and warnings, e.g. "A_z = A × (1 − PBC), bez w_z"; when pum_m2 is None, why it is.
    zalozenia: list[str] = field(default_factory=list)


def _usable(constraint: Constraint | None) -> bool:
    return constraint is not None and constraint.status in USABLE and constraint.value is not None


def _storeys(height_m: float, storey_m: float) -> int:
    return math.floor(height_m / storey_m + 1e-9)  # decision 4


def _why_not(constraint: Constraint | None, feminine: bool) -> str:
    """Why a value was not used: "brak" or "sprzeczn[a/e]"."""
    if constraint is not None and constraint.status == "conflicting":
        return "sprzeczna" if feminine else "sprzeczne"
    return "brak"


def pum_per_1000m2(constraints: list[Constraint], cfg: KalkulatorConfig) -> PumResult:
    """PUM in m² per 1000 m² of land, and which limit (intensity or height with PBC) was reached first.

    See the module docstring for the decisions on missing, conflicting and out-of-range values."""
    by_parameter = {constraint.parameter: constraint for constraint in constraints}
    intensity = by_parameter.get("intensywnosc_max")
    height = by_parameter.get("max_wysokosc")
    pbc = by_parameter.get("min_pbc")
    floors = by_parameter.get("max_kondygnacje")

    lacking: set[Parameter] = set()
    notes: list[str] = []
    if not _usable(intensity):
        lacking.add("intensywnosc_max")
    if not _usable(pbc):
        lacking.add("min_pbc")
    elif not 0 <= pbc.value <= 100:
        lacking.add("min_pbc")
        notes.append(PBC_OUT_OF_RANGE)
    if not _usable(height) and not _usable(floors):
        lacking.update(("max_wysokosc", "max_kondygnacje"))
    if lacking:
        return PumResult(
            pum_m2=None, ograniczenie=None, brakuje=[p for p in PARAMETERS if p in lacking], zalozenia=notes
        )

    assumptions = [
        f"A = {AREA_M2:g} m²",
        "A_z = A × (1 − PBC), bez w_z (pominięto utwardzenia terenu: drogi, chodniki, miejsca postojowe)",
        f"k_PUM = {cfg.wspolczynnik_pum:g}",
    ]
    footprint = AREA_M2 * (1 - pbc.value / 100)

    storey_m = cfg.wysokosc_kondygnacji_m
    if _usable(height) and _usable(floors):
        n = min(_storeys(height.value, storey_m), math.floor(floors.value))
        assumptions.append(f"n = min(⌊H / h_k⌋, n_max) dla h_k = {storey_m:g} m")
    elif _usable(height):
        n = _storeys(height.value, storey_m)
        assumptions.append(
            f"Kondygnacje: {_why_not(floors, feminine=False)}, użyto wysokości: "
            f"n = ⌊H / h_k⌋ dla h_k = {storey_m:g} m"
        )
    else:
        n = math.floor(floors.value)
        assumptions.append(
            f"Wysokość: {_why_not(height, feminine=True)}, użyto liczby kondygnacji z planu: n = n_max"
        )
    if n == 0:
        assumptions.append("Ostrzeżenie: liczba kondygnacji wynosi 0, więc PUM = 0")

    by_intensity = AREA_M2 * intensity.value
    by_height_and_pbc = footprint * n
    ograniczenie = "intensywnosc" if by_intensity <= by_height_and_pbc else "wysokosc_i_pbc"
    return PumResult(
        pum_m2=min(by_intensity, by_height_and_pbc) * cfg.wspolczynnik_pum,
        ograniczenie=ograniczenie,
        brakuje=[],
        zalozenia=assumptions,
    )
