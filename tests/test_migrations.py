"""The migrations and the models describe the same database.

The other tests build their tables straight from the models, so nothing else
would notice a model changed without a migration, or a migration that builds
something the models do not describe.
"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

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


async def test_superadmins_become_system_administrators_and_the_stored_type_loses_the_value(empty_schema):
    def roles_and_offered(connection):
        roles = dict(connection.execute(text("SELECT email, role::text FROM users")).all())
        # Read from the catalog: a statement naming the type itself is cached and breaks once the type is replaced.
        offered = connection.execute(
            text(
                "SELECT array_agg(enumlabel::text ORDER BY enumsortorder) FROM pg_enum JOIN pg_type ON pg_type.oid = enumtypid "
                "WHERE typname = 'global_role' AND typnamespace = current_schema()::regnamespace"
            )
        ).scalar()
        return roles, offered

    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0001")
        for role in ("user", "admin", "superadmin"):
            connection.execute(
                text("INSERT INTO users (id, email, password_hash, role) VALUES (gen_random_uuid(), :email, 'x', :role)"),
                {"email": f"was-{role}@example.com", "role": role},
            )
        command.upgrade(config, "head")
        connection.execute(
            text("INSERT INTO users (id, email, password_hash) VALUES (gen_random_uuid(), 'default@example.com', 'x')")
        )
        upgraded = roles_and_offered(connection)
        command.downgrade(config, "0001")
        return upgraded, roles_and_offered(connection)

    async with empty_schema.begin() as connection:
        (roles, offered), (roles_after_downgrade, offered_after_downgrade) = await connection.run_sync(migrate)

    assert roles == {
        "was-user@example.com": "user",
        "was-admin@example.com": "admin",
        "was-superadmin@example.com": "admin",
        "default@example.com": "user",
    }
    assert offered == ["user", "admin"]
    assert roles_after_downgrade == roles
    assert offered_after_downgrade == ["user", "admin", "superadmin"]


async def test_a_hub_that_existed_before_hubs_could_be_archived_is_not_archived(empty_schema):
    def migrate(connection):
        config = _alembic(connection)
        command.upgrade(config, "0013")
        connection.execute(text("INSERT INTO hubs (id, name) VALUES (gen_random_uuid(), 'Research')"))
        command.upgrade(config, "head")
        return connection.execute(text("SELECT name, archived_at, archived_by_id FROM hubs")).all()

    async with empty_schema.begin() as connection:
        hubs = await connection.run_sync(migrate)

    assert [tuple(hub) for hub in hubs] == [("Research", None, None)]
