"""Golden ``promptfoo eval`` runs against a fake local target (no model calls).

Set MIZAAN_UPDATE_GOLDEN=1 to rewrite the golden file after an intended change.
"""

import json
import os
import sys
from pathlib import Path

import pytest
from fake_target import http_target, serve
from mizaan_core.config import parse_config
from mizaan_core.packs import load_pack
from mizaan_core.promptfoo import adapter, engine, results
from test_pack_validation import case, write_pack

ROOT = Path(__file__).resolve().parents[1]
SEED_PACK = ROOT / "packs" / "spike-judge-v0"
GOLDEN = Path(__file__).parent / "golden" / "spike-judge-v0.mixed.json"


def evaluate(pack_dir: Path, url: str, work: Path) -> results.RunResults:
    config = parse_config({"target": http_target(url)}, work / "mizaan.yaml")
    promptfoo_config = adapter.build_promptfoo_config(
        load_pack(pack_dir), config, python_executable=sys.executable
    )
    config_path = work / "promptfooconfig.yaml"
    adapter.write_promptfoo_config(promptfoo_config, config_path)
    output = work / "results.json"
    engine.run_eval(config_path, output, state_dir=work / "state")
    return results.load_results(output)


def test_golden_run_on_seed_pack(tmp_path: Path) -> None:
    with serve() as url:
        run = evaluate(SEED_PACK, f"{url}/mixed", tmp_path)
    view = results.report_view(run)
    if os.environ.get("MIZAAN_UPDATE_GOLDEN") == "1":
        GOLDEN.write_text(
            json.dumps(view, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    assert view == json.loads(GOLDEN.read_text(encoding="utf-8"))
    statuses = {item["status"] for item in view["cases"]}
    assert statuses == {"pass", "fail", "error"}
    errors = [item for item in run.cases if item.status == "error"]
    assert all(item.error and not item.checks for item in errors)
    assert all(item.error is None for item in run.cases if item.status != "error")


def test_case_text_reaches_the_target_verbatim(tmp_path: Path) -> None:
    text = "يا {{ name }}، {% if x %} ده {# مش #} و %} و }} {%- endraw %} {% raw %}"
    write_pack(tmp_path / "pack", [case("braces", text)])
    with serve() as url:
        run = evaluate(tmp_path / "pack", f"{url}/echo", tmp_path)
    assert [item.output for item in run.cases] == [text]


def test_results_parser_rejects_foreign_files(tmp_path: Path) -> None:
    path = tmp_path / "results.json"
    path.write_text(json.dumps({"results": {"results": [{}]}}), encoding="utf-8")
    with pytest.raises(results.ResultsError, match="metadata"):
        results.load_results(path)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(results.ResultsError, match="not a Promptfoo"):
        results.load_results(path)
    with pytest.raises(results.ResultsError, match="unreadable"):
        results.load_results(tmp_path / "missing.json")
