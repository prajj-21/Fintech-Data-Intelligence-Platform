"""Configuration loading and path resolution."""
from __future__ import annotations

import copy
import os
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_ROOT / "config" / "settings.yaml"


def load_config(path: str | Path | None = None, overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Load YAML config and apply nested overrides (dict merge)."""
    cfg_path = Path(path) if path else DEFAULT_CONFIG
    if not cfg_path.exists():
        raise FileNotFoundError(f"Config file not found: {cfg_path}")
    with cfg_path.open() as fh:
        cfg = yaml.safe_load(fh)
    if overrides:
        cfg = deep_merge(cfg, overrides)
    return cfg


def deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = value
    return out


@dataclass(frozen=True)
class Paths:
    data_dir: Path
    db_name: str = "fintech.duckdb"

    @property
    def raw(self) -> Path:
        return self.data_dir / "raw"

    @property
    def ground_truth(self) -> Path:
        return self.data_dir / "raw" / "_ground_truth"

    @property
    def silver(self) -> Path:
        return self.data_dir / "silver"

    @property
    def warehouse_dir(self) -> Path:
        return self.data_dir / "warehouse"

    @property
    def duckdb(self) -> Path:
        return self.warehouse_dir / self.db_name

    def staging(self) -> "Paths":
        """Same layout, but writes go to a staging database that is swapped in at the end."""
        return replace(self, db_name="fintech_build.duckdb")

    @property
    def dbt_artifacts(self) -> Path:
        return self.data_dir / "dbt_artifacts"

    def ensure(self) -> "Paths":
        for p in (self.raw, self.ground_truth, self.silver, self.warehouse_dir, self.dbt_artifacts):
            p.mkdir(parents=True, exist_ok=True)
        return self


def resolve_paths(cfg: dict[str, Any], data_dir: str | Path | None = None) -> Paths:
    """Priority: explicit arg > FINTECH_DATA_DIR env var > config file."""
    chosen = data_dir or os.environ.get("FINTECH_DATA_DIR") or cfg["paths"]["data_dir"]
    p = Path(chosen)
    if not p.is_absolute():
        p = PROJECT_ROOT / p
    return Paths(p)
