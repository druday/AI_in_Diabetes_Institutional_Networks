> **Provenance only; not the method of the revised paper.** This folder is the affiliation classifier of the submitted analysis (May 2026): OpenAI gpt-5-mini, 13 labels, one label per raw affiliation string. It is kept so the submitted results can be traced. The revised paper labels each listed unit with Claude Sonnet 5.5 (two independent passes) and Claude Opus 5.5 (adjudication) under codebook version 2.1 (`config/prompts/codebook_v2_1_prompt.md`; `scripts/revision/l5_label.py` with `config/protocol_v2_1.yaml`). The instructions below were not re-run for this release: they need `data/processed/publications.parquet` and `data/llm/`, which are not published, and an OpenAI API key.

# LLM Affiliation Classification Sidecar

This sidecar adds a reproducible OpenAI-based affiliation classifier on top of the completed AI-in-Diabetology pipeline.

It classifies each **unique raw affiliation string once** with `gpt-5-mini`, caches every response, generates a review queue for uncertain cases, and writes a full parallel LLM-typed analysis tree under `outputs_llm/`.

The default full-corpus path is now **parallel sync classification via the Responses API**. The Batch API path remains available as an option.

## Requirements

- Main pipeline already completed
- `data/processed/publications.parquet` present
- `OPENAI_API_KEY` set in the environment

You can add the key next to the existing NCBI variables:

```bash
cp .env.example .env
# edit .env and set OPENAI_API_KEY
set -a; source .env; set +a
```

## Config

Default config:

`sidecars/llm_affiliation_classification/config/sidecar.yaml`

Key defaults:

- model: `gpt-5-mini`
- confidence review threshold: `0.70`
- output root: `outputs_llm/`
- cache root: `data/llm/cache/`

## Commands

### Default parallel sync workflow

Classify unique affiliations directly with concurrent sync requests:

```bash
python scripts/llm_classify_affiliations.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml \
  --execution-mode sync
```

Pilot only the first `N` uncached affiliations:

```bash
python scripts/llm_classify_affiliations.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml \
  --execution-mode sync \
  --limit 250
```

Then run downstream analysis and comparison once the cache is complete:

```bash
python scripts/llm_run_parallel_analysis.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml \
  --clean-output

python scripts/llm_compare_classifiers.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

### Optional Batch workflow

Prepare chunked JSONL batch request files:

```bash
python scripts/llm_prepare_batch_requests.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

Submit prepared chunks:

```bash
python scripts/llm_submit_batches.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

Poll batch status and download completed output/error files:

```bash
python scripts/llm_sync_batch_status.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

Ingest downloaded batch results into the reproducible cache:

```bash
python scripts/llm_ingest_batch_results.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

### Sync retry workflow

Extract unique raw affiliation strings:

```bash
python scripts/llm_extract_affiliations.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

Classify unique affiliations directly and update the cache:

```bash
python scripts/llm_classify_affiliations.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml \
  --execution-mode sync
```

Rebuild parsed cache indices from raw response files:

```bash
python scripts/llm_rebuild_cache_index.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

Run the full LLM-based downstream analysis:

```bash
python scripts/llm_run_parallel_analysis.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml \
  --clean-output
```

Generate keyword-vs-LLM comparison tables:

```bash
python scripts/llm_compare_classifiers.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

Run the full sidecar end to end:

```bash
python scripts/llm_run_sidecar.py \
  --config sidecars/llm_affiliation_classification/config/sidecar.yaml
```

In batch mode, the wrapper prepares/submits/syncs/ingests first and only runs downstream analysis once all required classifications are available.

## Main outputs

Intermediate data:

- `data/llm/inputs/unique_affiliations.parquet`
- `data/llm/results/affiliation_classifications.parquet`
- `data/llm/review/low_confidence_review_queue.csv`
- `data/llm/cache/responses/.../*.json`
- `data/llm/batch/requests/*.jsonl`
- `data/llm/batch/manifests/*.json`
- `data/llm/batch/manifests/batch_registry.csv`
- `data/llm/batch/results/*.jsonl`
- `data/llm/batch/errors/*.jsonl`

LLM-based analysis outputs:

- `outputs_llm/tables/*.csv`
- `outputs_llm/networks/*.graphml`
- `outputs_llm/networks_html/*.html`
- `outputs_llm/figures/flow_options/funding/*_role_flow_sankey.html`
- `outputs_llm/runs/<timestamp>/run_manifest.json`

Comparison outputs:

- `outputs_llm/tables/affiliation_keyword_vs_llm.csv`
- `outputs_llm/tables/agreement_summary_by_keyword_label.csv`
- `outputs_llm/tables/affiliation_label_disagreements.csv`
- `outputs_llm/tables/label_shift_matrix.csv`
- `outputs_llm/tables/network_metric_delta_summary.csv`
