"""Diagnostics behind Draft 2 of the revision plan (23 November 2026).

Read only. Two checks:

A2. How the submitted periods were set: the count-balanced dynamic program in
    ai_diabetology.config.build_balanced_periods, run on 1988-2025 (six periods) and on the
    primary window 2016-2025 (five periods), plus the log-linear growth of annual output.
L2. What string cleaning could lose: identifier tags and e-mail addresses in the strings,
    strings holding several affiliations, and whether cutting from "Electronic address:" to
    the end of the string drops any words that a token-by-token rule would keep.

Inputs: data/processed/publications.parquet, data/llm/inputs/unique_affiliations.parquet.
Outputs: outputs_v2/plan_draft2_checks/.

Usage: python scripts/revision/plan_draft2_checks.py [project_root]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

EMAIL = r"\S+@\S+"


def period_check(root: Path, out_dir: Path) -> list[str]:
    sys.path.insert(0, str(root / "src"))
    from ai_diabetology.config import build_balanced_periods

    years = pd.read_parquet(
        root / "data/processed/publications.parquet", columns=["publication_year"]
    )
    years = years["publication_year"].dropna().astype(int)
    lines = []
    rows = []
    for label, sub, n_bins, lo in [
        ("1988-2025", years, 6, 1946),
        ("2016-2025", years[years >= 2016], 5, 2016),
    ]:
        periods = build_balanced_periods(sub, n_bins, min_year=lo, max_year=2025)
        for p in periods:
            n = int(((sub >= p.start_year) & (sub <= p.end_year)).sum())
            rows.append({"window": label, "n_bins": n_bins, "period": p.label, "publications": n})
        lines.append(f"{label}, {n_bins} periods: " + ", ".join(p.label for p in periods))
    pd.DataFrame(rows).to_csv(out_dir / "balanced_periods.csv", index=False)

    annual = years[(years >= 2016) & (years <= 2025)].value_counts().sort_index()
    x = annual.index.to_numpy() - 2016
    y = np.log(annual.to_numpy())
    slope, intercept = np.polyfit(x, y, 1)
    resid = y - (slope * x + intercept)
    se = np.sqrt((resid @ resid) / (len(x) - 2) / ((x - x.mean()) @ (x - x.mean())))
    t975 = 2.306  # t distribution, 8 degrees of freedom
    lo, hi = slope - t975 * se, slope + t975 * se
    growth = pd.DataFrame(
        {
            "metric": [
                "annual_growth",
                "annual_growth_ci_low",
                "annual_growth_ci_high",
                "doubling_years",
            ],
            "value": [np.exp(slope) - 1, np.exp(lo) - 1, np.exp(hi) - 1, np.log(2) / slope],
        }
    )
    growth.to_csv(out_dir / "annual_growth_2016_2025.csv", index=False, float_format="%.4f")
    annual.rename("publications").to_csv(
        out_dir / "annual_output_2016_2025.csv", index_label="year"
    )
    lines.append(
        f"log-linear growth 2016-2025: {np.exp(slope) - 1:.1%} a year "
        f"(95% CI {np.exp(lo) - 1:.1%} to {np.exp(hi) - 1:.1%}); "
        f"doubling time {np.log(2) / slope:.1f} years"
    )
    return lines


def cleaning_check(root: Path, out_dir: Path) -> list[str]:
    strings = pd.read_parquet(
        root / "data/llm/inputs/unique_affiliations.parquet", columns=["affiliation_text"]
    )
    s = strings["affiliation_text"]

    def words_token_rule(text: str) -> list[str]:
        text = re.sub(EMAIL, " ", text)
        text = re.sub(r"(?i)\b(electronic address|e-?mail)\s*:", " ", text)
        return re.findall(r"[A-Za-z]{3,}", text)

    def words_cut_rule(text: str) -> list[str]:
        text = re.sub(r"(?i)(electronic address|e-mail|email)\s*:.*$", "", text)
        text = re.sub(EMAIL, " ", text)
        return re.findall(r"[A-Za-z]{3,}", text)

    with_email = s[s.str.contains("@", regex=False)]
    lost = [t for t in with_email if len(words_token_rule(t)) > len(words_cut_rule(t))]
    counts = {
        "strings": len(s),
        "with_email_address": len(with_email),
        "cut_rule_drops_words": len(lost),
        "with_ROR_tag": int(s.str.contains("ROR:", regex=False).sum()),
        "with_GRID_tag": int(s.str.contains("GRID:", regex=False).sum()),
        "with_ISNI_tag": int(s.str.contains("ISNI:", regex=False).sum()),
        "with_RINGGOLD_tag": int(s.str.contains("ringgold", case=False).sum()),
        "with_html_entity": int(s.str.contains(r"&[a-z]+;|&#\d+;", regex=True).sum()),
        "with_semicolon": int(s.str.contains(";", regex=False).sum()),
    }
    pd.Series(counts, name="count").to_csv(out_dir / "cleaning_check.csv", index_label="item")
    pd.Series(lost, name="affiliation_text").to_csv(out_dir / "cut_rule_word_loss.csv", index=False)
    return [f"{k}: {v:,}" for k, v in counts.items()]


def main(root: Path) -> None:
    out_dir = root / "outputs_v2" / "plan_draft2_checks"
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = period_check(root, out_dir) + cleaning_check(root, out_dir)
    (out_dir / "summary.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve())
