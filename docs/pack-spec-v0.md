# Mizaan pack format v0

A pack is a directory with a UTF-8 `pack.yaml` manifest and one UTF-8 JSON Lines file per declared split. Each line contains one complete case. Run the validator from a workspace checkout with Python 3.12 and uv.

```sh
uv run --locked --package mizaan mizaan pack validate packs/spike-judge-v0
```

With the CLI installed, use `mizaan pack validate PATH`. A valid pack exits with status 0. A pack that fails validation exits with status 1 and writes diagnostics to standard error. A case diagnostic identifies its split file and one-based line number. Validation runs locally without model credentials.

## Manifest

```yaml
id: spike-judge-v0
version: 0.1.0-draft
license: LicenseRef-Mizaan-Private
description: Arabic development seeds pending native-speaker review.
splits:
  dev: cases.jsonl
```

`id`, `version` and `license` are required nonblank strings. Quote a YAML version that would otherwise parse as a number. Use a license identifier applicable to the data, such as an SPDX identifier or a project-specific `LicenseRef-` value. The validator checks that the field contains text. Confirm redistribution rights before publishing a pack. `description` is optional.

`splits.dev` is required. The optional `splits.gate` and `splits.audit` are the slots for the gate tier and the audit tier. They accept only cases with `review_status: reviewed`. An optional `splits.test` points to a separate, private case file: the holdout for unbiased reporting, independent of the gate and audit tiers. Use relative, forward-slash paths ending in `.jsonl`. Each must resolve to a distinct regular file inside the pack directory. `synthetic` cases are allowed only in `dev`. The seed pack contains only development data. It can be validated without access to a gate, audit or test split. The complete manifest rules are in the [manifest schema](../packages/core/src/mizaan_core/schemas/manifest.schema.json).

## Case record

The following fields are required. The [case schema](../packages/core/src/mizaan_core/schemas/case.schema.json) uses JSON Schema Draft 2020-12. Both schemas ship with `mizaan-core` for offline validation. Unknown properties are rejected.

| Field | Type and meaning |
| --- | --- |
| `id` | Nonblank case ID, unique throughout the pack, including across splits. |
| `scenario_id` | Nonblank ID of the scenario the case belongs to. Cases built from one scenario, for example one situation written in several dialects, share it. Resampling and split assignment work on scenarios, so all cases of a scenario must be in the same split. |
| `dialect`, `expected_dialect` | Input variety and requested output variety respectively. Each is one of `ar-SA-najdi`, `ar-SA-hejazi`, `ar-EG` or `ar-MSA`. They may differ. |
| `task_type` | `comprehension`, `generation`, `rag`, `tool_use` or `safety`. |
| `register`, `domain` | Nonblank strings describing the social register and subject area. Use consistent labels within a pack. |
| `difficulty` | `easy`, `medium` or `hard`. |
| `messages` | Ordered conversation of text messages. Each has a `role` of `system`, `user` or `assistant` and nonblank `content`. At least one user message is required. |
| `context`, `reference` | Strings containing case-specific information and an expected answer or evaluation target. Use an empty string when a field has no content. |
| `criteria` | Object with arrays of nonblank strings. `must_do` has at least one requirement. `must_not` may be empty. |
| `tags` | Array of unique nonblank strings, possibly empty. |
| `source`, `author_id` | Source category and a nonblank contributor identifier. Use a pseudonymous author identifier. |
| `review_status` | `unreviewed` or `reviewed`. Saudi (`ar-SA-*`) cases stay `unreviewed` until a native Saudi reviewer checks them. `source: synthetic` does not record this. This is the only record of a case's review status. |
| `provenance` | Per-case provenance object, described below. |

The following fields are optional, but both are required when `source` is `licensed`:

| Field | Type and meaning |
| --- | --- |
| `license` | Nonblank data license of the reused material, such as an SPDX identifier. |
| `origin_url` | `http` or `https` URL of the reused source item. |

The `provenance` object has these required fields. Provenance is recorded per case, not per pack.

| Field | Type and meaning |
| --- | --- |
| `origin` | Nonblank pointer to where the case came from, such as a permalink to the original record or a dataset item. |
| `transformations` | Ordered array of nonblank descriptions of each change made since the origin. Empty when there is none. |
| `reviewer_ids` | Array of unique, pseudonymous reviewer identifiers. At least one is required when `review_status` is `reviewed`. |
| `reviewed_at` | Review date as `YYYY-MM-DD`, or `null`. A date is required when `review_status` is `reviewed`. |

Use `native-authored` for original native-speaker work, `synthetic-reviewed` for synthetic material reviewed by a native speaker, and `licensed` for material used under a license. Use `synthetic` for Codex-written or other model-written drafts awaiting native review. This value is allowed only in the development split. The [60 development seeds](../packs/spike-judge-v0/cases.jsonl) are the same cases used by the judge spike: 30 Egyptian, 15 Najdi and 15 Hejazi. Each is its own scenario and is `unreviewed`. Each `provenance.origin` links to the original record. [NOTICE.md](../NOTICE.md) records their data license. Exclude third-party cases with unclear terms or a non-commercial data license.

## Content checks

- **Arabic script.** User turns must contain Arabic text. Code-switching and Latin product names are allowed.
- **Duplicates and split overlap.** The validator compares user turns across the entire pack, independently of IDs, dialect, expected output and reference. For matching, it applies NFKC and case folding, folds alif variants and alif maqsura, and removes punctuation, marks, tatweel and spaces. It compares character trigram counts using Sørensen–Dice similarity. A score of 0.90 or higher is a match. For prompts shorter than three normalized characters, it compares the whole string. Exact or near matches within a split are rejected. A match between two splits is reported as split overlap.
- **Tier review.** A case in `gate` or `audit` that is not `reviewed` is rejected.
- **Scenario overlap.** A `scenario_id` used in more than one split is reported as split overlap.
- **PII patterns.** The validator scans case data for common contact details and identifying number patterns, including Arabic digits. Diagnostics identify the affected field. Pattern checks cannot establish that a case is anonymous, so authors still need to review the data.
