<!--
SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
SPDX-License-Identifier: MIT
-->

# Technical Design

## Overview

The project keeps three kinds of data apart:

| Data | Location | Purpose |
| --- | --- | --- |
| Source | `data/*.yaml` | Curated by humans |
| Reference | `vendor/cldr-reference.json` | Validates the source; extracted from Unicode CLDR |
| Output | `dist/` | Compiled dataset (JSON) and its bill of materials (CycloneDX 1.7); not checked in |

Four tools work on this data:

- `lol-vendor-cldr` extracts the reference data from a CLDR release.
- `lol-seed` fills in countries and municipalities from Wikidata.
- `lol-validate` checks the source data.
- `lol-format` rewrites the source files in their canonical format.
- `lol-compile` builds the output.


## Validation

`lol-validate` checks that:

- Every file is valid YAML without duplicate keys, and every entry is in the file
  of its country.
- Every file is in the canonical format that `lol-seed` and `lol-format` write:
  lists inline, and long text folded at 88 columns. After editing a file by hand,
  run `uv run lol-format`.
- Country and subdivision codes are known to CLDR, unless an entry is marked as
  `disputed`.
- Language tags are valid BCP 47 and as short as possible: `de` instead of
  `de-DE`, but `de-CH` stays as it is. A script stays where CLDR has a locale
  for it, such as `zh-Hans` or `sr-Latn`, because software needs to know it; a
  redundant one, such as `en-Latn`, is rejected.
- CLDR knows each language in the country of the entry: either it has a locale,
  such as `de-CH` for German in Switzerland, or it lists the language as spoken
  in that country, such as Samoan in Samoa. This catches mistyped language codes.
  Where CLDR is wrong, an entry lists the languages in `cldr_disagreements`, such
  as `[fr, nrf]` for Jersey. The check skips them, and reports a disagreement
  that is no longer needed. The output leaves this field out.
- Wikidata IDs are well-formed and unique. Whether an ID refers to the right place
  is not checked.
- Subdivisions refer to countries, and places to countries, subdivisions or
  other places, that are defined in the source data. Following `part_of`
  upwards reaches a country, and, for a place under several laws, the country
  of each law.
- A subdivision with a `parent`, such as a province within its region, has the
  same `languages` and `child_default` as the parent. The copy lets clients look
  up either ISO code, and the check keeps the two from drifting apart.

CI runs these checks on every pull request. It also validates the generated bill of
materials against the CycloneDX schema, and checks code style and REUSE compliance.


## Seeding from Wikidata

`lol-seed` fills one source file from Wikidata. Pass `--region 001` for the
countries in `data/001.yaml`, or a country code for its municipalities. For now,
only Switzerland is supported for municipalities:

```sh
uv run lol-seed --contact you@example.com --region CH
```

Seeding one region at a time keeps the load on the Wikidata Query Service low.

The contact address is sent to Wikidata in the User-Agent header, as required by the
Wikimedia bot policy. Without it, the tool refuses to run.

1. **Query:** The tool asks the Wikidata Query Service for current and former
   municipalities, their names, official languages (`P37`), and the areas they are
   located in (`P131`). Raw results are kept in `cache/`, which is not checked in.
   Pass `--refresh` to query Wikidata again.
2. **Languages:** Languages are mapped to BCP 47 through their IETF language tag
   (`P305`), and regional variants such as `de-CH` to `de`. A language without a tag
   becomes a `wd:Q…` placeholder, which `lol-validate` rejects.
3. **Exceptions:** Only municipalities whose languages differ from the default of
   their subdivision are written. This replaces all municipalities of the seeded
   country; the rest of the file stays as it is.
4. **Report:** The tool lists the municipalities in multilingual subdivisions that
   have no official language in Wikidata. Until this is fixed, looking them up
   returns the default of their subdivision, which can be wrong.

