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

**Gate discipline:** until the week 6 gate says customers will pay, only CLI, packs and judge get engineering time. No dashboard or API before then.

## Local development

From a Git checkout, use GNU Make, uv 0.13.9 and Node.js 24 with pnpm 11.25.0.
Run `make dev` to sync all Python 3.12 workspace packages, install the pnpm
workspace and register the pre-commit hooks. This command exits when setup is
complete. The skeleton has no application server to start.

The pre-commit hooks run Ruff lint and formatting. Run `make check` for the
full suite that CI runs on pull requests and pushes to `main`. To run a single
check, use `make lint`, `make type-check`, `make test` or `make validate-packs`.

## Quick start

Requires Python 3.12 and Node.js 22.22 or later. Mizaan runs evaluations with [Promptfoo](https://github.com/promptfoo/promptfoo) and needs no model keys for the demo.

```sh
pip install ./packages/core ./packages/cli
mizaan init my-eval && cd my-eval
mizaan run
mizaan gate
```

`mizaan run` evaluates the starter pack against a local demo bot and writes a per-dialect HTML report under `.mizaan/runs/`. The [CLI guide](docs/cli-v0.md) covers every command, `mizaan.yaml`, budgets and exit codes.

## Evaluation packs

Validate the development seeds with `uv run --locked --package mizaan mizaan pack validate packs/spike-judge-v0`.
The [v0 pack specification](docs/pack-spec-v0.md) describes the manifest, case schema and validation checks.
The [Promptfoo adapter](docs/promptfoo-adapter-v0.md) describes `mizaan.yaml`, how a pack becomes a Promptfoo config, and the deterministic checks.
