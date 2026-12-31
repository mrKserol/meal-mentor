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
    assert len(catalog.rows) == 448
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
    monkeypatch.setattr(meal_analysis, "_get_vision", lambda **kwargs: vision)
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


def test_editor_adds_distinct_rice_profiles_and_preserves_choice(api, catalog, monkeypatch):
    client, engine = api
    response = client.post("/users/me/ingredients/resolve", json={"name": "рис", "grams": 200})
    assert response.status_code == 200
    options = {option["food_id"]: option for option in response.json()["options"]}
    assert len(response.json()["options"]) == len(options) == 2
    assert {option["state"] for option in options.values()} == {"dry", "cooked"}
    assert options["mm-pilot-4730"]["name_ru"] == "Рис белый сухой"
    assert options["mm-pilot-6636"]["name_ru"] == "Рис белый варёный"
    assert {food_id: option["calories_per_100g"] * 2 for food_id, option in options.items()} == {
        "mm-pilot-4730": 730, "mm-pilot-6636": 260,
    }

    entries = {
        option["name"]: {"grams": 200, "state": option["state"], "selected_food_id": option["food_id"]}
        for option in options.values()
    }
    preview = client.post("/meals/recalculate", json={"ingredients": entries}).json()
    assert preview["nutrition"]["calories"] == 990
    assert all(row["nutrition_match"]["status"] == "exact" for row in preview["ingredients"].values())

    with monkeypatch.context() as patch:
        search = Mock(side_effect=AssertionError("Changing weight or saving a confirmed draft must reuse the profile"))
        patch.setattr(catalog, "select_match", search)
        entries = preview["ingredients"]
        cooked = options["mm-pilot-6636"]["name"]
        for weight in (150, 200):
            entries[cooked]["grams"] = weight
            result = client.post("/meals/recalculate", json={"ingredients": entries}).json()
            entries = result["ingredients"]
            assert entries[cooked]["nutrients"]["calories"]["value"] == weight * 1.3
        assert client.post("/users/me/meals/save", json={"ingredients": entries}).status_code == 200
        diary = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
        meal, = diary["items"]
        assert meal["calories"] == 990
        by_food_id = {row["nutrition_match"]["food_id"]: row for row in meal["items"]}
        assert set(by_food_id) == set(options)
        edit = {}
        for food_id, row in by_food_id.items():
            option = options[food_id]
            assert row["display_name"] == option["name_ru"]
            assert row["item_name"] == option["name"]
            assert row["ingredient_state"] == option["state"]
            edit[row["item_name"]] = {
                "meal_item_id": row["id"], "state": row["ingredient_state"], "grams": 100,
            }
        assert client.patch(f"/users/me/meals/{meal['id']}", json={"ingredients": edit}).status_code == 200
        search.assert_not_called()
    with Session(engine) as db:
        snapshots = {row.nutrition_snapshot["food_id"]: row.nutrition_snapshot for row in db.query(MealItem).all()}
        assert len(snapshots) == 2
        for food_id, snapshot in snapshots.items():
            assert snapshot["per_100g"] == catalog.profiles[food_id]["per_100g"]


def test_editor_keeps_requested_and_proxy_states_separate(api):
    client, _ = api
    def resolve(name):
        return client.post("/users/me/ingredients/resolve", json={"name": name}).json()["options"]

    assert resolve("картофель жареный") == []
    option, = resolve("кабачок запечённый")
    assert (option["name_ru"], option["estimate_basis"], option["status"]) == (
        "Кабачок запечённый", "оценка по варёному", "estimated",
    )
    assert (option["state"], option["source_state"], option["food_id"]) == ("baked", "boiled", "mm-pilot-7127")
    entries = {option["name"]: {
        "grams": 100, "state": option["state"], "selected_food_id": option["food_id"],
    }, "картофель жареный": {"grams": 100}}
    preview = client.post("/meals/recalculate", json={"ingredients": entries}).json()
    assert preview["nutrition"]["calories"] is None
    assert preview["nutrition_complete"] is False
    assert preview["ingredients"]["картофель жареный"]["nutrients"]["calories"]["value"] is None
    assert client.post("/users/me/meals/save", json={"ingredients": preview["ingredients"]}).status_code == 200
    diary = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
    estimated = next(row for row in diary["items"][0]["items"] if row["calories"] == 15)
    assert estimated["ingredient_state"] == "baked"
    assert estimated["nutrition_match"]["source_state"] == "boiled"
    assert estimated["nutrition_match"]["status"] == "estimated"
    assert estimated["display_name"] == "Кабачок запечённый"


