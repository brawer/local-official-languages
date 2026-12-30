# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from local_official_languages_tools.dataset import load_dataset
from local_official_languages_tools.validate import (
    _minimize_tag,
    localize_tag,
    validate_dataset,
)

ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize(
    ("raw", "minimal"),
    [
        ("de-DE", "de"),
        ("de-CH", "de-CH"),
        ("sr-Cyrl", "sr"),
        ("sr-Latn", "sr-Latn"),
        ("rm-sursilv", "rm-sursilv"),
        ("EN-us", "en"),
        # Individual languages where CLDR prefers the macrolanguage...
        ("cmn", "zh"),
        ("arb", "ar"),
        # ...but not where the individual language matters.
        ("yue", "yue"),
        ("nb", "nb"),
    ],
)
def test_minimize_tag(raw, minimal):
    assert _minimize_tag(raw) == minimal


@pytest.mark.parametrize(
    ("tag", "country", "localized"),
    [
        ("de", "CH", "de-CH"),
        ("rm-sursilv", "CH", "rm-CH-sursilv"),
        ("zh-Hant", "TW", "zh-Hant-TW"),
        ("de-AT", "CH", "de-AT"),
    ],
)
def test_localize_tag(tag, country, localized):
    assert localize_tag(tag, country) == localized


def test_valid_dataset(data, cldr_ref):
    assert validate_dataset(data, cldr_ref) == []


def test_real_data_is_valid(cldr_ref):
    data, errors, _ = load_dataset(ROOT / "data")
    assert errors == []
    assert validate_dataset(data, cldr_ref) == []


def test_rejects_non_minimal_tag(data, cldr_ref):
    data["places"][0]["languages"] = ["de-DE"]
    (error,) = validate_dataset(data, cldr_ref)
    assert error.startswith("places[0].languages[0]:")


@pytest.mark.parametrize(
    "country, qid, tag, error",
    [
        ("SG", "Q334", "zh-Hans", None),
        ("HK", "Q8646", "zh-Hant", None),
        ("SG", "Q334", "en-Latn", "non-minimal BCP 47 tag 'en-Latn' (expected 'en')"),
    ],
)
def test_keeps_scripts_that_cldr_distinguishes(country, qid, tag, error, cldr_ref):
    data = {
        "countries": [
            {
                "code": country,
                "wikidata_id": qid,
                "name": country,
                "languages": [tag],
            }
        ]
    }
    errors = validate_dataset(data, cldr_ref)
    if error is None:
        assert errors == []
    else:
        assert len(errors) == 1 and error in errors[0]


def test_rejects_language_unknown_in_country(data, cldr_ref):
    data["places"][0]["languages"] = ["ja"]
    errors = validate_dataset(data, cldr_ref)
    assert any("'ja-CH' is not a locale known to CLDR" in e for e in errors)


def test_accepts_language_listed_for_country_without_locale(cldr_ref):
    # CLDR has no locale data for Samoan, but lists it as official in Samoa.
    data = {
        "countries": [
            {
                "code": "WS",
                "wikidata_id": "Q683",
                "name": "Samoa",
                "languages": ["en", "sm"],
            },
        ],
    }
    assert validate_dataset(data, cldr_ref) == []


def test_rejects_duplicate_wikidata_id(data, cldr_ref):
    data["places"].append(dict(data["places"][0]))
    errors = validate_dataset(data, cldr_ref)
    assert any("duplicate wikidata_id Q64924" in e for e in errors)


def test_rejects_unknown_part_of(data, cldr_ref):
    data["places"][0]["part_of"] = "FR-75C"
    assert validate_dataset(data, cldr_ref) == [
        "places[0].part_of: 'FR-75C' must be a defined country, subdivision or place"
    ]


def test_accepts_place_within_place(data, cldr_ref):
    data["places"].append(
        {
            "wikidata_id": "Q1",
            "name": "A village",
            "part_of": "Q64924",
            "languages": ["rm-sursilv", "de"],
        }
    )
    assert validate_dataset(data, cldr_ref) == []


