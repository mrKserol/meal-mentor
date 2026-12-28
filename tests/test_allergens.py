import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.services.allergens import LABELS, report, candidates
from app.infrastructure.ai.openai_food_client import OpenAIVisionService
from app.db.models import FeatureUsage, WebMealPhotoOperation

pytest_plugins = ["test_addons"]
CASES = json.loads((Path(__file__).parent / "fixtures/allergen_holdout.json").read_text())


@pytest.mark.parametrize("name,expected", CASES)
def test_frozen_sources(name, expected):
    result = report(set(LABELS), {name: 12}, None)
    assert {w["category"] for w in result["warnings"] if w["level"] == "likely"} == set(expected)


def test_limited_candidates():
    good = {"category": "sesame", "basis": "sauce"}
    assert candidates("bad") is None
    assert candidates(
        [
            None,
            [],
            {},
            {"category": [], "basis": "sauce"},
            {"category": "sesame", "basis": "anything"},
            {"category": "invented", "basis": "recipe"},
            {**good, "reason": "x" * 500},
            good,
            good,
        ]
    ) == [good]
    assert len(candidates([dict(category=k, basis="recipe") for k in LABELS])) <= 6
    assert report({"sesame"}, {"unknown sauce": 30}, None)["uncertain"]
    assert report({"sesame"}, {}, [])["uncertain"]
    assert (
        report({"sesame"}, {"x": {"nutrition_match": {"food_id": "mm-pilot-6973"}}}, [])["warnings"][0][
            "level"
        ]
        == "likely"
    )


def test_private_profile_and_manual_review(store, monkeypatch):
    call, session = store
    profile = "/users/me/profile"
    path = "/users/me/meals/"

    def update(uid, **fields):
        response = call(uid, profile, fields, "PATCH")
        assert response.is_success, response.text
        return response.json()

    assert call(3, "/users/me/entitlements").json()["features"]["allergens_enabled"] is True
    assert not update(3, allergens=["sesame", "milk_protein"])["allergen_check_enabled"]
    assert call(3, profile, {"allergens": ["bad"]}, "PATCH").status_code == 422
    messages = []

    def fake(self, messages_in, **kwargs):
        messages.append(messages_in)
        data = {
            "ingredients": {"cheese": 30, "sauce": 10},
            "possible_allergen_sources": [{"category": "sesame", "basis": "sauce"}],
        }
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(data)))])

    monkeypatch.setattr(OpenAIVisionService, "_create_food_completion", fake)
    body = {"text": "cheese and sauce", "operation_id": str(uuid4())}

    def analyze(uid):
        result = call(uid, path + "analyze-text", body)
        assert result.is_success, result.text
        return result.json()

    off = analyze(3)
    assert "allergen_review" not in off and "possible_allergen_sources" not in off
    assert "possible_allergen_sources" not in str(messages[0])
    update(3, allergen_check_enabled=True)
    assert analyze(3)["allergen_review"]["limited"]
    assert len(messages) == 1
    body["operation_id"] = str(uuid4())
    on = analyze(3)
    assert on["ingredients"] == off["ingredients"] and on.get("nutrition_full") == off.get("nutrition_full")
    assert {w["level"] for w in on["allergen_review"]["warnings"]} == {"likely", "possible"}
    update(4, allergen_check_enabled=True, allergens=["fish"])
    assert not analyze(4)["allergen_review"]["warnings"]
    assert messages[1] == messages[2] and "possible_allergen_sources" in str(messages[1])
    edited = call(
        3,
        path + "recalculate",
        {"ingredients": {"rice": 40}, "possible_allergen_sources": on["possible_allergen_sources"]},
    ).json()
    assert [w["category"] for w in edited["allergen_review"]["warnings"]] == ["sesame"]
    assert update(3, allergen_check_enabled=False)["allergens"] == ["milk_protein", "sesame"]
    assert "allergen_review" not in analyze(3)
    assert len(messages) == 3
    with session() as db:
        assert (
            db.query(FeatureUsage)
            .filter_by(user_id=3, feature_key="daily_ai_requests_limit")
            .one()
            .used_count
            == 2
        )
        assert all("allergen_review" not in x.response for x in db.query(WebMealPhotoOperation))


