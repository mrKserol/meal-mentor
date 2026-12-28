from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from openai import APITimeoutError

from app.db.models import AIReservation, FeatureUsage
from app.infrastructure.ai import openai_client

pytest_plugins = ["test_addons"]
PATH = "/users/me/meals/analyze-text"


def reply(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.fixture
def transport(monkeypatch, store):
    call, session = store
    assert call(
        1, "/admin/users/3/grant-subscription", dict(operation_id=str(uuid4()), plan_id=2, days=4)
    ).is_success
    monkeypatch.setattr(openai_client, "TIMEWEB_AI_TOKEN", "local")
    monkeypatch.setattr(openai_client, "OPENAI_API_KEY", "local")
    clients = [Mock(), Mock()]
    for name, client in zip(("create_timeweb_ai_client", "create_openai_client"), clients):
        monkeypatch.setattr(openai_client, name, Mock(return_value=client))
    return call, session, *(c.chat.completions.create for c in clients)


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError(),
        TimeoutError("timed out"),
        ConnectionResetError(),
        APITimeoutError(request=httpx.Request("POST", "https://example.invalid")),
    ],
)
def test_unknown_stops_all_retries(transport, failure):
    call, session, first, backup = transport
    first.side_effect = failure
    body = dict(text="private input", operation_id=str(uuid4()))
    call(3, PATH, body)
    assert call(3, PATH, body).status_code == 409
    backup.assert_not_called()
    first.assert_called_once()
    with session() as db:
        row = db.query(AIReservation).one()
        assert row.status == "unknown"
        assert row.attempts[0]["error"] == type(failure).__name__
        assert "private input" not in str(row.attempts)


@pytest.mark.parametrize(
    "content", ['{"ingredients":{}}', '{"ingredients":[]}', '{"ingredients":{"rice":1}', "not JSON"]
)
def test_invalid_result_is_not_a_meal(transport, content):
    call, session, first, backup = transport
    first.return_value = reply(content)
    body = dict(text="private", operation_id=str(uuid4()))
    result = call(3, PATH, body)
    assert result.json()["status"] == "error"
    assert call(3, PATH, body).json() == result.json()
    backup.assert_not_called()
    first.assert_called_once()
    with session() as db:
        assert [(x.feature_key, x.used_count) for x in db.query(FeatureUsage)] == [
            ("daily_ai_requests_limit", 1)
        ]


def test_fallback_and_input_binding(transport):
    call, session, first, backup = transport
    first.side_effect = httpx.ConnectError("refused")
    backup.return_value = reply('{"ingredients":{"rice":100}}')
    body = dict(text="food", operation_id=str(uuid4()))
    assert call(3, PATH, body).json()["status"] == "success"
    assert call(3, PATH, dict(body, text="different")).status_code == 409
    with session() as db:
        assert [x["status"] for x in db.query(AIReservation).one().attempts] == ["rejected", "accepted"]
        assert all(x.used_count == 1 for x in db.query(FeatureUsage))


def test_rejected_then_explicit_retry(transport):
    call, session, first, backup = transport
    first.side_effect = [httpx.ConnectError("refused"), reply('{"ingredients":{"rice":100}}')]
    backup.side_effect = httpx.ConnectError("refused")
    body = dict(text="rice", operation_id=str(uuid4()))
    assert call(3, PATH, body).json()["status"] == "error"
    with session() as db:
        assert not db.query(FeatureUsage).count()
    assert call(3, PATH, body).json()["status"] == "success"
    with session() as db:
        row = db.query(AIReservation).one()
        assert [x["status"] for x in row.attempts] == ["rejected", "rejected", "accepted"]
        assert all(x.used_count == 1 for x in db.query(FeatureUsage))


def test_manual_release_needs_verified_reference(transport):
    from fastapi import HTTPException
    from app.services.ai_quota import reconcile

    call, session, first, backup = transport
    first.side_effect = TimeoutError()
    body = dict(text="egg", operation_id=str(uuid4()))
    assert call(3, PATH, body).status_code == 409
    with session() as db:
        row = db.query(AIReservation).one()
        kwargs = dict(actor_id=1, outcome="rejected", expected_attempts=1)
        with pytest.raises(ValueError):
            reconcile(db, 3, row.operation, evidence="", **kwargs)
        assert row.status == "unknown"
        reconcile(db, 3, row.operation, evidence="test-case", **kwargs)
        assert not db.query(FeatureUsage).count()
        assert row.attempts[-1]["reported_status"] == "unknown"
        assert row.attempts[-1]["status"] == "rejected"
        with pytest.raises(HTTPException):
            reconcile(db, 3, row.operation, evidence="test-case", **kwargs)
    first.side_effect = None
    first.return_value = reply('{"ingredients":{"egg":100}}')
    assert call(3, PATH, body).json()["status"] == "success"


