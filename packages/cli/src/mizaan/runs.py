"""Run directories: ``run.json`` manifest plus one Promptfoo results file per suite.

Layout: ``.mizaan/runs/<run id>/run.json``, ``suites/<suite>/promptfooconfig.yaml``,
``suites/<suite>/results.json`` and ``report.html``.
"""

import json
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from mizaan_core.promptfoo.results import CaseResult, ResultsError, load_results

RUN_FORMAT = "mizaan.run/v0"
MANIFEST = "run.json"


class RunError(Exception):
    """A run directory is missing, incomplete or unreadable."""


@dataclass(frozen=True)
class RunCase:
    suite: str
    case: CaseResult


@dataclass(frozen=True)
class Run:
    path: Path
    manifest: dict[str, Any]
    cases: tuple[RunCase, ...]

    @property
    def id(self) -> str:
        return str(self.manifest["run_id"])

    @property
    def status(self) -> str:
        return str(self.manifest["status"])


def new_run_id(now: datetime | None = None) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    return f"{stamp}-{secrets.token_hex(2)}"


def write_manifest(run_dir: Path, manifest: dict[str, Any]) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    partial = run_dir / f".{MANIFEST}.partial"
    partial.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(partial, run_dir / MANIFEST)


def load_run(run_dir: Path) -> Run:
    try:
        manifest = json.loads((run_dir / MANIFEST).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RunError(f"{run_dir}: no readable {MANIFEST}") from exc
    if manifest.get("format") != RUN_FORMAT:
        raise RunError(f"{run_dir}: {MANIFEST} is not a {RUN_FORMAT} manifest")
    cases: list[RunCase] = []
    for suite in manifest["suites"]:
        if suite.get("results") is None:
            continue
        try:
            results = load_results(run_dir / suite["results"])
        except ResultsError as exc:
            raise RunError(f"{run_dir}: suite {suite['name']}: {exc}") from exc
        cases.extend(RunCase(suite["name"], case) for case in results.cases)
    return Run(run_dir, manifest, tuple(cases))


def resolve_run(reference: str | None, runs_dir: Path) -> Path:
    """Find a run by directory path or run id; ``None`` means the latest run."""
    if reference is None:
        candidates = sorted(
            path.parent for path in runs_dir.glob(f"*/{MANIFEST}") if path.is_file()
        )
        if not candidates:
            raise RunError(f"no runs in {runs_dir}; run `mizaan run` first")
        return candidates[-1]
    for candidate in (Path(reference), runs_dir / reference):
        if (candidate / MANIFEST).is_file():
            return candidate
    raise RunError(f"run not found: {reference}")
