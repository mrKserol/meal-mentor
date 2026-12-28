from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.use_cases import catalog_nutrition
from app.core.use_cases.catalog_nutrition import active_catalog, nutrition_projection
from app.core.use_cases.meal_analysis import _meal_result_from_vision_dict
from app.db.models import Base, MealItem, User
from app.db.repository import create_meal
from app.db.session import get_db
from app.infrastructure.nutrition.catalog_v3 import NutritionCatalogV3, scaled_nutrients
from app.main import app

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data/nutrition_v3"
CASES = json.loads((ROOT / "tests/fixtures/nutrition_matching_cases_v3.json").read_text())


@pytest.fixture(scope="module")
def resolver():
    return NutritionCatalogV3(CATALOG, semantic=False)


@pytest.mark.parametrize("case", CASES["heldout"] + CASES["regression"], ids=lambda case: case["id"])
def test_reference_contract_through_runtime_resolver(resolver, case):
    actual = resolver.match(case["query"], case["input_state"], context=case.get("context", ""))
    for key, value in case["expected"].items():
        if key == "required_alternatives":
            assert set(value) <= set(actual["alternatives"])
        elif key == "calories_per_100g":
            assert scaled_nutrients(actual, 100)["calories"]["value"] == value
        else:
            assert actual[key] == value


@pytest.mark.parametrize(
    ("name", "state", "group_id", "food_id"),
    [
        ("курица варёная", "unknown", "mm-group-chicken", None),
        ("boiled chicken", "unknown", "mm-group-chicken", None),
        ("boiled chicken feet", "unknown", "mm-group-chicken", "mm-food-0014"),
        ("куриные лапы варёные", "unknown", "mm-group-chicken", "mm-food-0014"),
        ("говядина варёная", "unknown", "mm-group-beef", None),
        ("говядина", "unknown", "mm-group-beef", None),
        ("beef tallow", "rendered", "mm-group-beef-tallow", "mm-pilot-0430"),
        ("говяжий жир сырой", "unknown", "mm-group-beef", "mm-food-3799"),
        ("говяжья печень", "unknown", "mm-group-beef", None),
    ],
)
def test_generic_meat_does_not_inherit_specialized_profile(resolver, name, state, group_id, food_id):
    result = resolver.match(name, state)
    assert (result["group_id"], result["food_id"]) == (group_id, food_id)
    if name == "говядина":
        assert result["candidates"]
        assert all(not resolver.parts[option["food_id"]] for option in result["candidates"])


def test_validate_catalog_and_fail_closed_on_corruption(monkeypatch, tmp_path, resolver):
    assert (len(resolver.master), len(resolver.groups), len(resolver.by_id), len(resolver.fields)) == (8295, 908, 6552, 74)
    monkeypatch.setenv("NUTRITION_PROVIDER", "v3")
    monkeypatch.setenv("NUTRITION_V3_PATH", str(tmp_path))
    with pytest.raises(FileNotFoundError):
        active_catalog()
    for path in CATALOG.iterdir():
        shutil.copyfile(path, tmp_path / path.name)
    with (tmp_path / "nutrition_master.csv").open("ab") as stream:
        stream.write(b"\n")
    with pytest.raises(ValueError, match="SHA-256"):
        active_catalog()
    monkeypatch.setenv("NUTRITION_PROVIDER", "legacy")
    assert active_catalog() is None


