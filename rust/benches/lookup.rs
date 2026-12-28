// SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
// SPDX-License-Identifier: MIT

use std::hint::black_box;

use criterion::{Criterion, criterion_group, criterion_main};
use local_official_languages::{IsoCode, Place, official_languages};

const CH_BE: Place = Place::Iso(IsoCode::parse("CH-BE").unwrap());
const CH: Place = Place::Iso(IsoCode::parse("CH").unwrap());

fn bench(c: &mut Criterion) {
    // Biel/Bienne: known by its Wikidata ID, found in the first step.
    let known = [Place::Wikidata(1034), CH_BE, CH];
    c.bench_function("known municipality", |b| {
        b.iter(|| official_languages(black_box(&known)))
    });

    // A neighbourhood and a municipality that aren't listed: two misses
    // before the canton gives its default.
    let unlisted = [Place::Wikidata(1), Place::Wikidata(67849), CH_BE, CH];
    c.bench_function("unlisted place", |b| {
        b.iter(|| official_languages(black_box(&unlisted)))
    });
}

criterion_group!(benches, bench);
criterion_main!(benches);
