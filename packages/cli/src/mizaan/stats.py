"""Paired comparison of two runs with scenario-level bootstrap intervals.

Cases are paired by (suite, case id). Resampling draws whole scenarios with
replacement, because cases built from one scenario are not independent.
"""

import random
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

from mizaan.runs import RunCase

Key = tuple[str, str]


@dataclass(frozen=True)
class Comparison:
    metric: str
    cases: int
    before: float
    after: float
    low: float
    high: float

    @property
    def delta(self) -> float:
        return self.after - self.before

    @property
    def verdict(self) -> str:
        if self.low > 0:
            return "better"
        if self.high < 0:
            return "worse"
        return "no clear change"


@dataclass(frozen=True)
class Pairing:
    paired: int
    only_before: int
    only_after: int


def _values(item: RunCase) -> dict[str, float]:
    case = item.case
    values = {
        "pass_rate": float(case.status == "pass"),
        f"pass_rate[{case.dialect}]": float(case.status == "pass"),
    }
    for name, outcome in case.checks.items():
        values[f"check[{name}]"] = float(outcome.passed)
    return values


def _quantile(ordered: Sequence[float], q: float) -> float:
    index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[index]


def compare_runs(
    before: Sequence[RunCase],
    after: Sequence[RunCase],
    *,
    resamples: int = 2000,
    confidence: float = 0.95,
    seed: int = 0,
) -> tuple[list[Comparison], Pairing]:
    first = {(item.suite, item.case.case_id): item for item in before}
    second = {(item.suite, item.case.case_id): item for item in after}
    keys = sorted(first.keys() & second.keys())
    pairing = Pairing(
        len(keys), len(first.keys() - second.keys()), len(second.keys() - first.keys())
    )

    # Per scenario and metric: (sum before, sum after, count).
    sums: dict[Key, dict[str, list[float]]] = defaultdict(dict)
    for key in keys:
        cluster = (key[0], second[key].case.scenario_id)
        values_before, values_after = _values(first[key]), _values(second[key])
        for metric in values_before.keys() & values_after.keys():
            entry = sums[cluster].setdefault(metric, [0.0, 0.0, 0.0])
            entry[0] += values_before[metric]
            entry[1] += values_after[metric]
            entry[2] += 1
    clusters = sorted(sums)
    metrics = sorted({metric for cluster in clusters for metric in sums[cluster]})
    rng = random.Random(seed)
    draws = [rng.choices(clusters, k=len(clusters)) for _ in range(resamples)]
    tail = (1 - confidence) / 2
    results = []
    for metric in metrics:
        totals = [
            sums[cluster][metric] for cluster in clusters if metric in sums[cluster]
        ]
        total_before = sum(entry[0] for entry in totals)
        total_after = sum(entry[1] for entry in totals)
        count = sum(entry[2] for entry in totals)
        deltas = []
        for draw in draws:
            drawn_before = drawn_after = drawn_count = 0.0
            for cluster in draw:
                found = sums[cluster].get(metric)
                if found:
                    drawn_before += found[0]
                    drawn_after += found[1]
                    drawn_count += found[2]
            if drawn_count:
                deltas.append((drawn_after - drawn_before) / drawn_count)
        deltas.sort()
        results.append(
            Comparison(
                metric=metric,
                cases=int(count),
                before=total_before / count,
                after=total_after / count,
                low=_quantile(deltas, tail) if deltas else 0.0,
                high=_quantile(deltas, 1 - tail) if deltas else 0.0,
            )
        )
    order = {"pass_rate": 0}
    results.sort(key=lambda item: (order.get(item.metric, 1), item.metric))
    return results, pairing
