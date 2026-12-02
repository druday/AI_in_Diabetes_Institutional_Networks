"""The four levels on one set of publications: row counts per level, and the institution and
affiliation-text networks recomputed on the publications with a standardized unit.

Fault (review of the unit-level run, 30 Nov 2026): the levels of the four-level table
(outputs_v2/analysis_v2_1/units_std_v2/levels/levels_by_period.csv) cover slightly different
publications. A publication is a row of a level's network when it has at least one node of that
level; the standardized-unit and institution x domain levels leave out the publications whose
only units are coded V23 (unit not specified) or have no institution (2,293 rows in 2016-2019
against 2,345 at the institution level and 2,351 at the affiliation-text level). Part of the
gap between levels can therefore come from which publications are included, not only from the
node definition.

This script writes, from the unit-level run's own node maps (a_run_units_std_v2.build_levels)
and network_v2_1.build_window:

- rows_by_level.csv: per window (the five periods, the pooled 2016-2025 window and the 2019-2025
  windows), each level's rows and their difference from the institution level's, for the table
  note;
- common_publications.csv: per window, each level's network on all its rows (checked equal to
  the run's a3_network/network_by_window.csv) and, for the institution and affiliation-text
  levels, on only the publications with at least one standardized unit (build_window with
  pmids=): rows, nodes, ties, largest-component share, transitivity and components.

Usage:
    python scripts/revision/a_levels_common_publications_units_std_v2.py [--out DIR]
Writes once (default outputs_v2/analysis_v2_1/units_std_v2_common_publications/, then
read-only): rows_by_level.csv, common_publications.csv, MANIFEST.json.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402
from ai_diabetology import unit_level_v2 as ul  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

RUN = "outputs_v2/analysis_v2_1/units_std_v2"
TARGET = "outputs_v2/analysis_v2_1/units_std_v2_common_publications"
FAMILIES = ("period", "pooled", "s01")
METRICS = ("n_rows", "n_nodes", "n_edges", "lcc_share", "transitivity", "n_components")
CODE = (
    "scripts/revision/a_levels_common_publications_units_std_v2.py",
    "scripts/revision/a_run_units_std_v2.py",
    "src/ai_diabetology/network_v2_1.py",
    "src/ai_diabetology/unit_level_v2.py",
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return r.stdout.strip() if r.returncode == 0 else ""


def load_script(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def rows_table(net: pd.DataFrame, order: list[str]) -> pd.DataFrame:
    """Per window: each level's rows, and the rows fewer than the institution level."""
    full = net.loc[net["basis"] == "all rows"]
    t = full.pivot_table(index=["family", "window"], columns="level", values="n_rows")
    t = t[order].astype(int)
    for lv in order:
        if lv != "institutions":
            t[f"{lv}_minus_institutions"] = t[lv] - t["institutions"]
    return t.reset_index()


def window_label(window: str) -> str:
    """'2024-2024' -> '2024'."""
    a, _, b = str(window).partition("-")
    return a if a == b else str(window)


def note(rows: pd.DataFrame) -> str:
    """The table note: rows per level for the periods."""
    p = rows.loc[rows["family"] == "period"]
    parts = [
        f"{window_label(r.window)}: {r.affiliation_text:,} affiliation text, "
        f"{r.institutions:,} institutions, {r.institution_domain:,} institution x domain, "
        f"{r.standardized_units:,} standardized units"
        for r in p.itertuples(index=False)
    ]
    return (
        "Rows are the publications with at least one node of the level. The standardized-unit "
        "and institution x domain levels leave out publications whose only units are coded "
        "V23 (unit not specified) or have no institution, so they hold fewer rows than the "
        "institution level; the affiliation-text level also holds publications whose "
        "institutions could not be identified. Rows per period: " + "; ".join(parts) + "."
    )


