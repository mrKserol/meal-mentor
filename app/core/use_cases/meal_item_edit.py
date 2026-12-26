"""Weight changes use saved nutrition and never search for another product."""

from typing import Any

from sqlalchemy.orm import Session

from app.core.use_cases.catalog_nutrition import nutrition_projection, scaled_nutrients
from app.db.nutrition_columns import INTEGER_NUTRITION_KEYS, MEAL_ITEM_NUTRITION_KEYS
from app.db.repository import get_meal_by_id_for_user, get_user_by_telegram_id, update_meal_item_weight


def stored_item_nutrition(item, grams):
    """Return compatibility columns and the immutable anchor for a stored item."""
    snapshot = item.nutrition_snapshot
    if snapshot and snapshot.get("kind") != "legacy":
        scaled = scaled_nutrients(snapshot, grams) if grams is not None else None
        return nutrition_projection(scaled or {}), snapshot

    nutrition = {
        key: getattr(item.nutrition, key)
        for key in MEAL_ITEM_NUTRITION_KEYS if item.nutrition and getattr(item.nutrition, key) is not None
    }
    if grams == item.estimated_weight_g:
        return nutrition, snapshot
    if not snapshot:
        # A historical zero may have been produced by the legacy lookup for
        # missing data; require a recorded match and positive energy as evidence.
        if not item.estimated_weight_g or not item.nutrition_match_name or not nutrition.get("calories"):
            raise ValueError("Уточните продукт перед изменением веса")
        snapshot = {"kind": "legacy", "grams": item.estimated_weight_g, "nutrition": nutrition}
    if grams is None:
        return {}, snapshot
    factor = grams / snapshot["grams"]
    values = {key: value * factor for key, value in snapshot["nutrition"].items()}
    return {key: round(value) if key in INTEGER_NUTRITION_KEYS else value for key, value in values.items()}, snapshot


def recalculate_meal_item_weight(
    db: Session,
    telegram_id: int,
    meal_id: int,
    item_id: int,
    new_weight_g: int,
) -> dict[str, Any]:
    user = get_user_by_telegram_id(db, telegram_id)
    if not user:
        return {"status": "error", "error": "user not found"}
    meal = get_meal_by_id_for_user(db, meal_id, user.id, lock=True)
    if not meal:
        return {"status": "error", "error": "meal not found"}
    item = next((i for i in meal.items if i.id == item_id), None)
    if not item:
        return {"status": "error", "error": "item not found"}
    try:
        nutrition, snapshot = stored_item_nutrition(item, new_weight_g)
    except ValueError as exc:
        return {"status": "error", "error": str(exc)}
    ok = update_meal_item_weight(
        db, meal_id, user.id, item_id, new_weight_g, nutrition=nutrition, nutrition_snapshot=snapshot,
    )
    return {
        "status": "ok" if ok else "error",
        "nutrition": nutrition or None,
        "nutrients": scaled_nutrients(snapshot, new_weight_g),
    }
