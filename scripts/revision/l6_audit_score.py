"""Plan step L6: score the human audit of adjudicated labels (D4) and write the overrides, once.

Rater A labeled the 200 audit units (l6_draw_audit.py) by hand on the page, blind to every model
label, under the v2.1 codebook (l7_fresh_rater.py workbooks --set audit, l7_rater_page.py items /
import --set audit). This script compares rater A's code with the adjudicated code of each unit
and, where they differ, writes rater A's code to the overrides file that
a_run_v2_1.py --stage audited reads (plan L6: where they differ, the reviewer's label stands). A
unit rater A flagged unresolved still takes rater A's code; the flags are counted. Both rules come
from the settings, which must be decided in full (l6_draw_audit.settings).

Inputs, each checked:
  the draw        re-derived from the run, the exclusions and the seed (l6_draw_audit.derive); it
                  must equal outputs_v2/l6_audit/audit_draw.parquet and audit_ids.txt, and the
                  settings
                  (human_audit_v2_1) must hash to the draw's; the run must be unchanged
  the workbooks   outputs_v2/l6_audit/workbooks.json: set audit, the decided rater and order seed,
                  the frozen codebook, written after the draw; the keys cover the drawn units
  the answers     data/labels_v2/audit_v2_1/rater_A_page.csv against its import record; keys,
                  workbook and page items hash-checked; every answer saved after the workbooks
                  were written; every item has a code
  the page        outputs_v2/l6_audit/page/page_record.json (l6_audit_page.py): the page and its
                  codebook JSON hash-checked, built with the workbooks' frozen codebook; its
                  hashes are copied into results.json

Written once to outputs_v2/l6_audit/score/: results.json (agreement with its Wilson 95% CI,
Cohen's kappa with its bootstrap 95% CI, by route, rater A against each pass, the unresolved
flags), by_code.csv, confusion.csv, cases.csv (no unit text); and the overrides file named in
config/analysis_v2_1.yaml (labels.human_audit.overrides), checked with the analysis's own guard.
The imported answers (rater_A_page.csv) and their import record are made read-only too, and
l7_rater_page.py import --set audit refuses once scoring has run.

Usage:
    python scripts/revision/l6_audit_score.py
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
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.analysis_v2_1 import GuardError, label_codes  # noqa: E402

EVALUATION = ROOT / "config/evaluation_v2.yaml"
ANALYSIS = ROOT / "config/analysis_v2_1.yaml"
AUDIT = ROOT / "data/labels_v2/audit_v2_1"
RECORDS = ROOT / "outputs_v2/l6_audit"
OUT = RECORDS / "score"
RATER = "A"
CODES = {f"V{i:02d}" for i in range(1, 24)}
MODULES = [
    "l6_audit_score",
    "l6_draw_audit",
    "l6_audit_page",
    "l7_draw_final",
    "l7_draw_gold",
    "l7_draw_retest",
    "l7_fresh_rater",
    "l7_fresh_score",
    "l7_rater_page",
    "l7_rater_agreement",
    "l7_validate",
    "l5_label",
    "t0_codebook_audit",
]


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


def overrides_path() -> Path:
    """The overrides file the analysis reads (config/analysis_v2_1.yaml)."""
    cfg = yaml.safe_load(ANALYSIS.read_text())
    return ROOT / cfg["labels"]["human_audit"]["overrides"]


def check_settings(cfg: dict, drawn: dict, dr) -> None:
    """Stop unless the settings in force hash to the ones recorded at the draw."""
    if dr.block_sha(cfg) != drawn.get("settings_sha256"):
        sys.exit("The audit's settings changed after its draw. Stopping.")


def check_derived(now: dict, then: dict) -> None:
    """Stop unless the run, the lock and the exclusions are those of the draw: every hash and
    count re-derived now equals the one recorded then."""
    diff = sorted(k for k in set(now) | set(then) if now.get(k) != then.get(k))
    if diff:
        sys.exit(f"The run or the exclusions changed since the draw ({diff}). Stopping.")


def check_books(books: dict, cfg: dict, drawn_at: str, prompt_sha: str, rp) -> None:
    """Stop unless the workbooks are the audit's: set audit, the decided rater and order seed, the
    decided number of units, the frozen codebook, the keys' hash, written after the draw."""
    if books.get("set") != "audit" or books.get("units") != int(cfg["n"]):
        sys.exit("The workbooks record is not the audit's 200 units. Stopping.")
    if books.get("raters") != [str(r) for r in cfg["raters"]] or "rater_keys_sha256" not in books:
        sys.exit("The workbooks are not for the decided raters, or lack the keys' hash. Stopping.")
    if books.get("seed") != int(cfg["seed_order"]):
        sys.exit("The workbooks were not ordered with the decided seed. Stopping.")
    if books.get("codebook_prompt_sha256") != prompt_sha:
        sys.exit("The workbooks were not written with the frozen codebook. Stopping.")
    written, drawn = rp.saved_at(str(books.get("written_at"))), rp.saved_at(str(drawn_at))
    if written is None or drawn is None or written < drawn:
        sys.exit("The workbooks were not written after the draw. Stopping.")


