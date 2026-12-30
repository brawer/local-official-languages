# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Look up the official languages of a place.

This shows how to use the lookup file from languages that have no package of
their own; Python and Rust users can install the `local-official-languages`
package or crate instead. Download local-official-languages.lookup.json from
https://github.com/brawer/local-official-languages/releases/latest into dist/,
or run `uv run lol-compile` in a checkout of the repository. Then try:

    uv run python examples/lookup.py

The file has two parts:

- `languages`: every distinct list of language tags, such as ["de-CH", "fr-CH"].
- `places`: a map from Wikidata IDs and ISO codes ("Q1034", "CH-BE", "CH") to an
  index into `languages`. An area whose default for the places within it
  differs from its own languages has a pair of indexes: [own languages, default].
  The canton of Bern, for example, is officially bilingual, but most of its
  municipalities only use German.

  A few disputed places, such as Western Sahara, are one entry under the law of
  several countries. They map to an object with a key per country, such as
  "MA", and "*" for the languages that every law makes official, if they share
  any. The containing areas that the client passes decide which applies; the
  dataset itself takes no side.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def official_languages(lookup: dict[str, Any], place: list[str]) -> list[str]:
    """Return the official languages of a place, most widely used first.

    `place` lists the place and the areas that contain it, from the finest to the
    coarsest, as Wikidata IDs or ISO 3166 codes. Clients with OpenStreetMap data
    can take them from the `wikidata` and `ISO3166-2` tags of the boundaries
    around a point. IDs that the dataset doesn't know, such as districts or
    neighbourhoods, are skipped.

    If the dataset knows the place itself, the answer is its own languages.
    Otherwise it is the default of the finest area around it that the dataset
    knows: a place is only listed if its languages differ from that default.
    """
    for i, key in enumerate(place):
        value = lookup["places"].get(key)
        if value is None:
            continue  # Unknown here, try the next coarser area.
        if isinstance(value, dict):
            # A disputed place, such as Western Sahara: the areas that the
            # client passes after it decide whose law applies.
            law = next((value[k] for k in place[i + 1 :] if k in value), None)
            value = law if law is not None else value.get("*")
            if value is None:
                continue  # No side chosen, and no languages common to all.
        own, default = value if isinstance(value, list) else (value, value)
        return lookup["languages"][own if i == 0 else default]
    return []


def main() -> None:
    path = Path("dist/local-official-languages.lookup.json")
    lookup = json.loads(path.read_text(encoding="utf-8"))

    # Biel/Bienne, a municipality in the canton of Bern, is bilingual.
    print(official_languages(lookup, ["Q1034", "CH-BE", "CH"]))  # ['de-CH', 'fr-CH']

    # Bözingen, a neighbourhood of Biel/Bienne: it is finer than anything in
    # the dataset, so the lookup goes up to Biel/Bienne and uses its languages.
    print(official_languages(lookup, ["Q1020193", "Q1034", "CH-BE", "CH"]))
    # ['de-CH', 'fr-CH']

    # The canton of Bern itself is bilingual too.
    print(official_languages(lookup, ["CH-BE", "CH"]))  # ['de-CH', 'fr-CH']

    # Pieterlen, a neighbour of Biel/Bienne, uses German like most of the
    # canton; it isn't listed, so it gets the default of its canton.
    print(official_languages(lookup, ["Q67849", "CH-BE", "CH"]))  # ['de-CH']

    # Orvin, another neighbour, uses French; it is listed with its own language.
    print(official_languages(lookup, ["Q67016", "CH-BE", "CH"]))  # ['fr-CH']

    # Wikidata IDs work for areas, too: Q11925 is the canton of Graubünden.
    print(official_languages(lookup, ["Q11925", "Q39"]))
    # ['de-CH', 'rm-CH-rumgr', 'it-CH']


if __name__ == "__main__":
    main()
