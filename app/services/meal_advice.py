"""Read-only, per-preview advice. No model calls, profile measurements or cached advice."""

from datetime import datetime, time, timedelta, timezone
from math import isfinite
import logging

from app.db.models import Meal
from app.db.repository import list_meals_for_user_local_date
from app.services.additive_totals import list_additive_intakes_for_range, primary_macros_from_intakes
from app.services.nutrition_targets import get_nutrition_target_for_range
from app.services.user_timezone import parse_meal_local_datetime_iso, resolve_tz, utc_naive_to_local
from app.services.web_meals_day import build_web_meal_day_row

logger = logging.getLogger(__name__)
MACROS = {"calories": "calories", "protein_g": "proteins", "fat_g": "fats", "carbs_g": "carbohydrates"}
NAMES = {"protein_g": "белка", "fat_g": "жиров", "carbs_g": "углеводов", "fiber_g": "клетчатки"}


def known(value):
    return type(value) in (float, int) and isfinite(value) and value >= 0


def _meal_time(db, user, meal_id, local_datetime, shift_days):
    instant = datetime.utcnow()
    if meal_id is not None:
        instant = db.query(Meal.meal_datetime).filter_by(id=meal_id, user_id=user.id).scalar()
        if instant is None:
            return None
    if shift_days is not None:
        if meal_id is None or local_datetime is not None or shift_days not in (-1, 1):
            return None
        # Same UTC shift as shift_meal_date_for_user, including across DST.
        instant += timedelta(days=shift_days)
    if local_datetime is not None:
        instant = parse_meal_local_datetime_iso(user, local_datetime)
    return instant


def _day_totals(db, user, day, tz, start, end, exclude):
    rows = list_additive_intakes_for_range(db, user.id, start, end)
    # Dedicated water entries have no macro columns. Missing values on other intakes
    # must not silently turn into measured zeros.
    rows = [
        r
        for r in rows
        if not (
            r.additive_id is None
            and r.additive_name_snapshot == "Water"
            and r.water_g
            and all(getattr(r, k) is None for k in MACROS)
        )
    ]
    if any(not known(getattr(r, k)) for r in rows for k in MACROS):
        return None
    sums = primary_macros_from_intakes(rows)
    sums["calories"] = round(sums["calories"])
    fiber_known = all(known(r.fiber_g) for r in rows)
    for meal in list_meals_for_user_local_date(db, user.id, day, tz):
        if meal.id == exclude:
            continue
        row = build_web_meal_day_row(meal, user)
        # Old unmatched rows could have all-zero compatibility columns.
        if any(
            not item.nutrition_snapshot
            and not item.nutrition_match_name
            and item.nutrition
            and item.nutrition.calories == 0
            and item.item_name.strip().casefold() not in ("water", "вода")
            for item in meal.items
        ):
            return None
        if not row.items or any(not known(getattr(i, k)) for i in row.items for k in MACROS):
            return None
        for key in MACROS:
            sums[key] += getattr(row, key)
        fiber_known &= all(known(i.fiber_g) for i in row.items)
        sums["fiber_g"] += row.fiber_g
    if not fiber_known:
        sums["fiber_g"] = None
    return sums


def _highlight(target, prior, portion, observation):
    # Only mention a nutrient actually calculated for this dish and the whole day.
    gaps = {}
    for key in NAMES:
        goal = getattr(target, "target_" + key)
        if not goal or goal <= 0 or not known(prior[key]) or not known(portion[key]) or portion[key] < 1:
            continue
        gap = goal - prior[key] - portion[key]
        if gap >= 1:
            gaps[key] = gap / goal
    if not gaps:
        return ""
    preferred = (
        {"protein": "protein_g", "fiber": "fiber_g"}.get(observation)
        if isinstance(observation, str)
        else None
    )
    key = preferred if preferred in gaps else max(gaps, key=gaps.get)
    return f" и {round(portion[key])} г {NAMES[key]}"


def build(db, user, payload, *, local_datetime=None, meal_id=None, shift_days=None, observation=None):
    if payload.get("status") != "success":
        return None
    when = _meal_time(db, user, meal_id, local_datetime, shift_days)
    if when is None:
        return None
    tz = resolve_tz(user)
    day = utc_naive_to_local(when, tz).date()

    def advice(code, text):
        return {"code": code, "text": text, "local_date": day.isoformat()}

    macros = payload.get("nutrition") or {}
    portion = {k: macros.get(v) for k, v in MACROS.items()}
    if (
        not payload.get("ingredients")
        or payload.get("nutrition_complete") is not True
        or not all(map(known, portion.values()))
    ):
        return advice("clarify", "Расчёт пока неполный. Уточните состав и вес ингредиентов.")
    if portion["calories"] == 0:
        return advice("zero", "По расчёту этот приём пищи добавит 0 ккал к итогу дня.")
    start_local = datetime.combine(day, time.min, tzinfo=tz)
    start = start_local.astimezone(timezone.utc).replace(tzinfo=None)
    end = (start_local + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)
    target = get_nutrition_target_for_range(
        db, user_id=user.id, range_start=start, range_end=end, require_unique=True
    )
    if not target or not known(target.target_calories) or not target.target_calories:
        return advice("no_target", "Дневная цель на эту дату не определена. Ориентируйтесь на расчёт блюда.")
    prior = _day_totals(db, user, day, tz, start, end, meal_id)
    if prior is None:
        return advice(
            "partial_day", "В дневнике за этот день есть неполные записи. Уточните их для расчёта остатка."
        )
    portion["fiber_g"] = (payload.get("nutrition_full") or {}).get("fiber")
    remaining = round(target.target_calories - prior["calories"] - portion["calories"])
    stamp = day.strftime("%d.%m.%Y")
    if remaining < 0:
        return advice(
            "above", f"С этим блюдом итог за {stamp} будет примерно на {-remaining} ккал выше дневной цели."
        )
    if remaining == 0:
        return advice("reached", f"С этим блюдом итог за {stamp} примерно совпадёт с дневной целью.")
    detail = _highlight(target, prior, portion, observation)
    kcal = f"около {round(portion['calories'])}" if portion["calories"] >= 1 else "менее 1"
    return advice(
        "remaining", f"В блюде {kcal} ккал{detail}. До цели за {stamp} останется примерно {remaining} ккал."
    )


def attach(db, user, payload, request, meal_id=None):
    if payload.get("status") != "success":
        return payload
    try:
        payload["meal_advice"] = build(
            db,
            user,
            payload,
            local_datetime=request.meal_local_datetime,
            meal_id=meal_id,
            shift_days=request.shift_days,
            observation=request.meal_observation,
        )
    except Exception as exc:
        # Never log SQL parameters, user details or ingredient text.
        logger.warning("Meal advice unavailable (%s)", type(exc).__name__)
        payload["meal_advice"] = None
    return payload
