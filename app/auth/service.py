from datetime import date, datetime
import logging

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
import requests

from app.auth.google_oidc import GoogleIdentity
from app.auth.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    refresh_token_expire_at,
    verify_password,
)
from app.auth.profile import is_profile_completed
from app.core.config import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    YANDEX_CLIENT_ID,
    YANDEX_CLIENT_SECRET,
    YANDEX_REDIRECT_URI,
)
from app.db.models import RefreshToken, User, UserAuthIdentity
from app.services.user_goal import sync_user_goal
from app.schemas.auth import AuthTokenPair, AuthYandexCallbackRequest

logger = logging.getLogger(__name__)


def _parse_yandex_birth_date(value: object) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None

    raw = value.strip()

    try:
        return date.fromisoformat(raw)
    except ValueError:
        logger.warning("Unsupported Yandex birthday format: %s", raw)
        return None


def _normalize_yandex_sex(value: object) -> str | None:
    if not isinstance(value, str):
        return None

    raw = value.strip().lower()

    if raw in {"male", "m", "man", "мужской"}:
        return "male"
    if raw in {"female", "f", "woman", "женский"}:
        return "female"

    logger.warning("Unsupported Yandex sex value: %s", raw)
    return None


def get_user_by_identity(
    db: Session,
    *,
    provider: str,
    provider_user_id: str,
) -> User | None:
    identity = (
        db.query(UserAuthIdentity)
        .filter(
            UserAuthIdentity.provider == provider,
            UserAuthIdentity.provider_user_id == str(provider_user_id),
        )
        .first()
    )
    return identity.user if identity else None


def _password_user_by_email(db: Session, email: str) -> User | None:
    return db.query(User).filter(
        func.lower(User.email) == func.lower(email),
        User.hashed_password.is_not(None),
    ).one_or_none()


def flush_password_credentials(db: Session, user: User) -> None:
    """Flush before other profile mutations so an email conflict stays local to credentials."""
    email, user_id = user.email, user.id
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        owner = _password_user_by_email(db, email) if email else None
        if owner is not None and owner.id != user_id:
            raise HTTPException(status.HTTP_409_CONFLICT, "Email already used for password sign-in") from exc
        raise


def _get_or_create_oauth_user(
    db: Session, identity: UserAuthIdentity, *, require_email: bool = False,
) -> tuple[User, bool]:
    provider, provider_user_id = identity.provider, identity.provider_user_id
    user = get_user_by_identity(db, provider=provider, provider_user_id=provider_user_id)
    if user is not None:
        return user, False

    if require_email and not identity.email:
        raise HTTPException(400, "Для регистрации нужна подтверждённая почта Google.")

    db.add(identity)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent first login can win the unique identity insert. The
        # rollback discards our tentative user before resolving the winner.
        db.rollback()
        user = get_user_by_identity(db, provider=provider, provider_user_id=provider_user_id)
        if user is None:
            raise
        return user, False
    return identity.user, True


def _finish_oauth_login(db: Session, user: User, is_new_user: bool) -> tuple[User, AuthTokenPair, bool, bool]:
    if user.status == "blocked":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "User is blocked")
    # The first session, user and provider identity commit together.
    return user, _issue_token_pair(db, user), is_new_user, is_profile_completed(user)


def register_user(
    db: Session,
    *,
    telegram_username: str | None,
    first_name: str | None,
    sex: str | None,
    birth_date: date | None,
    height_cm: int | None,
    weight_kg: float | None,
    goal: str | None,
    activity_level: str | None,
    target_weight_kg: float | None,
    timezone: str | None,
    email: str,
    password: str,
) -> User:
    user = User(
        email=email,
        username=telegram_username,
        first_name=first_name,
        sex=sex,
        birth_date=birth_date,
        height_cm=height_cm,
        weight_kg=weight_kg,
        goal=None,
        activity_level=activity_level,
        target_weight_kg=target_weight_kg,
        timezone=timezone,
        hashed_password=hash_password(password),
        subscription_status="Free",
    )
    db.add(user)
    flush_password_credentials(db, user)
    sync_user_goal(user)
    db.commit()
    db.refresh(user)
    return user


def login_user(db: Session, *, email: str, password: str) -> tuple[User, AuthTokenPair]:
    user = _password_user_by_email(db, email)
    if not user or not user.hashed_password or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    return user, _issue_token_pair(db, user)


def login_with_google(
    db: Session, identity: GoogleIdentity, timezone: str | None,
) -> tuple[User, AuthTokenPair, bool, bool]:
    google_identity = UserAuthIdentity(
        user=User(email=identity.email, first_name=identity.name, timezone=timezone or "UTC"),
        provider="google",
        provider_user_id=identity.sub,
        email=identity.email,
        display_name=identity.name,
    )
    user, is_new_user = _get_or_create_oauth_user(db, google_identity, require_email=True)
    return _finish_oauth_login(db, user, is_new_user)


