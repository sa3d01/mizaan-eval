import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "packs" / "spike-judge-v0"


def validate(pack: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(ROOT / "spike" / "validate_pack.py"), str(pack)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_development_pack() -> None:
    result = validate(PACK)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("source", "native-authored", "source must be synthetic-reviewed-pending"),
        ("context", "رقم التواصل ٠٥٠ ١٢٣ ٤٥٦٧", "personal identifier"),
    ],
)
def test_rejects_invalid_case(
    tmp_path: Path, field: str, value: str, message: str
) -> None:
    shutil.copy(PACK / "pack.yaml", tmp_path)
    first = json.loads((PACK / "cases.jsonl").read_text().splitlines()[0])
    first[field] = value
    (tmp_path / "cases.jsonl").write_text(json.dumps(first))
    result = validate(tmp_path)
    assert result.returncode == 1
    assert message in result.stderr


def test_rejects_near_duplicate_with_a_distinct_id(tmp_path: Path) -> None:
    shutil.copy(PACK / "pack.yaml", tmp_path)
    first = json.loads((PACK / "cases.jsonl").read_text().splitlines()[0])
    second = json.loads(json.dumps(first))
    second["id"] = first["id"] + "-copy"
    second["messages"][0]["content"] += " ؟"
    (tmp_path / "cases.jsonl").write_text(json.dumps(first) + "\n" + json.dumps(second))
    result = validate(tmp_path)
    assert result.returncode == 1
    assert "near-duplicate prompts" in result.stderr


def test_rejects_an_undeclared_split(tmp_path: Path) -> None:
    shutil.copytree(PACK, tmp_path, dirs_exist_ok=True)
    (tmp_path / "test.jsonl").touch()
    result = validate(tmp_path)
    assert result.returncode == 1
    assert "only the development split" in result.stderr
