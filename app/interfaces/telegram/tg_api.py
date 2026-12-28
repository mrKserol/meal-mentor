"""HTTP client to local FastAPI (Telegram adapter — no business rules)."""

from __future__ import annotations

from typing import Any, Optional

import requests

from app.core.config import BASE_URL
from app.auth.telegram_channel import bot_headers


def _headers(path, data, method):
    if path.startswith(("/meals/", "/subscriptions/", "/users/", "/nutrition/", "/reports/")):
        return bot_headers(path, data["telegram_id"], method=method)
    return {}


def _url(path: str) -> str:
    return f"{BASE_URL.rstrip('/')}{path}"


def get_json(path: str, params: Optional[dict[str, Any]] = None, timeout: float = 60) -> Any:
    r = requests.get(_url(path), headers=_headers(path, params, "GET"), params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


def post_json(path: str, json: Optional[dict[str, Any]] = None, timeout: float = 120) -> Any:
    r = requests.post(_url(path), headers=_headers(path, json, "POST"), json=json, timeout=timeout)
    r.raise_for_status()
    return r.json()


def patch_json(
    path: str,
    json: Optional[dict[str, Any]] = None,
    params: Optional[dict[str, Any]] = None,
    timeout: float = 60,
) -> Any:
    r = requests.patch(
        _url(path), headers=_headers(path, json, "PATCH"), json=json, params=params, timeout=timeout
    )
    r.raise_for_status()
    return r.json() if r.content else {}


def patch_params(path: str, params: Optional[dict[str, Any]] = None, timeout: float = 60) -> Any:
    r = requests.patch(_url(path), headers=_headers(path, params, "PATCH"), params=params, timeout=timeout)
    r.raise_for_status()
    return r.json() if r.content else {}


def delete(path: str, params: Optional[dict[str, Any]] = None, timeout: float = 60) -> Any:
    r = requests.delete(_url(path), headers=_headers(path, params, "DELETE"), params=params, timeout=timeout)
    r.raise_for_status()
    return r.json() if r.content else {}


def get_bytes(path: str, params: Optional[dict[str, Any]] = None, timeout: float = 60) -> bytes:
    r = requests.get(_url(path), headers=_headers(path, params, "GET"), params=params, timeout=timeout)
    r.raise_for_status()
    return r.content
