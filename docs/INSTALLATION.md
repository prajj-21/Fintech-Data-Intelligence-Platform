# Installation guide

## Requirements

* Python 3.10, 3.11 or 3.12
* About 1 GB free disk, 4 GB RAM
* Optional for the PySpark engine: Java 11 or 17 (`java -version`)

## Setup

```bash
git clone https://github.com/<you>/fintech-data-intelligence-platform.git
cd fintech-data-intelligence-platform
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install -r requirements.txt      # add PySpark: pip install -r requirements-spark.txt
```

## Run

| Goal | Command |
|---|---|
| Everything + dashboard | `python run_demo.py` |
| Pipeline only | `python run_demo.py --no-app` |
| PySpark Silver engine | `python run_demo.py --engine spark` |
| Force the built-in Gold runner | `python run_demo.py --gold-runner sql` |
| New random dataset | `python -m fintech_platform.cli --seed 7` (with `PYTHONPATH=src`) |
| Bigger dataset | `python -m fintech_platform.cli --transactions 200000` (with `PYTHONPATH=src`) |
| Dashboard only | `streamlit run app/main.py` |
| dbt lineage docs | `make dbt-docs` |
| Regenerate docs from the latest run | `python scripts/generate_docs.py` |

The dashboard builds the data itself on first launch if the warehouse does not exist.

Output locations: raw files in `data/raw`, Silver Parquet in `data/silver`, warehouse at `data/warehouse/fintech.duckdb`. Set `FINTECH_DATA_DIR` to put them elsewhere.

## Exploring the warehouse

```bash
python -c "import duckdb; c=duckdb.connect('data/warehouse/fintech.duckdb', read_only=True); print(c.sql('select * from gold.gold_kpi_overview'))"
```

Or use the DuckDB CLI or DBeaver with the same file.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `JAVA_HOME is not set` / Spark fails to start | Install Java 17 or use the default pandas engine |
| `Could not set lock on file ... fintech.duckdb` | Another program holds a **write** lock (e.g. a DuckDB CLI session). Close it. The dashboard's read lock does not block the pipeline on Linux/macOS; on Windows stop the dashboard before re-running from the CLI. |
| dbt errors | Run with `--gold-runner sql`; same models, no dbt dependency |
| Port 8501 busy | `python run_demo.py --port 8502` |
| Fonts look different offline | The dashboard loads IBM Plex Sans from Google Fonts and falls back to system fonts |
