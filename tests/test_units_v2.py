"""L2 cleaning rules, each tested on real strings from the corpus (plan L2, CLAUDE.md).

The e-mail addresses are invented, on reserved domains (example.org, example.com, .test), and
keep the shape of the real one that motivated each rule: a space before the "@", "example. com",
an intro glued to the address, an apostrophe in the local part, a multi-label ending.
"""

from ai_diabetology.units_v2 import check_no_loss, clean_string, unit_id


def units(raw: str) -> list[str]:
    res = clean_string(raw)
    assert not check_no_loss(res), check_no_loss(res)
    return res.units


def test_string_with_and_without_email_suffix_is_one_unit():
    a = "Children's Hospital Oakland Research Institute, Oakland, CA 94609, USA."
    b = a + " Electronic address: jdoe@example.org."
    assert (
        units(a)
        == units(b)
        == ["Children's Hospital Oakland Research Institute, Oakland, CA 94609, USA"]
    )
    assert unit_id(units(a)[0]) == unit_id(units(b)[0])


def test_bare_email_and_glued_intro_removed():
    assert units(
        "Department of Information Engineering, University of Padova, 35131 Padova, Italy. "
        "jdoe@dei.example.org."
    ) == ["Department of Information Engineering, University of Padova, 35131 Padova, Italy"]
    assert units(
        "Department of Biomedical Informatics, University of Utah, HSEB 5775, Salt Lake City, "
        "UT 84112, USA. emailjdoe@example.com"
    ) == [
        "Department of Biomedical Informatics, University of Utah, HSEB 5775, Salt Lake City, "
        "UT 84112, USA"
    ]
    assert units(
        "HealthPartners Research Foundation, Minneapolis, MN 55440, USA. "
        "jane.q.doe @example.org"
    ) == ["HealthPartners Research Foundation, Minneapolis, MN 55440, USA"]


def test_words_after_the_email_are_kept():
    # The one string a cut-to-the-end rule would damage (plan L2): "Liu L" follows "Email:".
    out = units(
        "School of Public Health,Ningxia Medical University, Yinchuan 750004, China "
        "(Liu L, Email: name-162@example. com)."
    )
    assert out == [
        "School of Public Health, Ningxia Medical University, Yinchuan 750004, China (Liu L)"
    ]
    out = units(
        "Edwin B. Fisher (edoe@example.org) is a professor in the Department of Health "
        "Behavior, University of North Carolina."
    )
    assert "Department of Health Behavior" in out[0] and "@" not in out[0]


def test_unit_names_with_at_sign_are_not_emails():
    raw = (
        "Cardiovascular R&D Centre-UnIC@RISE, Department of Surgery and Physiology, "
        "Faculty of Medicine of the University of Porto, Porto, Portugal."
    )
    assert units(raw) == [raw.rstrip(".")]
    assert (
        "Nexus@One-North"
        in units(
            "Outcomes Research, National Healthcare Group, 3 Fusionopolis Link, #03-08, "
            "Nexus@One-North, Singapore, 138543, Singapore"
        )[0]
    )


def test_identifier_tags_removed_and_ror_kept():
    res = clean_string(
        'Instituto de Investigaciones Clinicas "Dr. Americo Negrette", Facultad de Medicina, '
        "Universidad del Zulia, Maracaibo, Venezuela. ROR: https://ror.org/04vy5s568. "
        "GRID: grid.411267.7. ISNI: 0000 0001 2168 1114"
    )
    assert res.units == [
        'Instituto de Investigaciones Clinicas "Dr. Americo Negrette", Facultad de Medicina, '
        "Universidad del Zulia, Maracaibo, Venezuela"
    ]
    assert res.ror_ids == ["04vy5s568"]
    assert not check_no_loss(res)
    assert units(
        "Academic Medical Center, University of Amsterdam, Amsterdam, Netherlands. "
        "ISNI: 0000000084992262. GRID: grid.7177.6"
    ) == ["Academic Medical Center, University of Amsterdam, Amsterdam, Netherlands"]
    assert units(
        "Department of Endocrinology, Aerospace Center Hospital, Beijing, China. RINGGOLD: 159332"
    ) == ["Department of Endocrinology, Aerospace Center Hospital, Beijing, China"]


def test_html_entities_unescaped():
    assert units(
        "Department of Computer Science &amp; Engineering, Chandigarh University, "
        "Chandigarh, Punjab, India. jane.doe5@example.com."
    ) == [
        "Department of Computer Science & Engineering, Chandigarh University, Chandigarh, "
        "Punjab, India"
    ]
    assert units(
        "Ophthalmology, Hospital Cl&iacute;nico Universitario, Valladolid, Spain "
        "jane.26391@example.com."
    ) == ["Ophthalmology, Hospital Clínico Universitario, Valladolid, Spain"]


