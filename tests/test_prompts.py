import re

import pytest

from projekt_nlp.config import load_config
from projekt_nlp.contract import PARAMETERS
from projekt_nlp.prompts import PROMPTS_DIR, SHARED, load_prompt, render_prompt

NAMES = ("ekstrakcja", "krytyk", "baseline", SHARED)


@pytest.mark.parametrize("name", NAMES)
def test_every_prompt_exists_for_configured_version(name):
    assert load_prompt(name, load_config().prompt_version)


def test_prompt_version_directory_exists():
    assert (PROMPTS_DIR / load_config().prompt_version).is_dir()


def test_rules_cover_all_parameters():
    rules = load_prompt(SHARED, "v1")
    assert all(f"`{parameter}`" in rules for parameter in PARAMETERS)


def test_b_and_s_prompts_embed_identical_rules():
    rules = load_prompt(SHARED, "v1")
    kwargs = {"symbol": "MW 5", "tekst": "t", "ekstrakcja": "e", "weryfikacja": "w", "max_tool_calls": 15}
    for name in ("ekstrakcja", "krytyk", "baseline"):
        assert rules in render_prompt(name, "v1", **kwargs)


def test_render_leaves_braces_in_values_alone():
    text = '{"a": 1} {symbol}'
    out = render_prompt("ekstrakcja", "v1", symbol="MW 5", tekst=text)
    assert text in out
    assert out.count("{symbol}") == 1  # only the one inside the value, not re-substituted
    assert not re.search(r"\{(tekst|zasady_parametrow)\}", out)


def test_render_requires_all_values():
    with pytest.raises(KeyError):
        render_prompt("ekstrakcja", "v1", symbol="MW 5")


def test_unknown_prompt_or_version_fails():
    with pytest.raises(FileNotFoundError):
        load_prompt("ekstrakcja", "v999")
