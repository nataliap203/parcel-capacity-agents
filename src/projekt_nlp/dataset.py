"""Load MPZP cases from dataset/. Labels are deliberately kept out of Case."""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from projekt_nlp.config import ROOT

TERENY = ROOT / "dataset" / "tereny"


@dataclass(frozen=True)
class Case:
    case_id: str  # "125146__8214169"
    symbol: str  # "MW 5"
    uchwala_id: int
    plan: str
    plan_title: str
    split: str  # "dev" | "test"
    parcel_share: float
    text: str  # full text of the resolution


def _dir(case_id: str) -> Path:
    path = TERENY / case_id
    if not (path / "meta.json").is_file():
        raise FileNotFoundError(f"unknown case: {case_id}")
    return path


def load_case(case_id: str) -> Case:
    meta = json.loads((_dir(case_id) / "meta.json").read_text(encoding="utf-8"))
    return Case(
        case_id=case_id,
        symbol=meta["symbol"],
        uchwala_id=meta["uchwala_id"],
        plan=meta["plan"],
        plan_title=meta["plan_title"],
        split=meta["split"],
        parcel_share=meta["parcel_share"],
        text=(ROOT / meta["text_file"]).read_text(encoding="utf-8"),
    )


def iter_cases(split: str | None = None) -> Iterator[Case]:
    for path in sorted(TERENY.iterdir()):
        if not (path / "meta.json").is_file():
            continue
        case = load_case(path.name)
        if split is None or case.split == split:
            yield case


def load_labels(case_id: str) -> dict:
    """Ground truth. Only for evaluation: never pass it to a prompt."""
    return json.loads((_dir(case_id) / "labels.json").read_text(encoding="utf-8"))
