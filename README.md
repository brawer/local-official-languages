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

**Status:** Work in progress. Every country is listed. Switzerland is covered down
to the municipalities, with sources in Wikidata, and Spain down to the
municipalities where a regional language applies only locally, and so is Belgium.
Austria, Canada, Finland, Germany, Italy, Norway, Serbia and Sweden are covered
down to the municipalities with their own language rules, and in Vojvodina down to
the villages. Moldova has its own entries for Gagauzia and Transnistria, Georgia
for Abkhazia and South Ossetia, Kosovo for its municipalities with other official
languages, Western Sahara for the Sahrawi Republic, Somalia for Somaliland, and
Taiwan for its Hakka and Indigenous areas, under the law of both sides. The subdivisions and municipalities of other countries are still
missing.


## Usage

Install the package for your language. Each one has the data built in, so you
don't need to build anything:

- **Python:** [`local-official-languages` on PyPI](https://pypi.org/project/local-official-languages/),
  for Python 3.10 and later, with no dependencies:
  `pip install local-official-languages` or `uv add local-official-languages`.
- **Rust:** [`local-official-languages` on crates.io](https://crates.io/crates/local-official-languages),
  with no dependencies and no standard library needed, for lookups of about ten
  nanoseconds that allocate nothing: `cargo add local-official-languages`.
  See the [documentation on docs.rs](https://docs.rs/local-official-languages).
- **Other languages:** download the data files from the
  [latest release](https://github.com/brawer/local-official-languages/releases/latest).
  `local-official-languages.lookup.json` is a compact file for looking up
  places, about 30 KB, and [examples/lookup.py](examples/lookup.py) shows in a
  few lines how to use it. `local-official-languages.json` has the complete
  data, with names and Wikidata IDs, and `local-official-languages.cdx.json` is
  a bill of materials.

All of them have the same version as the dataset, and come from the same
release workflow.

To find the official languages of a place, pass it together with the areas that
contain it, from the innermost to the outermost, as Wikidata IDs or ISO 3166
codes. Clients with OpenStreetMap data can take them from the `wikidata` and
`ISO3166-2` tags of the boundaries around a point. In Python:

```python
from local_official_languages import official_languages

official_languages(["Q1034", "CH-BE", "CH"])  # Biel/Bienne: ('de-CH', 'fr-CH')
official_languages(["Q67849", "CH-BE", "CH"])  # Pieterlen: ('de-CH',)
official_languages(["Q67016", "CH-BE", "CH"])  # Orvin: ('fr-CH',)
```

And in Rust:

```rust
use local_official_languages::{official_languages, IsoCode, Place};

const CH_BE: Place = Place::Iso(IsoCode::parse("CH-BE").unwrap());
const CH: Place = Place::Iso(IsoCode::parse("CH").unwrap());

official_languages(&[Place::Wikidata(1034), CH_BE, CH]) // Biel/Bienne: ["de-CH", "fr-CH"]
```

These three are neighbours in the canton of Bern. Biel/Bienne is bilingual,
Pieterlen uses German like most of the canton, and Orvin uses French.

Places are only listed if their languages differ from the default. The
default for a subdivision or country is its `child_default` or, if that is empty,
its own `languages`; for a municipality or other place, its own `languages`.

Biel/Bienne shows why the dataset has several levels:

| Place | Official languages | Default for places within |
| --- | --- | --- |
| Switzerland | `de`, `fr`, `it` | `de` |
| Canton of Bern | `de`, `fr` | `de` |
| Biel/Bienne | `de`, `fr` | – |

The canton of Bern has two official languages, but most of its municipalities only
use German, so its default is `de`. Biel/Bienne is officially bilingual, and
therefore lists both languages itself.

If a place is not in the dataset, the lookup uses the default of the finest area
around it that is: a village's municipality, a municipality's subdivision, or
else its country. IDs the
dataset doesn't know, such as districts or neighbourhoods, are skipped.

The first item is the place you ask about. Passing `["CH-BE", "CH"]` asks about
the canton itself, which gives its own languages, `de` and `fr`. To ask about a
place within the canton, pass that place first, even if the dataset may not
know it.

Where ISO 3166-2 has two levels, both work as the code. Belgium, for example, has
regions (`BE-WAL`) and provinces (`BE-WLG` for Liège), and Spain has autonomous
communities (`ES-CT`) and provinces (`ES-B` for Barcelona). A province has the
same languages as its region, and names it in `parent`.

A few areas are disputed, such as Western Sahara. There, the dataset takes no
side: the areas you pass decide whose law applies. `["Q47837", "EH", "MA"]` asks
about Laayoune in Western Sahara under Moroccan law, which gives Arabic and
Amazigh. `["Q47837", "EH"]` names no side, and gives what every side's law makes
official, Arabic. Entries for disputed areas are marked `disputed` in the full
JSON file, and are in `data/disputed/`.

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


### Verifying a download

Each release on GitHub carries the three files, signed with
[Sigstore](https://www.sigstore.dev/) by the workflow that built them. To check
that a file is unchanged and comes from this repository:

```sh
gh attestation verify local-official-languages.lookup.json --repo brawer/local-official-languages
```

The packages on PyPI and crates.io are published by the same workflow, with
[Trusted Publishing](https://docs.pypi.org/trusted-publishers/), so no
long-lived token can publish them. PyPI shows the Sigstore attestation of each
file on the package page.

### Building from source

Contributors who change the data or the code build everything with
[uv](https://docs.astral.sh/uv/):

```sh
uv run lol-compile
```

This writes the three data files to `dist/`, and the data inside the Python
package (`python/`) and the Rust crate (`rust/`). See
[TECHNICAL_DESIGN.md](TECHNICAL_DESIGN.md) for how the pieces fit together.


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
