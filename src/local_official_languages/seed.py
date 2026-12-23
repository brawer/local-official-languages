# SPDX-FileCopyrightText: 2026 Sascha Brawer <sascha@brawer.ch>
# SPDX-License-Identifier: MIT

"""Seed data/XX.yaml from Wikidata: the countries for 001, or municipalities.

For a country, only municipalities whose languages differ from the default of
their subdivision are written. Existing municipalities of the country get
replaced. For 001, see world.py.
"""

from __future__ import annotations

import argparse
import http.client
import json
import sys
import textwrap
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from local_official_languages import world
from local_official_languages.dataset import WORLD

ENDPOINT = "https://query.wikidata.org/sparql"
REPO_URL = "https://github.com/brawer/local-official-languages"
ENTITY_PREFIX = "http://www.wikidata.org/entity/"
MAX_ATTEMPTS = 4

# How many administrative levels to follow above municipalities.
MAX_LEVELS = 4


@dataclass(frozen=True)
class CountryConfig:
    # Wikidata classes for current and former municipalities.
    current_class: str
    former_class: str
    # Languages for municipality names, in addition to the official languages.
    label_languages: tuple[str, ...]
    # Regional language tags that we treat like a more general tag.
    tag_aliases: dict[str, str]


COUNTRIES = {
    "CH": CountryConfig(
        current_class="Q70208",
        former_class="Q685309",
        label_languages=("de", "fr", "it", "rm"),
        tag_aliases={"de-CH": "de", "fr-CH": "fr", "it-CH": "it"},
    ),
}


@dataclass
class Municipality:
    qid: str
    dissolved: bool = False
    labels: dict[str, str] = field(default_factory=dict)
    # (language tag, is preferred, has ended)
    claims: set[tuple[str, bool, bool]] = field(default_factory=set)

    def languages(self) -> set[str]:
        claims = self.claims
        # When a municipality got dissolved, its claims may have ended with it.
        if not self.dissolved:
            claims = {c for c in claims if not c[2]}
        preferred = {c for c in claims if c[1]}
        return {tag for tag, _, _ in preferred or claims}


def build_queries(config: CountryConfig) -> dict[str, str]:
    classes = f"wd:{config.current_class} wd:{config.former_class}"
    items = f"VALUES ?class {{ {classes} }} ?item p:P31/ps:P31 ?class."
    labels = ", ".join(f'"{x}"' for x in (*config.label_languages, "mul", "en"))
    return {
        "municipalities": f"""
            SELECT DISTINCT ?item ?class ?dissolved WHERE {{
              {items}
              OPTIONAL {{ ?item wdt:P576 ?dissolved. }}
            }}""",
        "labels": f"""
            SELECT DISTINCT ?item ?label WHERE {{
              {items}
              ?item rdfs:label ?label.
              FILTER(LANG(?label) IN ({labels}))
            }}""",
        "languages": f"""
            SELECT DISTINCT ?item ?language ?tag ?rank ?end WHERE {{
              {items}
              ?item p:P37 ?claim.
              ?claim ps:P37 ?language; wikibase:rank ?rank.
              FILTER(?rank != wikibase:DeprecatedRank)
              # Sign languages are left out; see TECHNICAL_DESIGN.md.
              FILTER NOT EXISTS {{ ?language wdt:P31/wdt:P279* wd:Q34228. }}
              OPTIONAL {{ ?language wdt:P305 ?tag. }}
              OPTIONAL {{ ?claim pq:P582 ?end. }}
            }}""",
        "parents": f"""
            SELECT DISTINCT ?item ?parent WHERE {{
              {items}
              ?item wdt:P131 ?parent.
            }}""",
    }


