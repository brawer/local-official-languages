# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Read the source dataset, which is split into one YAML file per country.

`data/001.yaml` lists the countries; 001 is the region code for the world.
Each `data/XX.yaml` holds the subdivisions and municipalities of country XX.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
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


@dataclass(frozen=True)
class Origin:
    """Where an entry is in its source file. Lines are counted from 1."""

    file: str
    index: int
    line: int
    key_lines: dict[str, int] = field(default_factory=dict)


Origins = dict[str, list[Origin]]

_PATH_RE = re.compile(r"\b(countries|subdivisions|municipalities)\[(\d+)\](?:\.(\w+))?")


def _parse(content: bytes) -> tuple[Any, yaml.Node | None]:
    loader = yaml.SafeLoader(content)
    try:
        node = loader.get_single_node()
        return (loader.construct_document(node) if node else None), node
    finally:
        loader.dispose()


def _origins(name: str, node: yaml.Node | None) -> dict[str, list[Origin]]:
    """Return the origin of each entry in each section of one file."""
    result: dict[str, list[Origin]] = {}
    if not isinstance(node, yaml.MappingNode):
        return result
    for key, value in node.value:
        if not isinstance(value, yaml.SequenceNode):
            continue
        result[key.value] = [
            Origin(
                file=name,
                index=idx,
                line=item.start_mark.line + 1,
                key_lines={
                    k.value: k.start_mark.line + 1
                    for k, _ in item.value
                    if isinstance(k, yaml.ScalarNode)
                }
                if isinstance(item, yaml.MappingNode)
                else {},
            )
            for idx, item in enumerate(value.value)
        ]
    return result


def _duplicate_keys(name: str, node: yaml.Node | None) -> list[str]:
    """Report keys that appear twice in one mapping; YAML keeps only the last."""
    errors = []
    stack = [node] if node is not None else []
    while stack:
        current = stack.pop()
        if isinstance(current, yaml.MappingNode):
            seen: set[Any] = set()
            for key, value in current.value:
                if isinstance(key, yaml.ScalarNode):
                    if key.value in seen:
                        errors.append(
                            f"{name}:{key.start_mark.line + 1}: "
                            f"duplicate key {key.value!r}"
                        )
                    seen.add(key.value)
                stack.append(value)
        elif isinstance(current, yaml.SequenceNode):
            stack.extend(current.value)
    return sorted(errors, key=lambda e: int(e.split(":")[1]))


def locate(message: str, origins: Origins) -> str:
    """Rewrite positions in the combined dataset into file names and lines.

    For example, "municipalities[357].name: ..." becomes
    "CH.yaml:1234: municipalities[330].name: ...".
    """

    def find(match: re.Match[str]) -> Origin | None:
        entries = origins.get(match.group(1), [])
        idx = int(match.group(2))
        return entries[idx] if idx < len(entries) else None

    def line(origin: Origin, key: str | None) -> int:
        return origin.key_lines.get(key or "", origin.line)

    def short(match: re.Match[str]) -> str:
        origin = find(match)
        if origin is None:
            return match.group(0)
        return f"{origin.file}:{line(origin, match.group(3))}"

    head = ""
    match = _PATH_RE.match(message)
    if match and (origin := find(match)):
        key = match.group(3)
        head = (
            f"{origin.file}:{line(origin, key)}: "
            f"{match.group(1)}[{origin.index}]" + (f".{key}" if key else "")
        )
        message = message[match.end() :]
    return head + _PATH_RE.sub(short, message)


def merge_sources(
    sources: dict[str, bytes],
) -> tuple[dict[str, Any], list[str], Origins]:
    """Combine the files into one dataset, and check what is in which file.

    Also returns the origin of every entry, to pass to locate().
    """
    data: dict[str, list[Any]] = {section: [] for section in SECTIONS}
    origins: Origins = {section: [] for section in SECTIONS}
    errors: list[str] = []
    if f"{WORLD}.yaml" not in sources:
        errors.append(f"{WORLD}.yaml: missing")
    for name, content in sources.items():
        stem = name.removesuffix(".yaml")
        if stem != WORLD and not _COUNTRY_RE.match(stem):
            errors.append(f"{name}: name must be {WORLD}.yaml or a country code")
            continue
        try:
            loaded, node = _parse(content)
        except yaml.MarkedYAMLError as err:
            mark = err.problem_mark or err.context_mark
            where = f"{name}:{mark.line + 1}" if mark else name
            errors.append(f"{where}: {err.problem or err.context}")
            continue
        errors.extend(_duplicate_keys(name, node))
        loaded = loaded or {}
        if not isinstance(loaded, dict):
            errors.append(f"{name}:1: top level must be a mapping")
            continue
        file_origins = _origins(name, node)
        section_lines = (
            {k.value: k.start_mark.line + 1 for k, _ in node.value}
            if isinstance(node, yaml.MappingNode)
            else {}
        )
        allowed = ("countries",) if stem == WORLD else SECTIONS[1:]
        for section, entries in loaded.items():
            where = f"{name}:{section_lines.get(section, 1)}"
            if section not in allowed:
                errors.append(f"{where}: unexpected section {section!r}")
                continue
            if not isinstance(entries, list):
                errors.append(f"{where}: {section} must be a list")
                continue
            for idx, entry in enumerate(entries):
                country = entry.get("country") if isinstance(entry, dict) else None
                # A disputed area without a country, such as the Republic of
                # Crimea, goes in the file of the country ISO lists it under.
                stateless = (
                    country is None
                    and isinstance(entry, dict)
                    and entry.get("disputed") is True
                )
                if stem != WORLD and country != stem and not stateless:
                    origin = file_origins[section][idx]
                    errors.append(
                        f"{name}:{origin.key_lines.get('country', origin.line)}: "
                        f"{section}[{idx}]: country {country!r} does not "
                        f"belong in {name}"
                    )
            data[section].extend(entries)
            origins[section].extend(file_origins[section])
    return data, errors, origins


def load_dataset(data_dir: Path) -> tuple[dict[str, Any], list[str], Origins]:
    """Read and combine all files in data_dir."""
    return merge_sources(read_sources(data_dir))
