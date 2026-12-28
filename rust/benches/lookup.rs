// SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
// SPDX-License-Identifier: MIT

use std::hint::black_box;

use criterion::{Criterion, Throughput, criterion_group, criterion_main};
use local_official_languages::{IsoCode, Place, official_languages};

const CH_BE: Place = Place::Iso(IsoCode::parse("CH-BE").unwrap());
const CH: Place = Place::Iso(IsoCode::parse("CH").unwrap());

/// The generated tables, read as text: the benchmark can't see them otherwise.
const DATA: &str = include_str!("../src/data.rs");

/// A small deterministic random number generator (xorshift64*), so the
/// benchmark needs no extra dependency and every run sees the same chains.
struct Rng(u64);

impl Rng {
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 >> 12;
        self.0 ^= self.0 << 25;
        self.0 ^= self.0 >> 27;
        self.0.wrapping_mul(0x2545_f491_4f6c_dd1d)
    }

    fn pick<T: Copy>(&mut self, items: &[T]) -> T {
        items[(self.next() % items.len() as u64) as usize]
    }
}

/// Chains like those of an indexing pipeline, in random order: half start
/// with a municipality that the dataset knows, half with a place that it
/// doesn't know, such as a street or a neighbourhood, inside a municipality
/// that it doesn't know either. Each chain ends with a subdivision and its
/// country.
fn varied_chains(n: usize) -> Vec<[Place; 4]> {
    let mut known_ids = Vec::new();
    let mut subdivisions = Vec::new();
    for line in DATA.lines() {
        let line = line.trim_start();
        if let Some(rest) = line.strip_prefix('(') {
            if let Some((id, _)) = rest.split_once(", Entry::new") {
                if let Ok(id) = id.parse::<u64>() {
                    known_ids.push(id);
                } else if let Some(code) = id.strip_prefix("*b\"") {
                    let code = code.split('\\').next().unwrap();
                    if code.len() > 2 {
                        subdivisions.push(code);
                    }
                }
            }
        }
    }
    assert!(known_ids.len() > 1000 && subdivisions.len() > 200);

    let mut rng = Rng(0x9e37_79b9_7f4a_7c15);
    (0..n)
        .map(|i| {
            let code = rng.pick(&subdivisions);
            let subdivision = Place::Iso(IsoCode::parse(code).unwrap());
            let country = Place::Iso(IsoCode::parse(&code[..2]).unwrap());
            if i % 2 == 0 {
                let known = Place::Wikidata(rng.pick(&known_ids));
                [known, subdivision, country, country]
            } else {
                // Wikidata has well over 100 million items, almost none of
                // them in the dataset.
                let street = Place::Wikidata(200_000_000 + rng.next() % 100_000_000);
                let town = Place::Wikidata(200_000_000 + rng.next() % 100_000_000);
                [street, town, subdivision, country]
            }
        })
        .collect()
}

fn bench(c: &mut Criterion) {
    // Biel/Bienne: known by its Wikidata ID, found in the first step.
    let known = [Place::Wikidata(1034), CH_BE, CH];
    c.bench_function("same chain, known municipality", |b| {
        b.iter(|| official_languages(black_box(&known)))
    });

    // A neighbourhood and a municipality that aren't listed: two misses
    // before the canton gives its default.
    let unlisted = [Place::Wikidata(1), Place::Wikidata(67849), CH_BE, CH];
    c.bench_function("same chain, unlisted place", |b| {
        b.iter(|| official_languages(black_box(&unlisted)))
    });

    // Different chains on every call, so the CPU can't predict the binary
    // searches. Criterion reports the time for all of them; divide by the
    // number of chains for one lookup, or read the throughput.
    let chains = varied_chains(4096);
    let mut group = c.benchmark_group("varied chains");
    group.throughput(Throughput::Elements(chains.len() as u64));
    group.bench_function("4096 lookups", |b| {
        b.iter(|| {
            let mut total = 0;
            for chain in &chains {
                total += official_languages(black_box(chain)).len();
            }
            total
        })
    });
    group.finish();
}

criterion_group!(benches, bench);
criterion_main!(benches);
