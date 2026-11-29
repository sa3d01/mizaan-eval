"""Load ``mizaan.yaml``: the target to evaluate and the deterministic check settings.

The target is a Promptfoo custom provider. Mizaan has no target adapters of its
own: it only checks the provider kind and resolves paths against ``mizaan.yaml``.
"""

import copy
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import yaml

from mizaan_core.pack_validation import _schema_errors, _validator

CHECK_DEFAULTS: dict[str, dict[str, Any]] = {
    "arabic_script_ratio": {"min_ratio": 0.6},
    "language_id": {"expected": "ar"},
    "arabizi_detect": {"max_tokens": 0},
    "msa_leak": {"max_ratio": 0.1},
    "refusal": {},
    "length_bounds": {"min_chars": 1, "max_chars": 4000},
    "rag_citation": {},
}
DEFAULT_CONCURRENCY = 4
TARGET_KINDS = "exec:, file://*.py, python:*.py, file://*.js, webhook: or http(s)"


class ConfigError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class MizaanConfig:
    path: Path
    target: dict[str, Any]
    checks: dict[str, dict[str, Any]]
    concurrency: int
    document: Mapping[str, Any] = field(repr=False)


def target_kind(provider_id: str) -> str | None:
    """Classify a Promptfoo provider id; ``None`` for anything not allowed."""
    if provider_id.startswith("exec:"):
        return "exec"
    if provider_id.startswith("webhook:"):
        return "webhook"
    if provider_id in ("http", "https") or provider_id.startswith(
        ("http://", "https://")
    ):
        return "http"
    if provider_id.startswith(("file://", "python:")):
        path = provider_id.split("://", 1)[-1].removeprefix("python:")
        path = path.split(":", 1)[0]
        if path.endswith(".py"):
            return "python"
        if path.endswith((".js", ".mjs", ".cjs")) and provider_id.startswith("file://"):
            return "javascript"
    return None


def target_provider(target: Mapping[str, Any], base_dir: Path) -> dict[str, Any]:
    """Return the Promptfoo provider entry for ``target``, with paths made absolute."""
    provider_id = str(target["id"]).strip()
    kind = target_kind(provider_id)
    if kind is None:
        raise ConfigError(
            [
                f"mizaan.yaml: target.id must be a Promptfoo custom provider: {TARGET_KINDS}"
            ]
        )
    config = copy.deepcopy(dict(target.get("config") or {}))
    if kind in ("python", "javascript"):
        prefix = "file://" if provider_id.startswith("file://") else "python:"
        script, separator, function = provider_id.removeprefix(prefix).partition(":")
        provider_id = f"file://{(base_dir / script).resolve()}{separator}{function}"
    if kind in ("exec", "python", "javascript"):
        # Promptfoo runs scripts from basePath; keep it relative to mizaan.yaml.
        config.setdefault("basePath", str(base_dir))
    entry: dict[str, Any] = {"id": provider_id, "label": target.get("label", "target")}
    if config:
        entry["config"] = config
    return entry


def parse_config(document: object, path: Path) -> MizaanConfig:
    errors = list(
        dict.fromkeys(_schema_errors(_validator("mizaan"), document, path.name))
    )
    if errors:
        raise ConfigError(errors)
    document = cast(dict[str, Any], document)
    settings = document.get("checks", {})
    checks: dict[str, dict[str, Any]] = {}
    for name, defaults in CHECK_DEFAULTS.items():
        override = dict(settings.get(name, {}))
        if override.pop("enabled", True):
            checks[name] = {**defaults, **override}
    bounds = checks.get("length_bounds")
    if bounds and bounds["min_chars"] > bounds["max_chars"]:
        raise ConfigError(
            [f"{path.name}: checks.length_bounds: min_chars exceeds max_chars"]
        )
    base_dir = path.resolve().parent
    return MizaanConfig(
        path=path.resolve(),
        target=target_provider(document["target"], base_dir),
        checks=checks,
        concurrency=document.get("concurrency", DEFAULT_CONCURRENCY),
        document=document,
    )


def load_config(path: Path) -> MizaanConfig:
    try:
        document = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ConfigError([f"{path}: cannot read file ({exc.strerror})"]) from exc
    except yaml.YAMLError as exc:
        raise ConfigError([f"{path}: invalid YAML"]) from exc
    return parse_config(document, path)