def test_labels_and_estimates_replay_with_separate_permissions(api, monkeypatch):
    from app.routers import users, user_additives
    from app.db.models import UserFeatureOverride
    from fastapi.testclient import TestClient
    from app.main import app

    call, session, tokens = api
    client = TestClient(app)
    monkeypatch.setenv("NUTRITION_PROVIDER", "v4")
    with session() as db:
        for key in ("daily_ai_requests_limit", "monthly_label_analysis_limit"):
            db.add(UserFeatureOverride(user_id=3, feature_key=key, value_type="limit", value_int=10))
        db.commit()

    def flags(product, additive):
        for key, enabled in (("label_analysis_enabled", product), ("additives_enabled", additive)):
            assert call(
                1,
                "/admin/users/3/feature-overrides/" + key,
                {"feature_key": key, "value_type": "boolean", "value_bool": enabled},
                "PUT",
            ).is_success

    label = Mock(return_value={"status": "ok"})
    additive = Mock(return_value={"status": "success"})
    estimate = Mock(return_value=dict(calories=100, proteins=10, fats=2, carbohydrates=10))
    monkeypatch.setattr(users, "analyze_label_from_image_bytes", label)
    monkeypatch.setattr(user_additives, "analyze_additive_label_from_image_base64", additive)
    monkeypatch.setattr(users, "estimate_personal_macros", estimate)
    headers = {"Authorization": "Bearer " + tokens[3].access_token, "Idempotency-Key": str(uuid4())}

    def product():
        return client.post(
            "/users/me/analyze-label", headers=headers, files={"file": ("a.jpg", b"data", "image/jpeg")}
        )

    path = "/users/me/additives/analyze"
    body = dict(image_base64="YWJj", operation_id=str(uuid4()))
    flags(True, False)
    assert product().is_success and product().is_success
    assert call(3, path, body).status_code == 403
    flags(False, True)
    headers["Idempotency-Key"] = str(uuid4())
    assert product().status_code == 403
    assert call(3, path, body).is_success and call(3, path, body).is_success
    for name, status in (("rice", 200), ("rice", 200), ("egg", 409)):
        assert (
            client.post("/users/me/ingredients/estimate", headers=headers, json={"name": name}).status_code
            == status
        )
    assert label.call_count == additive.call_count == estimate.call_count == 1
    with session() as db:
        counts = {x.feature_key: x.used_count for x in db.query(FeatureUsage)}
        assert counts == {"daily_ai_requests_limit": 3, "monthly_label_analysis_limit": 2}


def test_legacy_replay_does_not_duplicate_meal_or_items(transport, tmp_path, monkeypatch):
    from base64 import b64encode
    from io import BytesIO
    from PIL import Image
    from app.db.models import User, Meal, MealItem

    call, session, first, backup = transport
    monkeypatch.setenv("MEAL_PHOTO_UPLOAD_DIR", str(tmp_path))
    first.return_value = reply('{"ingredients":{"rice":100}}')
    buf = BytesIO()
    Image.new("RGB", (20, 20)).save(buf, format="JPEG")
    image = b64encode(buf.getvalue()).decode()
    with session() as db:
        db.get(User, 3).telegram_id = 781
        db.commit()

    def replay(path, body):
        initial = call(3, path, body)
        assert initial.is_success, initial.text
        assert call(3, path, body).json() == initial.json()

    replay("/generate_response", dict(image_base64=image, photo_draft_id=str(uuid4())))
    replay("/meals/log", dict(telegram_id=781, operation_id=str(uuid4()), image_base64=image))
    with session() as db:
        meal_id = db.query(Meal).one().id
        assert db.query(MealItem).count() == 1
    replay(f"/meals/{meal_id}/items", dict(telegram_id=781, operation_id=str(uuid4()), description="rice"))
    with session() as db:
        assert db.query(MealItem).count() == 2
    assert first.call_count == 3
    backup.assert_not_called()


def test_length_stop_keeps_provider_usage_even_for_parseable_content(transport):
    call, session, first, backup = transport
    response = reply('{"ingredients":{"rice":100}}')
    response.choices[0].finish_reason = "length"
    response.usage = SimpleNamespace(prompt_tokens=5, completion_tokens=7, total_tokens=12)
    response._request_id = "request-fixture"
    first.return_value = response
    body = dict(text="rice", operation_id=str(uuid4()))
    for _ in range(2):
        assert call(3, PATH, body).json()["status"] == "error"
    first.assert_called_once()
    backup.assert_not_called()
    with session() as db:
        row = db.query(AIReservation).one()
        assert row.status == "invalid"
        (attempt,) = row.attempts
        assert attempt["status"] == "accepted" and attempt["error"] == "TruncatedResponse"
        assert attempt["stage"] == "decode" and attempt["total_tokens"] == 12
        assert attempt["request_id"] == "request-fixture"
        assert db.query(FeatureUsage).one().feature_key == "daily_ai_requests_limit"
