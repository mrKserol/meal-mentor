from datetime import datetime, timedelta
from types import SimpleNamespace
import json
from unittest.mock import Mock

import pytest

from app.db.models import (
    User,
    Meal,
    MealItem,
    MealItemNutrition,
    NutritionTarget,
    AdditiveIntake,
    FeatureUsage,
)
from app.infrastructure.ai.openai_food_client import OpenAIVisionService
from app.services import meal_advice

pytest_plugins = ["test_curator_access"]
BASE = "/users/me/meals"
DAY = datetime(2024, 3, 10, 5)  # midnight in New York on the 23-hour DST day


def target(kcal=2000, **kw):
    return NutritionTarget(
        user_id=3,
        created_at=kw.pop("created_at", DAY - timedelta(days=1)),
        target_calories=kcal,
        bmr_kcal=1400,
        tdee_kcal=2000,
        target_fat_g=70,
        target_carbs_g=250,
        target_protein_g=100,
        target_fiber_g=30,
        **kw,
    )


def meal(kcal, when=DAY, uid=3):
    return Meal(
        user_id=uid,
        meal_datetime=when,
        items=[
            MealItem(
                item_name="test",
                estimated_weight_g=100,
                nutrition=MealItemNutrition(calories=kcal, protein_g=10, fat_g=5, carbs_g=25, fiber_g=1),
            )
        ],
    )


def draft(kcal=500):
    return dict(
        status="success",
        ingredients={"test": {"grams": 100}},
        nutrition_complete=True,
        nutrition={"calories": kcal, "proteins": 20, "fats": 15, "carbohydrates": 40},
        nutrition_full={"fiber": 4},
    )


@pytest.fixture
def diary(api, monkeypatch):
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    call, session, _ = api
    with session() as db:
        db.get(User, 3).timezone = "America/New_York"
        db.add_all(
            [
                target(is_active=False, updated_at=DAY + timedelta(hours=23) - timedelta(seconds=1)),
                target(2500, created_at=DAY + timedelta(hours=23)),
                meal(1000),
                meal(400, DAY + timedelta(hours=22)),
                meal(900, DAY - timedelta(seconds=1)),
                meal(300, DAY + timedelta(hours=23)),
                meal(999, uid=4),
                AdditiveIntake(
                    user_id=3,
                    additive_name_snapshot="drink",
                    intake_datetime=DAY,
                    calories=100,
                    protein_g=20,
                    fat_g=0,
                    carbs_g=5,
                ),
                AdditiveIntake(user_id=3, additive_name_snapshot="Water", intake_datetime=DAY, water_g=200),
            ]
        )
        db.commit()
    return call, session


def test_history_dst_edit_shift_and_ownership(diary):
    call, session = diary
    with session() as db:
        user = db.get(User, 3)
        row = db.query(Meal).filter_by(user_id=3, meal_datetime=DAY + timedelta(hours=22)).one()
        for hour in ("00:01", "23:59"):
            result = meal_advice.build(db, user, draft(), local_datetime="2024-03-10T" + hour)
            assert result["local_date"] == "2024-03-10" and result["code"] == "reached"
        result = meal_advice.build(db, user, draft(), meal_id=row.id)
        assert "400 ккал" in result["text"] and result["local_date"] == "2024-03-10"
        result = meal_advice.build(db, user, draft(), meal_id=row.id, shift_days=1)
        assert result["local_date"] == "2024-03-11" and "1700 ккал" in result["text"]
        assert meal_advice.build(db, user, draft(700), local_datetime="2024-03-10T21:30")["code"] == "above"
        assert meal_advice.build(db, user, draft(), local_datetime="2023-01-01T10:00")["code"] == "no_target"
        assert (
            meal_advice.build(db, user, draft(), local_datetime="2024-11-03T23:59")["local_date"]
            == "2024-11-03"
        )
        path = f"{BASE}/{row.id}/recalculate"
    body = {"ingredients": {"test": {"grams": 100}}}
    assert call(4, path, body).json().get("meal_advice") is None
    own = call(3, path, body).json()
    assert own["meal_advice"]["local_date"] == "2024-03-10"
    assert "500 ккал" in own["meal_advice"]["text"]
    assert call(3, path, {**body, "shift_days": 1}).json()["meal_advice"]["local_date"] == "2024-03-11"


def test_preview_is_read_only_and_tolerates_missing_data(diary, monkeypatch):
    call, session = diary
    path = BASE + "/recalculate"
    body = {
        "ingredients": {"egg": {"grams": 50, "state": "boiled"}},
        "meal_local_datetime": "2024-03-11T00:01",
        "target_calories": 1,
        "calories": 999,
        "meal_id": 1,
    }

    def preview(ingredients):
        return call(3, path, {**body, "ingredients": ingredients}).json()

    result = preview(body["ingredients"])
    assert result["meal_advice"]["local_date"] == "2024-03-11"
    assert str(round(2200 - result["nutrition"]["calories"])) + " ккал" in result["meal_advice"]["text"]
    assert preview({"egg": {"grams": 100, "state": "boiled"}})["meal_advice"] != result["meal_advice"]
    assert preview({"water": 100})["meal_advice"]["code"] == "zero"
    for unknown in ({}, {"unidentified item": 40}, {"egg": 50, "unidentified item": 40}):
        advice = preview(unknown)["meal_advice"]
        assert advice["code"] == "clarify" and "ккал" not in advice["text"]
    with session() as db:
        assert db.query(Meal).count() == 5 and not db.query(FeatureUsage).count()
        db.add(meal(None, DAY + timedelta(hours=24)))
        db.commit()
    assert preview(body["ingredients"])["meal_advice"]["code"] == "partial_day"
    monkeypatch.setattr(meal_advice, "build", Mock(side_effect=RuntimeError("test")))
    failed = preview(body["ingredients"])
    assert failed.get("meal_advice") is None and failed["nutrition"] == result["nutrition"]


