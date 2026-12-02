<script>
// Rater A's unit check: pairs of unit names from one institution. The items come from the
// store document ITEMS_DOC; each answer is saved at once to answers/A-<item, 3 digits>. The
// page holds no item and nothing of the rules' decision: the store holds only the items and
// these answers.
const D = JSON.parse(document.getElementById("check-data").textContent);
const RATER = D.rater;
const ITEMS_DOC = D.items_doc;
const CONTACT = "Claude";
const CANT_SAVE = "This view can't save answers. Open the page in Claude, signed in as its owner, then reload it.";
const FATAL = ["quota_exceeded", "revoked", "not_granted", "capability_disabled", "capability_removed", "invalid_argument", "transform_error"];
const CODES = new Set(D.choices.map(c => c.code));
const els = id => document.getElementById(id);
let ITEMS = null, answers = {}, idx = 0, view = "check";
let db = null, loadedAnswers = false, confirmed = false, started = false, broken = false;
let readOnly = false, fatalMsg = "", loadFinal = false;
let noteDirty = false, noteTimer = null, advanceTimer = null;
const queues = {}, pending = {}, unsaved = new Set();
const sleep = ms => new Promise(r => setTimeout(r, ms));

function pad(n) { return String(n).padStart(3, "0"); }
function docId(item) { return RATER + "-" + pad(item); }
function ans(item) { return answers[docId(item)] || null; }
function complete(it) { const a = ans(it.item); return !!(a && CODES.has(a.verdict) && !unsaved.has(docId(it.item))); }
function make(tag, cls, t) { const e = document.createElement(tag); if (cls) e.className = cls; if (t !== undefined) e.textContent = t; return e; }

function ruleBlock(box) {
  // The hand-check rules, verbatim: an intro line, then one paragraph per verdict and a closing line.
  D.rules.forEach(r => {
    const p = make("p", "rule");
    if (r.term) { p.append(make("b", "", r.term)); p.append(document.createTextNode(" = " + r.text)); }
    else p.textContent = r.text;
    box.append(p);
  });
}

function buildReference() {
  ruleBlock(els("rules-top-body"));
  const rules = els("rules");
  rules.append(make("h2", "", "Rules"));
  ruleBlock(rules);
  const how = els("howto");
  D.howto.forEach((t, i) => how.append(make(i ? "p" : "h2", "", t)));
  try { if (localStorage.getItem("unitRulesClosed") === "1") els("rules-top").open = false; } catch (e) {}
  els("rules-top").addEventListener("toggle", () => {
    try { localStorage.setItem("unitRulesClosed", els("rules-top").open ? "0" : "1"); } catch (e) {}
  });
}

function choiceButtons(current, can, it) {
  const box = els("verdict");
  box.replaceChildren();
  D.choices.forEach(c => {
    const b = make("button", "choice"); b.type = "button"; b.setAttribute("role", "radio");
    b.setAttribute("aria-checked", String(current === c.code)); b.disabled = !can;
    b.append(make("b", "", c.label), make("kbd", "", c.keys.join(" / ")));
    b.onclick = () => pick(it, c.code);
    box.append(b);
  });
}

