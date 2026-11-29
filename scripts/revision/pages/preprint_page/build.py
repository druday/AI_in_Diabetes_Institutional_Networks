"""Build the preprint hand-check page (plan L1): 39 candidate pairs, yes/no per pair."""

import json
import sys

S = sys.argv[1]
pairs = json.load(open(f"{S}/preprint_page/pairs.json"))
data = json.dumps(pairs, ensure_ascii=False).replace("<", "\\u003c")

page = """<title>Preprint Duplicate Check</title>
<style>
:root { --bg:#faf9f6; --card:#fff; --ink:#1d1d1b; --muted:#6b6a65; --line:#e3e1da; --accent:#2f5d8a;
  --yes:#2e7d4f; --no:#a3392e; --soft:#eef3f8; }
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { --bg:#171716; --card:#21211f;
  --ink:#ecebe6; --muted:#a3a19a; --line:#34332f; --accent:#7fb0de; --yes:#6cc292; --no:#e58a7f; --soft:#1f2a35; } }
:root[data-theme="dark"] { --bg:#171716; --card:#21211f; --ink:#ecebe6; --muted:#a3a19a; --line:#34332f;
  --accent:#7fb0de; --yes:#6cc292; --no:#e58a7f; --soft:#1f2a35; }
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink); font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif; }
.wrap { max-width:860px; margin:0 auto; padding:20px 16px 64px; }
h1 { font-size:1.35rem; margin:0 0 6px; }
p.lead { color:var(--muted); margin:0 0 14px; }
.bar { position:sticky; top:0; background:var(--bg); padding:10px 0; border-bottom:1px solid var(--line); z-index:2;
  display:flex; gap:12px; align-items:center; flex-wrap:wrap; }
.count { font-weight:600; }
.status { color:var(--muted); font-size:.9rem; }
.pair { background:var(--card); border:1px solid var(--line); border-radius:10px; padding:14px; margin:12px 0; }
.pair.done { border-color:var(--accent); }
.head { display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:.85rem; color:var(--muted); }
.badge { background:var(--soft); color:var(--accent); border-radius:999px; padding:1px 9px; font-weight:600; }
.badge.out { color:var(--muted); background:transparent; border:1px solid var(--line); }
.cols { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin:10px 0; }
@media (max-width:640px) { .cols { grid-template-columns:1fr; } }
.side h3 { margin:0 0 4px; font-size:.8rem; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); }
.side .t { margin:0 0 4px; }
.side .a { margin:0; color:var(--muted); font-size:.9rem; }
.side a { color:var(--accent); font-size:.85rem; }
.btns { display:flex; gap:8px; flex-wrap:wrap; }
button { font:inherit; border:1px solid var(--line); background:transparent; color:var(--ink); border-radius:8px;
  padding:8px 14px; cursor:pointer; min-height:40px; }
button.yes[aria-pressed="true"] { background:var(--yes); border-color:var(--yes); color:#fff; }
button.no[aria-pressed="true"] { background:var(--no); border-color:var(--no); color:#fff; }
button:focus-visible { outline:2px solid var(--accent); outline-offset:2px; }
.note { color:var(--muted); font-size:.82rem; margin-top:6px; }
</style>
<div class="wrap">
  <h1>Preprint duplicate check</h1>
  <p class="lead">Plan L1 asks that every candidate pair be checked by hand. Each card shows a preprint
  and the publication PubMed links it to. Answer <b>Same work</b> if the published record is the
  journal version of the same study, <b>Different</b> if not. Only pairs marked “in the cohort”
  change anything (the preprint is then removed everywhere); please answer all 39.</p>
  <div class="bar"><span class="count" id="count"></span><span class="status" id="status">Connecting…</span></div>
  <div id="list"></div>
</div>
<script>
const PAIRS = /*PAIRS*/;
let db = null, answers = {};
const el = (t, cls, txt) => { const e = document.createElement(t); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; };
function pubmed(pmid) { const a = el("a", null, "PubMed " + pmid); a.href = "https://pubmed.ncbi.nlm.nih.gov/" + pmid + "/"; a.target = "_blank"; a.rel = "noopener"; return a; }
function render() {
  const list = document.getElementById("list"); list.textContent = "";
  let done = 0;
  for (const p of PAIRS) {
    const ans = answers[p.id] && answers[p.id].answer;
    if (ans) done++;
    const card = el("section", "pair" + (ans ? " done" : ""));
    const head = el("div", "head");
    head.append(el("span", null, p.id.toUpperCase()));
    head.append(el("span", "badge" + (p.in_cohort ? "" : " out"), p.in_cohort ? "published version in the cohort" : "published version not in the cohort"));
    card.append(head);
    const cols = el("div", "cols");
    for (const [lab, title, author, pmid] of [["Preprint", p.pre_title, p.pre_author, p.pre], ["Published", p.pub_title, p.pub_author, p.pub]]) {
      const s = el("div", "side"); s.append(el("h3", null, lab)); s.append(el("p", "t", title || "(no title)"));
      s.append(el("p", "a", "First author: " + (author || "—"))); s.append(pubmed(pmid)); cols.append(s);
    }
    card.append(cols);
    const btns = el("div", "btns");
    for (const [val, lab, cls] of [["yes", "Same work", "yes"], ["no", "Different", "no"]]) {
      const b = el("button", cls, lab); b.setAttribute("aria-pressed", ans === val ? "true" : "false");
      b.onclick = () => save(p, val); btns.append(b);
    }
    card.append(btns);
    card.append(el("div", "note", "Linked by: " + p.methods.replaceAll("|", ", ")));
    list.append(card);
  }
  document.getElementById("count").textContent = done + " of " + PAIRS.length + " answered";
}
async function save(p, val) {
  const prev = answers[p.id];
  answers[p.id] = { id: p.id, preprint_pmid: p.pre, published_pmid: p.pub, answer: val, at: new Date().toISOString() };
  render();
  if (!db) { setStatus("This view can't save; open the page signed in to claude.ai as its owner."); return; }
  try { await db.doc("answers/" + p.id).set(answers[p.id]); setStatus("Saved."); }
  catch (e) { answers[p.id] = prev; render(); setStatus("Not saved: " + (e && e.message ? e.message : "error")); }
}
function setStatus(t) { document.getElementById("status").textContent = t; }
render();
(async () => {
  try {
    db = await claude.use("db");
    if (!db) { setStatus("Saving is unavailable in this view."); return; }
    db.collection("answers").onSnapshot(snap => {
      snap.docs.forEach(d => { answers[d.id] = d.data(); });
      render(); setStatus("Connected; answers save as you tap.");
    }, () => setStatus("Could not read saved answers."));
  } catch (e) { setStatus("Saving is unavailable in this view."); }
})();
</script>
""".replace("/*PAIRS*/", data)
open(f"{S}/preprint_page/check.html", "w").write(page)
print(len(page))
