# `mizaan` CLI v0

`mizaan` is the product interface. Under the hood it generates Promptfoo configs with `mizaan-core`'s adapter and runs `promptfoo eval`. Users edit `mizaan.yaml` and packs, never `promptfooconfig.yaml`.

## Quick start

You need Python 3.12 and Node.js 22.22 or later. Mizaan runs the pinned Promptfoo through `npx` when the project has no local copy.

```sh
pip install ./packages/core ./packages/cli   # from a clone, until the package is published (#11)
mizaan init my-eval && cd my-eval
mizaan run      # promptfoo eval against the demo bot, then .mizaan/runs/<id>/report.html
mizaan gate     # 0 pass, 1 gate failed, 2 tool or infrastructure error
```

`init` writes `mizaan.yaml`, a demo bot (`demo_bot.py`, a Promptfoo Python provider that calls no model) and `.gitignore` (which ignores `.mizaan/`). It also pulls the starter pack into `packs/`. On a clean machine the commands above take about two minutes, mostly for downloading Promptfoo once.

## Commands

| Command | What it does | Exit codes |
| --- | --- | --- |
| `init [DIR] [--pack ID] [--registry R] [--force]` | Scaffold a project and pull a starter pack. | 0, 2 |
| `packs list [--registry R]` | List packs in a registry. | 0, 2 |
| `packs pull ID [--dest packs] [--force] [--registry R]` | Download a pack, validate it, then move it into place. | 0, 2 |
| `pack validate DIR` | Validate a local pack (shipped in #28). | 0, 1 |
| `run [-c mizaan.yaml] [--run-id ID] [--quiet]` | Build each suite's Promptfoo config, run `promptfoo eval` with streamed progress, store the results and write `report.html`. | 0 completed, 2 failed or budget stop |
| `report [RUN] [--html FILE]` | Print a per-dialect summary; `--html` writes the static report. | 0, 2 |
| `diff BEFORE AFTER [--resamples N] [--confidence C] [--seed S] [--json]` | Compare two runs with bootstrap confidence intervals. | 0, 2 |
| `gate [RUN]` | Apply the gates in `mizaan.yaml`. | 0 pass, 1 gate failed, 2 tool or infrastructure error |
| `judge calibrate [RUN] [--per-dialect N] [--seed S] [--out DIR]` | Export the human-agreement rating set from a run's replies. | 0, 2 |

`RUN` is a run id or run directory; without it, a command uses the latest run.

## `mizaan.yaml`

```yaml
target:            # one Promptfoo custom provider, see promptfoo-adapter-v0.md
  id: file://demo_bot.py
  label: demo-bot
suites:            # each suite runs as one promptfoo eval
  - name: starter
    pack: packs/spike-judge-v0
    splits: [dev]  # optional; defaults to every declared split
judge:
  panel: []        # LLM judges arrive with #7; must be empty in v0
gates:
  - name: overall
    min_pass_rate: 0.5
  - name: Najdi MSA leak
    check: msa_leak          # optional: rate of this check instead of whole cases
    dialect: ar-SA-najdi     # optional filters: dialect, tier, suite
    min_pass_rate: 0.9
budget:
  max_requests: 500          # checked before any target call
  max_cost_usd: "5.00"       # decimal string; checked after each suite
concurrency: 4
registry: github:sa3d01/mizaan-eval/packs@main   # optional
checks: {}                   # optional check settings
```

## Runs

`mizaan run` writes `.mizaan/runs/<run id>/`, next to `mizaan.yaml`:

- `run.json`: the run manifest. It holds the status (`completed`, `budget_stopped` or `failed`) and the reason, the Mizaan and pinned Promptfoo versions, and the `mizaan.yaml` path and SHA-256. It also records the target id and label (never the target config, which can hold credentials), the check settings, the judge panel, the budget with planned requests and accumulated cost, and each suite's pack id, version, splits and case count.
- `suites/<suite>/promptfooconfig.yaml` and `suites/<suite>/results.json`: the generated config and Promptfoo's JSON output.
- `report.html`: one self-contained page with summary cards, a heatmap of pass rates by dialect and check, and the failed or errored cases.

Promptfoo state stays in `.mizaan/promptfoo/`. Telemetry, update checks and sharing are off, and responses are not cached between runs.

**Budget.** If the planned target requests exceed `max_requests`, the run stops before any call. Accumulated cost is compared with `max_cost_usd` after each suite, because Promptfoo cannot stop an eval midway. Costs are summed as `Decimal`. Either stop marks the run `budget_stopped`. `run` then exits 2, and `gate` returns 2 for that run, never a pass.

**Gate.** `gate` returns 2 in any of these cases:

- the run did not complete;
- any case errored (the target or Promptfoo failed);
- `mizaan.yaml` has no gates;
- a gate matches no cases.

Otherwise it returns 1 if any gate's pass rate is below `min_pass_rate`, and 0 if none is.

## `diff`

Cases are paired by suite and case id. For the overall pass rate, each dialect's pass rate and each check's pass rate, `diff` reports the before and after values, the difference, and a percentile bootstrap interval. The bootstrap resamples whole scenarios (`scenario_id`) with replacement, because cases from one scenario are not independent. The verdict is `better` or `worse` only when the interval excludes zero. Results are reproducible for a given `--seed`.

## `judge calibrate`

`calibrate` samples up to `--per-dialect` replies (default 150, per #15) for each expected dialect, skipping errored cases. The sample and its shuffled order are deterministic for a given `--seed`. It writes two files:

- `rating-sheet.csv`: UTF-8 with a byte order mark for spreadsheets. It uses the judge spike's columns: `item_id, dialect, user_message, response, score_1to5, comment`. `dialect` is the dialect the reply should be in.
- `items.json`: maps each opaque `item_id` to its run, suite, case, scenario, dialects, status and failed checks.

## Pack registries

`--registry` or `registry:` takes either a local directory with one pack per subdirectory, or `github:OWNER/REPO/PATH@REF`. The GitHub form lists packs through the GitHub contents API and downloads files from `raw.githubusercontent.com`. `pull` rejects unsafe pack ids and split paths, validates the downloaded pack in a staging directory, and replaces the destination only when the pack is valid.
