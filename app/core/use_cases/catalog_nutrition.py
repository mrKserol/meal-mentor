"""Catalog-backed ingredient preparation, snapshots and nutrition projections."""
from __future__ import annotations

import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from jose import JWTError, jwt

from app.core.config import DATA_DIR, JWT_ALGORITHM, JWT_SECRET_KEY, REPO_ROOT
from app.db.nutrition_columns import INTEGER_NUTRITION_KEYS
from app.infrastructure.nutrition.catalog_v3 import NutritionCatalogV3, nutrient_unit, scaled_nutrients
from app.infrastructure.nutrition.group_lookup import normalize

MACROS = {"calories": "calories", "proteins": "protein", "fats": "fat", "carbohydrates": "carbohydrate"}
STORED_KEYS = {
    "calories": "calories", "protein": "protein_g", "fat": "fat_g",
    "carbohydrate": "carbs_g", "sugars": "sugar_g", "folate": "folate_mcg",
}
_load_lock = Lock()
_catalogs = {}


def active_catalog() -> NutritionCatalogV3 | None:
    provider = os.getenv("NUTRITION_PROVIDER", "legacy").strip().lower()
    if provider == "legacy":
        return None
    if provider != "v3":
        raise ValueError(f"Unknown NUTRITION_PROVIDER {provider!r}")
    path = REPO_ROOT / Path(os.getenv("NUTRITION_V3_PATH", str(DATA_DIR / "nutrition_v3")))
    with _load_lock:
        if path not in _catalogs:
            _catalogs[path] = NutritionCatalogV3(path)
        return _catalogs[path]


def ingredient_parts(payload):
    item = payload if isinstance(payload, dict) else {"grams": payload}
    try:
        grams = float(item.get("grams", item.get("weight")))
    except (TypeError, ValueError, OverflowError):
        grams = None
    if grams is not None and (not math.isfinite(grams) or not 0 < grams <= 50000):
        grams = None
    state = item.get("state") or "unknown"
    state = state.strip().casefold() if isinstance(state, str) else "unknown"
    choice = item.get("selected_food_id")
    return item, (max(1, round(grams)) if grams is not None else None), state, choice if isinstance(choice, str) else None


def _draft_match(catalog, name, state, choice, receipt):
    # The receipt binds the server's selection to the catalog version and
    # input fields. PWA drafts can move between workers without a fresh lookup.
    key = [catalog.version, normalize(name), state, choice]
    if isinstance(receipt, str) and len(receipt) <= 30000:
        try:
            claims = jwt.decode(receipt, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM], audience="nutrition-draft")
            if claims.get("type") == "nutrition_match" and claims.get("key") == key:
                return claims["match"], receipt
        except JWTError:
            pass
    match = catalog.select_match(name, state, choice=choice)
    if choice != match["food_id"]:
        key[-1] = None
    token = jwt.encode(
        {
            "aud": "nutrition-draft", "type": "nutrition_match", "key": key, "match": match,
            "exp": datetime.now(timezone.utc) + timedelta(days=7),
        },
        JWT_SECRET_KEY, algorithm=JWT_ALGORITHM,
    )
    return match, token


def catalog_entries(ingredients, catalog):
    entries = {}
    for key, payload in ingredients.items():
        name = key.strip()
        if not name:
            continue
        item, grams, state, choice = ingredient_parts(payload)
        match, receipt = _draft_match(catalog, name, state, choice, item.get("nutrition_receipt"))
        snapshot = catalog.snapshot(match)
        nutrients = scaled_nutrients(snapshot, grams) if grams is not None else None
        entries[name] = {
            **{k: item[k] for k in ("name_translated", "name_language") if isinstance(item.get(k), str)},
            "grams": grams, "state": state,
            **({"selected_food_id": choice} if choice and snapshot["food_id"] == choice else {}),
            "nutrition_match": public_match(snapshot),
            "nutrition_receipt": receipt,
            **({"rematch": True} if item.get("rematch") is True else {}),
            "nutrients": nutrients or catalog.empty_nutrients,
            "_snapshot": snapshot,
        }
    return entries


def public_match(snapshot):
    if not snapshot or snapshot.get("kind") == "legacy":
        return None
    return {key: value for key, value in snapshot.items() if key not in {"per_100g", "unconfirmed_zero_nutrients"}}


def aggregate_entries(entries):
    totals = {}
    for field in next(iter(entries.values()), {}).get("nutrients", {}):
        values = [entry["nutrients"][field] for entry in entries.values()]
        unit = nutrient_unit(field)
        totals[field] = (
            math.fsum(cell["value"] for cell in values)
            if all(cell["unit"] == unit and cell["value"] is not None for cell in values)
            else None
        )
    complete = bool(entries) and all(totals.get(field) is not None for field in MACROS.values())
    macros = {key: totals.get(field) for key, field in MACROS.items()}
    return macros, totals, complete


def nutrition_projection(nutrients):
    """Compatibility columns used by legacy consumers, derived from the exact snapshot."""
    output = {}
    for field, cell in nutrients.items():
        unit = nutrient_unit(field)
        if cell["unit"] != unit:
            continue
        key = STORED_KEYS.get(field, f"{field}_{unit.lower()}")
        value = cell["value"]
        if value is not None:
            output[key] = round(value) if key in INTEGER_NUTRITION_KEYS else value
    return output


def catalog_specs(entries):
    return [
        {
            "item_name": name,
            "estimated_weight_g": entry["grams"],
            "ingredient_state": entry["state"],
            "name_translated": entry.get("name_translated"),
            "name_language": entry.get("name_language"),
            "nutrition_match_name": entry["_snapshot"].get("source_name"),
            "nutrition_snapshot": entry["_snapshot"],
            "nutrition": nutrition_projection(entry["nutrients"]),
        }
        for name, entry in entries.items()
    ]
