# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from local_official_languages_tools.dataset import locate, merge_sources

WORLD = b"""countries:
  - code: CH
    wikidata_id: Q39
    name: Switzerland
    languages: [de]
"""

CH = b"""---
municipalities:
  - wikidata_id: Q1
    name: One
    country: CH
    languages: [de]

  - wikidata_id: Q2
    name: Two
    country: CH
    languages: [fr]
"""


def test_merges_files():
    data, errors, origins = merge_sources({"001.yaml": WORLD, "CH.yaml": CH})
    assert errors == []
    assert [c["code"] for c in data["countries"]] == ["CH"]
    assert [m["wikidata_id"] for m in data["municipalities"]] == ["Q1", "Q2"]
    assert origins["municipalities"][1].line == 8


def test_requires_world_file():
    _, errors, _ = merge_sources({"CH.yaml": CH})
    assert errors == ["001.yaml: missing"]


def test_rejects_bad_file_name():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "swiss.yaml": CH})
    assert errors == ["swiss.yaml: name must be 001.yaml or a country code"]


def test_rejects_countries_outside_world_file():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "CH.yaml": WORLD})
    assert errors == ["CH.yaml:1: unexpected section 'countries'"]


def test_rejects_entry_in_wrong_file():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "FR.yaml": CH})
    assert errors == [
        "FR.yaml:5: municipalities[0]: country 'CH' does not belong in FR.yaml",
        "FR.yaml:10: municipalities[1]: country 'CH' does not belong in FR.yaml",
    ]


def test_accepts_disputed_area_without_country():
    ua = b"""subdivisions:
  - wikidata_id: Q15966495
    name: Republic of Crimea
    languages: [ru]
    disputed: true
    administered_by: RU
"""
    _, errors, _ = merge_sources({"001.yaml": WORLD, "UA.yaml": ua})
    assert errors == []
    _, errors, _ = merge_sources(
        {"001.yaml": WORLD, "UA.yaml": ua.replace(b"disputed: true", b"note: x")}
    )
    assert errors == [
        "UA.yaml:2: subdivisions[0]: country None does not belong in UA.yaml"
    ]


def test_rejects_duplicate_keys():
    ch = CH.replace(b"    languages: [fr]\n", b"    languages: [fr]\n    name: X\n")
    _, errors, _ = merge_sources({"001.yaml": WORLD, "CH.yaml": ch})
    assert errors == ["CH.yaml:12: duplicate key 'name'"]


def test_reports_syntax_errors_with_line():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "CH.yaml": CH + b"  - [\n"})
    assert len(errors) == 1
    assert errors[0].startswith("CH.yaml:13: ")


def test_locate():
    files = {"001.yaml": WORLD, "CA.yaml": CH.replace(b"CH", b"CA"), "CH.yaml": CH}
    _, errors, origins = merge_sources(files)
    assert errors == []
    message = "municipalities[3].name: duplicate (already used at municipalities[0])"
    assert locate(message, origins) == (
        "CH.yaml:9: municipalities[1].name: duplicate (already used at CA.yaml:3)"
    )


def test_locate_leaves_unknown_positions():
    assert locate("municipalities[9]: oops", {}) == "municipalities[9]: oops"
