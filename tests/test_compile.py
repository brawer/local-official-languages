# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from local_official_languages.compile import compile_runtime_dataset
from local_official_languages.dataset import load_dataset

ROOT = Path(__file__).resolve().parent.parent


def test_adds_region_to_tags(data, cldr_ref):
    out = compile_runtime_dataset(data, cldr_ref, "0.0.0")
    assert out["countries"]["CH"]["languages"] == ["de-CH", "fr-CH", "it-CH", "rm-CH"]
    assert out["countries"]["CH"]["child_default"] == ["de-CH"]
    assert out["subdivisions"]["CH-GR"]["child_default"] == ["de-CH"]
    assert out["municipalities"]["Q64924"]["languages"] == ["rm-CH-sursilv"]


def test_keeps_tags_without_country(data, cldr_ref):
    data["municipalities"][0].update(country=None, subdivision=None, disputed=True)
    out = compile_runtime_dataset(data, cldr_ref, "0.0.0")
    assert out["municipalities"]["Q64924"]["languages"] == ["rm-sursilv"]
    assert out["municipalities"]["Q64924"]["disputed"] is True


def test_readme_example(cldr_ref):
    """Run the lookup example in README.md against the real data."""
    data, errors, _ = load_dataset(ROOT / "data")
    assert errors == []
    dataset = json.loads(json.dumps(compile_runtime_dataset(data, cldr_ref, "0.0.0")))
    readme = (ROOT / "README.md").read_text("utf-8")
    example = re.search(r"```python\n(.*?)```", readme, re.S).group(1)
    function = example[
        example.index("def official_languages") : example.index("print(")
    ]
    scope = {"dataset": dataset}
    exec(function, scope)
    lookup = scope["official_languages"]

    printed = re.findall(
        r"^print\(official_languages\((.*?)\)\)\s*# .*?: (.*)$", example, re.M
    )
    assert printed, "README example prints nothing"
    for args, expected in printed:
        assert repr(lookup(*ast.literal_eval(f"({args},)"))) == expected

    assert lookup("Q1", "CH-TI") == ["it-CH"]
    assert lookup("Q1", "XX") == []
