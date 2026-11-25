# Dialect judge feasibility study

Issue #3 uses 60 synthetic development cases across customer support, banking and everyday conversation. The pack has 30 Egyptian, 15 Najdi and 15 Hejazi cases. Each prompt has four independently rateable replies with variations in dialect use and similar intended meaning. Native review is pending. The field layout follows the draft in issue #4, with the provenance value `synthetic-reviewed-pending` required by the clarification on #3. The manifest is JSON-compatible YAML.

Run these commands from the repository root.

```sh
python spike/validate_pack.py
python spike/prepare_sheet.py
```

The first command validates this spike against the draft fields. The second checks the 240 item-to-case relationships and reproduces the shuffled CSV from opaque item IDs. It refuses to replace a changed sheet. Give the rater a copy of `rating-sheet.csv` and the Arabic guide in `RATING.md`. Keep the generation key, judge outputs and completed sheets out of the handoff. The case IDs in `items.jsonl` allow later confidence intervals to resample whole prompts.

## Judge run

The rubric file contains the verbatim v3 template from the founder’s follow-up on #3. The same anchors appear in the Arabic guide and in six instruction rows in the CSV. Those rows have an empty item ID and must be excluded from scoring. Before dispatch, obtain the three approved model IDs and total USD cap. The proposed first-party panel uses one OpenAI, one Anthropic and one Gemini model. Configure `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` and `GEMINI_API_KEY` in the execution environment.

Supply a JSON array of three objects via `--panel`. Each entry has a fully qualified LiteLLM `model` ID, the model's `max_input_tokens`, and its upper `input_usd_per_million` and `output_usd_per_million` text rates. Verify the rates for the chosen models at run time. For a single reproducible run, use the same prompt, item file, panel, database and approved cap throughout.

```sh
uv run --script spike/run_judges.py \
  --panel spike/private/panel.json \
  --prompt rubrics/dialect_adherence_v3.txt \
  --budget-usd "$SPIKE_BUDGET_USD"
```

The runner reserves funds before each call and records the raw response, token usage, score and estimated cost locally in SQLite. Completed calls are skipped on resume. If a request was interrupted after dispatch, reconcile its reservation against provider usage before retrying. Keep judge outputs hidden until the founder's scores are locked.

Analysis follows the ratings handoff. A single rater gives no estimate of human-to-human agreement. Synthetic drafting may increase apparent agreement through shared model style. Each dialect has few independent prompts. Report intervals, coverage and costs alongside the estimates, and mark any dialect without human scores as unrated.
