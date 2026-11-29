"""Read Promptfoo's JSON output (``promptfoo eval -o results.json``).

``load_results`` returns per-case records for the report layer. ``report_view``
is their deterministic projection: no timings, ids or timestamps.
"""

import json
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

RESULTS_FORMAT = "mizaan.results/v0"
Status = Literal["pass", "fail", "error"]
# Promptfoo's ResultFailureReason for a provider or runtime error.
_ERROR_FAILURE_REASON = 2


class ResultsError(ValueError):
    """The file is not Promptfoo output produced from a Mizaan config."""


@dataclass(frozen=True)
class CheckOutcome:
    passed: bool
    score: float
    reason: str


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    scenario_id: str
    tier: str
    dialect: str
    expected_dialect: str
    task_type: str
    status: Status
    prompt: str | None
    output: str | None
    error: str | None
    checks: Mapping[str, CheckOutcome]
    latency_ms: int | None
    cost: Decimal | None


@dataclass(frozen=True)
class RunResults:
    eval_id: str | None
    timestamp: str | None
    cases: tuple[CaseResult, ...]


def _text(value: object) -> str | None:
    if value is None or isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


def _case(row: Mapping[str, Any]) -> CaseResult:
    metadata = row.get("testCase", {}).get("metadata") or {}
    if "case_id" not in metadata:
        raise ResultsError("result row has no Mizaan case metadata")
    grading = row.get("gradingResult") or {}
    checks = {
        component["assertion"]["metric"]: CheckOutcome(
            passed=bool(component.get("pass")),
            score=float(component.get("score", 0)),
            reason=str(component.get("reason", "")),
        )
        for component in grading.get("componentResults") or []
        if (component.get("assertion") or {}).get("metric")
    }
    error = row.get("error")
    status: Status
    if error and (row.get("failureReason") == _ERROR_FAILURE_REASON or not checks):
        status = "error"
    else:
        status = "pass" if row.get("success") else "fail"
    response = row.get("response") or {}
    latency = row.get("latencyMs")
    cost = row.get("cost")
    return CaseResult(
        case_id=metadata["case_id"],
        scenario_id=metadata["scenario_id"],
        tier=metadata["tier"],
        dialect=metadata["dialect"],
        expected_dialect=metadata["expected_dialect"],
        task_type=metadata["task_type"],
        status=status,
        prompt=_text((row.get("prompt") or {}).get("raw")),
        output=_text(response.get("output")),
        error=_text(error) if status == "error" else None,
        checks=checks,
        latency_ms=int(latency) if latency is not None else None,
        cost=Decimal(str(cost)) if cost is not None else None,
    )


def parse_results(document: Mapping[str, Any]) -> RunResults:
    try:
        rows = document["results"]["results"]
    except (KeyError, TypeError) as exc:
        raise ResultsError("not a Promptfoo results file") from exc
    return RunResults(
        eval_id=document.get("evalId"),
        timestamp=document["results"].get("timestamp"),
        cases=tuple(_case(row) for row in rows),
    )


def load_results(path: Path) -> RunResults:
    try:
        # Decimal keeps costs exact; scores are converted to float per check.
        document = json.loads(path.read_text(encoding="utf-8"), parse_float=Decimal)
    except (OSError, ValueError) as exc:
        raise ResultsError(f"{path}: unreadable Promptfoo results") from exc
    return parse_results(document)


def _pass_rate(passed: int, total: int) -> float:
    return round(passed / total, 4) if total else 0.0


def report_view(run: RunResults) -> dict[str, Any]:
    """Deterministic summary and per-case records, ordered by scenario and case."""
    cases = sorted(run.cases, key=lambda case: (case.scenario_id, case.case_id))
    statuses = Counter(case.status for case in cases)
    by_dialect: dict[str, dict[str, Any]] = {}
    for dialect in sorted({case.dialect for case in cases}):
        subset = [case for case in cases if case.dialect == dialect]
        passed = sum(case.status == "pass" for case in subset)
        by_dialect[dialect] = {
            "cases": len(subset),
            "pass": passed,
            "pass_rate": _pass_rate(passed, len(subset)),
        }
    return {
        "format": RESULTS_FORMAT,
        "summary": {
            "cases": len(cases),
            "pass": statuses["pass"],
            "fail": statuses["fail"],
            "error": statuses["error"],
            "by_dialect": by_dialect,
        },
        "cases": [
            {
                "case_id": case.case_id,
                "scenario_id": case.scenario_id,
                "tier": case.tier,
                "dialect": case.dialect,
                "expected_dialect": case.expected_dialect,
                "task_type": case.task_type,
                "status": case.status,
                "output": case.output,
                "checks": {
                    name: {"pass": outcome.passed, "score": round(outcome.score, 4)}
                    for name, outcome in sorted(case.checks.items())
                },
            }
            for case in cases
        ],
    }
