from datetime import datetime

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_audit_migration_copies_verifies_then_drops_legacy_table(tmp_path, monkeypatch):
    identity_path, audit_path = tmp_path / "identity.db", tmp_path / "audit.db"
    identity = create_engine(f"sqlite:///{identity_path}")
    with identity.begin() as connection:
        connection.execute(text("CREATE TABLE identity_access_audit (id INTEGER PRIMARY KEY, actor_id INTEGER, role_id INTEGER, branch_id INTEGER, employee_id INTEGER, action TEXT, created_at DATETIME)"))
        connection.execute(text("INSERT INTO identity_access_audit VALUES (1, 7, 2, 3, 9, 'grant', :created)"), {"created": datetime(2026, 12, 9)})
        connection.execute(text("INSERT INTO identity_access_audit VALUES (2, 8, 3, 3, 9, 'revoke', :created)"), {"created": datetime(2026, 12, 9)})
    monkeypatch.setenv("IDENTITY_DATABASE_URL", f"sqlite:///{identity_path}")
    monkeypatch.setenv("AUDIT_DATABASE_URL", f"sqlite:///{audit_path}")
    cfg = Config("backend/app/modules/audit/alembic.ini")
    command.upgrade(cfg, "head")
    with identity.connect() as connection:
        assert connection.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='identity_access_audit'")).first() is None
    audit = create_engine(f"sqlite:///{audit_path}")
    with audit.connect() as connection:
        rows = connection.execute(text("SELECT actor_id, action, entity FROM audit_events ORDER BY id")).all()
        assert rows == [(7, "GRANT", "employee_access"), (8, "REVOKE", "employee_access")]

