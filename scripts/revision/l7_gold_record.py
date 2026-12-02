"""Plan step L7: the gold-standard record, for co-authors and the manuscript supplement.

One self-contained HTML file with a front page (agreement, timeline, deviations) and sections
for string cleaning (L2), rater A, rater B, and the settlement with the gold set as settled; the
same sections as separate HTML files; the tables as CSV files; and a manifest of SHA-256 hashes.
No model label is used or shown. E-mail addresses in raw affiliation strings are masked, and
the raters appear by role only (rater A, the first author; rater B, a trained student rater).

The rater imports, the settlement import and the unit set are checked against the hashes
recorded when they were made; the SHA-256 of every input, of this script and the repository
commit are listed in the record. Displayed figures are formatted once, from counts or from
unrounded values; kappa is shown to two decimals.

Version 2 (27 Nov 2026) adds the validation of the domain labels, from saved outputs only: the first
test of protocol v2.0, its disagreement patterns and the codebook changes to version 2.1, rater A's
practice rounds, the final validation and the AI labeling (scripts/revision/l7_record_v2.py). It
needs the whole-frame run's report unless --preview (a draft into --out).

Version 3 (28 Nov 2026) adds a summary of the whole revision and the cohort, units, whole-frame
labels, institutions, countries, funders, checks and analysis protocol (scripts/revision/
l7_record_v3.py); the combined page is the supplement's single file.

Version 5 (30 Nov 2026) adds the standardized units: the rules S1-S7, the hand check of the
standardization with every pair, the close-pairs-merged sensitivity, the four-level table and the
timeline of the unit standardization (scripts/revision/l7_record_v5.py).

Usage:
    python scripts/revision/l7_gold_record.py --version 1 [--out DIR]
    python scripts/revision/l7_gold_record.py --version 2 [--preview --out DIR]
    python scripts/revision/l7_gold_record.py --version 3 [--preview --out DIR]
    python scripts/revision/l7_gold_record.py --version 5 [--preview --out DIR]
Output (written once; the script stops if the folder exists):
    outputs_v2/l7_gold/record_v<version>/   gold_standard_record.html (all sections), cleaning.html,
        rater_A.html, rater_B.html, settlement.html, data/*.csv, record.json, MANIFEST.txt
    outputs_v2/l7_gold/record_v<version>.zip, and record_v<version>_artifact.html (the combined
        page without the document skeleton, for publishing as a claude.ai artifact)
"""

# ruff: noqa: E501  (the HTML and CSS templates hold long lines)
from __future__ import annotations

import argparse
import hashlib
import html
import importlib.util
import json
import re
import subprocess
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "data/labels_v2/gold"
OUT = ROOT / "outputs_v2/l7_gold"
L2 = ROOT / "outputs_v2/l2_units"
SETTLE_DOCS = GOLD / "page_export/settlement/settlement"
CENTRAL = ZoneInfo("America/Chicago")
sys.path.insert(0, str(ROOT / "src"))
from ai_diabetology import deidentify as de  # noqa: E402

