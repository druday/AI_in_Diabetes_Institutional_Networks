"""Standardized units: the blind hand check of the merges (draw, import, score).

The rules (config/units_std_v2.yaml) merge units of one institution whose normalized names are
equal (one per named site where the name occurs at two or more sites). The check shows the
first author pairs of unit names from one institution, each with the rest of its affiliation,
without saying whether the rules merged them, and asks Same, Different or Can't tell (the page:
scripts/revision/unit_std_page.py).

    draw    from the build (data/labels_v2/units_std/v2/), with the config's seed: 100 pairs the
            rules merged (two member units of one standardized unit with two or more members,
            drawn among members that look different on the page; standardized units drawn with
            probability proportional to their network-series publications, one pair each) and
            75 close pairs the rules kept apart (one institution, one domain, two standardized
            units whose unit keys have a token Jaccard of at least 0.5, neither drawn as a merged
            pair; at most one pair per institution where possible), shuffled. Writes
            outputs_v2/unit_std/v2/check/items.json (the store document unitcheck/rater_A: item,
            institution, name and context A, name and context B; nothing of the rule decision),
            key.json (the decision, never on the page) and draw_manifest.json (hashes, the time
            the items were written). Refuses to draw again.
    import  the page's answers, from the files the ArtifactData tool saves with out_dir:
            --answers <out_dir>/answers (A-001.json ...) and
            --store <out_dir>/unitcheck/rater_A.json.
            Stops unless the stored items are items.json's, and on an answer saved before the
            items were written. Writes data/labels_v2/units_std/v2/check_answers_A.csv and
            outputs_v2/unit_std/v2/check/import_A.json; prints counts only. Refuses once a
            complete score exists (a partial score does not block it).
    score   merge precision (merged pairs judged Same, of those judged Same or Different) and
            the missed-merge rate (close pairs judged Same, likewise), each with a Wilson 95%
            interval; Can't tell reported apart. Writes outputs_v2/unit_std/v2/check/score.json
            (all items answered) or, with --partial, score_partial.json.

Usage:
    python scripts/revision/unit_std_check.py draw [--out DIR]
    python scripts/revision/unit_std_check.py import --answers DIR --store FILE [--out DIR]
    python scripts/revision/unit_std_check.py score [--out DIR] [--partial]
(--out DIR: scratch mode; the build is read from DIR/data and DIR/results, as
unit_std_build.py build --out DIR writes it.) Version 1's check (outputs_v2/unit_std/check/) was
never published or rated; it is kept as the record of version 1.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import unit_std as us  # noqa: E402

RATER = "A"
STORE_DOC = "unitcheck/rater_A"
VERDICTS = ("same", "different", "cant_tell")
ITEM_FIELDS = ("item", "institution", "name_a", "context_a", "name_b", "context_b")
Z95 = 1.959963984540054


class Paths:
    def __init__(self, out: Path | None = None):
        self.data = (out / "data") if out else ROOT / "data/labels_v2/units_std/v2"
        self.results = (out / "results") if out else ROOT / "outputs_v2/unit_std/v2"
        self.check = self.results / "check"
        self.units = self.data / "std_units.parquet"
        self.table = self.data / "std_unit_table.parquet"
        self.manifest = self.results / "manifest.json"
        self.items = self.check / "items.json"
        self.key = self.check / "key.json"
        self.draw_manifest = self.check / "draw_manifest.json"
        self.answers_csv = self.data / f"check_answers_{RATER}.csv"
        self.import_record = self.check / f"import_{RATER}.json"
        self.score = self.check / "score.json"
        self.score_partial = self.check / "score_partial.json"


def sha(path: Path) -> str:
    return us.sha256_file(path)


def canonical_sha(items: list) -> str:
    return hashlib.sha256(
        json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def doc_id(item: int) -> str:
    return f"{RATER}-{item:03d}"


# --------------------------------------------------------------------------------------
# Draw
# --------------------------------------------------------------------------------------


def weighted_order(weights: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """A random order in which each next element is drawn with probability proportional to
    its weight among those left (Efraimidis-Spirakis keys u^(1/w)); weight 0 never drawn."""
    w = np.asarray(weights, dtype=float)
    u = rng.random(len(w))
    keys = np.full(len(w), -np.inf)
    pos = w > 0
    keys[pos] = np.log(u[pos]) / w[pos]
    order = np.argsort(-keys, kind="stable")
    return order[pos[order]]


def look(name: str, context: str) -> str:
    """What a member shows on the page, compared ignoring case, spacing and surrounding
    punctuation."""
    return us.draw_key(name) + "\t" + us.draw_key(context)


def merged_candidates(units: pd.DataFrame, table: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Standardized units with two or more member units (nodes, named, with network-series
    publications), and among them those whose members do not all look alike on the page (the
    draw's population), in a fixed order; with the members' looks."""
    multi = table.loc[
        table["n_units"].ge(2) & ~table["institution_itself"] & table["n_publications"].gt(0)
    ]
    n = units.loc[units["is_node"] & units["std_unit_id"].isin(set(multi["std_unit_id"]))].copy()
    n["look"] = [look(a, b) for a, b in zip(n["unit_name"], n["context"], strict=True)]
    n_looks = n.groupby("std_unit_id")["look"].nunique()
    differ = multi.loc[multi["std_unit_id"].map(n_looks).ge(2)]
    alike = multi.loc[multi["std_unit_id"].map(n_looks).lt(2)]
    info = {
        "multi_member_standardized_units": int(len(multi)),
        "multi_member_publications": int(multi["n_publications"].sum()),
        "members_all_alike": int(len(alike)),
        "members_all_alike_publications": int(alike["n_publications"].sum()),
        "members_differ": int(len(differ)),
        "members_differ_publications": int(differ["n_publications"].sum()),
    }
    return differ.sort_values("std_unit_id", ignore_index=True), info, n


