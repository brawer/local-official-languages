# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Compile the YAML sources in data/ into runtime JSON and a CycloneDX 1.7 BOM."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import os
import sys
import uuid
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from local_official_languages_tools.dataset import (
    DATA_DIR,
    merge_sources,
    place_country,
    read_sources,
)
from local_official_languages_tools.rustgen import rust_source
from local_official_languages_tools.validate import QID_RE, localize_tag

CYCLONEDX_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

# The license of our output data file.
DATASET_LICENSE = "CC0-1.0"

# The license of our input files, data/*.yaml.
SOURCE_LICENSE = "CC0-1.0"

# The license of the tool code of the local-official-languages ("lol") project,
# ie. the scripts in this repo here, which we use to build our output.
LOL_TOOLS_LICENSE = "MIT"

# We use Unicode CLDR only for validation. It does not get copied into
# our output data.
CLDR_LICENSE = "Unicode-3.0"


def _resolve_timestamp(source_date_epoch: int | None) -> str:
    if source_date_epoch is not None:
        dt = datetime.fromtimestamp(source_date_epoch, tz=UTC)
    else:
        env_epoch = os.environ.get("SOURCE_DATE_EPOCH")
        if env_epoch:
            dt = datetime.fromtimestamp(int(env_epoch), tz=UTC)
        else:
            dt = datetime.now(UTC)
    return dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _license_entry(spdx_id: str) -> list[dict[str, Any]]:
    return [{"license": {"id": spdx_id}}]


def _localize(tags: list[str], country: str | None) -> list[str]:
    """Add the region of the place to each tag, such as "de" to "de-CH".

    A state without an ISO code, such as the Sahrawi Republic (Q40362), has
    no region to add.
    """
    if not country or QID_RE.match(country):
        return list(tags)
    return [localize_tag(tag, country) for tag in tags]


def _key(entry: dict[str, Any]) -> str:
    """Key an area by its ISO code, or by its Wikidata ID if it has none."""
    return str(entry.get("code") or entry["wikidata_id"])


def _disputed(entry: dict[str, Any]) -> dict[str, Any]:
    if not entry.get("disputed"):
        return {}
    admin = entry.get("under_law_of")
    laws = [
        {
            "under_law_of": law["under_law_of"],
            **({"part_of": law["part_of"]} if "part_of" in law else {}),
            "languages": _localize(law["languages"], law["under_law_of"]),
            "child_default": _localize(
                law.get("child_default", []), law["under_law_of"]
            ),
        }
        for law in entry.get("laws", [])
    ]
    return {
        "disputed": True,
        **({"under_law_of": admin} if admin else {}),
        **({"laws": laws} if laws else {}),
    }


def _area(entry: dict[str, Any], region: str | None) -> dict[str, Any]:
    """The languages of a country or subdivision, and its laws if disputed."""
    if "languages" not in entry:
        return {"languages": None, "child_default": []}
    return {
        "languages": _localize(entry["languages"], region),
        "child_default": _localize(entry.get("child_default", []), region),
    }


def compile_runtime_dataset(
    data: dict[str, Any],
    cldr_ref: dict[str, Any],
    dataset_version: str,
) -> dict[str, Any]:
    countries_list = data.get("countries", [])
    subdivisions_list = data.get("subdivisions", [])
    places_list = data.get("places", [])

    countries_by_code: dict[str, dict[str, Any]] = {}
    for entry in sorted(countries_list, key=_key):
        region = entry.get("code") or entry.get("under_law_of")
        countries_by_code[_key(entry)] = {
            "wikidata_id": entry["wikidata_id"],
            "name": entry["name"],
            **_area(entry, region),
            **({"aliases": entry["aliases"]} if entry.get("aliases") else {}),
            **_disputed(entry),
        }

    subdivisions_by_code: dict[str, dict[str, Any]] = {}
    for entry in sorted(subdivisions_list, key=_key):
        region = entry.get("country") or entry.get("under_law_of")
        subdivisions_by_code[_key(entry)] = {
            "country": entry.get("country"),
            "wikidata_id": entry["wikidata_id"],
            "name": entry["name"],
            **_area(entry, region),
            **({"parent": entry["parent"]} if entry.get("parent") else {}),
            **({"aliases": entry["aliases"]} if entry.get("aliases") else {}),
            **_disputed(entry),
        }

    subdivision_countries = {
        code: area["country"] for code, area in subdivisions_by_code.items()
    }
    states = frozenset(
        e["wikidata_id"]
        for e in countries_list
        if e.get("disputed") and "code" not in e
    )
    places_source = {e["wikidata_id"]: e for e in places_list}
    places_by_qid: dict[str, dict[str, Any]] = {}
    for qid in sorted(places_source, key=lambda q: int(q[1:])):
        entry = places_source[qid]
        country = None
        if "part_of" in entry:
            country = place_country(
                entry["part_of"], subdivision_countries, places_source, states
            )
        languages = entry.get("languages")
        places_by_qid[qid] = {
            "name": entry["name"],
            **(
                {"part_of": entry["part_of"], "country": country}
                if "part_of" in entry
                else {}
            ),
            "languages": None if languages is None else _localize(languages, country),
            **_disputed(entry),
        }

    return {
        "meta": {
            "version": dataset_version,
        },
        "countries": countries_by_code,
        "subdivisions": subdivisions_by_code,
        "places": places_by_qid,
    }


