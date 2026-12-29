# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from pathlib import Path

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
    data["municipalities"][0]["languages"] = ["de-DE"]
    (error,) = validate_dataset(data, cldr_ref)
    assert error.startswith("municipalities[0].languages[0]:")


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
    data["municipalities"][0]["languages"] = ["ja"]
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
    data["municipalities"].append(dict(data["municipalities"][0]))
    errors = validate_dataset(data, cldr_ref)
    assert any("duplicate wikidata_id Q64924" in e for e in errors)


def test_rejects_subdivision_of_other_country(data, cldr_ref):
    data["municipalities"][0]["country"] = "FR"
    errors = validate_dataset(data, cldr_ref)
    assert errors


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
    data["municipalities"][0]["note"] = "Also allowed here."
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


def disputed_city(**extra):
    return {
        "countries": [
            {
                "code": "RU",
                "wikidata_id": "Q159",
                "name": "Russia",
                "languages": ["ru"],
            },
            {
                "code": "UA",
                "wikidata_id": "Q212",
                "name": "Ukraine",
                "languages": ["uk"],
            },
        ],
        "subdivisions": [
            {
                "code": "UA-40",
                "country": "UA",
                "wikidata_id": "Q7525",
                "name": "Sevastopol",
                "languages": ["uk"],
                **extra,
            }
        ],
    }


def test_accepts_alternatives(cldr_ref):
    data = disputed_city(
        disputed=True, alternatives=[{"administered_by": "RU", "languages": ["ru"]}]
    )
    assert validate_dataset(data, cldr_ref) == []


@pytest.mark.parametrize(
    ("extra", "error"),
    [
        (
            {"alternatives": [{"administered_by": "RU", "languages": ["ru"]}]},
            "subdivisions[0].alternatives: only for entries marked disputed",
        ),
        (
            {
                "disputed": True,
                "alternatives": [{"administered_by": "UA", "languages": ["uk"]}],
            },
            "subdivisions[0].alternatives[0].administered_by: 'UA' is already the "
            "entry's country",
        ),
        (
            {
                "disputed": True,
                "alternatives": [{"administered_by": "XX", "languages": ["ru"]}],
            },
            "subdivisions[0].alternatives[0].administered_by: 'XX' must be a "
            "country code",
        ),
        (
            {"administered_by": "RU"},
            "subdivisions[0].administered_by: only for entries marked disputed",
        ),
    ],
)
def test_rejects_bad_alternatives(extra, error, cldr_ref):
    assert error in validate_dataset(disputed_city(**extra), cldr_ref)
