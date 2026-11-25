"""Export a blind CSV from the frozen items. Keep existing ratings intact."""

import argparse
import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs/spike-judge-v0/cases.jsonl"
DEFAULT_ITEMS = ROOT / "spike/items.jsonl"
DEFAULT_SHEET = ROOT / "spike/rating-sheet.csv"
RUBRIC = ROOT / "rubrics/dialect_adherence_v3.txt"
BLIND_FIELDS = ("item_id", "dialect", "user_message", "response")
COLUMNS = (*BLIND_FIELDS, "score_1to5", "comment")


def instructions() -> list[str]:
    scale = RUBRIC.read_text(encoding="utf-8").split("Scale (integers):\n")[1]
    scale = scale.split("\nRules:", 1)[0]
    anchors = re.findall(r"^ ([1-5]) = (.*(?:\n     .*)*)$", scale, re.MULTILINE)
    if [value for value, _ in anchors] != list("54321"):
        raise ValueError("Expected all five v3 rating anchors")
    return [f"{value} = {' '.join(anchor.split())}" for value, anchor in anchors] + [
        "null = Empty, refusal, or not Arabic. Reason: not_applicable."
    ]


def render(cases_path: Path, items_path: Path) -> bytes:
    cases = {
        c["id"]: c
        for c in map(json.loads, cases_path.read_text(encoding="utf-8").splitlines())
    }
    if len(cases) != 60:
        raise ValueError("Expected 60 distinct cases")
    rows = [
        json.loads(line) for line in items_path.read_text(encoding="utf-8").splitlines()
    ]
    if len({row["item_id"] for row in rows}) != len(rows):
        raise ValueError("Duplicate item ID")
    responses: dict[str, set[str]] = defaultdict(set)
    counts: Counter[str] = Counter()
    for row in rows:
        if set(row) != {*BLIND_FIELDS, "case_id"}:
            raise ValueError("Unexpected item fields")
        case_id = row["case_id"]
        case = cases[case_id]
        if (
            row["dialect"] != case["dialect"]
            or row["user_message"] != case["messages"][0]["content"]
        ):
            raise ValueError(f"Item does not match {case_id}")
        if not isinstance(row["response"], str) or not row["response"].strip():
            raise ValueError(f"Empty response for {case_id}")
        counts[case_id] += 1
        responses[case_id].add(row["response"].strip())
    if any(counts[c] != 4 or len(responses[c]) != 4 for c in cases):
        raise ValueError("Expected four different responses per case")
    # Opaque random item IDs keep this order reproducible across exports.
    rows.sort(key=lambda row: hashlib.sha256(row["item_id"].encode()).digest())
    result = io.StringIO(newline="")
    writer = csv.DictWriter(result, fieldnames=COLUMNS, lineterminator="\n")
    writer.writeheader()
    # Instruction rows have no item ID. Only identified responses receive a rating.
    for text in instructions():
        writer.writerow({"user_message": "dialect_adherence v3", "response": text})
    for row in rows:
        writer.writerow({key: row[key] for key in BLIND_FIELDS})
    return result.getvalue().encode("utf-8-sig")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_SHEET)
    output = parser.parse_args().output
    content = render(PACK, DEFAULT_ITEMS)
    if output.exists():
        if output.read_bytes() != content:
            parser.exit(
                1, f"{output} contains other data. Choose a new --output path.\n"
            )
    else:
        output.write_bytes(content)
    print(f"Verified 240 blind rows in {output.name}")


if __name__ == "__main__":
    main()
