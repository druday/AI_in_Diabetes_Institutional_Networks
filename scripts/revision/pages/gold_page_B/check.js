
const RATER = "B";
const ITEMS_DOC = "gold/rater_B";
// False on a page the owner shares with the other rater: the owner then sees the items and the
// count only, never that rater's labels, and can change nothing.
const OWNER_IS_RATER = false;
const CONTACT = "rater A";
const CANT_SAVE = "This view can't save labels. Open the link signed in to claude.ai; if it still can't save, ask rater A to share the page with you as Editor, then reload it.";
const HOWTO = [
  "Gold standard, codebook version 2: rater B.",
  "Label each affiliation with one code from codebook version 2. The codes and what each covers are under Codebook; the decision rules, applied in order, are under Rules. They are the same rules the model is given.",
  "Work alone. Do not discuss items with the other rater, and do not look up model labels, until both of you have finished.",
  "Judge only from the text shown. Choose a code from the list.",
  "If the text does not let you decide between codes, still give your best code and switch on Unresolved. Use the note for anything you want to record.",
  "About 30 seconds an item; about two hours in all.",
  "Every tap saves at once. You can stop and come back at any time, on a phone or a computer; the page opens at the first item without a code. Next unlabeled skips to the next item that has no code yet. If an item could not be saved, a red line at the bottom names it: go back to it and tap your choice again."
];
const CB = JSON.parse(document.getElementById("codebook-data").textContent);
const CODE_SET = new Set(CB.codes.map(c => c.code));
const FATAL = ["quota_exceeded", "revoked", "not_granted", "capability_disabled", "capability_removed", "invalid_argument", "transform_error"];
const els = id => document.getElementById(id);
let ITEMS = null, answers = {}, idx = 0, view = "label";
let db = null, loadedAnswers = false, confirmed = false, started = false, broken = false;
let ownerPreview = false, readOnly = false, fatalMsg = "", loadFinal = false;
let noteDirty = false, noteTimer = null;
const queues = {}, pending = {}, unsaved = new Set();

function docId(item) { return RATER + "-" + String(item).padStart(3, "0"); }
function ans(item) { return answers[docId(item)] || null; }
function coded(item) { const a = ans(item); return !!(a && CODE_SET.has(a.code)) && !unsaved.has(docId(item)); }
const sleep = ms => new Promise(r => setTimeout(r, ms));

function buildReference() {
  const cb = els("cb");
  CB.codes.forEach(c => {
    const d = document.createElement("div");
    const id = document.createElement("span"); id.className = "cid"; id.textContent = c.code;
    const body = document.createElement("p"); body.style.margin = "0";
    const b = document.createElement("b"); b.textContent = c.domain;
    const s = document.createElement("span"); s.textContent = c.covers;
    body.append(b, s); d.append(id, body); cb.append(d);
  });
  const rules = els("rules"); let ul = null;
  CB.rules.forEach(line => {
    const sub = /^\s{4,}- /.test(line);
    const text = sub ? line.replace(/^\s+- /, "") : line;
    if (sub) {
      if (!ul) { ul = document.createElement("ul"); rules.append(ul); }
      const li = document.createElement("li"); li.textContent = text; ul.append(li); return;
    }
    ul = null;
    if (text === text.toUpperCase() && /[A-Z]/.test(text)) {
      const h = document.createElement("h2"); h.textContent = text; rules.append(h); return;
    }
    const p = document.createElement("p");
    const m = text.match(/^(\d+\.\s[^.]+\.)(.*)$/);
    if (m) { const sp = document.createElement("span"); sp.className = "rn"; sp.textContent = m[1]; p.append(sp, document.createTextNode(m[2])); }
    else p.textContent = text;
    rules.append(p);
  });
  const how = els("howto");
  HOWTO.forEach((t, i) => { const p = document.createElement(i ? "p" : "h2"); p.textContent = t; how.append(p); });
  const list = els("codes");
  CB.codes.forEach(c => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "code"; b.setAttribute("role", "radio"); b.dataset.code = c.code;
    b.setAttribute("aria-checked", "false");
    const id = document.createElement("span"); id.className = "cid"; id.textContent = c.code;
    const body = document.createElement("span");
    const n = document.createElement("span"); n.className = "cname"; n.textContent = c.domain;
    const cov = document.createElement("span"); cov.className = "ccov"; cov.textContent = c.covers;
    body.append(n, cov); b.append(id, body);
    b.onclick = () => chooseCode(c.code);
    list.append(b);
  });
}

