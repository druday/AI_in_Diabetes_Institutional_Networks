"""A9 geography, the non-network parts of A10, and residual missingness by country and by
institution type (ai_diabetology.geofund_v2_1; spec docs/revision/ANALYSIS_NETWORK_SPEC.md,
section 6.3). Synthetic tables with hand-computed answers, plus fault tests from the real cases
the spec and CLAUDE.md name. Nothing here reads the label tables; the 160 L8 country codes are
written out below (the code list only, which spec section 2 records as looked at).

Requests to the driver and the integrator (spec section 3: a builder does not edit another
module):

- Driver: read the dump zip's bytes and pass read_dump(bytes) as run_geofund's dump. Pass the
  analysis Settings (its primary window is checked) and geofund_settings(cfg).
- Driver: for a10_funding/stratum_measures.csv, pass per_pub (one row per network-series
  publication: pmid, year, stratum, n_institutions, n_units, n_countries, span, has_within,
  has_between; n_countries from publication_countries, stratum from funding_strata; span and
  has_within/has_between empty where the publication is not eligible) and per_inst (window,
  stratum, node_id, partners, strength on each stratum's full network). Without them the file
  is not written.
- Driver: run_geofund writes four files the protocol asks for beyond spec 6.2:
  a9_geography/country_by_window.csv (a9 country_by_period), multiregion_by_window.csv (a9
  collaboration_by_region), multinational_trend.json and a10_funding/grant_reporting_trend.json
  (a8 annual_trend). The overlapping all-types missingness table is inside
  missingness_by_institution_type.csv (column table), so domain_composition/ gains only the two
  files the spec names.
- Integrator: s05's healthcare unit IDs are
  unit_types(institutions, dump).query("healthcare_not_education").unit_id.
- s12 is cut (acceptance.s12_corresponding_author): only corresponding_author_coverage.json is
  written, with runs false.
"""

import copy
import io
import json
import math
import zipfile

import numpy as np
import pandas as pd
import pytest
import yaml

from ai_diabetology import analysis_v2_1 as a
from ai_diabetology import funding_v2, geography
from ai_diabetology import geofund_v2_1 as g
from ai_diabetology.geography_v2 import COUNTRY_NAME

ROOT = __import__("pathlib").Path(__file__).resolve().parents[1]
CFG = yaml.safe_load((ROOT / "config/analysis_v2_1.yaml").read_text())

# The 160 country codes of the L8 final table (unit_country_final.parquet, resolved units).
L8_CODES = (
    "AE AF AM AO AR AT AU AZ BA BB BD BE BF BG BH BJ BN BO BR BW BY CA CD CH CL CM CN CO CR CU "
    "CW CY CZ DE DJ DK DM DO DZ EC EE EG ES ET FI FJ FM FR GA GB GD GE GG GH GI GL GP GR GT GU "
    "HK HR HT HU ID IE IL IN IQ IR IS IT JE JM JO JP KE KH KN KP KR KW KZ LA LB LC LI LK LS LT "
    "LU LV LY MA MD ME MG MK ML MM MN MO MT MU MW MX MY MZ NG NL NO NP NZ OM PA PE PH PK PL PR "
    "PS PT PY QA RE RO RS RU RW SA SC SD SE SG SI SK SL SN SO SY TH TJ TL TN TR TT TW TZ UA UG "
    "US UY UZ VE VN XK YE ZA ZM ZW"
).split()

R1, R2, R3, R4, R5 = "0aaaaaa01", "0bbbbbb02", "0cccccc03", "0dddddd04", "0eeeeee05"


# --------------------------------------------------------------------------------------
# Synthetic world
# --------------------------------------------------------------------------------------


def unit(country=None, kind="none", inst=None, code="V05", candidate=None):
    """A unit: country is an alpha-2 code (resolved), "amb" (ambiguous) or None (none);
    candidate is a code an unresolved unit still carries in country_code."""
    return {"country": country, "kind": kind, "inst": inst, "code": code, "candidate": candidate}


def make(pubs, units):
    """cohort, occ (pmid as text, as unit_occurrences stores it), unit_country, institutions and
    codes from pubs given as dicts: pmid, year, units (unit ids, or (unit_id, string_id)),
    net (default True), pub (default True), ma (default False)."""
    coh, occ = [], []
    for p in pubs:
        net, pub = p.get("net", True), p.get("pub", True)
        coh.append(
            {
                "pmid": p["pmid"],
                "year": p["year"],
                "in_publication_series": pub,
                "in_network_series": net,
                "is_meeting_abstract": p.get("ma", False),
            }
        )
        for i, u in enumerate(p["units"]):
            uid, sid = (u, f"s{p['pmid']}_{i}") if isinstance(u, str) else u
            occ.append({"pmid": str(p["pmid"]), "string_id": sid, "unit_id": uid})
    uc, inst = [], []
    for uid, u in units.items():
        c = u["country"]
        status = "resolved" if c not in (None, "amb") else ("ambiguous" if c == "amb" else "none")
        code = c if status == "resolved" else u["candidate"]
        uc.append({"unit_id": uid, "country_code": code, "status": status})
        inst.append({"unit_id": uid, "institution_id": u["inst"], "id_kind": u["kind"]})
    codes = pd.Series({uid: u["code"] for uid, u in units.items()})
    return (
        pd.DataFrame(coh),
        pd.DataFrame(occ, columns=["pmid", "string_id", "unit_id"]),
        pd.DataFrame(uc),
        pd.DataFrame(inst),
        codes,
    )


def dump(records):
    """A read_dump table from (ror_id, types, country, admin1_code, admin1_name)."""
    return pd.DataFrame(
        [
            {
                "ror_id": r[0],
                "status": "active",
                "types": "|".join(sorted(r[1])),
                "country_code": r[2],
                "admin1_code": r[3],
                "admin1_name": r[4],
                "n_locations": 1,
            }
            for r in records
        ]
    )


def pc_of(pubs, units):
    cohort, occ, uc, _, _ = make(pubs, units)
    return g.publication_countries(occ, uc, cohort)


def row(df, **kw):
    m = pd.Series(True, index=df.index)
    for k, v in kw.items():
        m &= df[k].eq(v)
    (i,) = np.flatnonzero(m.to_numpy())
    return df.iloc[i]


# --------------------------------------------------------------------------------------
# 1. Whole and fractional counting; unresolved publications and their reasons
# --------------------------------------------------------------------------------------

UNITS_1 = {
    "u1": unit("US"),
    "u2": unit("US"),
    "u3": unit("GB"),
    "u4": unit("US"),
    "u5": unit("amb", candidate="FR"),  # an ambiguous unit gives no country, even a candidate
    "u6": unit(None),
    "u7": unit("amb"),
}
PUBS_1 = [
    {"pmid": 1, "year": 2020, "units": ["u1", "u2", "u3", ("u1", "s1_again")]},
    {"pmid": 2, "year": 2020, "units": ["u4", "u5"]},
    {"pmid": 3, "year": 2020, "units": ["u6"]},
    {"pmid": 4, "year": 2020, "units": [], "net": False},  # publication series, no units
    {"pmid": 5, "year": 2020, "units": ["u7"]},
    {"pmid": 6, "year": 2020, "units": ["u5", "u6"]},
]


