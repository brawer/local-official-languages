# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Runs the lookups in tests/lookup-cases.txt, which the tools and Rust share."""

from __future__ import annotations

import doctest
from pathlib import Path

import pytest

import local_official_languages
from local_official_languages import DATASET_VERSION, official_languages

CASES = Path(__file__).resolve().parents[2] / "tests" / "lookup-cases.txt"


def _cases() -> list[tuple[list[str], tuple[str, ...]]]:
    cases = []
    for line in CASES.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            chain, expected = line.split("->")
            cases.append((chain.split(), tuple(expected.split())))
    return cases


@pytest.mark.parametrize("chain, expected", _cases())
def test_shared_cases(chain, expected):
    assert official_languages(chain) == expected


def test_integer_ids():
    assert official_languages([1034, "CH-BE", "CH"]) == ("de-CH", "fr-CH")
    assert official_languages(iter([7525, 15966495, "RU"])) == ("ru-RU",)


def test_lowercase_codes():
    assert official_languages(["ch-be", "ch"]) == ("de-CH", "fr-CH")


def test_qatar_is_not_a_wikidata_id():
    assert official_languages(["QA"]) == ("ar-QA",)


@pytest.mark.parametrize("code", ["Q", "Q0", "Q01034", "Q1034x", "Q١٠٣٤"])
def test_strings_that_are_not_wikidata_ids(code):
    assert official_languages([code]) == ()


def test_subclasses_of_str_and_int():
    class Code(str):
        pass

    class Id(int):
        pass

    assert official_languages([Id(1034), Code("CH-BE")]) == ("de-CH", "fr-CH")
    assert official_languages([Code("Q1034")]) == ("de-CH", "fr-CH")


def test_empty_chain():
    assert official_languages([]) == ()


@pytest.mark.parametrize("bad", [None, 1.5, True, b"CH"])
def test_rejects_other_types(bad):
    with pytest.raises(TypeError):
        official_languages([bad])


def test_dataset_version():
    assert DATASET_VERSION == local_official_languages.__version__ != ""


def test_docs():
    failures, tried = doctest.testmod(local_official_languages)
    assert tried > 5 and failures == 0
