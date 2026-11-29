"""Plan step L7d: score the model's final labels against the locked gold set (the first test).

Inputs, each checked:
  the locked gold set      read through l7_lock_gold.locked_gold() (stops if it changed)
  the full run's labels    data/labels_v2/runs/full/final_labels.parquet (sha256 recorded); the
                           run's unit table must be the one the gold set was drawn from
  the agreed gate          config/evaluation_v2.yaml (stops unless the gate's status is agreed)

Gate (Prof. Jiang, 26 Nov 2026): on the 100 random units, at least 90 exact matches of 100 and
unweighted Cohen's kappa of at least 0.85, both met on the point estimates, each reported with its
95% CI (Wilson for agreement; bootstrap for kappa, 2,000 resamples, seed 20261126, units in rater
A's item order, as for the rater figures). A model label of UNRESOLVED, or a blank, is never a
match: it is a category of its own (the retired rule scored a blank as "Other").

Also reported, none of it part of the gate: the 154 enriched units on their own (agreement, kappa,
confusion by code, results by draw stratum); by gold code over all 254 units (support, recall,
precision, with Wilson CIs, and design-weighted with weights 1/pi_total); by how the label was
reached (both passes agreed, adjudicated, unresolved); each pass alone; by confidence; and both
raters' labels as rated against the model.

Written once to outputs_v2/l7_validation/first_test/: validation.json, report.md, by_code.csv,
confusion_random.csv and confusion_enriched.csv (counts), and enriched_cases.csv (the 154 enriched
units with masked text and the model's codes and notes, for refining the instructions if the gate
is missed). No unit-level file is written for the random units: they are not used for refinement.

Usage:
    python scripts/revision/l7_validate.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[2]
FULL = ROOT / "data/labels_v2/runs/full"
DRAW_MANIFEST = ROOT / "outputs_v2/l7_gold/draw_manifest.json"
EVALUATION = ROOT / "config/evaluation_v2.yaml"
OUT = ROOT / "outputs_v2/l7_validation/first_test"
NO_CODE = "UNRESOLVED"
CONF_BANDS = [(0.0, 0.6), (0.6, 0.8), (0.8, 0.9), (0.9, 1.01)]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def model_code(x) -> str:
    """The model's final code, with a blank or missing label as UNRESOLVED, never a domain."""
    s = "" if x is None or (isinstance(x, float) and x != x) else str(x).strip()
    return s if s else NO_CODE


def final_confidence(r) -> float:
    """Confidence of the final label: the adjudicator's when it decided, else the lower of the
    two passes' (both above the adjudication threshold when they agreed)."""
    if r["status"] == "agreed":
        return float(min(r["confidence_1"], r["confidence_2"]))
    return (
        float(r["confidence_adj"]) if r["confidence_adj"] == r["confidence_adj"] else float("nan")
    )


def scored(gold: pd.DataFrame, final: pd.DataFrame) -> pd.DataFrame:
    """One row per gold unit, in rater A's item order: gold and model codes, and match."""
    f = final.set_index("unit_id")
    missing = sorted(set(gold["unit_id"]) - set(f.index))
    if missing:
        sys.exit(f"{len(missing)} gold units have no final label. Stopping.")
    if gold["gold_unresolved"].any():
        sys.exit("A gold unit is unresolved: agree how to score it before scoring. Stopping.")
    s = gold.join(f, on="unit_id")
    s["model_code"] = s["final_code"].map(model_code)
    for c in ("code_1", "code_2"):
        s[c] = s[c].map(model_code)
    s["match"] = s["model_code"].eq(s["gold_code"])
    s["confidence"] = s.apply(final_confidence, axis=1)
    return s.sort_values("item_a").reset_index(drop=True)


def agreement(ag, x: list, y: list) -> dict:
    """Exact agreement with its Wilson interval and kappa with its bootstrap interval, unrounded,
    for two label lists in a fixed order."""
    n = len(x)
    k = int(sum(u == v for u, v in zip(x, y, strict=True)))
    out = {"n": n, "agree": k, "agreement": k / n if n else None}
    if n:
        out["agreement_ci95"] = list(ag.wilson(k, n))
        out["kappa"] = ag.cohen_kappa(x, y)
    if n >= 10:
        out["kappa_ci95"] = list(ag.bootstrap_kappa_ci(x, y, n_boot=2000, seed=ag.BOOT_SEED))
    return out


