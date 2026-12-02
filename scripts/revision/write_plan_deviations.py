"""Supplementary Data 9: every deviation from the revision plan, as a CSV file.

The Supplementary Information lists 29 deviations (Supplementary Table 28); the revision record
v4 holds the first 11 as rows of record_v4/data/plan_deviations.csv (the others are rows 11-25 of
its "Deviations and limits" list and the checks step's decisions). This script reads Table 28
from the Supplementary Information's source text and writes it whole, one row per deviation,
with the columns of the record's file and the table's number:

    outputs_v2/plan_deviations_v7/plan_deviations.csv   number, step, plan, done, reason, when
    outputs_v2/plan_deviations_v7/manifest.json         source and its SHA-256, rows, commit

With --version 11 it writes the same 29 rows for manuscript v11 (Supplementary Data 12) into
outputs_v2/plan_deviations_v11/, with the cells that point at v7's Supplementary Notes and Tables,
or say false merges and splits are not reported, corrected (V11_CORRECTIONS; each old text must
occur once in its cell, and no reference may name a Note or Table that v11 does not have). Fault
(30 Nov 2026): the v7 file, released as v11's Supplementary Data 12, cited "Supplementary Note
11" and "Supplementary Tables 9 and 11" (v11 has Notes 1-6 and Tables 1-10), and rows 27 and 29
said false merges and splits were not reported, which v11's Supplementary Note 4 now reports from
the AI reader.

Usage:
    python scripts/revision/write_plan_deviations.py [--si PATH] [--out DIR] [--version 7|11]
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SI = ROOT / "manuscript_v7/supplementary_information.md"
OUT = ROOT / "outputs_v2/plan_deviations_v7"
OUT_V11 = ROOT / "outputs_v2/plan_deviations_v11"
# the v7 SI the 29 rows are read from (the SHA-256 recorded in plan_deviations_v7/manifest.json)
SI_V7_SHA256 = "60e9b7b0f7941a0be1a45bbc0f70a6a03b35f2805c935d6e48297e26968f9aa7"
HEADING = re.compile(r"^### Supplementary Table 28\.")
COLUMNS = ["number", "step", "plan", "done", "reason", "when"]


def _cells(line: str) -> list[str]:
    inner = line.strip()
    if not (inner.startswith("|") and inner.endswith("|")):
        raise ValueError(f"not a table row: {line[:60]}")
    return [c.strip() for c in inner[1:-1].split(" | ")]


def plain(text: str) -> str:
    """Markdown emphasis and code marks dropped; the words kept."""
    return re.sub(r"(\*\*|`)", "", text).strip()


def read_table(md: str) -> list[dict[str, str]]:
    """The rows of Supplementary Table 28 (header and separator left out); stops on a row whose
    cell count differs from the header's or a number out of sequence."""
    lines = md.splitlines()
    try:
        start = next(i for i, x in enumerate(lines) if HEADING.match(x))
    except StopIteration as exc:
        raise SystemExit("Supplementary Table 28 not found") from exc
    i = start + 1
    while i < len(lines) and not lines[i].startswith("|"):
        i += 1
    header = _cells(lines[i])
    if len(header) != len(COLUMNS):
        raise SystemExit(f"Table 28 has {len(header)} columns, expected {len(COLUMNS)}")
    rows = []
    for line in lines[i + 2 :]:
        if not line.startswith("|"):
            break
        cells = _cells(line)
        if len(cells) != len(header):
            raise SystemExit(f"row with {len(cells)} cells: {line[:60]}")
        row = dict(zip(COLUMNS, (plain(c) for c in cells), strict=True))
        if row["number"] != str(len(rows) + 1):
            raise SystemExit(f"row number {row['number']} out of sequence")
        rows.append(row)
    return rows


