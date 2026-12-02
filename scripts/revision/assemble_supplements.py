"""Plan M10: gather the supplementary materials of one manuscript version into one folder.

Copies every supplementary item, in the first author's order (the Supplementary Information
Word file, then the labeling HTML, then the network explorer HTML, then Supplementary Data 2-12),
into Supplementary_Materials/AI_Diabetes_Supplementary_Materials_v<N>/ at the project root, with
file names that start with the order and the supplement label, and writes an index:

    README.md       every item (label, title, file, source path, how it was copied) and every
                    copied file with its SHA-256 and size
    SHA256SUMS.txt  the same checksums, for `shasum -a 256 -c SHA256SUMS.txt`

When a new version is assembled, the folder of the previous version is moved, unchanged, into
Supplementary_Materials/Archive/; the folder of an earlier version is never deleted. Running
again for a version whose folder exists needs --rebuild, which replaces that version's folder in
place once the new one is complete: an earlier build of the same version is a copy of the same
sources, not an earlier version, so it is not archived.

These are copies for easy reference, not sources: the folder is ignored by git, the sources stay
where they are (most are frozen), and nothing leaves the machine.

Personal data. A copied data file (CSV, JSON, JSONL, Markdown, text, YAML, Parquet, XLSX) that
holds an e-mail address, a claude.ai account identifier, a rater's or an author's name or an
absolute path in a home folder is written as a de-identified copy (replaced by "[e-mail
address]", "[account id]", "[rater A]" or "[rater B]", or the author's role; a path inside the
project by the project-relative path, any other by "/Users/[user]"). No name is written here.
The raters' given names are recognized by their SHA-256 (RATER_NAME_SHA256); every other name
(surnames, the authors who did not rate) comes from the git-ignored scrub list,
config/local/scrub_names.txt, read through src/ai_diabetology/deidentify.py, each replaced by
the role the list gives ("Prof. <surname>" by "the senior author"); without the list the run
stops. A rater's given name is found in any case and inside a token: each run of letters is
checked whole and in its parts, split at case changes ("with_<name>", "<Name>Smith" and
"<NAME>" are all found). A name of the scrub list of two or more words is found in any case; a
one-word name only after "Prof." or "Professor" or before its role in brackets, because such a
word is also part of place and institution names (_name_rule).
A Word file whose only hit is in its document properties (author, last modified by) is copied
with those properties cleared. Other files (HTML, Word body, code, zip archives, and any file
whose type is not known but reads as text) are copied byte for byte only if a scan finds none of
these; an HTML page's encoded data blocks (the explorer's gzip and base64 script blocks) are
decoded and scanned too. Otherwise the run stops, as it does on a binary file of an unknown
type. The README says which files are de-identified copies;
their checksums differ from their sources' (and from the release manifest,
outputs_v2/l10_release/manifest.json).

Usage:
    python scripts/revision/assemble_supplements.py --version 7 [--rebuild]
"""

import argparse
import base64
import binascii
import datetime as dt
import functools
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from ai_diabetology import deidentify as de  # noqa: E402

DEST = ROOT / "Supplementary_Materials"
FOLDER = "AI_Diabetes_Supplementary_Materials_v{v}"
FOLDER_RE = re.compile(r"^AI_Diabetes_Supplementary_Materials_v(\d+)$")

# deidentify's union rule (the L2 rule, the standard address regex and the obfuscated shapes
# such as "jdoe{at}example.org"), so that every public copy masks the same addresses. Fault (29 Nov
# 2026): this script kept its own plain pattern, which misses the space-before-@, "163. com" and
# "{at}" shapes, after the release export had moved to the union rule.
EMAIL = de.EMAIL
ACCOUNT = re.compile(r"\bu_[A-Za-z0-9_-]{20,}")
# SHA-256 of the lower-case given name of each rater (rater A, the first author; rater B, the
# trained student rater), so that the script itself names nobody
RATER_NAME_SHA256 = {
    "7b5515975e1b8d8d5def96cd0d00c065c94761541fcc0db64cc99df716fac127": "[rater A]",
    "2d28bc69bea2d1c5ecc95031aa6051ab2d28b833c19dd5763f98d486c72421e4": "[rater B]",
}
# a run of letters (so "with_name" and "name2" yield "name"), and its parts at case changes
LETTERS = re.compile(r"[A-Za-z]{3,}")
PART = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
# encoded data (base64 images and fonts of an HTML page, long digests): not text, so no name is
# looked for or replaced inside it (its mixed-case runs would match by chance)
BLOB = re.compile(r"[A-Za-z0-9+/=_-]{200,}")
# an absolute path in a home folder (macOS), up to the next quote, space-free run or line end
HOME_PATH = re.compile(r"/Users/(?!\[user\])[^/\s\"'<>]+")
TEXT_TYPES = {".csv", ".tsv", ".json", ".jsonl", ".md", ".txt", ".yaml", ".yml"}
SCAN_TYPES = {".html", ".htm", ".py", ".mjs", ".js", ".graphml", ".xml", ".svg"}
# binary types copied byte for byte; a binary file of any other type stops the run
BINARY_TYPES = {".png", ".pdf", ".jpg", ".jpeg", ".gif", ".gz"}
# an HTML page's encoded data block (the network explorer's gzip + base64 data)
DATA_BLOCK = re.compile(
    r"<script\b[^>]*type=[\"']application/octet-stream[\"'][^>]*>\s*([A-Za-z0-9+/=\s]+?)\s*</script>",
    re.I,
)
SKIP = {".DS_Store"}
# empty marker files the claude.ai page export leaves beside each saved file
# (".B-001.json,by-others"); they hold no data
SKIP_SUFFIX = "by-others"


@dataclass
class Item:
    order: int
    label: str
    title: str
    src: str  # relative to the project root; may hold {v}
    dest: str  # relative to the version folder; may hold {v}
    mode: str = "copy"  # copy (a file or a folder), zip (a folder as one .zip), manifest
    names: bool = False  # human-label files (rater names are now replaced in every copy)
    note: str = ""
    glob: str = "*"
    # (pattern, replacement) applied to each copied file's name, to give it the supplement label
    rename: tuple[str, str] | None = None
    files: list[dict] = field(default_factory=list)


