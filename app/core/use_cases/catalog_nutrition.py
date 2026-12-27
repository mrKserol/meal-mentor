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
from app.infrastructure.nutrition.catalog_v4 import NutritionCatalogV4
from app.infrastructure.nutrition.catalog_v4_labels import labels
from app.infrastructure.nutrition.group_lookup import normalize
from app.infrastructure.nutrition.nutrition_v4_lookup import normalize as normalize_v4
from app.services.personal_foods import PREFIX, personal_snapshot

MACROS = {"calories": "calories", "proteins": "protein", "fats": "fat", "carbohydrates": "carbohydrate"}
STORED_KEYS = {
    "calories": "calories", "protein": "protein_g", "fat": "fat_g",
    "carbohydrate": "carbs_g", "sugars": "sugar_g", "folate": "folate_mcg",
}
_load_lock = Lock()
_catalogs = {}


def active_catalog() -> NutritionCatalogV3 | NutritionCatalogV4 | None:
    provider = os.getenv("NUTRITION_PROVIDER", "legacy").strip().lower()
    if provider == "legacy":
        return None
    if provider == "v3":
        catalog_type = NutritionCatalogV3
        path = REPO_ROOT / Path(os.getenv("NUTRITION_V3_PATH", str(DATA_DIR / "nutrition_v3")))
    elif provider == "v4":
        catalog_type = NutritionCatalogV4
        path = REPO_ROOT / Path(os.getenv("NUTRITION_V4_PATH", str(DATA_DIR / "nutrition_v4/nutrition_v4.csv")))
    else:
        raise ValueError(f"Unknown NUTRITION_PROVIDER {provider!r}")
    with _load_lock:
        catalogs = _catalogs.setdefault(provider, {})
        if path not in catalogs:
            catalogs[path] = catalog_type(path)
        return catalogs[path]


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


def _draft_match(catalog, name, state, choice, receipt, context):
    # The receipt binds the server's selection to the catalog version and
    # input fields. PWA drafts can move between workers without a fresh lookup.
    key = (
        [catalog.version, normalize_v4(name), state, context, choice]
        if catalog.provider == "v4" else [catalog.version, normalize(name), state, choice]
    )
    if isinstance(receipt, str) and len(receipt) <= 30000:
        try:
            claims = jwt.decode(receipt, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM], audience="nutrition-draft")
            if claims.get("type") == "nutrition_match" and claims.get("key") == key:
                return claims["match"], receipt
        except JWTError:
            pass
    if catalog.provider == "v4":
        match = catalog.select_match(name, state, choice=choice, context=context)
    else:
        match = catalog.select_match(name, state, choice=choice)
    if choice != match["food_id"]:
        key[-1] = None
    elif match.get("selection_name"):
        key[1:3] = [normalize_v4(match["selection_name"]), match["selection_state"]]
    token = jwt.encode(
        {
            "aud": "nutrition-draft", "type": "nutrition_match", "key": key, "match": match,
            "exp": datetime.now(timezone.utc) + timedelta(days=7),
        },
        JWT_SECRET_KEY, algorithm=JWT_ALGORITHM,
    )
    return match, token


def catalog_entries(ingredients, catalog, *, context=None, db=None, user_id=None):
    entries = {}
    for key, payload in ingredients.items():
        key = key.strip()
        if not key:
            continue
        item, grams, state, choice = ingredient_parts(payload)
        name = item.get("ingredient_name") if catalog.provider == "v4" else None
        name = name.strip() if isinstance(name, str) and name.strip() else key
        match_context = context or ("prepared_dish" if item.get("nutrition_context") == "prepared_dish" else "manual")
        if catalog.provider == "v4" and choice and choice.startswith(PREFIX):
            snapshot = personal_snapshot(db, user_id, choice, catalog.fields, name, state, match_context)
            match, receipt = snapshot, None
        else:
            match, receipt = _draft_match(catalog, name, state, choice, item.get("nutrition_receipt"), match_context)
            snapshot = catalog.snapshot(match)
        name = match.get("selection_name", name)
        state = match.get("selection_state", state)
        nutrients = scaled_nutrients(snapshot, grams) if grams is not None else None
        entries[key] = {
            **{k: item[k] for k in ("name_translated", "name_language") if isinstance(item.get(k), str)},
            "grams": grams, "state": state,
            **({"ingredient_name": name} if name != key else {}),
            **({"nutrition_context": match_context} if catalog.provider == "v4" else {}),
            **({"selected_food_id": choice} if choice and snapshot["food_id"] == choice else {}),
            "nutrition_match": public_match(snapshot, state, item.get("name_translated")),
            "nutrition_receipt": receipt,
            **({"rematch": True} if item.get("rematch") is True else {}),
            "nutrients": nutrients or catalog.empty_nutrients,
            "_snapshot": snapshot,
        }
    return entries


def public_match(snapshot, state=None, name_translated=None):
    if not snapshot or snapshot.get("kind") == "legacy":
        return None
    result = {key: value for key, value in snapshot.items() if key not in {"per_100g", "unconfirmed_zero_nutrients"}}
    if str(snapshot.get("version", "")).startswith("v4:") and snapshot.get("profile"):
        requested = state if state not in (None, "unknown") else snapshot.get("requested_state")
        name, basis = labels(snapshot.get("food_key"), requested, snapshot.get("source_state"),
                             snapshot["profile"]["name_ru"], snapshot["status"], name_translated)
        result.setdefault("display_name_ru", name)
        result.setdefault("estimate_basis_ru", basis)
    return result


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
            "item_name": entry.get("ingredient_name", name),
            "estimated_weight_g": entry["grams"],
            "ingredient_state": entry["state"],
            "name_translated": (
                entry["nutrition_match"].get("display_name_ru") if entry["nutrition_match"].get("selection_name")
                else entry.get("name_translated")
            ),
            "name_language": entry.get("name_language"),
            "nutrition_match_name": entry["_snapshot"].get("source_name"),
            "nutrition_snapshot": entry["_snapshot"],
            "nutrition": nutrition_projection(entry["nutrients"]),
        }
        for name, entry in entries.items()
    ]