def run(out: Path | None) -> Path:
    target = ROOT / TARGET if out is None else Path(out).resolve()
    partial = target.with_name(target.name + ".partial")
    if target.exists() or partial.exists():
        raise GuardError(f"{target} (or its .partial) exists: the table is written once.")
    man = json.loads((ROOT / RUN / "MANIFEST.json").read_text())
    drv = load_script("a_run_units_std_v2")
    cfg = yaml.safe_load((ROOT / drv.ANALYSIS).read_text())
    reads = {
        "occurrences": "data/labels_v2/unit_occurrences.parquet",
        "cohort": cfg["cohort"]["table"],
        "std_units": drv.STD_UNITS,
        "institutions": "data/labels_v2/ror/unit_institution_all.parquet",
        "analysis_protocol": drv.ANALYSIS,
        "rules_lock": drv.LOCK,
        "periods": f"{drv.INST_RUN}/a1_a2_counts/periods.csv",
    }
    for r in reads.values():
        if man["inputs_sha256"].get(r) != sha(ROOT / r):
            raise GuardError(f"{r} is not the file the unit-level run read.")
    settings = an.settings_from_protocol(cfg)
    occ = pd.read_parquet(ROOT / reads["occurrences"], columns=["pmid", "string_id", "unit_id"])
    cohort = pd.read_parquet(ROOT / reads["cohort"])
    std_units = pd.read_parquet(ROOT / reads["std_units"])
    institutions = pd.read_parquet(ROOT / reads["institutions"])
    periods = pd.read_csv(ROOT / reads["periods"])
    levels = drv.build_levels(occ, cohort, std_units, institutions)
    wins = nw.window_list(periods, tuple(settings.primary), s01=tuple(settings.check))
    wins = [x for x in wins if x[0] in FAMILIES]
    std_pp = levels[drv.STD][2]
    with_std = std_pp.loc[std_pp["k"] >= 1, "pmid"].to_numpy(dtype=np.int64)
    order = [drv.TEXT, drv.STD, drv.IDOM, drv.INST]
    rows = []
    for fam, lab, s, e in wins:
        for lv in order:
            _m, pn, pp = levels[lv]
            bases = [("all rows", None)]
            if lv in (drv.INST, drv.TEXT):
                bases.append(("publications with a standardized unit", with_std))
            for basis, pm in bases:
                w = nw.build_window(pn, pp, fam, lab, s, e, pmids=pm, variant=drv.variant_of(fam))
                r = ul.rename_level_columns(pd.DataFrame([nw.network_row(w)])).iloc[0]
                rows.append(
                    {"level": lv, "family": fam, "window": lab, "basis": basis}
                    | {k: r[k] for k in METRICS}
                )
    net = pd.DataFrame(rows)
    # the full networks are the run's
    ref = pd.read_csv(ROOT / RUN / "a3_network/network_by_window.csv")
    for r in net.loc[net["basis"] == "all rows"].itertuples(index=False):
        x = ref.loc[(ref["level"] == r.level) & (ref["family"] == r.family)]
        x = x.loc[x["window"].astype(str) == str(r.window)]
        if len(x) != 1:
            raise GuardError(f"The run has {len(x)} rows for {r.level} {r.window}, not one.")
        for k in METRICS:
            if not np.isclose(float(getattr(r, k)), float(x[k].iloc[0]), rtol=1e-12):
                raise GuardError(f"{r.level} {r.window}: {k} differs from the run's.")
    rows_t = rows_table(net, order)
    common = net.loc[net["basis"] != "all rows"]
    if not (common["n_rows"].to_numpy() <= net.loc[
        net["level"].isin(common["level"]) & (net["basis"] == "all rows"), "n_rows"
    ].to_numpy()).all():  # fmt: skip
        raise GuardError("A restricted network holds more rows than the full one.")

    partial.mkdir(parents=True)
    outputs = {"rows_by_level.csv": rows_t, "common_publications.csv": net}
    hashes = {}
    for name, df in outputs.items():
        df.to_csv(partial / name, index=False)
        hashes[name] = sha(partial / name)
    piv = net.loc[net["family"] == "period"].pivot_table(
        index="window", columns=["level", "basis"], values="lcc_share"
    )
    manifest = {
        "stage": "units_std_v2_common_publications",
        "meaning": (
            "rows per level of the four-level table, and the institution and affiliation-text "
            "networks recomputed on the publications with at least one standardized unit"
        ),
        "run": {"folder": RUN, "manifest_sha256": sha(ROOT / RUN / "MANIFEST.json")},
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": "scripts/revision/a_levels_common_publications_units_std_v2.py",
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_code": bool(git("status", "--porcelain", "--", *CODE)),
        "inputs_sha256": {r: sha(ROOT / r) for r in reads.values()},
        "modules_sha256": {m: sha(ROOT / m) for m in CODE},
        "versions": {"python": sys.version.split()[0], "numpy": np.__version__},
        "checked_equal_to_the_run": "every all-rows network (a3_network/network_by_window.csv)",
        "publications_with_a_standardized_unit": int(len(with_std)),
        "table_note": note(rows_t),
        "lcc_share_by_period": {
            w: {f"{lv} ({b})": float(v) for (lv, b), v in piv.loc[w].dropna().items()}
            for w in piv.index
        },
        "outputs_sha256": hashes,
    }
    (partial / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    partial.rename(target)
    if out is None:
        load_script("a_run_v2_1").make_read_only(target)
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    try:
        final = run(args.out)
    except GuardError as e:
        sys.exit(f"Stopping: {e}")
    print(f"Wrote {final}")
    print(pd.read_csv(final / "rows_by_level.csv").to_string())
    print(json.loads((final / "MANIFEST.json").read_text())["table_note"])


if __name__ == "__main__":
    main()