def login_with_yandex_oauth(
    db: Session,
    payload: AuthYandexCallbackRequest,
) -> tuple[User, AuthTokenPair, bool, bool]:
    logger.info("yandex callback started")

    if not YANDEX_CLIENT_ID or not YANDEX_CLIENT_SECRET or not YANDEX_REDIRECT_URI:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Yandex OAuth is not configured",
        )

    token_response = requests.post(
        "https://oauth.yandex.ru/token",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        data={
            "grant_type": "authorization_code",
            "code": payload.code,
            "client_id": YANDEX_CLIENT_ID,
            "client_secret": YANDEX_CLIENT_SECRET,
            "redirect_uri": payload.redirect_uri,
        },
        timeout=15,
    )

    if token_response.status_code >= 400:
        logger.warning("Yandex token exchange failed: %s", token_response.text[:500])
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yandex code exchange failed",
        )

    token_data = token_response.json()
    access_token = token_data.get("access_token")

    if not isinstance(access_token, str) or not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yandex access_token missing in token response",
        )

    userinfo_response = requests.get(
        "https://login.yandex.ru/info",
        headers={"Authorization": f"OAuth {access_token}"},
        params={"format": "json"},
        timeout=15,
    )

    if userinfo_response.status_code >= 400:
        logger.warning("Yandex userinfo failed: %s", userinfo_response.text[:500])
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yandex userinfo request failed",
        )

    profile = userinfo_response.json()
    if not isinstance(profile, dict):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Yandex userinfo response invalid",
        )

    logger.info("yandex userinfo keys: %s", sorted(profile.keys()))

    def _as_str(v: object) -> str | None:
        return v.strip() if isinstance(v, str) and v.strip() else None

    yandex_id = profile.get("id")
    if yandex_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Yandex user id not found",
        )

    provider_user_id = str(yandex_id)
    email = _as_str(profile.get("default_email"))
    username = _as_str(profile.get("login"))
    first_name = _as_str(profile.get("first_name"))
    display_name = (
        _as_str(profile.get("display_name"))
        or _as_str(profile.get("real_name"))
        or first_name
        or username
    )

    avatar_url = None
    avatar_id = profile.get("default_avatar_id")
    if isinstance(avatar_id, str) and avatar_id:
        avatar_url = f"https://avatars.yandex.net/get-yapic/{avatar_id}/islands-200"

    birth_date = _parse_yandex_birth_date(profile.get("birthday"))
    sex = _normalize_yandex_sex(profile.get("sex"))

    yandex_identity = UserAuthIdentity(
        user=User(
            email=email.lower() if email else None,
            username=username,
            first_name=first_name or display_name,
            sex=sex,
            birth_date=birth_date,
            timezone=payload.timezone or "UTC",
        ),
        provider="yandex",
        provider_user_id=provider_user_id,
        email=email,
        username=username,
        display_name=display_name,
        avatar_url=avatar_url,
    )
    user, is_new_user = _get_or_create_oauth_user(db, yandex_identity)

    if not is_new_user:
        # Preserve populated profile fields on existing accounts.
        for field, value in {
            "email": email,
            "first_name": first_name,
            "sex": sex,
            "birth_date": birth_date,
            "timezone": payload.timezone,
        }.items():
            if value and not getattr(user, field):
                setattr(user, field, value)

    return _finish_oauth_login(db, user, is_new_user)


def _lock_session_owner(db: Session, token_hash: str) -> User | None:
    # Block also locks users first. Never lock a token before its owner.
    owner = select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash).scalar_subquery()
    return db.query(User).filter(User.id == owner).with_for_update().populate_existing().first()


def refresh_tokens(db: Session, *, refresh_token: str) -> AuthTokenPair:
    token_hash = hash_refresh_token(refresh_token)
    user = _lock_session_owner(db, token_hash)
    if not user:
        raise HTTPException(401, "Invalid refresh token")
    if user.status == "blocked":
        raise HTTPException(403, "User is blocked")

    # Claim once. The claim, insertion and link commit together or roll back together.
    now = datetime.utcnow()
    token_id = db.scalar(
        update(RefreshToken)
        .where(
            RefreshToken.user_id == user.id,
            RefreshToken.token_hash == token_hash,
            RefreshToken.revoked_at.is_(None),
            RefreshToken.expires_at > now,
        )
        .values(revoked_at=now)
        .returning(RefreshToken.id)
    )
    if token_id is None:
        raise HTTPException(401, "Refresh token expired or revoked")

    new_refresh_plain = generate_refresh_token()
    new_refresh = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(new_refresh_plain),
        expires_at=refresh_token_expire_at(),
    )
    db.add(new_refresh)
    db.flush()

    db.execute(
        update(RefreshToken).where(RefreshToken.id == token_id).values(replaced_by_token_id=new_refresh.id)
    )

    access_token, _ = create_access_token(user.id, new_refresh.id)
    db.commit()
    return AuthTokenPair(
        access_token=access_token,
        refresh_token=new_refresh_plain,
        access_token_expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def logout_user(db: Session, *, refresh_token: str) -> None:
    token_hash = hash_refresh_token(refresh_token)
    user = _lock_session_owner(db, token_hash)
    if not user:
        return

    # A client may still hold an ancestor when a refresh response is in flight.
    # Follow only its lineage, including already revoked links, in one statement.
    tokens = RefreshToken.__table__
    lineage = select(tokens.c.id, tokens.c.replaced_by_token_id).where(
        tokens.c.user_id == user.id, tokens.c.token_hash == token_hash
    ).cte(recursive=True)
    lineage = lineage.union(
        select(tokens.c.id, tokens.c.replaced_by_token_id)
        .join(lineage, tokens.c.id == lineage.c.replaced_by_token_id)
        .where(tokens.c.user_id == user.id)
    )
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.id.in_(select(lineage.c.id)), RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.utcnow())
        .execution_options(synchronize_session="fetch")
    )
    db.commit()


def _issue_token_pair(db: Session, user: User) -> AuthTokenPair:
    if user.status == "blocked":
        raise HTTPException(403, "User is blocked")
    refresh_plain = generate_refresh_token()
    refresh_row = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_plain),
        expires_at=refresh_token_expire_at(),
    )
    db.add(refresh_row)
    db.flush()
    access_token, _ = create_access_token(user.id, refresh_row.id)
    db.commit()
    return AuthTokenPair(
        access_token=access_token,
        refresh_token=refresh_plain,
        access_token_expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
