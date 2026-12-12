.PHONY: help install test lint format check example

help:  ## Show available targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-10s %s\n", $$1, $$2}'

install:  ## Install dependencies (incl. dev)
	uv sync

test:  ## Run tests
	uv run pytest -q

lint:  ## Run ruff linter
	uv run ruff check .

format:  ## Format code with ruff
	uv run ruff format .

check:  ## Lint, check formatting and run tests (CI-style)
	uv run ruff check .
	uv run ruff format --check .
	uv run pytest -q

example:  ## Run the example graph (needs ANTHROPIC_API_KEY)
	uv run example
