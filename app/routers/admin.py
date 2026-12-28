from datetime import datetime
from pydantic import BaseModel, Field
from app.services import access_changes as changes
from app.services.entitlements import build_user_entitlements
from app.db.models import Addon, AddonGrant, AccessEvent

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session, joinedload

from app.services.curator_access import KEY, active_grant, can_curate, set_grant
from app.auth.dependencies import require_admin
from app.db.models import (
    DailySummary,
    FeatureUsage,
    Meal,
    Plan,
    PlanFeature,
    RecommendationsLog,
    RefreshToken,
    Subscription,
    User,
    UserFeatureOverride,
    UserMeasurement,
)
from app.db.repository import get_active_subscription
from app.db.session import get_db
from app.schemas.admin import (
    AdminGrantSubscriptionRequest,
    AdminPlanCreateRequest,
    AdminPlanFeatureResponse,
    AdminPlanFeatureUpsertRequest,
    AdminPlanResponse,
    AdminPlanUpdateRequest,
    AdminSubscriptionResponse,
    AdminUserDetail,
    AdminUserFeatureOverrideResponse,
    AdminUserFeatureOverrideUpsertRequest,
    AdminUserListItem,
    AdminUserUpdateRequest,
)

router = APIRouter(prefix="/admin", tags=["admin"])


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = (
        db.query(User)
        .options(joinedload(User.auth_identities))
        .filter(User.id == user_id)
        .first()
    )
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user


def _get_plan_or_404(db: Session, plan_id: int) -> Plan:
    plan = db.query(Plan).options(joinedload(Plan.features)).filter(Plan.id == plan_id).first()
    if not plan:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")
    return plan


def _serialize_subscription(sub: Subscription) -> AdminSubscriptionResponse:
    user = sub.user
    plan_ref = sub.plan_ref
    return AdminSubscriptionResponse(
        id=sub.id,
        user_id=sub.user_id,
        user_email=user.email if user else None,
        user_name=(user.first_name or user.username) if user else None,
        plan=sub.plan,
        plan_id=sub.plan_id,
        plan_name=plan_ref.name if plan_ref else None,
        status=(
            "expired"
            if sub.status == "active" and sub.ends_at and sub.ends_at <= datetime.utcnow()
            else sub.status
        ),
        provider=sub.provider,
        payment_status=sub.payment_status,
        started_at=sub.started_at,
        ends_at=sub.ends_at,
        created_at=sub.created_at,
        updated_at=sub.updated_at,
        activated_by_admin_id=sub.activated_by_admin_id,
    )


def _get_user_provider(user: User) -> str:
    if user.auth_identities:
        return ", ".join(sorted({identity.provider for identity in user.auth_identities}))
    if user.telegram_id:
        return "telegram"
    if user.email:
        return "email"
    return "unknown"


def _serialize_user_list_item(db: Session, user: User) -> AdminUserListItem:
    active_sub = get_active_subscription(db, user.id)
    return AdminUserListItem(
        id=user.id,
        email=user.email,
        provider=_get_user_provider(user),
        telegram_id=user.telegram_id,
        username=user.username,
        first_name=user.first_name,
        role=user.role,
        curator_enabled=can_curate(db, user.id),
        status=user.status,
        subscription_status=(
            (active_sub.plan_ref.name if active_sub.plan_ref else active_sub.plan) if active_sub else "Free"
        ),
        created_at=user.created_at,
        updated_at=user.updated_at,
        active_subscription_ends_at=active_sub.ends_at if active_sub else None,
    )


