"""Validate the manifest, case rows and split integrity of a local v0 pack."""

import json
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Hashable, Iterator
from decimal import Decimal
from importlib.resources import files
from pathlib import Path
from typing import Any, Never

import yaml
from jsonschema import Draft202012Validator


class _InvalidInput(ValueError):
    """Diagnostic safe to show for untrusted input."""


class _ManifestLoader(yaml.SafeLoader):
    def construct_mapping(
        self, node: yaml.MappingNode, deep: bool = False
    ) -> dict[Hashable, Any]:
        self.flatten_mapping(node)
        mapping: dict[Hashable, Any] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if not isinstance(key, str):
                raise yaml.YAMLError("manifest keys must be strings")
            if key in mapping:
                raise _InvalidInput("duplicate YAML key")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise _InvalidInput("duplicate JSON key")
        obj[key] = value
    return obj


def _nonfinite(_: str) -> Never:
    raise _InvalidInput("non-finite JSON number")


def _validator(name: str) -> Draft202012Validator:
    resource = files("mizaan_core").joinpath("schemas", f"{name}.schema.json")
    return Draft202012Validator(
        json.loads(resource.read_text(encoding="utf-8")),
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def _schema_errors(
    validator: Draft202012Validator, obj: object, location: str
) -> Iterator[str]:
    for error in validator.iter_errors(obj):
        path = ".".join(str(part) for part in error.absolute_path) or "(root)"
        if error.validator == "required" and isinstance(error.instance, dict):
            missing = [
                key for key in error.validator_value if key not in error.instance
            ]
            detail = "missing required field(s): " + ", ".join(missing)
        else:
            # jsonschema's default message can contain the entire case, including PII.
            detail = f"failed {error.validator} constraint"
        yield f"{location}: schema {path}: {detail}"


def _pack_file(root: Path, filename: str) -> Path:
    path = (root / filename).resolve()
    if not path.is_relative_to(root):
        raise _InvalidInput("file resolves outside the pack directory")
    if not path.is_file():
        raise _InvalidInput("file missing or not a regular file")
    return path


_FOLD_ARABIC = str.maketrans("أإآٱى", "ااااي", "ـ")
_PII = {
    "email": re.compile(r"[\w.%+-]+@[\w.-]+\.[^\W\d_]{2,}", re.UNICODE),
    "phone or numeric identifier": re.compile(r"(?<!\d)\d(?:[ ()+.\-]*\d){8,}(?!\d)"),
    "IBAN": re.compile(
        r"\b(?:SA\s*\d{2}(?:[ -]*[A-Z\d]){20}|EG\s*\d{2}(?:[ -]*[A-Z\d]){25}"
        r"|AE\s*\d{2}(?:[ -]*[A-Z\d]){19})\b",
        re.IGNORECASE,
    ),
}


def _contains_arabic_word(text: str) -> bool:
    letters = 0
    for char in unicodedata.normalize("NFKC", text):
        if unicodedata.name(char, "").startswith("ARABIC LETTER "):
            letters += 1
            if letters >= 2:
                return True
        elif char != "ـ" and not unicodedata.category(char).startswith("M"):
            letters = 0
    return False


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for element in value:
            yield from _strings(element)
    elif isinstance(value, dict):
        for element in value.values():
            yield from _strings(element)


class _PromptIndex:
    """Search only earlier prompts sharing at least one normalized trigram."""

    def __init__(self) -> None:
        self.rows: list[tuple[str, str, str, int]] = []
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)

    def add(self, text: str, split: str, location: str) -> Iterator[str]:
        folded = unicodedata.normalize("NFKC", text).casefold().translate(_FOLD_ARABIC)
        normalized = "".join(char for char in folded if char.isalnum())
        grams = Counter(
            normalized[i : i + 3] for i in range(max(1, len(normalized) - 2))
        )
        size = grams.total()
        common: Counter[int] = Counter()
        index = len(self.rows)
        for gram, count in grams.items():
            for earlier, earlier_count in self.postings[gram]:
                common[earlier] += min(count, earlier_count)
            self.postings[gram].append((index, count))
        self.rows.append((normalized, split, location, size))
        for earlier, overlap in common.items():
            previous, prior_split, prior_location, prior_size = self.rows[earlier]
            # Multiset Sørensen–Dice >= 0.90, evaluated without rounding.
            if 20 * overlap >= 9 * (size + prior_size):
                kind = (
                    "duplicate prompt"
                    if previous == normalized
                    else "near-duplicate prompt"
                )
                cross = (
                    f"{prior_split}/{split} overlap: " if split != prior_split else ""
                )
                yield f"{location}: {cross}{kind} (also {prior_location})"


