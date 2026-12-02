"""Unblind the three judges' readings of the 33 fresh-test misses (diagnostic only).

Usage: python unblind.py WORKFLOW_OUTPUT KEY_CSV OUT_CSV
"""

import json
import sys
from collections import Counter

import pandas as pd

out_file, key_file, dest = sys.argv[1:4]
raw = json.load(open(out_file))
res = raw["result"] if isinstance(raw, dict) and "result" in raw else raw
if isinstance(res, str):
    res = json.loads(res)
key = pd.read_csv(key_file, dtype=str).set_index("case")


def side(verdict: str, human_is: str) -> str:
    if verdict in ("neither", "ambiguous"):
        return verdict
    return "human" if verdict == human_is else "model"


rows = {}
for judge in res:
    for c in judge["cases"]:
        k = key.loc[c["case"]]
        r = rows.setdefault(
            c["case"],
            {"case": c["case"], "item_a": k["item_a"], "human": k["human"], "model": k["model"]},
        )
        r[f"{judge['lens']}_side"] = side(c["verdict"], k["human_is"])
        r[f"{judge['lens']}_code"] = c["rules_code"]
        r[f"{judge['lens']}_rule"] = c["rule"]
        r[f"{judge['lens']}_reason"] = c["reason"]

df = pd.DataFrame(rows.values()).sort_values("case")
lenses = [j["lens"] for j in res]


def majority(r) -> str:
    votes = Counter(r[f"{lens}_side"] for lens in lenses)
    top, n = votes.most_common(1)[0]
    return top if n >= 2 else "split"


df["majority"] = df.apply(majority, axis=1)
df["unanimous"] = df.apply(lambda r: len({r[f"{lens}_side"] for lens in lenses}) == 1, axis=1)
df.to_csv(dest, index=False)
print("judges:", lenses, "cases:", len(df))
print(df["majority"].value_counts().to_string())
print("unanimous:", int(df["unanimous"].sum()))
print(pd.crosstab(df["majority"], df["unanimous"]).to_string())
for _, r in df.iterrows():
    sides = "/".join(r[f"{lens}_side"][0] for lens in lenses)
    print(f"{r['case']} [{r['item_a']}] H={r['human']} M={r['model']} -> {r['majority']} ({sides})")