def test_old_choice_payload_cannot_keep_a_conflicting_state(api):
    client, _ = api
    preview = client.post("/meals/recalculate", json={"ingredients": {
        "dry rice": {"grams": 200, "state": "cooked", "selected_food_id": "mm-pilot-4730"},
    }}).json()
    entry = preview["ingredients"]["dry rice"]
    assert entry["state"] == "dry"
    assert entry["ingredient_name"] == "Dry white long-grain rice, unenriched"
    assert entry["nutrients"]["calories"]["value"] == 730
    assert client.post("/users/me/meals/save", json={"ingredients": preview["ingredients"]}).status_code == 200
    diary = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
    row, = diary["items"][0]["items"]
    assert row["item_name"] == entry["ingredient_name"]
    assert row["ingredient_state"] == "dry"
    assert row["display_name"] == "Рис белый сухой"


def test_weight_only_edit_preserves_old_v4_snapshot_and_estimate(api, catalog, monkeypatch):
    client, engine = api
    snapshot = catalog.match("zucchini", "baked", context="prepared_dish")
    # Simulate a saved version with a different value and without new UI metadata.
    snapshot["version"] = "v4:historical-checksum"
    snapshot.pop("requested_state", None)
    snapshot["per_100g"] = {**snapshot["per_100g"], "calories": "16"}
    with Session(engine) as db:
        meal = create_meal(db, 1, source_type="photo", items=[{
            "item_name": "zucchini", "name_translated": "кабачок", "estimated_weight_g": 100,
            "ingredient_state": "baked", "nutrition_snapshot": snapshot, "nutrition": {"calories": 16},
        }])
        meal_id, item_id = meal.id, meal.items[0].id
    lookup = Mock(side_effect=AssertionError("Historical snapshot must be reused"))
    monkeypatch.setattr(catalog, "select_match", lookup)
    entries = {"zucchini": {"meal_item_id": item_id, "grams": 150, "state": "baked"}}
    preview = client.post(f"/users/me/meals/{meal_id}/recalculate", json={"ingredients": entries}).json()
    assert preview["nutrition"]["calories"] == 24
    match = preview["ingredients"]["zucchini"]["nutrition_match"]
    assert match["display_name_ru"] == "Кабачок запечённый"
    assert match["estimate_basis_ru"] == "оценка по варёному"
    assert client.patch(f"/users/me/meals/{meal_id}", json={"ingredients": entries}).status_code == 200
    with Session(engine) as db:
        saved = db.query(MealItem).filter_by(meal_id=meal_id).one()
        assert saved.nutrition_snapshot == snapshot
    lookup.assert_not_called()


def test_opening_current_product_shows_related_real_profiles(api):
    client, _ = api
    for name, state, food_id, expected in (
        ("Рис белый варёный", "cooked", "mm-pilot-6636", {"dry", "cooked"}),
        ("Картофель запечённый", "baked", "mm-food-3925", {"raw", "boiled", "baked"}),
        ("Куриное мясо готовое", "cooked", "mm-food-3601", {"raw", "roasted", "fried", "stewed"}),
    ):
        response = client.post("/users/me/ingredients/resolve", json={
            "name": name, "state": state, "current_food_id": food_id,
        })
        assert response.status_code == 200
        options = response.json()["options"]
        assert {o["source_state"] for o in options} == expected
        assert all(o["status"] == "exact" for o in options)
        assert len({(o["food_id"], o["state"]) for o in options}) == len(options)