def _apply_feature_payload(row: PlanFeature | UserFeatureOverride, payload: AdminPlanFeatureUpsertRequest | AdminUserFeatureOverrideUpsertRequest) -> None:
    if isinstance(row, PlanFeature) and KEY in (row.feature_key, payload.feature_key):
        raise HTTPException(422, "Режим куратора выдаётся отдельно")
    if payload.feature_key in ("additives_enabled", "ai_chat_enabled") and payload.value_type != "boolean":
        raise HTTPException(422, "Укажите логическое значение")
    row.feature_key = payload.feature_key
    row.value_type = payload.value_type
    row.value_bool = payload.value_bool if payload.value_type == "boolean" else None
    row.value_int = payload.value_int if payload.value_type == "limit" else None
    row.value_text = payload.value_text if payload.value_type == "text" else None
    row.updated_at = datetime.utcnow()


@router.get("/users", response_model=list[AdminUserListItem])
def list_users(
    q: str | None = None,
    role: str | None = None,
    curator_enabled: bool | None = None,
    status_q: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _ = admin
    query = db.query(User).options(joinedload(User.auth_identities)).order_by(User.created_at.desc())
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                User.email.ilike(like),
                User.username.ilike(like),
                User.first_name.ilike(like),
                cast(User.telegram_id, String).ilike(like),
            )
        )
    if role:
        query = query.filter(User.role == role)
    if curator_enabled is not None:
        query = query.filter(active_grant() if curator_enabled else ~active_grant())
    if status_q:
        query = query.filter(User.status == status_q)
    users = query.offset(offset).limit(limit).all()
    return [_serialize_user_list_item(db, user) for user in users]


@router.get("/users/{user_id}", response_model=AdminUserDetail)
def get_user_detail(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _ = admin
    user = _get_user_or_404(db, user_id)
    active_sub = get_active_subscription(db, user.id)
    subscriptions = (
        db.query(Subscription)
        .options(joinedload(Subscription.user), joinedload(Subscription.plan_ref))
        .filter(Subscription.user_id == user.id)
        .order_by(Subscription.created_at.desc())
        .limit(20)
        .all()
    )
    overrides = db.query(UserFeatureOverride).filter(UserFeatureOverride.user_id == user.id).order_by(UserFeatureOverride.feature_key).all()
    base = _serialize_user_list_item(db, user).model_dump()
    return AdminUserDetail(
        **base,
        active_subscription=_serialize_subscription(active_sub) if active_sub else None,
        subscriptions=[_serialize_subscription(sub) for sub in subscriptions],
        feature_overrides=[
            AdminUserFeatureOverrideResponse.model_validate(override, from_attributes=True) for override in overrides
        ],
    )


def _lock_admin_change(db: Session, actor: User, target_id: int) -> User:
    # Lock in the same order and reload the actor after waiting for a competing admin.
    rows = (db.query(User).filter(or_(User.role == "admin", User.id.in_([actor.id, target_id])))
            .order_by(User.id).with_for_update().populate_existing().all())
    if actor.role != "admin" or actor.status != "active" or actor not in rows:
        raise HTTPException(403, "Admin access required")
    target = next((row for row in rows if row.id == target_id), None)
    if not target:
        raise HTTPException(404, "User not found")
    return target


@router.patch("/users/{user_id}", response_model=AdminUserListItem)
def update_user(
    user_id: int,
    payload: AdminUserUpdateRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = _lock_admin_change(db, admin, user_id)
    data = payload.model_dump(exclude_unset=True)
    if any(v is None for v in data.values()):
        raise HTTPException(422, "Пустое значение права или статуса")
    if user.id == admin.id and (data.get("status") == "blocked" or data.get("curator_enabled")):
        raise HTTPException(403, "Нельзя заблокировать себя или повысить свои права")
    if (user.role == "admin" and user.status == "active"
            and (data.get("role") == "user" or data.get("status") == "blocked")
            and not db.query(User.id).filter(User.role == "admin", User.status == "active", User.id != user_id).first()):
        raise HTTPException(409, "Нужен хотя бы один активный администратор")
    if "curator_enabled" in data:
        set_grant(db, user, data.pop("curator_enabled"), admin.id)
    for field, value in data.items():
        setattr(user, field, value)
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)
    return _serialize_user_list_item(db, user)


@router.post("/users/{user_id}/block", response_model=AdminUserListItem)
def block_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return update_user(user_id, AdminUserUpdateRequest(status="blocked"), admin, db)


@router.post("/users/{user_id}/unblock", response_model=AdminUserListItem)
def unblock_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return update_user(user_id, AdminUserUpdateRequest(status="active"), admin, db)


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Нельзя удалить свою учётную запись",
        )

    user = _lock_admin_change(db, admin, user_id)
    if user.role == "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Нельзя удалить пользователя с ролью admin",
        )

    for meal in db.query(Meal).filter(Meal.user_id == user_id).all():
        db.delete(meal)

    db.query(DailySummary).filter(DailySummary.user_id == user_id).delete(synchronize_session=False)
    db.query(Subscription).filter(Subscription.user_id == user_id).delete(synchronize_session=False)
    db.query(Subscription).filter(Subscription.activated_by_admin_id == user_id).update(
        {Subscription.activated_by_admin_id: None},
        synchronize_session=False,
    )
    db.query(RecommendationsLog).filter(RecommendationsLog.user_id == user_id).delete(synchronize_session=False)
    db.query(UserMeasurement).filter(UserMeasurement.user_id == user_id).delete(synchronize_session=False)
    db.query(FeatureUsage).filter(FeatureUsage.user_id == user_id).delete(synchronize_session=False)
    db.query(RefreshToken).filter(RefreshToken.user_id == user_id).delete(synchronize_session=False)

    from app.db.models import UserFood
    db.query(UserFood).filter(UserFood.user_id == user_id).delete(synchronize_session=False)
    db.delete(user)
    db.commit()


