from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import requests

from app.auth import service
from app.routers import auth


@pytest.fixture
def callback_client(monkeypatch):
    monkeypatch.setattr(service, "TELEGRAM_CLIENT_ID", "test-client")
    monkeypatch.setattr(service, "TELEGRAM_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(service, "TELEGRAM_REDIRECT_URI", "https://example.test/auth/telegram/callback")
    app = FastAPI()
    app.include_router(auth.router)
    app.dependency_overrides[auth.get_db] = lambda: None
    with TestClient(app) as client:
        yield client


CALLBACK = {
    "code": "test-code",
    "state": "test-state",
    "code_verifier": "test-verifier",
    "redirect_uri": "https://example.test/auth/telegram/callback",
}


@pytest.mark.parametrize("proxy_url", ["", "http://proxy.example.test:18880"])
def test_telegram_oauth_routes_token_and_keys(callback_client, monkeypatch, proxy_url):
    monkeypatch.setattr(service, "TELEGRAM_OAUTH_PROXY_URL", proxy_url)
    post = Mock(return_value=Mock(status_code=200, json=Mock(return_value={"id_token": "test-token"})))
    get = Mock(return_value=Mock(status_code=200, json=Mock(return_value={"keys": []})))
    monkeypatch.setattr(service.requests, "post", post)
    monkeypatch.setattr(service.requests, "get", get)
    monkeypatch.setattr(service.jwt, "get_unverified_header", lambda _: {"kid": "test-key"})

    response = callback_client.post("/auth/telegram/callback", json=CALLBACK)

    assert response.status_code == 401
    assert response.json()["detail"] == "No matching Telegram JWKS key"
    proxies = {"https": proxy_url} if proxy_url else None
    assert post.call_args.args == ("https://oauth.telegram.org/token",)
    assert post.call_args.kwargs["proxies"] == proxies
    get.assert_called_once_with(service.TELEGRAM_OIDC_JWKS_URL, timeout=15, proxies=proxies)


def test_telegram_oauth_connect_timeout_returns_gateway_error(callback_client, monkeypatch):
    monkeypatch.setattr(service.requests, "post", Mock(side_effect=requests.ConnectTimeout))

    response = callback_client.post("/auth/telegram/callback", json=CALLBACK)

    assert response.status_code == 502
    assert "Не удалось связаться с Telegram" in response.json()["detail"]
