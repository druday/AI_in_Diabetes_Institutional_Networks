"""Plan step L6: build rater A's page for the human audit of adjudicated labels, once.

The page is the gold page's (scripts/revision/l6_audit_page/template.html and script_v2.js, copied
from the session scratchpad on 27 Nov 2026 so the build is reproducible from the repository) with
the frozen v2.1 codebook embedded and its own store document, audit/rater_A. It shows the unit
text and the codebook only: no model label, route, confidence or note. The build checks that the
page holds none of them and no other set's names or store documents.

Refuses unless the audit's workbooks are written (outputs_v2/l6_audit/workbooks.json, after the
draw) with the frozen codebook, and unless the page has not been built yet.

Writes, read-only, to outputs_v2/l6_audit/page/:
    codebook_v2_1.json   the embedded codebook (as l7_fresh_rater.py codebook writes it)
    rater_A.html         the page to publish as a new artifact with its own store
    page_record.json     sha256 of the page, the codebook JSON, the template, the script and this
                         builder; the codebook prompt's sha256; the units; the time
l6_audit_score.py checks these hashes and copies them into results.json.

Usage:
    python scripts/revision/l6_audit_page.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCES = Path(__file__).resolve().parent / "l6_audit_page"
RECORDS = ROOT / "outputs_v2/l6_audit"
PAGE = RECORDS / "page"
STORE_DOC = "audit/rater_A"
TIME = "about an hour and forty minutes in all"
# no other set's names, store documents or sizes ...
OTHER_SETS = (
    "version 2:",
    "Gold labels",
    "Gold standard",
    "Final validation",
    "Fresh sample",
    '"gold/',
    '"final/',
    '"fresh/',
    '"fresh2/',
    "goldFull",
    "goldOwner",
    "finalFull",
    "freshFull",
    "254",
    "100 units",
    "until both of you",
)
# ... and no model label of any kind
MODEL = (
    "final_code",
    "code_adj",
    "code_1",
    "code_2",
    "confidence",
    "route",
    "adjudicat",
    "disagreement",
    "low_confidence",
)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha(path: Path) -> str:
    return sha_bytes(path.read_bytes())


def sub(text: str, pairs: list[tuple[str, str]]) -> str:
    for a, b in pairs:
        if text.count(a) != 1:
            sys.exit(f"The page template does not hold {a!r} once. Stopping.")
        text = text.replace(a, b)
    return text


def build(template: str, script: str, codebook: dict, n: int) -> str:
    """The audit page from the gold page's template and script, with the codebook embedded."""
    head = template[: template.index("<script>\nconst RATER")]
    head = sub(
        head,
        [
            (
                '<div class="empty" id="loading">Loading your 254 units and saved labels…</div>',
                f'<div class="empty" id="loading">Loading your {n} units and saved labels…</div>\n'
                '      <div class="empty" id="notice" hidden></div>',
            ),
            ("<title>Rater A Gold Labels</title>", "<title>Label Audit</title>"),
            ("<h1>Gold labels · rater A</h1>", "<h1>Label audit · rater A</h1>"),
        ],
    )
    js = sub(
        script,
        [
            ('const ITEMS_DOC = "gold/rater_A";', f'const ITEMS_DOC = "{STORE_DOC}";'),
            (
                '"Gold standard, codebook version 2: rater A.",',
                '"Label audit, codebook version 2.1: rater A.",',
            ),
            (
                '"Label each affiliation with one code from codebook version 2. ',
                '"Label each affiliation with one code from codebook version 2.1. ',
            ),
            (
                '"Work alone. Do not discuss items with the other rater, and do not look up model '
                'labels, until both of you have finished.",',
                '"Work alone, and do not look up model labels or earlier labels until you have '
                'finished.",',
            ),
            (
                '"About 30 seconds an item; about two hours in all.",',
                f'"About 30 seconds an item; {TIME}.",',
            ),
            ("ITEMS ? ITEMS.length : 254", f"ITEMS ? ITEMS.length : {n}"),
            ('localStorage.getItem("goldFull")', 'localStorage.getItem("auditFull")'),
            ('localStorage.setItem("goldFull"', 'localStorage.setItem("auditFull"'),
            ('localStorage.getItem("goldOwner")', 'localStorage.getItem("auditOwner")'),
            ('localStorage.setItem("goldOwner"', 'localStorage.setItem("auditOwner"'),
        ],
    )
    page = head + js
    if page.count("/*CODEBOOK*/") != 1:
        sys.exit("The page script does not hold the codebook marker once. Stopping.")
    cb = json.dumps(codebook, ensure_ascii=False).replace("<", "\\u003c")
    page = page.replace("/*CODEBOOK*/", cb)
    check_page(page, n)
    return page


