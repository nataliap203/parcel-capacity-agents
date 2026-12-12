"""Verify a quote against the text of a resolution, without an LLM.

Two separate answers, because H2 reports two percentages:
- `in_text`: the quote is in the resolution,
- `has_value`: the quote contains the value that was extracted from it.
"""

import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from projekt_nlp.contract import Constraint

DASHES = re.compile("[‐-―−]")  # hyphens and dashes of every kind
DOUBLE_QUOTES = re.compile("[„”“«»]")
SINGLE_QUOTES = re.compile("[‘’‚]")
# A word broken at the end of a line: "te-\nrenu". The hyphen is kept before a capital letter
# ("Warszawa-\nBielany"), where it belongs to a compound.
HYPHENATION = re.compile(r"(\w)-[ \t]*\n\s*(\w)")
DECIMAL_COMMA = re.compile(r"(?<=\d),(?=\d)")
# Numbers that are not values: "§ 9", "ust. 9", "pkt 2", "lit. c", "art. 15", and the unit m2 / m 2.
REFERENCE = re.compile(r"(§|\bust\.|\bpkt|\blit\.|\bart\.)\s*\d+[a-z]?|\bm\s*[23²³]", re.IGNORECASE)
NUMBER = re.compile(r"\d+(?:\.\d+)?")
THOUSANDS = re.compile(r"\d{1,3}(?:[ .]\d{3})+")


@dataclass(frozen=True)
class QuoteCheck:
    in_text: bool
    has_value: bool | None  # None: the value is text (przeznaczenie), which cannot be matched literally


def _join_hyphenation(match: re.Match[str]) -> str:
    before, after = match.groups()
    return before + after if after.islower() else f"{before}-{after}"


@lru_cache(maxsize=8)
def normalize(text: str) -> str:
    """Make two spellings of the same words equal: whitespace, line-broken words, dashes, quotes,
    case and the decimal separator (2,5 = 2.5)."""
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = DASHES.sub("-", text)
    text = DOUBLE_QUOTES.sub('"', SINGLE_QUOTES.sub("'", text))
    text = HYPHENATION.sub(_join_hyphenation, text)
    text = DECIMAL_COMMA.sub(".", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def numbers(text: str) -> set[float]:
    """Every number in the text, in any notation: 2,5, 2.5, 25,0, 25%, 1 200, 1.200 (= 1.2 or 1200)."""
    text = REFERENCE.sub(" ", normalize(text))
    found = {float(token) for token in NUMBER.findall(text)}
    for token in THOUSANDS.findall(text):
        found.add(float(re.sub(r"[ .]", "", token)))
    return found


def quote_in_text(quote: str, text: str) -> bool:
    quote = normalize(quote)
    return bool(quote) and quote in normalize(text)


def quote_has_value(quote: str, value: float) -> bool:
    return any(math.isclose(number, value, abs_tol=1e-9) for number in numbers(quote))


def verify_quote(quote: str, text: str, value: float | None = None) -> QuoteCheck:
    return QuoteCheck(
        in_text=quote_in_text(quote, text),
        has_value=None if value is None else quote_has_value(quote, value),
    )


def verify_constraint(constraint: Constraint, text: str) -> QuoteCheck:
    if constraint.quote is None:
        raise ValueError("a missing constraint has no quote to verify")
    return verify_quote(constraint.quote, text, constraint.value)
