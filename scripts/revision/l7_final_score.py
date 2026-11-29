"""The final validation (Uday, 27 Nov 2026): frozen version 2.1 on the final set, against rater A.

Uday decided on 27 Nov 2026, before the re-test was scored, that the final test and the re-test
are interim and that the final validation is a new set drawn like the gold set (l7_draw_final.py):
100 units at random and about 150 enriched by keyword-tally domain, from every unit not yet used,
labeled by frozen version 2.1 (run final: two Sonnet passes, Opus adjudication) and by rater A by
hand, blind to every model label.

Inputs, each checked:
  the frozen protocol   config/protocol_v2_1.yaml frozen, its lock verifies
  the draw              data/labels_v2/final/ against outputs_v2/l7_final/draw_manifest.json; the
                        settings in force (validation_gate.final_validation) are the ones recorded
                        at the draw
  the run               data/labels_v2/runs_v2_1/final/: manifest hashes are the frozen protocol's,
                        its units file is the drawn final_ids.txt, its final labels cover exactly
                        the drawn units
  the human labels      data/labels_v2/final/rater_A_page.csv (l7_rater_page.py import --set
                        final) against its import record; keys, workbook and page items hash-
                        checked; the workbooks carry the frozen codebook; raters as decided

The human label and the matching rule are those of the fresh tests (l7_fresh_score.py): a unit
marked unresolved with no code counts as a miss; a blank or UNRESOLVED model label never matches.

Gate (validation_gate.final_validation.gate): at least min_exact (90) exact matches among the 100
random units; every random unit counts. Reported with it: the Wilson 95% CI, Cohen's kappa with its
bootstrap 95% CI against 0.85, each pass alone, by how the label was reached, by confidence. The
enriched units are reported separately (agreement, kappa, confusion), and per code over all units
(support by sample, recall and precision with Wilson CIs, design-weighted estimates, and the codes
whose recall is below the descriptive floor of 0.70), as in the first test (l7_validate.py).

The draw is re-derived at scoring from the frame, the exclusions and the committed seed, and must
equal the drawn table; the AI run must be finished (no unit unlabeled or awaiting adjudication);
everything under scripts/revision, config and src must be committed (review of 27 Nov 2026).

Written once to outputs_v2/l7_final/validation/: result.json, report.md, by_code.csv,
confusion_random.csv, confusion_enriched.csv and cases.csv (masked text, human and model codes,
the model's note). Run it only after the human labels are imported, from a committed copy.

Usage:
    python scripts/revision/l7_final_score.py
"""

from __future__ import annotations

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
FINAL = ROOT / "data/labels_v2/final"
RECORDS = ROOT / "outputs_v2/l7_final"
RUN = ROOT / "data/labels_v2/runs_v2_1/final"
PROTOCOL = ROOT / "config/protocol_v2_1.yaml"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
OUT = RECORDS / "validation"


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


FINISHED = {"agreed", "adjudicated", "unresolved"}
MODULES = [
    "l7_final_score",
    "l7_draw_final",
    "l7_draw_gold",
    "l7_draw_retest",
    "l7_fresh_score",
    "l7_validate",
    "l7_rater_agreement",
    "l7_gold_record",
    "l7_rater_page",
    "l5_label",
    "t0_codebook_audit",
]


def run_finished(final: pd.DataFrame, ids: list[str]) -> None:
    """Stop unless the AI run labeled every drawn unit once and finished it: a unit whose batch
    failed or that still waits for adjudication would count as a miss in a one-time score (review
    of 27 Nov 2026, before the draw). A model UNRESOLVED is finished and counts as a miss."""
    if not final["unit_id"].is_unique or set(final["unit_id"]) != set(ids):
        sys.exit("The final run's labels are not the drawn units, once each. Stopping.")
    code = final["final_code"].fillna("").astype(str).str.strip()
    bad = final.loc[~final["status"].isin(FINISHED) | code.eq("") | code.eq("UNCLASSIFIED")]
    if len(bad):
        counts = bad["status"].value_counts().to_dict()
        sys.exit(f"{len(bad)} units of the final run are not finished ({counts}). Stopping.")


