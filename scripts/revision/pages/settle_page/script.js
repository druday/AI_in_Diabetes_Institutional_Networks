const ITEMS_DOC = "gold/settlement";
const CB = JSON.parse(document.getElementById("codebook-data").textContent);
const CODE = Object.fromEntries(CB.codes.map(c => [c.code, c]));
const FATAL = ["quota_exceeded", "revoked", "not_granted", "capability_disabled", "capability_removed", "invalid_argument", "transform_error"];
const SECTION_TEXT = {
  disagree: "Raters disagree",
  flagged: "Agreed · flagged unresolved",
  resaved: "Agreed · re-saved after the talk",
};
const FIELDS = { s: ["code", "unresolved", "rule", "reason"], r: ["verdict", "code", "comment"] };
const els = id => document.getElementById(id);
const sleep = ms => new Promise(r => setTimeout(r, ms));

let db = null, uid = null, role = "read";
let DOC = null, RULES = {}, idx = 0, view = "item";
const store = { s: {}, r: {} };          // confirmed or cached documents by id
const lastSnap = { s: {}, r: {} };       // the latest snapshot, including ids being saved
let haveS = false, haveR = false, confirmedS = false, confirmedR = false, confirmedDoc = false;
let started = false, broken = false, fatalMsg = "", loadFinal = false, quickFor = -1, moreFor = -1;
let drafts = { s: {}, r: {} };           // unrecorded edits by item, each with the decision it started from
const saving = { s: new Set(), r: new Set() };

function sid(item) { return "S-" + String(item).padStart(3, "0"); }
function cur() { return DOC.items[idx]; }
function fmtTime(at) {
  const d = new Date(at);
  return isNaN(d) ? "" : d.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}
function codeText(c) { return CODE[c] ? `${c} · ${CODE[c].domain}` : (c || "none"); }
function confirmed() { return confirmedS && confirmedR && confirmedDoc; }
function ready() { return !!db && !!DOC && confirmed() && !broken; }
function pick(x, keys) { const o = {}; keys.forEach(k => { o[k] = x[k]; }); return o; }
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const mine = () => role === "recorder" ? "s" : role === "reviewer" ? "r" : null;

function stateOf(it) {
  const s = store.s[sid(it.item)], r = store.r[sid(it.item)];
  if (!s) return { k: "open", t: "Not settled" };
  if (!r) return { k: "wait", t: "Settled · awaiting review" };
  if (r.settlement_at !== s.at) return { k: "stale", t: "Decision changed since review" };
  return r.verdict === "agree" ? { k: "ok", t: "Reviewer agrees" } : { k: "reopen", t: "Reviewer disagrees" };
}
function shownState(it) {
  const m = mine();
  return m && drafts[m][it.item] ? { k: "draft", t: "Not recorded yet" } : stateOf(it);
}
function needsMe(it) {
  const m = mine();
  if (m && drafts[m][it.item]) return true;
  const k = stateOf(it).k;
  if (role === "recorder") return k === "open" || k === "reopen";
  if (role === "reviewer") return k === "wait" || k === "stale";
  return false;
}

