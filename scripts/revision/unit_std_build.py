"""Standardized units: build the unit -> standardized unit table (config/units_std_v2.yaml).

Uday (first author), 30 Nov 2026: collaboration is reported at two levels, institutions and
standardized units. This script applies rules S1-S7 (src/ai_diabetology/unit_std.py) to every
unit of the frozen unit table, once the rules are frozen (config/units_std_v2.lock.json), and
before any unit-level network is computed. Version 2 replaces version 1 (the config's
`supersedes`); version 1's outputs stay in data/labels_v2/units_std/ and outputs_v2/unit_std/ as
its record.

Reads (sha256 recorded): data/labels_v2/units.parquet, unit_occurrences.parquet, cohort.parquet,
ror/unit_institution_all.parquet, ror/local_registry_v2_1.parquet, the archived ROR dump, the
v2.1 final labels and the human audit's overrides (as every v2.1 analysis reads them).

Writes:
    data/labels_v2/units_std/v2/std_units.parquet      one row per unit: its institution, code,
        unit name (S2) and site, the rest of its affiliation (context, for the hand check),
        whether it is a node (excluded: no_institution or unit_not_specified), unit_key (S3),
        site_key (S2 site, when it splits the key), std_unit_id, std_name (the S4 key), display
        name, std_domain, member count
    data/labels_v2/units_std/v2/std_unit_table.parquet one row per standardized unit:
        institution, display name, site name, domain, n_units, n_publications (network series),
        member domains
    outputs_v2/unit_std/v2/summary.json                counts (S1 and S6 exclusions, merges,
        sites, domains, coverage of the network series, diagnostics)
    outputs_v2/unit_std/v2/manifest.json               inputs' and outputs' sha256, the config
        and its lock, the code's sha256, the commit

Refuses to overwrite once the check sample is drawn (outputs_v2/unit_std/v2/check/items.json).

Usage:
    python scripts/revision/unit_std_build.py freeze    writes config/units_std_v2.lock.json
        (the rules file's SHA-256); refuses once a build exists with other rules
    python scripts/revision/unit_std_build.py build [--out DIR]   (--out: scratch mode, all
        outputs under DIR)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import analysis_v2_1 as an  # noqa: E402
from ai_diabetology import geography_v2 as gv  # noqa: E402
from ai_diabetology import network_explorer as ne  # noqa: E402
from ai_diabetology import unit_std as us  # noqa: E402

DATA = ROOT / "data/labels_v2/units_std/v2"
RESULTS = ROOT / "outputs_v2/unit_std/v2"


def git(*args: str) -> str:
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def rel(p: Path) -> str:
    try:
        return str(p.resolve().relative_to(ROOT))
    except ValueError:
        return str(p)


# --------------------------------------------------------------------------------------
# Inputs
# --------------------------------------------------------------------------------------


def read_dump(path: Path, ror_ids: set[str]) -> tuple[dict, dict, dict, set[str]]:
    """From the archived ROR dump's JSON: the names of each used institution (ror_display,
    label, alias, acronym), the names of its parents (transitively), its own places (city,
    region, country), and the gazetteer (place keys of every record's city and region)."""
    with zipfile.ZipFile(path) as z:
        js = [n for n in z.namelist() if n.endswith(".json")]
        if len(js) != 1:
            raise us.FrozenError(f"The dump zip holds {len(js)} JSON files, not one.")
        records = json.loads(z.read(js[0]))
    names: dict[str, list[str]] = {}
    parents: dict[str, list[str]] = {}
    places: dict[str, list[str]] = {}
    gazetteer: set[str] = set()
    for o in records:
        rid = o["id"].replace("https://ror.org/", "")
        names[rid] = [
            n["value"]
            for n in (o.get("names") or [])
            if set(n.get("types") or []) & {"ror_display", "label", "alias", "acronym"}
        ]
        parents[rid] = [
            r["id"].replace("https://ror.org/", "")
            for r in (o.get("relationships") or [])
            if r.get("type") == "parent"
        ]
        own = []
        for loc in o.get("locations") or []:
            g = loc.get("geonames_details") or {}
            for k in ("name", "country_subdivision_name"):
                if g.get(k):
                    gazetteer.add(us.place_key(g[k]))
            own += [g.get(k) for k in ("name", "country_subdivision_name", "country_name")]
        places[rid] = [x for x in own if x]
    missing = sorted(ror_ids - set(names))
    if missing:
        raise us.FrozenError(f"{len(missing)} ROR IDs are not in the dump, e.g. {missing[:3]}.")

    def ancestors(rid: str) -> list[str]:
        seen, todo = [], list(parents.get(rid, []))
        while todo:
            p = todo.pop()
            if p in seen or p == rid:
                continue
            seen.append(p)
            todo += parents.get(p, [])
        return seen

    used_names = {r: names[r] for r in ror_ids}
    parent_names = {r: [n for p in ancestors(r) for n in names.get(p, [])] for r in ror_ids}
    used_places = {r: places[r] for r in ror_ids}
    gazetteer.discard("")
    return used_names, parent_names, used_places, gazetteer


def local_names(registry: pd.DataFrame) -> tuple[dict, dict]:
    names, places = {}, {}
    for r in registry.itertuples():
        merged = json.loads(r.merged_keys) if isinstance(r.merged_keys, str) else []
        names[r.local_id] = [r.institution_name, *[str(k).split("|")[0] for k in merged]]
        places[r.local_id] = [r.city] if isinstance(r.city, str) and r.city else []
    return names, places


def load_inputs(cfg: dict) -> dict:
    p = {k: ROOT / v for k, v in cfg["inputs"].items()}
    t = {
        "units": pd.read_parquet(p["units"], columns=["unit_id", "unit_text"]),
        "occ": pd.read_parquet(p["occurrences"], columns=["pmid", "unit_id"]),
        "cohort": pd.read_parquet(p["cohort"], columns=["pmid", "in_network_series"]),
        "inst": pd.read_parquet(p["institutions"]),
        "registry": pd.read_parquet(p["local_registry"]),
        "labels": pd.read_parquet(p["labels"], columns=["unit_id", "final_code", "status"]),
        "overrides": pd.read_parquet(p["audit_overrides"], columns=["unit_id", "code"]),
    }
    t["paths"] = p
    return t


# --------------------------------------------------------------------------------------
# Build
# --------------------------------------------------------------------------------------


def unit_names(
    m: pd.DataFrame, rules: us.Rules, names: dict, parent_names: dict, places: dict, gaz: set
) -> pd.DataFrame:
    """S2 (name, site) and S3 step 0 (unit_key, site key) for every unit with an institution."""
    insts = {
        i: us.institution_names([*names.get(i, []), *parent_names.get(i, [])], rules)
        for i in m["institution_id"].dropna().unique()
    }
    own_keys = {i: us.institution_keys(names.get(i, []), rules) for i in insts}
    gazetteer = frozenset(gaz)
    cols: dict[str, list] = {
        k: []
        for k in (
            "unit_name",
            "unit_name_position",
            "unit_name_segments",
            "moved_to_specific",
            "parent_skipped",
            "site",
            "context",
            "unit_key",
            "site_key_raw",
        )
    }
    for r in m.itertuples():
        if r.id_kind == "none":
            for k, v in zip(cols, ("", -1, 0, False, False, "", "", "", ""), strict=True):
                cols[k].append(v)
            continue
        shown, status = ne.display_unit_text(r.unit_text)
        text = shown if status != "withheld" and shown else r.unit_text
        own = set(places.get(r.institution_id, []))
        if isinstance(r.city, str) and r.city:
            own.add(r.city)
        if isinstance(r.country_code, str) and r.country_code:
            own.add(gv.COUNTRY_NAME.get(r.country_code, ""))
        pl = us.Places(frozenset(us.place_key(x) for x in own if x), gazetteer)
        inst = insts[r.institution_id]
        e = us.unit_name(text, inst, pl, rules)
        # was a parent organization's name skipped before the unit name? (diagnostic)
        segs = us.segments(text, rules)[: e.position if e.position >= 0 else None]
        skipped_parent = any(
            us.is_institution_name(s, inst.keys, rules)
            and not us.is_institution_name(s, own_keys[r.institution_id], rules)
            for s in segs
        )
        vals = (
            e.name,
            e.position,
            e.span,
            e.moved,
            skipped_parent,
            e.site,
            e.context,
            us.unit_key(e.name, inst, rules) if e.name else "",
            us.site_key(e.site, inst, rules, pl) if e.name else "",
        )
        for k, v in zip(cols, vals, strict=True):
            cols[k].append(v)
    return m.assign(**cols)


def network_pubs(occ: pd.DataFrame, cohort: pd.DataFrame) -> pd.DataFrame:
    """Distinct (pmid, unit_id) on network-series publications."""
    series = set(cohort.loc[cohort["in_network_series"], "pmid"].astype("int64"))
    o = occ.assign(pmid=pd.to_numeric(occ["pmid"]).astype("int64"))
    return o.loc[o["pmid"].isin(series)].drop_duplicates(["pmid", "unit_id"])


def build(t: dict, rules: us.Rules, dump: tuple) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    names, parent_names, places, gaz = dump
    lnames, lplaces = local_names(t["registry"])
    names = {**names, **lnames}
    places = {**places, **lplaces}
    codes = an.label_codes(t["labels"], t["overrides"])
    inst = t["inst"]
    if inst["unit_id"].duplicated().any():
        raise us.FrozenError("The institution table lists a unit more than once.")
    m = t["units"].merge(inst, on="unit_id", how="left", validate="one_to_one")
    if m["id_kind"].isna().any():
        raise us.FrozenError("A unit has no row in the institution table.")
    m["code"] = m["unit_id"].map(codes)
    if m["code"].isna().any():
        raise us.FrozenError("A unit has no final code.")
    m = unit_names(m, rules, names, parent_names, places, gaz)

    # S1 and S6
    m["excluded"] = [us.exclusion(k, c) for k, c in zip(m["id_kind"], m["code"], strict=True)]
    nodes = m.loc[m["excluded"].eq("")].copy()

    # publications (network series)
    occ = network_pubs(t["occ"], t["cohort"])
    unit_pubs = occ.groupby("unit_id").size()
    m["n_publications"] = m["unit_id"].map(unit_pubs).fillna(0).astype(int)
    nodes["n_publications"] = nodes["unit_id"].map(unit_pubs).fillna(0).astype(int)

    # S4
    st = us.standardize(
        nodes[["unit_id", "institution_id", "unit_name", "unit_key"]].assign(
            site_key=nodes["site_key_raw"]
        ),
        rules,
    )
    nodes = nodes.drop(columns=["unit_key"]).merge(st, on="unit_id", validate="one_to_one")

    # S5, S7 per standardized unit
    occ_nodes = occ.merge(nodes[["unit_id", "std_unit_id", "code"]], on="unit_id")
    std_pubs = occ_nodes.groupby("std_unit_id")["pmid"].nunique()
    code_pubs = occ_nodes.groupby(["std_unit_id", "code"])["pmid"].nunique()
    inst_names = (
        inst.dropna(subset=["institution_id"])
        .drop_duplicates("institution_id")
        .set_index("institution_id")["institution_name"]
    )
    rows = []
    for sid, g in nodes.groupby("std_unit_id", sort=True):
        cp = code_pubs.loc[sid].to_dict() if sid in code_pubs.index.get_level_values(0) else {}
        dom = us.majority_domain(g["code"], cp)
        inst_id = g["institution_id"].iloc[0]
        empty = bool(g["std_key"].iloc[0] == "" and g["unit_name"].eq("").all())
        disp = (
            str(inst_names.get(inst_id, ""))
            if empty
            else us.display_name(
                g.loc[g["unit_name"].ne(""), "unit_name"],
                g.loc[g["unit_name"].ne(""), "n_publications"],
            )
        )
        member_codes = Counter(g["code"])
        split = bool(g["site_split"].iloc[0])
        site_name = (
            us.display_name(
                g.loc[g["site"].ne(""), "site"], g.loc[g["site"].ne(""), "n_publications"]
            )
            if split
            else ""
        )
        rows.append(
            {
                "std_unit_id": sid,
                "institution_id": inst_id,
                "id_kind": g["id_kind"].iloc[0],
                "institution_name": str(inst_names.get(inst_id, "")),
                "country_code": Counter(g["country_code"].fillna("")).most_common(1)[0][0],
                "display_name": disp,
                "std_name": g["std_key"].iloc[0],
                "unit_key": g["unit_key"].iloc[0],
                "site_key": g["site_key"].iloc[0],
                "site_split": split,
                "site_name": site_name,
                "institution_itself": empty,
                "std_domain": dom,
                "n_units": len(g),
                "n_publications": int(std_pubs.get(sid, 0)),
                "n_names": g.loc[g["unit_name"].ne(""), "unit_name"].map(us.draw_key).nunique(),
                "n_domains": len([c for c in member_codes if c != us.UNRESOLVED]),
                "member_domains": json.dumps(dict(sorted(member_codes.items()))),
                "via_acronym_units": int(g["via_acronym"].sum()),
            }
        )
    table = pd.DataFrame(rows)
    if table["institution_id"].isna().any():
        raise us.FrozenError("S1: a standardized unit has no institution.")
    per_inst = nodes.groupby("std_unit_id")["institution_id"].nunique()
    if per_inst.gt(1).any():
        raise us.FrozenError("S1: a standardized unit spans two institutions.")

    tab = table.set_index("std_unit_id")
    m = m.drop(columns=["unit_key"]).merge(
        nodes[["unit_id", "std_unit_id", "std_key", "unit_key", "site_key", "via_acronym"]],
        on="unit_id",
        how="left",
        validate="one_to_one",
    )
    m["std_name"] = m["std_key"]
    m["display_name"] = m["std_unit_id"].map(tab["display_name"])
    m["std_domain"] = m["std_unit_id"].map(tab["std_domain"])
    m["n_member_units"] = m["std_unit_id"].map(tab["n_units"]).astype("Int64")
    m["is_node"] = m["excluded"].eq("")
    m["via_acronym"] = m["via_acronym"].astype("boolean")
    units_out = m[
        [
            "unit_id",
            "institution_id",
            "id_kind",
            "code",
            "excluded",
            "is_node",
            "unit_name",
            "unit_name_position",
            "unit_name_segments",
            "moved_to_specific",
            "parent_skipped",
            "site",
            "context",
            "unit_key",
            "site_key",
            "std_unit_id",
            "std_name",
            "display_name",
            "std_domain",
            "n_member_units",
            "via_acronym",
            "n_publications",
        ]
    ].sort_values("unit_id", ignore_index=True)
    summary = summarize(units_out, table, occ)
    summary["v2_details"] = revision_counts(units_out, table, rules)
    all_names = {i: [*names.get(i, []), *parent_names.get(i, [])] for i in table["institution_id"]}
    summary["diagnostics"] = diagnostics(table, rules, all_names)
    return units_out, table, summary


def summarize(u: pd.DataFrame, table: pd.DataFrame, occ: pd.DataFrame) -> dict:
    """Counts for summary.json."""
    occ = occ.merge(u[["unit_id", "excluded", "std_unit_id"]], on="unit_id", how="left")
    n_occ = len(occ)
    by_reason = occ["excluded"].value_counts().to_dict()
    pubs = occ.groupby("pmid")
    node_occ = occ.loc[occ["excluded"].eq("")]
    std_per_pub = node_occ.groupby("pmid")["std_unit_id"].nunique()
    n_pubs = occ["pmid"].nunique()
    nodes = u.loc[u["is_node"]]
    multi = table.loc[table["n_units"].ge(2)]
    named = table.loc[~table["institution_itself"]]
    per_inst = table.groupby("institution_id").size()
    return {
        "units": {
            "total": int(len(u)),
            "no_institution_S1": int(u["excluded"].eq("no_institution").sum()),
            "no_institution_and_V23": int(
                (u["id_kind"].eq("none") & u["code"].eq(us.UNIT_NOT_SPECIFIED)).sum()
            ),
            "unit_not_specified_V23_S6": int(u["excluded"].eq("unit_not_specified").sum()),
            "unresolved_code_nodes": int((u["is_node"] & u["code"].eq(us.UNRESOLVED)).sum()),
            "nodes_standardized": int(len(nodes)),
            "unit_name_empty_nodes": int((u["is_node"] & u["unit_name"].eq("")).sum()),
            "unit_name_position": {
                str(k): int(v)
                for k, v in nodes["unit_name_position"].value_counts().sort_index().items()
            },
            "parent_name_skipped_nodes": int(nodes["parent_skipped"].sum()),
            "joined_by_acronym_alone": int(nodes["via_acronym"].fillna(False).sum()),
        },
        "standardized_units": {
            "total": int(len(table)),
            "units_merged_away": int(len(nodes) - len(table)),
            "with_two_or_more_units": int(len(multi)),
            "units_in_those": int(multi["n_units"].sum()),
            "with_two_or_more_distinct_names": int(table["n_names"].ge(2).sum()),
            "institution_itself": int(table["institution_itself"].sum()),
            "named": int(len(named)),
            "members_with_more_than_one_domain_S5": int(table["n_domains"].ge(2).sum()),
            "units_in_multi_domain": int(table.loc[table["n_domains"].ge(2), "n_units"].sum()),
            "domain_unresolved": int(table["std_domain"].eq(us.UNRESOLVED).sum()),
            "institutions": int(table["institution_id"].nunique()),
            "per_institution": {
                "median": float(per_inst.median()),
                "p90": float(per_inst.quantile(0.9)),
                "max": int(per_inst.max()),
            },
            "by_domain": {k: int(v) for k, v in table["std_domain"].value_counts().items()},
            "by_id_kind": {k: int(v) for k, v in table["id_kind"].value_counts().items()},
        },
        "network_series_occurrences": {
            "note": "distinct (publication, unit) pairs on network-series publications",
            "total": n_occ,
            "no_institution_S1": int(by_reason.get("no_institution", 0)),
            "no_institution_share": round(by_reason.get("no_institution", 0) / n_occ, 4),
            "unit_not_specified_V23_S6": int(by_reason.get("unit_not_specified", 0)),
            "unit_not_specified_share": round(by_reason.get("unit_not_specified", 0) / n_occ, 4),
            "nodes": int(by_reason.get("", 0)),
            "nodes_share": round(by_reason.get("", 0) / n_occ, 4),
        },
        "network_series_publications": {
            "with_a_unit": int(n_pubs),
            "with_a_node_unit": int(std_per_pub.size),
            "with_two_or_more_standardized_units": int(std_per_pub.ge(2).sum()),
            "with_no_node_unit": int(n_pubs - std_per_pub.size),
            "max_units_on_one_publication": int(pubs.size().max()),
        },
    }


def revision_counts(u: pd.DataFrame, table: pd.DataFrame, rules: us.Rules) -> dict:
    """What the version 2 details did (changes_from_v1), over node units."""
    n = u.loc[u["is_node"]]
    named = n.loc[n["unit_name"].ne("")]
    step0 = named["unit_key"] != named["unit_name"].map(lambda x: us.name_key(x, rules))
    split = table.loc[table["site_split"]]
    groups = split.groupby(["institution_id", "unit_key"])
    return {
        "name_continued_over_commas": int(named["unit_name_segments"].ge(2).sum()),
        "moved_to_most_specific": int(named["moved_to_specific"].sum()),
        "with_a_site": int(named["site"].ne("").sum()),
        "institution_name_removed_from_unit_name_S3_step0": int(step0.sum()),
        "site_split": {
            "unit_keys_split_by_site": int(groups.ngroups),
            "standardized_units_from_them": int(len(split)),
            "of_which_naming_no_site": int(split["site_key"].eq("").sum()),
            "units_in_them": int(split["n_units"].sum()),
            "institutions": int(split["institution_id"].nunique()),
        },
    }


def diagnostics(table: pd.DataFrame, rules: us.Rules, all_names: dict) -> dict:
    """Possible missed merges the rules leave (reported, not acted on): two named standardized
    units of one institution whose unit keys are equal once the word set of one of the
    institution's names (any ROR name, alias, label or acronym, a parent's, or the local
    identifier's) is removed from the longer one. S3 step 0 removes such names from the start
    or end of a unit's name; what is left here sits inside the name ("Seoul National University
    Bundang Hospital")."""
    out = 0
    examples = []
    for inst, g in table.loc[~table["institution_itself"]].groupby("institution_id"):
        sets = {
            frozenset(us.name_key(n, rules).split())
            for n in [*all_names.get(inst, []), str(g["institution_name"].iloc[0])]
            if isinstance(n, str)
        }
        sets.discard(frozenset())
        keys = set(g["unit_key"])
        for k in sorted(keys):
            w = set(k.split())
            hit = next(
                (
                    " ".join(sorted(w - s))
                    for s in sets
                    if s <= w and len(w) > len(s) and " ".join(sorted(w - s)) in keys
                ),
                None,
            )
            if hit is not None:
                out += 1
                if len(examples) < 5:
                    examples.append([inst, k, hit])
    return {"embedded_institution_name_keys_all_names": out, "examples": examples}


def write_outputs(out_data: Path, out_res: Path, units_out, table, summary, record) -> dict:
    out_data.mkdir(parents=True, exist_ok=True)
    out_res.mkdir(parents=True, exist_ok=True)
    f_units, f_table = out_data / "std_units.parquet", out_data / "std_unit_table.parquet"
    units_out.to_parquet(f_units, index=False)
    table.to_parquet(f_table, index=False)
    f_sum = out_res / "summary.json"
    f_sum.write_text(json.dumps(summary, indent=2) + "\n")
    record["outputs_sha256"] = {rel(f): us.sha256_file(f) for f in (f_units, f_table, f_sum)}
    (out_res / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def freeze() -> None:
    """Write the lock: the rules file's SHA-256, before any unit-level network."""
    sha = us.sha256_file(us.CONFIG)
    man = RESULTS / "manifest.json"
    if us.LOCK.exists() and json.loads(us.LOCK.read_text()).get("sha256") != sha and man.exists():
        sys.exit("A build exists with the locked rules; the rules are not frozen again. Stopping.")
    if man.exists() and json.loads(man.read_text()).get("rules_sha256") != sha:
        sys.exit("A build exists with other rules; the rules are not frozen again. Stopping.")
    lock = {
        "frozen_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "file": "config/units_std_v2.yaml",
        "sha256": sha,
        "note": (
            "frozen before any unit-level network was computed (Uday, 30 Nov 2026: S1-S7); "
            "version 2 after the review of the version 1 build"
        ),
    }
    us.LOCK.write_text(json.dumps(lock, indent=2) + "\n")
    print(json.dumps({"sha256": sha}))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("command", choices=["freeze", "build"])
    ap.add_argument("--out", type=Path, help="scratch mode: write everything under DIR")
    args = ap.parse_args(argv)
    if args.command == "freeze":
        freeze()
        return
    out_data = args.out / "data" if args.out else DATA
    out_res = args.out / "results" if args.out else RESULTS
    if (out_res / "check/items.json").exists():
        sys.exit("The check sample is drawn from this build; it is not rebuilt. Stopping.")
    t0 = time.perf_counter()
    cfg = us.load_config()  # refuses unless the rules file equals its lock
    rules = us.rules_from_dict(cfg)
    t = load_inputs(cfg)
    ror_ids = set(t["inst"].loc[t["inst"]["id_kind"].eq("ror"), "institution_id"])
    dump = read_dump(t["paths"]["ror_dump"], ror_ids)
    units_out, table, summary = build(t, rules, dump)
    here = Path(__file__).resolve()
    record = {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "rules": "config/units_std_v2.yaml",
        "supersedes": "config/units_std_v1.yaml (build commit e10141c; never rated)",
        "rules_sha256": us.sha256_file(us.CONFIG),
        "lock": json.loads(us.LOCK.read_text()),
        "inputs_sha256": {rel(p): us.sha256_file(p) for p in t["paths"].values()},
        "code_sha256": {
            rel(here): us.sha256_file(here),
            "src/ai_diabetology/unit_std.py": us.sha256_file(
                ROOT / "src/ai_diabetology/unit_std.py"
            ),
            "src/ai_diabetology/network_explorer.py": us.sha256_file(
                ROOT / "src/ai_diabetology/network_explorer.py"
            ),
            "src/ai_diabetology/geography_v2.py": us.sha256_file(
                ROOT / "src/ai_diabetology/geography_v2.py"
            ),
        },
        "commit": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--", "src", "scripts", "config")),
        "counts": {
            "units": summary["units"]["total"],
            "nodes": summary["units"]["nodes_standardized"],
            "standardized_units": summary["standardized_units"]["total"],
        },
        "seconds": round(time.perf_counter() - t0, 1),
    }
    write_outputs(out_data, out_res, units_out, table, summary, record)
    print(json.dumps({**record["counts"], "seconds": record["seconds"]}))


if __name__ == "__main__":
    main()