def check_page(record: dict, page_dir: Path, books: dict, books_sha: str) -> None:
    """Stop unless the page shown to the rater is the one built for these workbooks: its files
    hash to the build record, and it embeds the workbooks' frozen codebook."""
    for name, want in (record.get("files_sha256") or {}).items():
        if not (page_dir / name).exists() or sha(page_dir / name) != want:
            sys.exit(f"The audit page's {name} differs from its build record. Stopping.")
    if set(record.get("files_sha256") or {}) != {"codebook_v2_1.json", "rater_A.html"}:
        sys.exit("The audit page's build record does not list the page and its codebook. Stopping.")
    if record.get("codebook_prompt_sha256") != books.get("codebook_prompt_sha256"):
        sys.exit("The audit page was not built with the workbooks' codebook. Stopping.")
    if record.get("workbooks_record_sha256") != books_sha:
        sys.exit("The audit page was not built for these workbooks. Stopping.")


def check_saved_after(page: pd.DataFrame, written_at: str, rp) -> None:
    """Stop unless every answer was saved after the workbooks were written: the import refuses
    earlier answers, and this re-checks the imported file itself."""
    start = rp.saved_at(str(written_at))
    if start is None:
        sys.exit("The workbooks record has no time with a zone. Stopping.")
    for item, at in zip(page["item"], page["at"], strict=True):
        t = rp.saved_at(str(at or ""))
        if t is None or t < start:
            sys.exit(
                f"Item {item}: saved {at or 'at no time'}, before the audit's workbooks were "
                f"written ({written_at}). Stopping."
            )


def require_codes(a: pd.DataFrame) -> None:
    """Every item needs one of V01-V23: a code is what stands where it differs (plan L6)."""
    blank = a.loc[~a["code_a"].isin(CODES), "item_a"].tolist()
    if blank:
        sys.exit(
            f"Rater A has {len(blank)} items without a code (V01-V23): give each a code, with "
            "Unresolved on where unsure, and import again. Stopping."
        )


def scored(a: pd.DataFrame, design: pd.DataFrame, labels: pd.DataFrame) -> pd.DataFrame:
    """One row per audited unit, in rater A's item order: route, rater A's code and flag, the
    adjudicated code, both passes' codes, and whether rater A matches the adjudicated code."""
    if set(a["unit_id"]) != set(design["unit_id"]) or not a["unit_id"].is_unique:
        sys.exit("Rater A's labels are not for the drawn units, once each. Stopping.")
    lab = labels.set_index("unit_id")
    s = a.merge(design, on="unit_id", how="left", validate="one_to_one")
    if lab.reindex(s["unit_id"])["status"].ne("adjudicated").any():
        sys.exit("An audited unit is not adjudicated in the run. Stopping.")
    s["adjudicated_code"] = s["unit_id"].map(lab["final_code"]).astype(str)
    s["code_1"] = s["unit_id"].map(lab["code_1"]).astype(str)
    s["code_2"] = s["unit_id"].map(lab["code_2"]).astype(str)
    s = s.rename(columns={"item_a": "item", "code_a": "rater_code", "unres_a": "unresolved"})
    s["unresolved"] = s["unresolved"].astype(bool)
    s["match"] = s["rater_code"].eq(s["adjudicated_code"])
    cols = ["item", "unit_id", "route", "rater_code", "adjudicated_code", "match", "unresolved"]
    return s[[*cols, "code_1", "code_2"]].sort_values("item").reset_index(drop=True)


def pair(sub: pd.DataFrame, other: str, v, ag) -> dict:
    """Rater A's code against another code column: n, agree, agreement and percent with the
    Wilson 95% CI, Cohen's kappa with its bootstrap 95% CI (from 10 units), unrounded."""
    out = v.agreement(ag, sub["rater_code"].tolist(), sub[other].tolist())
    if out["n"]:
        out["percent"] = 100 * out["agreement"]
    return out


