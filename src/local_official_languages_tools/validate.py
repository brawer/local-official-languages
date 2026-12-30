#!/usr/bin/env python3

# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Validate the source dataset in data/ against schema and CLDR rules."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import langcodes

from local_official_languages_tools.dataset import (
    DATA_DIR,
    load_dataset,
    locate,
    place_country,
)
from local_official_languages_tools.yamlformat import unformatted

QID_RE = re.compile(r"^Q[1-9][0-9]*$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
SUBDIVISION_RE = re.compile(r"^[A-Z]{2}-[A-Z0-9]+$")


class ValidationError(Exception):
    """Raised when one or more dataset validation rules fail."""


def _minimize_tag(raw_tag: str) -> str:
    tag = langcodes.standardize_tag(raw_tag, macro=True)
    lang = langcodes.get(tag)
    maximized = lang.maximize()

    # Drop region if it matches the default maximized region for this tag.
    if lang.territory and maximized.territory == lang.territory:
        without_region = langcodes.Language.make(
            language=lang.language,
            script=lang.script,
            variants=lang.variants,
        )
        if without_region.maximize() == maximized:
            lang = without_region

    # Drop script if it matches the default maximized script for this tag.
    if lang.script and maximized.script == lang.script:
        without_script = langcodes.Language.make(
            language=lang.language,
            territory=lang.territory,
            variants=lang.variants,
        )
        if without_script.maximize() == maximized:
            lang = without_script

    return lang.to_tag()


def localize_tag(tag: str, country: str) -> str:
    """Add the region of a place to a language tag, unless it already has one.

    For example, "de" in Switzerland becomes "de-CH", and "rm-sursilv"
    becomes "rm-CH-sursilv".
    """
    lang = langcodes.get(tag)
    if lang.territory:
        return tag
    return langcodes.Language.make(
        language=lang.language,
        script=lang.script,
        territory=country,
        variants=lang.variants,
    ).to_tag()


def _locale_key(tag: str) -> str:
    """Return language, script and region of a tag, filling in likely subtags."""
    lang = langcodes.get(tag).maximize()
    return langcodes.Language.make(
        language=lang.language, script=lang.script, territory=lang.territory
    ).to_tag()


def _validate_locales(
    entry: dict[str, Any],
    country: Any,
    path: str,
    known_locales: set[str],
    errors: list[str],
) -> None:
    """Check that CLDR knows each language in the country of the entry.

    Languages in cldr_disagreements are skipped: there, we know better than
    CLDR. Such a disagreement must be about a language of the entry, and CLDR
    must still disagree; otherwise it is no longer needed.
    """
    disagreements = entry.get("cldr_disagreements", [])
    if not isinstance(disagreements, list) or not all(
        isinstance(tag, str) for tag in disagreements
    ):
        errors.append(f"{path}.cldr_disagreements: must be a list of language tags")
        disagreements = []
    if len(set(disagreements)) != len(disagreements):
        errors.append(f"{path}.cldr_disagreements: has duplicates")
    used: set[str] = set()
    for key in ("languages", "child_default"):
        if isinstance(entry.get(key), list):
            used.update(t for t in entry[key] if isinstance(t, str))
    for idx, tag in enumerate(disagreements):
        if tag not in used:
            errors.append(
                f"{path}.cldr_disagreements[{idx}]: {tag!r} is not in languages"
            )
    if not isinstance(country, str) or not COUNTRY_RE.match(country):
        return
    for idx, tag in enumerate(disagreements):
        if tag in used and langcodes.tag_is_valid(tag):
            if _locale_key(localize_tag(tag, country)) in known_locales:
                errors.append(
                    f"{path}.cldr_disagreements[{idx}]: CLDR now knows {tag!r} "
                    f"in {country}, so this is no longer needed"
                )
    for key in ("languages", "child_default"):
        tags = entry.get(key)
        if not isinstance(tags, list):
            continue
        for idx, tag in enumerate(tags):
            if not isinstance(tag, str) or not langcodes.tag_is_valid(tag):
                continue
            if tag in disagreements:
                continue
            localized = localize_tag(tag, country)
            if _locale_key(localized) not in known_locales:
                errors.append(
                    f"{path}.{key}[{idx}]: {localized!r} is not a locale known to "
                    "CLDR; if CLDR is wrong, add it to cldr_disagreements"
                )


def _validate_qid(
    value: Any, path: str, seen_qids: dict[str, str], errors: list[str]
) -> None:
    if not isinstance(value, str) or not QID_RE.match(value):
        errors.append(f"{path}: invalid wikidata_id {value!r} (expected Q[1-9][0-9]*)")
        return
    if value in seen_qids:
        errors.append(
            f"{path}: duplicate wikidata_id {value} "
            f"(already used at {seen_qids[value]})"
        )
    else:
        seen_qids[value] = path


def _validate_lang_list(
    value: Any,
    path: str,
    errors: list[str],
    *,
    allow_empty: bool = False,
    scripts: frozenset[str] = frozenset(),
) -> None:
    if not isinstance(value, list):
        errors.append(f"{path}: expected list of BCP 47 language tags")
        return
    if not allow_empty and not value:
        errors.append(f"{path}: language list must not be empty")
        return

    seen: set[str] = set()
    for idx, raw_tag in enumerate(value):
        item_path = f"{path}[{idx}]"
        if not isinstance(raw_tag, str) or not raw_tag:
            errors.append(f"{item_path}: language tag must be a non-empty string")
            continue
        if not langcodes.tag_is_valid(raw_tag):
            errors.append(f"{item_path}: invalid BCP 47 tag {raw_tag!r}")
            continue
        minimized = _minimize_tag(raw_tag)
        # Keep a script that CLDR distinguishes, such as zh-Hans or sr-Latn.
        script = langcodes.get(raw_tag).script
        if script and f"{langcodes.get(raw_tag).language}-{script}" in scripts:
            m = langcodes.get(minimized)
            minimized = langcodes.Language.make(
                language=m.language,
                script=script,
                territory=m.territory,
                variants=m.variants,
            ).to_tag()
        if raw_tag != minimized:
            errors.append(
                f"{item_path}: non-minimal BCP 47 tag {raw_tag!r} "
                f"(expected {minimized!r})"
            )
        if raw_tag in seen:
            errors.append(f"{item_path}: duplicate language tag {raw_tag!r}")
        seen.add(raw_tag)


def _validate_non_empty_str(value: Any, path: str, errors: list[str]) -> None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{path}: must be a non-empty string")


def _validate_note(entry: dict[str, Any], path: str, errors: list[str]) -> None:
    note = entry.get("note")
    if note is not None and (not isinstance(note, str) or not note.strip()):
        errors.append(f"{path}.note: must be a non-empty text")


def _validate_disputed(entry: dict[str, Any], path: str, errors: list[str]) -> bool:
    _validate_note(entry, path, errors)
    if "disputed" not in entry:
        return False
    disputed = entry["disputed"]
    if not isinstance(disputed, bool):
        errors.append(f"{path}.disputed: must be a boolean")
        return False
    return disputed


def _validate_under_law_of(
    entry: dict[str, Any],
    disputed: bool,
    path: str,
    cldr_subdivisions: dict[str, list[str]],
    errors: list[str],
) -> str | None:
    """Return the country that administers a disputed area, if any."""
    if "under_law_of" not in entry:
        return None
    value = entry["under_law_of"]
    if not disputed:
        errors.append(f"{path}.under_law_of: only for entries marked disputed")
    if not isinstance(value, str) or value not in cldr_subdivisions:
        errors.append(f"{path}.under_law_of: {value!r} must be a country code")
        return None
    return value


def _without_region(tag: Any) -> Any:
    """A tag without its region, such as "ar" for "ar-EH"; others unchanged."""
    if not isinstance(tag, str) or not langcodes.tag_is_valid(tag):
        return tag
    lang = langcodes.get(tag)
    return langcodes.Language.make(
        language=lang.language, script=lang.script, variants=lang.variants
    ).to_tag()


def _law_order(country: str) -> tuple[int, int, str]:
    """Sort key of a law: country codes first, then Wikidata IDs by number."""
    if QID_RE.match(country):
        return (1, int(country[1:]), country)
    return (0, 0, country)


def _validate_laws(
    entry: dict[str, Any],
    disputed: bool,
    path: str,
    cldr_subdivisions: dict[str, list[str]],
    known_locales: set[str],
    scripts: frozenset[str],
    errors: list[str],
    *,
    place: bool,
    states: frozenset[str],
) -> list[dict[str, Any]]:
    """Check the languages of a place under the law of each side of a dispute.

    No side is the main one: each law has the same fields, and the laws are
    sorted: by country code, then states without one, such as the Sahrawi
    Republic, by Wikidata ID. The entry may also list, in `languages`, those
    languages that every law makes official, for clients that pick no side.
    Returns the laws whose country code is valid.
    """
    if "laws" not in entry:
        return []
    laws = entry["laws"]
    path = f"{path}.laws"
    if not disputed:
        errors.append(f"{path}: only for entries marked disputed")
    if not isinstance(laws, list) or not laws:
        errors.append(f"{path}: must be a non-empty list")
        return []
    if len(laws) == 1 and "languages" not in entry:
        errors.append(
            f"{path}: a single law needs languages beside it; "
            "otherwise give languages directly"
        )
    allowed = {"under_law_of", "languages", "cldr_disagreements", "note"}
    allowed.add("part_of" if place else "child_default")
    valid: list[dict[str, Any]] = []
    previous: tuple[int, int, str] | None = None
    for idx, law in enumerate(laws):
        law_path = f"{path}[{idx}]"
        if not isinstance(law, dict):
            errors.append(f"{law_path}: must be a mapping")
            continue
        _check_extra_keys(law, allowed, law_path, errors)
        country = law.get("under_law_of")
        if not isinstance(country, str) or not (
            country in cldr_subdivisions or country in states
        ):
            errors.append(
                f"{law_path}.under_law_of: {country!r} must be a country code, "
                "or the Wikidata ID of a disputed state without one"
            )
            country = None
        elif previous is not None and _law_order(country) <= previous:
            errors.append(
                f"{law_path}.under_law_of: {country!r} must come after "
                f"{previous[2]!r}; laws are sorted by country code, then by "
                "Wikidata ID"
            )
        if place and "part_of" not in law:
            errors.append(f"{law_path}.part_of: required")
        _validate_lang_list(
            law.get("languages"), f"{law_path}.languages", errors, scripts=scripts
        )
        if "child_default" in law:
            _validate_lang_list(
                law["child_default"],
                f"{law_path}.child_default",
                errors,
                allow_empty=True,
                scripts=scripts,
            )
        _validate_locales(law, country, law_path, known_locales, errors)
        _validate_note(law, law_path, errors)
        if country:
            previous = _law_order(country)
            valid.append(law)
    common = entry.get("languages")
    if isinstance(common, list):
        entry_path = path.removesuffix(".laws")
        for idx, tag in enumerate(common):
            for law in valid:
                # Compare without region: Arabic is official under the law of
                # Morocco and of the Sahrawi Republic, as ar-MA and ar-EH.
                law_langs = {_without_region(t) for t in law.get("languages") or []}
                if _without_region(tag) not in law_langs:
                    errors.append(
                        f"{entry_path}.languages[{idx}]: {tag!r} is not official "
                        f"under the law of {law['under_law_of']}; beside laws, "
                        "languages lists only what every law makes official"
                    )
    return valid


def _check_extra_keys(
    entry: dict[str, Any], allowed: set[str], path: str, errors: list[str]
) -> None:
    extra = sorted(set(entry.keys()) - allowed)
    if extra:
        errors.append(f"{path}: unexpected keys {extra}")


def validate_dataset(data: Any, cldr_ref: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["root: YAML document must be a mapping"]

    cldr_subdivisions: dict[str, list[str]] = cldr_ref.get("subdivisions", {})
    if not isinstance(cldr_subdivisions, dict):
        return ["cldr-reference: missing 'subdivisions' mapping"]

    cldr_locales = cldr_ref.get("locales")
    if not isinstance(cldr_locales, list):
        return ["cldr-reference: missing 'locales' list"]
    # A language is fine in a country if CLDR has a locale for it, or if CLDR
    # lists the language as spoken there; CLDR has no locale for, say, Samoan.
    known_locales = {_locale_key(tag) for tag in cldr_locales}
    scripts = frozenset(
        tag
        for tag in cldr_locales
        if tag.count("-") == 1 and len(tag.split("-")[1]) == 4
    )
    for country, languages in cldr_ref.get("territory_languages", {}).items():
        known_locales.update(
            _locale_key(localize_tag(tag, country)) for tag in languages
        )

    allowed_top = {"countries", "subdivisions", "places"}
    _check_extra_keys(data, allowed_top, "root", errors)

    # States without an ISO code, such as the Sahrawi Republic: a law may
    # name one by its Wikidata ID.
    states = frozenset(
        e["wikidata_id"]
        for e in data.get("countries") or []
        if isinstance(e, dict)
        and e.get("disputed") is True
        and "code" not in e
        and isinstance(e.get("wikidata_id"), str)
    )

    def _validate_area_laws(entry: dict[str, Any], disputed: bool, path: str) -> None:
        _validate_laws(
            entry,
            disputed,
            path,
            cldr_subdivisions,
            known_locales,
            scripts,
            errors,
            place=False,
            states=states,
        )
        if "laws" in entry and "under_law_of" in entry:
            errors.append(f"{path}.under_law_of: not together with laws")
        if "laws" in entry and "child_default" in entry and "languages" not in entry:
            errors.append(f"{path}.child_default: only together with languages")

    seen_qids: dict[str, str] = {}
    defined_countries: set[str] = set()
    defined_subdivisions: dict[str, str] = {}

    # 1. Countries
    countries = data.get("countries", [])
    if not isinstance(countries, list):
        errors.append("countries: must be a list")
        countries = []

    for idx, entry in enumerate(countries):
        path = f"countries[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{path}: must be a mapping")
            continue

        _check_extra_keys(
            entry,
            {
                "code",
                "wikidata_id",
                "name",
                "languages",
                "child_default",
                "cldr_disagreements",
                "aliases",
                "under_law_of",
                "laws",
                "disputed",
                "note",
            },
            path,
            errors,
        )
        disputed = _validate_disputed(entry, path, errors)
        _validate_area_laws(entry, disputed, path)
        _validate_qid(
            entry.get("wikidata_id"), f"{path}.wikidata_id", seen_qids, errors
        )
        _validate_non_empty_str(entry.get("name"), f"{path}.name", errors)
        if "laws" not in entry or "languages" in entry:
            _validate_lang_list(
                entry.get("languages"), f"{path}.languages", errors, scripts=scripts
            )
        if "child_default" in entry:
            _validate_lang_list(
                entry["child_default"],
                f"{path}.child_default",
                errors,
                allow_empty=True,
                scripts=scripts,
            )

        code = entry.get("code")
        admin = _validate_under_law_of(entry, disputed, path, cldr_subdivisions, errors)
        _validate_locales(entry, code or admin, path, known_locales, errors)
        if code is None and disputed:
            continue
        if not isinstance(code, str) or not COUNTRY_RE.match(code):
            errors.append(f"{path}.code: invalid country code {code!r}")
            continue
        if code in defined_countries:
            errors.append(f"{path}.code: duplicate country code {code!r}")
        defined_countries.add(code)
        if not disputed and code not in cldr_subdivisions:
            errors.append(f"{path}.code: {code!r} not in CLDR reference allow-list")

    # 2. Subdivisions
    subdivisions = data.get("subdivisions", [])
    if not isinstance(subdivisions, list):
        errors.append("subdivisions: must be a list")
        subdivisions = []

    for idx, entry in enumerate(subdivisions):
        path = f"subdivisions[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{path}: must be a mapping")
            continue

        _check_extra_keys(
            entry,
            {
                "code",
                "country",
                "wikidata_id",
                "name",
                "languages",
                "child_default",
                "cldr_disagreements",
                "parent",
                "aliases",
                "under_law_of",
                "laws",
                "disputed",
                "note",
            },
            path,
            errors,
        )
        disputed = _validate_disputed(entry, path, errors)
        _validate_area_laws(entry, disputed, path)
        _validate_qid(
            entry.get("wikidata_id"), f"{path}.wikidata_id", seen_qids, errors
        )
        _validate_non_empty_str(entry.get("name"), f"{path}.name", errors)
        if "laws" not in entry or "languages" in entry:
            _validate_lang_list(
                entry.get("languages"), f"{path}.languages", errors, scripts=scripts
            )
        if "child_default" in entry:
            _validate_lang_list(
                entry["child_default"],
                f"{path}.child_default",
                errors,
                allow_empty=True,
                scripts=scripts,
            )

        country = entry.get("country")
        code = entry.get("code")
        admin = _validate_under_law_of(entry, disputed, path, cldr_subdivisions, errors)
        _validate_locales(entry, country or admin, path, known_locales, errors)
        if country is None and code is None and disputed:
            continue

        if not isinstance(country, str) or country not in defined_countries:
            errors.append(
                f"{path}.country: {country!r} must reference a defined country"
            )
        if not isinstance(code, str) or not SUBDIVISION_RE.match(code):
            errors.append(f"{path}.code: invalid subdivision code {code!r}")
            continue
        if isinstance(country, str) and not code.startswith(f"{country}-"):
            errors.append(
                f"{path}.code: {code!r} does not match country prefix {country!r}"
            )
        if code in defined_subdivisions:
            errors.append(f"{path}.code: duplicate subdivision code {code!r}")
        if isinstance(country, str):
            defined_subdivisions[code] = country
            if not disputed:
                allowed_subs = cldr_subdivisions.get(country, [])
                if code not in allowed_subs:
                    errors.append(
                        f"{path}.code: {code!r} not in CLDR reference for {country}"
                    )

    # A province repeats the languages of its region, so that clients can look
    # up either code; the two must stay the same.
    by_code = {
        e["code"]: e for e in subdivisions if isinstance(e, dict) and "code" in e
    }
    for idx, entry in enumerate(subdivisions):
        if not isinstance(entry, dict) or "parent" not in entry:
            continue
        path = f"subdivisions[{idx}].parent"
        parent = by_code.get(entry["parent"])
        if parent is None or parent.get("country") != entry.get("country"):
            errors.append(
                f"{path}: {entry['parent']!r} must be a subdivision of the same country"
            )
            continue
        if "parent" in parent:
            errors.append(f"{path}: {entry['parent']!r} must not have a parent itself")
        for key in ("languages", "child_default"):
            if entry.get(key) != parent.get(key):
                errors.append(f"{path}: {key} must be the same as in {entry['parent']}")

    # An alias is another ISO code for the same area, or for a part of it
    # where the same languages apply, such as FI-01 for Åland (AX).
    alias_owner: dict[str, str] = {}
    for kind, entries in (("countries", countries), ("subdivisions", subdivisions)):
        for idx, entry in enumerate(entries):
            if not isinstance(entry, dict) or "aliases" not in entry:
                continue
            path = f"{kind}[{idx}].aliases"
            aliases = entry["aliases"]
            if not isinstance(aliases, list) or not aliases:
                errors.append(f"{path}: must be a non-empty list")
                continue
            for alias in aliases:
                if not isinstance(alias, str) or not (
                    COUNTRY_RE.match(alias) or SUBDIVISION_RE.match(alias)
                ):
                    errors.append(f"{path}: invalid code {alias!r}")
                    continue
                prefix = alias.split("-")[0]
                known = (
                    alias in cldr_subdivisions
                    if "-" not in alias
                    else alias in cldr_subdivisions.get(prefix, [])
                )
                if not known:
                    errors.append(f"{path}: {alias!r} not in CLDR reference")
                if alias in defined_countries or alias in defined_subdivisions:
                    errors.append(f"{path}: {alias!r} has an entry of its own")
                if alias in alias_owner:
                    errors.append(
                        f"{path}: {alias!r} is already an alias of {alias_owner[alias]}"
                    )
                alias_owner[alias] = str(entry.get("code"))

    # 3. Places, such as municipalities and villages, keyed by Wikidata ID
    places = data.get("places", [])
    if not isinstance(places, list):
        errors.append("places: must be a list")
        places = []
    places_by_qid = {
        e["wikidata_id"]: e
        for e in places
        if isinstance(e, dict) and isinstance(e.get("wikidata_id"), str)
    }

    def check_part_of(part_of: Any, path: str) -> str | None:
        """Return the country that part_of leads to, or report an error."""
        if not isinstance(part_of, str) or not (
            part_of in defined_countries
            or part_of in defined_subdivisions
            or part_of in states
            or part_of in places_by_qid
        ):
            errors.append(
                f"{path}: {part_of!r} must be a defined country, subdivision or place"
            )
            return None
        country = place_country(part_of, defined_subdivisions, places_by_qid, states)
        if country is None:
            errors.append(
                f"{path}: {part_of!r} leads to no country: there is a loop, or "
                "a place under several laws, which needs laws here too"
            )
        return country

    for idx, entry in enumerate(places):
        path = f"places[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{path}: must be a mapping")
            continue

        _check_extra_keys(
            entry,
            {
                "wikidata_id",
                "name",
                "part_of",
                "languages",
                "cldr_disagreements",
                "laws",
                "disputed",
                "note",
            },
            path,
            errors,
        )
        disputed = _validate_disputed(entry, path, errors)
        _validate_qid(
            entry.get("wikidata_id"), f"{path}.wikidata_id", seen_qids, errors
        )
        _validate_non_empty_str(entry.get("name"), f"{path}.name", errors)
        laws = _validate_laws(
            entry,
            disputed,
            path,
            cldr_subdivisions,
            known_locales,
            scripts,
            errors,
            place=True,
            states=states,
        )
        if "laws" in entry:
            if "part_of" in entry:
                errors.append(
                    f"{path}.part_of: not together with laws; each law has its own"
                )
            for law_idx, law in enumerate(laws):
                if "part_of" not in law:
                    continue
                law_path = f"{path}.laws[{law_idx}].part_of"
                country = check_part_of(law["part_of"], law_path)
                if country and country != law["under_law_of"]:
                    errors.append(
                        f"{law_path}: {law['part_of']!r} leads to {country}, "
                        f"not to {law['under_law_of']}"
                    )
            if "languages" in entry:
                _validate_lang_list(
                    entry["languages"], f"{path}.languages", errors, scripts=scripts
                )
                _validate_locales(entry, None, path, known_locales, errors)
            continue

        _validate_lang_list(
            entry.get("languages"), f"{path}.languages", errors, scripts=scripts
        )
        if "part_of" not in entry:
            errors.append(f"{path}.part_of: required")
            continue
        country = check_part_of(entry["part_of"], f"{path}.part_of")
        _validate_locales(entry, country, path, known_locales, errors)

    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data",
        type=Path,
        default=DATA_DIR,
        help="Directory with the YAML source files.",
    )
    parser.add_argument(
        "--cldr-ref",
        type=Path,
        default=Path("vendor/cldr-reference.json"),
        help="Path to vendored CLDR reference JSON.",
    )
    args = parser.parse_args()

    data, errors, origins = load_dataset(args.data)
    cldr_ref = json.loads(args.cldr_ref.read_text(encoding="utf-8"))

    errors += [locate(err, origins) for err in validate_dataset(data, cldr_ref)]
    errors += [
        f"{name}: not in canonical format; run lol-format"
        for name in unformatted(args.data)
    ]
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(1)

    print(
        f"OK: validated {len(data.get('countries', []))} countries, "
        f"{len(data.get('subdivisions', []))} subdivisions, "
        f"{len(data.get('places', []))} places."
    )


if __name__ == "__main__":
    main()
