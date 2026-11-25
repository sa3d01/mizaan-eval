# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["litellm==1.111.0"]
# ///
"""Run one blind dialect-adherence panel. Use the same results database to resume."""

import argparse
import hashlib
import html
import json
import os
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from decimal import Decimal
from importlib import import_module
from pathlib import Path
from typing import Any

KEYS = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
}
OUTPUT_TOKENS = 256
MILLION = Decimal(1_000_000)


def positive(value: object) -> Decimal:
    value = Decimal(str(value))
    if not value.is_finite() or value <= 0:
        raise ValueError(
            "Token prices and the spending cap must be positive and finite"
        )
    return value


@dataclass(frozen=True)
class Judge:
    model: str
    max_input_tokens: int
    input_usd_per_million: Decimal
    output_usd_per_million: Decimal

    def cost(self, prompt_tokens: int, output_tokens: int) -> Decimal:
        return (
            prompt_tokens * self.input_usd_per_million
            + output_tokens * self.output_usd_per_million
        ) / MILLION


def load_panel(path: Path, env: Mapping[str, str]) -> list[Judge]:
    panel = []
    for row in json.loads(path.read_text(encoding="utf-8")):
        model = row["model"]
        provider, separator, name = model.partition("/")
        if provider not in KEYS or not separator or not name or "/" in name:
            raise ValueError(f"Use an explicit first-party vendor/model ID: {model}")
        context = row["max_input_tokens"]
        if type(context) is not int or context < 1:
            raise ValueError(f"Missing input context limit for {model}")
        panel.append(
            Judge(
                model,
                context,
                positive(row["input_usd_per_million"]),
                positive(row["output_usd_per_million"]),
            )
        )
    if len(panel) != 3 or {j.model.split("/")[0] for j in panel} != set(KEYS):
        raise ValueError("Panel requires one OpenAI, Anthropic and Gemini model")
    missing = [key for key in KEYS.values() if not env.get(key)]
    if missing:
        raise ValueError("Missing environment variables: " + ", ".join(missing))
    return panel


def load_items(path: Path) -> list[dict[str, str]]:
    items = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    fields = {"item_id", "case_id", "dialect", "user_message", "response"}
    for item in items:
        if set(item) != fields or not all(
            isinstance(v, str) and (v.strip() or k == "response")
            for k, v in item.items()
        ):
            raise ValueError("Expected a valid blind item")
    if not items or len({i["item_id"] for i in items}) != len(items):
        raise ValueError("Items must be nonempty with unique IDs")
    return items


def messages(
    template: str, case: dict[str, Any], item: dict[str, str]
) -> list[dict[str, str]]:
    """Fill the four v3 placeholders once; candidate text cannot introduce new markup."""
    system, marker, user = template.rstrip("\n").partition("\n\nUSER:\n")
    if not system.startswith("SYSTEM: ") or not marker:
        raise ValueError("Missing SYSTEM/USER boundary in v3 rubric")
    history = case["messages"]
    if (
        case["expected_dialect"] != item["dialect"]
        or case["expected_dialect"] not in {"ar-EG", "ar-SA-najdi", "ar-SA-hejazi"}
        or case["register"] not in {"casual", "polite", "professional"}
        or history[-1] != {"role": "user", "content": item["user_message"]}
        or any(set(m) != {"role", "content"} for m in history)
    ):
        raise ValueError(f"Case and blind item disagree: {item['item_id']}")
    values = {
        "expected_dialect": case["expected_dialect"],
        "register": case["register"],
        "messages": html.escape(json.dumps(history, ensure_ascii=False), quote=False),
        "target_output": html.escape(item["response"], quote=False),
    }
    pattern = r"\{\{(\w+)\}\}"
    if sorted(re.findall(pattern, template)) != sorted(values):
        raise ValueError("Expected exactly the four v3 prompt placeholders")
    return [
        {"role": role, "content": re.sub(pattern, lambda m: values[m[1]], part)}
        for role, part in (("system", system.removeprefix("SYSTEM: ")), ("user", user))
    ]


def load_cases(path: Path) -> dict[str, dict[str, Any]]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    cases = {row["id"]: row for row in rows}
    if len(cases) != len(rows):
        raise ValueError("Duplicate pack case ID")
    return cases


