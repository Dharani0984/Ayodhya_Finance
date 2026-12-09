"""Shared database configuration and session/table access."""
from functools import lru_cache
import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import MetaData, Table, create_engine

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

IDENTITY_TABLES = {
    name: f"identity_{name}"
    for name in (
        "users", "roles", "user_branch_roles", "branches", "role_permission",
        "access_audit", "org_bulk_imports",
    )
}


@lru_cache
def database(service: str):
    """Return the configured SQLAlchemy engine for a database service."""
    return create_engine(os.environ[f"{service.upper()}_DATABASE_URL"], pool_pre_ping=True)


@lru_cache
def table(service: str, name: str):
    """Reflect a table, applying the identity module's physical prefix."""
    physical_name = IDENTITY_TABLES.get(name, name) if service == "identity" else name
    return Table(physical_name, MetaData(), autoload_with=database(service))
