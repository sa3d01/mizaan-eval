"""Render a run as one static HTML page with a per-dialect heatmap, or as text."""

from collections.abc import Sequence
from dataclasses import dataclass
from html import escape

from mizaan_core.config import CHECK_DEFAULTS

from mizaan.runs import Run, RunCase

_MAX_LISTED_CASES = 200
_EXCERPT = 240


@dataclass(frozen=True)
class Cell:
    passed: int
    total: int

    @property
    def rate(self) -> float | None:
        return self.passed / self.total if self.total else None


@dataclass(frozen=True)
class DialectRow:
    dialect: str
    overall: Cell
    errors: int
    checks: dict[str, Cell]


def check_names(cases: Sequence[RunCase]) -> list[str]:
    present = {name for item in cases for name in item.case.checks}
    ordered = [name for name in CHECK_DEFAULTS if name in present]
    return ordered + sorted(present - set(ordered))


def dialect_rows(cases: Sequence[RunCase]) -> list[DialectRow]:
    names = check_names(cases)
    rows = []
    for dialect in sorted({item.case.dialect for item in cases}):
        subset = [item.case for item in cases if item.case.dialect == dialect]
        checks = {}
        for name in names:
            ran = [case.checks[name] for case in subset if name in case.checks]
            checks[name] = Cell(sum(outcome.passed for outcome in ran), len(ran))
        rows.append(
            DialectRow(
                dialect=dialect,
                overall=Cell(
                    sum(case.status == "pass" for case in subset), len(subset)
                ),
                errors=sum(case.status == "error" for case in subset),
                checks=checks,
            )
        )
    return rows


def _percent(cell: Cell) -> str:
    rate = cell.rate
    return "–" if rate is None else f"{rate:.0%}"


def text_summary(run: Run) -> str:
    rows = dialect_rows(run.cases)
    lines = [f"Run {run.id}: {run.status}"]
    if run.manifest.get("status_reason"):
        lines.append(f"  {run.manifest['status_reason']}")
    width = max([len("dialect"), *(len(row.dialect) for row in rows)])
    lines.append(f"  {'dialect':<{width}}  cases  pass rate  errors  weakest check")
    for row in rows:
        rated = [
            (cell.rate, name)
            for name, cell in row.checks.items()
            if cell.rate is not None
        ]
        weakest = min(rated)[1] if rated else "–"
        lines.append(
            f"  {row.dialect:<{width}}  {row.overall.total:>5}  "
            f"{_percent(row.overall):>9}  {row.errors:>6}  {weakest}"
        )
    return "\n".join(lines)


def _cell(cell: Cell) -> str:
    rate = cell.rate
    if rate is None:
        return '<td class="na">–</td>'
    # Red at 50% or below, green at 100%: the useful range for a release gate.
    hue = round(120 * max(0.0, rate - 0.5) / 0.5)
    return (
        f'<td class="heat" style="--h:{hue}">'
        f"<b>{rate:.0%}</b><small>{cell.passed}/{cell.total}</small></td>"
    )


def _failures(cases: Sequence[RunCase]) -> str:
    rows = []
    failing = [item for item in cases if item.case.status != "pass"]
    for item in failing[:_MAX_LISTED_CASES]:
        case = item.case
        if case.status == "error":
            detail = escape((case.error or "error")[:_EXCERPT])
        else:
            detail = "<br>".join(
                f"<code>{escape(name)}</code> {escape(outcome.reason)}"
                for name, outcome in case.checks.items()
                if not outcome.passed
            )
        reply = escape((case.output or "")[:_EXCERPT])
        rows.append(
            f"<tr><td>{escape(item.suite)}</td><td><code>{escape(case.case_id)}</code>"
            f"</td><td>{escape(case.expected_dialect)}</td>"
            f'<td class="{case.status}">{case.status}</td><td>{detail}</td>'
            f'<td dir="auto">{reply}</td></tr>'
        )
    more = len(failing) - _MAX_LISTED_CASES
    note = f"<p>{more} more not shown.</p>" if more > 0 else ""
    if not rows:
        return "<p>Every case passed.</p>"
    return (
        "<table><thead><tr><th>Suite</th><th>Case</th><th>Expected dialect</th>"
        "<th>Status</th><th>Failed checks</th><th>Reply</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table>"
        + note
    )


