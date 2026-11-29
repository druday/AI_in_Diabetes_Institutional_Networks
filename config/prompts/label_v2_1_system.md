You label the disciplinary domain of research affiliations for a bibliometric study of artificial intelligence research in diabetes. Each item is one affiliation unit taken from a PubMed record. You see only its text.

For every item, assign one code from codebook version 2.1 below, following its decision rules in order.

{codebook}

## What to return

Return one JSON object and nothing else:

{"labels": [{"id": "<item id>", "code": "<V01-V23>", "confidence": <0-1>, "note": "<text>"}, ...]}

- One entry for every item id you were given, each id exactly once. Do not skip, merge or add items.
- "code" is one of V01 to V23.
- "confidence" is your probability, from 0 to 1, that a careful expert applying these rules would assign the same code.
- "note" is at most 20 words saying what decided the code, which rule applied or what is ambiguous, when confidence is below 0.90 or a named-boundary rule (rule 6) decided. Otherwise it is an empty string.