def test_english_proxy_still_has_russian_display_name(api):
    client, _ = api
    options = client.post("/users/me/ingredients/resolve", json={"name": "baked salmon"}).json()["options"]
    option, = options
    assert option["status"] == "estimated"
    assert option["name_ru"] == "Лосось атлантический фермерский запечённый"
    assert option["estimate_basis"]
    assert (option["state"], option["source_state"]) == ("baked", "cooked")


def test_opening_estimate_preserves_explicit_requested_variant(api):
    client, _ = api
    options = client.post("/users/me/ingredients/resolve", json={
        "name": "Кабачок запечённый", "state": "baked", "current_food_id": "mm-pilot-7127",
    }).json()["options"]
    assert {(o["state"], o["status"]) for o in options} == {
        ("raw", "exact"), ("boiled", "exact"), ("baked", "estimated"),
    }
    estimated = next(o for o in options if o["status"] == "estimated")
    assert estimated["food_id"] == "mm-pilot-7127"
    assert estimated["source_state"] == "boiled"


def test_editing_first_and_middle_profiles_keeps_order_through_save(api):
    client, _ = api
    ingredients = {
        "chicken meat": {"grams": 160, "state": "cooked", "nutrition_context": "prepared_dish"},
        "rice": {"grams": 200, "state": "cooked", "nutrition_context": "prepared_dish"},
        "zucchini": {"grams": 100, "state": "baked", "nutrition_context": "prepared_dish"},
    }
    assert client.post("/users/me/meals/save", json={"ingredients": ingredients, "source_type": "text"}).status_code == 200
    date = datetime.now(timezone.utc).date().isoformat()
    meal, = client.get("/users/me/meals/day", params={"date": date}).json()["items"]
    assert [row["item_name"] for row in meal["items"]] == list(ingredients)
    chicken, rice, zucchini = meal["items"]
    options = client.post("/users/me/ingredients/resolve", json={"name": "курица", "current_food_id": "mm-food-3601"}).json()["options"]
    fried = next(option for option in options if option["food_id"] == "mm-food-5394")
    options = client.post("/users/me/ingredients/resolve", json={"name": "рис", "current_food_id": "mm-pilot-6636"}).json()["options"]
    dry = next(option for option in options if option["food_id"] == "mm-pilot-4730")
    changed = {
        fried["name"]: {"grams": 160, "state": fried["state"], "selected_food_id": fried["food_id"], "meal_item_id": chicken["id"], "rematch": True},
        dry["name"]: {"grams": 200, "state": dry["state"], "selected_food_id": dry["food_id"], "meal_item_id": rice["id"], "rematch": True},
        "zucchini": {"grams": 100, "state": "baked", "meal_item_id": zucchini["id"], "nutrition_context": "prepared_dish"},
    }
    path = f"/users/me/meals/{meal['id']}"
    preview = client.post(f"{path}/recalculate", json={"ingredients": changed}).json()
    assert list(preview["ingredients"]) == list(changed)
    assert preview["nutrition"]["calories"] == pytest.approx(1095.4)
    assert client.patch(path, json={"ingredients": preview["ingredients"]}).status_code == 200
    reopened, = client.get("/users/me/meals/day", params={"date": date}).json()["items"]
    assert [row["nutrition_match"]["food_id"] for row in reopened["items"]] == ["mm-food-5394", "mm-pilot-4730", "mm-pilot-7127"]
    assert [row["ingredient_state"] for row in reopened["items"]] == ["fried", "dry", "baked"]
    assert reopened["calories"] == pytest.approx(1095.4)


