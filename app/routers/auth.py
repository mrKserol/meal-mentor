from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.auth.google_oidc import exchange_google_code, start_google_oidc
from app.auth.service import (
    link_google_to_user,
    login_user,
    login_with_google,
    login_with_yandex_oauth,
    logout_user,
    refresh_tokens,
    register_user,
)
from app.auth.user_me_payload import serialize_user_me
from app.db.models import User
from app.db.session import get_db
from app.schemas.auth import (
    AuthLoginRequest,
    AuthLogoutRequest,
    AuthRefreshRequest,
    AuthRegisterRequest,
    AuthTokenPair,
    AuthYandexCallbackRequest,
    GoogleOIDCCallbackRequest,
    GoogleOIDCStartRequest,
    GoogleOIDCStartResponse,
    OAuthAuthResponse,
)
from app.services.nutrition_targets import create_or_update_active_nutrition_target
from app.services.weight_measurements import record_weight_measurement

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=AuthTokenPair, status_code=status.HTTP_201_CREATED)
def register(payload: AuthRegisterRequest, db: Session = Depends(get_db)):
    user = register_user(
        db,
        telegram_username=payload.telegram_username,
        first_name=payload.first_name,
        sex=payload.sex,
        birth_date=payload.birth_date,
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        goal=payload.goal,
        activity_level=payload.activity_level,
        target_weight_kg=payload.target_weight_kg,
        timezone=payload.timezone,
        email=payload.email,
        password=payload.password,
    )
    if user.weight_kg is not None:
        record_weight_measurement(db, user, weight_kg=float(user.weight_kg))
    else:
        create_or_update_active_nutrition_target(db, user)
        db.commit()
        db.refresh(user)
    _, tokens = login_user(db, email=user.email, password=payload.password)
    return tokens


@router.post("/login", response_model=AuthTokenPair)
def login(payload: AuthLoginRequest, db: Session = Depends(get_db)):
    _, tokens = login_user(db, email=payload.email, password=payload.password)
    return tokens


@router.post("/refresh", response_model=AuthTokenPair)
def refresh(payload: AuthRefreshRequest, db: Session = Depends(get_db)):
    return refresh_tokens(db, refresh_token=payload.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(payload: AuthLogoutRequest, db: Session = Depends(get_db)):
    logout_user(db, refresh_token=payload.refresh_token)


@router.post("/yandex/callback", response_model=OAuthAuthResponse)
def yandex_callback(payload: AuthYandexCallbackRequest, db: Session = Depends(get_db)):
    return _oauth_response(db, *login_with_yandex_oauth(db, payload))


@router.post("/google/start", response_model=GoogleOIDCStartResponse)
def google_start(payload: GoogleOIDCStartRequest, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return start_google_oidc(create_account=payload.create_account)


@router.post("/google/callback", response_model=OAuthAuthResponse)
def google_callback(payload: GoogleOIDCCallbackRequest, db: Session = Depends(get_db)):
    identity = exchange_google_code(payload)
    return _oauth_response(
        db, *login_with_google(db, identity, payload.timezone, create_account=payload.create_account),
    )


@router.post("/google/link/start", response_model=GoogleOIDCStartResponse)
def google_link_start(response: Response, user: User = Depends(get_current_user)):
    response.headers["Cache-Control"] = "no-store"
    return start_google_oidc(link_user_id=user.id)


@router.post("/google/link", status_code=status.HTTP_204_NO_CONTENT)
def google_link(
    payload: GoogleOIDCCallbackRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    identity = exchange_google_code(payload, link_user_id=user.id)
    link_google_to_user(db, user, identity)


def _oauth_response(
    db: Session, user: User, tokens: AuthTokenPair, is_new_user: bool, profile_completed: bool,
):
    return {
        "access_token": tokens.access_token,
        "refresh_token": tokens.refresh_token,
        "token_type": tokens.token_type,
        "access_token_expires_in": tokens.access_token_expires_in,
        "user": serialize_user_me(db, user),
        "is_new_user": is_new_user,
        "profile_completed": profile_completed,
    }