Sign languages are left out, for countries and municipalities alike. Some
countries recognise a sign language in law, but software hardly ever needs it
when it picks a language for text, and whether such recognition makes a language
official is often debated. `lol-seed` drops any language that Wikidata classifies
as a sign language (`Q34228`).

For the countries, Wikidata is often less reliable than for municipalities, so
`--region 001` works differently:

1. **Query:** One query fetches every item with an ISO 3166-1 code (`P297`) and its
   official languages. It ignores claims that have ended, and claims that apply
   to only a part of the country (`P518`), whose languages we store with the
   subdivisions. Preferred claims win over normal ones.
2. **Order:** Languages are listed with the most widely used first, so clients
   can walk the list in order of preference. Wikidata has no usable figures for
   this, and we don't take them from CLDR, so the order is curated by hand from
   census or government sources. It is kept as long as the languages of a
   country stay the same; when they change, the report lists the country, so
   that someone reviews the new order.
   "Most widely used" means the language that most people use in daily life,
   as the census or a government survey reports it: the home or habitual
   language where such figures exist, otherwise the mother tongue. Where a
   language is placed differently, such as a second language that more people
   speak than any home language, the entry's note says so.
3. **Agreement:** A country is written from Wikidata only if its languages match
   those that CLDR lists as official for it. Otherwise the existing entry stays as
   it is, so entries fixed by hand survive a refresh. `child_default` is kept, and
   so is `note`, a short explanation of how we chose the languages of a place.
   Notes help with politically sensitive places such as North Macedonia; they
   are not part of the output. They are fields rather than YAML comments,
   because `lol-seed` rewrites the file and would lose comments.
4. **Report:** The tool lists every country where Wikidata and CLDR differ, for
   review.

Countries, subdivisions, and `child_default` are curated by hand. Mistakes in
municipalities should be fixed in Wikidata, because manual edits get lost when the
tool runs again. Former municipalities are kept, so that lookups remain stable when
municipalities merge.


## Design Decisions

### One source file per country

`data/001.yaml` lists the countries; 001 is the region code for the world.
`data/XX.yaml` holds the subdivisions and places of country XX, so `lol-seed`
only ever rewrites the file of the country it seeds, and changes stay small to
review. Disputed entries go in `data/disputed/` instead; see below. `lol-validate` checks that every entry is in the right file, and
reports errors with the file name and line.

### YAML source, JSON output

YAML is easy to read and review, and it allows comments. Compiling it to JSON means
that consumers don't need a YAML parser.

In the output, countries and subdivisions are keyed by ISO code, and places by
Wikidata ID, so consumers can look up entries directly. `lol-compile` sorts all
entries by key, so the same input always produces the same JSON file.

Some places have more than one ISO code. Åland is a country, AX, and also a
region of Finland, FI-01; Puerto Rico is PR and US-PR; Guadeloupe is GP, FR-971 and
FR-GUA. The entry that holds the data lists the other codes in `aliases`, such as
`aliases: [FI-01]` on AX, so clients can pass either code. An alias names the
same area, or a part of it where the same languages apply, as NO-21 (Svalbard) is
part of SJ. It is not for disputed areas, where different laws apply: those get
separate entries, marked `disputed`, under the Wikidata item for each claimant's
entity.

`lol-compile` also writes a compact lookup file, `local-official-languages.lookup.json`,
for clients that only need the answer, such as a web page. It lists each distinct
list of languages once, most used first. A map from keys to indexes then gives each
place, under its Wikidata ID and, for countries and subdivisions, also under its ISO
code. An area whose default differs from its own languages gets a pair of indexes.
A place whose languages are the default of the area it is part of is left out, so
the source may list such places for documentation without bloating the file. Clients pass a place with the areas around it, finest first, and
[examples/lookup.py](examples/lookup.py) shows the lookup. With about 1,200 keys and
under 300 distinct lists, the file is a sixth of the size of the full JSON, and
parses into a flat map instead of a thousand nested objects.

