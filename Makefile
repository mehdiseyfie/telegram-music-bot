SHELL := /bin/bash
POETRY := $(shell command -v poetry 2> /dev/null)

.DEFAULT_GOAL := help

.PHONY: help
help:  ## Show this help.
	@grep -E '^[a-zA-Z_%-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-24s\033[0m %s\n", $$1, $$2}'

.PHONY: install
install:  ## Install dependencies and the pre-push hook.
	@if [ -z "$(POETRY)" ]; then echo "poetry not found: https://python-poetry.org/docs/"; exit 1; fi
	@poetry config virtualenvs.in-project true --local
	@poetry install
	@if [ -d .git ]; then \
		cp scripts/prepush.py .git/hooks/pre-push && chmod u+x .git/hooks/pre-push; \
		echo "pre-push hook installed"; \
	fi

.PHONY: up
up:  ## Start the local infrastructure (postgres, redis).
	@docker compose -f docker-compose.dev.yml up -d

.PHONY: down
down:  ## Stop the local infrastructure.
	@docker compose -f docker-compose.dev.yml down

.PHONY: run
run:  ## Start the bot (long polling).
	@poetry run python -m cli run-bot

.PHONY: cli
cli:  ## List every management command.
	@poetry run python -m cli --help

.PHONY: migrate
migrate:  ## Apply pending migrations.
	@poetry run python -m cli migrate

.PHONY: makemigrations
makemigrations:  ## Autogenerate a migration from the models.
	@poetry run python -m cli makemigrations

.PHONY: resetdb
resetdb:  ## Drop and recreate every table (local/test only).
	@poetry run python -m cli reset-db

.PHONY: ping
ping:  ## Check that the database is reachable.
	@poetry run python -m cli check-db

.PHONY: lint
lint:  ## Run the linter and the type checker.
	@poetry run ruff check .
	@poetry run ruff format --check .
	@poetry run mypy app cli

.PHONY: fix
fix:  ## Autofix formatting and lints.
	@poetry run ruff format .
	@poetry run ruff check . --fix

.PHONY: pytest
pytest:  ## Run the tests against an already running test database.
	@poetry run pytest -vv --cov --cov-report=term-missing --cov-report=xml \
		-l --tb=short -n auto --timeout=30

.PHONY: test
test:  ## Start a throwaway postgres, run the tests, tear it down.
	@./scripts/run_test.sh

.PHONY: test_%
test_%:  ## Run one test by name: make test_start_replies
	@TEST_FILTER="$*" ./scripts/run_test.sh

.PHONY: test-legacy
test-legacy:  ## Run the legacy (python-telegram-bot / MySQL) suite in .venv-legacy.
	@.venv-legacy/bin/python -m pytest tests_legacy

.PHONY: checks
checks:  ## Run every check CI runs.
	@echo "  - migration tree"
	@poetry run python scripts/check_migrations.py
	@echo "  - table names"
	@poetry run python scripts/check_table_names.py
	@echo "  - lint"
	@$(MAKE) --no-print-directory lint
	@echo "checks passed"

.PHONY: clean
clean:  ## Remove caches and build artefacts.
	@find . -path ./.venv -prune -o -path ./.venv-legacy -prune -o -type d -name __pycache__ -prune -exec rm -rf {} +
	@rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml
