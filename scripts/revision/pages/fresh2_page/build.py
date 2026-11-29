"""Build the second fresh sample's rater page (rater A) from the gold page's template and script,
with the frozen v2.1 codebook embedded; its own store document fresh2/rater_A.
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
    '<div class="empty" id="loading">Loading your 100 units and saved labels…</div>\n'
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
        ("<title>Rater A Gold Labels</title>", "<title>Second Fresh Sample</title>"),
        ("<h1>Gold labels · rater A</h1>", "<h1>Second fresh sample · rater A</h1>"),
    ],
)
pairs = [
    ('const ITEMS_DOC = "gold/rater_A";', 'const ITEMS_DOC = "fresh2/rater_A";'),
    (
        '"Gold standard, codebook version 2: rater A.",',
        '"Second fresh sample, codebook version 2.1: rater A.",',
    ),
    (
        '"Label each affiliation with one code from codebook version 2. ',
        '"Label each affiliation with one code from codebook version 2.1. ',
    ),
    (
        '"About 30 seconds an item; about two hours in all.",',
        '"About 30 seconds an item; about an hour in all.",',
    ),
    ("ITEMS ? ITEMS.length : 254", "ITEMS ? ITEMS.length : 100"),
    ('localStorage.getItem("goldFull")', 'localStorage.getItem("fresh2Full")'),
    ('localStorage.setItem("goldFull"', 'localStorage.setItem("fresh2Full"'),
    ('localStorage.getItem("goldOwner")', 'localStorage.getItem("fresh2Owner")'),
    ('localStorage.setItem("goldOwner"', 'localStorage.setItem("fresh2Owner"'),
]
j = sub(js, pairs)
page = h + j
assert page.count("/*CODEBOOK*/") == 1
page = page.replace("/*CODEBOOK*/", cb)
for bad in ("254", "version 2:", "Gold labels", '"fresh/'):
    assert bad not in page.replace("2.1", ""), bad
out = f"{S}/fresh2_page/rater_A.html"
open(out, "w").write(page)
print(out, len(page))
