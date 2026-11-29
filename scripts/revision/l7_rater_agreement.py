"""Plan step L7c: agreement between the two gold raters, as counts only.

Each rater's labels come from a frozen import (data/labels_v2/gold/rater_<R>_page.csv), checked
against the sha256 in outputs_v2/l7_gold/rater_<R>_import.json, so a change after the freeze
stops the script. The two raters saw the units in different orders;
data/labels_v2/gold/rater_keys.parquet maps each rater's item to its unit.

interim  rater B still labeling: B's page documents saved as files (ArtifactData out_dir), read
         with the import's checks. Prints and logs counts only: no unit, item, code or note, and
         no table by code. One line appended to outputs_v2/l7_gold/interim_agreement_log.jsonl.
final    both raters finished and imported. Overall agreement, and the split the rating history
         calls for (25-26 Nov 2026): the raters talked about the rules when rater B had labeled
         items 1-117 (the interim snapshot, logged at 04:43 UTC on 26 Nov); afterwards B revised
         some of those items and labeled 118-254. An item whose last save is no later than the
         interim's last save is unchanged since the snapshot, so its label is the one B gave
         before the talk. Writes outputs_v2/l7_gold/rater_agreement.json (counts only), and
         rater_agreement_by_code.csv and rater_confusion.csv (counts by code, for the settling).

Usage:
    python scripts/revision/l7_rater_agreement.py interim --b-answers DIR --b-store FILE
    python scripts/revision/l7_rater_agreement.py final [--split-b-item 117]
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.labeling_v2 import bootstrap_kappa_ci, cohen_kappa, wilson  # noqa: E402

GOLD = ROOT / "data/labels_v2/gold"
OUT = ROOT / "outputs_v2/l7_gold"
BOOT_SEED = 20261126
# Rater B's items 1-117 were the ones coded at the interim snapshot: the 117 documents, B-001 to
# B-117, that its listing recorded (outputs_v2/l7_gold/interim_snapshot_documents.json); items
# 118-254 were first labeled after it.
INTERIM_SPLIT_B_ITEM = 117


def rater_page_module():
    spec = importlib.util.spec_from_file_location(
        "l7_rater_page", ROOT / "scripts/revision/l7_rater_page.py"
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def frozen_labels(csv_path: Path, record_path: Path) -> pd.DataFrame:
    """A rater's labels, only if the CSV is byte for byte the one recorded at the freeze."""
    record = json.loads(record_path.read_text())
    digest = hashlib.sha256(csv_path.read_bytes()).hexdigest()
    if digest != record["csv_sha256"]:
        sys.exit(f"{csv_path.name} differs from the frozen import ({record_path.name}). Stopping.")
    return pd.read_csv(csv_path, dtype=str, keep_default_na=False)


def pair_labels(a: pd.DataFrame, b: pd.DataFrame, keys: pd.DataFrame) -> pd.DataFrame:
    """One row per unit coded by both raters: unit_id, and per rater (suffix _a, _b) the item
    number, code, unresolved flag, note and time of last save."""
    keys = keys.assign(item=keys["item"].astype(int))
    sides = []
    for rater, df in (("A", a), ("B", b)):
        k = keys.loc[keys["rater"] == rater, ["item", "unit_id"]]
        d = df.assign(item=df["item"].astype(int))
        for col in ("at", "note"):
            if col not in d:
                d = d.assign(**{col: ""})
        d = d.merge(k, on="item", how="left", validate="one_to_one")
        if d["unit_id"].isna().any():
            sys.exit(f"rater {rater}: an item has no unit in rater_keys. Stopping.")
        d = d.loc[d["code"].astype(str).str.strip().ne("")]
        r = rater.lower()
        cols = ["item", "code", "unresolved", "note", "at"]
        sides.append(d[["unit_id", *cols]].rename(columns={c: f"{c}_{r}" for c in cols}))
    return sides[0].merge(sides[1], on="unit_id", how="inner", validate="one_to_one")


def summarize(pairs: pd.DataFrame, n_units: int, b_coded: int) -> dict:
    """Counts and rates only."""
    stats = agreement_stats(pairs)
    return {"units_in_set": n_units, "b_coded": b_coded, "both_coded": stats.pop("n"), **stats}


