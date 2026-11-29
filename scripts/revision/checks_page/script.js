<script>
// Rater A's checks: the items in their sections (the institution 50; decision.lean_path). The items
// come from the store document ITEMS_DOC; each verdict is saved at once to answers/A-<item>.
// Nothing here shows or reads any model's verdict: the store holds only the items and these
// answers.
const D = JSON.parse(document.getElementById("checks-data").textContent);
const RATER = D.rater;
const ITEMS_DOC = D.items_doc;
const CONTACT = "Claude";
const CANT_SAVE = "This view can't save verdicts. Open the page in Claude, signed in as its owner, then reload it.";
const FATAL = ["quota_exceeded", "revoked", "not_granted", "capability_disabled", "capability_removed", "invalid_argument", "transform_error"];
const els = id => document.getElementById(id);
let ITEMS = null, answers = {}, idx = 0, view = "check";
let db = null, loadedAnswers = false, confirmed = false, started = false, broken = false;
let readOnly = false, fatalMsg = "", loadFinal = false;
let noteDirty = false, noteTimer = null;
const queues = {}, pending = {}, unsaved = new Set();
const sleep = ms => new Promise(r => setTimeout(r, ms));

function docId(item) { return RATER + "-" + item; }
function ans(item) { return answers[docId(item)] || null; }
function codes(list) { return new Set(list.map(c => c.code)); }
const VERDICT_CODES = Object.fromEntries(Object.entries(D.choices).map(([s, l]) => [s, codes(l)]));
const MERGE_CODES = codes(D.merge_choices), SPLIT_CODES = codes(D.split_choices);
// The units or names picked for Some differ or Duplicate: "1, 3" or "b", as the AI reader's
// merge_items and split_items.
function picks(s) { return String(s || "").split(/[^a-z0-9]+/i).filter(Boolean); }
const LETTERS = n => Array.from({ length: n }, (_, i) => String.fromCharCode(97 + i));
const NUMBERS = n => Array.from({ length: n }, (_, i) => String(i + 1));
function listOk(list, code, codes, flagged, picked, tags) {
  if (!list.length) return true;
  if (!codes.has(code)) return false;
  if (code !== flagged) return true;
  const p = picks(picked);
  return p.length > 0 && p.every(t => tags(list.length).includes(t));
}
function complete(it) {
  const a = ans(it.item);
  if (!a || unsaved.has(docId(it.item)) || !VERDICT_CODES[it.set].has(a.verdict)) return false;
  if (it.set !== "institution" || D.lists_optional) return true;
  return listOk(it.others, a.merge, MERGE_CODES, "some_differ", a.merge_items, NUMBERS)
    && listOk(it.similar, a.split, SPLIT_CODES, "duplicate", a.split_items, LETTERS);
}
function started_(it) { const a = ans(it.item); return !!(a && (a.verdict || a.merge || a.split || a.merge_items || a.split_items)); }

function make(tag, cls, t) { const e = document.createElement(tag); if (cls) e.className = cls; if (t !== undefined) e.textContent = t; return e; }

function markListsOptional() {
  if (!D.lists_optional) return;
  ["merge-q", "split-q"].forEach(id => { els(id).textContent += " (optional)"; });
}

function buildReference() {
  const rules = els("rules");
  D.sections.forEach(sec => {
    rules.append(make("h2", "", sec.title));
    let ul = null;
    D.rules[sec.set].forEach(line => {
      if (line.kind === "li") {
        if (!ul) { ul = make("ul"); rules.append(ul); }
        ul.append(make("li", "", line.text)); return;
      }
      ul = null;
      rules.append(make(line.kind === "h" ? "h3" : "p", "", line.text));
    });
  });
  const how = els("howto");
  D.howto.forEach((t, i) => how.append(make(i ? "p" : "h2", "", t)));
  const secs = els("sections");
  D.sections.forEach(sec => {
    const b = make("button", "sec"); b.type = "button"; b.dataset.set = sec.set; b.id = "sec-" + sec.set;
    b.onclick = () => {
      if (!ITEMS || !started) return;
      const i = ITEMS.findIndex(it => it.set === sec.set && !complete(it));
      const j = i >= 0 ? i : ITEMS.findIndex(it => it.set === sec.set);
      if (j >= 0) go(j, true);
    };
    secs.append(b);
  });
}

