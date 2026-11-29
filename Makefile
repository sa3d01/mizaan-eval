UV_RUN = uv run --locked --all-packages

.PHONY: dev lint type-check test validate-packs check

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

# Validate every pack directory; report all failures before exiting non-zero.
validate-packs:
	@found=0; status=0; \
	for pack in packs/*/; do \
		[ -d "$$pack" ] || continue; \
		found=1; \
		echo "Validating $$pack"; \
		$(UV_RUN) mizaan pack validate "$$pack" || status=1; \
	done; \
	if [ "$$found" -eq 0 ]; then echo "No pack directories found in packs/" >&2; exit 1; fi; \
	exit $$status

check: lint type-check test validate-packs
