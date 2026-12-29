# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import yaml
from sparql import row

from local_official_languages_tools.seed import (
    COUNTRIES,
    find_subdivisions,
    replace_municipalities,
    seed,
)

CH = COUNTRIES["CH"]
NORMAL, PREFERRED = "NormalRank", "PreferredRank"

DATA = {
    "subdivisions": [
        {
            "code": "CH-GR",
            "country": "CH",
            "wikidata_id": "Q11925",
            "languages": ["de", "it", "rm"],
            "child_default": ["de"],
        },
        {
            "code": "CH-TI",
            "country": "CH",
            "wikidata_id": "Q12724",
            "languages": ["it"],
        },
    ],
    "municipalities": [
        {
            "wikidata_id": "Q1930",
            "name": "Ottawa",
            "country": "CA",
            "languages": ["en", "fr"],
        },
    ],
}


def run_seed(municipalities, languages, labels=(), parents=()):
    results = {
        "municipalities": [row(item=q, **{"class": c}) for q, c in municipalities],
        "labels": [row(item=q, label=(text, lang)) for q, text, lang in labels],
        "languages": [
            row(item=q, language=lang, rank=rank, **({"tag": tag} if tag else {}))
            for q, lang, tag, rank in languages
        ],
        "parents": [row(item=q, parent=p) for q, p in parents],
    }
    return seed("CH", CH, DATA, results, run=lambda name, query: [])


def test_lists_only_exceptions_from_default(capsys):
    entries = run_seed(
        municipalities=[("Q1", CH.current_class), ("Q2", CH.current_class)],
        languages=[
            ("Q1", "Q188", "de", NORMAL),
            ("Q2", "Q652", "it", NORMAL),
        ],
        labels=[("Q2", "Bivio", "it")],
        parents=[("Q1", "Q11925"), ("Q2", "Q11925")],
    )
    swiss = [e for e in entries if e["country"] == "CH"]
    assert swiss == [
        {
            "wikidata_id": "Q2",
            "name": "Bivio",
            "country": "CH",
            "subdivision": "CH-GR",
            "languages": ["it"],
        },
    ]
    # Entries of other countries are kept.
    assert [e["wikidata_id"] for e in entries if e["country"] == "CA"] == ["Q1930"]


def test_preferred_claims_win():
    entries = run_seed(
        municipalities=[("Q1", CH.current_class)],
        languages=[
            ("Q1", "Q13199", "rm", NORMAL),
            ("Q1", "Q688348", "rm-sursilv", PREFERRED),
        ],
        parents=[("Q1", "Q11925")],
    )
    assert [e["languages"] for e in entries if e["country"] == "CH"] == [["rm-sursilv"]]


def test_name_falls_back_from_variant_to_base_language():
    entries = run_seed(
        municipalities=[("Q1", CH.current_class)],
        languages=[("Q1", "Q688348", "rm-sursilv", NORMAL)],
        labels=[("Q1", "Breil/Brigels", "rm"), ("Q1", "Brigels", "de")],
        parents=[("Q1", "Q11925")],
    )
    assert [e["name"] for e in entries if e["country"] == "CH"] == ["Breil/Brigels"]


def test_language_without_tag_becomes_placeholder():
    entries = run_seed(
        municipalities=[("Q1", CH.current_class)],
        languages=[("Q1", "Q999", None, NORMAL)],
        parents=[("Q1", "Q12724")],
    )
    assert [e["languages"] for e in entries if e["country"] == "CH"] == [["wd:Q999"]]


def test_tag_aliases():
    entries = run_seed(
        municipalities=[("Q1", CH.current_class)],
        languages=[("Q1", "Q387066", "de-CH", NORMAL)],
        parents=[("Q1", "Q12724")],
    )
    assert [e["languages"] for e in entries if e["country"] == "CH"] == [["de"]]


def test_reports_municipalities_without_language(capsys):
    run_seed(
        municipalities=[("Q1", CH.former_class)],
        languages=[],
        labels=[("Q1", "Somewhere", "de")],
        parents=[("Q1", "Q11925")],
    )
    out = capsys.readouterr().out
    assert "No language, multilingual subdivision CH-GR:" in out
    assert "Q1 Somewhere (dissolved)" in out


def test_find_subdivisions_follows_closest_level():
    parents = {"Q1": {"Q10"}, "Q10": {"Q11925"}, "Q11925": {"Q39"}}
    subdivisions = {"Q11925": {}, "Q39": {}}
    assert find_subdivisions("Q1", parents, subdivisions) == {"Q11925"}
    assert find_subdivisions("Q2", parents, subdivisions) == set()


def test_replace_municipalities_keeps_rest_of_file():
    source = "# header\n---\n\nsubdivisions: []\n\nmunicipalities:\n  - old: 1\n"
    entries = [{"wikidata_id": "Q1", "name": "Sils/Segl", "languages": ["de"]}]
    out = replace_municipalities(source, entries)
    assert out.startswith("# header\n---\n\nsubdivisions: []\n\nmunicipalities:\n")
    assert yaml.safe_load(out)["municipalities"] == entries
    assert "old" not in out


def test_format_section_quotes_values_yaml_would_misread():
    from local_official_languages_tools.yamlformat import format_section

    entries = [{"code": "NO", "name": "Norway", "languages": ["no", "nb"]}]
    out = format_section("countries", entries)
    assert "code: 'NO'" in out
    assert yaml.safe_load(out)["countries"] == entries


def test_format_section_keeps_long_plain_text_valid():
    from local_official_languages_tools.yamlformat import format_section

    note = " ".join(["Greek and Turkish are the official languages"] * 5)
    entries = [{"code": "CY", "note": note}]
    out = format_section("countries", entries)
    assert yaml.safe_load(out)["countries"] == entries


def test_format_section_folds_long_text():
    from local_official_languages_tools.yamlformat import LINE_WIDTH, format_section

    notes = [
        "Short note.",
        " ".join(["Albanian is official: see 'Art. 7', #2 and \"more\"."] * 4),
        "- starts with a dash, " + "and goes on " * 10,
        "Two  spaces stay intact " * 6,
    ]
    for note in notes:
        out = format_section("countries", [{"code": "CY", "note": note}])
        assert yaml.safe_load(out)["countries"] == [{"code": "CY", "note": note}]
        if " ".join(note.split()) == note:
            assert all(len(line) <= LINE_WIDTH for line in out.splitlines())
    assert ">-" in format_section("countries", [{"note": notes[1]}])
    assert ">-" not in format_section("countries", [{"note": notes[0]}])
