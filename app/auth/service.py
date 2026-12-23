from datetime import date, datetime
import logging

from fastapi import HTTPException, status
from sqlalchemy import func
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
    ADMIN_BOOTSTRAP_EMAILS,
    YANDEX_CLIENT_ID,
    YANDEX_CLIENT_SECRET,
    YANDEX_REDIRECT_URI,
)
from app.db.models import RefreshToken, User, UserAuthIdentity
from app.services.user_goal import sync_user_goal
from app.schemas.auth import AuthTokenPair, AuthYandexCallbackRequest

logger = logging.getLogger(__name__)


def _admin_bootstrap_emails() -> set[str]:
    return {email.strip().lower() for email in ADMIN_BOOTSTRAP_EMAILS.split(",") if email.strip()}


def apply_admin_bootstrap(db: Session, user: User) -> User:
    """Promote configured first admins by email after a real login."""
    allowed_emails = _admin_bootstrap_emails()
    user_email = (user.email or "").strip().lower()
    if not allowed_emails or not user_email or user_email not in allowed_emails or user.role == "admin":
        return user

    user.role = "admin"
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)
    return user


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


def attach_identity_to_user(
    db: Session,
    *,
    user: User,
    provider: str,
    provider_user_id: str,
    email: str | None = None,
    username: str | None = None,
    display_name: str | None = None,
    avatar_url: str | None = None,
) -> UserAuthIdentity:
    existing = (
        db.query(UserAuthIdentity)
        .filter(
            UserAuthIdentity.provider == provider,
            UserAuthIdentity.provider_user_id == str(provider_user_id),
        )
        .first()
    )
    if existing:
        if existing.user_id != user.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This external account is already linked to another user",
            )
        return existing

    identity = UserAuthIdentity(
        user_id=user.id,
        provider=provider,
        provider_user_id=str(provider_user_id),
        email=email,
        username=username,
        display_name=display_name,
        avatar_url=avatar_url,
        created_at=datetime.utcnow(),
        updated_at=datetime.utcnow(),
    )
    db.add(identity)
    db.commit()
    db.refresh(identity)
    return identity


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
    existing = db.query(User).filter(User.email == email).first()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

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
    db.flush()
    sync_user_goal(user)
    db.commit()
    db.refresh(user)
    return user


