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

from local_official_languages_tools.dataset import DATA_DIR, load_dataset, locate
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


def _validate_administered_by(
    entry: dict[str, Any],
    disputed: bool,
    path: str,
    cldr_subdivisions: dict[str, list[str]],
    errors: list[str],
) -> str | None:
    """Return the country that administers a disputed area, if any."""
    if "administered_by" not in entry:
        return None
    value = entry["administered_by"]
    if not disputed:
        errors.append(f"{path}.administered_by: only for entries marked disputed")
    if not isinstance(value, str) or value not in cldr_subdivisions:
        errors.append(f"{path}.administered_by: {value!r} must be a country code")
        return None
    return value


def _validate_alternatives(
    entry: dict[str, Any],
    disputed: bool,
    path: str,
    cldr_subdivisions: dict[str, list[str]],
    known_locales: set[str],
    scripts: frozenset[str],
    errors: list[str],
) -> None:
    """Check the languages that apply where another country administers a place.

    Some disputed places have a single Wikidata item, such as Sevastopol. The
    entry gives the languages under the country that ISO assigns it to, and
    each alternative those under a country that administers it in fact.
    """
    if "alternatives" not in entry:
        return
    path = f"{path}.alternatives"
    alternatives = entry["alternatives"]
    if not disputed:
        errors.append(f"{path}: only for entries marked disputed")
    if not isinstance(alternatives, list) or not alternatives:
        errors.append(f"{path}: must be a non-empty list")
        return
    seen: set[str] = set()
    for idx, alt in enumerate(alternatives):
        alt_path = f"{path}[{idx}]"
        if not isinstance(alt, dict):
            errors.append(f"{alt_path}: must be a mapping")
            continue
        _check_extra_keys(
            alt,
            {
                "administered_by",
                "languages",
                "child_default",
                "cldr_disagreements",
                "note",
            },
            alt_path,
            errors,
        )
        admin = alt.get("administered_by")
        if not isinstance(admin, str) or admin not in cldr_subdivisions:
            errors.append(
                f"{alt_path}.administered_by: {admin!r} must be a country code"
            )
            admin = None
        elif admin in seen:
            errors.append(f"{alt_path}.administered_by: duplicate {admin!r}")
        elif admin in (entry.get("country"), entry.get("code")):
            errors.append(
                f"{alt_path}.administered_by: {admin!r} is already the entry's country"
            )
        if admin:
            seen.add(admin)
        _validate_lang_list(
            alt.get("languages"), f"{alt_path}.languages", errors, scripts=scripts
        )
        if "child_default" in alt:
            _validate_lang_list(
                alt["child_default"],
                f"{alt_path}.child_default",
                errors,
                allow_empty=True,
                scripts=scripts,
            )
        _validate_locales(alt, admin, alt_path, known_locales, errors)
        _validate_note(alt, alt_path, errors)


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

    allowed_top = {"countries", "subdivisions", "municipalities"}
    _check_extra_keys(data, allowed_top, "root", errors)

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
                "administered_by",
                "alternatives",
                "disputed",
                "note",
            },
            path,
            errors,
        )
        disputed = _validate_disputed(entry, path, errors)
        _validate_alternatives(
            entry, disputed, path, cldr_subdivisions, known_locales, scripts, errors
        )
        _validate_qid(
            entry.get("wikidata_id"), f"{path}.wikidata_id", seen_qids, errors
        )
        _validate_non_empty_str(entry.get("name"), f"{path}.name", errors)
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
        admin = _validate_administered_by(
            entry, disputed, path, cldr_subdivisions, errors
        )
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
                "administered_by",
                "alternatives",
                "disputed",
                "note",
            },
            path,
            errors,
        )
        disputed = _validate_disputed(entry, path, errors)
        _validate_alternatives(
            entry, disputed, path, cldr_subdivisions, known_locales, scripts, errors
        )
        _validate_qid(
            entry.get("wikidata_id"), f"{path}.wikidata_id", seen_qids, errors
        )
        _validate_non_empty_str(entry.get("name"), f"{path}.name", errors)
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
        admin = _validate_administered_by(
            entry, disputed, path, cldr_subdivisions, errors
        )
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

    # 3. Municipalities
    municipalities = data.get("municipalities", [])
    if not isinstance(municipalities, list):
        errors.append("municipalities: must be a list")
        municipalities = []

    for idx, entry in enumerate(municipalities):
        path = f"municipalities[{idx}]"
        if not isinstance(entry, dict):
            errors.append(f"{path}: must be a mapping")
            continue

        _check_extra_keys(
            entry,
            {
                "wikidata_id",
                "name",
                "country",
                "subdivision",
                "languages",
                "cldr_disagreements",
                "alternatives",
                "disputed",
                "note",
            },
            path,
            errors,
        )
        disputed = _validate_disputed(entry, path, errors)
        _validate_alternatives(
            entry, disputed, path, cldr_subdivisions, known_locales, scripts, errors
        )
        _validate_qid(
            entry.get("wikidata_id"), f"{path}.wikidata_id", seen_qids, errors
        )
        _validate_non_empty_str(entry.get("name"), f"{path}.name", errors)
        _validate_lang_list(
            entry.get("languages"), f"{path}.languages", errors, scripts=scripts
        )

        country = entry.get("country")
        subdivision = entry.get("subdivision")
        _validate_locales(entry, country, path, known_locales, errors)

        if country is None:
            if not disputed:
                errors.append(f"{path}.country: required unless disputed: true is set")
        elif not isinstance(country, str) or country not in defined_countries:
            errors.append(
                f"{path}.country: {country!r} must reference a defined country"
            )

        if subdivision is not None:
            if (
                not isinstance(subdivision, str)
                or subdivision not in defined_subdivisions
            ):
                errors.append(
                    f"{path}.subdivision: {subdivision!r} must reference a "
                    "defined subdivision"
                )
            elif (
                isinstance(country, str)
                and defined_subdivisions[subdivision] != country
            ):
                errors.append(
                    f"{path}.subdivision: {subdivision!r} belongs to "
                    f"{defined_subdivisions[subdivision]!r}, not {country!r}"
                )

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
        f"{len(data.get('municipalities', []))} municipalities."
    )


if __name__ == "__main__":
    main()
