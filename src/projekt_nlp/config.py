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


class RetrievalConfig(Section):
    top_k: int = Field(gt=0)  # paragraphs returned by BM25


class LlmConfig(Section):
    max_retries: int = Field(ge=0)  # retries after a validation error of the answer
    api_retries: int = Field(ge=0)  # retries after an API error
    force_answer_tool: bool  # force `odpowiedz` with tool_choice once the tool budget is used up


class MaxToolCalls(Section):
    baseline: int = Field(gt=0)  # B
    zrodla: int = Field(gt=0)  # Source agent
    raport: int = Field(gt=0)  # Report agent


class NarzedziaConfig(Section):
    max_tool_output_chars: int = Field(gt=0)
    max_tool_calls: MaxToolCalls


class ZrodlaConfig(Section):
    max_fragment_tokens: int = Field(gt=0)  # length limit of the text passed to the extraction


class KalkulatorConfig(Section):
    wysokosc_kondygnacji_m: float = Field(gt=0)  # storey height in the base scenario (A = 1000 m²)
    wspolczynnik_pum: float = Field(gt=0, le=1)  # usable floor area / total floor area


class Config(Section):
    model: ModelConfig
    prompt_version: str = Field(pattern=r"^v\d+$")
    max_critic_iterations: int = Field(ge=0)
    retrieval: RetrievalConfig
    llm: LlmConfig
    narzedzia: NarzedziaConfig
    zrodla: ZrodlaConfig
    kalkulator: KalkulatorConfig


def load_config(path: Path | str = ROOT / "config.yaml") -> Config:
    with open(path, encoding="utf-8") as file:
        return Config.model_validate(yaml.safe_load(file))
