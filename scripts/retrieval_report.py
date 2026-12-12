"""Retrieval check without an LLM: are the labelled § among the fragments, and how long are they."""

import re
import sys
from dataclasses import dataclass

from projekt_nlp.dataset import Case, iter_cases, load_labels
from projekt_nlp.tools.retrieval import fragments_for

SECTION = re.compile(r"§ (\d+[a-z]?)(?: ust\. (\d+))?")
CHARS_PER_TOKEN = 3.0  # rough estimate for Polish legal text; no tokenizer call needed
TOKEN_LIMIT = 20_000


@dataclass(frozen=True)
class Row:
    case_id: str
    symbol: str
    sections: int  # labelled sections to find
    missed: tuple[str, ...]  # labelled sections that are not among the fragments
    fragments: int
    chars: int

    @property
    def hit(self) -> bool:
        return not self.missed

    @property
    def tokens(self) -> int:
        return round(self.chars / CHARS_PER_TOKEN)


def evaluate_case(case: Case) -> Row:
    fragments = fragments_for(case)
    found = {(unit.paragraf, unit.ustep) for unit in fragments}
    sections = {
        item["section"] for item in load_labels(case.case_id)["z_uchwaly"].values() if item["section"]
    }
    missed = []
    for section in sorted(sections):
        paragraf, ustep = SECTION.match(section).groups()
        ok = (paragraf, ustep) in found if ustep else any(p == paragraf for p, _ in found)
        if not ok:
            missed.append(section)
    return Row(
        case.case_id,
        case.symbol,
        len(sections),
        tuple(missed),
        len(fragments),
        sum(len(unit.tekst) for unit in fragments),
    )


def evaluate() -> list[Row]:
    return [evaluate_case(case) for case in iter_cases()]


def main() -> None:
    rows = evaluate()
    print(f"{'case':<18} {'symbol':<12} {'labels':>6} {'hit':>4} {'fragm.':>6} {'chars':>7} {'~tokens':>8}")
    for row in rows:
        print(
            f"{row.case_id:<18} {row.symbol:<12} {row.sections:>6} {'yes' if row.hit else 'NO':>4} "
            f"{row.fragments:>6} {row.chars:>7} {row.tokens:>8}"
            + (f"   missed: {', '.join(row.missed)}" if row.missed else "")
        )
    hits = sum(row.hit for row in rows)
    tokens = sorted(row.tokens for row in rows)
    print(
        f"\nhits: {hits}/{len(rows)} cases, {sum(r.sections - len(r.missed) for r in rows)}"
        f"/{sum(r.sections for r in rows)} labelled sections"
    )
    print(f"~tokens per terrain: median {tokens[len(tokens) // 2]}, max {tokens[-1]} (limit {TOKEN_LIMIT})")
    print(f"(tokens estimated as chars / {CHARS_PER_TOKEN:g})")
    if hits < len(rows) or tokens[-1] > TOKEN_LIMIT:
        sys.exit(1)


if __name__ == "__main__":
    main()
