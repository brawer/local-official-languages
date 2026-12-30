# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Read the source dataset, which is split into one YAML file per country.

`data/001.yaml` lists the countries; 001 is the region code for the world.
Each `data/XX.yaml` holds the subdivisions and places of country XX. Disputed
entries go in `data/disputed/`, one file per dispute, such as
`data/disputed/western-sahara.yaml`, so that no file of a country holds them.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

DATA_DIR = Path("data")
WORLD = "001"
SECTIONS = ("countries", "subdivisions", "places")
DISPUTED = "disputed"

_COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
_DISPUTE_RE = re.compile(r"^[a-z]+(?:-[a-z]+)*$")


def source_paths(data_dir: Path) -> list[Path]:
    """Return the YAML files in data_dir and in its disputed/ folder."""
    return sorted(data_dir.glob("*.yaml")) + sorted(
        (data_dir / DISPUTED).glob("*.yaml")
    )


def source_name(data_dir: Path, path: Path) -> str:
    """Name a source file relative to data_dir, such as "disputed/kosovo.yaml"."""
    return path.relative_to(data_dir).as_posix()


def read_sources(data_dir: Path) -> dict[str, bytes]:
    """Return the bytes of each YAML file, keyed by its name in data_dir."""
    return {source_name(data_dir, p): p.read_bytes() for p in source_paths(data_dir)}


def place_country(
    part_of: Any,
    subdivision_countries: dict[str, str],
    places: dict[str, dict[str, Any]],
    states: frozenset[str] = frozenset(),
) -> str | None:
    """Follow part_of upwards to a country, or return None.

    part_of is a country code, a subdivision code, the Wikidata ID of a state
    without an ISO code, such as the Sahrawi Republic (Q40362), or the
    Wikidata ID of another place. The result is a country code, or the
    Wikidata ID of such a state. It is None for a loop, an unknown parent, or
    a parent under several laws, where the chain depends on whose law applies.
    """
    seen: set[str] = set()
    while isinstance(part_of, str) and part_of not in seen:
        seen.add(part_of)
        if part_of in subdivision_countries:
            return subdivision_countries[part_of]
        if _COUNTRY_RE.match(part_of) or part_of in states:
            return part_of
        parent = places.get(part_of)
        if parent is None or "laws" in parent:
            return None
        part_of = parent.get("part_of")
    return None


@dataclass(frozen=True)
class Origin:
    """Where an entry is in its source file. Lines are counted from 1."""

    file: str
    index: int
    line: int
    key_lines: dict[str, int] = field(default_factory=dict)


Origins = dict[str, list[Origin]]

_PATH_RE = re.compile(r"\b(countries|subdivisions|places)\[(\d+)\](?:\.(\w+))?")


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

    For example, "places[357].name: ..." becomes
    "CH.yaml:1234: places[330].name: ...".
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
    placed: list[tuple[str, str, int, dict[str, Any]]] = []
    for name, content in sources.items():
        stem = name.removesuffix(".yaml")
        folder, _, dispute = stem.rpartition("/")
        disputed_file = folder == DISPUTED and bool(_DISPUTE_RE.match(dispute))
        if not disputed_file and (
            folder or (stem != WORLD and not _COUNTRY_RE.match(stem))
        ):
            errors.append(
                f"{name}: name must be {WORLD}.yaml, a country code, or "
                f"{DISPUTED}/ and the name of a dispute in lowercase"
            )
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
        if disputed_file:
            allowed: tuple[str, ...] = SECTIONS
        elif stem == WORLD:
            allowed = ("countries",)
        else:
            allowed = SECTIONS[1:]
        for section, entries in loaded.items():
            where = f"{name}:{section_lines.get(section, 1)}"
            if section not in allowed:
                errors.append(f"{where}: unexpected section {section!r}")
                continue
            if not isinstance(entries, list):
                errors.append(f"{where}: {section} must be a list")
                continue
            for idx, entry in enumerate(entries):
                if not isinstance(entry, dict):
                    continue
                origin = file_origins[section][idx]
                disputed = entry.get("disputed") is True
                if disputed != disputed_file:
                    errors.append(
                        f"{name}:{origin.line}: {section}[{idx}]: "
                        + (
                            f"disputed entries go in {DISPUTED}/"
                            if disputed
                            else f"entries in {DISPUTED}/ must be disputed"
                        )
                    )
                elif section == "subdivisions" and not disputed_file:
                    country = entry.get("country")
                    if country != stem:
                        errors.append(
                            f"{name}:{origin.key_lines.get('country', origin.line)}: "
                            f"{section}[{idx}]: country {country!r} is not {stem}"
                        )
                elif section == "places" and not disputed_file:
                    placed.append(
                        (
                            name,
                            stem,
                            origin.key_lines.get("part_of", origin.line),
                            entry,
                        )
                    )
            data[section].extend(entries)
            origins[section].extend(file_origins[section])
    # A place goes in the file of the country that its chain of part_of leads
    # to. The validator reports chains that lead nowhere.
    subdivision_countries = {
        e["code"]: e["country"]
        for e in data["subdivisions"]
        if isinstance(e, dict) and isinstance(e.get("code"), str)
    }
    places = {
        e["wikidata_id"]: e
        for e in data["places"]
        if isinstance(e, dict) and isinstance(e.get("wikidata_id"), str)
    }
    for name, stem, line, entry in placed:
        country = place_country(entry.get("part_of"), subdivision_countries, places)
        if country is not None and country != stem:
            errors.append(
                f"{name}:{line}: place {entry.get('wikidata_id')} is part of "
                f"{country}, so it goes in {country}.yaml"
            )
    return data, errors, origins


def load_dataset(data_dir: Path) -> tuple[dict[str, Any], list[str], Origins]:
    """Read and combine all files in data_dir."""
    return merge_sources(read_sources(data_dir))
