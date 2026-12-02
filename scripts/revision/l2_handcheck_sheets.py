"""Plan step L2 hand checks: sheets to fill, and the answers copied back to the CSVs.

Excel on a Mac opens UTF-8 CSV files in the wrong encoding, which garbles accented names, so
the checker fills an .xlsx copy or the phone page; the CSV stays the record.

Usage:
    python scripts/revision/l2_handcheck_sheets.py export
    python scripts/revision/l2_handcheck_sheets.py import [--partial]
    python scripts/revision/l2_handcheck_sheets.py recheck
    python scripts/revision/l2_handcheck_sheets.py import-page --answers DIR [--partial]
    python scripts/revision/l2_handcheck_sheets.py compare
Files (outputs_v2/l2_units/):
    handcheck_mappings_200.csv / .xlsx   200 strings a removal rule touched
    handcheck_splits_100.csv / .xlsx     100 split strings
    handcheck_recheck.csv                the sampled strings a rule fix changed after the draw,
                                         as they are now (judged after the other rows)
    handcheck_page_answers.json          the phone page's answers as read back, one per row
    handcheck_agreement.json             the first author's answers against the blind second reading
    handcheck_flagged_rows.csv           every row either reader marked no
The page (go day, 25 Nov 2026) keeps one document per row, id <m|s|r>-<string_id>-<part>;
DIR holds them as JSON files, as the ArtifactData tool saves them.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs_v2/l2_units"
KEY = ["string_id", "part_index"]

INSTRUCTIONS = {
    "mappings": [
        "Hand check of the string cleaning (plan L2): 200 strings that a removal rule touched.",
        "Each row is one cleaned unit. Compare raw_string with unit_text.",
        "Mark yes if unit_text keeps all of the affiliation (department, institution, city, "
        "country and so on) and the only things removed are e-mail addresses, the words that "
        "introduce them (such as 'Electronic address:'), footnote markers, identifier tags "
        "(GRID, ISNI, Ringgold, ROR) and HTML codes.",
        "Mark no if anything else was removed or changed, if one of those things was left in, "
        "or if the row holds the wrong part of the string. Say what in the note column.",
        "The rules column names the rules that fired. A string split into parts has one row "
        "per part.",
        "Work alone; do not change any column except ok_yes_no and note.",
    ],
    "splits": [
        "Hand check of the splitting (plan L2): 100 strings split into several affiliations.",
        "Each row is one part of a split string.",
        "Mark yes if the part is one complete affiliation and the split is in the right place.",
        "Mark no if the part is only a piece of an affiliation (for example a department cut "
        "off from its hospital), if it still holds two affiliations, or if text was lost at "
        "the split. Say what in the note column.",
        "Work alone; do not change any column except ok_yes_no and note.",
    ],
}
FILES = {"mappings": "handcheck_mappings_200", "splits": "handcheck_splits_100"}
RECHECK = OUT / "handcheck_recheck.csv"
PAGE_RECORD = OUT / "handcheck_page_answers.json"
SECOND_READING = OUT / "handcheck_second_reading.csv"
PREFIX = {"m": "mappings", "s": "splits", "r": "recheck"}
CSV_COLUMNS = ["string_id", "raw_string", "part_index", "unit_text", "ok_yes_no", "note"]


def has_answers(df: pd.DataFrame) -> bool:
    return df["ok_yes_no"].fillna("").astype(str).str.strip().ne("").any()


def write_sheet(csv: pd.DataFrame, path: Path, kind: str) -> None:
    wb = Workbook()
    ins = wb.active
    ins.title = "Instructions"
    for i, line in enumerate(INSTRUCTIONS[kind], start=1):
        ins.cell(row=i, column=1, value=line).alignment = Alignment(wrap_text=True)
    ins.column_dimensions["A"].width = 110
    ws = wb.create_sheet("Check")
    cols = list(csv.columns)
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for row in csv.itertuples(index=False):
        ws.append(["" if pd.isna(v) else str(v) for v in row])
    widths = {"string_id": 15, "part_index": 6, "raw_string": 60, "unit_text": 50, "rules": 18}
    for j, name in enumerate(cols, start=1):
        letter = ws.cell(row=1, column=j).column_letter
        ws.column_dimensions[letter].width = widths.get(name, 12 if name == "ok_yes_no" else 40)
        for cell in ws[letter][1:]:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
            cell.number_format = "@"
    ok_col = ws.cell(row=1, column=cols.index("ok_yes_no") + 1).column_letter
    dv = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    dv.add(f"{ok_col}2:{ok_col}{len(csv) + 1}")
    ws.add_data_validation(dv)
    ws.freeze_panes = "A2"
    wb.active = wb.index(ws)
    wb.save(path)


def read_answers(path: Path) -> pd.DataFrame:
    ws = load_workbook(path, read_only=True)["Check"]
    rows = list(ws.iter_rows(values_only=True))
    df = pd.DataFrame(rows[1:], columns=rows[0])
    df["part_index"] = df["part_index"].astype(str)
    for c in ("ok_yes_no", "note"):
        df[c] = df[c].fillna("").astype(str).str.strip()
    df["ok_yes_no"] = df["ok_yes_no"].str.lower()
    return df[KEY + ["ok_yes_no", "note"]]


def merge_answers(csv: pd.DataFrame, answers: pd.DataFrame, partial: bool) -> pd.DataFrame:
    """Copy ok_yes_no and note from the sheet into the CSV rows, matched on string and part."""
    bad = sorted(set(answers["ok_yes_no"]) - {"yes", "no", ""})
    if bad:
        sys.exit(f"ok_yes_no must be yes or no; found {bad}")
    base = csv.drop(columns=["ok_yes_no", "note"]).astype({"part_index": str})
    merged = base.merge(answers, on=KEY, how="left", validate="one_to_one")
    if len(merged) != len(csv) or merged["ok_yes_no"].isna().any():
        sys.exit("The sheet's rows do not match the CSV (string_id, part_index).")
    blank = int((merged["ok_yes_no"] == "").sum())
    if blank and not partial:
        sys.exit(f"{blank} rows have no answer yet; finish them or pass --partial.")
    return merged[list(csv.columns)]


def recheck_rows(sample_ids: set[str], changed_ids: set[str], string_map: pd.DataFrame):
    """The sampled strings a rule fix changed after the draw, one row per unit as they are now."""
    ids = sample_ids & changed_ids
    rows = string_map[string_map["string_id"].isin(ids)].sort_values(["string_id", "part_index"])
    rows = rows.assign(part_index=rows["part_index"].astype(str), ok_yes_no="", note="")
    return rows[CSV_COLUMNS].reset_index(drop=True)


def read_page_answers(folder: Path) -> list[dict]:
    """The page's answer documents; the file name is the document id."""
    docs = []
    for f in sorted(folder.glob("*.json")):
        d = json.loads(f.read_text())
        sheet = PREFIX.get(f.stem[:1])
        if sheet != d.get("sheet") or f.stem != f"{f.stem[:1]}-{d['string_id']}-{d['part_index']}":
            sys.exit(f"{f.name}: the document id does not match its fields")
        keep = ("sheet", "string_id", "part_index", "ok", "note", "at")
        docs.append({"id": f.stem, **{k: d.get(k, "") for k in keep}})
    if not docs:
        sys.exit(f"No answer documents in {folder}")
    return docs