def _default(area: dict[str, Any]) -> list[str]:
    return area["child_default"] or area["languages"]


def compile_lookup(runtime: dict[str, Any]) -> dict[str, Any]:
    """Return the compact file for looking up places, as examples/lookup.py does.

    Every place is a key, under its Wikidata ID and, for countries and
    subdivisions, also under its ISO code and any aliases. Its value indexes
    `languages`, a table of distinct language lists, most used first. An area
    whose default for the places within it differs from its own languages has a
    pair: [languages, default]. A place whose languages are the default of the
    area it is part of is left out, since the lookup finds that default anyway.

    A disputed place under the laws of several countries, such as a town in
    Western Sahara, has an object instead, with one key per country, such as
    "MA", or per state without an ISO code, such as "Q40362" for the Sahrawi
    Republic. The lookup uses that key if it appears later in the client's
    list of containing areas. The key "*", if present, gives the
    languages that every law makes official, for a list that names no side;
    without it, the lookup goes on to the next area outwards.
    """
    countries = runtime["countries"]
    subdivisions = runtime["subdivisions"]
    runtime_places = runtime["places"]
    Pair = tuple[list[str], list[str]]
    places: dict[str, tuple[Pair | None, dict[str, Pair]]] = {}

    def laws(place: dict[str, Any], own_is_default: bool) -> dict[str, Pair]:
        return {
            law["under_law_of"]: (
                law["languages"],
                law["languages"] if own_is_default else _default(law),
            )
            for law in place.get("laws", [])
        }

    for code, area in [*countries.items(), *subdivisions.items()]:
        base = (
            None if area["languages"] is None else (area["languages"], _default(area))
        )
        value = (base, laws(area, False))
        places[code] = places[area["wikidata_id"]] = value
        for alias in area.get("aliases", []):
            places[alias] = value

    def inherited(part_of: str | None) -> list[str] | None:
        """The languages a place gets from the area it is part of, if known."""
        if part_of in subdivisions:
            return _default(subdivisions[part_of])
        if part_of in countries:
            return _default(countries[part_of])
        parent = runtime_places.get(part_of or "")
        if parent is None or "laws" in parent:
            return None
        return parent["languages"]

    for qid, place in runtime_places.items():
        own = place["languages"]
        place_laws = laws(place, True)
        base = None if own is None else (own, own)
        if place_laws or own != inherited(place.get("part_of")):
            places[qid] = (base, place_laws)

    usage = Counter(
        tuple(lang)
        for base, alts in places.values()
        for pair in ((base,) if base else ()) + tuple(alts.values())
        for lang in pair
    )
    table = sorted(usage, key=lambda lang: (-usage[lang], lang))
    index = {lang: i for i, lang in enumerate(table)}

    def encode_pair(pair: Pair) -> int | list[int]:
        own, default = (index[tuple(lang)] for lang in pair)
        return own if own == default else [own, default]

    def encode(value: tuple[Pair | None, dict[str, Pair]]) -> Any:
        base, alts = value
        if not alts:
            assert base is not None
            return encode_pair(base)
        return {
            **({"*": encode_pair(base)} if base else {}),
            **{country: encode_pair(alts[country]) for country in sorted(alts)},
        }

    return {
        "meta": runtime["meta"],
        "languages": [list(lang) for lang in table],
        "places": {key: encode(places[key]) for key in sorted(places)},
    }