def test_whole_and_fractional_counting_and_the_unresolved_reasons():
    pc = pc_of(PUBS_1, UNITS_1).set_index("pmid")
    assert pc.loc[1, "countries"] == ("GB", "US") and pc.loc[1, "n_countries"] == 2
    assert pc.loc[1, "n_units"] == 3  # u1 printed twice counts once
    assert pc.loc[2, "countries"] == ("US",)  # the ambiguous unit gives no country
    assert pc.loc[1, "status"] == pc.loc[2, "status"] == "resolved"
    assert pc.loc[3, "status"] == "units_unresolved"
    assert pc.loc[4, "status"] == "no_units"
    assert pc.loc[5, "status"] == "ambiguous_only"
    assert pc.loc[6, "status"] == "units_unresolved"  # ambiguous and none: not ambiguous only

    cy = g.country_by_year(pc.reset_index(), (2020, 2020), n_boot=50)
    us, gb = row(cy, country_code="US"), row(cy, country_code="GB")
    assert us["n_resolved"] == 2 and us["whole"] == 2 and us["fractional"] == pytest.approx(1.5)
    assert us["share_whole"] == 1.0 and us["share_fractional"] == pytest.approx(0.75)
    assert gb["whole"] == 1 and gb["fractional"] == pytest.approx(0.5)
    assert gb["share_whole"] == 0.5 and gb["share_fractional"] == pytest.approx(0.25)
    assert cy["share_fractional"].sum() == pytest.approx(1.0)  # the denominator's purpose
    assert us["who_region"] == "AMRO" and gb["who_region"] == "EURO"

    mn = g.multinational_by_year(pc.reset_index(), (2020, 2020), n_boot=50)
    net = row(mn, series="network")
    assert net["n_resolved"] == 2 and net["n_multinational"] == 1
    assert net["share_multinational"] == 0.5 and net["n_multiregion"] == 1

    un = g.unresolved_by_year(pc.reset_index(), (2020, 2020), (50, 1))
    r = un.iloc[0]
    assert (r["n_publication_series"], r["n_unresolved"]) == (6, 4)
    assert (r["n_no_units"], r["n_units_unresolved"], r["n_ambiguous_only"]) == (1, 2, 1)
    assert r["share_unresolved"] == pytest.approx(4 / 6)
    assert r["share_unresolved_lo"] < 4 / 6 < r["share_unresolved_hi"]


def test_unresolved_publications_are_never_spread_over_regions():
    pc = pc_of(PUBS_1, UNITS_1)
    rw = g.region_by_window(pc, [("period", "2020", 2020, 2020)], n_boot=50)
    res = rw.loc[rw["denominator"].eq("resolved")]
    assert res["fractional"].sum() == pytest.approx(2.0)  # two resolved publications only
    assert res["share_fractional"].sum() == pytest.approx(1.0)
    unres = row(rw, region="unresolved")
    assert unres["whole"] == 4 and unres["share_whole"] == pytest.approx(4 / 6)
    assert row(rw, region="AMRO")["whole"] == 2 and row(rw, region="EURO")["whole"] == 1


def test_taiwan_stays_its_own_country_in_the_country_series():
    units = {"t": unit("TW"), "c": unit("CN"), "h": unit("HK")}
    pc = pc_of([{"pmid": 1, "year": 2020, "units": ["t", "c", "h"]}], units)
    assert pc.loc[0, "countries"] == ("CN", "HK", "TW")
    assert pc.loc[0, "regions"] == ("WPRO",)
    cy = g.country_by_year(pc, (2020, 2020), n_boot=20)
    assert row(cy, country_code="TW")["fractional"] == pytest.approx(1 / 3)


# --------------------------------------------------------------------------------------
# 2. The WHO map
# --------------------------------------------------------------------------------------


@pytest.mark.parametrize("code", ["CZ", "RU", "TR"])
def test_codes_the_submitted_map_sent_to_unknown_are_now_euro(code):
    assert geography.map_country_to_who_region(COUNTRY_NAME[code]) == "Unknown"
    assert g.who_region(code) == "EURO"


@pytest.mark.parametrize(
    "code, region",
    [("TW", "WPRO"), ("HK", "WPRO"), ("MO", "WPRO"), ("GU", "WPRO"), ("PR", "AMRO"),
     ("CW", "AMRO"), ("GP", "AMRO"), ("KP", "SEARO"), ("MD", "EURO"), ("XK", "EURO"),
     ("LI", "EURO"), ("GG", "EURO"), ("GI", "EURO"), ("JE", "EURO"), ("GL", "EURO"),
     ("RE", "EURO")],
)  # fmt: skip
def test_each_hand_set_code(code, region):
    assert g.who_region(code) == region


def test_every_l8_code_gets_a_who_region_and_only_the_19_need_a_hand():
    t = g.who_region_table(L8_CODES)
    assert len(t) == 160 and set(t["who_region"]) <= set(g.WHO_REGIONS)
    by_name = t["basis"].isin(["name_map", "name_map_renamed"])
    assert set(t.loc[~by_name, "alpha2"]) == set(g.WHO_FIXES) and len(g.WHO_FIXES) == 19
    assert set(t["basis"]) <= set(g.REGION_BASES)
    # one label for the Americas: the submitted "PAHO" is recorded, never used as a region
    us = t.set_index("alpha2").loc["US"]
    assert (us["who_region"], us["basis"], us["submitted_label"]) == (
        "AMRO",
        "name_map_renamed",
        "PAHO",
    )
    assert "PAHO" not in set(t["who_region"])
    for code in ("TW", "LI", "XK"):  # not WHO member states: by location
        assert t.set_index("alpha2").loc[code, "basis"] == "by_location"


def test_a_territory_that_follows_its_sovereign_takes_the_sovereigns_region():
    t = g.who_region_table(["GG", "GI", "JE", "GL", "RE"]).set_index("alpha2")
    for _code, r in t.iterrows():
        assert r["basis"] == "territory"
        assert g.who_region(r["sovereign"]) == r["who_region"]


def test_a_territory_hand_fix_that_leaves_its_sovereigns_region_is_refused(monkeypatch):
    monkeypatch.setitem(g.WHO_FIXES, "GG", "AFRO")  # Guernsey follows the United Kingdom
    with pytest.raises(a.GuardError, match="sovereign"):
        g.who_region("GG")


def test_a_code_with_no_reviewed_region_stops_the_run():
    with pytest.raises(a.GuardError, match="reaches no WHO region"):
        g.who_region("AQ")  # Antarctica: a code, no region
    with pytest.raises(a.GuardError, match="not a country code"):
        g.who_region("XX")
    units = {"x": unit("AQ")}
    with pytest.raises(a.GuardError, match="reaches no WHO region"):
        pc_of([{"pmid": 1, "year": 2020, "units": ["x"]}], units)


# --------------------------------------------------------------------------------------
# 3. Leading countries
# --------------------------------------------------------------------------------------


def _single(code, n, start_pmid, year=2020):
    return [{"pmid": start_pmid + i, "year": year, "units": [f"{code}_u"]} for i in range(n)]


