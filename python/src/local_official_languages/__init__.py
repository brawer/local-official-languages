# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Official languages of countries, subdivisions and municipalities.

`official_languages` takes a place and the areas that contain it, from the
innermost outwards, as Wikidata IDs or ISO 3166 codes. It returns the official
languages as BCP 47 tags, the most widely used first:

>>> from local_official_languages import official_languages

Biel/Bienne (Q1034), a municipality in the canton of Bern, is bilingual:

>>> official_languages(["Q1034", "CH-BE", "CH"])
('de-CH', 'fr-CH')

Wikidata IDs can also be integers:

>>> official_languages([1034, "CH-BE", "CH"])
('de-CH', 'fr-CH')

Pieterlen (Q67849) isn't in the dataset, so it gets the default of the canton
of Bern for the municipalities within it:

>>> official_languages(["Q67849", "CH-BE", "CH"])
('de-CH',)

Places that the dataset doesn't know, such as districts or neighbourhoods, are
skipped. If no place in the chain is known, the result is empty. Clients with
OpenStreetMap data can take the chain from the `wikidata` and `ISO3166-2` tags
of the boundaries around a point.

Disputed areas
--------------

The dataset stays out of geopolitics as much as it can. For disputed areas, it
records what each side's law says, and offers no function that tells which
country or state a place is in. It is the caller's responsibility to pass the
full containment chain, according to whichever side the caller picks. Mapping
services usually make that choice for their maps anyway.

Kyrenia (Q206760), for example, is administered by Northern Cyprus (Q23681),
which only Turkey recognizes. ISO 3166 lists it in the Kyrenia district
(CY-06) of the Republic of Cyprus:

>>> official_languages(["Q206760", "Q23681"])
('tr',)
>>> official_languages(["Q206760", "CY-06", "CY"])
('el-CY', 'tr-CY')

Some disputed areas are one entry under the law of several sides, such as
Western Sahara (EH), whose larger part Morocco administers, and which the
Sahrawi Republic (Q40362) claims. The country code or Wikidata ID of a side,
later in the chain, picks its law. Without one, the answer is what every law
makes official, or, if they share nothing, the default of the next area
outwards:

>>> official_languages(["Q47837", "EH", "MA"])
('ar-MA', 'zgh-MA')
>>> official_languages(["Q47837", "EH", "Q40362"])
('ar-EH',)
>>> official_languages(["Q47837", "EH"])
('ar-EH',)
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from importlib.resources import files

__all__ = ["DATASET_VERSION", "Place", "official_languages"]

Place = str | int
"""A Wikidata ID, such as "Q1034" or 1034, or an ISO 3166 code, such as "CH-BE"."""

Languages = tuple[str, ...]

# (own languages, default for the places within, laws by country code, or
# None). Own and default are None for a disputed place whose laws share no
# languages.
_Laws = dict[int | str, tuple[Languages, Languages]]
_Entry = tuple[Languages | None, Languages | None, _Laws | None]

_WIKIDATA_ID = re.compile(r"Q[1-9][0-9]*")


def _key(place: Place) -> int | str:
    """The dictionary key of a place: an integer for a Wikidata ID."""
    if type(place) is str:
        # Faster than _WIKIDATA_ID, and the same: "Q" and ASCII digits, no
        # leading zero. "QA" (Qatar) is an ISO code.
        digits = place[1:]
        if place[:1] == "Q" and digits.isdigit() and digits.isascii():
            if digits[0] != "0":
                return int(digits)
        return place.upper()
    if type(place) is int:
        return place
    if isinstance(place, bool) or not isinstance(place, (int, str)):
        raise TypeError(f"not a Wikidata ID or ISO code: {place!r}")
    return _key(str(place)) if isinstance(place, str) else int(place)


def _load() -> tuple[str, dict[int | str, _Entry]]:
    lookup = json.loads(
        files(__package__).joinpath("lookup.json").read_text(encoding="utf-8")
    )
    languages = [tuple(langs) for langs in lookup["languages"]]

    def pair(value: int | list[int]) -> tuple[Languages, Languages]:
        own, default = (value, value) if isinstance(value, int) else value
        return languages[own], languages[default]

    places: dict[int | str, _Entry] = {}
    for key, value in lookup["places"].items():
        key = int(key[1:]) if _WIKIDATA_ID.fullmatch(key) else key
        if isinstance(value, dict):
            laws = {_key(k): pair(v) for k, v in value.items() if k != "*"}
            if "*" in value:
                own, default = pair(value["*"])
                places[key] = (own, default, laws)
            else:
                places[key] = (None, None, laws)
        else:
            own, default = pair(value)
            places[key] = (own, default, None)
    return lookup["meta"]["version"], places


DATASET_VERSION, _PLACES = _load()
"""The version of the dataset in this package, such as "0.2.0"."""

__version__ = DATASET_VERSION


def official_languages(chain: Iterable[Place]) -> tuple[str, ...]:
    """Return the official languages of a place, most widely used first.

    `chain` lists the place and the areas that contain it, from the innermost
    outwards. If the dataset knows the place itself, the answer is its own
    languages. Otherwise it is the default of the innermost area around it that
    the dataset knows. If no place in the chain is known, the result is empty.

    For a disputed place under the laws of several countries, such as Western
    Sahara, the country codes that come later in the chain decide whose law
    applies; see the module documentation.
    """
    keys: Sequence[int | str] = [_key(place) for place in chain]
    for i, key in enumerate(keys):
        entry = _PLACES.get(key)
        if entry is None:
            continue  # Unknown here, try the next area outwards.
        own, default, laws = entry
        if laws:
            for outer in keys[i + 1 :]:
                if outer in laws:
                    own, default = laws[outer]
                    break
        result = own if i == 0 else default
        if result is None:
            continue  # No side chosen, and no languages common to all.
        return result
    return ()