@pytest.mark.parametrize(("query", "expected"), [
    ("сыр", {"mm-pilot-0591", "mm-pilot-0448", "mm-food-0567", "mm-food-2000"}),
    ("cheese", {"mm-pilot-0591", "mm-pilot-0448", "mm-food-0567", "mm-food-2000"}),
    ("орех", {"mm-food-1387", "mm-pilot-1318", "mm-pilot-0538", "mm-food-1343"}),
    ("бразильский", {"mm-food-1387"}),
    ("бразил", {"mm-food-1387"}),
    ("сыр га", {"mm-food-0567"}),
    ("чедд", {"mm-pilot-0448"}),
])
def test_manual_partial_catalog_search(api, catalog, query, expected):
    client, _ = api
    response = client.post("/users/me/ingredients/resolve", json={"name": query})
    assert response.status_code == 200
    options = response.json()["options"]
    ids = {option["food_id"] for option in options}
    assert expected <= ids
    assert len(ids) == len(options)
    assert all(o["status"] == "exact" for o in options)
    assert all(o["name"] == catalog.rows[o["food_id"]]["name_en"] for o in options)
    if query in {"сыр", "cheese"}:
        assert all(catalog.rows[o["food_id"]]["source_name"].startswith("Cheese,") for o in options)
    if query in {"бразильский", "бразил", "сыр га", "чедд"}:
        assert ids == expected
    automatic = catalog.resolve(query, "unknown", "prepared_dish")
    if query in {"сыр", "cheese"}:
        assert (automatic["food_id"], automatic["status"]) == ("mm-food-0567", "estimated")
    else:
        assert automatic["food_id"] is None


def test_partial_search_explicit_selection_can_be_saved(api):
    client, _ = api
    options = client.post("/users/me/ingredients/resolve", json={"name": "бразил"}).json()["options"]
    option, = options
    preview = client.post("/meals/recalculate", json={"ingredients": {
        option["name"]: {"grams": 30, "state": option["state"], "selected_food_id": option["food_id"]},
    }}).json()
    assert preview["nutrition"]["calories"] == pytest.approx(option["calories_per_100g"] * .3)
    assert client.post("/users/me/meals/save", json={"ingredients": preview["ingredients"]}).status_code == 200
    diary = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
    assert diary["items"][0]["items"][0]["nutrition_match"]["food_id"] == "mm-food-1387"


@pytest.mark.parametrize("query", ["сырой неизвестный продукт", "помидоры черри", "картофель жареный", "шампиньоновое пюре", "с"])
def test_partial_search_does_not_invent_profiles(api, query):
    client, _ = api
    assert client.post("/users/me/ingredients/resolve", json={"name": query}).json()["options"] == []


@pytest.mark.parametrize(("name", "source_id", "state"), [
    ("помидор жёлтый", "55", "raw"),
    ("кинза", "1720", "raw"),
    ("семена кориандра", "1357", "dry"),
    ("заправка цезарь", "3332", "as_sold"),
    ("молочный шоколад", "1238", "as_sold"),
    ("белый шоколад", "1161", "as_sold"),
    ("картофель фри", "4731", "fried"),
    ("хашбраун домашний", "2631", "fried"),
    ("гамбургер с овощами", "7191", "prepared"),
    ("чизбургер с овощами", "7065", "prepared"),
    ("кекс классический", "6668", "baked"),
    ("торт шоколадный с глазурью", "7079", "baked"),
    ("куриное бедро тушёное без кожи", "5728", "stewed"),
])
def test_expanded_catalog_exact_source(catalog, name, source_id, state):
    match = catalog.resolve(name, "unknown", "manual")
    assert match["food_id"] is not None
    row = catalog.rows[match["food_id"]]
    assert (row["source_id"], row["state"]) == (source_id, state)


def test_added_profiles_are_original_per100g_without_brand_or_changed_values(catalog):
    import csv
    root = Path(__file__).parents[1]
    raw = {row[""]: row for row in csv.DictReader((root / "data/nutrition.csv").open(encoding="utf-8-sig"))}
    assert len(catalog.rows) > 420
    for row in catalog.rows.values():
        src = raw[row["source_id"]]
        assert row["basis_g"] == "100" and src["serving_size"] == "100 g"
        assert row["source_name"] == src["name"]
        assert all(row[field] == src[field] for field in catalog.fields)