def results(s: pd.DataFrame, v, ag, routes: tuple[str, ...]) -> dict:
    flagged = s.loc[s["unresolved"]]
    return {
        "n": len(s),
        "adjudicated": pair(s, "adjudicated_code", v, ag),
        "by_route": {r: pair(s.loc[s["route"].eq(r)], "adjudicated_code", v, ag) for r in routes},
        "rater_vs_pass1": pair(s, "code_1", v, ag),
        "rater_vs_pass2": pair(s, "code_2", v, ag),
        "rater_vs_pass_by_route": {
            r: {
                p: pair(s.loc[s["route"].eq(r)], c, v, ag)
                for p, c in (("pass1", "code_1"), ("pass2", "code_2"))
            }
            for r in routes
        },
        "unresolved_flags": len(flagged),
        "unresolved_flags_differing": int((~flagged["match"]).sum()),
        "not_flagged": pair(s.loc[~s["unresolved"]], "adjudicated_code", v, ag),
        "overrides": int((~s["match"]).sum()),
        "overrides_by_route": {r: int((~s["match"] & s["route"].eq(r)).sum()) for r in routes},
    }


def by_code(s: pd.DataFrame) -> pd.DataFrame:
    """By adjudicated code: units, rater A agreeing."""
    g = s.groupby("adjudicated_code")["match"].agg(n="size", agree="sum").reset_index()
    return g.astype({"agree": int}).sort_values("adjudicated_code").reset_index(drop=True)


def confusion(s: pd.DataFrame) -> pd.DataFrame:
    """Rater A's code by adjudicated code, with counts."""
    c = s.groupby(["rater_code", "adjudicated_code"]).size().rename("n").reset_index()
    c["match"] = c["rater_code"].eq(c["adjudicated_code"])
    return c.sort_values(["match", "n", "rater_code"], ascending=[True, False, True])


def cases(s: pd.DataFrame) -> pd.DataFrame:
    cols = ["item", "unit_id", "route", "rater_code", "adjudicated_code", "match", "unresolved"]
    return s[cols].sort_values("item").reset_index(drop=True)


def overrides_table(s: pd.DataFrame) -> pd.DataFrame:
    """Rater A's code for each unit where it differs from the adjudicated code (unit_id, code, as
    a_run_v2_1.py reads it), with the adjudicated code, route and flag beside it."""
    d = s.loc[~s["match"]]
    return (
        pd.DataFrame(
            {
                "unit_id": d["unit_id"].astype(str),
                "code": d["rater_code"].astype(str),
                "adjudicated_code": d["adjudicated_code"].astype(str),
                "route": d["route"].astype(str),
                "rater_unresolved": d["unresolved"].astype(bool),
                "source": "human_audit_v2_1 rater A",
            }
        )
        .sort_values("unit_id")
        .reset_index(drop=True)
    )


def check_overrides(labels: pd.DataFrame, overrides: pd.DataFrame) -> None:
    """Stop unless the analysis's own guard (analysis_v2_1.label_codes, which a_run_v2_1.py
    --stage audited applies) accepts the overrides and they change exactly their own units."""
    try:
        before = label_codes(labels[["unit_id", "final_code", "status"]])
        after = label_codes(labels[["unit_id", "final_code", "status"]], overrides)
    except GuardError as e:
        sys.exit(f"The analysis would refuse the overrides: {e} Stopping.")
    changed = set(after.index[after.ne(before)])
    if changed != set(overrides["unit_id"]):
        sys.exit("The overrides do not change exactly the units where rater A differs. Stopping.")