def merged_pairs(units, table, k: int, rng) -> tuple[list[dict], dict]:
    """One pair of member units from each of k standardized units drawn with probability
    proportional to their publications, among the standardized units whose members do not all
    look alike on the page (same unit name and same rest of the affiliation: those merges are
    counted as right, and their share is reported); within one, two different looks are drawn
    at random, then one member of each."""
    cand, info, n = merged_candidates(units, table)
    order = weighted_order(cand["n_publications"].to_numpy(), rng)
    if len(order) < k:
        raise us.FrozenError(f"Only {len(order)} merged standardized units can be drawn.")
    members = {s: g.sort_values("unit_id") for s, g in n.groupby("std_unit_id")}
    out = []
    for i in order[:k]:
        r = cand.iloc[i]
        g = members[r["std_unit_id"]]
        looks = sorted(g["look"].unique())
        la, lb = rng.choice(len(looks), size=2, replace=False)
        ga, gb = g.loc[g["look"].eq(looks[la])], g.loc[g["look"].eq(looks[lb])]
        ma = ga.iloc[int(rng.integers(len(ga)))]
        mb = gb.iloc[int(rng.integers(len(gb)))]
        out.append(
            {
                "kind": "merged",
                "institution_id": r["institution_id"],
                "institution": r["institution_name"],
                "std_unit_a": r["std_unit_id"],
                "std_unit_b": r["std_unit_id"],
                "unit_a": ma["unit_id"],
                "unit_b": mb["unit_id"],
                "names": [ma["unit_name"], mb["unit_name"]],
                "contexts": [ma["context"], mb["context"]],
                "jaccard": 1.0,
                "n_publications": int(r["n_publications"]),
            }
        )
    return out, info


def close_candidates(
    table: pd.DataFrame, jmin: float, exclude: frozenset[str] = frozenset()
) -> pd.DataFrame:
    """Pairs of named standardized units of one institution and one domain (both with
    network-series publications, neither in `exclude`) whose unit keys (without the site) have
    a token Jaccard >= jmin."""
    t = table.loc[~table["institution_itself"] & table["n_publications"].gt(0)]
    if exclude:
        t = t.loc[~t["std_unit_id"].isin(exclude)]
    rows = []
    for (inst, dom), g in t.groupby(["institution_id", "std_domain"], sort=True):
        if len(g) < 2:
            continue
        g = g.sort_values("std_unit_id")
        ids = g["std_unit_id"].tolist()
        toks = [set(k.split()) for k in g["unit_key"]]
        pubs = g["n_publications"].tolist()
        index = defaultdict(set)
        for i, ts in enumerate(toks):
            for x in ts:
                index[x].add(i)
        seen = set()
        for i, ts in enumerate(toks):
            for j in sorted({j for x in ts for j in index[x] if j > i}):
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                jac = len(ts & toks[j]) / len(ts | toks[j])
                if jac >= jmin:
                    rows.append(
                        {
                            "institution_id": inst,
                            "std_domain": dom,
                            "std_unit_a": ids[i],
                            "std_unit_b": ids[j],
                            "jaccard": jac,
                            "weight": pubs[i] + pubs[j],
                        }
                    )
    return pd.DataFrame(rows)


