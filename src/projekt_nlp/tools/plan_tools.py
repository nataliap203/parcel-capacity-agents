"""Index of one resolution and the lookup tools built on it. No LLM.

B, the Source agent and the quote verification all use these functions. Every tool returns text in the
`format_fragments` shape (headers like "[§ 24 ust. 2, s. 40474]"), so the model sees the same § numbers
as in the S strategy. A tool never raises on a bad request from the model: it answers with a message."""

import re
from dataclasses import dataclass
from functools import lru_cache

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field

from projekt_nlp.config import Config
from projekt_nlp.dataset import Case, load_case
from projekt_nlp.tools.paragraphs import Unit, parse_paragraphs
from projekt_nlp.tools.retrieval import bm25_rank, format_fragments, select_fragments, terrain_units

MIN_K, MAX_K = 1, 10  # the model must not pull the whole resolution with one search
TRUNCATED = "[ucięto, użyj paragraf(numer, ustep) albo szukaj(...)]"
# "§ 16", "16", "16.", "17a", "16 ust. 26": the § number, optionally followed by the ustęp.
NUMBER = re.compile(
    r"^§?\s*(\d+)\s*([a-z]?)\s*\.?\s*(?:ust(?:ęp|\.)?\s*(\d+)\s*([a-z]?)\s*\.?)?$", re.IGNORECASE
)
USTEP = re.compile(r"^(?:ust(?:ęp|\.)?\s*)?(\d+)\s*([a-z]?)\s*\.?$", re.IGNORECASE)


@dataclass(frozen=True)
class PlanIndex:
    case: Case
    units: list[Unit]  # parse_paragraphs(case.text, case.plan)
    joined_text: str  # "\n".join(u.tekst for u in units), for verify_quote


@lru_cache(maxsize=32)
def plan_index(case_id: str) -> PlanIndex:
    """Parsed once per case. The full text lives here, never in the graph state (LangSmith stores that)."""
    case = load_case(case_id)
    units = parse_paragraphs(case.text, case.plan)
    return PlanIndex(case=case, units=units, joined_text="\n".join(unit.tekst for unit in units))


def _limit(units: list[Unit], max_chars: int) -> str:
    """Format the units, cutting on an ustęp boundary once the output would exceed the limit."""
    blocks: list[str] = []
    length = 0
    for unit in units:
        block = format_fragments([unit])
        added = len(block) + (2 if blocks else 0)
        if length + added > max_chars:
            if not blocks:  # a single ustęp longer than the limit: nothing to cut on
                blocks.append(block[:max_chars])
            return "\n\n".join([*blocks, TRUNCATED])
        blocks.append(block)
        length += added
    return "\n\n".join(blocks)


def znajdz_teren(idx: PlanIndex, symbol: str, *, max_chars: int) -> str:
    """Units with the provisions for the terrain symbol, in any spacing ("24MW" = "24 MW")."""
    indexes, _ = terrain_units(idx.units, symbol)
    if not indexes:
        return f"Brak paragrafów dla symbolu {symbol.strip()!r}."
    return _limit([idx.units[i] for i in sorted(indexes)], max_chars)


def szukaj(idx: PlanIndex, zapytanie: str, k: int = 3, *, max_chars: int) -> str:
    """The k units (1-10) that match the query best (BM25 over all units), best first."""
    try:
        k = int(k)
    except TypeError, ValueError:
        k = 3
    k = min(max(k, MIN_K), MAX_K)
    ranking = bm25_rank(zapytanie, [unit.tekst for unit in idx.units])
    if not ranking:
        return f"Brak paragrafów dla zapytania {zapytanie.strip()!r}."
    return _limit([idx.units[i] for i, _ in ranking[:k]], max_chars)


def _paragraph_key(label: str) -> tuple[int, str]:
    match = re.match(r"(\d+)([a-z]?)", label)
    return (int(match.group(1)), match.group(2)) if match else (0, label)


def _range(labels: set[str]) -> str:
    ordered = sorted(labels, key=_paragraph_key)
    first, last = ordered[0], ordered[-1]
    return f"§ {first}" if first == last else f"§ {first}–{last}"


