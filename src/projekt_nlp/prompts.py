"""Load versioned prompts from prompts/<version>/<name>.md."""

import re
from functools import cache

from projekt_nlp.config import ROOT

PROMPTS_DIR = ROOT / "prompts"
SHARED = "zasady_parametrow"  # the same text goes into the B and S prompts, so only orchestration differs


@cache
def load_prompt(name: str, version: str) -> str:
    path = PROMPTS_DIR / version / f"{name}.md"
    if not path.is_file():
        raise FileNotFoundError(f"prompt {name!r} not found for version {version!r}: {path}")
    return path.read_text(encoding="utf-8").strip()


def render_prompt(name: str, version: str, **values: object) -> str:
    """Fill `{placeholder}` fields. `{zasady_parametrow}` is inserted from the shared file automatically.

    Substitution is a single pass, so braces inside the values (resolution text, JSON) are left alone.
    An unknown placeholder or a missing value raises KeyError."""
    values = {SHARED: load_prompt(SHARED, version), **values} if name != SHARED else values

    def substitute(match: re.Match[str]) -> str:
        return str(values[match.group(1)])

    return re.sub(r"\{(\w+)\}", substitute, load_prompt(name, version))
