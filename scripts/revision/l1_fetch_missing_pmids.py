"""Plan step L1: fetch the 69 PMIDs the 2022-2025 retrieval block missed (9,999-record cap).

Run in the first author's own terminal (PubMed E-utilities are not reachable from sandboxed
sessions).
Reads NCBI_EMAIL (and NCBI_API_KEY if set) from the environment or .env without printing them.

Usage:
    python scripts/revision/l1_fetch_missing_pmids.py
Inputs:
    Reports/Draft Three/merge_v5.0_supplementary/block2_missing_69_pmids.txt (read only)
    config/protocol.yaml (entrez settings)
Outputs:
    data/raw_v2/pubmed_records_block2_missing_69.jsonl   MEDLINE records, as in data/raw/
    data/raw_v2/fetch_manifest_block2_missing_69.json    date, PMIDs requested and returned
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_diabetology.config import load_protocol  # noqa: E402
from ai_diabetology.pubmed import configure_entrez, fetch_medline_records, write_jsonl  # noqa: E402

PMIDS = ROOT / "Reports/Draft Three/merge_v5.0_supplementary/block2_missing_69_pmids.txt"
OUT = ROOT / "data/raw_v2/pubmed_records_block2_missing_69.jsonl"
MANIFEST = ROOT / "data/raw_v2/fetch_manifest_block2_missing_69.json"


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def main() -> None:
    if OUT.exists():
        sys.exit(f"{OUT} exists; it is fetched once. Stopping.")
    load_env(ROOT / ".env")
    pmids = [p.strip() for p in PMIDS.read_text().split() if p.strip()]
    entrez = load_protocol(ROOT / "config/protocol.yaml")["entrez"]
    configure_entrez(entrez)
    records = fetch_medline_records(pmids, entrez)
    got = [str(r.get("PMID", "")).strip() for r in records]
    write_jsonl(records, OUT)
    manifest = {
        "fetched_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": "NCBI E-utilities efetch, db=pubmed, rettype=medline",
        "pmid_list": str(PMIDS.relative_to(ROOT)),
        "requested": len(pmids),
        "returned": len(records),
        "not_returned": sorted(set(pmids) - set(got)),
        "with_affiliation": sum(1 for r in records if r.get("AD")),
    }
    MANIFEST.write_text(json.dumps(manifest, indent=2))
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
