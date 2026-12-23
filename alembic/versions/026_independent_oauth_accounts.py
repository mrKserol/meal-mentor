"""Allow shared contact emails while keeping password logins unambiguous."""

import sqlalchemy as sa
from alembic import op

revision = "026_independent_oauth_accounts"
down_revision = "025_ai_chat_pg_idx"
branch_labels = None
depends_on = None


def upgrade() -> None:
    has_password = sa.text("hashed_password IS NOT NULL")
    op.create_index(
        "uq_users_password_email",
        "users",
        [sa.text("lower(email)")],
        unique=True,
        postgresql_where=has_password,
        sqlite_where=has_password,
        if_not_exists=True,
    )
    op.drop_index("ix_users_email", table_name="users")
    op.create_index("ix_users_email", "users", ["email"])


def downgrade() -> None:
    # Create the old constraint before dropping anything. Existing duplicates
    # make the downgrade fail without modifying or discarding accounts.
    op.create_index("uq_users_email_downgrade", "users", ["email"], unique=True)
    op.drop_index("ix_users_email", table_name="users")
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.drop_index("uq_users_email_downgrade", table_name="users")
    op.drop_index("uq_users_password_email", table_name="users")