def representative(units: pd.DataFrame) -> dict:
    """Per standardized unit, the context shown with its display name: the rest of the
    affiliation of its member with the most publications among those written with the display
    name (ties: unit_id)."""
    n = units.loc[units["is_node"] & units["unit_name"].eq(units["display_name"])]
    n = n.sort_values(["std_unit_id", "n_publications", "unit_id"], ascending=[True, False, True])
    first = n.drop_duplicates("std_unit_id")
    return dict(
        zip(first["std_unit_id"], zip(first["unit_id"], first["context"], strict=True), strict=True)
    )


def close_pairs(
    units, table, k: int, jmin: float, rng, exclude: frozenset[str] = frozenset()
) -> tuple[list[dict], int, int]:
    cand = close_candidates(table, jmin, exclude).sort_values(
        ["institution_id", "std_unit_a", "std_unit_b"], ignore_index=True
    )
    order = weighted_order(cand["weight"].to_numpy(), rng)
    chosen, used = [], set()
    for i in order:  # one pair per institution first
        inst = cand.at[i, "institution_id"]
        if inst not in used:
            chosen.append(i)
            used.add(inst)
        if len(chosen) == k:
            break
    if len(chosen) < k:  # then the rest, in the same order
        rest = [i for i in order if i not in set(chosen)]
        chosen += rest[: k - len(chosen)]
    if len(chosen) < k:
        raise us.FrozenError(f"Only {len(chosen)} close pairs can be drawn.")
    tab = table.set_index("std_unit_id")
    rep = representative(units)
    out = []
    for i in chosen:
        r = cand.iloc[i]
        a, b = tab.loc[r["std_unit_a"]], tab.loc[r["std_unit_b"]]
        ra, rb = rep[r["std_unit_a"]], rep[r["std_unit_b"]]
        out.append(
            {
                "kind": "kept_apart",
                "institution_id": r["institution_id"],
                "institution": a["institution_name"],
                "std_unit_a": r["std_unit_a"],
                "std_unit_b": r["std_unit_b"],
                "unit_a": ra[0],
                "unit_b": rb[0],
                "names": [a["display_name"], b["display_name"]],
                "contexts": [ra[1], rb[1]],
                "jaccard": round(float(r["jaccard"]), 4),
                "n_publications": int(r["weight"]),
            }
        )
    return out, int(len(cand)), int(cand["institution_id"].nunique())


def build_items(pairs: list[dict], rng) -> tuple[dict, dict]:
    perm = rng.permutation(len(pairs))
    items, key = [], []
    for n, i in enumerate(perm, start=1):
        p = pairs[i]
        flip = bool(rng.integers(2))
        x, y = (1, 0) if flip else (0, 1)
        items.append(
            {
                "item": n,
                "institution": p["institution"],
                "name_a": p["names"][x],
                "context_a": p["contexts"][x],
                "name_b": p["names"][y],
                "context_b": p["contexts"][y],
            }
        )
        key.append(
            {
                "item": n,
                "kind": p["kind"],
                "institution_id": p["institution_id"],
                "std_unit_a": p["std_unit_b"] if flip else p["std_unit_a"],
                "std_unit_b": p["std_unit_a"] if flip else p["std_unit_b"],
                "unit_a": p["unit_b"] if flip else p["unit_a"],
                "unit_b": p["unit_a"] if flip else p["unit_b"],
                "jaccard": p["jaccard"],
                "n_publications": p["n_publications"],
            }
        )
    for it in items:
        if tuple(it) != ITEM_FIELDS:
            raise us.FrozenError(f"Item {it['item']} has fields {tuple(it)}.")
        if not it["name_a"] or not it["name_b"]:
            raise us.FrozenError(f"Item {it['item']} lacks a unit name.")
    doc = {"rater": RATER, "n": len(items), "items_sha256": canonical_sha(items), "items": items}
    return doc, {"items_sha256": doc["items_sha256"], "pairs": key}


