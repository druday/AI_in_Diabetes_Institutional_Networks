#!/usr/bin/env node
// Headless check of manuscript_v11/network_explorer/network_explorer.html (any build of
// build_network_explorer.py since v11, whose unit views draw the standardized units).
//
// Runs the page's own data code (the script with id "explorer-core") in Node on the embedded
// data blobs and compares what it computes with check.json, written by build_network_explorer.py:
// - per institution view (network_v2_1 rebuild): institutions, ties, largest component, total tie
//   weight, the domain mix (code and group totals, the dominant group and dominant domain code of
//   every institution, five sampled institutions in full; from the cleaned units, as the
//   institution-level run counts them), the institutions' standardized units and their
//   publications, and the community legend;
// - every standardized unit: its institution, domain (never V23), member units, written forms
//   and pooled publications (one digest over all of them, recomputed here);
// - per unit view (standardized units as nodes, 1/(n - 1) per pair): the node count, ties,
//   publications, publications with two or more units, components, largest component, isolates
//   and total weight equal the standardized-unit network network_v2_1 builds (check.json's
//   "network"); every node's publications and partners (a digest), total strength, unit pairs
//   within and between institutions, the community legend and five sampled units;
// - every index in the blobs resolves, no unit text holds an e-mail address, deep links
//   round-trip, the ego arrangement around the largest institution covers exactly its units and
//   their direct partners (grouped: no two institution discs overlap; force layout: finite,
//   deterministic, no two units on top of each other, each publication's units gathered); no
//   unit text keeps a correspondence note, a named subject or an initials tag; no unit text or
//   written form shows a cohort author's full name (SHA-256 digests in check.json) other than
//   the spans check.json lists as kept with a reason; a unit that is the institution itself
//   shows the institution's name; no acronym keeps a language tag; and times the data load and
//   the per-view computations.
//
// Usage: node scripts/revision/check_network_explorer.mjs [page.html] [check.json]
// Prints a JSON report; exits 1 on any mismatch.

import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import vm from "node:vm";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "../..");
const pagePath = process.argv[2] || path.join(root, "manuscript_v11/network_explorer/network_explorer.html");
const checkPath = process.argv[3] || path.join(path.dirname(pagePath), "check.json");

const html = readFileSync(pagePath, "utf8");
const check = JSON.parse(readFileSync(checkPath, "utf8"));
const problems = [];
const fail = (msg) => problems.push(msg);

function scriptById(id) {
  const re = new RegExp(`<script id="${id}"[^>]*>([\\s\\S]*?)</script>`);
  const m = html.match(re);
  if (!m) throw new Error(`no <script id="${id}"> in the page`);
  return m[1];
}

const t0 = performance.now();
const coreSrc = scriptById("explorer-core");
const dataB64 = scriptById("explorer-data");
const ctx = vm.createContext({ atob, Blob, Response, DecompressionStream, performance, console, Uint8Array, Map, Set, globalThis: undefined });
ctx.globalThis = ctx;
vm.runInContext(coreSrc, ctx);
// the worker's source must at least parse
try { new vm.Script(scriptById("explorer-physics")); } catch (e) { fail(`physics worker does not parse: ${e.message}`); }
try { new vm.Script(scriptById("explorer-app").replace("__LIB_URLS__", "{}")); } catch (e) { fail(`app script does not parse: ${e.message}`); }
const core = ctx.ExplorerCore;
const tParse0 = performance.now();
const D = await core.decodeBlob(dataB64);
const tLoaded = performance.now();

const sha = (b64) => createHash("sha256").update(core.bytesFromB64(b64.replace(/\s+/g, ""))).digest("hex");
if (sha(dataB64) !== check.data_sha256) fail("data blob sha256 is not check.json's");