@pytest.mark.parametrize("query,expected", [
    ("заправка", {"2860", "3332", "4166", "2319"}),
    ("кориандр", {"1357", "1720", "745"}),
    ("шоколад", {"2538", "1238", "1161"}),
    ("кекс", {"6668", "6285", "6133"}),
    ("торт", {"4796", "7079"}),
    ("бургер", {"7191", "7065"}),
    ("гречневая каша", {"1601"}),
    ("кокос", {"1280"}),
])
def test_expanded_manual_search_suggestions(catalog, query, expected):
    options = catalog.editor_options(query, "unknown")
    assert expected <= {catalog.rows[o["food_id"]]["source_id"] for o in options}


def test_expanded_catalog_does_not_invent_missing_variants(catalog):
    for query in ("помидоры черри", "картофель жареный", "рисовая каша"):
        assert catalog.editor_options(query, "unknown") == []
    for query in ("заправка", "бургер", "кориандр"):
        assert catalog.resolve(query, "unknown", "prepared_dish")["food_id"] is None

@pytest.mark.parametrize(("name", "state", "source_id", "kcal"), [
    ("cheese", "unknown", "567", 356),
    ("сыр", "unknown", "567", 356),
    ("sausage", "unknown", "1118", 278),
    ("sausages", "cooked", "1118", 278),
    ("сосиски", "boiled", "4006", 298),
    ("сосиски", "fried", "3837", 302),
    ("frankfurter", "grilled", "3837", 302),
])
def test_generic_photo_profiles_are_estimates(catalog, name, state, source_id, kcal):
    result = catalog_entries({name: {"grams": 100, "state": state,
                                    "nutrition_context": "prepared_dish"}}, catalog)[name]
    match = result["nutrition_match"]
    assert match["status"] == "estimated"
    assert match["source_id"] == source_id
    assert "вид не уточнён" in match["display_name_ru"]
    assert match["estimate_basis_ru"]
    assert result["nutrients"]["calories"]["value"] == kcal
    if state == "fried":
        assert match["source_state"] == "grilled"
        assert "жареные" in match["display_name_ru"]


def test_generic_search_offers_variants_even_after_automatic_estimate(api):
    client, _ = api
    for query, source_ids in [
        ("сыр", {"567", "591", "448", "2000"}),
        ("сосиски", {"340", "1118", "4006", "3837", "140", "210", "329", "1119"}),
    ]:
        response = client.post("/users/me/ingredients/resolve", json={"name": query})
        assert response.status_code == 200
        options = response.json()["options"]
        assert {o["food_id"] for o in options} >= {f"mm-food-{int(sid):04}" if sid not in {"591","448"} else f"mm-pilot-{int(sid):04}" for sid in source_ids}
        assert all(o["status"] == "exact" for o in options)
    for label, food_id in [
        ("Сыр (вид не уточнён)", "mm-food-0567"),
        ("Сосиски жареные (вид не уточнён)", "mm-food-3837"),
    ]:
        options = client.post("/users/me/ingredients/resolve", json={
            "name": label, "state": "fried" if "жареные" in label else "unknown",
            "current_food_id": food_id,
        }).json()["options"]
        assert len(options) >= 8


