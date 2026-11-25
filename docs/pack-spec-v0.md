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

`splits.dev` is required. An optional `splits.test` points to a separate, private case file. Use relative, forward-slash paths ending in `.jsonl`. Each must resolve to a distinct regular file inside the pack directory. The seed pack contains only development data. It can be validated without access to a private test split. The complete manifest rules are in the [manifest schema](../packages/core/src/mizaan_core/schemas/manifest.schema.json).

## Case record

The following fields are required. The [case schema](../packages/core/src/mizaan_core/schemas/case.schema.json) uses JSON Schema Draft 2020-12. Both schemas ship with `mizaan-core` for offline validation. Unknown properties are rejected.

| Field | Type and meaning |
| --- | --- |
| `id` | Nonblank case ID, unique throughout the pack, including across splits. |
| `dialect`, `expected_dialect` | Input variety and requested output variety respectively. Each is one of `ar-SA-najdi`, `ar-SA-hejazi`, `ar-EG` or `ar-MSA`. They may differ. |
| `task_type` | `comprehension`, `generation`, `rag`, `tool_use` or `safety`. |
| `register`, `domain` | Nonblank strings describing the social register and subject area. Use consistent labels within a pack. |
| `difficulty` | `easy`, `medium` or `hard`. |
| `messages` | Ordered conversation of text messages. Each has a `role` of `system`, `user` or `assistant` and nonblank `content`. At least one user message is required. |
| `context`, `reference` | Strings containing case-specific information and an expected answer or evaluation target. Use an empty string when a field has no content. |
| `criteria` | Object with arrays of nonblank strings. `must_do` has at least one requirement. `must_not` may be empty. |
| `tags` | Array of unique nonblank strings, possibly empty. |
| `source`, `author_id` | Provenance and a nonblank contributor identifier. Use a pseudonymous author identifier. |

Use `native-authored` for original native-speaker work, `synthetic-reviewed` for synthetic material reviewed by a native speaker, and `licensed` for material used under a license. Use `synthetic` for Codex-written or other model-written drafts awaiting native review. This value is allowed only in the development split. The [60 development seeds](../packs/spike-judge-v0/cases.jsonl) are the same cases used by the judge spike: 30 Egyptian, 15 Najdi and 15 Hejazi. Each has an item-level source link and recorded data license in [NOTICE.md](../NOTICE.md). Exclude third-party cases with unclear terms or a non-commercial data license.

## Content checks

- **Arabic script.** User turns must contain Arabic text. Code-switching and Latin product names are allowed.
- **Duplicates and split overlap.** The validator compares user turns across the entire pack, independently of IDs, dialect, expected output and reference. For matching, it applies NFKC and case folding, folds alif variants and alif maqsura, and removes punctuation, marks, tatweel and spaces. It compares character trigram counts using Sørensen–Dice similarity. A score of 0.90 or higher is a match. For prompts shorter than three normalized characters, it compares the whole string. Exact or near matches within a split are rejected. A match between development and test is reported as split overlap.
- **PII patterns.** The validator scans case data for common contact details and identifying number patterns, including Arabic digits. Diagnostics identify the affected field. Pattern checks cannot establish that a case is anonymous, so authors still need to review the data.
