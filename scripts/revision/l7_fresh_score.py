"""The final test (Uday, 26 Nov 2026): frozen version 2.1 on the fresh 100, against human labels.

Uday (first author, the decision maker) decided after the first test: refine the codebook on the
gold set (version 2.1), freeze it, label a fresh random 1,000 units with it (two Sonnet passes,
Opus adjudication), and label 100 of those 1,000, drawn at random, by hand without seeing any
model label. If the model's final label matches the human label on at least 90 of the 100, the
protocol is final.

Inputs, each checked:
  the frozen protocol      config/protocol_v2_1.yaml must be frozen and its lock must verify
  the fresh run            data/labels_v2/runs_v2_1/fresh/: its manifest's hashes must be the
                           frozen protocol's, its units file must be the drawn 1,000
                           (outputs_v2/l7_fresh/draw_manifest.json), and it must have labeled
                           exactly those 1,000
  the human labels         data/labels_v2/fresh/rater_<R>_page.csv (l7_rater_page.py import --set
                           fresh), each checked against its import record; item to unit through
                           rater_keys.parquet; the workbooks must carry the frozen codebook
  the gate                 config/evaluation_v2.yaml, validation_gate.final_gate

The human label of a unit: rater A's code when only A rated. When B rated too, the code both
gave, or else the code in data/labels_v2/fresh/adjudicated.csv (unit_id, gold_code), which must
cover every unit they differ on. A unit marked unresolved with no code has no human label: it
counts as a miss, since the gate counts matches among the 100 drawn units. Every item must carry a
code or the unresolved mark, or scoring stops (the rating is not finished). A blank or UNRESOLVED
model label is never a match.

Gate: at least final_gate.min_exact (90) matches among the 100. Reported with it, not part of
it: the Wilson 95% CI of the agreement; Cohen's kappa with its bootstrap 95% CI (2,000 resamples,
seed 20261126, units in rater A's item order) against 0.85, the kappa threshold of the first test;
each pass alone; by how the label was reached; by confidence; the confusion by code; and, over all
1,000 units, how the labels were reached.

Written once to outputs_v2/l7_fresh/final_test/: result.json, report.md, confusion.csv and
cases.csv (the 100 with masked text, human and model codes, and the model's note). Run it only
after the human labels are imported, and only from a committed copy of this script.

--set fresh2 scores the re-test (Uday, 26 Nov 2026, after the final test missed): the second
fresh 100 (l7_draw_retest.py), drawn from the 900 fresh units outside the fresh 100 and labeled in
the same run, against the human labels in data/labels_v2/fresh2/, with the gate in
validation_gate.retest; written once to outputs_v2/l7_fresh2/final_test/. The scoring is the same.

Usage:
    python scripts/revision/l7_fresh_score.py [--set fresh2]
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

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
FRESH = ROOT / "data/labels_v2/fresh"
MANIFESTS = ROOT / "outputs_v2/l7_fresh"
RUN = ROOT / "data/labels_v2/runs_v2_1/fresh"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
NO_HUMAN = "NO_HUMAN_LABEL"
SETS = {
    "fresh": {
        "dir": FRESH,
        "records": MANIFESTS,
        "ids": "fresh_100_ids.txt",
        "gate": "final_gate",
        "sample": "fresh_100",
        "title": "Final test: frozen version 2.1 on the fresh 100",
        "note": "",
    },
    "fresh2": {
        "dir": ROOT / "data/labels_v2/fresh2",
        "records": ROOT / "outputs_v2/l7_fresh2",
        "ids": "fresh2_100_ids.txt",
        "gate": "retest",
        "sample": "fresh2_100",
        "title": "Re-test: frozen version 2.1 on a second fresh 100",
        "note": (
            "Drawn from the 900 fresh units outside the fresh 100 after the final test missed "
            "(67/100). Rater A had seen the final test's 33 misses and the rules behind them, "
            "and no unit of this sample, before rating."
        ),
    },
}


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


def rater_labels(keys: pd.DataFrame, page: pd.DataFrame, rater: str) -> pd.DataFrame:
    """One rater's labels by unit: unit_id, item_<r>, code_<r>, unresolved_<r>."""
    k = keys.loc[keys["rater"] == rater, ["item", "unit_id"]]
    p = page.assign(
        code=page["code"].fillna("").astype(str).str.strip(),
        unresolved=page["unresolved"].fillna("").astype(str).str.strip().eq("yes"),
    )
    if len(p) != len(k) or set(p["item"]) != set(k["item"]):
        sys.exit(f"Rater {rater}'s answers do not cover the items of the workbook. Stopping.")
    unfinished = p.loc[p["code"].eq("") & ~p["unresolved"], "item"].tolist()
    if unfinished:
        sys.exit(
            f"Rater {rater} has {len(unfinished)} items with neither a code nor the unresolved "
            "mark: the rating is not finished. Stopping."
        )
    r = rater.lower()
    m = k.merge(p[["item", "code", "unresolved"]], on="item", how="left")
    return m.rename(columns={"item": f"item_{r}", "code": f"code_{r}", "unresolved": f"unres_{r}"})