// ---------- drafts ----------
function savedS(it) {
  const s = store.s[sid(it.item)];
  return s ? { code: s.code, unresolved: !!s.unresolved, rule: s.rule || "", reason: s.reason || "" } : { code: "", unresolved: false, rule: "", reason: "" };
}
function savedR(it) {
  const s = store.s[sid(it.item)], r = store.r[sid(it.item)];
  if (!r) return { verdict: "", code: "", comment: "" };
  // A review of an older decision is not carried over: the reviewer chooses again.
  if (!s || r.settlement_at !== s.at) return { verdict: "", code: "", comment: r.comment || "" };
  return { verdict: r.verdict || "", code: r.code || "", comment: r.comment || "" };
}
function baseS(it) {
  // An unsettled unit where both raters gave the same code opens with that code chosen.
  if (store.s[sid(it.item)]) return savedS(it);
  return { code: it.a.code === it.b.code ? it.a.code : "", unresolved: false, rule: "", reason: "" };
}
function base(k, it) { return k === "s" ? baseS(it) : savedR(it); }
function basisNow(it) { const s = store.s[sid(it.item)]; return s ? s.at : null; }
function draft(k, it) { return drafts[k][it.item] || { ...base(k, it), basis: basisNow(it) }; }
function edit(k, patch, redraw = true) {
  const it = cur();
  const d = { ...draft(k, it), ...patch };
  const saved = base(k, it);
  if (same(pick(d, FIELDS[k]), saved)) delete drafts[k][it.item]; else drafts[k][it.item] = d;
  persist();
  if (redraw) render(); else renderHints();
}
function draftKey() { return "settleDrafts:" + role + ":" + (DOC ? DOC.items_sha256 : ""); }
function persist() {
  const k = mine(); if (!k || !DOC) return;
  try { localStorage.setItem(draftKey(), JSON.stringify(drafts[k])); } catch (e) {}
}
function restore() {
  const k = mine(); if (!k || !DOC) return;
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(draftKey()) || "null"); } catch (e) {}
  if (!saved || typeof saved !== "object") return;
  DOC.items.forEach(it => {
    const d = saved[it.item];
    if (!d || typeof d !== "object") return;
    if (!same(pick(d, FIELDS[k]), base(k, it))) drafts[k][it.item] = { ...pick(d, FIELDS[k]), basis: d.basis === undefined ? null : d.basis };
  });
  persist();
}

// ---------- reference tabs ----------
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
  const opts = sel => {
    sel.textContent = "";
    const o = document.createElement("option"); o.value = ""; o.textContent = "Choose a code"; sel.append(o);
    CB.codes.forEach(c => { const x = document.createElement("option"); x.value = c.code; x.textContent = `${c.code} · ${c.domain}`; sel.append(x); });
  };
  opts(els("s-code")); opts(els("r-code"));
}

function buildHowto() {
  const how = els("howto"); how.textContent = "";
  const common = [
    "Gold standard, codebook version 2: settling the units where the two raters' labels need a joint decision.",
    "Three groups of units are here. Raters disagree: the two codes differ. Agreed · flagged unresolved: the codes match, but a rater marked the text as not deciding between codes. Agreed · re-saved after the talk: the codes match, and rater B saved her label again after the raters' talk about the rules (the code may or may not have changed), so the match is confirmed jointly.",
    "No model label is shown here. Do not look up the model's labels or the full-run outputs until the gold set is locked.",
  ];
  const byRole = {
    recorder: [
      "You record the decisions, with rater B, after you have discussed each unit. Choose the settled code (the quick buttons take a rater's code; a unit where you both gave the same code opens with it chosen) and say whether the unit is still unresolved. A rule and a reason are optional; the reviewer reads the reason, so refer to codes, not to raters. Then tap Record and next.",
      "A decision can be changed later; every earlier version is kept and listed under the decision. A change after the reviewer's review sends the unit back to the reviewer.",
      "When the reviewer disagrees, either change the decision, or keep it: write your reply in the reason and tap Keep and next, which sends it back to the reviewer.",
      "Next to do goes to the next unit with no decision, one the reviewer disagrees with, or one with an edit not yet recorded. A red line at the bottom lists units with edits not yet recorded.",
    ],
    reviewer: [
      "You review each settled decision. The two raters' codes are shown without names, in an order that varies by unit. Read the affiliation, the codebook and the rules, then tap Agree or Disagree. When you disagree, give the code you would choose and a short comment. Then tap Record and next.",
      "If a decision changes after your review, the unit comes back to you and you choose again. Units not yet settled can't be reviewed.",
      "Next to do goes to the next decision you have not reviewed, one changed since your review, or one with a review not yet recorded.",
    ],
    read: [
      "This view is read-only. Rater A records the decisions and the senior author reviews them; the raters' codes are shown without names. If you are the third reviewer and see this, ask rater A to share the page with you as Editor, then reload it.",
    ],
  };
  [...common, ...byRole[role]].forEach((t, i) => { const p = document.createElement(i ? "p" : "h2"); p.textContent = t; how.append(p); });
}

