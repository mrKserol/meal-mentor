from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db.models import AdditiveIntake, Base, Meal, MealItem, MealItemNutrition, User
from app.services.diary_snapshot import build_diary_snapshot


def test_diary_daily_metrics_use_local_dates_and_saved_meals_and_additives():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    tz = ZoneInfo("Asia/Yekaterinburg")
    today = datetime.now(tz).date()
    yesterday = today - timedelta(days=1)
    old_day = today - timedelta(days=12)
    def utc(day):
        return datetime.combine(day, datetime.min.time(), tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
    with Session(engine) as db:
        user = User(email="diary-metrics@example.test", timezone="Asia/Yekaterinburg")
        other = User(email="other@example.test", timezone="Asia/Yekaterinburg")
        db.add_all([user, other]); db.flush()
        for owner, day, nutrients in [(user, today, dict(calories=450, protein_g=20, fat_g=15, carbs_g=30, fiber_g=4.5, sugar_g=7, sodium_mg=200, saturated_fat_g=2.2)), (user, yesterday, dict(calories=200, fiber_g=0)), (user, old_day, dict(calories=300, fiber_g=8)), (other, today, dict(calories=999, fiber_g=99))]:
            db.add(Meal(user_id=owner.id, meal_datetime=utc(day), meal_type="lunch", items=[MealItem(item_name="fixture", nutrition=MealItemNutrition(**nutrients))]))
        db.add(AdditiveIntake(user_id=user.id, additive_name_snapshot="fixture", intake_datetime=utc(today), servings_count=1, calories=50, protein_g=3, fat_g=2, carbs_g=1, fiber_g=1.5, sugar_g=2, sodium_mg=100, saturated_fat_g=0.8))
        db.commit()
        snapshot = build_diary_snapshot(db, user).model_dump()
        week = {d["date"]: d for d in snapshot["week"]["days"]}
        month = {d["date"]: d for d in snapshot["month"]["days"]}
        assert week[today]["calories"] == 500
        totals = week[today]["nutrients"]
        assert totals == {"calories": 500, "protein_g": 23, "fat_g": 17, "carbs_g": 31, "fiber_g": 6, "sugar_g": 9, "salt_g": 0.762, "saturated_fat_g": 3}
        assert week[yesterday]["nutrients"]["fiber_g"] == 0
        assert "protein_g" not in week[yesterday]["nutrients"]
        assert week[today - timedelta(days=2)]["nutrients"] == {}
        assert month[old_day]["nutrients"]["fiber_g"] == 8
        assert month[today]["nutrients"] == totals
        assert snapshot["week"]["avg_calories"] == 350
        assert snapshot["week"]["avg_fiber_g"] == 3
        assert snapshot["month"]["avg_fiber_g"] == 4.7
    engine.dispose()


def test_diary_recorded_days_cover_old_zero_and_incomplete_entries_without_other_users():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    tz = ZoneInfo("Asia/Yekaterinburg")
    today = datetime.now(tz).date()
    old_day = today - timedelta(days=180)
    water_day = today - timedelta(days=12)
    def utc(day):
        return datetime.combine(day, datetime.min.time(), tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
    with Session(engine) as db:
        user = User(email="diary-recorded-days@example.test", timezone=tz.key)
        other = User(email="diary-other@example.test", timezone=tz.key)
        db.add_all([user, other]); db.flush()
        assert build_diary_snapshot(db, user).model_dump().get("recorded_days") == []
        for owner, day in [(user, old_day), (user, today), (other, today - timedelta(days=200))]:
            db.add(Meal(user_id=owner.id, meal_datetime=utc(day), meal_type="lunch"))
        db.add(AdditiveIntake(user_id=user.id, additive_name_snapshot="Water", intake_datetime=utc(water_day), servings_count=1, calories=0, water_g=200))
        db.add(AdditiveIntake(user_id=user.id, additive_name_snapshot="fixture", intake_datetime=utc(today), servings_count=1, calories=0))
        db.commit()
        assert build_diary_snapshot(db, user).model_dump()["recorded_days"] == [old_day, water_day, today]
    engine.dispose()
