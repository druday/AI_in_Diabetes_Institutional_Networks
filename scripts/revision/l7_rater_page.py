"""Plan step L7: a rater's gold items for the phone rating page, and the answers read back.

The phone page keeps the rater's items and answers in its own private store. This script moves
them without anyone working on the prompt reading the items: it prints counts and hashes only.

Usage:
    python scripts/revision/l7_rater_page.py items --rater A --out PATH
    python scripts/revision/l7_rater_page.py import --rater A --answers DIR --store FILE
    python scripts/revision/l7_rater_page.py strict-dropdowns --rater B
items   reads data/labels_v2/gold/rater_<R>.xlsx (Labels sheet) and writes PATH, the JSON
        document the page reads: {rater, n, items_sha256, items: [{item, text}]}. It stops if the
        workbook already holds a code, so a rater labels in one place only.
import  reads DIR, the page's answer documents as JSON files (id <R>-<item, 3 digits>, as the
        ArtifactData tool saves them), and writes data/labels_v2/gold/rater_<R>_page.csv with the
        workbook's columns: item, code, unresolved (yes or blank), note, at. FILE is the page's
        gold/rater_<R> document, saved as a file; import stops unless its items hash to the
        workbook's. Answers and the store are read to files only, never inline. Also writes
        outputs_v2/l7_gold/rater_<R>_import.json (counts and the CSV's sha256 only).
strict-dropdowns  makes an existing workbook's code and unresolved drop-downs refuse typed
        values (go-day review, 25 Nov 2026); no cell is changed.
--set fresh  works on the fresh sample's workbooks instead (data/labels_v2/fresh/, records in
        outputs_v2/l7_fresh/; l7_fresh_rater.py, 26 Nov 2026). --set fresh2: the second fresh
        sample, the re-test (data/labels_v2/fresh2/, outputs_v2/l7_fresh2/). --set final: the final
        validation set (data/labels_v2/final/, outputs_v2/l7_final/). --set audit: the human
        audit of adjudicated labels (data/labels_v2/audit_v2_1/, outputs_v2/l6_audit/; plan L6).
        For the audit, import refuses once the audit is scored (outputs_v2/l6_audit/score/ or the
        overrides file exists), so the scored answers are never overwritten.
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

import pandas as pd
from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "data/labels_v2/gold"
MANIFESTS = ROOT / "outputs_v2/l7_gold"
SETS = {
    "gold": (GOLD, MANIFESTS),
    "fresh": (ROOT / "data/labels_v2/fresh", ROOT / "outputs_v2/l7_fresh"),
    "fresh2": (ROOT / "data/labels_v2/fresh2", ROOT / "outputs_v2/l7_fresh2"),
    "final": (ROOT / "data/labels_v2/final", ROOT / "outputs_v2/l7_final"),
    "audit": (ROOT / "data/labels_v2/audit_v2_1", ROOT / "outputs_v2/l6_audit"),
}
CODES = {f"V{i:02d}" for i in range(1, 24)}


def doc_id(rater: str, item: int) -> str:
    return f"{rater}-{item:03d}"


def read_items(path: Path, rater: str) -> dict:
    """The rater's items, in the workbook's own order, as the page's store document."""
    wb = load_workbook(path, read_only=True)
    title = str(next(wb["Instructions"].iter_rows(values_only=True))[0] or "")
    if not title.endswith(f"rater {rater}"):
        sys.exit(f"{path.name} is not the workbook of rater {rater}.")
    rows = list(wb["Labels"].iter_rows(values_only=True))
    head = [str(h) for h in rows[0]]
    if head[:5] != ["item", "affiliation", "code", "unresolved", "note"]:
        sys.exit(f"{path.name}: unexpected Labels columns {head}")
    body = [dict(zip(head, r, strict=False)) for r in rows[1:] if r and r[0] is not None]
    filled = sum(1 for r in body if str(r.get("code") or "").strip())
    if filled:
        sys.exit(f"{path.name} already holds {filled} codes; rate in one place only.")
    items = [{"item": int(r["item"]), "text": str(r["affiliation"])} for r in body]
    numbers = [it["item"] for it in items]
    if numbers != list(range(1, len(items) + 1)):
        sys.exit(f"{path.name}: items are not numbered 1..{len(items)} in order.")
    canonical = json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode()
    return {
        "rater": rater,
        "n": len(items),
        "items_sha256": hashlib.sha256(canonical).hexdigest(),
        "items": items,
    }


def saved_at(value: str) -> datetime | None:
    """A save time with its time zone, or None (a time without a zone cannot be compared)."""
    try:
        t = datetime.fromisoformat(value)
    except ValueError:
        return None
    return t if t.tzinfo is not None else None


