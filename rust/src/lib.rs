// SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
// SPDX-License-Identifier: MIT

//! Official languages of countries, subdivisions and municipalities.
//!
//! [`official_languages`] takes a place and the areas that contain it, from the
//! innermost outwards, as Wikidata IDs or ISO 3166 codes. It returns the
//! official languages as BCP 47 tags, the most widely used first:
//!
//! ```
//! use local_official_languages::{official_languages, IsoCode, Place};
//!
//! const CH_BE: Place = Place::Iso(IsoCode::parse("CH-BE").unwrap());
//! const CH: Place = Place::Iso(IsoCode::parse("CH").unwrap());
//!
//! // Biel/Bienne (Q1034), a municipality in the canton of Bern, is bilingual.
//! assert_eq!(
//!     official_languages(&[Place::Wikidata(1034), CH_BE, CH]),
//!     ["de-CH", "fr-CH"],
//! );
//!
//! // Pieterlen (Q67849) isn't in the dataset, so it gets the default of the
//! // canton of Bern for the municipalities within it.
//! assert_eq!(
//!     official_languages(&[Place::Wikidata(67849), CH_BE, CH]),
//!     ["de-CH"],
//! );
//! ```
//!
//! Places that the dataset doesn't know, such as districts or neighbourhoods,
//! are skipped. Clients with OpenStreetMap data can take the chain from the
//! `wikidata` and `ISO3166-2` tags of the boundaries around a point.
//!
//! The lookup allocates nothing: the result points into static data that is
//! compiled into the crate. The crate has no dependencies and works without
//! the standard library. A lookup takes about ten nanoseconds; see the
//! [README](https://github.com/brawer/local-official-languages/tree/main/rust#performance)
//! for measurements.
//!
//! # Disputed areas
//!
//! The dataset stays out of geopolitics as much as it can. For disputed areas,
//! it records what each side's law says, and offers no function that tells
//! which country or state a place is in. **It is the caller's responsibility to
//! pass the full containment chain, according to whichever side the caller
//! picks.** Mapping services usually make that choice for their maps anyway.
//!
//! Kyrenia (Q206760), for example, is administered by Northern Cyprus
//! (Q23681), which only Turkey recognizes. ISO 3166 lists it in the Kyrenia
//! district (CY-06) of the Republic of Cyprus:
//!
//! ```
//! use local_official_languages::{official_languages, IsoCode, Place};
//!
//! const KYRENIA: Place = Place::Wikidata(206760);
//! const NORTHERN_CYPRUS: Place = Place::Wikidata(23681);
//! const CY_06: Place = Place::Iso(IsoCode::parse("CY-06").unwrap());
//! const CY: Place = Place::Iso(IsoCode::parse("CY").unwrap());
//!
//! assert_eq!(official_languages(&[KYRENIA, NORTHERN_CYPRUS]), ["tr"]);
//! assert_eq!(official_languages(&[KYRENIA, CY_06, CY]), ["el-CY", "tr-CY"]);
//! ```
//!
//! Some disputed areas are one entry under the law of several sides, such as
//! Western Sahara (EH), whose larger part Morocco administers, and which the
//! Sahrawi Republic (Q40362) claims. The country code or Wikidata ID of a
//! side, later in the chain, picks its law. Without one, the answer is what
//! every law makes official, or, if they share nothing, the default of the
//! next area outwards:
//!
//! ```
//! use local_official_languages::{official_languages, IsoCode, Place};
//!
//! const LAAYOUNE: Place = Place::Wikidata(47837);
//! const EH: Place = Place::Iso(IsoCode::parse("EH").unwrap());
//! const MA: Place = Place::Iso(IsoCode::parse("MA").unwrap());
//! const SAHRAWI_REPUBLIC: Place = Place::Wikidata(40362);
//!
//! assert_eq!(official_languages(&[LAAYOUNE, EH, MA]), ["ar-MA", "zgh-MA"]);
//! assert_eq!(official_languages(&[LAAYOUNE, EH, SAHRAWI_REPUBLIC]), ["ar-EH"]);
//! assert_eq!(official_languages(&[LAAYOUNE, EH]), ["ar-EH"]);
//! ```

#![no_std]
#![forbid(unsafe_code)]

use core::fmt;

mod data;

/// The version of the dataset compiled into this crate, such as "0.1.1".
pub const DATASET_VERSION: &str = data::DATASET_VERSION;

/// A place in a containment chain.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum Place {
    /// A Wikidata item, such as 1034 for Q1034.
    Wikidata(u64),

    /// An ISO 3166-1 country code or ISO 3166-2 subdivision code.
    Iso(IsoCode),
}