def gate_on_random(s: pd.DataFrame, gate: dict, n_random: int, fs) -> dict:
    """The gate counts matches among the random units only, and needs every one of them."""
    r = s.loc[s["sample"].eq("random")]
    return fs.final_gate(int(r["match"].sum()), len(r), int(gate["min_exact"]), n_random)


def report(res: dict, rec, v, bc: pd.DataFrame, conf_r: pd.DataFrame, conf_e: pd.DataFrame) -> str:
    g, r = res["gate"], res["random"]
    verdict = "met" if g["passed"] else "missed"
    k_ok = "met" if r["kappa"] >= res["kappa_reference"] else "not met"
    lines = [
        "# Final validation: frozen version 2.1 on the final set",
        "",
        f"Scored {res['scored_at']}. Human labels (rater A) blind to every model label.",
        "",
        "Drawn like the gold set from every unit not yet used: 100 at random and "
        f"{res['enriched']['n']} enriched by keyword-tally domain. The final test (67/100) and the "
        "re-test (93/100) are interim, as decided before the re-test was scored.",
        "",
        f"## Gate (the {g['n_expected']} random units): {verdict}",
        "",
        f"- Exact matches: {v.fmt(rec, r)}. Threshold at least {g['min_exact']} of "
        f"{g['n_expected']}: {verdict}.",
        f"- Cohen's κ {rec.k2(r['kappa'])} (95% CI {rec.kci(r['kappa_ci95'])}), reported against "
        f"{res['kappa_reference']:.2f}: {k_ok}.",
        f"- Random units with no human label (counted as misses): {res['no_human_label_random']}.",
        "",
        "## Descriptive (not part of the gate)",
        "",
        f"- Enriched units: {v.fmt(rec, res['enriched'])}.",
        f"- All units: {v.fmt(rec, res['all'])}.",
        f"- Pass 1 alone (random): {v.fmt(rec, res['pass1_random'])}.",
        f"- Pass 2 alone (random): {v.fmt(rec, res['pass2_random'])}.",
        f"- Model labels UNRESOLVED: {res['model_unresolved']}.",
        "",
        "By how the model's label was reached, all units (n, correct):",
        "",
    ]
    lines += [f"- {x['status']}: {x['correct']}/{x['n']}" for x in res["by_status"]]
    lines += ["", "By final confidence, all units (n, correct):", ""]
    lines += [f"- {x['band']}: {x['correct']}/{x['n']}" for x in res["by_confidence"]]
    low = bc.loc[bc["recall_below_floor"]]
    lines += [
        "",
        f"Codes with recall below {res['domain_recall_floor']:.2f} over all units (descriptive; "
        "named in the Limitations):",
        "",
    ]
    lines += [f"- {x.code} {x.domain}: {x.correct}/{x.gold_all}" for x in low.itertuples()] or [
        "- none"
    ]
    for title, conf in (("random", conf_r), ("enriched", conf_e)):
        lines += ["", f"Confused pairs, {title} units (human → model, count):", ""]
        wrong = conf.loc[~conf["match"]]
        lines += [f"- {x.gold_code} → {x.model_code}: {x.n}" for x in wrong.itertuples()] or [
            "- none"
        ]
    lines += ["", "Files: " + ", ".join(sorted(res["files"])) + ".", ""]
    return "\n".join(lines)