function render() {
  document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.view === view)));
  ["label", "codebook", "rules", "howto"].forEach(v => els("view-" + v).hidden = v !== view);
  const warn = els("warn");
  if (unsaved.size) {
    const list = [...unsaved].map(id => String(parseInt(id.slice(2), 10))).sort((x, y) => x - y);
    warn.textContent = `Not saved: item${list.length > 1 ? "s" : ""} ${list.join(", ")}. ` + (broken
      ? "This view can't save labels."
      : `Go back to ${list.length > 1 ? "each" : "it"} and tap your choice again.`);
    warn.hidden = false;
  } else warn.hidden = true;
  const notice = els("notice");
  notice.hidden = !(ownerPreview || readOnly || fatalMsg);
  notice.textContent = ownerPreview
    ? `Owner view of rater ${RATER}'s page. Rater ${RATER}'s labels stay hidden here and nothing can be changed, so the two ratings stay independent. You see the units and how many have a code.`
    : fatalMsg ? fatalMsg
    : readOnly ? `You can read this page but not save labels. Ask ${CONTACT} to share it with you as Editor, then reload it.` : "";
  if (!ITEMS || !started) return;
  const n = ITEMS.length;
  const done = ITEMS.filter(it => coded(it.item)).length;
  const flagged = ownerPreview ? 0 : ITEMS.filter(it => { const a = ans(it.item); return a && a.unresolved === true; }).length;
  els("count").textContent = (ownerPreview ? `Rater ${RATER}: ` : "") + `${done} of ${n} labeled` + (flagged ? ` · ${flagged} unresolved` : "");
  els("bar").style.width = (100 * done / n) + "%";
  els("loading").hidden = true;
  els("card").hidden = false;
  const it = ITEMS[idx], a = ownerPreview ? null : ans(it.item), id = docId(it.item);
  els("pos").textContent = `Item ${it.item} of ${n}`;
  els("jump-to").max = String(n);
  const st = els("state");
  if (ownerPreview) { st.className = "state open"; st.textContent = "Label hidden"; }
  else if (unsaved.has(id)) { st.className = "state err"; st.textContent = "Not saved"; }
  else if (a && CODE_SET.has(a.code)) { st.className = "state " + (a.unresolved ? "flag" : "coded"); st.textContent = a.code + (a.unresolved ? " · unresolved" : ""); }
  else { st.className = "state open"; st.textContent = a && a.unresolved ? "No code yet · unresolved" : "Not labeled"; }
  els("affil").textContent = it.text;
  const can = !!db && confirmed && !broken && !ownerPreview && !readOnly;
  const un = els("unresolved"); un.checked = !!(a && a.unresolved); un.disabled = !can;
  const note = els("note");
  if (!noteDirty) note.value = (a && a.note) || "";
  note.disabled = !can;
  document.querySelectorAll(".code").forEach(b => { b.setAttribute("aria-checked", String(!!(a && a.code === b.dataset.code))); b.disabled = !can; });
  els("prev").disabled = view === "label" && idx === 0;
  els("next").disabled = view === "label" && idx >= n - 1;
  els("next-open").disabled = view === "label" && (done === n || ownerPreview);
  const ad = els("alldone");
  ad.hidden = !(done === n && !unsaved.size);
  ad.textContent = ownerPreview
    ? `Rater ${RATER} has given all ${n} items a code.`
    : `All ${n} items have a code` + (flagged ? ` (${flagged} marked unresolved)` : "") + `. Tell ${CONTACT} you're done; your labels are saved here.`;
}

function setStatus(text, err) { const s = els("status"); s.textContent = text; s.className = "status" + (err ? " err" : ""); }

