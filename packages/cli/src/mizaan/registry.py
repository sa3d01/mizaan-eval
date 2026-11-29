"""Pack registries for ``mizaan packs list|pull``.

A registry is either a local directory with one pack per subdirectory, or a
GitHub path written ``github:OWNER/REPO/PATH@REF``. Pulled packs are validated
before they replace anything on disk.
"""

import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml
from mizaan_core.pack_validation import validate_pack

_PACK_ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_SPLIT_FILE = re.compile(
    r"(?:[A-Za-z0-9_-][A-Za-z0-9._-]*/)*[A-Za-z0-9_-][A-Za-z0-9._-]*\.jsonl"
)
_GITHUB = re.compile(r"github:([\w.-]+)/([\w.-]+)(?:/([^@]*))?@(.+)")
_TIMEOUT_SECONDS = 30

Fetch = Callable[[str], bytes]


class RegistryError(Exception):
    def __init__(self, message: str, errors: list[str] | None = None) -> None:
        super().__init__(message)
        self.errors = errors or []


@dataclass(frozen=True)
class PackInfo:
    id: str
    version: str
    description: str
    license: str
    splits: tuple[str, ...]


class Registry(Protocol):
    def read(self, relative: str) -> bytes: ...

    def pack_ids(self) -> list[str]: ...


def _check_pack_id(pack_id: str) -> None:
    if not _PACK_ID.fullmatch(pack_id):
        raise RegistryError(f"invalid pack id: {pack_id!r}")


def _manifest(raw: bytes, pack_id: str) -> dict[str, Any]:
    try:
        manifest: dict[str, Any] = yaml.safe_load(raw.decode("utf-8"))
        files = list(manifest["splits"].values())
    except (UnicodeDecodeError, yaml.YAMLError, KeyError, TypeError, AttributeError):
        raise RegistryError(f"{pack_id}: unreadable pack.yaml") from None
    # Split paths become local file paths before the pack is validated.
    for filename in files:
        if not isinstance(filename, str) or not _SPLIT_FILE.fullmatch(filename):
            raise RegistryError(f"{pack_id}: unsafe split path in pack.yaml")
    return manifest


def describe(registry: Registry, pack_id: str) -> PackInfo:
    manifest = _manifest(registry.read(f"{pack_id}/pack.yaml"), pack_id)
    return PackInfo(
        id=str(manifest.get("id", pack_id)),
        version=str(manifest.get("version", "")),
        description=str(manifest.get("description", "")),
        license=str(manifest.get("license", "")),
        splits=tuple(manifest["splits"]),
    )


class LocalRegistry:
    def __init__(self, root: Path) -> None:
        self.root = root

    def read(self, relative: str) -> bytes:
        try:
            return (self.root / relative).read_bytes()
        except OSError as exc:
            raise RegistryError(f"{self.root}: cannot read {relative}") from exc

    def pack_ids(self) -> list[str]:
        if not self.root.is_dir():
            raise RegistryError(f"registry directory not found: {self.root}")
        return sorted(
            path.parent.name
            for path in self.root.glob("*/pack.yaml")
            if _PACK_ID.fullmatch(path.parent.name)
        )


def _urlopen(url: str) -> bytes:
    request = urllib.request.Request(
        url, headers={"User-Agent": "mizaan-cli", "Accept": "application/json"}
    )
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT_SECONDS) as response:
            body: bytes = response.read()
            return body
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RegistryError(f"cannot fetch {url}: {exc}") from exc


class GitHubRegistry:
    def __init__(
        self, owner: str, repo: str, path: str, ref: str, fetch: Fetch = _urlopen
    ) -> None:
        self.owner, self.repo, self.path, self.ref = owner, repo, path.strip("/"), ref
        self.fetch = fetch

    def _join(self, relative: str) -> str:
        full = f"{self.path}/{relative}" if self.path else relative
        return urllib.parse.quote(full)

    def read(self, relative: str) -> bytes:
        return self.fetch(
            f"https://raw.githubusercontent.com/{self.owner}/{self.repo}/"
            f"{urllib.parse.quote(self.ref)}/{self._join(relative)}"
        )

    def pack_ids(self) -> list[str]:
        listing = self.fetch(
            f"https://api.github.com/repos/{self.owner}/{self.repo}/contents/"
            f"{urllib.parse.quote(self.path)}?ref={urllib.parse.quote(self.ref)}"
        )
        try:
            entries = json.loads(listing)
            names = [entry["name"] for entry in entries if entry["type"] == "dir"]
        except (ValueError, KeyError, TypeError) as exc:
            raise RegistryError("unexpected GitHub contents response") from exc
        return sorted(name for name in names if _PACK_ID.fullmatch(name))


def open_registry(spec: str, base: Path, fetch: Fetch = _urlopen) -> Registry:
    match = _GITHUB.fullmatch(spec)
    if match:
        owner, repo, path, ref = match.groups()
        return GitHubRegistry(owner, repo, path or "", ref, fetch)
    if spec.startswith("github:"):
        raise RegistryError("GitHub registry must look like github:OWNER/REPO/PATH@REF")
    return LocalRegistry((base / spec).resolve())


def list_packs(registry: Registry) -> list[PackInfo]:
    return [describe(registry, pack_id) for pack_id in registry.pack_ids()]


def pull_pack(
    registry: Registry, pack_id: str, packs_dir: Path, *, force: bool = False
) -> Path:
    """Copy a pack into ``packs_dir/<id>``, validate it, then move it into place."""
    _check_pack_id(pack_id)
    destination = packs_dir / pack_id
    if destination.exists() and not force:
        raise RegistryError(f"{destination} exists; pass --force to replace it")
    raw_manifest = registry.read(f"{pack_id}/pack.yaml")
    manifest = _manifest(raw_manifest, pack_id)
    staging = packs_dir / f".{pack_id}.partial"
    shutil.rmtree(staging, ignore_errors=True)
    try:
        staging.mkdir(parents=True)
        (staging / "pack.yaml").write_bytes(raw_manifest)
        for filename in manifest["splits"].values():
            target = staging / filename
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(registry.read(f"{pack_id}/{filename}"))
        errors = validate_pack(staging)
        if errors:
            raise RegistryError(f"{pack_id}: pulled pack failed validation", errors)
        if destination.exists():
            shutil.rmtree(destination)
        staging.rename(destination)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return destination