def check_page(page: str, n: int) -> None:
    """Stop if the page names another set or holds anything of a model label; or lacks its own
    title, store document and size."""
    for bad in OTHER_SETS:
        if bad in page.replace("2.1", ""):
            sys.exit(f"The page holds {bad!r}, another set's. Stopping.")
    for bad in MODEL:
        if bad in page:
            sys.exit(f"The page holds {bad!r}: nothing of a model label may be shown. Stopping.")
    for good in (
        f'ITEMS_DOC = "{STORE_DOC}"',
        "<title>Label Audit</title>",
        "Label audit · rater A",
        "codebook version 2.1",
        "auditFull",
        "auditOwner",
        f"Loading your {n} units",
        f"ITEMS.length : {n}",
    ):
        if good not in page:
            sys.exit(f"The page lacks {good!r}. Stopping.")


def main() -> None:
    if PAGE.exists():
        sys.exit("The audit page has been built already. It is built once.")
    books_path = RECORDS / "workbooks.json"
    if not books_path.exists():
        sys.exit("The audit's workbooks are not written yet (l7_fresh_rater.py). Stopping.")
    books = json.loads(books_path.read_text())
    if books.get("set") != "audit" or books.get("raters") != ["A"]:
        sys.exit("The workbooks record is not the audit's, for rater A. Stopping.")
    fr, dg = load("l7_fresh_rater"), load("l7_draw_gold")
    prompt = fr.frozen_codebook()
    if sha(prompt) != books.get("codebook_prompt_sha256"):
        sys.exit("The frozen codebook is not the one the workbooks were written with. Stopping.")
    codebook = {
        "codes": dg.codebook_table(prompt).to_dict("records"),
        "rules": dg.codebook_rules(prompt),
    }
    cb_text = json.dumps(codebook, ensure_ascii=False)  # as l7_fresh_rater.py codebook writes it
    template, script = SOURCES / "template.html", SOURCES / "script_v2.js"
    page = build(template.read_text(), script.read_text(), codebook, int(books["units"]))
    PAGE.mkdir(parents=True)
    f_cb, f_page = PAGE / "codebook_v2_1.json", PAGE / "rater_A.html"
    f_cb.write_text(cb_text)
    f_page.write_text(page)
    here = Path(__file__).resolve()
    record = {
        "built_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "store_document": STORE_DOC,
        "units": int(books["units"]),
        "codebook_prompt": books.get("codebook_prompt"),
        "codebook_prompt_sha256": sha(prompt),
        "workbooks_record_sha256": sha(books_path),
        "files_sha256": {"codebook_v2_1.json": sha(f_cb), "rater_A.html": sha(f_page)},
        "sources_sha256": {
            "scripts/revision/l6_audit_page.py": sha(here),
            "scripts/revision/l6_audit_page/template.html": sha(template),
            "scripts/revision/l6_audit_page/script_v2.js": sha(script),
        },
    }
    (PAGE / "page_record.json").write_text(json.dumps(record, indent=2) + "\n")
    for p in PAGE.iterdir():
        p.chmod(0o444)
    print(json.dumps({"units": record["units"], "page_sha256": record["files_sha256"]}))


if __name__ == "__main__":
    main()