def gate_result(r: dict, gate: dict) -> dict:
    """Both thresholds on the point estimates; the intervals are reported, not tested. The
    agreement threshold is compared exactly (0.9 * 100 is 90.00000000000001 in floating point)."""
    ok_agree = Fraction(r["agree"], r["n"]) >= Fraction(str(gate["min_agreement"]))
    ok_kappa = r["kappa"] >= gate["min_kappa"]
    return {
        "min_agreement": gate["min_agreement"],
        "min_kappa": gate["min_kappa"],
        "agreement_met": bool(ok_agree),
        "kappa_met": bool(ok_kappa),
        "passed": bool(ok_agree and ok_kappa),
    }


def confusion(s: pd.DataFrame) -> pd.DataFrame:
    c = s.groupby(["gold_code", "model_code"]).size().rename("n").reset_index()
    c["match"] = c["gold_code"].eq(c["model_code"])
    return c.sort_values(["match", "n", "gold_code"], ascending=[True, False, True])


def by_code(ag, s: pd.DataFrame, codes: pd.DataFrame, floor: float) -> pd.DataFrame:
    """Per code, over all gold units: support by sample, recall and precision with Wilson CIs, and
    design-weighted (1/pi_total) estimates for the whole frame."""
    w = 1.0 / s["pi_total"]
    rows = []
    for code, domain in zip(codes["code"], codes["domain"], strict=True):
        g, m = s["gold_code"].eq(code), s["model_code"].eq(code)
        hit = g & m
        n_g, n_m, n_hit = int(g.sum()), int(m.sum()), int(hit.sum())
        rci = ag.wilson(n_hit, n_g) if n_g else (None, None)
        pci = ag.wilson(n_hit, n_m) if n_m else (None, None)
        rows.append(
            {
                "code": code,
                "domain": domain,
                "gold_random": int((g & s["sample"].eq("random")).sum()),
                "gold_enriched": int((g & s["sample"].eq("enriched")).sum()),
                "gold_all": n_g,
                "model_all": n_m,
                "correct": n_hit,
                "recall": n_hit / n_g if n_g else None,
                "recall_lo": rci[0],
                "recall_hi": rci[1],
                "precision": n_hit / n_m if n_m else None,
                "precision_lo": pci[0],
                "precision_hi": pci[1],
                "recall_weighted": float(w[hit].sum() / w[g].sum()) if n_g else None,
                "precision_weighted": float(w[hit].sum() / w[m].sum()) if n_m else None,
                "recall_below_floor": bool(n_g and n_hit / n_g < floor),
            }
        )
    return pd.DataFrame(rows)


def by_group(s: pd.DataFrame, col: str) -> list:
    return [
        {col: k, "n": len(v), "correct": int(v["match"].sum())}
        for k, v in s.groupby(col, sort=True)
    ]


def by_confidence(s: pd.DataFrame) -> list:
    rows = []
    for lo, hi in CONF_BANDS:
        v = s.loc[(s["confidence"] >= lo) & (s["confidence"] < hi)]
        rows.append(
            {
                "band": f"{lo:.1f}–{min(hi, 1.0):.1f}",
                "n": len(v),
                "correct": int(v["match"].sum()),
                "mean_confidence": float(v["confidence"].mean()) if len(v) else None,
            }
        )
    return rows


def git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    ).stdout.strip()


def fmt(rec, r: dict) -> str:
    line = (
        f"{r['agree']}/{r['n']} ({rec.pct(r['agree'], r['n'])}, 95% CI "
        f"{100 * r['agreement_ci95'][0]:.1f}–{100 * r['agreement_ci95'][1]:.1f})"
    )
    if "kappa" in r:
        line += f"; κ {rec.k2(r['kappa'])}"
        if "kappa_ci95" in r:
            line += f" ({rec.kci(r['kappa_ci95'])})"
    return line


