import json
from pathlib import Path
from typing import Annotated, NoReturn

import typer
from mizaan_core.config import ConfigError
from mizaan_core.pack_validation import validate_pack
from mizaan_core.packs import InvalidPackError
from mizaan_core.promptfoo.engine import EngineError

from mizaan import calibrate, gating, registry, report, scaffold, stats
from mizaan.execute import execute_run
from mizaan.project import (
    CONFIG_FILE,
    DEFAULT_REGISTRY,
    STATE_DIR,
    Project,
    load_project,
)
from mizaan.runs import Run, RunError, load_run, resolve_run

app = typer.Typer(
    help="Evaluate Arabic language applications. Promptfoo runs the evaluations.",
    no_args_is_help=True,
)
pack = typer.Typer(help="Work with evaluation packs.")
packs = typer.Typer(help="List and pull packs from a registry.")
judge = typer.Typer(help="Judge tooling.")
app.add_typer(pack, name="pack")
app.add_typer(packs, name="packs")
app.add_typer(judge, name="judge")

ConfigOption = Annotated[
    Path, typer.Option("--config", "-c", help="Path to mizaan.yaml.")
]
RunArgument = Annotated[
    str | None,
    typer.Argument(help="Run id or run directory. Defaults to the latest run."),
]
RegistryOption = Annotated[
    str | None,
    typer.Option(
        "--registry",
        help="Local packs directory or github:OWNER/REPO/PATH@REF. "
        "Defaults to mizaan.yaml's registry, then the public packs.",
    ),
]

TOOL_ERROR = 2


def fail(*lines: str) -> NoReturn:
    for line in lines:
        typer.echo(line, err=True)
    raise typer.Exit(code=TOOL_ERROR)


def project_or_fail(config: Path) -> Project:
    try:
        return load_project(config)
    except ConfigError as exc:
        fail(*exc.errors)


def run_or_fail(reference: str | None, config: Path) -> tuple[Project, Run]:
    project = project_or_fail(config)
    try:
        return project, load_run(resolve_run(reference, project.runs_dir))
    except RunError as exc:
        fail(str(exc))


def registry_spec(option: str | None, config: Path) -> tuple[str, Path]:
    if option:
        return option, Path.cwd()
    if config.is_file():
        project = project_or_fail(config)
        return project.registry, project.root
    return DEFAULT_REGISTRY, Path.cwd()


@pack.command()
def validate(
    directory: Annotated[Path, typer.Argument(help="Directory containing pack.yaml.")],
) -> None:
    """Check a pack manifest and its case files."""
    errors = validate_pack(directory)
    if errors:
        for message in errors:
            typer.echo(message, err=True)
        raise typer.Exit(code=1)
    typer.echo(f"Valid pack: {directory}")


@packs.command("list")
def packs_list(
    registry_option: RegistryOption = None, config: ConfigOption = Path(CONFIG_FILE)
) -> None:
    """List the packs in a registry."""
    spec, base = registry_spec(registry_option, config)
    try:
        found = registry.list_packs(registry.open_registry(spec, base))
    except registry.RegistryError as exc:
        fail(str(exc))
    if not found:
        typer.echo(f"No packs in {spec}")
    for info in found:
        splits = ",".join(info.splits)
        typer.echo(
            f"{info.id}  {info.version}  [{splits}]  {info.description}".rstrip()
        )


@packs.command("pull")
def packs_pull(
    pack_id: Annotated[str, typer.Argument(help="Pack id, as shown by `packs list`.")],
    dest: Annotated[
        Path, typer.Option(help="Directory that receives the pack.")
    ] = Path("packs"),
    force: Annotated[bool, typer.Option(help="Replace an existing copy.")] = False,
    registry_option: RegistryOption = None,
    config: ConfigOption = Path(CONFIG_FILE),
) -> None:
    """Download a pack and validate it."""
    spec, base = registry_spec(registry_option, config)
    try:
        path = registry.pull_pack(
            registry.open_registry(spec, base), pack_id, dest, force=force
        )
    except registry.RegistryError as exc:
        fail(str(exc), *exc.errors)
    typer.echo(f"Pulled {pack_id} into {path}")


@app.command()
def init(
    directory: Annotated[
        Path, typer.Argument(help="Project directory to create or reuse.")
    ] = Path("."),
    pack_id: Annotated[
        str, typer.Option("--pack", help="Starter pack to pull.")
    ] = "spike-judge-v0",
    registry_option: RegistryOption = None,
    force: Annotated[
        bool, typer.Option(help="Overwrite mizaan.yaml and demo_bot.py.")
    ] = False,
) -> None:
    """Create mizaan.yaml, a demo bot and a starter pack."""
    config_path = directory / CONFIG_FILE
    bot_path = directory / "demo_bot.py"
    existing = [path for path in (config_path, bot_path) if path.exists()]
    if existing and not force:
        fail(f"{existing[0]} exists; pass --force to overwrite it")
    spec = registry_option or DEFAULT_REGISTRY
    directory.mkdir(parents=True, exist_ok=True)
    try:
        registry.pull_pack(
            registry.open_registry(spec, Path.cwd()),
            pack_id,
            directory / "packs",
            force=force,
        )
    except registry.RegistryError as exc:
        fail(str(exc), *exc.errors)
    if registry_option and not registry_option.startswith("github:"):
        registry_option = str(Path(registry_option).resolve())
    config_path.write_text(
        scaffold.mizaan_yaml(pack_id, registry_option), encoding="utf-8"
    )
    bot_path.write_text(scaffold.DEMO_BOT, encoding="utf-8")
    scaffold.ensure_gitignore(directory, f"{STATE_DIR}/")
    typer.echo(f"Created {config_path}, {bot_path} and packs/{pack_id}.")
    step = "mizaan run" if directory == Path(".") else f"cd {directory} && mizaan run"
    typer.echo(f"Next: {step}")


