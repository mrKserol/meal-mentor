"""Keep provider attempts and reconciliation evidence on the logical operation."""

import sqlalchemy as sa
from alembic import op

revision = "033_ai_attempts"
down_revision = "032_allergen_check"
branch_labels = None
depends_on = None


def upgrade():
    for name in ("attempts", "audit"):
        op.add_column("ai_reservations", sa.Column(name, sa.JSON(), nullable=False, server_default="[]"))


def downgrade():
    raise RuntimeError("Preserve provider and reconciliation history. Restore a verified backup.")
