"""Validate the development-only judge spike against the draft fields from issue #4."""

import argparse
import json
import re
import sys
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

PACK = Path(__file__).resolve().parents[1] / "packs" / "spike-judge-v0"
EXPECTED = {"ar-EG": 30, "ar-SA-najdi": 15, "ar-SA-hejazi": 15}
DOMAINS = {"banking", "customer_support", "general_chat"}
TASKS = {"comprehension", "generation", "rag", "tool_use", "safety"}
FIELDS = {
    "id",
    "dialect",
    "task_type",
    "register",
    "domain",
    "difficulty",
    "messages",
    "context",
    "reference",
    "criteria",
    "expected_dialect",
    "tags",
    "source",
    "author_id",
}
ARABIC_LETTER = re.compile(r"[ء-غف-ي]")
# Catch common contact details and long numeric identifiers in either Arabic or ASCII digits.
PII = re.compile(
    r"[\w.+-]+@[\w.-]+\.\w{2,}|(?<!\d)\+?\d(?:[ ()-]*\d){8,}(?!\d)"
    r"|\b(?:SA|EG)\s*\d{2}(?:\s*[A-Z0-9]){15,}\b",
    re.IGNORECASE,
)


def text_list(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(entry, str) and entry.strip() for entry in value
    )


def normalize(prompt: str) -> str:
    folded = unicodedata.normalize("NFKC", prompt).translate(
        str.maketrans("أإآى", "اااي", "ـ")
    )
    # Ignore vocalization, punctuation and spacing when comparing prompts.
    return "".join(char for char in folded.casefold() if char.isalnum())


def read_case(line: str) -> tuple[str, str, str, str]:
    row = json.loads(line)
    if not isinstance(row, dict) or row.keys() != FIELDS:
        raise ValueError("case fields differ from the issue #4 draft")
    for field in (
        "id",
        "author_id",
        "register",
        "difficulty",
        "dialect",
        "domain",
        "task_type",
    ):
        if not isinstance(row[field], str) or not row[field].strip():
            raise ValueError(f"empty or invalid {field}")
    if row["source"] != "synthetic-reviewed-pending":
        raise ValueError("source must be synthetic-reviewed-pending")
    if row["dialect"] not in EXPECTED or row["expected_dialect"] != row["dialect"]:
        raise ValueError("unexpected or inconsistent target dialect")
    if row["domain"] not in DOMAINS or row["task_type"] not in TASKS:
        raise ValueError("unexpected domain or task type")
    if not text_list(row["tags"]):
        raise ValueError("tags must be a list of strings")
    messages = row["messages"]
    if (
        not isinstance(messages, list)
        or len(messages) != 1
        or not isinstance(messages[0], dict)
        or messages[0].get("role") != "user"
    ):
        raise ValueError("expected one user message")
    prompt = messages[0].get("content")
    if not isinstance(prompt, str) or not ARABIC_LETTER.search(prompt):
        raise ValueError("user message must contain Arabic text")
    criteria = row["criteria"]
    if (
        not isinstance(criteria, dict)
        or criteria.keys() != {"must_do", "must_not"}
        or not all(text_list(value) for value in criteria.values())
        or not criteria["must_do"]
    ):
        raise ValueError("invalid must_do or must_not criteria")
    if not all(isinstance(row[key], str) for key in ("context", "reference")):
        raise ValueError("context and reference must be strings")
    for field in (
        prompt,
        row["context"],
        row["reference"],
        *criteria["must_do"],
        *criteria["must_not"],
    ):
        if PII.search(field):
            raise ValueError("possible contact information or personal identifier")
    return row["id"], row["dialect"], row["domain"], normalize(prompt)


def validate(directory: Path) -> None:
    # This pack's manifest uses the JSON subset of YAML.
    manifest = json.loads((directory / "pack.yaml").read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or manifest.get("id") != PACK.name:
        raise ValueError("incorrect pack id")
    if not all(
        isinstance(manifest.get(k), str) and manifest[k].strip()
        for k in ("version", "license")
    ):
        raise ValueError("version and license are required")
    if manifest.get("splits") != {"dev": "cases.jsonl"} or set(
        directory.rglob("*.jsonl")
    ) != {directory / "cases.jsonl"}:
        raise ValueError("only the development split cases.jsonl is allowed")

    counts: Counter[str] = Counter()
    domains: set[str] = set()
    prompts: dict[str, str] = {}
    with (directory / "cases.jsonl").open(encoding="utf-8") as cases:
        for number, line in enumerate(cases, start=1):
            try:
                case_id, dialect, domain, prompt = read_case(line)
            except ValueError as exc:
                raise ValueError(f"cases.jsonl:{number}: {exc}") from exc
            if case_id in prompts:
                raise ValueError(f"duplicate case id {case_id}")
            for previous_id, previous in prompts.items():
                if (
                    SequenceMatcher(None, previous, prompt, autojunk=False).ratio()
                    >= 0.90
                ):
                    raise ValueError(
                        f"near-duplicate prompts: {previous_id} and {case_id}"
                    )
            prompts[case_id] = prompt
            counts[dialect] += 1
            domains.add(domain)
    if counts != EXPECTED:
        raise ValueError(
            f"incorrect dialect counts: {dict(counts)}, expected {EXPECTED}"
        )
    if domains != DOMAINS:
        raise ValueError(f"missing domains: {sorted(DOMAINS - domains)}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=PACK)
    try:
        validate(parser.parse_args().directory)
    except (ValueError, OSError) as exc:
        print(exc, file=sys.stderr)
        return 1
    print("Validated 60 development cases: 30 Egyptian, 15 Najdi and 15 Hejazi.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