def test_generic_photo_plate_can_be_corrected_and_preserves_snapshot(api, catalog):
    client, _ = api
    body = {"ingredients": {
        "sausages": {"grams": 170, "state": "fried", "nutrition_context": "prepared_dish"},
        "cucumber": {"grams": 130, "state": "raw", "nutrition_context": "prepared_dish"},
        "rye bread": {"grams": 55, "state": "unknown", "nutrition_context": "prepared_dish"},
        "cheese": {"grams": 60, "state": "unknown", "nutrition_context": "prepared_dish"},
    }}
    preview = client.post("/meals/recalculate", json=body).json()
    assert preview["nutrition_complete"]
    assert preview["ingredients"]["cheese"]["nutrients"]["calories"]["value"] == pytest.approx(213.6)
    assert preview["ingredients"]["sausages"]["nutrients"]["calories"]["value"] == pytest.approx(513.4)
    assert client.post("/users/me/meals/save", json={"ingredients": preview["ingredients"]}).status_code == 200
    meal, = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()["items"]
    assert "вид не уточнён" in meal["items"][0]["display_name"]
    assert "вид не уточнён" in meal["items"][-1]["display_name"]
    cheese = meal["items"][-1]
    options = client.post("/users/me/ingredients/resolve", json={"name": cheese["display_name"], "current_food_id": cheese["nutrition_match"]["food_id"]}).json()["options"]
    feta = next(o for o in options if o["food_id"] == "mm-pilot-0591")
    replacement = client.post(f"/users/me/meals/{meal['id']}/recalculate",json={"ingredients":{
        feta["name"]: {"grams":60,"state":feta["state"],"selected_food_id":feta["food_id"],"meal_item_id":cheese["id"],"rematch":True},
    }}).json()
    assert next(iter(replacement["ingredients"].values()))["nutrition_match"]["status"] == "exact"


@pytest.mark.parametrize(("name","state","source_id"),[
    ("chicken frankfurter","unknown","140"), ("сосиски куриные","unknown","140"),
    ("pork frankfurter","unknown","329"), ("gauda","unknown","567"),
])
def test_specific_names_are_not_substituted(catalog,name,state,source_id):
    # The canonical name Gouda is already a supported English name.
    query = "gouda" if name == "gauda" else name
    match = catalog.resolve(query,state,"manual")
    assert match["status"] == "exact"
    assert catalog.rows[match["food_id"]]["source_id"] == source_id

@pytest.mark.parametrize(("name", "state", "source_id", "kcal"), [
    ("ground beef", "unknown", "4045", 240),
    ("говяжий фарш", "cooked", "4045", 240),
    ("фарш говяжий", "cooked", "4045", 240),
    ("beef mince", "fried", "6383", 256),
    ("ground beef", "raw", "3043", 215),
    ("milk", "unknown", "7262", 50),
    ("молоко", "unknown", "7262", 50),
    ("cottage cheese", "unknown", "2678", 81),
    ("маффин", "baked", "6668", 296),
])
def test_prepared_generic_profile_uses_reviewed_default(api, name, state, source_id, kcal):
    client, _ = api
    result = client.post("/meals/recalculate", json={"ingredients": {
        name: {"grams": 100, "state": state, "nutrition_context": "prepared_dish"},
    }}).json()
    entry = result["ingredients"][name]
    assert entry["nutrition_match"]["status"] == "estimated"
    assert entry["nutrition_match"]["source_id"] == source_id
    assert result["nutrition"]["calories"] == kcal
    assert result["nutrition_complete"] is True


@pytest.mark.parametrize(("name", "state"), [
    ("фарш", "cooked"), ("ground pork", "cooked"), ("ground beef", "canned"),
    ("ground beef 20% fat", "fried"), ("tuna", "canned"), ("salad dressing", "unknown"),
])
def test_generic_defaults_never_guess_species_or_unconfirmed_composition(catalog, name, state):
    match = catalog.resolve(name, state, "prepared_dish")
    assert match["food_id"] is None


def test_generic_beef_editor_retains_all_six_options(api):
    client, _ = api
    result = client.post("/users/me/ingredients/resolve", json={
        "name": "говяжий фарш", "current_food_id": "mm-pilot-4045", "state": "cooked",
    }).json()
    assert {row["food_id"] for row in result["options"]} == {
        "mm-pilot-3042", "mm-pilot-3043", "mm-pilot-3121",
        "mm-pilot-6343", "mm-pilot-6383", "mm-pilot-4045",
    }


