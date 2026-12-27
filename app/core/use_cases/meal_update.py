"""Edit saved meals using their stored source data for weight-only changes."""

from typing import Any

from sqlalchemy.orm import Session

from app.core.schemas import MacroTotals, MealAnalysisResult
from app.core.use_cases.catalog_nutrition import (
    MACROS,
    active_catalog,
    catalog_entries,
    catalog_specs,
    ingredient_parts,
    public_match,
    scaled_nutrients,
)
from app.core.use_cases.meal_analysis import build_meal_item_specs_from_ingredients
from app.core.use_cases.meal_item_edit import stored_item_nutrition
from app.db.repository import get_meal_by_id_for_user, replace_meal_items_for_user


def _edited_specs(ingredients, meal, db=None):
    saved = {item.item_name: item for item in meal.items}
    saved_by_id = {item.id: item for item in meal.items}
    pending = {}
    specs = {}
    for key, payload in ingredients.items():
        key = key.strip()
        entry, grams, state, choice = ingredient_parts(payload)
        name = entry.get("ingredient_name")
        name = name.strip() if isinstance(name, str) and name.strip() else key
        item_id = entry.get("meal_item_id")
        item = saved_by_id.get(item_id) if type(item_id) is int else saved.get(name)
        snapshot = item.nutrition_snapshot if item else None
        saved_context = snapshot.get("input_context") if snapshot else None
        requested_context = entry.get("nutrition_context")
        if (
            item is None
            or item.item_name != name
            or (item.ingredient_state or "unknown") != state
            or saved_context and requested_context in ("manual", "prepared_dish") and saved_context != requested_context
            or choice and (not snapshot or snapshot.get("food_id") != choice)
            or entry.get("rematch") is True
        ):
            pending[key] = payload
            continue
        nutrition, snapshot = stored_item_nutrition(item, grams)
        specs[key] = {
            "item_name": name,
            "estimated_weight_g": grams,
            "ingredient_state": item.ingredient_state,
            "nutrition": nutrition,
            "nutrition_snapshot": snapshot,
            "nutrition_match_name": item.nutrition_match_name,
            "name_translated": item.name_translated,
            "name_language": item.name_language,
        }
    if pending:
        catalog = active_catalog()
        if catalog:
            entries = catalog_entries(pending, catalog, db=db, user_id=meal.user_id)
            matches = catalog_specs(entries)
            for key, spec in zip(entries, matches):
                spec["nutrition_receipt"] = entries[key]["nutrition_receipt"]
                specs[key] = spec
        elif any(item.nutrition_snapshot and item.nutrition_snapshot.get("version") for item in meal.items):
            raise ValueError("Для нового сопоставления этого блюда включите каталог v3 или v4")
        else:
            matches = build_meal_item_specs_from_ingredients(pending)
            specs.update({spec["item_name"]: spec for spec in matches})
    return {key.strip(): specs[key.strip()] for key in ingredients if key.strip() in specs}


def preview_meal_composition(db, user_id, meal_id, ingredients):
    meal = get_meal_by_id_for_user(db, meal_id, user_id)
    if meal is None:
        return MealAnalysisResult(status="error", error="meal not found")
    try:
        specs = _edited_specs(ingredients, meal, db)
    except ValueError as exc:
        return MealAnalysisResult(status="error", error=str(exc))
    entries = {}
    inputs = {key.strip(): value for key, value in ingredients.items()}
    macro_rows = []
    for key, spec in specs.items():
        name = spec["item_name"]
        entry, _, _, choice = ingredient_parts(inputs[key])
        snapshot = spec["nutrition_snapshot"]
        grams = spec["estimated_weight_g"]
        state = spec["ingredient_state"] or "unknown"
        nutrients = scaled_nutrients(snapshot, grams) if grams is not None else None
        entries[key] = {
            **entry, "grams": grams, "state": state,
            "nutrition_match": public_match(snapshot, state, spec["name_translated"]), "nutrients": nutrients,
        }
        if name != key:
            entries[key]["ingredient_name"] = name
        if snapshot and snapshot.get("input_context"):
            entries[key]["nutrition_context"] = snapshot["input_context"]
        if spec.get("nutrition_receipt"):
            entries[key]["nutrition_receipt"] = spec["nutrition_receipt"]
        if choice and (not snapshot or snapshot.get("food_id") != choice):
            entries[key].pop("selected_food_id", None)
        if nutrients:
            macro_rows.append({key: nutrients[field]["value"] for key, field in MACROS.items()})
        else:
            nutrition = spec["nutrition"]
            macro_rows.append(dict(zip(MACROS, (nutrition.get(k) for k in ("calories", "protein_g", "fat_g", "carbs_g")))))
    totals = {
        key: sum(row[key] for row in macro_rows) if macro_rows and all(row[key] is not None for row in macro_rows) else None
        for key in MACROS
    }
    return MealAnalysisResult(
        status="success", ingredients=entries, nutrition=MacroTotals(**totals),
        nutrition_complete=all(value is not None for value in totals.values()),
    )


def update_meal_composition(
    db: Session,
    user_id: int,
    meal_id: int,
    ingredients: dict[str, Any],
    prediction: str | None = None,
    prediction_translated: str | None = None,
    prediction_language: str | None = None,
) -> dict[str, Any]:
    if not ingredients:
        return {"status": "error", "error": "ingredients required"}

    meal = get_meal_by_id_for_user(db, meal_id, user_id, lock=True)
    if not meal:
        return {"status": "error", "error": "meal not found"}
    try:
        specs = _edited_specs(ingredients, meal, db)
    except ValueError as exc:
        return {"status": "error", "error": str(exc)}
    if not specs:
        return {"status": "error", "error": "empty specs"}

    pred = prediction.strip() if isinstance(prediction, str) and prediction.strip() else None
    ok = replace_meal_items_for_user(
        db, meal_id, user_id, list(specs.values()), prediction=pred,
        prediction_translated=prediction_translated, prediction_language=prediction_language,
    )
    return {"status": "ok" if ok else "error", "error": "" if ok else "update failed"}