@pytest.mark.parametrize(
    "value", [None, {}, [], 123, "medical advice", "500 kcal", "x" * 500, "protein", "fiber"]
)
def test_observation_is_optional_and_bounded(value):
    client = OpenAIVisionService(api_key="mock")
    parsed = client._parse_content(json.dumps({"ingredients": {"egg": 50}, "meal_observation": value}))
    assert parsed["ingredients"] == {"egg": 50}
    assert parsed.get("meal_observation") == (value if value in ("protein", "fiber") else None)


def test_long_day_and_ambiguous_target(diary):
    _, session = diary
    with session() as db:
        user = db.get(User, 3)
        db.add_all([meal(250, datetime(2024, 11, 4, 4, 59)), meal(600, datetime(2024, 11, 4, 5))])
        db.commit()
        result = meal_advice.build(db, user, draft(), local_datetime="2024-11-03T01:30")
        assert "1750 ккал" in result["text"]
        db.add(target(2100, created_at=datetime(2024, 11, 3, 7)))
        db.commit()
        assert meal_advice.build(db, user, draft(), local_datetime="2024-11-03T01:30")["code"] == "no_target"


def test_repeated_preview_rechecks_diary_and_never_uses_prompt_numbers(diary):
    call, session = diary
    body = {
        "meal_local_datetime": "2024-03-11T10:00",
        "ingredients": {"rice": {"grams": 100, "state": "cooked"}},
    }

    def preview():
        return call(3, BASE + "/recalculate", body).json()

    first = preview()
    assert first["meal_advice"] == preview()["meal_advice"]
    with session() as db:
        db.add(meal(200, DAY + timedelta(days=1)))
        db.commit()
    assert "1870 ккал" in preview()["meal_advice"]["text"]
    body["ingredients"]["egg"] = {"grams": 50, "state": "boiled"}
    assert "1792 ккал" in preview()["meal_advice"]["text"]
    body["ingredients"] = {"rice": {"grams": 100, "state": "cooked"}}
    body["meal_observation"] = "500 kcal! private data"
    assert "1870 ккал" in preview()["meal_advice"]["text"]
    with session() as db:
        assert db.query(FeatureUsage).count() == 0
        user = db.get(User, 3)
        result = meal_advice.build(db, user, draft(), local_datetime="2024-03-11T10:00", observation="fiber")
        assert "4 г клетчатки" in result["text"]
        portion = draft()
        portion["nutrition_full"]["fiber"] = None
        assert (
            "клетчатки"
            not in meal_advice.build(
                db, user, portion, local_datetime="2024-03-11T10:00", observation="fiber"
            )["text"]
        )


def test_optional_observation_usage_and_private_context(monkeypatch, caplog):
    import logging
    from app.infrastructure.ai import openai_client, openai_food_client
    from app.core.use_cases.meal_analysis import _meal_result_from_vision_dict

    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    monkeypatch.setattr(openai_client, "TIMEWEB_AI_TOKEN", "fake")
    monkeypatch.setattr(openai_client, "OPENAI_API_KEY", "")
    monkeypatch.setattr(openai_food_client, "TIMEWEB_TEXT_MODEL", "openai/gpt-6-luna")
    client = Mock()
    monkeypatch.setattr(openai_client, "create_timeweb_ai_client", lambda *_: client)
    create = client.chat.completions.create
    service = OpenAIVisionService()
    plain = OpenAIVisionService(
        text_prompt=service.text_prompt.removesuffix(openai_food_client.OBSERVATION_PROMPT)
    )
    data = {"ingredients": {"egg": {"grams": 50, "state": "boiled"}}}
    results = []
    for model, inp, out, cost in [(plain, 3000, 400, "0.0692"), (service, 3030, 410, "0.0703")]:
        if model is service:
            data["meal_observation"] = "protein"
        create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(data)))],
            usage=SimpleNamespace(prompt_tokens=inp, completion_tokens=out),
        )
        with caplog.at_level(logging.INFO):
            parsed = model.analyze_text("test-only-description")
        assert "estimated_rub=" + cost in caplog.text
        assert "test-only-description" not in caplog.text
        results.append(_meal_result_from_vision_dict(parsed).to_api_dict())
    assert create.call_count == 2
    assert all(c.kwargs["max_completion_tokens"] == 1024 for c in create.call_args_list)
    assert results[1]["meal_observation"] == "protein"
    assert results[0]["nutrition_full"] == results[1]["nutrition_full"]
    assert (
        results[0]["ingredients"]["egg"]["nutrition_match"]
        == results[1]["ingredients"]["egg"]["nutrition_match"]
    )
    assert service._parse_content('{"ingredients":{"rice":100},"meal_observation":"pro')["ingredients"] == {
        "rice": 100
    }


def test_unknown_additive_and_legacy_zero_do_not_produce_a_balance(diary):
    _, session = diary
    with session() as db:
        user = db.get(User, 3)
        db.add_all(
            [
                meal(0, DAY + timedelta(days=2)),
                AdditiveIntake(
                    user_id=3, additive_name_snapshot="unknown", intake_datetime=DAY + timedelta(days=3)
                ),
            ]
        )
        db.commit()
        for day in ("2024-03-12", "2024-03-13"):
            advice = meal_advice.build(db, user, draft(), local_datetime=day + "T08:30")
            assert advice["code"] == "partial_day" and "ккал" not in advice["text"]