def leading_world():
    counts = {"CN": 20, "GB": 19, "DE": 18, "JP": 17, "IN": 16, "KR": 15, "FR": 14, "IT": 13,
              "CA": 12, "AU": 11, "US": 10, "ES": 9}  # fmt: skip
    pubs, pmid = [], 1000
    for code, n in counts.items():
        pubs += _single(code, n, pmid)
        pmid += 100
    pubs += _single("NL", 30, pmid, year=2014)  # outside the pooled window
    units = {f"{c}_u": unit(c) for c in [*counts, "NL"]}
    return pubs, units


def test_leading_countries_are_fixed_on_the_pooled_window_and_the_us_is_reported_at_rank_11():
    pubs, units = leading_world()
    lead = g.leading_countries(pc_of(pubs, units), (2016, 2025), 10, ("US",))
    assert lead["list"] == ["CN", "GB", "DE", "JP", "IN", "KR", "FR", "IT", "CA", "AU"]
    assert lead["ranks"]["US"] == 11 and "US" not in lead["list"]
    assert lead["reported"] == [*lead["list"], "US"]
    assert "NL" not in lead["ranks"]  # its 30 papers are from 2014
    assert lead["whole"]["CN"] == 20 and lead["n_resolved"] == sum(range(9, 21))


def test_a_tie_is_broken_by_fractional_count_then_by_code():
    units = {c: unit(c) for c in ("SE", "NL", "BE", "AT", "ZA")}
    pubs = [{"pmid": i, "year": 2020, "units": ["SE"]} for i in range(1, 4)]
    pubs += [{"pmid": i, "year": 2020, "units": ["NL", "ZA"]} for i in range(10, 13)]
    pubs += [{"pmid": i, "year": 2021, "units": ["BE"]} for i in range(20, 22)]
    pubs += [{"pmid": i, "year": 2021, "units": ["AT"]} for i in range(30, 32)]
    lead = g.leading_countries(pc_of(pubs, units), (2016, 2025), 5)
    # SE, NL and ZA are 3 each by whole counting; SE is 3.0 fractional, NL and ZA 1.5 each, so SE
    # leads although NL comes first by code; NL and ZA tie on both and go by code; so do AT, BE.
    assert lead["list"] == ["SE", "NL", "ZA", "AT", "BE"]


# --------------------------------------------------------------------------------------
# 4. States or provinces
# --------------------------------------------------------------------------------------

UNITS_4 = {
    "u1": unit("US", "ror", R1),  # record in California, L8 US
    "u2": unit("US", "local", "LOC-0001"),
    "u3": unit("US", "ror", R2),  # record in England: country differs
    "u4": unit("US"),  # not identifiable
    "u5": unit("amb", "ror", R1),
    "u6": unit("US", "ror", R3),  # record with no subdivision
}
DUMP_4 = dump(
    [
        (R1, ["education"], "US", "CA", "California"),
        (R2, ["healthcare"], "GB", "ENG", "England"),
        (R3, ["company"], "US", "", ""),
    ]
)


def test_admin1_from_the_ror_record_only_when_its_country_is_the_units():
    _, _, uc, inst, _ = make([], UNITS_4)
    ad = g.unit_admin1(inst, DUMP_4, uc).set_index("unit_id")
    assert tuple(ad.loc["u1", ["admin1_code", "admin1_name", "basis"]]) == (
        "CA",
        "California",
        "ror",
    )
    assert ad.loc["u2", "basis"] == "not_recorded" and ad.loc["u2", "admin1_code"] == ""
    assert ad.loc["u3", "basis"] == "country_differs" and ad.loc["u3", "admin1_code"] == ""
    assert ad.loc["u4", "basis"] == "not_recorded"
    assert ad.loc["u5", "basis"] == "country_differs"
    assert ad.loc["u5", "detail"] == "unit_country_not_resolved"
    assert ad.loc["u6", "basis"] == "not_recorded"
    assert ad.loc["u6", "detail"] == "no_subdivision_in_record"
    assert set(ad["basis"]) <= set(g.ADMIN1_BASES)


def test_admin1_tables_count_states_and_coverage():
    pubs = [
        {"pmid": 1, "year": 2020, "units": ["u1"]},
        {"pmid": 2, "year": 2020, "units": ["u2"]},
        {"pmid": 3, "year": 2020, "units": ["u3", "u6"]},
    ]
    cohort, occ, uc, inst, _ = make(pubs, UNITS_4)
    pc = g.publication_countries(occ, uc, cohort)
    ad = g.unit_admin1(inst, DUMP_4, uc)
    by, cov = g.admin1_tables(occ, ad, pc, ["US"], [("pooled", "2016-2025", 2016, 2025)])
    c = cov.iloc[0]
    assert (c["n_publications"], c["n_with_ror_unit_in_country"], c["n_with_admin1"]) == (3, 2, 1)
    assert c["coverage"] == pytest.approx(1 / 3)
    ca = row(by, admin1_code="CA")
    assert ca["whole"] == 1 and ca["share_within_country"] == 1.0
    assert ca["share_of_country_publications"] == pytest.approx(1 / 3)
    assert row(by, admin1_name="not recorded")["whole"] == 2


# --------------------------------------------------------------------------------------
# 5. Healthcare types and the one type per unit
# --------------------------------------------------------------------------------------


def test_healthcare_not_education_and_the_type_order():
    units = {
        "h": unit("US", "ror", R1),
        "he": unit("US", "ror", R2),
        "e": unit("US", "ror", R3),
        "fh": unit("US", "ror", R4),
        "cf": unit("US", "ror", R5),
        "l": unit("US", "local", "LOC-0001"),
        "n": unit("US"),
    }
    d = dump(
        [
            (R1, ["healthcare"], "US", "", ""),
            (R2, ["healthcare", "education"], "US", "", ""),
            (R3, ["education"], "US", "", ""),
            (R4, ["funder", "healthcare"], "US", "", ""),
            (R5, ["company", "funder"], "US", "", ""),
        ]
    )
    _, _, _, inst, _ = make([], units)
    t = g.unit_types(inst, d).set_index("unit_id")
    hne = t["healthcare_not_education"]
    assert hne.to_dict() == {
        "h": True,
        "he": False,
        "e": False,
        "fh": True,
        "cf": False,
        "l": False,
        "n": False,
    }
    assert t.loc["he", "primary_type"] == "education"  # education before healthcare
    assert t.loc["fh", "primary_type"] == "healthcare"  # funder last
    assert t.loc["cf", "primary_type"] == "company"
    assert t.loc["l", "primary_type"] == "local ID" and t.loc["n", "primary_type"] == (
        "not identifiable"
    )
    assert t.loc["l", "types"] == "" and t.loc["n", "types"] == ""
    bad = dump([(R1, ["hospital"], "US", "", "")])
    with pytest.raises(a.GuardError, match="type order"):
        g.unit_types(inst.iloc[:1], bad)


# --------------------------------------------------------------------------------------
# 6. The corresponding-author proxy
# --------------------------------------------------------------------------------------

UNITS_6 = {
    "u1": unit("CN"),
    "u2": unit("US"),
    "u3": unit("GB"),
    "u4": unit("US"),
    "u5": unit("amb"),
}


