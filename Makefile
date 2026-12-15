# Targets for Linux/macOS (make). On Windows use: python scripts/tasks.py <target>
PY ?= .venv/bin/python
COV = --cov=src/kohasearch/rules --cov=src/kohasearch/search --cov=src/kohasearch/sidecar --cov=src/kohasearch/ai

.PHONY: setup fetch data index queries pool test test-all coverage lint eval secrets retention web import-graph report

setup:
	python3 -m venv .venv && $(PY) -m pip install -r requirements-dev.txt && $(PY) -m pip install -e .
fetch:
	$(PY) scripts/fetch_openlibrary.py --max-candidates 30000 --max-sparse 8000
data:
	$(PY) scripts/build_catalog.py --n 8000 --seed 42
index:
	$(PY) scripts/build_index.py
queries:
	$(PY) scripts/make_queries.py --seed 42
pool:
	$(PY) scripts/make_judging_pool.py --depth 10 --seed 42
test:
	$(PY) -m pytest -m "not real_model" --junitxml=reports/junit.xml
test-all:
	$(PY) -m pytest --junitxml=reports/junit.xml $(COV) --cov-report=term-missing --cov-report=xml:reports/coverage.xml --cov-report=html:reports/coverage_html
coverage:
	$(PY) -m pytest -m "not real_model" -q $(COV) --cov-report=term-missing --cov-report=xml:reports/coverage.xml
lint:
	$(PY) -m ruff check src tests scripts && $(PY) -m ruff format --check src tests scripts
eval:
	$(PY) scripts/run_eval.py --split dev --seed 42
secrets:
	sh scripts/scan_secrets.sh  # pragma: allowlist secret (false positive: target name)
retention:
	$(PY) -m kohasearch.cli retention
web:
	$(PY) -m kohasearch.web.app
import-graph:
	$(PY) scripts/import_graph.py
report:
	$(PY) scripts/make_test_report.py reports/junit.xml
