"""The 2019 standardized-unit null chain, rerun with a longer burn-in and thinning.

Fault (review of the unit-level run, 30 Nov 2026): in outputs_v2/analysis_v2_1/units_std_v2/
the null chain of the 2019 window (2019-2025 windows, s01; 793 publications) had the largest
relative half difference of every chain, 0.255, against 0.062 or less for the others, so the
width of its null band and its null mean could not be taken as settled. Its call for the largest
component (observed below the whole band) did not depend on that.

This script rebuilds that window exactly as the unit-level run did (a_run_units_std_v2.build_levels
and network_v2_1.build_window, variant s01) and runs three curveball chains of 1,000 samples on
it with network_v2_1.null_samples:

- run: the run's settings (burn-in 20, thinning 5 trades per row, seed 20261302); its rows must
  equal the run's a4_null rows for this window, or the script stops (it is the same window and
  chain);
- long: burn-in 100 and thinning 25 trades per row, the same seed;
- long_seed2: the same longer chain from another seed (20261307), so two long chains can be
  compared with each other.

The window's network row is checked equal to the run's, and every input file read must have the
sha256 the run's manifest records.

Usage:
    python scripts/revision/a_null_check_units_std_v2.py [--out DIR] [--workers 3]
Writes once (default outputs_v2/analysis_v2_1/units_std_v2_null_check_2019/, then read-only):
    null_2019.csv (per chain and metric: observed, null mean, sd, median, 2.5-97.5 band, two-sided
    p, position, the half means and their relative difference), chains_2019.csv (per chain: the
    trades, seconds, largest relative half difference and the metric it comes from, lag-1
    autocorrelation of the largest-component share and transitivity), MANIFEST.json.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import mixing_v2_1 as mx  # noqa: E402
from ai_diabetology import network_v2_1 as nw  # noqa: E402
from ai_diabetology import unit_level_v2 as ul  # noqa: E402
from ai_diabetology.analysis_v2_1 import GuardError  # noqa: E402

RUN = "outputs_v2/analysis_v2_1/units_std_v2"
TARGET = "outputs_v2/analysis_v2_1/units_std_v2_null_check_2019"
LEVEL = "standardized_units"
FAMILY, LABEL, START, END = "s01", "2019", 2019, 2019
N_SAMPLES = 1000
SECOND_SEED = 20261307
LONG = (100, 25)  # burn-in and thinning, trades per row
CODE = (
    "scripts/revision/a_null_check_units_std_v2.py",
    "scripts/revision/a_run_units_std_v2.py",
    "src/ai_diabetology/network_v2_1.py",
    "src/ai_diabetology/unit_level_v2.py",
    "src/ai_diabetology/mixing_v2_1.py",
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


def chains(seed: int) -> list[tuple[str, int, int, int]]:
    """(label, burn-in, thinning, seed) of the three chains."""
    return [
        ("run", 20, 5, seed),
        ("long", *LONG, seed),
        ("long_seed2", *LONG, SECOND_SEED),
    ]


def largest_half(samples: np.ndarray, names: list[str]) -> tuple[float, str]:
    """The largest relative half difference over the metrics (network_v2_1.chain_row) and the
    metric it comes from."""
    best, which = float("nan"), ""
    for j, name in enumerate(names):
        x = samples[:, j]
        ok = x[np.isfinite(x)]
        mean = ok.mean() if len(ok) else np.nan
        a, b = nw._halves(x)
        if mean and np.isfinite(mean) and np.isfinite(a) and np.isfinite(b):
            d = abs(a - b) / abs(mean)
            if not np.isfinite(best) or d > best:
                best, which = float(d), name
    return best, which


def compare_with_run(rows: pd.DataFrame, run_rows: pd.DataFrame) -> None:
    """The chain with the run's settings must give the run's rows."""
    a = rows.set_index("metric")
    b = run_rows.set_index("metric")
    if sorted(a.index) != sorted(b.index):
        raise GuardError("The rerun's metrics are not the run's.")
    for col in ("observed", "null_mean", "null_sd", "band_lo", "band_hi", "p_two_sided"):
        x = a.loc[b.index, col].to_numpy(float)
        y = b[col].to_numpy(float)
        if not np.allclose(x, y, rtol=1e-12, atol=1e-12, equal_nan=True):
            raise GuardError(f"The chain with the run's settings differs from the run in {col}.")


def run(out: Path | None, workers: int) -> Path:
    target = ROOT / TARGET if out is None else Path(out).resolve()
    partial = target.with_name(target.name + ".partial")
    if target.exists() or partial.exists():
        raise GuardError(f"{target} (or its .partial) exists: the check is written once.")
    man = json.loads((ROOT / RUN / "MANIFEST.json").read_text())
    drv = load_script("a_run_units_std_v2")
    reads = {
        "occurrences": "data/labels_v2/unit_occurrences.parquet",
        "cohort": drv.yaml.safe_load((ROOT / drv.ANALYSIS).read_text())["cohort"]["table"],
        "std_units": drv.STD_UNITS,
        "institutions": "data/labels_v2/ror/unit_institution_all.parquet",
        "analysis_protocol": drv.ANALYSIS,
        "rules_lock": drv.LOCK,
    }
    for r in reads.values():
        if man["inputs_sha256"].get(r) != sha(ROOT / r):
            raise GuardError(f"{r} is not the file the unit-level run read.")
    cfg = yaml.safe_load((ROOT / drv.ANALYSIS).read_text())
    ns = nw.network_settings(cfg)
    if (ns.burn_in_trades_per_row, ns.thin_trades_per_row) != (20, 5):
        raise GuardError("The protocol's chain settings are not the run's (20, 5).")

    occ = pd.read_parquet(ROOT / reads["occurrences"], columns=["pmid", "string_id", "unit_id"])
    cohort = pd.read_parquet(ROOT / reads["cohort"])
    std_units = pd.read_parquet(ROOT / reads["std_units"])
    institutions = pd.read_parquet(ROOT / reads["institutions"])
    levels = drv.build_levels(occ, cohort, std_units, institutions)
    _m, pn, pp = levels[LEVEL]
    w = nw.build_window(pn, pp, FAMILY, LABEL, START, END, variant=drv.variant_of(FAMILY))

    net = pd.read_csv(ROOT / RUN / "a3_network/network_by_window.csv")
    ref = net.loc[(net["level"] == LEVEL) & (net["family"] == FAMILY) & (net["window"] == LABEL)]
    if len(ref) != 1:
        raise GuardError(f"The run has {len(ref)} network rows for this window, not one.")
    row = ul.rename_level_columns(pd.DataFrame([nw.network_row(w)])).iloc[0]
    for col in ("n_rows", "n_nodes", "n_edges", "lcc_share", "transitivity"):
        if col in ref.columns and not np.isclose(float(row[col]), float(ref[col].iloc[0])):
            raise GuardError(f"The rebuilt window differs from the run's in {col}.")

    names = list(nw.NULL_METRICS)
    plan = chains(ns.null_seed)
    tasks = [(nw.null_samples, (w, N_SAMPLES, b, t, s, names, False)) for _l, b, t, s in plan]
    cost = [float(b + t * N_SAMPLES) for _l, b, t, _s in plan]
    t0 = time.perf_counter()
    results = mx.run_pool(tasks, workers, cost)
    wall = time.perf_counter() - t0

    observed = nw.metrics(w.indptr, w.indices, w.n_cols)
    null_rows, chain_rows = [], []
    for (label, b, t, s), (samples, record) in zip(plan, results, strict=True):
        r = nw.null_rows(w, observed, samples, names)
        r.insert(0, "chain", label)
        r.insert(1, "burn_in_trades_per_row", b)
        r.insert(2, "thin_trades_per_row", t)
        r.insert(3, "seed", s)
        r["position"] = [
            ul.band_position(o, lo, hi)
            for o, lo, hi in zip(r["observed"], r["band_lo"], r["band_hi"], strict=True)
        ]
        null_rows.append(r)
        c = nw.chain_row(w, record, samples, names)
        half, which = largest_half(samples, names)
        chain_rows.append(
            {
                "chain": label,
                "burn_in_trades_per_row": b,
                "thin_trades_per_row": t,
                "seed": s,
                **{k: v for k, v in c.items() if k not in ("family", "window", "variant")},
                "largest_half_difference_metric": which,
            }
        )
        if abs(half - c["largest_half_difference"]) > 1e-12:
            raise GuardError("The largest half difference is not chain_row's.")
    null_df = ul.rename_level_columns(pd.concat(null_rows, ignore_index=True))
    chain_df = ul.rename_level_columns(pd.DataFrame(chain_rows))

    run_null = pd.read_csv(ROOT / RUN / "a4_null/null_by_window.csv")
    run_rows = run_null.loc[
        (run_null["level"] == LEVEL)
        & (run_null["family"] == FAMILY)
        & (run_null["window"] == LABEL)
        & (run_null["null_rows"] == "all")
    ]
    compare_with_run(null_df.loc[null_df["chain"] == "run"], run_rows)

    partial.mkdir(parents=True)
    outputs = {"null_2019.csv": null_df, "chains_2019.csv": chain_df}
    hashes = {}
    for name, df in outputs.items():
        df.to_csv(partial / name, index=False)
        hashes[name] = sha(partial / name)
    lcc = null_df.loc[null_df["metric"] == "lcc_share"].set_index("chain")
    manifest = {
        "stage": "units_std_v2_null_check_2019",
        "meaning": (
            "the 2019 standardized-unit null chain of the unit-level run, rerun with the run's "
            "settings (checked equal to the run), and with a longer burn-in and thinning from "
            "the run's seed and from a second seed"
        ),
        "run": {"folder": RUN, "manifest_sha256": sha(ROOT / RUN / "MANIFEST.json")},
        "window": {"level": LEVEL, "family": FAMILY, "window": LABEL, "n_rows": int(w.n_rows)},
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "script": "scripts/revision/a_null_check_units_std_v2.py",
        "commit": git("rev-parse", "HEAD"),
        "uncommitted_code": bool(git("status", "--porcelain", "--", *CODE)),
        "inputs_sha256": {r: sha(ROOT / r) for r in reads.values()},
        "modules_sha256": {m: sha(ROOT / m) for m in CODE},
        "versions": {"python": sys.version.split()[0], "numpy": np.__version__},
        "chains": [
            {"chain": c, "burn_in_trades_per_row": b, "thin_trades_per_row": t, "seed": s}
            for c, b, t, s in plan
        ],
        "samples_per_chain": N_SAMPLES,
        "seed_key": "default_rng([seed, 2019, 2019]), as the run",
        "checked_equal_to_the_run": [
            "a3_network/network_by_window.csv row of this window",
            "a4_null/null_by_window.csv rows of this window (chain run)",
        ],
        "wall_seconds": round(wall, 1),
        "outputs_sha256": hashes,
        "not_reproducible": ["chains_2019.csv (column seconds)", "MANIFEST.json wall_seconds"],
        "summary_lcc_share": {
            c: {
                "observed": float(lcc.loc[c, "observed"]),
                "null_mean": float(lcc.loc[c, "null_mean"]),
                "band": [float(lcc.loc[c, "band_lo"]), float(lcc.loc[c, "band_hi"])],
                "p_two_sided": float(lcc.loc[c, "p_two_sided"]),
                "position": str(lcc.loc[c, "position"]),
            }
            for c in lcc.index
        },
    }
    (partial / "MANIFEST.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    partial.rename(target)
    if out is None:
        load_script("a_run_v2_1").make_read_only(target)
    return target


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--workers", type=int, default=3)
    args = ap.parse_args()
    try:
        final = run(args.out, args.workers)
    except GuardError as e:
        sys.exit(f"Stopping: {e}")
    print(f"Wrote {final}")
    print(pd.read_csv(final / "chains_2019.csv").to_string())


if __name__ == "__main__":
    main()
