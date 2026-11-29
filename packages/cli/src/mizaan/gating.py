"""``mizaan gate``: apply the gates in ``mizaan.yaml`` to a run.

Exit codes: 0 every gate passed, 1 a gate failed, 2 the gate could not be
evaluated (tool or infrastructure error, budget stop, errored cases, no gates,
or a gate that selects no cases). A gate is never passed by default.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from mizaan.project import Gate
from mizaan.runs import Run

PASS, GATE_FAILED, TOOL_ERROR = 0, 1, 2


@dataclass(frozen=True)
class GateResult:
    gate: Gate
    passed_cases: int
    total: int

    @property
    def value(self) -> float | None:
        return self.passed_cases / self.total if self.total else None

    @property
    def passed(self) -> bool:
        value = self.value
        return value is not None and value >= self.gate.min_pass_rate


def evaluate(run: Run, gates: Sequence[Gate]) -> list[GateResult]:
    results = []
    for gate in gates:
        selected = [
            item.case
            for item in run.cases
            if (gate.suite is None or item.suite == gate.suite)
            and (gate.dialect is None or item.case.dialect == gate.dialect)
            and (gate.tier is None or item.case.tier == gate.tier)
        ]
        if gate.check is None:
            outcomes = [case.status == "pass" for case in selected]
        else:
            outcomes = [
                case.checks[gate.check].passed
                for case in selected
                if gate.check in case.checks
            ]
        results.append(GateResult(gate, sum(outcomes), len(outcomes)))
    return results


def decide(run: Run, gates: Sequence[Gate]) -> tuple[int, list[str]]:
    """Return the exit code and the lines to print."""
    if run.status != "completed":
        reason = run.manifest.get("status_reason") or "run did not complete"
        label = "budget stop" if run.status == "budget_stopped" else run.status
        return TOOL_ERROR, [f"run {run.id} is not usable ({label}): {reason}"]
    errored = sum(item.case.status == "error" for item in run.cases)
    if errored:
        return TOOL_ERROR, [
            f"{errored} cases errored in run {run.id}; fix the target and run again"
        ]
    if not gates:
        return TOOL_ERROR, ["no gates in mizaan.yaml; refusing to pass by default"]
    lines = []
    code = PASS
    for result in evaluate(run, gates):
        gate = result.gate
        value = result.value
        if value is None:
            lines.append(f"ERROR {gate.name}: no cases match this gate")
            code = TOOL_ERROR
            continue
        verdict = "PASS " if result.passed else "FAIL "
        lines.append(
            f"{verdict} {gate.name}: {value:.1%} ({result.passed_cases}/{result.total})"
            f" needs >= {gate.min_pass_rate:.1%}"
        )
        if not result.passed and code == PASS:
            code = GATE_FAILED
    return code, lines
