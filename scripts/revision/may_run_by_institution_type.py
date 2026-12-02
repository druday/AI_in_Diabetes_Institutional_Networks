"""The May 2026 labeling run of the submitted analysis: the failure rate by institution type.

Reviewer 3 (comment 4) asked whether the failures of the May 2026 run vary by period, country
or institution type. scripts/revision/may_run_failures.py gives period and country. This script
gives institution type. The May run labeled affiliations as written, one request per distinct
affiliation; each affiliation is a key (raw_string) of the unit table, and each unit now has an
institution. An affiliation that gives one unit takes the institution type of that unit; an
affiliation split into several units, which can belong to institutions of different types, is
its own row and is never given a type.

Institution type is the one type per unit of the final analysis (ai_diabetology.geofund_v2_1,
unit_types): the first of the record's ROR types in the fixed type order for a ROR institution,
"local ID" for a local identifier and "not identifiable" for a unit with no identifiable
institution. The same function gives Supplementary Table 4.

Fault that motivated it (30 Nov 2026): the response letter said this breakdown could not be
computed because the May run labeled affiliations before the institution table existed; it can,
for every affiliation that gives one unit (95.6% of them).

Inputs (frozen, read only):
  data/llm/results/affiliation_classifications.parquet  the May labels: one row per affiliation,
                                                         status ok or failed
  outputs_v2/may_run/summary.json                        the outcome counts of the May run
                                                         (scripts/revision/may_run_failures.py);
                                                         the failures counted here must equal them
  data/labels_v2/string_units.parquet                    affiliation (raw_string) -> units
  data/labels_v2/ror/unit_institution_all.parquet        unit -> institution
  data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip  ROR types of each record

A May affiliation is matched to the unit table by exact text, else with runs of white space
collapsed (each match checked unique). Proportions carry Wilson 95% intervals.

Outputs, written to outputs_v2/may_run_by_institution_type/ (each under a .partial name, then
renamed):
  by_institution_type.csv  affiliations, failures and the failure share by institution type,
                           with the rows for split, unmatched and unit-less affiliations
  summary.json             inputs with SHA-256, code commit, counts and checks

Usage: python scripts/revision/may_run_by_institution_type.py [project_root]
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import geofund_v2_1 as gf  # noqa: E402

RESULTS = "data/llm/results/affiliation_classifications.parquet"
MAY_SUMMARY = "outputs_v2/may_run/summary.json"
STRING_UNITS = "data/labels_v2/string_units.parquet"
INSTITUTIONS = "data/labels_v2/ror/unit_institution_all.parquet"
ROR_DUMP = "data/labels_v2/ror/dump/v2.16-2026-11-19-ror-data.zip"
OUT_DIR = "outputs_v2/may_run_by_institution_type"

SPLIT = "split into several units"
NO_UNIT = "no unit"
UNMATCHED = "not in the unit table"
# row order of the table: the ROR types in the fixed order, then local, none and the others
ORDER = [*gf.TYPE_ORDER, gf.NO_TYPE, gf.LOCAL_TYPE, gf.NONE_TYPE, SPLIT, NO_UNIT, UNMATCHED]


def wilson(k: int, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (centre - half, centre + half)


def collapse_ws(text: str) -> str:
    return " ".join(str(text).split())


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def failed_flags(may: pd.DataFrame) -> pd.Series:
    """True for a failed May request, by affiliation text; stops on any other status or on an
    affiliation listed twice."""
    statuses = set(may["status"].astype(str))
    if not statuses <= {"ok", "failed"}:
        raise SystemExit(f"May labels: unknown status {sorted(statuses - {'ok', 'failed'})}")
    if may["affiliation_text"].duplicated().any():
        raise SystemExit("May labels: an affiliation is listed more than once")
    return pd.Series(
        may["status"].eq("failed").to_numpy(), index=may["affiliation_text"].astype(str)
    )


def units_by_affiliation(string_units: pd.DataFrame) -> dict[str, list[str]]:
    """raw_string -> its distinct unit ids in part order (empty when it gives no unit)."""
    out: dict[str, list[str]] = {}
    for raw, part in string_units.sort_values(["raw_string", "part_index"]).groupby(
        "raw_string", sort=False
    ):
        ids = [u for u in part["unit_id"] if isinstance(u, str) and u]
        out[str(raw)] = list(dict.fromkeys(ids))
    return out


def match(texts: list[str], keys: dict[str, list[str]]) -> dict[str, str | None]:
    """Each May affiliation's key in the unit table: exact text, else the one key with the same
    text after collapsing white space; None when there is none. Stops when the collapsed text
    of a May affiliation names two keys."""
    collapsed: dict[str, list[str]] = {}
    for k in keys:
        collapsed.setdefault(collapse_ws(k), []).append(k)
    out: dict[str, str | None] = {}
    for t in texts:
        if t in keys:
            out[t] = t
            continue
        hits = collapsed.get(collapse_ws(t), [])
        if len(hits) > 1:
            raise SystemExit(f"May affiliation {t[:60]!r} matches {len(hits)} unit-table keys")
        out[t] = hits[0] if hits else None
    return out


def type_of(units: list[str] | None, unit_type: dict[str, str]) -> str:
    if units is None:
        return UNMATCHED
    if not units:
        return NO_UNIT
    if len(units) > 1:
        return SPLIT
    return unit_type[units[0]]


def by_institution_type(
    failed: pd.Series, keys: dict[str, list[str]], unit_type: dict[str, str]
) -> pd.DataFrame:
    """Affiliations, failures and the failure share (Wilson 95% CI) for each institution type and
    for split, unit-less and unmatched affiliations, then all affiliations."""
    m = match(list(failed.index), keys)
    groups = pd.Series(
        [type_of(keys[m[t]] if m[t] is not None else None, unit_type) for t in failed.index],
        index=failed.index,
    )
    rows = []
    for g in [*ORDER, *sorted(set(groups) - set(ORDER))]:
        sel = groups.eq(g)
        n = int(sel.sum())
        if n == 0:
            continue
        k = int(failed[sel].sum())
        lo, hi = wilson(k, n)
        rows.append({"group": g, "affiliations": n, "failed": k, "share": k / n,
                     "share_lo": lo, "share_hi": hi})  # fmt: skip
    n, k = len(failed), int(failed.sum())
    lo, hi = wilson(k, n)
    rows.append({"group": "all affiliations", "affiliations": n, "failed": k, "share": k / n,
                 "share_lo": lo, "share_hi": hi})  # fmt: skip
    return pd.DataFrame(rows)


def write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".partial")
    tmp.write_text(text)
    os.replace(tmp, path)


def commit(root: Path) -> str:
    try:
        cmd = ["git", "-C", str(root), "rev-parse", "--short", "HEAD"]
        return subprocess.run(cmd, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def main(root: Path) -> None:
    may = pd.read_parquet(root / RESULTS, columns=["affiliation_text", "status"])
    failed = failed_flags(may)
    summary = json.loads((root / MAY_SUMMARY).read_text())
    want = int(summary["outcomes"]["failed_total"])
    if int(failed.sum()) != want or len(failed) != int(summary["strings"]):
        raise SystemExit(
            f"May labels: {int(failed.sum())} failures of {len(failed)}, but {MAY_SUMMARY} "
            f"records {want} of {summary['strings']}"
        )
    su = pd.read_parquet(root / STRING_UNITS, columns=["raw_string", "part_index", "unit_id"])
    keys = units_by_affiliation(su)
    inst = pd.read_parquet(root / INSTITUTIONS)
    dump = gf.read_dump((root / ROR_DUMP).read_bytes())
    types = gf.unit_types(inst, dump)
    unit_type = dict(zip(types["unit_id"], types["primary_type"], strict=True))
    missing = {u for us in keys.values() for u in us} - set(unit_type)
    if missing:
        raise SystemExit(f"{len(missing)} units have no institution, e.g. {sorted(missing)[:3]}")
    table = by_institution_type(failed, keys, unit_type)
    single = table[table["group"].isin([*gf.TYPE_ORDER, gf.NO_TYPE, gf.LOCAL_TYPE, gf.NONE_TYPE])]
    out = root / OUT_DIR
    out.mkdir(parents=True, exist_ok=True)
    write(out / "by_institution_type.csv", table.to_csv(index=False))
    record = {
        "script": "scripts/revision/may_run_by_institution_type.py",
        "commit": commit(root),
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "inputs": {p: sha256_file(root / p) for p in
                   (RESULTS, MAY_SUMMARY, STRING_UNITS, INSTITUTIONS, ROR_DUMP)},  # fmt: skip
        "definitions": {
            "affiliation": "one distinct affiliation of the May run, the unit each request "
            "labeled",
            "institution_type": "the type of the one unit an affiliation gives (geofund_v2_1."
            "unit_types primary_type, as in Supplementary Table 4)",
            "split": "an affiliation that gives two or more distinct units; no type",
            "ci": "Wilson 95%",
        },
        "counts": {
            "affiliations": len(failed),
            "failed": int(failed.sum()),
            "with_one_unit": int(single["affiliations"].sum()),
            "with_one_unit_share": float(single["affiliations"].sum() / len(failed)),
            "failed_with_one_unit": int(single["failed"].sum()),
        },
        "checks": {"failed_equals_may_run_summary": True},
    }
    write(out / "summary.json", json.dumps(record, indent=1) + "\n")
    print(table.to_string(index=False))
    print(json.dumps(record["counts"], indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT)
