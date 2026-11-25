UV_RUN = uv run --locked --all-packages

.PHONY: dev lint type-check test check

dev:
	uv sync --locked --all-packages
	pnpm install --frozen-lockfile
	$(UV_RUN) pre-commit install

lint:
	$(UV_RUN) ruff check .
	$(UV_RUN) ruff format --check .

type-check:
	$(UV_RUN) mypy

test:
	$(UV_RUN) pytest

check: lint type-check test
