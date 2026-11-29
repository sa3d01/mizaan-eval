"""Locate and invoke the pinned Promptfoo CLI, the evaluation engine.

Promptfoo owns providers, retries, concurrency, caching and token accounting.
This module only finds the executable and runs ``promptfoo validate`` or
``promptfoo eval`` with telemetry and update checks turned off.
"""

import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

PROMPTFOO_VERSION = "0.126.0"
# Promptfoo exits with this code when the eval finished but some tests failed.
FAILED_TESTS_EXIT_CODE = 100


class EngineError(RuntimeError):
    """Promptfoo is missing, or it failed before producing results."""


def promptfoo_command(start: Path | None = None) -> list[str]:
    """Return the command that runs Promptfoo.

    Order: ``MIZAAN_PROMPTFOO``, a ``node_modules/.bin/promptfoo`` in ``start`` or
    a parent, the pinned version through ``npx``, then ``promptfoo`` on PATH.
    """
    override = os.environ.get("MIZAAN_PROMPTFOO")
    if override:
        # A path to an executable may contain spaces; anything else is a command line.
        return [override] if Path(override).is_file() else shlex.split(override)
    here = (start or Path.cwd()).resolve()
    name = "promptfoo.cmd" if sys.platform == "win32" else "promptfoo"
    for directory in (here, *here.parents):
        local = directory / "node_modules" / ".bin" / name
        if local.is_file():
            return [str(local)]
    npx = shutil.which("npx")
    if npx:
        return [npx, "--yes", f"promptfoo@{PROMPTFOO_VERSION}"]
    installed = shutil.which("promptfoo")
    if installed:
        return [installed]
    raise EngineError(
        "Promptfoo needs Node.js 22.22 or later. Install Node.js (it provides npx) "
        "or set MIZAAN_PROMPTFOO to a Promptfoo command."
    )


def promptfoo_env(state_dir: Path) -> dict[str, str]:
    """Environment for Promptfoo: no telemetry or update checks, local state."""
    env = dict(os.environ)
    env.update(
        PROMPTFOO_DISABLE_TELEMETRY="1",
        PROMPTFOO_DISABLE_UPDATE="1",
        PROMPTFOO_DISABLE_SHARING="1",
        PROMPTFOO_CONFIG_DIR=str(state_dir),
    )
    return env


def _run(
    args: Sequence[str],
    state_dir: Path,
    *,
    capture: bool,
    on_output: Callable[[str], None] | None = None,
) -> subprocess.CompletedProcess[str]:
    state_dir.mkdir(parents=True, exist_ok=True)
    command = [*promptfoo_command(), *args]
    env = promptfoo_env(state_dir)
    try:
        if on_output is None:
            return subprocess.run(
                command, env=env, capture_output=capture, text=True, check=False
            )
        lines = []
        with subprocess.Popen(
            command,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        ) as process:
            assert process.stdout is not None
            for line in process.stdout:
                lines.append(line)
                on_output(line.rstrip("\n"))
        return subprocess.CompletedProcess(command, process.returncode, "".join(lines))
    except OSError as exc:
        raise EngineError(f"cannot start Promptfoo: {exc.strerror}") from exc


def validate_config(config_path: Path, *, state_dir: Path) -> None:
    """Run ``promptfoo validate``; raise ``EngineError`` with its output on failure."""
    result = _run(["validate", "-c", str(config_path)], state_dir, capture=True)
    if result.returncode != 0:
        raise EngineError(
            f"promptfoo validate failed:\n{result.stdout}{result.stderr}".rstrip()
        )


def run_eval(
    config_path: Path,
    output_path: Path,
    *,
    state_dir: Path,
    use_cache: bool = False,
    capture: bool = True,
    on_output: Callable[[str], None] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run ``promptfoo eval`` and write its JSON results to ``output_path``.

    ``on_output`` receives each line of Promptfoo's output as it arrives.
    Failed tests are a normal outcome. Raise ``EngineError`` only when Promptfoo
    exits for another reason or writes no results.
    """
    args = ["eval", "-c", str(config_path), "-o", str(output_path), "--no-table"]
    if not use_cache:
        args.append("--no-cache")
    output_path.unlink(missing_ok=True)
    result = _run(args, state_dir, capture=capture, on_output=on_output)
    if (
        result.returncode not in (0, FAILED_TESTS_EXIT_CODE)
        or not output_path.is_file()
    ):
        detail = f"\n{result.stdout or ''}{result.stderr or ''}".rstrip()
        raise EngineError(f"promptfoo eval exited with {result.returncode}{detail}")
    return result
