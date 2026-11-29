"""s12, the corresponding-author check on the e-mail proxy's covered subset
(scripts/revision/s12_corresponding_author.py). A small synthetic world with hand-computed
answers: one e-mail country gives the proxy, e-mail-bearing units in two countries give none,
no e-mail string gives none, and an e-mail string whose unit has no resolved country gives none.
Nothing here reads the label tables or writes under the project.
"""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_diabetology.analysis_v2_1 import GuardError

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "s12_corresponding_author", ROOT / "scripts/revision/s12_corresponding_author.py"
)
s12 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s12)

PRIMARY = (2020, 2021)
REPORTED = ["US", "CN"]

# pmid, year, [(string_id, unit_id)]; e-mail-bearing strings are listed in EMAIL
PUBS = [
    (1, 2020, [("sA", "uUS1"), ("sB", "uGB1")]),  # one e-mail country: the proxy is US
    (2, 2020, [("sC", "uUS2"), ("sD", "uCN1")]),  # e-mails in two countries: no proxy
    (3, 2020, [("sE", "uCN1")]),  # no e-mail string: no proxy
    (4, 2020, [("sF", "uX"), ("sG", "uGB1")]),  # the e-mail unit has no country: no proxy
    (5, 2021, [("sH", "uCN1")]),  # one e-mail country: the proxy is CN
]
EMAIL = {
    "sA": "email",
    "sC": "email_intro",
    "sD": "email",
    "sF": "email",
    "sH": "email",
    "sZ": "email",
}  # sZ: an e-mail printed as its own entry, no unit
COUNTRY = {"uUS1": "US", "uUS2": "US", "uCN1": "CN", "uGB1": "GB", "uX": None}


def world():
    cohort = pd.DataFrame(
        [
            {
                "pmid": pmid,
                "year": year,
                "in_publication_series": True,
                "in_network_series": True,
                "is_meeting_abstract": False,
                "n_raw_strings": len(links),
            }
            for pmid, year, links in PUBS
        ]
    )
    occ = pd.DataFrame(
        [
            {"pmid": str(pmid), "string_id": s, "unit_id": u}
            for pmid, _, links in PUBS
            for s, u in links
        ]
    )
    string_units = pd.concat(
        [
            occ[["string_id", "unit_id"]].drop_duplicates(),
            pd.DataFrame([{"string_id": "sZ", "unit_id": None}]),
        ],
        ignore_index=True,
    )
    removals = pd.DataFrame(
        [{"string_id": s, "rule": r} for s, r in EMAIL.items()]
        + [{"string_id": "sA", "rule": "email_intro"}, {"string_id": "sB", "rule": "ror_tag"}]
    )
    unit_country = pd.DataFrame(
        [
            {"unit_id": u, "country_code": c, "status": "resolved" if c else "none"}
            for u, c in COUNTRY.items()
        ]
    )
    periods = pd.DataFrame(
        [
            {"period": "2020", "start_year": 2020, "end_year": 2020},
            {"period": "2021", "start_year": 2021, "end_year": 2021},
        ]
    )
    return cohort, occ, string_units, removals, unit_country, periods


def run():
    cohort, occ, su, rem, uc, periods = world()
    return s12.run_s12(cohort, occ, su, rem, uc, periods, REPORTED, PRIMARY, PRIMARY)


def test_one_email_country_gives_the_proxy_two_or_none_give_none():
    _, p = run()
    p = p.set_index("pmid")
    assert p.loc[1, "proxy_country"] == "US" and p.loc[1, "reason"] == "one_country"
    assert pd.isna(p.loc[2, "proxy_country"]) and p.loc[2, "reason"] == "several"
    assert pd.isna(p.loc[3, "proxy_country"]) and p.loc[3, "reason"] == "no_email"
    assert pd.isna(p.loc[4, "proxy_country"]) and p.loc[4, "reason"] == "none_resolved"
    assert p.loc[5, "proxy_country"] == "CN"
    assert p["covered"].tolist() == [True, False, False, False, True]
    assert p.loc[1, "proxy_region"] == "AMRO" and p.loc[5, "proxy_region"] == "WPRO"