def report(res: dict, rec, bc: pd.DataFrame, conf_enr: pd.DataFrame, strata: list) -> str:
    g = res["gate"]
    verdict = "met" if g["passed"] else "missed"
    word = {True: "met", False: "missed"}
    lines = [
        "# First test: model labels against the locked gold set",
        "",
        f"Scored {res['scored_at']} from the gold set locked {res['inputs']['gold_locked_at']}.",
        "",
        f"## Gate (100 random units): {verdict}",
        "",
        f"- Exact matches: {fmt(rec, res['random'])}. Threshold at least "
        f"{round(g['min_agreement'] * 100)} of 100: {word[g['agreement_met']]}.",
        f"- Cohen's κ {rec.k2(res['random']['kappa'])} "
        f"(95% CI {rec.kci(res['random']['kappa_ci95'])}). Threshold at least "
        f"{g['min_kappa']:.2f}: {word[g['kappa_met']]}.",
        "",
        "Thresholds applied to the point estimates; intervals reported, not tested.",
        "",
        "## Enriched units (154), reported separately",
        "",
        f"- Exact matches: {fmt(rec, res['enriched'])}.",
        "",
        "Confused pairs (gold → model, count):",
        "",
    ]
    wrong = conf_enr.loc[~conf_enr["match"]]
    lines += [f"- {r.gold_code} → {r.model_code}: {r.n}" for r in wrong.itertuples()] or ["- none"]
    lines += ["", "By draw stratum (n, correct):", ""]
    lines += [f"- {r['stratum']}: {r['correct']}/{r['n']}" for r in strata]
    lines += [
        "",
        "## Descriptive (not part of the gate)",
        "",
        f"- All 254 units: {fmt(rec, res['all'])}.",
        f"- Pass 1 alone, random 100: {fmt(rec, res['pass1_random'])}.",
        f"- Pass 2 alone, random 100: {fmt(rec, res['pass2_random'])}.",
        f"- Rater A as rated vs model, random 100: {fmt(rec, res['rater_a_vs_model_random'])}.",
        f"- Rater B as rated vs model, random 100: {fmt(rec, res['rater_b_vs_model_random'])}.",
        f"- Model labels UNRESOLVED among the gold units: {res['model_unresolved']}.",
        "",
        "By how the label was reached (all 254; n, correct):",
        "",
    ]
    lines += [f"- {r['status']}: {r['correct']}/{r['n']}" for r in res["by_status_all"]]
    lines += ["", "By final confidence (all 254; n, correct):", ""]
    lines += [f"- {r['band']}: {r['correct']}/{r['n']}" for r in res["by_confidence_all"]]
    low = bc.loc[bc["recall_below_floor"]]
    lines += [
        "",
        f"Codes with recall below {res['domain_recall_floor']:.2f} over all 254 "
        "(correct/gold support; descriptive, small denominators):",
        "",
    ]
    lines += [f"- {r.code} {r.domain}: {r.correct}/{r.gold_all}" for r in low.itertuples()] or [
        "- none"
    ]
    lines += ["", "Files: " + ", ".join(sorted(res["files"])) + ".", ""]
    return "\n".join(lines)


