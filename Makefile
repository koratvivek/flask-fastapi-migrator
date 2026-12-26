PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
SAMPLE ?= sample_app
OUT ?= out

.PHONY: install ingest migrate verify test test-flask clean

.venv:
	python3 -m venv .venv
	$(PIP) install -U pip
	$(PIP) install -r requirements.txt
	$(PIP) install -e .

install: .venv

ingest: install
	$(PYTHON) -m migrator.cli ingest

migrate: install
	$(PYTHON) -m migrator.cli migrate $(SAMPLE) --out $(OUT)

# Original Flask suite, then the same suite against the committed FastAPI app.
# No model calls.
verify: install
	cd sample_app && ../$(PYTHON) -m pytest tests -q
	$(PYTHON) -m pytest tests/test_migrated_suite.py -q
	$(PYTHON) -m migrator.cli verify --app migrated --tests sample_app/tests

test: install
	$(PYTHON) -m pytest tests -q
	cd sample_app && ../$(PYTHON) -m pytest tests -q

test-flask: install
	cd sample_app && ../$(PYTHON) -m pytest tests -q

clean:
	rm -rf .venv .migrator .chroma out .pytest_cache
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