The source uses short tags, such as `de`. In the output, `lol-compile` adds the
region of the country, such as `de-CH`, unless the tag already has one. Clients
need to know the country anyway, so a more specific tag costs them nothing, and it
helps with choosing spelling and formats: Swiss German, for example, has no ß.

### Places

Below the subdivisions, the dataset has `places`: municipalities, villages and
other places, keyed by Wikidata ID. Each names the area it is part of in
`part_of`: a country code, a subdivision code, or the Wikidata ID of another
place, so a village can be part of its municipality. Countries name their
levels differently, and the lookup doesn't need to know the level, so the
dataset has no fixed levels below the subdivisions. `lol-validate` checks that
`part_of` names an entry of the dataset, and that following it upwards reaches a
country without going in a loop. The country isn't written in the entry, but
follows from the chain, and decides the file the place goes in and the region of
its language tags. Whether `part_of` matches reality isn't checked, since the
check runs offline.

### Disputed areas

A disputed area is claimed by more than one country, and each may apply its own
law. This project wants to stay out of geopolitics as much as it can. It records
what each side's law says, and intentionally leaves the choice of side to the
clients of the dataset, such as mapping services, which usually have to decide on
a viewpoint for their maps anyway. Entries for disputed areas are marked
`disputed`, and the areas that the client passes around a place decide whose law
applies. So that no country's file holds them, they go in `data/disputed/`, one
file per dispute, such as `data/disputed/western-sahara.yaml`. There are two
cases.

- **Separate Wikidata items.** Wikidata often has one item per regime: Western
  Sahara (Q6250), which the UN lists as a non-self-governing territory, and the
  Sahrawi Arab Democratic Republic (Q40362), which claims it. Each gets its own
  entry. The ISO code goes with the entity ISO assigns it to, here EH. An entry
  for an entity without an ISO code has no `code` and no `country`, and is keyed
  by its Wikidata ID. If another country's law set it up, `under_law_of` names
  that country; a self-declared state, such as the Sahrawi Republic, has no such
  field.
- **One entry, several laws.** Western Sahara is one territory with one ISO code,
  whoever runs it. Its entry lists the languages under each country's law in
  `laws`, such as `{under_law_of: MA, languages: [ar, zgh]}` for Morocco, which
  administers most of it, and `{under_law_of: Q40362, languages: [ar]}` for the
  Sahrawi Republic. A state without an ISO code is named by the Wikidata ID of
  its entry, which must be a disputed country entry without a code. No law is
  the main one: every law has the same fields, and the laws are sorted, by
  country code and then by Wikidata ID. A place under several laws has a
  `part_of` in each law instead of one of its own, since the area it is part of
  depends on the law: Prizren is part of `XK` under Kosovo's law, and of `RS-KM`
  under Serbia's. Next to `laws`, the entry may list in `languages` what every
  law makes official, such as Arabic for Western Sahara, for clients that pick no
  side.

  In the lookup file, such a place maps to an object, `{"*": …, "MA": …}`, and the
  lookup uses a law whose country code or Wikidata ID appears later in the
  client's list: `[Laayoune, EH, MA]` gives Arabic and Amazigh under Moroccan
  law, and `[Laayoune, EH, Q40362]` Arabic under Sahrawi law. A state without an
  ISO code has no region to add to its tags, so its entry and laws give one where
  it makes sense, such as `ar-EH` for the Sahrawi Republic, which claims Western
  Sahara. Northern Cyprus has bare tags, since `CY` would be the region of the
  other side. Without such a
  code, `[Laayoune, EH]` gives `"*"`, the languages every law makes official. If
  the laws share none, there is no `"*"`, and the lookup goes on to the next area
  outwards, as for a place the dataset doesn't know.

`under_law_of` names whose law gives the languages. It says nothing about who
runs the authorities in fact, or who is entitled to the area. The data says
nothing about which country a place is in, which also keeps the lookup file
small: it holds only places whose languages differ from their surroundings. Both
`under_law_of` and `laws` are only allowed on entries marked `disputed`.

