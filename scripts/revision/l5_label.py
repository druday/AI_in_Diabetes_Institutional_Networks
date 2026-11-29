"""Plan steps L5-L6: prepare, run, adjudicate and report a labeling run.

A run is a set of units labeled twice (pass1, pass2: different random orders and batches,
separate sessions), then adjudicated where the passes disagree or either is unsure.

    python scripts/revision/l5_label.py prepare --run smoke --n 6     # 6 units, both models
    python scripts/revision/l5_label.py freeze                        # after the smoke test
    python scripts/revision/l5_label.py prepare --run pilot           # 500 non-gold units
    python scripts/revision/l5_label.py run --run pilot --stage pass1 [--dry-run]
    python scripts/revision/l5_label.py run --run pilot --stage pass2
    python scripts/revision/l5_label.py adjudicate-prepare --run pilot
    python scripts/revision/l5_label.py run --run pilot --stage adjudication
    python scripts/revision/l5_label.py report --run pilot
    python scripts/revision/l5_label.py status --run pilot
    python scripts/revision/l5_label.py prepare --run full            # after gate G1

The pilot and the full run need the frozen protocol (Uday, 24 Nov 2026: freeze on 25 Nov at
16:00, after the smoke test, before the pilot); after the freeze every command that prepares or
runs a stage stops if the protocol, a prompt, the unit table or the gold IDs changed.

A later protocol version has its own file, lock, runs folder and reports folder; select it with
--protocol before the command (for example `--protocol config/protocol_v2_1.yaml prepare --run
gold --units-file data/labels_v2/gold/gold_unit_ids.txt`). The lock is the protocol file's name
with .lock.json for .yaml. --units-file labels exactly the units listed (one ID per line).

Runs live in <labeling.runs_dir>/<run>/ (data/labels_v2/runs/ for v2.0); reports go to
<labeling.reports_dir>/l5_<run>/ (outputs_v2/ for v2.0). Every stage can
be stopped (Ctrl-C) and re-run: finished batches are kept. Model calls happen only in `run`
without --dry-run; they need Uday's go-ahead (CLAUDE.md).
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.labeling_v2 import (  # noqa: E402
    StageSpec,
    adjudication_schema,
    batch_items,
    bootstrap_kappa_ci,
    build_command,
    check_auth,
    cohen_kappa,
    label_schema,
    load_protocol_v2,
    lock_problems,
    make_batches,
    needs_adjudication,
    render_adjudication_message,
    render_label_message,
    render_system_prompt,
    requires_frozen,
    run_stage,
    sha256_file,
    sha256_text,
    stage_status,
    wilson,
)

PROTOCOL = ROOT / "config/protocol_v2.yaml"
LOCK = ROOT / "config/protocol_v2.lock.json"


def lock_path(protocol_path: Path) -> Path:
    """config/protocol_v2.yaml -> config/protocol_v2.lock.json; one lock per protocol version."""
    return protocol_path.with_name(protocol_path.stem + ".lock.json")


def select_protocol(path: Path) -> None:
    global PROTOCOL, LOCK
    PROTOCOL = path.resolve()
    LOCK = lock_path(PROTOCOL)


def reports_dir(protocol: dict, run: str) -> Path:
    return ROOT / protocol["labeling"].get("reports_dir", "outputs_v2") / f"l5_{run}"


def run_dir(protocol: dict, run: str) -> Path:
    return ROOT / protocol["labeling"]["runs_dir"] / run


def protocol_hashes(protocol: dict) -> dict:
    return {
        PROTOCOL.name: sha256_file(PROTOCOL),
        "labeler_system_prompt": sha256_text(render_system_prompt(protocol, "labeler")),
        "adjudicator_system_prompt": sha256_text(render_system_prompt(protocol, "adjudicator")),
    }


def frozen_inputs(protocol: dict) -> dict[str, str]:
    """What the freeze locks: the protocol, both rendered prompts, the unit table, the gold IDs."""
    gold = ROOT / protocol["gold"]["dir"] / "gold_unit_ids.txt"
    units = ROOT / protocol["units"]["table"]
    return {
        **protocol_hashes(protocol),
        "units_table": sha256_file(units) if units.exists() else "missing",
        "gold_unit_ids": sha256_file(gold) if gold.exists() else "missing",
    }


def check_frozen(protocol: dict, run: str) -> None:
    """Stop unless the protocol is frozen (for the pilot and the full run) and nothing it locks
    has changed since the freeze (for every run once frozen)."""
    frozen = protocol.get("status") == "frozen"
    if requires_frozen(run) and not frozen:
        sys.exit(
            f"The {run!r} run needs the frozen protocol: run the smoke test, then "
            "`l5_label.py freeze`."
        )
    if frozen:
        locked = json.loads(LOCK.read_text())["hashes"] if LOCK.exists() else None
        changed = lock_problems(locked, frozen_inputs(protocol))
        if changed:
            sys.exit(
                "Changed since the freeze: " + ", ".join(changed) + ". Stopping. A change after "
                "the freeze is a new protocol version (see docs/revision/RUNBOOK_labeling.md)."
            )


def gold_ids(protocol: dict) -> set[str]:
    path = ROOT / protocol["gold"]["dir"] / "gold_unit_ids.txt"
    return set(path.read_text().split()) if path.exists() else set()


def cli_version(protocol: dict) -> str:
    binary = os.environ.get("CLAUDE_BIN") or protocol["labeling"]["cli"]["binary"]
    try:
        p = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
        return (p.stdout or p.stderr).strip()
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return f"unavailable ({e})"


# --------------------------------------------------------------------------------------


def cmd_prepare(args, protocol: dict) -> None:
    rd = run_dir(protocol, args.run)
    if rd.exists() and any(rd.iterdir()):
        sys.exit(f"{rd} already exists; a run is prepared once. Use a new --run name.")
    check_frozen(protocol, args.run)
    units = pd.read_parquet(ROOT / protocol["units"]["table"], columns=["unit_id", "unit_text"])
    gold = gold_ids(protocol)
    if args.units_file:
        wanted = args.units_file.read_text().split()
        if len(set(wanted)) != len(wanted):
            sys.exit(f"{args.units_file} lists a unit more than once. Stopping.")
        chosen = units.set_index("unit_id").reindex(wanted)
        if chosen["unit_text"].isna().any():
            sys.exit(f"{args.units_file} lists units that are not in the unit table. Stopping.")
        chosen = chosen.reset_index()
    elif args.run == "full":
        chosen = units
    else:
        if not gold and not args.allow_no_gold:
            sys.exit("Draw the gold set first (l7_draw_gold.py) so the pilot can exclude it.")
        pool = units[~units["unit_id"].isin(gold)]
        n = args.n or int(protocol["pilot"]["n_units"])
        seed = int(protocol["pilot"]["seed"]) + (0 if args.run == "pilot" else 1000 + len(args.run))
        chosen = pool.sample(n=n, random_state=seed)
    rd.mkdir(parents=True, exist_ok=True)
    chosen.to_parquet(rd / "units.parquet", index=False)
    texts = dict(zip(chosen["unit_id"], chosen["unit_text"], strict=True))
    lab = protocol["labeling"]
    size = args.batch_size or int(lab["labeler"]["batch_size"])
    for stage in ("pass1", "pass2"):
        seed = int(lab["passes"][stage]["seed"])
        for b in make_batches(chosen["unit_id"], seed, size, prefix=f"{stage[-1]}b"):
            items = batch_items(b["unit_ids"], texts)
            path = rd / stage / "batches" / f"{b['batch_id']}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                json.dumps(
                    {"batch_id": b["batch_id"], "stage": stage, "seed": seed, "items": items},
                    ensure_ascii=False,
                    indent=1,
                )
            )
    manifest = {
        "run": args.run,
        "prepared_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "protocol_status": protocol.get("status"),
        "hashes": protocol_hashes(protocol),
        "units": len(chosen),
        "units_table_sha256": sha256_file(ROOT / protocol["units"]["table"]),
        "gold_excluded": len(gold) if args.run != "full" and not args.units_file else 0,
        "gold_units_in_run": int(chosen["unit_id"].isin(gold).sum()),
        "units_file": (
            {
                "path": str(args.units_file.resolve().relative_to(ROOT)),
                "sha256": sha256_file(args.units_file),
            }
            if args.units_file
            else None
        ),
        "batch_size": size,
        "labeler": lab["labeler"],
        "adjudicator": lab["adjudicator"],
        "passes": lab["passes"],
    }
    (rd / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps({k: manifest[k] for k in ("run", "units", "batch_size")}, indent=2))
    for stage in ("pass1", "pass2"):
        print(stage, len(list((rd / stage / "batches").glob("*.json"))), "batches")


def stage_spec(protocol: dict, rd: Path, stage: str) -> StageSpec:
    codes = protocol["codebook"]["codes"]
    if stage in ("pass1", "pass2"):
        return StageSpec(
            stage, "labeler", rd / stage, "labels", render_label_message, label_schema(codes)
        )
    return StageSpec(
        stage,
        "adjudicator",
        rd / stage,
        "decisions",
        render_adjudication_message,
        adjudication_schema(codes),
        require_unresolved=True,
    )


def sign_in_check(args, protocol: dict) -> dict:
    """Before any call: the protocol says the labeling runs on the Claude subscription, so refuse
    a sign-in that would bill an API key or a cloud provider. Records method and plan only."""
    if protocol["labeling"].get("billing") != "subscription":
        return {"checked": False, "reason": "billing is not 'subscription'"}
    if os.environ.get("KEEP_ANTHROPIC_API_KEY") == "1":
        return {"checked": False, "reason": "KEEP_ANTHROPIC_API_KEY=1"}
    if args.skip_auth_check:
        return {"checked": False, "reason": "--skip-auth-check"}
    binary = os.environ.get("CLAUDE_BIN") or protocol["labeling"]["cli"]["binary"]
    auth = check_auth(binary)
    if auth.ok is False:
        sys.exit(
            f"Sign-in check: {auth.reason}. Sign in with your Claude account "
            "(`claude auth login`), check `claude auth status`, then run this again."
        )
    if auth.ok is None:
        print(f"Warning: {auth.reason}. Continuing; `claude auth status` should show claude.ai.")
    else:
        plan = auth.recorded.get("subscriptionType")
        print(f"Sign-in: {auth.reason}" + (f" (plan: {plan})" if plan else ""))
    return {"checked": True, "ok": auth.ok, "reason": auth.reason, **auth.recorded}


def cmd_run(args, protocol: dict) -> None:
    rd = run_dir(protocol, args.run)
    manifest = json.loads((rd / "manifest.json").read_text())
    if not args.dry_run:
        check_frozen(protocol, args.run)
    if requires_frozen(args.run) and manifest["hashes"] != protocol_hashes(protocol):
        sys.exit("The protocol or a prompt changed since this run was prepared. Stopping.")
    if manifest["hashes"] != protocol_hashes(protocol):
        print(
            "Note: protocol or prompts changed since this run was prepared (allowed before "
            "the freeze; recorded in each attempt's prompt hash)."
        )
    spec = stage_spec(protocol, rd, args.stage)
    if not (spec.stage_dir / "batches").exists():
        sys.exit(f"No batches for {args.stage}; prepare it first.")
    role = spec.role
    system_prompt = render_system_prompt(protocol, role)
    if args.dry_run:
        cmd = build_command(protocol, role, system_prompt, spec.schema)
        first = sorted((spec.stage_dir / "batches").glob("*.json"))[0]
        items = json.loads(first.read_text())["items"]
        out = rd / "dry_run"
        out.mkdir(exist_ok=True)
        (out / f"{args.stage}_system_prompt.txt").write_text(system_prompt)
        (out / f"{args.stage}_first_message.txt").write_text(spec.render(items))
        shown = [c if c != system_prompt else "<system prompt>" for c in cmd]
        shown = [c if not c.startswith('{"type"') else "<json schema>" for c in shown]
        (out / f"{args.stage}_command.json").write_text(json.dumps(shown, indent=1))
        print("Command:", " ".join(repr(c) if " " in c or not c else c for c in shown))
        print(
            f"System prompt {len(system_prompt):,} characters; first message "
            f"{len(spec.render(items)):,} characters; written to {out}"
        )
        print("Status:", stage_status(spec.stage_dir))
        return
    auth = sign_in_check(args, protocol)
    version = cli_version(protocol)
    with (spec.stage_dir / "log.jsonl").open("a") as f:
        f.write(
            json.dumps(
                {
                    "event": "run_start",
                    "at": datetime.now(UTC).isoformat(),
                    "cli_version": version,
                    "billing": protocol["labeling"].get("billing"),
                    "auth": auth,
                    "workers": args.workers,
                }
            )
            + "\n"
        )
    print("Claude Code CLI:", version)
    summary = run_stage(
        protocol, spec, workers=args.workers, retry_failed=args.retry_failed, limit=args.limit
    )
    print(json.dumps(summary, indent=2))


def load_stage_labels(stage_dir: Path) -> pd.DataFrame:
    rows = []
    for f in sorted((stage_dir / "labels").glob("*.json")):
        d = json.loads(f.read_text())
        rows.extend(d["records"])
    return pd.DataFrame(rows)


def merged_passes(protocol: dict, rd: Path) -> pd.DataFrame:
    p1 = load_stage_labels(rd / "pass1")
    p2 = load_stage_labels(rd / "pass2")
    units = pd.read_parquet(rd / "units.parquet")
    keep = ["unit_id", "code", "confidence", "note", "batch_id"]
    m = units.merge(p1[keep] if len(p1) else pd.DataFrame(columns=keep), on="unit_id", how="left")
    m = m.merge(
        p2[keep] if len(p2) else pd.DataFrame(columns=keep),
        on="unit_id",
        how="left",
        suffixes=("_1", "_2"),
    )
    return m


def cmd_adjudicate_prepare(args, protocol: dict) -> None:
    rd = run_dir(protocol, args.run)
    m = merged_passes(protocol, rd)
    missing = m["code_1"].isna() | m["code_2"].isna()
    if missing.any() and not args.allow_missing:
        sys.exit(f"{int(missing.sum())} units lack a label from one pass; finish both passes.")
    m = m[~missing]
    thr = float(protocol["labeling"]["adjudicate_if"]["confidence_below"])
    flag = [
        args.include_all or needs_adjudication(a, ca, b, cb, thr)
        for a, ca, b, cb in zip(
            m["code_1"], m["confidence_1"], m["code_2"], m["confidence_2"], strict=True
        )
    ]
    sel = m[flag]
    stage_dir = rd / "adjudication"
    if (stage_dir / "batches").exists():
        sys.exit("Adjudication batches exist already.")
    size = int(protocol["labeling"]["adjudicator"]["batch_size"])
    seed = int(protocol["labeling"]["passes"]["pass2"]["seed"]) + 1
    import random

    rng = random.Random(seed)
    for b in make_batches(sel["unit_id"], seed, size, prefix="ab"):
        rows = sel.set_index("unit_id").loc[b["unit_ids"]]
        items = []
        for i, (uid, r) in enumerate(rows.iterrows(), 1):
            c1 = {"code": r["code_1"], "confidence": float(r["confidence_1"]), "note": r["note_1"]}
            c2 = {"code": r["code_2"], "confidence": float(r["confidence_2"]), "note": r["note_2"]}
            swap = rng.random() < 0.5  # A and B are not pass 1 and pass 2 in a fixed order
            items.append(
                {
                    "id": str(i),
                    "unit_id": uid,
                    "text": r["unit_text"],
                    "candidates": [c2, c1] if swap else [c1, c2],
                    "a_is_pass": 2 if swap else 1,
                }
            )
        path = stage_dir / "batches" / f"{b['batch_id']}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(
                {"batch_id": b["batch_id"], "stage": "adjudication", "items": items},
                ensure_ascii=False,
                indent=1,
            )
        )
    print(
        f"{len(sel)} of {len(m)} units to adjudicate "
        f"({int((m['code_1'] != m['code_2']).sum())} disagreements); "
        f"{len(list((stage_dir / 'batches').glob('*.json')))} batches"
    )


def final_table(protocol: dict, rd: Path) -> pd.DataFrame:
    m = merged_passes(protocol, rd)
    thr = float(protocol["labeling"]["adjudicate_if"]["confidence_below"])
    adj = load_stage_labels(rd / "adjudication") if (rd / "adjudication").exists() else None
    if adj is not None and len(adj):
        adj = adj.rename(
            columns={
                "code": "code_adj",
                "confidence": "confidence_adj",
                "note": "note_adj",
                "unresolved": "unresolved_adj",
            }
        )
        m = m.merge(
            adj[["unit_id", "code_adj", "confidence_adj", "unresolved_adj", "note_adj"]],
            on="unit_id",
            how="left",
        )
    else:
        for c in ("code_adj", "confidence_adj", "unresolved_adj", "note_adj"):
            m[c] = None
    statuses, finals = [], []
    for r in m.itertuples(index=False):
        if pd.isna(r.code_1) or pd.isna(r.code_2):
            statuses.append("unlabeled")
            finals.append("UNCLASSIFIED")
        elif not needs_adjudication(r.code_1, r.confidence_1, r.code_2, r.confidence_2, thr):
            statuses.append("agreed")
            finals.append(r.code_1)
        elif pd.isna(r.code_adj):
            statuses.append("awaiting_adjudication")
            finals.append("UNCLASSIFIED")
        elif bool(r.unresolved_adj):
            statuses.append("unresolved")
            finals.append("UNRESOLVED")
        else:
            statuses.append("adjudicated")
            finals.append(r.code_adj)
    m["status"] = statuses
    m["final_code"] = finals
    return m


def cmd_report(args, protocol: dict) -> None:
    rd = run_dir(protocol, args.run)
    out = reports_dir(protocol, args.run)
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((rd / "manifest.json").read_text())
    n_units = manifest["units"]
    lines = [
        f"# Labeling run `{args.run}`: report",
        "",
        f"Generated {datetime.now(UTC).isoformat(timespec='seconds')} from {rd.relative_to(ROOT)}.",
        f"Units: {n_units}. Batch size: {manifest['batch_size']}. "
        f"Labeler: {manifest['labeler']['model']} (effort {manifest['labeler']['effort']}). "
        f"Adjudicator: {manifest['adjudicator']['model']} "
        f"(effort {manifest['adjudicator']['effort']}).",
        "",
    ]
    metrics: dict = {"run": args.run, "units": n_units}
    att_rows = []
    for stage in ("pass1", "pass2", "adjudication"):
        sd = rd / stage
        if not (sd / "log.jsonl").exists():
            continue
        for line in (sd / "log.jsonl").read_text().splitlines():
            e = json.loads(line)
            if "batch_id" in e:
                att_rows.append({**e, "stage": stage})
    att = pd.DataFrame(att_rows)
    lines += [
        "## Batches and calls",
        "",
        "| Stage | Batches | Done | Failed twice | Pending | Calls | Invalid outputs | "
        "Infra errors | Models used | Median s per batch | Mean cost per batch (USD) |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for stage in ("pass1", "pass2", "adjudication"):
        sd = rd / stage
        if not (sd / "batches").exists():
            continue
        st = stage_status(sd)
        a = att[att["stage"] == stage] if len(att) else att
        ok = a[a["status"] == "ok"] if len(a) else a
        models = (
            sorted({m for ms in a.get("models_used", []) for m in (ms or [])}) if len(a) else []
        )
        med = ok["elapsed_s"].median() if len(ok) else float("nan")
        cost = ok["cost_usd"].dropna().mean() if len(ok) else float("nan")
        row = {
            "batches": len(st),
            "done": sum(v == "done" for v in st.values()),
            "failed": sum(v == "failed" for v in st.values()),
            "pending": sum(v == "pending" for v in st.values()),
            "calls": len(a),
            "invalid": int((a["status"] == "invalid_output").sum()) if len(a) else 0,
            "infra": int((a["status"] == "infra_error").sum()) if len(a) else 0,
            "models": models,
            "median_s": med,
            "mean_cost": cost,
        }
        metrics[stage] = row
        lines.append(
            f"| {stage} | {row['batches']} | {row['done']} | {row['failed']} | "
            f"{row['pending']} | {row['calls']} | {row['invalid']} | {row['infra']} | "
            f"{', '.join(models) or '-'} | {med:.0f} | {cost:.3f} |"
        )
    lines.append("")

    fin = final_table(protocol, rd)
    both = fin.dropna(subset=["code_1", "code_2"])
    if len(both):
        agree = int((both["code_1"] == both["code_2"]).sum())
        lo, hi = wilson(agree, len(both))
        kap = cohen_kappa(both["code_1"].tolist(), both["code_2"].tolist())
        klo, khi = bootstrap_kappa_ci(both["code_1"].tolist(), both["code_2"].tolist())
        low = int(
            (
                both[["confidence_1", "confidence_2"]].min(axis=1)
                < float(protocol["labeling"]["adjudicate_if"]["confidence_below"])
            ).sum()
        )
        metrics["reproducibility"] = {
            "units_both_passes": len(both),
            "agree": agree,
            "agreement": agree / len(both),
            "agreement_ci": [lo, hi],
            "kappa": kap,
            "kappa_ci": [klo, khi],
            "low_confidence_units": low,
        }
        lines += [
            "## Reproducibility between the two passes",
            "",
            f"Units labeled by both passes: {len(both)} of {n_units}.",
            f"Agreement: {agree} ({agree / len(both):.1%}; 95% CI {lo:.1%}-{hi:.1%}). "
            f"Cohen's kappa {kap:.3f} (bootstrap 95% CI {klo:.3f}-{khi:.3f}).",
            f"Units where either pass gave confidence below the threshold: {low}.",
            "",
        ]
        by = []
        for code in protocol["codebook"]["codes"]:
            in1 = both["code_1"] == code
            in2 = both["code_2"] == code
            n_any = int((in1 | in2).sum())
            if n_any:
                by.append(
                    {
                        "code": code,
                        "pass1": int(in1.sum()),
                        "pass2": int(in2.sum()),
                        "both": int((in1 & in2).sum()),
                        "either": n_any,
                        "agreement_within_either": (in1 & in2).sum() / n_any,
                    }
                )
        pd.DataFrame(by).to_csv(out / "agreement_by_code.csv", index=False)
        conf = pd.crosstab(both["code_1"], both["code_2"])
        conf.to_csv(out / "pass1_by_pass2.csv")
        lines += [
            "Agreement by code: `agreement_by_code.csv`; pass 1 by pass 2 table: "
            "`pass1_by_pass2.csv`.",
            "",
        ]
    st = fin["status"].value_counts().to_dict()
    metrics["final_status"] = st
    lines += ["## Final labels", "", "| Status | Units |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in st.items()]
    lines.append("")
    dist = fin["final_code"].value_counts().sort_index()
    lines += ["| Final code | Units |", "| --- | --- |"]
    lines += [f"| {k} | {v} |" for k, v in dist.items()]
    lines.append("")

    # Extrapolation to the full run.
    full_units = len(pd.read_parquet(ROOT / protocol["units"]["table"], columns=["unit_id"]))
    size = manifest["batch_size"]
    if "pass1" in metrics and metrics["pass1"]["done"]:
        per_batch_s = pd.concat(
            [
                att[(att["stage"] == s) & (att["status"] == "ok")]["elapsed_s"]
                for s in ("pass1", "pass2")
            ]
        ).median()
        per_unit_cost = pd.concat(
            [
                att[(att["stage"] == s) & (att["status"] == "ok")]["cost_usd"].dropna()
                / att[(att["stage"] == s) & (att["status"] == "ok")]["n_items"]
                for s in ("pass1", "pass2")
            ]
        ).mean()
        n_batches = 2 * -(-full_units // size)
        workers = int(protocol["labeling"]["concurrency"])
        hours = n_batches * per_batch_s / workers / 3600
        share_adj = len(
            fin[fin["status"].isin(["adjudicated", "unresolved", "awaiting_adjudication"])]
        ) / len(fin)
        adj_cost = att[(att["stage"] == "adjudication") & (att["status"] == "ok")][
            "cost_usd"
        ].dropna().sum() / max(
            1,
            metrics.get("adjudication", {}).get("done", 0)
            * int(protocol["labeling"]["adjudicator"]["batch_size"]),
        )
        metrics["extrapolation"] = {
            "full_units": full_units,
            "label_batches_two_passes": n_batches,
            "median_s_per_batch": per_batch_s,
            "workers": workers,
            "label_hours_at_workers": hours,
            "label_cost_usd": per_unit_cost * full_units * 2,
            "share_needing_adjudication": share_adj,
            "adjudication_cost_usd": adj_cost * share_adj * full_units if adj_cost else None,
        }
        x = metrics["extrapolation"]
        lines += [
            "## Extrapolation to the full run",
            "",
            f"{full_units:,} units, two passes: {n_batches} batches of {size}. "
            f"At the median {per_batch_s:.0f} s a batch and {workers} at a time: about "
            f"{hours:.1f} hours of labeling. Notional cost reported by the CLI: about "
            f"US${x['label_cost_usd']:,.0f} for labeling"
            + (
                f" and US${x['adjudication_cost_usd']:,.0f} for adjudication "
                f"({share_adj:.1%} of units)"
                if x["adjudication_cost_usd"]
                else ""
            )
            + ". On a Claude subscription the cost is usage against its limits, "
            "not a charge.",
            "",
        ]
    (out / "report.md").write_text("\n".join(lines))
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2, default=str))
    fin.to_parquet(rd / "final_labels.parquet", index=False)
    print("\n".join(lines))
    print(f"Wrote {out}/report.md, metrics.json and {rd.relative_to(ROOT)}/final_labels.parquet")


def cmd_status(args, protocol: dict) -> None:
    rd = run_dir(protocol, args.run)
    for stage in ("pass1", "pass2", "adjudication"):
        if (rd / stage / "batches").exists():
            st = stage_status(rd / stage)
            print(
                stage, {k: sum(v == k for v in st.values()) for k in ("done", "failed", "pending")}
            )


def smoke_problems(smoke: Path, protocol: dict) -> list[str]:
    """What differs between the prompts and protocol file the test run used and the ones about to
    be frozen (26 Nov 2026: a refinement run made with an earlier codebook must not count)."""
    manifest = smoke / "manifest.json"
    if not manifest.exists():
        return ["the test run has no manifest"]
    return lock_problems(json.loads(manifest.read_text())["hashes"], protocol_hashes(protocol))


def cmd_freeze(args, protocol: dict) -> None:
    """Freeze the labeling protocol (25 Nov 2026, 16:00: after the smoke test, before the pilot)."""
    text = PROTOCOL.read_text()
    if "status: draft" not in text:
        sys.exit(f"{PROTOCOL.name} is not in draft status.")
    if not (ROOT / protocol["gold"]["dir"] / "gold_unit_ids.txt").exists():
        sys.exit("Draw the gold set first (l7_draw_gold.py): the freeze locks its IDs.")
    smoke = run_dir(protocol, args.smoke_run)
    done = {
        st: dict(Counter(stage_status(smoke / st).values()))
        for st in ("pass1", "pass2", "adjudication")
        if (smoke / st / "batches").exists()
    }
    complete = len(done) == 3 and all(set(v) == {"done"} for v in done.values())
    if not complete and not args.without_smoke:
        sys.exit(
            f"The test run {args.smoke_run!r} has not finished all three stages cleanly "
            f"({done or 'no smoke run'}). Finish it, or pass --without-smoke."
        )
    if not args.without_smoke:
        differ = smoke_problems(smoke, protocol)
        if differ:
            sys.exit(
                f"The test run {args.smoke_run!r} was not made with what is being frozen "
                f"({', '.join(differ)} differ). Run it again with the current prompts."
            )
    text = text.replace("status: draft", "status: frozen", 1)
    text = text.replace("frozen_on: null", f'frozen_on: "{date.today().isoformat()}"', 1)
    PROTOCOL.write_text(text)
    protocol = load_protocol_v2(PROTOCOL)
    lock = {
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "protocol_version": protocol.get("protocol_version"),
        "hashes": frozen_inputs(protocol),
        "cli_version": cli_version(protocol),
        "smoke_test": {"run": args.smoke_run, **done},
    }
    LOCK.write_text(json.dumps(lock, indent=2))
    print(json.dumps(lock, indent=2))
    print("Frozen. Lock written to", LOCK.relative_to(ROOT))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--protocol", type=Path, default=PROTOCOL, help="protocol file (default: version 2.0)"
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--run", required=True)
    p.add_argument("--units-file", type=Path, default=None, help="label exactly these unit IDs")
    p.add_argument("--n", type=int, default=None)
    p.add_argument("--batch-size", type=int, default=None)
    p.add_argument("--allow-no-gold", action="store_true")
    p = sub.add_parser("run")
    p.add_argument("--run", required=True)
    p.add_argument("--stage", required=True, choices=["pass1", "pass2", "adjudication"])
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--limit", type=int, default=None)
    p.add_argument("--retry-failed", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument(
        "--skip-auth-check",
        action="store_true",
        help="skip the subscription sign-in check (only for a fake CLI in testing)",
    )
    p = sub.add_parser("adjudicate-prepare")
    p.add_argument("--run", required=True)
    p.add_argument("--include-all", action="store_true", help="adjudicate every unit (smoke)")
    p.add_argument("--allow-missing", action="store_true")
    for name in ("report", "status"):
        p = sub.add_parser(name)
        p.add_argument("--run", required=True)
    p = sub.add_parser("freeze")
    p.add_argument("--without-smoke", action="store_true", help="freeze without a clean smoke test")
    p.add_argument("--smoke-run", default="smoke", help="the run that tested the command")
    args = ap.parse_args()
    select_protocol(args.protocol)
    protocol = load_protocol_v2(PROTOCOL)
    {
        "prepare": cmd_prepare,
        "run": cmd_run,
        "adjudicate-prepare": cmd_adjudicate_prepare,
        "report": cmd_report,
        "status": cmd_status,
        "freeze": cmd_freeze,
    }[args.cmd](args, protocol)


if __name__ == "__main__":
    main()