/// An ISO 3166-1 country code, such as "CH", or an ISO 3166-2 subdivision
/// code, such as "CH-BE", packed into eight bytes.
#[derive(Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord)]
pub struct IsoCode([u8; 8]);

impl IsoCode {
    /// Parses a code of one to eight ASCII letters, digits and hyphens,
    /// converting lowercase letters to uppercase. Returns `None` for anything
    /// else. Codes that ISO doesn't assign, or that the dataset doesn't know,
    /// parse fine; the lookup skips them.
    pub const fn parse(code: &str) -> Option<IsoCode> {
        let bytes = code.as_bytes();
        if bytes.is_empty() || bytes.len() > 8 {
            return None;
        }
        let mut packed = [0u8; 8];
        let mut i = 0;
        while i < bytes.len() {
            let c = bytes[i].to_ascii_uppercase();
            if !(c.is_ascii_uppercase() || c.is_ascii_digit() || c == b'-') {
                return None;
            }
            packed[i] = c;
            i += 1;
        }
        Some(IsoCode(packed))
    }

    /// The code as a string, such as "CH-BE".
    pub fn as_str(&self) -> &str {
        let len = self.0.iter().position(|&c| c == 0).unwrap_or(8);
        // Only ASCII bytes get past `parse`.
        core::str::from_utf8(&self.0[..len]).unwrap_or_default()
    }
}

impl fmt::Debug for IsoCode {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_tuple("IsoCode").field(&self.as_str()).finish()
    }
}

impl fmt::Display for IsoCode {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// A place in the generated tables: indexes into `data::LANGUAGES` for its own
/// languages and for the default of the places within it, and an index into
/// `data::LAWS`, where 0 means none.
#[derive(Clone, Copy)]
pub(crate) struct Entry {
    pub(crate) own: u16,
    pub(crate) default: u16,
    pub(crate) laws: u16,
}

impl Entry {
    /// Short enough for rustfmt to keep each table row on one line.
    pub(crate) const fn new(own: u16, default: u16, laws: u16) -> Entry {
        Entry { own, default, laws }
    }
}

/// Returns the official languages of a place, most widely used first.
///
/// `chain` lists the place and the areas that contain it, from the innermost
/// outwards. If the dataset knows the place itself, the answer is its own
/// languages. Otherwise it is the default of the innermost area around it that
/// the dataset knows. If no place in the chain is known, the result is empty.
///
/// For a disputed place under the laws of several countries, such as Western
/// Sahara, the country codes that come later in the chain decide whose law
/// applies; see
/// the [crate documentation](crate#disputed-areas).
pub fn official_languages(chain: &[Place]) -> &'static [&'static str] {
    for (i, place) in chain.iter().enumerate() {
        let Some(entry) = find(place) else {
            continue; // Unknown here, try the next area outwards.
        };
        let Some((own, default)) = resolve(entry, &chain[i + 1..]) else {
            continue; // No side chosen, and no languages common to all.
        };
        return data::LANGUAGES[usize::from(if i == 0 { own } else { default })];
    }
    &[]
}

fn find(place: &Place) -> Option<&'static Entry> {
    match place {
        Place::Wikidata(id) => data::WIKIDATA
            .binary_search_by_key(id, |(key, _)| *key)
            .ok()
            .map(|i| &data::WIKIDATA[i].1),
        Place::Iso(code) => data::ISO
            .binary_search_by(|(key, _)| key.cmp(&code.0))
            .ok()
            .map(|i| &data::ISO[i].1),
    }
}

/// The key of a law in `data::LAWS`, the same as `_law_key` in rustgen.py: a
/// Wikidata ID is its number, and an ISO code its eight padded bytes, read as
/// a big-endian number. An ISO code starts with a letter, so its key is at
/// least 2^56, and no Wikidata ID gets that large.
fn law_key(place: &Place) -> u64 {
    match place {
        Place::Wikidata(id) => *id,
        Place::Iso(code) => u64::from_be_bytes(code.0),
    }
}

/// The language index of an entry without languages of its own: a disputed
/// place whose laws share none. `NONE` in rustgen.py.
const NONE: u16 = u16::MAX;

/// Returns (own languages, default) for an entry, taking the law of a country
/// that appears in the rest of the chain. Returns `None` for a disputed place
/// whose laws share no languages, if the chain names none of the countries.
fn resolve(entry: &Entry, outer: &[Place]) -> Option<(u16, u16)> {
    let laws = data::LAWS[usize::from(entry.laws)];
    for place in outer {
        let key = law_key(place);
        if let Some((_, own, default)) = laws.iter().find(|law| law.0 == key) {
            return Some((*own, *default));
        }
    }
    (entry.own != NONE).then_some((entry.own, entry.default))
}
