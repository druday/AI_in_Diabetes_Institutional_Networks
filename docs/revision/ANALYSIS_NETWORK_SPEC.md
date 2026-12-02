> **Historical build specification, written on 28 Nov 2026 before any result, as instructions to the AI agents that built the analysis code.** Its proposed items and the questions of section 11 were settled on 28 Nov 2026 as recorded in `config/analysis_v2_1.yaml`; later changes are in `outputs_v2/plan_deviations_v11/plan_deviations.csv`. Where it differs from the paper, the paper and the outputs hold: for example, the null model was computed for the five periods and the windows of the 2019–2025 analysis, not for single years, and the corresponding author was identified by OpenAlex's corresponding-author flag, not by the e-mail proxy. Table and figure numbers in section 10 are those of a planning draft. `CLAUDE.md` and the Python path named below belong to the authors' private project.

# Build spec: the institution-level steps of the re-analysis

Plan section 3: steps A2 (structural checks), A3, A4, A5 (within and between institutions), A6 (institutions term), A7, A8, A9, A10, A11 (deferred sensitivities), A12 and A13.

Written 28 November 2026, after L3, L8 and L9, before any institution-level result existed. The protocol is the block `institution_level` of `config/analysis_v2_1.yaml`. Its items are decided (with a source) or proposed (with a recommendation and a reason). The proposed items wait for the first author to accept them as a list. Section 11 holds the six questions only he can answer.

## 1. Rules for the builders

- No result on the real tables until the protocol block is committed. Builders work on synthetic data. The first real run is the driver's `provisional` label (section 8).
- Write code only in the files your role owns (section 3). Another workflow is building the `checks_v2_1.*` files now. Do not touch them.
- No model calls and no network. No git writes unless the first author asks.
- Never write under `data/`, `outputs/` or `Reports/`. `outputs/` and `data/processed/publications.parquet` are read only. Results go only to `outputs_v2/analysis_v2_1/institutions_<label>/`, and only from the driver.
- No unit text in any output. Institution names are allowed in the top-institution tables. s08 reads unit text for the crosswalk's text branches (as L7a did); its outputs hold codes and counts only.
- Each new rule gets a test built from the fault that motivated it (CLAUDE.md).
- `make test` and `make lint` before calling a task done. Use the project's Python, `/Library/Frameworks/Python.framework/Versions/3.12/bin/python3`.
- American spelling. Plain short sentences in docstrings.

## 2. What was looked at on the real data

Only these, on 28 November 2026. No network metric, share, trend, or count by period or domain was computed.

- **Schemas and whole-table row counts.**
  - `unit_institution_all.parquet` (61,610 rows: unit_id, institution_id, id_kind, institution_name, country_code, city, route, top_parent_id, flags).
  - `local_registry_v2_1.parquet` (5,787).
  - `unit_country_final.parquet` (61,610: unit_id, country_code, status, source, evidence, registry_country, conflict, text_country, text_status, text_level, text_rule, text_readings, countries_named, multi_site, sites).
  - `publication_funding.parquet` (17,006: pmid, year, the two series flags, category, category_detail, mixed, mixed_entries, n_grants, n_grant_entries, n_grant_lines, agencies, us_federal_agencies, grant_countries, has_us_nonfederal, nih_number_only).
  - `grant_entries.parquet` (12,132).
  - `cohort.parquet` (17,006).
  - `unit_occurrences.parquet` (77,915; pmid is text).
  - `units.parquet` (61,610).
  - `string_units.parquet` (72,087).
  - `string_removals.parquet` (18,386).
  - `final_labels.parquet` (61,610).
  - `overrides.parquet` (35).
  - `data/processed/publications.parquet` (16,953; schema only).