def cmd_draw(p: Paths) -> None:
    for f in (p.items, p.key, p.draw_manifest):
        if f.exists():
            sys.exit(f"{f.name} exists: the check sample is drawn once. Stopping.")
    man = json.loads(p.manifest.read_text())
    for rel_path, digest in man["outputs_sha256"].items():
        f = p.units if rel_path.endswith("std_units.parquet") else None
        f = f or (p.table if rel_path.endswith("std_unit_table.parquet") else None)
        if f is not None and sha(f) != digest:
            sys.exit(f"{f.name} is not the table the build recorded. Stopping.")
    cfg = us.load_config()
    chk = cfg["check"]
    if man.get("rules_sha256") != sha(us.CONFIG):
        sys.exit("The build used other rules than the frozen file. Stopping.")
    units = pd.read_parquet(p.units)
    table = pd.read_parquet(p.table)
    rng = np.random.default_rng(int(chk["seed"]))
    merged, merged_info = merged_pairs(units, table, int(chk["merged_pairs"]), rng)
    drawn = frozenset(m["std_unit_a"] for m in merged)
    close, n_close, n_close_inst = close_pairs(
        units, table, int(chk["close_pairs"]), float(chk["close_jaccard_min"]), rng, drawn
    )
    both = drawn & ({c["std_unit_a"] for c in close} | {c["std_unit_b"] for c in close})
    if both:
        raise us.FrozenError(f"{len(both)} standardized units are in both strata.")
    doc, key = build_items(merged + close, rng)
    p.check.mkdir(parents=True, exist_ok=True)
    p.items.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
    p.key.write_text(json.dumps(key, ensure_ascii=False, indent=1) + "\n")
    record = {
        "written_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": int(chk["seed"]),
        "store_document": STORE_DOC,
        "n": doc["n"],
        "merged_pairs": len(merged),
        "close_pairs": len(close),
        "eligible": {
            "merged": merged_info,
            "close_pairs": n_close,
            "close_pair_institutions": n_close_inst,
            "close_pairs_from_distinct_institutions": len({c["institution_id"] for c in close}),
            "close_pairs_at_a_site_split_key": sum(
                1 for c in close if c["names"][0] == c["names"][1]
            ),
            "institutions_in_both_strata": len(
                {m["institution_id"] for m in merged} & {c["institution_id"] for c in close}
            ),
            "standardized_units_in_both_strata": 0,
        },
        "items_sha256": doc["items_sha256"],
        "files_sha256": {
            "items.json": sha(p.items),
            "key.json": sha(p.key),
            "std_units.parquet": sha(p.units),
            "std_unit_table.parquet": sha(p.table),
            "build_manifest.json": sha(p.manifest),
        },
        "rules": "config/units_std_v2.yaml",
        "rules_sha256": sha(us.CONFIG),
        "code_sha256": {"scripts/revision/unit_std_check.py": sha(Path(__file__).resolve())},
    }
    p.draw_manifest.write_text(json.dumps(record, indent=2) + "\n")
    for f in (p.items, p.key, p.draw_manifest):
        f.chmod(0o444)
    print(json.dumps({k: record[k] for k in ("n", "merged_pairs", "close_pairs", "eligible")}))


# --------------------------------------------------------------------------------------
# Import
# --------------------------------------------------------------------------------------


def saved_at(value: str) -> datetime | None:
    try:
        t = datetime.fromisoformat(value)
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def check_store(store: dict, doc: dict) -> None:
    """The stored items are items.json's. The page store returns each document's keys in sorted
    order (data/labels_v2/page_stores_from_scratchpad_2026-11-28/audit_page_check/ shows it), so
    each stored item is rebuilt in items.json's key order before it is hashed."""
    items = store.get("items")
    if not isinstance(items, list) or not all(isinstance(it, dict) for it in items):
        raise us.FrozenError("The page's items are not items.json's items.")
    rebuilt = [{k: it.get(k) for k in ITEM_FIELDS} for it in items]
    if (
        store.get("rater") != doc["rater"]
        or any(set(it) != set(ITEM_FIELDS) for it in items)
        or canonical_sha(rebuilt) != doc["items_sha256"]
        or rebuilt != doc["items"]
        or store.get("items_sha256") != doc["items_sha256"]
    ):
        raise us.FrozenError("The page's items are not items.json's items.")


