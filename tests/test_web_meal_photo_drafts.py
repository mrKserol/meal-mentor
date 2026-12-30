import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from io import BytesIO
from threading import Event
from unittest.mock import Mock
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session

from app.auth.security import create_access_token
from app.db.models import Base, FeatureUsage, Meal, MealItem, MealItemNutrition, User, WebMealPhotoOperation
from app.db.session import get_db
from app.main import app
from app.routers import users


@pytest.fixture
def photo_api(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'drafts.db'}")
    Base.metadata.create_all(engine)

    def override_db():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, override_db)
    monkeypatch.setattr("app.main.init_db", lambda: None)
    monkeypatch.setenv("MEAL_PHOTO_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(users, "check_photo_recognition_limits", Mock())
    with Session(engine) as db:
        db.add_all([User(timezone="Asia/Yekaterinburg"), User(timezone="Asia/Yekaterinburg")])
        db.commit()
    with TestClient(app) as client:
        yield client, engine
    engine.dispose()


def _headers(user_id=1):
    token, _ = create_access_token(user_id)
    return {"Authorization": f"Bearer {token}"}


def _assert_counts(engine, *, user_id=1, analyses):
    with Session(engine) as db:
        counts = db.query(FeatureUsage).filter_by(user_id=user_id).all()
        assert len(counts) == (3 if analyses else 0)
        assert all(row.used_count == analyses for row in counts)


@pytest.mark.parametrize(
    ("route", "analysis_fn", "extra"),
    [
        ("analyze", "analyze_meal_from_image_base64", {"comment": "Обед"}),
        ("analyze-image-text", "analyze_meal_from_image_and_text", {
            "text": "Уточнение", "previous_ingredients": {"rice": 100, "chicken": 80},
        }),
    ],
)
def test_retry_returns_the_same_analysis_even_after_quota_is_exhausted(photo_api, monkeypatch, route, analysis_fn, extra):
    client, engine = photo_api
    result = Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}})
    vision = Mock(return_value=result)
    monkeypatch.setattr(users, analysis_fn, vision)
    data = {"image_base64": "YWJj", "photo_draft_id": str(uuid4()), **extra}
    path = f"/users/me/meals/{route}"
    first = client.post(path, headers=_headers(), json=data)
    assert first.status_code == 200
    users.check_photo_recognition_limits.side_effect = HTTPException(403, "Quota exceeded")
    if "previous_ingredients" in data:
        data["previous_ingredients"] = {"chicken": 80, "rice": 100}

    retry = client.post(path, headers=_headers(), json=data)

    assert retry.status_code == 200
    assert retry.json() == first.json()
    assert client.post(path, headers=_headers(2), json=data).status_code == 403
    vision.assert_called_once()
    _assert_counts(engine, analyses=1)
    _assert_counts(engine, user_id=2, analyses=0)


def test_failed_analysis_can_be_retried_without_charging_the_failed_attempt(photo_api, monkeypatch):
    client, engine = photo_api
    vision = Mock(side_effect=[
        Mock(to_api_dict=lambda: {"status": "error", "error": "Provider unavailable"}),
        Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}}),
    ])
    monkeypatch.setattr(users, "analyze_meal_from_image_base64", vision)
    data = {"image_base64": "YWJj", "photo_draft_id": str(uuid4())}
    path = "/users/me/meals/analyze"
    assert client.post(path, headers=_headers(), json=data).json()["status"] == "error"
    _assert_counts(engine, analyses=0)

    assert client.post(path, headers=_headers(), json=data).json()["status"] == "success"
    assert vision.call_count == 2
    _assert_counts(engine, analyses=1)


def test_simultaneous_retries_run_one_analysis(photo_api, monkeypatch):
    client, engine = photo_api
    started, retry_entered, release = Event(), Event(), Event()

    @event.listens_for(engine, "before_cursor_execute")
    def observe_retry(_conn, _cursor, statement, _params, _context, _executemany):
        if started.is_set() and "FROM web_meal_photo_operations" in statement:
            retry_entered.set()

    def analyze(*args, **kwargs):
        started.set()
        assert release.wait(5)
        return Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}})

    vision = Mock(side_effect=analyze)
    monkeypatch.setattr(users, "analyze_meal_from_image_base64", vision)
    data = {"image_base64": "YWJj", "photo_draft_id": str(uuid4())}

    def post():
        return client.post("/users/me/meals/analyze", headers=_headers(), json=data)

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(post)
        try:
            assert started.wait(5)
            retry = pool.submit(post)
            assert retry_entered.wait(5)
        finally:
            release.set()
        responses = [first.result(), retry.result()]

    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    vision.assert_called_once()
    _assert_counts(engine, analyses=1)


def test_retry_after_save_preserves_the_original_meal_and_time(photo_api):
    client, engine = photo_api
    image = BytesIO()
    Image.new("RGB", (20, 20)).save(image, "JPEG")
    data = {
        "photo_draft_id": str(uuid4()),
        "image_base64": base64.b64encode(image.getvalue()).decode(),
        "ingredients": {"rice": 100},
        "meal_local_datetime": "2026-01-02T12:23",
    }

    for _ in range(2):
        response = client.post("/users/me/meals/save", headers=_headers(), json=data)
        assert response.status_code == 200, response.text

    with Session(engine) as db:
        meal = db.query(Meal).one()
        assert meal.meal_datetime == datetime(2026, 1, 2, 7, 23)
        assert meal.meal_photo_large and meal.meal_photo_thumb
        assert len(meal.items) == 1
        assert db.query(WebMealPhotoOperation).count() == 1
    _assert_counts(engine, analyses=0)

    assert client.post("/users/me/meals/save", headers=_headers(2), json=data).status_code == 200
    with Session(engine) as db:
        assert {meal.user_id for meal in db.query(Meal).all()} == {1, 2}