def initialize(db: sqlite3.Connection, manifest: str) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS run (id INTEGER PRIMARY KEY, manifest TEXT)")
    db.execute("""CREATE TABLE IF NOT EXISTS attempts (
        item_id TEXT, model TEXT, attempt INTEGER, state TEXT, budget_charge_usd TEXT,
        raw_json TEXT, estimated_cost_usd TEXT, score INTEGER,
        PRIMARY KEY (item_id, model, attempt))""")
    with db:
        db.execute("INSERT OR IGNORE INTO run VALUES (1, ?)", (manifest,))
        if db.execute("SELECT manifest FROM run WHERE id=1").fetchone()[0] != manifest:
            raise ValueError("Results belong to different inputs, prompt, panel or cap")


def reserve(
    db: sqlite3.Connection, judge: Judge, item_id: str, cap: Decimal
) -> int | None:
    """Commit the worst-case charge before dispatch, including on process loss."""
    amount = judge.cost(judge.max_input_tokens, OUTPUT_TOKENS)
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = db.execute(
            "SELECT state,attempt FROM attempts WHERE item_id=? AND model=? "
            "ORDER BY attempt DESC LIMIT 1",
            (item_id, judge.model),
        ).fetchone()
        attempt = 1
        if existing:
            state, previous = existing
            if state == "reserved":
                raise ValueError(
                    f"Reconcile unfinished call {item_id} / {judge.model} before retrying"
                )
            if state == "scored" or previous == 2:
                return None
            attempt = previous + 1
        used = sum(
            Decimal(row[0])
            for row in db.execute("SELECT budget_charge_usd FROM attempts")
        )
        if used + amount > cap:
            raise ValueError(f"Budget cap reached before {item_id} / {judge.model}")
        db.execute(
            "INSERT INTO attempts (item_id,model,attempt,state,budget_charge_usd) "
            "VALUES (?,?,?,'reserved',?)",
            (item_id, judge.model, attempt, str(amount)),
        )
    return attempt


def verify_prices(sdk: Any, judge: Judge) -> None:
    supported = sdk.get_supported_openai_params(model=judge.model) or []
    if not {"temperature", "response_format", "max_tokens"}.issubset(supported):
        raise ValueError(
            f"Unverified temperature, JSON or output-limit support: {judge.model}"
        )
    info = sdk.get_model_info(model=judge.model)
    if (
        not info.get("max_input_tokens")
        or judge.max_input_tokens < info["max_input_tokens"]
    ):
        raise ValueError(
            f"Approved context limit is too small or unknown: {judge.model}"
        )
    for prefix, upper in (
        ("input_cost_per_token", judge.input_usd_per_million),
        ("output_cost_per_token", judge.output_usd_per_million),
    ):
        # These calls use standard service, text only, no batch, caching tools or search.
        rates = [
            positive(value) * MILLION
            for key, value in info.items()
            if (key == prefix or key.startswith(prefix + "_above_"))
            and value is not None
        ]
        if not rates or upper < max(rates):
            raise ValueError(
                f"Missing or insufficient approved {prefix} for {judge.model}"
            )


def read_score(raw: str, candidate: str) -> int | None:
    content = json.loads(raw)["choices"][0]["message"]["content"]
    result = json.loads(content)
    if not isinstance(result, dict) or set(result) != {
        "score",
        "reasoning",
        "evidence",
    }:
        raise ValueError("Expected exactly score, reasoning and evidence")
    score, reasoning, spans = result["score"], result["reasoning"], result["evidence"]
    if not isinstance(reasoning, str) or not reasoning.strip():
        raise ValueError("Expected nonempty reasoning")
    if not isinstance(spans, list) or any(
        not isinstance(span, str) or not span.strip() or span not in candidate
        for span in spans
    ):
        raise ValueError("Evidence must contain only verbatim candidate spans")
    if score is None and reasoning == "not_applicable":
        return None
    if (
        type(score) is not int
        or not 1 <= score <= 5
        or not spans
        or reasoning == "not_applicable"
    ):
        raise ValueError(
            "Expected an integer score 1–5 with evidence, or null with not_applicable"
        )
    return score


