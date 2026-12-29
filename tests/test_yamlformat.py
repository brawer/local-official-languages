# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

from pathlib import Path

from local_official_languages_tools.yamlformat import format_source, unformatted

ROOT = Path(__file__).resolve().parent.parent

# A file header, as in data/*.yaml; not this file's license.
# REUSE-IgnoreStart
HEADER = "# SPDX-License-Identifier: CC0-1.0\n---\n\n"
# REUSE-IgnoreEnd
FORMATTED = HEADER + "countries:\n  - code: LI\n    languages: [de]\n"


def test_real_data_is_formatted():
    assert unformatted(ROOT / "data") == []


def test_format_source_keeps_formatted_file():
    assert format_source(FORMATTED) == FORMATTED


def test_format_source_normalizes_and_keeps_header():
    messy = HEADER + "countries:\n- code: 'LI'\n  languages:\n    - de\n"
    assert format_source(messy) == FORMATTED


def test_format_source_folds_long_quoted_note():
    note = "Article 4: " + "a long note " * 10
    source = HEADER + f"countries:\n  - code: LI\n    note: '{note.strip()}'\n"
    assert "note: >-\n" in format_source(source)


def test_format_source_leaves_broken_files_to_validation():
    for source in (HEADER + "countries: [\n", HEADER + "other:\n  - x: 1\n"):
        assert format_source(source) == source


def test_unformatted_names_files(tmp_path):
    (tmp_path / "LI.yaml").write_text(FORMATTED, encoding="utf-8")
    (tmp_path / "XX.yaml").write_text(FORMATTED.replace("[de]", "\n      - de"))
    assert unformatted(tmp_path) == ["XX.yaml"]


def test_formats_nested_list_of_mappings_as_block():
    source = (
        "subdivisions:\n"
        "  - code: UA-40\n"
        "    alternatives: [{administered_by: RU, languages: [ru]}]\n"
    )
    assert format_source(source) == (
        "subdivisions:\n"
        "  - code: UA-40\n"
        "    alternatives:\n"
        "      - administered_by: RU\n"
        "        languages: [ru]\n"
    )
