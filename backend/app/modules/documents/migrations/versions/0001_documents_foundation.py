"""Versioned templates, pack artifacts, e-stamp certificates and signing."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "documents_0001_foundation"
down_revision = None
branch_labels = None
depends_on = None

PK = sa.BigInteger().with_variant(sa.Integer(), "sqlite")

TEMPLATES = [
    ("ABFPL/PL/LD-01", "Sanction Letter", "PRE_DISBURSAL", 10, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-02", "Key Facts Statement (Annex A, B APR computation, C indicative schedule)", "PRE_DISBURSAL", 20, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-03", "Most Important Terms and Conditions", "PRE_DISBURSAL", 30, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-04", "Schedule of Charges", "PRE_DISBURSAL", 40, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-05", "Demand Promissory Note", "PRE_DISBURSAL", 50, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-06", "Deed of Guarantee", "PRE_DISBURSAL", 60, ["borrower", "guarantor"], True, True, {"guarantor_exists": True}),
    ("ABFPL/PL/LD-07", "Internal Disbursement Checklist", "PRE_DISBURSAL", 70, [], True, False, {"internal_only": True}),
    ("ABFPL/PL/LD-08", "Borrower Declarations", "PRE_DISBURSAL", 80, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-09", "Privacy Consent", "PRE_DISBURSAL", 90, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-10", "Credit-Life Election", "PRE_DISBURSAL", 100, ["borrower"], True, True, {"insurance_offered": True}),
    ("ABFPL/PL/LD-11", "End-use Declaration", "PRE_DISBURSAL", 110, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-13", "Declarations", "PRE_DISBURSAL", 120, ["borrower"], True, True, {}),
    ("ABFPL/PL/LD-14", "Loan Agreement with Schedules I, II and III", "PRE_DISBURSAL", 130, ["borrower", "co_borrower", "guarantor", "company"], True, True, {}),
    ("ABFPL/PL/LD-12", "Welcome Letter with final repayment schedule and cooling-off annexure", "POST_DISBURSAL", 10, [], True, True, {}),
]


def upgrade():
    op.create_table("documents_template_versions",
        sa.Column("id", PK, primary_key=True, autoincrement=True),
        sa.Column("doc_code", sa.String(48), nullable=False), sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(180), nullable=False), sa.Column("product_code", sa.String(64), nullable=False),
        sa.Column("stage", sa.String(24), nullable=False), sa.Column("language", sa.String(8), nullable=False),
        sa.Column("signers", sa.JSON(), nullable=False), sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("customer_facing", sa.Boolean(), nullable=False), sa.Column("include_in_pack", sa.Boolean(), nullable=False),
        sa.Column("condition_json", sa.JSON(), nullable=False), sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.Column("required_fields", sa.JSON(), nullable=False), sa.Column("html_body", sa.Text(), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False), sa.Column("maker_id", sa.BigInteger()),
        sa.Column("checker_id", sa.BigInteger()), sa.Column("change_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("approved_at", sa.DateTime()),
        sa.UniqueConstraint("doc_code", "product_code", "language", "version", name="uq_documents_template_version"))
    op.create_index("ix_documents_template_lookup", "documents_template_versions", ["product_code", "stage", "language", "approval_status"])
    op.create_table("documents_pack_versions",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("stage", sa.String(24), nullable=False),
        sa.Column("language", sa.String(8), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("storage_key", sa.String(500)), sa.Column("sha256", sa.String(64)), sa.Column("page_count", sa.Integer()),
        sa.Column("validation_report", sa.JSON(), nullable=False), sa.Column("source_hashes", sa.JSON(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("signing_started_at", sa.DateTime()), sa.Column("signed_at", sa.DateTime()),
        sa.Column("signed_sha256", sa.String(64)), sa.Column("audit_certificate_json", sa.JSON()),
        sa.UniqueConstraint("application_id", "version", name="uq_documents_pack_version"))
    op.create_index("ix_documents_pack_application", "documents_pack_versions", ["application_id", "version"])
    op.create_table("documents_pack_items",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("pack_id", sa.BigInteger(), nullable=False),
        sa.Column("doc_code", sa.String(48), nullable=False), sa.Column("template_version_id", sa.BigInteger(), nullable=False),
        sa.Column("first_page", sa.Integer(), nullable=False), sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("condition_snapshot", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["pack_id"], ["documents_pack_versions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["template_version_id"], ["documents_template_versions.id"]))
    op.create_table("documents_stamp_duty_rules",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("state_code", sa.String(24), nullable=False),
        sa.Column("document_type", sa.String(64), nullable=False), sa.Column("rule_json", sa.JSON(), nullable=False),
        sa.Column("cap_amount", sa.Numeric(14, 2)), sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date()), sa.Column("approval_status", sa.String(24), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False), sa.Column("maker_id", sa.BigInteger()),
        sa.Column("checker_id", sa.BigInteger()), sa.Column("created_at", sa.DateTime(), nullable=False))
    op.create_table("documents_stamp_certificates",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("application_id", sa.BigInteger(), nullable=False),
        sa.Column("pack_id", sa.BigInteger(), nullable=False), sa.Column("document_type", sa.String(64), nullable=False),
        sa.Column("state_code", sa.String(24), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("certificate_number", sa.String(120)), sa.Column("amount", sa.Numeric(14, 2)),
        sa.Column("purchaser", sa.String(180)), sa.Column("issued_at", sa.DateTime()),
        sa.Column("storage_key", sa.String(500)), sa.Column("provider_reference", sa.String(120)),
        sa.Column("attempt_count", sa.Integer(), nullable=False), sa.Column("response_json", sa.JSON()),
        sa.Column("created_by", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["pack_id"], ["documents_pack_versions.id"]))
    op.create_table("documents_signing_sessions",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("pack_id", sa.BigInteger(), nullable=False),
        sa.Column("provider", sa.String(48), nullable=False), sa.Column("provider_reference", sa.String(120)),
        sa.Column("callback_token_hash", sa.String(64), nullable=False), sa.Column("status", sa.String(24), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False), sa.Column("reminder_interval_hours", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.BigInteger(), nullable=False), sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime()), sa.Column("signed_sha256", sa.String(64)),
        sa.Column("audit_certificate_json", sa.JSON()), sa.Column("consent_json", sa.JSON()),
        sa.Column("ip_address", sa.String(64)), sa.Column("device_json", sa.JSON()),
        sa.ForeignKeyConstraint(["pack_id"], ["documents_pack_versions.id"]))
    op.create_table("documents_signers",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("session_id", sa.BigInteger(), nullable=False),
        sa.Column("signer_order", sa.Integer(), nullable=False), sa.Column("signer_role", sa.String(32), nullable=False),
        sa.Column("full_name", sa.String(180), nullable=False), sa.Column("mobile", sa.String(24)),
        sa.Column("email", sa.String(254)), sa.Column("method", sa.String(32), nullable=False),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("provider_signer_id", sa.String(120)),
        sa.Column("sent_at", sa.DateTime()), sa.Column("viewed_at", sa.DateTime()), sa.Column("signed_at", sa.DateTime()),
        sa.Column("decline_reason", sa.String(500)), sa.Column("resend_count", sa.Integer(), nullable=False),
        sa.Column("last_reminded_at", sa.DateTime()), sa.Column("signature_anchor_json", sa.JSON()),
        sa.Column("health_declaration_json", sa.JSON()), sa.Column("ip_address", sa.String(64)), sa.Column("device_json", sa.JSON()),
        sa.ForeignKeyConstraint(["session_id"], ["documents_signing_sessions.id"], ondelete="CASCADE"))
    op.create_table("documents_fallback_reviews",
        sa.Column("id", PK, primary_key=True, autoincrement=True), sa.Column("pack_id", sa.BigInteger(), nullable=False),
        sa.Column("signer_role", sa.String(32), nullable=False), sa.Column("storage_key", sa.String(500), nullable=False),
        sa.Column("maker_id", sa.BigInteger(), nullable=False), sa.Column("checker_id", sa.BigInteger()),
        sa.Column("status", sa.String(24), nullable=False), sa.Column("remarks", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False), sa.Column("decided_at", sa.DateTime()),
        sa.ForeignKeyConstraint(["pack_id"], ["documents_pack_versions.id"]))

    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for code, title, stage, order, signers, required, customer_facing, condition in TEMPLATES:
        for language in ("EN", "TE"):
            op.get_bind().execute(sa.text("INSERT INTO documents_template_versions "
                "(doc_code,version,title,product_code,stage,language,signers,required,customer_facing,include_in_pack,condition_json,sort_order,required_fields,html_body,approval_status,change_reason,created_at) "
                "VALUES (:code,1,:title,'*',:stage,:language,:signers,:required,:customer,:include,:condition,:order,'[]','', 'DRAFT','Initial configured document catalog',:created_at)"), {
                    "code": code, "title": title, "stage": stage, "language": language,
                    "signers": json_dump(signers), "required": required, "customer": customer_facing,
                    "include": code != "ABFPL/PL/LD-07", "condition": json_dump(condition), "order": order, "created_at": stamp})


def json_dump(value):
    import json
    return json.dumps(value)


def downgrade():
    for name in ("documents_fallback_reviews", "documents_signers", "documents_signing_sessions",
                 "documents_stamp_certificates", "documents_stamp_duty_rules", "documents_pack_items",
                 "documents_pack_versions", "documents_template_versions"):
        op.drop_table(name)
