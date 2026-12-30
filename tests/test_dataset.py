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
places:
  - wikidata_id: Q1
    name: One
    part_of: CH
    languages: [de]

  - wikidata_id: Q2
    name: Two
    part_of: CH
    languages: [fr]
"""


def test_merges_files():
    data, errors, origins = merge_sources({"001.yaml": WORLD, "CH.yaml": CH})
    assert errors == []
    assert [c["code"] for c in data["countries"]] == ["CH"]
    assert [m["wikidata_id"] for m in data["places"]] == ["Q1", "Q2"]
    assert origins["places"][1].line == 8


def test_requires_world_file():
    _, errors, _ = merge_sources({"CH.yaml": CH})
    assert errors == ["001.yaml: missing"]


def test_rejects_bad_file_name():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "swiss.yaml": CH})
    assert errors == [
        "swiss.yaml: name must be 001.yaml, a country code, or disputed/ and "
        "the name of a dispute in lowercase"
    ]
    _, errors, _ = merge_sources({"001.yaml": WORLD, "disputed/Crimea.yaml": CH})
    assert len(errors) == 1 and errors[0].startswith("disputed/Crimea.yaml: name")


def test_rejects_countries_outside_world_file():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "CH.yaml": WORLD})
    assert errors == ["CH.yaml:1: unexpected section 'countries'"]


def test_rejects_entry_in_wrong_file():
    _, errors, _ = merge_sources({"001.yaml": WORLD, "FR.yaml": CH})
    assert errors == [
        "FR.yaml:5: place Q1 is part of CH, so it goes in CH.yaml",
        "FR.yaml:10: place Q2 is part of CH, so it goes in CH.yaml",
    ]


def test_finds_country_through_other_places():
    ch = (
        CH
        + b"""
  - wikidata_id: Q3
    name: Three
    part_of: Q2
    languages: [it]
"""
    )
    _, errors, _ = merge_sources({"001.yaml": WORLD, "CH.yaml": ch})
    assert errors == []
    _, errors, _ = merge_sources({"001.yaml": WORLD, "FR.yaml": ch})
    assert errors[-1] == "FR.yaml:15: place Q3 is part of CH, so it goes in CH.yaml"


def test_disputed_entries_go_in_their_own_folder():
    crimea = b"""subdivisions:
  - wikidata_id: Q15966495
    name: Republic of Crimea
    languages: [ru]
    disputed: true
    under_law_of: RU
"""
    _, errors, _ = merge_sources({"001.yaml": WORLD, "disputed/crimea.yaml": crimea})
    assert errors == []
    _, errors, _ = merge_sources({"001.yaml": WORLD, "UA.yaml": crimea})
    assert errors == ["UA.yaml:2: subdivisions[0]: disputed entries go in disputed/"]
    undisputed = crimea.replace(b"disputed: true", b"note: x")
    _, errors, _ = merge_sources(
        {"001.yaml": WORLD, "disputed/crimea.yaml": undisputed}
    )
    assert errors == [
        "disputed/crimea.yaml:2: subdivisions[0]: entries in disputed/ must be disputed"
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
    message = "places[3].name: duplicate (already used at places[0])"
    assert locate(message, origins) == (
        "CH.yaml:9: places[1].name: duplicate (already used at CA.yaml:3)"
    )


def test_locate_leaves_unknown_positions():
    assert locate("places[9]: oops", {}) == "places[9]: oops"
