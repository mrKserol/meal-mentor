"""Store the source nutrient snapshot for catalog-backed meal items."""

import sqlalchemy as sa
from alembic import op

revision = "028_meal_nutrition_snapshot"
down_revision = "027_web_meal_photo_operations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("meal_items") as batch:
        batch.add_column(sa.Column("nutrition_snapshot", sa.JSON(none_as_null=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("meal_items") as batch:
        batch.drop_column("nutrition_snapshot")
