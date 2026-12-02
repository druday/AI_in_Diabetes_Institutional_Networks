"""Public export for manuscript version 13 (release v2.0.0): layered on export_public.py.

export_public.py (29 Nov 2026) exports the release as it stood for manuscript version 7. This
script imports it, never edits it, and changes only what version 13 changes (Uday's decisions of
1 Dec 2026; docs/revision/V13_PLAN.md and the TASKS log):

- added: the standardized units (data/labels_v2/units_std/v2/, the frozen rules' hand check
  outputs_v2/unit_std/v2/), the unit-level analysis runs (units_std_v2, with close pairs merged,
  on common publications, the 2019 null check), the derived results (derived_v12), the latest log
  of deviations from the plan (plan_deviations_v11), the v8-v13 table and figure builders with
  their tests, and the generated materials of manuscript_v13/ (figures with source data, main
  and supplementary tables, the network explorer) in place of manuscript_v7/'s;
- the four cuts: the revision record HTML (outputs_v2/l7_gold/record_v4/) is not exported, nor
  the report of the version 2.0 whole-frame labeling run (outputs_v2/l5_full/); the data record
  (build_zenodo_parts_v13.py) drops that run, the superseded records and stages, and the ROR
  dump, which ROR publishes itself;
- not exported either: the outputs of the first version of the unit-standardization rules,
  which were never used (outputs_v2/unit_std/ outside v2/, data/labels_v2/units_std/ outside v2/);
  its rules stay in config/ as protocol history;
- after the independent audit of the staged release (1 Dec 2026): the run log runs.log ships
  with its absolute path replaced (no shipped file hashes it once the revision record is out),
  so one hashed file keeps a home-folder path; the absent inputs point to ROR for the dump, which
  the data record no longer holds; the explorer files, shipped under manuscript_v13/ although its
  build manifest names manuscript_v11/, are not listed as absent; the inputs of the table
  builders that the release lacks (the revision record, the draft's reference list) are listed
  as absent; the masking statement says that rater B is never named and that the authors are
  named as decision makers in the protocol files and stage records;
- the repository's own files come from scripts/release/templates_v13/ (README, Makefile,
  citation files for v13 and the data record's DOI), and supplements/README.md is the v13
  supplement map (supplement_map below): every item of the paper's Data availability statement
  with where it is;
- the Supplementary Information is the pinned copy of the v13 Word file
  (release/pinned_si/v13/01_Supplementary_Information.docx, checked by its SHA-256); the live
  Word file under manuscript_v13/ is never read.

Three functions of export_public.py name manuscript_v7 in their bodies (input_rows,
earlier_versions, export); retarget() recompiles each with the v13 path, and stops if the text it
replaces is not found exactly once, so that a change to export_public.py cannot be missed.

Writes release/v13/AI_in_Diabetes_Institutional_Networks/ (the 29 Nov staging folder is kept for
comparison). Usage:
    python scripts/release/export_public_v13.py [--out DIR] [--zenodo DIR] [--release-date ...]
                                                [--allow-dirty]
"""

from __future__ import annotations

import argparse
import inspect
import json
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "scripts/revision"))

import assemble_supplements as asm  # noqa: E402
import build_zenodo_parts as bz  # noqa: E402
import build_zenodo_parts_v13 as bz13  # noqa: E402
import export_public as ex  # noqa: E402

MS = "manuscript_v13"
STAGING = ROOT / "release/v13/AI_in_Diabetes_Institutional_Networks"
ZENODO = bz13.OUT
TEMPLATES = "scripts/release/templates_v13"
SI_SOURCE = "release/pinned_si/v13/01_Supplementary_Information.docx"
SI_PINNED_SHA256 = "PIN"  # set by pin_si() below when the v13 SI is pinned
SI_LIVE = f"{MS}/AI_Diabetes_Supplementary_Information_v13.docx"
DATA_DOI = bz13.DATA_DOI

