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
from app.infrastructure.ai import openai_food_client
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
    monkeypatch.setattr(openai_food_client, "OPENAI_MODEL", "gpt-4o")
    client = Mock()
    create = client.chat.completions.create
    create.return_value = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients": {"rice": 100}}'))]
    )
    monkeypatch.setattr(openai_food_client, "create_openai_client", Mock(return_value=client))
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


def test_timeweb_key_routes_only_photo_requests(monkeypatch) -> None:
    monkeypatch.setattr(openai_food_client, "OPENAI_API_KEY", "existing-openai-key")
    monkeypatch.setattr(openai_food_client, "OPENAI_MODEL", "gpt-4o")
    monkeypatch.setattr(openai_food_client, "TIMEWEB_AI_TOKEN", "timeweb-key")
    openai_factory = Mock()
    timeweb_factory = Mock()
    monkeypatch.setattr(openai_food_client, "create_openai_client", openai_factory)
    monkeypatch.setattr(openai_food_client, "create_timeweb_ai_client", timeweb_factory)

    text_completion = openai_factory.return_value.chat.completions.create
    photo_completion = timeweb_factory.return_value.chat.completions.create
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ingredients": {"rice": 100}}'))]
    )
    text_completion.return_value = response
    photo_completion.return_value = response
    service = OpenAIVisionService()

    assert service.analyze_text("рис")["ingredients"] == {"rice": 100}
    timeweb_factory.assert_not_called()
    assert service.analyze_image("abc")["ingredients"] == {"rice": 100}
    assert service.analyze_image_with_user_text("abc", "это рис")["ingredients"] == {"rice": 100}

    openai_factory.assert_called_once_with("existing-openai-key")
    timeweb_factory.assert_called_once_with("timeweb-key")
    assert text_completion.call_count == 1
    assert text_completion.call_args.kwargs["model"] == "gpt-4o"
    assert photo_completion.call_count == 2
    for call in photo_completion.call_args_list:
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
    service.client = _FakeClient()  # type: ignore[assignment]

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
