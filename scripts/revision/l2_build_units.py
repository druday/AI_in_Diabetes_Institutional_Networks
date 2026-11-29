"""Plan step L2: build the labeling units from every affiliation string, losing nothing.

Reads the frozen cohort (and, once fetched, the 69 recovered PMIDs), cleans every raw
affiliation string with the rules in `ai_diabetology.units_v2`, splits strings that hold
several complete affiliations, and checks for every string that the only words removed
were matched by a rule.

Usage:
    python scripts/revision/l2_build_units.py \
        [--additions data/raw_v2/pubmed_records_block2_missing_69.jsonl]

Inputs (read only):
    data/processed/publications.parquet          the 16,953-publication cohort (May 2026)
    --additions JSONL                            MEDLINE records added in L1 (optional)
Outputs:
    data/labels_v2/units.parquet                 unit_id, unit_text, counts, ROR IDs in text
    data/labels_v2/string_units.parquet          raw string -> unit(s)
    data/labels_v2/unit_occurrences.parquet      pmid, publication_year, string_id, unit_id
    data/labels_v2/string_removals.parquet       every removed span with its rule
    outputs_v2/l2_units/summary.json, rule_counts.csv, no_loss_failures.csv,
    handcheck_mappings_200.csv, handcheck_splits_100.csv
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.affiliations import (  # noqa: E402
    approximate_publication_date,
    read_jsonl_records,
    record_passes_screening,
)
from ai_diabetology.config import load_protocol  # noqa: E402
from ai_diabetology.units_v2 import (  # noqa: E402
    check_no_loss,
    clean_string,
    string_id,
    unit_id,
    unit_key,
)

COHORT = ROOT / "data/processed/publications.parquet"
LABELS = ROOT / "data/labels_v2"
OUT = ROOT / "outputs_v2/l2_units"
SEED = 20261125


def root_relative(path: Path) -> str:
    """A path as recorded in the summary: relative to the project folder, whether it was given
    relative to the current folder or in full (a relative --additions once stopped the build)."""
    full = path.resolve()
    try:
        return str(full.relative_to(ROOT))
    except ValueError:
        return str(full)


def safe_handcheck_path(path: Path) -> Path:
    """A hand-check file that already holds answers, or whose Excel copy is being filled, is
    never overwritten: the rebuilt rows go beside it (…_rebuilt.csv)."""
    if path.exists():
        done = pd.read_csv(path, dtype=str).get("ok_yes_no")
        answered = done is not None and done.fillna("").str.strip().ne("").any()
        if answered or path.with_suffix(".xlsx").exists():
            new = path.with_name(path.stem + "_rebuilt.csv")
            print(f"{path.name} is in use (answers or an Excel copy); rows go to {new.name}.")
            return new
    return path


def hand_check_strings(path: Path, pool: pd.Series, n: int) -> pd.Series:
    """The strings to hand-check: the sample already drawn, if there is one (a rebuild after a
    rule fix keeps the sample, so a check in progress stays valid); otherwise a seeded draw."""
    if path.exists():
        ids = pd.read_csv(path, dtype=str)["string_id"].drop_duplicates()
        return ids.reset_index(drop=True)
    return pool.sample(n=min(n, len(pool)), random_state=SEED).reset_index(drop=True)


def changed_strings(old: pd.DataFrame, new: pd.DataFrame) -> pd.DataFrame:
    """Strings whose units differ between two builds (string_units tables)."""

    def joined(df: pd.DataFrame) -> pd.Series:
        df = df.sort_values(["string_id", "part_index"])
        return df.groupby("string_id")["unit_text"].agg(lambda s: " || ".join(s.dropna()))

    before, after = joined(old), joined(new)
    both = pd.DataFrame({"units_before": before, "units_after": after}).fillna("")
    diff = both[both["units_before"] != both["units_after"]].reset_index()
    raw = new.drop_duplicates("string_id").set_index("string_id")["raw_string"]
    diff.insert(1, "raw_string", diff["string_id"].map(raw))
    return diff


def load_occurrences(additions: Path | None) -> tuple[pd.DataFrame, dict]:
    pubs = pd.read_parquet(COHORT, columns=["pmid", "publication_year", "affiliation_raw"])
    rows = []
    for pmid, year, raw in pubs.itertuples(index=False):
        ads = json.loads(raw) if isinstance(raw, str) else (raw or [])
        for ad in ads:
            if isinstance(ad, str) and ad.strip():
                rows.append((str(pmid), int(year), ad.strip(), "cohort_may2026"))
    info = {"cohort_publications": int(pubs["pmid"].nunique())}
    if additions is not None:
        protocol = load_protocol(ROOT / "config/protocol.yaml")
        records = read_jsonl_records(additions)
        kept = [r for r in records if record_passes_screening(r, protocol.get("screening"))]
        known = set(pubs["pmid"].astype(str))
        added = 0
        for r in kept:
            pmid = str(r.get("PMID", "")).strip()
            if not pmid or pmid in known:
                continue
            date = approximate_publication_date(r.get("DP"))
            year = int(date.year) if not pd.isna(date) else 0
            ads = r.get("AD") or []
            ads = [ads] if isinstance(ads, str) else ads
            for ad in ads:
                if isinstance(ad, str) and ad.strip():
                    rows.append((pmid, year, ad.strip(), "l1_additions"))
            added += 1
        info.update(
            additions_file=root_relative(additions),
            additions_records=len(records),
            additions_passing_screening=len(kept),
            additions_new_publications=added,
        )
    occ = pd.DataFrame(rows, columns=["pmid", "publication_year", "raw_string", "source"])
    return occ, info


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--additions", type=Path, default=None)
    args = ap.parse_args()
    LABELS.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)

    occ, info = load_occurrences(args.additions)
    strings = occ.drop_duplicates("raw_string")["raw_string"].tolist()

    map_rows, removal_rows, failures = [], [], []
    unit_surface: dict[str, list[str]] = {}
    unit_ror: dict[str, set[str]] = {}
    for raw in strings:
        sid = string_id(raw)
        res = clean_string(raw)
        diff = check_no_loss(res)
        if diff:
            failures.append({"string_id": sid, "raw_string": raw, "difference": dict(diff)})
        for rule, span in res.removed:
            removal_rows.append({"string_id": sid, "rule": rule, "removed_text": span})
        if res.entities_unescaped:
            removal_rows.append({"string_id": sid, "rule": "html_entity", "removed_text": ""})
        for i, u in enumerate(res.units):
            uid = unit_id(u)
            unit_surface.setdefault(uid, []).append(u)
            if res.ror_ids and len(res.units) == 1:
                unit_ror.setdefault(uid, set()).update(res.ror_ids)
            map_rows.append(
                {
                    "string_id": sid,
                    "raw_string": raw,
                    "part_index": i,
                    "n_parts": len(res.units),
                    "split_applied": res.split_applied,
                    "unit_id": uid,
                    "unit_text": u,
                    "rules": "|".join(sorted({r for r, _ in res.removed})),
                    "ror_ids_in_string": "|".join(res.ror_ids),
                }
            )
        if not res.units:
            map_rows.append(
                {
                    "string_id": sid,
                    "raw_string": raw,
                    "part_index": -1,
                    "n_parts": 0,
                    "split_applied": False,
                    "unit_id": None,
                    "unit_text": None,
                    "rules": "|".join(sorted({r for r, _ in res.removed})),
                    "ror_ids_in_string": "|".join(res.ror_ids),
                }
            )

    smap = pd.DataFrame(map_rows)
    removals = pd.DataFrame(removal_rows, columns=["string_id", "rule", "removed_text"])
    occ["string_id"] = occ["raw_string"].map(string_id)
    uocc = (
        occ[["pmid", "publication_year", "string_id", "source"]]
        .merge(smap.dropna(subset=["unit_id"])[["string_id", "unit_id"]], on="string_id")
        .drop_duplicates(["pmid", "string_id", "unit_id"])
    )

    def surface(forms: list[str]) -> str:
        counts = pd.Series(forms).value_counts()
        top = counts[counts == counts.max()].index
        return sorted(top)[0]

    units = pd.DataFrame(
        {
            "unit_id": list(unit_surface),
            "unit_text": [surface(v) for v in unit_surface.values()],
        }
    )
    units["unit_key"] = units["unit_text"].map(unit_key)
    per_unit = uocc.groupby("unit_id").agg(
        n_strings=("string_id", "nunique"),
        n_pubs=("pmid", "nunique"),
        first_year=("publication_year", "min"),
        last_year=("publication_year", "max"),
    )
    recent = uocc[uocc["publication_year"].between(2016, 2025)]
    per_unit["n_pubs_2016_2025"] = recent.groupby("unit_id")["pmid"].nunique()
    units = units.join(per_unit, on="unit_id")
    units["n_pubs_2016_2025"] = units["n_pubs_2016_2025"].fillna(0).astype(int)
    units["ror_ids_in_text"] = units["unit_id"].map(
        lambda u: "|".join(sorted(unit_ror.get(u, set())))
    )
    units = units.sort_values(["n_pubs", "unit_id"], ascending=[False, True]).reset_index(drop=True)

    previous = LABELS / "string_units.parquet"
    if previous.exists():
        changed = changed_strings(pd.read_parquet(previous), smap)
        changed.to_csv(OUT / "changed_since_last_build.csv", index=False)
        info["strings_changed_since_last_build"] = int(len(changed))
    units.to_parquet(LABELS / "units.parquet", index=False)
    smap.to_parquet(LABELS / "string_units.parquet", index=False)
    uocc.to_parquet(LABELS / "unit_occurrences.parquet", index=False)
    removals.to_parquet(LABELS / "string_removals.parquet", index=False)

    rule_counts = (
        removals.groupby("rule")["string_id"]
        .agg(spans="size", strings="nunique")
        .reset_index()
        .sort_values("strings", ascending=False)
    )
    rule_counts.to_csv(OUT / "rule_counts.csv", index=False)
    pd.DataFrame(failures, columns=["string_id", "raw_string", "difference"]).to_csv(
        OUT / "no_loss_failures.csv", index=False
    )

    # Hand checks (plan L2): 200 mappings from strings a removal rule touched, 100 splits.
    touched = smap[smap["rules"] != ""].drop_duplicates("string_id")
    pick = hand_check_strings(OUT / "handcheck_mappings_200.csv", touched["string_id"], 200)
    hc = smap[smap["string_id"].isin(pick)][
        ["string_id", "raw_string", "part_index", "unit_text", "rules"]
    ]
    hc = hc.assign(ok_yes_no="", note="")
    hc.to_csv(safe_handcheck_path(OUT / "handcheck_mappings_200.csv"), index=False)
    splits = smap[smap["split_applied"]].drop_duplicates("string_id")
    pick = hand_check_strings(OUT / "handcheck_splits_100.csv", splits["string_id"], 100)
    hs = smap[smap["string_id"].isin(pick)][["string_id", "raw_string", "part_index", "unit_text"]]
    hs = hs.assign(ok_yes_no="", note="")
    hs.to_csv(safe_handcheck_path(OUT / "handcheck_splits_100.csv"), index=False)

    semi = smap.drop_duplicates("string_id")
    summary = {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **info,
        "occurrence_rows": int(len(occ)),
        "publications_with_units": int(uocc["pmid"].nunique()),
        "raw_strings": len(strings),
        "strings_with_semicolon": int(semi["raw_string"].str.contains(";").sum()),
        "strings_split": int(semi["split_applied"].sum()),
        "strings_without_unit": int((semi["n_parts"] == 0).sum()),
        "units": int(len(units)),
        "units_in_2016_2025": int((units["n_pubs_2016_2025"] > 0).sum()),
        "units_with_ror_id_in_text": int((units["ror_ids_in_text"] != "").sum()),
        "no_loss_failures": len(failures),
        "rule_strings": dict(
            zip(rule_counts["rule"], rule_counts["strings"].astype(int), strict=True)
        ),
        "handcheck_mappings_strings": int(hc["string_id"].nunique()),
        "handcheck_split_strings": int(hs["string_id"].nunique()),
        "seed": SEED,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
