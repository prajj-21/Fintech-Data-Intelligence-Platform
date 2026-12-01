# Databricks notebook source
# MAGIC %md
# MAGIC # FinTech Data Intelligence Platform on Databricks
# MAGIC
# MAGIC This notebook runs the full platform on Databricks with the **PySpark** Silver engine:
# MAGIC
# MAGIC 1. Generate 50,000 synthetic transactions across four source systems (seeded, reproducible)
# MAGIC 2. **Bronze**: land raw files with ingestion metadata
# MAGIC 3. **Silver** (PySpark): clean, standardise, de-duplicate, validate
# MAGIC 4. Three-way **reconciliation**, explainable **anomaly detection**, **data-quality** rules
# MAGIC 5. **Gold**: dbt models (or the identical built-in SQL runner)
# MAGIC 6. Optional: publish every table as **Delta tables in Unity Catalog**
# MAGIC
# MAGIC Works on Serverless, classic all-purpose clusters (DBR 14.3 LTS+) and Databricks Free Edition.
# MAGIC Run all cells top to bottom (about 2 to 4 minutes).

# COMMAND ----------

# MAGIC %pip install -q -r ../requirements-databricks.txt

# COMMAND ----------

# Optional: enable dbt for the Gold layer. Without it, the built-in runner executes the same dbt model SQL.
# %pip install -q dbt-core==1.8.8 dbt-duckdb==1.8.4

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

dbutils.widgets.text("data_dir", "/tmp/fintech_data", "Local working folder")
dbutils.widgets.dropdown("engine", "spark", ["spark", "pandas"], "Silver engine")
dbutils.widgets.text("uc_target", "", "Publish to Unity Catalog (catalog.schema, blank = skip)")

# COMMAND ----------

import os
import sys
from pathlib import Path

nb_dir = Path(os.getcwd())
REPO_ROOT = nb_dir.parent if (nb_dir.parent / "src").exists() else nb_dir
sys.path.insert(0, str(REPO_ROOT / "src"))

from fintech_platform.config import load_config, resolve_paths
from fintech_platform.pipeline.orchestrator import run_pipeline

cfg = load_config(REPO_ROOT / "config" / "settings.yaml")
DATA_DIR = dbutils.widgets.get("data_dir")
ENGINE = dbutils.widgets.get("engine")
print(f"Repository: {REPO_ROOT}\nData dir:   {DATA_DIR}\nEngine:     {ENGINE}\nSpark:      {spark.version}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Run the pipeline

# COMMAND ----------

summary = run_pipeline(cfg, data_dir=DATA_DIR, engine=ENGINE, gold_runner="auto", regenerate=True, spark=spark)
paths = resolve_paths(cfg, DATA_DIR)
print(f"Run {summary['run_id']} finished. Silver engine: {summary['engine']}, Gold runner: {summary['gold_runner']}")

# COMMAND ----------

import duckdb
import pandas as pd

con = duckdb.connect(str(paths.duckdb), read_only=True)


def sql(query: str) -> pd.DataFrame:
    return con.execute(query).df()


display(sql("select step, layer, status, duration_seconds from ops.pipeline_steps"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Executive KPIs

# COMMAND ----------

display(sql("""
select total_transactions, successful_transactions, failed_transactions,
       round(processed_value_usd, 2) as processed_value_usd,
       round(reconciliation_rate * 100, 2) as reconciliation_rate_pct,
       open_exceptions, round(value_at_risk_usd, 2) as value_at_risk_usd,
       round(outstanding_settlement_usd, 2) as outstanding_settlement_usd,
       anomaly_flags, failed_quality_rules
from gold.gold_kpi_overview"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Bronze to Silver: what cleaning did (computed by the PySpark engine)

# COMMAND ----------

display(sql("select table_name, rows_in, exact_duplicates_removed, key_conflicts_removed, rows_out, engine from ops.silver_stats"))

# COMMAND ----------

# The Silver layer as a Spark DataFrame, queried with Spark SQL
from fintech_platform.databricks_utils import to_spark

silver_tx = to_spark(spark, sql("select * from silver.transactions"))
silver_tx.createOrReplaceTempView("silver_transactions")
display(spark.sql("""
  select payment_method, status_resolved, count(*) as transactions, round(sum(amount_usd), 2) as value_usd
  from silver_transactions group by 1, 2 order by 1, 2"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Reconciliation results (use the chart icon on the result to plot)

# COMMAND ----------

display(sql("""
select recon_status, count(*) as transactions, round(sum(amount_at_risk_usd), 2) as amount_at_risk_usd
from recon.reconciliation_results group by 1 order by 2 desc"""))

# COMMAND ----------

display(sql("""
select transaction_id, exception_type, severity, owner_team, currency,
       gateway_amount, ledger_amount, bank_amount, amount_at_risk_usd, explanation, recommended_action
from gold.gold_exception_management order by priority_rank, amount_at_risk_usd desc limit 50"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Accuracy check against the generator's ground truth

# COMMAND ----------

truth = pd.read_csv(paths.ground_truth / "reconciliation.csv")
res = sql("select transaction_id, recon_status from recon.reconciliation_results")
check = truth.merge(res, on="transaction_id")
print(f"Reconciliation accuracy vs ground truth: {(check.expected_status == check.recon_status).mean():.2%} "
      f"over {len(check):,} transactions")
display(pd.crosstab(check.expected_status, check.recon_status).reset_index())

# COMMAND ----------

# MAGIC %md
# MAGIC ## Anomalies, data quality and insights

# COMMAND ----------

display(sql("""select anomaly_type, severity, count(*) as flags, round(avg(risk_score), 1) as avg_risk_score
               from analytics.anomalies group by 1, 2 order by 1, 2"""))

# COMMAND ----------

display(sql("""select rule_id, layer, table_name, column_name, check_type, failed_records, failure_rate, status
               from dq.rule_results where status <> 'PASS' order by status, failure_rate desc"""))

# COMMAND ----------

display(sql("select severity, category, title, finding, business_impact, recommended_action from gold.business_insights"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Optional: publish to Unity Catalog as Delta tables
# MAGIC Set the `uc_target` widget to an existing catalog plus a schema name, e.g. `workspace.fintech_intelligence`.

# COMMAND ----------

from fintech_platform.databricks_utils import publish_to_unity_catalog

target = dbutils.widgets.get("uc_target").strip()
if target:
    tables = publish_to_unity_catalog(spark, paths.duckdb, target)
    print(f"Published {len(tables)} Delta tables to {target}")
    display(spark.sql(f"SHOW TABLES IN {target}"))
else:
    print("uc_target is blank: skipping Unity Catalog publish.")

# COMMAND ----------

con.close()
