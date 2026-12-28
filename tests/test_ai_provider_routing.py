from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from openai import APIStatusError

from app.infrastructure.ai import openai_client
from app.services import additive_ai, ai_chat_llm, ingredient_checker


@pytest.fixture
def providers(monkeypatch):
    monkeypatch.setattr(openai_client, "TIMEWEB_AI_TOKEN", "test-timeweb")
    monkeypatch.setattr(openai_client, "OPENAI_API_KEY", "test-openai")
    primary = Mock()
    backup = Mock()
    monkeypatch.setattr(openai_client, "create_timeweb_ai_client", primary)
    monkeypatch.setattr(openai_client, "create_openai_client", backup)
    return primary, backup


def reply(content, *, refusal=None):
    return SimpleNamespace(
        model="openai/gpt-5.4-mini",
        choices=[SimpleNamespace(message=SimpleNamespace(content=content, refusal=refusal))],
    )


def api_error(status):
    response = httpx.Response(status, request=httpx.Request("POST", "https://api.timeweb.ai/v1/chat/completions"))
    return APIStatusError("test provider failure", response=response, body=None)


@pytest.mark.parametrize(
    ("invoke", "content", "model"),
    [
        (lambda: ingredient_checker.analyze_label_from_image_bytes(b"fixture"), '{"status":"success"}', "openai/gpt-4o"),
        (lambda: additive_ai.analyze_additive_label_from_image_bytes(b"fixture"), '{"nutrients":[]}', "openai/gpt-4o"),
        (lambda: ai_chat_llm.generate_ai_chat_reply(user_message="привет", context={}, previous_messages=[]),
         "Привет!", "openai/gpt-5.4-mini"),
    ],
)
def test_label_additive_and_chat_use_timeweb(providers, invoke, content, model):
    primary, backup = providers
    completion = primary.return_value.chat.completions.create
    completion.return_value = reply(content)

    invoke()

    assert completion.call_args.kwargs["model"] == model
    backup.assert_not_called()


@pytest.mark.parametrize("reason", [401, 403, 404, 429, 503, "empty", "invalid_json"])
def test_gateway_status_or_invalid_response_is_not_proof_of_nonbilling(providers, reason):
    primary, backup = providers
    completion = primary.return_value.chat.completions.create
    if isinstance(reason, int):
        completion.side_effect = api_error(reason)
    else:
        completion.return_value = reply("" if reason == "empty" else "not JSON")
    backup_call = backup.return_value.chat.completions.create
    result = ingredient_checker.analyze_label_from_image_bytes(b"fixture")
    assert result["status"] != "success"
    backup_call.assert_not_called()
    backup.assert_not_called()


def test_connection_refused_allows_fallback(providers):
    primary, backup = providers
    primary.return_value.chat.completions.create.side_effect = httpx.ConnectError("refused")
    backup_call = backup.return_value.chat.completions.create
    backup_call.return_value = reply('{"status":"ok"}')
    assert ingredient_checker.analyze_label_from_image_bytes(b"fixture")["status"] == "ok"
    assert backup_call.call_count == 1
    assert backup_call.call_args.kwargs["model"] == "gpt-4o"


@pytest.mark.parametrize("reason", ["bad_request", "refusal"])
def test_request_and_safety_failures_do_not_trigger_fallback(providers, reason):
    primary, backup = providers
    completion = primary.return_value.chat.completions.create
    if reason == "bad_request":
        completion.side_effect = api_error(400)
    else:
        completion.return_value = reply(None, refusal="declined")

    assert ingredient_checker.analyze_label_from_image_bytes(b"fixture")["status"] == "error"
    backup.assert_not_called()


def test_timeweb_does_not_require_openai_credentials(monkeypatch, providers):
    primary, backup = providers
    monkeypatch.setattr(openai_client, "OPENAI_API_KEY", "")
    primary.return_value.chat.completions.create.return_value = reply("Привет!")

    content, metadata = ai_chat_llm.generate_ai_chat_welcome({})

    assert content == "Привет!"
    assert metadata["model"] == "openai/gpt-5.4-mini"
    backup.assert_not_called()