def default_items(v: int) -> list[Item]:
    ms = f"manuscript_v{v}"
    si = f"01_Supplementary_Information_v{v}"
    d13 = "03_Supplementary_Data_13"
    return [
        # 1. the Supplementary Information Word file, with its figures and tables as files
        Item(
            1,
            "Supplementary Information",
            "Supplementary Notes 1-13, Supplementary Tables "
            "1-30 and Supplementary Figs. 1-5, in one Word file",
            f"{ms}/AI_Diabetes_Supplementary_Information_v{v}.docx",
            f"{si}.docx",
            note="The PDF the journal asks for is exported from this file in Word.",
        ),
        Item(
            1,
            "Supplementary Figs. 1-5",
            "The Supplementary Figures as separate files (PDF and 300 dpi PNG)",
            f"{ms}/figures",
            f"{si}_files/figures",
            glob="sfig*.*",
            rename=(r"^sfig(\d+)", r"Supplementary_Fig_\1"),
        ),
        Item(
            1,
            "Supplementary Figs. 1-5, source data",
            "Values drawn in each Supplementary Figure",
            f"{ms}/figures/source_data",
            f"{si}_files/source_data",
            glob="sfig*.csv",
            rename=(r"^sfig(\d+)", r"Supplementary_Fig_\1"),
        ),
        Item(
            1,
            "Supplementary Tables 11, 15-27 and 30",
            "Machine-readable copies of the generated "
            "Supplementary Tables (si<N><part>.csv); Tables 1-10, 12-14, 28 and 29 exist only "
            "in the Word file",
            f"{ms}/tables/csv",
            f"{si}_files/tables_csv",
        ),
        # 2. the labeling HTML
        Item(
            2,
            "Supplementary Data 1",
            "Revision record (version 4): every labeling step, "
            "both raters' labels, the settlement and the scored checks, as one standalone "
            "HTML page",
            "outputs_v2/l7_gold/record_v4/gold_standard_record.html",
            "02_Supplementary_Data_01_Revision_Record_v4.html",
            note="Raters named only as rater A and rater B; e-mail addresses already "
            "redacted in the record.",
        ),
        Item(
            2,
            "Supplementary Data 1",
            "The record's full package: section pages, data/ "
            "(14 CSV files), record.json and MANIFEST.txt",
            "outputs_v2/l7_gold/record_v4.zip",
            "02_Supplementary_Data_01_Revision_Record_v4.zip",
        ),
        Item(
            2,
            "Labeling page (unnumbered)",
            "The labeling page as used for the audit of 200 adjudicated labels (step L6): the "
            'page built for rater A, "Label audit · rater A", with codebook version 2.1 '
            "embedded. It was built from the same template and script as the gold-standard "
            "rater pages. It holds no units, labels or answers: inside claude.ai it loads its "
            "200 units from, "
            "and saves verdicts to, the page's own store, so opened as a file it shows the "
            "codebook and a message that the units cannot be loaded",
            "outputs_v2/l6_audit/page/rater_A.html",
            "02_Labeling_Page_L6_audit_rater_A_no_data.html",
            note="Not numbered in the SI. Copied as is: it holds no personal data (checked). "
            "The gold-standard rater pages exist only as claude.ai artifacts with private "
            "stores; the institution-check page is left out because a code comment names "
            "rater A.",
        ),
        # 3. the network explorer
        Item(
            3,
            "Supplementary Data 13",
            "Network explorer: one standalone interactive page of "
            "the harmonized institution networks (needs internet for its two chart libraries)",
            f"{ms}/network_explorer/network_explorer.html",
            f"{d13}_Network_Explorer_v{v}.html",
        ),
        Item(
            3,
            "Supplementary Data 13",
            "The network files: 30 GraphML files (24 institution "
            "views, 6 unit views) with MANIFEST.json, in one zip",
            f"{ms}/network_explorer/graphml",
            f"{d13}_Network_GraphML_v{v}.zip",
            mode="zip",
        ),
        Item(
            3,
            "Supplementary Data 13",
            "Provenance of the explorer: its data tables, build manifest and checks",
            f"{ms}/network_explorer",
            f"{d13}_Network_Explorer_v{v}_provenance",
            glob="build_manifest.json",
        ),
        Item(
            3,
            "Supplementary Data 13",
            "",
            f"{ms}/network_explorer",
            f"{d13}_Network_Explorer_v{v}_provenance",
            glob="check*.json",
        ),
        Item(
            3,
            "Supplementary Data 13",
            "",
            f"{ms}/network_explorer/data",
            f"{d13}_Network_Explorer_v{v}_provenance/data",
        ),
        # 4-14. Supplementary Data 2-12, in the SI's order
        Item(
            4,
            "Supplementary Data 2",
            "Codebook version 1 and the May 2026 run: the "
            "submitted protocol, the classification code with its prompt, the failure "
            "analysis and its outputs",
            "config/protocol.yaml",
            "04_Supplementary_Data_02_Codebook_v1/protocol.yaml",
        ),
        Item(
            4,
            "Supplementary Data 2",
            "",
            "src/ai_diabetology_llm/config.py",
            "04_Supplementary_Data_02_Codebook_v1/ai_diabetology_llm_config.py",
        ),
        Item(
            4,
            "Supplementary Data 2",
            "",
            "src/ai_diabetology_llm/pipeline.py",
            "04_Supplementary_Data_02_Codebook_v1/ai_diabetology_llm_pipeline.py",
        ),
        Item(
            4,
            "Supplementary Data 2",
            "",
            "scripts/revision/may_run_failures.py",
            "04_Supplementary_Data_02_Codebook_v1/may_run_failures.py",
        ),
        Item(
            4,
            "Supplementary Data 2",
            "",
            "outputs_v2/may_run",
            "04_Supplementary_Data_02_Codebook_v1/may_run",
        ),
        Item(
            5,
            "Supplementary Data 3",
            "Codebook version 2.0 and its prompt",
            "docs/revision/codebook_v2_draft.md",
            "05_Supplementary_Data_03_Codebook_v2_0/codebook_v2_0.md",
            note="Status lines named the authors; the copy gives their roles.",
        ),
        Item(
            5,
            "Supplementary Data 3",
            "",
            "config/prompts/codebook_v2_prompt.md",
            "05_Supplementary_Data_03_Codebook_v2_0/codebook_v2_0_prompt.md",
        ),
        Item(
            6,
            "Supplementary Data 4",
            "Codebook version 2.1, the log of its 45 changes",
            "config/prompts/codebook_v2_1_prompt.md",
            "06_Supplementary_Data_04_Codebook_v2_1/codebook_v2_1_prompt.md",
        ),
        Item(
            6,
            "Supplementary Data 4",
            "",
            "docs/revision/codebook_v2_1_changes.md",
            "06_Supplementary_Data_04_Codebook_v2_1/codebook_v2_1_changes.md",
        ),
        Item(
            6,
            "Supplementary Data 4",
            "",
            "outputs_v2/l7_gold/record_v4/data/codebook_changes.csv",
            "06_Supplementary_Data_04_Codebook_v2_1/codebook_changes.csv",
        ),
        Item(
            7,
            "Supplementary Data 5",
            "Crosswalk of the version 2 codes to the 13 version 1 labels",
            "config/crosswalk_v2_to_v1.yaml",
            "07_Supplementary_Data_05_Crosswalk_v2_to_v1.yaml",
        ),
        Item(
            8,
            "Supplementary Data 6",
            "The system prompts of the labeling, institution and check runs (Supplementary "
            "Table 29)",
            "config/prompts",
            "08_Supplementary_Data_06_Prompts",
        ),
        *[
            Item(
                9,
                "Supplementary Data 7",
                "Protocol files" if i == 0 else "",
                f"config/{name}",
                f"09_Supplementary_Data_07_Protocols/{name}",
                note="Decision notes named the authors; the copies give their roles. The YAML "
                "copies whose names were replaced no longer match the checksums in the "
                "lock files, which refer to the sources in config/."
                if i == 0
                else "",
            )
            for i, name in enumerate(
                [
                    "protocol.yaml",
                    "protocol_v2.yaml",
                    "protocol_v2.lock.json",
                    "protocol_v2_1.yaml",
                    "protocol_v2_1.lock.json",
                    "institutions_v2_1.yaml",
                    "institutions_l3b_v2_1.yaml",
                    "checks_v2_1.yaml",
                    "analysis_v2_1.yaml",
                ]
            )
        ],
        Item(
            9,
            "Supplementary Data 7",
            "Validation gates and the human-audit settings (cited in the main-text Methods)",
            "config/evaluation_v2.yaml",
            "09_Supplementary_Data_07_Protocols/evaluation_v2.yaml",
        ),
        Item(
            10,
            "Supplementary Data 8",
            "Sensitivity tables: s01-s12 with their summary rows and material-change flags",
            "outputs_v2/analysis_v2_1/institutions_validated/a11_sensitivity",
            "10_Supplementary_Data_08_Sensitivity/a11_sensitivity",
        ),
        Item(
            10,
            "Supplementary Data 8",
            "",
            "outputs_v2/analysis_v2_1/s12_corresponding_author_openalex",
            "10_Supplementary_Data_08_Sensitivity/s12_corresponding_author_openalex",
        ),
        Item(
            10,
            "Supplementary Data 8",
            "",
            "outputs_v2/analysis_v2_1/s12_corresponding_author",
            "10_Supplementary_Data_08_Sensitivity/s12_corresponding_author_email_proxy",
        ),
        *[
            Item(
                10,
                "Supplementary Data 8",
                "Network variants s02, s03, s06 and s07: the rows (column variant) of the "
                "network outputs that hold them"
                if i == 0
                else "",
                f"outputs_v2/analysis_v2_1/institutions_validated/{src}",
                f"10_Supplementary_Data_08_Sensitivity/network_variants/{src.split('/')[0]}",
                glob=glob,
            )
            for i, (src, glob) in enumerate(
                [
                    ("a2_structure", "windows.csv"),
                    ("a3_network", "network_by_window.csv"),
                    ("a4_null", "null_by_window.csv"),
                    ("a7_participation", "*.csv"),
                    ("a10_funding", "network_by_stratum*.csv"),
                    ("a13_within_between", "institution_domain_network.csv"),
                ]
            )
        ],
        Item(
            11,
            "Supplementary Data 9",
            "Deviations from the revision plan: all 29 rows of Supplementary Table 28",
            "outputs_v2/plan_deviations_v7/plan_deviations.csv",
            "11_Supplementary_Data_09_Plan_Deviations.csv",
            note="Written from Supplementary Table 28 by "
            "scripts/revision/write_plan_deviations.py; the record v4 copy "
            "(record_v4/data/plan_deviations.csv) holds the first 11 rows.",
        ),
        *[
            Item(
                12,
                "Supplementary Data 10",
                "Label tables, data dictionary and checksums" if i == 0 else "",
                src,
                f"12_Supplementary_Data_10_Label_Tables/{name}",
                note=note,
            )
            for i, (src, name, note) in enumerate(
                [
                    ("outputs_v2/l10_release/manifest.json", "manifest.json", ""),
                    ("outputs_v2/l10_release/data_dictionary.md", "data_dictionary.md", ""),
                    ("outputs_v2/l1_cohort/reconciliation.csv", "cohort_reconciliation.csv", ""),
                    (
                        "outputs_v2/l1_cohort/reconciliation_pmids.csv",
                        "cohort_reconciliation_by_pmid.csv",
                        "The by-PMID file behind Supplementary Table 1; not named in the SI.",
                    ),
                    ("data/labels_v2/cohort.parquet", "cohort.parquet", ""),
                    ("data/labels_v2/units.parquet", "units.parquet", ""),
                    ("data/labels_v2/unit_occurrences.parquet", "unit_occurrences.parquet", ""),
                    ("data/labels_v2/string_units.parquet", "string_units.parquet", ""),
                    ("data/labels_v2/string_removals.parquet", "string_removals.parquet", ""),
                    (
                        "data/labels_v2/runs_v2_1/full/final_labels.parquet",
                        "final_labels.parquet",
                        "",
                    ),
                    ("data/labels_v2/audit_v2_1/overrides.parquet", "overrides.parquet", ""),
                    (
                        "data/labels_v2/ror/unit_institution_all.parquet",
                        "unit_institution_all.parquet",
                        "",
                    ),
                    (
                        "data/labels_v2/ror/local_registry_v2_1.parquet",
                        "local_registry_v2_1.parquet",
                        "",
                    ),
                    (
                        "data/labels_v2/countries_v2_1/unit_country_final.parquet",
                        "unit_country_final.parquet",
                        "",
                    ),
                    (
                        "data/labels_v2/funders_v2_1/publication_funding.parquet",
                        "publication_funding.parquet",
                        "",
                    ),
                    (
                        "data/labels_v2/funders_v2_1/grant_entries.parquet",
                        "grant_entries.parquet",
                        "",
                    ),
                ]
            )
        ],
        *[
            Item(
                13,
                "Supplementary Data 11",
                "Human labels" if i == 0 else "",
                src,
                f"13_Supplementary_Data_11_Human_Labels/{name}",
                names=True,
                note=note,
            )
            for i, (src, name, note) in enumerate(
                [
                    ("outputs_v2/l7_gold/record_v4/data/gold_set.csv", "gold_set.csv", ""),
                    ("outputs_v2/l7_gold/record_v4/data/rater_A.csv", "gold_rater_A.csv", ""),
                    ("outputs_v2/l7_gold/record_v4/data/rater_B.csv", "gold_rater_B.csv", ""),
                    ("outputs_v2/l7_gold/record_v4/data/settlement.csv", "gold_settlement.csv", ""),
                    (
                        "data/labels_v2/gold",
                        "gold",
                        "The labeling pages' exports carry the "
                        "settling account's claude.ai identifier; de-identified.",
                    ),
                    ("data/labels_v2/fresh", "practice_round_1", ""),
                    ("data/labels_v2/fresh2", "practice_round_2", ""),
                    ("data/labels_v2/final", "final_validation", ""),
                    ("data/labels_v2/audit_v2_1", "audit_200", ""),
                    ("data/labels_v2/checks_v2_1/human", "institution_check_50", ""),
                    (
                        "Reports/validation/AI_Diabetes_LLM_Classification_Validation_n100_"
                        "labeled.xlsx",
                        "submission_n100_expert_labels.xlsx",
                        "",
                    ),
                ]
            )
        ],
        *[
            Item(
                14,
                "Supplementary Data 12",
                "Registry archive and model runs" if i == 0 else "",
                src,
                f"14_Supplementary_Data_12_Registry_and_Model_Runs/{name}",
                mode=mode,
                note=note,
            )
            for i, (src, name, mode, note) in enumerate(
                [
                    (
                        "data/labels_v2/ror/matches_all.parquet",
                        "ror_matches_all.parquet",
                        "copy",
                        "",
                    ),
                    (
                        "data/labels_v2/ror/local_registry_v2_1.parquet",
                        "local_registry_v2_1.parquet",
                        "copy",
                        "",
                    ),
                    ("outputs_v2/l3_openalex/fetch", "openalex_fetch", "copy", ""),
                    ("outputs_v2/l3_openalex/parse", "openalex_parse", "copy", ""),
                    ("data/labels_v2/checks_v2_1/verdicts", "checks_verdicts", "copy", ""),
                    ("data/labels_v2/checks_v2_1/reader", "checks_reader", "copy", ""),
                    (
                        "data/labels_v2/ror/dump",
                        "ror_dump",
                        "manifest",
                        "ROR v2.16 data dump; already deposited (doi:10.5281/zenodo.24378467).",
                    ),
                    (
                        "data/labels_v2/ror/archive_all.jsonl",
                        "ror_archive_all.jsonl",
                        "manifest",
                        "Every ROR request and response (1.0 GB).",
                    ),
                    ("data/labels_v2/ror/local_v2_1", "local_v2_1", "manifest", ""),
                    (
                        "data/labels_v2/openalex/archive.jsonl",
                        "openalex_archive.jsonl",
                        "manifest",
                        "The raw OpenAlex responses (the s12 input); not named in "
                        "the SI, which points to outputs_v2/l3_openalex/fetch.",
                    ),
                    ("data/labels_v2/runs", "model_runs_v2_0", "manifest", ""),
                    ("data/labels_v2/runs_v2_1", "model_runs_v2_1", "manifest", ""),
                ]
            )
        ],
        # 15-16. the other items the main text promises (Data availability)
        Item(
            15,
            "Supplementary Data 14",
            "Every result file of the final run (label validated): the outputs the Data "
            "availability statement lists, with the run's MANIFEST.json",
            "outputs_v2/analysis_v2_1/institutions_validated",
            "15_Supplementary_Data_14_Final_Run_Outputs",
        ),
        Item(
            16,
            "Source data, main figures and tables (unnumbered)",
            "Values drawn in Figs. 1-4, with the figure manifest",
            f"{ms}/figures/source_data",
            "16_Source_Data_Main_Figures_and_Tables/figures",
            glob="fig*.csv",
        ),
        Item(
            16,
            "Source data, main figures and tables (unnumbered)",
            "",
            f"{ms}/figures",
            "16_Source_Data_Main_Figures_and_Tables/figures",
            glob="manifest.json",
        ),
        Item(
            16,
            "Source data, main figures and tables (unnumbered)",
            "The values of Tables 1-5, as set in the main file, and the long form of Table 3 "
            "(si_table30_cohesion_null_full.csv, set as Supplementary Table 30)",
            f"{ms}/tables_main",
            "16_Source_Data_Main_Figures_and_Tables/tables",
        ),
    ]