# the v8-v13 builders now ship (they made the v13 tables and figures); the Word builder, the
# plan builder, the pages and the submission assembler (which reads the Word builder) do not
SCRIPTS_REVISION_EXCLUDED = (
    "build_manuscript_docx.py",
    "build_plan_docx.py",
    "pages/*",
    "assemble_submission_v13.py",
)
# tests that need files the release does not hold: the v8-v11 table builders' tests read the
# draft manuscript folders manuscript_v8/-v11/, test_release_files.py checks the v7 templates
# (the v13 ones are checked by test_release_v13.py), test_write_plan_deviations.py reads the v7
# log of deviations, which the v11 log replaces (found by the clean-copy run, 1 Dec 2026)
TESTS_EXCLUDED = (
    "test_build_si_tables_v8.py",
    "test_build_si_tables_v9.py",
    "test_build_si_tables_v10.py",
    "test_build_si_tables_v11.py",
    "test_release_files.py",
    "test_write_plan_deviations.py",
    "test_api.py",
    "test_build_manuscript_docx.py",
    "test_build_manuscript_v*.py",
    "test_assemble_submission_v13.py",
)
OUTPUT_FOLDERS = [f for f in ex.OUTPUT_FOLDERS if f not in ("l5_full", "plan_deviations_v7")]
OUTPUT_FOLDERS += ["plan_deviations_v11", "may_run_by_institution_type"]
UNIT_RUNS = [
    "units_std_v2",
    "units_std_v2_close_merged",
    "units_std_v2_common_publications",
    "units_std_v2_null_check_2019",
    "derived_v12",
]
TEMPLATE_FILES = [*ex.TEMPLATE_FILES, "Makefile"]
RUNS_LOG = "outputs_v2/analysis_v2_1/runs.log"
# the table builders' manifests: their inputs that the release lacks are listed as absent
TABLE_MANIFESTS = (f"{MS}/tables_si/build_manifest.json",)
# table4_build_manifest.json under tables_main/ is the v12 builder's record, copied with the
# folder; v13's Table 4 is recorded in tables_si/build_manifest.json (confirmation pass, 1 Dec)
TABLES_MAIN_EXCLUDED = ("table4_build_manifest.json",)
EXPLORER_MANIFEST = f"{MS}/network_explorer/build_manifest.json"
ABSENT_TABLE_INPUTS = {
    "outputs_v2/l7_gold/record_v4/data/final_validation_by_code.csv": (
        "not in this release (the revision record, left out by the authors' decision of 1 Dec "
        "2026); the same values are in outputs_v2/l7_final/validation/by_code.csv"
    ),
    "outputs_v2/l7_gold/record_v4/data/quantified_results.csv": (
        "not in this release (the revision record, left out by the authors' decision of 1 Dec "
        "2026); the values the tables take from it are printed in the tables"
    ),
    "outputs_v2/l7_gold/record_v4/MANIFEST.txt": (
        "not in this release (the revision record's manifest, left out with the record)"
    ),
    "docs/revision/V13_SI_NOTES_REMOVED.md": (
        "not in this release: the authors' record of the Supplementary Notes removed from the "
        "paper on 1 Dec 2026; the outputs behind each paragraph the tables took from it are named "
        "in the tables' source comments"
    ),
}
PUBMED_RECORDS = (
    "withheld (PubMed records with abstracts, author names and e-mail addresses; the explorer "
    "reads the author names); retrieved from PubMed by scripts/fetch_pubmed.py"
)
_ALLOWLIST_V7 = ex.allowlist  # captured before configure() replaces it