def human_gold(
    a: pd.DataFrame, b: pd.DataFrame | None = None, adjudicated: pd.DataFrame | None = None
) -> pd.DataFrame:
    """The human label of each unit (unit_id, gold_code, decided) from rater A alone, or from A
    and B with the adjudicated codes for the units they differ on. No code means no human
    label (NO_HUMAN), which never matches a model label."""
    if b is None:
        g = a.copy()
        g["gold_code"] = g["code_a"].where(g["code_a"].ne(""), NO_HUMAN)
        g["decided"] = g["code_a"].ne("").map({True: "rater A", False: "unresolved"})
        return g
    g = a.merge(b, on="unit_id", how="outer", validate="one_to_one")
    if g[["item_a", "item_b"]].isna().any().any():
        sys.exit("Raters A and B did not label the same units. Stopping.")
    same = g["code_a"].ne("") & g["code_a"].eq(g["code_b"])
    adj = (
        adjudicated.set_index("unit_id")["gold_code"].fillna("").astype(str).str.strip()
        if adjudicated is not None
        else pd.Series(dtype=str)
    )
    need = sorted(set(g.loc[~same, "unit_id"]) - set(adj.index))
    if need:
        sys.exit(f"{len(need)} units where A and B differ have no adjudicated code. Stopping.")
    code = g["code_a"].where(same, g["unit_id"].map(adj))
    g["gold_code"] = code.where(code.ne(""), NO_HUMAN)
    g["decided"] = "A and B agreed"
    g.loc[~same, "decided"] = "adjudicated"
    g.loc[g["gold_code"].eq(NO_HUMAN), "decided"] = "unresolved"
    return g


def final_gate(agree: int, n: int, min_exact: int, n_expected: int = 100) -> dict:
    """At least min_exact matches among the n_expected drawn units; every drawn unit counts."""
    return {
        "min_exact": min_exact,
        "n_expected": n_expected,
        "n": n,
        "agree": agree,
        "passed": bool(n == n_expected and agree >= min_exact),
    }


def gate_settings(gate_cfg: dict, name: str) -> dict:
    """The decided gate of a set: the final test's (final_gate) or the re-test's (retest)."""
    s = SETS[name]
    cfg = gate_cfg.get(s["gate"]) or {}
    decided = (gate_cfg.get("fresh_sample") if name == "fresh" else cfg) or {}
    if decided.get("status") != "decided" or cfg.get("sample") != s["sample"]:
        sys.exit("The gate of this test is not decided. Stopping.")
    return cfg


def sample_ids(ids_1000: list[str], ids_100: list[str], used: list[str] | None = None) -> None:
    """Stop unless the human-labeled 100 lie inside the labeled 1,000 and, for the re-test, share
    no unit with the fresh 100 already used."""
    if len(set(ids_100)) != len(ids_100) or not set(ids_100) <= set(ids_1000):
        sys.exit("The sample is not a set of units inside the fresh 1,000. Stopping.")
    if used is not None and set(ids_100) & set(used):
        sys.exit("The re-test sample shares units with the fresh 100. Stopping.")


