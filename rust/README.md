<!--
SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
SPDX-License-Identifier: MIT
-->

# local-official-languages

Official languages of countries, subdivisions and municipalities, from the
[local-official-languages](https://github.com/brawer/local-official-languages)
dataset.

```rust
use local_official_languages::{official_languages, IsoCode, Place};

const CH_BE: Place = Place::Iso(IsoCode::parse("CH-BE").unwrap());
const CH: Place = Place::Iso(IsoCode::parse("CH").unwrap());

// Biel/Bienne (Q1034), a municipality in the canton of Bern, is bilingual.
assert_eq!(
    official_languages(&[Place::Wikidata(1034), CH_BE, CH]),
    ["de-CH", "fr-CH"],
);
```

You pass a place and the areas that contain it, from the innermost outwards,
as Wikidata IDs or ISO 3166 codes. For disputed areas, it is your
responsibility to pass the containment chain according to whichever side you
pick; the dataset records what each side's law says, but takes no side. See
the crate documentation for an example.

The data is compiled into the crate as sorted static tables. A lookup takes
about ten nanoseconds, allocates nothing, and needs no standard library.

## Performance

Measured with `cargo bench` on a MacBook with an Apple M5 (4 performance and
6 efficiency cores, 16 GB of memory), running on battery with Low Power Mode
off, with Rust 1.100. macOS doesn't report the clock rate, and it varies with
load; benchmarks like this one run on a performance core at or near its top
speed.

| Benchmark | Time per lookup |
|---|---|
| The same chain again and again, place known | 3.8 ns |
| The same chain again and again, two unknown places first | 9.9 ns |
| 4,096 different chains in random order | 10.6 ns |

The varied chains are closest to real use, such as an indexing pipeline: half
of them start with a municipality that the dataset knows, and half with two
places that it doesn't know, followed by a subdivision and its country. The
tables take up about 40 KB, so they stay in the CPU cache. At these speeds, a
cache in front of the lookup is unlikely to pay off.

## Building from the repository

`src/data.rs` is generated from the dataset and not checked in. In a checkout
of the repository, run `uv run lol-compile` first, then `cargo test` in this
folder.

## License

The code is under the MIT license, and the data it contains under CC0 1.0.
