#!/usr/bin/env python3

# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Build vendor/cldr-reference.json from an official cldr-json release zip."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import urllib.request
import zipfile
from pathlib import Path

REPO_SLUG = "unicode-org/cldr-json"
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
ASSET_URL_TEMPLATE = (
    "https://github.com/{repo}/releases/download/{version}/cldr-{version}-json-full.zip"
)


def _load_archive_bytes(version: str, zip_path: Path | None) -> tuple[str, bytes]:
    if zip_path is not None:
        return zip_path.name, zip_path.read_bytes()

    asset_name = f"cldr-{version}-json-full.zip"
    url = ASSET_URL_TEMPLATE.format(repo=REPO_SLUG, version=version)
    with urllib.request.urlopen(url, timeout=120) as resp:  # noqa: S310
        return asset_name, resp.read()


def _find_member(names: list[str], suffix: str) -> str:
    for name in names:
        if name.endswith(suffix):
            return name
    basename = suffix.rsplit("/", 1)[-1]
    candidates = [n for n in names if n.endswith(basename)]
    raise KeyError(
        f"Missing archive member ending with {suffix}; "
        f"candidates for {basename}: {candidates[:15]}"
    )


def _find_subdivisions_member(names: list[str]) -> str:
    preferred_suffixes = (
        "cldr-subdivisions-full/subdivisions/en/en.json",
        "cldr-subdivisions-full/subdivisions/en-US/en_US.json",
        "cldr-subdivisions-full/subdivisions/en-001/en_001.json",
    )
    for suffix in preferred_suffixes:
        for name in names:
            if name.endswith(suffix):
                return name

    candidates = sorted(
        n
        for n in names
        if n.startswith("cldr-subdivisions-full/subdivisions/") and n.endswith(".json")
    )
    if candidates:
        return candidates[0]

    raise KeyError(
        "Missing subdivisions JSON in archive; sample members: "
        f"{[n for n in names if 'subdiv' in n.lower()][:15]}"
    )


def _is_code_name_map(node: object) -> bool:
    if not isinstance(node, dict) or not node:
        return False
    sample_values = list(node.values())[:10]
    return all(isinstance(v, str) for v in sample_values)


def _find_subdivision_names_dict(node: object) -> dict | None:
    if not isinstance(node, dict):
        return None
    names = node.get("subdivisionNames")
    if _is_code_name_map(names):
        return names
    for key in ("subdivisions", "en", "en-US", "en-001"):
        child = node.get(key)
        if _is_code_name_map(child):
            return child
        found = _find_subdivision_names_dict(child)
        if found is not None:
            return found
    for child in node.values():
        found = _find_subdivision_names_dict(child)
        if found is not None:
            return found
    return None


def _extract_subdivision_names(payload: dict) -> dict:
    main = payload.get("main")
    if isinstance(main, dict):
        for locale_key in ("en", "en-US", "en-001", *sorted(main.keys())):
            locale_data = main.get(locale_key)
            found = _find_subdivision_names_dict(locale_data)
            if found is not None:
                return found

    subdivisions = payload.get("subdivisions")
    if _is_code_name_map(subdivisions):
        return subdivisions

    found = _find_subdivision_names_dict(subdivisions)
    if found is not None:
        return found

    raise KeyError(
        "Could not locate subdivision names map in subdivisions JSON; "
        f"top-level keys={list(payload.keys())}"
    )


def _normalize_subdivision(
    raw_code: str, valid_countries: set[str]
) -> tuple[str, str] | None:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", raw_code).upper()
    if len(cleaned) < 3:
        return None
    country = cleaned[:2]
    if country not in valid_countries:
        return None
    return country, f"{country}-{cleaned[2:]}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--version", required=True, help="CLDR JSON release version (e.g. 49.0.0)."
    )
    parser.add_argument(
        "--zip-file", type=Path, default=None, help="Optional local release zip."
    )
    parser.add_argument("--out", type=Path, default=Path("vendor/cldr-reference.json"))
    args = parser.parse_args()

    asset_name, archive_bytes = _load_archive_bytes(args.version, args.zip_file)
    archive_sha256 = hashlib.sha256(archive_bytes).hexdigest()

    temp_zip = args.out.parent / f".{asset_name}.tmp"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    temp_zip.write_bytes(archive_bytes)

    try:
        with zipfile.ZipFile(temp_zip) as zf:
            names = zf.namelist()
            territory_member = _find_member(
                names, "cldr-core/supplemental/territoryInfo.json"
            )
            subdivisions_member = _find_subdivisions_member(names)
            locales_member = _find_member(names, "cldr-core/availableLocales.json")

            t_payload = json.loads(zf.read(territory_member).decode("utf-8"))
            s_payload = json.loads(zf.read(subdivisions_member).decode("utf-8"))
            l_payload = json.loads(zf.read(locales_member).decode("utf-8"))
    finally:
        temp_zip.unlink(missing_ok=True)

    t_info = t_payload["supplemental"]["territoryInfo"]
    countries = sorted(code for code in t_info if COUNTRY_RE.match(code))
    country_set = set(countries)

    sub_names = _extract_subdivision_names(s_payload)
    by_country: dict[str, set[str]] = {}
    for raw_code in sub_names:
        parsed = _normalize_subdivision(raw_code, country_set)
        if parsed is not None:
            country, code = parsed
            by_country.setdefault(country, set()).add(code)

    artifact = {
        "source": REPO_SLUG,
        "purl": f"pkg:github/{REPO_SLUG}@{args.version}",
        "version": args.version,
        "archive": asset_name,
        "archive_sha256": archive_sha256,
        "subdivisions": {code: sorted(by_country.get(code, ())) for code in countries},
        "territory_languages": {
            code: {
                lang.replace("_", "-"): info.get("_officialStatus", "")
                for lang, info in sorted(
                    t_info[code].get("languagePopulation", {}).items()
                )
            }
            for code in countries
        },
        "locales": sorted(l_payload["availableLocales"]["full"]),
    }

    args.out.write_text(json.dumps(artifact, indent=2) + "\n", encoding="utf-8")
    print(
        f"Wrote {args.out} from {asset_name} "
        f"(subdivisions={subdivisions_member}, sha256={archive_sha256[:12]}...)"
    )


if __name__ == "__main__":
    main()
