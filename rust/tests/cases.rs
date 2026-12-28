// SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
// SPDX-License-Identifier: MIT

//! Runs the lookups in tests/lookup-cases.txt, which the Python tests share.

use local_official_languages::{IsoCode, Place, official_languages};

const CASES: &str = include_str!("../../tests/lookup-cases.txt");

fn parse_place(s: &str) -> Place {
    match s.strip_prefix('Q').map(str::parse::<u64>) {
        Some(Ok(id)) => Place::Wikidata(id),
        _ => Place::Iso(IsoCode::parse(s).unwrap_or_else(|| panic!("bad code {s}"))),
    }
}

#[test]
fn shared_cases() {
    let mut count = 0;
    for line in CASES.lines() {
        let line = line.split('#').next().unwrap().trim();
        if line.is_empty() {
            continue;
        }
        let (chain, expected) = line.split_once("->").unwrap();
        let chain: Vec<Place> = chain.split_whitespace().map(parse_place).collect();
        let expected: Vec<&str> = expected.split_whitespace().collect();
        assert_eq!(official_languages(&chain), expected, "{line}");
        count += 1;
    }
    assert!(count > 50, "only {count} cases");
}

#[test]
fn iso_codes() {
    let code = IsoCode::parse("ch-be").unwrap();
    assert_eq!(code.as_str(), "CH-BE");
    assert_eq!(code.to_string(), "CH-BE");
    assert_eq!(format!("{code:?}"), "IsoCode(\"CH-BE\")");
    assert_eq!(IsoCode::parse(""), None);
    assert_eq!(IsoCode::parse("TOO-LONG-1"), None);
    assert_eq!(IsoCode::parse("CH BE"), None);
    assert_eq!(IsoCode::parse("ÄÖ"), None);
}

#[test]
fn empty_chain() {
    assert!(official_languages(&[]).is_empty());
}

#[test]
fn dataset_version() {
    assert!(!local_official_languages::DATASET_VERSION.is_empty());
}
