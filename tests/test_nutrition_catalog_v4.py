import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth.security import create_access_token
from app.core.use_cases import meal_analysis
from app.core.use_cases.catalog_nutrition import active_catalog, catalog_entries
from app.db.models import Base, MealItem, User
from app.db.repository import create_meal
from app.db.session import get_db
from app.main import app

FIXTURES = Path(__file__).with_name("fixtures")
CASES = [json.loads(line) for line in (FIXTURES / "nutrition_v4_revision_cases.jsonl").read_text().splitlines()]
PAYLOADS = json.loads((FIXTURES / "nutrition_v4_recognition_payloads.json").read_text())
BY_ID = {row["case"]["id"]: row["approved"] for row in CASES}
KNOWN_DIFFERENCES = {
    "heldout_new/18", "prompt/1/tomatoes", "prompt/2/red bell pepper",
    "prompt/4/parsley leaves", "h11", "h13", "h26", "h55",
}


@pytest.fixture
def catalog(monkeypatch):
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    monkeypatch.delenv("NUTRITION_V4_PATH", raising=False)
    return active_catalog()


@pytest.mark.parametrize("row", CASES, ids=lambda row: row["case"]["id"])
def test_approved_contract_through_runtime_provider(catalog, row):
    case, approved = row["case"], row["approved"]
    name = case["name"]
    match = catalog_entries({
        name: {"state": case["state"], "grams": case["grams"], "nutrition_context": case["context"]},
    }, catalog)[name]["nutrition_match"]
    assert {key: match.get(key) for key in approved if key != "candidates"} == {
        key: value for key, value in approved.items() if key != "candidates"
    }
    assert [option["food_id"] for option in match["candidates"]] == approved["candidates"]
    full_contract = (match.get("source_id"), match["status"]) == (case["source_id"], case["status"])
    assert full_contract == (case["id"] not in KNOWN_DIFFERENCES)


def test_reference_corpus_size_and_catalog(catalog):
    assert len(CASES) == len(BY_ID) == 182
    assert len(catalog.rows) == 389
    assert len(catalog.fields) == 74


def test_catalog_fails_closed(monkeypatch, tmp_path):
    path = tmp_path / "v4.csv"
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    monkeypatch.setenv("NUTRITION_V4_PATH", str(path))
    with pytest.raises(FileNotFoundError):
        active_catalog()
    path.write_text("invalid")
    with pytest.raises(ValueError, match="SHA-256"):
        active_catalog()


@pytest.mark.parametrize("payload_number", range(1, len(PAYLOADS) + 1))
def test_heldout_recognition_payload(payload_number, catalog):
    record = PAYLOADS[payload_number - 1]
    result = meal_analysis._meal_result_from_vision_dict({"status": "success", **record["payload"]})
    for name, entry in result.ingredients.items():
        match = entry["nutrition_match"]
        expected = BY_ID[f"prompt/{payload_number}/{name}"]
        assert entry["nutrition_context"] == record["context"]
        assert entry["name_translated"] == record["payload"]["ingredients"][name]["name_translated"]
        assert (match.get("source_id"), match["status"]) == (expected["source_id"], expected["status"])


@pytest.fixture
def api(catalog, monkeypatch, tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'diary.sqlite'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(id=1, telegram_id=101, timezone="UTC"))
        db.commit()

    def db_dependency():
        with Session(engine) as db:
            yield db

    monkeypatch.setitem(app.dependency_overrides, get_db, db_dependency)
    token, _ = create_access_token(1)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
        yield client, engine
    engine.dispose()


@pytest.mark.parametrize(
    ("route", "request_body", "model_method", "names"), [
        ("/meals/analyze", {"image_base64": "AA=="}, "analyze_image",
         ("rice", "pumpkin", "carrot", "chicken meat", "zucchini")),
        ("/meals/analyze-text", {"text": "Рис и курица с запечёнными овощами"}, "analyze_text",
         ("белый рис", "тыква", "морковь", "куриное мясо", "кабачок")),
    ],
)
def test_problem_plate_from_photo_and_text(api, monkeypatch, route, request_body, model_method, names):
    client, _ = api
    states = ("cooked", "baked", "baked", "cooked", "baked")
    weights = (200, 80, 25, 140, 100)
    ingredients = {name: {"grams": grams, "state": state}
                   for name, grams, state in zip(names, weights, states)}
    vision = Mock()
    getattr(vision, model_method).return_value = {"status": "success", "ingredients": ingredients}
    monkeypatch.setattr(meal_analysis, "_get_vision", lambda: vision)
    response = client.post(route, json=request_body)
    assert response.status_code == 200
    getattr(vision, model_method).assert_called_once()
    result = response.json()
    assert result["nutrition_complete"] is True
    assert result["nutrition"]["calories"] == pytest.approx(565.75)
    for name, source_id, kcal in zip(names, ("6636", "3796", "3809", "3601", "7127"), (260, 16, 8.75, 266, 15)):
        entry = result["ingredients"][name]
        assert entry["nutrition_context"] == "prepared_dish"
        assert entry["nutrition_match"]["source_id"] == source_id
        assert entry["nutrition_match"]["status"] == "estimated"
        assert entry["nutrients"]["calories"]["value"] == kcal


