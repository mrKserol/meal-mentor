"""Local offline comparison. Run each provider in its own process from the repo root.

python -m scripts.benchmark_nutrition_v3 legacy
python -m scripts.benchmark_nutrition_v3 v3
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import resource
import statistics
import sys
import time
from collections import Counter

from app.infrastructure.nutrition.catalog_v3 import NutritionCatalogV3
from app.infrastructure.nutrition.csv_nutrition_provider import NutritionService

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
FIXTURES = ROOT / "tests/fixtures"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def peak_rss_bytes():
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if sys.platform == "darwin" else rss * 1024


def run(provider):
    baseline = peak_rss_bytes()
    start = time.perf_counter()
    if provider == "v3":
        catalog = NutritionCatalogV3(DATA / "nutrition_v3", semantic=False)
        files = list((DATA / "nutrition_v3").iterdir())
    else:
        legacy = NutritionService()
        files = [DATA / "nutrition.csv", DATA / "food_aliases.json"]
    index_ms = (time.perf_counter() - start) * 1000
    peak = peak_rss_bytes()

    master = read_csv(DATA / "nutrition_v3/nutrition_master.csv")
    grouped = {row["food_id"]: row["group_id"] for row in read_csv(DATA / "nutrition_v3/food_group_mapping.csv")}
    source_rows = {row["source_id"]: row for row in master}
    original = {}
    for row in read_csv(DATA / "nutrition.csv"):
        key = row["name"].casefold()
        original[key] = row[""] if key not in original else None

    suites = json.loads((FIXTURES / "nutrition_matching_cases_v3.json").read_text())
    independent = json.loads((FIXTURES / "nutrition_independent_v3.json").read_text())
    datasets = {}
    for name in ("regression", "heldout"):
        datasets[name] = [
            ({row["query"]: {"grams": 100, "state": row["input_state"]}}, row.get("context", ""), row["expected"])
            for row in suites[name]
        ]
    datasets["independent"] = [(row["input"], "", row) for row in independent]

    def query(ingredients, context):
        name, entry = next(iter(ingredients.items()))
        state = entry.get("state", "unknown") if isinstance(entry, dict) else "unknown"
        if provider == "v3":
            catalog._resolve_cached.cache_clear()
            started = time.perf_counter_ns()
            result = catalog.resolve(name, state, context)
            elapsed = time.perf_counter_ns() - started
            return result, elapsed
        started = time.perf_counter_ns()
        rows = legacy.search(ingredients)
        elapsed = time.perf_counter_ns() - started
        match = next(iter(rows[0].values()), {}) if rows else {}
        source = source_rows.get(original.get(str(match.get("match", "")).casefold()), {})
        fid = source.get("food_id")
        return {
            "group_id": grouped.get(fid), "food_id": fid, "state": source.get("state"),
            "matched": bool(match), "status": "exact" if match else "unresolved",
        }, elapsed

    results = {}
    for suite, cases in datasets.items():
        counts = Counter()
        timing = []
        mismatches = []
        for ingredients, context, expected in cases:
            result, elapsed = query(ingredients, context)
            timing.append(elapsed / 1e6)
            matched = result.get("matched", bool(result["food_id"]))
            counts["queries"] += 1
            counts["with_profile"] += matched
            counts["clarifications"] += result["status"] == "needs_clarification"
            fid = expected["food_id"]
            gid = expected.get("group_id", grouped.get(fid))
            if gid:
                counts["expected_group"] += 1
                counts["correct_group"] += result["group_id"] == gid
            elif "group_id" in expected:
                counts["false_group"] += result["group_id"] is not None
            if fid:
                counts["expected_profile"] += 1
                correct = (result["food_id"], result["state"]) == (fid, expected["state"])
                counts["correct_profile_and_state"] += correct
                counts["wrong_profile_when_expected"] += matched and not correct
            else:
                counts["expected_no_profile"] += 1
                counts["false_profile"] += matched
            if suite == "independent" and (
                result["group_id"] != gid
                or result["food_id"] != fid
                or result["state"] != expected["state"]
                or matched != bool(fid)
            ):
                mismatches.append({"query": next(iter(ingredients)), "actual": result, "expected": {
                    "group_id": gid, "food_id": fid, "state": expected["state"],
                }})
        results[suite] = {
            **counts,
            "p50_ms": round(statistics.median(timing), 3),
            "p95_ms": round(statistics.quantiles(timing, n=100, method="inclusive")[94], 3),
        }
        if mismatches:
            results[suite]["mismatches"] = mismatches

    print(json.dumps({
        "provider": provider, "index_ms": round(index_ms, 2),
        "bytes_on_disk": sum(path.stat().st_size for path in files),
        "peak_rss_after_load_bytes": peak,
        "peak_rss_growth_from_imports_bytes": peak - baseline,
        "results": results,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=("legacy", "v3"))
    run(parser.parse_args().provider)