function save(item, patch, okText) {
  if (ownerPreview || readOnly || !confirmed) return;
  const id = docId(item), prev = answers[id] || {};
  const body = { rater: RATER, item, code: prev.code || "", unresolved: prev.unresolved === true, note: prev.note || "", ...patch, at: new Date().toISOString() };
  answers[id] = body;
  pending[id] = (pending[id] || 0) + 1;
  render();
  setStatus("Saving…");
  // One write at a time per document: a slow write is waited out, never overlapped.
  const put = () => {
    const t = setTimeout(() => setStatus(`Still saving item ${item}…`), 15000);
    return db.doc("answers/" + id).set(body).finally(() => clearTimeout(t));
  };
  queues[id] = (queues[id] || Promise.resolve())
    .then(put)
    .catch(e => { if (FATAL.includes(e && e.code)) throw e; return sleep(300 + Math.random() * 1200).then(put); })
    .then(() => { unsaved.delete(id); setStatus(okText || "Saved"); },
      e => {
        unsaved.add(id);
        const code = e && e.code;
        if (code === "quota_exceeded") { fatalMsg = `The page's store is full. Tell ${CONTACT}.`; setStatus(fatalMsg, true); }
        else if (FATAL.includes(code)) { broken = true; fatalMsg = CANT_SAVE; setStatus(CANT_SAVE, true); }
        else setStatus(`Item ${item} was not saved: the connection dropped.`, true);
      })
    .finally(() => { pending[id] -= 1; render(); });
}

function takeNote() { clearTimeout(noteTimer); noteDirty = false; return els("note").value.trim(); }
function chooseCode(code) {
  const it = ITEMS[idx]; const c = CB.codes.find(x => x.code === code);
  save(it.item, { code, note: takeNote() }, `Saved · item ${it.item}: ${code} ${c.domain}`);
}
function flushNote() {
  clearTimeout(noteTimer);
  if (!noteDirty || !ITEMS || !db || !confirmed || broken || ownerPreview || readOnly) return;
  const it = ITEMS[idx], a = ans(it.item) || {}, v = takeNote();
  if (v !== (a.note || "")) save(it.item, { note: v });
}
function leaveItem() { flushNote(); noteDirty = false; els("note").blur(); }
function go(i) {
  if (!ITEMS) return;
  if (view !== "label") { view = "label"; render(); window.scrollTo({ top: 0 }); return; }
  leaveItem();
  idx = Math.max(0, Math.min(ITEMS.length - 1, i));
  setStatus(fatalMsg, !!fatalMsg); render(); window.scrollTo({ top: 0 });
}
function firstOpen() { const i = ITEMS.findIndex(it => !coded(it.item)); return i < 0 ? 0 : i; }
function nextOpen() {
  if (view !== "label") return go(idx);
  const n = ITEMS.length;
  for (let s = 1; s <= n; s++) { const i = (idx + s) % n; if (!coded(ITEMS[i].item)) return go(i); }
}

els("unresolved").onchange = e => { const it = ITEMS[idx]; save(it.item, { unresolved: e.target.checked, note: takeNote() }); };
els("note").addEventListener("input", () => { noteDirty = true; clearTimeout(noteTimer); noteTimer = setTimeout(flushNote, 900); });
els("note").addEventListener("blur", flushNote);
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flushNote(); });
window.addEventListener("pagehide", flushNote);
els("prev").onclick = () => go(idx - 1);
els("next").onclick = () => go(idx + 1);
els("next-open").onclick = nextOpen;
els("jump-go").onclick = () => {
  const v = parseInt(els("jump-to").value, 10);
  if (ITEMS && v >= 1 && v <= ITEMS.length) { els("jump-to").value = ""; els("jump-to").blur(); go(v - 1); }
  else setStatus(`Enter an item number from 1 to ${ITEMS ? ITEMS.length : 254}.`, true);
};
els("jump-to").addEventListener("keydown", e => { if (e.key === "Enter") els("jump-go").click(); });
document.querySelectorAll(".tab").forEach(t => t.onclick = () => { leaveItem(); view = t.dataset.view; render(); window.scrollTo({ top: 0 }); });
document.addEventListener("keydown", e => {
  if (["TEXTAREA", "INPUT"].includes(e.target.tagName) || view !== "label") return;
  if (e.key === "ArrowRight") go(idx + 1);
  else if (e.key === "ArrowLeft") go(idx - 1);
});
try { if (localStorage.getItem("goldFull") === "1") { els("full").checked = true; els("codes").classList.add("full"); } } catch (e) {}
els("full").onchange = e => { els("codes").classList.toggle("full", e.target.checked); try { localStorage.setItem("goldFull", e.target.checked ? "1" : "0"); } catch (err) {} };

