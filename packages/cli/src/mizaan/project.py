"""The CLI's view of ``mizaan.yaml``: suites, gates, budget and pack registry."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from mizaan_core.config import ConfigError, MizaanConfig, load_config

CONFIG_FILE = "mizaan.yaml"
STATE_DIR = ".mizaan"
# [OPEN] Replace once the project name and public packs repo are decided (#11, #25).
DEFAULT_REGISTRY = "github:sa3d01/mizaan-eval/packs@main"


@dataclass(frozen=True)
class Suite:
    name: str
    pack: Path
    splits: tuple[str, ...] | None


@dataclass(frozen=True)
class Gate:
    name: str
    min_pass_rate: float
    check: str | None = None
    dialect: str | None = None
    tier: str | None = None
    suite: str | None = None


@dataclass(frozen=True)
class Budget:
    max_requests: int | None = None
    max_cost_usd: Decimal | None = None


@dataclass(frozen=True)
class Project:
    config: MizaanConfig
    suites: tuple[Suite, ...]
    gates: tuple[Gate, ...]
    budget: Budget
    registry: str

    @property
    def root(self) -> Path:
        return self.config.path.parent

    @property
    def state_dir(self) -> Path:
        return self.root / STATE_DIR

    @property
    def runs_dir(self) -> Path:
        return self.state_dir / "runs"


def load_project(path: Path) -> Project:
    config = load_config(path)
    document = config.document
    root = config.path.parent
    suites = tuple(
        Suite(
            name=item["name"],
            pack=(root / item["pack"]).resolve(),
            splits=tuple(item["splits"]) if "splits" in item else None,
        )
        for item in document.get("suites", [])
    )
    names = [suite.name for suite in suites]
    if len(names) != len(set(names)):
        raise ConfigError([f"{path.name}: suite names must be unique"])
    gates = tuple(Gate(**item) for item in document.get("gates", []))
    budget = document.get("budget", {})
    limit = budget.get("max_cost_usd")
    return Project(
        config=config,
        suites=suites,
        gates=gates,
        budget=Budget(
            max_requests=budget.get("max_requests"),
            max_cost_usd=Decimal(limit) if limit is not None else None,
        ),
        registry=document.get("registry", DEFAULT_REGISTRY),
    )