def test_rejects_loop_of_places(data, cldr_ref):
    data["places"][0]["part_of"] = "Q1"
    data["places"].append(
        {"wikidata_id": "Q1", "name": "X", "part_of": "Q64924", "languages": ["de"]}
    )
    errors = validate_dataset(data, cldr_ref)
    assert (
        "places[0].part_of: 'Q1' leads to no country: there is a loop, "
        in (errors[0][:66])
    )


def test_requires_locales_in_cldr_reference(data, cldr_ref):
    del cldr_ref["locales"]
    assert validate_dataset(data, cldr_ref) == [
        "cldr-reference: missing 'locales' list"
    ]


def jersey(**extra):
    return {
        "countries": [
            {
                "code": "JE",
                "wikidata_id": "Q785",
                "name": "Jersey",
                "languages": ["en", "fr", "nrf"],
                **extra,
            },
        ],
    }


def test_cldr_disagreements_skip_locale_check(cldr_ref):
    errors = validate_dataset(jersey(), cldr_ref)
    assert [e.split(":")[0] for e in errors] == [
        "countries[0].languages[1]",
        "countries[0].languages[2]",
    ]
    assert "add it to cldr_disagreements" in errors[0]
    data = jersey(cldr_disagreements=["fr", "nrf"])
    assert validate_dataset(data, cldr_ref) == []


def test_cldr_disagreement_must_be_a_language_of_the_entry(cldr_ref):
    data = jersey(cldr_disagreements=["fr", "nrf", "de"])
    assert validate_dataset(data, cldr_ref) == [
        "countries[0].cldr_disagreements[2]: 'de' is not in languages"
    ]


def test_reports_cldr_disagreement_no_longer_needed(cldr_ref):
    data = jersey(cldr_disagreements=["en", "fr", "nrf"])
    assert validate_dataset(data, cldr_ref) == [
        "countries[0].cldr_disagreements[0]: CLDR now knows 'en' in JE, "
        "so this is no longer needed"
    ]


def test_note(data, cldr_ref):
    data["countries"][0]["note"] = "Why we chose these languages."
    data["places"][0]["note"] = "Also allowed here."
    assert validate_dataset(data, cldr_ref) == []
    data["countries"][0]["note"] = " "
    assert validate_dataset(data, cldr_ref) == [
        "countries[0].note: must be a non-empty text"
    ]


def province(**extra):
    entry = {
        "code": "CH-TI",
        "country": "CH",
        "wikidata_id": "Q12724",
        "name": "Ticino",
        "parent": "CH-GR",
        "languages": ["de", "it", "rm"],
        "child_default": ["de"],
    }
    return entry | extra


def test_accepts_province_with_languages_of_its_parent(data, cldr_ref):
    data["subdivisions"].append(province())
    assert validate_dataset(data, cldr_ref) == []


@pytest.mark.parametrize(
    "extra, error",
    [
        (
            {"languages": ["de"]},
            "subdivisions[1].parent: languages must be the same as in CH-GR",
        ),
        (
            {"child_default": ["it"]},
            "subdivisions[1].parent: child_default must be the same as in CH-GR",
        ),
        (
            {"parent": "CH-ZH"},
            "subdivisions[1].parent: 'CH-ZH' must be a subdivision of the same country",
        ),
    ],
)
def test_rejects_province_that_differs_from_its_parent(extra, error, data, cldr_ref):
    data["subdivisions"].append(province(**extra))
    assert validate_dataset(data, cldr_ref) == [error]


def aland(aliases, **more):
    return {
        "countries": [
            {
                "code": "AX",
                "wikidata_id": "Q5689",
                "name": "Åland",
                "languages": ["sv"],
                "aliases": aliases,
            },
            {
                "code": "FI",
                "wikidata_id": "Q33",
                "name": "Finland",
                "languages": ["fi", "sv"],
            },
        ],
        **more,
    }


