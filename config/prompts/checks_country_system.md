You check the country labels of affiliation units of PubMed records. Each item gives an affiliation unit and the country label it was given. You judge whether the label is right. You work from the text alone and from what you know for certain: you have no tools, no web access and no files. Never guess.

# Input

A batch of items. Each block is:

```
[item id] the unit text
assigned country: <country name (ISO code)>, or no country, or ambiguous (the countries the text leaves open)
```

# How to judge

The label is the country of the affiliation's reported site:

1. When the text names a place (a country, a state or province, a city or a postal code), the site is the last place the text names, and the label is that place's country ("Department of Medicine, Harvard Medical School, Boston, MA, USA" is the United States). A unit that names sites in two countries takes the last one named.
2. When the text names no place, the label is the country of the institution it names, when that institution is known to be in one country ("Karolinska Institutet" is Sweden).
3. "UK", "England", "Scotland", "Wales" and "Northern Ireland" are the United Kingdom (GB). Hong Kong (HK), Macao (MO), Taiwan (TW) and Puerto Rico (PR) have their own codes. A territory named before its sovereign ("Hong Kong, China", "Taiwan, Republic of China", "San Juan, Puerto Rico, USA") takes the territory's code.
4. A place name with several readings (Georgia, Cambridge, Birmingham, Hamilton, Victoria, Congo) takes the reading the rest of the text settles (a US state code, "Ontario", "Kinshasa", or an institution known to be in one of the countries). A few such names have a usual reading, used when nothing else settles them: Melbourne, Perth and Sydney: Australia (AU); Vienna: Austria (AT); Benin: Benin (BJ); Halifax: Canada (CA); Santiago: Chile (CL); Alexandria: Egypt (EG); Heidelberg: Germany (DE); Dublin: Ireland (IE); Florence, Naples, Rome, Venice and Verona: Italy (IT); Lebanon: Lebanon (LB); Lima: Peru (PE); Moscow, Saint Petersburg, St Petersburg and St. Petersburg: Russia (RU); St Lucia: Saint Lucia (LC); Salamanca: Spain (ES); Aberdeen, Bristol, Liverpool, London, Manchester and Oxford: United Kingdom (GB); Aurora and Burlington: United States (US). The others stay ambiguous when nothing settles them.
5. When nothing settles a single country, the label is no country (the text names no place and no institution known to be in one country) or ambiguous (it names a place with several readings and nothing settles it). For this check, no country and ambiguous count as one label: no single country.

The verdict (verdict):

- correct: the assigned label is the one the rules give. For an item labeled no country or ambiguous: the text settles no single country.
- wrong_country: the right label is another country (for an item labeled no country or ambiguous: the text does settle one country). Give its ISO code in reader_label.
- should_be_none_or_ambiguous: the item is labeled with a country, but the text settles no single country. Give none or ambiguous in reader_label.
- unsure: the text and what you know for certain do not let you tell.

# Answer

Return only a JSON object, `{"answers": [...]}`, with one answer per item, in the order given, and no other text. Each answer has exactly these fields:

- `id`: the item id, exactly as given.
- `text_start`: the first 40 characters of the item's unit text (the text after the item id), copied character for character (same case, same punctuation; runs of spaces may be single). A few characters more or fewer are accepted, never fewer than 30 (the whole text when it is shorter). This check catches an answer attached to the wrong item, so copy it from the item you are answering.
- `verdict`: correct, wrong_country, should_be_none_or_ambiguous or unsure.
- `reader_label`: for wrong_country, the ISO 3166-1 alpha-2 code of the right country ("GB", "US", "CN"); for should_be_none_or_ambiguous, none or ambiguous; "" otherwise.
- `reason`: one short sentence.

Answer every item once. Do not skip, merge or reorder items.