def check_retest(
    cfg: dict,
    final_gate_cfg: dict,
    drawn_set: dict,
    ids_1000: list[str],
    first_100: list[str],
    ids_100: list[str],
    dr,
) -> None:
    """Stop unless the re-test is what was fixed before its draw: the settings recorded at the
    draw, the final test's gate, and the 100 the committed seed draws from the 900, in order
    (review of 26 Nov 2026, before the draw)."""
    if dr.block_sha(cfg) != drawn_set.get("retest_sha256"):
        sys.exit("The re-test's settings changed after its draw. Stopping.")
    same = ("min_exact", "report_kappa_against")
    if any(cfg[k] != final_gate_cfg[k] for k in same):
        sys.exit("The re-test's gate is not the final test's. Stopping.")
    seeded = dr.draw(dr.retest_pool(ids_1000, first_100), int(cfg["n_gold"]), int(cfg["seed_gold"]))
    if seeded != ids_100:
        sys.exit("The re-test sample is not the seeded draw from the 900. Stopping.")


def check_mapping(books: dict, keys_sha: str, rater: str, wb_sha: str, wb_items: str, rec: dict):
    """Stop unless each answer can be joined to its unit as it was given: the keys and the
    workbook are the ones written, and the page served the workbook's items."""
    if books.get("rater_keys_sha256") not in (None, keys_sha):
        sys.exit("rater_keys.parquet differs from the one written with the workbooks. Stopping.")
    if books["workbooks_sha256"][rater] != wb_sha:
        sys.exit(f"rater_{rater}.xlsx differs from the workbook written. Stopping.")
    if rec["items_sha256"] != wb_items:
        sys.exit(f"Rater {rater}'s page items are not the workbook's items. Stopping.")