def test_accepts_alias(cldr_ref):
    assert validate_dataset(aland(["FI-01"]), cldr_ref) == []


@pytest.mark.parametrize(
    ("aliases", "more", "error"),
    [
        ([], {}, "countries[0].aliases: must be a non-empty list"),
        (["FI-99"], {}, "countries[0].aliases: 'FI-99' not in CLDR reference"),
        (["fi-01"], {}, "countries[0].aliases: invalid code 'fi-01'"),
        (["FI"], {}, "countries[0].aliases: 'FI' has an entry of its own"),
        (
            ["FI-01"],
            {
                "subdivisions": [
                    {
                        "code": "FI-01",
                        "country": "FI",
                        "wikidata_id": "Q1",
                        "name": "Åland",
                        "languages": ["sv"],
                    }
                ]
            },
            "countries[0].aliases: 'FI-01' has an entry of its own",
        ),
    ],
)
def test_rejects_bad_alias(aliases, more, error, cldr_ref):
    assert error in validate_dataset(aland(aliases, **more), cldr_ref)


def western_sahara(**extra: Any) -> dict[str, Any]:
    return {
        "countries": [
            {
                "code": "EH",
                "wikidata_id": "Q6250",
                "name": "Western Sahara",
                "languages": ["ar"],
                **extra,
            },
            {
                "code": "MA",
                "wikidata_id": "Q1028",
                "name": "Morocco",
                "languages": ["ar", "zgh"],
            },
        ],
        "subdivisions": [
            {
                "code": "MA-11",
                "country": "MA",
                "wikidata_id": "Q1",
                "name": "Laâyoune-Sakia El Hamra",
                "languages": ["ar", "zgh"],
            }
        ],
    }


MOROCCAN_LAW = {"under_law_of": "MA", "languages": ["ar", "zgh"]}


def test_accepts_laws(cldr_ref):
    data = western_sahara(disputed=True, laws=[MOROCCAN_LAW])
    assert validate_dataset(data, cldr_ref) == []


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        (
            {"laws": [MOROCCAN_LAW]},
            "countries[0].laws: only for entries marked disputed",
        ),
        (
            {"disputed": True, "laws": [{"under_law_of": "XX", "languages": ["ar"]}]},
            "countries[0].laws[0].under_law_of: 'XX' must be a country code, "
            "or the Wikidata ID of a disputed state without one",
        ),
        (
            {
                "disputed": True,
                "laws": [MOROCCAN_LAW, {"under_law_of": "EH", "languages": ["ar"]}],
            },
            "countries[0].laws[1].under_law_of: 'EH' must come after 'MA'; laws "
            "are sorted by country code, then by Wikidata ID",
        ),
        (
            {"disputed": True, "laws": [{"under_law_of": "MA", "languages": ["fr"]}]},
            "countries[0].languages[0]: 'ar' is not official under the law of MA; "
            "beside laws, languages lists only what every law makes official",
        ),
        (
            {"under_law_of": "MA"},
            "countries[0].under_law_of: only for entries marked disputed",
        ),
        (
            {"disputed": True, "laws": [MOROCCAN_LAW], "under_law_of": "MA"},
            "countries[0].under_law_of: not together with laws",
        ),
    ],
)
def test_rejects_bad_laws(extra, error, cldr_ref):
    assert error in validate_dataset(western_sahara(**extra), cldr_ref)


def test_rejects_single_law_without_common_languages(cldr_ref):
    data = western_sahara(disputed=True, laws=[MOROCCAN_LAW])
    del data["countries"][0]["languages"]
    assert validate_dataset(data, cldr_ref) == [
        "countries[0].laws: a single law needs languages beside it; otherwise "
        "give languages directly"
    ]


def town(*laws: dict[str, Any], **extra: Any) -> dict[str, Any]:
    data = western_sahara()
    data["places"] = [
        {
            "wikidata_id": "Q47837",
            "name": "Laayoune",
            "disputed": True,
            "laws": list(laws),
            **extra,
        }
    ]
    return data


