# AI in Diabetes: Institutional Collaboration Networks

Code for the revised analysis of the paper *Temporal Institutional Network Analysis of the Global
Evolution of Artificial Intelligence Research in Diabetes* (npj Digital Medicine, under revision).

The study maps AI-related diabetes research on PubMed (16,953 publications, 1988–2025) to
harmonized institutions (Research Organization Registry and a local registry) and to 22
disciplinary domains, and analyzes the institutional collaboration networks of 2016–2025: size,
cohesion against a null model, participation and retention, interdisciplinarity and domain mixing,
geography and funding.

## Status

Here so far:

- **Code**: the revision pipeline (`src/ai_diabetology/`, `scripts/revision/`), its
  configuration and protocol files (`config/`), and the test suite (`tests/`).
- **Figures**: `manuscript_v7/figures/`. Main-text Figs. 1–4 and Supplementary Figs. 1–5 as
  PDF and PNG, their source data (`source_data/`), and `manifest.json`, which names the run and
  the checksum of every input each figure was drawn from.
- **Network explorer** (Supplementary Data 13):
  `manuscript_v7/network_explorer/network_explorer.html`. It shows the institution networks of
  each period and funding stratum, and the labeling-unit networks. Download the file and open
  it in a browser. It loads sigma.js 2.4.0 and graphology 0.25.4 from cdnjs, so it needs an
  internet connection. `check_report.json` records the check of every view against the
  analysis tables.
- **Labeling pages**:
  - `outputs_v2/l7_gold/record_v4/gold_standard_record.html` (Supplementary Data 1): the
    revision record, covering the reference standard, both raters' labels (pseudonymous, as
    rater A and rater B), their settlement, and the checks of institutions, countries and
    funders. Its data files are in `data/`.
  - `outputs_v2/l6_audit/page/rater_A.html`: the labeling page used for the human audit,
    without data.

Still to come in release **v2.0.0**: the label tables, the final run's outputs, the tables, the
Supplementary Information, a map of every supplement, and a Zenodo data record for the large
files.

## Earlier version

The submitted analysis is archived as release v1.0.0 of
[AI_in_Diabetes_Trends_1988_2025](https://github.com/druday/AI_in_Diabetes_Trends_1988_2025)
(doi:10.5281/zenodo.24089677). Its networks were drawn on raw affiliation strings; this
repository supersedes that analysis.

## Running the tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

Tests that need the data tables skip when the data are absent.

## License

Code: MIT (see `LICENSE`). Data, when added: CC BY 4.0.
