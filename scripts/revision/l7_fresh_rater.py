"""Human gold labels for the fresh 100 (Uday, 26 Nov 2026), under the frozen codebook v2.1.

workbooks  writes one rating workbook per rater for the 100 units drawn by l7_draw_fresh.py
           (data/labels_v2/fresh/rater_<R>.xlsx; same layout as the gold workbooks, so
           l7_rater_page.py --set fresh reads them), each in its own seeded order, with the codes
           and the decision rules of the frozen version 2.1 codebook: the rules the model is given.
           Unit IDs and orders go to data/labels_v2/fresh/rater_keys.parquet. Stops unless version
           2.1 is frozen and its lock still verifies, so the raters see exactly the frozen rules.
           No model label is read or shown. Counts and hashes only are printed.
codebook   writes the page's embedded codebook JSON (codes and rules of v2.1) to --out.
--set fresh2  the second fresh sample, the re-test (l7_draw_retest.py, 26 Nov 2026): workbooks in
           data/labels_v2/fresh2/, records in outputs_v2/l7_fresh2/, the rater order seed from
           config/evaluation_v2.yaml (validation_gate.retest.seed_order).
--set final   the final validation set (l7_draw_final.py, 27 Nov 2026): data/labels_v2/final/,
           outputs_v2/l7_final/, seed and raters from validation_gate.final_validation. Random and
           enriched units are mixed in one order; no stratum is shown.
--set audit   the human audit of adjudicated labels (l6_draw_audit.py, plan L6, 27 Nov 2026):
           data/labels_v2/audit_v2_1/, outputs_v2/l6_audit/, seed and raters from the top-level
           human_audit_v2_1 block. No route, code or confidence of the run is shown. Refuses
           unless the settings hash to the draw's (outputs_v2/l6_audit/draw_manifest.json) and
           everything under scripts/revision, config and src is committed.
The drawn IDs are checked against their draw manifest before a workbook is written.

Usage:
    python scripts/revision/l7_fresh_rater.py workbooks [--raters A,B] [--set fresh2|final|audit]
    python scripts/revision/l7_fresh_rater.py codebook --out PATH
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
FRESH = ROOT / "data/labels_v2/fresh"
MANIFESTS = ROOT / "outputs_v2/l7_fresh"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
SEED = 20261202
SETS = {
    "fresh": {
        "dir": FRESH,
        "records": MANIFESTS,
        "ids": "fresh_100_ids.txt",
        "purpose": "Fresh sample",
        "time": "about an hour in all",
    },
    "fresh2": {
        "dir": ROOT / "data/labels_v2/fresh2",
        "records": ROOT / "outputs_v2/l7_fresh2",
        "ids": "fresh2_100_ids.txt",
        "purpose": "Second fresh sample",
        "time": "about an hour in all",
        "config": "retest",
        "sample": "fresh2_100",
    },
    "final": {
        "dir": ROOT / "data/labels_v2/final",
        "records": ROOT / "outputs_v2/l7_final",
        "ids": "final_ids.txt",
        "purpose": "Final validation",
        "time": "about two hours in all",
        "config": "final_validation",
        "sample": None,
    },
    "audit": {
        "dir": ROOT / "data/labels_v2/audit_v2_1",
        "records": ROOT / "outputs_v2/l6_audit",
        "ids": "audit_ids.txt",
        "purpose": "Label audit",
        "time": "about an hour and forty minutes in all",
        "config": "human_audit_v2_1",
        "top_level": True,
        "sample": None,
    },
}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def frozen_codebook() -> Path:
    """The v2.1 codebook prompt, only if version 2.1 is frozen and nothing it locks changed."""
    l5 = load("l5_label")
    l5.select_protocol(PROTOCOL)
    protocol = l5.load_protocol_v2(PROTOCOL)
    if protocol.get("status") != "frozen":
        sys.exit("Protocol version 2.1 is not frozen. Freeze it before the workbooks go out.")
    l5.check_frozen(protocol, "fresh")
    return ROOT / protocol["codebook"]["prompt_text"]


def set_config(name: str) -> dict:
    """The decided settings of a set after the first fresh sample (the re-test's, the final
    validation's, the human audit's), from the evaluation config committed before its draw. The
    audit's block is a top-level key; the others sit under validation_gate."""
    s = SETS[name]
    ev = yaml.safe_load(EVALUATION.read_text())
    section = ev if s.get("top_level") else ev["validation_gate"]
    cfg = section.get(s["config"]) or {}
    if cfg.get("status") != "decided" or (s["sample"] and cfg.get("sample") != s["sample"]):
        sys.exit(f"The settings of set {name} are not decided. Stopping.")
    return cfg


def set_seed(name: str) -> int:
    """The rater order seed of a set: the first fresh sample's is fixed here; a later set's is
    the one committed in the evaluation config before its draw."""
    return SEED if name == "fresh" else int(set_config(name)["seed_order"])