# --- hashing and scanning ----------------------------------------------------------------------


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@functools.lru_cache(maxsize=65536)
def _rater(word: str) -> str:
    return RATER_NAME_SHA256.get(hashlib.sha256(word.lower().encode()).hexdigest(), "")


def _name_hits(text: str) -> list[str]:
    """Each occurrence of a rater's given name, as written: any case, whole or as a part of a
    run of letters (split at non-letters and at case changes)."""
    hits = []
    for m in LETTERS.finditer(BLOB.sub(" ", text)):
        run = m.group(0)
        if _rater(run):
            hits.append(run)
            continue
        hits += [p for p in PART.findall(run) if p != run and len(p) >= 3 and _rater(p)]
    return hits


def rater_names(text: str) -> dict[str, int]:
    """How often each rater's given name occurs in the text (by its SHA-256)."""
    out: dict[str, int] = {}
    for word in _name_hits(text):
        label = _rater(word)
        out[label] = out.get(label, 0) + 1
    return out


# a title before a name ("Prof. <surname>", "Professor"). Not "Dr": the PubMed affiliation
# strings of the label tables name other people so ("Ann Arbor (Dr <surname>)"), and the first
# try replaced them
TITLE = r"(?:[Pp]rof(?:essor)?|PROF(?:ESSOR)?)\.?\s*"


