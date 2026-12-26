"""Prevent the bootstrap migration from leaking tables from the live ORM."""

from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect


def test_initial_revision_creates_only_its_original_schema():
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("001_normalize")
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        context = MigrationContext.configure(connection)
        with Operations.context(context):
            revision.module.upgrade()

        schema = inspect(connection)
        assert set(schema.get_table_names()) == {
            "users", "meals", "meal_items", "meal_item_nutrition",
            "daily_summary", "recommendations_log", "user_measurements",
        }
        columns = {column["name"]: column for column in schema.get_columns("users")}
        assert columns["telegram_id"]["nullable"] is False
        assert "email" not in columns
        assert "nutrition_snapshot" not in {column["name"] for column in schema.get_columns("meal_items")}

        with Operations.context(context):
            revision.module.downgrade()
        assert not inspect(connection).get_table_names()
    engine.dispose()