def main() -> None:
    f_over = overrides_path()
    if OUT.exists() or f_over.exists():
        sys.exit("The human audit has been scored already. It is scored once.")
    here = Path(__file__).resolve()
    da, df, dr = load("l6_draw_audit"), load("l7_draw_final"), load("l7_draw_retest")
    fs, rp, v = load("l7_fresh_score"), load("l7_rater_page"), load("l7_validate")
    ag, l5 = load("l7_rater_agreement"), load("l5_label")
    df.require_clean("scoring")
    cfg = da.settings(yaml.safe_load(EVALUATION.read_text()))
    boot = cfg.get("bootstrap") or {}
    if (boot.get("resamples"), boot.get("seed")) != (2000, ag.BOOT_SEED):
        sys.exit("The bootstrap settings are not the ones the agreement helper uses. Stopping.")

    drawn = json.loads((RECORDS / "draw_manifest.json").read_text())
    check_settings(cfg, drawn, dr)
    f_draw, f_ids = RECORDS / "audit_draw.parquet", AUDIT / "audit_ids.txt"
    for p in (f_draw, f_ids):
        if sha(p) != drawn["files_sha256"][str(p.relative_to(ROOT))]:
            sys.exit(f"{p.name} differs from the drawn file. Stopping.")
    design = pd.read_parquet(f_draw)
    ids = f_ids.read_text().split()
    if sorted(design["unit_id"]) != ids or len(ids) != int(cfg["n"]):
        sys.exit("The drawn table and the ID file disagree. Stopping.")
    d = da.derive(cfg)
    check_derived(d["record"], drawn["derived"])
    da.check_draw(design, d["expected"], d["excluded"])
    labels = d["labels"]

    protocol = l5.load_protocol_v2(ROOT / cfg["protocol"])
    prompt = ROOT / protocol["codebook"]["prompt_text"]
    books = json.loads((RECORDS / "workbooks.json").read_text())
    check_books(books, cfg, drawn["drawn_at"], sha(prompt), rp)
    page_dir = RECORDS / "page"
    if not (page_dir / "page_record.json").exists():
        sys.exit("The audit page's build record is missing (l6_audit_page.py). Stopping.")
    page_record = json.loads((page_dir / "page_record.json").read_text())
    check_page(page_record, page_dir, books, sha(RECORDS / "workbooks.json"))
    keys_path = AUDIT / "rater_keys.parquet"
    keys = pd.read_parquet(keys_path)
    if sorted(keys.loc[keys["rater"].eq(RATER), "unit_id"]) != ids:
        sys.exit("The rater keys are not the drawn units. Stopping.")
    csv = AUDIT / f"rater_{RATER}_page.csv"
    record = json.loads((RECORDS / f"rater_{RATER}_import.json").read_text())
    if record["csv_sha256"] != sha(csv):
        sys.exit(f"rater_{RATER}_page.csv differs from its import record. Stopping.")
    wb = AUDIT / f"rater_{RATER}.xlsx"
    fs.check_mapping(
        books, sha(keys_path), RATER, sha(wb), rp.read_items(wb, RATER)["items_sha256"], record
    )
    page = pd.read_csv(csv, dtype=str, keep_default_na=False)
    page = page.assign(item=page["item"].astype(int))
    a = fs.rater_labels(keys, page, RATER)
    require_codes(a)
    check_saved_after(page, books["written_at"], rp)

    s = scored(a, design, labels)
    res = {"scored_at": datetime.now(UTC).isoformat(timespec="seconds")}
    res |= results(s, v, ag, da.ROUTES)
    res["pool"] = {k: drawn["derived"][k] for k in ("adjudicated", "pool", "pool_by_route")}
    res["unresolved_in_run_not_audited"] = drawn["derived"]["unresolved_not_in_pool"]
    res["rules"] = {
        "override": cfg["override_rule"],
        "unresolved_flag": cfg["unresolved_flag_rule"],
    }
    res["bootstrap"] = {"resamples": 2000, "seed": ag.BOOT_SEED, "order": "rater A's item order"}
    overrides = overrides_table(s)
    check_overrides(labels, overrides)
    res["inputs"] = {
        "draw_manifest_sha256": sha(RECORDS / "draw_manifest.json"),
        "final_labels_sha256": drawn["derived"]["final_labels_sha256"],
        "run_manifest_sha256": drawn["derived"]["run_manifest_sha256"],
        "workbooks_sha256": books["workbooks_sha256"],
        "rater_keys_sha256": sha(keys_path),
        "rater_csv_sha256": sha(csv),
        "import_record_sha256": sha(RECORDS / f"rater_{RATER}_import.json"),
        "page_record_sha256": sha(page_dir / "page_record.json"),
        "page_files_sha256": page_record["files_sha256"],
        "page_sources_sha256": page_record["sources_sha256"],
        "evaluation_config_sha256": sha(EVALUATION),
        "analysis_config_sha256": sha(ANALYSIS),
    }
    res["script"] = {
        "path": str(here.relative_to(here.parents[2])),
        "sha256": sha(here),
        "commit": git("rev-parse", "HEAD"),
    }
    res["modules_sha256"] = df.module_hashes(MODULES)
    res["versions"] = df.versions()

    OUT.mkdir(parents=True)
    by_code(s).to_csv(OUT / "by_code.csv", index=False)
    confusion(s).to_csv(OUT / "confusion.csv", index=False)
    cases(s).to_csv(OUT / "cases.csv", index=False)
    f_over.parent.mkdir(parents=True, exist_ok=True)
    overrides.to_parquet(f_over, index=False)
    res["files"] = {n: sha(OUT / n) for n in ("by_code.csv", "confusion.csv", "cases.csv")}
    res["files"][str(f_over.relative_to(ROOT))] = sha(f_over)
    (OUT / "results.json").write_text(json.dumps(res, indent=2, default=str) + "\n")
    # the answers as scored stay as scored: the import refuses after this, and its files lock
    for p in (*OUT.iterdir(), f_over, csv, RECORDS / f"rater_{RATER}_import.json"):
        p.chmod(0o444)
    o = res["adjudicated"]
    print(
        json.dumps(
            {
                "n": o["n"],
                "agree": o["agree"],
                "kappa": round(o["kappa"], 4),
                "overrides": res["overrides"],
                "unresolved_flags": res["unresolved_flags"],
            }
        )
    )


if __name__ == "__main__":
    main()