def _name_rule(name: str, role: str) -> re.Pattern:
    """The rule that finds one name of the scrub list. A name of two or more words is found
    wherever it is written, in any case, with a title before it and its role in brackets after
    it ("(the senior author, 26 Nov)") replaced with it. A one-word name (a surname, a middle
    name) is also part of place and institution names ("Maharana <name> Engineering College",
    "<name> Road", a syllable of a Chinese place name), so it is found only after a title or
    before its role in brackets."""
    words = name.split()
    body = r"\s+".join(re.escape(w) for w in words)
    core = re.escape(re.sub(r"^(?:the|an?)\s+", "", role))
    after = rf"\s*\((?:the\s+)?{core}[^)]*\)"
    if len(words) > 1:
        return re.compile(rf"(?<![A-Za-z])(?:{TITLE})?(?i:{body})(?![a-z])(?:{after})?")
    return re.compile(
        rf"(?<![A-Za-z])(?:{TITLE}(?i:{body})(?![a-z])(?:{after})?|(?i:{body})(?![a-z]){after})"
    )


@functools.lru_cache(maxsize=4)
def _scrub(path: str) -> tuple[tuple[re.Pattern, str], ...]:
    entries = de.require_scrub_names(Path(path))
    ordered = sorted(entries, key=lambda e: (-len(e.name), e.name))
    return tuple((_name_rule(e.name, e.role), e.role) for e in ordered)


def scrub_list() -> tuple[tuple[re.Pattern, str], ...]:
    """The scrub list's names (config/local/scrub_names.txt, read by deidentify), each as a
    rule (_name_rule) with the role that replaces it, longest first; stops when the list is
    missing or empty."""
    return _scrub(str(de.scrub_path()))


def _outside_blobs(text: str, fn) -> tuple[str, int]:
    """fn (text -> (text, count)) applied to the text outside encoded data."""
    out, pos, n = [], 0, 0
    for b in [*BLOB.finditer(text), None]:
        seg, k = fn(text[pos : b.start() if b else len(text)])
        n += k
        out.append(seg)
        if b:
            out.append(b.group(0))
            pos = b.end()
    return "".join(out), n


def _replace_listed(text: str) -> tuple[str, int]:
    """The scrub list's names replaced by their roles (see _name_rule), outside encoded data."""
    rules = scrub_list()

    def one(seg: str) -> tuple[str, int]:
        n = 0
        for pat, role in rules:
            seg, k = pat.subn(lambda _m, r=role: r, seg)
            n += k
        return seg, n

    return _outside_blobs(text, one)


def listed_names(text: str) -> int:
    """How often a name of the scrub list occurs in the text (see _name_rule), outside encoded
    data."""
    plain = BLOB.sub(" ", text)
    return sum(len(pat.findall(plain)) for pat, _role in scrub_list())


def _replace_names(text: str) -> tuple[str, int]:
    """Each rater's given name, with the capitalized names that follow it ("<Given> <Middle>
    <Surname>"), replaced by the rater's letter; inside a token only the name is
    ("with_[rater A]")."""
    n = 0
    pats = []
    for word in sorted(set(_name_hits(text)), key=len, reverse=True):
        start = r"(?:(?<![A-Za-z])|(?<=[a-z])(?=[A-Z]))" if word[0].isupper() else r"(?<![A-Za-z])"
        end = r"(?![a-z])" if word[-1].islower() else r"(?![A-Za-z])"
        pat = rf"{start}{re.escape(word)}{end}(?:\s+[A-Z][a-z]+(?![A-Za-z])){{0,2}}"
        pats.append((re.compile(pat), _rater(word)))
    if not pats:
        return text, 0
    out, pos = [], 0
    for b in [*BLOB.finditer(text), None]:  # replaced only outside encoded data
        seg = text[pos : b.start() if b else len(text)]
        for pat, label in pats:
            seg, k = pat.subn(label, seg)
            n += k
        out.append(seg)
        if b:
            out.append(b.group(0))
            pos = b.end()
    return "".join(out), n