def proxy_world():
    pubs = [
        {"pmid": 1, "year": 2020, "units": [("u1", "s1")]},
        {"pmid": 2, "year": 2020, "units": [("u2", "s2"), ("u3", "s3")]},
        {"pmid": 3, "year": 2020, "units": [("u4", "s4")]},
        # the string with ("s5") and without ("s6") its e-mail suffix: one unit, u1
        {"pmid": 4, "year": 2021, "units": [("u1", "s5"), ("u1", "s6"), ("u4", "s4")]},
        {"pmid": 5, "year": 2021, "units": [("u1", "s6")]},
        {"pmid": 6, "year": 2021, "units": [("u5", "s7")]},
    ]
    removals = pd.DataFrame(
        [
            {"string_id": "s1", "rule": "email"},
            {"string_id": "s1", "rule": "email_intro"},  # one string, counted once
            {"string_id": "s2", "rule": "email"},
            {"string_id": "s3", "rule": "email"},
            {"string_id": "s4", "rule": "ror_tag"},
            {"string_id": "s5", "rule": "email"},
            {"string_id": "s7", "rule": "email"},
        ]
    )
    return make(pubs, UNITS_6), removals


def test_corresponding_author_proxy_and_its_coverage():
    (cohort, occ, uc, _, _), rem = proxy_world()
    proxy = g.corresponding_proxy(occ, rem, uc, cohort).set_index("pmid")
    assert proxy.loc[1, "proxy_country"] == "CN" and proxy.loc[1, "reason"] == "one_country"
    assert proxy.loc[1, "n_email_strings"] == 1
    assert pd.isna(proxy.loc[2, "proxy_country"]) and proxy.loc[2, "reason"] == "several"
    assert pd.isna(proxy.loc[3, "proxy_country"]) and proxy.loc[3, "reason"] == "no_email"
    assert proxy.loc[6, "reason"] == "none_resolved"
    first_three = cohort.loc[cohort["pmid"].le(3)]
    cov = g.corresponding_coverage(proxy.reset_index(), first_three, (2016, 2025), 0.8)
    assert (cov["n"], cov["n_with_proxy"]) == (3, 1)
    assert cov["coverage"] == pytest.approx(1 / 3)
    assert cov["counts_by_reason"] == {
        "one_country": 1,
        "several": 1,
        "none_resolved": 0,
        "no_email": 1,
    }
    assert cov["runs"] is False and cov["meets_threshold"] is False


def test_an_email_belongs_to_the_string_on_that_paper_never_to_the_unit():
    # u1 is printed with its e-mail suffix on paper 4 (s5) and without it on papers 4 and 5 (s6):
    # one unit. Paper 4 has one e-mail string and the proxy CN; paper 5 has no e-mail at all,
    # though its unit carries an e-mail elsewhere.
    (cohort, occ, uc, _, _), rem = proxy_world()
    proxy = g.corresponding_proxy(occ, rem, uc, cohort).set_index("pmid")
    assert proxy.loc[4, "n_email_strings"] == 1 and proxy.loc[4, "proxy_country"] == "CN"
    assert proxy.loc[5, "reason"] == "no_email" and proxy.loc[5, "n_email_strings"] == 0


def test_s12_is_not_run_even_when_coverage_meets_the_threshold():
    (cohort, occ, uc, _, _), rem = proxy_world()
    proxy = g.corresponding_proxy(occ, rem, uc, cohort)
    one = cohort.loc[cohort["pmid"].eq(1)]
    cov = g.corresponding_coverage(proxy, one, (2016, 2025), 0.8)
    assert cov["coverage"] == 1.0 and cov["meets_threshold"] is True and cov["runs"] is False
    assert "lean-path cut" in cov["s12"]


def test_an_unknown_removal_rule_is_refused():
    (cohort, occ, uc, _, _), rem = proxy_world()
    rem = pd.concat([rem, pd.DataFrame([{"string_id": "s9", "rule": "mail"}])])
    with pytest.raises(a.GuardError, match="rules"):
        g.corresponding_proxy(occ, rem, uc, cohort)


# --------------------------------------------------------------------------------------
# 7. Funding labels
# --------------------------------------------------------------------------------------


def funding_world():
    cohort = pd.DataFrame(
        [
            {"pmid": p, "year": y, "in_publication_series": True, "in_network_series": net,
             "is_meeting_abstract": ma}
            for p, y, net, ma in [(1, 2020, True, False), (2, 2020, True, False),
                                  (3, 2020, True, False), (4, 2020, True, False),
                                  (5, 2016, False, True)]
        ]
    )  # fmt: skip
    funding = pd.DataFrame(
        [
            (1, "US federal", "US federal only", 1),
            (2, "US federal", "US federal and other grants", 3),
            (3, "non-US or international", "non-US or international", 2),
            (4, "no grant recorded in PubMed", "no grant recorded in PubMed", 0),
            (5, "no grant recorded in PubMed", "no grant recorded in PubMed", 0),
        ],
        columns=["pmid", "category", "category_detail", "n_grants"],
    )
    return cohort, funding


def test_funding_labels_pass_through_verbatim():
    assert g.FUNDING_STRATA == funding_v2.CATEGORIES
    cohort, funding = funding_world()
    s = g.funding_strata(funding, cohort)
    assert s.to_dict() == {
        1: "US federal",
        2: "US federal",  # US federal and other grants is US federal
        3: "non-US or international",
        4: "no grant recorded in PubMed",
        5: "no grant recorded in PubMed",
    }


@pytest.mark.parametrize(
    "label", ["No grant recorded in PubMed", "no grant", "unfunded", "US Federal"]
)
def test_any_other_funding_label_is_refused(label):
    cohort, funding = funding_world()
    funding.loc[3, "category"] = label
    with pytest.raises(a.GuardError, match="verbatim"):
        g.funding_strata(funding, cohort)


def test_funding_pmids_must_be_the_cohorts():
    cohort, funding = funding_world()
    extra = pd.concat([funding, funding.iloc[[0]].assign(pmid=99)])
    with pytest.raises(a.GuardError, match="not in the cohort"):
        g.funding_strata(extra, cohort)
    with pytest.raises(a.GuardError, match="no funding row"):
        g.funding_strata(funding.iloc[:-1], cohort)


def test_a_detail_that_disagrees_with_its_category_is_refused():
    cohort, funding = funding_world()
    funding.loc[2, "category_detail"] = "US federal only"  # a non-US publication
    with pytest.raises(a.GuardError, match="category_detail"):
        g.funding_strata(funding, cohort)
    cohort, funding = funding_world()
    funding.loc[3, "n_grants"] = 2  # "no grant recorded" with grants
    with pytest.raises(a.GuardError, match="grant count"):
        g.funding_strata(funding, cohort)


