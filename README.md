# AI in Diabetes: Institutional Collaboration Networks

Code for the revised analysis of the paper *Temporal Institutional Network Analysis of the Global
Evolution of Artificial Intelligence Research in Diabetes* (npj Digital Medicine, under revision).

The study maps AI-related diabetes research on PubMed (16,953 publications, 1988–2025) to
harmonized institutions (Research Organization Registry and a local registry) and to 22
disciplinary domains, and analyzes the institutional collaboration networks of 2016–2025: size,
cohesion against a null model, participation and retention, interdisciplinarity and domain mixing,
geography and funding.

## Status

This first push holds the **code**: the revision pipeline (`src/ai_diabetology/`,
`scripts/revision/`), its configuration and protocol files (`config/`), and the test suite
(`tests/`). The label tables, the final run's outputs, the figures and tables, the interactive
network explorer, the labeling pages and the supplementary materials follow in release
**v2.0.0**, with a Zenodo data record for the large files.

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
