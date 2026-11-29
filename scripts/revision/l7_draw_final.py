"""Final validation set (Uday, 27 Nov 2026), drawn like the gold set from every unit not yet used.

Uday (first author, the decision maker) decided on 27 Nov 2026, before the re-test was scored,
that the final test and the re-test are interim and that the final validation is a new set drawn
the way the gold set was (l7_draw_gold.py): 100 units at random, plus an enriched draw that brings
each keyword-tally domain to about 10 expected cases (about 150 units). The strata come from the
T0 keyword tally, never from a model label. Inclusion probabilities are kept for design weights.
The AI labels the set with frozen version 2.1 (run final); rater A labels it by hand, blind.

The frame is every unit of the unit table (its sha256 is checked against the gold draw's) except
those already used: the 254 gold units, the 500 pilot and 6 smoke-test units, the fresh 1,000
(checked against the fresh draw's manifest), which hold both fresh 100s, and every unit whose text
was shown earlier beside a model label (the codebook decision examples and two T0 audit samples;
added by the review before the draw, 27 Nov 2026). Everything under scripts/revision, config and
src must be committed; the manifest records the hashes of every input and module, and the
library versions. The settings and the seed
are those in config/evaluation_v2.yaml (validation_gate.final_validation), committed before the
draw; their hash is recorded. No unit text and no label is read or printed; counts by stratum are.

Writes, read-only:
    data/labels_v2/final/final_draw.parquet   unit_id, sample (random or enriched), stratum,
                                              pi_random, pi_enriched_given_not_random, pi_total
    data/labels_v2/final/final_ids.txt        the set's unit IDs, sorted (the AI run's units file)
    outputs_v2/l7_final/draw_summary.csv      counts by stratum
    outputs_v2/l7_final/draw_manifest.json    settings, frame, exclusions, hashes

Usage:
    python scripts/revision/l7_draw_final.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
UNITS = ROOT / "data/labels_v2/units.parquet"
GOLD_IDS = ROOT / "data/labels_v2/gold/gold_unit_ids.txt"
RUNS = ROOT / "data/labels_v2/runs"
GOLD_DRAW_MANIFEST = ROOT / "outputs_v2/l7_gold/draw_manifest.json"
FRESH = ROOT / "data/labels_v2/fresh"
FRESH_MANIFEST = ROOT / "outputs_v2/l7_fresh/draw_manifest.json"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
OUT = ROOT / "data/labels_v2/final"
RECORDS = ROOT / "outputs_v2/l7_final"


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def settings(cfg_all: dict) -> dict:
    """The final validation's settings, only if decided."""
    cfg = cfg_all.get("final_validation") or {}
    if cfg.get("status") != "decided":
        sys.exit("The final validation's settings are not decided. Stopping.")
    return cfg


