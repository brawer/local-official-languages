# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from pathlib import Path

import pytest

from local_official_languages.dataset import load_dataset
from local_official_languages.validate import (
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