def _replace_paths(text: str, root: Path | None = None) -> tuple[str, int]:
    """Absolute paths in a home folder: inside the project, the project-relative path; any
    other, "/Users/[user]" for the home folder."""
    n = 0
    for base in {str(ROOT), str(root) if root else str(ROOT)}:
        text, k = re.subn(re.escape(base.rstrip("/")) + r"/?", "", text)
        n += k
    text, k = HOME_PATH.subn("/Users/[user]", text)
    return text, n + k


def redact(text: str, names: bool = True, root: Path | None = None) -> tuple[str, dict[str, int]]:
    """E-mail addresses, claude.ai account identifiers, home-folder paths, the raters' names and
    the scrub list's names replaced (names always; the argument is kept for the human-label
    items that first asked for it)."""
    counts = {}
    text, counts["e-mail addresses"] = _sub_emails(text)
    text, counts["account identifiers"] = ACCOUNT.subn("[account id]", text)
    # paths first: a home folder's name is the user's, so it must not be read as a rater's
    text, counts["absolute paths"] = _replace_paths(text, root)
    # the scrub list first, so that a full name goes whole ("<Given> <Middle> <Surname>" by
    # its role), then the raters' given names wherever they are left
    text, counts["author names"] = _replace_listed(text)
    text, counts["rater names"] = _replace_names(text)
    return text, {k: v for k, v in counts.items() if v}


def email_count(text: str) -> int:
    """How many e-mail addresses (EMAIL) the text holds, read only around each "@" or bracketed
    "at" (deidentify.email_spans): EMAIL run over the 26 MB of the explorer's decoded data took
    214 s, trying every run of letters."""
    return len(de.email_spans(text))


def _sub_emails(text: str) -> tuple[str, int]:
    """EMAIL replaced line by line, only on the lines that may hold an address (an "@" or a
    bracketed "at"; an address never spans a line), so that a large file without addresses is
    not searched letter by letter (deidentify.mask_lines)."""
    return de.mask_lines(text, token="[e-mail address]")


def scan(text: str) -> dict[str, int]:
    found = {
        k: v
        for k, v in (
            ("e-mail addresses", email_count(text)),
            ("account identifiers", len(ACCOUNT.findall(text))),
            ("rater names", sum(rater_names(text).values())),
            ("author names", listed_names(text)),
            ("absolute paths", len(HOME_PATH.findall(text))),
        )
        if v
    }
    return found


def _docx_parts(path: Path) -> tuple[str, str]:
    """The text of a Word file's body parts and of its document properties."""
    body, props = [], []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith(".xml") and n.startswith("word/"):
                body.append(z.read(n).decode("utf-8", "ignore"))
            elif n.startswith("docProps/"):
                props.append(z.read(n).decode("utf-8", "ignore"))
    return " ".join(body), " ".join(props)


def _docx_without_people(src: Path, dst: Path) -> None:
    """A copy of a Word file with the author and last-modified-by properties emptied."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename == "docProps/core.xml":
                xml = data.decode("utf-8")
                for tag in ("dc:creator", "cp:lastModifiedBy"):
                    xml = re.sub(rf"<{tag}>[^<]*</{tag}>", f"<{tag}></{tag}>", xml)
                data = xml.encode("utf-8")
            zout.writestr(info, data)


def html_text(text: str) -> str:
    """An HTML page's text with its encoded data blocks decoded (base64, then gzip if it is
    gzipped), so that a scan reads the data the page holds as well as its markup."""
    out = [text]
    for m in DATA_BLOCK.finditer(text):
        try:
            raw = base64.b64decode(re.sub(r"\s+", "", m.group(1)), validate=True)
        except (binascii.Error, ValueError):
            continue
        if raw[:2] == b"\x1f\x8b":
            try:
                raw = gzip.decompress(raw)
            except (OSError, EOFError):
                continue
        out.append(raw.decode("utf-8", "ignore"))
    return "\n".join(out)


def _as_text(data: bytes) -> str | None:
    """The bytes as text, or None for a binary file (a NUL byte, or not UTF-8)."""
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _zip_text(path: Path) -> str:
    out = []
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if Path(n).suffix.lower() in TEXT_TYPES | SCAN_TYPES:
                out.append(z.read(n).decode("utf-8", "ignore"))
    return "\n".join(out)


def copy_file(src: Path, dst: Path, names: bool = True, root: Path | None = None) -> str:
    """Copy one file; return "" (byte for byte) or what the de-identified copy replaced."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    ext = src.suffix.lower()
    if ext in TEXT_TYPES:
        text = src.read_text(encoding="utf-8", errors="surrogateescape")
        new, counts = redact(text, names, root)
        if counts:
            dst.write_text(new, encoding="utf-8", errors="surrogateescape")
            return _describe(counts)
    elif ext == ".parquet":
        import pandas as pd

        df = pd.read_parquet(src)
        counts: dict[str, int] = {}
        for col in df.columns:
            vals = df[col]
            mask = vals.map(lambda x: isinstance(x, str))
            if not mask.any():
                continue
            # a column with nothing to replace is left as it is, read in one pass (the
            # explorer's unit tables have hundreds of thousands of strings)
            if not scan("\n".join(vals[mask].tolist())):
                continue
            done = vals[mask].map(lambda x: redact(x, names))
            hits = done.map(lambda t: t[1])
            if hits.map(bool).any():
                df[col] = df[col].astype(object)
                df.loc[mask, col] = done.map(lambda t: t[0])
                for h in hits:
                    for k, n in h.items():
                        counts[k] = counts.get(k, 0) + n
        flat = " ".join(df.astype(str).to_numpy().ravel().tolist())
        left = scan(flat)
        if left:
            raise SystemExit(f"{src}: still holds {_describe(left)} in non-text columns.")
        if counts:
            df.to_parquet(dst, index=False)
            return _describe(counts)
    elif ext == ".xlsx":
        from openpyxl import load_workbook

        wb = load_workbook(src)
        counts = {}
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for cell in row:
                    if isinstance(cell.value, str):
                        new, c = redact(cell.value, names)
                        if c:
                            cell.value = new
                            for k, n in c.items():
                                counts[k] = counts.get(k, 0) + n
        if counts:
            wb.properties.creator = None
            wb.properties.lastModifiedBy = None
            buf = io.BytesIO()
            wb.save(buf)
            dst.write_bytes(_fixed_xlsx(buf.getvalue(), src))
            return _describe(counts)
    elif ext == ".docx":
        body, props = _docx_parts(src)
        found = scan(body)
        if found:
            raise SystemExit(
                f"{src}: holds {_describe(found)}; it cannot be de-identified here, so it is "
                "not copied. Make a de-identified copy first."
            )
        n_props = sum(rater_names(props).values()) + listed_names(props)
        if n_props:
            _docx_without_people(src, dst)
            return (
                "de-identified copy: author and last-modified-by properties "
                f"({n_props} name mentions) cleared"
            )
    else:
        if ext in (".html", ".htm"):
            found = scan(html_text(src.read_text(encoding="utf-8", errors="ignore")))
        elif ext in SCAN_TYPES:
            found = scan(src.read_text(encoding="utf-8", errors="ignore"))
        elif ext == ".zip":
            found = scan(_zip_text(src))
        elif ext in BINARY_TYPES:
            found = {}
        else:
            # a type not listed (a file with no extension, such as SHA256SUMS): scanned if it
            # reads as text, else the run stops, so nothing is copied unseen
            text = _as_text(src.read_bytes())
            if text is None:
                raise SystemExit(
                    f"{src}: a binary file of a type this script does not know ({ext or 'none'}); "
                    "add the type to BINARY_TYPES once it is checked."
                )
            found = scan(text)
        if found:
            raise SystemExit(
                f"{src}: holds {_describe(found)}; it cannot be de-identified here, so it is "
                "not copied. Make a de-identified copy first."
            )
    shutil.copy2(src, dst)
    return ""