function render() {
  document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.view === view)));
  ["check", "rules", "howto"].forEach(v => els("view-" + v).hidden = v !== view);
  const warn = els("warn");
  if (unsaved.size) {
    const list = [...unsaved].map(id => String(Number(id.slice(RATER.length + 1)))).sort((a, b) => a - b);
    warn.textContent = `Not saved: ${list.join(", ")}. ` + (broken ? "This view can't save answers." : `Go back to ${list.length > 1 ? "each" : "it"} and tap your choice again.`);
    warn.hidden = false;
  } else warn.hidden = true;
  const notice = els("notice");
  notice.hidden = !(readOnly || fatalMsg);
  notice.textContent = fatalMsg || (readOnly ? `You can read this page but not save answers. Ask ${CONTACT} to check the page's sharing, then reload it.` : "");
  if (!ITEMS || !started) return;
  const n = ITEMS.length, done = ITEMS.filter(complete).length;
  els("count").textContent = `${done} of ${n} done`;
  els("bar").style.width = (100 * done / n) + "%";
  const it = ITEMS[idx], a = ans(it.item), id = docId(it.item);
  els("loading").hidden = true;
  els("card").hidden = false;
  els("pos").textContent = `Item ${it.item} of ${n}`;
  const st = els("state");
  if (unsaved.has(id)) { st.className = "state err"; st.textContent = "Not saved"; }
  else if (complete(it)) { st.className = "state ok"; st.textContent = "Done"; }
  else { st.className = "state open"; st.textContent = "Open"; }
  els("inst").textContent = it.institution || "(no name)";
  els("name-a").textContent = it.name_a;
  els("name-b").textContent = it.name_b;
  els("ctx-a").textContent = it.context_a || "–";
  els("ctx-b").textContent = it.context_b || "–";
  const can = !!db && confirmed && !broken && !readOnly;
  choiceButtons(a && a.verdict, can, it);
  const note = els("note");
  if (!noteDirty) note.value = (a && a.note) || "";
  note.disabled = !can;
  els("prev").disabled = view === "check" && idx === 0;
  els("next").disabled = view === "check" && idx === n - 1;
  els("next-open").disabled = view === "check" && done === n;
  const ad = els("alldone");
  ad.hidden = !(done === n && !unsaved.size);
  ad.textContent = `All ${n} items are done. Tell ${CONTACT} you're finished; your answers are saved here.`;
}

function setStatus(t, err) { const s = els("status"); s.textContent = t; s.className = "status" + (err ? " err" : ""); }

function save(it, patch) {
  if (readOnly || !confirmed || broken) return;
  const id = docId(it.item), prev = answers[id] || {};
  const body = { rater: RATER, item: it.item, verdict: prev.verdict || "", note: prev.note || "", ...patch, at: new Date().toISOString() };
  if (patch.note === undefined && noteDirty) body.note = takeNote();
  answers[id] = body;
  pending[id] = (pending[id] || 0) + 1;
  render();
  setStatus("Saving…");
  // One write at a time per document: a slow write is waited out, never overlapped.
  const put = () => {
    const t = setTimeout(() => setStatus(`Still saving item ${it.item}…`), 15000);
    return db.doc("answers/" + id).set(body).finally(() => clearTimeout(t));
  };
  queues[id] = (queues[id] || Promise.resolve())
    .then(put)
    .catch(e => { if (FATAL.includes(e && e.code)) throw e; return sleep(300 + Math.random() * 1200).then(put); })
    .then(() => { unsaved.delete(id); setStatus(`Saved · item ${it.item}`); },
      e => {
        unsaved.add(id);
        const code = e && e.code;
        if (code === "quota_exceeded") { fatalMsg = `The page's store is full. Tell ${CONTACT}.`; setStatus(fatalMsg, true); }
        else if (FATAL.includes(code)) { broken = true; fatalMsg = CANT_SAVE; setStatus(CANT_SAVE, true); }
        else setStatus(`Item ${it.item} was not saved: the connection dropped.`, true);
      })
    .finally(() => { pending[id] -= 1; render(); });
}

function pick(it, code) {
  // A verdict saves at once (with the note as typed) and opens the next open item. The first
  // verdict folds the rules at the top away (they stay one tap away there and in Rules).
  if (!db || !confirmed || broken || readOnly) return;
  if (els("rules-top").open) els("rules-top").open = false;
  save(it, { verdict: code });
  clearTimeout(advanceTimer);
  advanceTimer = setTimeout(() => { if (ITEMS[idx] === it) nextOpen(); }, 350);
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
  clearTimeout(advanceTimer);
  if (view !== "check") { view = "check"; if (!toCheck) { render(); window.scrollTo({ top: 0 }); return; } }
  leaveItem();
  idx = Math.max(0, Math.min(ITEMS.length - 1, i));
  setStatus(fatalMsg, !!fatalMsg); render();
  if (!els("rules-top").open) els("card").scrollIntoView({ block: "start" });
}
function firstOpen() { const i = ITEMS.findIndex(it => !complete(it)); return i < 0 ? 0 : i; }
function nextOpen() {
  if (view !== "check") return go(idx);
  const n = ITEMS.length;
  for (let s = 1; s <= n; s++) { const i = (idx + s) % n; if (!complete(ITEMS[i])) return go(i); }
  render();
}

