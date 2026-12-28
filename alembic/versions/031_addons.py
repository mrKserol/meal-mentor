"""One base plan, independent option periods, audit and AI reservations."""

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "031_addons"
down_revision = "030_curator_consent"
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    if db.dialect.name == "postgresql":
        db.execute(sa.text("LOCK TABLE subscriptions IN SHARE ROW EXCLUSIVE MODE"))
        # Subscription boundaries are UTC timestamps without time zone.
        now_utc = db.scalar(sa.text("SELECT CURRENT_TIMESTAMP AT TIME ZONE 'UTC'"))
    else:
        now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    params = {"now_utc": now_utc}
    bad = db.scalar(
        sa.text(
            """SELECT count(*) FROM subscriptions WHERE status='active'
        AND (ends_at IS NULL OR started_at > :now_utc OR started_at >= ends_at)"""
        ),
        params,
    )
    conflicts = db.scalar(
        sa.text(
            """SELECT count(*) FROM (
        SELECT user_id FROM subscriptions WHERE status='active' AND ends_at > :now_utc
        GROUP BY user_id HAVING count(*)>1) AS conflicts"""
        ),
        params,
    )
    if bad or conflicts:
        raise RuntimeError(
            f"Review subscription aggregates before continuing: invalid={bad}, overlapping_users={conflicts}"
        )
    if db.scalar(sa.text("SELECT count(*) FROM plans WHERE code IN ('standard','premium')")):
        raise RuntimeError("Review pre-existing Standard/Premium configuration")
    db.execute(
        sa.text(
            "UPDATE subscriptions SET status='expired' WHERE status='active' AND ends_at <= :now_utc"
        ),
        params,
    )
    active = sa.text("status='active'")
    op.create_index(
        "uq_active_base",
        "subscriptions",
        ["user_id"],
        unique=True,
        postgresql_where=active,
        sqlite_where=active,
    )
    with op.batch_alter_table("plans") as batch:
        batch.alter_column("price_amount", existing_type=sa.Integer(), nullable=True)

    def uid():
        return sa.Column(
            "user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        )

    catalog = op.create_table(
        "addons",
        sa.Column("code", sa.String(32), primary_key=True),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("price_kopecks", sa.Integer()),
        sa.Column("period_days", sa.Integer()),
        sa.Column("period_months", sa.Integer()),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("eligible", sa.JSON(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
    )
    op.create_table(
        "addon_grants",
        sa.Column("id", sa.Integer(), primary_key=True),
        uid(),
        sa.Column("code", sa.String(32), sa.ForeignKey("addons.code"), nullable=False),
        sa.Column("starts_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("revoked_at", sa.DateTime()),
    )
    op.create_index("ix_addon_grants_user_id", "addon_grants", ["user_id"])
    op.create_index(
        "uq_active_addon",
        "addon_grants",
        ["user_id", "code"],
        unique=True,
        postgresql_where=active,
        sqlite_where=active,
    )
    op.create_table(
        "access_events",
        sa.Column("operation_id", sa.String(36), primary_key=True),
        uid(),
        sa.Column("actor_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("result_id", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_access_events_user_id", "access_events", ["user_id"])
    op.create_table(
        "ai_reservations",
        uid(),
        sa.Column("operation", sa.String(160), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("periods", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "operation"),
    )
    # New plans copy deployed configuration, never rewrite the legacy rows.
    for source, code in (("basic_month", "standard"), ("pro_month", "premium")):
        db.execute(
            sa.text(
                """INSERT INTO plans(code,name,price_amount,currency,period_days,is_active,sort_order,created_at,updated_at)
            SELECT :code,:name,NULL,currency,period_days,true,sort_order,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP
            FROM plans WHERE code=:source"""
            ),
            dict(code=code, name=code.title(), source=source),
        )
        pid = db.scalar(sa.text("SELECT id FROM plans WHERE code=:code"), dict(code=code))
        if not pid:
            raise RuntimeError("Missing legacy plan configuration")
        db.execute(
            sa.text(
                """INSERT INTO plan_features(plan_id,feature_key,feature_name,value_type,value_bool,value_int,value_text,created_at,updated_at)
            SELECT :pid,feature_key,feature_name,value_type,value_bool,value_int,value_text,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP
            FROM plan_features WHERE plan_id=(SELECT id FROM plans WHERE code=:source)
            AND feature_key NOT IN ('ai_chat_enabled','additives_enabled','curator_enabled','daily_meal_recognition_limit')"""
            ),
            dict(pid=pid, source=source),
        )
        for key in ("ai_chat_enabled", "additives_enabled"):
            db.execute(
                sa.text(
                    """INSERT INTO plan_features(plan_id,feature_key,feature_name,value_type,value_bool)
                VALUES (:pid,:key,:key,'boolean',:included)"""
                ),
                dict(pid=pid, key=key, included=code == "premium"),
            )
        if code == "standard":
            db.execute(
                sa.text(
                    """INSERT INTO plan_features(plan_id,feature_key,feature_name,value_type,value_int)
                VALUES (:pid,'daily_meal_recognition_limit','Фото и текст за сутки','limit',10)"""
                ),
                dict(pid=pid),
            )
    chat_limit = db.scalar(
        sa.text(
            """SELECT value_int FROM plan_features WHERE plan_id=(SELECT id FROM plans WHERE code='premium')
        AND feature_key='daily_ai_chat_messages_limit'"""
        )
    )
    for code, name in (("curator", "Куратор"), ("additives", "Добавки"), ("ai_chat", "Чат с ИИ")):
        features = {code + "_enabled": True}
        if code == "ai_chat" and chat_limit is not None:
            features["daily_ai_chat_messages_limit"] = chat_limit
        db.execute(
            catalog.insert().values(
                code=code,
                display_name=name,
                features=features,
                is_active=True,
                price_kopecks=19900 if code == "curator" else None,
                period_months=1 if code == "curator" else None,
                eligible=["*"] if code == "curator" else ["standard", "premium"],
            )
        )


def downgrade():
    raise RuntimeError("Do not drop grants, subscription history or reservations. Restore an offline backup.")
