"""Load a pack that passes validation, for conversion to an evaluation config."""

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from mizaan_core.pack_validation import validate_pack


class InvalidPackError(ValueError):
    def __init__(self, directory: Path, errors: list[str]) -> None:
        super().__init__(f"{directory}: pack failed validation ({len(errors)} errors)")
        self.errors = errors


@dataclass(frozen=True)
class Case:
    split: str
    data: Mapping[str, Any]

    @property
    def id(self) -> str:
        return str(self.data["id"])

    @property
    def scenario_id(self) -> str:
        return str(self.data["scenario_id"])


@dataclass(frozen=True)
class Pack:
    path: Path
    id: str
    version: str
    license: str
    description: str | None
    splits: Mapping[str, str]
    cases: tuple[Case, ...]


def load_pack(directory: Path, splits: Collection[str] | None = None) -> Pack:
    """Validate the whole pack, then load the cases of ``splits`` (default: all)."""
    errors = validate_pack(directory)
    if errors:
        raise InvalidPackError(directory, errors)
    root = directory.resolve()
    manifest = yaml.safe_load((root / "pack.yaml").read_text(encoding="utf-8"))
    declared: dict[str, str] = manifest["splits"]
    if splits is not None:
        unknown = sorted(set(splits) - set(declared))
        if unknown:
            raise InvalidPackError(
                directory,
                [f"pack.yaml: split not declared: {name}" for name in unknown],
            )
    cases = tuple(
        Case(split, json.loads(line))
        for split, filename in declared.items()
        if splits is None or split in splits
        for line in (root / filename).read_text(encoding="utf-8").splitlines()
    )
    return Pack(
        path=root,
        id=manifest["id"],
        version=str(manifest["version"]),
        license=manifest["license"],
        description=manifest.get("description"),
        splits=declared,
        cases=cases,
    )
