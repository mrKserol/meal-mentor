"""Preserve category rows. Require explicit opt-in even for existing profiles."""

from alembic import op
import sqlalchemy as sa

revision = "032_allergen_check"
down_revision = "031_addons"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "users", sa.Column("allergen_check_enabled", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade():
    raise RuntimeError("Preserve opt-ins. Roll back application code or restore an offline backup.")
