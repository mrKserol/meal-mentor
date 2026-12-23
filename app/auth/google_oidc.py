import base64
import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import partial
from urllib.parse import urlencode

from email_validator import EmailNotValidError, validate_email
from fastapi import HTTPException
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from jose import JWTError, jwt
import requests

from app.core.config import GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, JWT_ALGORITHM, JWT_SECRET_KEY
from app.schemas.auth import GoogleOIDCCallbackRequest, GoogleOIDCStartResponse


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    email: str | None
    name: str | None


def _google_config() -> tuple[str, str, str]:
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET or not GOOGLE_REDIRECT_URI:
        raise HTTPException(503, "Вход через Google пока не настроен.")
    return GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def start_google_oidc(*, link_user_id: int | None = None, create_account: bool = False) -> GoogleOIDCStartResponse:
    client_id, _, redirect_uri = _google_config()
    nonce = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = _pkce_challenge(verifier)
    state = jwt.encode(
        {
            "type": "google_oidc",
            "link_user_id": link_user_id,
            "create_account": create_account,
            "nonce": nonce,
            "challenge": challenge,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
        },
        JWT_SECRET_KEY,
        algorithm=JWT_ALGORITHM,
    )
    params = urlencode({
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "prompt": "select_account",
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    })
    return GoogleOIDCStartResponse(
        authorization_url=f"https://accounts.google.com/o/oauth2/v2/auth?{params}",
        state=state,
        code_verifier=verifier,
    )


def exchange_google_code(payload: GoogleOIDCCallbackRequest, link_user_id: int | None = None) -> GoogleIdentity:
    client_id, client_secret, redirect_uri = _google_config()
    try:
        state = jwt.decode(payload.state, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM], options={"require_exp": True})
    except JWTError as exc:
        raise HTTPException(400, "Сеанс Google истёк или недействителен. Начните заново.") from exc

    nonce = state.get("nonce")
    if (
        state.get("type") != "google_oidc"
        or state.get("link_user_id") != link_user_id
        or state.get("create_account") is not payload.create_account
        or not isinstance(nonce, str)
        or state.get("challenge") != _pkce_challenge(payload.code_verifier)
    ):
        raise HTTPException(400, "Сеанс Google не соответствует текущему запросу. Начните заново.")

    try:
        response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "grant_type": "authorization_code",
                "client_id": client_id,
                "client_secret": client_secret,
                "redirect_uri": redirect_uri,
                "code": payload.code,
                "code_verifier": payload.code_verifier,
            },
            timeout=10,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        raise HTTPException(502, "Не удалось связаться с Google. Попробуйте ещё раз.") from exc
    if response.status_code == 429 or response.status_code >= 500:
        raise HTTPException(502, "Google временно недоступен. Попробуйте ещё раз.")
    if response.status_code != 200:
        raise HTTPException(401, "Google не принял код авторизации. Начните заново.")

    try:
        token_data = response.json()
    except ValueError as exc:
        raise HTTPException(502, "Google вернул некорректный ответ.") from exc
    credential = token_data.get("id_token") if isinstance(token_data, dict) else None
    if not isinstance(credential, str) or not credential:
        raise HTTPException(502, "Google не вернул токен входа.")

    try:
        claims = id_token.verify_oauth2_token(credential, partial(Request(), timeout=10), audience=client_id)
    except TransportError as exc:
        raise HTTPException(502, "Не удалось получить ключи Google. Попробуйте ещё раз.") from exc
    except (ValueError, GoogleAuthError) as exc:
        raise HTTPException(401, "Токен входа Google недействителен.") from exc

    subject = claims.get("sub")
    if claims.get("nonce") != nonce or not isinstance(subject, str) or not subject.strip() or len(subject) > 255:
        raise HTTPException(401, "Токен Google не соответствует текущему сеансу входа.")

    email = claims.get("email")
    if claims.get("email_verified") is True and isinstance(email, str):
        try:
            email = validate_email(email, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            email = None
    else:
        email = None
    name = claims.get("given_name") or claims.get("name")
    return GoogleIdentity(subject, email, name.strip()[:255] if isinstance(name, str) else None)