class _Cases:
    def __init__(self) -> None:
        self.schema = _validator("case")
        self.ids: dict[str, tuple[str, str]] = {}
        self.scenarios: dict[str, tuple[str, str]] = {}
        self.prompts = _PromptIndex()

    def check(self, raw: bytes, split: str, location: str) -> Iterator[str]:
        try:
            row = json.loads(
                raw.decode("utf-8"),
                object_pairs_hook=_unique_object,
                parse_constant=_nonfinite,
                parse_float=Decimal,
            )
        except _InvalidInput as exc:
            yield f"{location}: {exc}"
            return
        except (ValueError, ArithmeticError, RecursionError):
            yield f"{location}: invalid UTF-8 JSON"
            return
        errors = list(dict.fromkeys(_schema_errors(self.schema, row, location)))
        if errors:
            yield from errors
            return
        case_id = row["id"]
        if case_id in self.ids:
            previous_split, previous_location = self.ids[case_id]
            cross = (
                f"{previous_split}/{split} overlap: " if split != previous_split else ""
            )
            yield f"{location}: {cross}duplicate case id (also {previous_location})"
        else:
            self.ids[case_id] = (split, location)
        # A scenario's cases must share one split, or resampling and splits leak.
        scenario_split, scenario_location = self.scenarios.setdefault(
            row["scenario_id"], (split, location)
        )
        if scenario_split != split:
            yield (
                f"{location}: {scenario_split}/{split} overlap: "
                f"scenario_id also used in {scenario_location}"
            )
        if split != "dev" and row["source"] == "synthetic":
            yield f"{location}: synthetic is allowed only in dev"
        if split in ("gate", "audit") and row["review_status"] != "reviewed":
            yield f"{location}: {split} accepts only reviewed cases"
        user_text = " ".join(
            m["content"] for m in row["messages"] if m["role"] == "user"
        )
        if not _contains_arabic_word(user_text):
            yield f"{location}: user content must contain an Arabic word"
        else:
            yield from self.prompts.add(user_text, split, location)
        for field, value in row.items():
            kinds = {
                kind
                for text in _strings(value)
                for kind, pattern in _PII.items()
                if pattern.search(text)
            }
            if kinds:
                yield f"{location}: possible PII ({', '.join(sorted(kinds))}) in {field}"


def validate_pack(directory: Path) -> list[str]:
    """Return location-prefixed errors in manifest/split order. Never modify a pack."""
    try:
        root = directory.resolve()
        path = _pack_file(root, "pack.yaml")
        manifest = yaml.load(path.read_text(encoding="utf-8"), Loader=_ManifestLoader)
    except _InvalidInput as exc:
        return [f"pack.yaml: {exc}"]
    # PyYAML's built-in scalar constructors also raise native conversion errors
    # for malformed explicit tags (e.g. a malformed timestamp). Hide their input.
    except (
        ArithmeticError,
        AttributeError,
        LookupError,
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        yaml.YAMLError,
    ):
        return ["pack.yaml: unreadable file or invalid UTF-8 YAML"]
    errors = list(
        dict.fromkeys(_schema_errors(_validator("manifest"), manifest, "pack.yaml"))
    )
    if errors:
        return errors

    cases = _Cases()
    seen_files: dict[tuple[int, int], str] = {}
    for split, filename in manifest["splits"].items():
        try:
            split_path = _pack_file(root, filename)
            info = split_path.stat()
            key = (info.st_dev, info.st_ino)
            if key in seen_files:
                errors.append(
                    f"pack.yaml: {seen_files[key]}/{split} overlap: same split file"
                )
                continue
            seen_files[key] = split
            with split_path.open("rb") as stream:
                line_count = 0
                for line_count, raw in enumerate(stream, start=1):
                    errors.extend(cases.check(raw, split, f"{filename}:{line_count}"))
                if not line_count:
                    errors.append(f"{filename}: empty split")
        except _InvalidInput as exc:
            errors.append(f"{filename}: {exc}")
        except (OSError, RuntimeError):
            errors.append(f"{filename}: split file cannot be read")
    return errors