def main() -> None:
    if OUT.exists():
        sys.exit(f"{OUT.relative_to(ROOT)} exists: the first test is scored once.")
    ev = yaml.safe_load(EVALUATION.read_text())
    gate_cfg = ev["validation_gate"]
    if gate_cfg.get("status") != "agreed" or gate_cfg.get("sample") != "random":
        sys.exit("The validation gate is not agreed. Stopping.")
    lk, ag, rec, dg = (
        load("l7_lock_gold"),
        load("l7_rater_agreement"),
        load("l7_gold_record"),
        load("l7_draw_gold"),
    )
    gold = lk.locked_gold()
    lock = json.loads(lk.LOCK_RECORD.read_text())
    run = json.loads((FULL / "manifest.json").read_text())
    drawn = json.loads(DRAW_MANIFEST.read_text())
    if run["units_table_sha256"] != drawn["units_table_sha256"]:
        sys.exit("The full run labeled a different unit table from the one drawn. Stopping.")
    final = pd.read_parquet(FULL / "final_labels.parquet")
    s = scored(gold, final)
    codes = dg.codebook_table()
    rnd, enr = s.loc[s["sample"] == "random"], s.loc[s["sample"] == "enriched"]
    if len(rnd) != 100 or len(enr) != 154:
        sys.exit("The gold set does not hold 100 random and 154 enriched units. Stopping.")

    def pair(sub: pd.DataFrame, left: str, right: str = "gold_code") -> dict:
        return agreement(ag, sub[left].tolist(), sub[right].tolist())

    res = {
        "scored_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "random": pair(rnd, "model_code"),
        "enriched": pair(enr, "model_code"),
        "all": pair(s, "model_code"),
        "pass1_random": pair(rnd, "code_1"),
        "pass2_random": pair(rnd, "code_2"),
        "rater_a_vs_model_random": pair(rnd, "code_a", "model_code"),
        "rater_b_vs_model_random": pair(rnd, "code_b", "model_code"),
        "rater_a_vs_model_all": pair(s, "code_a", "model_code"),
        "rater_b_vs_model_all": pair(s, "code_b", "model_code"),
        "model_unresolved": int(s["model_code"].eq(NO_CODE).sum()),
        "by_status_random": by_group(rnd, "status"),
        "by_status_all": by_group(s, "status"),
        "by_confidence_all": by_confidence(s),
        "by_stratum_enriched": by_group(enr, "stratum"),
        "domain_recall_floor": gate_cfg["domain_recall_floor"],
    }
    res["gate"] = gate_result(res["random"], gate_cfg)
    res["inputs"] = {
        "gold_locked_at": lock["locked_at"],
        "gold_lock_sha256": lock["lock_sha256"],
        "final_labels_sha256": sha(FULL / "final_labels.parquet"),
        "run_manifest_sha256": sha(FULL / "manifest.json"),
        "units_table_sha256": run["units_table_sha256"],
        "evaluation_config_sha256": sha(EVALUATION),
        "evaluation_config_commit": git("log", "-1", "--format=%H", "--", str(EVALUATION)),
    }
    res["bootstrap"] = {"resamples": 2000, "seed": ag.BOOT_SEED, "order": "rater A's item order"}
    res["script"] = {
        "path": "scripts/revision/l7_validate.py",
        "sha256": sha(Path(__file__)),
        "commit": git("rev-parse", "HEAD"),
        "uncommitted": bool(git("status", "--porcelain", "--", "scripts/revision/l7_validate.py")),
    }

    bc = by_code(ag, s, codes, gate_cfg["domain_recall_floor"])
    conf_rnd, conf_enr = confusion(rnd), confusion(enr)
    domain = dict(zip(codes["code"], codes["domain"], strict=True))
    note = enr.apply(lambda r: r["note_adj"] if r["status"] != "agreed" else r["note_1"], axis=1)
    cases = enr.assign(
        affiliation=enr["unit_text"].map(rec.mask),
        gold_domain=enr["gold_code"].map(domain),
        model_domain=enr["model_code"].map(domain).fillna(""),
        model_note=note.map(lambda x: rec.mask(x) if isinstance(x, str) else ""),
    )[
        [
            "unit_id",
            "stratum",
            "affiliation",
            "gold_code",
            "gold_domain",
            "model_code",
            "model_domain",
            "match",
            "status",
            "code_1",
            "code_2",
            "code_adj",
            "confidence",
            "model_note",
            "code_a",
            "code_b",
            "decided",
        ]
    ].sort_values(["match", "gold_code", "unit_id"])

    OUT.mkdir(parents=True)
    files = {
        "by_code.csv": bc,
        "confusion_random.csv": conf_rnd,
        "confusion_enriched.csv": conf_enr,
        "enriched_cases.csv": cases,
    }
    for name, df in files.items():
        df.to_csv(OUT / name, index=False)
    res["files"] = {name: sha(OUT / name) for name in files}
    (OUT / "validation.json").write_text(json.dumps(res, indent=2) + "\n")
    (OUT / "report.md").write_text(report(res, rec, bc, conf_enr, res["by_stratum_enriched"]))
    for p in OUT.iterdir():
        p.chmod(0o444)
    print((OUT / "report.md").read_text())


if __name__ == "__main__":
    main()
