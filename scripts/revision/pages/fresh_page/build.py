"""Build the fresh-sample rater page (rater A, and B if asked) from the gold page's template and
script, with the frozen v2.1 codebook embedded. Usage: build.py SCRATCH CODEBOOK_JSON [B]"""
import json, sys
S, CB_PATH = sys.argv[1], sys.argv[2]
raters = ["A"] + (["B"] if len(sys.argv) > 3 and sys.argv[3] == "B" else [])
t = open(S + "/gold_page/template.html").read()
head = t[:t.index("<script>\nconst RATER")]
loading = '<div class="empty" id="loading">Loading your 254 units and saved labels…</div>'
assert head.count(loading) == 1
head = head.replace(loading, '<div class="empty" id="loading">Loading your 100 units and saved labels…</div>\n      <div class="empty" id="notice" hidden></div>')
js = open(S + "/gold_page/script_v2.js").read()
cb = json.dumps(json.load(open(CB_PATH)), ensure_ascii=False).replace("<", "\\u003c")

def sub(text, pairs):
    for a, b in pairs:
        assert text.count(a) == 1, a
        text = text.replace(a, b)
    return text

for r in raters:
    h = sub(head, [("<title>Rater A Gold Labels</title>", f"<title>Fresh Sample Rater {r}</title>"),
                   ("<h1>Gold labels · rater A</h1>", f"<h1>Fresh sample · rater {r}</h1>")])
    pairs = [('const ITEMS_DOC = "gold/rater_A";', f'const ITEMS_DOC = "fresh/rater_{r}";'),
             ('"Gold standard, codebook version 2: rater A.",', f'"Fresh sample, codebook version 2.1: rater {r}.",'),
             ('"Label each affiliation with one code from codebook version 2. ', '"Label each affiliation with one code from codebook version 2.1. '),
             ('"About 30 seconds an item; about two hours in all.",', '"About 30 seconds an item; about an hour in all.",'),
             ("ITEMS ? ITEMS.length : 254", "ITEMS ? ITEMS.length : 100"),
             ('localStorage.getItem("goldFull")', 'localStorage.getItem("freshFull")'),
             ('localStorage.setItem("goldFull"', 'localStorage.setItem("freshFull"'),
             ('localStorage.getItem("goldOwner")', 'localStorage.getItem("freshOwner")'),
             ('localStorage.setItem("goldOwner"', 'localStorage.setItem("freshOwner"')]
    if r == "B":
        pairs += [('const RATER = "A";', 'const RATER = "B";'),
                  ("const OWNER_IS_RATER = true;", "const OWNER_IS_RATER = false;"),
                  ('const CONTACT = "Claude";', 'const CONTACT = "rater A";'),
                  ('const CANT_SAVE = "This view can\'t save labels. Open the page in Claude, signed in as its owner, then reload it.";',
                   'const CANT_SAVE = "This view can\'t save labels. Open the link signed in to claude.ai; if it still can\'t save, ask rater A to share the page with you as Editor, then reload it.";'),
                  ("on the phone or the Mac;", "on a phone or a computer;")]
    j = sub(js, pairs)
    page = (h + j)
    assert page.count("/*CODEBOOK*/") == 1
    page = page.replace("/*CODEBOOK*/", cb)
    for bad in ("254", "version 2:", "Gold labels"):
        assert bad not in page.replace("2.1", ""), bad
    out = f"{S}/fresh_page/rater_{r}.html"
    open(out, "w").write(page)
    print(out, len(page))