def page_answers(csv: pd.DataFrame, docs: list[dict], sheet: str) -> pd.DataFrame:
    """One sheet's answers lined up with its CSV rows; a row with no document is blank."""
    cols = KEY + ["ok_yes_no", "note"]
    got = pd.DataFrame([d for d in docs if d["sheet"] == sheet])
    if got.empty:
        got = pd.DataFrame(columns=cols)
    got = got.rename(columns={"ok": "ok_yes_no"})[cols].astype({"part_index": str})
    keys = csv[KEY].astype({"part_index": str})
    stray = got.merge(keys, on=KEY, how="left", indicator=True)["_merge"].eq("left_only")
    if stray.any():
        sys.exit(f"{int(stray.sum())} {sheet} answers match no row of the CSV.")
    out = keys.merge(got, on=KEY, how="left", validate="one_to_one")
    for c in ("ok_yes_no", "note"):
        out[c] = out[c].fillna("").astype(str).str.strip()
    out["ok_yes_no"] = out["ok_yes_no"].str.lower()
    return out


def compare(human: pd.DataFrame, second: pd.DataFrame) -> tuple[dict, pd.DataFrame]:
    """The first author's answers against the blind second reading, row by row (sheet, string,
    part)."""
    keys = ["sheet"] + KEY
    second = second.assign(
        sheet=second["source_file"].map(lambda s: "mappings" if "mappings" in s else "splits"),
        part_index=second["part_index"].astype(str),
    )
    both = human.merge(second, on=keys, how="outer", validate="one_to_one", indicator=True)
    if not both["_merge"].eq("both").all() or both["ok_yes_no"].eq("").any():
        sys.exit("The answers and the second reading do not cover the same rows, all answered.")
    h, s = both["ok_yes_no"].eq("no"), both["final"].eq("no")
    result = {}
    for name, part in [("all", both)] + list(both.groupby("sheet")):
        ph, ps = part["ok_yes_no"].eq("no"), part["final"].eq("no")
        result[name] = {
            "rows": len(part),
            "agree": int((ph == ps).sum()),
            "both_yes": int((~ph & ~ps).sum()),
            "both_no": int((ph & ps).sum()),
            "only_uday_no": int((ph & ~ps).sum()),
            "only_second_reading_no": int((~ph & ps).sum()),
        }
    reason = both["reader_1_problem"].fillna("")
    for c in ("reader_2_problem", "judge_reasons"):
        reason = reason.where(reason.ne(""), both[c].fillna(""))
    flagged = both[h | s].assign(second_reading_reason=reason.where(s, "")[h | s])
    flagged = flagged.rename(columns={"ok_yes_no": "uday", "note": "uday_note", "final": "second"})
    cols = keys + ["unit_text", "uday", "uday_note", "second", "second_reading_reason"]
    return result, flagged[cols].sort_values(keys).reset_index(drop=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["export", "import", "recheck", "import-page", "compare"])
    ap.add_argument("--partial", action="store_true")
    ap.add_argument("--answers", type=Path, help="folder of the page's answer documents")
    args = ap.parse_args()
    if args.command == "recheck":
        if RECHECK.exists() and has_answers(pd.read_csv(RECHECK, dtype=str)):
            sys.exit(f"{RECHECK.name} already has answers; not overwritten.")
        sample = set()
        for stem in FILES.values():
            sample |= set(pd.read_csv(OUT / f"{stem}.csv", dtype=str)["string_id"])
        changed = set(pd.read_csv(OUT / "changed_since_last_build.csv", dtype=str)["string_id"])
        smap = pd.read_parquet(ROOT / "data/labels_v2/string_units.parquet")
        rows = recheck_rows(sample, changed, smap)
        rows.to_csv(RECHECK, index=False)
        print(
            f"Wrote {RECHECK.relative_to(ROOT)} ({rows['string_id'].nunique()} strings, "
            f"{len(rows)} rows)"
        )
        return
    if args.command == "import-page":
        if not args.answers:
            sys.exit("import-page needs --answers DIR")
        docs = read_page_answers(args.answers)
        targets = {k: OUT / f"{v}.csv" for k, v in FILES.items()} | {"recheck": RECHECK}
        merged = {}
        for sheet, csv_path in targets.items():
            csv = pd.read_csv(csv_path, dtype=str)
            # The re-check comes last, so it may still be open when the rest is complete.
            partial = args.partial or sheet == "recheck"
            merged[sheet] = merge_answers(csv, page_answers(csv, docs, sheet), partial)
        PAGE_RECORD.write_text(json.dumps(docs, indent=1, ensure_ascii=False) + "\n")
        print(f"Wrote {PAGE_RECORD.relative_to(ROOT)} ({len(docs)} answers)")
        for sheet, csv_path in targets.items():
            merged[sheet].to_csv(csv_path, index=False)
            counts = merged[sheet]["ok_yes_no"].replace("", "blank").value_counts().to_dict()
            print(f"{csv_path.relative_to(ROOT)}: {counts}")
        return
    if args.command == "compare":
        human = pd.concat(
            pd.read_csv(OUT / f"{stem}.csv", dtype=str, keep_default_na=False).assign(sheet=k)
            for k, stem in FILES.items()
        )
        second = pd.read_csv(SECOND_READING, dtype=str)
        result, flagged = compare(human, second)
        (OUT / "handcheck_agreement.json").write_text(json.dumps(result, indent=2) + "\n")
        flagged.to_csv(OUT / "handcheck_flagged_rows.csv", index=False)
        print(json.dumps(result["all"]), f"; {len(flagged)} rows flagged by either reader")
        return
    for kind, stem in FILES.items():
        csv_path, xlsx_path = OUT / f"{stem}.csv", OUT / f"{stem}.xlsx"
        csv = pd.read_csv(csv_path, dtype=str)
        if args.command == "export":
            if has_answers(csv):
                sys.exit(f"{csv_path.name} already has answers; not exporting over them.")
            if xlsx_path.exists() and has_answers(read_answers(xlsx_path)):
                sys.exit(f"{xlsx_path.name} already has answers; not overwritten.")
            write_sheet(csv, xlsx_path, kind)
            print(f"Wrote {xlsx_path.relative_to(ROOT)} ({len(csv)} rows)")
        else:
            merged = merge_answers(csv, read_answers(xlsx_path), args.partial)
            merged.to_csv(csv_path, index=False)
            counts = merged["ok_yes_no"].replace("", "blank").value_counts().to_dict()
            print(f"{csv_path.relative_to(ROOT)}: {counts}")


if __name__ == "__main__":
    main()