def agreement_stats(pairs: pd.DataFrame) -> dict:
    """Agreement, Wilson interval, kappa (bootstrap interval from 10 pairs) and unresolved flags
    for any subset of pairs; counts and rates only."""
    n = len(pairs)
    out: dict = {"n": n}
    if not n:
        return out
    a, b = pairs["code_a"].tolist(), pairs["code_b"].tolist()
    agree = int(sum(x == y for x, y in zip(a, b, strict=True)))
    lo, hi = wilson(agree, n)
    flagged = pairs["unresolved_a"].eq("yes") | pairs["unresolved_b"].eq("yes")
    clear = pairs.loc[~flagged]
    out.update(
        {
            "agree": agree,
            "agreement": round(agree / n, 4),
            "agreement_ci95": [round(lo, 4), round(hi, 4)],
            "kappa": round(cohen_kappa(a, b), 4),
            "flagged_unresolved_by_either": int(flagged.sum()),
            "neither_flagged": len(clear),
            "neither_flagged_agree": int((clear["code_a"] == clear["code_b"]).sum()),
        }
    )
    if n >= 10:
        klo, khi = bootstrap_kappa_ci(a, b, n_boot=2000, seed=BOOT_SEED)
        out["kappa_bootstrap_ci95"] = [round(klo, 4), round(khi, 4)]
    return out


def by_code(pairs: pd.DataFrame, codes: list[str]) -> pd.DataFrame:
    """Per code: how often each rater used it, how often both did, specific agreement
    2*both/(n_a+n_b), and the one-versus-rest kappa."""
    rows = []
    n = len(pairs)
    for c in codes:
        ia, ib = pairs["code_a"].eq(c), pairs["code_b"].eq(c)
        n_a, n_b, both = int(ia.sum()), int(ib.sum()), int((ia & ib).sum())
        po = float((ia == ib).mean()) if n else float("nan")
        pe = (n_a / n) * (n_b / n) + (1 - n_a / n) * (1 - n_b / n) if n else float("nan")
        kappa = (po - pe) / (1 - pe) if n and pe < 1 else float("nan")
        rows.append(
            {
                "code": c,
                "n_a": n_a,
                "n_b": n_b,
                "both": both,
                "specific_agreement": round(2 * both / (n_a + n_b), 4) if n_a + n_b else None,
                "kappa_one_vs_rest": round(kappa, 4) if kappa == kappa else None,
            }
        )
    return pd.DataFrame(rows)


def history_split(
    pairs: pd.DataFrame, split_b_item: int, interim: dict, snapshot_ids: list[str] | None = None
) -> dict:
    """Agreement by rating history, from the interim snapshot (agree count, number coded and
    rater B's last save when it was taken) and, when given, the ids of the answer documents the
    snapshot listed. Each document keeps only its last save time ('at' is overwritten on every
    save), so the times reported here are earliest last saves, not first saves."""
    if interim["both_coded"] != split_b_item:
        sys.exit(
            f"The interim snapshot had {interim['both_coded']} pairs, not items 1-{split_b_item}."
        )
    if snapshot_ids is not None and sorted(snapshot_ids) != [
        f"B-{i:03d}" for i in range(1, split_b_item + 1)
    ]:
        sys.exit(f"The snapshot's documents are not rater B's items 1-{split_b_item}. Stopping.")
    first = pairs.loc[pairs["item_b"] <= split_b_item]
    later = pairs.loc[pairs["item_b"] > split_b_item]
    if len(first) != split_b_item:
        sys.exit(f"Expected {split_b_item} pairs for rater B's items 1-{split_b_item}.")
    if len(later) and not (later["at_b"] > interim["b_last_save"]).all():
        sys.exit(f"An item after {split_b_item} was last saved before the snapshot. Stopping.")
    resaved = first["at_b"] > interim["b_last_save"]
    unchanged, revised = first.loc[~resaved], first.loc[resaved]
    unchanged_agree = int((unchanged["code_a"] == unchanged["code_b"]).sum())
    before = interim["agree"]
    if not 0 <= before - unchanged_agree <= len(revised):
        sys.exit("The snapshot's agreement does not fit the unchanged items. Stopping.")
    out = {
        "b_items_1_to_split": {
            "before_talk": {
                "n": interim["both_coded"],
                "agree": before,
                "agreement": interim["agreement"],
                "agreement_ci95": interim["agreement_ci95"],
                "kappa": interim["kappa"],
                "kappa_bootstrap_ci95": interim.get("kappa_bootstrap_ci95"),
                "source": "interim snapshot, logged in interim_agreement_log.jsonl",
            },
            "now": agreement_stats(first),
            "resaved_after_snapshot": int(resaved.sum()),
            "resaved_agree_before_talk": before - unchanged_agree,
            "resaved_agree_now": int((revised["code_a"] == revised["code_b"]).sum()),
            "unchanged_since_snapshot": agreement_stats(unchanged),
            "resaved_earliest_last_save": min(revised["at_b"]) if len(revised) else "",
        },
        "b_items_after_split": agreement_stats(later),
        "b_items_after_split_earliest_last_save": min(later["at_b"]) if len(later) else "",
    }
    return out


