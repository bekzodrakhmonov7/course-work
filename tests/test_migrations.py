"""The migrations and the models describe the same database.

The other tests build their tables straight from the models, so nothing else
would notice a model changed without a migration, or a migration that builds
something the models do not describe.
"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from course_work.database import Base


def _alembic(connection) -> Config:
    config = Config("alembic.ini")
    config.attributes["connection"] = connection
    return config


async def test_the_migrations_build_the_database_the_models_describe(empty_schema):
    def migrate_then_compare(connection):
        command.upgrade(_alembic(connection), "head")
        context = MigrationContext.configure(
            connection, opts={"compare_type": True, "compare_server_default": True}
        )
        return compare_metadata(context, Base.metadata)

    async with empty_schema.begin() as connection:
        differences = await connection.run_sync(migrate_then_compare)

    assert differences == []


async def test_the_migrations_can_be_undone_and_run_again(empty_schema):
    def up_down_up(connection):
        config = _alembic(connection)
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        after_downgrade = inspect(connection).get_table_names()
        command.upgrade(config, "head")
        return after_downgrade, inspect(connection).get_table_names()

    async with empty_schema.begin() as connection:
        after_downgrade, after_upgrade = await connection.run_sync(up_down_up)

    assert after_downgrade == ["alembic_version"]
    assert set(Base.metadata.tables) <= set(after_upgrade)
