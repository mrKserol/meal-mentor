"""Multilingual meal payload parsing and item specs."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.core.use_cases.meal_analysis import (
    _build_meal_items,
    _meal_result_from_vision_dict,
    enrich_meal_display_fields,
)
from app.infrastructure.ai import openai_client, openai_food_client
from app.infrastructure.ai.openai_food_client import OpenAIVisionService, _normalize_model_json


def test_normalize_model_json_keeps_translated_fields() -> None:
    raw = {
        "prediction": "Pasta with beef",
        "prediction_translated": "Паста с говядиной",
        "prediction_language": "ru",
        "ingredients": {
            "ground beef": {
                "grams": 100,
                "state": "fried",
                "name_translated": "говяжий фарш",
                "name_language": "ru",
            }
        },
        "confidence": 0.8,
    }
    ingredients, conf = _normalize_model_json(raw)
    assert conf == 0.8
    assert ingredients["ground beef"]["grams"] == 100
    assert ingredients["ground beef"]["state"] == "fried"
    assert ingredients["ground beef"]["name_translated"] == "говяжий фарш"
    assert ingredients["ground beef"]["name_language"] == "ru"


def test_meal_result_from_vision_dict_translated_prediction() -> None:
    out = {
        "status": "success",
        "ingredients": {"rice": {"grams": 100, "state": "cooked"}},
        "confidence": 0.9,
        "prediction": "Rice bowl",
        "prediction_translated": "Рис",
        "prediction_language": "RU",
    }
    result = _meal_result_from_vision_dict(out)
    assert result.status == "success"
    assert result.prediction == "Rice bowl"
    assert result.prediction_translated == "Рис"
    assert result.prediction_language == "ru"


def test_build_meal_items_legacy_numeric() -> None:
    class _StubNutrition:
        is_available = False
        aliases = None

        def search(self, *args, **kwargs):
            return []

    items = _build_meal_items({"rice": 100}, _StubNutrition())  # type: ignore[arg-type]
    assert len(items) == 1
    assert items[0]["item_name"] == "rice"
    assert items[0].get("name_translated") is None


def test_enrich_meal_display_fields_legacy_text_shape() -> None:
    result = enrich_meal_display_fields(
        _meal_result_from_vision_dict(
            {
                "status": "success",
                "ingredients": {
                    "buckwheat": {"grams": 180, "state": "cooked"},
                    "chicken breast": {"grams": 120, "state": "fried"},
                },
                "confidence": 0.76,
                "prediction": "Гречка с курицей",
                "prediction_translated": None,
                "prediction_language": None,
            }
        ),
        user_language="ru",
    )
    assert result.prediction_translated == "Гречка с курицей"
    assert result.ingredients["buckwheat"]["name_translated"] == "гречка"


def test_build_meal_items_with_name_translated() -> None:
    class _StubNutrition:
        is_available = False
        aliases = None

        def search(self, *args, **kwargs):
            return []

    ingredients = {
        "rice": {
            "grams": 100,
            "state": "cooked",
            "name_translated": "рис",
            "name_language": "ru",
        }
    }
    items = _build_meal_items(ingredients, _StubNutrition())  # type: ignore[arg-type]
    assert items[0]["item_name"] == "rice"
    assert items[0]["name_translated"] == "рис"
    assert items[0]["name_language"] == "ru"


def test_photo_messages_include_user_comment() -> None:
    service = OpenAIVisionService(api_key="test", photo_prompt="PHOTO_PROMPT")

    messages = service._build_photo_messages("abc", user_comment="это цикорий, не кофе")
    text_blocks = [part["text"] for part in messages[0]["content"] if part["type"] == "text"]

    assert "это цикорий, не кофе" in text_blocks[0]
    assert "отдавай приоритет комментарию" in text_blocks[0]


@pytest.mark.parametrize(
    ("photo_model", "photo_options"),
    [
        ("gpt-6-luna", {"max_completion_tokens": 1024, "reasoning_effort": "low"}),
        ("gpt-4o-mini", {"max_tokens": 1024, "temperature": 0.01}),
    ],
)
def test_meal_requests_use_model_for_each_input(monkeypatch, photo_model, photo_options) -> None:
    monkeypatch.setattr(openai_food_client, "OPENAI_PHOTO_MODEL", photo_model)
    monkeypatch.setattr(openai_food_client, "OPENAI_TEXT_MODEL", "gpt-4o", raising=False)
    client = Mock()
    create = client.chat.completions.create
    create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients": {"rice": 100}}'))]
    )
    monkeypatch.setattr(openai_client, "create_openai_client", Mock(return_value=client))
    service = OpenAIVisionService(api_key="test")

    assert service.analyze_image("abc")["ingredients"] == {"rice": 100}
    assert service.analyze_image_with_user_text("abc", "это рис")["ingredients"] == {"rice": 100}
    assert service.analyze_text("рис")["ingredients"] == {"rice": 100}

    photo_payload, clarification_payload, text_payload = [call.kwargs for call in create.call_args_list]
    assert "это рис" in clarification_payload["messages"][0]["content"][0]["text"]
    for payload in (photo_payload, clarification_payload):
        messages = payload.pop("messages")
        assert messages[0]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,abc"
        assert payload == {"model": photo_model, **photo_options}

    assert "рис" in text_payload.pop("messages")[0]["content"]
    assert text_payload == {"model": "gpt-4o", "max_tokens": 1024, "temperature": 0.01}


def test_timeweb_key_routes_all_meal_requests(monkeypatch) -> None:
    monkeypatch.setattr(openai_client, "OPENAI_API_KEY", "existing-openai-key")
    monkeypatch.setattr(openai_client, "TIMEWEB_AI_TOKEN", "timeweb-key")
    openai_factory = Mock()
    timeweb_factory = Mock()
    monkeypatch.setattr(openai_client, "create_openai_client", openai_factory)
    monkeypatch.setattr(openai_client, "create_timeweb_ai_client", timeweb_factory)

    photo_completion = timeweb_factory.return_value.chat.completions.create
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients": {"rice": 100}}'))]
    )
    photo_completion.return_value = response
    service = OpenAIVisionService()

    assert service.analyze_text("рис")["ingredients"] == {"rice": 100}
    assert service.analyze_image("abc")["ingredients"] == {"rice": 100}
    assert service.analyze_image_with_user_text("abc", "это рис")["ingredients"] == {"rice": 100}

    openai_factory.assert_not_called()
    timeweb_factory.assert_called_once_with("timeweb-key")
    assert photo_completion.call_count == 3
    text_call, *photo_calls = photo_completion.call_args_list
    assert text_call.kwargs["model"] == "openai/gpt-6-luna"
    assert text_call.kwargs["max_completion_tokens"] == 1024
    assert text_call.kwargs["reasoning_effort"] == "low"
    assert "temperature" not in text_call.kwargs and "max_tokens" not in text_call.kwargs
    for call in photo_calls:
        assert call.kwargs["model"] == "openai/gpt-6-luna"
        assert call.kwargs["max_completion_tokens"] == 1024
        assert call.kwargs["reasoning_effort"] == "low"
        assert call.kwargs["messages"][0]["content"][1]["image_url"]["url"] == "data:image/jpeg;base64,abc"


def test_text_correction_prompt_includes_previous_result_and_history() -> None:
    captured: dict[str, object] = {}

    class _FakeCompletions:
        def create(self, **kwargs):
            captured.update(kwargs)

            class _Message:
                content = """
                {
                  "prediction": "Buckwheat with eggs",
                  "prediction_translated": "Гречка с яйцами",
                  "prediction_language": "ru",
                  "ingredients": {
                    "buckwheat": {"grams": 200, "state": "cooked", "name_translated": "гречка", "name_language": "ru"}
                  },
                  "confidence": 0.9
                }
                """

            class _Choice:
                message = _Message()

            class _Response:
                choices = [_Choice()]

            return _Response()

    class _FakeChat:
        completions = _FakeCompletions()

    class _FakeClient:
        chat = _FakeChat()

    service = OpenAIVisionService(api_key="test", text_prompt="TEXT_PROMPT")
    service.ai.openai = _FakeClient()  # type: ignore[assignment]

    result = service.analyze_text(
        "гречка и 2 яйца",
        previous_ingredients={"buckwheat": {"grams": 150, "state": "cooked"}},
        previous_prediction="Buckwheat",
        correction="яиц было 3",
        correction_history=["яиц было 3"],
    )

    body = captured["messages"][0]["content"]  # type: ignore[index]
    assert "Original meal description" in body
    assert "Previous AI recognition" in body
    assert "яиц было 3" in body
    assert result["status"] == "success"

def test_text_luna_fallback_uses_compatible_request_options(monkeypatch):
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients":{"rice":100}}'))]
    )
    monkeypatch.setattr(openai_client, "create_openai_client", Mock(return_value=client))
    service = OpenAIVisionService(api_key="test")
    assert service.analyze_text("рис")["status"] == "success"
    request = client.chat.completions.create.call_args.kwargs
    assert request["model"] == "gpt-6-luna"
    assert request["max_completion_tokens"] == 1024
    assert request["reasoning_effort"] == "low"
    assert "max_tokens" not in request and "temperature" not in request


def test_v4_preferred_names_are_real_english_aliases_and_cover_catalog(monkeypatch):
    from app.core.prompts import preferred_catalog_names
    from app.core.use_cases.catalog_nutrition import active_catalog
    from app.infrastructure.nutrition.nutrition_v4_lookup import normalize
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    monkeypatch.delenv("NUTRITION_V4_PATH", raising=False)
    monkeypatch.delenv("NUTRITION_PROMPT_VOCABULARY", raising=False)
    catalog = active_catalog()
    names = preferred_catalog_names(catalog)
    assert len(names) == len({row["food_key"] for row in catalog.rows.values()})
    assert len(set(map(normalize, names))) == len(names)
    grouped = [{row["food_key"] for row in catalog.index[normalize(name)].values()} for name in names]
    assert all(len(keys) == 1 for keys in grouped)
    assert set.union(*grouped) == {row["food_key"] for row in catalog.rows.values()}
    assert len(", ".join(names)) < 6500
    assert {"rice", "buckwheat", "zucchini", "cola zero", "water"} <= {x.casefold() for x in names}
    assert {"feta", "feta cheese"} & {x.casefold() for x in names}
    service = OpenAIVisionService(api_key="test")
    for prompt in (service.photo_prompt, service.text_prompt):
        assert "Preferred catalog vocabulary" in prompt
        assert ", ".join(names) in prompt
        assert "not a whitelist" in prompt
        assert len(prompt) < 12000
    monkeypatch.setenv("NUTRITION_PROMPT_VOCABULARY", "false")
    disabled = OpenAIVisionService(api_key="test")
    assert "Preferred catalog vocabulary" not in disabled.photo_prompt
    assert "Preferred catalog vocabulary" not in disabled.text_prompt


def test_vocab_does_not_change_explicit_prompts_or_legacy(monkeypatch):
    monkeypatch.setenv("NUTRITION_PROVIDER", "legacy")
    service = OpenAIVisionService(api_key="test")
    assert "Preferred catalog vocabulary" not in service.photo_prompt
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    service = OpenAIVisionService(api_key="test", photo_prompt="PHOTO_PROMPT", text_prompt="TEXT_PROMPT")
    assert service.photo_prompt == "PHOTO_PROMPT"
    assert service.text_prompt == "TEXT_PROMPT"


def test_compact_prompts_preserve_recognition_contract():
    from app.core.prompts import PHOTO_PROMPT, TEXT_PROMPT
    for prompt in (PHOTO_PROMPT, TEXT_PROMPT):
        assert len(prompt) < 7000
        assert "grams" in prompt and "state" in prompt and "unknown" in prompt
        for term in ("prediction_translated", "name_language", "confidence", "JSON",
                     "coconut water", "coca cola zero", "kombucha", "beef tallow",
                     "chocolate truffle", "mixed vegetables", "milk tea", "sesame seeds"):
            assert term in prompt
    assert "only the visible" in PHOTO_PROMPT.lower()
    assert "do not invent" in PHOTO_PROMPT.lower()
    assert "provided weight" in TEXT_PROMPT.lower()


def test_food_usage_logging_counts_only(monkeypatch, caplog):
    import logging
    client = Mock()
    client.chat.completions.create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients":{"rice":100}}'))],
        usage=SimpleNamespace(prompt_tokens=3456, completion_tokens=456,
                              prompt_tokens_details=SimpleNamespace(cached_tokens=1024),
                              completion_tokens_details=SimpleNamespace(reasoning_tokens=123)),
    )
    monkeypatch.setattr(openai_client, "create_openai_client", Mock(return_value=client))
    with caplog.at_level(logging.INFO):
        service = OpenAIVisionService(api_key="test")
        assert service.analyze_text("my-private-test-meal")["status"] == "success"
    assert "meal_ai_usage" in caplog.text
    for value in ("prompt_tokens=3456", "completion_tokens=456", "cached_tokens=1024", "reasoning_tokens=123"):
        assert value in caplog.text
    assert "my-private-test-meal" not in caplog.text and "rice" not in caplog.text


@pytest.mark.parametrize("serving_state", ["as_sold", "ready_to_drink", "prepared"])
def test_nonspecific_serving_states_do_not_break_recognition(serving_state, monkeypatch):
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    raw = {"ingredients": {
        "rice": {"grams": 200, "state": "boiled"},
        "water": {"grams": 100, "state": serving_state},
    }}
    entries, _ = _normalize_model_json(raw)
    assert entries["rice"]["state"] == "boiled"
    assert entries["water"]["state"] == "unknown"
    result = _meal_result_from_vision_dict({"status": "success", "ingredients": entries}).to_api_dict()
    assert result["nutrition"]["calories"] == 260
    assert result["ingredients"]["water"]["nutrients"]["calories"]["value"] == 0


def test_preparation_prompt_distinguishes_drinks_from_cooking_state():
    from app.core.prompts import PHOTO_PROMPT, TEXT_PROMPT
    for prompt in (PHOTO_PROMPT, TEXT_PROMPT):
        assert '"water" with state "unknown"' in prompt
        assert 'as_sold, ready_to_drink, prepared' not in prompt