def test_strata_by_year_with_the_us_federal_split_and_the_label_kept_verbatim():
    cohort, funding = funding_world()
    sy = g.strata_by_year(funding, cohort, n_boot=50, window=(2020, 2020))
    pub = sy.loc[sy["series"].eq("publication")]
    assert row(pub, stratum="US federal")["share"] == 0.5
    assert row(pub, stratum="non-US or international")["share"] == 0.25
    none = row(pub, stratum="no grant recorded in PubMed")
    assert none["share"] == 0.25 and none["n_series"] == 4
    assert row(pub, stratum="US federal only")["level"] == "detail"
    assert row(pub, stratum="US federal and other grants")["share"] == 0.25
    assert set(sy.loc[sy["level"].eq("category"), "stratum"]) == set(g.FUNDING_STRATA)

    pc = pd.DataFrame(
        {
            "pmid": [1, 2, 3, 4, 5],
            "year": [2020, 2020, 2020, 2020, 2016],
            "in_publication_series": True,
            "in_network_series": [True, True, True, True, False],
            "countries": [("US",), ("US", "GB"), ("GB",), (), ("US",)],
            "status": ["resolved", "resolved", "resolved", "units_unresolved", "resolved"],
        }
    )
    by_year, by_country = g.grant_reporting(
        funding, pc, cohort, ["US"], n_boot=50, window=(2016, 2020)
    )
    y20 = row(by_year, year=2020)
    assert (y20["n"], y20["n_with_grant"], y20["share"]) == (4, 3, 0.75)
    y16 = row(by_year, year=2016)
    assert (y16["n_meeting_abstracts"], y16["n_with_grant"]) == (1, 0)
    us = row(by_country, country_code="US")
    assert (us["n"], us["n_with_grant"]) == (3, 2)  # pmids 1, 2 (grants) and 5 (none)
    assert row(by_country, country_code="other countries")["n_with_grant"] == 2  # GB: 2, 3
    assert row(by_country, country_code="no country")["n"] == 1
    assert row(by_country, country_code="all")["n"] == 5


# --------------------------------------------------------------------------------------
# 8. Medians beside means
# --------------------------------------------------------------------------------------


def per_tables():
    measures = {m: [1, 1, 1, 1, 1, 1] for m in g.PUBLICATION_MEASURES}
    measures["n_units"] = [2, 2, 2, 2, 12, 5]
    measures["span"] = [2, 3, np.nan, 2, 6, 1]
    measures["has_within"] = [True, False, True, True, False, None]
    per_pub = pd.DataFrame(
        {
            "pmid": [1, 2, 3, 4, 5, 6],
            "year": [2020] * 6,
            "stratum": ["US federal"] * 5 + ["non-US or international"],
            **measures,
        }
    )
    per_inst = pd.DataFrame(
        {
            "window": "2016-2025",
            "stratum": ["US federal"] * 3 + ["no grant recorded in PubMed"],
            "node_id": ["A", "B", "C", "A"],
            "partners": [0, 2, 10, 1],
            "strength": [0.0, 1.5, 4.0, 1.0],
        }
    )
    return per_pub, per_inst


def test_medians_beside_means_with_bootstrap_bounds_and_empty_bounds_for_one_publication():
    per_pub, per_inst = per_tables()
    sm = g.stratum_measures(per_pub, per_inst, [("pooled", "2016-2025", 2016, 2025)], n_boot=400)
    u = row(sm, stratum="US federal", level="publication", measure="n_units")
    assert (u["n"], u["mean"], u["median"]) == (5, 4.0, 2.0)  # skewed: the two differ
    assert u["mean_lo"] <= u["mean"] <= u["mean_hi"] and u["mean_hi"] > u["mean_lo"]
    assert u["median_lo"] == 2.0 and math.isfinite(u["median_hi"])
    span = row(sm, stratum="US federal", level="publication", measure="span")
    assert span["n"] == 4 and span["mean"] == pytest.approx(13 / 4)  # the missing value leaves
    w = row(sm, stratum="US federal", level="publication", measure="has_within")
    assert w["mean"] == pytest.approx(3 / 5)
    one = row(sm, stratum="non-US or international", level="publication", measure="n_units")
    assert one["n"] == 1 and one["mean"] == 5.0 and one["median"] == 5.0
    assert all(math.isnan(one[c]) for c in ("mean_lo", "mean_hi", "median_lo", "median_hi"))
    none = row(sm, stratum="no grant recorded in PubMed", level="publication", measure="n_units")
    assert none["n"] == 0 and math.isnan(none["mean"])
    p = row(sm, stratum="US federal", level="institution", measure="partners")
    assert (p["n"], p["mean"], p["median"]) == (3, 4.0, 2.0) and math.isnan(p["mean_lo"])
    assert "no grant recorded in PubMed" in set(sm["stratum"])
    assert set(sm["stratum"]) == set(g.FUNDING_STRATA)


def test_the_median_from_counts_equals_the_median_of_the_resample():
    vals = np.array([1.0, 1.0, 2.0, 2.0, 2.0, 7.0, 9.0, 30.0])  # even n
    lo_hi = g._boot_mean_median(vals, 300, np.random.default_rng(7))
    rng = np.random.default_rng(7)
    v, cnt = np.unique(vals, return_counts=True)
    draws = rng.multinomial(len(vals), cnt / cnt.sum(), size=300)
    samples = [np.repeat(v, d) for d in draws]
    means = [s.mean() for s in samples]
    medians = [np.median(s) for s in samples]
    expect = (*np.percentile(means, [2.5, 97.5]), *np.percentile(medians, [2.5, 97.5]))
    assert lo_hi == pytest.approx(expect)


def test_a_stratum_label_other_than_the_three_is_refused_in_the_measures():
    per_pub, per_inst = per_tables()
    per_pub.loc[0, "stratum"] = "NIH"
    with pytest.raises(a.GuardError, match="strata"):
        g.stratum_measures(per_pub, per_inst, [("pooled", "2016-2025", 2016, 2025)], n_boot=10)


# --------------------------------------------------------------------------------------
# Meeting abstracts, pairs, regions, the US series, trends
# --------------------------------------------------------------------------------------


def ma_world():
    units = {"us": unit("US"), "gb": unit("GB"), "de": unit("DE"), "jp": unit("JP")}
    pubs = [
        {"pmid": 1, "year": 2016, "units": ["us", "gb", "de"], "net": False, "ma": True},
        {"pmid": 2, "year": 2016, "units": ["us"]},
        {"pmid": 3, "year": 2016, "units": ["us", "jp"]},
        {"pmid": 4, "year": 2016, "units": ["gb"]},
    ]
    return pubs, units


def test_meeting_abstracts_stay_in_the_counts_flagged_and_shares_are_given_without_them():
    pubs, units = ma_world()
    pc = pc_of(pubs, units)
    cy = g.country_by_year(pc, (2016, 2016), n_boot=20)
    us = row(cy, country_code="US")
    assert (us["n_resolved"], us["whole"], us["whole_meeting_abstracts"]) == (4, 3, 1)
    assert us["n_resolved_meeting_abstracts"] == 1
    assert us["share_whole_without_meeting_abstracts"] == pytest.approx(2 / 3)
    de = row(cy, country_code="DE")
    assert de["fractional_meeting_abstracts"] == pytest.approx(1 / 3)
    assert de["share_whole_without_meeting_abstracts"] == 0.0
    mn = g.multinational_by_year(pc, (2016, 2016), n_boot=20)
    assert row(mn, series="network")["n_resolved"] == 3  # the abstract is not in it
    assert row(mn, series="publication")["n_multinational_meeting_abstracts"] == 1


