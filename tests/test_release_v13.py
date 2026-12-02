"""Release v2.0.0 for manuscript version 13 (scripts/release/export_public_v13.py and
build_zenodo_parts_v13.py, layered on the v7 release scripts).

Each test comes from a decision or from the fault it guards against:

- Uday's four cuts of 1 Dec 2026: no version 2.0 whole-frame run (neither its data-record part
  nor its report, outputs_v2/l5_full/), no superseded records or stages, no ROR dump in the data
  record, no revision record HTML; the first version of the unit-standardization rules, whose
  outputs were never used, is not exported either.
- The v13 materials replace the v7 ones (only the v7 table builder stays, because the v8 builder
  imports it), and the unit-level runs, tables and hand check ship.
- A retargeted function of the v7 scripts must find the text it replaces exactly once: a later
  edit of the v7 script would otherwise go unnoticed and the export would name manuscript_v7.
- The supplement map names only what ships: a row whose path is not in the release stops it.
"""

import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REL = ROOT / "scripts/release"
needs_project = pytest.mark.skipif(
    not (ROOT / "manuscript_v13").is_dir() or not (ROOT / "outputs_v2").is_dir(),
    reason="needs the authors' project (manuscript_v13/ and outputs_v2/)",
)


@pytest.fixture(scope="module")
def v13():
    for p in (str(REL), str(ROOT / "scripts/revision")):
        if p not in sys.path:
            sys.path.insert(0, p)
    mod = importlib.import_module("export_public_v13")
    if not (ROOT / mod.SI_SOURCE).is_file():
        pytest.skip("the v13 SI is not pinned in this copy")
    mod.configure(mod.pin_si(False))
    return mod


@needs_project
def test_the_four_cuts_are_not_exported(v13):
    import build_zenodo_parts as bz
    import export_public as ex

    plan = [repo for _, repo, _ in ex.resolve(ex.allowlist(), ROOT)]
    for gone in (
        "outputs_v2/l7_gold/record_v4/",
        "outputs_v2/l5_full/",
        "outputs_v2/unit_std/check/",
        "outputs_v2/plan_deviations_v7/",
    ):
        assert not [r for r in plan if r.startswith(gone)], gone
    assert "outputs_v2/unit_std/summary.json" not in plan
    names = {p.name for p in bz.parts(ROOT)}
    assert not names & set(v13.bz13.CUT)
    assert {
        "model_runs_v2_0_smoke.tar.gz",
        "model_runs_v2_0_pilot.tar.gz",
        "model_runs_v2_1_full.tar.gz",
        "graphml.tar.gz",
    } <= names
    graphml = next(p for p in bz.parts(ROOT) if p.name == "graphml.tar.gz")
    assert graphml.paths == ["manuscript_v13/network_explorer/graphml"]


@needs_project
def test_v13_materials_replace_v7_and_the_unit_level_ships(v13):
    import export_public as ex

    plan = [repo for _, repo, _ in ex.resolve(ex.allowlist(), ROOT)]
    assert [r for r in plan if r.startswith("manuscript_v7/")] == [
        "manuscript_v7/README.md",
        "manuscript_v7/tables/build_si_tables.py",
    ]
    for must in (
        "manuscript_v13/network_explorer/network_explorer.html",
        "manuscript_v13/tables_main/table4_sensitivity.csv",
        "manuscript_v13/tables_si/table7.md",
        "data/labels_v2/units_std/v2/std_unit_table.parquet",
        "outputs_v2/unit_std/v2/check/breakdown_r2/breakdown.json",
        "outputs_v2/analysis_v2_1/units_std_v2/MANIFEST.json",
        "outputs_v2/analysis_v2_1/derived_v12/clinical_technical_cooccurrence.csv",
        "outputs_v2/plan_deviations_v11/plan_deviations.csv",
        "scripts/revision/build_si_tables_v13.py",
        "supplements/01_Supplementary_Information.docx",
        "Makefile",
        "README.md",
    ):
        assert must in plan, must
    assert "scripts/revision/assemble_submission_v13.py" not in plan
    assert not [r for r in plan if r.startswith("tests/test_build_manuscript_v")]


def test_a_retarget_that_does_not_match_stops(v13):
    with pytest.raises(SystemExit, match="found 0 times"):
        v13.retarget("zenodo_rows", [("text that is not in the function", "x")])


def test_the_supplement_map_names_only_what_ships(v13):
    files = {
        r: {"sha256": "a" * 64}
        for rows in v13.MAP_ROWS
        for p in rows[1]
        for r in ([p + "x"] if p.endswith("/") else [p])
        if not p.startswith("zenodo:")
    }
    parts = [
        "ror_archive.tar.gz",
        "openalex_archive.tar.gz",
        "model_runs_v2_1_full.tar.gz",
        "graphml.tar.gz",
    ]
    text = v13.supplement_map(files, parts)
    assert "doi:10.5281/zenodo.24736183" in text and "`graphml.tar.gz`" in text
    files.pop("data/labels_v2/cohort.parquet")
    with pytest.raises(SystemExit, match="cohort.parquet is not shipped"):
        v13.supplement_map(files, parts)
    with pytest.raises(SystemExit, match="no data-record part graphml"):
        v13.supplement_map(
            {**files, "data/labels_v2/cohort.parquet": {"sha256": "b" * 64}},
            [p for p in parts if p != "graphml.tar.gz"],
        )