def test_multicomponent_luna_budget(monkeypatch, caplog):
    import logging
    from unittest.mock import Mock
    from app.infrastructure.ai import openai_client, openai_food_client
    from app.services.allergens import PROMPT

    monkeypatch.setattr(openai_client, "TIMEWEB_AI_TOKEN", "fake")
    monkeypatch.setattr(openai_client, "OPENAI_API_KEY", "")
    for mode in ("TIMEWEB_TEXT_MODEL", "TIMEWEB_PHOTO_MODEL"):
        monkeypatch.setattr(openai_food_client, mode, "openai/gpt-6-luna")
    client = Mock()
    monkeypatch.setattr(openai_client, "create_timeweb_ai_client", lambda *_: client)
    create = client.chat.completions.create
    ingredients = {
        k: {"grams": 15, "state": "raw"}
        for k in (
            "almond",
            "egg",
            "rice",
            "onion",
            "salmon",
            "bread",
            "milk",
            "tomato",
            "lemon",
            "tofu",
            "lettuce",
            "carrot",
        )
    }
    data = {"ingredients": ingredients, "confidence": 0.93}
    prompts = []
    for active, inp, out, cost in [(False, 3000, 400, "0.0692"), (True, 3180, 500, "0.07852")]:
        if active:
            data["possible_allergen_sources"] = [
                {"category": key, "basis": "ingredient"}
                for key in ("eggs", "tree_nuts", "fish", "soy", "citrus", "milk_protein")
            ]
        response = json.dumps(data, separators=(",", ":"))
        create.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=response))],
            usage=SimpleNamespace(prompt_tokens=inp, completion_tokens=out),
        )
        service = OpenAIVisionService(screen_allergens=active)
        with caplog.at_level(logging.INFO):
            for result in [
                service.analyze_image("private-photo"),
                service.analyze_image_with_user_text("private-photo", "private-correction"),
                service.analyze_text("private-text"),
            ]:
                assert len(result["ingredients"]) == 12
                assert ("possible_allergen_sources" in result) == active
        prompts.append((service.photo_prompt, service.text_prompt))
        assert "estimated_rub=" + cost in caplog.text
        assert "private-" not in caplog.text and "almond" not in caplog.text
    assert prompts[1] == tuple(p + PROMPT for p in prompts[0])
    assert create.call_count == 6
    assert all(c.kwargs["max_completion_tokens"] == 1024 for c in create.call_args_list)


@pytest.mark.parametrize(
    "tail",
    [
        "null",
        '"error"',
        '[{"category":"imaginary","basis":"recipe"}]',
        '[{"category":"soy"',
        '[{"category":"milk_protein","basis":"x"}]',
    ],
)
def test_bad_candidate_tail_preserves_meal(tail):
    service = OpenAIVisionService(screen_allergens=True)
    text = '{"ingredients":{"rice":123},"possible_allergen_sources":' + tail + "}"
    if tail == '[{"category":"soy"':
        assert not service._accepts_meal(text)
        return
    assert service._accepts_meal(text)
    parsed = service._parse_content(text)
    assert parsed["ingredients"] == {"rice": 123}
    assert "possible_allergen_sources" not in parsed


def test_v4_food_ids_and_manual_replacement(store, monkeypatch):
    from app.core.use_cases.catalog_nutrition import active_catalog
    from app.services.allergens import FOOD_IDS

    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    catalog = active_catalog()
    assert all(catalog.rows[k]["food_key"] == v for k, v in FOOD_IDS.items())
    call, _ = store
    path = "/users/me/meals/recalculate"
    body = {
        "ingredients": {"egg": {"grams": 50, "state": "boiled"}, "rice": {"grams": 25, "state": "cooked"}}
    }
    baseline = call(3, path, body).json()
    assert call(
        3, "/users/me/profile", {"allergen_check_enabled": True, "allergens": ["eggs", "sesame"]}, "PATCH"
    ).is_success
    on = call(3, path, body).json()
    assert on.pop("allergen_review")["warnings"][0]["category"] == "eggs"
    for payload in (baseline, on):
        for entry in payload["ingredients"].values():
            entry.pop("nutrition_receipt", None)  # includes the time-bound draft expiry
    assert on == baseline and len(on["nutrition_full"]) == 74
    result = call(3, path, {"ingredients": {"tahini": {"grams": 25, "state": "unknown"}}}).json()
    assert [w["category"] for w in result["allergen_review"]["warnings"]] == ["sesame"]


def test_empty_selection_keeps_original_photo_request(store, monkeypatch):
    call, _ = store
    assert call(3, "/users/me/profile", {"allergen_check_enabled": True, "allergens": []}, "PATCH").is_success
    calls = []

    def create(self, messages, **kwargs):
        calls.append(messages)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients":{"rice":10}}'))]
        )

    monkeypatch.setattr(OpenAIVisionService, "_create_food_completion", create)
    response = call(3, "/users/me/meals/analyze", {"image_base64": "YWJj"})
    assert response.is_success and "allergen_review" not in response.json()
    assert calls == [OpenAIVisionService()._build_photo_messages("YWJj")]


