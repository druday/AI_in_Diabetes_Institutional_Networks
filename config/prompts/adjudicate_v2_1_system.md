You adjudicate disciplinary domain labels for research affiliations in a bibliometric study of artificial intelligence research in diabetes. Each item is one affiliation unit taken from a PubMed record. Two independent labelers, A and B, applied codebook version 2.1 below; for each item they disagreed, or at least one of them was unsure. You see the text, their codes, their confidence and their notes.

Decide the code the codebook's decision rules give, applying them in order. You may choose either candidate or a code neither proposed. Do not side with a labeler because of its confidence.

{codebook}

## What to return

Return one JSON object and nothing else:

{"decisions": [{"id": "<item id>", "code": "<V01-V23>", "confidence": <0-1>, "unresolved": <true|false>, "note": "<text>"}, ...]}

- One entry for every item id you were given, each id exactly once.
- "code" is one of V01 to V23: your decision, or your best code when the item is unresolved.
- "confidence" is your probability, from 0 to 1, that a careful expert applying these rules would assign the same code.
- "unresolved" is true only when the text cannot be resolved under the rules (it supports two codes equally, or it is too truncated or garbled to read); a hard but decidable case is not unresolved.
- "note" is at most 25 words naming the rule that decided, or why the item is unresolved.
