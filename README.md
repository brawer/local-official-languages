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

**Status:** Work in progress. Switzerland is covered down to the municipalities,
with sources in Wikidata. Other countries only have a few sample entries.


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
| Switzerland | `de`, `fr`, `it`, `rm` | `de` |
| Canton of Bern | `de`, `fr` | `de` |
| Biel/Bienne | `de`, `fr` | – |

The canton of Bern has two official languages, but most of its municipalities only
use German, so its default is `de`. Biel/Bienne is officially bilingual, and
therefore lists both languages itself.

If a municipality is not in the dataset, but you know its subdivision or country,
use the `child_default` of the subdivision. If that is missing or empty, use the
`child_default` of the country.

As always when working with language tags, don't compare them as strings. Use a
matching algorithm such as those in [RFC 4647](https://www.rfc-editor.org/rfc/rfc4647),
so that, for example, a filter for `pt` also finds `pt-BR`.


## Licensing

- The output data and its source, `data/official_languages.yaml`, are released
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
