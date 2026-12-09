import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = None

def run_migrations_online():
    url = os.getenv("PRODUCT_POLICY_DATABASE_URL")
    if not url:
        raise RuntimeError("PRODUCT_POLICY_DATABASE_URL is not configured")
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          version_table="product_policy_alembic_version")
        with context.begin_transaction():
            context.run_migrations()

run_migrations_online()
