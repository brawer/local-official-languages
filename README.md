<!--
SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
SPDX-License-Identifier: MIT
-->

# Local Official Languages

A machine-readable dataset of the official languages of countries, their
subdivisions (such as cantons or states), and municipalities. Languages are given
as [BCP 47 tags](https://en.wikipedia.org/wiki/IETF_language_tag) that include the
region, such as `de-CH` for German in Switzerland. Countries and
subdivisions can also define a default for the places within them, so you don't
have to scrape Wikidata or maintain your own tables.

**Status:** Work in progress. Every country is listed. Switzerland is covered
down to the municipalities, with sources in Wikidata, and Spain down to the
municipalities where a regional language applies only locally, and so is
Belgium. The subdivisions and municipalities of other countries are still
missing.


## Usage

Build the dataset with [uv](https://docs.astral.sh/uv/):

```sh
uv run lol-compile
```

This writes the data to `dist/local-official-languages.json`, and a bill of
materials to `dist/local-official-languages.cdx.json`.

To find the official languages of a municipality, pass its Wikidata ID and the ISO
code of its subdivision, or of its country if you don't know the subdivision:

```python
import json
from pathlib import Path

path = Path("dist/local-official-languages.json")
dataset = json.loads(path.read_text(encoding="utf-8"))


def official_languages(qid: str, code: str) -> list[str]:
    if municipality := dataset["municipalities"].get(qid):
        return municipality["languages"]
    # Try the subdivision first, then the country: "CH-BE", "CH".
    for area in (dataset["subdivisions"].get(code), dataset["countries"].get(code[:2])):
        if area:
            return area["child_default"] or area["languages"]
    return []


print(official_languages("Q1034", "CH-BE"))  # Biel/Bienne: ['de-CH', 'fr-CH']
print(official_languages("Q70", "CH-BE"))  # City of Bern: ['de-CH']
```

Municipalities are only listed if their languages differ from the default. The
default for a subdivision or country is its `child_default` or, if that is empty,
its own `languages`.

Biel/Bienne shows why the dataset has several levels:

| Place | Official languages | Default for places within |
| --- | --- | --- |
| Switzerland | `de`, `fr`, `it` | `de` |
| Canton of Bern | `de`, `fr` | `de` |
| Biel/Bienne | `de`, `fr` | – |

The canton of Bern has two official languages, but most of its municipalities only
use German, so its default is `de`. Biel/Bienne is officially bilingual, and
therefore lists both languages itself.

If a municipality is not in the dataset, but you know its subdivision or country,
use the `child_default` of the subdivision. If that is missing or empty, use the
`child_default` of the country.

Where ISO 3166-2 has two levels, both work as the code. Belgium, for example, has
regions (`BE-WAL`) and provinces (`BE-WLG` for Liège), and Spain has autonomous
communities (`ES-CT`) and provinces (`ES-B` for Barcelona). A province has the
same languages as its region, and names it in `parent`.

As always when working with language tags, don't compare them as strings. Use a
matching algorithm such as those in [RFC 4647](https://www.rfc-editor.org/rfc/rfc4647),
so that, for example, a filter for `pt` also finds `pt-BR`.

Tags in this dataset include the country, such as `es-MX` for Spanish in Mexico,
because spelling, vocabulary and number formats can differ between countries. If
you have no catalog for that exact tag, fall back along the parent locales of
[Unicode CLDR](https://cldr.unicode.org/): `es-MX` → `es-419` (Latin American
Spanish) → `es`, `en-IN` → `en-001` (International English) → `en`, or `pt-MZ` →
`pt-PT` → `pt`. Plain RFC 4647 lookup goes straight from `es-MX` to `es`, which
usually means Spanish as used in Spain. Libraries such as
[ICU](https://icu.unicode.org/) follow the CLDR parent locales for you.


## How languages are modelled

- **Order:** Languages are listed with the most widely used first, so you can walk
  the list in order of preference. The order is curated by hand from census or
  government sources: Belgium is `nl`, `fr`, `de`, and Norway `nb`, `nn`.
- **Specific tags:** Tags are as specific as is useful to software. Norway lists
  Bokmål (`nb`) and Nynorsk (`nn`) rather than generic Norwegian (`no`), and the
  Romansh municipalities in Graubünden list their idiom, such as Sursilvan
  (`rm-CH-sursilv`).
- **Partly official languages:** Some languages are official only in certain
  regions, or only for speakers of that language. Such a language is listed where
  it is fully official, not for the whole country. Romansh, for example, is an
  official language of the Swiss Confederation only in dealings with Romansh
  speakers, so Switzerland lists `de`, `fr`, `it`, and Romansh appears in the
  canton of Graubünden and its Romansh municipalities. People are complicated:
  the canton writes Romansh in its standard form, Rumantsch Grischun
  (`rm-CH-rumgr`), while each municipality uses its local idiom. Sami in Norway
  works the same way: it is equal to Norwegian in the Sami administrative area,
  so we store it with the municipalities there. This is also why Wikidata, which lists all
  of a country's official languages, sometimes says more than this dataset.
- **Sign languages** are left out. Several countries recognise a sign language in
  law, but software hardly ever needs it when it picks a language for text.


## Licensing

- The output data and its source in `data/` are released
  under [CC0-1.0](LICENSES/CC0-1.0.txt).
- The pipeline code (the scripts in this repository) is licensed under
  [MIT](LICENSES/MIT.txt).
- `vendor/cldr-reference.json` is extracted from Unicode CLDR and licensed under
  [Unicode-3.0](LICENSES/Unicode-3.0.txt). It is only used for validation, and is
  not part of the output data.

This repository is [REUSE](https://reuse.software/) compliant.


## Design

See [Technical Design](TECHNICAL_DESIGN.md) for the data pipeline, validation
rules, bill of materials, and design trade-offs.