- **Values of categorical columns.**
  - id_kind: ror, local, none.
  - route: direct_id, first_round, offline_ror, local, not_identifiable.
  - The flag tokens of `flags`.
  - L8 status: resolved, ambiguous, none. L8 source: text, text_city, registry, none.
  - L9 category: the three labels, verbatim.
  - string_removals rule: email, email_intro, footnote_marker, grid_tag, html_entity, isni_tag, part_connector, ringgold_tag, ror_tag.
  - Formats: country codes are ISO alpha-2, ROR IDs are bare (no https://ror.org/), and local IDs start with LOC-.
- **Key coverage of joins.**
  - Every unit has exactly one row in the institution table and one in the country table.
  - Every occurrence's unit_id is in the institution table, and every occurrence PMID is in the cohort.
  - Every local ID is in the local registry.
  - Every ROR ID (8,101 distinct) and every top_parent_id is in the dump.
  - top_parent_id is never empty. It equals the unit's own ID for every local row and for 81.5% of ROR rows.
  - publication_funding's PMIDs equal the cohort's.
  - Every string_removals row and every occurrence's string_id is in string_units. A raw string has one string_id and the reverse. 19 string rows have no unit.
  - Every network-series PMID is a unit-table member, as are 99.7% of publication-series PMIDs.
  - Every node of the submitted 2016-2019 and 2025 graphs is a raw string in string_units.
  - Of the 160 L8 country codes, 141 reach a WHO region through geography_v2.COUNTRY_NAME and geography.WHO_REGION_MAP. 19 do not (section 6).
- **The ROR v2.16 dump.**
  - 152,297 records. Fields: admin, domains, established, external_ids, id, links, locations, names, relationships, status, types.
  - types take archive, company, education, facility, funder, government, healthcare, nonprofit, other. Location details include country_subdivision_code and _name.
  - Of the 8,101 ROR records used: 99.3% carry a subdivision, 45.9% more than one type, 0.1% both healthcare and education, and 0.2% more than one location.
- **The frozen submitted record.** The headers of outputs/tables/funding_global_network_metrics.csv and global_network_metrics.csv, the row keys of the first, and the table and figure captions of the submitted manuscript v6.1_FINAL.
- **Earlier reports, read and not recomputed.** outputs_v2/l3_local/report.md (routes, coverage, limitations), and the D8 preview's run time (125 seconds for 1,000 paper-level samples over six windows).
- **Timings on synthetic data only** (section 9).

## 3. Module plan and file ownership

| Role | Owns (creates or edits) | Steps | Starts |
|---|---|---|---|
| Builder N | src/ai_diabetology/network_v2_1.py, tests/test_network_v2_1.py | A2 structural, A3, A4, A7, A13 | now |
| Builder G | src/ai_diabetology/geofund_v2_1.py, tests/test_geofund_v2_1.py | A9, A10 (non-network parts), missingness by country and institution type | now |
| Integrator | src/ai_diabetology/analysis_v2_1.py, src/ai_diabetology/mixing_v2_1.py, tests/test_analysis_v2_1.py, tests/test_mixing_v2_1.py | A5 within/between and the hub test, the A6 institutions term, the A11 domain sensitivities s05 and s08 | after N and G pass review |
| Driver | scripts/revision/a_run_v2_1.py (new stage `institutions`), driver tests in tests/test_analysis_v2_1.py | the A10 network parts, the A11 network sensitivities, A12 | with the integrator |

Import rules, so the two builders never wait on each other:
- network_v2_1 imports from analysis_v2_1 (GuardError, DOMAINS, wilson_clipped, bootstrap_proportion) and from mixing_v2_1 (rng_key, two_sided_p). It does not import geofund_v2_1.
- geofund_v2_1 imports from analysis_v2_1 (GuardError, wilson_clipped, bootstrap_proportion, growth_fit), geography (WHO_REGION_MAP, _normalize_token) and geography_v2 (COUNTRY_NAME, TERRITORY_OF). It does not import network_v2_1.
- analysis_v2_1 never imports either new module. Data from them (institution counts, healthcare unit IDs, a v1 label function) reaches it as plain arguments passed by the driver.
- Neither builder edits an existing module. A needed change goes to the integrator as a request in the builder's test-file docstring.

Order of work:
1. Builders N and G work in parallel, each with an adversarial review.
2. The integrator and the driver follow.
3. One review covers the whole stage.
4. The provisional run comes after the first author commits the protocol.

## 4. Shared conventions

- **Inputs.** Pandas frames are passed in; modules never read files. The driver reads and checks them (section 8).
- **Types.** pmid is int64 everywhere: convert unit_occurrences.pmid with pd.to_numeric. unit_id, institution_id and node IDs are text. Refuse a non-text institution ID, as mixing_v2_1._institution_map does.
- **De-duplication.** Occurrences on (pmid, unit_id) first, then (pmid, node_id) for the network.
- **Windows** are (label, first_year, last_year).
  - The five periods come from the periods table that analysis_v2_1.periods_table builds.
  - Families: period, year, rolling, pooled, s01.
- **Random numbers.** One numpy Generator per window and table, from default_rng([seed, first_year, last_year, extra]); mixing_v2_1.rng_key gives the first three elements. A window's draws never depend on which other windows run.
  - Seeds: subsampling 20261301, institution null 20261302, network bootstraps 20261303, geography and funding bootstraps 20261304, the block reference 20261305.
  - The unit-level reference keeps its decided seed 20261211, and the A6 bootstrap keeps 20261210.
- **Outputs.** Returned as {relative_path: DataFrame or dict}, as analysis_v2_1.run_all does. Only the driver writes them.
- **Guards.** Raise analysis_v2_1.GuardError with a plain message naming the fault.

## 5. Builder N: network_v2_1.py

### 5.1 Functions

```python
TIER_LABELS = ("no partner", "1-2 partners", "3-9 partners", "10 or more partners")
NULL_DECIDED = ("lcc_share", "n_components", "transitivity")
NULL_PROPOSED = ("n_components_multi", "lcc_share_connected", "isolate_share",
                 "mean_partners", "repeat_edge_share", "mean_local_clustering")
VARIANTS = ("main", "s01", "s02", "s03_parent", "s06_ror_only", "s07_strings")

@dataclass(frozen=True)
class NetworkSettings: ...   # every value of institution_level a2, a3, a4, a7, a8 seeds, a13

def network_settings(cfg: Mapping[str, Any]) -> NetworkSettings
    # Parse the block; refuse any value this module does not implement (the pattern of
    # analysis_v2_1.settings_from_protocol). Record each item's status.

def node_map(institutions: pd.DataFrame, variant: str = "main") -> pd.DataFrame
    # unit_id -> node_id (text or NA), id_kind. main: institution_id; s03_parent: top_parent_id
    # for ror and local rows; s06_ror_only: NA for local rows. Refuse: a duplicated unit, an id_kind
    # outside ror/local/none, none with an ID, ror or local without one.

def publication_nodes(occ, nodes, cohort) -> tuple[pd.DataFrame, pd.DataFrame]
    # (pmid, year, node_id) rows of network-series publications, de-duplicated; and one row per
    # network-series publication: n_units, n_units_unidentified, k (distinct nodes).

@dataclass(frozen=True)
class Window:
    family: str; label: str; start_year: int; end_year: int
    pmids: np.ndarray        # the rows (k >= 1), sorted
    node_ids: np.ndarray     # the columns, sorted
    indptr: np.ndarray; indices: np.ndarray   # CSR, rows -> sorted column indices
    n_publications_network_series: int
    n_publications_no_institution: int

def build_window(pn, per_pub, family, label, start, end, pmids=None) -> Window
def window_list(periods: pd.DataFrame, primary=(2016, 2025), s01=None) -> list[tuple]
def common_m(n_rows: Sequence[int], fraction: float = 0.9, sig: int = 2) -> int

def metrics(indptr, indices, n_cols) -> dict[str, float]   # scipy only (section 9)
def network_row(w: Window) -> dict                         # counts + metrics
def edge_table(w: Window) -> pd.DataFrame                  # node_a, node_b, weight, n_publications
def institution_table(w: Window) -> pd.DataFrame
    # node_id, n_publications, n_publications_multi, partners, strength, tier, component, in_lcc

def subsample_draws(w, m, n_repeats, seed) -> pd.DataFrame # one row per draw: metrics, tier shares
def summarize_draws(draws) -> pd.DataFrame                 # mean, median, p2_5, p97_5 per metric
def draw_differences(a, b) -> pd.DataFrame                 # draw-by-draw b - a, percentiles

class SetCurveball:
    def __init__(self, rows: Sequence[Sequence[int]], rng: np.random.Generator): ...
    def run(self, n_trades: int) -> None: ...
    def csr(self) -> tuple[np.ndarray, np.ndarray]: ...
    # attributes trades and swaps, as mixing_v2_1.Curveball
def null_samples(w, n, burn_in, thin, seed, names) -> tuple[np.ndarray, dict]
def null_rows(w, observed: dict, samples: np.ndarray, names) -> pd.DataFrame
def chain_row(w, record: dict, samples: np.ndarray, names) -> dict   # mixing check

def tier_of(partners: np.ndarray) -> np.ndarray
def transition_row(prev: Window, curr: Window, earlier: set[str]) -> dict
def matched_transitions(prev, curr, m, n_repeats, seed) -> pd.DataFrame
def tier_transition_counts(windows: Sequence[Window]) -> pd.DataFrame  # Absent state included

def unit_pair_table(occ, nodes, codes=None) -> pd.DataFrame
    # one row per eligible publication (>= 2 distinct units): n_units, pairs and 1/(n-1) weights by
    # kind (within, between, unknown), has_within, has_between, labeled and same-domain pairs
def within_between_rows(upt, windows, group=None, seed=20261303, n_boot=1000) -> pd.DataFrame
def string_institutions(string_units, nodes) -> pd.Series   # raw_string -> frozenset of nodes
def tie_class(a: frozenset, b: frozenset) -> str            # within, between, partial, unknown
def rebuild_submitted(publications, periods) -> dict        # in memory: graph + each tie's PMIDs
def check_rebuild(frozen: nx.Graph, rebuilt: nx.Graph) -> dict   # nodes, edges, weights equal
def submitted_tie_rows(graphs, rebuilt, string_inst, meeting_abstract_pmids) -> pd.DataFrame
def institution_domain_nodes(occ, nodes, codes) -> pd.DataFrame  # zoom-in network nodes

def run_network(cohort, occ, codes, institutions, periods, settings, nsettings,
                strata=None, variants=VARIANTS, workers=1, progress=None) -> dict
```

Notes on the method:
- **The curveball trade.** The curveball trades rows (publications), each a Python set of column indices. A trade:
  1. picks two distinct rows;
  2. pools the institutions the two rows do not share;
  3. gives the first row a uniform random subset of the pool, as large as its own unshared set;
  4. gives the second row the rest.

  Row and column sums stay fixed.
- **Its random numbers.** The window's Generator seeds one random.Random with its first integers(0, 2**63) draw. That Random drives randrange for the pair and sample on the sorted pool.
- **The metric pass.**
  - Build the CSR incidence (rows by institutions) and the binary projection A = (B.T @ B), with the diagonal removed.
  - Components come from scipy.sparse.csgraph.connected_components, and degrees from np.diff(A.indptr).
  - Triangles = (A @ A).multiply(A).sum() / 6, and transitivity = 3 x triangles / sum of d(d-1)/2.
  - Single-publication components: map each k >= 2 row to its component and count rows per component with np.bincount.
- **rebuild_submitted** uses network_metrics.build_collaboration_graph on the institutions column of publications.parquet, per submitted period from 2016. The submitted 1988-2015 graph is not used (A1).

### 5.2 Output tables

All paths are under the stage folder. variant is one of VARIANTS.

| File | Columns |
|---|---|
| a3_network/network_by_window.csv | family, window, start_year, end_year, variant, the a3 metric list (n_publications_network_series ... mean_local_clustering), n_units_unidentified, n_occurrences_unidentified |
| a3_network/partners_distribution.csv | family, window, variant, partners_bin (0, 1, 2, 3-4, 5-9, 10-19, 20+), n_institutions, share |
| a3_network/top_institutions.csv | window, variant, rank_by (partners, strength), rank, institution_id, id_kind, institution_name, country_code, n_publications, partners, strength |
| a3_network/institutions_by_period.csv | window, institution_id, id_kind, n_publications, n_publications_multi, partners, strength, tier, in_lcc (main variant, periods only) |
| a2_structure/windows.csv | family, window, start_year, end_year, variant, n_rows, m, n_repeats, seed_key |
| a2_structure/subsample_summary.csv | family, window, variant, m, metric, mean, median, p2_5, p97_5, n_repeats |
| a2_structure/subsample_differences.csv | family, variant, window_from, window_to, metric, mean_difference, p2_5, p97_5 |
| a4_null/null_by_window.csv | family, window, variant, metric, role (decided or proposed), observed, null_mean, null_sd, z, p_two_sided, band_lo, band_hi, observed_over_expected, constant, n_samples |
| a4_null/chains_by_window.csv | family, window, variant, n_rows, n_institutions, burn_in_trades, thin_trades, n_trades, n_trades_with_a_swap, seconds, seed_key, largest_half_difference, lag1_lcc_share, lag1_transitivity |
| a7_participation/tiers_by_window.csv | family, window, variant, basis (full, size_matched), tier, n_institutions (full), share, p2_5, p97_5, m |
| a7_participation/retention.csv | window_from, window_to, variant, basis, n_from, n_to, n_both, retention, exit, entry, new_since_2016 (with p2_5 and p97_5 when size-matched) |
| a7_participation/tier_transitions.csv | pair_index, window_from, window_to, state_from, state_to, n_institutions |
| a13_within_between/pairs_by_window.csv | family, window, variant, group_kind (all, stratum), group, n_eligible, n_with_within, share_with_within, n_with_between, share_with_between, n_with_both, share_with_both (each share with Wilson and bootstrap bounds), weight_share_within, weight_share_between, weight_share_unknown (bootstrap bounds), n_pairs_within, n_pairs_between, n_pairs_unknown |
| a13_within_between/same_domain_by_kind.csv | window, kind (within, between), n_labeled_pairs, n_same_domain, share, Wilson bounds |
| a13_within_between/submitted_ties.csv | period, basis (tie_instances, distinct_edges), meeting_abstracts (included, excluded), n_total, n_within, n_between, n_partial, n_unknown, and their shares |
| a13_within_between/submitted_rebuild_check.json | per period: nodes_equal, edges_equal, weights_equal, n_nodes, n_edges, total_weight |
| a13_within_between/institution_domain_network.csv | window, then the network_by_window columns for the institution x code network |

### 5.3 Tests (synthetic, known answers)

1. **Each institution gets incident weight 1.**
   - Fixture: papers P1 {A, B, C}, P2 {A, B}, P3 {D}, and P4 with two units both at A.
   - Edges: AB 1.5 on 2 publications, AC 0.5, BC 0.5.
   - Strength: A 2, B 2, C 1, D 0. Partners: A 2, B 2, C 2, D 0. P4 has k = 1 and adds no edge.
   - Components: 2 in all, 1 with two or more institutions. LCC share 3/4, and 1 among connected institutions.
   - Transitivity 1 (one triangle, three triples). Isolate share 1/4. Repeat-edge share 1/3.
   - The ABC component is not a single-publication component (P1 and P2 both feed it).
2. **The scipy pass equals networkx.** On 50 random small bipartite matrices, these agree to 1e-12: components, LCC size, transitivity (nx.transitivity) and mean local clustering (nx.average_clustering over nodes with two or more partners).
3. **Curveball keeps both margins.** After 10,000 trades on a random 30 x 40 matrix, every row size and column sum is unchanged, and no row holds an institution twice. Fault guarded: a trade that duplicates or drops an institution.
4. **Curveball samples uniformly.** On rows {A, B}, {C}, {A, C} (row sums 2, 1, 2; column sums A 2, B 1, C 2), enumerate every matrix with these margins by brute force. 20,000 thinned samples hit each within a chi-square bound (seeded, p > 0.001).
5. **Determinism.** Two runs with one seed give identical samples. A window's samples are the same run alone or with other windows.
6. **A 3-institution paper's ties.**
   - Fixture: units u1 at A (V05), u2 at A (V08), u3 at B (V01), u4 at C (V23).
   - Institution network: k = 3, three pairs at 1/2.
   - A13: n = 4, six pairs at 1/3. One pair is within (u1-u2), five are between: within weight 1/3, between 5/3.
   - With u4 unidentified instead: within 1/3 (u1-u2), between 2/3 (u1-u3, u2-u3), unknown 1 (the three pairs with u4). The institution network then has k = 2, with AB weight 1.
7. **Within and between on a two-department paper.**
   - Fixture: "Department of Ophthalmology, Stanford" (V05) and "Department of Medicine, Stanford" (V08), both at one ROR ID.
   - Institution network: one node, no edge.
   - A13: one within pair of weight 1, no between pair.
   - The submitted-ties classifier puts the two strings' tie in within.
8. **Split strings in the submitted ties.**
   - Fixture: s1 splits into units at A and B; s2 is at A; s3 at C; s4 has no identified unit.
   - s1-s2 is partial. s1-s3 and s2-s3 are between.
   - Two different strings both only at A are within. Any pair with s4 is unknown.
9. **The rebuild check stops on a mismatch.** A frozen graph with one weight changed fails check_rebuild, and the stage refuses.
10. **Tiers.** Partners 0, 1, 2, 3, 9, 10 give no partner, 1-2, 1-2, 3-9, 3-9, 10 or more.
11. **Retention.** Present in t {A, B, C, D} and in t+1 {B, C, E}: retention 0.5, exit 0.5, entry 1/3. E is new since 2016 when no earlier period holds it.
12. **The m rule.** 2,264 gives 2,000; 427 gives 380; 931 gives 830; 95 gives 85. Fewer than 2 rows is refused.
13. **Null statistics.** Observed 5 against samples 3, 4, 5, 6, 7 gives z = 0 and p = 1. A constant null gives an empty z and constant = true.
14. **Variants.** s03 replaces a ROR node by its top parent and leaves a local ID alone. s06 drops local IDs. Neither changes the unit table.
15. **Unidentified units.** A unit with id_kind none is never a node and is counted. A paper whose only units are unidentified is k = 0: not a row, and counted.

## 6. Builder G: geofund_v2_1.py

### 6.1 Functions

```python
WHO_REGIONS = ("AFRO", "AMRO", "EMRO", "EURO", "SEARO", "WPRO")
WHO_FIXES = {"CZ": "EURO", "MD": "EURO", "RU": "EURO", "TR": "EURO", "XK": "EURO",
             "LI": "EURO", "KP": "SEARO", "HK": "WPRO", "MO": "WPRO", "TW": "WPRO",
             "GG": "EURO", "GI": "EURO", "JE": "EURO", "GL": "EURO", "RE": "EURO",
             "PR": "AMRO", "CW": "AMRO", "GP": "AMRO", "GU": "WPRO"}
def who_region_table(codes: Iterable[str]) -> pd.DataFrame  # alpha2, name, who_region, basis
def who_region(alpha2: str) -> str

@dataclass(frozen=True)
class GeoFundSettings: ...
def geofund_settings(cfg) -> GeoFundSettings

def read_dump(zip_bytes: bytes) -> pd.DataFrame
    # ror_id, status, types (sorted, "|"-joined), country_code, admin1_code, admin1_name, n_locations
def unit_types(institutions, dump) -> pd.DataFrame
    # unit_id, id_kind, types ("" for local and none), healthcare_not_education (bool)
def unit_admin1(institutions, dump, unit_country) -> pd.DataFrame
    # unit_id, admin1_code, admin1_name, basis (ror, not_recorded, country_differs)

def publication_countries(occ, unit_country, cohort) -> pd.DataFrame
    # pmid, year, in_publication_series, in_network_series, countries (tuple), n_countries,
    # status (resolved, no_units, units_unresolved, ambiguous_only)
def country_by_year(pc, window) -> pd.DataFrame
def multinational_by_year(pc, window, seed, n_boot) -> pd.DataFrame
def unresolved_by_year(pc, window) -> pd.DataFrame
def region_by_window(pc, windows, seed, n_boot) -> pd.DataFrame
def pairs_by_window(pc, windows, level: str, keep=None) -> pd.DataFrame   # region or country
def leading_countries(pc, window=(2016, 2025), n=10, always=("US",)) -> dict
def us_series(pc, window) -> tuple[pd.DataFrame, dict]   # growth via analysis_v2_1.growth_fit
def admin1_tables(occ, admin1, pc, leading, windows) -> tuple[pd.DataFrame, pd.DataFrame]
def corresponding_proxy(occ, string_removals, unit_country, cohort) -> pd.DataFrame
    # pmid, n_email_strings, proxy_country (or NA), reason (one_country, several, none_resolved, no_email)
def corresponding_coverage(proxy, cohort, window, threshold) -> dict
def missingness_by_group(occ, codes, unit_country, unit_types, leading, window) -> dict

def funding_strata(funding, cohort) -> pd.Series     # pmid -> label, the three labels exactly
def strata_by_year(funding, cohort, seed, n_boot) -> pd.DataFrame
def stratum_measures(per_pub: pd.DataFrame, per_inst: pd.DataFrame, windows, seed, n_boot) -> pd.DataFrame
    # per_pub and per_inst come from the driver (network_v2_1 outputs joined to strata)
def grant_reporting(funding, pc, cohort, leading, seed, n_boot) -> tuple[pd.DataFrame, pd.DataFrame]

def run_geofund(cohort, occ, codes, institutions, unit_country, funding, string_removals,
                dump, periods, settings, gsettings) -> dict
```

### 6.2 Output tables

| File | Columns |
|---|---|
| a9_geography/who_region_map.csv | alpha2, name, who_region, basis (name_map, hand_fix, territory) |
| a9_geography/country_status_by_year.csv | year, series, n_publications, n_resolved, n_no_units, n_units_unresolved, n_ambiguous_only, shares |
| a9_geography/country_by_year.csv | year, country_code, who_region, whole, fractional, share_whole, share_fractional (denominator: resolved publications), Wilson and bootstrap bounds for share_whole |
| a9_geography/multinational_by_year.csv | year, n_resolved, n_multinational, share, bounds, n_multiregion, share_multiregion |
| a9_geography/unresolved_by_year.csv | year, n_publication_series, n_unresolved by reason, share |
| a9_geography/who_region_by_window.csv | family, window, region, whole, fractional, share_whole, bounds |
| a9_geography/region_pairs_by_window.csv and country_pairs_by_window.csv | window, a, b, n_publications |
| a9_geography/leading_countries.json | rule, list, ranks, whole and fractional totals |
| a9_geography/us_series.csv and us_growth.json | year, whole, fractional, share_whole, bounds; the growth rate with its 95% CI |
| a9_geography/admin1_by_window.csv | country_code, admin1_code, admin1_name, window, whole, share_within_country |
| a9_geography/admin1_coverage.csv | country_code, window, n_publications, n_with_ror_unit_in_country, n_with_admin1, coverage |
| a9_geography/corresponding_author_coverage.json | definition, threshold, n, n_with_proxy, coverage, counts by reason, runs (bool) |
| domain_composition/missingness_by_country.csv and missingness_by_institution_type.csv | group, n_units, n_v23, n_unresolved, n_unclassified, shares with Wilson bounds; the same on occurrences |
| a10_funding/strata_by_year.csv | year, series, stratum, n, share, bounds, and the category_detail split of US federal |
| a10_funding/stratum_measures.csv | window, stratum, level (institution, publication), measure, n, mean, mean_lo, mean_hi, median, median_lo, median_hi |
| a10_funding/grant_reporting_by_year.csv and grant_reporting_by_country.csv | year (or country and window), n, n_with_grant, share, bounds |

The driver computes the network metrics per stratum with network_v2_1 on each stratum's publications. They go to a10_funding/network_by_stratum.csv, full and size-matched, with the network_by_window columns plus stratum and basis.

### 6.3 Tests (synthetic, known answers)

1. **Whole and fractional counting.**
   - A paper with units in US, US and GB: whole US 1 and GB 1, fractional 0.5 each, multinational.
   - A paper with a US unit and an ambiguous unit: US 1, not multinational.
   - A paper with no resolved unit: unresolved, reason units_unresolved.
   - A publication-series paper outside the unit table: reason no_units.
2. **WHO map faults.**
   - CZ, RU and TR reached Unknown through the name map; now each is EURO.
   - TW, HK and MO are WPRO. GU is WPRO and PR is AMRO.
   - In a fixture of all 160 codes, every code gets a region, and no region outside WHO_REGIONS appears.
3. **Leading countries.** The list is fixed once on the pooled window. A tie is broken by fractional count, then by code. The US is reported when it ranks eleventh.
4. **admin1.**
   - A ROR unit whose record lies in California and whose L8 country is US gets California.
   - A local-ID unit gets not_recorded.
   - A ROR unit whose record country differs from its L8 country gets country_differs.
5. **Healthcare types.** Types {healthcare} is true; {healthcare, education} false; {education} false. Local and none rows are false.
6. **Corresponding-author proxy.**
   - An e-mail on a string whose units are in CN gives CN.
   - E-mails on a US string and a GB string give none (several). No e-mail gives none.
   - Coverage on these three is 1/3.
   - Fault guarded: a string with and without its e-mail suffix is one unit (CLAUDE.md), so it is never counted twice.
7. **Funding labels.**
   - The three labels pass through verbatim. Any other label, or a PMID missing from the cohort, is refused.
   - "no grant recorded in PubMed" appears in every output exactly so.
   - A publication with US federal and other grants is US federal.
8. **Medians beside means.** On a fixture with a skewed per-publication measure, mean and median differ and both carry bootstrap bounds. A stratum with one publication gets empty bounds, not an error.

## 7. Integrator: additions to analysis_v2_1.py and mixing_v2_1.py

**A6 institutions term (analysis_v2_1).**
- Add INSTITUTION_STRATA = ("0-1", "2", "3-4", "5+") and institution_stratum(k).
- publication_table(..., n_institutions: pd.Series | None = None) adds the column when given. Without it, nothing changes.
- fit_size_model(..., institutions_term="after_L3" | "strata"):
  - With "strata", cells are year x unit stratum x institution stratum, and the reference is the joint pooled distribution.
  - Unit stratum "2" stays the structural zero.
- settings_from_protocol still refuses anything but after_L3 in the old key. A new parser, institution_level_settings(cfg), reads institution_level.a6_institutions_term and the s05 and s08 items.
- Tests:
  - Categories at 0, 1, 2, 3, 4, 5 and 9 institutions.
  - On synthetic data where the outcome depends only on the institutions count, the standardized annual series is flat with the term and not flat without it.
  - The units-only outputs are unchanged by the new argument.

**A5 within and between (mixing_v2_1).**
- block_spec_from_settings(settings, block_settings) returns the paper-level chain settings with seed 20261305. It refuses a block seed equal to the paper-level seed.
- hub_rows is run for the block kinds (within and between), with partner papers per kind.
- A group-level run of the paper-level and block references through a code map, for the hub test on group C (V08-V12) or on v1 General Clinical Medicine (question 3).
- Tests:
  - The two-department paper (section 5.3, test 7) gives one within pair V05-V08 and no between pair.
  - Block margins are preserved.
  - The block seed differs from the paper-level seed.

**A11 domain sensitivities (analysis_v2_1).**
- s05_codes(codes, healthcare_unit_ids, target) returns a copy of the codes with V23 replaced by the target for those units. The healthcare unit IDs come from geofund_v2_1.unit_types, through the driver.
- s08 uses a unit-level v1 label function:
  - The driver loads the Crosswalk class of scripts/revision/l7a_anchor.py (as it loads l7_draw_final) and builds it with registry_applied=True. Each unit's registry types come from unit_types.
  - The obstetrics branch is added only if the first author says so (question 5). Its patterns then live in the analysis protocol's s08 block, so the signed-off crosswalk file and the finished L7a anchor are untouched.
- Tests:
  - s05 recodes only V23 units at healthcare-not-education ROR records; a local-ID V23 unit stays V23.
  - s08 sends V23 at a healthcare record to General_Clinical_Medicine, and V23 at a local ID to the medical-school branch or Other.

## 8. Driver: a_run_v2_1.py --stage institutions --label {provisional, validated, frozen}

**What it runs.**
- Everything in one run (plan A12): the domain steps as the audited stage did, the two D8 references, and every institution-level step.
- Domain outputs this block does not change must equal the audited stage's files, or the run stops. They are:
  - a1_a2_counts/;
  - domain_composition/, except the two new missingness files;
  - a5_span/;
  - the units-only A6 outputs, written to a6_size_units_only/;
  - the domain sensitivities in a11_sensitivity/.

**Inputs and checks, before anything is computed.**
- Everything the audited stage checks: clean tree, protocol status, labeling run finished and locked, the L1 manifest, the overrides.
- The L3 tables: the sha256 of unit_institution_all.parquet and local_registry_v2_1.parquet equals the outputs entries of outputs_v2/l3_local/assemble_manifest.json. The dump zip's md5 equals that manifest's inputs.dump.md5, and its sha256 is recorded.
- The L8 table: the sha256 of unit_country_final.parquet equals outputs_sha256 in outputs_v2/l8_countries/final/manifest.json. That manifest's inputs (units, occurrences, cohort, institutions) equal the files on disk.
- The L9 table: the sha256 of publication_funding.parquet equals outputs_v2/l9_funders/manifest.json, and its cohort input equals the cohort on disk.
- Join checks:
  - One row per unit in the institution and country tables.
  - Every ROR ID and top parent is in the dump, and every local ID is in the registry.
  - The funding PMIDs equal the cohort's.
- The sha256 of string_units.parquet, string_removals.parquet, data/processed/publications.parquet, the five submitted graphml files and the two submitted tables is recorded. The rebuild check (section 5.3, test 9) must pass.
- `validated` label only:
  - outputs_v2/checks_v2_1/score/results.json exists, and its L3 gate result is recorded in the manifest.
  - Every item of the protocol block reads decided.
  - The rule for a missed gate (question 2) is applied.
- `frozen` label only: the L10 release record exists, and every input's sha256 equals it.

**Writes, once.**
- The run writes outputs_v2/analysis_v2_1/institutions_<label>/, made read-only and logged in runs.log. It is never written again, as with the domain stages.
- MANIFEST.json holds:
  - the sha256 of every input and output;
  - the protocol block's sha256 and each item's status;
  - the commit, the seeds and the library versions;
  - run times per step, and the label's meaning.

**Re-running.**
- A new label re-runs everything and writes comparison_with_<previous label>.csv. It holds each summary quantity under both labels and the material-change flag: the decided rule, plus the network rule in a11_deferred.material_change_network.
- The L3 validation and the L10 freeze change nothing in the code. They change inputs or statuses, which the label records.

**Parallel work.**
- A process pool (8 workers by default) runs one task per (window, variant) for the nulls and the subsamples.
- Each task seeds its own stream, so results do not depend on the number of workers.
- A test runs two windows with 1 and with 3 workers and compares the outputs byte for byte.

## 9. Compute budget

Synthetic benchmark, no real data: one core of an Apple M3 Pro, scipy 1.16, numpy, Python sets.

| Synthetic window | Metric pass | 5 trades per row | 20 trades per row | 1,000 null samples |
|---|---|---|---|---|
| 2,300 publications, 6,400 institutions present | 33 ms | 38 ms | 156 ms | about 1.2 minutes |
| 3,700 publications, 11,200 institutions present | 57 ms | 60 ms | 237 ms | about 2.0 minutes |

- networkx.transitivity alone took 0.46 seconds on the larger graph, against 0.057 seconds for the whole scipy pass. networkx is therefore used only in tests.
- numba is installed but is not a project dependency, and it is not needed.

Estimate for the stage. It allows twice the synthetic times for the real heavy-tailed papers; the 130-affiliation record alone gives about 8,400 pairs.

| Step | Work | One core | 8 workers |
|---|---|---|---|
| A4 null, main | 5 periods and 10 years, 1,000 samples each | 30-60 min | 5-10 min |
| A4 null, sensitivities | s01 (one new window), s02, s03 and s06 on the periods | 40-80 min | 6-12 min |
| A2 subsampling, with the A7 tiers on the same draws | 24 windows x 1,000 at m; sensitivities on the periods | 15-25 min | 3-5 min |
| A7 matched retention | 4 transitions x 1,000 pairs | under 2 min | under 1 min |
| A5 block reference | 6 windows; s03 and s06 | 10-15 min | 3-5 min |
| A10 size-matched strata | 3 strata x 6 windows x 1,000 | about 5 min | about 1 min |
| A6, A9, A10 and A13 bootstraps; s07; the rebuild check | | 10-15 min | 5-10 min |
| Total | | about 2 to 4 hours | about 30 to 45 minutes |

Memory stays small: a sample keeps only its metric vector, never the matrix.

## 10. Manuscript outputs each step feeds

| Step | Outputs | Manuscript |
|---|---|---|
| A1, A3 | annual counts; network_by_window (publications, institution mentions, institutions, ties) | Fig. 1a; Table 2 |
| A3, A4, A2, A8 | LCC share, components, transitivity, partners, with null bands and size-matched intervals | Fig. 1b; Table 3; Supplementary null-model and annual/rolling tables (M8) |
| A7 | tiers and retention | Fig. 2 (question 1); Supplementary tier transitions |
| A5, A6, hub | span by size stratum, the standardized annual series, pair O/E within and between, hub statistics | Fig. 3; Results on domain mixing |
| A13 | within/between shares by period and stratum; the share of submitted ties within one institution | Results on collaboration within and between institutions; Supplementary table; response to R2-1 |
| A9 | WHO region shares by period; the leading region | Fig. 4; Table 4; Supplementary Table S5 |
| A9 | country series; the US series with growth | Supplementary annual country counts; response to R2-7 |
| A9 | admin1 tables; corresponding-author coverage (s12, or not run) | Supplement; response to a co-author |
| A10 | network_by_stratum (pooled), medians beside means, within/between by stratum, grant reporting | Table 5; Supplementary grant reporting by country and year |
| Missingness | by country and by institution type | Supplementary residual missingness table; response to R3-4 |
| A11 | s01-s05 beside the result each tests; s06, s07, s08 and s12 | Main text (s01-s05); Supplementary sensitivity tables |

## 11. Questions only the first author can answer

1. **Fig. 2.** The tiers become fixed partner counts: no partner, 1-2, 3-9, 10 or more.
   - Example: an institution with 4 distinct partners is in the 3-9 tier in every window.
   - (a, recommended) Rebuild Fig. 2 as two panels: tier shares by period on size-matched windows with intervals, and retention and entry by transition. The alluvial chart moves to the supplement.
   - (b) Rebuild the alluvial chart with fixed tiers as Fig. 2.
   - (c) Drop Fig. 2 and give tiers and retention in a supplementary table.
2. **A missed L3 gate.** The analysis runs before the 300 Opus checks and your 50 are scored. The gate is 95% correct.
   - Example: the local route scores 88 of 100 and the first round 98 of 100.
   - (a, recommended) Keep every route in the main network and re-run under the validated label. Move s06 (ROR only) into the main text beside every network result, and name the miss in the Limitations.
   - (b) Treat the failing route's units as not identifiable in the main network and re-run. The all-routes network becomes a sensitivity.
   - (c) Fix that route's rules, re-run L3 and its check, then the analysis. This takes a day or more, against the 7 December due date.
3. **What "clinical medicine" means in the hub test.** The submission called General Clinical Medicine the principal hub, and v2.1 narrowed V08 to general and internal medicine and primary care.
   - Example: a paper joining a surgery department (V09) and a computing department (V01) is a clinical-medicine pairing under group C, but not under V08 alone.
   - (a, recommended) Group C (V08-V12) as the test, with V08 alone and v1 General Clinical Medicine as checks.
   - (b) V08 alone.
   - (c) Groups B and C: all clinical specialties, endocrinology included.
4. **The s05 target code.** s05 counts a "Unit not specified" unit at a healthcare organization (ROR type healthcare, not education) as clinical.
   - Example: a paper lists "Department of Ophthalmology, Stanford University" (V05) and "Kaiser Permanente" (V23, healthcare).
   - (a, recommended) V08, as codebook rule 5 already codes a medical center (C23). A paper with V08 and such a hospital keeps one clinical domain.
   - (b) A separate clinical code outside V01-V22, which adds a domain to such a paper's span.
   - (c) Run s05 only at the eight-group level (group C).
5. **s08 and change C31.** v2.1 moved obstetrics, gynecology and women's health from V07 to V10. The crosswalk sends V10 to General Clinical Medicine, while v1 put these units in Pediatrics & Maternal Health.
   - Example: "Department of Obstetrics and Gynecology" was v1 Pediatrics_Maternal_Health and becomes General_Clinical_Medicine through the crosswalk.
   - (a, recommended) Add an obstetrics and women's health branch for s08 only. Its patterns are written into the analysis protocol before s08 is computed, and the signed-off crosswalk and the finished L7a anchor stay as they are.
   - (b) Run s08 with the crosswalk as signed off, and report the misfit with its count.
6. **The corresponding-author threshold.** The proxy is the country of the affiliation that carries an e-mail address. An earlier diagnostic saw an e-mail on about 35% of 2016-2025 publications, so this threshold is being set after that number was seen.
   - Example: an e-mail on one Chinese affiliation gives China. E-mails on a US and a UK affiliation, or none at all, give no proxy.
   - (a, recommended) Run s12 only if at least 80% of 2016-2025 network-series publications get a proxy country. Otherwise, report the coverage and that s12 was not run.
   - (b) Run it on the covered subset whatever the coverage, labeled descriptive.
   - (c) Use the first author's country instead. This needs a PubMed XML re-fetch in your terminal and its own coverage check.

## 12. Proposed items to accept as a list

Every item marked proposed in institution_level of config/analysis_v2_1.yaml, besides the six questions:

- **A3:**
  - unidentified units out and counted; k = 0 publications counted, not rows;
  - LCC share over all institutions, with the share among connected institutions beside it;
  - binary transitivity primary and mean local clustering secondary, with weighted clustering only in s07;
  - degree as distinct partners, with strength reported apart;
  - the metric list and the top-25 tables.
- **A2:**
  - a rolling step of one year;
  - the subsample population and draws;
  - the m rule: 0.9 x the smallest window, two significant figures down, one m per family;
  - seed 20261301, and the pooled window for A10 and A13 only.
- **A4:**
  - k = 1 rows in the matrix;
  - burn-in of 20 and thinning of 5 trades per row;
  - nulls for the periods and the years, and the proposed extra metrics;
  - z, p, band and observed/expected, and the mixing check;
  - seed 20261302 and the random-number scheme.
- **A5:** block seed 20261305; the periods and the pooled window; the A3 node map; the hub rule; same-domain shares.
- **A6:** the institution count, its four categories, the model, the joint reference, and the units-only check.
- **A7:** the tiers, size-matched shares, presence, retention on full and size-matched windows, new since 2016, and tier transitions.
- **A8:** subsampling intervals; bootstraps for fractional shares and means; the annual trend test; no multiplicity adjustment; seeds 20261303 and 20261304.
- **A9:**
  - publication countries; collaboration on the network series;
  - whole counting with an equal-split fractional count, and the denominator;
  - the multinational and unresolved series;
  - the WHO table with its 19 hand-set codes; admin1 from ROR;
  - the leading-countries rule and collaboration by region;
  - the corresponding-author proxy and its coverage;
  - missingness by country and institution type.
- **A10:** the pooled window as main, size-matched network metrics, the measures, and the grant-reporting details.
- **A13:** unknown pairs, the eligible papers, 1/(n_units - 1) weighting, the extra shares, year and pooled windows, the institution x code network, and the submitted-ties method.
- **A11:** the s01 windows; the outputs of s02, s03, s05, s06 and s07; the s08 registry branch; the s12 rule; the network material-change rule.
- **A12:** the stage, its labels, its checks and the re-run comparison; the compute approach.