def test_photo_save_failure_leaves_the_draft_retryable(photo_api, monkeypatch):
    client, engine = photo_api
    photos = Mock(side_effect=[(None, None), ("/original.jpg", "/thumbnail.jpg")])
    monkeypatch.setattr(users, "resolve_meal_photo_urls_for_save", photos)
    data = {"photo_draft_id": str(uuid4()), "image_base64": "YWJj", "ingredients": {"rice": 100}}
    assert client.post("/users/me/meals/save", headers=_headers(), json=data).status_code == 502
    with Session(engine) as db:
        assert db.query(Meal).count() == 0
        assert db.query(WebMealPhotoOperation).count() == 0

    assert client.post("/users/me/meals/save", headers=_headers(), json=data).status_code == 200
    with Session(engine) as db:
        assert db.query(Meal).count() == 1


@pytest.mark.parametrize("manual", [False, True], ids=["text", "manual"])
def test_save_replay_after_lost_response_and_deletion(photo_api, monkeypatch, manual):
    client, engine = photo_api
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    path = "/users/me/meals/save"
    raw = {"рис": {"grams": 150, "state": "cooked", "nutrition_context": "prepared_dish"}}
    entries = client.post("/users/me/meals/recalculate", headers=_headers(), json={"ingredients": raw}).json()["ingredients"]
    data = dict(source_type="text", ingredients=entries, save_operation_id=str(uuid4()))
    if not manual:
        data.update(prediction="Рис", user_text="Рис 150 г")

    def snapshot():
        from app.db.nutrition_columns import MEAL_ITEM_NUTRITION_KEYS

        with Session(engine) as db:
            meal = db.query(Meal).one()
            item = db.query(MealItem).one()
            nutrients = db.query(MealItemNutrition).one()
            assert meal.id == item.meal_id and item.id == nutrients.meal_item_id
            assert item.item_name == "рис" and item.estimated_weight_g == 150
            assert item.nutrition_snapshot["food_id"] == entries["рис"]["nutrition_match"]["food_id"]
            values = {key: getattr(nutrients, key) for key in MEAL_ITEM_NUTRITION_KEYS}
            assert len(item.nutrition_snapshot["per_100g"]) == len(entries["рис"]["nutrients"]) == 74
            return meal.id, meal.meal_datetime, item.id, item.nutrition_snapshot, nutrients.id, values

    first = client.post(path, headers=_headers(), json=data)
    assert first.status_code == 200
    before = snapshot()
    replay = client.post(path, headers=_headers(), json=dict(reversed(list(data.items()))))
    assert replay.status_code == 200 and snapshot() == before
    assert replay.json() == first.json() == {"status": "success", "meal_id": before[0]}
    changed = dict(data, ingredients={"рис": dict(entries["рис"], grams=151)})
    conflict = client.post(path, headers=_headers(), json=changed)
    assert conflict.status_code == 409 and conflict.json()["detail"]
    assert snapshot() == before
    assert client.delete(f"/users/me/meals/{before[0]}", headers=_headers()).status_code == 204
    assert client.post(path, headers=_headers(), json=data).json() == first.json()
    with Session(engine) as db:
        assert all(db.query(model).count() == 0 for model in (Meal, MealItem, MealItemNutrition))
    _assert_counts(engine, analyses=0)


def test_save_intents_are_independent_across_accounts_and_photo_drafts(photo_api):
    client, engine = photo_api
    path = "/users/me/meals/save"
    key = str(uuid4())
    data = dict(source_type="text", ingredients={"rice": 100}, save_operation_id=key)
    assert client.post(path, json=data).status_code == 401
    assert client.post(path, headers=_headers(), json=dict(data, photo_draft_id=key)).status_code == 422
    for user_id, operation in [(1, key), (2, key), (1, str(uuid4()))]:
        body = dict(data, save_operation_id=operation)
        for _ in range(2):
            assert client.post(path, headers=_headers(user_id), json=body).status_code == 200
    photo = dict(ingredients={"rice": 100}, photo_draft_id=key)
    for _ in range(2):
        assert client.post(path, headers=_headers(), json=photo).status_code == 200
    with Session(engine) as db:
        assert [m.user_id for m in db.query(Meal).order_by(Meal.id)] == [1, 2, 1, 1]


def test_save_failure_rolls_back_key_and_meal_together(photo_api, monkeypatch):
    client, engine = photo_api
    data = dict(source_type="text", ingredients={"rice": 100}, save_operation_id=str(uuid4()))
    create = users.create_meal

    def fail_after_insert(*args, **kwargs):
        create(*args, **kwargs)
        raise HTTPException(503, "failed")

    with monkeypatch.context() as patch:
        patch.setattr(users, "create_meal", fail_after_insert)
        assert client.post("/users/me/meals/save", headers=_headers(), json=data).status_code == 503
    with Session(engine) as db:
        assert db.query(Meal).count() == db.query(WebMealPhotoOperation).count() == 0
    assert client.post("/users/me/meals/save", headers=_headers(), json=data).status_code == 200
    with Session(engine) as db:
        assert db.query(Meal).count() == db.query(WebMealPhotoOperation).count() == 1