def test_pairs_count_each_publication_once_per_pair_on_the_network_series():
    pubs, units = ma_world()
    pubs = [*pubs, {"pmid": 5, "year": 2017, "units": ["us", "gb", "de"]}]
    pc = pc_of(pubs, units)
    w = [("pooled", "2016-2025", 2016, 2025)]
    cp = g.pairs_by_window(pc, w, "country")
    got = {(r.a, r.b): r.n_publications for r in cp.itertuples()}
    assert got == {("DE", "GB"): 1, ("DE", "US"): 1, ("GB", "US"): 1, ("JP", "US"): 1}
    kept = g.pairs_by_window(pc, w, "country", keep=["US", "GB"])
    assert list(zip(kept["a"], kept["b"], kept["n_publications"], strict=True)) == [("GB", "US", 1)]
    rp = g.pairs_by_window(pc, w, "region")
    got = {(r.a, r.b): r.n_publications for r in rp.itertuples()}
    assert got == {("AMRO", "EURO"): 1, ("AMRO", "WPRO"): 1}
    mr = g.multiregion_by_window(pc, w, n_boot=20).iloc[0]
    assert (mr["n_resolved"], mr["n_multinational"], mr["n_multiregion"]) == (4, 2, 2)


def test_country_by_window_groups_the_rest_as_other_countries():
    pubs, units = ma_world()
    pc = pc_of(pubs, units)
    cw = g.country_by_window(pc, [("period", "2016", 2016, 2016)], ["US"], n_boot=20)
    assert list(cw["country_code"]) == ["US", "other countries"]
    other = row(cw, country_code="other countries")
    # GB, DE (paper 1), JP (paper 3), GB (paper 4): three papers, fractional 2/3 + 1/2 + 1
    assert other["whole"] == 3 and other["fractional"] == pytest.approx(2 / 3 + 1 / 2 + 1)
    assert cw["share_fractional"].sum() == pytest.approx(1.0)


def test_us_series_and_its_growth_rate():
    units = {"us": unit("US"), "gb": unit("GB")}
    pubs, pmid = [], 1
    for y, n in zip(range(2016, 2020), (10, 20, 40, 80), strict=True):
        for _ in range(n):
            pubs.append({"pmid": pmid, "year": y, "units": ["us"]})
            pmid += 1
        pubs.append({"pmid": pmid, "year": y, "units": ["gb"]})
        pmid += 1
    pc = pc_of(pubs, units)
    us, growth = g.us_series(pc, (2016, 2019), (2016, 2019), n_boot=20)
    assert list(us["whole"]) == [10, 20, 40, 80]
    assert us.loc[0, "share_whole"] == pytest.approx(10 / 11)
    assert growth["whole"]["annual_growth"] == pytest.approx(1.0)
    assert growth["whole"]["annual_growth_ci_low"] == pytest.approx(1.0)
    assert growth["fractional"]["annual_growth"] == pytest.approx(1.0)
    us2, growth2 = g.us_series(pc, (2015, 2019), (2015, 2019), n_boot=20)
    assert growth2["whole"]["estimable"] is False  # 2015 has no US publication


def test_share_trend_recovers_a_known_odds_ratio():
    k = pd.Series({2016: 20, 2017: 50})
    n = pd.Series({2016: 100, 2017: 100})
    t = g.share_trend(k, n, (2016, 2017), 1, "multinational_trend", n_boot=200)
    # two years: the slope is logit(0.5) - logit(0.2) = ln 4
    assert t["odds_ratio_per_year"] == pytest.approx(4.0, rel=1e-5)
    assert t["ci_low"] < 4.0 < t["ci_high"] and t["ci_low"] > 1.0
    flat = g.share_trend(
        pd.Series(30, index=range(2016, 2026)),
        pd.Series(100, index=range(2016, 2026)),
        (2016, 2025),
        1,
        "multinational_trend",
        n_boot=200,
    )
    assert flat["odds_ratio_per_year"] == pytest.approx(1.0, abs=1e-6)
    assert flat["ci_low"] < 1.0 < flat["ci_high"]
    none = g.share_trend(pd.Series(0, index=[2016, 2017]), n, (2016, 2017), 1,
                         "multinational_trend", n_boot=10)  # fmt: skip
    assert none["estimable"] is False


# --------------------------------------------------------------------------------------
# Random numbers
# --------------------------------------------------------------------------------------


def random_world(seed=3, n=200):
    rng = np.random.default_rng(seed)
    codes = ["US", "GB", "CN", "DE", "JP", "IN", "BR", "ZA", "EG", "TW"]
    units = {f"{c}{i}": unit(c) for c in codes for i in range(3)}
    units |= {"amb": unit("amb"), "none": unit(None)}
    names = list(units)
    pubs = []
    for p in range(1, n + 1):
        k = int(rng.integers(1, 5))
        pubs.append(
            {
                "pmid": p,
                "year": int(rng.integers(2016, 2026)),
                "units": sorted(set(rng.choice(names, size=k).tolist())),
            }
        )
    return pubs, units


def test_a_windows_draws_do_not_depend_on_the_other_windows():
    pubs, units = random_world()
    pc = pc_of(pubs, units)
    w1 = ("period", "2016-2019", 2016, 2019)
    w2 = ("period", "2020-2025", 2020, 2025)
    alone = g.region_by_window(pc, [w1], n_boot=100)
    both = g.region_by_window(pc, [w2, w1], n_boot=100)
    pd.testing.assert_frame_equal(
        alone.reset_index(drop=True),
        both.loc[both["window"].eq("2016-2019")].reset_index(drop=True),
    )
    again = g.region_by_window(pc, [w1], n_boot=100)
    pd.testing.assert_frame_equal(alone, again)
    r = alone.loc[alone["denominator"].eq("resolved")]
    assert (r["share_fractional_boot_lo"] <= r["share_fractional"] + 1e-12).all()
    assert (r["share_fractional"] <= r["share_fractional_boot_hi"] + 1e-12).all()


def test_the_table_index_is_part_of_the_stream():
    a1 = g.table_rng(1, "country_by_year", 2020, 2020).integers(0, 10**9, 5)
    a2 = g.table_rng(1, "us_series", 2020, 2020).integers(0, 10**9, 5)
    assert not np.array_equal(a1, a2)
    with pytest.raises(a.GuardError):
        g.table_rng(1, "not_a_table", 2020, 2020)


def test_no_table_stream_equals_a_three_word_key():
    # numpy pads [seed, first, last] with a zero to four words, so a table index 0 would share
    # its stream with bootstrap_proportion's [seed, k, n] when k = first and n = last.
    three = np.random.default_rng([g.GEOFUND_SEED, 2020, 2020]).integers(0, 10**9, 5)
    assert min(g.TABLE_INDEX.values()) == 1
    for table in g.TABLES:
        got = g.table_rng(g.GEOFUND_SEED, table, 2020, 2020).integers(0, 10**9, 5)
        assert not np.array_equal(got, three)


# --------------------------------------------------------------------------------------
# Missingness by country and by institution type
# --------------------------------------------------------------------------------------