def allowlist() -> list[ex.Entry]:
    """export_public.allowlist() with the v13 changes: its v7 manuscript entries, the revision
    record, the version 2.0 full-run report and the project Makefile and templates replaced or
    left out, the unit-level entries added."""
    out: list[ex.Entry] = []
    for en in _ALLOWLIST_V7():
        src = en.src
        if src.startswith("manuscript_v7/") and src != "manuscript_v7/tables/build_si_tables.py":
            continue  # the v7 materials; the v7 table builder stays (the v8 builder imports it)
        if src in (
            "outputs_v2/l7_gold/record_v4",
            "outputs_v2/l5_full",
            "outputs_v2/plan_deviations_v7",
            ex.SI_SOURCE,
            "Makefile",
        ):
            continue
        if src.startswith("scripts/release/templates/"):
            continue
        if src == RUNS_LOG:
            en = ex.Entry(src, rule="paths")
        elif src == "scripts/revision":
            en = ex.Entry(src, glob=en.glob, exclude=SCRIPTS_REVISION_EXCLUDED)
        elif src == "tests":
            en = ex.Entry(src, glob=en.glob, exclude=TESTS_EXCLUDED)
        out.append(en)
    have = {en.src for en in out}
    for d in OUTPUT_FOLDERS:
        if f"outputs_v2/{d}" not in have:
            out.append(ex.Entry(f"outputs_v2/{d}"))
    out += ex._files(
        "scripts/release/export_public_v13.py", "scripts/release/build_zenodo_parts_v13.py"
    )
    # the unit-level modules, written after the v7 export list
    out += ex._files("src/ai_diabetology/unit_level_v2.py", "src/ai_diabetology/unit_std.py")
    out.append(ex.Entry("data/labels_v2/units_std/v2"))
    out.append(ex.Entry("outputs_v2/unit_std/v2"))
    out += [ex.Entry(f"outputs_v2/analysis_v2_1/{d}") for d in UNIT_RUNS]
    out.append(ex.Entry(f"{MS}/figures"))
    out.append(ex.Entry(f"{MS}/tables_main", exclude=TABLES_MAIN_EXCLUDED))
    out.append(ex.Entry(f"{MS}/tables_si", exclude=("before_renumber/*",)))
    out += ex._files(*(f"{MS}/network_explorer/{n}" for n in ex.EXPLORER_FILES))
    out.append(ex.Entry(f"{MS}/network_explorer/data"))
    out.append(ex.Entry(SI_SOURCE, dst=ex.SI_REPO))
    out += [ex.Entry(f"{TEMPLATES}/{t}", rule="template", dst=t) for t in TEMPLATE_FILES]
    out.append(ex.Entry(f"{TEMPLATES}/gitignore", rule="template", dst=".gitignore"))
    return out


def retarget(name: str, pairs: list[tuple[str, str]]) -> None:
    """Recompile export_public.<name> with each old text replaced by the new one, in the module's
    own namespace; stops when an old text is not found exactly once."""
    src = textwrap.dedent(inspect.getsource(getattr(ex, name)))
    for old, new in pairs:
        n = src.count(old)
        if n != 1:
            raise SystemExit(f"export_public.{name}: {old!r} found {n} times, not once")
        src = src.replace(old, new)
    code = compile(src, f"<export_public.{name}, retargeted to {MS}>", "exec")
    exec(code, ex.__dict__)  # noqa: S102 - the module's own source, with the replacements above


# The supplement map of v13 (supplements/README.md): every item of the Data availability
# statement of manuscript v13, with where it is in this repository or the data record.
MAP_ROWS = [
    ("Supplementary Information", ["supplements/01_Supplementary_Information.docx"]),
    (
        "Supplementary Data 1: interactive network explorer",
        [f"{MS}/network_explorer/network_explorer.html"],
    ),
    (
        "Supplementary Data 2: domain codebook, version 2.1",
        ["config/prompts/codebook_v2_1_prompt.md"],
    ),
    ("PubMed identifiers of the cohort", ["data/labels_v2/cohort.parquet"]),
    (
        "Label tables with a data dictionary",
        [
            "data/labels_v2/units.parquet",
            "data/labels_v2/runs_v2_1/full/final_labels.parquet",
            "data/labels_v2/ror/unit_institution_all.parquet",
            "data/labels_v2/countries_v2_1/unit_country_final.parquet",
            "data/labels_v2/funders_v2_1/publication_funding.parquet",
            "outputs_v2/l10_release/data_dictionary.md",
        ],
    ),
    ("Domain codebook and the prompts", ["config/prompts/"]),
    ("Crosswalk to the 13 broader labels", ["config/crosswalk_v2_to_v1.yaml"]),
    (
        "Reference and validation labels",
        [
            "data/labels_v2/gold/",
            "data/labels_v2/fresh/",
            "data/labels_v2/fresh2/",
            "data/labels_v2/final/",
            "data/labels_v2/audit_v2_1/",
        ],
    ),
    (
        "Registry requests and responses",
        ["zenodo:ror_archive.tar.gz", "zenodo:openalex_archive.tar.gz"],
    ),
    (
        "Protocol files with the log of deviations from the plan",
        ["config/", "outputs_v2/plan_deviations_v11/"],
    ),
    (
        "The model batches as returned (all but the superseded run of codebook version 2.0 on "
        "every listed unit, whose scores on the reference set are in "
        "outputs_v2/l7_validation/first_test/)",
        ["zenodo:model_runs_*"],
    ),
    ("Standardization rules", ["config/units_std_v2.yaml", "config/units_std_v2.lock.json"]),
    ("Standardized-unit tables", ["data/labels_v2/units_std/v2/"]),
    ("Analysis outputs, institutions", ["outputs_v2/analysis_v2_1/institutions_validated/"]),
    ("Analysis outputs, standardized units", [f"outputs_v2/analysis_v2_1/{d}/" for d in UNIT_RUNS]),
    ("Networks of each period (GraphML)", ["zenodo:graphml.tar.gz"]),
    (
        "Source data of the figures and tables",
        [f"{MS}/figures/", f"{MS}/tables_main/", f"{MS}/tables_si/"],
    ),
]