// ---------- render ----------
function raterBox(who, x) {
  const box = document.createElement("div"); box.className = "rater";
  const w = document.createElement("span"); w.className = "who"; w.textContent = who;
  const line = document.createElement("div"); line.className = "codeline";
  const id = document.createElement("span"); id.className = "cid"; id.textContent = x.code;
  const nm = document.createElement("span"); nm.className = "cname"; nm.textContent = CODE[x.code] ? CODE[x.code].domain : "";
  line.append(id, nm); box.append(w, line);
  if (x.unresolved) { const f = document.createElement("span"); f.className = "flagnote"; f.textContent = "Marked unresolved"; box.append(f); }
  if (x.note) { const n = document.createElement("span"); n.className = "small"; n.textContent = "Note: " + x.note; box.append(n); }
  return box;
}
function ratersFor(it) {
  // Names only for the recorder, who is rater A; everyone else sees the codes unnamed.
  if (role === "recorder") return [["Rater A", it.a], ["Rater B · student", it.b]];
  const pair = it.reviewer_order === "ba" ? [it.b, it.a] : [it.a, it.b];
  return [["One rater", pair[0]], ["Other rater", pair[1]]];
}
function line(label, value) {
  const p = document.createElement("div"); p.className = "small";
  const b = document.createElement("b"); b.textContent = label + " "; b.style.color = "var(--ink)";
  p.append(b, document.createTextNode(value)); return p;
}
function renderHistory(boxId, sumId, listId, entries, fmt) {
  const box = els(boxId), list = els(listId);
  box.hidden = !entries.length; list.textContent = "";
  els(sumId).textContent = `Earlier versions (${entries.length})`;
  entries.slice().reverse().forEach(e => { const li = document.createElement("li"); li.textContent = fmt(e); list.append(li); });
}
function recordable(it) {
  // What the main button records on this unit, or "" when there is nothing to record.
  if (!ready() || !it) return "";
  const s = store.s[sid(it.item)];
  if (role === "recorder") {
    if (saving.s.has(sid(it.item))) return "";
    if (drafts.s[it.item]) return "record";
    if (!s && CODE[baseS(it).code]) return "record";
    if (stateOf(it).k === "reopen") return "keep";
    return "";
  }
  if (role === "reviewer") return s && drafts.r[it.item] && !saving.r.has(sid(it.item)) ? "record" : "";
  return "";
}
function unrecorded() {
  const m = mine();
  return m ? Object.keys(drafts[m]).map(Number).sort((a, b) => a - b) : [];
}

function renderHints() {
  if (!DOC || !started) return;
  const it = cur(), s = store.s[sid(it.item)], r = store.r[sid(it.item)];
  const warn = els("warn"), list = unrecorded();
  warn.hidden = !list.length;
  warn.textContent = list.length ? `Not recorded yet: unit${list.length > 1 ? "s" : ""} ${list.join(", ")}. Go back to ${list.length > 1 ? "each" : "it"} and tap Record.` : "";
  const what = recordable(it), main = els("next-open");
  const busy = saving.s.has(sid(it.item)) || saving.r.has(sid(it.item));
  if (role === "read") { main.textContent = "Next to do"; main.disabled = true; }
  else if (busy) { main.textContent = "Recording…"; main.disabled = true; }
  else if (what === "record") { main.textContent = "Record and next"; main.disabled = false; }
  else if (what === "keep") { main.textContent = "Keep and next"; main.disabled = false; }
  else { main.textContent = "Next to do"; main.disabled = !DOC.items.some(needsMe); }
  if (role === "recorder") {
    const d = drafts.s[it.item];
    const reopen = stateOf(it).k === "reopen";
    els("s-hint").textContent = d && s && d.basis !== s.at ? "This decision changed while you were editing it. Check it, then record again."
      : d ? "Not recorded yet." : !s && CODE[baseS(it).code] ? "Both raters gave this code. Change it if you settle on another, then tap Record and next."
      : reopen ? "The reviewer disagrees. Change the decision, or reply in the reason and tap Keep and next." : "";
  }
  if (role === "reviewer") {
    const d = drafts.r[it.item];
    const restale = !!(s && r && r.settlement_at !== s.at);
    els("r-hint").textContent = !s ? "This unit has no decision to review yet."
      : d && d.basis !== s.at ? "The decision changed while you were reviewing it. Read it again, then record your review."
      : d ? "Not recorded yet." : restale ? "The decision changed after your review: choose Agree or Disagree again." : "";
  }
}

