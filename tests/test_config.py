import pytest
from pydantic import ValidationError

from projekt_nlp.config import ModelConfig, load_config


def test_config_has_prices_and_computes_cost():
    model = load_config().model
    assert model.price_input_per_mtok > 0 and model.price_output_per_mtok > 0
    assert model.cost_usd(1_000_000, 0) == model.price_input_per_mtok
    assert model.cost_usd(0, 1_000_000) == model.price_output_per_mtok
    assert model.cost_usd(0, 0) == 0


def test_cost_is_linear_in_tokens():
    model = ModelConfig(name="m", max_tokens=1, price_input_per_mtok=2.0, price_output_per_mtok=10.0)
    assert model.cost_usd(500_000, 100_000) == pytest.approx(1.0 + 1.0)


def test_prices_are_required():
    with pytest.raises(ValidationError):
        ModelConfig(name="m", max_tokens=1)