@pytest.fixture
def api(monkeypatch, tmp_path, resolver):
    engine = create_engine(f"sqlite:///{tmp_path / 'diary.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(id=1, telegram_id=101, timezone="UTC"))
        db.commit()

    def db_dependency():
        with Session(engine) as db:
            yield db

    monkeypatch.setenv("NUTRITION_PROVIDER", "v3")
    monkeypatch.setenv("NUTRITION_V3_PATH", str(CATALOG))
    monkeypatch.setitem(catalog_nutrition._catalogs, "v3", {CATALOG: resolver})
    monkeypatch.setitem(app.dependency_overrides, get_db, db_dependency)
    from app.auth.service import _issue_token_pair
    from app.db.models import UserFeatureOverride

    with Session(engine) as db:
        for key in (
            "daily_photo_recognition_limit",
            "monthly_photo_recognition_limit",
            "daily_ai_requests_limit",
            "food_photo_recognition_enabled",
        ):
            db.add(
                UserFeatureOverride(
                    user_id=1,
                    feature_key=key,
                    value_type="boolean" if key.endswith("enabled") else "limit",
                    value_bool=True,
                    value_int=5,
                )
            )
        token = _issue_token_pair(db, db.get(User, 1)).access_token
    yield TestClient(app, headers={"Authorization": f"Bearer {token}"}), engine
    engine.dispose()


def test_gpt_to_diary_reopen_and_clarify(api, monkeypatch, resolver):
    client, engine = api
    raw = {"status": "success", "ingredients": {
        "рис варёный": {"grams": 100, "state": "cooked"},
        "неизвестный ингредиент": {"grams": 80},
        "вода": {"grams": 120},
    }}
    parsed = _meal_result_from_vision_dict(raw).to_api_dict()
    assert parsed["nutrition_complete"] is False
    assert parsed["nutrition"]["calories"] is None
    entries = parsed["ingredients"]
    assert entries["вода"]["nutrients"]["calories"]["value"] == 0
    assert entries["неизвестный ингредиент"]["nutrients"]["calories"]["value"] is None
    assert len(entries["рис варёный"]["nutrients"]) == 74

    with monkeypatch.context() as patch:
        search = Mock(side_effect=AssertionError("Weight-only edit must reuse verified match"))
        patch.setattr(resolver, "select_match", search)
        for grams in (150, 100):
            entries["рис варёный"]["grams"] = grams
            response = client.post("/meals/recalculate", json={"ingredients": entries})
            assert response.status_code == 200
            entries = response.json()["ingredients"]
            assert entries["рис варёный"]["nutrients"]["calories"]["value"] == 130 * grams / 100
        assert entries["рис варёный"]["nutrients"] == parsed["ingredients"]["рис варёный"]["nutrients"]
        assert client.post("/users/me/meals/save", json={"ingredients": entries, "source_type": "text"}).status_code == 200
        assert search.call_count == 0
        diary = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
        saved = diary["items"][0]
        assert saved["nutrition_complete"] is False
        meal_id = saved["id"]
        rows = {line["item_name"]: line for line in saved["items"]}
        assert rows["рис варёный"]["nutrition_match"]["food_id"] == "mm-pilot-6636"
        assert rows["вода"]["calories"] == 0
        assert rows["неизвестный ингредиент"]["calories"] is None
        for grams in (150, 100):
            response = client.patch(
                f"/meals/{meal_id}/items/{rows['рис варёный']['id']}",
                params={"telegram_id": 101, "weight_g": grams},
            )
            assert response.json()["nutrients"]["calories"]["value"] == 130 * grams / 100
        assert search.call_count == 0

    del entries["неизвестный ингредиент"]
    entries["морковь варёная без соли"] = {"grams": 80, "state": "boiled"}
    response = client.patch(f"/users/me/meals/{meal_id}", json={"ingredients": entries})
    assert response.status_code == 200, response.text
    detail = client.get(f"/meals/{meal_id}", params={"telegram_id": 101}).json()
    assert detail["nutrition_complete"] is True
    assert sum(item["nutrition"]["calories"] for item in detail["items"]) == 158
    with Session(engine) as db:
        rice = db.query(MealItem).filter_by(item_name="рис варёный").one()
        assert len(rice.nutrition_snapshot["per_100g"]) == 74


def test_ambiguous_choice_and_rollback_preserve_profile(api, monkeypatch):
    client, _ = api
    entries = {"rice noodles": {"grams": 100}}
    response = client.post("/meals/recalculate", json={"ingredients": entries}).json()
    assert response["ingredients"]["rice noodles"]["nutrition_match"]["status"] == "needs_clarification"
    entries["rice noodles"]["selected_food_id"] = "mm-food-0159"
    response = client.post("/meals/recalculate", json={"ingredients": entries}).json()
    matched = response["ingredients"]["rice noodles"]
    assert matched["nutrition_match"]["food_id"] == "mm-food-0159"
    assert matched["nutrition_match"]["status"] == "exact"
    assert client.post("/users/me/meals/save", json={"ingredients": response["ingredients"]}).status_code == 200
    monkeypatch.setenv("NUTRITION_PROVIDER", "legacy")
    meal = client.get("/meals/list", params={"telegram_id": 101}).json()["items"][0]
    assert meal["items"][0]["nutrition_match"]["food_id"] == "mm-food-0159"
    updated = client.post(f"/users/me/meals/{meal['id']}/recalculate", json={
        "ingredients": {"rice noodles": {"grams": 150}},
    }).json()
    assert updated["nutrition"]["calories"] == 162


def test_legacy_reopen_and_proportional_weight_or_rematch(api):
    client, engine = api
    with Session(engine) as db:
        meal = create_meal(db, 1, source_type="text", items=[
            {
                "item_name": "historical food", "estimated_weight_g": 100,
                "nutrition_match_name": "Saved matching row", "nutrition": {"calories": 101, "protein_g": 7},
            },
            {"item_name": "legacy unknown", "estimated_weight_g": 100, "nutrition": {"calories": 0}},
        ])
        meal_id = meal.id
    detail = client.get(f"/meals/{meal_id}", params={"telegram_id": 101}).json()
    rows = {line["item_name"]: line for line in detail["items"]}
    assert rows["historical food"]["nutrition"]["calories"] == 101
    for grams in (150, 100):
        response = client.patch(
            f"/meals/{meal_id}/items/{rows['historical food']['id']}",
            params={"telegram_id": 101, "weight_g": grams},
        )
        assert response.json()["nutrition"]["calories"] == round(101 * grams / 100)
    failed = client.patch(
        f"/meals/{meal_id}/items/{rows['legacy unknown']['id']}",
        params={"telegram_id": 101, "weight_g": 150},
    )
    assert failed.status_code == 400
    assert "Уточните" in failed.json()["detail"]


def test_concurrent_requests_use_one_catalog(api, resolver):
    client, _ = api

    def request(weight):
        assert active_catalog() is resolver
        response = client.post("/meals/recalculate", json={"ingredients": {"вода": {"grams": weight}}})
        return response.json()["ingredients"]["вода"]["nutrients"]["water"]["value"]

    weights = [100, 150, 200, 300, 120, 110]
    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(request, weights)) == pytest.approx([0.9998 * w for w in weights])