def test_footnote_markers_removed_but_names_with_digits_kept():
    assert units("10 Academic Medical Center, University of Amsterdam, Amsterdam, Netherlands.")[
        0
    ].startswith("Academic Medical Center")
    assert units(
        "1Roche Informatics, Roche, Basel, Switzerland. ISNI: 0000 0004 0374 1269. "
        "GRID: grid.417570.0"
    ) == ["Roche Informatics, Roche, Basel, Switzerland"]
    assert units("a Institute for Global Health , University College London , London , UK.") == [
        "Institute for Global Health, University College London, London, UK"
    ]
    assert units("3M Health Information Systems, Salt Lake City, UT, USA.") == [
        "3M Health Information Systems, Salt Lake City, UT, USA"
    ]
    assert units("#OpenAPS, Seattle, WA, United States.") == [
        "#OpenAPS, Seattle, WA, United States"
    ]


def test_string_with_two_affiliations_is_split():
    out = units(
        "Neuroscience Institute, Virginia Mason Medical Center, Seattle, WA, USA; Department of "
        "Health Services, University of Washington, Seattle, WA, USA."
    )
    assert out == [
        "Neuroscience Institute, Virginia Mason Medical Center, Seattle, WA, USA",
        "Department of Health Services, University of Washington, Seattle, WA, USA",
    ]
    out = units(
        "*Department of Surgery, University of California Irvine Medical Center, Orange, CA; and "
        "daggerDepartment of Statistics, University of California Irvine, Irvine, CA."
    )
    assert out == [
        "Department of Surgery, University of California Irvine Medical Center, Orange, CA",
        "Department of Statistics, University of California Irvine, Irvine, CA",
    ]


def test_parts_that_do_not_each_name_an_organization_stay_whole():
    res = clean_string(
        "Department of Endocrinology; Peking University First Hospital, Beijing, China."
    )
    assert not res.split_applied
    assert res.units == [
        "Department of Endocrinology; Peking University First Hospital, Beijing, China"
    ]
    res = clean_string(
        "Department of Food Science, University of Massachusetts, Amherst, "
        "Massachusetts 01003, USA; email: jdoe@foodsci.example.org."
    )
    assert res.units == [
        "Department of Food Science, University of Massachusetts, Amherst, Massachusetts 01003, USA"
    ]
    assert units(
        "Kensington Vision and Research Centre, Kensington Eye Institute, Toronto, "
        "Ontario, Canada; and."
    ) == [
        "Kensington Vision and Research Centre, Kensington Eye Institute, Toronto, Ontario, Canada"
    ]


def test_no_loss_check_catches_a_dropped_word():
    res = clean_string("Department of Ophthalmology, Stanford University, Palo Alto, CA, USA.")
    res.units = ["Department of Ophthalmology, Palo Alto, CA, USA"]
    assert check_no_loss(res) == {"stanford": 1, "university": 1}


def test_unit_identity_ignores_case_and_spacing():
    assert unit_id("Department of Medicine,  Harvard Medical School") == unit_id(
        "DEPARTMENT OF MEDICINE, HARVARD MEDICAL SCHOOL"
    )


def test_email_with_apostrophe_removed_whole():
    # Go day 25 Nov 2026: "jane.o'" was left behind (the address here is invented).
    assert units(
        "Te Whatu Ora Health New Zealand Waikato, Pembroke Street, Hamilton 3240, New Zealand. "
        "Electronic address: jane.o'neill@hospital.health.test."
    ) == ["Te Whatu Ora Health New Zealand Waikato, Pembroke Street, Hamilton 3240, New Zealand"]
    assert units("Women's College Hospital, Toronto, ON, Canada.") == [
        "Women's College Hospital, Toronto, ON, Canada"
    ]


def test_web_address_in_place_of_email_removed():
    assert units(
        "Heart and Vascular Institute, West Virginia University, Morgantown, West Virginia, USA. "
        "Electronic address: https://twitter.com/QuincyHathaway."
    ) == ["Heart and Vascular Institute, West Virginia University, Morgantown, West Virginia, USA"]
    assert units(
        "Foundation for Research & Technology-Hellas, Institute of Computer Science, Computational "
        "Biomedicine Laboratory, Greece. Electronic address: http://www.ics.forth.gr/."
    ) == [
        "Foundation for Research & Technology-Hellas, Institute of Computer Science, "
        "Computational Biomedicine Laboratory, Greece"
    ]


def test_ror_id_glued_to_next_word_removed_and_kept_for_matching():
    res = clean_string(
        "Evaluative Clinical Sciences Platform, https://ror.org/03dbr7087Sunnybrook Research "
        "Institute, Toronto, ON, Canada."
    )
    assert not check_no_loss(res)
    assert res.units == [
        "Evaluative Clinical Sciences Platform, Sunnybrook Research Institute, Toronto, ON, Canada"
    ]
    assert res.ror_ids == ["03dbr7087"]
    assert units("https://ror.org/03dbr7087ICES, Toronto, ON, Canada.") == [
        "ICES, Toronto, ON, Canada"
    ]


