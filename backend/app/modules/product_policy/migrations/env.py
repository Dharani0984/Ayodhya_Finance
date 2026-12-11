import os
from pathlib import Path
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[4] / ".env")

config = context.config
if config.config_file_name:
    fileConfig(config.config_file_name)
target_metadata = None

def run_migrations_online():
    url = os.getenv("PRODUCT_POLICY_DATABASE_URL") or os.environ["LOS_DATABASE_URL"]
    engine = create_engine(url, poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata,
                          version_table="product_policy_alembic_version")
        with context.begin_transaction():
            context.run_migrations()

run_migrations_online()