def test_receipt_is_bound_to_name_and_state(api):
    client, _ = api
    first = client.post("/meals/recalculate", json={"ingredients": {"вода": {"grams": 100}}}).json()
    entry = first["ingredients"]["вода"]
    result = client.post("/meals/recalculate", json={"ingredients": {"рис варёный": entry}}).json()
    assert result["ingredients"]["рис варёный"]["nutrition_match"]["food_id"] == "mm-pilot-6636"
    entry["state"] = "fried"
    result = client.post("/meals/recalculate", json={"ingredients": {"вода": entry}}).json()
    assert result["ingredients"]["вода"]["nutrition_match"]["food_id"] is None


def test_source_units_and_missing_values(resolver):
    snapshot = resolver.match("вода", "unknown")
    nutrients = scaled_nutrients(snapshot, 150)
    assert nutrients["calories"] == {"value": 0, "unit": "kcal"}
    assert nutrients["cholesterol"] == {"value": None, "unit": "mg"}
    assert nutrients["water"] == {"value": 149.97, "unit": "g"}
    alternate = next(row for row in resolver.master.values() if row["vitamin_a"].endswith("mcg"))
    from decimal import Decimal
    from app.infrastructure.nutrition.catalog_v3 import parse_cell

    original, unit = parse_cell("vitamin_a", alternate["vitamin_a"])
    assert unit == "mcg"
    alternate_snapshot = {"per_100g": {"vitamin_a": alternate["vitamin_a"]}, "unconfirmed_zero_nutrients": []}
    scaled = scaled_nutrients(alternate_snapshot, 150)
    assert scaled["vitamin_a"] == {"value": float(original * Decimal("1.5")), "unit": "mcg"}
    assert "vitamin_a_iu" not in nutrition_projection(scaled)
