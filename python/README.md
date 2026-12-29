<!--
SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
SPDX-License-Identifier: MIT
-->

# local-official-languages

Official languages of countries, subdivisions and municipalities, from the
[local-official-languages](https://github.com/brawer/local-official-languages)
dataset.

```python
from local_official_languages import official_languages

# Biel/Bienne (Q1034), a municipality in the canton of Bern, is bilingual.
official_languages(["Q1034", "CH-BE", "CH"])  # ('de-CH', 'fr-CH')
official_languages([1034, "CH-BE", "CH"])  # the same, with an integer ID
```

You pass a place and the areas that contain it, from the innermost outwards,
as Wikidata IDs or ISO 3166 codes. For disputed areas, it is your
responsibility to pass the containment chain according to whichever side you
pick; the dataset records what each side's law says, but takes no side. See
the module documentation for an example.

The package has no dependencies and needs Python 3.10 or later.

## Building from the repository

`src/local_official_languages/lookup.json` is generated from the dataset and
not checked in. In a checkout of the repository, run `uv run lol-compile`
first, then `uv run --with pytest pytest` in this folder.

## License

The code is under the MIT license, and the data it contains under CC0 1.0.
