# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Shared fixtures: the vendored CLDR reference and a tiny dataset."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def _cldr_ref() -> dict[str, Any]:
    return json.loads((ROOT / "vendor/cldr-reference.json").read_text("utf-8"))


@pytest.fixture
def cldr_ref(_cldr_ref: dict[str, Any]) -> dict[str, Any]:
    return copy.deepcopy(_cldr_ref)


@pytest.fixture
def data() -> dict[str, Any]:
    return {
        "countries": [
            {
                "code": "CH",
                "wikidata_id": "Q39",
                "name": "Switzerland",
                "languages": ["de", "fr", "it", "rm"],
                "child_default": ["de"],
            },
        ],
        "subdivisions": [
            {
                "code": "CH-GR",
                "country": "CH",
                "wikidata_id": "Q11925",
                "name": "Graubünden",
                "languages": ["de", "it", "rm"],
                "child_default": ["de"],
            },
        ],
        "municipalities": [
            {
                "wikidata_id": "Q64924",
                "name": "Breil/Brigels",
                "country": "CH",
                "subdivision": "CH-GR",
                "languages": ["rm-sursilv"],
            },
        ],
    }