els("note").addEventListener("input", () => { noteDirty = true; clearTimeout(noteTimer); noteTimer = setTimeout(flushNote, 900); });
els("note").addEventListener("blur", flushNote);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flushNote(); });
window.addEventListener("pagehide", flushNote);
els("prev").onclick = () => go(idx - 1);
els("next").onclick = () => go(idx + 1);
els("next-open").onclick = nextOpen;
els("jump-go").onclick = () => {
  const v = Number(els("jump-to").value.trim());
  const i = ITEMS ? ITEMS.findIndex(it => it.item === v) : -1;
  if (i >= 0) { els("jump-to").value = ""; els("jump-to").blur(); go(i, true); }
  else setStatus(`Enter an item number from 1 to ${ITEMS ? ITEMS.length : D.n}.`, true);
};
els("jump-to").addEventListener("keydown", e => { if (e.key === "Enter") els("jump-go").click(); });
document.querySelectorAll(".tab").forEach(t => t.onclick = () => { leaveItem(); view = t.dataset.view; render(); window.scrollTo({ top: 0 }); });
document.addEventListener("keydown", e => {
  if (["TEXTAREA", "INPUT"].includes(e.target.tagName)) {
    if (e.key === "Escape") e.target.blur();
    return;
  }
  // Enter or Space on a button, the Rules heading or a link is that control's own action
  // (a click or a toggle), never also a move to the next item.
  if ((e.key === "Enter" || e.key === " ") && e.target.closest && e.target.closest("button, summary, a")) return;
  if (e.metaKey || e.ctrlKey || e.altKey) return;
  if (e.key === "r" || e.key === "R") { leaveItem(); view = view === "rules" ? "check" : "rules"; render(); return; }
  if (view !== "check" || !ITEMS || !started) return;
  if (e.key === "ArrowRight") { go(idx + 1); return; }
  if (e.key === "ArrowLeft") { go(idx - 1); return; }
  if (e.key === "Enter") { nextOpen(); return; }
  if (e.key === "n" || e.key === "N") { e.preventDefault(); els("note").focus(); return; }
  const c = D.choices.find(x => x.keys.includes(e.key.toLowerCase()));
  if (c) pick(ITEMS[idx], c.code);
});

function maybeStart() {
  // Open only on the store's confirmed answers, so a copy cached on another visit never
  // decides the start item or feeds a save.
  if (started || !ITEMS || !confirmed) return;
  started = true; idx = firstOpen(); setStatus("");
}

function validItems(d) {
  if (!d || d.rater !== RATER || !Array.isArray(d.items) || d.items.length !== d.n || d.n !== D.n) return false;
  return d.items.every((it, i) => it && it.item === i + 1 && typeof it.name_a === "string" && typeof it.name_b === "string"
    && typeof it.context_a === "string" && typeof it.context_b === "string");
}

async function start() {
  buildReference();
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
    else if (!confirmed) els("loading").textContent = "Your saved answers haven't loaded yet; the connection may be slow. Keep the page open.";
  }, 10000);
  setTimeout(() => {
    // Fallback: if the store only ever answers from its cache, open anyway, with a warning.
    if (!confirmed && loadedAnswers && ITEMS) {
      confirmed = true; maybeStart();
      setStatus("Your saved answers may be out of date: the store hasn't confirmed them. Check the item before you change it.", true);
      render();
    }
  }, 25000);
  db.doc(ITEMS_DOC).onSnapshot(snap => {
    if (!snap.exists) {
      if (!snap.metadata || !snap.metadata.fromCache) { loadFinal = true; els("loading").textContent = `Your items aren't in the page yet. Tell ${CONTACT}.`; }
      return;
    }
    const d = snap.data();
    if (!validItems(d)) { loadFinal = true; els("loading").textContent = `The items stored in this page are not rater ${RATER}'s unit check. Tell ${CONTACT}.`; return; }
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
    broken = true; loadFinal = true; fatalMsg = "Answers stopped syncing. Reload the page to continue.";
    if (!started) els("loading").textContent = fatalMsg;
    setStatus(fatalMsg, true); render();
  });
}
start();
</script>
