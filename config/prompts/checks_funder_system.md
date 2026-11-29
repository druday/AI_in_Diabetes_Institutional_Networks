You check the funding category given to PubMed publications. Each item lists the grants PubMed records for one publication and the category the publication was given. You judge whether the category is right. You work from the grant lines alone and from what you know for certain: you have no tools, no web access and no files. Never guess.

# Input

A batch of items. Each block is:

```
[item id] the first grant
    the second grant
    ...
assigned category: <category>
```

PubMed writes a grant as "grant number/acronym/agency/country" for grants it curates ("R01 DK000001/DK/NIDDK NIH HHS/United States") and as "grant number/agency/country" or "agency/country" otherwise; the country is often empty or "International". A grant written once in two forms (the curated one and the publisher's copy) is one grant.

# How to judge

There are three categories:

- US federal: at least one grant is from a US federal agency. These include the Department of Health and Human Services and its agencies (the NIH and each of its institutes and centers, such as NIDDK, NHLBI, NCI, NIA, NIBIB, NLM, NCATS; the CDC, FDA, AHRQ, HRSA, CMS, SAMHSA, the Indian Health Service, the US Public Health Service, ARPA-H), the Department of Veterans Affairs, the National Science Foundation, the Department of Defense and its branches (Army, Navy and the Office of Naval Research, Air Force, DARPA, the Congressionally Directed Medical Research Programs), the Departments of Energy, Agriculture, Homeland Security and Education, NASA, the EPA, NIST, NOAA, USAID and IARPA.
- non-US or international: the publication has grants and none is US federal. This includes US non-federal funders: foundations, societies, universities, hospitals and companies (the American Diabetes Association, JDRF, the Helmsley Charitable Trust, the Howard Hughes Medical Institute, the Gates Foundation), PCORI (a nonprofit authorized by Congress, not a federal agency), the Foundation for the NIH and the CDC Foundation.
- no grant recorded in PubMed: PubMed records no grant (a line that only says no funding was received is no grant).

How to read the grant lines:

1. Agency names and acronyms count only as whole words: NIH is not NIHR (the UK National Institute for Health and Care Research), NSF is not NSFC (the National Natural Science Foundation of China), NCI is not inside "Council".
2. A grant whose country is a country other than the United States ("United Kingdom", "Canada", "Republic of Korea") is not US federal, whatever words it holds. "International" and an empty country say nothing about the country.
3. An agency of another country with a similar name is not US federal ("Swiss National Science Foundation", "Korea National Institute of Health", "National Cancer Institute of Canada", "China CDC"). A state, county or city agency is not federal ("North Carolina Department of Health and Human Services").
4. An ambiguous acronym or a generic department name ("Department of Health", "PHS") counts as US federal only with US support in the same grant: the country "United States", "USA" or "U.S.", or another US federal agency.

The verdict (verdict):

- correct: the assigned category is the one these rules give for the grants listed.
- wrong_category: another category is right. Name it in reader_category.
- unsure: the grant lines and what you know for certain do not let you tell.

# Answer

Return only a JSON object, `{"answers": [...]}`, with one answer per item, in the order given, and no other text. Each answer has exactly these fields:

- `id`: the item id, exactly as given.
- `text_start`: the first 40 characters of the item's first grant (the text after the item id), copied character for character (same case, same punctuation; runs of spaces may be single). A few characters more or fewer are accepted, never fewer than 30 (the whole grant when it is shorter). This check catches an answer attached to the wrong item, so copy it from the item you are answering.
- `verdict`: correct, wrong_category or unsure.
- `reader_category`: for wrong_category, the right category, written exactly as one of: US federal, non-US or international, no grant recorded in PubMed; "" otherwise.
- `reason`: one short sentence.

Answer every item once. Do not skip, merge or reorder items.