def fetch(query: str, user_agent: str) -> dict[str, Any]:
    request = urllib.request.Request(
        ENDPOINT,
        data=urllib.parse.urlencode({"query": query}).encode("utf-8"),
        headers={
            "Accept": "application/sparql-results+json",
            "User-Agent": user_agent,
        },
    )
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read())
        except (json.JSONDecodeError, http.client.IncompleteRead):
            # When a query times out, the server cuts off its response.
            if attempt == MAX_ATTEMPTS:
                raise
            delay = 5 * 2**attempt
            print(f"Incomplete response, retrying in {delay} s", file=sys.stderr)
            time.sleep(delay)
        except urllib.error.HTTPError as e:
            if attempt == MAX_ATTEMPTS or e.code not in (429, 502, 503, 504):
                raise
            retry_after = e.headers.get("Retry-After", "")
            delay = int(retry_after) if retry_after.isdigit() else 5 * 2**attempt
            print(f"HTTP {e.code}, retrying in {delay} s", file=sys.stderr)
            time.sleep(delay)
    raise AssertionError("unreachable")


def run_query(
    name: str, query: str, cache_dir: Path, user_agent: str, refresh: bool
) -> list[dict[str, Any]]:
    """Run a query, or take its result from the cache if the query is unchanged."""
    path = cache_dir / f"{name}.json"
    if not refresh and path.exists():
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached["query"] == query:
            return cached["result"]["results"]["bindings"]

    print(f"Querying Wikidata: {name}", file=sys.stderr)
    result = fetch(query, user_agent)
    cache_dir.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(".tmp")
    temp_path.write_text(
        json.dumps({"query": query, "result": result}, ensure_ascii=False),
        encoding="utf-8",
    )
    temp_path.replace(path)
    return result["results"]["bindings"]


def _qid(row: dict[str, Any], key: str) -> str | None:
    value = row.get(key, {}).get("value", "")
    # Wikidata's "unknown value" is not an entity.
    return value.removeprefix(ENTITY_PREFIX) if ENTITY_PREFIX in value else None


def _add_parents(parents: dict[str, set[str]], rows: list[dict[str, Any]]) -> None:
    for row in rows:
        if parent := _qid(row, "parent"):
            parents.setdefault(_qid(row, "item"), set()).add(parent)


def load_parents(
    rows: list[dict[str, Any]],
    known: set[str],
    run: Callable[[str, str], list[dict[str, Any]]],
) -> dict[str, set[str]]:
    """Find the areas above the municipalities, up to the known subdivisions.

    Wikidata times out when a single query does this for all levels.
    """
    parents: dict[str, set[str]] = {}
    _add_parents(parents, rows)
    visited = set(parents) | known
    for level in range(1, MAX_LEVELS + 1):
        frontier = set().union(*parents.values()) - visited
        if not frontier:
            break
        visited |= frontier
        items = " ".join(f"wd:{qid}" for qid in sorted(frontier))
        query = f"""
            SELECT DISTINCT ?item ?parent WHERE {{
              VALUES ?item {{ {items} }}
              ?item wdt:P131 ?parent.
            }}"""
        _add_parents(parents, run(f"parents-{level}", query))
    return parents


def load_municipalities(
    results: dict[str, list[dict[str, Any]]], config: CountryConfig
) -> dict[str, Municipality]:
    munis: dict[str, Municipality] = {}
    for row in results["municipalities"]:
        qid = _qid(row, "item")
        muni = munis.setdefault(qid, Municipality(qid))
        # Many former municipalities have no dissolution date in Wikidata.
        former = _qid(row, "class") == config.former_class
        muni.dissolved |= former or "dissolved" in row
    # Queries run at slightly different times, so ignore items we do not know.
    for row in results["labels"]:
        if muni := munis.get(_qid(row, "item")):
            muni.labels[row["label"]["xml:lang"]] = row["label"]["value"]
    for row in results["languages"]:
        muni, language = munis.get(_qid(row, "item")), _qid(row, "language")
        if muni and language:
            # lol-validate rejects the placeholder, so missing tags get noticed.
            tag = row["tag"]["value"] if "tag" in row else f"wd:{language}"
            tag = config.tag_aliases.get(tag, tag)
            preferred = row["rank"]["value"].endswith("PreferredRank")
            muni.claims.add((tag, preferred, "end" in row))
    return munis