def report(res: dict, rec, v, conf: pd.DataFrame) -> str:
    g, r = res["gate"], res["fresh_100"]
    verdict = "met" if g["passed"] else "missed"
    k_ok = "met" if r["kappa"] >= res["kappa_reference"] else "not met"
    lines = [
        f"# {res['title']}",
        "",
        f"Scored {res['scored_at']}. Human labels blind to every model label of these units.",
        "",
        *([res["note"], ""] if res.get("note") else []),
        f"## Gate: {verdict}",
        "",
        f"- Exact matches: {v.fmt(rec, r)}. Threshold at least {g['min_exact']} of "
        f"{g['n_expected']}: {verdict}.",
        f"- Cohen's κ {rec.k2(r['kappa'])} (95% CI {rec.kci(r['kappa_ci95'])}), reported against "
        f"{res['kappa_reference']:.2f}, the first test's threshold: {k_ok}.",
        f"- Units with no human label (counted as misses): {res['no_human_label']}.",
        "",
        "## Descriptive (not part of the gate)",
        "",
        f"- Pass 1 alone: {v.fmt(rec, res['pass1'])}.",
        f"- Pass 2 alone: {v.fmt(rec, res['pass2'])}.",
        f"- Model labels UNRESOLVED among the 100: {res['model_unresolved_100']}.",
    ]
    if "rater_a_vs_b" in res:
        lines.append(f"- Rater A vs rater B as rated: {v.fmt(rec, res['rater_a_vs_b'])}.")
    lines += ["", "By how the model's label was reached (n, correct):", ""]
    lines += [f"- {x['status']}: {x['correct']}/{x['n']}" for x in res["by_status"]]
    lines += ["", "By final confidence (n, correct):", ""]
    lines += [f"- {x['band']}: {x['correct']}/{x['n']}" for x in res["by_confidence"]]
    lines += ["", "Confused pairs (human → model, count):", ""]
    wrong = conf.loc[~conf["match"]]
    lines += [f"- {x.gold_code} → {x.model_code}: {x.n}" for x in wrong.itertuples()] or ["- none"]
    run = res["run_1000"]
    lines += [
        "",
        f"All {run['units']} fresh units: "
        + ", ".join(f"{k} {n}" for k, n in run["by_status"].items())
        + f"; model UNRESOLVED {run['model_unresolved']}.",
        "",
        "Files: " + ", ".join(sorted(res["files"])) + ".",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--set", default="fresh", choices=sorted(SETS))
    args = ap.parse_args()
    st = SETS[args.set]
    folder, records = st["dir"], st["records"]
    out = records / "final_test"
    if out.exists():
        sys.exit(f"{out.relative_to(ROOT)} exists: this test is scored once.")
    me = Path(__file__).resolve().relative_to(ROOT)
    if git("status", "--porcelain", "--", str(me), str(EVALUATION.relative_to(ROOT))):
        sys.exit("Commit this script and the evaluation config before scoring.")
    l5, v = load("l5_label"), load("l7_validate")
    ag, rec = load("l7_rater_agreement"), load("l7_gold_record")
    gate_cfg = yaml.safe_load(EVALUATION.read_text())["validation_gate"]
    cfg = gate_settings(gate_cfg, args.set)

    l5.select_protocol(PROTOCOL)
    protocol = l5.load_protocol_v2(PROTOCOL)
    if protocol.get("status") != "frozen":
        sys.exit("Protocol version 2.1 is not frozen. Stopping.")
    l5.check_frozen(protocol, "fresh")
    manifest = json.loads((RUN / "manifest.json").read_text())
    if manifest["hashes"] != l5.protocol_hashes(protocol):
        sys.exit("The fresh run was not labeled with the frozen version 2.1. Stopping.")
    drawn = json.loads((MANIFESTS / "draw_manifest.json").read_text())
    ids_1000 = FRESH / "fresh_1000_ids.txt"
    first_100 = FRESH / "fresh_100_ids.txt"
    for p in (ids_1000, first_100):
        if sha(p) != drawn["files_sha256"][str(p.relative_to(ROOT))]:
            sys.exit(f"{p.name} differs from the drawn file. Stopping.")
    ids_100 = folder / st["ids"]
    if args.set != "fresh":
        drawn_set = json.loads((records / "draw_manifest.json").read_text())
        if sha(ids_100) != drawn_set["files_sha256"][str(ids_100.relative_to(ROOT))]:
            sys.exit(f"{ids_100.name} differs from the drawn file. Stopping.")
    sample_ids(
        ids_1000.read_text().split(),
        ids_100.read_text().split(),
        None if args.set == "fresh" else first_100.read_text().split(),
    )
    if args.set != "fresh":
        check_retest(
            cfg,
            gate_cfg["final_gate"],
            drawn_set,
            ids_1000.read_text().split(),
            first_100.read_text().split(),
            ids_100.read_text().split(),
            load("l7_draw_retest"),
        )
    if (manifest.get("units_file") or {}).get("sha256") != sha(ids_1000):
        sys.exit("The fresh run did not label the drawn 1,000. Stopping.")
    final = pd.read_parquet(RUN / "final_labels.parquet")
    if set(final["unit_id"]) != set(ids_1000.read_text().split()):
        sys.exit("The fresh run's final labels are not the drawn 1,000. Stopping.")

    books = json.loads((records / "workbooks.json").read_text())
    prompt = ROOT / protocol["codebook"]["prompt_text"]
    if books["codebook_prompt_sha256"] != sha(prompt):
        sys.exit("The workbooks were not written with the frozen codebook. Stopping.")
    if args.set != "fresh":
        if "rater_keys_sha256" not in books:
            sys.exit("The workbooks record has no hash of rater_keys.parquet. Stopping.")
        if [str(r) for r in cfg["raters"]] != books["raters"]:
            sys.exit("The workbooks are not for the re-test's decided raters. Stopping.")
    rp = load("l7_rater_page")
    keys_path = folder / "rater_keys.parquet"
    keys = pd.read_parquet(keys_path)
    labels = {}
    for r in books["raters"]:
        csv = folder / f"rater_{r}_page.csv"
        record = json.loads((records / f"rater_{r}_import.json").read_text())
        wb = folder / f"rater_{r}.xlsx"
        check_mapping(
            books, sha(keys_path), r, sha(wb), rp.read_items(wb, r)["items_sha256"], record
        )
        if record["csv_sha256"] != sha(csv):
            sys.exit(f"rater_{r}_page.csv differs from its import record. Stopping.")
        page = pd.read_csv(csv, dtype=str, keep_default_na=False)
        labels[r] = rater_labels(keys, page.assign(item=page["item"].astype(int)), r)
    adj_path = folder / "adjudicated.csv"
    adjudicated = pd.read_csv(adj_path, dtype=str) if adj_path.exists() else None
    gold = human_gold(labels["A"], labels.get("B"), adjudicated)
    if set(gold["unit_id"]) != set(ids_100.read_text().split()):
        sys.exit("The human labels are not for the drawn 100. Stopping.")

    s = gold.join(final.set_index("unit_id"), on="unit_id")
    s["model_code"] = s["final_code"].map(v.model_code)
    for c in ("code_1", "code_2"):
        s[c] = s[c].map(v.model_code)
    s["match"] = s["model_code"].eq(s["gold_code"])
    s["confidence"] = s.apply(v.final_confidence, axis=1)
    s = s.sort_values("item_a").reset_index(drop=True)

    def pair(left: str, right: str = "gold_code", sub: pd.DataFrame = s) -> dict:
        return v.agreement(ag, sub[left].tolist(), sub[right].tolist())

    res = {
        "scored_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "set": args.set,
        "title": st["title"],
        "note": st["note"],
        "fresh_100": pair("model_code"),
        "pass1": pair("code_1"),
        "pass2": pair("code_2"),
        "no_human_label": int(s["gold_code"].eq(NO_HUMAN).sum()),
        "model_unresolved_100": int(s["model_code"].eq(v.NO_CODE).sum()),
        "decided": s["decided"].value_counts().to_dict(),
        "by_status": v.by_group(s, "status"),
        "by_confidence": v.by_confidence(s),
        "kappa_reference": cfg["report_kappa_against"],
        "run_1000": {
            "units": len(final),
            "by_status": final["status"].value_counts().sort_index().to_dict(),
            "model_unresolved": int(final["final_code"].map(v.model_code).eq(v.NO_CODE).sum()),
        },
    }
    if "B" in labels:
        both = s.loc[s["code_a"].ne("") & s["code_b"].ne("")]
        res["rater_a_vs_b"] = pair("code_a", "code_b", both)
    res["gate"] = final_gate(res["fresh_100"]["agree"], res["fresh_100"]["n"], cfg["min_exact"])
    res["inputs"] = {
        "protocol": str(PROTOCOL.relative_to(ROOT)),
        "protocol_lock_sha256": sha(l5.LOCK),
        "final_labels_sha256": sha(RUN / "final_labels.parquet"),
        "run_manifest_sha256": sha(RUN / "manifest.json"),
        "draw_manifest_sha256": sha(MANIFESTS / "draw_manifest.json"),
        "set_draw_manifest_sha256": sha(records / "draw_manifest.json"),
        "workbooks_sha256": books["workbooks_sha256"],
        "rater_keys_sha256": sha(keys_path),
        "rater_csv_sha256": {r: sha(folder / f"rater_{r}_page.csv") for r in labels},
        "adjudicated_sha256": sha(adj_path) if adjudicated is not None else None,
        "evaluation_config_sha256": sha(EVALUATION),
    }
    res["bootstrap"] = {"resamples": 2000, "seed": ag.BOOT_SEED, "order": "rater A's item order"}
    res["script"] = {"path": str(me), "sha256": sha(ROOT / me), "commit": git("rev-parse", "HEAD")}

    conf = v.confusion(s)
    units = pd.read_parquet(ROOT / "data/labels_v2/units.parquet", columns=["unit_id", "unit_text"])
    s = s.merge(units, on="unit_id", how="left", suffixes=("", "_u"))
    note = s.apply(lambda x: x["note_adj"] if x["status"] != "agreed" else x["note_1"], axis=1)
    cols = ["item_a", "unit_id", "affiliation", "gold_code", "decided", "model_code", "match"]
    cases = s.assign(
        affiliation=s["unit_text"].map(rec.mask),
        model_note=note.map(lambda x: rec.mask(x) if isinstance(x, str) else ""),
    )[[*cols, "status", "code_1", "code_2", "code_adj", "confidence", "model_note"]]

    out.mkdir(parents=True)
    conf.to_csv(out / "confusion.csv", index=False)
    cases.sort_values(["match", "item_a"]).to_csv(out / "cases.csv", index=False)
    res["files"] = {n: sha(out / n) for n in ("confusion.csv", "cases.csv")}
    (out / "result.json").write_text(json.dumps(res, indent=2) + "\n")
    (out / "report.md").write_text(report(res, rec, v, conf))
    for p in out.iterdir():
        p.chmod(0o444)
    print((out / "report.md").read_text())


if __name__ == "__main__":
    main()