function maybeStart() {
  // Open only on the store's confirmed answers, so a copy cached on another visit never
  // decides the start item or feeds a save.
  if (started || !ITEMS || !confirmed) return;
  started = true; idx = ownerPreview ? 0 : firstOpen(); setStatus("");
}

async function start() {
  buildReference();
  render();
  const use = globalThis.claude && typeof globalThis.claude.use === "function" ? globalThis.claude.use.bind(globalThis.claude) : null;
  const capable = use ? await use("db") : null;
  if (!capable) {
    els("loading").textContent = OWNER_IS_RATER
      ? "Your units can't be loaded in this view. Open the page in Claude, signed in as its owner."
      : "Your units can't be loaded in this view. Open the link signed in to claude.ai, with the access " + CONTACT + " gave you.";
    return;
  }
  db = capable;
  const user = await use("user");
  if (!OWNER_IS_RATER) {
    // Fail closed: on the other rater's page the owner must never get that rater's labels.
    if (!user) { els("loading").textContent = "This page can't confirm who is viewing it. Reload it."; return; }
    let seen = false;
    try { seen = localStorage.getItem("goldOwner") === "1"; } catch (e) {}
    const [isOwner, uid] = await Promise.all([user.isOwner(), user.id()]);
    let ownerId = null;
    try { const m = await db.doc("meta/owner").get(); ownerId = m.exists ? (m.data() || {}).id || null : null; } catch (e) {}
    if (seen || isOwner || (uid && ownerId && uid === ownerId)) {
      ownerPreview = true;
      try { localStorage.setItem("goldOwner", "1"); } catch (e) {}
      if (isOwner && uid && uid !== ownerId) db.doc("meta/owner").set({ id: uid }).catch(() => {});
    }
  }
  if (!ownerPreview && user && (await user.can("data.write")) === false) readOnly = true;
  render();
  setTimeout(() => {
    if (loadFinal) return;
    if (!ITEMS) els("loading").textContent = "Your units haven't loaded yet; the connection may be slow. Keep the page open.";
    else if (!confirmed) els("loading").textContent = "Your saved labels haven't loaded yet; the connection may be slow. Keep the page open.";
  }, 10000);
  setTimeout(() => {
    // Fallback: if the store only ever answers from its cache, open anyway, with a warning.
    if (!confirmed && loadedAnswers && ITEMS) {
      confirmed = true; maybeStart();
      setStatus("Your saved labels may be out of date: the store hasn't confirmed them. Check the item before you change it.", true);
      render();
    }
  }, 25000);
  db.doc(ITEMS_DOC).onSnapshot(snap => {
    if (!snap.exists) {
      if (!snap.metadata || !snap.metadata.fromCache) { loadFinal = true; els("loading").textContent = `Your units aren't in the page yet. Tell ${CONTACT}.`; }
      return;
    }
    const d = snap.data();
    if (!d || d.rater !== RATER || !Array.isArray(d.items) || d.items.length !== d.n) {
      loadFinal = true;
      els("loading").textContent = `The units stored in this page are not rater ${RATER}'s set. Tell ${CONTACT}.`;
      return;
    }
    ITEMS = d.items;
    if (idx >= ITEMS.length) idx = 0;
    maybeStart(); render();
  }, () => { loadFinal = true; els("loading").textContent = "Your units stopped loading. Reload the page."; });
  db.collection("answers").onSnapshot(snap => {
    // A document with a write still queued here, or one whose last write failed, keeps the
    // newer local body, so a re-tap sends the rater's latest choice.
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
    broken = true; loadFinal = true; fatalMsg = "Labels stopped syncing. Reload the page to continue.";
    if (!started) els("loading").textContent = fatalMsg;
    setStatus(fatalMsg, true); render();
  });
}
start();