Kosovo has no code in ISO 3166-1. The dataset uses `XK`, a code that ISO leaves
for user assignment, because the Unicode Consortium uses it in
[CLDR](https://cldr.unicode.org/), and with it [ICU](https://icu.unicode.org/)
and the many libraries built on CLDR data; the European Commission and others use
it too. ISO 3166-2 lists the area under Serbia as `RS-KM`, which gives Serbia's
law. Serbia's rule for minority languages depends on its latest census, which has
not covered Kosovo since 2002, so the dataset applies it to Kosovo's census of
2024, and says so in the notes.

### CLDR for validation only

CLDR provides the list of known country and subdivision codes, and of the
locales it has data for. Language tags are checked with the
[langcodes](https://pypi.org/project/langcodes/) Python library.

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

### Releases

Releases are made by [release-please](https://github.com/googleapis/release-please).
On every push to `main`, it keeps a release PR up to date with the next version and
the changelog, computed from the
[Conventional Commits](https://www.conventionalcommits.org/) since the last
release: `feat` raises the minor version and `fix` the patch version, and before
1.0 a breaking change raises only the minor version. Merging the release PR tags
the release, such as `v0.1.0`. The version lives in `pyproject.toml`, which
release-please updates together with `uv.lock` and `CHANGELOG.md`, and
`lol-compile` reads it from there.

release-please creates the GitHub release as a draft. The release workflow then
builds the dataset at the tag, signs the three files with Sigstore through GitHub's
artifact attestations, attaches them to the draft, and publishes it. The repository
has immutable releases, so a published release can't take more files. The build uses the commit time as `SOURCE_DATE_EPOCH`, so
building the same tag again gives the same bytes. Consumers can check where a file
came from with `gh attestation verify`, without having to trust a separate BOM
file.

release-please runs with a token of a GitHub App, because pull requests and
releases made with the workflow's own `GITHUB_TOKEN` don't trigger other
workflows, such as the checks on the release PR. The workflow pins its actions by
commit SHA, since it handles the App's private key, and Dependabot keeps those
pins and the Python dependencies up to date.

### Rust crate

The crate in `rust/` compiles the lookup into the binary. `lol-compile` writes
`rust/src/data.rs` from the same data as the lookup JSON: Wikidata IDs as integers
and ISO codes as eight padded bytes, each in a sorted static table searched by
binary search, and language lists as static slices. A lookup thus needs no parsing
at startup, allocates nothing and works without the standard library; it takes about
ten nanoseconds (see `rust/README.md`). A large `match` on strings would have been
the other obvious choice, but rustc compiles it into comparisons one after another,
and it slows down compiling.

The generated file is not checked in, so data PRs don't have to regenerate it.
The lookups in `tests/lookup-cases.txt` run in both the Python and the Rust
tests, so the two implementations agree. release-please gives the crate the
version of the dataset, so a data fix is also a new crate version.

The release workflow publishes the crate to crates.io and the Python package to
PyPI with Trusted Publishing ([crates.io](https://crates.io/docs/trusted-publishing),
[PyPI](https://docs.pypi.org/trusted-publishers/)): each registry accepts a
short-lived token only from its job in `release.yml`, running in the GitHub
environment `release`, which only runs on `main` may use. The repository stores no
token for either registry. PyPI also gets a Sigstore attestation for each file.

### Python package

The package in `python/` contains the lookup JSON, which `lol-compile` copies
into it, and loads it into two dictionaries on import, in about a millisecond.
Wikidata IDs become integers, so `"Q1034"` and `1034` find the same place. A
lookup takes 250–500 ns, depending on the Python version, and allocates no new
lists: the result is a tuple shared by all calls. The package has no
dependencies and supports Python 3.10 and later, which CI tests; the tooling
itself needs a newer Python, but is never published.

### Python tooling

`uv` provides reproducible environments, and `ruff` lints and formats the code. The
code is a regular Python package in `src/`, which makes the tools available as
commands such as `uv run lol-compile`.