# E-mail addresses: the one union regex of every public copy (src/ai_diabetology/deidentify.py).
EMAIL = de.EMAIL
# The raters' names, from the git-ignored scrub file (config/local/scrub_names.txt), so the
# code names nobody. A name inside an identifier counts too (only_<name>_no): underscores do not
# end a word here.
# Read silently at import (the public repository has no scrub list, and its tests import this
# module); write() stops without them (de.require_scrub_names), so no record is written
# unscrubbed.
SCRUB_NAMES = de.load_scrub_names(warn=False)
NAMES = de.names_regex(SCRUB_NAMES, de.RATER_ROLES)
# The full run's start is in the project log (TASKS.md, 25 Nov 2026); its end is the report's
# own 'Generated' line. Only that line of the report is read: it holds model output.
FULL_RUN_START = "2026-11-25T22:53:00+00:00"
GROUP_TEXT = {
    "disagree": "Raters disagreed",
    "flagged": "Agreed, flagged unresolved",
    "resaved": "Agreed, re-saved after the talk",
}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/revision/{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def folder_sha(path: Path) -> str:
    """One hash for a folder: SHA-256 of its files' names and hashes, in name order."""
    lines = [f"{p.relative_to(path)} {sha(p)}" for p in sorted(path.rglob("*")) if p.is_file()]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()


def central(ts: str) -> str:
    """An ISO time as Central time, e.g. '26 Nov 2026, 10:09 CST'."""
    if not ts:
        return ""
    t = datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(CENTRAL)
    return t.strftime("%-d %b %Y, %H:%M ") + t.tzname()


def mask(s) -> str:
    """Text for the record: e-mail addresses masked (they are personal data)."""
    return de.mask(s)


# ---------------------------------------------------------------- computation


def gold_table(
    pairs: pd.DataFrame,
    settled: pd.DataFrame,
    draw: pd.DataFrame,
    text: dict,
    resaved_units: set,
    history: dict | None = None,
) -> pd.DataFrame:
    """One row per gold unit: both raters' labels, its sample, and the gold label as settled
    (the settled code for a settled unit, else the code both raters gave)."""
    history = history or {}
    s = settled.set_index("unit_id")
    d = draw.set_index("unit_id")
    rows = []
    for p in pairs.sort_values("unit_id").itertuples(index=False):
        if p.unit_id in s.index:
            r = s.loc[p.unit_id]
            gold, unres, decided = r["settled_code"], r["settled_unresolved"] == "yes", "settled"
            group, s_item = r["section"], int(r["item"])
            rule, reason, revisions = r["rule"], r["reason"], int(r["revisions"])
        else:
            if p.code_a != p.code_b or "yes" in (p.unresolved_a, p.unresolved_b):
                sys.exit(f"{p.unit_id}: disagreement or flag with no settled decision. Stopping.")
            if p.unit_id in resaved_units:
                sys.exit(f"{p.unit_id}: re-saved after the talk but not settled. Stopping.")
            gold, unres, decided, group, s_item, rule, reason, revisions = (
                p.code_a,
                False,
                "agreed",
                "",
                None,
                "",
                "",
                0,
            )
        rows.append(
            {
                "unit_id": p.unit_id,
                "affiliation": mask(text[p.unit_id]),
                "sample": d.loc[p.unit_id, "draw"],
                "pi_total": float(d.loc[p.unit_id, "pi_total"]),
                "item_a": int(p.item_a),
                "code_a": p.code_a,
                "unresolved_a": p.unresolved_a == "yes",
                "note_a": mask(p.note_a),
                "item_b": int(p.item_b),
                "code_b": p.code_b,
                "unresolved_b": p.unresolved_b == "yes",
                "note_b": mask(p.note_b),
                "b_resaved_after_talk": p.unit_id in resaved_units,
                "gold_code": gold,
                "gold_unresolved": bool(unres),
                "decided": decided,
                "settlement_group": group,
                "settlement_item": s_item,
                "settlement_rule": rule,
                "settlement_reason": mask(reason),
                "settlement_revisions": revisions,
                "settlement_earlier": history.get(s_item, ""),
            }
        )
    g = pd.DataFrame(rows)
    g["settlement_item"] = g["settlement_item"].astype("Int64")
    return g


def settlement_outcomes(g: pd.DataFrame) -> dict:
    s = g.loc[g["decided"] == "settled"]
    dis = s.loc[s["settlement_group"] == "disagree"]
    conf = s.loc[s["settlement_group"] != "disagree"]
    flagged_any = s["unresolved_a"] | s["unresolved_b"]
    return {
        "settled": len(s),
        "disagreements": len(dis),
        "to_rater_a_code": int((dis["gold_code"] == dis["code_a"]).sum()),
        "to_rater_b_code": int((dis["gold_code"] == dis["code_b"]).sum()),
        "to_another_code": int(
            ((dis["gold_code"] != dis["code_a"]) & (dis["gold_code"] != dis["code_b"])).sum()
        ),
        "confirmations": len(conf),
        "confirmations_flagged": int((conf["settlement_group"] == "flagged").sum()),
        "confirmations_resaved": int((conf["settlement_group"] == "resaved").sum()),
        "confirmed_as_agreed": int((conf["gold_code"] == conf["code_a"]).sum()),
        "changed_from_agreed": int((conf["gold_code"] != conf["code_a"]).sum()),
        "flagged_by_a_rater": int(flagged_any.sum()),
        "flagged_also_resaved": int(
            (conf["settlement_group"].eq("flagged") & conf["b_resaved_after_talk"]).sum()
        ),
        "unresolved_after_settlement": int(s["gold_unresolved"].sum()),
        "decisions_changed_after_first_record": int((s["settlement_revisions"] > 0).sum()),
        "with_rule": int(s["settlement_rule"].ne("").sum()),
        "with_reason": int(s["settlement_reason"].ne("").sum()),
    }


def compare(ag, g: pd.DataFrame, left: str, right: str) -> dict:
    """Agreement between two label columns ('a', 'b' or 'gold'), unrounded. Units are taken in
    rater A's item order, the order of the logged rater-versus-rater figures, because the bootstrap
    interval depends on row order."""

    def col(x):
        return "gold_code" if x == "gold" else f"code_{x}"

    h = g.sort_values("item_a")
    a, b = h[col(left)].tolist(), h[col(right)].tolist()
    agree = int(sum(x == y for x, y in zip(a, b, strict=True)))
    out = {"n": len(a), "agree": agree, "kappa": ag.cohen_kappa(a, b)}
    out["kappa_bootstrap_ci95"] = list(ag.bootstrap_kappa_ci(a, b, n_boot=2000, seed=ag.BOOT_SEED))
    return out


def one_vs_rest(n: int, n_a: int, n_b: int, both: int) -> float | None:
    """Kappa for one code against all others, from counts."""
    if not n:
        return None
    agree = both + (n - n_a - n_b + both)
    po, pe = agree / n, (n_a / n) * (n_b / n) + (1 - n_a / n) * (1 - n_b / n)
    return None if pe >= 1 else (po - pe) / (1 - pe)


def by_code(g: pd.DataFrame, codes: list) -> list:
    rows = []
    for c in codes:
        ia, ib = g["code_a"].eq(c), g["code_b"].eq(c)
        n_a, n_b, both = int(ia.sum()), int(ib.sum()), int((ia & ib).sum())
        rows.append(
            {
                "code": c,
                "n_a": n_a,
                "n_b": n_b,
                "both": both,
                "specific_agreement": (2 * both / (n_a + n_b)) if n_a + n_b else None,
                "kappa_one_vs_rest": one_vs_rest(len(g), n_a, n_b, both),
            }
        )
    return rows


# ---------------------------------------------------------------- formatting


def pct(k: int, n: int) -> str:
    return f"{100 * k / n:.1f}%"


def wilson_ci(ag, k: int, n: int) -> str:
    lo, hi = ag.wilson(k, n)
    return f"{100 * lo:.1f}–{100 * hi:.1f}"


def k2(v, logged: bool = False) -> str:
    """Kappa to two decimals. A logged value is already rounded to four; stop if its rounding to
    two would depend on digits that were not kept."""
    if v is None:
        return ""
    if logged and round(v * 10000) % 100 == 50:
        sys.exit(f"The logged value {v} cannot be rounded to two decimals safely. Stopping.")
    return f"{v:.2f}"


def kci(v, logged: bool = False) -> str:
    return f"{k2(v[0], logged)}–{k2(v[1], logged)}" if v else ""


# ---------------------------------------------------------------- HTML

E = html.escape
CSS = """
:root {
  --bg: #f6f7f9; --panel: #ffffff; --ink: #1a1e27; --muted: #5a6172; --line: #dcdfe6;
  --accent: #2f4a8a; --accent-soft: #e4e9f5; --flag: #8a5a00; --flag-soft: #fbf0d6;
  --good: #1c7a3e; --good-soft: #e3f3e8;
  --sans: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #121419; --panel: #1b1e25; --ink: #e6e8ee; --muted: #9aa0b0; --line: #2e323c;
    --accent: #93abe6; --accent-soft: #232b41; --flag: #ffd27a; --flag-soft: #3b2f15;
    --good: #6fd08f; --good-soft: #1c3324; color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #121419; --panel: #1b1e25; --ink: #e6e8ee; --muted: #9aa0b0; --line: #2e323c;
  --accent: #93abe6; --accent-soft: #232b41; --flag: #ffd27a; --flag-soft: #3b2f15;
  --good: #6fd08f; --good-soft: #1c3324; color-scheme: dark;
}
[hidden] { display: none !important; }
* { box-sizing: border-box; }
html { scroll-padding-top: 64px; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.55 var(--sans); }
.wrap { max-width: 1100px; margin: 0 auto; padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
header.top { background: var(--panel); border-bottom: 1px solid var(--line); }
header.top .wrap { padding-block: 22px 16px; display: grid; gap: 6px; }
h1 { font-size: 26px; line-height: 1.2; margin: 0; letter-spacing: .005em; text-wrap: balance; }
.sub { color: var(--muted); font-size: 14px; }
nav.sections { position: sticky; top: 0; z-index: 3; background: var(--panel); border-bottom: 1px solid var(--line); }
nav.sections .wrap { padding-block: 8px; display: flex; gap: 6px; flex-wrap: wrap; }
nav.sections a { font: 500 13px var(--sans); color: var(--ink); text-decoration: none; border: 1px solid var(--line); border-radius: 999px; padding: 5px 12px; background: var(--bg); }
nav.sections a:hover, nav.sections a:focus-visible { border-color: var(--accent); color: var(--accent); }
main .wrap { padding-block: 20px 60px; display: grid; gap: 28px; }
section.part { display: grid; gap: 14px; min-width: 0; }
section.part + section.part { border-top: 2px solid var(--line); padding-top: 24px; }
h2 { font-size: 21px; margin: 0; text-wrap: balance; }
h3 { font-size: 16px; margin: 6px 0 0; }
p, li { max-width: 80ch; margin: 0; }
ul.plain { margin: 0; padding-left: 20px; display: grid; gap: 6px; }
.rules { display: grid; gap: 8px; }
.rules ul { margin: 0; padding-left: 22px; display: grid; gap: 4px; }
.kicker { font: 600 11px var(--sans); text-transform: uppercase; letter-spacing: .09em; color: var(--muted); }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 10px; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; display: grid; gap: 2px; align-content: start; min-width: 0; }
.card .big { font-size: 24px; font-weight: 650; font-variant-numeric: tabular-nums; }
.card .small { font-size: 13px; color: var(--muted); }
.note { background: var(--flag-soft); border-left: 3px solid var(--flag); border-radius: 6px; padding: 10px 12px; max-width: 90ch; }
.tablewrap { overflow-x: auto; background: var(--panel); border: 1px solid var(--line); border-radius: 10px; }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
th, td { text-align: left; vertical-align: top; padding: 7px 10px; border-bottom: 1px solid var(--line); }
th { font: 600 11px var(--sans); text-transform: uppercase; letter-spacing: .06em; color: var(--muted); white-space: nowrap; background: var(--panel); }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
td.txt { min-width: 22ch; max-width: 60ch; overflow-wrap: anywhere; }
.code { font: 600 12.5px var(--mono); color: var(--accent); white-space: nowrap; }
.dom { display: block; font-size: 12px; color: var(--muted); }
.tag { display: inline-block; font: 600 11px var(--sans); padding: 1px 6px; border-radius: 4px; background: var(--flag-soft); color: var(--flag); white-space: nowrap; }
tr.diff td { background: var(--flag-soft); }
.filter { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; font-size: 13px; color: var(--muted); }
.filter input { font: 15px var(--sans); padding: 6px 10px; border: 1px solid var(--line); border-radius: 8px; background: var(--panel); color: var(--ink); width: min(360px, 100%); }
a { color: var(--accent); }
a:focus-visible, input:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
footer { color: var(--muted); font-size: 13px; }
code { font: 12.5px var(--mono); overflow-wrap: anywhere; }
@media print { nav.sections, .filter { display: none; } }
"""

FILTER_JS = """
document.querySelectorAll("input[data-filter]").forEach(function (inp) {
  var t = document.getElementById(inp.getAttribute("data-filter"));
  var out = inp.parentNode.querySelector(".count");
  var rows = Array.prototype.slice.call(t.tBodies[0].rows);
  inp.addEventListener("input", function () {
    var q = inp.value.trim().toLowerCase(), shown = 0;
    rows.forEach(function (tr) { var ok = !q || tr.textContent.toLowerCase().indexOf(q) >= 0; tr.hidden = !ok; if (ok) shown++; });
    out.textContent = shown + " of " + rows.length + " rows shown";
  });
});
"""


def code_html(code: str, domains: dict) -> str:
    if not code:
        return ""
    return f'<span class="code">{E(code)}</span><span class="dom">{E(domains.get(code, ""))}</span>'


def txt(s) -> str:
    """A text cell: wraps."""
    return "<!--t-->" + E(mask(s))


def yes(flag: bool, label: str = "yes") -> str:
    return f'<span class="tag">{E(label)}</span>' if flag else ""


def table(
    tid: str, head: list, rows: list, filt: bool = False, num: set | None = None, row_class=None
) -> str:
    """rows hold ready HTML cells; head holds plain text; num marks numeric columns."""
    num = num or set()
    th = "".join(
        f'<th scope="col"{" class=num" if i in num else ""}>{E(h)}</th>' for i, h in enumerate(head)
    )
    body = []
    for k, r in enumerate(rows):
        cls = row_class(k) if row_class else ""
        tds = "".join(
            f"<td{' class=num' if i in num else (' class=txt' if c.startswith('<!--t-->') else '')}>"
            f"{c.replace('<!--t-->', '')}</td>"
            for i, c in enumerate(r)
        )
        body.append(f"<tr{f' class={cls}' if cls else ''}>{tds}</tr>")
    f = ""
    if filt:
        f = (
            f'<label class="filter" for="f-{tid}">Filter <input id="f-{tid}" type="search" '
            f'data-filter="{tid}" placeholder="Type a code, a word or a unit ID">'
            f'<span class="count">{len(rows)} rows</span></label>'
        )
    return (
        f'{f}<div class="tablewrap"><table id="{tid}"><thead><tr>{th}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table></div>"
    )


def agreement_rows(r: dict) -> list:
    rows = []
    for d in r["agreement_display"]:
        rows.append(
            [
                txt(d["label"]) + (f'<span class="dom">{E(d["why"])}</span>' if d["why"] else ""),
                str(d["n"]),
                str(d["agree"]),
                d["pct"],
                d["ci"],
                d["kappa"],
                d["kappa_ci"],
            ]
        )
    return rows


def front(r: dict) -> str:
    f, o, c = r["figures"], r["settlement"], r["cleaning"]
    v2 = r.get("v2")
    b4, after = f["a_vs_b_before_talk"], f["a_vs_b_after_talk"]
    cards = [
        (
            "Reference units",
            "254",
            "100 drawn at random; 154 drawn to bring each keyword stratum to at least about 10 expected units",
        ),
        (
            "Agreement before the talk",
            pct(b4["agree"], b4["n"]),
            f"κ {k2(b4['kappa'], True)}; {b4['agree']} of {b4['n']} units (rater B's first 117)",
        ),
        (
            "Agreement after the talk",
            pct(after["agree"], after["n"]),
            f"κ {k2(after['kappa'])}; {after['agree']} of {after['n']} other units (rater B's 118–254); not a measure of the talk's effect",
        ),
        (
            "Settled jointly",
            str(o["settled"]),
            f"{o['disagreements']} disagreements, {o['confirmations']} confirmations; {o['unresolved_after_settlement']} left unresolved",
        ),
        (
            "Cleaning hand check",
            f"{c['agree']} of {c['row_count']}",
            "unit rows on which rater A and the blinded AI second reading agreed",
        ),
    ]
    if v2:
        fin = v2["final"]["random"]
        cards.insert(
            1,
            (
                "Final validation",
                f"{fin['agree']} of {fin['n']}",
                f"AI (version 2.1) vs rater A on new random units; κ {k2(fin['kappa'])}",
            ),
        )
    card_html = "".join(
        f'<div class="card"><span class="kicker">{E(k)}</span><span class="big">{E(v)}</span>'
        f'<span class="small">{E(s)}</span></div>'
        for k, v, s in cards
    )
    agree_tbl = table(
        "t-agree",
        ["Comparison", "n", "Agree", "%", "95% CI", "Kappa", "Kappa 95% CI"],
        agreement_rows(r),
        num={1, 2, 3, 4, 5, 6},
    )
    tl = "".join(f"<li><b>{E(k)}</b>: {E(v)}</li>" for k, v in r["timeline"])
    dev = "".join(f"<li>{E(d)}</li>" for d in r["deviations"])
    intro = (
        """This record documents the reference (gold) standard and the validation of the domain
  labels of the revised analysis: how the affiliation strings were cleaned into labeling units, how
  two raters labeled 254 units and settled those that needed a joint decision, how far they agreed,
  how the codebook was revised after the first comparison with the AI, and how the final protocol
  (codebook version 2.1) was validated on new units labeled by hand."""
        if v2
        else """This record documents the reference (gold) standard for validating the codebook version 2
  domain labels of the revised analysis: how the affiliation strings were cleaned into labeling
  units, how two raters labeled 254 units, how they settled the units that needed a joint
  decision, and how far they agreed. It contains no model labels: the model is scored against the
  gold set only after the third review and the lock."""
    )
    extra = load("l7_record_v2").front_extra(helpers(r), v2) if v2 else ""
    return f"""
<section class="part" id="overview">
  <h2>Overview</h2>
  <p>{intro}</p>
  <p class="note">{E(r["status_note"])}</p>
  <div class="cards">{card_html}</div>
  <h3>Agreement</h3>
  <p>Percent agreement with Wilson 95% intervals; Cohen's κ with bootstrap 95% intervals (2,000
  resamples, seed {E(str(r["boot_seed"]))}, units in rater A's item order). The figure before the
  talk is the one logged at the time; the others are computed from the frozen labels. The protocol's inter-rater figure is agreement before any discussion. Because the
  raters talked about the rules midway (see Deviations), it covers only rater B's first 117 units.
  Rater B re-saved {f["resaved_after_talk"]} of those 117 after the talk: 29 of the 36 on which
  the raters had disagreed and 3 of the 81 on which they had agreed. {f["resaved_agree_now"]} of the
  32 now agree with rater A, so at least 22 re-saved codes changed to rater A's code. The rows
  against the gold label are not measures of rater accuracy: the gold label is built from these
  raters' codes.</p>
  {agree_tbl}
  {extra}
  <h3>Settlement</h3>
  <p>{o["settled"]} units were settled. Of the {o["disagreements"]} disagreements, the settled code
  was rater A's on {o["to_rater_a_code"]}, rater B's on {o["to_rater_b_code"]} and another code on
  {o["to_another_code"]}. The {o["confirmations"]} agreed units sent for confirmation
  ({o["confirmations_flagged"]} flagged unresolved by a rater, {o["flagged_also_resaved"]} of them also
  re-saved after the talk; {o["confirmations_resaved"]} other units re-saved after the talk) all kept
  the agreed code. All {o["flagged_by_a_rater"]} units a rater had flagged
  unresolved were settled as resolved. No deciding rule or reason was recorded. The other
  {254 - o["settled"]} units, on which the raters gave the same code with no flag and no re-save,
  take that code. Third review: {E(r["review_status"])}.</p>
  <h3>Timeline</h3>
  <ul class="plain">{tl}</ul>
  <h3 id="deviations">Deviations and limits</h3>
  <ul class="plain">{dev}</ul>
</section>"""


def cleaning(r: dict) -> str:
    s, c = r["l2_summary"], r["cleaning"]
    rules = table(
        "t-rules",
        ["Removal rule", "Strings", "Spans removed"],
        [[E(k), f"{v['strings']:,}", f"{v['spans']:,}"] for k, v in r["rule_counts"].items()],
        num={1, 2},
    )
    agr = table(
        "t-hc-agree",
        [
            "Sample",
            "Unit rows",
            "Agree",
            "Both yes",
            "Both no",
            "Only rater A no",
            "Only second reading no",
        ],
        [
            [
                E(k),
                str(v["rows"]),
                str(v["agree"]),
                str(v["both_yes"]),
                str(v["both_no"]),
                str(v["only_rater_a_no"]),
                str(v["only_second_reading_no"]),
            ]
            for k, v in c["by_sheet"].items()
        ],
        num={1, 2, 3, 4, 5, 6},
    )
    flagged = table(
        "t-hc-flag",
        [
            "Sample",
            "String",
            "Unit",
            "Rater A",
            "Rater A note",
            "Second reading",
            "Second reading reason",
        ],
        [
            [
                E(x["sheet"]),
                E(f"{x['string_id']}#{x['part_index']}"),
                txt(x["unit_text"]),
                E(x["rater_a"]),
                txt(x["rater_a_note"]),
                E(x["second"]),
                txt(x["second_reading_reason"]),
            ]
            for x in c["flagged_rows"]
        ],
    )
    recheck = table(
        "t-hc-recheck",
        ["String", "Raw string", "Unit now"],
        [
            [E(f"{x['string_id']}#{x['part_index']}"), txt(x["raw_string"]), txt(x["unit_text"])]
            for x in c["recheck_rows"]
        ],
    )
    rows = c["rows"]
    full = table(
        "t-hc-rows",
        [
            "Sample",
            "String",
            "Raw string",
            "Unit",
            "Rules",
            "Rater A",
            "Rater A note",
            "Second reading",
        ],
        [
            [
                E(x["sheet"]),
                E(f"{x['string_id']}#{x['part_index']}"),
                txt(x["raw_string"]),
                txt(x["unit_text"]),
                E(x["rules"]),
                E(x["ok_yes_no"]),
                txt(x["note"]),
                E(x["second"]),
            ]
            for x in rows
        ],
        filt=True,
        row_class=lambda k: "diff" if rows[k]["ok_yes_no"] != rows[k]["second"] else "",
    )
    return f"""
<section class="part" id="cleaning">
  <h2>String cleaning and the hand check</h2>
  <p>Each PubMed affiliation string was cleaned into one or more labeling units by fixed rules
  (plan step L2): e-mail addresses and the words introducing them, footnote markers, identifier
  tags (Ringgold, GRID, ISNI, ROR), HTML entities and the connectors left at split points were
  removed token by token, and a string naming several complete affiliations was split. An
  automated check confirmed that only rule-matched text was removed from every string. In this
  record, e-mail addresses inside raw strings are masked.</p>
  <div class="cards">
    <div class="card"><span class="kicker">Affiliation strings</span><span class="big">{s["raw_strings"]:,}</span><span class="small">{s["strings_without_unit"]} left no unit (an e-mail address or punctuation only)</span></div>
    <div class="card"><span class="kicker">Labeling units</span><span class="big">{s["units"]:,}</span><span class="small">from {s["publications_with_units"]:,} publications; {s["strings_split"]:,} strings split</span></div>
    <div class="card"><span class="kicker">No-loss check</span><span class="big">{s["no_loss_failures"]} failures</span><span class="small">only rule-matched text removed</span></div>
  </div>
  {rules}
  <h3>Hand check</h3>
  <p>Two samples, drawn from the build of 25 November that preceded the rule fix (seed
  {s["seed"]}) and kept through it, were checked unit by unit: {s["handcheck_mappings_strings"]} strings a
  removal rule changed and {s["handcheck_split_strings"]} split strings ({c["rows_total"]} unit
  rows). Rater A judged each row yes or no. A second reading by AI (Claude agents: two readers per
  string, three judges on any flagged row), blinded to rater A's answers, was saved before those
  answers were read. The AI second reading came before the gold draw, and its findings led to the
  rule fix; rater A's half ran after the draw (see Deviations).</p>
  {agr}
  <p>Rows flagged by either reader ({len(c["flagged_rows"])}). The five rows only rater A marked keep
  an author's title or degree at the start of a split part.</p>
  {flagged}
  <p>Not yet judged: the three sampled strings changed by the rule fix (rebuild at
  {E(r["rebuild_time"])}), as they are now ({len(c["recheck_rows"])} unit rows). Rater A's answers
  above refer to these strings as they were before the fix.</p>
  {recheck}
  <h3>All hand-check rows</h3>
  <p>Rows where the two readers differ are shaded.</p>
  {full}
</section>"""


def rater_section(r: dict, which: str) -> str:
    key = "a" if which == "A" else "b"
    g = sorted(r["gold_rows"], key=lambda x: x[f"item_{key}"])
    meta = r[f"rater_{key}"]
    head = ["Item", "Unit ID", "Affiliation", "Code", "Unresolved", "Note"] + (
        ["Re-saved after the talk"] if which == "B" else []
    )
    body = []
    for x in g:
        cells = [
            str(x[f"item_{key}"]),
            f"<code>{E(x['unit_id'])}</code>",
            txt(x["affiliation"]),
            code_html(x[f"code_{key}"], r["domains"]),
            yes(x[f"unresolved_{key}"]),
            txt(x[f"note_{key}"]),
        ]
        if which == "B":
            cells.append(yes(x["b_resaved_after_talk"], "re-saved"))
        body.append(cells)
    desc = (
        "Rater A is the first author. Rater A's labels were frozen (hash recorded) before the "
        "interim agreement check and did not change afterwards."
        if which == "A"
        else "Rater B is a trained student rater. Units marked re-saved are among rater B's first 117 "
        "and were saved again after the raters' talk about the rules (the code may or may not have "
        "changed); the labels shown are those after the talk."
    )
    return f"""
<section class="part" id="rater-{key}">
  <h2>Rater {which}</h2>
  <p>{E(desc)} Each rater saw the 254 units in a different random order, with the affiliation
  text only (no sample, stratum or model label), and labeled them on a private web page with the
  {"version 2.0 codebook and rules (the text the AI was given for the first test)" if r.get("v2") else "codebook and rules the model is given"}.</p>
  <div class="cards">
    <div class="card"><span class="kicker">Coded</span><span class="big">{meta["coded"]} of {meta["n"]}</span><span class="small">{meta["unresolved"]} marked unresolved; {meta["with_note"]} with a note</span></div>
    <div class="card"><span class="kicker">Saved</span><span class="big">{E(meta["span"])}</span><span class="small">earliest to latest last save (each label keeps only its last save time)</span></div>
  </div>
  {table(f"t-rater-{key}", head, body, filt=True, num={0})}
</section>"""


def settlement_section(r: dict) -> str:
    g, o, dm = r["gold_rows"], r["settlement"], r["domains"]
    s_rows = sorted((x for x in g if x["decided"] == "settled"), key=lambda x: x["settlement_item"])
    body = [
        [
            str(x["settlement_item"]),
            E(GROUP_TEXT[x["settlement_group"]]),
            f"<code>{E(x['unit_id'])}</code>",
            txt(x["affiliation"]),
            code_html(x["code_a"], dm) + yes(x["unresolved_a"], "unresolved"),
            code_html(x["code_b"], dm) + yes(x["unresolved_b"], "unresolved"),
            code_html(x["gold_code"], dm) + yes(x["gold_unresolved"], "unresolved"),
            txt(x["settlement_earlier"]),
        ]
        for x in s_rows
    ]
    settled = table(
        "t-settle",
        [
            "#",
            "Group",
            "Unit ID",
            "Affiliation",
            "Rater A",
            "Rater B",
            "Settled",
            "Earlier version",
        ],
        body,
        filt=True,
        num={0},
    )
    gbody = [
        [
            f"<code>{E(x['unit_id'])}</code>",
            txt(x["affiliation"]),
            E(x["sample"]),
            code_html(x["code_a"], dm) + yes(x["unresolved_a"], "unresolved"),
            code_html(x["code_b"], dm) + yes(x["unresolved_b"], "unresolved"),
            code_html(x["gold_code"], dm) + yes(x["gold_unresolved"], "unresolved"),
            E(
                "agreed"
                if x["decided"] == "agreed"
                else "settled: " + GROUP_TEXT[x["settlement_group"]].lower()
            ),
        ]
        for x in g
    ]
    gold_tbl = table(
        "t-gold",
        ["Unit ID", "Affiliation", "Sample", "Rater A", "Rater B", "Gold label", "Decided"],
        gbody,
        filt=True,
        row_class=lambda k: "diff" if g[k]["decided"] == "settled" else "",
    )
    dist = table(
        "t-dist",
        ["Code", "Domain", "All 254", "Random 100", "Enriched 154"],
        [
            [
                f'<span class="code">{E(k)}</span>',
                E(dm[k]),
                str(v["all"]),
                str(v["random"]),
                str(v["enriched"]),
            ]
            for k, v in r["gold_distribution"].items()
        ],
        num={2, 3, 4},
    )
    bycode = table(
        "t-bycode",
        [
            "Code",
            "Domain",
            "Rater A used",
            "Rater B used",
            "Both",
            "Specific agreement",
            "Kappa (one vs rest)",
        ],
        [
            [
                f'<span class="code">{E(x["code"])}</span>',
                E(dm[x["code"]]),
                str(x["n_a"]),
                str(x["n_b"]),
                str(x["both"]),
                "" if x["specific_agreement"] is None else f"{x['specific_agreement']:.2f}",
                k2(x["kappa_one_vs_rest"]),
            ]
            for x in r["by_code"]
        ],
        num={2, 3, 4, 5, 6},
    )
    pairs = table(
        "t-pairs",
        ["Rater A", "Rater B", "Units"],
        [[code_html(a, dm), code_html(b, dm), str(n)] for a, b, n in r["disagreement_pairs"]],
        num={2},
    )
    return f"""
<section class="part" id="settlement">
  <h2>Settlement and the gold set as settled</h2>
  <p>Three groups went to settlement: every disagreement; every agreement where a rater had marked
  the text unresolved; and every agreement on a unit rater B re-saved after the talk. Rater A
  recorded the {o["settled"]} decisions on a shared page between {E(r["settlement_span"])}, with
  rater B taking part (by rater A's account); the page let only rater A's account record a
  decision, and kept every earlier version. For each unit the decision gives the settled code and
  whether the unit remains unresolved; a deciding rule and a reason were optional, and none was
  recorded. On units where both raters gave the same code, that code was preselected.
  {o["decisions_changed_after_first_record"]} decision was changed after it was first recorded. A
  senior co-author who did not rate the units {"was to review" if r.get("v2") else "then reviews"} each
  decision, seeing the two raters' codes unnamed: {E(r["review_status"])}.</p>
  <div class="cards">
    <div class="card"><span class="kicker">Disagreements</span><span class="big">{o["disagreements"]}</span><span class="small">settled to rater A's code {o["to_rater_a_code"]}, rater B's {o["to_rater_b_code"]}, another {o["to_another_code"]}</span></div>
    <div class="card"><span class="kicker">Confirmations</span><span class="big">{o["confirmations"]}</span><span class="small">{o["confirmed_as_agreed"]} kept the agreed code, {o["changed_from_agreed"]} changed</span></div>
    <div class="card"><span class="kicker">Unresolved</span><span class="big">{o["unresolved_after_settlement"]}</span><span class="small">after settlement (of {o["flagged_by_a_rater"]} flagged by a rater)</span></div>
    <div class="card"><span class="kicker">Decisions changed</span><span class="big">{o["decisions_changed_after_first_record"]}</span><span class="small">after first being recorded</span></div>
  </div>
  <h3>Settled decisions</h3>
  {settled}
  <h3>{E(r.get("gold_heading", f"Gold set as settled (version {r['version']}, before the third review and lock)"))}</h3>
  <p>All 254 units with both raters' codes and the gold label. Settled units are shaded.{"" if r.get("v2") else " Labels may still change after the third review."}</p>
  {gold_tbl}
  <h3>Gold labels by code</h3>
  {dist}
  <h3>Agreement by code, all 254 labels as rated</h3>
  <p>Not an independent reliability measure: 169 of rater B's 254 labels were made or re-saved
  after the talk. Agreement by code before any discussion cannot be reported (see Deviations).</p>
  {bycode}
  <h3>Code pairs the raters disagreed on</h3>
  {pairs}
</section>"""


def codebook_section(r: dict) -> str:
    cb = table(
        "t-codebook",
        ["Code", "Domain", "Covers"],
        [[f'<span class="code">{E(c)}</span>', E(d), txt(v)] for c, d, v in r["codebook"]],
    )
    out, sub = [], []

    def flush():
        if sub:
            out.append("<ul>" + "".join(f"<li>{E(x)}</li>" for x in sub) + "</ul>")
            sub.clear()

    for line in r["rules"]:
        if line.startswith("    ") or line.lstrip().startswith("- "):
            sub.append(re.sub(r"^\s*-\s*", "", line))
            continue
        flush()
        if line.isupper():
            out.append(f"<h3>{E(line.capitalize())}</h3>")
        else:
            out.append(f"<p>{E(line)}</p>")
    flush()
    return f"""
<section class="part" id="codebook">
  <h2>{"Codebook version 2.0 (gold set)" if r.get("v2") else "Codebook version 2"}</h2>
  <p>{"The 23 codes and the decision rules of version 2.0, as given to the two raters for the gold set and to the AI for the first test." if r.get("v2") else "The 23 codes and the decision rules, as given to the raters and to the model."}</p>
  {cb}
  <div class="rules">{"".join(out)}</div>
</section>"""


def files_section(r: dict) -> str:
    rows = [
        [f"<code>{E(k)}</code>", E(v["what"]), f"<code>{E(v['sha256'])}</code>"]
        for k, v in r["files"].items()
    ]
    inputs = [
        [f"<code>{E(k)}</code>", f"<code>{E(v['sha256'])}</code>", E(v["git"])]
        for k, v in r["inputs"].items()
    ]
    p = r["provenance"]
    return f"""
<section class="part" id="files">
  <h2>Files and provenance</h2>
  <p>Generated {E(r["generated"])} by <code>scripts/revision/l7_gold_record.py</code> (SHA-256
  <code>{E(p["script_sha256"])}</code>; repository commit <code>{E(p["commit"])}</code>; the script
  {E(p["script_state"])}). The rater labels, the settlement and the unit set were checked against
  the hashes recorded when they were imported. Every file the script reads is listed below with its
  SHA-256 and, for code and configuration, its state in the repository at that commit; data files
  are kept out of the repository. Of the {"version 2.0 labeling" if r.get("v2") else "full run's"} report only its completion time is used. The SHA-256 of every file in this record is in MANIFEST.txt.</p>
  {table("t-files", ["Data file", "Contents", "SHA-256"], rows)}
  {table("t-inputs", ["Input", "SHA-256", "Repository"], inputs)}
</section>"""


PAGES = {
    "gold_standard_record.html": (
        "Gold Standard Record",
        ["overview", "cleaning", "rater-a", "rater-b", "settlement", "codebook", "files"],
    ),
    "cleaning.html": ("Gold Record: Cleaning", ["cleaning"]),
    "rater_A.html": ("Gold Record: Rater A", ["rater-a"]),
    "rater_B.html": ("Gold Record: Rater B", ["rater-b"]),
    "settlement.html": ("Gold Record: Settlement", ["settlement", "codebook"]),
}
NAV = [
    ("overview", "Overview", "gold_standard_record.html"),
    ("cleaning", "Cleaning", "cleaning.html"),
    ("rater-a", "Rater A", "rater_A.html"),
    ("rater-b", "Rater B", "rater_B.html"),
    ("settlement", "Settlement and gold set", "settlement.html"),
    ("codebook", "Codebook", "settlement.html"),
    ("files", "Files", "gold_standard_record.html"),
]


PAGES_V2 = {
    "gold_standard_record.html": (
        "Gold Standard Record",
        [
            "overview",
            "cleaning",
            "rater-a",
            "rater-b",
            "settlement",
            "revision",
            "practice",
            "validation",
            "labeling",
            "codebook",
            "codebook21",
            "files",
        ],
    ),
    "cleaning.html": ("Gold Record: Cleaning", ["cleaning"]),
    "rater_A.html": ("Gold Record: Rater A", ["rater-a"]),
    "rater_B.html": ("Gold Record: Rater B", ["rater-b"]),
    "settlement.html": ("Gold Record: Settlement", ["settlement", "codebook"]),
    "revision.html": ("Gold Record: Codebook Revision", ["revision", "codebook21"]),
    "validation.html": ("Gold Record: Validation", ["practice", "validation", "labeling"]),
}
NAV_V2 = [
    ("overview", "Overview", "gold_standard_record.html"),
    ("cleaning", "Cleaning", "cleaning.html"),
    ("rater-a", "Rater A", "rater_A.html"),
    ("rater-b", "Rater B", "rater_B.html"),
    ("settlement", "Settlement and gold set", "settlement.html"),
    ("revision", "Codebook revision", "revision.html"),
    ("practice", "Practice rounds", "validation.html"),
    ("validation", "Final validation", "validation.html"),
    ("labeling", "AI labeling", "validation.html"),
    ("codebook", "Codebook 2.0", "settlement.html"),
    ("codebook21", "Codebook 2.1", "revision.html"),
    ("files", "Files", "gold_standard_record.html"),
]


def helpers(r: dict) -> SimpleNamespace:
    """The rendering helpers l7_record_v2.py uses."""
    return SimpleNamespace(
        E=E,
        table=table,
        pct=pct,
        k2=k2,
        kci=kci,
        txt=txt,
        code_html=code_html,
        central=central,
        domains=r["domains"],
    )


def pages_nav(r: dict) -> tuple[dict, list]:
    """The record's pages and navigation: version 3 sets its own, versions 1 and 2 as before."""
    return r.get("pages_nav") or ((PAGES_V2, NAV_V2) if r.get("v2") else (PAGES, NAV))


def cross_page_links(body: str, ids: list, nav: list) -> str:
    """On a standalone page, a link to a section that lives on another page names that page
    ("units_std.html#std-units"). Fault (record v5 review): summary.html linked "#std-units",
    a section on units_std.html, so the link pointed nowhere on that page."""
    where = {sid: fname for sid, _, fname in nav if sid not in ids}
    return re.sub(
        r'href="#([^"]+)"',
        lambda m: f'href="{where[m.group(1)]}#{m.group(1)}"' if m.group(1) in where else m.group(0),
        body,
    )


def page(r: dict, name: str, parts: dict, standalone: bool) -> str:
    pages, nav = pages_nav(r)
    css = CSS + r.get("extra_css", "")
    title, ids = pages[name]
    combined = name == "gold_standard_record.html"
    links = "".join(
        f'<a href="{"#" + sid if combined or sid in ids else fname + "#" + sid}">{E(label)}</a>'
        for sid, label, fname in nav
    )
    body = "".join(parts[i] for i in ids)
    if standalone and not combined and r.get("cross_page_links"):  # version 5 on
        body = cross_page_links(body, ids, nav)
    inner = (
        f'<header class="top"><div class="wrap"><span class="kicker">{E(r.get("kicker", "Reference standard · codebook version 2"))}</span>'
        f'<h1>{E(title)}</h1><span class="sub">{E(r["version_line"])}</span></div></header>'
        f'<nav class="sections" aria-label="Sections"><div class="wrap">{links}</div></nav>'
        f'<main><div class="wrap">{body}<footer>{E(r["footer"])}</footer></div></main>'
        f"<script>{FILTER_JS}</script>"
    )
    if standalone:
        return (
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f"<title>{E(title)}</title><style>{css}</style></head><body>{inner}</body></html>\n"
        )
    return (
        f'<title>{E(title)}</title>\n<meta name="claude:viewport-fit-sides" content="cover">\n'
        f"<style>{css}</style>\n{inner}\n"
    )


# ---------------------------------------------------------------- main


def provenance() -> dict:
    script = Path(__file__).resolve()
    rel = str(script.relative_to(ROOT))

    def git(*a):
        try:
            return subprocess.run(
                ["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            return ""

    commit = git("rev-parse", "--short", "HEAD") or "none"
    tracked = bool(git("ls-files", rel))
    changed = bool(git("status", "--porcelain", "--", rel))
    state = (
        "is committed unchanged at that commit"
        if tracked and not changed
        else "has changes not yet committed"
        if tracked
        else "is not yet committed"
    )
    return {"script_sha256": sha(script), "commit": commit, "script_state": state}


def git_state(rel: str) -> str:
    """A file's state in the repository: committed unchanged, changed, not committed, or data."""

    def git(*a):
        try:
            return subprocess.run(
                ["git", "-C", str(ROOT), *a], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (subprocess.CalledProcessError, FileNotFoundError):
            return ""

    if not (rel.startswith("scripts/") or rel.startswith("src/") or rel.startswith("config/")):
        return "data file (not in the repository)"
    if not git("ls-files", rel):
        return "not yet committed"
    return (
        "changes not yet committed"
        if git("status", "--porcelain", "--", rel)
        else "committed, unchanged"
    )


def build(version: int, preview: bool = False) -> tuple[dict, dict]:
    ag, rp, st, dg = (
        load("l7_rater_agreement"),
        load("l7_rater_page"),
        load("l7_settlement"),
        load("l7_draw_gold"),
    )
    a = ag.frozen_labels(GOLD / "rater_A_page.csv", OUT / "rater_A_import.json")
    b = ag.frozen_labels(GOLD / "rater_B_page.csv", OUT / "rater_B_import.json")
    s_rec = json.loads((OUT / "settlement_import.json").read_text())
    if sha(GOLD / "settlement_page.csv") != s_rec["csv_sha256"]:
        sys.exit("settlement_page.csv differs from its import record. Stopping.")
    doc, _ = st.build()
    if doc["items_sha256"] != s_rec["items_sha256"]:
        sys.exit("The settlement set differs from the one imported. Stopping.")
    settled = pd.read_csv(GOLD / "settlement_page.csv", dtype=str, keep_default_na=False)
    if settled["settled_code"].eq("").any():
        sys.exit("A unit sent to settlement has no decision. Stopping.")
    history = {}
    for f in sorted(SETTLE_DOCS.glob("S-*.json")):
        d = json.loads(f.read_text())
        if d.get("history"):
            history[d["item"]] = "; ".join(
                f"{h['code']} (recorded {central(h['at'])})" for h in d["history"]
            )
    keys = pd.read_parquet(GOLD / "rater_keys.parquet")
    pairs = ag.pair_labels(a, b, keys)
    draw = pd.read_parquet(GOLD / "gold_draw.parquet")
    a_record = json.loads((OUT / "rater_A_import.json").read_text())
    b_record = json.loads((OUT / "rater_B_import.json").read_text())
    a_doc = rp.read_items(GOLD / "rater_A.xlsx", "A")
    if a_doc["items_sha256"] != a_record["items_sha256"]:
        sys.exit("rater_A.xlsx no longer holds the items rater A labeled. Stopping.")
    a_keys = keys.loc[keys["rater"] == "A"].set_index("item")["unit_id"]
    text = {a_keys[it["item"]]: it["text"] for it in a_doc["items"]}
    interim = json.loads((OUT / "interim_agreement_log.jsonl").read_text().splitlines()[0])
    chosen = st.select_units(pairs, ag.INTERIM_SPLIT_B_ITEM, interim["b_last_save"])
    resaved = set(
        chosen.loc[
            (chosen["section"] == "resaved") | chosen["tags"].map(lambda t: "resaved" in t),
            "unit_id",
        ]
    )
    g = gold_table(pairs, settled, draw, text, resaved, history)
    ra = json.loads((OUT / "rater_agreement.json").read_text())
    hist = ra["by_history"]
    if (
        hist["b_items_1_to_split"]["resaved_agree_before_talk"] != 3
        or hist["b_items_1_to_split"]["before_talk"]["agree"] != 81
    ):
        sys.exit("The re-save counts differ from those the record's text states. Stopping.")
    codes = dg.codebook_table()
    domains = dict(zip(codes["code"], codes["domain"], strict=True))
    dp = pairs.loc[pairs["code_a"] != pairs["code_b"]].groupby(["code_a", "code_b"]).size()
    disagreement_pairs = [
        (x, y, int(n)) for (x, y), n in sorted(dp.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    dist = {}
    for cde in codes["code"]:
        m = g["gold_code"] == cde
        dist[cde] = {
            "all": int(m.sum()),
            "random": int((m & (g["sample"] == "random")).sum()),
            "enriched": int((m & (g["sample"] == "enriched")).sum()),
        }

    # Agreement. Before the talk: only the logged figure exists (rater B's earlier labels are
    # gone). After the talk and all 254: recomputed unrounded in the same row order and with the
    # same seed as l7_rater_agreement.py, and checked against the logged values.
    def unrounded(sub: pd.DataFrame) -> dict:
        x, y = sub["code_a"].tolist(), sub["code_b"].tolist()
        return {
            "n": len(x),
            "agree": int(sum(u == v for u, v in zip(x, y, strict=True))),
            "kappa": ag.cohen_kappa(x, y),
            "kappa_bootstrap_ci95": list(
                ag.bootstrap_kappa_ci(x, y, n_boot=2000, seed=ag.BOOT_SEED)
            ),
        }

    after_u = unrounded(pairs.loc[pairs["item_b"] > ag.INTERIM_SPLIT_B_ITEM])
    all_u = unrounded(pairs)
    for mine, logged in ((after_u, hist["b_items_after_split"]), (all_u, ra["overall"])):
        same = (
            mine["agree"] == logged["agree"]
            and round(mine["kappa"], 4) == logged["kappa"]
            and [round(v, 4) for v in mine["kappa_bootstrap_ci95"]]
            == logged["kappa_bootstrap_ci95"]
        )
        if not same:
            sys.exit("A recomputed rater agreement differs from the logged one. Stopping.")
    rnd = g.loc[g["sample"] == "random"]
    figs = {
        "a_vs_b_before_talk": hist["b_items_1_to_split"]["before_talk"],
        "a_vs_b_after_talk": after_u,
        "a_vs_b_all_before_settlement": all_u,
        "a_vs_gold_all": compare(ag, g, "a", "gold"),
        "b_vs_gold_all": compare(ag, g, "b", "gold"),
        "a_vs_gold_random": compare(ag, rnd, "a", "gold"),
        "b_vs_gold_random": compare(ag, rnd, "b", "gold"),
        "resaved_after_talk": hist["b_items_1_to_split"]["resaved_after_snapshot"],
        "resaved_agree_before_talk": hist["b_items_1_to_split"]["resaved_agree_before_talk"],
        "resaved_agree_now": hist["b_items_1_to_split"]["resaved_agree_now"],
    }
    nb = "not independent: the gold label is built from these raters' codes"
    spec = [
        (
            "Rater A vs rater B, before the talk (rater B's first 117 units)",
            "a_vs_b_before_talk",
            True,
            "Protocol figure: independent, before any discussion",
        ),
        (
            "Rater A vs rater B, units rater B labeled after the talk (137)",
            "a_vs_b_after_talk",
            False,
            "After the talk about the rules; not independent of it",
        ),
        (
            "Rater A vs rater B, all 254 as rated, before settlement",
            "a_vs_b_all_before_settlement",
            False,
            "Not independent: 169 of rater B's labels were made or re-saved after the talk",
        ),
        ("Rater A vs gold label as settled, all 254", "a_vs_gold_all", False, nb),
        ("Rater B vs gold label as settled, all 254", "b_vs_gold_all", False, nb),
        ("Rater A vs gold label as settled, random sample (100)", "a_vs_gold_random", False, nb),
        ("Rater B vs gold label as settled, random sample (100)", "b_vs_gold_random", False, nb),
    ]
    display = []
    for label, k, logged, why in spec:
        s = figs[k]
        display.append(
            {
                "label": label,
                "why": why,
                "n": s["n"],
                "agree": s["agree"],
                "pct": pct(s["agree"], s["n"]),
                "ci": wilson_ci(ag, s["agree"], s["n"]),
                "kappa": k2(s["kappa"], logged),
                "kappa_ci": kci(s.get("kappa_bootstrap_ci95"), logged),
            }
        )

    # cleaning
    l2 = json.loads((L2 / "summary.json").read_text())
    hc = json.loads((L2 / "handcheck_agreement.json").read_text())
    rename = {"only_uday_no": "only_rater_a_no"}
    by_sheet = {
        name: {rename.get(k, k): v for k, v in hc[key].items()}
        for name, key in (
            ("Removal rules (200 strings)", "mappings"),
            ("Splits (100 strings)", "splits"),
            ("All", "all"),
        )
    }
    second = pd.read_csv(L2 / "handcheck_second_reading.csv", dtype=str, keep_default_na=False)
    sec = {
        (x.source_file, x.string_id, x.part_index): x.final for x in second.itertuples(index=False)
    }
    rows = []
    for fname, sheet in (
        ("handcheck_mappings_200.csv", "removal"),
        ("handcheck_splits_100.csv", "split"),
    ):
        d = pd.read_csv(L2 / fname, dtype=str, keep_default_na=False)
        if d["ok_yes_no"].eq("").any():
            sys.exit(f"{fname} has unanswered rows. Stopping.")
        for x in d.to_dict("records"):
            rows.append(
                {
                    "sheet": sheet,
                    "string_id": x["string_id"],
                    "part_index": x["part_index"],
                    "raw_string": mask(x["raw_string"]),
                    "unit_text": mask(x["unit_text"]),
                    "rules": x.get("rules", ""),
                    "ok_yes_no": x["ok_yes_no"],
                    "note": mask(x["note"]),
                    "second": sec[(fname, x["string_id"], x["part_index"])],
                }
            )
    sheet_name = {"mappings": "removal", "splits": "split"}
    flagged = [
        {
            "sheet": sheet_name.get(x["sheet"], x["sheet"]),
            "string_id": x["string_id"],
            "part_index": x["part_index"],
            "unit_text": mask(x["unit_text"]),
            "rater_a": x["uday"],
            "rater_a_note": mask(x["uday_note"]),
            "second": x["second"],
            "second_reading_reason": mask(x["second_reading_reason"]),
        }
        for x in pd.read_csv(
            L2 / "handcheck_flagged_rows.csv", dtype=str, keep_default_na=False
        ).to_dict("records")
    ]
    recheck = [
        {
            "string_id": x["string_id"],
            "part_index": x["part_index"],
            "raw_string": mask(x["raw_string"]),
            "unit_text": mask(x["unit_text"]),
            "judged": x["ok_yes_no"],
        }
        for x in pd.read_csv(
            L2 / "handcheck_recheck.csv", dtype=str, keep_default_na=False
        ).to_dict("records")
    ]
    rc = pd.read_csv(L2 / "rule_counts.csv")
    hc_at = sorted(
        x["at"] for x in json.loads((L2 / "handcheck_page_answers.json").read_text()) if x.get("at")
    )

    # timeline and status
    reviewed = s_rec["reviewed_current"]
    review_status = (
        f"pending; 0 of {s_rec['n']} decisions reviewed when this record was made, and the rule for a "
        "reviewer's disagreement is still to be agreed"
        if reviewed == 0
        else f"{reviewed} of {s_rec['n']} decisions reviewed, {s_rec['review_disagree']} disputed"
    )
    span = lambda rec: f"{central(rec['earliest_last_save'])} to {central(rec['last_save'])}"  # noqa: E731
    report_end = re.search(
        r"^Generated (\S+) ", (ROOT / "outputs_v2/l5_full/report.md").read_text(), re.M
    ).group(1)
    first_resave = hist["b_items_1_to_split"]["resaved_earliest_last_save"]
    events = [
        (l2["built_at"], "Unit table rebuilt after the rule fix", None),
        (json.loads((OUT / "draw_manifest.json").read_text())["drawn_at"], "Gold set drawn", None),
        (
            json.loads((ROOT / "config/protocol_v2.lock.json").read_text())["frozen_at"],
            "Labeling protocol frozen",
            None,
        ),
        (
            FULL_RUN_START,
            "Model's full run (all units, the gold units included; start time from the project log)",
            f"{central(FULL_RUN_START)} to {central(report_end)}",
        ),
        (
            hc_at[0],
            "Hand check of string cleaning (rater A)",
            f"{central(hc_at[0])} to {central(hc_at[-1])}",
        ),
        (
            a_record["earliest_last_save"],
            "Rater A labeled (earliest to latest last save)",
            span(a_record),
        ),
        (
            b_record["earliest_last_save"],
            "Rater B labeled (earliest to latest last save)",
            span(b_record),
        ),
        (
            interim["computed_at"],
            "Interim agreement check (counts and agreement only, nothing by code; known to rater A, and by rater A's account not told to rater B)",
            None,
        ),
        (
            first_resave,
            "Earliest last save of a unit rater B re-saved after the snapshot (re-saves began no later than this)",
            None,
        ),
        (
            settled["settled_at"].min(),
            "Settlement recorded",
            f"{central(settled['settled_at'].min())} to {central(settled['settled_at'].max())}",
        ),
    ]
    timeline = [
        (label, shown or central(ts))
        for ts, label, shown in sorted(
            events, key=lambda e: datetime.fromisoformat(e[0].replace("Z", "+00:00"))
        )
    ]
    timeline.append(("Third review", review_status))
    generated = datetime.now(UTC)
    later = hist["b_items_after_split_earliest_last_save"]
    deviations = [
        "The plan had the cleaning hand check gate the gold draw. The AI second reading did: its "
        "findings led to the rule fix and the rebuild before the draw. At rater A's decision, rater A's "
        f"half ran after the draw and the protocol freeze ({central(hc_at[0])} to {central(hc_at[-1])}), "
        "so it measures the frozen unit table rather than gating it.",
        "At rater A's decision as first author, the model's full run labeled all units, the 254 gold "
        "units included, before the gold set was rated and locked; the plan put rating and lock first. "
        "The raters were asked not to open the full-run labels before the lock; no rater-versus-model "
        "figure has been computed.",
        f"After the interim check ({central(interim['computed_at'])}), whose result (81 of 117 agreeing) "
        "rater A knew, the two raters talked about the codebook rules. The time of the talk was not "
        "recorded; rater B's re-saves began no later than "
        f"{central(first_resave)} (each label keeps only its last save time). By rater A's account, "
        "the talk covered the rules in general, not specific units, and rater B was not told the "
        "interim result. Rater B then re-saved "
        f"{figs['resaved_after_talk']} of the first 117 labels and labeled the remaining 137 (last saved "
        f"from {central(later)}). The protocol asked for independent rating until both raters had finished.",
        "The re-saves fell on 29 of the 36 units where rater B had disagreed with rater A before the talk "
        "and on 3 of the 81 where they had agreed; at least 22 re-saved codes changed to rater A's code. "
        "Agreement on these units, and on the 137 labeled after the talk, is not independent of the talk.",
        "Rater B's labels before the talk were not kept for the re-saved units (the interim copies were "
        "deleted under the blinding procedure). The agreement before the talk (81 of 117) rests on the "
        "count logged at the time, and agreement by code before discussion, which the plan asks for, "
        "cannot be reported.",
        "Every re-saved unit whose codes then matched was confirmed in the joint settlement. This "
        "records a joint decision; it does not restore independence.",
        "In the hand-check sample, rater A flagged five split units that keep an author's title or degree "
        "at the start, and other sampled units passed by both readers have the same feature. No "
        "rule removes personal titles; the frozen unit table was kept unchanged, and the number of "
        "such units in the whole table was not measured by a committed script.",
        "Ten hand-check rows (the three sampled strings changed by the rule fix) were not yet judged "
        "when this record was made.",
        f"Third review of the settled decisions: {review_status}.",
    ]
    interim_record = reviewed < s_rec["n"]
    r = {
        "version": version,
        "generated": central(generated.isoformat()),
        "version_line": f"Version {version} · {generated.astimezone(CENTRAL).strftime('%-d %B %Y')} · "
        + (
            "interim: settled, before the third review and lock"
            if interim_record
            else "settled and reviewed"
        ),
        "status_note": (
            "Interim version. The decisions are settled but not yet reviewed by the third reviewer, "
            "and the gold set is not locked; labels may still change. The version for the manuscript "
            "supplement follows the third review and the lock."
            if interim_record
            else "The decisions are settled and reviewed."
        ),
        "footer": "Revision of the temporal institutional network analysis of AI research in diabetes: "
        "reference standard for the codebook version 2 domain labels.",
        "figures": figs,
        "agreement_display": display,
        "settlement": settlement_outcomes(g),
        "settlement_span": f"{central(settled['settled_at'].min())} and {central(settled['settled_at'].max())}",
        "review_status": review_status,
        "rebuild_time": central(l2["built_at"]),
        "cleaning": {
            "row_count": hc["all"]["rows"],
            "agree": hc["all"]["agree"],
            "by_sheet": by_sheet,
            "rows_total": len(rows),
            "rows": rows,
            "flagged_rows": flagged,
            "recheck_rows": recheck,
        },
        "l2_summary": l2,
        "rule_counts": {
            x.rule: {"strings": int(x.strings), "spans": int(x.spans)}
            for x in rc.itertuples(index=False)
        },
        "rater_a": {k: a_record[k] for k in ("n", "coded", "unresolved", "with_note")}
        | {"span": span(a_record)},
        "rater_b": {k: b_record[k] for k in ("n", "coded", "unresolved", "with_note")}
        | {"span": span(b_record)},
        "gold_rows": g.to_dict("records"),
        "domains": domains,
        "codebook": [
            (c, d, v)
            for c, d, v in zip(codes["code"], codes["domain"], codes["covers"], strict=True)
        ],
        "rules": dg.codebook_rules(),
        "by_code": by_code(g, list(codes["code"])),
        "disagreement_pairs": disagreement_pairs,
        "gold_distribution": dist,
        "timeline": timeline,
        "deviations": deviations,
        "provenance": provenance(),
        "boot_seed": ag.BOOT_SEED,
    }
    inputs = [
        "data/labels_v2/gold/rater_A_page.csv",
        "data/labels_v2/gold/rater_B_page.csv",
        "data/labels_v2/gold/rater_A.xlsx",
        "data/labels_v2/gold/settlement_page.csv",
        "data/labels_v2/gold/rater_keys.parquet",
        "data/labels_v2/gold/gold_draw.parquet",
        "outputs_v2/l7_gold/rater_A_import.json",
        "outputs_v2/l7_gold/rater_B_import.json",
        "outputs_v2/l7_gold/settlement_import.json",
        "outputs_v2/l7_gold/interim_agreement_log.jsonl",
        "outputs_v2/l7_gold/rater_agreement.json",
        "outputs_v2/l7_gold/draw_manifest.json",
        "outputs_v2/l2_units/summary.json",
        "outputs_v2/l2_units/rule_counts.csv",
        "outputs_v2/l2_units/handcheck_agreement.json",
        "outputs_v2/l2_units/handcheck_mappings_200.csv",
        "outputs_v2/l2_units/handcheck_splits_100.csv",
        "outputs_v2/l2_units/handcheck_recheck.csv",
        "outputs_v2/l2_units/handcheck_flagged_rows.csv",
        "outputs_v2/l2_units/handcheck_second_reading.csv",
        "outputs_v2/l2_units/handcheck_page_answers.json",
        "config/protocol_v2.lock.json",
        "config/prompts/codebook_v2_prompt.md",
        "scripts/revision/l7_rater_agreement.py",
        "scripts/revision/l7_settlement.py",
        "scripts/revision/l7_rater_page.py",
        "scripts/revision/l7_draw_gold.py",
    ]
    inputs += ["outputs_v2/l5_full/report.md", "src/ai_diabetology/labeling_v2.py"]
    r["inputs"] = {p: {"sha256": sha(ROOT / p), "git": git_state(p)} for p in inputs}
    r["inputs"]["data/labels_v2/gold/page_export/settlement/ (folder)"] = {
        "sha256": folder_sha(GOLD / "page_export/settlement"),
        "git": "data file (not in the repository)",
    }
    flag = lambda s: s.map({True: "yes", False: ""})  # noqa: E731
    gold_csv = g.assign(
        **{
            c: flag(g[c])
            for c in ("unresolved_a", "unresolved_b", "b_resaved_after_talk", "gold_unresolved")
        }
    )
    csvs = {
        "data/gold_set.csv": (
            gold_csv,
            "The 254 units: both raters' labels and the gold label as settled",
        ),
        "data/rater_A.csv": (
            gold_csv[
                ["item_a", "unit_id", "affiliation", "code_a", "unresolved_a", "note_a"]
            ].sort_values("item_a"),
            "Rater A's labels, in rater A's order",
        ),
        "data/rater_B.csv": (
            gold_csv[
                [
                    "item_b",
                    "unit_id",
                    "affiliation",
                    "code_b",
                    "unresolved_b",
                    "note_b",
                    "b_resaved_after_talk",
                ]
            ].sort_values("item_b"),
            "Rater B's labels, in rater B's order",
        ),
        "data/settlement.csv": (
            gold_csv.loc[
                gold_csv["decided"] == "settled",
                [
                    "settlement_item",
                    "settlement_group",
                    "unit_id",
                    "affiliation",
                    "code_a",
                    "code_b",
                    "gold_code",
                    "gold_unresolved",
                    "settlement_rule",
                    "settlement_reason",
                    "settlement_revisions",
                    "settlement_earlier",
                ],
            ].sort_values("settlement_item"),
            "The settled decisions (no account IDs)",
        ),
        "data/handcheck_rows.csv": (
            pd.DataFrame(rows),
            "Every hand-check row with both readers' answers (e-mail addresses masked)",
        ),
        "data/handcheck_recheck.csv": (
            pd.DataFrame(recheck),
            "The ten re-check rows, not yet judged",
        ),
        "data/agreement_by_code.csv": (
            pd.DataFrame(r["by_code"]),
            "Agreement by code, all 254 labels as rated",
        ),
    }
    if version >= 2:
        extend_v2(r, csvs, preview)
    if version >= 3:
        rec = SimpleNamespace(git_state=git_state, PAGES_V2=PAGES_V2, CENTRAL=CENTRAL)
        load("l7_record_v3").extend(r, csvs, preview, rec)
    if version >= 5:
        rec5 = SimpleNamespace(git_state=git_state, central=central, CENTRAL=CENTRAL)
        load("l7_record_v5").extend(r, csvs, preview, rec5)
    return r, csvs


FULL_RUN_LABEL = (
    "Model's full run (all units, the gold units included; start time from the project log)"
)
FULL_RUN_DEVIATION = "At rater A's decision as first author, the model's full run labeled all units"


def extend_v2(r: dict, csvs: dict, preview: bool) -> None:
    """Version 2: the validation of the domain labels (l7_record_v2.py), the timeline, the
    deviations and the status lines that go with it."""
    rv = load("l7_record_v2")
    dg = load("l7_draw_gold")
    v = rv.results(allow_pending_full=preview)
    r["v2"] = v
    codes = dg.codebook_table(rv.PROMPT_V21)
    r["codebook21"] = codes
    r["rules21"] = dg.codebook_rules(rv.PROMPT_V21)
    when = datetime.now(UTC).astimezone(CENTRAL).strftime("%-d %B %Y")
    pending = v["run_full"] is None
    r["kicker"] = "Reference standard and validation · codebook versions 2.0 and 2.1"
    r["version_line"] = (
        f"Version {r['version']} · {when} · gold set locked; protocol version 2.1 validated"
        + (" · draft: whole-frame labeling in progress" if pending else "")
    )
    r["status_note"] = (
        "Version 2 adds the codebook revision, rater A's practice rounds, the final validation of "
        "protocol version 2.1 and the AI labeling. The gold set and its figures are those of version 1."
    )
    r["footer"] = (
        "Revision of the temporal institutional network analysis of AI research in diabetes: "
        "reference standard and validation of the domain labels."
    )
    lock = v["gold_lock"]
    r["gold_heading"] = f"Gold set as locked ({central(lock['locked_at'])})"
    r["review_status"] = (
        "not done; the senior author agreed to lock the gold set without it "
        f"(e-mail of {datetime.fromisoformat(lock['locked_at']).astimezone(CENTRAL):%-d %b %Y})"
    )
    # timeline: the v2.0 labels of the gold units, then the validation events
    tl = [
        (
            "AI labels of the gold units, protocol version 2.0 (two Sonnet passes, Opus adjudication)"
            if k == FULL_RUN_LABEL
            else k,
            s,
        )
        for k, s in r["timeline"]
        if k != "Third review"
    ]
    rr = v["rounds"]
    events = [
        (lock["locked_at"], "Gold set locked, third review waived by the senior author", None),
        (v["first"]["scored_at"], "First test scored (AI version 2.0 vs gold)", None),
        (v["fresh_drawn_at"], "Practice sample of 1,000 units drawn", None),
        (v["labeling"]["frozen_at"], "Codebook version 2.1 frozen", None),
        (v["rounds"][0]["scored_at"], "Round 1 scored (planned as the final test)", None),
        (v["retest_decided_at"], "Round 2 decided, with the same gate", None),
        (v["rounds"][1]["scored_at"], "Round 2 scored", None),
        (
            v["final_decided_at"],
            "Both rounds made practice and the final validation set added (committed before "
            "round 2 was scored)",
            None,
        ),
        (
            rr[0]["rated"][0],
            "Practice round 1 labeled by rater A",
            f"{central(rr[0]['rated'][0])} to {central(rr[0]['rated'][1])}",
        ),
        (
            rr[1]["rated"][0],
            "Practice round 2 labeled by rater A",
            f"{central(rr[1]['rated'][0])} to {central(rr[1]['rated'][1])}",
        ),
        (v["final_draw"]["drawn_at"], "Final validation set drawn", None),
        (
            v["final_rated"][0],
            "Final validation labeled by rater A",
            f"{central(v['final_rated'][0])} to {central(v['final_rated'][1])}",
        ),
        (v["final"]["scored_at"], "Final validation scored", None),
    ]
    for key, label in (
        ("run_fresh", "AI labeling of the practice sample finished (version 2.1)"),
        ("run_final", "AI labeling of the final validation set finished (version 2.1)"),
        ("run_full", "Whole frame labeled with protocol version 2.1"),
    ):
        if v[key] is not None and v[key]["generated"]:
            events.append((v[key]["generated"], label, None))
    events.sort(key=lambda e: datetime.fromisoformat(e[0].replace("Z", "+00:00")))
    tl += [(label, shown or central(ts)) for ts, label, shown in events]
    r["timeline"] = tl
    # deviations
    dev = []
    for d in r["deviations"]:
        if d.startswith(FULL_RUN_DEVIATION):
            dev.append(
                "At rater A's decision as first author, the AI labeled the 254 gold units under protocol "
                "version 2.0 before the gold set was locked, finishing as the rating began; the plan put "
                "rating and lock first. The raters were asked not to open those labels before the lock, "
                "and no rater-versus-AI figure was computed before it."
            )
        elif d.startswith("Third review of the settled decisions"):
            dev.append(
                "The third review of the settled decisions was not done: the senior author agreed to lock "
                "the gold set without it, keeping both raters' original labels and reporting agreement "
                "before and after the raters' talk separately."
            )
        else:
            dev.append(d)
    fr = rr[0]["agreement"]
    fin_k = v["final"]["random"]["kappa"]
    dev += [
        "The plan held the gold set out of prompt tuning, and the rule agreed with the senior author for "
        "a missed gate was to revise on the enriched units only. After the first test, the first author "
        "revised the codebook on all 254 gold units, the random ones included, so agreement with the "
        "gold set no longer validates version 2.1; it was validated on new units instead.",
        "The gate agreed for the first test required both at least 90 of 100 and κ at least 0.85. The "
        "later gates required at least 90 of 100 and reported κ against 0.85. The final validation's κ "
        f"({k2(fin_k)}) would also have met the original gate.",
        f"Round 1 was planned as the final test of version 2.1 (at least 90 of 100). After it ({fr['agree']} "
        f"of {fr['n']}), rater A decided on a second round with the same gate ({central(v['retest_decided_at'])}). "
        "After labeling it and before it was scored, rater A made both rounds practice and added the "
        f"final validation set drawn like the gold set (committed {central(v['final_decided_at'])}).",
        "Between the rounds, rater A saw round 1's disagreements with the AI's codes, the rules behind "
        "them and a blind AI reading of them. The only rater of the final validation had thus studied "
        "where the AI and the rater disagreed before rating it, which limits how independent the human "
        "labels are of the AI's reading of the rules.",
        "The practice rounds and the final validation were labeled by one rater, rater A (the first "
        "author), with no second rater.",
        "The decisions after the first test (revision on all gold units, the later gates, the practice "
        "rounds and the final validation) were the first author's; the senior author had not reviewed "
        "them when this version was made.",
    ]
    r["deviations"] = dev
    # inputs and tables
    r["inputs"].update({p: {"sha256": s, "git": git_state(p)} for p, s in v["inputs"].items()})
    for p in ("scripts/revision/l7_record_v2.py", "scripts/revision/l7_first_test_themes.py"):
        r["inputs"][p] = {"sha256": sha(ROOT / p), "git": git_state(p)}
    ch = v["changes"]
    group_of = {n: g for g, ns in v["groups"].items() for n in ns}
    titles = {t["key"]: t["title"] for t in v["themes"]["themes"]}
    csvs["data/codebook_changes.csv"] = (
        pd.DataFrame(
            [
                {
                    "change": f"C{n}",
                    "where": ch[n]["where"],
                    "round": ch[n]["round"],
                    "pattern": titles.get(group_of[n], "How any text is read"),
                    "now_reads": ch[n]["change"],
                }
                for n in sorted(ch)
            ]
        ),
        "The codebook changes from version 2.0 to version 2.1, with the pattern each answers",
    )
    csvs["data/first_test_patterns.csv"] = (
        pd.DataFrame(
            [
                {k: t[k] for k in ("key", "title", "random", "enriched", "convention")}
                for t in v["themes"]["themes"]
            ]
        ),
        "The nine disagreement patterns of the first test (a unit can be in more than one)",
    )
    csvs["data/final_validation_by_code.csv"] = (
        pd.DataFrame(v["final_by_code"]),
        "Final validation: agreement by code, AI (version 2.1) vs rater A",
    )


# An absolute path in a home folder (as scripts/release/export_public.py HOME_PATH): the folder's
# name is the user's, a personal name on the record (fault of 28 Nov 2026: runs.log gave a stage
# folder as an absolute path).
HOME_PATH = re.compile(
    r"(?<![\w.-])/(?:Users|home)/(?!(?:someone|user|runner|example)/)[A-Za-z0-9._-]+/"
)


def check_outputs(out: Path) -> None:
    """Stop if any file of the record holds an e-mail address, a rater's name or a path in a
    home folder."""
    for p in sorted(out.rglob("*")):
        if p.is_file() and p.suffix in (".html", ".csv", ".json", ".txt"):
            t = p.read_text(encoding="utf-8")
            if EMAIL.search(t):
                sys.exit(f"{p.name} holds an e-mail address. Stopping.")
            if NAMES.search(t):
                sys.exit(f"{p.name} holds a rater's name. Stopping.")
            if HOME_PATH.search(t):
                sys.exit(f"{p.name} holds a path in a home folder. Stopping.")


def write(r: dict, csvs: dict, out: Path, zip_path: Path, artifact_path: Path) -> None:
    de.require_scrub_names()  # a record is never written without the names it must refuse
    if out.exists():
        sys.exit(f"{out} exists: a record version is written once. Use a new --version.")
    (out / "data").mkdir(parents=True)
    r["files"] = {}
    for name, (df, what) in csvs.items():
        df.to_csv(out / name, index=False)
        r["files"][name] = {"what": what, "sha256": sha(out / name)}
    parts = {
        "overview": front(r),
        "cleaning": cleaning(r),
        "rater-a": rater_section(r, "A"),
        "rater-b": rater_section(r, "B"),
        "settlement": settlement_section(r),
        "codebook": codebook_section(r),
        "files": files_section(r),
    }
    if r.get("v2"):
        rv, h = load("l7_record_v2"), helpers(r)
        parts |= {
            "revision": rv.revision_section(h, r["v2"]),
            "practice": rv.practice_section(h, r["v2"]),
            "validation": rv.validation_section(h, r["v2"]),
            "labeling": rv.labeling_section(h, r["v2"]),
            "codebook21": rv.codebook21_section(h, r["codebook21"], r["rules21"]),
        }
    if r.get("v3"):
        parts |= load("l7_record_v3").sections(helpers(r), r)
    if r.get("v5"):
        parts = load("l7_record_v5").sections(helpers(r), r, parts)
    for name in pages_nav(r)[0]:
        (out / name).write_text(page(r, name, parts, standalone=True), encoding="utf-8")
    slim = {
        k: v
        for k, v in r.items()
        if k not in ("gold_rows", "codebook", "rules", "codebook21", "rules21")
    }
    slim["cleaning"] = {k: v for k, v in r["cleaning"].items() if k != "rows"}
    (out / "record.json").write_text(json.dumps(slim, indent=2, default=str) + "\n")
    check_outputs(out)
    artifact_path.write_text(
        page(r, "gold_standard_record.html", parts, standalone=False), encoding="utf-8"
    )
    lines = [f"{sha(p)}  {p.relative_to(out)}" for p in sorted(out.rglob("*")) if p.is_file()]
    (out / "MANIFEST.txt").write_text("\n".join(lines) + "\n")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(out.rglob("*")):
            if p.is_file():
                z.write(p, Path(out.name) / p.relative_to(out))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--version", type=int, required=True)
    ap.add_argument(
        "--out",
        type=Path,
        help="folder for the record (default outputs_v2/l7_gold/record_v<version>)",
    )
    ap.add_argument(
        "--preview",
        action="store_true",
        help="a draft into --out, allowed before the whole-frame run has a report",
    )
    args = ap.parse_args()
    if args.preview and not args.out:
        sys.exit("--preview needs --out (a draft never goes to the record's own folder).")
    out = args.out or OUT / f"record_v{args.version}"
    r, csvs = build(args.version, preview=args.preview)
    write(r, csvs, out, out.with_suffix(".zip"), out.parent / f"{out.name}_artifact.html")
    print(
        json.dumps(
            {
                "out": str(out),
                "agreement": [
                    {k: d[k] for k in ("label", "agree", "n", "pct", "ci", "kappa", "kappa_ci")}
                    for d in r["agreement_display"]
                ],
                "settlement": r["settlement"],
                "review": r["review_status"],
                "provenance": r["provenance"],
            },
            indent=1,
        )
    )


if __name__ == "__main__":
    main()
