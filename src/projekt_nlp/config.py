"""Validate config.yaml on startup."""

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[2]


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelConfig(Section):
    name: str
    max_tokens: int = Field(gt=0)
    temperature: float | None = Field(default=None, ge=0)
    price_input_per_mtok: float = Field(ge=0)  # USD per million input tokens
    price_output_per_mtok: float = Field(ge=0)  # USD per million output tokens

    def cost_usd(self, input_tokens: int, output_tokens: int) -> float:
        """Cost of one run, for RunTrace.cost_usd."""
        return (input_tokens * self.price_input_per_mtok + output_tokens * self.price_output_per_mtok) / 1e6


class Config(Section):
    model: ModelConfig
    max_critic_iterations: int = Field(ge=0)


def load_config(path: Path | str = ROOT / "config.yaml") -> Config:
    with open(path, encoding="utf-8") as file:
        return Config.model_validate(yaml.safe_load(file))