def test_personal_food_create_search_access_and_diary(api):
    client, engine = api
    name = "Шампиньоновое пюре"
    values = {"calories": 80, "proteins": 4.5, "fats": 3.2, "carbohydrates": 8}
    body = {"name": name, **values}
    created = client.post("/users/me/ingredients/personal", json=body)
    assert created.status_code == 200
    food_id = created.json()["food_id"]
    assert food_id.startswith("personal:")
    assert client.post("/users/me/ingredients/personal", json=body).json()["food_id"] == food_id
    own = client.post("/users/me/ingredients/resolve", json={"name": "шампиньоновое"}).json()["options"]
    assert any(o["food_id"] == food_id for o in own)
    entries = {name: {"grams": 150, "state": "unknown", "selected_food_id": food_id}}
    preview = client.post("/users/me/meals/recalculate", json={"ingredients": entries}).json()
    assert preview["nutrition"]["calories"] == 120
    assert preview["nutrition_complete"] is True
    assert preview["ingredients"][name]["nutrients"]["iron"]["value"] is None
    with Session(engine) as db:
        db.add(User(id=2, telegram_id=102, timezone="UTC"))
        db.commit()
    token, _ = create_access_token(2)
    other = {"Authorization": f"Bearer {token}"}
    assert not any(o["food_id"] == food_id for o in client.post("/users/me/ingredients/resolve", headers=other, json={"name": name}).json()["options"])
    foreign = client.post("/users/me/meals/recalculate", headers=other, json={"ingredients": entries}).json()
    assert foreign["nutrition"]["calories"] is None
    public = client.post("/meals/recalculate", json={"ingredients": entries}).json()
    assert public["nutrition"]["calories"] is None
    assert client.post("/users/me/meals/save", json={"ingredients": preview["ingredients"], "source_type": "text"}).status_code == 200
    day = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
    meal = day["items"][0]
    assert meal["calories"] == 120
    rows = meal["items"]
    assert rows[0]["nutrition_match"]["food_id"] == food_id
    assert rows[0]["nutrition_match"]["source"] == "personal_manual"
    entries[name]["grams"] = 200
    assert client.patch(f"/users/me/meals/{meal['id']}", json={"ingredients": entries}).status_code == 200
    day = client.get("/users/me/meals/day", params={"date": datetime.now(timezone.utc).date().isoformat()}).json()
    assert day["items"][0]["calories"] == 160


def test_personal_food_invalid_values_rejected(api):
    client, _ = api
    assert client.post("/users/me/ingredients/personal", json={"name": "Тест", "calories": -1, "proteins": 0, "fats": 0, "carbohydrates": 0}).status_code == 422


def test_personal_estimate_uses_existing_quota_and_signed_source(api, monkeypatch):
    client, engine = api
    from app.routers import users
    mock = Mock(return_value={"calories": 80, "proteins": 4, "fats": 3, "carbohydrates": 8})
    monkeypatch.setattr(users, "estimate_personal_macros", mock)
    check, record = Mock(), Mock()
    monkeypatch.setattr(users, "check_text_ai_limits", check)
    monkeypatch.setattr(users, "record_text_ai_usage", record)
    result = client.post("/users/me/ingredients/estimate", json={"name": "Пюре шампиньонов"})
    assert result.status_code == 200
    data = result.json()
    mock.assert_called_once_with("Пюре шампиньонов")
    check.assert_called_once()
    record.assert_called_once()
    personal = client.post("/users/me/ingredients/personal", json={"name": "Пюре шампиньонов", **data["macros"], "estimate_token": data["estimate_token"]}).json()
    assert personal["source"] == "personal_ai"
    corrected = client.post("/users/me/ingredients/personal", json={"name": "Пюре шампиньонов", **data["macros"], "calories": 90, "estimate_token": data["estimate_token"]}).json()
    assert corrected["source"] == "personal_manual"
    record.assert_called_once()


