import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

from course_work.config import get_settings
from course_work.database import Base
from course_work import models  # noqa: F401

config = context.config

# A caller that is already connected hands its connection in through
# `config.attributes["connection"]` (the tests do, to migrate a throwaway
# schema); the migrations then run on it, and logging is left as the caller set it.
handed_connection = config.attributes.get("connection")

if config.config_file_name is not None and handed_connection is None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=get_settings().sqlalchemy_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_settings().sqlalchemy_database_url
    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
elif handed_connection is not None:
    do_run_migrations(handed_connection)
else:
    asyncio.run(run_migrations_online())