def supplement_map(files: dict[str, dict], parts: list[str]) -> str:
    """supplements/README.md: each row's files with their SHA-256 (a folder: its file count), or
    the data-record parts that hold it. Stops on a row whose path is not shipped or not a part."""
    lines = [
        "# Supplement map",
        "",
        "Every item of the Data availability statement of the paper (manuscript version 13), with "
        "where it is: a path in this repository (a file with its SHA-256, a folder with its "
        f"number of files) or a part of the Zenodo data record (doi:{DATA_DOI}).",
        "",
        "| Item | Where | SHA-256 or files |",
        "| --- | --- | --- |",
    ]
    for item, paths in MAP_ROWS:
        for p in paths:
            if p.startswith("zenodo:"):
                pat = p.removeprefix("zenodo:")
                hits = sorted(
                    x for x in parts if x == pat or (pat.endswith("*") and x.startswith(pat[:-1]))
                )
                if not hits:
                    raise SystemExit(f"supplement map: no data-record part {pat}")
                where = "data record: " + ", ".join(f"`{h}`" for h in hits)
                lines.append(f"| {item} | {where} | see the data record's SHA256SUMS |")
            elif p.endswith("/"):
                n = sum(1 for k in files if k.startswith(p))
                if not n:
                    raise SystemExit(f"supplement map: nothing shipped under {p}")
                lines.append(f"| {item} | [`{p}`](../{p}) | {n} files |")
            else:
                if p not in files:
                    raise SystemExit(f"supplement map: {p} is not shipped")
                lines.append(f"| {item} | [`{p}`](../{p}) | `{files[p]['sha256']}` |")
            item = ""  # the item's name on its first row only
    return "\n".join(lines) + "\n"


def pin_si(write: bool) -> str:
    """The SHA-256 of the pinned v13 SI; with write, copies the built Word file there first."""
    src = ROOT / MS / "AI_Diabetes_Supplementary_Information_v13.docx"
    dst = ROOT / SI_SOURCE
    if write:
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
    if not dst.is_file():
        raise SystemExit(f"{SI_SOURCE} is not pinned; run with --pin-si")
    return ex.sha256_file(dst)


