"""Plan step L7b: draw the version 2 gold set and write the two raters' sheets.

About 100 units at random from the final cleaned units (overall accuracy), plus an enriched
draw that brings every keyword-tally domain to about 10 expected reference cases (domain
support); about 250 units. Inclusion probabilities are stored for design weights.

The set is held out: this script prints counts only, and no one working on the prompt opens
the files in data/labels_v2/gold/. The rater sheets show the affiliation text only, in a
different random order for each rater, with no stratum, no model label and no unit ID.

Usage:
    python scripts/revision/l7_draw_gold.py [--without-additions]
Inputs:
    data/labels_v2/units.parquet, outputs_v2/l2_units/summary.json (from l2_build_units.py)
    config/protocol_v2.yaml (gold section), config/prompts/codebook_v2_prompt.md
Outputs (held out):
    data/labels_v2/gold/gold_draw.parquet       unit_id, draw, stratum, inclusion probabilities
    data/labels_v2/gold/gold_unit_ids.txt       IDs only, so other steps can exclude them
    data/labels_v2/gold/rater_keys.parquet      (rater, item) -> unit_id
    data/labels_v2/gold/rater_A.xlsx, rater_B.xlsx
Outputs (counts only):
    outputs_v2/l7_gold/draw_summary.csv, draw_manifest.json
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.labeling_v2 import load_protocol_v2  # noqa: E402

UNITS = ROOT / "data/labels_v2/units.parquet"
L2_SUMMARY = ROOT / "outputs_v2/l2_units/summary.json"
OUT = ROOT / "outputs_v2/l7_gold"


def keyword_tagger():
    """The T0 keyword tally (scripts/revision/t0_codebook_audit.py), used only for strata."""
    path = ROOT / "scripts/revision/t0_codebook_audit.py"
    spec = importlib.util.spec_from_file_location("t0_codebook_audit", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod.tag_unit, mod.FAMILY_TO_V2


CODEBOOK_PROMPT = ROOT / "config/prompts/codebook_v2_prompt.md"


def codebook_table(prompt: Path = CODEBOOK_PROMPT) -> pd.DataFrame:
    text = prompt.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (V\d\d) \| ([^|]+) \| ([^|]+) \|$", text, re.M)
    return pd.DataFrame(rows, columns=["code", "domain", "covers"]).apply(lambda c: c.str.strip())


def codebook_rules(prompt: Path = CODEBOOK_PROMPT) -> list[str]:
    """The 'Decision rules' and 'Reading the text' sections of the prompt the model gets, as
    lines, so the raters apply exactly the same rules (Markdown bold markers removed)."""
    text = prompt.read_text(encoding="utf-8")
    start = text.index("## Decision rules")
    lines = []
    for line in text[start:].splitlines():
        if not line.strip():
            continue
        if line.startswith("## "):
            lines.append(line[3:].strip().upper())
            continue
        indent = "      " if line.startswith("    ") else ""
        lines.append(indent + line.strip().replace("**", ""))
    return lines


def strict_validation(ws) -> int:
    """Make the drop-downs refuse typed values. openpyxl's default lets Excel keep any typed
    text without a warning ('V04', 'V04/V06', 'y'), which the phone page cannot produce.
    Returns the number of drop-downs changed."""
    n = 0
    for dv in ws.data_validations.dataValidation:
        dv.showErrorMessage = True
        dv.errorStyle = "stop"
        dv.errorTitle = "Choose from the list"
        if "Lists!$B" in (dv.formula1 or ""):
            dv.error = "Choose yes, or leave the cell blank."
        else:
            dv.error = "Choose one code from the list, or leave the cell blank."
        n += 1
    return n


def write_sheet(
    path: Path,
    items: pd.DataFrame,
    codes: pd.DataFrame,
    rater: str,
    rules: list[str] | None = None,
    version: str = "2",
    purpose: str = "Gold standard",
    time_needed: str = "about two hours in all",
) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Labels"
    head = ["item", "affiliation", "code", "unresolved", "note"]
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
    for row in items.itertuples(index=False):
        ws.append([row.item, row.unit_text, "", "", ""])
    ws.column_dimensions["A"].width = 7
    ws.column_dimensions["B"].width = 90
    ws.column_dimensions["C"].width = 44
    ws.column_dimensions["D"].width = 12
    ws.column_dimensions["E"].width = 40
    for r in ws.iter_rows(min_row=2, min_col=2, max_col=2):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    n = len(items) + 1
    choices = [f"{c} {d}" for c, d in zip(codes["code"], codes["domain"], strict=True)]
    lists = wb.create_sheet("Lists")
    for i, ch in enumerate(choices, 1):
        lists.cell(row=i, column=1, value=ch)
    lists.cell(row=1, column=2, value="yes")
    lists.sheet_state = "hidden"
    dv = DataValidation(type="list", formula1=f"=Lists!$A$1:$A${len(choices)}", allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"C2:C{n}")
    dv2 = DataValidation(type="list", formula1="=Lists!$B$1:$B$1", allow_blank=True)
    ws.add_data_validation(dv2)
    dv2.add(f"D2:D{n}")
    strict_validation(ws)

    cb = wb.create_sheet("Codebook", 1)
    cb.append(["code", "domain", "covers"])
    for c in cb[1]:
        c.font = Font(bold=True)
    for row in codes.itertuples(index=False):
        cb.append([row.code, row.domain, row.covers])
    cb.column_dimensions["A"].width = 7
    cb.column_dimensions["B"].width = 42
    cb.column_dimensions["C"].width = 110
    for r in cb.iter_rows(min_row=2, min_col=3, max_col=3):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")

    rules_text = rules if rules is not None else codebook_rules()
    rules = wb.create_sheet("Rules", 2)
    for line in rules_text:
        rules.append([line])
    rules.column_dimensions["A"].width = 130
    for r in rules.iter_rows():
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if c.value and c.value.isupper():
                c.font = Font(bold=True)

    ins = wb.create_sheet("Instructions", 0)
    lines = [
        f"{purpose}, codebook version {version}: rater {rater}",
        "",
        f"Label each affiliation with one code from codebook version {version}. The codes and "
        "what each covers are on the Codebook sheet; the decision rules, applied in order, are "
        "on the Rules sheet. They are the same rules the model is given.",
        "Work alone. Do not discuss items with the other rater, and do not look up model "
        "labels, until both of you have finished.",
        "Judge only from the text shown. Choose a code from the list in the 'code' column.",
        "If the text does not let you decide between codes, still give your best code and "
        "put 'yes' in 'unresolved'. Use 'note' for anything you want to record.",
        f"About 30 seconds an item; {time_needed}. Save the file and return it.",
    ]
    for line in lines:
        ins.append([line])
    ins["A1"].font = Font(bold=True, size=13)
    ins.column_dimensions["A"].width = 120
    for r in ins.iter_rows(min_row=2):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.active = 1
    wb.save(path)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument(
        "--without-additions",
        action="store_true",
        help="draw although the 69 recovered PMIDs are not yet in the unit table",
    )
    args = ap.parse_args()
    protocol = load_protocol_v2()
    g = protocol["gold"]
    gold_dir = ROOT / g["dir"]
    if (gold_dir / "gold_draw.parquet").exists():
        sys.exit(f"{gold_dir}/gold_draw.parquet exists: the gold set is drawn once. Stopping.")
    l2 = json.loads(L2_SUMMARY.read_text())
    if "additions_file" not in l2 and not args.without_additions:
        sys.exit(
            "The unit table was built without the 69 recovered PMIDs (plan L1). Fetch them, "
            "re-run l2_build_units.py --additions ..., then draw. Or pass --without-additions."
        )

    units = pd.read_parquet(UNITS, columns=["unit_id", "unit_text"])
    tag_unit, family_to_v2 = keyword_tagger()
    fam = units["unit_text"].map(lambda t: tag_unit(t)["family"])
    units["stratum"] = fam.map(lambda f: family_to_v2.get(f, "V23 Unit Not Specified")[:3])

    rng = np.random.default_rng(int(g["seed"]))
    n_total = len(units)
    n_random = int(g["random_n"])
    random_ids = set(rng.choice(units["unit_id"].to_numpy(), size=n_random, replace=False))
    target = float(g["enriched_expected_per_domain"])
    pi_r = n_random / n_total

    rows, summary = [], []
    for stratum, grp in units.groupby("stratum", sort=True):
        n_h = len(grp)
        expected = n_random * n_h / n_total
        r_h = int(grp["unit_id"].isin(random_ids).sum())
        k = max(0, math.ceil(target - expected))
        pool = grp.loc[~grp["unit_id"].isin(random_ids), "unit_id"].to_numpy()
        k = min(k, len(pool))
        picked = set(rng.choice(pool, size=k, replace=False)) if k else set()
        pi_e = k / len(pool) if len(pool) else 0.0
        for u in grp["unit_id"]:
            if u in random_ids or u in picked:
                rows.append(
                    {
                        "unit_id": u,
                        "draw": "random" if u in random_ids else "enriched",
                        "stratum": stratum,
                        "pi_random": pi_r,
                        "pi_enriched_given_not_random": pi_e,
                        "pi_total": pi_r + (1 - pi_r) * pi_e,
                    }
                )
        summary.append(
            {
                "stratum": stratum,
                "units_in_frame": n_h,
                "expected_from_random": round(expected, 2),
                "random_drawn": r_h,
                "enriched_drawn": k,
                "pi_enriched_given_not_random": pi_e,
            }
        )
    draw = pd.DataFrame(rows).merge(units[["unit_id", "unit_text"]], on="unit_id")

    gold_dir.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    draw.drop(columns=["unit_text"]).to_parquet(gold_dir / "gold_draw.parquet", index=False)
    (gold_dir / "gold_unit_ids.txt").write_text("\n".join(sorted(draw["unit_id"])) + "\n")
    codes = codebook_table()
    keys = []
    for i, rater in enumerate(["A", "B"][: int(g["raters"])]):
        order = draw.sample(frac=1, random_state=int(g["seed"]) + 1 + i).reset_index(drop=True)
        order["item"] = np.arange(1, len(order) + 1)
        write_sheet(gold_dir / f"rater_{rater}.xlsx", order, codes, rater)
        keys.append(order[["item", "unit_id"]].assign(rater=rater))
    pd.concat(keys).to_parquet(gold_dir / "rater_keys.parquet", index=False)

    pd.DataFrame(summary).to_csv(OUT / "draw_summary.csv", index=False)
    manifest = {
        "drawn_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "seed": int(g["seed"]),
        "units_in_frame": n_total,
        "units_table_sha256": hashlib.sha256(UNITS.read_bytes()).hexdigest(),
        "random": int((draw["draw"] == "random").sum()),
        "enriched": int((draw["draw"] == "enriched").sum()),
        "total": len(draw),
        "additions_in_frame": "additions_file" in l2,
        "codebook_prompt_sha256": hashlib.sha256(CODEBOOK_PROMPT.read_bytes()).hexdigest(),
    }
    (OUT / "draw_manifest.json").write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))
    print(pd.DataFrame(summary).to_string(index=False))


if __name__ == "__main__":
    main()