function choiceButtons(box, list, current, can, onPick) {
  box.replaceChildren();
  list.forEach(c => {
    const b = make("button", "choice"); b.type = "button"; b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(current === c.code)); b.disabled = !can;
    b.append(make("b", "", c.label), make("span", "", c.help));
    b.onclick = () => onPick(c.code);
    box.append(b);
  });
}

function pickButtons(box, tags, label, current, can, onChange) {
  // toggles, one per listed unit or name; each tap saves the whole pick
  box.replaceChildren();
  const now = new Set(picks(current));
  tags.forEach(t => {
    const b = make("button", "pick", label(t)); b.type = "button";
    b.setAttribute("aria-pressed", String(now.has(t))); b.disabled = !can;
    b.onclick = () => {
      const next = new Set(now);
      if (next.has(t)) next.delete(t); else next.add(t);
      onChange(tags.filter(x => next.has(x)).join(", "));
    };
    box.append(b);
  });
}

function kv(rows) {
  const dl = make("dl", "kv");
  rows.forEach(([k, v, cls]) => { dl.append(make("dt", "", k)); dl.append(make("dd", cls || "", v || "(none)")); });
  return dl;
}

function renderMain(it) {
  const box = els("item-main"); box.replaceChildren();
  if (it.set === "funder") {
    box.append(make("span", "label", "Grants PubMed records for the publication"));
    const ol = make("ol", "list");
    it.grants.forEach((g, i) => { const li = make("li"); li.append(make("span", "", String(i + 1)), make("span", "", g)); ol.append(li); });
    box.append(ol);
    box.append(kv([["Category", it.category, "name"]]));
    return;
  }
  box.append(make("span", "label", "Affiliation"), make("div", "affil", it.text));
  if (it.set === "country") { box.append(kv([["Country", it.label_shown, "name"]])); return; }
  box.append(make("span", "label", "Assigned institution"));
  box.append(kv([
    ["Name", it.institution_name, "name"], ["Country", it.country_code], ["City", it.city],
    ["Types", (it.types || "").split("|").filter(Boolean).join(", ")],
    ["Parents", (it.parent_names || "").split("|").filter(Boolean).join("; ")],
  ]));
}

function renderLists(it, a, can) {
  const inst = it.set === "institution";
  els("merge-block").hidden = !(inst && it.others.length);
  els("merge-none").hidden = !(inst && !it.others.length);
  els("split-block").hidden = !(inst && it.similar.length);
  els("split-none").hidden = !(inst && !it.similar.length);
  if (!inst) return;
  const others = els("others"); others.replaceChildren();
  it.others.forEach((t, i) => { const li = make("li"); li.append(make("span", "", "(" + (i + 1) + ")"), make("span", "", t)); others.append(li); });
  const sim = els("similar"); sim.replaceChildren();
  it.similar.forEach((s, i) => {
    const li = make("li"), body = make("span", "", s.name || "(none)");
    body.append(make("small", "", "City: " + (s.city || "(none)")));
    li.append(make("span", "", "(" + String.fromCharCode(97 + i) + ")"), body); sim.append(li);
  });
  // no question, and no buttons, where nothing is listed: the import refuses such an answer.
  // Another verdict clears the units or names picked for Some differ or Duplicate.
  if (it.others.length) choiceButtons(els("merge"), D.merge_choices, a && a.merge, can, c => save(it, c === "some_differ" ? { merge: c } : { merge: c, merge_items: "" }));
  else els("merge").replaceChildren();
  if (it.similar.length) choiceButtons(els("split"), D.split_choices, a && a.split, can, c => save(it, c === "duplicate" ? { split: c } : { split: c, split_items: "" }));
  else els("split").replaceChildren();
  const showM = !!(it.others.length && a && a.merge === "some_differ");
  els("merge-items-block").hidden = !showM;
  if (showM) pickButtons(els("merge-items"), NUMBERS(it.others.length), t => "(" + t + ")", a.merge_items, can, v => save(it, { merge_items: v }));
  else els("merge-items").replaceChildren();
  const showS = !!(it.similar.length && a && a.split === "duplicate");
  els("split-items-block").hidden = !showS;
  if (showS) pickButtons(els("split-items"), LETTERS(it.similar.length), t => "(" + t + ")", a.split_items, can, v => save(it, { split_items: v }));
  else els("split-items").replaceChildren();
}

