from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
from threading import Barrier
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jose import jwt
import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import google_oidc, service
from app.auth.security import create_access_token, hash_password
from app.db.models import Base, Meal, RefreshToken, User, UserAuthIdentity
from app.db.session import get_db
from app.main import app


YANDEX_REDIRECT_URI = "https://example.test/auth/yandex/callback"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr("app.main.init_db", lambda: None)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("path", ["/auth/telegram", "/auth/telegram/callback"])
def test_legacy_telegram_login_cannot_create_a_session(client, db, path):
    response = client.post(path, json={})

    assert response.status_code == 404
    assert path not in client.get("/openapi.json").json()["paths"]
    assert db.query(RefreshToken).count() == 0


@pytest.fixture
def yandex_profile(monkeypatch):
    profile = {
        "id": "yandex-user",
        "login": "diary-user",
        "default_email": "diary@example.com",
        "first_name": "Анна",
    }
    monkeypatch.setattr(service, "YANDEX_CLIENT_ID", "test-client")
    monkeypatch.setattr(service, "YANDEX_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(service, "YANDEX_REDIRECT_URI", YANDEX_REDIRECT_URI)
    token = Mock(status_code=200)
    token.json.return_value = {"access_token": "yandex-test-token"}
    userinfo = Mock(status_code=200)
    userinfo.json.return_value = profile
    monkeypatch.setattr(service.requests, "post", Mock(return_value=token))
    monkeypatch.setattr(service.requests, "get", Mock(return_value=userinfo))
    return profile


def _login_with_yandex(client, code):
    response = client.post(
        "/auth/yandex/callback",
        json={"code": code, "state": "test-state", "redirect_uri": YANDEX_REDIRECT_URI, "timezone": "UTC"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_yandex_first_login_creates_account_and_session(client, db, yandex_profile):
    login = _login_with_yandex(client, "first-code")
    user_id = login["user"]["id"]

    assert login["is_new_user"] is True
    assert login["profile_completed"] is False
    me = client.get("/users/me", headers={"Authorization": f"Bearer {login['access_token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    identity = db.query(UserAuthIdentity).filter_by(provider="yandex", provider_user_id=yandex_profile["id"]).one()
    assert identity.user_id == user_id
    assert db.query(RefreshToken).filter_by(user_id=user_id).count() == 1


def test_yandex_repeat_login_opens_existing_diary(client, db, yandex_profile):
    user = User(email="existing@example.com", telegram_id=12345, timezone="UTC")
    db.add(user)
    db.flush()
    user_id = user.id
    meal = Meal(user_id=user_id, meal_datetime=datetime(2026, 1, 1, 12), meal_type="lunch")
    db.add_all([
        meal,
        UserAuthIdentity(user_id=user_id, provider="yandex", provider_user_id=yandex_profile["id"]),
        UserAuthIdentity(user_id=user_id, provider="telegram", provider_user_id="12345"),
    ])
    db.flush()
    meal_id = meal.id
    db.commit()

    login = _login_with_yandex(client, "repeat-code")
    assert login["is_new_user"] is False
    assert login["user"]["id"] == user_id

    headers = {"Authorization": f"Bearer {login['access_token']}"}
    assert client.get("/users/me/diary", headers=headers).status_code == 200
    diary_day = client.get("/users/me/meals/day", params={"date": "2026-01-01"}, headers=headers)
    assert diary_day.status_code == 200, diary_day.text
    assert [item["id"] for item in diary_day.json()["items"]] == [meal_id]
    assert db.query(User).count() == 1
    assert db.get(User, user_id).telegram_id == 12345
    telegram_identity = db.query(UserAuthIdentity).filter_by(provider="telegram", provider_user_id="12345").one()
    assert telegram_identity.user_id == user_id


@pytest.fixture(scope="module")
def google_test_keys():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )
    return private_pem, public_key.decode()


@pytest.fixture
def google_provider(monkeypatch, google_test_keys):
    private_key, public_key = google_test_keys
    certificates = Mock(status=200, data=json.dumps({"test-key": public_key}).encode())
    monkeypatch.setattr(google_oidc, "Request", lambda: Mock(return_value=certificates))
    monkeypatch.setattr(google_oidc, "GOOGLE_CLIENT_ID", "google-test-client")
    monkeypatch.setattr(google_oidc, "GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(google_oidc, "GOOGLE_REDIRECT_URI", "https://example.test/auth/google/callback")

    def stub_token(expected_nonce, **overrides):
        now = datetime.now(timezone.utc)
        claims = {
            "iss": "https://accounts.google.com",
            "aud": "google-test-client",
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "nonce": expected_nonce,
            "sub": "google-subject",
            "email": "google@example.com",
            "email_verified": True,
            "given_name": "Анна",
        } | overrides
        token = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-key"})
        post = Mock(return_value=Mock(status_code=200, json=Mock(return_value={"id_token": token})))
        monkeypatch.setattr(google_oidc, "requests", Mock(post=post, RequestException=requests.RequestException))
        return post

    return stub_token


def _google_flow(client, google_provider, **claims):
    response = client.post("/auth/google/start")
    assert response.status_code == 200, response.text
    start = response.json()
    params = parse_qs(urlsplit(start["authorization_url"]).query)
    assert params["state"] == [start["state"]]
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == ["https://example.test/auth/google/callback"]
    post = google_provider(params["nonce"][0], **claims)
    payload = {
        "code": "google-code",
        "state": start["state"],
        "code_verifier": start["code_verifier"],
        "timezone": "UTC",
    }
    return payload, post


def _bearer(user):
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_google_registers_once_and_identifies_the_user_by_sub_after_email_change(client, db, google_provider):
    path = "/auth/google/callback"
    first, post = _google_flow(client, google_provider)
    registration = client.post(path, json=first)
    assert registration.status_code == 200, registration.text
    assert registration.json()["is_new_user"] is True
    user_id = registration.json()["user"]["id"]
    assert post.call_args.kwargs["data"]["code_verifier"] == first["code_verifier"]
    assert post.call_args.kwargs["data"]["redirect_uri"] == "https://example.test/auth/google/callback"

    second, _ = _google_flow(client, google_provider, email="changed@example.com")
    repeat = client.post(path, json=second)
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["is_new_user"] is False
    assert repeat.json()["user"]["id"] == user_id
    assert db.query(User).count() == 1
    assert db.query(UserAuthIdentity).filter_by(provider="google", provider_user_id="google-subject").one().user_id == user_id


def _login_with_google(client, google_provider, **claims):
    payload, _ = _google_flow(client, google_provider, **claims)
    response = client.post("/auth/google/callback", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize("first_provider", ["google", "yandex"])
def test_same_email_opens_two_independent_diaries(client, db, google_provider, yandex_profile, first_provider):
    shared_email = "shared@example.com"
    yandex_profile["default_email"] = shared_email
    # Provider IDs can also coincide. Their namespaces must remain separate.
    subject = yandex_profile["id"]
    logins = {
        "google": lambda: _login_with_google(client, google_provider, sub=subject, email=shared_email),
        "yandex": lambda: _login_with_yandex(client, "yandex-first-code"),
    }
    second_provider = "yandex" if first_provider == "google" else "google"
    first_login = logins[first_provider]()
    second_login = logins[second_provider]()
    assert first_login["is_new_user"] and second_login["is_new_user"]
    ids = {first_provider: first_login["user"]["id"], second_provider: second_login["user"]["id"]}
    assert ids["google"] != ids["yandex"]
    assert db.query(User).filter_by(email=shared_email).count() == 2

    eaten_at = datetime(2026, 1, 2, 12)
    meals = {
        provider: Meal(user_id=user_id, meal_datetime=eaten_at, meal_type="lunch")
        for provider, user_id in ids.items()
    }
    db.add_all(meals.values())
    db.commit()

    yandex_profile["default_email"] = "changed-yandex@example.com"
    repeats = {
        "google": _login_with_google(client, google_provider, sub=subject, email="changed-google@example.com"),
        "yandex": _login_with_yandex(client, "yandex-repeat-code"),
    }
    for provider, login in repeats.items():
        assert login["is_new_user"] is False
        assert login["user"]["id"] == ids[provider]
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        diary = client.get("/users/me/meals/day", params={"date": "2026-01-02"}, headers=headers)
        assert diary.status_code == 200, diary.text
        assert [row["id"] for row in diary.json()["items"]] == [meals[provider].id]
    assert db.query(User).count() == 2
    assert {row.provider: row.user_id for row in db.query(UserAuthIdentity).all()} == ids


def test_existing_dual_identity_still_opens_its_original_diary(client, db, google_provider, yandex_profile):
    user = User(email="original@example.com", role="admin", telegram_id=67890, timezone="UTC")
    meal = Meal(user=user, meal_datetime=datetime(2026, 1, 2, 12), meal_type="lunch")
    db.add_all([
        user,
        meal,
        UserAuthIdentity(user=user, provider="yandex", provider_user_id=yandex_profile["id"]),
        UserAuthIdentity(user=user, provider="google", provider_user_id="google-subject"),
    ])
    db.commit()
    user_id, meal_id = user.id, meal.id

    for login in (
        _login_with_google(client, google_provider),
        _login_with_yandex(client, "legacy-yandex-code"),
    ):
        assert login["is_new_user"] is False
        assert login["user"]["id"] == user_id
        assert login["user"]["role"] == "admin"
        headers = {"Authorization": f"Bearer {login['access_token']}"}
        diary = client.get("/users/me/meals/day", params={"date": "2026-01-02"}, headers=headers)
        assert diary.status_code == 200, diary.text
        assert [row["id"] for row in diary.json()["items"]] == [meal_id]

    assert db.query(User).count() == 1
    assert db.get(User, user_id).telegram_id == 67890


@pytest.mark.parametrize("path", ["/auth/google/link/start", "/auth/google/link"])
def test_google_link_routes_are_removed(client, path):
    assert client.post(path, json={}).status_code == 404


def test_password_login_and_profile_changes_are_scoped_to_password_accounts(client, db):
    email = "shared@example.com"
    google_user = User(email=email, timezone="UTC")
    yandex_user = User(email=email, timezone="UTC")
    password_user = User(email=email, hashed_password=hash_password("test-password"), timezone="UTC")
    db.add_all([google_user, yandex_user, password_user])
    db.commit()

    login = client.post("/auth/login", json={"email": "SHARED@example.com", "password": "test-password"})
    assert login.status_code == 200, login.text
    me = client.get("/users/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.json()["id"] == password_user.id

    denied = client.patch("/users/me/profile", json={"password": "another-password"}, headers=_bearer(google_user))
    assert denied.status_code == 409, denied.text
    assert google_user.hashed_password is None

    allowed = client.patch("/users/me/profile", json={"email": "unique-password@example.com"}, headers=_bearer(password_user))
    assert allowed.status_code == 200, allowed.text
    assert yandex_user.email == email
    assert google_user.email == email


@pytest.mark.parametrize("provider", ["google", "yandex"])
def test_concurrent_first_sign_ins_reuse_the_winning_identity(tmp_path, monkeypatch, yandex_profile, provider):
    engine = create_engine(f"sqlite:///{tmp_path / 'oauth.db'}")
    Base.metadata.create_all(engine)
    original_lookup = service.get_user_by_identity
    first_reads = Barrier(2)

    def synchronized_lookup(session, **kwargs):
        user = original_lookup(session, **kwargs)
        if user is None:
            first_reads.wait(timeout=10)
        return user

    monkeypatch.setattr(service, "get_user_by_identity", synchronized_lookup)

    def sign_in(_):
        with Session(engine) as session:
            if provider == "google":
                identity = google_oidc.GoogleIdentity("same-subject", "race@example.com", "Анна")
                user, _, is_new, _ = service.login_with_google(session, identity, "UTC")
            else:
                payload = service.AuthYandexCallbackRequest(code="code", state="state", redirect_uri=YANDEX_REDIRECT_URI)
                user, _, is_new, _ = service.login_with_yandex_oauth(session, payload)
            return user.id, is_new

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(sign_in, range(2)))
        assert outcomes[0][0] == outcomes[1][0]
        assert sorted(result[1] for result in outcomes) == [False, True]
        with Session(engine) as session:
            assert session.query(User).count() == 1
            assert session.query(UserAuthIdentity).count() == 1
    finally:
        engine.dispose()


@pytest.mark.parametrize("overrides", [
    {"aud": "different-client"},
    {"iss": "https://example.test"},
    {"exp": 0},
    {"nonce": "different-nonce"},
    {"sub": ""},
])
def test_google_rejects_invalid_id_token_claims(client, db, google_provider, overrides):
    payload, _ = _google_flow(client, google_provider, **overrides)
    assert client.post("/auth/google/callback", json=payload).status_code == 401
    assert db.query(User).count() == 0
    assert db.query(RefreshToken).count() == 0


def test_google_blocks_invalid_state_before_code_exchange(client, google_provider):
    payload, post = _google_flow(client, google_provider)
    assert client.post("/auth/google/callback", json={**payload, "state": "bad-state"}).status_code == 400
    assert client.post("/auth/google/callback", json={**payload, "code_verifier": "a" * 64}).status_code == 400
    old_claims = jwt.get_unverified_claims(payload["state"])
    old_claims.update(type="google_oidc", link_user_id=123)
    legacy_state = jwt.encode(old_claims, google_oidc.JWT_SECRET_KEY, algorithm=google_oidc.JWT_ALGORITHM)
    assert client.post("/auth/google/callback", json={**payload, "state": legacy_state}).status_code == 400
    post.assert_not_called()


def test_google_rejects_an_invalid_signature(client, db, google_provider):
    payload, post = _google_flow(client, google_provider)
    token = post.return_value.json.return_value["id_token"]
    header, claims, signature = token.split(".")
    post.return_value.json.return_value["id_token"] = ".".join([
        header, claims, ("A" if signature[0] != "A" else "B") + signature[1:],
    ])

    assert client.post("/auth/google/callback", json=payload).status_code == 401
    assert db.query(RefreshToken).count() == 0


def test_google_registration_requires_verified_email(client, db, google_provider):
    payload, _ = _google_flow(client, google_provider, email_verified=False)

    assert client.post("/auth/google/callback", json=payload).status_code == 400
    assert db.query(User).count() == 0
