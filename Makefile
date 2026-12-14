.PHONY: help install lint format test check
.DEFAULT_GOAL := help

help: ## show targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/'

install: ## install dependencies with uv
	uv sync

lint: ## run ruff checks
	uv run ruff check .
	uv run ruff format --check .

format: ## apply ruff fixes and formatting
	uv run ruff check --fix .
	uv run ruff format .

test: ## run the test suite
	uv run pytest

check: lint test ## lint and test