@router.get("/nutrition/catalog-gaps")
def nutrition_catalog_gaps(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    from app.services.personal_foods import catalog_gaps
    return catalog_gaps(db)


@router.get("/plans", response_model=list[AdminPlanResponse])
def list_plans(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    return db.query(Plan).options(joinedload(Plan.features)).order_by(Plan.sort_order, Plan.id).all()


@router.post("/plans", response_model=AdminPlanResponse, status_code=status.HTTP_201_CREATED)
def create_plan(payload: AdminPlanCreateRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    if db.query(Plan).filter(Plan.code == payload.code).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Plan code already exists")
    plan = Plan(**payload.model_dump())
    db.add(plan)
    db.commit()
    db.refresh(plan)
    return _get_plan_or_404(db, plan.id)


@router.get("/plans/{plan_id}", response_model=AdminPlanResponse)
def get_plan(plan_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    return _get_plan_or_404(db, plan_id)


@router.patch("/plans/{plan_id}", response_model=AdminPlanResponse)
def update_plan(plan_id: int, payload: AdminPlanUpdateRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    plan = _get_plan_or_404(db, plan_id)
    data = payload.model_dump(exclude_unset=True)
    if (
        "code" in data
        and data["code"] != plan.code
        and (
            plan.code in ("free", "standard", "premium")
            or db.query(Plan).filter(Plan.code == data["code"]).first()
        )
    ):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Plan code already exists")
    for field, value in data.items():
        setattr(plan, field, value)
    plan.updated_at = datetime.utcnow()
    db.commit()
    return _get_plan_or_404(db, plan.id)


@router.delete("/plans/{plan_id}", response_model=AdminPlanResponse | dict)
def delete_plan(plan_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    plan = _get_plan_or_404(db, plan_id)
    if plan.code in ("free", "standard", "premium"):
        raise HTTPException(409, "Нельзя удалить системный тариф")
    has_subscriptions = db.query(Subscription.id).filter(Subscription.plan_id == plan.id).first() is not None
    if has_subscriptions:
        plan.is_active = False
        plan.updated_at = datetime.utcnow()
        db.commit()
        return _get_plan_or_404(db, plan.id)
    db.delete(plan)
    db.commit()
    return {"deleted": True}


@router.post("/plans/{plan_id}/features", response_model=AdminPlanFeatureResponse, status_code=status.HTTP_201_CREATED)
def create_plan_feature(plan_id: int, payload: AdminPlanFeatureUpsertRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    _get_plan_or_404(db, plan_id)
    if db.query(PlanFeature).filter(PlanFeature.plan_id == plan_id, PlanFeature.feature_key == payload.feature_key).first():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Feature already exists for plan")
    feature = PlanFeature(plan_id=plan_id, feature_name=payload.feature_name)
    _apply_feature_payload(feature, payload)
    db.add(feature)
    db.commit()
    db.refresh(feature)
    return feature


@router.patch("/plans/{plan_id}/features/{feature_id}", response_model=AdminPlanFeatureResponse)
def update_plan_feature(plan_id: int, feature_id: int, payload: AdminPlanFeatureUpsertRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    feature = db.query(PlanFeature).filter(PlanFeature.id == feature_id, PlanFeature.plan_id == plan_id).first()
    if not feature:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feature not found")
    feature.feature_name = payload.feature_name
    _apply_feature_payload(feature, payload)
    db.commit()
    db.refresh(feature)
    return feature


@router.put("/plans/{plan_id}/features/{feature_key}", response_model=AdminPlanFeatureResponse)
def upsert_plan_feature(plan_id: int, feature_key: str, payload: AdminPlanFeatureUpsertRequest, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    _get_plan_or_404(db, plan_id)
    feature = db.query(PlanFeature).filter(PlanFeature.plan_id == plan_id, PlanFeature.feature_key == feature_key).first()
    if feature is None:
        feature = PlanFeature(plan_id=plan_id)
        db.add(feature)
    feature.feature_key = feature_key
    feature.feature_name = payload.feature_name
    payload.feature_key = feature_key
    _apply_feature_payload(feature, payload)
    db.commit()
    db.refresh(feature)
    return feature


@router.delete("/plans/{plan_id}/features/{feature_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plan_feature(plan_id: int, feature_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    feature = db.query(PlanFeature).filter(PlanFeature.id == feature_id, PlanFeature.plan_id == plan_id).first()
    if not feature:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feature not found")
    db.delete(feature)
    db.commit()


@router.get("/subscriptions", response_model=list[AdminSubscriptionResponse])
def list_subscriptions(
    user_id: int | None = None,
    status_q: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _ = admin
    query = db.query(Subscription).options(joinedload(Subscription.user), joinedload(Subscription.plan_ref)).order_by(Subscription.created_at.desc())
    if user_id is not None:
        query = query.filter(Subscription.user_id == user_id)
    if status_q:
        now = datetime.utcnow()
        if status_q == "active":
            query = query.filter(Subscription.status == "active", Subscription.ends_at > now)
        elif status_q == "expired":
            query = query.filter(
                or_(
                    Subscription.status == "expired",
                    (Subscription.status == "active") & (Subscription.ends_at <= now),
                )
            )
        else:
            query = query.filter(Subscription.status == status_q)
    return [_serialize_subscription(sub) for sub in query.offset(offset).limit(limit).all()]


@router.post("/users/{user_id}/grant-subscription", response_model=AdminSubscriptionResponse)
def grant_subscription(
    user_id: int,
    payload: AdminGrantSubscriptionRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return _serialize_subscription(changes.subscription(db, admin, user_id, "grant", payload))


@router.post("/subscriptions/{sub_id}/extend", response_model=AdminSubscriptionResponse)
def extend_subscription(
    sub_id: int, payload: changes.Extend, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    return _serialize_subscription(changes.subscription(db, admin, None, "extend", payload, sub_id))


@router.post("/subscriptions/{sub_id}/change", response_model=AdminSubscriptionResponse)
def change_subscription(
    sub_id: int, payload: changes.Change, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    return _serialize_subscription(changes.subscription(db, admin, None, "change", payload, sub_id))


@router.post("/subscriptions/{sub_id}/cancel", response_model=AdminSubscriptionResponse)
def cancel_subscription(
    sub_id: int, payload: changes.Confirm, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    return _serialize_subscription(changes.subscription(db, admin, None, "cancel", payload, sub_id))


class CatalogPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    price_kopecks: int | None = Field(default=None, ge=0)
    period_days: int | None = Field(default=None, gt=0)
    is_active: bool | None = None
    chat_limit: int | None = Field(default=None, ge=-1)


@router.get("/addons")
def catalog(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    return db.query(Addon).order_by(Addon.code).all()


@router.patch("/addons/{code}")
def edit_catalog(
    code: str, payload: CatalogPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    row = db.get(Addon, code)
    if not row:
        raise HTTPException(404)
    for k, v in payload.model_dump(exclude_unset=True).items():
        if k == "chat_limit":
            if code != "ai_chat" or v is None:
                raise HTTPException(422)
            row.features = {**row.features, "daily_ai_chat_messages_limit": v}
        elif k == "period_days" and row.period_months:
            raise HTTPException(422, "У куратора календарный месяц")
        elif v is not None or k in ("price_kopecks", "period_days"):
            setattr(row, k, v)
        else:
            raise HTTPException(422)
    db.commit()
    db.refresh(row)
    return row


@router.get("/users/{user_id}/addons")
def user_addons(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = _get_user_or_404(db, user_id)
    now = datetime.utcnow()
    history = [
        dict(
            id=row.id,
            code=row.code,
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            source=row.source,
            revoked_at=row.revoked_at,
            status="expired" if row.status == "active" and row.ends_at <= now else row.status,
        )
        for row in db.query(AddonGrant).filter_by(user_id=user_id).order_by(AddonGrant.id.desc())
    ]
    return {
        **build_user_entitlements(db, user),
        "history": history,
        "events": db.query(AccessEvent)
        .filter_by(user_id=user_id)
        .order_by(AccessEvent.created_at.desc())
        .all(),
    }


@router.post("/users/{user_id}/addons")
def issue_addon(
    user_id: int, payload: changes.Issue, admin: User = Depends(require_admin), db: Session = Depends(get_db)
):
    return changes.issue(db, admin, user_id, payload)


@router.post("/addon-grants/{grant_id}/revoke")
def revoke_addon(
    grant_id: int,
    payload: changes.Operation,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return changes.revoke(db, admin, grant_id, payload)


@router.get("/users/{user_id}/feature-overrides", response_model=list[AdminUserFeatureOverrideResponse])
def list_user_feature_overrides(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    _get_user_or_404(db, user_id)
    return db.query(UserFeatureOverride).filter(UserFeatureOverride.user_id == user_id).order_by(UserFeatureOverride.feature_key).all()


@router.put("/users/{user_id}/feature-overrides/{feature_key}", response_model=AdminUserFeatureOverrideResponse)
def upsert_user_feature_override(
    user_id: int,
    feature_key: str,
    payload: AdminUserFeatureOverrideUpsertRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    _ = admin
    _get_user_or_404(db, user_id)
    if feature_key == KEY:
        raise HTTPException(403, "Use the dedicated curator control")
    override = db.query(UserFeatureOverride).filter(UserFeatureOverride.user_id == user_id, UserFeatureOverride.feature_key == feature_key).first()
    if override is None:
        override = UserFeatureOverride(user_id=user_id)
        db.add(override)
    override.feature_key = feature_key
    payload.feature_key = feature_key
    _apply_feature_payload(override, payload)
    override.reason = payload.reason
    db.commit()
    db.refresh(override)
    return override


@router.delete("/users/{user_id}/feature-overrides/{feature_key}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user_feature_override(user_id: int, feature_key: str, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    _ = admin
    if feature_key == KEY and user_id == admin.id:
        raise HTTPException(403, "Use the dedicated curator control")
    override = db.query(UserFeatureOverride).filter(UserFeatureOverride.user_id == user_id, UserFeatureOverride.feature_key == feature_key).first()
    if not override:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Override not found")
    db.delete(override)
    db.commit()
