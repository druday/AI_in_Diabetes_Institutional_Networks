"""Plan step L10: freeze the label tables of the revision, once.

Records every label table the analysis reads (corpus, units, domains with the audit overrides,
institutions, countries, funders) with its SHA-256, row count and columns, and writes a data
dictionary from the tables themselves (column, type, non-null count, and a short description
where one is given below). No table is changed: they stay where their steps wrote them, read-only.
The release tag and the public repository wait on the first author (TASKS, L10).

Writes, once (the script stops if the folder exists):
    outputs_v2/l10_release/manifest.json       files_sha256, rows, columns, the commit, the time
    outputs_v2/l10_release/data_dictionary.md  one section per table

Usage:
    python scripts/revision/l10_freeze.py
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs_v2/l10_release"
TABLES = {
    "data/labels_v2/cohort.parquet": "The cohort table (L1): one row per PMID, with series flags.",
    "data/labels_v2/units.parquet": "Labeling units (L2): one row per cleaned affiliation unit.",
    "data/labels_v2/unit_occurrences.parquet": "Unit occurrences (L2): unit by publication.",
    "data/labels_v2/string_units.parquet": "Raw affiliation string to unit (L2).",
    "data/labels_v2/string_removals.parquet": "What the L2 cleaning removed from each string.",
    "data/labels_v2/runs_v2_1/full/final_labels.parquet": (
        "Domain labels under protocol v2.1 (L5): both passes, adjudication, the final code."
    ),
    "data/labels_v2/audit_v2_1/overrides.parquet": (
        "The first author's audit (L6): adjudicated labels replaced by his code."
    ),
    "data/labels_v2/ror/unit_institution_all.parquet": (
        "Institutions (L3): one row per unit, ROR or local ID, with route and flags."
    ),
    "data/labels_v2/ror/local_registry_v2_1.parquet": "The local institution registry (L3).",
    "data/labels_v2/countries_v2_1/unit_country_final.parquet": "Country of each unit (L8, final).",
    "data/labels_v2/funders_v2_1/publication_funding.parquet": (
        "Funding category of each publication (L9)."
    ),
    "data/labels_v2/funders_v2_1/grant_entries.parquet": "Grant entries as read (L9).",
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def commit() -> str:
    r = subprocess.run(
        ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True
    )
    return r.stdout.strip()


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT} exists: the freeze is written once.")
    files, rows, columns, lines = (
        {},
        {},
        {},
        ["# Data dictionary of the revision's label tables", ""],
    )
    for rel, what in TABLES.items():
        p = ROOT / rel
        df = pd.read_parquet(p)
        files[rel], rows[rel], columns[rel] = sha(p), len(df), list(df.columns)
        lines += [f"## {rel}", "", what, "", f"Rows: {len(df):,}. SHA-256: `{files[rel]}`.", ""]
        lines += ["| Column | Type | Non-null |", "|---|---|---|"]
        lines += [f"| {c} | {df[c].dtype} | {int(df[c].notna().sum()):,} |" for c in df.columns]
        lines.append("")
    OUT.mkdir(parents=True)
    manifest = {
        "step": "L10 freeze",
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": commit(),
        "files_sha256": files,
        "rows": rows,
        "columns": columns,
        "release": "not tagged: the public repository waits on the first author",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (OUT / "data_dictionary.md").write_text("\n".join(lines) + "\n")
    for f in OUT.iterdir():
        f.chmod(0o444)
    print(json.dumps({"tables": len(files), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
