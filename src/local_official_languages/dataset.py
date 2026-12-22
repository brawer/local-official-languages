# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Read the source dataset, which is split into one YAML file per country.

`data/001.yaml` lists the countries; 001 is the region code for the world.
Each `data/XX.yaml` holds the subdivisions and municipalities of country XX.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

DATA_DIR = Path("data")
WORLD = "001"
SECTIONS = ("countries", "subdivisions", "municipalities")

_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")


def read_sources(data_dir: Path) -> dict[str, bytes]:
    """Return the bytes of each YAML file in data_dir, keyed by file name."""
    files = sorted(data_dir.glob("*.yaml"), key=lambda p: p.name)
    return {path.name: path.read_bytes() for path in files}


def merge_sources(sources: dict[str, bytes]) -> tuple[dict[str, Any], list[str]]:
    """Combine the files into one dataset, and check what is in which file."""
    data: dict[str, list[Any]] = {section: [] for section in SECTIONS}
    errors: list[str] = []
    if f"{WORLD}.yaml" not in sources:
        errors.append(f"{WORLD}.yaml: missing")
    for name, content in sources.items():
        stem = name.removesuffix(".yaml")
        if stem != WORLD and not _COUNTRY_RE.match(stem):
            errors.append(f"{name}: name must be {WORLD}.yaml or a country code")
            continue
        loaded = yaml.safe_load(content) or {}
        if not isinstance(loaded, dict):
            errors.append(f"{name}: top level must be a mapping")
            continue
        allowed = ("countries",) if stem == WORLD else SECTIONS[1:]
        for section, entries in loaded.items():
            if section not in allowed:
                errors.append(f"{name}: unexpected section {section!r}")
                continue
            if not isinstance(entries, list):
                errors.append(f"{name}.{section}: must be a list")
                continue
            for idx, entry in enumerate(entries):
                country = entry.get("country") if isinstance(entry, dict) else None
                if stem != WORLD and country != stem:
                    errors.append(
                        f"{name}.{section}[{idx}]: country {country!r} does not "
                        f"belong in {name}"
                    )
            data[section].extend(entries)
    return data, errors


def load_dataset(data_dir: Path) -> tuple[dict[str, Any], list[str]]:
    """Read and combine all files in data_dir."""
    return merge_sources(read_sources(data_dir))