def login_user(db: Session, *, email: str, password: str) -> tuple[User, AuthTokenPair]:
    user = db.query(User).filter(User.email == email).first()
    if not user or not user.hashed_password or not verify_password(password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    user = apply_admin_bootstrap(db, user)
    return user, _issue_token_pair(db, user)


GOOGLE_EMAIL_CONFLICT = "Аккаунт с этой почтой уже существует. Войдите прежним способом и привяжите Google в профиле."
GOOGLE_SIGN_IN_UNLINKED = (
    "Этот Google-аккаунт ещё не привязан. Если дневник уже есть, войдите привычным способом и привяжите Google "
    "в профиле. Для нового дневника выберите «Создать аккаунт через Google»."
)


def login_with_google(
    db: Session, identity: GoogleIdentity, timezone: str | None, *, create_account: bool,
) -> tuple[User, AuthTokenPair, bool, bool]:
    user = get_user_by_identity(db, provider="google", provider_user_id=identity.sub)
    if user:
        if user.status == "blocked":
            raise HTTPException(403, "User is blocked")
        return user, _issue_token_pair(db, user), False, is_profile_completed(user)

    if not create_account:
        raise HTTPException(409, GOOGLE_SIGN_IN_UNLINKED)
    email = identity.email
    if not email:
        raise HTTPException(400, "Для регистрации нужна подтверждённая почта Google.")
    if (
        db.query(User.id).filter(func.lower(User.email) == email).first()
        or db.query(UserAuthIdentity.id).filter(func.lower(UserAuthIdentity.email) == email).first()
    ):
        raise HTTPException(409, GOOGLE_EMAIL_CONFLICT)

    user = User(email=email, first_name=identity.name, timezone=timezone or "UTC")
    db.add(UserAuthIdentity(
        user=user, provider="google", provider_user_id=identity.sub, email=email, display_name=identity.name,
    ))
    try:
        db.flush()
        tokens = _issue_token_pair(db, user)
    except IntegrityError as exc:
        db.rollback()
        # Both rows and the refresh token share a transaction. The database enforces unique Google subjects.
        existing = get_user_by_identity(db, provider="google", provider_user_id=identity.sub)
        if existing and existing.status != "blocked":
            return existing, _issue_token_pair(db, existing), False, is_profile_completed(existing)
        if existing:
            raise HTTPException(403, "User is blocked") from exc
        if db.query(User.id).filter(func.lower(User.email) == email).first():
            raise HTTPException(409, GOOGLE_EMAIL_CONFLICT) from exc
        raise
    return user, tokens, True, is_profile_completed(user)


def link_google_to_user(db: Session, user: User, identity: GoogleIdentity) -> None:
    user_id = user.id
    try:
        attach_identity_to_user(
            db, user=user, provider="google", provider_user_id=identity.sub,
            email=identity.email, display_name=identity.name,
        )
    except IntegrityError as exc:
        db.rollback()
        owner = get_user_by_identity(db, provider="google", provider_user_id=identity.sub)
        if owner is None:
            raise
        if owner.id != user_id:
            raise HTTPException(409, "Этот аккаунт Google уже привязан к другому пользователю.") from exc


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

    user = get_user_by_identity(
        db,
        provider="yandex",
        provider_user_id=provider_user_id,
    )

    is_new_user = False

    if not user and email:
        # A Google-linked account can only acquire a Yandex identity through an explicit link.
        google_user = (
            db.query(User.id)
            .join(UserAuthIdentity)
            .filter(UserAuthIdentity.provider == "google", func.lower(User.email) == email.lower())
            .first()
        )
        if google_user:
            raise HTTPException(409, "Аккаунт с этой почтой уже существует. Войдите через Google.")
        user = db.query(User).filter(User.email == email).first()
        if not user and db.query(User.id).filter(func.lower(User.email) == email.lower()).first():
            raise HTTPException(409, "Аккаунт с этой почтой уже существует. Войдите прежним способом.")

    if user:
        attach_identity_to_user(
            db,
            user=user,
            provider="yandex",
            provider_user_id=provider_user_id,
            email=email,
            username=username,
            display_name=display_name,
            avatar_url=avatar_url,
        )

        changed = False
        if email and not user.email:
            user.email = email
            changed = True
        if first_name and not user.first_name:
            user.first_name = first_name
            changed = True
        if sex and not user.sex:
            user.sex = sex
            changed = True
        if birth_date and not user.birth_date:
            user.birth_date = birth_date
            changed = True
        if payload.timezone and not user.timezone:
            user.timezone = payload.timezone
            changed = True
        if changed:
            user.updated_at = datetime.utcnow()
            db.commit()
            db.refresh(user)
    else:
        user = User(
            email=email.lower() if email else None,
            username=username,
            first_name=first_name or display_name,
            sex=sex,
            birth_date=birth_date,
            timezone=payload.timezone or "UTC",
            subscription_status="Free",
            hashed_password=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )
        db.add(user)
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            if email and db.query(User.id).filter(func.lower(User.email) == email.lower()).first():
                raise HTTPException(409, "Аккаунт с этой почтой уже существует. Войдите прежним способом.") from exc
            raise
        db.refresh(user)

        attach_identity_to_user(
            db,
            user=user,
            provider="yandex",
            provider_user_id=provider_user_id,
            email=email,
            username=username,
            display_name=display_name,
            avatar_url=avatar_url,
        )
        is_new_user = True

    user = apply_admin_bootstrap(db, user)
    profile_completed = is_profile_completed(user)

    return user, _issue_token_pair(db, user), is_new_user, profile_completed


def refresh_tokens(db: Session, *, refresh_token: str) -> AuthTokenPair:
    token_hash = hash_refresh_token(refresh_token)
    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if not token_row:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    now = datetime.utcnow()
    if token_row.revoked_at is not None or token_row.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired or revoked")

    user = db.query(User).filter(User.id == token_row.user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")

    new_refresh_plain = generate_refresh_token()
    new_refresh = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(new_refresh_plain),
        expires_at=refresh_token_expire_at(),
    )
    db.add(new_refresh)
    db.flush()

    token_row.revoked_at = now
    token_row.replaced_by_token_id = new_refresh.id

    access_token, _ = create_access_token(user.id)
    db.commit()
    return AuthTokenPair(
        access_token=access_token,
        refresh_token=new_refresh_plain,
        access_token_expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )


def logout_user(db: Session, *, refresh_token: str) -> None:
    token_hash = hash_refresh_token(refresh_token)
    token_row = db.query(RefreshToken).filter(RefreshToken.token_hash == token_hash).first()
    if token_row and token_row.revoked_at is None:
        token_row.revoked_at = datetime.utcnow()
        db.commit()


def _issue_token_pair(db: Session, user: User) -> AuthTokenPair:
    access_token, _ = create_access_token(user.id)
    refresh_plain = generate_refresh_token()
    refresh_row = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(refresh_plain),
        expires_at=refresh_token_expire_at(),
    )
    db.add(refresh_row)
    db.commit()
    return AuthTokenPair(
        access_token=access_token,
        refresh_token=refresh_plain,
        access_token_expires_in=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
    )
