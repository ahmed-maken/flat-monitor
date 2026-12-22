.PHONY: help lint format typecheck test test-live check

help:
	@echo "Targets: lint, format, typecheck, test, test-live, check"

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff check --fix .
	uv run ruff format .

typecheck:
	uv run mypy src tests

test:
	uv run pytest -m "not live"

test-live:
	uv run pytest -m live -v -s

check: lint typecheck test