function render() {
  document.querySelectorAll(".tab").forEach(t => t.setAttribute("aria-selected", String(t.dataset.view === view)));
  ["item", "overview", "codebook", "rules", "howto"].forEach(v => els("view-" + v).hidden = v !== view);
  const notice = els("notice");
  const unconfirmed = started && !confirmed() && !broken;
  notice.hidden = !(fatalMsg || unconfirmed);
  notice.textContent = fatalMsg || (unconfirmed ? "These decisions come from this device's copy; the store hasn't confirmed them yet, so nothing can be recorded. Keep the page open, or reload it." : "");
  els("role").textContent = "";
  const rb = document.createElement("b");
  rb.textContent = role === "recorder" ? "Recording decisions" : role === "reviewer" ? "Third review" : "Read-only view";
  els("role").append(rb, document.createTextNode(
    role === "recorder" ? " · signed in as the page's owner"
      : role === "reviewer" ? " · the raters are shown unnamed. If you are not the senior author, close this page and tell rater A."
        : " · nothing can be changed here"));
  if (!DOC || !started) return;
  const n = DOC.items.length;
  const st = DOC.items.map(stateOf);
  const settled = st.filter(s => s.k !== "open").length;
  const agreed = st.filter(s => s.k === "ok").length;
  const reopened = st.filter(s => s.k === "reopen").length;
  const stale = st.filter(s => s.k === "stale").length;
  const pending = unrecorded().length;
  els("count").textContent = `${settled} of ${n} settled · ${agreed + reopened} reviewed` + (reopened ? ` (${reopened} disputed)` : "") + (stale ? ` · ${stale} changed since review` : "") + (pending ? ` · ${pending} not recorded` : "");
  els("bar1").style.width = (100 * agreed / n) + "%";
  els("bar2").style.width = (100 * (settled - agreed) / n) + "%";
  els("loading").hidden = true;
  els("card").hidden = false;
  if (view === "overview") renderOverview();

  const it = cur(), s = store.s[sid(it.item)], r = store.r[sid(it.item)], status1 = shownState(it);
  els("pos").textContent = `Unit ${it.item} of ${n}`;
  els("sec").textContent = SECTION_TEXT[it.section] || it.section;
  const tag = els("tag");
  tag.hidden = !it.tags.includes("resaved");
  tag.textContent = role === "recorder" ? "B re-saved after the talk" : "A label was re-saved after the talk";
  const chip = els("state"); chip.className = "chip " + status1.k; chip.textContent = status1.t;
  els("jump-to").max = String(n);
  els("affil").textContent = it.text;
  const raters = els("raters"); raters.textContent = "";
  ratersFor(it).forEach(([who, x]) => raters.append(raterBox(who, x)));

  // Settled decision
  const scur = els("s-current"); scur.textContent = "";
  if (s) {
    const lineEl = document.createElement("div"); lineEl.className = "codeline";
    const id = document.createElement("span"); id.className = "cid"; id.textContent = s.code;
    const nm = document.createElement("span"); nm.className = "cname"; nm.textContent = CODE[s.code] ? CODE[s.code].domain : "";
    lineEl.append(id, nm); scur.append(lineEl);
    if (s.unresolved) { const f = document.createElement("span"); f.className = "flagnote"; f.textContent = "Still unresolved after discussion"; scur.append(f); }
    scur.append(line("Rule:", RULES[s.rule] || s.rule));
    if (s.reason) scur.append(line("Reason:", s.reason));
    scur.append(line("Recorded:", fmtTime(s.at)));
  } else {
    const p = document.createElement("div"); p.className = "small"; p.textContent = "No decision recorded yet."; scur.append(p);
  }
  renderHistory("s-history", "s-history-sum", "s-history-list", (s && s.history) || [],
    e => `${codeText(e.code)}${e.unresolved ? ", unresolved" : ""} · ${RULES[e.rule] || e.rule}${e.reason ? " · " + e.reason : ""} · ${fmtTime(e.at)}`);
  const isRec = role === "recorder";
  els("s-form").hidden = !isRec;
  ["s-code", "s-unres", "s-rule", "s-reason"].forEach(i => { if (!isRec) els(i).disabled = true; });
  if (isRec) {
    const d = draft("s", it), busy = saving.s.has(sid(it.item)), can = ready() && !busy;
    if (quickFor !== idx) {
      // Built once per unit, so a re-render never swallows a tap on these buttons.
      quickFor = idx;
      const quick = els("quick"); quick.textContent = "";
      const agreedCode = it.a.code === it.b.code;
      [["A", it.a.code], ["B", it.b.code]].forEach(([w, c], i) => {
        if (i === 1 && agreedCode) return;
        const b = document.createElement("button"); b.type = "button"; b.className = "qbtn"; b.dataset.code = c;
        const id = document.createElement("span"); id.className = "cid"; id.textContent = c;
        b.append(document.createTextNode(agreedCode ? "Use the agreed code " : `Use ${w}'s code `), id);
        b.onclick = () => edit("s", { code: c }); quick.append(b);
      });
    }
    els("quick").querySelectorAll("button").forEach(b => { b.disabled = !can; });
    els("s-code").value = d.code; els("s-code").disabled = !can;
    els("s-unres").checked = d.unresolved; els("s-unres").disabled = !can;
    els("s-rule").value = d.rule; els("s-rule").disabled = !can;
    if (document.activeElement !== els("s-reason")) els("s-reason").value = d.reason;
    els("s-reason").disabled = !can;
    // Open the optional part when it holds something, or when a reply to the reviewer is needed.
    if (moreFor !== idx) { moreFor = idx; els("s-more").open = !!(d.rule || d.reason || stateOf(it).k === "reopen"); }
  }

  // Third review
  const rcur = els("r-current"); rcur.textContent = "";
  if (r) {
    const v = document.createElement("div"); v.className = "codeline";
    const c = document.createElement("span"); c.className = "chip " + (r.verdict === "agree" ? "ok" : "reopen");
    c.textContent = r.verdict === "agree" ? "Agrees" : "Disagrees"; v.append(c);
    if (r.verdict === "disagree" && r.code) { const id = document.createElement("span"); id.className = "cid"; id.textContent = r.code; const nm = document.createElement("span"); nm.className = "cname"; nm.textContent = CODE[r.code] ? CODE[r.code].domain : ""; v.append(id, nm); }
    rcur.append(v);
    if (r.comment) rcur.append(line("Comment:", r.comment));
    rcur.append(line("Reviewed:", fmtTime(r.at)));
    if (s && r.settlement_at !== s.at) { const w = document.createElement("span"); w.className = "flagnote"; w.textContent = "The decision changed after this review."; rcur.append(w); }
  } else {
    const p = document.createElement("div"); p.className = "small"; p.textContent = s ? "Not reviewed yet." : "Waiting for a decision."; rcur.append(p);
  }
  renderHistory("r-history", "r-history-sum", "r-history-list", (r && r.history) || [],
    e => `${e.verdict === "agree" ? "Agreed" : "Disagreed"}${e.verdict === "disagree" && e.code ? " (" + codeText(e.code) + ")" : ""}${e.comment ? " · " + e.comment : ""} · ${fmtTime(e.at)}`);
  const isRev = role === "reviewer";
  els("r-form").hidden = !isRev;
  ["r-agree", "r-disagree", "r-code", "r-comment"].forEach(i => { if (!isRev) els(i).disabled = true; });
  if (isRev) {
    const d = draft("r", it), busy = saving.r.has(sid(it.item)), can = ready() && !busy && !!s;
    els("r-agree").setAttribute("aria-pressed", String(d.verdict === "agree"));
    els("r-disagree").setAttribute("aria-pressed", String(d.verdict === "disagree"));
    els("r-agree").disabled = !can; els("r-disagree").disabled = !can;
    els("r-code").value = d.code; els("r-code").disabled = !can || d.verdict !== "disagree";
    if (document.activeElement !== els("r-comment")) els("r-comment").value = d.comment;
    els("r-comment").disabled = !can;
  }
  renderHints();

  els("prev").disabled = view === "item" && idx === 0;
  els("next").disabled = view === "item" && idx >= n - 1;
}

