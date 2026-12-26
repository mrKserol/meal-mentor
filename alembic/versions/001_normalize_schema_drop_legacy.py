"""Drop legacy meal_logs/users and create normalized schema.

Revision ID: 001_normalize
Revises:
Create Date: 2026-03-18

"""
from alembic import op
import sqlalchemy as sa

revision = "001_normalize"
down_revision = None
branch_labels = None
depends_on = None


def _initial_schema() -> sa.MetaData:
    # Freeze revision 001 at its original schema (a5d1c84). Later revisions own
    # their DDL even when the running application's ORM already declares it.
    metadata = sa.MetaData()
    sa.Table(
        "users", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("telegram_id", sa.Integer, unique=True, index=True, nullable=False),
        sa.Column("username", sa.String(255), nullable=True),
        sa.Column("first_name", sa.String(255), nullable=True),
        sa.Column("sex", sa.String(20), nullable=True),
        sa.Column("birth_date", sa.Date, nullable=True),
        sa.Column("height_cm", sa.Integer, nullable=True),
        sa.Column("weight_kg", sa.Float, nullable=True),
        sa.Column("goal", sa.String(100), nullable=True),
        sa.Column("activity_level", sa.String(50), nullable=True),
        sa.Column("timezone", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime),
        sa.Column("updated_at", sa.DateTime),
    )

    sa.Table(
        "meals", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("telegram_file_id", sa.String(255), nullable=True),
        sa.Column("meal_type", sa.String(50), nullable=True),
        sa.Column("source_type", sa.String(50), nullable=True),
        sa.Column("meal_datetime", sa.DateTime, nullable=False),
        sa.Column("created_at", sa.DateTime),
        sa.Column("notes", sa.Text, nullable=True),
    )

    sa.Table(
        "meal_items", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("meal_id", sa.ForeignKey("meals.id"), nullable=False, index=True),
        sa.Column("item_name", sa.String(255), nullable=False),
        sa.Column("estimated_weight_g", sa.Integer, nullable=True),
        sa.Column("quantity", sa.Integer, nullable=True),
        sa.Column("confidence", sa.Integer, nullable=True),
        sa.Column("raw_recognition_text", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime),
    )

    sa.Table(
        "meal_item_nutrition", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("meal_item_id", sa.ForeignKey("meal_items.id"), nullable=False, unique=True, index=True),
        sa.Column("calories", sa.Integer, nullable=True),
        sa.Column("protein_g", sa.Integer, nullable=True),
        sa.Column("fat_g", sa.Integer, nullable=True),
        sa.Column("carbs_g", sa.Integer, nullable=True),
        sa.Column("fiber_g", sa.Integer, nullable=True),
        sa.Column("sugar_g", sa.Integer, nullable=True),
        sa.Column("sodium_mg", sa.Integer, nullable=True),
        sa.Column("created_at", sa.DateTime),
    )

    sa.Table(
        "daily_summary", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("total_calories", sa.Integer, nullable=True),
        sa.Column("total_protein_g", sa.Integer, nullable=True),
        sa.Column("total_fat_g", sa.Integer, nullable=True),
        sa.Column("total_carbs_g", sa.Integer, nullable=True),
        sa.Column("meal_count", sa.Integer, nullable=True),
        sa.Column("created_at", sa.DateTime),
        sa.Column("updated_at", sa.DateTime),
        sa.UniqueConstraint("user_id", "date", name="uq_daily_summary_user_date"),
    )

    sa.Table(
        "recommendations_log", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("date", sa.Date, nullable=False, index=True),
        sa.Column("recommendation_text", sa.Text, nullable=False),
        sa.Column("reason_json", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime),
    )

    sa.Table(
        "user_measurements", metadata,
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("measured_at", sa.DateTime, nullable=False),
        sa.Column("weight_kg", sa.Float, nullable=True),
        sa.Column("waist_cm", sa.Float, nullable=True),
        sa.Column("body_fat_percent", sa.Float, nullable=True),
        sa.Column("notes", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime),
    )
    return metadata


def upgrade() -> None:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    tables = set(inspector.get_table_names())

    if "meal_logs" in tables:
        op.drop_table("meal_logs")

    if "users" in tables:
        user_cols = {c["name"] for c in inspector.get_columns("users")}
        if "first_name" not in user_cols:
            op.drop_table("users")

    _initial_schema().create_all(bind=conn)


def downgrade() -> None:
    conn = op.get_bind()
    _initial_schema().drop_all(bind=conn)