def build_cyclonedx_bom(
    sources: dict[str, bytes],
    runtime_bytes: bytes,
    lookup_bytes: bytes,
    cldr_ref: dict[str, Any],
    dataset_version: str,
    *,
    source_date_epoch: int | None = None,
) -> dict[str, Any]:
    source_hashes = {
        name: hashlib.sha256(content).hexdigest()
        for name, content in sorted(sources.items())
    }
    source_sha256 = hashlib.sha256(
        "".join(f"{h}  {n}\n" for n, h in source_hashes.items()).encode("utf-8")
    ).hexdigest()
    runtime_sha256 = hashlib.sha256(runtime_bytes).hexdigest()
    lookup_sha256 = hashlib.sha256(lookup_bytes).hexdigest()
    runtime_purl = f"pkg:generic/brawer/local-official-languages@{dataset_version}"
    cldr_version = str(cldr_ref.get("version", ""))
    cldr_archive = str(cldr_ref.get("archive", f"cldr-{cldr_version}-json-full.zip"))
    cldr_sha256 = str(cldr_ref.get("archive_sha256", ""))
    cldr_purl = str(
        cldr_ref.get("purl") or f"pkg:github/unicode-org/cldr-json@{cldr_version}"
    )
    lol_purl = f"pkg:github/brawer/local-official-languages@v{dataset_version}"
    lol_supplier = {
        "name": "Sascha Brawer",
        "url": ["https://brawer.ch/"],
    }
    cldr_supplier = {
        "name": "Unicode Consortium",
        "url": ["https://cldr.unicode.org/"],
    }

    # Deterministic RFC 4122 UUID for reproducible BOM diffs across identical builds.
    serial_uuid = uuid.uuid5(
        CYCLONEDX_NAMESPACE,
        f"local-official-languages:{dataset_version}:"
        f"{source_sha256}:{runtime_sha256}:{lookup_sha256}:{cldr_sha256}",
    )

    source_components: list[dict[str, Any]] = [
        {
            "type": "data",
            "bom-ref": f"input-{name.removesuffix('.yaml')}",
            "supplier": lol_supplier,
            "group": "brawer.ch",
            "name": f"data/{name}",
            "version": dataset_version,
            "licenses": _license_entry(SOURCE_LICENSE),
            "hashes": [{"alg": "SHA-256", "content": sha256}],
        }
        for name, sha256 in source_hashes.items()
    ]
    source_inputs = [
        {"resource": {"ref": component["bom-ref"]}} for component in source_components
    ]

    cldr_component: dict[str, Any] = {
        "type": "data",
        "bom-ref": "input-cldr-reference",
        "supplier": cldr_supplier,
        "group": "unicode.org",
        "name": cldr_archive,
        "version": cldr_version,
        "purl": cldr_purl,
        "licenses": _license_entry(CLDR_LICENSE),
    }
    if cldr_sha256:
        cldr_component["hashes"] = [{"alg": "SHA-256", "content": cldr_sha256}]

    components: list[dict[str, Any]] = [
        {
            "type": "data",
            "bom-ref": "local-official-languages-data",
            "supplier": lol_supplier,
            "group": "brawer.ch",
            "name": "local-official-languages-data",
            "version": dataset_version,
            "purl": lol_purl,
            "licenses": _license_entry(DATASET_LICENSE),
            "hashes": [{"alg": "SHA-256", "content": runtime_sha256}],
        },
        {
            "type": "data",
            "bom-ref": "local-official-languages-lookup",
            "supplier": lol_supplier,
            "group": "brawer.ch",
            "name": "local-official-languages-lookup",
            "version": dataset_version,
            "purl": f"{lol_purl}#lookup",
            "licenses": _license_entry(DATASET_LICENSE),
            "hashes": [{"alg": "SHA-256", "content": lookup_sha256}],
        },
    ]

    return {
        "$schema": "http://cyclonedx.org/schema/bom-1.7.schema.json",
        "bomFormat": "CycloneDX",
        "specVersion": "1.7",
        "serialNumber": f"urn:uuid:{serial_uuid}",
        "version": 1,
        "metadata": {
            "timestamp": _resolve_timestamp(source_date_epoch),
            "supplier": lol_supplier,
            "component": {
                "type": "data",
                "bom-ref": "local-official-languages",
                "supplier": lol_supplier,
                "group": "brawer.ch",
                "name": "local-official-languages",
                "version": dataset_version,
                "purl": runtime_purl,
                "licenses": _license_entry(DATASET_LICENSE),
            },
        },
        "components": components,
        "dependencies": [
            {
                "ref": "local-official-languages",
                "dependsOn": [
                    "local-official-languages-data",
                    "local-official-languages-lookup",
                ],
            },
            {
                "ref": "local-official-languages-data",
                "dependsOn": [],
            },
            {
                "ref": "local-official-languages-lookup",
                "dependsOn": [],
            },
        ],
        "formulation": [
            {
                "bom-ref": "formula-release",
                "components": [
                    {
                        "type": "application",
                        "bom-ref": "tool-lol-validate",
                        "supplier": lol_supplier,
                        "name": "lol-validate",
                        "version": dataset_version,
                        "licenses": _license_entry(LOL_TOOLS_LICENSE),
                    },
                    {
                        "type": "application",
                        "bom-ref": "tool-lol-compile",
                        "supplier": lol_supplier,
                        "name": "lol-compile",
                        "version": dataset_version,
                        "licenses": _license_entry(LOL_TOOLS_LICENSE),
                    },
                    *source_components,
                    cldr_component,
                ],
                "workflows": [
                    {
                        "bom-ref": "workflow-release",
                        "uid": "local-official-languages-pipeline",
                        "taskTypes": ["lint", "test", "build"],
                        "tasks": [
                            {
                                "bom-ref": "task-validate",
                                "uid": "lol-validate",
                                "taskTypes": ["lint", "test"],
                                "inputs": [
                                    *source_inputs,
                                    {"resource": {"ref": "input-cldr-reference"}},
                                ],
                            },
                            {
                                "bom-ref": "task-compile",
                                "uid": "lol-compile",
                                "taskTypes": ["build"],
                                "inputs": source_inputs,
                                "outputs": [
                                    {"resource": {"ref": "local-official-languages"}},
                                ],
                            },
                        ],
                    }
                ],
            }
        ],
    }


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
    parser.add_argument(
        "--out-json",
        type=Path,
        default=Path("dist/local-official-languages.json"),
        help="Output path for normalized runtime JSON.",
    )
    parser.add_argument(
        "--out-lookup",
        type=Path,
        default=Path("dist/local-official-languages.lookup.json"),
        help="Output path for the compact lookup JSON.",
    )
    parser.add_argument(
        "--out-python",
        type=Path,
        default=Path("python/src/local_official_languages/lookup.json"),
        help="Output path for the lookup inside the Python package.",
    )
    parser.add_argument(
        "--out-rust",
        type=Path,
        default=Path("rust/src/data.rs"),
        help="Output path for the data tables of the Rust crate.",
    )
    parser.add_argument(
        "--out-bom",
        type=Path,
        default=Path("dist/local-official-languages.cdx.json"),
        help="Output path for CycloneDX 1.7 BOM.",
    )
    parser.add_argument(
        "--dataset-version",
        default=importlib.metadata.version("local-official-languages-tools"),
        help="Dataset release version embedded in metadata and BOM; "
        "defaults to the version in pyproject.toml.",
    )
    parser.add_argument(
        "--source-date-epoch",
        type=int,
        default=None,
        help="Optional Unix epoch seconds for deterministic metadata.timestamp.",
    )
    args = parser.parse_args()

    sources = read_sources(args.data)
    data, errors, _ = merge_sources(sources)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        sys.exit(1)
    cldr_ref = json.loads(args.cldr_ref.read_text(encoding="utf-8"))

    runtime_obj = compile_runtime_dataset(data, cldr_ref, args.dataset_version)
    runtime_bytes = (json.dumps(runtime_obj, indent=2) + "\n").encode("utf-8")

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_bytes(runtime_bytes)
    lookup_obj = compile_lookup(runtime_obj)
    lookup_bytes = (
        json.dumps(lookup_obj, separators=(",", ":"), ensure_ascii=False) + "\n"
    ).encode("utf-8")
    args.out_lookup.parent.mkdir(parents=True, exist_ok=True)
    args.out_lookup.write_bytes(lookup_bytes)
    args.out_python.parent.mkdir(parents=True, exist_ok=True)
    args.out_python.write_bytes(lookup_bytes)
    args.out_rust.parent.mkdir(parents=True, exist_ok=True)
    args.out_rust.write_text(rust_source(lookup_obj), encoding="utf-8")

    bom_obj = build_cyclonedx_bom(
        sources,
        runtime_bytes,
        lookup_bytes,
        cldr_ref,
        args.dataset_version,
        source_date_epoch=args.source_date_epoch,
    )
    bom_bytes = (json.dumps(bom_obj, indent=2) + "\n").encode("utf-8")

    args.out_bom.parent.mkdir(parents=True, exist_ok=True)
    args.out_bom.write_bytes(bom_bytes)

    print(
        f"Wrote {args.out_json} ({len(runtime_bytes)} bytes), "
        f"{args.out_lookup} ({len(lookup_bytes)} bytes), {args.out_python}, "
        f"{args.out_rust} and "
        f"{args.out_bom} ({len(bom_bytes)} bytes)."
    )


if __name__ == "__main__":
    main()
