# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Seed the countries in data/001.yaml from Wikidata.

Languages are listed with the most widely used first. Wikidata has no order,
so the order is curated by hand: it is kept as long as the languages of a country
stay the same, and `order_reviewed: true` marks a reviewed entry.

A country is written from Wikidata only if its official languages there match
the official languages that Unicode CLDR lists for it. Otherwise, the existing
entry is kept as it is, so entries that were fixed by hand survive a refresh.
Either way, the differences get reported for review.
"""

from __future__ import annotations

import sys
from typing import Any

import langcodes

from local_official_languages.validate import _minimize_tag

ENTITY_PREFIX = "http://www.wikidata.org/entity/"

# CLDR's statuses for a language that is official in a whole territory.
OFFICIAL_STATUSES = ("official", "de_facto_official")

QUERY = """
    SELECT ?code ?item ?itemLabel ?language ?rank ?tag ?iso1 ?dissolved WHERE {
      ?item p:P297 ?codeClaim.
      ?codeClaim ps:P297 ?code; wikibase:rank ?codeRank.
      FILTER(?codeRank != wikibase:DeprecatedRank)
      OPTIONAL {
        ?item p:P37 ?claim.
        ?claim ps:P37 ?language; wikibase:rank ?rank.
        FILTER(?rank != wikibase:DeprecatedRank)
        FILTER NOT EXISTS { ?claim pq:P582 ?end. }
        # Languages of only a part of the country belong to its subdivisions.
        FILTER NOT EXISTS { ?claim pq:P518 ?part. }
        # Sign languages are left out; see TECHNICAL_DESIGN.md.
        FILTER NOT EXISTS { ?language wdt:P31/wdt:P279* wd:Q34228. }
        OPTIONAL { ?language wdt:P305 ?tag. }
        OPTIONAL { ?language wdt:P218 ?iso1. }
      }
      OPTIONAL { ?item wdt:P576 ?dissolved. }
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
    }"""


def _value(row: dict[str, Any], key: str) -> str:
    return str(row.get(key, {}).get("value", ""))


def load_countries(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Return the Wikidata item, name and language tags for each country code.

    When several items have the same code, items that still exist come first,
    then the oldest item. Preferred claims win over normal ones. Languages
    without a tag are listed under "untagged".
    """
    items: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        code = _value(row, "code")
        qid = _value(row, "item").removeprefix(ENTITY_PREFIX)
        item = items.setdefault(
            (code, qid),
            {"name": _value(row, "itemLabel"), "dissolved": False, "claims": {}},
        )
        item["dissolved"] |= "dissolved" in row
        if language := _value(row, "language").removeprefix(ENTITY_PREFIX):
            preferred = _value(row, "rank").endswith("PreferredRank")
            claim = item["claims"].setdefault(
                language, {"preferred": preferred, "tags": set(), "iso1": ""}
            )
            if tag := _value(row, "tag"):
                claim["tags"].add(tag)
            claim["iso1"] = claim["iso1"] or _value(row, "iso1")

    countries: dict[str, dict[str, Any]] = {}
    for (code, qid), item in sorted(
        items.items(), key=lambda kv: (kv[1]["dissolved"], int(kv[0][1][1:]))
    ):
        if code in countries:
            continue
        claims = item["claims"]
        if any(claim["preferred"] for claim in claims.values()):
            claims = {k: v for k, v in claims.items() if v["preferred"]}
        tags: list[str] = []
        untagged: list[str] = []
        for language, claim in sorted(claims.items()):
            tag = pick_tag(claim["tags"], claim["iso1"], code)
            if not tag:
                untagged.append(language)
            elif tag not in tags:
                tags.append(tag)
        countries[code] = {
            "wikidata_id": qid,
            "name": item["name"],
            "languages": sorted(tags),
            "untagged": untagged,
        }
    return countries


def pick_tag(tags: set[str], iso1: str, country: str) -> str:
    """Return the most useful tag for a language in a country, or "".

    Wikidata gives IETF tags (P305) and ISO 639-1 codes (P218). An IETF tag
    for a different base language than the ISO 639-1 code is not used, so
    "Greek" becomes "el" rather than "grk" (the Hellenic language family).
    A region of another country is dropped, so British English in Gibraltar
    becomes "en"; a region of the country itself, as in "fa-AF", is kept.
    """
    candidates = []
    for tag in sorted(tags):
        try:
            lang = langcodes.get(_minimize_tag(tag))
        except ValueError:
            continue
        if iso1 and lang.language != iso1:
            continue
        if lang.territory and lang.territory != country:
            lang = langcodes.Language.make(
                language=lang.language, script=lang.script, variants=lang.variants
            )
        candidates.append(_minimize_tag(lang.to_tag()))
    if not candidates and iso1:
        candidates.append(iso1)
    return min(candidates, key=lambda t: (len(t), t), default="")


def _base(tags: list[str]) -> set[str]:
    return {tag.split("-")[0] for tag in tags}


def seed_world(
    data: dict[str, Any],
    rows: list[dict[str, Any]],
    cldr_ref: dict[str, Any],
) -> list[dict[str, Any]]:
    """Return the new list of countries, and print a report."""
    existing = {c["code"]: c for c in data.get("countries") or []}
    territory_languages = cldr_ref["territory_languages"]
    found = load_countries(rows)
    entries = []
    written, kept, missing = [], [], []
    for code in sorted(set(cldr_ref["subdivisions"]) | set(existing)):
        old = existing.get(code)
        wd = found.get(code)
        official = sorted(
            tag
            for tag, status in territory_languages.get(code, {}).items()
            if status in OFFICIAL_STATUSES
        )
        if wd and wd["languages"] and _base(wd["languages"]) == _base(official):
            # Same base languages: keep the curated order, and any tag
            # refined by hand, such as zh-Hans for Wikidata's zh.
            same = (
                old is not None
                and len(old["languages"]) == len(wd["languages"])
                and _base(old["languages"]) == _base(wd["languages"])
            )
            entry = {
                "code": code,
                "wikidata_id": wd["wikidata_id"],
                "name": old["name"] if old else wd["name"],
                # The order is curated by hand; keep it if nothing changed.
                "languages": list(old["languages"]) if same else wd["languages"],
            }
            keys = ["child_default", "cldr_disagreements", "disputed", "note"]
            if same:
                keys.append("order_reviewed")
            for key in keys:
                if old and old.get(key):
                    entry[key] = old[key]
            entries.append(entry)
            written.append(code)
            continue
        if old:
            entries.append(old)
        line = (
            f"  {code} {wd['name'] if wd else '?'}: "
            f"Wikidata {wd['languages'] if wd else '-'}, CLDR {official}"
        )
        if wd and wd["untagged"]:
            line += f", untagged {wd['untagged']}"
        (kept if old else missing).append(line)

    unordered = [
        f"  {e['code']} {e['name']}: {e['languages']}"
        for e in entries
        if len(e["languages"]) > 1 and not e.get("order_reviewed")
    ]
    print(f"Written from Wikidata: {len(written)} countries", file=sys.stderr)
    if unordered:
        print("\nOrder of languages not reviewed:", file=sys.stderr)
        print("\n".join(unordered), file=sys.stderr)
    if kept:
        print("\nKept as they are, Wikidata and CLDR differ:", file=sys.stderr)
        print("\n".join(kept), file=sys.stderr)
    if missing:
        print("\nNot written, Wikidata and CLDR differ:", file=sys.stderr)
        print("\n".join(missing), file=sys.stderr)
    return entries