function render() {
  document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.view === view)));
  ["check", "rules", "howto"].forEach(v => els("view-" + v).hidden = v !== view);
  const warn = els("warn");
  if (unsaved.size) {
    const list = [...unsaved].map(id => id.slice(RATER.length + 1)).sort();
    warn.textContent = `Not saved: ${list.join(", ")}. ` + (broken ? "This view can't save verdicts." : `Go back to ${list.length > 1 ? "each" : "it"} and tap your choice again.`);
    warn.hidden = false;
  } else warn.hidden = true;
  const notice = els("notice");
  notice.hidden = !(readOnly || fatalMsg);
  notice.textContent = fatalMsg || (readOnly ? `You can read this page but not save verdicts. Ask ${CONTACT} to check the page's sharing, then reload it.` : "");
  if (!ITEMS || !started) return;
  const n = ITEMS.length, done = ITEMS.filter(complete).length;
  els("count").textContent = `${done} of ${n} done`;
  els("bar").style.width = (100 * done / n) + "%";
  const it = ITEMS[idx], a = ans(it.item), id = docId(it.item);
  D.sections.forEach(sec => {
    const b = els("sec-" + sec.set), items = ITEMS.filter(x => x.set === sec.set);
    const k = items.filter(complete).length;
    b.textContent = `${sec.title} ${k}/${items.length}`;
    b.classList.toggle("full", k === items.length);
    b.setAttribute("aria-current", String(sec.set === it.set));
  });
  els("loading").hidden = true;
  els("card").hidden = false;
  const sec = D.sections.find(s => s.set === it.set);
  const k = ITEMS.filter(x => x.set === it.set).indexOf(it) + 1;
  els("pos").textContent = `${sec.title} · ${it.item} (${k} of ${sec.n})`;
  const st = els("state");
  if (unsaved.has(id)) { st.className = "state err"; st.textContent = "Not saved"; }
  else if (complete(it)) { st.className = "state ok"; st.textContent = "Done"; }
  else if (started_(it)) { st.className = "state part"; st.textContent = "Part done"; }
  else { st.className = "state open"; st.textContent = "Open"; }
  const can = !!db && confirmed && !broken && !readOnly;
  renderMain(it);
  els("verdict-q").textContent = D.questions[it.set];
  choiceButtons(els("verdict"), D.choices[it.set], a && a.verdict, can, c => save(it, { verdict: c }));
  renderLists(it, a, can);
  const note = els("note");
  if (!noteDirty) note.value = (a && a.note) || "";
  note.disabled = !can;
  els("prev").disabled = view === "check" && idx === 0;
  // Correct & next (revision 2, Uday 28 Nov 2026): marks this item Correct and opens the next
  // open item; Next open skips without answering.
  els("correct-next").disabled = view !== "check" || !can;
  els("next-open").disabled = view === "check" && done === n;
  const ad = els("alldone");
  ad.hidden = !(done === n && !unsaved.size);
  ad.textContent = `All ${n} items are done. Tell ${CONTACT} you're finished; your verdicts are saved here.`;
}