def read_answers(folder: Path, rater: str, n: int, not_before: str | None = None) -> pd.DataFrame:
    """The page's answers, one row per item 1..n; an item with no answer is blank. With
    not_before (when the set's workbooks were written), an answer saved earlier, or with no time,
    stops the import: it belongs to another set's items (review of 26 Nov 2026, before the
    re-test's draw: a page store reused across sets would carry the first test's answers)."""
    start = saved_at(not_before) if not_before else None
    files = sorted(folder.glob("*.json"))
    if not files:
        sys.exit(
            f"No answer documents in {folder}; ArtifactData saves them under <out_dir>/answers/"
        )
    got = {}
    for f in files:
        d = json.loads(f.read_text())
        item = d.get("item")
        if not isinstance(item, int) or not 1 <= item <= n or f.stem != doc_id(rater, item):
            sys.exit(f"{f.name}: not an answer of rater {rater} for an item 1..{n}")
        if d.get("rater") != rater:
            sys.exit(f"{f.name}: rater {d.get('rater')!r}, expected {rater}")
        code = str(d.get("code") or "").strip()
        if code and code not in CODES:
            sys.exit(f"{f.name}: code {code!r} is not one of V01-V23")
        at = saved_at(str(d.get("at") or ""))
        if start is not None and (at is None or at < start):
            sys.exit(
                f"{f.name}: saved {d.get('at') or 'at no time'}, before this set's workbooks were "
                f"written ({not_before}): an answer to other items. Stopping."
            )
        got[item] = {
            "code": code,
            "unresolved": "yes" if d.get("unresolved") is True else "",
            "note": re.sub(r"\s+", " ", str(d.get("note") or "")).strip(),
            "at": str(d.get("at") or ""),
        }
    blank = {"code": "", "unresolved": "", "note": "", "at": ""}
    return pd.DataFrame([{"item": i, **got.get(i, blank)} for i in range(1, n + 1)])


def import_record(answers: pd.DataFrame, workbook_doc: dict, csv_path: Path) -> dict:
    """Counts and hashes only, so a later re-import shows whether a rater's labels changed."""
    ats = sorted(a for a in answers["at"] if a)
    return {
        "rater": workbook_doc["rater"],
        "n": workbook_doc["n"],
        "coded": int(answers["code"].ne("").sum()),
        "unresolved": int(answers["unresolved"].eq("yes").sum()),
        "with_note": int(answers["note"].ne("").sum()),
        # 'at' is overwritten on every save: these are the earliest and latest last saves
        "earliest_last_save": ats[0] if ats else "",
        "last_save": ats[-1] if ats else "",
        "items_sha256": workbook_doc["items_sha256"],
        "csv_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }


def check_store(path: Path, workbook_doc: dict) -> None:
    """Stop unless the items the page served are the workbook's items, unchanged: an Editor can
    republish the page, so the answers are trusted only against the items they were given."""
    stored = json.loads(path.read_text())
    items = stored.get("items")
    canonical = json.dumps(items, ensure_ascii=False, separators=(",", ":")).encode()
    if (
        stored.get("rater") != workbook_doc["rater"]
        or hashlib.sha256(canonical).hexdigest() != workbook_doc["items_sha256"]
        or stored.get("items_sha256") != workbook_doc["items_sha256"]
    ):
        sys.exit(f"{path.name}: the page's items are not the workbook's items. Stopping.")


def strict_dropdowns(path: Path) -> int:
    """Apply l7_draw_gold.strict_validation to a workbook already written; cells untouched."""
    spec = importlib.util.spec_from_file_location(
        "l7_draw_gold", ROOT / "scripts/revision/l7_draw_gold.py"
    )
    l7 = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(l7)
    lock = path.with_name("~$" + path.name)
    if lock.exists():
        sys.exit(f"{path.name} is open in Excel; close it first.")
    wb = load_workbook(path)
    n = l7.strict_validation(wb["Labels"])
    wb.save(path)
    return n


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["items", "import", "strict-dropdowns"])
    ap.add_argument("--rater", required=True, choices=["A", "B"])
    ap.add_argument("--set", default="gold", choices=sorted(SETS))
    ap.add_argument("--out", type=Path)
    ap.add_argument("--answers", type=Path)
    ap.add_argument(
        "--store", type=Path, help="the page's gold/rater_<R> document, saved as a file"
    )
    args = ap.parse_args()
    folder, manifests = SETS[args.set]
    workbook = folder / f"rater_{args.rater}.xlsx"
    if args.command == "strict-dropdowns":
        print(f"{workbook.name}: {strict_dropdowns(workbook)} drop-downs now refuse typed values")
        return
    doc = read_items(workbook, args.rater)
    if args.command == "items":
        if not args.out:
            sys.exit("items needs --out PATH")
        args.out.write_text(json.dumps(doc, ensure_ascii=False) + "\n")
        print(f"rater {args.rater}: {doc['n']} items, items_sha256 {doc['items_sha256'][:12]}")
        return
    if not args.answers or not args.store:
        sys.exit("import needs --answers DIR and --store FILE")
    if args.set == "audit" and (
        (manifests / "score").exists() or (folder / "overrides.parquet").exists()
    ):
        sys.exit("The audit has been scored; its answers are not imported again. Stopping.")
    check_store(args.store, doc)
    books = manifests / "workbooks.json"
    not_before = json.loads(books.read_text())["written_at"] if books.exists() else None
    if args.set != "gold" and not not_before:
        sys.exit(f"No workbooks record in {manifests.relative_to(ROOT)}. Stopping.")
    answers = read_answers(args.answers, args.rater, doc["n"], not_before)
    out = folder / f"rater_{args.rater}_page.csv"
    answers.to_csv(out, index=False)
    coded = int(answers["code"].ne("").sum())
    unresolved = int(answers["unresolved"].eq("yes").sum())
    record = import_record(answers, doc, out)
    manifests.mkdir(parents=True, exist_ok=True)
    (manifests / f"rater_{args.rater}_import.json").write_text(json.dumps(record, indent=2) + "\n")
    print(f"rater {args.rater}: {coded} of {doc['n']} coded, {unresolved} unresolved -> {out.name}")
    print(f"csv sha256 {record['csv_sha256']}")


if __name__ == "__main__":
    main()
