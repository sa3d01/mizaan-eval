from importlib import import_module
from importlib.metadata import version
from pathlib import Path
from tomllib import loads

import pytest


@pytest.mark.parametrize("member", ["api", "cli", "core", "judge", "worker"])
def test_installed_workspace_member(member: str) -> None:
    manifest = (
        Path(__file__).resolve().parents[1] / "packages" / member / "pyproject.toml"
    )
    project = loads(manifest.read_text(encoding="utf-8"))["project"]
    distribution = project["name"]
    module = distribution.replace("-", "_")

    assert version(distribution) == project["version"]
    assert import_module(module).__package__ == module