def read_answers(folder: Path, n: int, not_before: str) -> pd.DataFrame:
    """One row per item 1..n (blank where unanswered). An answer saved before the items were
    written, or without a time zone, stops the import: it belongs to other items."""
    start = saved_at(not_before)
    if start is None:
        raise us.FrozenError(f"The draw time {not_before!r} has no time zone.")
    files = sorted(folder.glob("*.json"))
    if not files:
        raise us.FrozenError(f"No answer documents in {folder}.")
    got = {}
    for f in files:
        d = json.loads(f.read_text())
        item = d.get("item")
        if not isinstance(item, int) or not 1 <= item <= n or f.stem != doc_id(item):
            raise us.FrozenError(f"{f.name}: not an answer of rater {RATER} to an item 1..{n}.")
        if d.get("rater") != RATER:
            raise us.FrozenError(f"{f.name}: rater {d.get('rater')!r}, expected {RATER}.")
        v = str(d.get("verdict") or "").strip()
        if v and v not in VERDICTS:
            raise us.FrozenError(f"{f.name}: verdict {v!r} is not one of {VERDICTS}.")
        at = saved_at(str(d.get("at") or ""))
        if at is None or at < start:
            raise us.FrozenError(
                f"{f.name}: saved {d.get('at') or 'at no time'}, before the items were written "
                f"({not_before}): an answer to other items."
            )
        got[item] = {
            "verdict": v,
            "note": re.sub(r"\s+", " ", str(d.get("note") or "")).strip(),
            "at": str(d.get("at") or ""),
        }
    blank = {"verdict": "", "note": "", "at": ""}
    return pd.DataFrame([{"item": i, **got.get(i, blank)} for i in range(1, n + 1)])


def cmd_import(p: Paths, answers: Path, store: Path) -> None:
    if p.score.exists() and json.loads(p.score.read_text()).get("complete"):
        sys.exit("The check is scored; its answers are not imported again. Stopping.")
    doc = json.loads(p.items.read_text())
    rec = json.loads(p.draw_manifest.read_text())
    if sha(p.items) != rec["files_sha256"]["items.json"]:
        sys.exit("items.json is not the drawn file. Stopping.")
    try:
        check_store(json.loads(store.read_text()), doc)
        ans = read_answers(answers, doc["n"], rec["written_at"])
    except us.FrozenError as e:
        sys.exit(f"{e} Stopping.")
    p.answers_csv.parent.mkdir(parents=True, exist_ok=True)
    ans.to_csv(p.answers_csv, index=False)
    counts = {v: int(ans["verdict"].eq(v).sum()) for v in VERDICTS}
    ats = sorted(a for a in ans["at"] if a)
    record = {
        "rater": RATER,
        "n": doc["n"],
        "answered": int(ans["verdict"].ne("").sum()),
        "verdicts": counts,
        "with_note": int(ans["note"].ne("").sum()),
        "earliest_last_save": ats[0] if ats else "",
        "last_save": ats[-1] if ats else "",
        "items_sha256": doc["items_sha256"],
        "csv_sha256": sha(p.answers_csv),
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    p.import_record.write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({k: record[k] for k in ("n", "answered", "with_note")}))


# --------------------------------------------------------------------------------------
# Score
# --------------------------------------------------------------------------------------


def wilson(k: int, n: int, z: float = Z95) -> list[float | None]:
    if n == 0:
        return [None, None]
    phat = k / n
    den = 1 + z * z / n
    mid = (phat + z * z / (2 * n)) / den
    half = z * math.sqrt(phat * (1 - phat) / n + z * z / (4 * n * n)) / den
    return [round(max(0.0, mid - half), 4), round(min(1.0, mid + half), 4)]


def rate(verdicts: pd.Series) -> dict:
    same = int(verdicts.eq("same").sum())
    diff = int(verdicts.eq("different").sum())
    cant = int(verdicts.eq("cant_tell").sum())
    n = same + diff
    return {
        "pairs": int(len(verdicts)),
        "same": same,
        "different": diff,
        "cant_tell": cant,
        "unanswered": int(verdicts.eq("").sum()),
        "judged": n,
        "share_same": round(same / n, 4) if n else None,
        "wilson95": wilson(same, n),
        "share_same_counting_cant_tell_as_not_same": round(same / (n + cant), 4)
        if (n + cant)
        else None,
    }


def all_multi_member(precision: dict, merged_info: dict | None) -> dict | None:
    """Merge precision over every standardized unit with two or more members, weighted by
    publications: those whose members all look alike on the page count as right, the others at
    the drawn rate (its Wilson interval carried over)."""
    if not merged_info or precision["share_same"] is None:
        return None
    wa = merged_info["members_all_alike_publications"]
    wd = merged_info["members_differ_publications"]
    if wa + wd == 0:
        return None

    def mix(x: float) -> float:
        return round((wa + wd * x) / (wa + wd), 4)

    lo, hi = precision["wilson95"]
    return {
        "definition": (
            "publication-weighted over all standardized units with two or more members: units "
            "whose members all show the same unit name and rest of the affiliation count as "
            "right; the others at the drawn merge precision"
        ),
        "share_alike_publications": round(wa / (wa + wd), 4),
        "estimate": mix(precision["share_same"]),
        "wilson95_carried": [mix(lo), mix(hi)],
    }


