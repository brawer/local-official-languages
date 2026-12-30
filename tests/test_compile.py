# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path

import pytest

from local_official_languages_tools.compile import (
    compile_lookup,
    compile_runtime_dataset,
)
from local_official_languages_tools.dataset import load_dataset
from local_official_languages_tools.rustgen import rust_source

ROOT = Path(__file__).resolve().parent.parent


def test_adds_region_to_tags(data, cldr_ref):
    out = compile_runtime_dataset(data, cldr_ref, "0.0.0")
    assert out["countries"]["CH"]["languages"] == ["de-CH", "fr-CH", "it-CH", "rm-CH"]
    assert out["countries"]["CH"]["child_default"] == ["de-CH"]
    assert out["subdivisions"]["CH-GR"]["child_default"] == ["de-CH"]
    assert out["places"]["Q64924"]["languages"] == ["rm-CH-sursilv"]
    assert out["places"]["Q64924"]["country"] == "CH"
    assert out["places"]["Q64924"]["part_of"] == "CH-GR"


def _load_example():
    spec = importlib.util.spec_from_file_location(
        "lookup_example", ROOT / "examples" / "lookup.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def lookup():
    data, errors, _ = load_dataset(ROOT / "data")
    assert errors == []
    cldr_ref = json.loads((ROOT / "vendor/cldr-reference.json").read_text("utf-8"))
    runtime = json.loads(json.dumps(compile_runtime_dataset(data, cldr_ref, "0.0.0")))
    return json.loads(json.dumps(compile_lookup(runtime)))


def lookup_cases() -> list[tuple[list[str], list[str]]]:
    """The cases in tests/lookup-cases.txt, which the Rust tests share."""
    cases = []
    for line in (ROOT / "tests/lookup-cases.txt").read_text("utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            place, expected = line.split("->")
            cases.append((place.split(), expected.split()))
    return cases


@pytest.mark.parametrize("place, expected", lookup_cases())
def test_example_lookup(lookup, place, expected):
    assert _load_example().official_languages(lookup, place) == expected


def test_readme_matches_example(lookup):
    """The calls shown in README.md give the answers it shows."""
    readme = (ROOT / "README.md").read_text("utf-8")
    calls = re.findall(r"^official_languages\((\[.*?\])\)\s*# .*?: (.*)$", readme, re.M)
    assert calls, "README shows no lookup"
    example = _load_example()
    for place, expected in calls:
        got = example.official_languages(lookup, ast.literal_eval(place))
        assert repr(tuple(got)) == expected


def test_lookup_leaves_out_places_with_the_default(data, cldr_ref):
    data["places"] += [
        {
            "wikidata_id": "Q66",
            "name": "Chur",
            "part_of": "CH-GR",
            "languages": ["de"],
        },
        {  # A village of Breil/Brigels, with the languages of Breil/Brigels.
            "wikidata_id": "Q1",
            "name": "Danis",
            "part_of": "Q64924",
            "languages": ["rm-sursilv"],
        },
        {  # A village of Breil/Brigels, with languages of its own.
            "wikidata_id": "Q2",
            "name": "Dardin",
            "part_of": "Q64924",
            "languages": ["rm-sursilv", "de"],
        },
    ]
    out = compile_lookup(compile_runtime_dataset(data, cldr_ref, "0.0.0"))
    assert "Q66" not in out["places"]
    assert "Q64924" in out["places"]  # Breil/Brigels: rm-sursilv
    assert "Q1" not in out["places"]
    assert "Q2" in out["places"]
    # Areas are there under both their code and their Wikidata ID, and the
    # canton has a pair: its own languages, and its default.
    assert out["places"]["CH-GR"] == out["places"]["Q11925"]
    own, default = out["places"]["CH-GR"]
    assert out["languages"][own] == ["de-CH", "it-CH", "rm-CH"]
    assert out["languages"][default] == ["de-CH"]


def western_sahara():
    """Western Sahara under the law of each side, with two places in it."""
    return {
        "countries": [
            {
                "code": "EH",
                "wikidata_id": "Q6250",
                "name": "Western Sahara",
                "languages": ["ar"],
                "disputed": True,
                "laws": [{"under_law_of": "MA", "languages": ["ar", "zgh"]}],
            },
            {
                "code": "MA",
                "wikidata_id": "Q1028",
                "name": "Morocco",
                "languages": ["ar", "zgh"],
            },
            {
                "wikidata_id": "Q40362",
                "name": "Sahrawi Arab Democratic Republic",
                "languages": ["ar"],
                "disputed": True,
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
        "places": [
            {  # Made up: a town whose laws share no language.
                "wikidata_id": "Q2",
                "name": "Town",
                "disputed": True,
                "laws": [
                    {"under_law_of": "EH", "part_of": "EH", "languages": ["es"]},
                    {"under_law_of": "MA", "part_of": "MA-11", "languages": ["fr"]},
                ],
            },
        ],
    }


def test_laws_in_full_file(cldr_ref):
    out = compile_runtime_dataset(western_sahara(), cldr_ref, "0.0.0")
    assert out["countries"]["EH"]["laws"] == [
        {"under_law_of": "MA", "languages": ["ar-MA", "zgh-MA"], "child_default": []}
    ]
    assert out["countries"]["Q40362"]["languages"] == ["ar"]
    town = out["places"]["Q2"]
    assert town["languages"] is None
    assert [law["part_of"] for law in town["laws"]] == ["EH", "MA-11"]


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        (["Q47837", "EH", "MA"], ["ar-MA", "zgh-MA"]),
        (["Q47837", "MA-11", "MA"], ["ar-MA", "zgh-MA"]),
        # No side chosen: what every law makes official.
        (["Q47837", "EH"], ["ar-EH"]),
        (["Q47837", "Q40362"], ["ar"]),
        (["Q2", "EH"], ["es-EH"]),
        (["Q2", "MA-11", "MA"], ["fr-MA"]),
        # No side chosen, and the laws share nothing: the next area outwards.
        (["Q2", "Q40362"], ["ar"]),
        (["Q2"], []),
    ],
)
def test_lookup_of_disputed_place(cldr_ref, place, expected):
    runtime = compile_runtime_dataset(western_sahara(), cldr_ref, "0.0.0")
    lookup = compile_lookup(runtime)
    assert lookup["places"]["Q2"].keys() == {"EH", "MA"}  # no "*"
    assert _load_example().official_languages(lookup, place) == expected


def test_rust_tables_are_sorted(lookup):
    """The Rust crate searches its tables by binary search."""
    source = rust_source(lookup)
    qids = [int(m) for m in re.findall(r"^    \((\d+), Entry", source, re.M)]
    codes = re.findall(r'^    \(\*b"([^"]*)", Entry', source, re.M)
    padded = [code.replace("\\0", "\0").encode() for code in codes]
    assert qids == sorted(qids) and len(set(qids)) == len(qids)
    assert padded == sorted(padded) and len(set(padded)) == len(padded)
    assert len(qids) + len(codes) == len(lookup["places"])