def configure(si_sha: str) -> None:
    """Point export_public at version 13 (constants, allowlist, the retargeted functions, the
    supplement map and the data record's parts)."""
    ex.SI_SOURCE, ex.SI_PINNED_SHA256, ex.SI_LIVE = SI_SOURCE, si_sha, SI_LIVE
    ex.STAGING, ex.ZENODO = STAGING, ZENODO
    ex.TEMPLATES = ROOT / TEMPLATES
    ex.allowlist = allowlist
    ex.HASHED_WITH_PATH = {k: v for k, v in ex.HASHED_WITH_PATH.items() if k != RUNS_LOG}
    retarget(
        "where_to_check",
        [
            (
                'return ("ROR data dump v2.16 (doi:10.5281/zenodo.24378467), also part "\n'
                '                "v2.16-2026-11-19-ror-data.zip of the Zenodo data record; '
                'place it at this path")',
                'return ("ROR data dump v2.16, published by ROR (doi:10.5281/zenodo.24378467) "'
                '\n                "and not redistributed here; download it and place it at this '
                'path")',
            ),
        ],
    )
    retarget(
        "input_rows",
        [
            (
                'for path, sha in bm["outputs_sha256"].items():\n        if path not in files:',
                'for path, sha in bm["outputs_sha256"].items():\n'
                "        shipped = files.get(\n"
                '            path.replace("manuscript_v11/", "manuscript_v13/", 1))\n'
                '        if path not in files and (shipped is None or shipped["sha256"] != sha):',
            ),
            (
                'bm = json.loads((root / "manuscript_v7/network_explorer/build_manifest.json")',
                f'bm = json.loads((root / "{MS}/network_explorer/build_manifest.json")',
            ),
            (
                'r["named_by"].append("manuscript_v7/network_explorer/build_manifest.json")\n',
                f'r["named_by"].append("{MS}/network_explorer/build_manifest.json")\n',
            ),
            (
                'r["named_by"].append("manuscript_v7/network_explorer/build_manifest.json'
                ' (output)")',
                f'r["named_by"].append("{MS}/network_explorer/build_manifest.json (output)")',
            ),
        ],
    )
    retarget(
        "earlier_versions",
        [
            (
                '("outputs_v2/", "data/labels_v2/", "manuscript_v7/")',
                f'("outputs_v2/", "data/labels_v2/", "{MS}/")',
            ),
        ],
    )
    retarget(
        "export",
        [
            ("Word file under manuscript_v7/ is not read", f"Word file under {MS}/ is not read"),
            (
                "the pinned copy staged on 28 Nov 2026; the live ",
                "the pinned copy of the v13 Word file; the live ",
            ),
            (
                '"script": "scripts/release/export_public.py"',
                '"script": "scripts/release/export_public_v13.py (layered on export_public.py)"',
            ),
            (
                '"author and the co-authors named after \'Prof.\' replaced by their role; no "\n'
                '                     "rater is named in any file, except that the two files of "\n'
                '                     "hashed_files_with_an_absolute_path keep the user-folder '
                'name of the "',
                '"author and the co-authors named after \'Prof.\' replaced by their role. Rater "'
                '\n                     "B is never named; the authors are named in the author "'
                '\n                     "lists and, as decision makers or (the first author, "'
                '\n                     "who is rater A) as rater and checker, in the protocol "'
                '\n                     "files, stage "'
                '\n                     "records, code and documentation. The file of "'
                '\n                     "hashed_files_with_an_absolute_path keeps the user-folder '
                'name of the "',
            ),
        ],
    )
    rows_v13 = ex.input_rows

    def input_rows(files, root=ROOT):
        """The retargeted input_rows, plus the table builders' inputs the release lacks."""
        rows = rows_v13(files, root)
        have = {r["path"] for r in rows}
        for mpath in TABLE_MANIFESTS:
            m = json.loads((root / mpath).read_text())
            for path, sha in m["inputs_sha256"].items():
                if path in files or path in have:
                    continue
                if path not in ABSENT_TABLE_INPUTS:
                    raise SystemExit(f"{mpath}: input {path} is not shipped and not explained")
                rows.append(
                    {
                        "path": path,
                        "sha256": sha,
                        "named_by": [mpath],
                        "status": "absent",
                        "check_at": ABSENT_TABLE_INPUTS[path],
                    }
                )
                have.add(path)
        bm = json.loads((root / EXPLORER_MANIFEST).read_text())
        for path, sha in bm["author_names"]["files_sha256"].items():
            if path not in files and path not in have:
                rows.append(
                    {
                        "path": path,
                        "sha256": sha,
                        "named_by": [f"{EXPLORER_MANIFEST} (author_names)"],
                        "status": "absent",
                        "check_at": PUBMED_RECORDS,
                    }
                )
                have.add(path)
        return sorted(rows, key=lambda r: r["path"])

    ex.input_rows = input_rows
    bz13.configure()

    def repo_index(out, version, files, zenodo=None, part_sha=None):  # noqa: ARG001
        return supplement_map(files, sorted({p.name for p in bz.parts(ROOT)}))

    asm.repo_index = repo_index


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=STAGING)
    ap.add_argument("--zenodo", type=Path, default=ZENODO)
    ap.add_argument("--allow-dirty", action="store_true")
    ap.add_argument("--release-date", default=ex.RELEASE_DATE)
    ap.add_argument(
        "--pin-si", action="store_true", help="copy the built v13 Word SI to the pinned path first"
    )
    args = ap.parse_args(argv)
    configure(pin_si(args.pin_si))
    m = ex.export(
        args.out, args.zenodo, release_date=args.release_date, allow_dirty=args.allow_dirty
    )
    print(
        json.dumps(
            {
                "staging": str(args.out),
                "files": len(m["files"]),
                "bytes": sum(v["bytes"] for v in m["files"].values()),
                "changed_from_source": sum(1 for v in m["files"].values() if v["changed"]),
                "inputs": {
                    s: sum(r["status"] == s for r in m["inputs"])
                    for s in ("unchanged", "changed", "absent")
                },
                "zenodo_parts": len(m["zenodo_data_parts"]),
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
