import pytest
from pydantic import ValidationError

from projekt_nlp.config import ROOT, ModelConfig, load_config


def test_config_has_prices_and_computes_cost():
    model = load_config().model
    assert model.price_input_per_mtok > 0 and model.price_output_per_mtok > 0
    assert model.cost_usd(1_000_000, 0) == model.price_input_per_mtok
    assert model.cost_usd(0, 1_000_000) == model.price_output_per_mtok
    assert model.cost_usd(0, 0) == 0


def test_cost_is_linear_in_tokens():
    model = ModelConfig(name="m", max_tokens=1, price_input_per_mtok=2.0, price_output_per_mtok=10.0)
    assert model.cost_usd(500_000, 100_000) == pytest.approx(1.0 + 1.0)


def test_config_has_run_settings():
    cfg = load_config()
    assert cfg.prompt_version == "v1"
    assert cfg.retrieval.top_k == 3
    assert (cfg.llm.max_retries, cfg.llm.api_retries) == (2, 4)
    assert cfg.narzedzia.max_tool_output_chars == 8000
    calls = cfg.narzedzia.max_tool_calls
    assert (calls.baseline, calls.zrodla, calls.raport) == (15, 10, 3)
    assert cfg.zrodla.max_fragment_tokens == 20000
    assert (cfg.kalkulator.wysokosc_kondygnacji_m, cfg.kalkulator.wspolczynnik_pum) == (3.0, 0.75)


def test_unknown_key_is_rejected(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text((ROOT / "config.yaml").read_text(encoding="utf-8") + "extra: 1\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_config(path)


def test_prices_are_required():
    with pytest.raises(ValidationError):
        ModelConfig(name="m", max_tokens=1)
