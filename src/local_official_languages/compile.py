# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Compile official_languages.yaml into runtime JSON and a CycloneDX 1.7 BOM."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

CYCLONEDX_NAMESPACE = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

# The license of our output data file.
DATASET_LICENSE = "CC0-1.0"

# The license of our input file, data/official_languages.yaml.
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


def _resolve_municipality_languages(
    muni: dict[str, Any],
    countries_by_code: dict[str, dict[str, Any]],
    subdivisions_by_code: dict[str, dict[str, Any]],
) -> list[str]:
    explicit = muni.get("languages")
    if isinstance(explicit, list) and explicit:
        return list(explicit)

    sub_code = muni.get("subdivision")
    if isinstance(sub_code, str) and sub_code in subdivisions_by_code:
        sub_default = subdivisions_by_code[sub_code].get("child_default")
        if isinstance(sub_default, list) and sub_default:
            return list(sub_default)

    country_code = muni.get("country")
    if isinstance(country_code, str) and country_code in countries_by_code:
        country_default = countries_by_code[country_code].get("child_default")
        if isinstance(country_default, list) and country_default:
            return list(country_default)

    return []


def compile_runtime_dataset(
    data: dict[str, Any],
    cldr_ref: dict[str, Any],
    dataset_version: str,
) -> dict[str, Any]:
    countries_list = data.get("countries", [])
    subdivisions_list = data.get("subdivisions", [])
    municipalities_list = data.get("municipalities", [])

    countries_by_code: dict[str, dict[str, Any]] = {}
    for entry in sorted(countries_list, key=lambda e: str(e.get("code", ""))):
        code = entry["code"]
        countries_by_code[code] = {
            "wikidata_id": entry["wikidata_id"],
            "name": entry["name"],
            "languages": list(entry["languages"]),
            "child_default": list(entry.get("child_default", [])),
            **({"disputed": True} if entry.get("disputed") else {}),
        }

    subdivisions_by_code: dict[str, dict[str, Any]] = {}
    for entry in sorted(subdivisions_list, key=lambda e: str(e.get("code", ""))):
        code = entry["code"]
        subdivisions_by_code[code] = {
            "country": entry["country"],
            "wikidata_id": entry["wikidata_id"],
            "name": entry["name"],
            "languages": list(entry["languages"]),
            "child_default": list(entry.get("child_default", [])),
            **({"disputed": True} if entry.get("disputed") else {}),
        }

    municipalities_by_qid: dict[str, dict[str, Any]] = {}
    for entry in sorted(
        municipalities_list, key=lambda e: str(e.get("wikidata_id", ""))
    ):
        qid = entry["wikidata_id"]
        entry_copy = dict(entry)
        entry_copy.setdefault("languages", [])
        municipalities_by_qid[qid] = {
            "name": entry["name"],
            "country": entry.get("country"),
            "subdivision": entry.get("subdivision"),
            "languages": _resolve_municipality_languages(
                entry_copy, countries_by_code, subdivisions_by_code
            ),
            **({"disputed": True} if entry.get("disputed") else {}),
        }

    return {
        "meta": {
            "version": dataset_version,
        },
        "countries": countries_by_code,
        "subdivisions": subdivisions_by_code,
        "municipalities": municipalities_by_qid,
    }


def build_cyclonedx_bom(
    source_bytes: bytes,
    runtime_bytes: bytes,
    cldr_ref: dict[str, Any],
    dataset_version: str,
    *,
    source_date_epoch: int | None = None,
) -> dict[str, Any]:
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    runtime_sha256 = hashlib.sha256(runtime_bytes).hexdigest()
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
        f"{source_sha256}:{runtime_sha256}:{cldr_sha256}",
    )

    source_component: dict[str, Any] = {
        "type": "data",
        "bom-ref": "input-official-languages",
        "supplier": lol_supplier,
        "group": "brawer.ch",
        "name": "official_languages.yaml",
        "version": dataset_version,
        "licenses": _license_entry(SOURCE_LICENSE),
        "hashes": [{"alg": "SHA-256", "content": source_sha256}],
    }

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
                "dependsOn": ["local-official-languages-data"],
            },
            {
                "ref": "local-official-languages-data",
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
                    source_component,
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
                                    {"resource": {"ref": "input-official-languages"}},
                                    {"resource": {"ref": "input-cldr-reference"}},
                                ],
                            },
                            {
                                "bom-ref": "task-compile",
                                "uid": "lol-compile",
                                "taskTypes": ["build"],
                                "inputs": [
                                    {"resource": {"ref": "input-official-languages"}},
                                ],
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
        default=Path("data/official_languages.yaml"),
        help="Path to official_languages.yaml.",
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
        "--out-bom",
        type=Path,
        default=Path("dist/local-official-languages.cdx.json"),
        help="Output path for CycloneDX 1.7 BOM.",
    )
    parser.add_argument(
        "--dataset-version",
        default="0.1.0",
        help="Dataset release version embedded in metadata and BOM.",
    )
    parser.add_argument(
        "--source-date-epoch",
        type=int,
        default=None,
        help="Optional Unix epoch seconds for deterministic metadata.timestamp.",
    )
    args = parser.parse_args()

    source_bytes = args.data.read_bytes()
    data = yaml.safe_load(source_bytes)
    cldr_ref = json.loads(args.cldr_ref.read_text(encoding="utf-8"))

    runtime_obj = compile_runtime_dataset(data, cldr_ref, args.dataset_version)
    runtime_bytes = (json.dumps(runtime_obj, indent=2) + "\n").encode("utf-8")

    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_bytes(runtime_bytes)

    bom_obj = build_cyclonedx_bom(
        source_bytes,
        runtime_bytes,
        cldr_ref,
        args.dataset_version,
        source_date_epoch=args.source_date_epoch,
    )
    bom_bytes = (json.dumps(bom_obj, indent=2) + "\n").encode("utf-8")

    args.out_bom.parent.mkdir(parents=True, exist_ok=True)
    args.out_bom.write_bytes(bom_bytes)

    print(
        f"Wrote {args.out_json} ({len(runtime_bytes)} bytes) and "
        f"{args.out_bom} ({len(bom_bytes)} bytes)."
    )


if __name__ == "__main__":
    main()
