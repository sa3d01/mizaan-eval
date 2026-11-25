Technical plan (private): https://files.instinct.com/e2m6yyvkhxhc-mizaan-technical-build-plan

Mizaan tells teams whether their Arabic LLM app works in the dialect their users speak, and whether a change made it better or worse. CLI + CI first, dashboard second.

**Principles**
1. The CLI is the product; everything works locally first.
2. Customer keys never leave their machine in the MVP (CLI-side generation, only outputs are uploaded).
3. Every score is reproducible from a run manifest (pack version, rubric version, judge models and params, CLI version).
4. Judge calibration against native speakers is a first-class feature.
5. Boring infra: one Postgres, one object store, one web service, one worker.
6. Keep the test split private.

**Stack:** Python 3.12 (uv, ruff, pytest, mypy), FastAPI, SQLAlchemy 2, Alembic, Postgres 16 (also the job queue via SKIP LOCKED), LiteLLM, Typer, Next.js + Tailwind + shadcn/ui, S3-compatible storage.

**Repo layout**
```
mizaan/
  packages/
    core/     # pack loader, case schema, runners, checks, scoring, stats (python)
    judge/    # rubric templates, judge clients (LiteLLM), cache, calibration
    cli/      # typer app, config, uploader, reporters (pypi: mizaan)
    api/      # FastAPI, auth, billing webhooks, job producers
    worker/   # judge jobs, report builds, regression stats
    web/      # Next.js dashboard (typescript)
    action/   # GitHub Action wrapper
  packs/      # open dev splits, one dir per pack
  infra/      # docker compose, terraform later
  docs/       # pack spec, rubric spec, runbooks
```

**Done when:** this layout is created (empty packages with pyproject/package.json), README written from this text, CI runs lint + tests on PR. (A README could not be committed automatically; this issue replaces it.)

**Gate discipline:** until the week 6 gate says customers will pay, only CLI, packs and judge get engineering time. No dashboard or API before then.

---
Phase: phase:1-weeks-1-2. Source plan: see issue #1.

## Local development

From a Git checkout, use GNU Make, uv 0.13.9 and Node.js 24 with pnpm 11.25.0.
Run `make dev` to sync all Python 3.12 workspace packages, install the pnpm
workspace and register the pre-commit hooks. This command exits when setup is
complete. The skeleton has no application server to start.

Run `make check` for the same lint, formatting, type and test checks used on
pull requests. To run a single check, use `make lint`, `make type-check` or
`make test`.