def test_coverage_by_year_and_pooled_with_wilson_intervals():
    out, _ = run()
    cov = out["coverage_by_year.csv"].set_index(["series", "family", "window"])
    y2020 = cov.loc[("network", "year", "2020")]
    assert (y2020["n_publications"], y2020["n_with_proxy"]) == (4, 1)
    assert y2020["coverage"] == pytest.approx(0.25)
    assert (y2020["n_several"], y2020["n_no_email"], y2020["n_none_resolved"]) == (1, 1, 1)
    assert y2020["n_with_email_string"] == 3
    # multinational 2020: papers 1 (US, GB) and 2 (US, CN); only paper 1 is covered
    assert (y2020["n_multinational"], y2020["n_multinational_with_proxy"]) == (2, 1)
    lo, hi = s12.wilson_clipped(1, 4)
    assert (y2020["coverage_lo"], y2020["coverage_hi"]) == (lo, hi)
    pooled = cov.loc[("publication", "pooled", "2020-2021")]
    assert (pooled["n_publications"], pooled["n_with_proxy"]) == (5, 2)


def test_proxy_shares_beside_whole_and_fractional_shares():
    out, _ = run()
    c = out["country_by_year.csv"]
    c = c.loc[c["series"].eq("network") & c["family"].eq("year") & c["window"].eq("2020")]
    c = c.set_index("country_code")
    # covered: paper 1 only, proxy US
    assert c.loc["US", "n_with_proxy"] == 1 and c.loc["US", "proxy_share"] == 1.0
    assert c.loc["CN", "proxy"] == 0 and c.loc[s12.OTHER, "proxy"] == 0
    # the covered paper lists US and GB (other countries): whole shares 1 and 1, fractional 1/2
    assert c.loc["US", "covered_share_whole"] == 1.0
    assert c.loc[s12.OTHER, "covered_share_fractional"] == pytest.approx(0.5)
    # all resolved papers of 2020: 1 (US, GB), 2 (US, CN), 3 (CN), 4 (GB)
    assert c.loc["US", "n_resolved"] == 4
    assert (c.loc["US", "whole"], c.loc["CN", "whole"], c.loc[s12.OTHER, "whole"]) == (2, 2, 2)
    assert c.loc["US", "share_fractional"] == pytest.approx(1.0 / 4)
    assert c.loc["CN", "share_fractional"] == pytest.approx(1.5 / 4)
    assert c.loc["US", "proxy_minus_share_whole"] == pytest.approx(0.5)
    # coverage among the papers listing a country: US 1 of 2, CN 0 of 2
    assert c.loc["US", "coverage_among_listing"] == pytest.approx(0.5)
    assert c.loc["CN", "coverage_among_listing"] == 0.0
    # the covered paper lists US and GB, and its e-mail is in the US: US 1 of 1, other 0 of 1
    assert c.loc["US", "proxy_given_listing"] == 1.0
    assert c.loc[s12.OTHER, "proxy_given_listing"] == 0.0
    pooled = out["country_by_year.csv"]
    pooled = pooled.loc[pooled["series"].eq("network") & pooled["family"].eq("pooled")]
    shares = pooled.set_index("country_code")["proxy_share"]
    assert shares["US"] == pytest.approx(0.5) and shares["CN"] == pytest.approx(0.5)
    assert shares.sum() == pytest.approx(1.0)


def test_us_series_matches_the_country_rows():
    out, _ = run()
    us = out["us_series.csv"].set_index(["series", "year"])
    r = us.loc[("network", 2020)]
    assert (r["n_publications"], r["n_with_proxy"], r["us_proxy"], r["us_whole"]) == (4, 1, 1, 2)
    assert r["us_coverage_among_listing"] == pytest.approx(0.5)
    r21 = us.loc[("network", 2021)]
    assert (r21["us_proxy"], r21["us_proxy_share"]) == (0, 0.0)
    # a zero share in a year makes the log-linear fit not estimable, never a crash
    g = out["growth"]["network"]
    assert g["proxy_share"]["estimable"] is False


