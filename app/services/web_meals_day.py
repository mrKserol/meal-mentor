"""Сериализация приёмов за выбранный календарный день (веб / JWT)."""

from __future__ import annotations

from app.core.use_cases.catalog_nutrition import public_match, scaled_nutrients
from app.db.models import Meal, User
from app.schemas.auth import WebMealDayItemLine, WebMealDayRow
from app.services.diary_snapshot import (
    _absolute_public_url,
    _meal_naive_dt,
    _meal_type_label,
    _resolve_tz,
    _sum_meal_nutrition,
    _utc_naive_to_local,
)
from app.services.meal_serialization import meal_composition_line


def build_web_meal_day_row(meal: Meal, user: User) -> WebMealDayRow:
    tz = _resolve_tz(user)
    local = _utc_naive_to_local(_meal_naive_dt(meal), tz)
    tot = _sum_meal_nutrition(meal)
    sugar_g = 0
    sodium_mg = 0
    saturated_fat_g = 0.0
    lines: list[WebMealDayItemLine] = []
    has_catalog_items = False
    fields = {"calories": "calories", "protein_g": "protein", "fat_g": "fat", "carbs_g": "carbohydrate", "fiber_g": "fiber"}
    for it in meal.items:
        n = it.nutrition
        if n is not None:
            sugar_g += int(n.sugar_g or 0)
            sodium_mg += int(n.sodium_mg or 0)
            saturated_fat_g += float(n.saturated_fat_g or 0)
        match = public_match(it.nutrition_snapshot, it.ingredient_state, it.name_translated)
        has_catalog_items |= match is not None
        nutrients = scaled_nutrients(it.nutrition_snapshot, it.estimated_weight_g) if it.estimated_weight_g is not None else None
        values = {
            column: nutrients[key]["value"] if nutrients else (getattr(n, column) if n else None)
            for column, key in fields.items()
        }
        profile = (match or {}).get("profile")
        display_name = (
            profile["name_en"] if user.language == "en" else match.get("display_name_ru") or profile["name_ru"] or profile["name_en"]
        ) if profile else it.name_translated or it.item_name
        lines.append(
            WebMealDayItemLine(
                id=it.id,
                item_name=it.item_name,
                name_translated=it.name_translated,
                name_language=it.name_language,
                display_name=display_name,
                ingredient_state=it.ingredient_state,
                estimated_weight_g=it.estimated_weight_g,
                nutrition_match=match,
                nutrients=nutrients,
                **values,
            )
        )
    display_prediction = meal.prediction_translated or meal.prediction
    macro_columns = ("calories", "protein_g", "fat_g", "carbs_g")
    complete = None
    if has_catalog_items:
        complete = all(getattr(line, key) is not None for line in lines for key in macro_columns)
        for key in macro_columns:
            tot[key] = sum(getattr(line, key) or 0 for line in lines)
    return WebMealDayRow(
        id=meal.id,
        prediction=meal.prediction,
        prediction_translated=meal.prediction_translated,
        prediction_language=meal.prediction_language,
        display_prediction=display_prediction,
        user_text=meal.user_text,
        time_local=local.strftime("%H:%M"),
        date_local=local.strftime("%Y-%m-%d"),
        meal_type=meal.meal_type,
        meal_type_label=_meal_type_label(meal.meal_type),
        composition=meal_composition_line(meal),
        calories=tot["calories"],
        nutrition_complete=complete,
        protein_g=tot["protein_g"],
        fat_g=tot["fat_g"],
        carbs_g=tot["carbs_g"],
        fiber_g=float(tot["fiber_g"]),
        sugar_g=sugar_g,
        sodium_mg=sodium_mg,
        saturated_fat_g=round(saturated_fat_g, 2),
        water_g=float(tot.get("water_g", 0) or 0),
        meal_photo_large=meal.meal_photo_large,
        meal_photo_thumb=meal.meal_photo_thumb,
        meal_photo_large_url=_absolute_public_url(meal.meal_photo_large),
        meal_photo_thumb_url=_absolute_public_url(meal.meal_photo_thumb),
        items=lines,
    )