function renderOverview() {
  els("ov-raters").textContent = role === "recorder" ? "Rater A · B" : "Raters' codes";
  const body = els("ov-body"); body.textContent = "";
  DOC.items.forEach((it, i) => {
    const tr = document.createElement("tr"); tr.className = "row"; tr.tabIndex = 0;
    const s = store.s[sid(it.item)], st = shownState(it);
    const pair = role !== "recorder" && it.reviewer_order === "ba" ? [it.b.code, it.a.code] : [it.a.code, it.b.code];
    const cells = [String(it.item), SECTION_TEXT[it.section] || it.section, pair.join(" · "), s ? s.code + (s.unresolved ? " (unresolved)" : "") : "–"];
    cells.forEach((t, j) => { const td = document.createElement("td"); if (j === 0) td.className = "num"; td.textContent = t; tr.append(td); });
    const td = document.createElement("td"); const c = document.createElement("span"); c.className = "chip " + st.k; c.textContent = st.t; td.append(c); tr.append(td);
    const open = () => { view = "item"; idx = i; setStatus(""); render(); window.scrollTo({ top: 0 }); };
    tr.onclick = open; tr.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } };
    body.append(tr);
  });
}

function setStatus(text, err) { const s = els("status"); s.textContent = text; s.className = "status" + (err ? " err" : ""); }