def paragraf(idx: PlanIndex, numer: str | int, ustep: str | int | None = None, *, max_chars: int) -> str:
    """A whole § or one of its ustępy. Accepts "§ 16", "16.", "17a" and "16 ust. 26" as `numer`."""
    match = NUMBER.match(str(numer).strip())
    if not match:
        return f"Niepoprawny numer paragrafu {str(numer).strip()!r}. Podaj np. '16', '17a' albo '16 ust. 26'."
    label = f"{match.group(1)}{match.group(2).lower()}"
    wanted = f"{match.group(3)}{match.group(4).lower()}" if match.group(3) else None

    if ustep is not None and str(ustep).strip():
        step = USTEP.match(str(ustep).strip())
        if not step:
            return f"Niepoprawny numer ustępu {str(ustep).strip()!r}. Podaj np. '26'."
        wanted = f"{step.group(1)}{step.group(2).lower()}"

    members = [unit for unit in idx.units if unit.paragraf == label]
    if not members:
        labels = {unit.paragraf for unit in idx.units}
        if not labels:
            return "Uchwała nie zawiera paragrafów."
        return f"Nie ma § {label}. Uchwała ma {_range(labels)}."
    if wanted is None:
        return _limit(members, max_chars)

    chosen = [unit for unit in members if unit.ustep == wanted]
    if not chosen:
        steps = sorted({u.ustep for u in members if u.ustep}, key=_paragraph_key)
        available = f" Ustępy: {', '.join(steps)}." if steps else " Ten § nie ma ustępów."
        return f"§ {label} nie ma ustępu {wanted}.{available}"
    return _limit(chosen, max_chars)


def seed_keys(idx: PlanIndex, top_k: int) -> list[tuple[str, str | None]]:
    """The units retrieval picks for the case's terrain, as exact (§, ustęp) keys in resolution order.

    Exact to the ustęp: for 24 MW that is ("16", "26"), not all of § 16. ustep None is the unit outside
    any ustęp (the § lead-in), not the whole §."""
    return [
        (idx.units[i].paragraf, idx.units[i].ustep)
        for i in select_fragments(idx.units, idx.case.symbol, top_k)
    ]


def units_for_keys(idx: PlanIndex, keys: list[tuple[str, str | None]]) -> list[Unit]:
    """The units with exactly these keys, in resolution order. Inverse of `seed_keys`."""
    wanted = set(keys)
    return [unit for unit in idx.units if (unit.paragraf, unit.ustep) in wanted]


class _SymbolArgs(BaseModel):
    symbol: str = Field(description="Symbol terenu, np. '24 MW' albo 'B.32.MWU'. Spacje nie mają znaczenia.")


class _SearchArgs(BaseModel):
    zapytanie: str = Field(description="Słowa kluczowe, np. 'maksymalna wysokość zabudowy'.")
    k: int = Field(default=3, description="Ile wyników zwrócić (1–10).")


class _ParagraphArgs(BaseModel):
    numer: str = Field(description="Numer paragrafu, np. '16', '17a' albo '16 ust. 26'.")
    ustep: str | None = Field(default=None, description="Numer ustępu, np. '26'. Bez niego cały paragraf.")


def make_tools(idx: PlanIndex, cfg: Config) -> list[BaseTool]:
    """znajdz_teren, szukaj and paragraf as tools for an agent (B and the Source agent).

    Output length comes from `cfg.narzedzia.max_tool_output_chars`. The descriptions tell the model when
    to use which one."""
    limit = cfg.narzedzia.max_tool_output_chars

    def find_terrain(symbol: str) -> str:
        return znajdz_teren(idx, symbol, max_chars=limit)

    def search(zapytanie: str, k: int = 3) -> str:
        return szukaj(idx, zapytanie, k, max_chars=limit)

    def read_paragraph(numer: str, ustep: str | None = None) -> str:
        return paragraf(idx, numer, ustep, max_chars=limit)

    return [
        StructuredTool.from_function(
            func=find_terrain,
            name="znajdz_teren",
            args_schema=_SymbolArgs,
            description=(
                "Zwraca ustalenia szczegółowe dla terenu o podanym symbolu: ustępy, w których ten symbol "
                "występuje. Zacznij od tego narzędzia. Nie zwraca przepisów ogólnych ani definicji, do "
                "tego użyj szukaj."
            ),
        ),
        StructuredTool.from_function(
            func=search,
            name="szukaj",
            args_schema=_SearchArgs,
            description=(
                "Wyszukuje w całej uchwale ustępy pasujące do słów kluczowych (BM25), najlepsze pierwsze. "
                "Użyj do przepisów ogólnych, definicji (np. intensywności, PBC), wyjątków i odesłań. "
                "Zwraca od 1 do 10 wyników."
            ),
        ),
        StructuredTool.from_function(
            func=read_paragraph,
            name="paragraf",
            args_schema=_ParagraphArgs,
            description=(
                "Zwraca cały paragraf albo jeden jego ustęp. Użyj, gdy tekst odsyła do konkretnego "
                "paragrafu („zgodnie z § 5”) albo gdy wynik innego narzędzia został ucięty. Długie "
                "paragrafy czytaj ustęp po ustępie."
            ),
        ),
    ]
