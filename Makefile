.PHONY: help install lint format test check schema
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

schema: ## regenerate docs/openapi.yaml
	uv run python manage.py spectacular --validate --fail-on-warn --file docs/openapi.yaml

check: lint test ## lint and test
