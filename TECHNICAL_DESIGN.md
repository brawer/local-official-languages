<!--
SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
SPDX-License-Identifier: MIT
-->

# Technical Design

## Overview

The project keeps three kinds of data apart:

| Data | Location | Purpose |
| --- | --- | --- |
| Source | `data/official_languages.yaml` | Curated by humans |
| Reference | `vendor/cldr-reference.json` | Validates the source; extracted from Unicode CLDR |
| Output | `dist/` | Compiled dataset (JSON) and its bill of materials (CycloneDX 1.7); not checked in |

Three tools work on this data:

- `lol-vendor-cldr` extracts the reference data from a CLDR release.
- `lol-validate` checks the source data.
- `lol-compile` builds the output.


## Validation

`lol-validate` checks that:

- Country and subdivision codes are known to CLDR, unless an entry is marked as
  `disputed`.
- Language tags are valid BCP 47 and as short as possible: `de` instead of
  `de-DE`, but `de-CH` stays as it is.
- Wikidata IDs are well-formed and unique. Whether an ID refers to the right place
  is not checked.
- Subdivisions and municipalities refer to countries and subdivisions that are
  defined in the source data.

CI runs these checks on every pull request. It also validates the generated bill of
materials against the CycloneDX schema, and checks code style and REUSE compliance.


## Seeding from Wikidata (planned)

*Not implemented yet.*

A script will create a first version of `data/official_languages.yaml` by sending
SPARQL queries to the Wikidata Query Service (WDQS):

1. **Countries:** instances (`P31`) of country (`Q6256`) with an ISO 3166-1 alpha-2
   code (`P297`) and official languages (`P37`). Only countries known to CLDR are
   kept.
2. **Subdivisions:** items with an ISO 3166-2 code (`P300`), country (`P17`), and
   official languages (`P37`). Queries are split by country or subdivision to avoid
   WDQS timeouts.
3. **Municipalities:** instances of municipality (`Q15284`) or of its subclasses
   (`P31/P279*`), with country (`P17`), subdivision (`P131`), and official languages
   (`P37`). They are queried country by country and identified by Wikidata ID.
4. **Languages:** mapped to BCP 47 through their IETF language tag (`P305`). A
   language without a tag becomes a `wd:Q…` placeholder. `lol-validate` rejects
   placeholders, so missing mappings get noticed instead of silently disappearing.

Wikidata is only a starting point, because it mixes historical, de facto, and
disputed claims. Seeded data has to pass `lol-validate` and manual review before it
gets merged.


## Design Decisions

### YAML source, JSON output

YAML is easy to read and review, and it allows comments. Compiling it to JSON means
that consumers don't need a YAML parser.

In the output, countries and subdivisions are keyed by ISO code, and municipalities
by Wikidata ID, so consumers can look up entries directly. `lol-compile` sorts all
entries by key, so the same input always produces the same JSON file.

### CLDR for validation only

CLDR provides the list of known country and subdivision codes. Language tags are
checked with the [langcodes](https://pypi.org/project/langcodes/) Python library.

No CLDR data is copied into the output. This keeps material under the Unicode-3.0
license out of the dataset, which is released under CC0-1.0.

### Bill of materials in CycloneDX 1.7

The bill of materials (BOM) records what is in a release and how it was built:

- **Contents:** Supplier, version, license, package URL (PURL), and SHA-256 hash of
  the dataset. The `dependencies` section only covers the released data.
- **Build process:** The `formulation` section lists the tools (`lol-validate`,
  `lol-compile`) and their inputs (the source YAML and CLDR).

The BOM contains a timestamp. For reproducible builds, set `SOURCE_DATE_EPOCH` or
pass `--source-date-epoch` to `lol-compile`.

### Signed releases (planned)

*Not implemented yet.*

A release workflow will sign the compiled JSON with Sigstore, using GitHub's
`actions/attest`. Consumers can then verify where the data came from, without having
to trust a separate BOM file.

### Python tooling

`uv` provides reproducible environments, and `ruff` lints and formats the code. The
code is a regular Python package in `src/`, which makes the tools available as
commands such as `uv run lol-compile`.
