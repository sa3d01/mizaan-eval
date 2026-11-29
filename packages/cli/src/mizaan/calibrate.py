"""``mizaan judge calibrate``: export a human-agreement set from a run's replies.

The rating sheet uses the judge spike's columns (``item_id, dialect, user_message,
response, score_1to5, comment``) and is UTF-8 with a byte order mark for
spreadsheets. ``items.json`` maps each opaque ``item_id`` back to its run and case.
"""

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

from mizaan.runs import Run, RunCase

SHEET_COLUMNS = (
    "item_id",
    "dialect",
    "user_message",
    "response",
    "score_1to5",
    "comment",
)
CALIBRATION_FORMAT = "mizaan.calibration/v0"


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode("utf-8")).hexdigest()


def _user_message(prompt: str | None) -> str:
    try:
        messages = json.loads(prompt or "")
        return str([m["content"] for m in messages if m["role"] == "user"][-1])
    except (ValueError, TypeError, KeyError, IndexError):
        return prompt or ""


def sample(run: Run, per_dialect: int, seed: int) -> list[RunCase]:
    """Up to ``per_dialect`` replies per expected dialect, in a shuffled order."""
    groups: dict[str, list[RunCase]] = defaultdict(list)
    for item in run.cases:
        if item.case.status != "error" and item.case.output is not None:
            groups[item.case.expected_dialect].append(item)
    chosen = []
    for items in groups.values():
        items.sort(key=lambda item: _digest(str(seed), item.suite, item.case.case_id))
        chosen.extend(items[:per_dialect])
    chosen.sort(
        key=lambda item: _digest(str(seed), "order", item.suite, item.case.case_id)
    )
    return chosen


def export(
    run: Run, out_dir: Path, *, per_dialect: int = 150, seed: int = 0
) -> dict[str, int]:
    chosen = sample(run, per_dialect, seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    items = []
    with (out_dir / "rating-sheet.csv").open(
        "w", encoding="utf-8-sig", newline=""
    ) as stream:
        writer = csv.writer(stream)
        writer.writerow(SHEET_COLUMNS)
        for item in chosen:
            case = item.case
            item_id = _digest(run.id, item.suite, case.case_id)[:12]
            writer.writerow(
                (
                    item_id,
                    case.expected_dialect,
                    _user_message(case.prompt),
                    case.output,
                    "",
                    "",
                )
            )
            items.append(
                {
                    "item_id": item_id,
                    "suite": item.suite,
                    "case_id": case.case_id,
                    "scenario_id": case.scenario_id,
                    "dialect": case.dialect,
                    "expected_dialect": case.expected_dialect,
                    "status": case.status,
                    "failed_checks": sorted(
                        name
                        for name, outcome in case.checks.items()
                        if not outcome.passed
                    ),
                }
            )
    key = {
        "format": CALIBRATION_FORMAT,
        "run_id": run.id,
        "seed": seed,
        "per_dialect": per_dialect,
        "items": items,
    }
    (out_dir / "items.json").write_text(
        json.dumps(key, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    counts: dict[str, int] = defaultdict(int)
    for item in chosen:
        counts[item.case.expected_dialect] += 1
    return dict(sorted(counts.items()))
