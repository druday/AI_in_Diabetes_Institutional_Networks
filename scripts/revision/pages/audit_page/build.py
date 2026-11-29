"""Build the label-audit rater page (rater A, 200 units; plan L6) from the gold page's template and
script, with the frozen v2.1 codebook embedded; its own store document audit/rater_A.
The page shows the unit text and the codebook only: no model label, route, confidence or note.
Usage: build.py SCRATCH CODEBOOK_JSON"""

import json
import sys

S, CB_PATH = sys.argv[1], sys.argv[2]
t = open(S + "/gold_page/template.html").read()
head = t[: t.index("<script>\nconst RATER")]
loading = '<div class="empty" id="loading">Loading your 254 units and saved labels…</div>'
assert head.count(loading) == 1
head = head.replace(
    loading,
    '<div class="empty" id="loading">Loading your 200 units and saved labels…</div>\n'
    '      <div class="empty" id="notice" hidden></div>',
)
js = open(S + "/gold_page/script_v2.js").read()
cb = json.dumps(json.load(open(CB_PATH)), ensure_ascii=False).replace("<", "\\u003c")


def sub(text, pairs):
    for a, b in pairs:
        assert text.count(a) == 1, a
        text = text.replace(a, b)
    return text


h = sub(
    head,
    [
        ("<title>Rater A Gold Labels</title>", "<title>Label Audit</title>"),
        ("<h1>Gold labels · rater A</h1>", "<h1>Label audit · rater A</h1>"),
    ],
)
pairs = [
    ('const ITEMS_DOC = "gold/rater_A";', 'const ITEMS_DOC = "audit/rater_A";'),
    (
        '"Gold standard, codebook version 2: rater A.",',
        '"Label audit, codebook version 2.1: rater A.",',
    ),
    (
        '"Label each affiliation with one code from codebook version 2. ',
        '"Label each affiliation with one code from codebook version 2.1. ',
    ),
    (
        '"Work alone. Do not discuss items with the other rater, and do not look up model labels, '
        'until both of you have finished.",',
        '"Work alone, and do not look up model labels or earlier labels until you have finished.",',
    ),
    (
        '"About 30 seconds an item; about two hours in all.",',
        '"About 30 seconds an item; about an hour and a half in all.",',
    ),
    ("ITEMS ? ITEMS.length : 254", "ITEMS ? ITEMS.length : 200"),
    ('localStorage.getItem("goldFull")', 'localStorage.getItem("auditFull")'),
    ('localStorage.setItem("goldFull"', 'localStorage.setItem("auditFull"'),
    ('localStorage.getItem("goldOwner")', 'localStorage.getItem("auditOwner")'),
    ('localStorage.setItem("goldOwner"', 'localStorage.setItem("auditOwner"'),
]
j = sub(js, pairs)
page = h + j
assert page.count("/*CODEBOOK*/") == 1
page = page.replace("/*CODEBOOK*/", cb)
# no other set's names, store documents or sizes, and no model label of any kind
for bad in (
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
):
    assert bad not in page.replace("2.1", ""), bad
for bad in ("final_code", "code_adj", "code_1", "code_2", "confidence", "route", "adjudicat",
            "disagreement", "low_confidence"):
    assert bad not in page, bad
for good in ('ITEMS_DOC = "audit/rater_A"', "<title>Label Audit</title>",
             "Label audit · rater A", "codebook version 2.1", "auditFull", "auditOwner",
             "Loading your 200 units", "ITEMS.length : 200"):
    assert good in page, good
out = f"{S}/audit_page/rater_A.html"
open(out, "w").write(page)
print(out, len(page))
