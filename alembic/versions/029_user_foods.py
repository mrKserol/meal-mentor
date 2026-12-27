"""Private, immutable user-owned nutrition profiles."""
import sqlalchemy as sa
from alembic import op

revision = "029_user_foods"
down_revision = "028_meal_nutrition_snapshot"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "user_foods",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("name_key", sa.String(255), nullable=False),
        sa.Column("calories", sa.Float(), nullable=False),
        sa.Column("proteins", sa.Float(), nullable=False),
        sa.Column("fats", sa.Float(), nullable=False),
        sa.Column("carbohydrates", sa.Float(), nullable=False),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "name_key", "calories", "proteins", "fats", "carbohydrates", "source",
                            name="uq_user_food_profile"),
    )
    op.create_index("ix_user_foods_user_id", "user_foods", ["user_id"])


def downgrade():
    op.drop_index("ix_user_foods_user_id", table_name="user_foods")
    op.drop_table("user_foods")