def test_missingness_by_country_and_by_institution_type():
    units = {
        "u1": unit("US", "ror", R1, "V05"),  # education
        "u2": unit("US", "ror", R2, "V23"),  # healthcare
        "u3": unit("GB", "local", "LOC-0001", "UNRESOLVED"),
        "u4": unit("amb", "none", None, "V23"),
        "u5": unit("US", "ror", R3, "V23"),  # healthcare and education: education
    }
    d = dump(
        [
            (R1, ["education"], "US", "", ""),
            (R2, ["healthcare"], "US", "", ""),
            (R3, ["education", "healthcare"], "US", "", ""),
        ]
    )
    pubs = [
        {"pmid": 1, "year": 2020, "units": ["u1", "u2", "u3"]},
        {"pmid": 2, "year": 2020, "units": ["u2", "u4", "u5"]},
        {"pmid": 3, "year": 2014, "units": ["u3"]},  # outside the window
    ]
    cohort, occ, uc, inst, codes = make(pubs, units)
    types = g.unit_types(inst, d)
    o = g._occurrences(occ).merge(cohort[["pmid", "year", "in_network_series"]], on="pmid")
    out = g.missingness_by_group(o, codes, uc, types, ["US"], (2016, 2025), (50, 1))
    bc = out["missingness_by_country.csv"]
    us_u = row(bc, basis="units", group="US")
    assert (us_u["n"], us_u["n_v23"], us_u["share_v23"]) == (3, 2, pytest.approx(2 / 3))
    assert us_u["share_v23_lo"] < 2 / 3 < us_u["share_v23_hi"]
    assert row(bc, basis="units", group="other countries")["n_unresolved"] == 1
    assert row(bc, basis="units", group="no country")["n_v23"] == 1
    us_o = row(bc, basis="occurrences", group="US")
    assert (us_o["n"], us_o["n_v23"]) == (4, 3)  # u2 on both papers
    assert row(bc, basis="units", group="all")["n_not_domain"] == 4
    assert row(bc, basis="occurrences", group="all")["n_unclassified"] == 0
    bt = out["missingness_by_institution_type.csv"]
    prim = bt.loc[bt["table"].eq("primary_type")]
    edu = row(prim, basis="units", group="education")
    assert (edu["n"], edu["n_v23"]) == (2, 1)  # u1, u5
    assert row(prim, basis="units", group="healthcare")["n"] == 1  # u2 only
    assert row(prim, basis="units", group="local ID")["n_unresolved"] == 1
    assert row(prim, basis="units", group="not identifiable")["n_v23"] == 1
    groups = prim.loc[prim["basis"].eq("units") & prim["group"].ne("all")]
    assert groups["n"].sum() == 5  # each unit once
    over = bt.loc[bt["table"].eq("all_types_overlapping")]
    hc = row(over, basis="units", group="healthcare")
    assert (hc["n"], hc["n_v23"]) == (2, 2)  # u2 and u5, counted under both of u5's types


# --------------------------------------------------------------------------------------
# Input guards
# --------------------------------------------------------------------------------------


def _inst(rows):
    return pd.DataFrame(rows, columns=["unit_id", "institution_id", "id_kind"])


@pytest.mark.parametrize(
    "rows, message",
    [
        ([("u1", 5.0, "ror")], "must be text"),
        ([("u1", R1, "none")], "id_kind none"),
        ([("u1", None, "ror")], "no institution ID"),
        ([("u1", "https://ror.org/" + R1, "ror")], "bare ROR ID"),
        ([("u1", "L-1", "local")], "LOC-"),
        ([("u1", R1, "ror"), ("u1", R2, "ror")], "more than once"),
        ([("u1", R1, "grid")], "id_kind"),
    ],
)
def test_the_institution_table_is_checked(rows, message):
    with pytest.raises(a.GuardError, match=message):
        g.unit_types(_inst(rows), dump([(R1, ["education"], "US", "", "")]))


def test_a_ror_id_missing_from_the_dump_is_refused():
    with pytest.raises(a.GuardError, match="not in the dump"):
        g.unit_types(_inst([("u1", R2, "ror")]), dump([(R1, ["education"], "US", "", "")]))


def test_the_country_table_and_occurrences_are_checked():
    cohort, occ, uc, _, _ = make(PUBS_1, UNITS_1)
    bad = uc.copy()
    bad.loc[0, "status"] = "guessed"
    with pytest.raises(a.GuardError, match="statuses"):
        g.publication_countries(occ, bad, cohort)
    bad = uc.copy()
    bad.loc[0, "country_code"] = "USA"
    with pytest.raises(a.GuardError, match="alpha-2"):
        g.publication_countries(occ, bad, cohort)
    with pytest.raises(a.GuardError, match="no row in the country table"):
        g.publication_countries(occ, uc.iloc[1:], cohort)
    stray = pd.concat([occ, pd.DataFrame([{"pmid": "999", "string_id": "x", "unit_id": "u1"}])])
    with pytest.raises(a.GuardError, match="not in the cohort"):
        g.publication_countries(stray, uc, cohort)
    with pytest.raises(a.GuardError, match="network series only"):
        g.publication_countries(occ, uc, cohort.assign(in_publication_series=False))


