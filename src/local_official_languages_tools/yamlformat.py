# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Write the YAML source files in one canonical format.

Every entry is a block of `key: value` lines, lists are written inline, and
long plain text is folded. `lol-format` rewrites the files in this format, and
`lol-validate` reports any file that `lol-format` would change.
"""

from __future__ import annotations

import argparse
import re
import sys
import textwrap
from pathlib import Path
from typing import Any

import yaml

from local_official_languages_tools.dataset import (
    DATA_DIR,
    SECTIONS,
    source_name,
    source_paths,
)

# Longer text gets written in YAML's folded block style, wrapped to this width.
LINE_WIDTH = 88

_SECTION_RE = re.compile(rf"^(?:{'|'.join(SECTIONS)}):", re.M)


def _scalar(value: str) -> str:
    """Format a string for YAML, with quotes only if needed."""
    dumped = yaml.safe_dump(
        [value], default_flow_style=True, allow_unicode=True, width=float("inf")
    )
    return dumped.strip()[1:-1]


def _wrap(value: str, indent: int) -> list[str]:
    return textwrap.wrap(
        value,
        width=LINE_WIDTH - indent - 2,
        break_long_words=False,
        break_on_hyphens=False,
    )


def _needs_folding(key: str, value: Any, indent: int) -> bool:
    """Whether to fold a value; only plain one-line text folds back unchanged."""
    if not isinstance(value, str):
        return False
    if len(f"{' ' * indent}{key}: {_scalar(value)}") <= LINE_WIDTH:
        return False
    plain = value == value.strip() and "  " not in value and value.isprintable()
    return plain and " ".join(_wrap(value, indent)) == value


def _format_entry(entry: dict[str, Any], indent: int) -> str:
    """Format one entry as a block list item whose keys start at `indent`."""
    lines = []
    for key, value in entry.items():
        if (
            isinstance(value, list)
            and value
            and all(isinstance(v, dict) for v in value)
        ):
            # A list of mappings, such as laws: one block item each.
            items = (_format_entry(v, indent + 4) for v in value)
            text = "".join(f"\n{' ' * (indent + 2)}- {item}" for item in items)
        elif isinstance(value, list):
            text = " [" + ", ".join(_scalar(v) for v in value) + "]"
        elif isinstance(value, bool):
            text = " " + str(value).lower()
        elif _needs_folding(key, value, indent):
            pad = "\n" + " " * (indent + 2)
            text = " >-" + "".join(pad + line for line in _wrap(value, indent))
        else:
            text = " " + _scalar(value)
        lines.append(f"{key}:{text}")
    return ("\n" + " " * indent).join(lines)


def format_section(section: str, entries: list[dict[str, Any]]) -> str:
    if not entries:
        return f"{section}: []\n"
    blocks = ["  - " + _format_entry(entry, 4) + "\n" for entry in entries]
    return f"{section}:\n" + "\n".join(blocks)


def format_source(source: str) -> str:
    """Return the file in canonical format, keeping its header and its data.

    A file that can't be formatted, such as one with invalid YAML or keys
    other than the sections, is returned as it is; lol-validate reports it.
    """
    match = _SECTION_RE.search(source)
    try:
        data = yaml.safe_load(source)
    except yaml.YAMLError:
        return source
    if not match or not isinstance(data, dict) or not set(data) <= set(SECTIONS):
        return source
    if not all(isinstance(v, list) or v is None for v in data.values()):
        return source
    body = "\n".join(format_section(key, value or []) for key, value in data.items())
    formatted = source[: match.start()] + body
    return formatted if yaml.safe_load(formatted) == data else source


def unformatted(data_dir: Path) -> list[str]:
    """Return the names of the files that lol-format would change."""
    return [
        source_name(data_dir, path)
        for path in source_paths(data_dir)
        if format_source(text := path.read_text(encoding="utf-8")) != text
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data",
        type=Path,
        default=DATA_DIR,
        help="Directory with the YAML source files.",
    )
    args = parser.parse_args()
    changed = unformatted(args.data)
    for name in changed:
        path = args.data / name
        path.write_text(format_source(path.read_text(encoding="utf-8")), "utf-8")
        print(f"Formatted {path}.", file=sys.stderr)
    if not changed:
        print("All files are formatted.", file=sys.stderr)


if __name__ == "__main__":
    main()
