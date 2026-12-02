# Release v2.0.0 (manuscript version 13). Python 3.12 with requirements-dev.txt.
PYTHON ?= python

.PHONY: install lint test figures explorer verify verify-inputs

install:
	$(PYTHON) -m pip install -r requirements-dev.txt

lint:
	ruff check .

test:
	$(PYTHON) -m pytest

# Figs. 1-4, Supplementary Figs. 1-7 and main Tables 1-3, from the institution-level and the
# standardized-unit runs; rewrites manuscript_v13/figures/ and tables_main/ (restore them with
# `git checkout -- manuscript_v13` before `make verify`)
figures:
	$(PYTHON) scripts/revision/make_figures_v12.py --out manuscript_v13

# The network explorer. Needs the ROR dump v2.16 (doi:10.5281/zenodo.24378467) at
# data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip and the PubMed records in data/raw/
explorer:
	$(PYTHON) scripts/revision/build_network_explorer.py --no-artifact-page --out manuscript_v13/network_explorer

verify:
	$(PYTHON) scripts/release/verify_release.py

verify-inputs:
	$(PYTHON) scripts/release/verify_release.py --inputs-only
