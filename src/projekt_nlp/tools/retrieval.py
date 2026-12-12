"""Pick the fragments of a resolution that matter for one terrain.

Detailed provisions are found by the terrain symbol, general ones by BM25 over keywords of the
five parameters. The definitions § is always included.
"""

import math
import re
from collections import Counter, defaultdict

from projekt_nlp.contract import Parameter
from projekt_nlp.dataset import Case
from projekt_nlp.tools.paragraphs import Unit, parse_paragraphs

KEYWORDS: dict[Parameter, str] = {
    "przeznaczenie": "przeznaczenie podstawowe dopuszczalne uzupełniające funkcja zabudowa usługi",
    "intensywnosc_max": "intensywność zabudowy wskaźnik intensywności maksymalna",
    "max_wysokosc": "wysokość zabudowy maksymalna wysokość budynków m",
    "min_pbc": "powierzchnia biologicznie czynna udział minimalny",
    "max_kondygnacje": "kondygnacje liczba kondygnacji nadziemnych maksymalna",
}
DEFINITIONS = re.compile(r"\bIlekroć\b", re.IGNORECASE)
# "1. Dla terenu 1ZC-p:" - the first ustęp that is a block for one more terrain, not a lead-in.
OTHER_TERRAIN_BLOCK = re.compile(r"^(?:\d+\.\s*)?Dla\s+(?:teren|ulic|obszar)\w*\b", re.IGNORECASE)


def normalize(text: str) -> str:
    """ "24 MW" -> "24mw": no whitespace, lower case."""
    return re.sub(r"\s+", "", text).lower()


def symbol_pattern(symbol: str) -> re.Pattern[str]:
    """Match the symbol in running text, in any spacing, but only as a whole symbol.

    "1MW" must not match "11MW", "A1MW" or "1MW/U". Whitespace is allowed between any two
    characters, which is what normalizing both sides would give while keeping the boundaries.
    """
    body = r"\s*".join(re.escape(char) for char in normalize(symbol))
    return re.compile(rf"(?<![\w./-]){body}(?![\w/(]|\.\w|-\w)", re.IGNORECASE)


def _stems(text: str) -> list[str]:
    # A prefix is a cheap stemmer for Polish: "wysokość", "wysokości", "wysokością" share it.
    return [word[:6] for word in re.findall(r"\w+", text.lower())]


def bm25_rank(query: str, documents: list[str], k1: float = 1.5, b: float = 0.75) -> list[tuple[int, float]]:
    """Indexes of the documents with a positive BM25 score for the query, best first."""
    tokens = [_stems(doc) for doc in documents]
    if not tokens:
        return []
    average = sum(map(len, tokens)) / len(tokens) or 1.0
    frequency = Counter(term for doc in tokens for term in set(doc))
    scores = []
    for index, doc in enumerate(tokens):
        counts = Counter(doc)
        score = 0.0
        for term in set(_stems(query)):
            if term not in counts:
                continue
            idf = math.log(1 + (len(tokens) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = counts[term]
            score += idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(doc) / average))
        if score > 0:
            scores.append((index, score))
    return sorted(scores, key=lambda pair: (-pair[1], pair[0]))


def _is_detailed(unit: Unit) -> bool:
    """Chapters with provisions for single terrains ("Ustalenia szczegółowe dla terenów")."""
    heading = (unit.naglowek or "").lower()
    return "szczegółow" in heading and "zasad" not in heading


def terrain_units(units: list[Unit], symbol: str) -> tuple[set[int], set[str]]:
    """Detailed provisions of one terrain: (indexes of the units, § numbers they belong to).

    The symbol in the lead of a § takes the whole §. The symbol in an ustęp takes that ustęp and the
    first unit of its § (the lead-in), unless that one is the block of another terrain
    ("1. Dla terenu 1ZC-p:"), whose values would be mistaken for ours."""
    by_paragraph: dict[str, list[int]] = defaultdict(list)
    for index, unit in enumerate(units):
        by_paragraph[unit.paragraf].append(index)

    pattern = symbol_pattern(symbol)
    chosen: set[int] = set()
    detailed_paragraphs: set[str] = set()
    for index, unit in enumerate(units):
        if not pattern.search(unit.tekst):
            continue
        members = by_paragraph[unit.paragraf]
        detailed_paragraphs.add(unit.paragraf)
        if unit.ustep is None:
            chosen.update(members)
        else:
            chosen.add(index)
            first = units[members[0]]
            if not (first.ustep is not None and OTHER_TERRAIN_BLOCK.match(first.tekst)):
                chosen.add(members[0])
    return chosen, detailed_paragraphs


def select_fragments(units: list[Unit], symbol: str, top_k: int = 3) -> list[int]:
    """Indexes (in the order of the resolution) of the units to show for the terrain."""
    by_paragraph: dict[str, list[int]] = defaultdict(list)
    for index, unit in enumerate(units):
        by_paragraph[unit.paragraf].append(index)

    # Detailed provisions: found by the symbol.
    chosen, detailed_paragraphs = terrain_units(units, symbol)

    # General provisions: the best units per parameter among the remaining general chapters.
    candidates = [
        index
        for index, unit in enumerate(units)
        if unit.paragraf not in detailed_paragraphs and not _is_detailed(unit)
    ]
    for keywords in KEYWORDS.values():
        ranking = bm25_rank(keywords, [units[index].tekst for index in candidates])
        chosen.update(candidates[position] for position, _ in ranking[:top_k])

    # Definitions are always needed to read the rest.
    for index, unit in enumerate(units):
        if DEFINITIONS.search(unit.tekst):
            chosen.update(by_paragraph[unit.paragraf])

    return sorted(chosen)


def fragments_for(case: Case, top_k: int = 3) -> list[Unit]:
    """Fragments of the case's resolution for its terrain, in the order of the resolution."""
    units = parse_paragraphs(case.text, case.plan)
    return [units[index] for index in select_fragments(units, case.symbol, top_k)]


def format_fragments(fragments: list[Unit]) -> str:
    """Text for a prompt: every fragment under a header like "[§ 24 ust. 2, s. 40474]"."""
    blocks = []
    for unit in fragments:
        place = f"§ {unit.paragraf}" + (f" ust. {unit.ustep}" if unit.ustep else "")
        blocks.append(f"[{place}, s. {unit.strona}]\n{unit.tekst}")
    return "\n\n".join(blocks)


def main() -> None:
    """Manual check: print the fragments chosen for a case."""
    import argparse

    from projekt_nlp.dataset import load_case

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("case_id", help='e.g. "125276__8214143"')
    parser.add_argument("--full", action="store_true", help="print the full prompt text, not a list")
    args = parser.parse_args()

    case = load_case(args.case_id)
    fragments = fragments_for(case)
    if args.full:
        print(format_fragments(fragments))
        return
    total = sum(len(u.tekst) for u in fragments)
    print(
        f"{case.case_id}  symbol {case.symbol!r}: {len(fragments)} fragments, {total} chars of {len(case.text)}"
    )
    for unit in fragments:
        place = f"§ {unit.paragraf}" + (f" ust. {unit.ustep}" if unit.ustep else "")
        print(f"[{place}, s. {unit.strona}] {unit.tekst.replace(chr(10), ' ')[:70]}")


if __name__ == "__main__":
    main()