def test_read_dump_reads_the_first_location_and_refuses_a_second_json():
    records = [
        {
            "id": "https://ror.org/" + R1,
            "status": "active",
            "types": ["healthcare", "education"],
            "locations": [
                {"geonames_details": {"country_code": "US", "country_subdivision_code": "CA",
                                      "country_subdivision_name": "California"}},
                {"geonames_details": {"country_code": "US", "country_subdivision_code": "NY",
                                      "country_subdivision_name": "New York"}},
            ],
        },
        {"id": "https://ror.org/" + R2, "status": "inactive", "types": [], "locations": []},
    ]  # fmt: skip

    def zipped(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, body in files.items():
                z.writestr(name, body)
        return buf.getvalue()

    d = g.read_dump(zipped({"v2.json": json.dumps(records), "v2.csv": "id\n"})).set_index("ror_id")
    assert tuple(d.loc[R1, ["types", "country_code", "admin1_code", "admin1_name"]]) == (
        "education|healthcare",
        "US",
        "CA",
        "California",
    )
    assert d.loc[R1, "n_locations"] == 2 and d.loc[R2, "country_code"] == ""
    with pytest.raises(a.GuardError, match="JSON files"):
        g.read_dump(zipped({"a.json": "[]", "b.json": "[]"}))
    with pytest.raises(a.GuardError, match="no ROR ID"):
        g.read_dump(zipped({"a.json": json.dumps([{"id": "nope"}])}))


# --------------------------------------------------------------------------------------
# Settings from the protocol
# --------------------------------------------------------------------------------------


def test_settings_from_the_accepted_protocol():
    s = g.geofund_settings(CFG)
    assert s.accepted and s.block_status == "decided_before_results"
    assert (s.n_boot, s.geofund_seed, s.network_seed) == (1000, 20261304, 20261303)
    assert s.primary == (2016, 2025) and s.series_window == (1988, 2025)
    assert (s.n_leading, s.always, s.proxy_threshold) == (10, ("US",), 0.8)
    assert s.s12_runs is False and s.s12_decision.startswith("cut")
    assert s.funding_strata == funding_v2.CATEGORIES
    assert s.status_map["a10_funding.strata"] == "decided"
    assert s.status_map["a9_geography.leading_countries"] == "proposed"


def _cfg_with(path, value):
    cfg = copy.deepcopy(CFG)
    node = cfg
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value
    return cfg


@pytest.mark.parametrize(
    "path, value, message",
    [
        (("institution_level", "a10_funding", "strata", "labels"),
         ["US federal", "non-US or international", "no grant"], "verbatim"),
        (("institution_level", "a10_funding", "medians_beside_means", "measures",
          "publication_level"), ["n_units"], "measures"),
        (("institution_level", "a8_uncertainty", "seeds", "network_bootstrap"), 20261304,
         "must differ"),
        (("institution_level", "acceptance", "s12_corresponding_author"), "run it", "s12"),
        (("institution_level", "a9_geography", "denominator", "recommendation"),
         "all publications", "denominator"),
        (("institution_level", "a9_geography", "counting", "fractional"),
         "weight 1 given to the first country", "split equally"),
    ],
)  # fmt: skip
def test_a_protocol_value_this_module_does_not_build_is_refused(path, value, message):
    with pytest.raises(a.GuardError, match=message):
        g.geofund_settings(_cfg_with(path, value))


# --------------------------------------------------------------------------------------
# The whole step
# --------------------------------------------------------------------------------------


def run_world(seed=5, n=240):
    rng = np.random.default_rng(seed)
    countries = ["US", "GB", "CN", "DE", "JP", "IN", "BR", "ZA", "EG", "TW", "FR", "IT", "KR"]
    records = []
    units = {}
    i = 0
    for c in countries:
        for j in range(3):
            i += 1
            rid = f"0{i:06d}{j:02d}"
            records.append((rid, [["education"], ["healthcare"], ["company", "funder"]][j], c,
                            f"{c}{j}", f"State {j}"))  # fmt: skip
            units[f"{c}{j}"] = unit(c, "ror", rid, ["V05", "V23", "V08"][j])
        units[f"{c}L"] = unit(c, "local", f"LOC-{c}", "UNRESOLVED")
    units["amb"] = unit("amb", "none", None, "V23")
    units["none"] = unit(None, "none", None, "V01")
    names = list(units)
    pubs = []
    for p in range(1, n + 1):
        k = int(rng.integers(1, 6))
        us = sorted(set(rng.choice(names, size=k).tolist()))
        pubs.append({"pmid": 100 + p, "year": int(rng.integers(2014, 2026)), "units": us})
    pubs.append({"pmid": 9001, "year": 2016, "units": names[:20], "net": False, "ma": True})
    pubs.append({"pmid": 9002, "year": 2020, "units": [], "net": False})
    cohort, occ, uc, inst, codes = make(pubs, units)
    cats = list(g.FUNDING_STRATA)
    cat = rng.choice(cats, size=len(cohort))
    funding = pd.DataFrame({"pmid": cohort["pmid"], "category": cat})
    removals = pd.DataFrame(
        {"string_id": occ["string_id"].iloc[::3], "rule": "email"}
    ).drop_duplicates()
    periods = pd.DataFrame(
        {
            "period": ["2016-2019", "2020-2021", "2022-2023", "2024", "2025"],
            "start_year": [2016, 2020, 2022, 2024, 2025],
            "end_year": [2019, 2021, 2023, 2024, 2025],
        }
    )
    return dict(
        cohort=cohort,
        occ=occ,
        codes=codes,
        institutions=inst,
        unit_country=uc,
        funding=funding,
        string_removals=removals,
        dump=dump(records),
        periods=periods,
    )


EXPECTED = {
    "a9_geography/who_region_map.csv",
    "a9_geography/country_status_by_year.csv",
    "a9_geography/unresolved_by_year.csv",
    "a9_geography/country_by_year.csv",
    "a9_geography/multinational_by_year.csv",
    "a9_geography/multinational_trend.json",
    "a9_geography/who_region_by_window.csv",
    "a9_geography/country_by_window.csv",
    "a9_geography/multiregion_by_window.csv",
    "a9_geography/region_pairs_by_window.csv",
    "a9_geography/country_pairs_by_window.csv",
    "a9_geography/leading_countries.json",
    "a9_geography/us_series.csv",
    "a9_geography/us_growth.json",
    "a9_geography/admin1_by_window.csv",
    "a9_geography/admin1_coverage.csv",
    "a9_geography/corresponding_author_coverage.json",
    "domain_composition/missingness_by_country.csv",
    "domain_composition/missingness_by_institution_type.csv",
    "a10_funding/strata_by_year.csv",
    "a10_funding/grant_reporting_by_year.csv",
    "a10_funding/grant_reporting_by_country.csv",
    "a10_funding/grant_reporting_trend.json",
}


def _gs(n_boot=30):
    from dataclasses import replace

    return replace(g.geofund_settings(CFG), n_boot=n_boot)


def test_run_geofund_writes_every_table_and_no_unit_text():
    w = run_world()
    s = a.settings_from_protocol(CFG)
    out = g.run_geofund(**w, settings=s, gsettings=_gs())
    assert set(out) == EXPECTED
    for rel, obj in out.items():
        if rel.endswith(".csv"):
            assert isinstance(obj, pd.DataFrame) and len(obj)
            assert not {"unit_text", "raw_string", "removed_text", "unit_id"} & set(obj.columns)
        else:
            json.dumps(obj, default=float)
    sy = out["a10_funding/strata_by_year.csv"]
    assert "no grant recorded in PubMed" in set(sy["stratum"])
    lead = out["a9_geography/leading_countries.json"]
    cw = out["a9_geography/country_by_window.csv"]
    assert set(cw["country_code"]) == {*lead["reported"], "other countries"}
    assert out["a9_geography/corresponding_author_coverage.json"]["runs"] is False
    per_pub, per_inst = per_tables()
    out2 = g.run_geofund(**w, settings=s, gsettings=_gs(), per_pub=per_pub, per_inst=per_inst)
    assert set(out2) == EXPECTED | {"a10_funding/stratum_measures.csv"}


def test_run_geofund_does_not_depend_on_the_order_of_input_rows():
    w = run_world(seed=8, n=150)
    s = a.settings_from_protocol(CFG)
    first = g.run_geofund(**w, settings=s, gsettings=_gs(20))
    shuffled = {k: v for k, v in w.items()}
    for k in ("cohort", "occ", "institutions", "unit_country", "funding", "dump"):
        shuffled[k] = w[k].sample(frac=1.0, random_state=1).reset_index(drop=True)
    second = g.run_geofund(**shuffled, settings=s, gsettings=_gs(20))
    for rel, obj in first.items():
        if rel.endswith(".csv"):
            pd.testing.assert_frame_equal(obj, second[rel], obj=rel)
        else:
            assert json.dumps(obj, default=float, sort_keys=True) == json.dumps(
                second[rel], default=float, sort_keys=True
            )


def test_run_geofund_refuses_tables_that_do_not_hold_the_same_units():
    w = run_world(n=40)
    w["unit_country"] = w["unit_country"].iloc[1:]
    with pytest.raises(a.GuardError, match="same units"):
        g.run_geofund(**w, settings=None, gsettings=_gs(10))
