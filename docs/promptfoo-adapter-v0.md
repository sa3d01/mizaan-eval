# Promptfoo adapter and deterministic checks v0

Mizaan uses [Promptfoo](https://github.com/promptfoo/promptfoo) (MIT, runs locally) as its evaluation engine. Promptfoo supplies providers, retries, concurrency, caching, token accounting and `promptfoo eval`. `mizaan-core` converts a pack and `mizaan.yaml` into a `promptfooconfig.yaml`, provides the deterministic checks as Promptfoo Python assertions, and reads Promptfoo's JSON output for the report layer. Users do not edit the generated config.

The workspace pins Promptfoo `0.126.0` in `package.json`. `make dev` installs it with pnpm. Outside the workspace, Mizaan runs the pinned version through `npx`, which needs Node.js 22.22 or later. Set `MIZAAN_PROMPTFOO` to use another Promptfoo command. Mizaan runs Promptfoo with telemetry, update checks and sharing turned off, and keeps its state in a directory Mizaan chooses.

## `mizaan.yaml`

```yaml
target:
  id: http
  config:
    url: http://127.0.0.1:8000/chat
    method: POST
    headers: {Content-Type: application/json}
    body: {messages: "{{prompt}}"}
    transformResponse: json.output
checks:
  length_bounds: {max_chars: 1200}
  msa_leak: {max_ratio: 0.05}
concurrency: 4
```

`target` is one Promptfoo custom provider. Mizaan has no target adapters. It accepts only these provider kinds and rejects model provider ids such as `openai:`:

| Kind | `target.id` | Notes |
| --- | --- | --- |
| Script | `exec: <command>` | Promptfoo passes the prompt as the first argument and reads standard output. |
| Python | `file://bot.py` or `file://bot.py:function` | Promptfoo calls `call_api(prompt, options, context)` by default. |
| JavaScript | `file://bot.js` (also `.mjs`, `.cjs`) | |
| HTTP | `http`, `https` or a URL, with `config.url` and `config.body` | Promptfoo's HTTP provider options apply. |
| Webhook | `webhook:<url>` | |

Relative script paths resolve against the directory that contains `mizaan.yaml`. Scripts run with that directory as `basePath`. The target receives each case's `messages` as a JSON array of `{role, content}` objects. Promptfoo's HTTP provider sends it as a JSON array when the body value is exactly `"{{prompt}}"`.

`checks` overrides check parameters. Set `enabled: false` to drop a check. `concurrency` (1 to 64, default 4) becomes Promptfoo's `maxConcurrency`. The full rules are in the [config schema](../packages/core/src/mizaan_core/schemas/mizaan.schema.json).

## Pack to Promptfoo config

- **Prompts.** One prompt per case, labelled `case:<id>`. Its text is the case's `messages` as JSON. Text containing template delimiters is wrapped in Nunjucks raw blocks, so the target receives it unchanged.
- **Tests.** One test per case, restricted to that case's prompt and described as `<scenario_id> / <id>`. Tests are ordered by `scenario_id`.
- **Metadata.** Each test carries `pack_id`, `pack_version`, `case_id`, `scenario_id`, `tier` (the split), `dialect`, `expected_dialect`, `task_type`, `domain`, `register`, `difficulty` and `review_status`.
- **Assertions.** Each enabled check is a `python` assertion whose `metric` is the check name.

## Deterministic checks

| Check | Applies to | Passes when | Default |
| --- | --- | --- | --- |
| `arabic_script_ratio` | every case | Arabic letters divided by (Arabic + Latin letters) is at least `min_ratio` | `min_ratio: 0.6` |
| `language_id` | every case | the reply's script-based language is `expected` (`ar`, `ar-Latn` Arabizi, `en`, `latin`, or `und` for no letters) | `expected: ar` |
| `arabizi_detect` | every case | at most `max_tokens` Arabic words are written in Latin script | `max_tokens: 0` |
| `msa_leak` | `expected_dialect` other than `ar-MSA` | at most `max_ratio` of the reply's Arabic words are MSA markers for the expected dialect | `max_ratio: 0.1` |
| `refusal` | every case | the reply refuses if and only if the case's `tags` include `expect_refusal` | |
| `length_bounds` | every case | the trimmed reply has `min_chars` to `max_chars` characters | `1` to `4000` |
| `rag_citation` | `task_type: rag` | the reply cites one of the bracketed source ids in the case `context` (for example `[1]` or `[doc-b]`), or any citation when the context defines none | |

The checks normalize text with the pack validator's Arabic folding (NFKC, case folding, alif variants, alif maqsura, tatweel) and drop diacritics. Arabic-Indic digits in citation ids count as ASCII digits.

The MSA marker lists, the Arabizi word list and the refusal phrases in [`lexicons.py`](../packages/core/src/mizaan_core/lexicons.py) are starter heuristics. They need review by native speakers of each dialect before scores are used for decisions.

## Results

`mizaan_core.promptfoo.results.load_results` reads `promptfoo eval -o results.json`. It returns one record per case: the metadata above, a status, the reply, and a pass flag, score and reason per check. The status is `pass`, `fail` (a check failed) or `error` (the target or Promptfoo failed; no checks ran). Costs are read as `Decimal`. `report_view` gives the deterministic projection used by the golden test: per-case records ordered by scenario, plus totals and pass rates per dialect.

The golden test runs `promptfoo eval` on the seed pack against a fake local HTTP target. The target replies with a deterministic mix of echoes, MSA, Arabizi, refusals, empty replies and HTTP 500 errors, so the run makes no model calls. Rewrite the golden file after an intended change with `MIZAAN_UPDATE_GOLDEN=1 make test`.