def test_uncertain_sources_and_context():
    review = report({"milk_protein", "wheat"}, {"сливочная заправка": 5, "bread": 50}, None)
    assert len(review["warnings"]) == 2 and all(w["level"] == "possible" for w in review["warnings"])
    assert review["uncertain"] and review["limited"]
    assert not report(
        {"wheat"}, {"rice": {"nutrition_match": {"food_key": "wheat", "status": "estimated"}}}, []
    )["warnings"]
    assert report({"dairy"}, {"сыр можно есть": 12}, [])["warnings"][0]["source"] == "строка состава"
    assert not report({"eggs"}, {"yellow pepper": 100, "жёлтый перец": 100}, [])["warnings"]


@pytest.mark.parametrize("item", [{}, *({"grams": v} for v in (None, "bad", "15", -1, 0, True, 50001)), None])
def test_missing_mass_preserves_evidence(item, monkeypatch):
    from app.infrastructure.ai.openai_food_client import _normalize_model_json
    from app.core.use_cases.meal_analysis import _meal_result_from_vision_dict

    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    rows, _ = _normalize_model_json({"ingredients": {"egg": 100, "sesame": item}})
    result = _meal_result_from_vision_dict({"status": "success", "ingredients": rows})
    assert result.ingredients["sesame"]["grams"] is None
    assert result.nutrition_complete is False and result.nutrition.calories is None
    assert len(result.nutrition_full) == 74


def test_restore_weight_date_and_removal(store, monkeypatch):
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    call, session = store
    path = "/users/me/meals/"
    profile = "/users/me/profile"
    assert call(3, profile, {"allergen_check_enabled": True, "allergens": ["sesame"]}, "PATCH").is_success
    hints = [dict(category="sesame", basis=b) for b in ("ingredient", "sauce", "breading")]
    body = dict(
        ingredients={"egg": {"grams": 100, "state": "boiled"}},
        confidence=0.1,
        possible_allergen_sources=hints,
    )

    def preview():
        response = call(3, path + "recalculate", body)
        assert response.is_success, response.text
        return response.json()

    for date in ("2026-01-03", "2026-01-04"):
        body["meal_local_datetime"] = date + "T12:00:00"
        result = preview()
        assert result["possible_allergen_sources"] == hints
        assert result["allergen_review"]["uncertain"]
        assert result["allergen_review"]["warnings"][0]["level"] == "possible"
        body["ingredients"]["egg"]["grams"] += 5
    body["removed_ingredients"] = ["sesame"]
    assert preview()["possible_allergen_sources"] == hints[1:]
    body["removed_ingredients"] = ["rice"]
    assert preview()["possible_allergen_sources"] == hints
    assert call(3, profile, {"allergens": ["fish"]}, "PATCH").is_success
    assert not preview()["allergen_review"]["warnings"]
    body["ingredients"] = {}
    assert preview()["nutrition_complete"] is False


def test_unknown_weight_cache_and_preview(store, monkeypatch):
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    call, session = store
    path = "/users/me/meals/"
    profile = "/users/me/profile"
    assert call(3, profile, {"allergen_check_enabled": True, "allergens": ["sesame"]}, "PATCH").is_success
    calls = []

    def create(self, messages, **kwargs):
        calls.append(messages)
        data = {
            "ingredients": {"egg": {"grams": 100, "state": "boiled"}, "sesame": {"grams": None}},
            "confidence": 0.95,
            "possible_allergen_sources": [],
        }
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(data)))])

    monkeypatch.setattr(OpenAIVisionService, "_create_food_completion", create)
    body = {"text": "test", "operation_id": str(uuid4())}
    result = call(3, path + "analyze-text", body).json()
    assert result["allergen_review"]["warnings"][0]["category"] == "sesame"
    assert result["allergen_review"]["uncertain"]
    assert call(3, profile, {"allergens": ["fish"]}, "PATCH").is_success
    cached = call(3, path + "analyze-text", body).json()
    assert not cached["allergen_review"]["warnings"]
    assert cached["ingredients"]["sesame"]["grams"] is None
    with session() as db:
        operation = db.query(WebMealPhotoOperation).one()
        assert "allergen_review" not in operation.response
        assert operation.response["nutrition_complete"] is False
    rows = cached["ingredients"]
    result = call(3, path + "recalculate", {"ingredients": rows}).json()
    assert result["meal_advice"]["code"] == "clarify"
    assert result["ingredients"]["sesame"]["grams"] is None
    rows["sesame"]["grams"] = 10
    corrected = call(3, path + "recalculate", {"ingredients": rows}).json()
    assert corrected["ingredients"]["sesame"]["grams"] == 10
    assert len(corrected["nutrition_full"]) == 74 and len(calls) == 1
