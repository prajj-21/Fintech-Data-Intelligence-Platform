"""dbt and the built-in SQL runner build identical Gold tables."""
import duckdb
import pandas as pd
import pytest

from fintech_platform.pipeline.gold import dbt_available, render, run_dbt


def test_render_resolves_refs_and_sources():
    sql = "{{ config(materialized='table') }} select * from {{ source('silver','transactions') }} join {{ ref('x') }}"
    out = render(sql)
    assert "silver.transactions" in out and "gold.x" in out and "{{" not in out


@pytest.mark.skipif(not dbt_available(), reason="dbt-duckdb not installed")
def test_dbt_build_matches_sql_runner(pipeline_run, tmp_path):
    import shutil
    from fintech_platform.config import Paths
    src = pipeline_run["paths"]
    work = Paths(tmp_path)
    work.ensure()
    shutil.copy(src.duckdb, work.duckdb)
    con = duckdb.connect(str(work.duckdb), read_only=True)
    before = {t: con.execute(f"select * from gold.{t}").df() for t in ("gold_kpi_overview", "gold_revenue_analysis",
                                                                     "gold_exception_management")}
    con.close()
    run_dbt(work, "build")  # also runs the dbt schema tests
    con = duckdb.connect(str(work.duckdb), read_only=True)
    for t, df in before.items():
        pd.testing.assert_frame_equal(df, con.execute(f"select * from gold.{t}").df(), check_dtype=False)
    con.close()
