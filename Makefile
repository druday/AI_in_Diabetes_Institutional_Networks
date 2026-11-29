# Targets marked ONLINE reach the network; every other target runs offline.
# PYTHON defaults to python3; the project's own interpreter is the python.org 3.12 build, e.g.
#   make test PYTHON=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3
PYTHON ?= python3
SUPPLEMENTS_VERSION ?= 7

.PHONY: install lint test fetch fetch-data run figures si-tables explorer supplements \
	verify verify-inputs

install:
	$(PYTHON) -m pip install -r requirements-dev.txt

lint:
	ruff check .

test:
	$(PYTHON) -m pytest

# ONLINE: PubMed E-utilities (the submitted retrieval; needs NCBI_EMAIL in .env).
fetch:
	$(PYTHON) scripts/fetch_pubmed.py --protocol config/protocol.yaml --output-dir data/raw

# ONLINE: the Zenodo data record and the ROR v2.16 dump that `explorer` needs.
fetch-data:
	@test -f scripts/release/fetch_data.py || { \
		echo "scripts/release/fetch_data.py is not written yet (it waits on the Zenodo DOI)."; \
		exit 1; }
	$(PYTHON) scripts/release/fetch_data.py

# The submitted pipeline (v1.0.0), in the period mode its run manifest records
# (outputs/runs/20260522T231418Z/run_manifest.json: period_mode_override "fixed").
# Needs data/raw/ and, for the HTML network files, pyvis (pip install -e ".[submitted]").
run:
	$(PYTHON) scripts/run_pipeline.py --protocol config/protocol.yaml \
		--raw-glob "data/raw/pubmed_records_*.jsonl" --period-mode fixed --with-funding

# The manuscript figures from the validated institution-level run.
figures:
	$(PYTHON) scripts/revision/make_figures_v7.py

# The Supplementary Information tables.
si-tables:
	$(PYTHON) manuscript_v7/tables/build_si_tables.py

# The network explorer (needs the ROR dump: make fetch-data). The release build has no
# claude.ai artifact variant.
explorer:
	$(PYTHON) scripts/revision/build_network_explorer.py --no-artifact-page

# The supplementary materials of one manuscript version, in one folder.
supplements:
	$(PYTHON) scripts/revision/assemble_supplements.py --version $(SUPPLEMENTS_VERSION)

# Every file against SHA256SUMS and the manifests; inputs that ship changed or absent are
# listed with their original hashes.
verify:
	@test -f scripts/release/verify_release.py || { \
		echo "scripts/release/verify_release.py is not written yet."; exit 1; }
	$(PYTHON) scripts/release/verify_release.py

# Only the inputs of the validated run that ship unchanged.
verify-inputs:
	@test -f scripts/release/verify_release.py || { \
		echo "scripts/release/verify_release.py is not written yet."; exit 1; }
	$(PYTHON) scripts/release/verify_release.py --inputs-only