# The independent audit of the staged release (1 Dec 2026) found the faults below.


@needs_project
def test_the_run_log_ships_without_its_home_folder_path(v13):
    """runs.log kept a home-folder path for the sake of the revision record, which is cut."""
    import export_public as ex

    assert v13.RUNS_LOG not in ex.HASHED_WITH_PATH
    assert list(ex.HASHED_WITH_PATH) == [
        "outputs_v2/analysis_v2_1/institutions_validated/MANIFEST.json"
    ]
    rules = {repo: rule for _, repo, rule in ex.resolve(ex.allowlist(), ROOT)}
    assert rules[v13.RUNS_LOG] == "paths"


@needs_project
def test_absent_inputs_point_to_what_exists(v13):
    """The dump was named as a data-record part after it was cut; the explorer's files, shipped
    under manuscript_v13/, were listed as withheld; the table builders' inputs that the release
    lacks were not listed at all."""
    import export_public as ex

    assert "not redistributed" in ex.where_to_check("data/labels_v2/ror/dump/x.zip")
    assert "Zenodo data record" not in ex.where_to_check("data/labels_v2/ror/dump/x.zip")
    plan = {
        repo: {"sha256": ex.sha256_file(src), "why": ""}
        for src, repo, _ in ex.resolve(ex.allowlist(), ROOT)
    }
    rows = {r["path"]: r for r in ex.input_rows(plan, ROOT)}
    assert not [p for p in rows if p.startswith("manuscript_v11/network_explorer/")]
    for path in v13.ABSENT_TABLE_INPUTS:
        assert rows[path]["status"] == "absent" and rows[path]["check_at"]


def test_the_templates_name_only_what_ships(v13):
    """The v13 templates still named manuscript_v7/, the dump as a data-record part, a make
    target the Makefile lacks and Supplementary Data the paper does not have."""
    t = ROOT / "scripts/release/templates_v13"
    text = "\n".join(p.read_text() for p in t.rglob("*") if p.is_file())
    # manuscript_v7/ is named only to explain why its one file ships (review of 2 Dec 2026)
    assert "manuscript_v7/ |" not in text
    for stale in (
        "redistributed unchanged",
        "fetch-data",
        "Supplementary Data 3",
        "Supplementary Data 4",
        "Tables 1-4",
    ):
        assert stale not in text, stale
    assert (
        "rater B, a trained student rater, is not named in this repository"
        in (t / "README.md").read_text()
    )
    cff = (t / "CITATION.cff").read_text()
    start = cff.index("  - type: dataset")
    dataset = cff[start : cff.index("  - type:", start + 1)]
    assert dataset.count("family-names:") == 7


def test_the_supplement_map_lists_the_crosswalk_and_the_cut_run(v13):
    rows = dict(v13.MAP_ROWS)
    assert rows["Crosswalk to the 13 broader labels"] == ["config/crosswalk_v2_to_v1.yaml"]
    assert not [k for k in rows if k.startswith("Every model batch")]


@needs_project
def test_the_confirmation_pass_faults_stay_fixed(v13):
    """The v12 Table 4 manifest shipped as if it were v13's; the SI tables cited the record of the
    removed notes and the May run's failures by institution type, neither shipped nor listed; the
    explorer's PubMed inputs were not listed as absent."""
    import export_public as ex

    plan = {
        repo: {"sha256": ex.sha256_file(src), "why": ""}
        for src, repo, _ in ex.resolve(ex.allowlist(), ROOT)
    }
    assert "manuscript_v13/tables_main/table4_build_manifest.json" not in plan
    assert "outputs_v2/may_run_by_institution_type/by_institution_type.csv" in plan
    rows = {r["path"]: r for r in ex.input_rows(plan, ROOT)}
    assert rows["docs/revision/V13_SI_NOTES_REMOVED.md"]["status"] == "absent"
    raw = [p for p in rows if p.startswith("data/raw/pubmed_records")]
    assert raw and all("fetch_pubmed.py" in rows[p]["check_at"] for p in raw)
    assert "manuscript_v12/references.json" not in rows


# The full-repository review of 2 Dec 2026 found superseded and provenance material presented as
# current (the OpenAI sidecar's README, the v2.0 codebook, "the validation" in the codebook's change
# log), folders whose status a reader could not tell, and v12 leftovers in tables_si/.


@needs_project
def test_folder_guides_status_notes_and_leftovers(v13):
    import export_public as ex

    plan = {repo: rule for _, repo, rule in ex.resolve(ex.allowlist(), ROOT)}
    for guide in (
        "config/README.md",
        "src/README.md",
        "scripts/README.md",
        "outputs_v2/README.md",
        "outputs_v2/plan_deviations_v11/README.md",
        "manuscript_v13/README.md",
        "manuscript_v7/README.md",
    ):
        assert plan.get(guide) == "template", guide
    for gone in (
        "manuscript_v13/tables_si/renumbering.json",
        "manuscript_v13/tables_si/references.md",
    ):
        assert gone not in plan
    for path in v13.BANNERS:
        assert path in plan, path
    data, why = ex.transform(
        ROOT / "sidecars/llm_affiliation_classification/README.md", "", {}, ROOT
    )
    assert data.startswith(b"> **Provenance only; not the method of the revised paper.**")
    assert v13.NOTE_WHY in why
    note = v13.BANNERS["docs/revision/codebook_v2_1_changes.md"]
    assert "practice rounds" in note and "94 of 100" in note