# (row number, column, old text, new text): the v11 corrections of the v7 rows
V11_CORRECTIONS = [
    ("7", "done", "(Supplementary Note 11)", "(Supplementary Note 1)"),
    (
        "27",
        "done",
        "Not reported: on his 50 items the first author answered only whether the assignment was "
        "right, and the merge and duplicate checks were left out of the report (Opus's estimates "
        "are kept in the score output, unreported)",
        "Reported from the AI reader's reading only (Supplementary Note 4): on his 50 items the "
        "first author answered only whether the assignment was right",
    ),
    (
        "29",
        "done",
        "Match rates and correctness by route are reported (Supplementary Tables 9 and 11); false "
        "merges and splits are not (row 27)",
        "Match rates and correctness by route are reported (Supplementary Table 9); false merges "
        "and false splits are reported from the AI reader's reading only (Supplementary Note 4; "
        "row 27)",
    ),
]
# the Supplementary Notes and Tables of manuscript v11
V11_ITEMS = {"Note": 6, "Table": 10}
SI_REF = re.compile(r"Supplementary (Notes?|Tables?) (\d+(?:(?:–|-|, | and )\d+)*)")


def correct(rows: list[dict[str, str]], corrections) -> list[dict[str, str]]:
    """rows with each (number, column, old, new) applied; old must occur once in that cell."""
    out = [dict(r) for r in rows]
    by = {r["number"]: r for r in out}
    for number, column, old, new in corrections:
        cell = by[number][column]
        if cell.count(old) != 1:
            raise SystemExit(f"row {number}, {column}: the text to correct is not there once")
        by[number][column] = cell.replace(old, new)
    return out


def stale_references(rows: list[dict[str, str]], items: dict[str, int]) -> list[str]:
    """Every "Supplementary Note(s)/Table(s) n" in the rows that names an item beyond those the
    manuscript has."""
    bad = []
    for r in rows:
        for col, text in r.items():
            for m in SI_REF.finditer(text):
                kind = m.group(1).rstrip("s")
                nums = [int(x) for x in re.findall(r"\d+", m.group(2))]
                if any(k < 1 or k > items[kind] for k in nums):
                    bad.append(f"row {r['number']}, {col}: {m.group(0)}")
    return bad


def to_csv(rows: list[dict[str, str]]) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def git_head() -> str:
    try:
        return subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--si", type=Path, default=SI)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--version", type=int, choices=(7, 11), default=7)
    args = ap.parse_args(argv)
    md = args.si.read_text(encoding="utf-8")
    rows = read_table(md)
    if args.out is None:
        args.out = OUT_V11 if args.version == 11 else OUT
    if args.version == 11:
        if hashlib.sha256(md.encode("utf-8")).hexdigest() != SI_V7_SHA256:
            raise SystemExit("the v7 Supplementary Information differs from the one of v7's file")
        rows = correct(rows, V11_CORRECTIONS)
        bad = stale_references(rows, V11_ITEMS)
        if bad:
            raise SystemExit("references to items v11 does not have: " + "; ".join(bad))
    args.out.mkdir(parents=True, exist_ok=True)
    text = to_csv(rows)
    (args.out / "plan_deviations.csv").write_text(text, encoding="utf-8")
    try:
        si_rel = args.si.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        si_rel = args.si.name
    manifest = {
        "script": "scripts/revision/write_plan_deviations.py",
        "commit": git_head(),
        "written_at": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(),
        "source": si_rel,
        "source_table": "Supplementary Table 28. Deviations from the revision plan",
        "source_sha256": hashlib.sha256(md.encode("utf-8")).hexdigest(),
        "rows": len(rows),
        "columns": COLUMNS,
        "plan_deviations.csv_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
    }
    if args.version == 11:
        manifest["manuscript_version"] = 11
        manifest["released_as"] = "Supplementary Data 12 of manuscript v11"
        manifest["corrections"] = [
            {"number": k, "column": c, "old": o, "new": nw} for k, c, o, nw in V11_CORRECTIONS
        ]
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
    print(json.dumps({"out": str(args.out), "rows": len(rows)}))
    return args.out


if __name__ == "__main__":
    main()
