"""Preserve former assignments as unconfirmed history."""

import secrets

import sqlalchemy as sa
from alembic import op

revision = "030_curator_consent"
down_revision = "029_user_foods"
branch_labels = None
depends_on = None


def upgrade():
    db = op.get_bind()
    op.add_column("users", sa.Column("curator_code", sa.String(12)))
    op.create_index("ix_users_curator_code", "users", ["curator_code"], unique=True)
    op.add_column("user_feature_overrides", sa.Column("expires_at", sa.DateTime()))
    for field in ("confirmed_at", "revoked_at"):
        op.add_column("curator_user_assignments", sa.Column(field, sa.DateTime()))
    op.create_table(
        "curator_lookups",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("window_start", sa.DateTime(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("curator_code", sa.String(12)),
        sa.Column("confirmation", sa.String(64)),
        sa.Column("expires_at", sa.DateTime()),
    )
    # Do not silently interpret an unrelated, previously unreserved key as a grant.
    if db.scalar(sa.text("SELECT count(*) FROM user_feature_overrides WHERE feature_key='curator_enabled'")):
        raise RuntimeError("Review existing curator_enabled overrides before migration")
    ids = (
        db.execute(
            sa.text(
                """
        SELECT id FROM users WHERE role='curator' OR (role='admin' AND EXISTS (
            SELECT 1 FROM curator_user_assignments a JOIN users target ON target.id=a.user_id
            WHERE a.curator_id=users.id AND a.user_id<>users.id))
    """
            )
        )
        .scalars()
        .all()
    )
    codes = set()
    for uid in ids:
        while True:
            code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(12))
            if code not in codes:
                codes.add(code)
                break
        db.execute(sa.text("UPDATE users SET curator_code=:code WHERE id=:uid"), dict(code=code, uid=uid))
        db.execute(
            sa.text(
                """
            INSERT INTO user_feature_overrides
            (user_id, feature_key, value_type, value_bool, reason, created_at, updated_at)
            VALUES (:uid, 'curator_enabled', 'boolean', true, 'legacy-030', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        """
            ),
            dict(uid=uid),
        )
    db.execute(sa.text("UPDATE users SET role='user' WHERE role='curator'"))


def downgrade():
    raise RuntimeError(
        "Restoring legacy access would expose unconfirmed diaries. Restore the reviewed backup offline."
    )
