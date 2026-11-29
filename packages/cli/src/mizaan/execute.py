"""``mizaan run``: build each suite's Promptfoo config and run ``promptfoo eval``.

Budget: the planned number of target requests is checked before anything runs,
and accumulated cost after each suite. Either limit stops the run with status
``budget_stopped``, which ``run`` and ``gate`` report as exit code 2.
"""

import hashlib
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from typing import Any

from mizaan_core.packs import Pack, load_pack
from mizaan_core.promptfoo import adapter, engine
from mizaan_core.promptfoo.results import load_results

from mizaan.project import Project
from mizaan.runs import RUN_FORMAT, Run, load_run, new_run_id, write_manifest

# Promptfoo hints that point users at Promptfoo's own UI or sharing.
_HIDDEN_PREFIXES = ("»", "Writing output to")


def _manifest(project: Project, run_id: str, packs: dict[str, Pack]) -> dict[str, Any]:
    config_bytes = project.config.path.read_bytes()
    target = project.config.target
    return {
        "format": RUN_FORMAT,
        "run_id": run_id,
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "status": "running",
        "status_reason": None,
        "versions": {
            "mizaan": version("mizaan"),
            "mizaan-core": version("mizaan-core"),
            "promptfoo": engine.PROMPTFOO_VERSION,
        },
        "config": {
            "path": str(project.config.path),
            "sha256": hashlib.sha256(config_bytes).hexdigest(),
        },
        # Only the provider id and label: target config can hold credentials.
        "target": {"id": target["id"], "label": target["label"]},
        "judge": {"panel": []},
        "checks": project.config.checks,
        "budget": {
            "max_requests": project.budget.max_requests,
            "max_cost_usd": (
                str(project.budget.max_cost_usd)
                if project.budget.max_cost_usd is not None
                else None
            ),
            "planned_requests": sum(len(pack.cases) for pack in packs.values()),
            "cost_usd": "0",
        },
        "suites": [
            {
                "name": suite.name,
                "pack_id": packs[suite.name].id,
                "pack_version": packs[suite.name].version,
                "pack_path": str(suite.pack),
                "splits": sorted({case.split for case in packs[suite.name].cases}),
                "cases": len(packs[suite.name].cases),
                "results": None,
            }
            for suite in project.suites
        ],
    }


def _stop(
    run_dir: Path, manifest: dict[str, Any], status: str, reason: str | None
) -> None:
    manifest["status"] = status
    manifest["status_reason"] = reason
    write_manifest(run_dir, manifest)


def execute_run(
    project: Project,
    *,
    run_id: str | None = None,
    on_output: Callable[[str], None] | None = None,
    python_executable: str = sys.executable,
) -> Run:
    """Run every suite. Pack and config errors raise before a run directory exists."""
    packs = {
        suite.name: load_pack(suite.pack, suite.splits) for suite in project.suites
    }
    run_id = run_id or new_run_id()
    run_dir = project.runs_dir / run_id
    manifest = _manifest(project, run_id, packs)
    write_manifest(run_dir, manifest)

    planned = manifest["budget"]["planned_requests"]
    limit = project.budget.max_requests
    if limit is not None and planned > limit:
        _stop(
            run_dir,
            manifest,
            "budget_stopped",
            f"{planned} planned target requests exceed budget.max_requests {limit}",
        )
        return load_run(run_dir)

    def forward(line: str) -> None:
        if on_output is not None and not line.lstrip().startswith(_HIDDEN_PREFIXES):
            on_output(line)

    cost = Decimal(0)
    for entry, suite in zip(manifest["suites"], project.suites, strict=True):
        suite_dir = run_dir / "suites" / suite.name
        config_path = suite_dir / "promptfooconfig.yaml"
        adapter.write_promptfoo_config(
            adapter.build_promptfoo_config(
                packs[suite.name], project.config, python_executable=python_executable
            ),
            config_path,
        )
        output = suite_dir / "results.json"
        try:
            engine.run_eval(
                config_path,
                output,
                state_dir=project.state_dir / "promptfoo",
                capture=on_output is None,
                on_output=forward if on_output is not None else None,
            )
        except engine.EngineError as exc:
            _stop(run_dir, manifest, "failed", f"suite {suite.name}: {exc}")
            return load_run(run_dir)
        entry["results"] = str(output.relative_to(run_dir))
        cost += sum(
            (case.cost for case in load_results(output).cases if case.cost is not None),
            Decimal(0),
        )
        manifest["budget"]["cost_usd"] = str(cost)
        write_manifest(run_dir, manifest)
        ceiling = project.budget.max_cost_usd
        if ceiling is not None and cost > ceiling:
            _stop(
                run_dir,
                manifest,
                "budget_stopped",
                f"cost {cost} USD after suite {suite.name} exceeds "
                f"budget.max_cost_usd {ceiling}",
            )
            return load_run(run_dir)

    _stop(run_dir, manifest, "completed", None)
    return load_run(run_dir)
