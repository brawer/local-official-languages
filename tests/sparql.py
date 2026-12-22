# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Build SPARQL result rows like those of the Wikidata Query Service."""

from __future__ import annotations

from typing import Any

ENTITY = "http://www.wikidata.org/entity/"
RANK = "http://wikiba.se/ontology#"


def row(**values: Any) -> dict[str, Any]:
    """Make a row; Q-ids become entities, (text, lang) pairs become labels."""
    result: dict[str, Any] = {}
    for key, value in values.items():
        if isinstance(value, tuple):
            result[key] = {"type": "literal", "value": value[0], "xml:lang": value[1]}
        elif key == "rank":
            result[key] = {"type": "uri", "value": RANK + value}
        elif isinstance(value, str) and value[:1] == "Q" and value[1:].isdigit():
            result[key] = {"type": "uri", "value": ENTITY + value}
        else:
            result[key] = {"type": "literal", "value": value}
    return result
