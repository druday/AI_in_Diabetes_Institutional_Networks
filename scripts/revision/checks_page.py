"""Plan steps L3, L8, L9: build Uday's page for the human 50 of each check set, once.

One page with the 50 institution items (the order of items_human_50.json, h01 to h50), page items
I01-I50 (decision.lean_path, 28 Nov 2026: the country and funder human 50s are dropped). Each item
shows what the AI reader sees for it, the same verdict choices as the reader
(config/checks_v2_1.yaml), and a short optional note; the Rules tab holds each prompt's "How to
judge" section verbatim. The page is the L6 audit page's pattern (template and script in
scripts/revision/checks_page/; the store document checks/rater_A for the items, answers/A-<item>
for the verdicts). It holds no model verdict, route, method, flag, ID or lookup status: the build
checks the page and the items file (ck.blinding_problems) and reads no verdict file.

Refuses unless the three sets are prepared (scripts/revision/checks_v2_1.py prepare) with their
read pins intact, and unless the page has not been built yet. Production needs everything under
scripts/revision, config and src committed.

Writes, read-only:
    outputs_v2/checks_v2_1/page/checks_A.html     the page, to publish as a new artifact
    data/labels_v2/checks_v2_1/human/rater_A_store.json
                                                  the items file for the store document
                                                  checks/rater_A (ArtifactData set)
    data/labels_v2/checks_v2_1/human/page_key.csv page item -> set item (never shown)
    outputs_v2/checks_v2_1/page/page_record.json  build time, sha256 of the page, the items file,
                                                  the key, the sources and the prepare manifests;
                                                  the page pin and the read pins
checks_v2_1.py import and score check these hashes.

Usage:
    python scripts/revision/checks_page.py [--out DIR]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SOURCES = Path(__file__).resolve().parent / "checks_page"
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology import checks_v2_1 as ck  # noqa: E402

STORE_DOC = "checks/rater_A"
TITLES = {"institution": "Institutions", "country": "Countries", "funder": "Funders"}
SECONDS = {"institution": 35, "country": 15, "funder": 25}
TIME = "about 30 minutes in all"
N_ITEMS = 50 * len(ck.HUMAN_SETS)
MAX_STORE_BYTES = 200 * 1024  # the store's limit is 256 KiB a document
QUESTIONS = {
    "institution": "Is the assigned institution right for this affiliation?",
    "country": "Is the country label right for this affiliation?",
    "funder": "Is the funding category right for these grants?",
}
# The page's words for each choice; the codes are the reader's (ck.VERDICTS and the lists).
LABELS = {
    "institution": {
        "correct": (
            "Correct",
            "The assigned institution is the one the text names, at a level "
            "the rules allow, the right campus included.",
        ),
        "wrong_level": (
            "Wrong level",
            "The right organization at a wrong level: a department instead of "
            "its host; the university instead of its hospital; a system instead of its "
            "campus. A center, institute or school with its own registry record is "
            "correct, and so is its host.",
        ),
        "wrong_institution": (
            "Wrong institution",
            "Another organization: another university, "
            "hospital, campus or branch, or a namesake elsewhere.",
        ),
        "unsure": ("Unsure", "The text and what you know for certain do not settle it."),
    },
    "country": {
        "correct": (
            "Correct",
            "The label is the country of the reported site. For no country "
            "or ambiguous: the text settles no single country.",
        ),
        "wrong_country": (
            "Wrong country",
            "Another country is right (for no country or "
            "ambiguous: the text does settle one). Name it in the note.",
        ),
        "should_be_none_or_ambiguous": (
            "Should be no country or ambiguous",
            "The item names a country, but the text settles no single country.",
        ),
        "unsure": ("Unsure", "The text and what you know for certain do not settle it."),
    },
    "funder": {
        "correct": ("Correct", "The category is the one the funder rule gives for these grants."),
        "wrong_category": ("Wrong category", "Another category is right. Name it in the note."),
        "unsure": ("Unsure", "The grant lines and what you know for certain do not settle it."),
    },
    "merge": {
        "all_same": (
            "All the same",
            "Every listed unit names the assigned institution, or a unit inside it.",
        ),
        "some_differ": (
            "Some differ",
            "At least one names another institution. Then tap the numbers of those units.",
        ),
        "unsure": ("Unsure", "You cannot tell."),
    },
    "split": {
        "no_duplicate": ("No duplicate", "None of the listed names is the same institution."),
        "duplicate": (
            "Duplicate",
            "One of them is the same organization at the same level. Then tap its letter.",
        ),
        "unsure": ("Unsure", "You cannot tell."),
    },
}
HOWTO = [
    "Label checks: rater A.",
    "50 institution items (plan step L3), drawn at random from the 300 items the AI reader checks.",
    "For each item, judge the label shown from the text shown and from what you know for "
    "certain. Choose one verdict; choose Unsure when the text does not settle it. The rules are "
    "under Rules: they are the rules the AI reader is given.",
    "Answer the first question only: is the assigned institution right? Correct & next marks the "
    "item Correct and opens the next open item; for any other verdict, tap it, then Next open. "
    "The two lists under it (other units under the same ID, similar names) are optional: you may "
    "leave them. No web search is needed: choose Unsure when the text does not settle it.",
    "Work alone, and do not look up the AI reader's verdicts until you have finished.",
    f"About {SECONDS['institution']} seconds an item: {TIME}. You can stop and come back at "
    "any time.",
    "Every tap saves at once, on the phone or the Mac; the page opens at the first item that is "
    "not done. Next open skips to the next item that is not done. If an item could not be "
    "saved, a red line at the bottom names it: go back to it and tap your choice again.",
]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def choices(kind: str, codes: tuple[str, ...]) -> list[dict[str, str]]:
    if set(LABELS[kind]) != set(codes):
        sys.exit(f"The page's {kind} choices {sorted(LABELS[kind])} are not {list(codes)}.")
    return [{"code": c, "label": LABELS[kind][c][0], "help": LABELS[kind][c][1]} for c in codes]


def rules_lines(prompt: str) -> list[dict[str, str]]:
    """The prompt's "How to judge" section, verbatim, as lines: a heading (a line ending in a
    colon), a list item ("- ...") or a paragraph."""
    m = re.search(r"^# How to judge\n(.*?)(?=^# )", prompt, re.S | re.M)
    if not m:
        sys.exit("A prompt has no '# How to judge' section. Stopping.")
    out = []
    for line in m.group(1).splitlines():
        t = line.strip().replace("`", "")
        if not t:
            continue
        if t.startswith("- "):
            out.append({"kind": "li", "text": t[2:]})
        elif t.endswith(":"):
            out.append({"kind": "h", "text": t})
        else:
            out.append({"kind": "p", "text": t})
    return out


def page_data(prompts: dict[str, str]) -> dict:
    return {
        "rater": ck.RATER,
        "items_doc": STORE_DOC,
        "n": N_ITEMS,
        "sections": [{"set": s, "title": TITLES[s], "n": 50} for s in ck.HUMAN_SETS],
        "choices": {s: choices(s, ck.VERDICTS[s]) for s in ck.HUMAN_SETS},
        "merge_choices": choices(
            "merge", tuple(c for c in ck.MERGE_VERDICTS if c != "none_listed")
        ),
        "split_choices": choices(
            "split", tuple(c for c in ck.SPLIT_VERDICTS if c != "none_listed")
        ),
        "questions": QUESTIONS,
        "rules": {s: rules_lines(prompts[s]) for s in ck.HUMAN_SETS},
        "howto": HOWTO,
        # Uday answers the first question only (28 Nov 2026): the two lists are optional
        "lists_optional": not ck.MERGE_SPLIT_REPORTED,
    }


def build(template: str, script: str, data: dict) -> str:
    for marker in ("/*DATA*/", "<!--SCRIPT-->"):
        if template.count(marker) != 1:
            sys.exit(f"The page template does not hold {marker!r} once. Stopping.")
    blob = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    return template.replace("/*DATA*/", blob).replace("<!--SCRIPT-->", script)


def check_page(page: str, store: dict, ids: set[str]) -> None:
    """Stop if the page or the items file shows anything of a route, method, flag, ID or
    verdict, or lacks its own store document, size and title."""
    problems = ck.blinding_problems(page, page, ids)
    text = json.dumps(store, ensure_ascii=False)
    problems += ck.blinding_problems(text, json.dumps(ck.blank_values(store)), ids)
    if problems:
        sys.exit(f"The page is not blind: {sorted(set(problems))[:5]}. Stopping.")
    for good in (
        f'"items_doc": "{STORE_DOC}"',
        "<title>Rater A Label Checks</title>",
        "Loading your items",
        f'"n": {N_ITEMS}',
    ):
        if good not in page:
            sys.exit(f"The page lacks {good!r}. Stopping.")
    if len(text.encode()) > MAX_STORE_BYTES:
        sys.exit(f"The items file is {len(text.encode())} bytes, over {MAX_STORE_BYTES}. Stopping.")


def main(argv: list[str] | None = None, cv=None) -> None:
    """`cv` is the checks CLI module (tests pass the one they set up; else it is loaded)."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=None, help="scratch mode: write under DIR")
    ap.add_argument(
        "--revision",
        type=int,
        default=1,
        help="2 or later: a new version of the page's HTML beside the earlier ones, the items "
        "file and key unchanged (they must rebuild identically), its own record in page/r<N>/",
    )
    ap.add_argument("--reason", default="", help="why the page is revised (recorded)")
    args = ap.parse_args(argv)
    cv = cv or load("checks_v2_1")
    ctx = cv.Ctx(args.out)
    cfg, _, protocol, _ = cv.load_config()
    p = dict(ctx.paths())
    prev, prev_path = None, None
    if args.revision > 1:
        base = ctx.records / "page"
        prev_dir = base if args.revision == 2 else base / f"r{args.revision - 1}"
        if not (prev_dir / "page_record.json").exists():
            sys.exit(f"Revision {args.revision} needs revision {args.revision - 1}. Stopping.")
        if not args.reason:
            sys.exit("A revision needs --reason. Stopping.")
        prev_path = prev_dir / "page_record.json"
        prev = json.loads(prev_path.read_text(encoding="utf-8"))
        rdir = base / f"r{args.revision}"
        p["page_html"], p["page_record"] = rdir / "checks_A.html", rdir / "page_record.json"
        outs = [p["page_html"], p["page_record"]]
    else:
        outs = [p["page_html"], p["store"], p["page_key"], p["page_record"]]
    cv.refuse_existing(outs, ctx, "the page")
    cv.require_clean("building the page", ctx.scratch)
    reader, orders, prepares = {}, {}, {}
    for s in ck.SETS:
        pm = cv.prepared(ctx, cfg, protocol, s)
        rp_ = ctx.reader_paths(s)
        cv.check_file(rp_["items"], pm["outputs"].get(cv.rel(rp_["items"])), f"prepare {s}")
        doc = json.loads(rp_["items"].read_text(encoding="utf-8"))
        if doc["items_sha256"] != pm["items_sha256"] or doc["human_order"] != pm["human_order"]:
            sys.exit(f"The {s} items are not the prepared ones. Stopping.")
        reader[s], orders[s], prepares[s] = (
            doc["items"],
            doc["human_order"],
            cv.sha(rp_["prepare_manifest"]),
        )
    try:
        items = ck.page_items(reader, {s: orders[s] for s in ck.HUMAN_SETS})
    except ck.GuardError as e:
        sys.exit(str(e))
    store = ck.store_document(items)
    key = pd.DataFrame(
        [
            {"page_item": f"{ck.PAGE_PREFIX[s]}{k:02d}", "set": s, "item": item}
            for s in ck.HUMAN_SETS
            for k, item in enumerate(orders[s], start=1)
        ]
    )
    ids = set(pd.read_csv(cv.VALIDATION / "key.csv", dtype=str)["institution_id"].dropna())
    ctx_key = pd.read_csv(ctx.reader_paths("institution")["key"], dtype=str)
    ids |= {x for v in ctx_key["similar_ids"] for x in json.loads(v)}
    prompts = {s: ck.system_prompt(s, cv.PROMPT_ROOT) for s in ck.SETS}
    template, script = SOURCES / "template.html", SOURCES / "script.js"
    page = build(
        template.read_text(encoding="utf-8"), script.read_text(encoding="utf-8"), page_data(prompts)
    )
    check_page(page, store, ids)
    if prev is None:
        cv.write_partial(p["page_html"], page)
        cv.write_partial(p["store"], store)
        cv.write_partial(p["page_key"], key)
        cv.publish([p["page_html"], p["store"], p["page_key"]], ctx.scratch)
    else:
        # a revision changes the page only: the items file and key must be the ones in use
        old = json.loads(p["store"].read_text(encoding="utf-8"))
        old_key = pd.read_csv(p["page_key"], dtype=str, keep_default_na=False)
        if old != json.loads(json.dumps(store)) or not old_key.equals(key.astype(str)):
            sys.exit("The items file or key would change; a revision may change the page only.")
        for f in (p["store"], p["page_key"]):
            cv.check_file(f, prev["files_sha256"].get(cv.rel(f)), "the earlier page build")
        p["page_html"].parent.mkdir(parents=True, exist_ok=True)
        cv.write_partial(p["page_html"], page)
        cv.publish([p["page_html"]], ctx.scratch)
    here = Path(__file__).resolve()
    now = datetime.now(UTC).isoformat(timespec="seconds")
    record = {
        "revision": args.revision,
        **(
            {
                "revises_sha256": cv.sha(prev_path),
                "reason": args.reason,
                # answers saved on an earlier version count: the check is against the first build
                "first_built_at": prev.get("first_built_at", prev["built_at"]),
            }
            if prev
            else {}
        ),
        "built_at": now,
        "scratch": ctx.scratch,
        "store_document": STORE_DOC,
        "answers": "answers/A-<item>",
        "n": store["n"],
        "items_sha256": store["items_sha256"],
        "items_sha256_by_set": {s: ck.canonical_sha(reader[s]) for s in ck.SETS},
        "prepare_manifests_sha256": prepares,
        "files_sha256": {cv.rel(f): cv.sha(f) for f in (p["page_html"], p["store"], p["page_key"])},
        "sources_sha256": {cv.rel(f): cv.sha(f) for f in (here, template, script)},
        "pins": {
            "page": cv.page_pin(cfg),
            "read": {s: cv.read_pin(cfg, protocol, s) for s in ck.SETS},
        },
        "time_estimate": {"seconds_per_item": SECONDS, "in_all": TIME},
        "capabilities": {
            "db": {
                "rules": [
                    {"path": "checks", "read": "view", "write": "owner"},
                    {"path": "answers", "read": "view", "write": "owner"},
                ]
            },
            "user": {},
        },
        "sizes_bytes": {"page": len(page.encode()), "store": p["store"].stat().st_size},
        "commit": cv.commit_or_none(),
    }
    cv.write_partial(p["page_record"], record)
    cv.publish([p["page_record"]], ctx.scratch)
    print(
        json.dumps(
            {
                "items": record["n"],
                "sizes_bytes": record["sizes_bytes"],
                "page_sha256": record["files_sha256"][cv.rel(p["page_html"])],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
