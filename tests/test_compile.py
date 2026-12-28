# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path

import pytest

from local_official_languages.compile import compile_lookup, compile_runtime_dataset
from local_official_languages.dataset import load_dataset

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


@pytest.mark.parametrize(
    "place, expected",
    [
        (["Q1034", "CH-BE", "CH"], ["de-CH", "fr-CH"]),  # Biel/Bienne
        (["Q1020193", "Q1034", "CH-BE", "CH"], ["de-CH", "fr-CH"]),  # Bözingen
        (["CH-BE", "CH"], ["de-CH", "fr-CH"]),  # the canton itself
        (["Q70", "CH-BE", "CH"], ["de-CH"]),  # City of Bern, not listed
        (["Q67849", "CH-BE", "CH"], ["de-CH"]),  # Pieterlen, not listed
        (["Q67016", "CH-BE", "CH"], ["fr-CH"]),  # Orvin
        (["Q11925", "Q39"], ["de-CH", "rm-CH-rumgr", "it-CH"]),  # Graubünden
        (["CH-GR", "CH"], ["de-CH", "rm-CH-rumgr", "it-CH"]),
        (["Q1", "BE-WLG", "BE"], ["fr-BE"]),  # a village in Liège province
        (["Q151831", "BE-WLG", "BE"], ["de-BE", "fr-BE"]),  # Eupen
        (["Q1", "ES-B", "ES"], ["es-ES", "ca-ES"]),  # a village near Barcelona
        (["Q1", "CA-QC", "CA"], ["fr-CA"]),  # a place in Quebec
        (["Q139497", "CA-QC", "CA"], ["fr-CA", "en-CA"]),  # Westmount
        (["Q672089", "Q139473", "CA-QC", "CA"], ["fr-CA", "en-CA"]),  # Lennoxville
        (["Q1", "Q139473", "CA-QC", "CA"], ["fr-CA"]),  # elsewhere in Sherbrooke
        (["Q1930", "CA-ON", "CA"], ["en-CA", "fr-CA"]),  # Ottawa
        (["Q1", "CA-ON", "CA"], ["en-CA"]),  # another place in Ontario
        (["Q1", "CA-NB", "CA"], ["en-CA", "fr-CA"]),  # e.g. a rural community
        (["Q264075", "CA-NB", "CA"], ["fr-CA", "en-CA"]),  # Dieppe
        (["Q2532991", "CA-NB", "CA"], ["en-CA"]),  # Riverview
        (["Q1035422", "CA-NB", "CA"], ["fr-CA"]),  # Caraquet
        (["CA-NU", "CA"], ["en-CA", "iu-CA", "fr-CA"]),  # Nunavut
        (["Q719611", "CA-NU", "CA"], ["en-CA", "ikt-CA", "fr-CA"]),  # Cambridge Bay
        (["Q1", "CA-NU", "CA"], ["en-CA", "iu-CA", "fr-CA"]),  # e.g. Iqaluit
        (["Q1", "IT-BZ", "IT-32", "IT"], ["de-IT", "it-IT"]),  # South Tyrol
        (["Q6526", "IT-BZ", "IT-32", "IT"], ["it-IT", "de-IT"]),  # Bolzano
        (["Q255568", "IT-BZ", "IT-32", "IT"], ["lld-IT", "de-IT", "it-IT"]),  # Ortisei
        (["Q60050", "IT-TN", "IT-32", "IT"], ["lld-IT", "it-IT"]),  # Moena
        (["Q546", "IT-TS", "IT-36", "IT"], ["it-IT", "sl-IT"]),  # Trieste
        (["Q1", "IT-UD", "IT-36", "IT"], ["it-IT"]),  # e.g. Udine
        (["Q1", "IT-AO", "IT-23", "IT"], ["it-IT", "fr-IT"]),  # Aosta Valley
        (["IT-32", "IT"], ["it-IT", "de-IT"]),  # Trentino-South Tyrol
        (["Q1", "IT-RM", "IT-62", "IT"], ["it-IT"]),  # e.g. Rome
        (["Q1", "FI-18", "FI"], ["fi-FI"]),  # e.g. Nurmijärvi in Uusimaa
        (["FI-18", "FI"], ["fi-FI", "sv-FI"]),  # Uusimaa itself
        (["FI-12", "FI"], ["sv-FI", "fi-FI"]),  # Ostrobothnia
        (["Q1757", "FI-18", "FI"], ["fi-FI", "sv-FI"]),  # Helsinki
        (["Q781249", "FI-12", "FI"], ["sv-FI", "fi-FI"]),  # Närpes
        (["Q755702", "FI-10", "FI"], ["fi-FI", "se-FI", "smn-FI", "sms-FI"]),  # Inari
        (["Q1", "FI-10", "FI"], ["fi-FI"]),  # e.g. Rovaniemi
        (["Q1", "FI-01", "FI"], ["sv-AX"]),  # Åland, by its alias
        (["Q1", "US-PR", "US"], ["es-PR", "en-PR"]),  # Puerto Rico
        (["Q1", "FR-973", "FR"], ["fr-GF"]),  # French Guiana
        (["Q10428388", "NO-46", "NO"], ["nb-NO", "nn-NO"]),  # Bergen, neutral
        (["Q1", "NO-46", "NO"], ["nn-NO"]),  # Vestland
        (["Q6459", "NO"], ["nb-NO", "se-NO"]),  # Kautokeino
        (["Q108999", "NO-50", "NO"], ["nb-NO", "nn-NO", "sma-NO"]),  # Røros
        (["Q1", "NO-50", "NO"], ["nb-NO", "nn-NO"]),  # elsewhere in Trøndelag
        (
            ["Q493815", "SE-BD", "SE"],
            ["sv-SE", "fi-SE", "fit-SE", "se-SE", "smj-SE"],
        ),  # Gällivare
        (["Q186230", "SE-BD", "SE"], ["sv-SE", "fi-SE", "fit-SE"]),  # Pajala
        (["Q493855", "SE-BD", "SE"], ["sv-SE", "sje-SE"]),  # Arjeplog
        (["Q1", "SE-BD", "SE"], ["sv-SE"]),  # elsewhere in Sweden
        (["Q301284", "AT-1", "AT"], ["de-AT", "hr-AT"]),  # Stinatz
        (["Q663379", "AT-1", "AT"], ["de-AT", "hr-AT", "hu-AT"]),  # Rotenturm
        (["Q702095", "AT-2", "AT"], ["de-AT", "sl-AT"]),  # Eisenkappel-Vellach
        (["Q1", "AT-2", "AT"], ["de-AT"]),  # elsewhere in Carinthia
        # A place in Nordfriesland, such as Husum
        (["Q1", "Q2937", "DE-SH", "DE"], ["de-DE", "nds-DE", "da-DE", "frr-DE"]),
        (["Q1", "DE-SH", "DE"], ["de-DE", "nds-DE"]),  # elsewhere in Schleswig-Holstein
        (["Q3214", "DE-BB", "DE"], ["de-DE", "dsb-DE"]),  # Cottbus
        (["Q1", "DE-SN", "DE"], ["de-DE"]),  # elsewhere in Saxony
        # Disputed areas: the areas passed around a place decide whose law applies.
        (["Q7525", "Q756294", "UA"], ["uk-UA"]),  # Sevastopol, Ukrainian law
        (["Q7525", "Q15966495", "RU"], ["ru-RU"]),  # Sevastopol, Russian admin.
        (["UA-43", "UA"], ["ru-UA", "uk-UA"]),
        (["Q1", "Q15966495", "RU"], ["ru-RU", "uk-RU", "crh-RU"]),
        (["Q23681"], ["tr"]),  # Northern Cyprus
        (["CY"], ["el-CY", "tr-CY"]),
        (["Q1", "XX"], []),
    ],
)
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
