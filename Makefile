.PHONY: help install test lint format check example paragraphs fragments retrieval-report

help:  ## Show available targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  %-12s %s\n", $$1, $$2}'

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

CASE ?= 125276__8214143
paragraphs:  ## Print parsed units: make paragraphs [CASE=<case_id>] [PAR=<nr §>]
	uv run python -m projekt_nlp.tools.paragraphs $(CASE) $(if $(PAR),--par $(PAR))

fragments:  ## Print fragments chosen for a terrain: make fragments [CASE=<case_id>] [FULL=1]
	uv run python -m projekt_nlp.tools.retrieval $(CASE) $(if $(FULL),--full)

retrieval-report:  ## Retrieval check on all cases: label hits and fragment length (no LLM)
	uv run python scripts/retrieval_report.py
