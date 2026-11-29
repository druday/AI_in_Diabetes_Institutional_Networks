"""Plan step L7c: the units the two gold raters settle together, for the settlement page.

The raters settle every unit they disagree on. Two more groups go to the settling with them:
units where they agree but either rater marked the text unresolved (the gold set records
unresolved units, so the settling decides), and units where they agree and rater B saved her
label again after the raters' talk about the rules on 25-26 Nov 2026, whether or not the code
changed (advice of the 26 Nov review: those agreements are not independent, so they are
confirmed jointly). Each unit
is in one group, in that order of priority; a re-saved unit in another group carries the tag
"resaved". A third reviewer (Prof. Jiang) then reviews every settled decision.

No model label is used or shown. The page document holds the affiliation text and both raters'
labels; the unit IDs stay in data/labels_v2/gold/settlement_keys.parquet. The script prints
counts only.

Usage:
    python scripts/revision/l7_settlement.py build --out PATH
    python scripts/revision/l7_settlement.py import --docs DIR
build   writes PATH, the page's store document gold/settlement: {kind, n, counts, rule_choices,
        items_sha256, built_from, items: [{item, section, tags, text, a, b, reviewer_order}]},
        and data/labels_v2/gold/settlement_keys.parquet (item -> unit_id). Deterministic; it
        stops if the keys file exists with other content.
import  reads DIR, the page's documents saved as files by ArtifactData (out_dir): gold/
        settlement.json, settlement/S-<item>.json and review/S-<item>.json. It stops unless the
        stored items hash to a fresh build and the rule list is the one the page showed, and
        stops on a review written by the account that recorded decisions. It writes
        data/labels_v2/gold/settlement_page.csv (with who recorded and who reviewed, as ids)
        and outputs_v2/l7_gold/settlement_import.json (counts only).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "data/labels_v2/gold"
OUT = ROOT / "outputs_v2/l7_gold"
SEED = 20261127
SECTIONS = ["disagree", "flagged", "resaved"]
# The rule that decides the settled code, recorded with a decision when the raters choose to
# (optional). The numbered rules are the codebook's decision rules
# (config/prompts/codebook_v2_prompt.md).
RULE_CHOICES = [
    {"id": "R1", "label": "1. Company first"},
    {"id": "R2", "label": "2. One affiliation"},
    {"id": "R3", "label": "3. Most specific unit"},
    {"id": "R4", "label": "4. First-named field"},
    {"id": "R5", "label": "5. Organization only"},
    {"id": "R6", "label": "6. Named boundaries"},
    {"id": "R7", "label": "7. No information"},
    {"id": "READ", "label": "Reading the text"},
    {"id": "GAP", "label": "No rule decides (codebook gap)"},
    {"id": "SLIP", "label": "A rater's slip (the rules were clear)"},
]
RULE_IDS = {r["id"] for r in RULE_CHOICES}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def canonical_sha(items: list) -> str:
    """Independent of key order: the page's store returns a document's keys in its own order."""
    return hashlib.sha256(
        json.dumps(items, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode()
    ).hexdigest()


def select_units(pairs: pd.DataFrame, split_b_item: int, b_last_save: str) -> pd.DataFrame:
    """The units to settle, each with its section and tags."""
    p = pairs.copy()
    disagree = p["code_a"] != p["code_b"]
    flagged = p["unresolved_a"].eq("yes") | p["unresolved_b"].eq("yes")
    resaved = (p["item_b"] <= split_b_item) & (p["at_b"] > b_last_save)
    p["section"] = np.select(
        [disagree, flagged, resaved], ["disagree", "flagged", "resaved"], default=""
    )
    p["tags"] = [
        ["resaved"] if r and s != "resaved" else []
        for r, s in zip(resaved, p["section"], strict=True)
    ]
    return p.loc[p["section"].ne("")].reset_index(drop=True)


def build_doc(chosen: pd.DataFrame, text_by_unit: dict, built_from: dict, seed: int = SEED):
    """The page document and the item -> unit key, in a seeded random order within sections."""
    rng = np.random.default_rng(seed)
    parts = []
    for s in SECTIONS:
        grp = chosen.loc[chosen["section"] == s].sort_values("unit_id")
        parts.append(grp.iloc[rng.permutation(len(grp))])
    ordered = pd.concat(parts).reset_index(drop=True)
    flips = rng.integers(0, 2, size=len(ordered))
    items, keys = [], []
    for i, (r, flip) in enumerate(zip(ordered.itertuples(index=False), flips, strict=True), 1):
        items.append(
            {
                "item": i,
                "section": r.section,
                "tags": list(r.tags),
                "text": text_by_unit[r.unit_id],
                "a": {"code": r.code_a, "unresolved": r.unresolved_a == "yes", "note": r.note_a},
                "b": {"code": r.code_b, "unresolved": r.unresolved_b == "yes", "note": r.note_b},
                # The reviewer sees the two raters' codes unnamed, in this order.
                "reviewer_order": "ba" if flip else "ab",
            }
        )
        keys.append({"item": i, "unit_id": r.unit_id, "section": r.section})
    counts = {s: int((ordered["section"] == s).sum()) for s in SECTIONS}
    doc = {
        "kind": "settlement",
        "n": len(items),
        "counts": counts,
        "rule_choices": RULE_CHOICES,
        "items_sha256": canonical_sha(items),
        "built_from": built_from,
        "items": items,
    }
    return doc, pd.DataFrame(keys)


def build(args_out: Path | None = None) -> tuple[dict, pd.DataFrame]:
    ag, page = load("l7_rater_agreement"), load("l7_rater_page")
    a = ag.frozen_labels(GOLD / "rater_A_page.csv", OUT / "rater_A_import.json")
    b = ag.frozen_labels(GOLD / "rater_B_page.csv", OUT / "rater_B_import.json")
    keys = pd.read_parquet(GOLD / "rater_keys.parquet")
    pairs = ag.pair_labels(a, b, keys)
    if len(pairs) != int((keys["rater"] == "A").sum()):
        sys.exit("Not every unit is coded by both raters. Stopping.")
    interim = json.loads((OUT / "interim_agreement_log.jsonl").read_text().splitlines()[0])
    a_record = json.loads((OUT / "rater_A_import.json").read_text())
    if interim["both_coded"] != ag.INTERIM_SPLIT_B_ITEM:
        sys.exit("The interim snapshot does not cover rater B's items 1-117. Stopping.")
    if interim["a_csv_sha256"] != a_record["csv_sha256"]:
        sys.exit("Rater A's labels changed after the interim snapshot. Stopping.")
    chosen = select_units(pairs, ag.INTERIM_SPLIT_B_ITEM, interim["b_last_save"])
    a_doc = page.read_items(GOLD / "rater_A.xlsx", "A")
    if a_doc["items_sha256"] != a_record["items_sha256"]:
        sys.exit("rater_A.xlsx no longer holds the items rater A labeled. Stopping.")
    a_keys = keys.loc[keys["rater"] == "A"].set_index("item")["unit_id"]
    text_by_unit = {a_keys[it["item"]]: it["text"] for it in a_doc["items"]}
    built_from = {
        "a_csv_sha256": a_record["csv_sha256"],
        "b_csv_sha256": json.loads((OUT / "rater_B_import.json").read_text())["csv_sha256"],
        "a_items_sha256": a_doc["items_sha256"],
    }
    return build_doc(chosen, text_by_unit, built_from)


def write_keys(key: pd.DataFrame, path: Path) -> None:
    if path.exists():
        old = pd.read_parquet(path)
        if not old.equals(key):
            sys.exit(f"{path.name} exists with other content: the settlement set is built once.")
        return
    key.to_parquet(path, index=False)


def read_docs(folder: Path, collection: str, n: int, required: bool = False) -> dict[int, dict]:
    """The page's documents of one collection, by item; ids are S-<item, 3 digits>. ArtifactData
    writes no folder for an empty collection, so a missing folder means no documents; a required
    collection then stops the import, so a wrong --docs path cannot pass as 'nothing settled'."""
    if not (folder / collection).is_dir():
        if required:
            sys.exit(f"No {collection}/ folder in {folder}: save the page's {collection} first.")
        print(f"note: no {collection}/ folder in {folder}; treating it as empty")
        return {}
    out = {}
    for f in sorted((folder / collection).glob("*.json")):
        d = json.loads(f.read_text())
        m = re.fullmatch(r"S-(\d{3})", f.stem)
        if not m or d.get("item") != int(m.group(1)) or not 1 <= d["item"] <= n:
            sys.exit(f"{collection}/{f.name}: not a document for an item 1..{n}")
        out[d["item"]] = d
    return out


def check_settlement(d: dict, codes: set) -> None:
    if d.get("code") not in codes:
        sys.exit(f"settlement S-{d['item']:03d}: code {d.get('code')!r} is not one of V01-V23")
    # The rule is optional (Uday, 26 Nov 2026): blank, or one of the listed choices.
    if d.get("rule") not in RULE_IDS | {""}:
        sys.exit(f"settlement S-{d['item']:03d}: rule {d.get('rule')!r} is not a listed choice")
    if not isinstance(d.get("unresolved"), bool) or not isinstance(d.get("history", []), list):
        sys.exit(f"settlement S-{d['item']:03d}: malformed document")


def check_review(d: dict, codes: set) -> None:
    v = d.get("verdict")
    if v not in ("agree", "disagree"):
        sys.exit(f"review S-{d['item']:03d}: verdict {v!r}")
    if v == "disagree" and d.get("code") not in codes:
        sys.exit(f"review S-{d['item']:03d}: a disagreement needs a code from V01-V23")


def check_stored(stored: dict, doc: dict) -> None:
    """The page's unit set must be a fresh build's, with the rule list the page showed."""
    if (
        canonical_sha(stored.get("items")) != doc["items_sha256"]
        or stored.get("items_sha256") != doc["items_sha256"]
    ):
        sys.exit("The page's settlement items are not a fresh build's items. Stopping.")
    if canonical_sha(stored.get("rule_choices")) != canonical_sha(doc["rule_choices"]):
        sys.exit("The page's rule list is not the script's RULE_CHOICES. Stopping.")


def check_reviewers(settled: dict, reviewed: dict) -> None:
    """A review must not come from the account that recorded the decisions (the owner)."""
    recorders = {d.get("by") for d in settled.values() if d.get("by")}
    for d in reviewed.values():
        if d.get("by") and d["by"] in recorders:
            sys.exit(f"review S-{d['item']:03d} was written by the account that records decisions.")


def import_rows(doc: dict, key: pd.DataFrame, settled: dict, reviewed: dict) -> pd.DataFrame:
    unit = key.set_index("item")["unit_id"]
    rows = []
    for it in doc["items"]:
        s, r = settled.get(it["item"]), reviewed.get(it["item"])
        current = bool(s and r and r.get("settlement_at") == s.get("at"))
        rows.append(
            {
                "item": it["item"],
                "unit_id": unit[it["item"]],
                "section": it["section"],
                "tags": " ".join(it["tags"]),
                "code_a": it["a"]["code"],
                "code_b": it["b"]["code"],
                "settled_code": s["code"] if s else "",
                "settled_unresolved": ("yes" if s["unresolved"] else "") if s else "",
                "rule": s["rule"] if s else "",
                "reason": re.sub(r"\s+", " ", str(s.get("reason") or "")).strip() if s else "",
                "settled_at": s["at"] if s else "",
                "revisions": len(s.get("history", [])) if s else 0,
                "settled_by": (s.get("by") or "") if s else "",
                "review_verdict": r["verdict"] if r else "",
                "review_code": (r.get("code") or "") if r else "",
                "review_comment": re.sub(r"\s+", " ", str(r.get("comment") or "")).strip()
                if r
                else "",
                "reviewed_at": r.get("at", "") if r else "",
                "reviewed_by": (r.get("by") or "") if r else "",
                "review_current": "yes" if current else "",
            }
        )
    return pd.DataFrame(rows)


def import_counts(rows: pd.DataFrame) -> dict:
    settled = rows["settled_code"].ne("")
    cur = rows["review_current"].eq("yes")
    return {
        "n": len(rows),
        "by_section": rows["section"].value_counts().to_dict(),
        "settled": int(settled.sum()),
        "settled_unresolved": int(rows["settled_unresolved"].eq("yes").sum()),
        "reviewed_current": int(cur.sum()),
        "review_agree": int((cur & rows["review_verdict"].eq("agree")).sum()),
        "review_disagree": int((cur & rows["review_verdict"].eq("disagree")).sum()),
        "review_stale": int((rows["review_verdict"].ne("") & ~cur).sum()),
        "by_rule": rows.loc[settled, "rule"]
        .replace("", "(none)")
        .value_counts()
        .sort_index()
        .to_dict(),
        # ids only, to confirm the reviews come from one person (an outside Editor may have none)
        "distinct_reviewer_ids": int(rows.loc[rows["reviewed_by"].ne(""), "reviewed_by"].nunique()),
        "reviews_without_id": int(
            (rows["review_verdict"].ne("") & rows["reviewed_by"].eq("")).sum()
        ),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["build", "import"])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--docs", type=Path)
    args = ap.parse_args()
    doc, key = build()
    key_path = GOLD / "settlement_keys.parquet"
    if args.command == "build":
        if not args.out:
            sys.exit("build needs --out PATH")
        write_keys(key, key_path)
        args.out.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
        print(f"settlement set: {doc['n']} units {doc['counts']}")
        print(f"items_sha256 {doc['items_sha256'][:12]}")
        return
    if not args.docs:
        sys.exit("import needs --docs DIR")
    stored = json.loads((args.docs / "gold/settlement.json").read_text())
    check_stored(stored, doc)
    if not pd.read_parquet(key_path).equals(key):
        sys.exit(f"{key_path.name} does not match a fresh build. Stopping.")
    codes = load("l7_rater_page").CODES
    settled = read_docs(args.docs, "settlement", doc["n"], required=True)
    reviewed = read_docs(args.docs, "review", doc["n"])
    for d in settled.values():
        check_settlement(d, codes)
    for d in reviewed.values():
        check_review(d, codes)
    check_reviewers(settled, reviewed)
    rows = import_rows(doc, key, settled, reviewed)
    out = GOLD / "settlement_page.csv"
    rows.to_csv(out, index=False)
    counts = {
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "items_sha256": doc["items_sha256"],
        "csv_sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        **import_counts(rows),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "settlement_import.json").write_text(json.dumps(counts, indent=2) + "\n")
    print(json.dumps({k: v for k, v in counts.items() if k != "imported_at"}, indent=2))


if __name__ == "__main__":
    main()