function setStatus(t, err) { const s = els("status"); s.textContent = t; s.className = "status" + (err ? " err" : ""); }

function save(it, patch) {
  if (readOnly || !confirmed || broken) return;
  const id = docId(it.item), prev = answers[id] || {};
  const body = { rater: RATER, item: it.item, set: it.set, verdict: prev.verdict || "", merge: prev.merge || "", merge_items: prev.merge_items || "", split: prev.split || "", split_items: prev.split_items || "", note: prev.note || "", ...patch, at: new Date().toISOString() };
  if (patch.note === undefined && noteDirty) { body.note = takeNote(); }
  answers[id] = body;
  pending[id] = (pending[id] || 0) + 1;
  render();
  setStatus("Saving…");
  // One write at a time per document: a slow write is waited out, never overlapped.
  const put = () => {
    const t = setTimeout(() => setStatus(`Still saving ${it.item}…`), 15000);
    return db.doc("answers/" + id).set(body).finally(() => clearTimeout(t));
  };
  queues[id] = (queues[id] || Promise.resolve())
    .then(put)
    .catch(e => { if (FATAL.includes(e && e.code)) throw e; return sleep(300 + Math.random() * 1200).then(put); })
    .then(() => { unsaved.delete(id); setStatus(`Saved · ${it.item}`); },
      e => {
        unsaved.add(id);
        const code = e && e.code;
        if (code === "quota_exceeded") { fatalMsg = `The page's store is full. Tell ${CONTACT}.`; setStatus(fatalMsg, true); }
        else if (FATAL.includes(code)) { broken = true; fatalMsg = CANT_SAVE; setStatus(CANT_SAVE, true); }
        else setStatus(`${it.item} was not saved: the connection dropped.`, true);
      })
    .finally(() => { pending[id] -= 1; render(); });
}

function takeNote() { clearTimeout(noteTimer); noteDirty = false; return els("note").value.trim(); }
function flushNote() {
  clearTimeout(noteTimer);
  if (!noteDirty || !ITEMS || !db || !confirmed || broken || readOnly) return;
  const it = ITEMS[idx], a = ans(it.item) || {}, v = takeNote();
  if (v !== (a.note || "")) save(it, { note: v });
}
function leaveItem() { flushNote(); noteDirty = false; els("note").blur(); }
function go(i, toCheck) {
  if (!ITEMS) return;
  if (view !== "check") { view = "check"; if (!toCheck) { render(); window.scrollTo({ top: 0 }); return; } }
  leaveItem();
  idx = Math.max(0, Math.min(ITEMS.length - 1, i));
  setStatus(fatalMsg, !!fatalMsg); render(); window.scrollTo({ top: 0 });
}
function firstOpen() { const i = ITEMS.findIndex(it => !complete(it)); return i < 0 ? 0 : i; }
function nextOpen() {
  if (view !== "check") return go(idx);
  const n = ITEMS.length;
  for (let s = 1; s <= n; s++) { const i = (idx + s) % n; if (!complete(ITEMS[i])) return go(i); }
}

els("note").addEventListener("input", () => { noteDirty = true; clearTimeout(noteTimer); noteTimer = setTimeout(flushNote, 900); });
els("note").addEventListener("blur", flushNote);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flushNote(); });
window.addEventListener("pagehide", flushNote);
els("prev").onclick = () => go(idx - 1);
els("correct-next").onclick = () => {
  if (!ITEMS || view !== "check" || !db || !confirmed || broken || readOnly) return;
  const it = ITEMS[idx];
  const a = ans(it.item);
  if (!a || a.verdict !== "correct") save(it, { verdict: "correct" });
  nextOpen();
};
els("next-open").onclick = nextOpen;
els("jump-go").onclick = () => {
  const v = els("jump-to").value.trim().toUpperCase();
  const i = ITEMS ? ITEMS.findIndex(it => it.item === v) : -1;
  if (i >= 0) { els("jump-to").value = ""; els("jump-to").blur(); go(i, true); }
  else setStatus("Enter an item such as I07, C12 or F50.", true);
};
els("jump-to").addEventListener("keydown", e => { if (e.key === "Enter") els("jump-go").click(); });
document.querySelectorAll(".tab").forEach(t => t.onclick = () => { leaveItem(); view = t.dataset.view; render(); window.scrollTo({ top: 0 }); });
document.addEventListener("keydown", e => {
  if (["TEXTAREA", "INPUT"].includes(e.target.tagName) || view !== "check") return;
  if (e.key === "ArrowRight") go(idx + 1);
  else if (e.key === "ArrowLeft") go(idx - 1);
});