MODIFIED = re.compile(r"<dcterms:modified\b[^>]*>[^<]*</dcterms:modified>")


def _fixed_xlsx(data: bytes, src: Path) -> bytes:
    """A workbook openpyxl saved, made the same on every run: the source's modified time in
    docProps/core.xml (openpyxl writes the time of saving) and a fixed time on each member."""
    with zipfile.ZipFile(src) as z:
        core = (
            z.read("docProps/core.xml").decode("utf-8")
            if "docProps/core.xml" in z.namelist()
            else ""
        )
    old = MODIFIED.search(core)
    out = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(data)) as zin,
        zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout,
    ):
        for info in zin.infolist():
            body = zin.read(info.filename)
            if info.filename == "docProps/core.xml":
                xml = body.decode("utf-8")
                xml = MODIFIED.sub(old.group(0), xml) if old else MODIFIED.sub("", xml)
                body = xml.encode("utf-8")
            fixed = zipfile.ZipInfo(info.filename, (2026, 1, 1, 0, 0, 0))
            fixed.compress_type = zipfile.ZIP_DEFLATED
            zout.writestr(fixed, body)
    return out.getvalue()


def _describe(counts: dict[str, int]) -> str:
    return "de-identified copy: " + ", ".join(f"{n:,} {k} replaced" for k, n in counts.items())


def sources(root: Path, item: Item, v: int) -> tuple[Path, list[Path]]:
    src = root / item.src.format(v=v)
    if not src.exists():
        raise SystemExit(f"missing source for {item.label}: {src}")
    if src.is_file():
        return src.parent, [src]
    files = sorted(
        p
        for p in (src.rglob("*") if item.glob == "*" else src.glob(item.glob))
        if p.is_file() and not skipped(p)
    )
    return src, files


def skipped(p: Path) -> bool:
    """Finder's .DS_Store, and the empty ",by-others" markers of the claude.ai page export."""
    return p.name in SKIP or (p.name.endswith(SKIP_SUFFIX) and p.stat().st_size == 0)


def dest_name(item: Item, rel: Path) -> Path:
    """A copied file's path in the folder: its name given the supplement label if the item
    says so (sfig4.pdf -> Supplementary_Fig_4.pdf)."""
    if not item.rename:
        return rel
    return rel.with_name(re.sub(item.rename[0], item.rename[1], rel.name))


def zip_dir(src: Path, files: list[Path], dst: Path) -> None:
    """A deterministic zip (fixed member order and time), after a scan for personal data."""
    for f in files:
        found = (
            scan(f.read_text(encoding="utf-8", errors="ignore"))
            if f.suffix in (SCAN_TYPES | TEXT_TYPES)
            else {}
        )
        if found:
            raise SystemExit(f"{f}: holds {_describe(found)}; not zipped.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            info = zipfile.ZipInfo(f.relative_to(src).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            with f.open("rb") as fh:
                z.writestr(info, fh.read(), compresslevel=6)


# --- archive and assembly ----------------------------------------------------------------------


def archive_plan(dest: Path, v: int, rebuild: bool, stamp: str) -> list[tuple[Path, Path]]:
    """The folders of earlier versions and where in Archive/ each goes. Checked before anything
    is copied; moved only after the new folder is complete. This version's own folder is not
    archived: with rebuild it is replaced in place (replaced_folder), without it the run stops."""
    plan: list[tuple[Path, Path]] = []
    if not dest.exists():
        return plan
    for d in sorted(dest.iterdir()):
        m = FOLDER_RE.match(d.name)
        if not m or not d.is_dir():
            continue
        other = int(m.group(1))
        if other > v:
            raise SystemExit(f"{d} is a later version than v{v}; nothing was changed.")
        if other == v:
            if not rebuild:
                raise SystemExit(f"{d} exists; pass --rebuild to replace it with a new build.")
            continue
        target = dest / "Archive" / d.name
        if target.exists():
            target = target.with_name(f"{target.name}_{stamp}")
        plan.append((d, target))
    return plan


def move_to_archive(plan: list[tuple[Path, Path]]) -> None:
    for d, target in plan:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(d), str(target))


# the code that decides what the folder holds: the commit line names it if it is not committed
OWN_CODE = ("scripts/revision/assemble_supplements.py", "src/ai_diabetology/deidentify.py")


