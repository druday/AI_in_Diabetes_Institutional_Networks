# manuscript_v13: the generated materials of the paper

The figures, tables and network explorer of the paper (manuscript version 13), each written by a
script from the result files in `outputs_v2/`. The manuscript text itself is not in this
repository; the Supplementary Information is `supplements/01_Supplementary_Information.docx`.

| Folder | What it holds | Written by |
| --- | --- | --- |
| `figures/` | Figs. 1–4 and Supplementary Figs. 1–7 (PNG and PDF), with the source data of every panel (`source_data/`) | `scripts/revision/make_figures_v12.py --out manuscript_v13` (`make figures`) |
| `tables_main/` | Tables 1–3 (`make figures`) and Table 4 | Tables 1–3: `make_figures_v12.py`; Table 4: `scripts/revision/build_si_tables_v13.py` |
| `tables_si/` | Supplementary Tables 1–12 as Markdown, with their build manifest | `scripts/revision/build_si_tables_v13.py` |
| `network_explorer/` | Supplementary Data 1: the interactive network explorer (`network_explorer.html`, opens in any current browser), its data files (`data/`), its automated check (`check.json`, `check_report.json`) and the manifest of the GraphML files, which are in the data record (`graphml/`) | `scripts/revision/build_network_explorer.py` (`make explorer`) |

Notes:

- The figures and tables were built in the folder of the previous draft and copied unchanged, so
  `figures/manifest.json` and `tables_main/manifest.json` name their outputs under
  `manuscript_v12/` and the explorer's manifests name `manuscript_v11/`; the SHA-256 values match
  the files here. A rebuild with `make figures` gives byte-identical figures and tables and
  rewrites the two manifests with `manuscript_v13/` paths.
- `tables_main/table4_sensitivity_sources.md` was written by the v12 layer of the table builder
  (run through `build_si_tables_v13.py`); its rows are those of Table 4, which was main Table 6 in
  manuscript version 11.
- `figures/manifest.json` maps the build's names `sfig6` and `sfig7` to the final numbers: the
  file `sfig6` is Supplementary Fig. 6 (the four definitions of the node) and `sfig7` Supplementary
  Fig. 7 (the interdisciplinarity trend).
- The explorer's About panel names `outputs/networks_html/`, the interactive pages of the
  submitted analysis, which are in release v1.0.0 of the earlier repository. Its registry legend
  ("ROR affiliation match", "ROR dump, offline match", "Local registry") corresponds to the paper's
  "ROR's matcher", "offline link" and "local identifier". Its optional coloring by Louvain
  communities only arranges the display; it is not a result of the analysis.
- Table 4 and the Supplementary Tables also read the authors' revision record and their record of
  the Supplementary Notes removed from the paper, which are not published
  (`RELEASE_MANIFEST.json`, `inputs`), and the ROR data dump.
