"""GOLD layer: run the dbt-duckdb project (preferred) or the built-in SQL runner.

The fallback runner executes the *same* model files by resolving `ref()` /
`source()` Jinja calls, so analytics never diverge between the two paths.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from fintech_platform.config import PROJECT_ROOT, Paths
from fintech_platform.logging_utils import get_logger
from fintech_platform.warehouse import connect

log = get_logger("gold")
DBT_DIR = PROJECT_ROOT / "dbt"
MODELS_DIR = DBT_DIR / "models" / "gold"
_REF = re.compile(r"\{\{\s*ref\(\s*['\"](\w+)['\"]\s*\)\s*\}\}")
_SRC = re.compile(r"\{\{\s*source\(\s*['\"](\w+)['\"]\s*,\s*['\"](\w+)['\"]\s*\)\s*\}\}")
_CFG = re.compile(r"\{\{\s*config\(.*?\)\s*\}\}", re.S)


def dbt_available() -> bool:
    try:
        from dbt.cli.main import dbtRunner  # noqa: F401
        import dbt.adapters.duckdb  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def run_dbt(paths: Paths, command: str = "build") -> None:
    from dbt.cli.main import dbtRunner

    os.environ["FINTECH_DUCKDB_PATH"] = str(paths.duckdb)
    args = [command, "--project-dir", str(DBT_DIR), "--profiles-dir", str(DBT_DIR),
            "--target-path", str(paths.dbt_artifacts / "target"), "--log-path", str(paths.dbt_artifacts / "logs"),
            "--no-partial-parse", "--no-use-colors"]
    result = dbtRunner().invoke(args)
    if not result.success:
        raise RuntimeError(f"dbt {command} failed: {result.exception or 'see dbt logs'}")
    log.info("dbt %s succeeded", command)


def _model_files() -> dict[str, str]:
    return {p.stem: p.read_text() for p in sorted(MODELS_DIR.glob("*.sql"))}


def render(sql: str, schema: str = "gold") -> str:
    sql = _CFG.sub("", sql)
    sql = _REF.sub(lambda m: f"{schema}.{m.group(1)}", sql)
    return _SRC.sub(lambda m: f"{m.group(1)}.{m.group(2)}", sql)


def _toposort(models: dict[str, str]) -> list[str]:
    deps = {name: set(_REF.findall(sql)) & set(models) for name, sql in models.items()}
    order, seen = [], set()

    def visit(n, stack=()):
        if n in stack:
            raise ValueError(f"Cyclic model dependency at {n}")
        if n not in seen:
            for d in sorted(deps[n]):
                visit(d, stack + (n,))
            seen.add(n)
            order.append(n)

    for name in sorted(models):
        visit(name)
    return order


def run_sql_models(paths: Paths) -> list[str]:
    models = _model_files()
    con = connect(paths.duckdb)
    try:
        for name in _toposort(models):
            body = render(models[name]).strip().rstrip(";")
            con.execute(f"CREATE OR REPLACE TABLE gold.{name} AS {body}")
            log.info("gold.%s built (sql runner)", name)
    finally:
        con.close()
    return list(models)


def build_gold(paths: Paths, runner: str = "auto") -> str:
    """runner: auto | dbt | sql. Returns the runner actually used."""
    if runner not in ("auto", "dbt", "sql"):
        raise ValueError(f"Unknown gold runner: {runner}")
    if runner in ("auto", "dbt") and dbt_available():
        try:
            run_dbt(paths, "build")
            return "dbt"
        except Exception:
            if runner == "dbt":
                raise
            log.exception("dbt failed; falling back to built-in SQL runner")
    elif runner == "dbt":
        raise RuntimeError("dbt-duckdb is not installed")
    run_sql_models(paths)
    return "sql"