def test_diary_roundtrip_unknown_water_replace_and_rollback(api, catalog, monkeypatch):
    client, engine = api
    unknown = "перец с лунной пылью"
    entries = {
        "белый рис": {"grams": 100, "nutrition_context": "prepared_dish"},
        unknown: {"grams": 25},
        "water": {"grams": 100},
    }
    preview = client.post("/meals/recalculate", json={"ingredients": entries}).json()
    assert preview["nutrition_complete"] is False
    assert preview["nutrition"]["calories"] is None
    entries = preview["ingredients"]
    assert entries[unknown]["nutrition_match"]["status"] == "unresolved"
    assert entries[unknown]["nutrients"]["calories"]["value"] is None
    assert entries["water"]["nutrients"]["calories"]["value"] == 0
    assert entries["water"]["nutrition_match"]["status"] == "exact"
    rice_at_100 = entries["белый рис"]["nutrients"]

    with monkeypatch.context() as patch:
        lookup = Mock(side_effect=AssertionError("Weight-only edits must reuse the profile"))
        patch.setattr(catalog, "select_match", lookup)
        for grams in (150, 100):
            entries["белый рис"]["grams"] = grams
            entries = client.post("/meals/recalculate", json={"ingredients": entries}).json()["ingredients"]
            assert entries["белый рис"]["nutrients"]["calories"]["value"] == grams * 1.3
        assert entries["белый рис"]["nutrients"] == rice_at_100
        assert client.post("/users/me/meals/save", json={"ingredients": entries, "source_type": "text"}).status_code == 200
        diary = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
        meal = diary["items"][0]
        meal_path = f"/users/me/meals/{meal['id']}"
        assert meal["nutrition_complete"] is False
        rows = {line["item_name"]: line for line in meal["items"]}
        assert rows["water"]["calories"] == 0
        assert rows[unknown]["calories"] is None
        assert rows["белый рис"]["nutrition_match"]["food_id"] == "mm-pilot-6636"
        reopened = {name: {"grams": row["estimated_weight_g"], "state": row["ingredient_state"]}
                    for name, row in rows.items()}
        for grams in (150, 100):
            reopened["белый рис"]["grams"] = grams
            assert client.patch(meal_path, json={"ingredients": reopened}).status_code == 200
        lookup.assert_not_called()

    del reopened[unknown]
    reopened["морковь"] = {"grams": 25, "state": "boiled"}
    resolved = client.post("/users/me/ingredients/resolve", json={"name": "морковь", "state": "boiled"}).json()
    assert resolved["source"] == "catalog_v4"
    assert resolved["nutrition_match"]["food_id"] == "mm-pilot-3809"
    assert client.patch(meal_path, json={"ingredients": reopened}).status_code == 200
    detail_path = f"/meals/{meal['id']}"
    detail = client.get(detail_path, params={"telegram_id": 101}).json()
    assert detail["nutrition_complete"] is True
    with Session(engine) as db:
        rice = db.query(MealItem).filter_by(item_name="белый рис").one().nutrition_snapshot
        assert len(rice["per_100g"]) == 74
        assert rice["version"] == catalog.version and rice["source"] == "nutrition_v4.csv"
        assert rice["input_context"] == "prepared_dish"
        assert rice["per_100g"]["calories"] == "130"

    for provider in ("legacy", "v3"):
        monkeypatch.setenv("NUTRITION_PROVIDER", provider)
        assert client.get(detail_path, params={"telegram_id": 101}).json() == detail
        response = client.post(f"{meal_path}/recalculate", json={"ingredients": reopened}).json()
        assert response["nutrition"]["calories"] == pytest.approx(138.75)
        assert response["ingredients"]["белый рис"]["nutrients"] == rice_at_100


def test_historical_item_is_not_rematched(api):
    client, engine = api
    with Session(engine) as db:
        meal_id = create_meal(db, 1, source_type="text", items=[
            {"item_name": "white rice", "estimated_weight_g": 100, "nutrition_match_name": "Historical selection",
             "nutrition": {"calories": 217}},
        ]).id
    row = client.get(f"/meals/{meal_id}", params={"telegram_id": 101}).json()["items"][0]
    assert row["nutrition"]["calories"] == 217
    assert row["nutrition_match"] is None


def test_human_can_choose_profile_and_context_invalidates_receipt(api):
    client, _ = api
    name = "rice noodles"

    def recalc(entry):
        return client.post("/meals/recalculate", json={"ingredients": {name: entry}}).json()["ingredients"][name]

    manual = recalc({"grams": 100})
    assert manual["nutrition_match"]["status"] == "needs_clarification"
    options = manual["nutrition_match"]["candidates"]
    assert options and all(option["group_id"] is None for option in options)
    assert recalc({**manual, "selected_food_id": "mm-pilot-6636"})["nutrition_match"]["food_id"] is None
    chosen = recalc({**manual, "selected_food_id": options[0]["food_id"]})
    assert chosen["nutrition_match"]["food_id"] == options[0]["food_id"]
    assert chosen["nutrition_match"]["status"] == "exact"

    prepared = recalc({**manual, "nutrition_context": "prepared_dish"})
    assert prepared["nutrition_match"]["food_id"] == "mm-food-0159"
    assert prepared["nutrition_match"]["status"] == "estimated"
    assert prepared["nutrition_receipt"] != manual["nutrition_receipt"]