// every index resolves
if (D.nInst !== check.n_institutions) fail(`institutions ${D.nInst} vs ${check.n_institutions}`);
if (D.nUnits !== check.n_units) fail(`units ${D.nUnits} vs ${check.n_units}`);
if (D.nIdent !== check.n_units_identified) fail(`identified units ${D.nIdent} vs ${check.n_units_identified}`);
if (D.nPubs !== check.n_pubs) fail(`publications ${D.nPubs} vs ${check.n_pubs}`);
if (D.pubs.u.length !== check.n_unit_occurrences) fail(`unit occurrences ${D.pubs.u.length} vs ${check.n_unit_occurrences}`);
if (D.pubs.mu.length !== check.n_mix_occurrences) fail(`cleaned unit occurrences ${D.pubs.mu.length} vs ${check.n_mix_occurrences}`);
if (D.mix.inst.length !== check.n_mix_units || D.mix.code.length !== check.n_mix_units) fail(`cleaned units ${D.mix.inst.length} vs ${check.n_mix_units}`);
let withStd = 0;
for (let p = 0; p < D.nPubs; p++) if (D.pubs.up[p + 1] > D.pubs.up[p]) withStd++;
if (withStd !== check.n_pubs_with_std_unit) fail(`publications with a standardized unit ${withStd} vs ${check.n_pubs_with_std_unit}`);
let nf = 0;
for (let p = 0; p < D.nPubs; p++) nf += D.pubs.f[p];
if (nf !== check.n_pubs_institution_networks) fail(`institution-network publications ${nf} vs ${check.n_pubs_institution_networks}`);
let bad = 0;
for (const v of D.views) {
  for (let i = 0; i < v.n; i++) if (v.nd[i] >= D.nInst) bad++;
  for (let e = 0; e < v.ea.length; e++) if (v.ea[e] >= v.n || v.eb[e] >= v.n) bad++;
  for (const k of ["x", "y", "p", "st", "pt", "cp", "cm"]) if (v[k].length !== v.n) fail(`view ${v.vi}: ${k} has ${v[k].length} values, not ${v.n}`);
  for (const k of ["eb", "ew", "en"]) if (v[k].length !== v.ea.length) fail(`view ${v.vi}: ${k} length differs from the ties`);
  for (const c of v.cn) if (c[0] >= D.nInst) bad++;
}
for (let j = 0; j < D.pubs.u.length; j++) if (D.pubs.u[j] >= D.nUnits) bad++;
for (let j = 0; j < D.pubs.mu.length; j++) if (D.pubs.mu[j] >= D.mix.inst.length) bad++;
for (let p = 0; p < D.nPubs; p++) for (let j = D.pubs.up[p] + 1; j < D.pubs.up[p + 1]; j++) if (D.pubs.u[j] <= D.pubs.u[j - 1]) bad++;
for (let p = 0; p < D.nPubs; p++) for (let j = D.pubs.mp[p] + 1; j < D.pubs.mp[p + 1]; j++) if (D.pubs.mu[j] <= D.pubs.mu[j - 1]) bad++;
if (D.pubs.mp[D.nPubs] !== D.pubs.mu.length) bad++;
for (let u = 0; u < D.mix.inst.length; u++) if ((D.mix.inst[u] !== core.NONE && D.mix.inst[u] >= D.nInst) || D.mix.code[u] >= D.codes.length) bad++;
// a standardized unit always has an institution and a domain (V01-V22 or unresolved, never V23:
// rules S1 and S6), at least one member unit, and as many listed forms as written forms
const V23 = D.codes.findIndex((c) => c.k === "V23");
let badStd = 0, formsListed = 0;
for (let u = 0; u < D.nUnits; u++) {
  const g = D.units.inst[u];
  if (g === core.NONE || g >= D.nInst || D.units.code[u] >= D.codes.length || D.units.code[u] === V23 || D.units.nu[u] < 1) badStd++;
  if (D.units.self[u] && D.units.nn[u] !== 0) badStd++;
  const f = D.units.forms.get(u);
  if (f) { formsListed += f.length; if (D.units.nn[u] < 2 || f.length > D.units.nn[u]) badStd++; }
  else if (D.units.nn[u] >= 2) badStd++;
}
if (badStd) fail(`${badStd} standardized units lack an institution, a domain, a member or their forms`);
if (formsListed !== check.n_forms_listed) fail(`written forms listed ${formsListed} vs ${check.n_forms_listed}`);
{
  const pooledPubs = new Uint32Array(D.nUnits);
  for (let j = 0; j < D.pubs.u.length; j++) pooledPubs[D.pubs.u[j]]++;
  const rows = [];
  for (let u = 0; u < D.nUnits; u++) rows.push(["su" + D.units.id[u], D.inst.id[D.units.inst[u]], D.codes[D.units.code[u]].k, D.units.nu[u], D.units.nn[u], pooledPubs[u]].join("\t"));
  const got = createHash("sha256").update(rows.join("\n"), "utf8").digest("hex");
  if (got !== check.std_units_sha256) fail("the standardized units' institutions, domains, members, written forms or publications differ from the build's");
}
for (let g = 0; g < D.nInst; g++) if (D.inst.co[g] !== 65535 && D.inst.co[g] >= D.countries.length) bad++;
if (D.pubs.up[D.nPubs] !== D.pubs.u.length) bad++;
if (bad) fail(`${bad} indices do not resolve`);
const EMAIL = /[\w.+-]+@[\w-]+\.[\w.-]+/;
for (let u = 0; u < D.nUnits; u++) if (EMAIL.test(D.units.text[u])) { fail(`unit ${u} text holds an e-mail address`); break; }
for (const [u, f] of D.units.forms) if (f.some((x) => EMAIL.test(x))) { fail(`a written form of unit ${u} holds an e-mail address`); break; }
// texts that would still carry a name: a correspondence note, a sentence naming its subject
// ("<First> <Last> is ..."), a parenthetical author tag of initials
const NAMED = [
  /corresponding author|correspondence to|contributed equally/i,
  /(?:^|[.;]\s)(?:[A-Z][a-z]+\s){1,2}(?:[A-Z]\.\s)?[A-Z][a-z]+,?\s(?:is|are|was|has|practices|works)\b/,
  /\((?:[A-Z]\.-?){1,4}[A-Z]?\)/,
];
let named = 0;
for (let u = 0; u < D.nUnits; u++) if (NAMED.some((re) => re.test(D.units.text[u]))) named++;
for (const f of D.units.forms.values()) for (const x of f) if (NAMED.some((re) => re.test(x))) named++;
if (named) fail(`${named} unit texts still look like they carry a personal name`);
// a cohort author's full name in a shown unit text or written form (v11 review, 30 Nov 2026:
// rule S2 took an author's name as the unit name in 14 units): the spans
// network_explorer.name_spans takes, each folded (name_key) and compared with check.json's
// SHA-256 digests of the cohort's folded full names (never the names); a hit fails unless
// check.json lists that span as kept with its reason (an eponym, a place, the institution's own
// name).
const INITIAL = /^[A-Z]\.?(?:-?[A-Z]\.?)?$/;
const LEADING = /^\s*((?:[A-Z][\p{L}\p{N}_'’.-]*\s+){2,5}?)(?=(?:Department|Division|Center|Centre|Institute|Laboratory|School|Unit)\b)/u;
const QUOTED_END = /\s*["“„«‘]\s*([^"“”„«»‘’]+?)\s*["”»’]?\s*[.;,]?$/u;
const foldName = (s) => s.normalize("NFKD").replace(/[^\p{L}]/gu, "").toLowerCase();
function nameKey(span) {
  const words = span.trim().split(/\s+/).filter(Boolean);
  const coreW = words.filter((w) => !INITIAL.test(w));
  if (words.length < 2 || words.length > 6 || coreW.length < 2) return "";
  return foldName(coreW.join(""));
}
function nameSpans(text) {
  const t = String(text || "").trim();
  if (!t) return [];
  const out = [t];
  for (let seg of t.split(/[,;]/)) {
    seg = seg.trim();
    if (seg && seg !== t) out.push(seg);
    const m = seg.match(LEADING);
    if (m) out.push(m[1].trim());
  }
  const q = t.match(QUOTED_END);
  if (q) out.push(q[1].trim());
  return out;
}
const authorDigests = new Set(check.author_name_sha256 || []);
if (!authorDigests.size) fail("check.json carries no author name digests");
const keptNames = new Set((check.author_names_kept || []).map(([u, fi, d]) => `${u}\t${fi}\t${d}`));
let nameSpansChecked = 0, authorNameHits = 0, authorNamesKept = 0;
const nameLeaks = [];
function checkNames(u, fi, x) {
  for (const span of nameSpans(x)) {
    const k = nameKey(span);
    if (!k) continue;
    nameSpansChecked++;
    const d = createHash("sha256").update(k, "utf8").digest("hex");
    if (!authorDigests.has(d)) continue;
    authorNameHits++;
    if (keptNames.has(`${u}\t${fi}\t${d}`)) authorNamesKept++;
    else nameLeaks.push(`su${D.units.id[u]}${fi < 0 ? "" : ` form ${fi}`}`);
  }
}
for (let u = 0; u < D.nUnits; u++) {
  if (!D.units.held[u]) checkNames(u, -1, D.units.text[u]);
  const f = D.units.forms.get(u);
  if (f) f.forEach((x, fi) => checkNames(u, fi, x));
}
if (nameLeaks.length) fail(`${nameLeaks.length} unit texts or written forms show a cohort author's full name: ${nameLeaks.slice(0, 5).join(", ")}`);
// a unit that is the institution itself shows the institution's name (S7)
let selfName = 0;
for (let u = 0; u < D.nUnits; u++) if (D.units.self[u] && D.units.text[u] !== D.inst.nm[D.units.inst[u]]) selfName++;
if (selfName) fail(`${selfName} units that are the institution itself do not show the institution's name`);
let tagged = 0;
for (let g = 0; g < D.nInst; g++) if (/\b[a-z_]{2,}:\s/.test(D.inst.ac[g] || "")) tagged++;
if (tagged) fail(`${tagged} acronyms keep a language tag`);
let dropped = 0;
for (let u = 0; u < D.nUnits; u++) dropped += D.units.drop[u];
if (dropped !== check.n_units_dropped) fail(`dropped units ${dropped} vs ${check.n_units_dropped}`);

// per institution view
const report = [];
const report_dominance = [];
let mixMs = 0;
for (const exp of check.views) {
  const vi = core.viewIndex(D, exp.w, exp.s);
  const V = D.views[vi];
  const tag = `institutions ${D.windows[exp.w].l} / ${D.strata[exp.s].l}`;
  const c = core.components(V);
  const tm = performance.now();
  const M = core.computeMix(D, V);
  core.adjacency(V);
  mixMs = Math.max(mixMs, performance.now() - tm);
  const eq = (a, b, what) => { if (a !== b) fail(`${tag}: ${what} ${a} vs ${b}`); };
  eq(c.n_nodes, exp.n_nodes, "institutions");
  eq(c.n_edges, exp.n_edges, "ties");
  eq(c.lcc_size, exp.lcc_size, "largest component");
  eq(c.n_components, exp.n_components, "components");
  eq(V.m.n_institutions, exp.n_nodes, "run institutions");
  eq(V.m.n_edges, exp.n_edges, "run ties");
  eq(V.m.n_rows, exp.n_pubs, "run publications");
  eq(M.nPubs, exp.n_pubs, "publications selected");
  eq(M.missing, 0, "unit occurrences of institutions outside the view");
  eq(V.nc, exp.n_communities, "communities");
  if (Math.abs(c.lcc_share - exp.lcc_share) > 1e-12) fail(`${tag}: LCC share ${c.lcc_share} vs ${exp.lcc_share}`);
  if (Math.abs(c.total_weight - exp.total_weight) > 1e-5 * Math.max(1, exp.total_weight)) fail(`${tag}: total weight ${c.total_weight} vs ${exp.total_weight}`);
  const legend = new Array(exp.community_legend.length).fill(0);
  for (let i = 0; i < V.n; i++) if (V.cm[i] < legend.length) legend[V.cm[i]]++;
  if (legend.join() !== exp.community_legend.join()) fail(`${tag}: community legend ${legend} vs ${exp.community_legend}`);
  const NC = D.codes.length, NG = D.groups.length;
  D.codes.forEach((code, ci) => {
    let s = 0;
    for (let i = 0; i < V.n; i++) s += M.codeCnt[i * NC + ci];
    eq(s, exp.code_totals[code.k], `code ${code.k} total`);
  });
  D.groups.forEach((g, gi) => {
    let s = 0;
    for (let i = 0; i < V.n; i++) s += M.grpCnt[i * NG + gi];
    eq(s, exp.group_totals[g.k], `group ${g.k} total`);
  });
  const dom = new Array(NG + 1).fill(0);
  for (let i = 0; i < V.n; i++) dom[M.dom[i]]++;
  [...D.groups.map((g) => g.k), "none"].forEach((k, i) => eq(dom[i], exp.dominant[k], `dominant ${k}`));
  // dominant domain code (V01-V22; V23 and unresolved never dominate), totals and every node
  const ND = D.nDomainCodes;
  if (ND !== 22 || D.codes.slice(0, ND).some((x, ci) => x.g < 0) || D.codes.slice(ND).some((x) => x.g >= 0)) fail(`${tag}: the first ${ND} codes are not exactly the domain codes`);
  const domc = new Array(ND + 1).fill(0);
  for (let i = 0; i < V.n; i++) domc[M.domc[i]]++;
  [...D.codes.slice(0, ND).map((x) => x.k), "none"].forEach((k, i) => eq(domc[i], exp.dominant_code[k], `dominant code ${k}`));
  const GL = "ABCDEFGH", CL = "abcdefghijklmnopqrstuv";
  let gs = "", cs = "";
  for (let i = 0; i < V.n; i++) { gs += M.dom[i] < NG ? GL[M.dom[i]] : "-"; cs += M.domc[i] < ND ? CL[M.domc[i]] : "-"; }
  if (gs !== exp.dominant_group_by_node) { let k = 0; while (gs[k] === exp.dominant_group_by_node[k]) k++; fail(`${tag}: dominant group of node ${k} (${D.inst.id[V.nd[k]]}) ${gs[k]} vs ${exp.dominant_group_by_node[k]}`); }
  if (cs !== exp.dominant_code_by_node) { let k = 0; while (cs[k] === exp.dominant_code_by_node[k]) k++; fail(`${tag}: dominant code of node ${k} (${D.inst.id[V.nd[k]]}) ${cs[k]} vs ${exp.dominant_code_by_node[k]}`); }
  report_dominance.push({ view: tag, institutions: V.n, dominant_groups_checked: gs.length, dominant_codes_checked: cs.length });
  let ut = 0, un = 0;
  for (let u = 0; u < D.nUnits; u++) if (M.unitCnt[u]) { ut += M.unitCnt[u]; un++; }
  eq(ut, exp.unit_total, "unit occurrences");
  eq(un, exp.n_units, "units");
  for (const smp of exp.sample) {
    const li = V.local[smp.inst];
    if (li < 0 || D.inst.id[smp.inst] !== smp.id) { fail(`${tag}: sampled ${smp.id} not found`); continue; }
    D.codes.forEach((code, ci) => eq(M.codeCnt[li * NC + ci], smp.codes[code.k] || 0, `${smp.id} ${code.k}`));
    D.groups.forEach((g, gi) => eq(M.grpCnt[li * NG + gi], smp.groups[g.k] || 0, `${smp.id} group ${g.k}`));
    let k = 0;
    for (let u = D.unitStart[smp.inst]; u < D.unitStart[smp.inst + 1]; u++) {
      if (M.unitCnt[u]) { k++; eq(M.unitCnt[u], smp.units[String(u)] || 0, `${smp.id} unit ${u}`); }
    }
    eq(k, Object.keys(smp.units).length, `${smp.id} units in view`);
  }
  report.push({ view: tag, nodes: c.n_nodes, ties: c.n_edges, lcc_share: +c.lcc_share.toFixed(4), publications: M.nPubs, communities: V.nc });
}

// per unit view
const unitTimes = {};
let slowestUnit = { ms: 0 };
for (const exp of check.unit_views) {
  const tag = `units ${D.windows[exp.w].l} / ${D.strata[exp.s].l}`;
  const b64 = scriptById(`unit-data-${exp.w}`);
  if (exp.s === 0 && sha(b64) !== check.unit_data_sha256[exp.w]) fail(`${tag}: unit blob sha256 is not check.json's`);
  const td = performance.now();
  const fresh = !D.unitWin[exp.w];
  const UW = await core.decodeUnitWindow(D, exp.w, b64);
  const decodeMs = performance.now() - td;
  if (fresh) {
    for (const k of ["x", "y", "x2", "y2", "cm"]) if (UW[k].length !== UW.nd.length) fail(`${tag}: ${k} length differs from the units`);
    for (let i = 0; i < UW.nd.length; i++) if (UW.nd[i] >= D.nUnits || (i && UW.nd[i] <= UW.nd[i - 1])) { fail(`${tag}: unit indices not ascending`); break; }
    unitTimes[D.windows[exp.w].l] = { decode_ms: +decodeMs.toFixed(1), gzip_bytes: UW.timings.gzip_bytes };
  }
  const tn = performance.now();
  const V = core.unitNetwork(D, UW, exp.s);
  const netMs = performance.now() - tn;
  if (netMs > slowestUnit.ms) slowestUnit = { ms: netMs, view: tag, decode_ms: fresh ? decodeMs : 0 };
  const m = V.m;
  const eq = (a, b, what) => { if (a !== b) fail(`${tag}: ${what} ${a} vs ${b}`); };
  eq(m.n_units, exp.n_units, "units");
  eq(m.n_ties, exp.n_ties, "ties");
  eq(m.n_components, exp.n_components, "components");
  eq(m.lcc_size, exp.lcc_size, "largest component");
  eq(m.n_isolates, exp.n_isolates, "isolates");
  eq(m.n_pubs, exp.n_pubs, "publications");
  eq(m.n_eligible, exp.n_eligible, "eligible publications");
  eq(m.missing, 0, "units on the publications but not in the window");
  eq(m.n_units_unidentified, 0, "units without an institution");
  eq(m.pairs.unknown, 0, "unit pairs with a unit without an institution");
  // the standardized-unit network as network_v2_1 builds it
  const N = exp.network;
  eq(m.n_units, N.n_nodes, "nodes of the standardized-unit network");
  eq(m.n_ties, N.n_edges, "ties of the standardized-unit network");
  eq(m.n_pubs, N.n_rows, "publications of the standardized-unit network");
  eq(m.n_eligible, N.n_rows_k2plus, "publications with two or more units");
  eq(m.n_components, N.n_components, "components of the standardized-unit network");
  eq(m.lcc_size, N.lcc_size, "largest component of the standardized-unit network");
  eq(m.n_isolates, N.n_isolates, "isolates of the standardized-unit network");
  if (Math.abs(m.total_weight - N.total_weight) > 1e-6 * Math.max(1, N.total_weight)) fail(`${tag}: total weight ${m.total_weight} vs the network's ${N.total_weight}`);
  // every node: its publications and partners
  const rows = [];
  let stTot = 0;
  for (let i = 0; i < V.n; i++) { rows.push(["su" + D.units.id[V.nd[i]], V.p[i], V.pt[i]].join("\t")); stTot += V.st[i]; }
  if (createHash("sha256").update(rows.join("\n"), "utf8").digest("hex") !== exp.nodes_sha256) fail(`${tag}: a node's publications or partners differ from the build's`);
  if (Math.abs(stTot - exp.strength_total) > 1e-4 * Math.max(1, exp.strength_total)) fail(`${tag}: total strength ${stTot} vs ${exp.strength_total}`);
  for (const k of ["within", "between", "unknown"]) eq(m.pairs[k], exp.pairs[k], `unit pairs ${k}`);
  if (Math.abs(m.total_weight - exp.total_weight) > 1e-6 * Math.max(1, exp.total_weight)) fail(`${tag}: total weight ${m.total_weight} vs ${exp.total_weight}`);
  // the stored metrics the summary shows are the computed ones
  const stored = UW.m[exp.s];
  eq(stored.n_units, m.n_units, "stored units");
  eq(stored.n_ties, m.n_ties, "stored ties");
  const legend = new Array(exp.community_legend.length).fill(0);
  for (let i = 0; i < V.n; i++) if (V.cm[i] < legend.length) legend[V.cm[i]]++;
  if (legend.join() !== exp.community_legend.join()) fail(`${tag}: community legend ${legend} vs ${exp.community_legend}`);
  for (const smp of exp.sample) {
    const li = V.local[smp.u];
    if (li < 0 || D.units.id[smp.u] !== smp.id.slice(2)) { fail(`${tag}: sampled unit ${smp.id} not found`); continue; }
    eq(V.p[li], smp.pubs, `${smp.id} publications`);
    eq(V.pt[li], smp.partners, `${smp.id} partners`);
    if (Math.abs(V.st[li] - smp.strength) > 1e-4 * Math.max(1, smp.strength)) fail(`${tag}: ${smp.id} strength ${V.st[li]} vs ${smp.strength}`);
  }
  report.push({ view: tag, nodes: m.n_units, network_nodes: N.n_nodes, ties: m.n_ties, lcc_share: +m.lcc_share.toFixed(4), publications: m.n_pubs, pairs: { within: m.pairs.within, between: m.pairs.between }, compute_ms: +netMs.toFixed(1) });
}

// the ego arrangement: the institution with most units in the pooled window
{
  const UW = D.unitWin[D.pooledWindow];
  const V = core.unitNetwork(D, UW, 0);
  const A = core.adjacency(V);
  let best = 0, bestN = -1;
  for (let g = 0; g < D.nInst; g++) { const n = D.unitStart[g + 1] - D.unitStart[g]; if (n > bestN) { bestN = n; best = g; } }
  const minw = D.meta.minw[D.meta.minw_default];
  const E = core.egoLayout(D, V, A, best, minw, "groups");
  let nC = 0, nP = 0, badPos = 0;
  const partner = new Uint8Array(V.n);
  for (let i = 0; i < V.n; i++) {
    if (D.units.inst[V.nd[i]] !== best) continue;
    nC++;
    for (let j = A.ptr[i]; j < A.ptr[i + 1]; j++) { const o = A.nb[j]; if (V.ew[A.ed[j]] >= minw && D.units.inst[V.nd[o]] !== best) partner[o] = 1; }
  }
  for (let i = 0; i < V.n; i++) {
    nP += partner[i];
    const want = D.units.inst[V.nd[i]] === best ? 1 : partner[i] ? 2 : 0;
    if (E.role[i] !== want) badPos++;
    if (E.role[i] && !(Number.isFinite(E.x[i]) && Number.isFinite(E.y[i]))) badPos++;
  }
  if (E.nCenter !== nC || E.nPartners !== nP || badPos) fail(`ego arrangement of ${D.inst.id[best]}: ${E.nCenter}/${E.nPartners} vs ${nC}/${nP}, ${badPos} misplaced`);
  // the partner groups' discs overlap neither each other nor the middle disc
  const disc = new Map();
  for (let i = 0; i < V.n; i++) {
    if (!E.role[i]) continue;
    const key = E.role[i] === 1 ? "center" : String(D.units.inst[V.nd[i]]);
    if (!disc.has(key)) disc.set(key, []);
    disc.get(key).push(i);
  }
  const discs = [...disc.values()].map((m) => {
    let cx = 0, cy = 0;
    for (const i of m) { cx += E.x[i]; cy += E.y[i]; }
    cx /= m.length; cy /= m.length;
    let r = 0;
    for (const i of m) r = Math.max(r, Math.hypot(E.x[i] - cx, E.y[i] - cy));
    return { cx, cy, r: r + 0.5 };
  });
  let overlaps = 0;
  for (let a = 0; a < discs.length; a++) for (let b = a + 1; b < discs.length; b++) {
    if (Math.hypot(discs[a].cx - discs[b].cx, discs[a].cy - discs[b].cy) < discs[a].r + discs[b].r - 1e-6) overlaps++;
  }
  if (overlaps) fail(`ego arrangement: ${overlaps} pairs of institution discs overlap`);
  // the default arrangement: ForceAtlas2 on the same units; finite, no two nodes on top of each
  // other, deterministic, and each publication's units closer together than units in general
  const tf = performance.now();
  const F = core.egoLayout(D, V, A, best, minw, "force");
  const forceMs = performance.now() - tf;
  const F2 = core.egoLayout(D, V, A, best, minw, "force");
  const pts = [];
  let same = true;
  for (let i = 0; i < V.n; i++) {
    if (F.role[i] !== E.role[i]) badPos++;
    if (!F.role[i]) continue;
    if (!(Number.isFinite(F.x[i]) && Number.isFinite(F.y[i]))) badPos++;
    if (F.x[i] !== F2.x[i] || F.y[i] !== F2.y[i]) same = false;
    pts.push(i);
  }
  let close = 0;
  for (let a = 0; a < pts.length; a++) for (let b = a + 1; b < pts.length; b++) {
    if (Math.hypot(F.x[pts[a]] - F.x[pts[b]], F.y[pts[a]] - F.y[pts[b]]) < 1.0) close++;
  }
  // mean distance between two units of one publication vs between any two units shown
  let dPub = 0, nPub = 0, dAll = 0, nAll = 0;
  for (let p = 0; p < D.nPubs; p++) {
    const loc = [];
    for (let j = D.pubs.up[p]; j < D.pubs.up[p + 1]; j++) { const li = V.local[D.pubs.u[j]]; if (li >= 0 && F.role[li]) loc.push(li); }
    for (let a = 0; a < loc.length; a++) for (let b = a + 1; b < loc.length; b++) { dPub += Math.hypot(F.x[loc[a]] - F.x[loc[b]], F.y[loc[a]] - F.y[loc[b]]); nPub++; }
  }
  for (let a = 0; a < pts.length; a += 3) for (let b = a + 1; b < pts.length; b += 3) { dAll += Math.hypot(F.x[pts[a]] - F.x[pts[b]], F.y[pts[a]] - F.y[pts[b]]); nAll++; }
  const pubRatio = (dPub / Math.max(nPub, 1)) / (dAll / Math.max(nAll, 1));
  if (!same) fail("ego force layout is not deterministic");
  if (close) fail(`ego force layout: ${close} pairs of units closer than 1`);
  if (!(pubRatio < 0.5)) fail(`ego force layout: units of one publication are not gathered (ratio ${pubRatio.toFixed(2)})`);
  report.push({ view: `ego ${D.inst.nm[best]} (pooled)`, center_units: E.nCenter, partner_units: E.nPartners, partner_institutions: E.nGroups, force_layout_ms: +forceMs.toFixed(1), same_publication_distance_ratio: +pubRatio.toFixed(3) });
}

// deep links round-trip
const S = {
  net: "unit", w: 2, s: 3, sel: null, usel: 17, focus: D.idIndex.get(D.inst.id[5]), arrange: "inst", color: "code", size: "strength",
  groups: new Set(["A", "N"]), codes: new Set(["V04", "V23", "UNRESOLVED"]), regions: new Set(["EURO", ""]),
  kinds: new Set(["local"]), routes: new Set([0, 4]), comms: new Set([0, 3, 10]), country: "US", minPubs: 3, minW: 4, hideDim: true,
};
const h = core.encodeHash(S, D, D.meta.minw_default);
if (!/^[A-Za-z0-9-]+$/.test(h)) fail(`deep link ${h} has characters other than letters, digits and hyphens`);
const back = core.parseHash("#" + h, D);
for (const k of ["net", "w", "s", "usel", "focus", "arrange", "color", "size", "country", "minPubs", "minW", "hideDim"]) {
  if (back[k] !== S[k]) fail(`deep link ${k}: ${back[k]} vs ${S[k]}`);
}
for (const k of ["groups", "codes", "regions", "kinds", "routes", "comms"]) {
  if ([...back[k]].sort().join() !== [...S[k]].sort().join()) fail(`deep link ${k} does not round-trip`);
}
const S2 = { ...S, net: "inst", sel: D.idIndex.get(D.inst.id.find((x) => x.startsWith("LOC-"))), usel: null, focus: null, color: "comm", minW: D.meta.minw_default };
const h2 = core.encodeHash(S2, D, D.meta.minw_default);
const b2 = core.parseHash("#" + h2, D);
if (b2.sel !== S2.sel || (b2.net || "inst") !== "inst" || b2.color !== "comm" || b2.minW !== undefined) fail(`deep link to a local institution does not round-trip (${h2})`);
const old = core.parseHash("#w2-s0-i" + D.inst.id[0] + "-u1", D);
if (old.net !== "unit" || old.focus !== 0) fail("an old units link does not open the unit view");

const out = {
  page: path.relative(root, pagePath),
  page_bytes: Buffer.byteLength(html),
  ok: problems.length === 0,
  problems: problems.slice(0, 40),
  n_problems: problems.length,
  timings_ms: {
    read_and_extract: +(tParse0 - t0).toFixed(1),
    decode_total: +(tLoaded - tParse0).toFixed(1),
    ...Object.fromEntries(Object.entries(D.timings).map(([k, v]) => [k, typeof v === "number" ? +v.toFixed(1) : v])),
    slowest_institution_view_mix_and_adjacency: +mixMs.toFixed(1),
    unit_windows: unitTimes,
    slowest_unit_view: { view: slowestUnit.view, network_ms: +slowestUnit.ms.toFixed(1) },
  },
  institutions: D.nInst,
  units: D.nUnits,
  units_merged: Array.from(D.units.nu).filter((x) => x >= 2).length,
  units_with_two_or_more_written_forms: Array.from(D.units.nn).filter((x) => x >= 2).length,
  written_forms_listed: formsListed,
  author_names: {
    digests: authorDigests.size,
    spans_checked: nameSpansChecked,
    hits: authorNameHits,
    kept_as_listed: authorNamesKept,
    shown: nameLeaks.length,
  },
  cleaned_units_for_the_domain_mix: D.mix.inst.length,
  publications: D.nPubs,
  views: report,
  dominance_checked: {
    views: report_dominance.length,
    institution_nodes: report_dominance.reduce((a, r) => a + r.institutions, 0),
    rule: "most publications with a unit of the group or domain code, ties to the first, none without any; V23 and unresolved never dominate",
  },
  deep_link_example: h,
};
console.log(JSON.stringify(out, null, 1));
process.exit(problems.length ? 1 : 0);