def score(answers: pd.DataFrame, key: dict, items: dict, merged_info: dict | None = None) -> dict:
    k = pd.DataFrame(key["pairs"])
    a = answers.merge(k, on="item", validate="one_to_one")
    it = {x["item"]: x for x in items["items"]}
    merged = rate(a.loc[a["kind"].eq("merged"), "verdict"].fillna(""))
    close = rate(a.loc[a["kind"].eq("kept_apart"), "verdict"].fillna(""))

    def listing(kind: str, verdict: str) -> list[dict]:
        rows = a.loc[a["kind"].eq(kind) & a["verdict"].eq(verdict)]
        return [
            {
                "item": int(r.item),
                "institution": it[int(r.item)]["institution"],
                "name_a": it[int(r.item)]["name_a"],
                "context_a": it[int(r.item)].get("context_a", ""),
                "name_b": it[int(r.item)]["name_b"],
                "context_b": it[int(r.item)].get("context_b", ""),
                "note": r.note,
            }
            for r in rows.itertuples()
        ]

    return {
        "merge_precision": {
            "definition": (
                "merged pairs judged Same, of merged pairs judged Same or Different. One pair "
                "per standardized unit, drawn among standardized units with two or more members "
                "that do not all look alike on the page, with probability proportional to their "
                "network-series publications: a publication-weighted rate per standardized unit"
            ),
            **merged,
        },
        "merge_precision_all_multi_member": all_multi_member(merged, merged_info),
        "missed_merge_rate": {
            "definition": (
                "close pairs the rules kept apart judged Same, of close pairs judged Same or "
                "Different. Close pairs only: same institution and domain, token Jaccard of "
                "unit keys >= 0.5; translations and acronyms used inside a longer name are "
                "outside it"
            ),
            **close,
        },
        "merged_judged_different": listing("merged", "different"),
        "merged_cant_tell": listing("merged", "cant_tell"),
        "kept_apart_judged_same": listing("kept_apart", "same"),
        "kept_apart_cant_tell": listing("kept_apart", "cant_tell"),
    }


def cmd_score(p: Paths, partial: bool) -> None:
    rec = json.loads(p.import_record.read_text())
    if sha(p.answers_csv) != rec["csv_sha256"]:
        sys.exit("The answers file is not the imported one. Stopping.")
    draw = json.loads(p.draw_manifest.read_text())
    for name, f in (("items.json", p.items), ("key.json", p.key)):
        if sha(f) != draw["files_sha256"][name]:
            sys.exit(f"{name} is not the drawn file. Stopping.")
    ans = pd.read_csv(
        p.answers_csv, dtype={"verdict": str, "note": str, "at": str}, keep_default_na=False
    )
    if ans["verdict"].eq("").any() and not partial:
        sys.exit(
            f"{int(ans['verdict'].eq('').sum())} items are unanswered; --partial scores "
            "anyway. Stopping."
        )
    key = json.loads(p.key.read_text())
    items = json.loads(p.items.read_text())
    out = score(ans, key, items, draw["eligible"]["merged"])
    out["complete"] = bool(ans["verdict"].ne("").all())
    out["scored_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    out["inputs_sha256"] = {
        "answers": rec["csv_sha256"],
        "items.json": draw["files_sha256"]["items.json"],
        "key.json": draw["files_sha256"]["key.json"],
    }
    target = p.score if out["complete"] else p.score_partial
    target.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: out[k] for k in ("merge_precision", "missed_merge_rate")}, indent=1))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["draw", "import", "score"])
    ap.add_argument("--out", type=Path, help="scratch mode")
    ap.add_argument("--answers", type=Path)
    ap.add_argument("--store", type=Path)
    ap.add_argument("--partial", action="store_true")
    args = ap.parse_args(argv)
    p = Paths(args.out)
    if args.command == "draw":
        cmd_draw(p)
    elif args.command == "import":
        if not args.answers or not args.store:
            sys.exit("import needs --answers DIR and --store FILE")
        cmd_import(p, args.answers, args.store)
    else:
        cmd_score(p, args.partial)


if __name__ == "__main__":
    main()
