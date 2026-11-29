"""s12 on OpenAlex's corresponding-author flag
(scripts/revision/s12_corresponding_author_openalex.py).
A small synthetic archive and label world with hand-computed answers: a flagged author whose
string joins ours gives our country; flagged authors in two countries, no flag, a joined unit
with no country, a string that joins nothing, a work OpenAlex lacks and a PMID never fetched give
none; a work the list view may have cut takes its single fetch's authorships. Nothing here reads
the label tables or the archive, and nothing is written under the project.
"""

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ai_diabetology import openalex as oa
from ai_diabetology import units_v2
from ai_diabetology.analysis_v2_1 import GuardError

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "s12_corresponding_author_openalex",
    ROOT / "scripts/revision/s12_corresponding_author_openalex.py",
)
s12 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(s12)

PRIMARY = (2020, 2021)
REPORTED = ["US", "CN"]
THRESHOLD = 0.5

HARVARD = "Dept of Medicine, Harvard University, Boston, MA, USA"
OXFORD = "Dept of Surgery, University of Oxford, Oxford, UK"
STANFORD = "Stanford University, Stanford, CA, USA"
PEKING = "Peking University, Beijing, China"
FUDAN = "Fudan University, Shanghai, China"
NOWHERE = "Institute of Things"  # its unit has no resolved country
TOKYO = "Department of Something, University of Tokyo, Tokyo, Japan"  # not one of ours

COUNTRY = {HARVARD: "US", OXFORD: "GB", STANFORD: "US", PEKING: "CN", FUDAN: "CN", NOWHERE: None}

# pmid, year, network series?, our strings
OURS = [
    (1, 2020, True, [HARVARD, OXFORD]),  # flagged Harvard (with an e-mail): US
    (2, 2020, True, [STANFORD, PEKING]),  # flagged Stanford and Peking: several
    (3, 2020, True, [PEKING]),  # nobody flagged: no_flag
    (4, 2020, True, [NOWHERE, OXFORD]),  # flagged Nowhere: none_resolved
    (5, 2021, True, [PEKING]),  # flagged Tokyo, which is not ours: not_joined
    (6, 2021, True, [PEKING, FUDAN]),  # flagged "Peking; Fudan" joins by units: CN
    (7, 2021, True, [HARVARD]),  # OpenAlex has no work: not_found
    (8, 2021, False, [FUDAN]),  # publication series only: not_fetched
    (9, 2021, True, [STANFORD, OXFORD]),  # cut work; its single fetch flags Stanford (+ Tokyo)
]


def authorship(strings, flagged, countries=()):
    return {
        "author_position": "middle",
        "countries": list(countries),
        "institutions": [],
        "raw_affiliation_strings": list(strings),
        "affiliations": [{"raw_affiliation_string": s, "institution_ids": []} for s in strings],
        "is_corresponding": flagged,
    }


def work(pmid, authorships, **extra):
    return {
        "id": f"https://openalex.org/W{pmid}",
        "ids": {"pmid": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}"},
        "authorships": authorships,
        **extra,
    }


def archive():
    works = [
        work(
            1,
            [
                authorship([HARVARD + ". Electronic address: a@example.org"], True, ["US"]),
                authorship([OXFORD], False, ["GB"]),
            ],
        ),
        work(2, [authorship([STANFORD], True, ["US"]), authorship([PEKING], True, ["CN"])]),
        work(3, [authorship([PEKING], False, ["CN"])]),
        work(4, [authorship([NOWHERE], True), authorship([OXFORD], False, ["GB"])]),
        work(5, [authorship([TOKYO], True, ["JP"])]),
        work(6, [authorship([f"{PEKING}; {FUDAN}"], True, ["CN"])]),
        # the list view may have cut it: more institutions counted than listed
        work(9, [authorship([OXFORD], False, ["GB"])], institutions_distinct_count=3),
    ]
    network = [str(p) for p, _, net, _ in OURS if net]
    single = work(
        9,
        [authorship([STANFORD, TOKYO], True, ["US"]), authorship([OXFORD], False, ["GB"])],
        institutions_distinct_count=3,
    )
    return [
        {
            "kind": "works",
            "status_code": 200,
            "verified": True,
            "key_ok": True,
            "filter_key": "pmid",
            "pmids": network,
            "body": {"results": works},
        },
        {"kind": "work", "key": "W9", "status_code": 200, "verified": True, "body": single},
    ], network