def find_subdivisions(
    qid: str, parents: dict[str, set[str]], subdivisions: dict[str, Any]
) -> set[str]:
    """Follow P131 upwards, and return the closest subdivisions."""
    seen: set[str] = set()
    level = {qid}
    while level:
        if found := level & subdivisions.keys():
            return found
        seen |= level
        level = {p for q in level for p in parents.get(q, ())} - seen
    return set()


def _scalar(value: str) -> str:
    """Format a string for YAML, with quotes only if needed."""
    dumped = yaml.safe_dump(
        [value], default_flow_style=True, allow_unicode=True, width=float("inf")
    )
    return dumped.strip()[1:-1]


# Longer text gets written in YAML's folded block style, wrapped to this width.
LINE_WIDTH = 88


def _wrap(value: str) -> list[str]:
    return textwrap.wrap(
        value, width=LINE_WIDTH - 6, break_long_words=False, break_on_hyphens=False
    )


def _needs_folding(key: str, value: Any) -> bool:
    """Whether to fold a value; only plain one-line text folds back unchanged."""
    if not isinstance(value, str) or len(f"    {key}: {_scalar(value)}") <= LINE_WIDTH:
        return False
    plain = value == value.strip() and "  " not in value and value.isprintable()
    return plain and " ".join(_wrap(value)) == value


def format_municipalities(entries: list[dict[str, Any]]) -> str:
    return format_section("municipalities", entries)


def format_section(section: str, entries: list[dict[str, Any]]) -> str:
    if not entries:
        return f"{section}: []\n"
    blocks = []
    for entry in entries:
        lines = []
        for key, value in entry.items():
            if isinstance(value, list):
                text = "[" + ", ".join(_scalar(v) for v in value) + "]"
            elif isinstance(value, bool):
                text = str(value).lower()
            elif _needs_folding(key, value):
                text = ">-" + "".join(f"\n      {line}" for line in _wrap(value))
            else:
                text = _scalar(value)
            lines.append(f"{key}: {text}")
        blocks.append("  - " + "\n    ".join(lines) + "\n")
    return f"{section}:\n" + "\n".join(blocks)


def replace_municipalities(source: str, entries: list[dict[str, Any]]) -> str:
    """Replace the last section of the file, keeping everything else as it is."""
    head, separator, tail = source.partition("\nmunicipalities:")
    if not separator:
        return source.rstrip("\n") + "\n\n" + format_municipalities(entries)
    if any(line and line[0] not in " #-" for line in tail.splitlines()[1:]):
        raise ValueError("municipalities must be the last section of the file")
    return head + "\n" + format_municipalities(entries)