// ---------- saving ----------
async function write(path, body) {
  const put = () => db.doc(path).set(body);
  try { await put(); }
  catch (e) {
    if (FATAL.includes(e && e.code)) throw e;
    await sleep(400 + Math.random() * 1200);
    await put();
  }
}
function failed(e, what) {
  const code = e && e.code;
  if (code === "quota_exceeded") { fatalMsg = "The page's store is full. Tell rater A."; broken = true; }
  else if (FATAL.includes(code)) {
    broken = true;
    fatalMsg = role === "reviewer"
      ? "This view can't save reviews. Ask rater A to share the page with you as Editor, then reload it."
      : "This view can't save. Reload the page; if it still can't, tell rater A.";
  }
  setStatus(fatalMsg || `${what} was not recorded: the connection dropped. It stays listed in red until it is recorded.`, true);
}
function resync(k, id) {
  // After a failed save, show the store's latest copy again (the snapshot skipped this id).
  if (lastSnap[k][id]) store[k][id] = lastSnap[k][id]; else delete store[k][id];
}

async function saveSettlement() {
  if (!ready() || role !== "recorder") return;
  const it = cur(), id = sid(it.item), s = store.s[id];
  const d = drafts.s[it.item] || { ...baseS(it), basis: basisNow(it) };
  const keeping = !drafts.s[it.item] && !!s;
  if (keeping && stateOf(it).k !== "reopen") return false;
  if (d.basis !== basisNow(it)) {
    drafts.s[it.item] = { ...d, basis: basisNow(it) }; persist(); render();
    setStatus("This decision changed while you were editing it. Check it, then record again.", true); return false;
  }
  if (!CODE[d.code]) { setStatus("Choose the settled code.", true); return false; }
  if (d.rule && !RULES[d.rule]) { setStatus("Choose a rule from the list, or leave it blank.", true); return false; }
  if (keeping && !d.reason.trim()) { els("s-more").open = true; setStatus("To keep the decision, reply to the reviewer in the reason first.", true); return false; }
  const hist = s ? [...(s.history || []), pick(s, ["code", "unresolved", "rule", "reason", "at", "by"])] : [];
  const body = { item: it.item, code: d.code, unresolved: !!d.unresolved, rule: d.rule, reason: d.reason.trim(), at: new Date().toISOString(), by: uid, history: hist };
  saving.s.add(id); render(); setStatus("Recording…");
  let ok = false;
  try {
    await write("settlement/" + id, body);
    ok = true; store.s[id] = body; delete drafts.s[it.item]; persist();
    setStatus(keeping ? `Kept · unit ${it.item} goes back to the reviewer` : `Recorded · unit ${it.item}: ${codeText(d.code)}`);
  } catch (e) { failed(e, `Unit ${it.item}'s decision`); }
  finally { saving.s.delete(id); if (!ok) resync("s", id); render(); }
  return ok;
}