def test_us_share_growth_uses_the_runs_log_linear_fit():
    years = list(range(2016, 2026))
    share = [0.4 * 0.9**i for i in range(10)]
    us = pd.DataFrame(
        {
            "series": "publication",
            "year": years,
            "us_proxy_share": share,
            "us_share_whole": share,
            "us_share_fractional": share,
            "us_covered_share_whole": share,
            "us_proxy": [10 * 2**i for i in range(10)],
            "us_whole": [5] * 10,
        }
    )
    g = s12.growth(us, "publication", (2016, 2025))
    assert g["proxy_share"]["annual_growth"] == pytest.approx(-0.1)
    assert g["proxy_count"]["annual_growth"] == pytest.approx(1.0)
    assert g["whole_count"]["annual_growth"] == pytest.approx(0.0, abs=1e-12)
    assert g["proxy_share"]["series"] == "publication"


def test_covered_against_all_publications():
    out, _ = run()
    c = out["covered_vs_all"]["network"]
    assert c["n"] == {"covered": 2, "not_covered": 3, "all": 5}
    m = c["multinational_share_of_resolved"]
    assert m["covered"]["share"] == pytest.approx(0.5) and m["all"]["share"] == pytest.approx(0.4)
    assert c["coverage_by_country_count"]["multinational_several"] == 1
    assert c["size"]["n_raw_strings"]["covered"]["mean"] == pytest.approx(1.5)
    regions = {r["who_region"]: r for r in c["region_mix"]}
    # AMRO is listed by papers 1 and 2 (one covered); its proxy share is 1 of 2 covered
    assert regions["AMRO"]["n_listing"] == 2
    assert regions["AMRO"]["coverage_among_listing"] == pytest.approx(0.5)
    assert regions["AMRO"]["proxy_share"] == pytest.approx(0.5)
    assert regions["EURO"]["share_fractional_all"] == pytest.approx((0.5 + 1.0) / 5)


def test_email_links_are_checked_against_string_units():
    cohort, occ, su, rem, uc, periods = world()
    links = s12.email_links(occ, su, rem)
    assert links["n_email_strings"] == 6
    assert (links["n_with_a_unit"], links["n_without_a_unit"]) == (5, 1)
    bad = su.loc[~(su["string_id"].eq("sC"))]  # sC's link to uUS2 is missing
    bad = pd.concat([bad, pd.DataFrame([{"string_id": "sC", "unit_id": "uCN1"}])])
    with pytest.raises(GuardError, match="not in string_units"):
        s12.email_links(occ, bad, rem)
    with pytest.raises(GuardError, match="not in string_units"):
        s12.email_links(occ, su.loc[su["string_id"].ne("sZ")], rem)


def test_the_run_check_refuses_a_count_that_differs():
    out, _ = run()
    c = out["country_by_year.csv"]
    pub = c.loc[c["series"].eq("publication")]
    by_year = pub.loc[pub["family"].eq("year") & pub["country_code"].ne(s12.OTHER)].rename(
        columns={"start_year": "year"}
    )[["year", "country_code", "n_resolved", "whole", "fractional"]]
    by_window = pub.loc[pub["family"].ne("year")][
        ["family", "window", "country_code", "n_resolved", "whole", "fractional"]
    ]
    us = out["us_series.csv"]
    run_us = us.loc[us["series"].eq("publication")].rename(
        columns={"us_whole": "whole", "us_fractional": "fractional"}
    )[["year", "n_resolved", "whole", "fractional"]]
    checked = s12.check_against_run(c, us, by_year, by_window, run_us)
    assert checked == {"country_by_year": 4, "country_by_window": 9, "us_series": 2}
    wrong = by_year.copy()
    wrong.loc[wrong.index[0], "whole"] += 1
    with pytest.raises(GuardError, match="counts differ"):
        s12.check_against_run(c, us, wrong, by_window, run_us)


def test_the_folder_is_written_once(tmp_path):
    target = tmp_path / "s12"
    hashes = s12.write_once({"a.json": {"x": float("nan"), "y": np.int64(3)}}, target)
    assert set(hashes) == {"a.json"} and (target / "a.json").read_text().count("null") == 1
    with pytest.raises(GuardError, match="written once"):
        s12.write_once({"a.json": {}}, target)