def world():
    cohort = pd.DataFrame(
        [
            {
                "pmid": p,
                "year": y,
                "in_publication_series": True,
                "in_network_series": net,
                "is_meeting_abstract": False,
                "n_raw_strings": len(strings),
            }
            for p, y, net, strings in OURS
        ]
    )
    occ = pd.DataFrame(
        [
            {"pmid": str(p), "string_id": units_v2.string_id(s), "unit_id": u}
            for p, _, _, strings in OURS
            for s in strings
            for u in oa.unit_ids_of(s)
        ]
    )
    string_units = pd.DataFrame(
        [
            {"string_id": units_v2.string_id(s), "unit_id": u, "raw_string": s}
            for s in COUNTRY
            for u in oa.unit_ids_of(s)
        ]
    )
    unit_country = pd.DataFrame(
        [
            {"unit_id": u, "country_code": c, "status": "resolved" if c else "none"}
            for s, c in COUNTRY.items()
            for u in oa.unit_ids_of(s)
        ]
    )
    periods = pd.DataFrame(
        [
            {"period": "2020", "start_year": 2020, "end_year": 2020},
            {"period": "2021", "start_year": 2021, "end_year": 2021},
        ]
    )
    email = pd.DataFrame(
        {
            "pmid": [p for p, *_ in OURS],
            "proxy_country": pd.array(
                ["US", "CN", None, None, None, "US", None, None, None], dtype="string"
            ),
            "reason": [
                "one_country",
                "one_country",
                "no_email",
                "no_email",
                "no_email",
                "one_country",
                "no_email",
                "no_email",
                "no_email",
            ],
        }
    )
    return cohort, occ, string_units, unit_country, periods, email


def run():
    lines, network = archive()
    pubs, strings = s12.corresponding_authorships(s12.chosen_works(lines, network))
    cohort, occ, su, uc, periods, email = world()
    out, p, joined = s12.run_s12(
        cohort, occ, su, uc, periods, REPORTED, pubs, strings, email, THRESHOLD, PRIMARY, PRIMARY
    )
    return out, p.set_index("pmid"), joined, pubs, strings


def test_each_reason_and_the_ca_country():
    _, p, _, _, _ = run()
    want = {
        1: ("one_country", "US"),
        2: ("several", None),
        3: ("no_flag", None),
        4: ("none_resolved", None),
        5: ("not_joined", None),
        6: ("one_country", "CN"),
        7: ("not_found", None),
        8: ("not_fetched", None),
        9: ("one_country", "US"),
    }
    for pmid, (reason, country) in want.items():
        assert p.loc[pmid, "reason"] == reason, pmid
        if country is None:
            assert pd.isna(p.loc[pmid, "proxy_country"]), pmid
        else:
            assert p.loc[pmid, "proxy_country"] == country, pmid
    assert p["covered"].sum() == 3
    assert p.loc[1, "proxy_region"] == "AMRO" and p.loc[6, "proxy_region"] == "WPRO"


def test_the_join_tiers_and_a_partial_join():
    _, p, joined, _, _ = run()
    tiers = joined.drop_duplicates(["pmid", "oa_string_id"]).set_index(["pmid", "oa_string_id"])
    sid = units_v2.string_id
    # the e-mail suffix does not stop the key join; the "Peking; Fudan" string joins by units
    mailed = sid(HARVARD + ". Electronic address: a@example.org")
    assert tiers.loc[("1", mailed), "tier"] == "normalized"
    assert tiers.loc[("6", sid(f"{PEKING}; {FUDAN}")), "tier"] == "units"
    assert tiers.loc[("5", sid(TOKYO)), "tier"] == "none"
    # paper 9: Stanford joins, Tokyo does not; covered on the joined string, flagged partial
    assert p.loc[9, "n_ca_strings"] == 2 and p.loc[9, "n_ca_strings_joined"] == 1
    assert bool(p.loc[9, "partial_join"]) and not bool(p.loc[1, "partial_join"])


def test_a_cut_work_takes_its_single_fetch():
    lines, network = archive()
    chosen = s12.chosen_works(lines, network)
    flagged = [a for a in chosen["9"]["work"]["authorships"] if a["is_corresponding"]]
    assert len(flagged) == 1 and STANFORD in flagged[0]["raw_affiliation_strings"]
    assert chosen["7"] == {"oa_status": "not_found"}


def test_coverage_by_year_and_the_threshold():
    out, _, _, _, _ = run()
    cov = out["coverage_by_year.csv"].set_index(["series", "family", "window"])
    y20 = cov.loc[("network", "year", "2020")]
    assert (y20["n_publications"], y20["n_with_ca"]) == (4, 1)
    assert (y20["n_several"], y20["n_no_flag"], y20["n_none_resolved"]) == (1, 1, 1)
    assert not y20["meets_threshold"]
    y21 = cov.loc[("network", "year", "2021")]
    assert (y21["n_publications"], y21["n_with_ca"], y21["n_not_joined"]) == (4, 2, 1)
    assert (y21["n_not_found"], y21["n_partial_join"]) == (1, 1)
    assert y21["meets_threshold"] and not y21["lower_bound_meets_threshold"]
    lo, hi = s12.wilson_clipped(2, 4)
    assert (y21["coverage_lo"], y21["coverage_hi"]) == (lo, hi)
    pub = cov.loc[("publication", "pooled", "2020-2021")]
    assert (pub["n_publications"], pub["n_with_ca"], pub["n_not_fetched"]) == (9, 3, 1)
    v = s12.threshold_verdict(out["coverage_by_year.csv"], PRIMARY, THRESHOLD)
    assert v["years_meeting"] == [2021] and v["years_below"] == [2020]
    assert v["pooled"]["coverage"] == pytest.approx(3 / 8)