def main() -> None:
    if OUT.exists():
        sys.exit(f"{OUT.relative_to(ROOT)} exists: the final validation is scored once.")
    me = Path(__file__).resolve().relative_to(ROOT)
    l5, v, fs = load("l5_label"), load("l7_validate"), load("l7_fresh_score")
    ag, rec, dr = load("l7_rater_agreement"), load("l7_gold_record"), load("l7_draw_retest")
    rp, dg, df = load("l7_rater_page"), load("l7_draw_gold"), load("l7_draw_final")
    df.require_clean("scoring")
    cfg = df.settings(yaml.safe_load(EVALUATION.read_text())["validation_gate"])

    drawn = json.loads((RECORDS / "draw_manifest.json").read_text())
    if dr.block_sha(cfg) != drawn["settings_sha256"]:
        sys.exit("The final validation's settings changed after its draw. Stopping.")
    f_draw, f_ids = FINAL / "final_draw.parquet", FINAL / "final_ids.txt"
    for p in (f_draw, f_ids):
        if sha(p) != drawn["files_sha256"][str(p.relative_to(ROOT))]:
            sys.exit(f"{p.name} differs from the drawn file. Stopping.")
    design = pd.read_parquet(f_draw)
    ids = f_ids.read_text().split()
    if sorted(design["unit_id"]) != ids:
        sys.exit("The drawn table and the ID file disagree. Stopping.")
    n_random = int(cfg["random_n"])
    if int(design["sample"].eq("random").sum()) != n_random:
        sys.exit("The draw does not hold the decided number of random units. Stopping.")
    strata, excluded, inputs = df.frame_strata(cfg)
    for k in ("units_table_sha256", "frame_ids_sha256", "inputs_sha256", "tagger_sha256"):
        if inputs[k] != drawn[k]:
            sys.exit(f"The frame's {k} differs from the draw's. Stopping.")
    expected, _ = df.draw_final(
        strata, n_random, float(cfg["enriched_expected_per_domain"]), int(cfg["seed"])
    )
    df.check_draw(design, expected, excluded)

    l5.select_protocol(ROOT / cfg["protocol"])
    protocol = l5.load_protocol_v2(ROOT / cfg["protocol"])
    if protocol.get("status") != "frozen":
        sys.exit("Protocol version 2.1 is not frozen. Stopping.")
    l5.check_frozen(protocol, cfg["run"])
    run = ROOT / "data/labels_v2/runs_v2_1" / cfg["run"]
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest["hashes"] != l5.protocol_hashes(protocol):
        sys.exit("The final run was not labeled with the frozen version 2.1. Stopping.")
    if (manifest.get("units_file") or {}).get("sha256") != sha(f_ids):
        sys.exit("The final run did not label the drawn units. Stopping.")
    final = pd.read_parquet(run / "final_labels.parquet")
    run_finished(final, ids)

    books = json.loads((RECORDS / "workbooks.json").read_text())
    prompt = ROOT / protocol["codebook"]["prompt_text"]
    if books["codebook_prompt_sha256"] != sha(prompt):
        sys.exit("The workbooks were not written with the frozen codebook. Stopping.")
    if [str(r) for r in cfg["raters"]] != books["raters"] or "rater_keys_sha256" not in books:
        sys.exit("The workbooks are not for the decided raters, or lack the keys' hash. Stopping.")
    keys_path = FINAL / "rater_keys.parquet"
    keys = pd.read_parquet(keys_path)
    labels = {}
    for r in books["raters"]:
        csv = FINAL / f"rater_{r}_page.csv"
        record = json.loads((RECORDS / f"rater_{r}_import.json").read_text())
        if record["csv_sha256"] != sha(csv):
            sys.exit(f"rater_{r}_page.csv differs from its import record. Stopping.")
        wb = FINAL / f"rater_{r}.xlsx"
        fs.check_mapping(
            books, sha(keys_path), r, sha(wb), rp.read_items(wb, r)["items_sha256"], record
        )
        page = pd.read_csv(csv, dtype=str, keep_default_na=False)
        labels[r] = fs.rater_labels(keys, page.assign(item=page["item"].astype(int)), r)
    adj_path = FINAL / "adjudicated.csv"
    adjudicated = pd.read_csv(adj_path, dtype=str) if adj_path.exists() else None
    gold = fs.human_gold(labels["A"], labels.get("B"), adjudicated)
    if set(gold["unit_id"]) != set(ids):
        sys.exit("The human labels are not for the drawn units. Stopping.")

    s = gold.merge(design, on="unit_id", how="left", validate="one_to_one")
    s = s.join(final.set_index("unit_id"), on="unit_id")
    s["model_code"] = s["final_code"].map(v.model_code)
    for c in ("code_1", "code_2"):
        s[c] = s[c].map(v.model_code)
    s["match"] = s["model_code"].eq(s["gold_code"])
    s["confidence"] = s.apply(v.final_confidence, axis=1)
    s = s.sort_values("item_a").reset_index(drop=True)
    rnd, enr = s.loc[s["sample"].eq("random")], s.loc[s["sample"].eq("enriched")]

    def pair(sub: pd.DataFrame, left: str = "model_code") -> dict:
        return v.agreement(ag, sub[left].tolist(), sub["gold_code"].tolist())

    gate_cfg = cfg["gate"]
    floor = float(cfg["domain_recall_floor"])
    codes = dg.codebook_table(prompt)
    bc = v.by_code(ag, s, codes, floor)
    res = {
        "scored_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "random": pair(rnd),
        "enriched": pair(enr),
        "all": pair(s),
        "pass1_random": pair(rnd, "code_1"),
        "pass2_random": pair(rnd, "code_2"),
        "no_human_label_random": int(rnd["gold_code"].eq(fs.NO_HUMAN).sum()),
        "no_human_label_all": int(s["gold_code"].eq(fs.NO_HUMAN).sum()),
        "model_unresolved": int(s["model_code"].eq(v.NO_CODE).sum()),
        "decided": s["decided"].value_counts().to_dict(),
        "by_status": v.by_group(s, "status"),
        "by_status_random": v.by_group(rnd, "status"),
        "by_confidence": v.by_confidence(s),
        "by_sample_stratum": v.by_group(s.assign(ss=s["sample"] + " " + s["stratum"]), "ss"),
        "kappa_reference": gate_cfg["report_kappa_against"],
        "domain_recall_floor": floor,
        "codes_below_floor": bc.loc[bc["recall_below_floor"], "code"].tolist(),
    }
    res["gate"] = gate_on_random(s, gate_cfg, n_random, fs)
    res["inputs"] = {
        "protocol": cfg["protocol"],
        "protocol_lock_sha256": sha(l5.LOCK),
        "final_labels_sha256": sha(run / "final_labels.parquet"),
        "run_manifest_sha256": sha(run / "manifest.json"),
        "draw_manifest_sha256": sha(RECORDS / "draw_manifest.json"),
        "workbooks_sha256": books["workbooks_sha256"],
        "rater_keys_sha256": sha(keys_path),
        "rater_csv_sha256": {r: sha(FINAL / f"rater_{r}_page.csv") for r in labels},
        "adjudicated_sha256": sha(adj_path) if adjudicated is not None else None,
        "evaluation_config_sha256": sha(EVALUATION),
    }
    res["bootstrap"] = {"resamples": 2000, "seed": ag.BOOT_SEED, "order": "rater A's item order"}
    res["script"] = {"path": str(me), "sha256": sha(ROOT / me), "commit": git("rev-parse", "HEAD")}
    res["modules_sha256"] = df.module_hashes(MODULES)
    res["versions"] = df.versions()

    conf_r, conf_e = v.confusion(rnd), v.confusion(enr)
    units = pd.read_parquet(ROOT / "data/labels_v2/units.parquet", columns=["unit_id", "unit_text"])
    s = s.merge(units, on="unit_id", how="left", suffixes=("", "_u"))
    note = s.apply(lambda x: x["note_adj"] if x["status"] != "agreed" else x["note_1"], axis=1)
    cols = ["item_a", "unit_id", "sample", "stratum", "affiliation", "gold_code", "decided"]
    cases = s.assign(
        affiliation=s["unit_text"].map(rec.mask),
        model_note=note.map(lambda x: rec.mask(x) if isinstance(x, str) else ""),
    )[
        [*cols, "model_code", "match", "status", "code_1", "code_2", "code_adj", "confidence"]
        + ["model_note"]
    ]

    OUT.mkdir(parents=True)
    bc.to_csv(OUT / "by_code.csv", index=False)
    conf_r.to_csv(OUT / "confusion_random.csv", index=False)
    conf_e.to_csv(OUT / "confusion_enriched.csv", index=False)
    cases.sort_values(["match", "sample", "item_a"]).to_csv(OUT / "cases.csv", index=False)
    names = ("by_code.csv", "confusion_random.csv", "confusion_enriched.csv", "cases.csv")
    res["files"] = {n: sha(OUT / n) for n in names}
    (OUT / "result.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    (OUT / "report.md").write_text(report(res, rec, v, bc, conf_r, conf_e))
    for p in OUT.iterdir():
        p.chmod(0o444)
    print((OUT / "report.md").read_text())


if __name__ == "__main__":
    main()