def git_commit(root: Path) -> str:
    """HEAD, and whether the assembler's own code (OWN_CODE) differs from it. Other files of
    the working tree do not change what is copied (the sources are named in the index)."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        dirty = subprocess.run(
            ["git", "-C", str(root), "status", "--porcelain", "--untracked-files=no", "--"]
            + list(OWN_CODE),
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split("\n")
        changed = sorted({line[3:].strip() for line in dirty if line.strip()})
        return out.stdout.strip() + (
            f" (with uncommitted changes to {', '.join(changed)})" if changed else ""
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def assemble(
    version: int,
    root: Path = ROOT,
    dest: Path = DEST,
    items: list[Item] | None = None,
    rebuild: bool = False,
    now: dt.datetime | None = None,
) -> Path:
    now = now or dt.datetime.now(dt.UTC)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    items = default_items(version) if items is None else items
    scrub_list()  # the scrub list must exist before anything is copied
    # every source must exist before anything moves
    planned = [(it, *sources(root, it, version)) for it in items]
    moved = archive_plan(dest, version, rebuild, stamp)
    final = dest / FOLDER.format(v=version)
    work = dest / f".building_{final.name}"
    if work.exists():
        shutil.rmtree(work)  # a partial build of this script, never a finished folder
    work.mkdir(parents=True)
    manifest_rows: list[str] = ["path,bytes,sha256"]
    try:
        for it, base, files in planned:
            out = work / it.dest.format(v=version)
            if it.mode == "manifest":
                for f in files:
                    manifest_rows.append(
                        f"{f.relative_to(root).as_posix()},{f.stat().st_size},{sha256(f)}"
                    )
                it.files.append(
                    {
                        "file": None,
                        "count": len(files),
                        "bytes": sum(f.stat().st_size for f in files),
                    }
                )
                continue
            if it.mode == "zip":
                zip_dir(base, files, out)
                it.files.append({"file": out, "how": f"zip of {len(files)} files"})
                continue
            single = (root / it.src.format(v=version)).is_file()
            for f in files:
                dst = out if single else out / dest_name(it, f.relative_to(base))
                how = copy_file(f, dst, it.names, root)
                it.files.append({"file": dst, "src": f, "how": how})
        if len(manifest_rows) > 1:
            mdir = work / "14_Supplementary_Data_12_Registry_and_Model_Runs"
            mdir.mkdir(parents=True, exist_ok=True)
            (mdir / "MANIFEST_not_copied.csv").write_text("\n".join(manifest_rows) + "\n")
        write_index(work, final.name, version, root, planned, moved, now)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)
        raise
    move_to_archive(moved)
    if final.exists():  # an earlier build of this version (--rebuild): replaced in place
        old = dest / f".replaced_{final.name}_{stamp}"
        final.rename(old)
        work.rename(final)
        shutil.rmtree(old)
    else:
        work.rename(final)
    return final


def write_index(work, name, version, root, planned, moved, now) -> None:
    files = sorted(
        p for p in work.rglob("*") if p.is_file() and p.name not in ("README.md", "SHA256SUMS.txt")
    )
    sums = {p: sha256(p) for p in files}
    (work / "SHA256SUMS.txt").write_text(
        "".join(f"{sums[p]}  {p.relative_to(work).as_posix()}\n" for p in files)
    )
    hows = {}
    srcs = {}
    for it, _base, _files in planned:
        for f in it.files:
            if f.get("file") is not None:
                hows[f["file"]] = f.get("how", "")
                if f.get("src") is not None:
                    srcs[f["file"]] = f["src"].relative_to(root).as_posix()
    lines = [
        f"# {name}",
        "",
        f"Supplementary materials of manuscript version {version}, assembled "
        f"{now.strftime('%Y-%m-%d %H:%M UTC')} by `scripts/revision/assemble_supplements.py "
        f"--version {version}` at commit {git_commit(root)}.",
        "",
        "These are copies for easy reference. The sources stay where they are, and this "
        "folder is not tracked by git. Folders of earlier versions are kept, unchanged, in "
        "`Supplementary_Materials/Archive/`.",
        "File names start with the order below and the supplement label.",
        "",
        "A *de-identified copy* has its e-mail addresses, claude.ai account identifiers, "
        'home-folder paths or names replaced (a rater\'s name by "[rater A]" or "[rater '
        'B]", an author\'s by the author\'s role, such as "the senior author"; a Word '
        "file's author properties cleared), so its checksum differs from the source's; every "
        "other file is "
        "a byte-for-byte copy. Items marked *listed, not copied* are too large to copy here; "
        "`14_Supplementary_Data_12_Registry_and_Model_Runs/MANIFEST_not_copied.csv` lists their "
        "files with sizes and checksums.",
        "",
    ]
    if moved:
        lines += ["Archived by this run:", ""]
        lines += [f"- `{a.name}` moved to `Archive/{b.name}`" for a, b in moved]
        lines += [""]
    lines += [
        "## Items",
        "",
        "| Order | Label | Title | File | Source | Copied | Note |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for it, _base, _files in planned:
        if it.mode == "manifest":
            f = it.files[0]
            copied = f"listed, not copied ({f['count']:,} files, {f['bytes']:,} bytes)"
        elif it.mode == "zip":
            copied = it.files[0]["how"]
        else:
            n_deid = sum(1 for f in it.files if f["how"])
            copied = f"{len(it.files)} file(s)" + (
                f", {n_deid} as de-identified copies" if n_deid else ", as is"
            )
        dest_rel = it.dest.format(v=version)
        lines.append(
            f"| {it.order:02d} | {it.label} | {it.title} | `{dest_rel}` | "
            f"`{it.src.format(v=version)}`{'' if it.glob == '*' else f' ({it.glob})'} | "
            f"{copied} | {it.note} |"
        )
    lines += [
        "",
        "## Files",
        "",
        "| File | Source | Bytes | SHA-256 | Copy |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for p in files:
        how = hows.get(p, "")
        lines.append(
            f"| `{p.relative_to(work).as_posix()}` | `{srcs.get(p, '')}` | {p.stat().st_size:,} "
            f"| `{sums[p]}` | {how or 'as is'} |"
        )
    (work / "README.md").write_text("\n".join(lines) + "\n")

# --- the supplement map of the public repository -----------------------------------------------

# where the public repository holds an item whose source the folder copies differently
REPO_PATHS = {
    "manuscript_v{v}/AI_Diabetes_Supplementary_Information_v{v}.docx":
        "supplements/01_Supplementary_Information.docx",
    "outputs_v2/l7_gold/record_v4.zip": "outputs_v2/l7_gold/record_v4",
}
# titles that differ in the repository, where an item is not one zip or not one folder
REPO_TITLES = {
    "manuscript_v{v}/network_explorer/graphml":
        "The network files: 30 GraphML files (24 institution views, 6 unit views); their "
        "MANIFEST.json is in the repository, the files in the data record",
    "outputs_v2/l7_gold/record_v4.zip":
        "The record's full package: section pages, data/ (14 CSV files), record.json and "
        "MANIFEST.txt",
}
# The Supplementary Information in the repository: the pinned copy the release export takes
# (release/pinned_si/, staged 28 Nov 2026), never the live Word file, which the first author
# edits. repo_index uses this SHA-256 when it is run without the export's file records.
PINNED_SI_REPO = "supplements/01_Supplementary_Information.docx"
PINNED_SI_SHA256 = "dd1bec6634333a6b052a452b90a7dd75f50d32ca7f6072e03399ac8550eb5c3c"
# items of the repository map that the folder does not copy: (order, label, title, path, the
# path of the row they follow, or None for the end of their order). Fault (29 Nov 2026): the map
# left out files the SI's list of Supplementary Data names (SD9's manifest, SD12's
# compare_final/, SD14's audited/ and runs.log)
EXTRA_REPO_ROWS = [
    (
        2,
        "Labeling pages (sources)",
        "The sources of the labeling and checking pages (gold standard, settlement, hand check, "
        "preprint check, practice and final rounds, audit), as used; the first author's given name "
        'replaced by "rater A"; they ran inside claude.ai and hold no units or answers',
        "scripts/revision/pages",
        None,
    ),
    (11, "Supplementary Data 9", "", "outputs_v2/plan_deviations_v7/manifest.json", None),
    (14, "Supplementary Data 12", "", "outputs_v2/l3_openalex/compare_final",
     "outputs_v2/l3_openalex/parse"),
    (15, "Supplementary Data 14", "", "outputs_v2/analysis_v2_1/audited", None),
    (15, "Supplementary Data 14", "", "outputs_v2/analysis_v2_1/runs.log", None),
]


def _digest(rows: list[tuple[str, str]]) -> str:
    """SHA-256 of the SHA256SUMS lines ("<sha256>  <path>\n", sorted by path) of a folder's
    files."""
    text = "".join(f"{sha}  {path}\n" for path, sha in sorted(rows, key=lambda r: r[0]))
    return hashlib.sha256(text.encode()).hexdigest()


def _grep(src: str, glob: str) -> str:
    """The command that gives a folder row's SHA-256 from SHA256SUMS: every line under the
    folder, or (a row limited to a pattern) only the lines of the folder's own files that match
    it."""
    if glob == "*":
        return f"grep -F '  {src}/' SHA256SUMS | shasum -a 256"
    pat = "".join(
        "[^/]*" if c == "*" else "[^/]" if c == "?" else ("\\" + c if c in ".+()[]{}^$|\\" else c)
        for c in glob
    )
    folder = "".join("\\" + c if c in ".+()[]{}^$|\\*?" else c for c in src.rstrip("/"))
    return f"grep -E '  {folder}/{pat}$' SHA256SUMS | shasum -a 256"


def repo_index(
    out: Path, version: int, files: dict[str, dict], zenodo: dict[str, str] | None = None,
    part_sha: dict[str, str] | None = None,
) -> str:
    """supplements/README.md of the public repository: every supplementary item in the order
    of default_items (Supplementary Information, labeling HTML, network explorer, Supplementary
    Data 2-14, source data), with its repository path and SHA-256. files maps each repository
    path to its record (sha256) in RELEASE_MANIFEST.json; zenodo maps each project file held by
    the Zenodo data record to its part, and part_sha each part to its SHA-256 (the parts are
    built before the export; a row held only by the data record gives its part's SHA-256, fault
    of 29 Nov 2026: five such rows pointed to the data record's SHA256SUMS instead). A folder's
    SHA-256 is that of its lines in SHA256SUMS (see _digest). As in the folder copy, a glob other
    than "*" takes a folder's own files only."""
    zenodo = zenodo or {}
    part_sha = part_sha or {}

    def taken(path: str, src: str, glob: str) -> bool:
        if not path.startswith(src.rstrip("/") + "/"):
            return False
        rest = path[len(src.rstrip("/")) + 1 :]
        return glob == "*" or ("/" not in rest and fnmatch_name(rest, glob))

    def locate(src: str, glob: str) -> tuple[str, str, str]:
        key = src.replace(f"_v{version}", "_v{v}").replace(f"manuscript_v{version}/",
                                                            "manuscript_v{v}/")
        src = REPO_PATHS.get(key, src)
        parts = sorted({z for m, z in zenodo.items() if m == src or taken(m, src, glob)})
        in_zenodo = (
            "Zenodo data record, part" + ("s " if len(parts) > 1 else " ")
            + ", ".join(f"`{z}`" for z in parts)
        ) if parts else ""
        if src in files:
            return f"`{src}`", "1 file", f"`{files[src]['sha256']}`"
        if src == PINNED_SI_REPO:  # run without the export's records: the pinned copy
            return f"`{src}`", "1 file", f"`{PINNED_SI_SHA256}`"
        under = [(p, r["sha256"]) for p, r in files.items() if taken(p, src, glob)]
        if under:
            where = f"`{src}/`" + ("" if glob == "*" else f" (`{glob}`)")
            if parts:
                where += f"; the other files in the {in_zenodo}"
            n = f"{len(under)} file" + ("s" if len(under) > 1 else "")
            sha = f"`{_digest(under)}` (folder" + (
                ")" if glob == "*" else f": `{_grep(src, glob).replace('|', chr(92) + '|')}`)")
            return where, n, sha
        if parts:
            if all(z in part_sha for z in parts):
                return in_zenodo, "", ", ".join(f"`{part_sha[z]}`" for z in parts)
            return in_zenodo, "", "in the data record's SHA256SUMS"
        return f"`{src}`", "not in the repository", ""

    lines = [
        "# Supplements",
        "",
        "The supplementary items of the paper, in the order they are submitted: the Supplementary "
        "Information, the labeling HTML (revision record v4 and the blank labeling page), the "
        "network explorer HTML, then Supplementary Data 2-14 and the source data. Each row gives "
        "the item's path in this repository (or its part of the Zenodo data record) and its "
        "SHA-256. A folder's SHA-256 is that of its lines in `SHA256SUMS`, which is sorted by "
        "path: `grep -F '  <folder>/' SHA256SUMS | shasum -a 256`. A row limited to a pattern "
        "(given in brackets after the folder) hashes only the lines of the folder's own files "
        "that match the pattern; its row gives the grep for that pattern (for `sfig*.*` in "
        "`manuscript_v7/figures/`: `grep -E '  manuscript_v7/figures/sfig[^/]*\\.[^/]*$' "
        "SHA256SUMS | shasum -a 256`). Built by `scripts/revision/assemble_supplements.py` "
        "(`repo_index`) during the export.",
        "",
        "| Order | Label | Title | Path | Files | SHA-256 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    rows = [(it.order, it.label,
             REPO_TITLES.get(it.src.replace(f"manuscript_v{version}/", "manuscript_v{v}/"),
                             it.title),
             it.src.format(v=version), it.glob) for it in default_items(version)]
    rows.sort(key=lambda r: r[0])  # stable
    for o, label, title, src, after in EXTRA_REPO_ROWS:
        at = next((i + 1 for i, r in enumerate(rows) if after and r[3] == after), None)
        if at is None:  # at the end of its order's rows
            at = max((i + 1 for i, r in enumerate(rows) if r[0] <= o), default=len(rows))
        rows.insert(at, (o, label, title, src, "*"))
    seen = set()
    for order, label, title, src, glob in rows:
        where, n, sha = locate(src, glob)
        # one row per place within a label (two items of the folder copy can sit in one part
        # of the data record: the ROR match tables and the local route)
        if (label, where) in seen and not title:
            continue
        seen.add((label, where))
        lines.append(f"| {order:02d} | {label} | {title} | {where} | {n} | {sha} |")
    return "\n".join(lines) + "\n"