def test_ca_shares_beside_whole_and_fractional_after_renaming():
    out, _, _, _, _ = run()
    c = s12.rename_ca(out["country_by_year.csv"])
    pooled = c.loc[c["series"].eq("network") & c["family"].eq("pooled")].set_index("country_code")
    assert pooled["ca_share"].sum() == pytest.approx(1.0)
    assert (pooled.loc["US", "ca"], pooled.loc["CN", "ca"]) == (2, 1)
    assert pooled.loc["US", "n_with_ca"] == 3
    # the covered papers 1 (US, GB), 6 (CN) and 9 (US, GB): ca US given listing US is 2 of 2
    assert pooled.loc["US", "ca_given_listing"] == 1.0
    assert pooled.loc[s12.OTHER, "ca_given_listing"] == 0.0
    assert "proxy_share" not in c.columns


def test_agreement_with_the_email_proxy():
    out, _, _, _, _ = run()
    a = out["agreement_with_email_proxy.csv"].set_index(["series", "family", "window"])
    r = a.loc[("network", "pooled", "2020-2021")]
    # both on 1 (US, US) and 6 (CN, US); the e-mail alone on 2, where the ca is several
    assert (r["n_both"], r["n_agree"], r["n_email_only"], r["n_ca_only"]) == (2, 1, 1, 1)
    assert r["n_email_only_ca_several"] == 1
    assert r["agreement"] == pytest.approx(0.5)
    # paper 1 lists US and GB: a multinational agreement; paper 6 is single-country (CN)
    assert (r["n_both_multinational"], r["n_agree_multinational"]) == (1, 1)
    assert out["disagreements_with_email"] == [{"email_country": "US", "ca_country": "CN", "n": 1}]


def test_openalex_codes_and_the_accent_diagnostic():
    out, _, _, _, _ = run()
    o = out["openalex_codes"]
    assert (o["n_both"], o["n_agree"]) == (3, 3)
    assert s12.fold_accents("Technische Universität München") == "Technische Universitat Munchen"
    j = out["join"]
    assert j["by_tier"] == {"normalized": 5, "units": 1, "none": 2}
    assert j["not_joined_diagnostic"]["n_matching_once_accents_are_removed"] == 0


def test_the_parse_check_refuses_another_work_or_string():
    _, _, _, pubs, strings = run()
    found = pubs.loc[pubs["oa_status"].eq("found")]
    works = pd.DataFrame(
        {
            "pmid": [*found["pmid"], "7"],
            "answered": True,
            "found": [True] * len(found) + [False],
            "openalex_id": [*found["openalex_id"], None],
            "chosen": [True] * len(found) + [False],
        }
    )
    aff = strings.drop_duplicates(["pmid", "oa_string_id"])[
        ["pmid", "oa_string_id", "join_key", "unit_ids"]
    ]
    assert s12.check_against_parse(pubs, strings, works, aff)["works_chosen"] == 7
    other = works.copy()
    other.loc[0, "openalex_id"] = "W999"
    with pytest.raises(GuardError, match="chosen works"):
        s12.check_against_parse(pubs, strings, other, aff)
    with pytest.raises(GuardError, match="not in the parse table"):
        s12.check_against_parse(pubs, strings, works, aff.iloc[1:])


def test_us_share_growth_and_the_material_change_rule():
    years = list(range(2016, 2026))
    us = pd.DataFrame(
        {
            "series": "network",
            "year": years,
            "us_proxy_share": [0.4 * 0.9**i for i in range(10)],
            "us_share_whole": [0.4 * 0.95**i for i in range(10)],
            "us_share_fractional": [0.3] * 10,
            "us_covered_share_whole": [0.3] * 10,
            "us_proxy": [10 * 2**i for i in range(10)],
            "us_whole": [5 * 2**i for i in range(10)],
        }
    )
    us["us_share_whole"] *= np.array([1.01, 0.99] * 5)  # a little noise: a CI, not a line
    g = s12.growth(us, "network", (2016, 2025))
    assert g["ca_share"]["annual_growth"] == pytest.approx(-0.1)
    assert g["ca_count"]["annual_growth"] == pytest.approx(1.0)
    m = s12.material(g)
    assert m["us_share"]["material"] is False and m["us_share"]["main"] == "share_whole"
    flat = us.assign(us_proxy_share=[0.30, 0.32] * 5)  # no trend: the CI includes no change
    m2 = s12.material(s12.growth(flat, "network", (2016, 2025)))
    assert m2["us_share"]["material"] is True
