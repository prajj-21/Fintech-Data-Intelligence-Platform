.PHONY: install install-spark demo pipeline spark app test test-fast dbt-docs docs sample clean

PY ?= python

install:        ## install core dependencies
	$(PY) -m pip install -r requirements.txt
install-spark:  ## add local PySpark (needs Java 11/17)
	$(PY) -m pip install -r requirements-spark.txt
demo:           ## build everything and open the dashboard
	$(PY) run_demo.py
pipeline:       ## build everything without the dashboard
	$(PY) run_demo.py --no-app
spark:          ## run the Silver layer on PySpark
	$(PY) run_demo.py --engine spark --no-app
app:            ## dashboard only
	$(PY) -m streamlit run app/main.py
test:           ## full test suite (Spark parity runs if Java + PySpark exist)
	$(PY) -m pytest
test-fast:      ## skip Spark tests
	$(PY) -m pytest -m "not spark"
dbt-docs:       ## browse dbt lineage docs
	cd dbt && FINTECH_DUCKDB_PATH=../data/warehouse/fintech.duckdb dbt docs generate --profiles-dir . && dbt docs serve --profiles-dir .
docs:           ## regenerate data dictionary + impact report from the latest run
	$(PY) scripts/generate_docs.py
sample:         ## regenerate the small committed sample dataset
	$(PY) scripts/make_sample_data.py
clean:
	rm -rf data/raw data/silver data/warehouse data/dbt_artifacts .pytest_cache