def interim_main(args, page) -> None:
    a = frozen_labels(GOLD / "rater_A_page.csv", OUT / "rater_A_import.json")
    b_doc = page.read_items(GOLD / "rater_B.xlsx", "B")
    page.check_store(args.b_store, b_doc)
    b = page.read_answers(args.b_answers, "B", b_doc["n"])
    keys = pd.read_parquet(GOLD / "rater_keys.parquet")
    pairs = pair_labels(a, b, keys)
    result = summarize(pairs, b_doc["n"], int(b["code"].ne("").sum()))
    ats = sorted(x for x in b["at"] if x)
    result = {
        "computed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "stage": "interim, before discussion; rater B still labeling",
        "a_csv_sha256": json.loads((OUT / "rater_A_import.json").read_text())["csv_sha256"],
        "b_last_save": ats[-1] if ats else "",
        **result,
    }
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "interim_agreement_log.jsonl", "a") as f:
        f.write(json.dumps(result) + "\n")
    print(json.dumps(result, indent=2))


def final_main(args, page) -> None:
    a = frozen_labels(GOLD / "rater_A_page.csv", OUT / "rater_A_import.json")
    b = frozen_labels(GOLD / "rater_B_page.csv", OUT / "rater_B_import.json")
    keys = pd.read_parquet(GOLD / "rater_keys.parquet")
    pairs = pair_labels(a, b, keys)
    n_units = int((keys["rater"] == "A").sum())
    if len(pairs) != n_units:
        sys.exit(f"{len(pairs)} units coded by both raters, expected all {n_units}.")
    interim = json.loads((OUT / "interim_agreement_log.jsonl").read_text().splitlines()[0])
    a_sha = json.loads((OUT / "rater_A_import.json").read_text())["csv_sha256"]
    if interim["a_csv_sha256"] != a_sha:
        sys.exit("Rater A's labels changed after the interim snapshot. Stopping.")
    snapshot = json.loads((OUT / "interim_snapshot_documents.json").read_text())["documents"]
    codes = sorted(page.CODES)
    record = {
        "computed_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "stage": "final ratings, before settling",
        "a_csv_sha256": a_sha,
        "b_csv_sha256": json.loads((OUT / "rater_B_import.json").read_text())["csv_sha256"],
        "overall": agreement_stats(pairs),
        "by_history": history_split(pairs, args.split_b_item, interim, list(snapshot)),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "rater_agreement.json").write_text(json.dumps(record, indent=2) + "\n")
    by_code(pairs, codes).to_csv(OUT / "rater_agreement_by_code.csv", index=False)
    conf = pd.crosstab(pairs["code_a"], pairs["code_b"]).reindex(
        index=codes, columns=codes, fill_value=0
    )
    conf.index.name, conf.columns.name = "rater_A", "rater_B"
    conf.to_csv(OUT / "rater_confusion.csv")
    print(json.dumps(record, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["interim", "final"])
    ap.add_argument("--b-answers", type=Path)
    ap.add_argument("--b-store", type=Path)
    ap.add_argument("--split-b-item", type=int, default=INTERIM_SPLIT_B_ITEM)
    args = ap.parse_args()
    page = rater_page_module()
    if args.command == "interim":
        if not args.b_answers or not args.b_store:
            sys.exit("interim needs --b-answers DIR and --b-store FILE")
        interim_main(args, page)
    else:
        final_main(args, page)


if __name__ == "__main__":
    main()
