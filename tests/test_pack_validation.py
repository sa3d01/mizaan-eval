import json
import subprocess
from collections import Counter
from pathlib import Path

import pytest
import yaml
from mizaan_core.pack_validation import validate_pack

ROOT = Path(__file__).resolve().parents[1]
SEED_PACK = ROOT / "packs" / "spike-judge-v0"
PROMPT = "ممكن تلخص لي الإعلان عن ورشة الرسم في المكتبة وتقول لي الأدوات المطلوبة؟"


def case(case_id: str, prompt: str = PROMPT) -> dict[str, object]:
    return {
        "id": case_id,
        "dialect": "ar-EG",
        "task_type": "generation",
        "register": "polite",
        "domain": "art",
        "difficulty": "easy",
        "messages": [{"role": "user", "content": prompt}],
        "context": "",
        "reference": "",
        "criteria": {"must_do": ["أجب بإيجاز."], "must_not": []},
        "expected_dialect": "ar-EG",
        "tags": [],
        "source": "synthetic-reviewed",
        "author_id": "fixture",
    }


def write_pack(
    root: Path,
    dev: list[dict[str, object]],
    test: list[dict[str, object]] | None = None,
) -> None:
    # Emitting real YAML here exercises input beyond JSON-compatible manifests.
    splits = {"dev": dev}
    if test is not None:
        splits["test"] = test
    root.mkdir(exist_ok=True)
    manifest = {
        "id": "fixture",
        "version": "0.1.0",
        "license": "LicenseRef-Private",
        "splits": {split: f"{split}.jsonl" for split in splits},
    }
    (root / "pack.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    for split, rows in splits.items():
        text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
        (root / f"{split}.jsonl").write_text(text, encoding="utf-8")


def diagnostics(pack: Path) -> str:
    return "\n".join(validate_pack(pack))


def test_seed_pack_with_installed_cli(tmp_path: Path) -> None:
    meta = yaml.safe_load((SEED_PACK / "pack.yaml").read_text(encoding="utf-8"))
    assert set(meta["splits"]) == {"dev"}
    data = (SEED_PACK / meta["splits"]["dev"]).read_text(encoding="utf-8")
    cases = [json.loads(line) for line in data.splitlines()]
    case_ids = {row["id"] for row in cases}
    assert len(cases) == len(case_ids) == 60
    assert Counter(row["dialect"] for row in cases) == {
        "ar-EG": 30,
        "ar-SA-najdi": 15,
        "ar-SA-hejazi": 15,
    }
    assert {row["source"] for row in cases} == {"synthetic"}
    assert {row["author_id"] for row in cases} == {"codex"}
    notices = (ROOT / "NOTICE.md").read_text(encoding="utf-8").splitlines()
    for case_id in case_ids:
        matches = [
            line
            for line in notices
            if line.startswith("|")
            and line.split("|", 2)[1].strip().strip("`") == case_id
        ]
        assert len(matches) == 1, case_id
        assert "https://github.com/sa3d01/mizaan-eval/" in matches[0], case_id
        assert meta["license"] in matches[0], case_id
    result = subprocess.run(
        ["mizaan", "pack", "validate", str(SEED_PACK)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_cli_schema_failure_has_location_and_nonzero_exit(tmp_path: Path) -> None:
    write_pack(tmp_path, [case("first"), {**case("second"), "expected_dialect": "xx"}])
    result = subprocess.run(
        ["mizaan", "pack", "validate", str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert "dev.jsonl:2" in result.stderr
    assert "expected_dialect" in result.stderr


@pytest.mark.parametrize("license_value", [None, "", "  ", 7])
def test_manifest_needs_a_nonblank_license(
    tmp_path: Path, license_value: object
) -> None:
    write_pack(tmp_path, [case("only")])
    path = tmp_path / "pack.yaml"
    manifest = yaml.safe_load(path.read_text(encoding="utf-8"))
    if license_value is None:
        del manifest["license"]
    else:
        manifest["license"] = license_value
    path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    error = diagnostics(tmp_path)
    assert "pack.yaml" in error
    assert "license" in error


def test_distinct_mixed_script_and_multiturn_prompts_pass(tmp_path: Path) -> None:
    first = case("first", "إزاي أضيف workshop للتقويم؟")
    second = case("second")
    second["messages"] = [
        {"role": "system", "content": "Be concise."},
        {"role": "user", "content": "المجلة وصلت إمتى؟"},
        {"role": "assistant", "content": "الأربع."},
        {"role": "user", "content": "طيب والنسخة الجديدة؟"},
    ]
    write_pack(tmp_path, [first], [second])
    assert validate_pack(tmp_path) == []


def test_arabic_is_required_in_user_turns(tmp_path: Path) -> None:
    row = case("fixture")
    row["messages"] = [
        {"role": "system", "content": "أجب بإيجاز"},
        {"role": "user", "content": "Summarize the workshop notes."},
    ]
    write_pack(tmp_path, [row])
    assert "arabic" in diagnostics(tmp_path).lower()


@pytest.mark.parametrize(
    "same_split", [True, False], ids=["within-dev", "across-splits"]
)
def test_duplicate_ids_even_for_different_prompts(
    tmp_path: Path, same_split: bool
) -> None:
    first = case("reused")
    second = case("reused", "فين ألاقي قائمة الكتب؟")
    if same_split:
        write_pack(tmp_path, [first, second])
    else:
        write_pack(tmp_path, [first], [second])
    error = diagnostics(tmp_path).lower()
    assert "duplicate" in error and "id" in error


def test_near_duplicate_detected_after_minor_edit(tmp_path: Path) -> None:
    near = PROMPT.replace("تقول لي", "توضح لي")
    write_pack(tmp_path, [case("original"), case("edited", near)])
    assert "near-duplicate" in diagnostics(tmp_path).lower()


def test_split_overlap_ignores_metadata_and_arabic_typography(tmp_path: Path) -> None:
    other = case("test-copy", PROMPT.replace("الإعلان", "الاِعـلان").rstrip("؟") + "!")
    other.update(dialect="ar-MSA", expected_dialect="ar-MSA", context="سياق مختلف.")
    write_pack(tmp_path, [case("dev-original")], [other])
    assert "overlap" in diagnostics(tmp_path).lower()


@pytest.mark.parametrize(
    ("field", "private_value"),
    [("context", "٠٥١ ٢٣٤ ٥٦٧٨"), ("reference", "fixture@example.invalid")],
)
def test_pii_diagnostic_redacts_value(
    tmp_path: Path, field: str, private_value: str
) -> None:
    write_pack(tmp_path, [{**case("private"), field: private_value}])
    error = diagnostics(tmp_path)
    assert "dev.jsonl:1" in error and "pii" in error.lower()
    assert private_value not in error


def test_unreviewed_synthetic_source_cannot_enter_private_test(tmp_path: Path) -> None:
    pending = {
        **case("draft", "ممكن نرتب الكتب حسب الموضوع؟"),
        "source": "synthetic",
    }
    write_pack(tmp_path, [pending])
    assert validate_pack(tmp_path) == []
    write_pack(tmp_path, [case("one")], [pending])
    error = diagnostics(tmp_path)
    assert "test.jsonl:1" in error and "synthetic" in error


def test_malformed_json_and_row_types_report_each_line(tmp_path: Path) -> None:
    write_pack(tmp_path, [case("valid")])
    with (tmp_path / "dev.jsonl").open("a", encoding="utf-8") as stream:
        stream.write('{"id":\nnull\n')
    error = diagnostics(tmp_path)
    assert "dev.jsonl:2" in error
    assert "dev.jsonl:3" in error


@pytest.mark.parametrize("escape", ["../private.jsonl", "link.jsonl"])
def test_split_must_stay_inside_pack(tmp_path: Path, escape: str) -> None:
    pack = tmp_path / "pack"
    write_pack(pack, [case("one")])
    outside = tmp_path / "private.jsonl"
    (pack / "dev.jsonl").rename(outside)
    if escape == "link.jsonl":
        (pack / escape).symlink_to(outside)
    manifest_path = pack / "pack.yaml"
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    manifest["splits"]["dev"] = escape
    manifest_path.write_text(yaml.safe_dump(manifest), encoding="utf-8")
    assert validate_pack(pack)
