# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from sparql import row

from local_official_languages.world import load_countries, seed_world

CLDR = {
    "subdivisions": {"AT": [], "CA": [], "GR": [], "WS": []},
    "territory_languages": {
        "AT": {"de": "official", "hr": "official_regional"},
        "CA": {"en": "official", "fr": "official"},
        "GR": {"el": "official"},
        "WS": {"en": "official", "sm": "official"},
    },
}


def lang(code, qid, name, language, tag, rank="NormalRank", **extra):
    return row(
        code=code,
        item=qid,
        itemLabel=(name, "en"),
        language=language,
        rank=rank,
        tag=tag,
        **extra,
    )


ROWS = [
    lang("AT", "Q40", "Austria", "Q188", "de"),
    lang("CA", "Q16", "Canada", "Q1860", "en"),
    lang("CA", "Q16", "Canada", "Q150", "fr"),
    lang("GR", "Q41", "Greece", "Q34934", "grk"),
    lang("WS", "Q683", "Samoa", "Q34011", "sm"),
    lang("WS", "Q683", "Samoa", "Q1860", "en-US"),
]


def test_load_countries_minimizes_and_sorts_tags():
    countries = load_countries(ROWS)
    assert countries["WS"] == {
        "wikidata_id": "Q683",
        "name": "Samoa",
        "languages": ["en", "sm"],
        "untagged": [],
    }


def test_load_countries_prefers_existing_items_and_preferred_claims():
    rows = [
        lang("CY", "Q229", "Cyprus", "Q9129", "el"),
        lang("CY", "Q229", "Cyprus", "Q256", "tr", rank="PreferredRank"),
        lang("CY", "Q2", "Old Cyprus", "Q9129", "el", dissolved="1960"),
        row(
            code="CY",
            item="Q229",
            itemLabel=("Cyprus", "en"),
            language="Q5",
            rank="PreferredRank",
        ),
    ]
    assert load_countries(rows)["CY"] == {
        "wikidata_id": "Q229",
        "name": "Cyprus",
        "languages": ["tr"],
        "untagged": ["Q5"],
    }


def test_seed_world_writes_only_where_wikidata_and_cldr_agree(capsys):
    data = {
        "countries": [
            {
                "code": "CA",
                "wikidata_id": "Q16",
                "name": "Canada",
                "languages": ["fr", "en"],
                "child_default": ["en"],
            },
            {"code": "GR", "wikidata_id": "Q41", "name": "Greece", "languages": ["el"]},
        ]
    }
    entries = {e["code"]: e for e in seed_world(data, ROWS, CLDR)}
    # Agreement: written from Wikidata, keeping the order and child_default.
    assert entries["CA"] == {
        "code": "CA",
        "wikidata_id": "Q16",
        "name": "Canada",
        "languages": ["fr", "en"],
        "child_default": ["en"],
    }
    assert entries["AT"]["languages"] == ["de"]
    assert entries["WS"]["languages"] == ["en", "sm"]
    # Disagreement: the existing entry stays as it is.
    assert entries["GR"] == data["countries"][1]
    report = capsys.readouterr().err
    assert "GR Greece: Wikidata ['grk'], CLDR ['el']" in report


def test_queries_leave_out_sign_languages():
    from local_official_languages.seed import COUNTRIES, build_queries
    from local_official_languages.world import QUERY

    sign = "?language wdt:P31/wdt:P279* wd:Q34228."
    assert sign in QUERY
    assert sign in build_queries(COUNTRIES["CH"])["languages"]


def test_seed_world_keeps_cldr_disagreements():
    data = {
        "countries": [
            {
                "code": "WS",
                "wikidata_id": "Q683",
                "name": "Samoa",
                "languages": ["en", "sm"],
                "cldr_disagreements": ["sm"],
            },
        ]
    }
    (entry,) = [e for e in seed_world(data, ROWS, CLDR) if e["code"] == "WS"]
    assert entry["cldr_disagreements"] == ["sm"]


def test_seed_world_keeps_reviewed_order(capsys):
    data = {
        "countries": [
            {
                "code": "CA",
                "wikidata_id": "Q16",
                "name": "Canada",
                "languages": ["fr", "en"],
                "order_reviewed": True,
            },
            {
                "code": "WS",
                "wikidata_id": "Q683",
                "name": "Samoa",
                "languages": ["sm"],
                "order_reviewed": True,
            },
        ]
    }
    entries = {e["code"]: e for e in seed_world(data, ROWS, CLDR)}
    # Same languages: the curated order and the marker stay.
    assert entries["CA"]["languages"] == ["fr", "en"]
    assert entries["CA"]["order_reviewed"] is True
    # Languages changed: sorted, and up for review again.
    assert entries["WS"]["languages"] == ["en", "sm"]
    assert "order_reviewed" not in entries["WS"]
    report = capsys.readouterr().err
    assert "WS Samoa: ['en', 'sm']" in report
    assert "CA Canada" not in report.split("not reviewed:")[1].split("\n\n")[0]


def test_seed_world_keeps_refined_tags():
    data = {
        "countries": [
            {
                "code": "AT",
                "wikidata_id": "Q40",
                "name": "Austria",
                "languages": ["de-Latn"],
            }
        ]
    }
    entries = {e["code"]: e for e in seed_world(data, ROWS, CLDR)}
    assert entries["AT"]["languages"] == ["de-Latn"]


def test_pick_tag():
    from local_official_languages.world import pick_tag

    # Greek has the IETF tag of the Hellenic family, but the ISO 639-1 code el.
    assert pick_tag({"grk"}, "el", "GR") == "el"
    # A region of another country is dropped, one of the country itself kept.
    assert pick_tag({"en-GB"}, "", "GI") == "en"
    assert pick_tag({"fa-AF"}, "fa", "AF") == "fa-AF"
    # Several tags: the shortest one wins, so the choice is stable.
    assert pick_tag({"zh-TW", "cmn-TW", "zh-Hant-TW"}, "zh", "TW") == "zh-TW"
    assert pick_tag(set(), "de", "DE") == "de"
    assert pick_tag(set(), "", "DE") == ""


def test_seed_world_keeps_note():
    data = {
        "countries": [
            {
                "code": "AT",
                "wikidata_id": "Q40",
                "name": "Austria",
                "languages": ["de"],
                "note": "Sign language left out.",
            },
        ]
    }
    (entry,) = [e for e in seed_world(data, ROWS, CLDR) if e["code"] == "AT"]
    assert entry["note"] == "Sign language left out."


def test_query_leaves_out_claims_for_part_of_a_country():
    from local_official_languages.world import QUERY

    assert "FILTER NOT EXISTS { ?claim pq:P518 ?part. }" in QUERY
