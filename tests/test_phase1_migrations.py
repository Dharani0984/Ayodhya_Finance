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
        assert connection.execute(text("select count(*) from identity_branches")).scalar_one() == 0
        roles = set(connection.execute(text("select code from identity_roles")).scalars())
        assert {"POLICY_MAKER", "POLICY_APPROVER"}.issubset(roles)
        user_columns = {row[1] for row in connection.execute(text("pragma table_info(identity_users)"))}
        assert {"full_name", "joining_date", "exit_date", "reporting_to_user_id"}.issubset(user_columns)
        branch_columns = {row[1] for row in connection.execute(text("pragma table_info(identity_branches)"))}
        assert {"region", "cluster", "effective_from", "effective_to", "deleted_at"}.issubset(branch_columns)
        role_codes = {"SM", "BM", "OPS", "CREDIT", "QC", "ACCOUNTS", "COLLECTIONS", "LEGAL", "ADMIN"}
        assert role_codes.issubset(roles)
        assert connection.execute(text("select count(*) from identity_role_permission")).scalar_one() > 0
        user_branch_fk = {row[2] for row in connection.execute(text("pragma foreign_key_list(identity_user_branch_roles)"))}
        assert "identity_branches" in user_branch_fk
    with create_engine(los_url).connect() as connection:
        rows = connection.execute(text("select policy_key, policy_value, status from policy_master")).all()
        assert len(rows) > 20
        assert connection.execute(text("select count(*) from policy_master where status='DRAFT_PENDING_APPROVAL'")).scalar_one() > 130
        # 0009 supersedes eight legacy fee-policy rows. Migration 0028 archives
        # login_fee separately when retiring its collection workflow, leaving
        # seven rows in SUPERSEDED and one preserved in ARCHIVED.
        assert connection.execute(text("select count(*) from policy_master where status='SUPERSEDED'")).scalar_one() == 7
        assert connection.execute(text("select count(*) from policy_master where policy_key='login_fee' and status='ARCHIVED'")).scalar_one() == 1
        assert connection.execute(text("select count(*) from product_versions where published_at is null")).scalar_one() == 14
        products = connection.execute(text("select product_code, sub_product_code, category, rate_min_pa, rate_max_pa, amount_min, amount_max, tenure_type, repayment_type, approval_status from product_versions")).all()
        assert {row.product_code for row in products} == {"HOUSING", "LAP_MORTGAGE", "GOLD_LOAN", "CAR_LOAN", "TWO_WHEELER_LOAN", "THREE_WHEELER_LOAN", "COMMERCIAL_VEHICLE_LOAN", "PERSONAL_EMPLOYEE", "CONSUMER_DURABLE_LOAN", "EDUCATION_LOAN", "BNPL", "SME_BUSINESS"}
        assert {(row.product_code, row.sub_product_code, row.repayment_type) for row in products if row.product_code == "LAP_MORTGAGE"}.issuperset({("LAP_MORTGAGE", "NORMAL", "EMI"), ("LAP_MORTGAGE", "SECURED_BULLET", "BULLET")})
        assert all(row.approval_status == "DRAFT_PENDING_APPROVAL" for row in products)
        gold=connection.execute(text("select tenure_type, tenure_min, tenure_max from product_versions where product_code='GOLD_LOAN' and sub_product_code='STANDARD'")).one()
        bnpl=connection.execute(text("select tenure_type, tenure_min, tenure_max, tenure_min_unit, tenure_max_unit from product_versions where product_code='BNPL' and sub_product_code='STANDARD'")).one()
        assert gold.tenure_type == "UNTIL_GOLD_REDEMPTION" and gold.tenure_min is None and gold.tenure_max is None
        assert (bnpl.tenure_type,bnpl.tenure_min,bnpl.tenure_max,bnpl.tenure_min_unit,bnpl.tenure_max_unit)==("DRAWDOWN_TERM",15,12,"DAYS","MONTHS")
        charges = connection.execute(text("select charge_code, calc_type, value, status, rules from charge_versions")).all()
        assert len(charges) == 16
        assert any(row.charge_code == "GST_RATE" and float(row.value) == 18 and row.status == "DRAFT_PENDING_APPROVAL" for row in charges)
        penal = next(row for row in charges if row.charge_code == "PENAL_CHARGE")
        assert penal.calc_type == "PERCENT_PER_MONTH" and 'not_capitalized' in penal.rules
        preclosure = next(row for row in charges if row.charge_code == "PRECLOSURE")
        assert 'FLOATING' in preclosure.rules and 'NON_BUSINESS' in preclosure.rules
        assert connection.execute(text("select count(*) from document_checklist_versions")).scalar_one() == 25
        assert connection.execute(text("select count(*) from product_charge_mappings")).scalar_one() > 0
        assert connection.execute(text("select count(*) from product_document_mappings where needs_review=1")).scalar_one() > 0
        assert connection.execute(text("select count(*) from product_document_mappings m join product_versions p on p.id=m.product_version_id where p.product_code in ('CAR_LOAN','BNPL') and m.needs_review=1")).scalar_one() > 0
        mapped_products={row[0] for row in connection.execute(text("select distinct p.product_code from product_document_mappings m join product_versions p on p.id=m.product_version_id"))}
        assert mapped_products == {"HOUSING", "LAP_MORTGAGE", "GOLD_LOAN", "CAR_LOAN", "TWO_WHEELER_LOAN", "THREE_WHEELER_LOAN", "COMMERCIAL_VEHICLE_LOAN", "PERSONAL_EMPLOYEE", "CONSUMER_DURABLE_LOAN", "EDUCATION_LOAN", "BNPL", "SME_BUSINESS"}
        personal = connection.execute(text("select configuration from product_versions where product_code='PERSONAL_EMPLOYEE'")).scalar_one()
        assert 'min_rate_pa' in personal
        assert connection.execute(text("select count(*) from branch_references")).scalar_one() == 0
        app_branch_fk = {row[2] for row in connection.execute(text("pragma foreign_key_list(application_details)"))}
        assert "branch_references" in app_branch_fk