def test_accepts_place_under_several_laws(cldr_ref):
    data = town(
        {"under_law_of": "EH", "part_of": "EH", "languages": ["ar"]},
        {"under_law_of": "MA", "part_of": "MA-11", "languages": ["ar", "zgh"]},
    )
    assert validate_dataset(data, cldr_ref) == []


def test_rejects_law_whose_part_of_leads_elsewhere(cldr_ref):
    data = town(
        {"under_law_of": "EH", "part_of": "EH", "languages": ["ar"]},
        {"under_law_of": "MA", "part_of": "EH", "languages": ["ar", "zgh"]},
    )
    assert validate_dataset(data, cldr_ref) == [
        "places[0].laws[1].part_of: 'EH' leads to EH, not to MA"
    ]


def test_rejects_part_of_beside_laws(cldr_ref):
    data = town(
        {"under_law_of": "EH", "part_of": "EH", "languages": ["ar"]},
        {"under_law_of": "MA", "part_of": "MA-11", "languages": ["ar", "zgh"]},
        part_of="EH",
    )
    assert validate_dataset(data, cldr_ref) == [
        "places[0].part_of: not together with laws; each law has its own"
    ]


SAHRAWI_REPUBLIC = {
    "wikidata_id": "Q40362",
    "name": "Sahrawi Arab Democratic Republic",
    "languages": ["ar"],
    "disputed": True,
}
SAHRAWI_LAW = {"under_law_of": "Q40362", "languages": ["ar"]}


def test_accepts_law_of_state_without_code(cldr_ref):
    data = western_sahara(disputed=True, laws=[MOROCCAN_LAW, SAHRAWI_LAW])
    data["countries"].append(SAHRAWI_REPUBLIC)
    assert validate_dataset(data, cldr_ref) == []


@pytest.mark.parametrize(
    ("laws", "state", "error"),
    [
        (
            [MOROCCAN_LAW, SAHRAWI_LAW],
            {},
            "countries[0].laws[1].under_law_of: 'Q40362' must be a country code, "
            "or the Wikidata ID of a disputed state without one",
        ),
        (
            [MOROCCAN_LAW, SAHRAWI_LAW],
            {"disputed": False},
            "countries[0].laws[1].under_law_of: 'Q40362' must be a country code, "
            "or the Wikidata ID of a disputed state without one",
        ),
        (
            [SAHRAWI_LAW, MOROCCAN_LAW],
            {"disputed": True},
            "countries[0].laws[1].under_law_of: 'MA' must come after 'Q40362'; "
            "laws are sorted by country code, then by Wikidata ID",
        ),
    ],
)
def test_rejects_bad_law_of_state(laws, state, error, cldr_ref):
    data = western_sahara(disputed=True, laws=laws)
    if state:
        data["countries"].append({**SAHRAWI_REPUBLIC, **state})
    assert error in validate_dataset(data, cldr_ref)


def test_accepts_place_under_law_of_state_without_code(cldr_ref):
    data = town(
        {"under_law_of": "MA", "part_of": "MA-11", "languages": ["ar", "zgh"]},
        {"under_law_of": "Q40362", "part_of": "Q40362", "languages": ["ar"]},
    )
    data["countries"].append(SAHRAWI_REPUBLIC)
    assert validate_dataset(data, cldr_ref) == []
    data["places"][0]["laws"][1]["part_of"] = "MA-11"
    assert validate_dataset(data, cldr_ref) == [
        "places[0].laws[1].part_of: 'MA-11' leads to MA, not to Q40362"
    ]


def test_common_languages_ignore_region(cldr_ref):
    sahrawi_law = {"under_law_of": "Q40362", "languages": ["ar-EH"]}
    data = western_sahara(disputed=True, laws=[MOROCCAN_LAW, sahrawi_law])
    data["countries"].append(SAHRAWI_REPUBLIC)
    assert validate_dataset(data, cldr_ref) == []
