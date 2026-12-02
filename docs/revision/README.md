# Revision documents

Historical records of how the codebook and the analysis were built, kept as they were written; each
now opens with a status note. Where they differ from the paper, the paper and the outputs hold.

| File | What it is |
| --- | --- |
| `codebook_v2_draft.md` | Codebook version 2.0, the draft rated by the reference set: 22 domains plus "Unit not specified", ordered decision rules, the reason and evidence for every change from version 1, the crosswalk to version 1 and the eight analysis groups. Signed off on 25 Nov 2026; the codebook of the reference set and of the first test. **Superseded by version 2.1** |
| `codebook_v2_1_changes.md` | The 45 changes from version 2.0 to version 2.1 (C1–C45), each with where it applies; the text of version 2.1 is `config/prompts/codebook_v2_1_prompt.md`. The "validation" it names became practice round 1; the paper's validation is the final validation set (`outputs_v2/l7_final/`) |
| `other_domain_review.md` | Task T0 (23 Nov 2026): does the 13-domain codebook need new domains? The audit (`scripts/revision/t0_codebook_audit.py`, `outputs_v2/t0_codebook_audit/`) behind the proposal that became codebook version 2.0 (counts of 23 Nov 2026) |
| `ANALYSIS_NETWORK_SPEC.md` | The build specification of the institution-level steps of the analysis (A2–A13), written on 28 Nov 2026 before any institution-level result existed; the protocol is the block `institution_level` of `config/analysis_v2_1.yaml`, run by `scripts/revision/a_run_v2_1.py`. Written as instructions to the AI agents that built the code; its open questions were settled on 28 Nov 2026, and later changes are in the deviation log |

The internal plans and logs of the revision, and the reviewers' letters, are not published.
