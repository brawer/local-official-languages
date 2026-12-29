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
    assert out["municipalities"]["Q64924"]["languages"] == ["rm-CH-sursilv"]


def test_keeps_tags_without_country(data, cldr_ref):
    data["municipalities"][0].update(country=None, subdivision=None, disputed=True)
    out = compile_runtime_dataset(data, cldr_ref, "0.0.0")
    assert out["municipalities"]["Q64924"]["languages"] == ["rm-sursilv"]
    assert out["municipalities"]["Q64924"]["disputed"] is True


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
    calls = re.findall(
        r"^official_languages\(lookup, (\[.*?\])\)\s*# .*?: (.*)$", readme, re.M
    )
    assert calls, "README shows no lookup"
    example = _load_example()
    for place, expected in calls:
        got = example.official_languages(lookup, ast.literal_eval(place))
        assert repr(got) == expected


def test_lookup_leaves_out_municipalities_with_the_default(data, cldr_ref):
    data["municipalities"].append(
        {
            "wikidata_id": "Q66",
            "name": "Chur",
            "country": "CH",
            "subdivision": "CH-GR",
            "languages": ["de"],
        }
    )
    out = compile_lookup(compile_runtime_dataset(data, cldr_ref, "0.0.0"))
    assert "Q66" not in out["places"]
    assert "Q64924" in out["places"]  # Breil/Brigels: rm-sursilv
    # Areas are there under both their code and their Wikidata ID, and the
    # canton has a pair: its own languages, and its default.
    assert out["places"]["CH-GR"] == out["places"]["Q11925"]
    own, default = out["places"]["CH-GR"]
    assert out["languages"][own] == ["de-CH", "it-CH", "rm-CH"]
    assert out["languages"][default] == ["de-CH"]


def sevastopol(**alt):
    """A disputed city with one Wikidata item and an alternative regime."""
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
                "disputed": True,
                "alternatives": [{"administered_by": "RU", "languages": ["ru"], **alt}],
            },
            {
                "wikidata_id": "Q15966495",
                "name": "Republic of Crimea",
                "languages": ["ru", "uk", "crh"],
                "disputed": True,
                "administered_by": "RU",
            },
        ],
    }


def test_disputed_area_without_code(cldr_ref):
    out = compile_runtime_dataset(sevastopol(), cldr_ref, "0.0.0")
    crimea = out["subdivisions"]["Q15966495"]
    assert crimea["languages"] == ["ru-RU", "uk-RU", "crh-RU"]
    assert crimea["administered_by"] == "RU"
    assert out["subdivisions"]["UA-40"]["alternatives"] == [
        {"administered_by": "RU", "languages": ["ru-RU"], "child_default": []}
    ]


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        (["Q7525", "Q756294", "UA"], ["uk-UA"]),
        (["Q7525", "Q15966495", "RU"], ["ru-RU"]),
        (["Q7525"], ["uk-UA"]),
        (["UA-40", "UA"], ["uk-UA"]),
        # A neighbourhood of Sevastopol that the dataset doesn't know.
        (["Q1", "Q7525", "RU"], ["ru-RU"]),
        (["Q1", "Q15966495", "RU"], ["ru-RU", "uk-RU", "crh-RU"]),
    ],
)
def test_lookup_of_disputed_place(cldr_ref, place, expected):
    lookup = compile_lookup(compile_runtime_dataset(sevastopol(), cldr_ref, "0.0.0"))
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