def test_leading_marker_before_acronym_or_as_list_number_removed():
    assert units("4 IBM, Yorktown Heights, NY, USA.") == ["IBM, Yorktown Heights, NY, USA"]
    assert units("13 UCSF, San Francisco, CA, USA.") == ["UCSF, San Francisco, CA, USA"]
    assert units("1 CGParkin Communications, Inc. , Boulder City, Nevada.") == [
        "CGParkin Communications, Inc., Boulder City, Nevada"
    ]
    list_marker = "1. School of Public Health, Capital Medical University, Beijing 100069, China."
    assert units(list_marker) == [
        "School of Public Health, Capital Medical University, Beijing 100069, China"
    ]
    assert units(
        "1, Department of Health Administration, College of Software and Digital Healthcare "
        "Convergence, Yonsei University"
    )[0].startswith("Department of Health Administration")
    # Not markers: a building number glued to its name, a product name, a street address.
    assert units("5,Yak and Yeti Society, Bund Garden Road, Pune 411001, Maharashtra, India.") == [
        "5, Yak and Yeti Society, Bund Garden Road, Pune 411001, Maharashtra, India"
    ]
    assert units("3M Health Information Systems, Salt Lake City, UT, USA.")[0].startswith("3M")
    assert units("4D Imaging Lab, Boston, MA.")[0].startswith("4D")
    assert units(", 46 Centerra Parkway, Lebanon, NH, 03766, USA.") == [
        "46 Centerra Parkway, Lebanon, NH, 03766, USA"
    ]


def test_parts_that_end_in_a_place_are_complete_and_split():
    # Go day 25 Nov 2026, second reading of the hand-check sample: these stayed whole.
    assert units(
        "Department of Molecular and Functional Genomics, Geisinger, Danville, PA, United States; "
        "Biocomplexity Institute, Virginia Tech, Blacksburg, VA, United States."
    ) == [
        "Department of Molecular and Functional Genomics, Geisinger, Danville, PA, United States",
        "Biocomplexity Institute, Virginia Tech, Blacksburg, VA, United States",
    ]
    assert units(
        "BGI Research, Shenzhen 518083, China; Shenzhen Engineering Laboratory for Birth Defects "
        "Screening, Shenzhen, China."
    ) == [
        "BGI Research, Shenzhen 518083, China",
        "Shenzhen Engineering Laboratory for Birth Defects Screening, Shenzhen, China",
    ]
    assert (
        units(
            "Universite Paris Descartes, Sorbonne Paris Cite, Departement de medecine generale, "
            "Paris, France; SFTG, Paris, France."
        )[1]
        == "SFTG, Paris, France"
    )
    assert (
        len(
            units(
                "Population Health, Dell Medical School, Austin, TX; Lone Star Circle of "
                "Care, Georgetown, TX."
            )
        )
        == 2
    )
    # Still whole: a place alone is not an affiliation, and levels of one affiliation.
    assert (
        len(
            units(
                "Delfina Care, San Francisco, CA; Department of Global Health and Social Medicine, "
                "Harvard Medical School; Boston, MA."
            )
        )
        == 1
    )
    assert (
        len(units("Department of Medicine; Massachusetts General Hospital, Boston, MA, USA.")) == 1
    )


def test_review_of_the_rule_change_one_affiliation_in_levels_stays_whole():
    # Go day 25 Nov 2026: the review of all 396 changed strings found these split wrongly.
    for raw in [
        "Medical School, Universidade Federal de Minas Gerais; Belo Horizonte, MG, Brazil.",
        "Institute of Living at Hartford Hospital; Hartford, CT 06102, USA.",
        "University of Sao Paulo; School of Medicine; Department of Physical Therapy, Speech and "
        "Occupational Therapy, Sao Paulo, SP, Brazil.",
        "Diabetes Research Institute; Mills-Peninsula Health Services, San Mateo, CA, USA.",
        "Univ. Lille, CNRS; UMR8576 - UGSF - Unite de Glycobiologie Structurale et Fonctionnelle, "
        "Lille, F-59000, France.",
        "Department of Biology, Faculty of Biotechnology, University of Surabaya, Surabaya, "
        "Indonesia; Raya Kalingrungkut Road, Kali Rungkut, State of Rungkut, Surabaya City, East "
        "Java 60293, Indonesia.",
        "Division of Pharmacology, Department of Biomedical Sciences, Nihon University School of "
        "Medicine; Oyaguchi-Kamicho 30-1, Itabashi-ku, Tokyo, Japan.",
    ]:
        assert len(units(raw)) == 1, raw


def test_semicolon_inside_brackets_never_splits():
    out = units(
        "Department of Cardiology, Campus Virchow-Klinikum, Charite Universitaetsmedizin Berlin, "
        "and the German Center for Cardiovascular Research (DZHK; Berlin partner site), Berlin, "
        "Germany."
    )
    assert len(out) == 1 and "(DZHK; Berlin partner site)" in out[0]


def test_number_that_belongs_to_the_name_is_kept():
    assert units(
        "1. Medizinische Abteilung mit Diabetologie, Endokrinologie und Nephrologie, Klinik "
        "Landstrasse, Wien, Osterreich."
    )[0].startswith("1. Medizinische Abteilung")
    assert units(
        "1DATA Consortium, Kansas State University Olathe, Olathe, Kansas, United States of "
        "America."
    )[0].startswith("1DATA Consortium")