def draw_final(
    strata: pd.Series, n_random: int, target: float, seed: int
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The gold set's design on a frame (strata: stratum by unit_id): n_random units at random,
    then, per stratum in code order, enough units at random from the rest of the stratum to bring
    its expected number of cases to target. The frame is sorted first, so the draw depends only on
    the set of units and the seed. Returns the drawn units and a summary by stratum."""
    strata = strata.sort_index()
    ids = strata.index.to_numpy()
    if len(ids) < n_random or strata.index.has_duplicates:
        sys.exit(f"Cannot draw {n_random} from a frame of {len(ids)} units. Stopping.")
    rng = np.random.default_rng(seed)
    n_total = len(ids)
    random_ids = set(rng.choice(ids, size=n_random, replace=False))
    pi_r = n_random / n_total
    rows, summary = [], []
    for stratum, grp in strata.groupby(strata, sort=True):
        members = grp.index.to_numpy()
        expected = n_random * len(members) / n_total
        pool = np.array([u for u in members if u not in random_ids])
        k = min(max(0, math.ceil(target - expected)), len(pool))
        picked = set(rng.choice(pool, size=k, replace=False)) if k else set()
        pi_e = k / len(pool) if len(pool) else 0.0
        for u in members:
            if u in random_ids or u in picked:
                rows.append(
                    {
                        "unit_id": u,
                        "sample": "random" if u in random_ids else "enriched",
                        "stratum": stratum,
                        "pi_random": pi_r,
                        "pi_enriched_given_not_random": pi_e,
                        "pi_total": pi_r + (1 - pi_r) * pi_e,
                    }
                )
        summary.append(
            {
                "stratum": stratum,
                "units_in_frame": len(members),
                "expected_from_random": round(expected, 2),
                "random_drawn": int(sum(u in random_ids for u in members)),
                "enriched_drawn": k,
                "pi_enriched_given_not_random": pi_e,
            }
        )
    return pd.DataFrame(rows), pd.DataFrame(summary)


CLEAN_PATHS = ("scripts/revision", "config", "src")
DESIGN_COLUMNS = [
    "unit_id",
    "sample",
    "stratum",
    "pi_random",
    "pi_enriched_given_not_random",
    "pi_total",
]


def require_clean(what: str) -> None:
    """Stop unless every revision script, config file and pipeline module is committed: the draw
    and the scoring load code beyond their own file (review of 27 Nov 2026, before the draw)."""
    if git("status", "--porcelain", "--", *CLEAN_PATHS):
        sys.exit(f"Commit everything under {', '.join(CLEAN_PATHS)} before {what}.")


def module_hashes(names: list[str]) -> dict[str, str]:
    return {n: sha(ROOT / f"scripts/revision/{n}.py") for n in names}


def versions() -> dict[str, str]:
    return {"python": sys.version.split()[0], "numpy": np.__version__, "pandas": pd.__version__}


def shown_units(units: pd.DataFrame, files: list[Path]) -> set[str]:
    """Units whose text appears in a file that showed unit text beside a model label (its 'unit'
    column), matched exactly."""
    shown: set[str] = set()
    for f in files:
        shown |= set(pd.read_csv(f, dtype=str)["unit"].dropna())
    return set(units.loc[units["unit_text"].isin(shown), "unit_id"])


def frame_strata(cfg: dict) -> tuple[pd.Series, dict[str, set[str]], dict]:
    """The frame (every unit not yet used) with its T0 keyword-tally stratum, the excluded sets,
    and the hashes of every input that decides them. The draw and the scoring both call this."""
    if sha(UNITS) != json.loads(GOLD_DRAW_MANIFEST.read_text())["units_table_sha256"]:
        sys.exit("The unit table differs from the one the gold set was drawn from. Stopping.")
    fresh_drawn = json.loads(FRESH_MANIFEST.read_text())["files_sha256"]
    fresh_file = FRESH / "fresh_1000_ids.txt"
    if sha(fresh_file) != fresh_drawn[str(fresh_file.relative_to(ROOT))]:
        sys.exit("fresh_1000_ids.txt differs from the drawn file. Stopping.")
    if cfg["strata"] != "t0_keyword_tally":
        sys.exit("Only the T0 keyword-tally strata are implemented. Stopping.")
    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    shown_files = [ROOT / f for f in cfg["shown_with_labels_files"]]
    pilot, smoke = RUNS / "pilot/units.parquet", RUNS / "smoke/units.parquet"
    excluded = {
        "gold": set(GOLD_IDS.read_text().split()),
        "pilot": set(pd.read_parquet(pilot)["unit_id"]),
        "smoke": set(pd.read_parquet(smoke)["unit_id"]),
        "fresh_1000": set(fresh_file.read_text().split()),
        "shown_with_labels": shown_units(units, shown_files),
    }
    if set(cfg["exclude"]) != set(excluded):
        sys.exit("The exclusions are not the decided ones. Stopping.")
    used = set().union(*excluded.values())
    frame = units.loc[~units["unit_id"].isin(used)]
    tag_unit, family_to_v2 = load("l7_draw_gold").keyword_tagger()
    fam = frame["unit_text"].map(lambda t: tag_unit(t)["family"])
    strata = pd.Series(
        fam.map(lambda f: family_to_v2.get(f, "V23 Unit Not Specified")[:3]).to_numpy(),
        index=frame["unit_id"].to_numpy(),
    )
    inputs = {
        "units_table_sha256": sha(UNITS),
        "units_in_table": len(units),
        "excluded": {k: len(v) for k, v in excluded.items()} | {"union": len(used)},
        "inputs_sha256": {
            str(p.relative_to(ROOT)): sha(p)
            for p in (GOLD_IDS, pilot, smoke, fresh_file, FRESH_MANIFEST, *shown_files)
        },
        "frame": len(frame),
        "frame_ids_sha256": hashlib.sha256(
            "\n".join(sorted(frame["unit_id"])).encode()
        ).hexdigest(),
        "tagger_sha256": sha(ROOT / "scripts/revision/t0_codebook_audit.py"),
    }
    return strata, excluded, inputs


def check_draw(design: pd.DataFrame, expected: pd.DataFrame, excluded: dict[str, set[str]]):
    """Stop unless the drawn table is the one the committed seed and settings draw from the frame,
    in every column, and shares no unit with the excluded sets."""
    used = set().union(*excluded.values())
    if set(design["unit_id"]) & used:
        sys.exit("The drawn set holds units already used. Stopping.")
    a = design[DESIGN_COLUMNS].sort_values("unit_id").reset_index(drop=True)
    b = expected[DESIGN_COLUMNS].sort_values("unit_id").reset_index(drop=True)
    if not a.equals(b):
        sys.exit("The drawn set is not the seeded draw from the frame. Stopping.")


def main() -> None:
    if OUT.exists() or RECORDS.exists():
        sys.exit("The final validation set has been drawn already. It is drawn once.")
    me = Path(__file__).resolve().relative_to(ROOT)
    require_clean("drawing")
    cfg = settings(yaml.safe_load(EVALUATION.read_text())["validation_gate"])
    strata, excluded, inputs = frame_strata(cfg)
    draw, summary = draw_final(
        strata, int(cfg["random_n"]), float(cfg["enriched_expected_per_domain"]), int(cfg["seed"])
    )
    check_draw(draw, draw, excluded)
    OUT.mkdir(parents=True)
    RECORDS.mkdir(parents=True)
    f_draw, f_ids = OUT / "final_draw.parquet", OUT / "final_ids.txt"
    draw.to_parquet(f_draw, index=False)
    f_ids.write_text("\n".join(sorted(draw["unit_id"])) + "\n")
    summary.to_csv(RECORDS / "draw_summary.csv", index=False)
    manifest = {
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "decided_by": "Uday (first author), 27 Nov 2026, before the re-test was scored",
        **inputs,
        "random": int(draw["sample"].eq("random").sum()),
        "enriched": int(draw["sample"].eq("enriched").sum()),
        "total": len(draw),
        "seed": int(cfg["seed"]),
        "settings": cfg,
        "settings_sha256": load("l7_draw_retest").block_sha(cfg),
        "files_sha256": {str(p.relative_to(ROOT)): sha(p) for p in (f_draw, f_ids)},
        "draw_summary_sha256": sha(RECORDS / "draw_summary.csv"),
        "script": str(me),
        "modules_sha256": module_hashes(
            ["l7_draw_final", "l7_draw_gold", "l7_draw_retest", "t0_codebook_audit"]
        ),
        "versions": versions(),
        "evaluation_config_sha256": sha(EVALUATION),
        "commit": git("rev-parse", "HEAD"),
    }
    (RECORDS / "draw_manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    for p in (f_draw, f_ids, RECORDS / "draw_summary.csv", RECORDS / "draw_manifest.json"):
        p.chmod(0o444)
    print(json.dumps({k: manifest[k] for k in ("drawn_at", "frame", "random", "enriched")}))
    print(json.dumps(manifest["excluded"]))
    print(summary.to_string(index=False))


if __name__ == "__main__":
    main()
