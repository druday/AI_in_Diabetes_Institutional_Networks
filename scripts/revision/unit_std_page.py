"""Standardized units: build rater A's page for the blind hand check of the merges, once.

The page is the L6 audit and label-check pages' pattern (template and script in
scripts/revision/unit_std_page/): one pair at a time, the institution's name and the two unit
names, the verdicts Same / Different / Can't tell, an optional note, keyboard shortcuts, a
progress count, Back / Next / Next open; the hand-check rules verbatim at the top (collapsible)
and in the Rules tab, with one added line on the affiliation shown below each name
(config/units_std_v2.yaml check.page_line, to confirm with the first author before
publishing). Items are read from the store document unitcheck/rater_A (the items file
outputs_v2/unit_std/v2/check/items.json, written to the store with the ArtifactData tool);
each answer is saved to answers/A-<item, 3 digits>. The page holds no item and nothing of the
key (outputs_v2/unit_std/v2/check/key.json): the build checks it.

Refuses unless the check sample is drawn (scripts/revision/unit_std_check.py draw), and unless
the page has not been built yet.

Writes, read-only, to outputs_v2/unit_std/v2/check/page/:
    rater_A.html       the page, to publish as a new artifact with its own store
    page_record.json   sha256 of the page, the items file, the template, the script and this
                       builder; the store document; the capabilities to declare; the time

Usage:
    python scripts/revision/unit_std_page.py [--out DIR]   (--out: scratch mode, as
                                                            unit_std_check.py --out)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = Path(__file__).resolve().parent / "unit_std_page"
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import unit_std as us  # noqa: E402

RATER = "A"
STORE_DOC = "unitcheck/rater_A"
MAX_STORE_BYTES = 200 * 1024  # the store's limit is 256 KiB a document

# The line added to the agreed rules (config/units_std_v2.yaml check.page_line; the first author
# to confirm).
CONTEXT_LINE = (
    "Below each name is the rest of its affiliation as written, without the address. Use it to "
    "tell named sites or branches apart."
)

# The hand-check rules agreed with the first author (30 Nov 2026), verbatim, and the added line
# after the first.
RULES = [
    {
        "term": "",
        "text": "Each item shows two unit names from the same institution (with the "
        "institution's name). Answer: Same, Different or Can't tell. Optionally add a note.",
    },
    {"term": "", "text": CONTEXT_LINE},
    {
        "term": "SAME",
        "text": "the same unit written differently: spelling, abbreviation, punctuation, word "
        "order, an acronym added or used alone, a translation, or the same name with or without "
        "its address, city, country or the institution's name. Examples: \"Dept. of "
        'Ophthalmology" and "Department of Ophthalmology"; "CIBERDEM" and "CIBER de '
        'Diabetes y Enfermedades Metabólicas Asociadas".',
    },
    {
        "term": "DIFFERENT",
        "text": "two different units: two differently named departments, divisions, centers, "
        'institutes or laboratories (e.g. "Department of Urology" and "Department of General '
        'Surgery"); a unit and the unit it belongs to (e.g. "Division of Endocrinology" and '
        '"Department of Medicine"; a laboratory and its department); a center and a department '
        'in similar fields (e.g. "Diabetes Center" and "Department of Endocrinology"); '
        "different named sites or branches.",
    },
    {
        "term": "CAN'T TELL",
        "text": "the names alone do not settle it (for example a probable renaming, or an "
        "acronym you cannot place).",
    },
    {
        "term": "",
        "text": "Use only the names and widely known acronyms. Ignore the domain. You will not "
        "see whether the rules merged the pair.",
    },
]
CHOICES = [
    {"code": "same", "label": "Same", "keys": ["s", "1"]},
    {"code": "different", "label": "Different", "keys": ["d", "2"]},
    {"code": "cant_tell", "label": "Can't tell", "keys": ["c", "3"]},
]
SECONDS = 10


def howto(n: int) -> list[str]:
    minutes = round(n * SECONDS / 60 / 5) * 5
    return [
        "Unit check: rater A.",
        f"{n} pairs of unit names. Both names of a pair come from one institution, whose name "
        "is shown above them. Below each name, in grey, is the rest of its affiliation as "
        "written (without the address); a dash means the affiliation names nothing else.",
        "Tap Same, Different or Can't tell (keys S, D, C or 1, 2, 3). The answer is saved at "
        "once and the next open item opens. To add a note, type it before you tap, or come back "
        "to the item (key N moves to the note; Esc leaves it).",
        "Back and Next (keys ← and →) move one item; Next open (Enter) goes to the next item "
        "without an answer; R opens and closes the rules. Go to opens an item by its number.",
        "Work alone, and do not look up how the rules treated a pair until you have finished.",
        f"About {SECONDS} seconds an item; about {minutes} minutes in all. You can stop and "
        "come back at any time.",
        "Every tap saves at once, on the phone or the Mac; the page opens at the first item "
        "that is not done. If an item could not be saved, a red line at the bottom names it: go "
        "back to it and tap your choice again.",
    ]


def page_data(n: int) -> dict:
    return {
        "rater": RATER,
        "items_doc": STORE_DOC,
        "n": n,
        "choices": CHOICES,
        "rules": RULES,
        "howto": howto(n),
    }


def build(template: str, script: str, data: dict) -> str:
    for marker in ("/*DATA*/", "<!--SCRIPT-->"):
        if template.count(marker) != 1:
            raise us.FrozenError(f"The page template does not hold {marker!r} once.")
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return template.replace("/*DATA*/", blob).replace("<!--SCRIPT-->", script)


# what the key holds and the page must not
KEY_WORDS = (
    "kept_apart",
    "kept apart",
    "std_unit",
    "jaccard",
    "key.json",
    '"kind"',
    "close pair",
    "merged pair",
)
STD_ID = re.compile(r"\bsu[0-9a-f]{12}\b")


def blinding_problems(page: str, key: dict, items: dict) -> list[str]:
    """What of the key, or of the items, the page holds; empty when it holds none."""
    out = [w for w in KEY_WORDS if w in page]
    if STD_ID.search(page):
        out.append("a standardized unit ID")
    if page.count("merged") != 1:  # only in the rules' last line
        out.append(f"'merged' {page.count('merged')} times")
    for p in key["pairs"]:
        if str(p["institution_id"]) in page:
            out.append(f"institution ID {p['institution_id']}")
    for it in items["items"]:
        if it["institution"] and it["institution"] in page:
            out.append(f"item {it['item']}'s institution")
    return out


def check_page(page: str, key: dict, items: dict, n: int) -> None:
    problems = blinding_problems(page, key, items)
    if problems:
        raise us.FrozenError(f"The page is not blind: {problems[:5]}.")
    for good in (
        f'"items_doc": "{STORE_DOC}"',
        "<title>Rater A Unit Check</title>",
        "Loading your items",
        f'"n": {n}',
        "You will not see whether the rules merged the pair.",
        CONTEXT_LINE,
    ):
        if good not in page:
            raise us.FrozenError(f"The page lacks {good!r}.")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, help="scratch mode")
    args = ap.parse_args(argv)
    results = (args.out / "results") if args.out else ROOT / "outputs_v2/unit_std/v2"
    check = results / "check"
    page_dir = check / "page"
    if page_dir.exists():
        sys.exit("The unit check page has been built already. It is built once.")
    f_items, f_key, f_draw = check / "items.json", check / "key.json", check / "draw_manifest.json"
    if not f_draw.exists():
        sys.exit("The check sample is not drawn yet (unit_std_check.py draw). Stopping.")
    draw = json.loads(f_draw.read_text())
    if us.sha256_file(f_items) != draw["files_sha256"]["items.json"]:
        sys.exit("items.json is not the drawn file. Stopping.")
    items = json.loads(f_items.read_text())
    key = json.loads(f_key.read_text())
    store_bytes = len(f_items.read_bytes())
    if store_bytes > MAX_STORE_BYTES:
        sys.exit(f"The items file is {store_bytes} bytes, over {MAX_STORE_BYTES}. Stopping.")
    template, script = SOURCES / "template.html", SOURCES / "script.js"
    n = int(items["n"])
    try:
        page = build(template.read_text(), script.read_text(), page_data(n))
        check_page(page, key, items, n)
    except us.FrozenError as e:
        sys.exit(f"{e} Stopping.")
    page_dir.mkdir(parents=True)
    f_page = page_dir / "rater_A.html"
    f_page.write_text(page)
    here = Path(__file__).resolve()
    record = {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "store_document": STORE_DOC,
        "items_file": "outputs_v2/unit_std/v2/check/items.json",
        "rules": "config/units_std_v2.yaml",
        "awaiting": "the first author's confirmation of the details flagged for confirmation in "
        "the rules, including the added page line, before the page is published",
        "answers": "answers/A-<item, 3 digits>",
        "n": n,
        "items_sha256": items["items_sha256"],
        "files_sha256": {
            "rater_A.html": us.sha256_file(f_page),
            "items.json": us.sha256_file(f_items),
            "draw_manifest.json": us.sha256_file(f_draw),
        },
        "sources_sha256": {
            "scripts/revision/unit_std_page.py": us.sha256_file(here),
            "scripts/revision/unit_std_page/template.html": us.sha256_file(template),
            "scripts/revision/unit_std_page/script.js": us.sha256_file(script),
        },
        "capabilities": {
            "db": {
                "rules": [
                    {"path": "unitcheck", "read": "view", "write": "owner"},
                    {"path": "answers", "read": "view", "write": "owner"},
                ]
            },
            "user": {},
        },
        "sizes_bytes": {"page": len(page.encode()), "store": store_bytes},
        "time_estimate": {"seconds_per_item": SECONDS},
    }
    (page_dir / "page_record.json").write_text(json.dumps(record, indent=2) + "\n")
    for p in page_dir.iterdir():
        p.chmod(0o444)
    print(
        json.dumps(
            {
                "n": n,
                "sizes_bytes": record["sizes_bytes"],
                "page_sha256": record["files_sha256"]["rater_A.html"],
            }
        )
    )


if __name__ == "__main__":
    main()
