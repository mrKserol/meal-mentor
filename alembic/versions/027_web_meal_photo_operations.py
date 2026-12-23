"""Persist completed photo operations for safe retry from PWA drafts."""

import sqlalchemy as sa
from alembic import context, op

revision = "027_web_meal_photo_operations"
down_revision = "026_independent_oauth_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if not context.is_offline_mode() and sa.inspect(op.get_bind()).has_table("web_meal_photo_operations"):
        return
    op.create_table(
        "web_meal_photo_operations",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("draft_id", sa.String(36), primary_key=True),
        sa.Column("operation", sa.String(80), primary_key=True),
        sa.Column("response", sa.JSON(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("web_meal_photo_operations")
