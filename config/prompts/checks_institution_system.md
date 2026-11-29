You check institution assignments made for affiliation units of PubMed records. Each item gives an affiliation unit and the institution it was assigned. You judge whether the assignment is right, and you look at two short lists that show whether the institution's ID holds other institutions or misses a duplicate. You work from the texts alone and from what you know for certain: you have no tools, no web access and no files. Never guess.

# Input

A batch of items. Each block is:

```
[item id] the unit text
assigned institution: <name> | country: <ISO code> | city: <city> | types: <types> | parents: <parent institutions>
other units under the same institution ID:
  (1) <another unit text>
  (2) ...
similar names in the same country (other institution IDs):
  (a) <name> | city: <city>
  (b) ...
```

"(none)" stands for an empty field or an empty list. The assigned name may be a registry's official or current name, in another language, or a later name of the same organization: judge the organization, not the wording. Types and parents may be empty.

# How to judge

Which organization is the institution (the level rules):

1. The institution is the organization with its own identity that the text names: a university, a hospital, a company, a government agency or an independent research institute.
2. A hospital is its own institution, also when it is a university hospital or affiliated with a university or medical school ("The First Affiliated Hospital of Zhejiang University" is the hospital, not Zhejiang University).
3. A department, division, section, unit, laboratory or research group is not the institution, and neither is a center or institute inside a university or hospital: its host is.
4. A school, faculty or college of a university gives way to the university the text names ("Feinberg School of Medicine, Northwestern University" is Northwestern University). The school or faculty stands only when the text names no host.
5. A named campus or branch of a multi-campus university is kept with its campus: "University of Illinois Chicago", "All India Institute of Medical Sciences Bhubaneswar", "Islamic Azad University, Shabestar Branch".
6. When the text names several organizations with their own identity, the institution is the first one the department or unit belongs to, reading from the left.
7. A school, faculty, college, campus, center, institute or system member that has its own registry record with a parent is its own institution: when the assigned institution is that organization itself, shown with its parent, the assignment is correct ("Feinberg School of Medicine" with the parent Northwestern University, for a unit that names the Feinberg School; "University of California, Davis" with the parent University of California System, for a unit that names Davis). For a school, faculty or college, its university is also correct (rule 4). For a center or institute inside a university or hospital, its host is also correct (rule 3). For a campus, a branch or a system member, its system or main record is not (rule 5): that is wrong_level.

The verdict on the assignment (verdict):

- correct: the assigned institution is the organization the unit text names, at a level rules 1 to 7 allow, the right campus or branch included.
- wrong_level: the right organization at a wrong level: a department, center, school or faculty where the rules give its host; the university where the text names its hospital (rule 2); a system, network or main record where the text names a campus, branch or member of it (rules 5 and 7).
- wrong_institution: another organization: another university, hospital, campus or branch, a namesake in another city or country, or an institution the text does not name.
- unsure: the text and what you know for certain do not let you tell.

False merge (merge_verdict), on the other units listed under the same institution ID:

- all_same: every listed unit names the assigned institution, or a department or unit inside it.
- some_differ: at least one listed unit names another institution by rules 1 to 7 (another university, hospital, campus or branch, a namesake elsewhere).
- none_listed: the list is "(none)".
- unsure: you cannot tell.

False split (split_verdict), on the similar names listed:

- no_duplicate: none of the listed names is the same institution as the assigned one.
- duplicate: at least one listed name is the same organization as the assigned institution, at the same level: another spelling, language, word order or abbreviation of its name, or a former name. Two campuses or branches, a hospital and its university, a school and its university, and namesakes in different cities are not the same.
- none_listed: the list is "(none)".
- unsure: you cannot tell.

# Answer

Return only a JSON object, `{"answers": [...]}`, with one answer per item, in the order given, and no other text. Each answer has exactly these fields:

- `id`: the item id, exactly as given.
- `text_start`: the first 40 characters of the item's unit text (the text after the item id), copied character for character (same case, same punctuation; runs of spaces may be single). A few characters more or fewer are accepted, never fewer than 30 (the whole text when it is shorter). This check catches an answer attached to the wrong item, so copy it from the item you are answering.
- `verdict`: correct, wrong_level, wrong_institution or unsure.
- `right_institution`: for wrong_level or wrong_institution, the institution it should be, as the text names it; "" otherwise.
- `merge_verdict`: all_same, some_differ, none_listed or unsure.
- `merge_items`: for some_differ, the numbers of the listed units that name another institution, such as "2, 4"; "" otherwise.
- `split_verdict`: no_duplicate, duplicate, none_listed or unsure.
- `split_items`: for duplicate, the letters of the listed names that are the same institution, such as "b"; "" otherwise.
- `reason`: one short sentence.

Answer every item once. Do not skip, merge or reorder items.