async function saveReview() {
  if (!ready() || role !== "reviewer") return;
  const it = cur(), id = sid(it.item), s = store.s[id], r = store.r[id], d = drafts.r[it.item];
  if (!d) return false;
  if (!s) { setStatus("This unit has no decision to review yet.", true); return false; }
  if (d.basis !== s.at) {
    // The verdict was about the earlier decision: clear it so it is chosen again.
    const nd = { ...d, verdict: "", code: "", basis: s.at };
    if (same(pick(nd, FIELDS.r), savedR(it))) delete drafts.r[it.item]; else drafts.r[it.item] = nd;
    persist(); render();
    setStatus("The decision changed while you were reviewing it. Read it again, then record your review.", true); return false;
  }
  if (d.verdict !== "agree" && d.verdict !== "disagree") { setStatus("Tap Agree or Disagree.", true); return false; }
  if (d.verdict === "disagree" && !CODE[d.code]) { setStatus("Choose the code you would give.", true); return false; }
  if (d.verdict === "disagree" && !d.comment.trim()) { setStatus("Add a short comment on why you disagree.", true); return false; }
  const hist = r ? [...(r.history || []), pick(r, ["verdict", "code", "comment", "settlement_at", "at", "by"])] : [];
  const body = { item: it.item, verdict: d.verdict, code: d.verdict === "disagree" ? d.code : "", comment: d.comment.trim(), settlement_at: s.at, at: new Date().toISOString(), by: uid, history: hist };
  saving.r.add(id); render(); setStatus("Recording…");
  let ok = false;
  try {
    await write("review/" + id, body);
    ok = true; store.r[id] = body; delete drafts.r[it.item]; persist();
    setStatus(`Recorded · review of unit ${it.item}: ${d.verdict === "agree" ? "agree" : "disagree"}`);
  } catch (e) { failed(e, `The review of unit ${it.item}`); }
  finally { saving.r.delete(id); if (!ok) resync("r", id); render(); }
  return ok;
}

// ---------- inputs ----------
els("s-code").onchange = e => edit("s", { code: e.target.value });
els("s-unres").onchange = e => edit("s", { unresolved: e.target.checked });
els("s-rule").onchange = e => edit("s", { rule: e.target.value });
els("s-reason").addEventListener("input", e => edit("s", { reason: e.target.value }, false));
els("r-agree").onclick = () => edit("r", { verdict: "agree", code: "" });
els("r-disagree").onclick = () => edit("r", { verdict: "disagree" });
els("r-code").onchange = e => edit("r", { code: e.target.value });
els("r-comment").addEventListener("input", e => edit("r", { comment: e.target.value }, false));

function go(i) {
  if (!DOC || !started) return;
  if (view !== "item") { view = "item"; render(); window.scrollTo({ top: 0 }); return; }
  if (document.activeElement && document.activeElement.blur) document.activeElement.blur();
  idx = Math.max(0, Math.min(DOC.items.length - 1, i));
  setStatus(""); render(); window.scrollTo({ top: 0 });
}
function nextOpen() {
  if (!DOC || !started) return;
  const n = DOC.items.length;
  const from = view === "item" ? idx : -1;
  for (let s = 1; s <= n; s++) { const i = (from + s + n) % n; if (needsMe(DOC.items[i])) { view = "item"; return go(i); } }
}
els("prev").onclick = () => go(idx - 1);
els("next").onclick = () => go(idx + 1);
async function recordAndNext() {
  if (!DOC || !started) return;
  const it = cur();
  if (view !== "item" || !recordable(it)) return nextOpen();
  const ok = role === "recorder" ? await saveSettlement() : await saveReview();
  if (!ok) return;
  const msg = els("status").textContent;
  if (DOC.items.some(x => needsMe(x))) { nextOpen(); setStatus(msg); }
  else setStatus(msg + (role === "recorder" ? " · All units are settled." : " · Every decision is reviewed."));
}
els("next-open").onclick = recordAndNext;
els("jump-go").onclick = () => {
  const v = parseInt(els("jump-to").value, 10);
  if (DOC && v >= 1 && v <= DOC.items.length) { els("jump-to").value = ""; els("jump-to").blur(); go(v - 1); }
  else setStatus(`Enter a unit number from 1 to ${DOC ? DOC.items.length : 64}.`, true);
};
els("jump-to").addEventListener("keydown", e => { if (e.key === "Enter") els("jump-go").click(); });
document.querySelectorAll(".tab").forEach(t => t.onclick = () => { view = t.dataset.view; render(); window.scrollTo({ top: 0 }); });
document.addEventListener("keydown", e => {
  if (["TEXTAREA", "INPUT", "SELECT"].includes(e.target.tagName) || view !== "item") return;
  if (e.key === "ArrowRight") go(idx + 1);
  else if (e.key === "ArrowLeft") go(idx - 1);
});

