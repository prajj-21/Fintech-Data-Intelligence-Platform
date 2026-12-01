# Running on Databricks

Two ways to show the platform on Databricks:

* **A. Notebook** (`databricks/01_run_platform_on_databricks.py`): runs the pipeline with the **PySpark** Silver engine, shows every layer with `display()`, verifies accuracy against ground truth and can publish all tables to **Unity Catalog** as Delta.
* **B. Databricks App**: hosts the Streamlit dashboard using `app.yaml`.

Tested against a local Spark 3.5 session with stubbed `dbutils`/`display`. Databricks UI labels change over time, so if a menu name differs slightly, look for the equivalent option.

## 0. Get the code into the workspace

Recommended: push the repo to GitHub first (section 4), then in Databricks:
**Workspace → (your folder) → Create → Git folder**, paste the GitHub URL, **Create Git folder**.

Alternative without GitHub: **Workspace → (your folder) → ⋮ → Import → File**, choose the zip.

## A. Run the notebook

1. Open `databricks/01_run_platform_on_databricks`.
2. Attach **Serverless** compute (or an all-purpose cluster on DBR 14.3 LTS or newer).
3. Optional: in the `uc_target` widget enter `<catalog>.fintech_intelligence` (on Free Edition the catalog is usually `workspace`). Leave blank to skip publishing.
4. **Run all**. The first cell installs `Faker`, `duckdb`, `PyYAML` and restarts Python. Do not install `pyspark` on Databricks.
5. Expect about 2 to 4 minutes. The final accuracy cell should print 100.00% over 45,605 transactions.

To use dbt instead of the built-in Gold runner, uncomment the optional `%pip install dbt-core dbt-duckdb` cell. The output is identical either way (proven by `tests/test_gold_dbt.py`).

If you published to Unity Catalog, open **Catalog → <catalog> → fintech_intelligence** to see 28 Delta tables such as `gold_gold_kpi_overview` and `recon_reconciliation_results`.

## B. Deploy the dashboard as a Databricks App

1. **Compute → Apps → Create app** (or **+ New → App**) → **Create a custom app**, name it e.g. `fintech-intelligence`.
2. When the app compute is ready, choose **Deploy** and select the Git folder (the repository root, which contains `app.yaml`).
3. Databricks installs `requirements.txt` and runs `streamlit run app/main.py`. On first open the app builds its own warehouse in `/tmp/fintech_data` (about 15 to 30 seconds, shown as a status message).
4. Open the app URL.

CLI alternative:

```bash
databricks apps create fintech-intelligence
databricks apps deploy fintech-intelligence --source-code-path /Workspace/Users/<you>/fintech-data-intelligence-platform
```

If Apps is not available in your workspace, run the dashboard locally (`python run_demo.py`) for the UI screenshots and use the notebook for the Databricks screenshots.

## C. Screenshot checklist for your portfolio

| # | Where | What to capture |
|---|---|---|
| 1 | Notebook, pipeline cell | Log output showing Bronze, Silver (PySpark), dbt `PASS=24`, "Pipeline finished" |
| 2 | Notebook, `ops.silver_stats` | Rows in, duplicates removed, rows out with `engine = spark` |
| 3 | Notebook, Spark SQL cell | Spark result table by payment method and status |
| 4 | Notebook, accuracy cell | "100.00% over 45,605 transactions" and the crosstab |
| 5 | Notebook, reconciliation cell | Switch the result to a bar chart (chart icon) |
| 6 | Catalog Explorer | The published Delta tables in your schema |
| 7 | App: Executive overview | KPI strip and reconciliation flow |
| 8 | App: Reconciliation center | Exception queue with an investigation panel open |
| 9 | App: Anomaly monitoring | A flag selected with its customer history chart |
| 10 | App: Data quality center | Score strip and failing-rule samples |
| 11 | App: Business insights | Findings with impact and actions |
| 12 | App: Pipeline & lineage | Lineage graph and step timings |

Reference screenshots from a local run are in `docs/screenshots/`; replace them with yours.

## D. Push the code to GitHub

```bash
cd fintech-data-intelligence-platform
git init -b main
git add .
git commit -m "FinTech Data Intelligence Platform: medallion pipeline, reconciliation, anomalies, DQ, dbt, dashboard"
git remote add origin https://github.com/<you>/fintech-data-intelligence-platform.git
git push -u origin main
```

Generated data (`data/raw`, `data/warehouse`, ...) is excluded by `.gitignore`; the small `data/sample` set is committed. After pushing, add your Databricks screenshots to `docs/screenshots/`, commit and push again. GitHub Actions (`.github/workflows/ci.yml`) runs the tests automatically.
