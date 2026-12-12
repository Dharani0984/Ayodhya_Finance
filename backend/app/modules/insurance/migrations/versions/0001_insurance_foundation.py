"""Credit-life insurer, product, rate, election, form, submission and remittance data."""
import json

import sqlalchemy as sa
from alembic import op

revision = "insurance_0001_foundation"
down_revision = None
branch_labels = None
depends_on = None
PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")


def upgrade():
    op.create_table("insurance_insurers",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("code", sa.String(48), nullable=False, unique=True),
        sa.Column("name", sa.String(180), nullable=False), sa.Column("submission_mode", sa.String(24), nullable=False),
        sa.Column("adapter_config", sa.JSON(), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False))
    op.create_table("insurance_plans",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("insurer_id", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.String(48), nullable=False), sa.Column("name", sa.String(180), nullable=False),
        sa.Column("master_policy_number", sa.String(120)), sa.Column("product_code", sa.String(64), nullable=False),
        sa.Column("eligibility_json", sa.JSON(), nullable=False), sa.Column("plan_options_json", sa.JSON(), nullable=False),
        sa.Column("section_38_json", sa.JSON(), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("checker_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("approved_at", sa.DateTime()),
        sa.ForeignKeyConstraint(["insurer_id"], ["insurance_insurers.id"]),
        sa.UniqueConstraint("insurer_id", "code", "version", name="uq_insurance_plan_version"))
    op.create_table("insurance_premium_rates",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("plan_id", sa.BigInteger(), nullable=False),
        sa.Column("age_min", sa.Integer(), nullable=False), sa.Column("age_max", sa.Integer(), nullable=False),
        sa.Column("term_min_months", sa.Integer(), nullable=False), sa.Column("term_max_months", sa.Integer(), nullable=False),
        sa.Column("sum_assured_min", sa.Numeric(14, 2), nullable=False), sa.Column("sum_assured_max", sa.Numeric(14, 2), nullable=False),
        sa.Column("rate_per_thousand", sa.Numeric(12, 6), nullable=False), sa.Column("gst_rate_pct", sa.Numeric(8, 4), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False), sa.Column("effective_to", sa.Date()),
        sa.Column("approval_status", sa.String(24), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("checker_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["plan_id"], ["insurance_plans.id"]))
    op.create_table("insurance_form_mappings",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("plan_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("template_storage_key", sa.String(500)),
        sa.Column("mapping_json", sa.JSON(), nullable=False), sa.Column("approval_status", sa.String(24), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("checker_id", sa.BigInteger()),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("approved_at", sa.DateTime()),
        sa.ForeignKeyConstraint(["plan_id"], ["insurance_plans.id"]))
    op.create_table("insurance_elections",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("plan_id", sa.BigInteger(), nullable=False), sa.Column("election", sa.String(16), nullable=False),
        sa.Column("consent_mode", sa.String(32), nullable=False), sa.Column("consent_recorded_by", sa.BigInteger(), nullable=True),
        sa.Column("consent_recorded_at", sa.DateTime(), nullable=False), sa.Column("consent_reference", sa.String(180)),
        sa.Column("nominee_json", sa.JSON(), nullable=False), sa.Column("sum_assured", sa.Numeric(14, 2)),
        sa.Column("cover_term_months", sa.Integer()), sa.Column("premium_base", sa.Numeric(14, 2)),
        sa.Column("premium_gst", sa.Numeric(14, 2)), sa.Column("premium_total", sa.Numeric(14, 2)),
        sa.Column("status", sa.String(32), nullable=False), sa.Column("health_status", sa.String(24), nullable=False),
        sa.Column("health_declaration_json", sa.JSON()), sa.Column("health_confirmed_at", sa.DateTime()),
        sa.Column("health_signer_id", sa.BigInteger()), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["plan_id"], ["insurance_plans.id"]))
    op.create_index("ix_insurance_election_application", "insurance_elections", ["application_id", "id"])
    op.create_table("insurance_submissions",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("election_id", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("provider_reference", sa.String(120)),
        sa.Column("request_json", sa.JSON(), nullable=False), sa.Column("response_json", sa.JSON()),
        sa.Column("attempt_count", sa.Integer(), nullable=False), sa.Column("submitted_at", sa.DateTime()),
        sa.Column("updated_at", sa.DateTime(), nullable=False), sa.Column("created_by", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(["election_id"], ["insurance_elections.id"]))
    op.create_table("insurance_certificates",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("election_id", sa.BigInteger(), nullable=False),
        sa.Column("certificate_number", sa.String(120), nullable=False), sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False), sa.Column("issued_at", sa.DateTime(), nullable=False),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["election_id"], ["insurance_elections.id"]))
    op.create_table("insurance_remittances",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("election_id", sa.BigInteger(), nullable=False),
        sa.Column("application_id", sa.BigInteger(), nullable=False), sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("idempotency_key", sa.String(120), nullable=False, unique=True),
        sa.Column("published_at", sa.DateTime()), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["election_id"], ["insurance_elections.id"]))

    # Catalog metadata only. Rates, eligibility limits, wording, master policy number and form file are administered separately.
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO insurance_insurers (code,name,submission_mode,adapter_config,status,created_by,created_at,updated_at) "
                         "VALUES ('KOTAK_LIFE','Kotak Life','MOCK','{}','ACTIVE',0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
    # This migration targets a new, module-owned database; the first seeded
    # insurer and plan have deterministic IDs for portable offline SQL output.
    insurer_id = 1
    bind.execute(sa.text("INSERT INTO insurance_plans (insurer_id,code,name,master_policy_number,product_code,eligibility_json,plan_options_json,section_38_json,status,approval_status,version,maker_id,created_at) "
                         "VALUES (:insurer,'COMPLETE_COVER_GROUP','Kotak Complete Cover Group Plan',NULL,'*','{}','[]','{}','DRAFT','DRAFT',1,0,CURRENT_TIMESTAMP)"), {"insurer": insurer_id})
    plan_id = 1
    mapping = {"date_format": "mm/dd/yyyy", "fields": {
        "policyholder": "borrower.full_name", "policy_number": "insurance.master_policy_number",
        "plan_option": "insurance.plan_option", "sum_assured": "insurance.sum_assured", "premium": "insurance.premium_total",
        "cover_term": "insurance.cover_term_months", "loan_term": "approved_credit.tenure_months",
        "loan_account_no": "application.loan_account_number", "customer_id": "application.customer_id",
        "member_name": "borrower.full_name", "dob": "borrower.date_of_birth", "gender": "borrower.gender",
        "address": "borrower.current_address", "bank_details": "borrower.bank_details", "contact": "borrower.mobile",
        "nominee": "insurance.nominee", "place": "application.execution_state", "date": "application.execution_date",
        "section38_assignment": "insurance.section_38_assignment"}, "scribe_box": {"include_when": "scribe_used"}}
    bind.execute(sa.text("INSERT INTO insurance_form_mappings (plan_id,version,template_storage_key,mapping_json,approval_status,maker_id,created_at) VALUES (:plan,1,NULL,:mapping,'DRAFT',0,CURRENT_TIMESTAMP)"), {"plan": plan_id, "mapping": json.dumps(mapping)})


def downgrade():
    for name in ("insurance_remittances", "insurance_certificates", "insurance_submissions", "insurance_elections",
                 "insurance_form_mappings", "insurance_premium_rates", "insurance_plans", "insurance_insurers"):
        op.drop_table(name)