_STYLE = """
:root{--bg:#fff;--fg:#1d1d1f;--muted:#6b6b70;--line:#e3e3e8;--card:#f6f6f8;--l:86%;--s:70%}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--fg:#ececf0;--muted:#a0a0a8;
--line:#2c2c31;--card:#1d1d21;--l:30%;--s:45%}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:15px/1.5 system-ui,-apple-system,"Segoe UI","Noto Sans Arabic",sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 48px}h1{font-size:22px;margin:0 0 4px}
h2{font-size:17px;margin:32px 0 8px}.meta{color:var(--muted);margin:0}
.banner{margin:16px 0;padding:10px 14px;border-radius:8px;border:1px solid var(--line);
background:var(--card)}.banner.bad{border-color:#d33}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px;margin:16px 0}
.card{background:var(--card);border-radius:10px;padding:12px 14px}.card b{display:block;font-size:22px}
.card span{color:var(--muted);font-size:13px}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{padding:6px 8px;
border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
th{font-weight:600;color:var(--muted);white-space:nowrap}
td.heat{background:hsl(var(--h) var(--s) var(--l));text-align:center;min-width:84px}
td.heat b{display:block}td.heat small{color:inherit;opacity:.75}td.na{text-align:center;color:var(--muted)}
td.fail{color:#c22}td.error{color:#b60}code{font-size:13px}
"""


def render_html(run: Run) -> str:
    manifest = run.manifest
    cases = run.cases
    names = check_names(cases)
    rows = dialect_rows(cases)
    total = len(cases)
    passed = sum(item.case.status == "pass" for item in cases)
    failed = sum(item.case.status == "fail" for item in cases)
    errors = sum(item.case.status == "error" for item in cases)
    suites = ", ".join(
        f"{escape(suite['name'])} ({escape(suite['pack_id'])} "
        f"{escape(suite['pack_version'])})"
        for suite in manifest["suites"]
    )
    banner = ""
    if run.status != "completed":
        reason = escape(manifest.get("status_reason") or "")
        banner = (
            f'<p class="banner bad"><b>Run status: {escape(run.status)}.</b> '
            f"{reason} Results below may be incomplete.</p>"
        )
    header = "".join(f"<th>{escape(name)}</th>" for name in names)
    body = "".join(
        f"<tr><th>{escape(row.dialect)}</th>{_cell(row.overall)}"
        f"<td>{row.errors}</td>"
        + "".join(_cell(row.checks[name]) for name in names)
        + "</tr>"
        for row in rows
    )
    rate = f"{passed / total:.0%}" if total else "–"
    target = manifest["target"]
    versions = manifest["versions"]
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mizaan report {escape(run.id)}</title><style>{_STYLE}</style></head>
<body><main>
<h1>Mizaan report</h1>
<p class="meta">Run <code>{escape(run.id)}</code> · {escape(manifest["created_at"])} ·
target <code>{escape(target["label"])}</code> · suites: {suites}</p>
{banner}
<div class="cards">
<div class="card"><b>{total}</b><span>cases</span></div>
<div class="card"><b>{rate}</b><span>pass rate</span></div>
<div class="card"><b>{failed}</b><span>failed</span></div>
<div class="card"><b>{errors}</b><span>errors</span></div>
</div>
<h2>Pass rate by dialect and check</h2>
<p class="meta">Rows are the case's input dialect. "All checks" counts cases where
every check passed. Each check column counts only cases the check applies to.
Colour runs from red (50% or less) to green (100%).</p>
<div class="scroll"><table><thead><tr><th>Dialect</th><th>All checks</th>
<th>Errors</th>{header}</tr></thead><tbody>{body}</tbody></table></div>
<h2>Failed and errored cases</h2>
<div class="scroll">{_failures(cases)}</div>
<p class="meta">Mizaan {escape(versions["mizaan"])} · Promptfoo
{escape(versions["promptfoo"])} · deterministic checks only (no LLM judge).</p>
</main></body></html>
"""
