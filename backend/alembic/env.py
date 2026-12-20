from logging.config import fileConfig
from pathlib import Path

from alembic import context
from app.core.config import get_settings
from app.db.base import Base
from app.models import *  # noqa: F401, F403
from sqlalchemy import engine_from_config, pool

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
# Allow overriding URL via -x sqlalchemy.url=... or existing config value
x_args = context.get_x_argument(as_dictionary=True)
sync_url = x_args.get("sqlalchemy.url") or settings.database_sync_url
config.set_main_option("sqlalchemy.url", sync_url)

if sync_url.startswith("sqlite:///"):
    db_file = sync_url.removeprefix("sqlite:///")
    if db_file and db_file != ":memory:":
        Path(db_file).parent.mkdir(parents=True, exist_ok=True)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