def call_judge(
    db: sqlite3.Connection,
    sdk: Any,
    judge: Judge,
    item: dict[str, str],
    rendered: list[dict[str, str]],
    attempt: int,
) -> None:
    key = (item["item_id"], judge.model, attempt)
    response = sdk.completion(
        model=judge.model,
        messages=rendered,
        temperature=0,
        response_format={"type": "json_object"},
        max_tokens=OUTPUT_TOKENS,
        num_retries=0,
        max_retries=0,
        fallbacks=[],
        drop_params=False,
        timeout=60,
    )
    raw = response.model_dump_json(exclude_none=True)
    # Keep response and reservation even when JSON, usage or cost accounting fails.
    with db:
        db.execute(
            "UPDATE attempts SET raw_json=? WHERE item_id=? AND model=? AND attempt=?",
            (raw, *key),
        )
    usage = json.loads(raw)["usage"]
    inp, out = usage["prompt_tokens"], usage["completion_tokens"]
    if (
        type(inp) is not int
        or type(out) is not int
        or not 0 < inp <= judge.max_input_tokens
        or not 0 < out <= OUTPUT_TOKENS
    ):
        raise ValueError(f"Unverified usage for {key}")
    estimate = positive(sdk.completion_cost(completion_response=response))
    charged = max(estimate, judge.cost(inp, out))
    if charged > judge.cost(judge.max_input_tokens, OUTPUT_TOKENS):
        raise ValueError(f"Provider cost exceeds approved reservation for {key}")
    try:
        score = read_score(raw, item["response"])
        state = "scored"
    except (ValueError, KeyError, IndexError, TypeError):
        score, state = None, "invalid"
    with db:
        db.execute(
            "UPDATE attempts SET estimated_cost_usd=?, budget_charge_usd=?, state=?, score=? "
            "WHERE item_id=? AND model=? AND attempt=?",
            (str(estimate), str(charged), state, score, *key),
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, required=True)
    parser.add_argument("--budget-usd", type=positive, required=True)
    parser.add_argument("--items", type=Path, default=Path("spike/items.jsonl"))
    parser.add_argument(
        "--prompt", type=Path, default=Path("rubrics/dialect_adherence_v3.txt")
    )
    parser.add_argument(
        "--cases", type=Path, default=Path("packs/spike-judge-v0/cases.jsonl")
    )
    parser.add_argument(
        "--results", type=Path, default=Path("spike/judge-runs.sqlite3")
    )
    args = parser.parse_args()
    panel = load_panel(args.panel, os.environ)
    items = load_items(args.items)
    template = args.prompt.read_text(encoding="utf-8")
    cases = load_cases(args.cases)
    prompts = [messages(template, cases[item["case_id"]], item) for item in items]
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    sdk = import_module("litellm")
    for judge in panel:
        verify_prices(sdk, judge)

    manifest = json.dumps(
        {
            "items_sha256": hashlib.sha256(args.items.read_bytes()).hexdigest(),
            "cases_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
            "prompt_sha256": hashlib.sha256(template.encode()).hexdigest(),
            "panel": [asdict(j) for j in panel],
            "budget_usd": args.budget_usd,
            "temperature": 0,
            "max_tokens": OUTPUT_TOKENS,
            "litellm": "1.111.0",
        },
        sort_keys=True,
        default=str,
    )
    db = sqlite3.connect(args.results)
    try:
        initialize(db, manifest)
        for item, rendered in zip(items, prompts, strict=True):
            for judge in panel:
                while (
                    attempt := reserve(db, judge, item["item_id"], args.budget_usd)
                ) is not None:
                    call_judge(db, sdk, judge, item, rendered, attempt)
        invalid, exhausted = db.execute(
            "SELECT count(*), count(CASE WHEN attempt=2 THEN 1 END) FROM attempts WHERE state='invalid'"
        ).fetchone()
        print(
            f"Panel finished. Invalid outputs: {invalid}. Unscored after retry: {exhausted}. Results: {args.results}"
        )
        if exhausted:
            raise SystemExit(1)
    finally:
        db.close()


if __name__ == "__main__":
    main()
