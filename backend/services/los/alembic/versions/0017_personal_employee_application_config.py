"""Seed config-driven Application-stage requirements for Personal/Employee Loan."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0017_personal_employee_application_config"
down_revision = "0016_application_receipt_counter"
branch_labels = None
depends_on = None


def _application_stage_config():
    return {
        "sources": ["walk-in", "referral", "DSA", "digital", "existing customer"],
        "psr_photo_allowed_formats": ["jpg", "jpeg", "png", "webp"],
        "psr_photo_max_size_mb": 10,
        "mandatory_sections": ["borrower", "employment_income", "references", "communication"],
        "tabs": ["Summary", "Borrower", "Financial", "Co-applicants & Guarantors",
                 "References", "Communication", "Documents", "PSR", "Fees", "Timeline"],
        "sections": {
            "borrower": {
                "mandatory_fields": ["full_name", "mobile", "date_of_birth", "current_address",
                    "current_pincode", "permanent_address", "permanent_pincode", "residence_type",
                    "years_at_residence", "marital_status", "dependants"],
                "pincode_fields": ["current_pincode", "permanent_pincode"],
            },
            "employment_income": {
                "mandatory_fields": ["employer_name", "employer_type", "designation",
                    "employment_since", "net_salary", "salary_bank_name", "salary_account"],
            },
            "references": {
                "mandatory_fields": ["reference_1_name", "reference_1_relation", "reference_1_mobile",
                    "reference_2_name", "reference_2_relation", "reference_2_mobile"],
            },
            "communication": {"mandatory_fields": ["communication_language"]},
            "co_applicants_guarantors": {"mandatory_fields": []},
            "psr": {"mandatory_fields": ["visit_date", "officer", "visit_notes"]},
        },
    }


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    product_rows = bind.execute(sa.select(products).where(
        products.c.product_code == "PERSONAL_EMPLOYEE"
    )).mappings().all()
    app_config = _application_stage_config()
    for row in product_rows:
        configuration = dict(row["configuration"] or {})
        configuration["application_stage"] = app_config
        bind.execute(products.update().where(products.c.id == row["id"]).values(configuration=configuration))

    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    workflow = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not workflow:
        return
    configuration = dict(workflow["configuration"] or {})
    product_configs = dict(configuration.get("products") or {})
    product_config = dict(product_configs.get("PERSONAL_EMPLOYEE") or {})
    for stage in product_config.get("stages", []):
        if stage.get("label") != "Application":
            continue
        steps = []
        for step in stage.get("steps", []):
            step = dict(step)
            if step.get("code") == "psr_upload":
                step["mandatory"] = False
            steps.append(step)
        stage["steps"] = steps
        stage["sub_stages"] = [step["label"] for step in steps]
    product_config["application_stage"] = app_config
    product_configs["PERSONAL_EMPLOYEE"] = product_config
    configuration["products"] = product_configs
    configuration["application_stage_access"] = {"sm_branch_wide_access": False}
    revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or workflow["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=configuration, revision=revision_num, updated_at=stamp))
    bind.execute(versions.insert().values(
        revision=revision_num, configuration=configuration, status="APPROVED",
        maker_id=None, checker_id=None,
        change_reason="Personal/Employee Application-stage configuration baseline",
        created_at=stamp, approved_at=stamp,
    ))


def downgrade():
    # Preserve the approved workflow and product configurations used by live cases.
    pass