def repo_index_from_manifest(staging: Path, version: int = 7) -> str:
    """The supplement map of a staged copy, from its RELEASE_MANIFEST.json alone: nothing is
    copied and no Word file is read (the Supplementary Information's SHA-256 is the export's
    record, or the pinned copy's)."""
    rm = json.loads((staging / "RELEASE_MANIFEST.json").read_text(encoding="utf-8"))
    files = {k: v for k, v in rm["files"].items() if k != "supplements/README.md"}
    zenodo: dict[str, str] = {}
    try:  # each member of the data record, from the project's files when they are here
        sys.path.insert(0, str(ROOT / "scripts/release"))
        import export_public

        zenodo = export_public.zenodo_members(ROOT)
    except (ImportError, SystemExit, OSError):
        for part in rm.get("zenodo_data_parts", []):
            for path in part.get("paths", []):
                zenodo[path] = part["part"]
    part_sha = {z["part"]: z["sha256"] for z in rm.get("zenodo_data_parts", [])}
    return repo_index(staging, version=version, files=files, zenodo=zenodo, part_sha=part_sha)


def fnmatch_name(name: str, pattern: str) -> bool:
    import fnmatch

    return fnmatch.fnmatchcase(name, pattern)


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--version", type=int, required=True)
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--repo-index", type=Path, default=None, metavar="STAGING",
                    help="print the supplement map of a staged public copy (from its "
                    "RELEASE_MANIFEST.json) and stop; copies nothing")
    args = ap.parse_args(argv)
    if args.repo_index is not None:
        sys.stdout.write(repo_index_from_manifest(args.repo_index, args.version))
        return args.repo_index
    out = assemble(args.version, rebuild=args.rebuild)
    sums = (out / "SHA256SUMS.txt").read_text().splitlines()
    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(json.dumps({"folder": str(out), "files": len(sums), "bytes": total}, indent=2))
    return out


if __name__ == "__main__":
    main()