def set_raters(name: str, asked: str | None) -> list[str]:
    """The raters of a set: as asked for the first fresh sample (A,B unless --raters); the
    decided ones for a later set, so a workbook written once is never for the wrong raters."""
    if name == "fresh":
        raters = (asked or "A,B").split(",")
    else:
        raters = [str(r) for r in set_config(name)["raters"]]
        if asked and asked.split(",") != raters:
            sys.exit(f"The raters of set {name} are {','.join(raters)}, as decided. Stopping.")
    if not set(raters) <= {"A", "B"} or len(set(raters)) != len(raters):
        sys.exit("--raters takes A, B or A,B.")
    return raters


def drawn_ids(s: dict) -> list[str]:
    """The set's drawn unit IDs, only if the file is the one its draw manifest records."""
    f = s["dir"] / s["ids"]
    drawn = json.loads((s["records"] / "draw_manifest.json").read_text())
    if hashlib.sha256(f.read_bytes()).hexdigest() != drawn["files_sha256"].get(
        str(f.relative_to(ROOT))
    ):
        sys.exit(f"{f.name} differs from the drawn file. Stopping.")
    return f.read_text().split()


def check_audit_settings(s: dict) -> None:
    """For the audit: stop unless the settings in force hash to the ones recorded at its draw
    (a seed or rater edited after the draw would otherwise surface only at scoring, after the
    rating), and unless the code and config are committed."""
    dr, df = load("l7_draw_retest"), load("l7_draw_final")
    drawn = json.loads((s["records"] / "draw_manifest.json").read_text())
    if dr.block_sha(set_config("audit")) != drawn.get("settings_sha256"):
        sys.exit("The audit's settings changed after its draw. Stopping.")
    df.require_clean("writing the audit's workbooks")


def rater_orders(unit_ids: list[str], raters: list[str], seed: int = SEED) -> pd.DataFrame:
    """Each rater's own random order of the same units: item, unit_id, rater."""
    keys = []
    for i, r in enumerate(raters):
        order = pd.Series(unit_ids).sample(frac=1, random_state=seed + i).tolist()
        keys.append(
            pd.DataFrame({"item": np.arange(1, len(order) + 1), "unit_id": order, "rater": r})
        )
    return pd.concat(keys, ignore_index=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["workbooks", "codebook"])
    ap.add_argument("--raters", help="A, B or A,B (default A,B; the re-test's are decided)")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--set", default="fresh", choices=sorted(SETS))
    args = ap.parse_args()
    dg = load("l7_draw_gold")
    prompt = frozen_codebook()
    codes = dg.codebook_table(prompt)
    rules = dg.codebook_rules(prompt)
    if args.command == "codebook":
        if not args.out:
            sys.exit("codebook needs --out PATH")
        args.out.write_text(
            json.dumps({"codes": codes.to_dict("records"), "rules": rules}, ensure_ascii=False)
        )
        print(f"codebook v2.1: {len(codes)} codes, {len(rules)} rule lines -> {args.out}")
        return
    raters = set_raters(args.set, args.raters)
    s = SETS[args.set]
    folder, records, seed = s["dir"], s["records"], set_seed(args.set)
    keys_path = folder / "rater_keys.parquet"
    if keys_path.exists() or any((folder / f"rater_{r}.xlsx").exists() for r in ("A", "B")):
        sys.exit("The workbooks of this set exist already; they are written once.")
    ids = drawn_ids(s)
    if args.set == "audit":
        check_audit_settings(s)
    units = pd.read_parquet(ROOT / "data/labels_v2/units.parquet", columns=["unit_id", "unit_text"])
    text = units.set_index("unit_id")["unit_text"]
    keys = rater_orders(ids, raters, seed)
    made = {}
    for r in raters:
        k = keys.loc[keys["rater"] == r].copy()
        k["unit_text"] = k["unit_id"].map(text)
        if k["unit_text"].isna().any():
            sys.exit(f"A unit of set {args.set} is missing from the unit table. Stopping.")
        path = folder / f"rater_{r}.xlsx"
        dg.write_sheet(
            path,
            k[["item", "unit_text"]],
            codes,
            r,
            rules=rules,
            version="2.1",
            purpose=s["purpose"],
            time_needed=s["time"],
        )
        made[r] = hashlib.sha256(path.read_bytes()).hexdigest()
    keys.to_parquet(keys_path, index=False)
    records.mkdir(parents=True, exist_ok=True)
    record = {
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "set": args.set,
        "units": len(ids),
        "raters": raters,
        "seed": seed,
        "codebook_prompt": str(prompt.relative_to(ROOT)),
        "codebook_prompt_sha256": hashlib.sha256(prompt.read_bytes()).hexdigest(),
        "workbooks_sha256": made,
        "rater_keys_sha256": hashlib.sha256(keys_path.read_bytes()).hexdigest(),
    }
    (records / "workbooks.json").write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({k: record[k] for k in ("units", "raters", "codebook_prompt_sha256")}))


if __name__ == "__main__":
    main()