// ---------- start ----------
function maybeStart() {
  if (started || !DOC || !haveS || !haveR) return;
  started = true;
  restore();
  const first = DOC.items.findIndex(needsMe);
  idx = first >= 0 ? first : 0;
  buildHowto(); setStatus("");
}

async function start() {
  buildReference();
  render();
  const use = globalThis.claude && typeof globalThis.claude.use === "function" ? globalThis.claude.use.bind(globalThis.claude) : null;
  const capable = use ? await use("db") : null;
  if (!capable) { loadFinal = true; els("loading").textContent = "The units can't be loaded in this view. Open the link signed in to claude.ai, with the access rater A gave you."; return; }
  db = capable;
  const user = await use("user");
  if (user) {
    const [isOwner, canEdit, id] = await Promise.all([user.isOwner(), user.canEdit(), user.id()]);
    uid = id;
    role = isOwner ? "recorder" : canEdit ? "reviewer" : "read";
  }
  buildHowto(); render();
  setTimeout(() => {
    if (loadFinal || started) return;
    els("loading").textContent = "The units haven't loaded yet; the connection may be slow. Keep the page open.";
  }, 10000);
  db.doc(ITEMS_DOC).onSnapshot(snap => {
    if (!snap.exists) {
      if (!snap.metadata || !snap.metadata.fromCache) { loadFinal = true; els("loading").textContent = "The units aren't in the page yet. Tell rater A."; }
      return;
    }
    const d = snap.data();
    if (!d || d.kind !== "settlement" || !Array.isArray(d.items) || d.items.length !== d.n || !Array.isArray(d.rule_choices)) {
      loadFinal = true; els("loading").textContent = "The units stored in this page are not a settlement set. Tell rater A."; return;
    }
    DOC = d;
    RULES = Object.fromEntries(d.rule_choices.map(r => [r.id, r.label]));
    const sel = els("s-rule"); sel.textContent = "";
    const o = document.createElement("option"); o.value = ""; o.textContent = "Choose the rule"; sel.append(o);
    d.rule_choices.forEach(r => { const x = document.createElement("option"); x.value = r.id; x.textContent = r.label; sel.append(x); });
    if (idx >= d.items.length) idx = 0;
    quickFor = -1; moreFor = -1;
    if (!snap.metadata || !snap.metadata.fromCache) confirmedDoc = true;
    maybeStart(); render();
  }, () => { loadFinal = true; els("loading").textContent = "The units stopped loading. Reload the page."; });
  const listen = (coll, k) => db.collection(coll).onSnapshot(snap => {
    const next = {};
    snap.docs.forEach(d => { const v = d.data(); if (v) next[d.id] = v; });
    lastSnap[k] = next;
    Object.keys(store[k]).forEach(id => { if (!saving[k].has(id) && !(id in next)) delete store[k][id]; });
    Object.entries(next).forEach(([id, v]) => { if (!saving[k].has(id)) store[k][id] = v; });
    // A draft that now matches what is saved (saved on another device) is dropped.
    const m = mine();
    if (DOC && m) DOC.items.forEach(it => {
      const dd = drafts[m][it.item];
      if (dd && same(pick(dd, FIELDS[m]), base(m, it)) && dd.basis === basisNow(it)) delete drafts[m][it.item];
    });
    if (k === "s") { haveS = true; if (!snap.metadata || !snap.metadata.fromCache) confirmedS = true; }
    else { haveR = true; if (!snap.metadata || !snap.metadata.fromCache) confirmedR = true; }
    maybeStart(); render();
  }, () => {
    broken = true; loadFinal = true; fatalMsg = "Decisions stopped syncing. Reload the page to continue.";
    if (!started) els("loading").textContent = fatalMsg;
    setStatus(fatalMsg, true); render();
  });
  listen("settlement", "s");
  listen("review", "r");
}
start();