function maybeStart() {
  // Open only on the store's confirmed answers, so a copy cached on another visit never
  // decides the start item or feeds a save.
  if (started || !ITEMS || !confirmed) return;
  started = true; idx = firstOpen(); setStatus("");
}

function validItems(d) {
  if (!d || d.rater !== RATER || !Array.isArray(d.items) || d.items.length !== d.n || d.n !== D.n) return false;
  return d.items.every(it => it && typeof it.item === "string" && VERDICT_CODES[it.set]);
}

async function start() {
  buildReference();
  markListsOptional();
  render();
  const use = globalThis.claude && typeof globalThis.claude.use === "function" ? globalThis.claude.use.bind(globalThis.claude) : null;
  const capable = use ? await use("db") : null;
  if (!capable) { els("loading").textContent = "Your items can't be loaded in this view. Open the page in Claude, signed in as its owner."; return; }
  db = capable;
  const user = await use("user");
  if (user && (await user.can("data.write")) === false) readOnly = true;
  render();
  setTimeout(() => {
    if (loadFinal) return;
    if (!ITEMS) els("loading").textContent = "Your items haven't loaded yet; the connection may be slow. Keep the page open.";
    else if (!confirmed) els("loading").textContent = "Your saved verdicts haven't loaded yet; the connection may be slow. Keep the page open.";
  }, 10000);
  setTimeout(() => {
    // Fallback: if the store only ever answers from its cache, open anyway, with a warning.
    if (!confirmed && loadedAnswers && ITEMS) {
      confirmed = true; maybeStart();
      setStatus("Your saved verdicts may be out of date: the store hasn't confirmed them. Check the item before you change it.", true);
      render();
    }
  }, 25000);
  db.doc(ITEMS_DOC).onSnapshot(snap => {
    if (!snap.exists) {
      if (!snap.metadata || !snap.metadata.fromCache) { loadFinal = true; els("loading").textContent = `Your items aren't in the page yet. Tell ${CONTACT}.`; }
      return;
    }
    const d = snap.data();
    if (!validItems(d)) { loadFinal = true; els("loading").textContent = `The items stored in this page are not rater ${RATER}'s checks. Tell ${CONTACT}.`; return; }
    ITEMS = d.items;
    if (idx >= ITEMS.length) idx = 0;
    maybeStart(); render();
  }, () => { loadFinal = true; els("loading").textContent = "Your items stopped loading. Reload the page."; });
  db.collection("answers").onSnapshot(snap => {
    // A document with a write still queued here, or one whose last write failed, keeps the
    // newer local body, so a re-tap sends the latest choice.
    snap.docs.forEach(d => {
      const v = d.data();
      if (!v) return;
      if (unsaved.has(d.id) && answers[d.id] && v.at === answers[d.id].at) unsaved.delete(d.id);
      if (!pending[d.id] && !unsaved.has(d.id)) answers[d.id] = v;
    });
    loadedAnswers = true;
    if (!snap.metadata || !snap.metadata.fromCache) confirmed = true;
    maybeStart(); render();
  }, () => {
    broken = true; loadFinal = true; fatalMsg = "Verdicts stopped syncing. Reload the page to continue.";
    if (!started) els("loading").textContent = fatalMsg;
    setStatus(fatalMsg, true); render();
  });
}
start();
</script>
