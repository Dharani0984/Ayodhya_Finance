from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_phase1_migrations_create_org_and_pending_policy_seed(tmp_path, monkeypatch):
    identity_url = f"sqlite:///{tmp_path / 'identity.db'}"
    los_url = f"sqlite:///{tmp_path / 'los.db'}"
    monkeypatch.setenv("IDENTITY_DATABASE_URL", identity_url)
    monkeypatch.setenv("CUSTOMER_DATABASE_URL", f"sqlite:///{tmp_path / 'customer.db'}")
    monkeypatch.setenv("LOS_DATABASE_URL", los_url)
    command.upgrade(Config("backend/services/identity/alembic.ini"), "head")
    command.upgrade(Config("backend/services/los/alembic.ini"), "head")
    with create_engine(identity_url).connect() as connection:
        assert connection.execute(text("select count(*) from branches")).scalar_one() == 0
        roles = set(connection.execute(text("select code from roles")).scalars())
        assert {"POLICY_MAKER", "POLICY_APPROVER"}.issubset(roles)
        user_columns = {row[1] for row in connection.execute(text("pragma table_info(users)"))}
        assert {"full_name", "joining_date", "exit_date", "reporting_to_user_id"}.issubset(user_columns)
        branch_columns = {row[1] for row in connection.execute(text("pragma table_info(branches)"))}
        assert {"region", "cluster", "effective_from", "effective_to", "deleted_at"}.issubset(branch_columns)
        role_codes = {"SM", "BM", "OPS", "CREDIT", "QC", "ACCOUNTS", "COLLECTIONS", "LEGAL", "ADMIN"}
        assert role_codes.issubset(roles)
        assert connection.execute(text("select count(*) from role_permission")).scalar_one() > 0
        user_branch_fk = {row[2] for row in connection.execute(text("pragma foreign_key_list(user_branch_roles)"))}
        assert "branches" in user_branch_fk
    with create_engine(los_url).connect() as connection:
        rows = connection.execute(text("select policy_key, policy_value, status from policy_master")).all()
        assert len(rows) == 20
        assert all(row.status == "DRAFT_PENDING_APPROVAL" for row in rows)
        assert connection.execute(text("select count(*) from product_versions where published_at is null")).scalar_one() == 12
        personal = connection.execute(text("select configuration from product_versions where product_code='PERSONAL_EMPLOYEE'")).scalar_one()
        assert 'min_rate_pa' in personal
        assert connection.execute(text("select count(*) from branch_references")).scalar_one() == 0
        app_branch_fk = {row[2] for row in connection.execute(text("pragma foreign_key_list(application_details)"))}
        assert "branch_references" in app_branch_fk