def seed(
    country: str,
    config: CountryConfig,
    data: dict[str, Any],
    results: dict[str, list[dict[str, Any]]],
    run: Callable[[str, str], list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Return the new list of municipalities, and print a report."""
    subdivisions = {
        s["wikidata_id"]: s
        for s in data.get("subdivisions") or []
        if s.get("country") == country
    }
    parents = load_parents(results["parents"], set(subdivisions), run)
    munis = load_municipalities(results, config)
    entries = []
    unplaced: list[Municipality] = []
    missing: dict[str, list[Municipality]] = {}
    totals: Counter[str] = Counter()
    exceptions: Counter[str] = Counter()

    def name_of(muni: Municipality, languages: list[str]) -> str:
        # Wikidata has labels in rm, but not in variants such as rm-sursilv.
        own = [x for tag in languages for x in (tag, tag.split("-")[0])]
        for lang in (*own, "mul", *config.label_languages, "en"):
            if lang in muni.labels:
                return muni.labels[lang]
        return muni.qid

    for muni in munis.values():
        found = find_subdivisions(muni.qid, parents, subdivisions)
        if len(found) != 1:
            unplaced.append(muni)
            continue
        subdivision = subdivisions[found.pop()]
        code, official = subdivision["code"], subdivision["languages"]
        totals[code] += 1
        languages = muni.languages()
        if not languages:
            missing.setdefault(code, []).append(muni)
            continue
        if languages == set(subdivision.get("child_default") or official):
            continue
        exceptions[code] += 1
        # Wikidata has no order, so use the order of the subdivision.
        ordered = [x for x in official if x in languages]
        ordered += sorted(languages - set(official))
        entries.append(
            {
                "wikidata_id": muni.qid,
                "name": name_of(muni, ordered),
                "country": country,
                "subdivision": code,
                "languages": ordered,
            }
        )

    print(f"{'':8}{'total':>8}{'listed':>8}{'no language':>13}")
    for code in sorted(totals):
        no_language = len(missing.get(code, ()))
        print(f"{code:8}{totals[code]:8}{exceptions[code]:8}{no_language:13}")

    multilingual = {s["code"]: s for s in subdivisions.values()}
    multilingual = {k: s for k, s in multilingual.items() if len(s["languages"]) > 1}
    report = [
        (f"No language, multilingual subdivision {code}", missing.get(code, []), s)
        for code, s in sorted(multilingual.items())
    ]
    report.append(("Not in exactly one known subdivision", unplaced, None))
    for title, group, subdivision in report:
        if not group:
            continue
        print(f"\n{title}:")
        preferred = subdivision["languages"] if subdivision else []
        for name, muni in sorted(
            ((name_of(m, preferred), m) for m in group), key=lambda x: (x[0], x[1].qid)
        ):
            print(f"  {muni.qid} {name}{' (dissolved)' if muni.dissolved else ''}")

    kept = [m for m in data.get("municipalities") or [] if m.get("country") != country]
    return sorted(
        kept + entries,
        key=lambda m: (
            m.get("country") or "",
            m.get("subdivision") or "",
            m["name"],
            m["wikidata_id"],
        ),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--contact",
        default="",
        help="Your e-mail address, sent to Wikidata in the User-Agent header "
        "as required by the Wikimedia bot policy. Required.",
    )
    parser.add_argument(
        "--region",
        choices=[WORLD, *sorted(COUNTRIES)],
        required=True,
        help=f"What to seed: {WORLD} for the countries, or a country code "
        "for its municipalities.",
    )
    parser.add_argument(
        "--cldr-ref",
        type=Path,
        default=Path("vendor/cldr-reference.json"),
        help="Path to vendored CLDR reference JSON, used when seeding 001.",
    )
    parser.add_argument(
        "--data",
        type=Path,
        default=Path("data"),
        help="Directory with the YAML source files; the file of the region "
        "gets modified.",
    )
    parser.add_argument(
        "--cache-dir",
        type=Path,
        default=Path("cache"),
        help="Directory for raw query results.",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Query Wikidata again, even if there are cached results.",
    )
    args = parser.parse_args()
    contact = args.contact.strip()
    if not contact or not contact.isprintable():
        parser.error("please pass your e-mail address with --contact")

    user_agent = f"LocalOfficialLanguagesBot/0.1 ({REPO_URL}; {contact})"
    cache_dir = args.cache_dir / args.region
    path = args.data / f"{args.region}.yaml"
    source = path.read_text(encoding="utf-8")
    data = yaml.safe_load(source)

    if args.region == WORLD:
        cldr_ref = json.loads(args.cldr_ref.read_text(encoding="utf-8"))
        rows = run_query("countries", world.QUERY, cache_dir, user_agent, args.refresh)
        countries = world.seed_world(data, rows, cldr_ref)
        path.write_text(
            source.split("\ncountries:", 1)[0]
            + "\n"
            + format_section("countries", countries),
            encoding="utf-8",
        )
        print(f"\nWrote {len(countries)} countries to {path}.")
        return

    config = COUNTRIES[args.region]

    def run(name: str, query: str) -> list[dict[str, Any]]:
        return run_query(name, query, cache_dir, user_agent, args.refresh)

    # Wikidata allows five parallel queries per client.
    queries = build_queries(config)
    with ThreadPoolExecutor(max_workers=len(queries)) as pool:
        results = dict(
            zip(queries, pool.map(run, queries, queries.values()), strict=True)
        )

    entries = seed(args.region, config, data, results, run)
    path.write_text(replace_municipalities(source, entries), encoding="utf-8")
    print(f"\nWrote {len(entries)} municipalities to {path}.")


if __name__ == "__main__":
    main()