@app.command()
def run(
    config: ConfigOption = Path(CONFIG_FILE),
    run_id: Annotated[
        str | None, typer.Option(help="Name for the run directory.")
    ] = None,
    quiet: Annotated[
        bool, typer.Option(help="Do not stream Promptfoo's progress.")
    ] = False,
) -> None:
    """Generate the Promptfoo config, run promptfoo eval and write the report."""
    project = project_or_fail(config)
    if not project.suites:
        fail(f"{config}: add at least one suite to run")
    try:
        result = execute_run(
            project, run_id=run_id, on_output=None if quiet else typer.echo
        )
    except InvalidPackError as exc:
        fail(str(exc), *exc.errors)
    except EngineError as exc:
        fail(str(exc))
    if result.cases:
        html = result.path / "report.html"
        html.write_text(report.render_html(result), encoding="utf-8")
    typer.echo(report.text_summary(result))
    typer.echo(f"Results: {result.path}")
    if result.cases:
        typer.echo(f"Report:  {result.path / 'report.html'}")
    if result.status != "completed":
        raise typer.Exit(code=TOOL_ERROR)


@app.command("report")
def report_command(
    run_ref: RunArgument = None,
    html: Annotated[
        Path | None, typer.Option(help="Write a static HTML report to this file.")
    ] = None,
    config: ConfigOption = Path(CONFIG_FILE),
) -> None:
    """Summarize a run, or write its HTML report with --html."""
    _, result = run_or_fail(run_ref, config)
    typer.echo(report.text_summary(result))
    if html is not None:
        html.parent.mkdir(parents=True, exist_ok=True)
        html.write_text(report.render_html(result), encoding="utf-8")
        typer.echo(f"Report: {html}")


@app.command()
def diff(
    before: Annotated[str, typer.Argument(help="Baseline run id or directory.")],
    after: Annotated[str, typer.Argument(help="Candidate run id or directory.")],
    resamples: Annotated[int, typer.Option(min=100)] = 2000,
    confidence: Annotated[float, typer.Option(min=0.5, max=0.999)] = 0.95,
    seed: Annotated[int, typer.Option(help="Bootstrap random seed.")] = 0,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON.")] = False,
    config: ConfigOption = Path(CONFIG_FILE),
) -> None:
    """Compare two runs with scenario-level bootstrap confidence intervals."""
    _, first = run_or_fail(before, config)
    _, second = run_or_fail(after, config)
    comparisons, pairing = stats.compare_runs(
        first.cases,
        second.cases,
        resamples=resamples,
        confidence=confidence,
        seed=seed,
    )
    if not comparisons:
        fail("the runs share no cases")
    if as_json:
        payload = {
            "before": first.id,
            "after": second.id,
            "confidence": confidence,
            "resamples": resamples,
            "seed": seed,
            "paired_cases": pairing.paired,
            "only_before": pairing.only_before,
            "only_after": pairing.only_after,
            "metrics": [
                {
                    "metric": item.metric,
                    "cases": item.cases,
                    "before": round(item.before, 4),
                    "after": round(item.after, 4),
                    "delta": round(item.delta, 4),
                    "ci": [round(item.low, 4), round(item.high, 4)],
                    "verdict": item.verdict,
                }
                for item in comparisons
            ],
        }
        typer.echo(json.dumps(payload, indent=2))
        return
    typer.echo(
        f"{first.id} -> {second.id}: {pairing.paired} paired cases "
        f"({pairing.only_before} only before, {pairing.only_after} only after)"
    )
    width = max(len(item.metric) for item in comparisons)
    level = f"{confidence:.0%} CI"
    typer.echo(f"{'metric':<{width}}  before   after    delta  {level:<17}  verdict")
    for item in comparisons:
        interval = f"[{item.low:+.1%}, {item.high:+.1%}]"
        typer.echo(
            f"{item.metric:<{width}}  {item.before:>6.1%}  {item.after:>6.1%}  "
            f"{item.delta:>+6.1%}  {interval:<17}  {item.verdict}"
        )


@app.command()
def gate(run_ref: RunArgument = None, config: ConfigOption = Path(CONFIG_FILE)) -> None:
    """Apply mizaan.yaml gates: exit 0 pass, 1 gate failed, 2 tool error."""
    project, result = run_or_fail(run_ref, config)
    code, lines = gating.decide(result, project.gates)
    for line in lines:
        typer.echo(line, err=code == gating.TOOL_ERROR)
    raise typer.Exit(code=code)


@judge.command("calibrate")
def judge_calibrate(
    run_ref: RunArgument = None,
    out: Annotated[
        Path | None,
        typer.Option(help="Output directory. Defaults to .mizaan/calibration/<run>."),
    ] = None,
    per_dialect: Annotated[int, typer.Option(min=1)] = 150,
    seed: Annotated[int, typer.Option(help="Sampling seed.")] = 0,
    config: ConfigOption = Path(CONFIG_FILE),
) -> None:
    """Export a human-agreement rating sheet from a run's replies."""
    project, result = run_or_fail(run_ref, config)
    out_dir = out or project.state_dir / "calibration" / result.id
    counts = calibrate.export(result, out_dir, per_dialect=per_dialect, seed=seed)
    if not counts:
        fail(f"run {result.id} has no replies to rate")
    summary = ", ".join(f"{dialect} {count}" for dialect, count in counts.items())
    typer.echo(f"Wrote {out_dir / 'rating-sheet.csv'} ({summary})")
    typer.echo(f"Item key: {out_dir / 'items.json'}")