def test_personal_analytics_aggregates_only_at_least_three_accounts(api):
    client, engine = api
    from app.services.personal_foods import PersonalFoodInput, create_personal_food, catalog_gaps
    assert client.get("/admin/nutrition/catalog-gaps").status_code == 403
    with Session(engine) as db:
        db.add_all([User(id=2, telegram_id=102), User(id=3, telegram_id=103)])
        db.commit()
        private = PersonalFoodInput(name="Редкое личное блюдо", calories=80, proteins=4, fats=3, carbohydrates=8)
        shared = PersonalFoodInput(name="Популярное пюре", calories=80, proteins=4, fats=3, carbohydrates=8)
        create_personal_food(db, 1, private)
        for owner in (1, 2, 3):
            create_personal_food(db, owner, shared)
        result = catalog_gaps(db)
        assert result["personal_products"] == [{"name": "популярное пюре", "count": 3, "accounts": 3}]
        assert result["saved_unresolved"] == []


def test_personal_estimate_quota_error_never_calls_model(api, monkeypatch):
    from app.routers import users
    from fastapi import HTTPException
    client, _ = api
    model = Mock()
    monkeypatch.setattr(users, "estimate_personal_macros", model)
    monkeypatch.setattr(users, "check_text_ai_limits", Mock(side_effect=HTTPException(429, "Лимит исчерпан")))
    assert client.post("/users/me/ingredients/estimate", json={"name": "Пюре шампиньонов"}).status_code == 429
    model.assert_not_called()
    assert client.post("/users/me/ingredients/personal", json={"name": "Пюре шампиньонов", "calories": 80, "proteins": 4, "fats": 3, "carbohydrates": 8}).status_code == 200

@pytest.mark.parametrize(("name", "state"), [
    ("финики", "unknown"), ("финик", "unknown"),
    ("dates", "unknown"), ("date", "as_sold"),
    ("финики сушёные", "unknown"), ("dates", "dry"),
])
def test_generic_dates_are_calculated_without_inventing_variety(api, name, state):
    client, _ = api
    response = client.post("/meals/recalculate", json={"ingredients": {
        name: {"grams": 45, "state": state, "nutrition_context": "prepared_dish"},
    }})
    assert response.status_code == 200
    result = response.json()
    entry = result["ingredients"][name]
    match = entry["nutrition_match"]
    assert match["food_id"] == "mm-pilot-0493"
    assert match["source_state"] == "as_sold"
    assert match["status"] == "estimated"
    assert match["display_name_ru"] == "Финики (сорт не уточнён)"
    assert match["estimate_basis_ru"]
    assert result["nutrition"]["calories"] == pytest.approx(124.65)
    assert result["nutrition_complete"]


@pytest.mark.parametrize(("food_id", "kcal"), [
    ("mm-pilot-0493", 124.65), ("mm-pilot-0323", 126.9),
])
def test_date_editor_selection_recalculates_both_varieties(api, food_id, kcal):
    client, _ = api
    options = client.post("/users/me/ingredients/resolve", json={"name": "финики"}).json()["options"]
    assert {o["food_id"] for o in options} == {"mm-pilot-0493", "mm-pilot-0323"}
    option = next(o for o in options if o["food_id"] == food_id)
    response = client.post("/meals/recalculate", json={"ingredients": {
        option["name"]: {"grams": 45, "state": option["state"], "selected_food_id": food_id,
                         "nutrition_context": "manual", "name_translated": option["name_ru"], "rematch": True},
    }})
    assert response.status_code == 200
    result = response.json()
    entry = result["ingredients"][option["name"]]
    assert entry["nutrition_match"]["food_id"] == food_id
    assert entry["nutrition_match"]["status"] == "exact"
    assert result["nutrition"]["calories"] == pytest.approx(kcal)
    assert result["nutrition_complete"]
