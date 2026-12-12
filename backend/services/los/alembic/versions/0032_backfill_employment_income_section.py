"""Backfill a canonical employment-income section from legacy product fields."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "0032_backfill_employment_income_section"
down_revision = "0031_prune_orphan_workflow_steps"
branch_labels = None
depends_on = None


FIELD_MAP = {
    "employer_name": "employer_name",
    "employee_id": "employee_id",
    "employment_type": "employment_type",
    "employment_since": "employment_start_date",
    "gross_salary": "gross_monthly_salary",
    "net_salary": "net_monthly_salary",
    "salary_bank_name": "salary_account_bank",
}


def upgrade():
    bind = op.get_bind()
    metadata = sa.MetaData()
    requirements = sa.Table("loan_requirement", metadata, autoload_with=bind)
    applications = sa.Table("application_details", metadata, autoload_with=bind)
    products = sa.Table("product_versions", metadata, autoload_with=bind)
    sections = sa.Table("application_sections", metadata, autoload_with=bind)
    query = sa.select(requirements.c.application_id, requirements.c.product_fields,
                      products.c.product_code).select_from(
        requirements.join(applications, applications.c.id == requirements.c.application_id)
        .join(products, products.c.id == requirements.c.product_version_id)
    ).where(sa.or_(products.c.product_code.ilike("%PERSONAL%"),
                   products.c.product_code.ilike("%EMPLOYEE%")))
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    for row in bind.execute(query).mappings():
        source = dict(row["product_fields"] or {})
        mapped = {target: source[key] for target, key in FIELD_MAP.items()
                  if source.get(key) not in (None, "")}
        if not mapped:
            continue
        existing = bind.execute(sa.select(sections).where(
            sections.c.application_id == row["application_id"],
            sections.c.section_code == "employment_income")).mappings().one_or_none()
        if existing:
            payload = dict(existing["payload"] or {})
            for key, value in mapped.items():
                payload.setdefault(key, value)
            bind.execute(sections.update().where(sections.c.id == existing["id"]).values(
                payload=payload, updated_at=stamp))
        else:
            bind.execute(sections.insert().values(application_id=row["application_id"],
                section_code="employment_income", payload=mapped, completion_status="DRAFT",
                updated_by=0, updated_at=stamp))


def downgrade():
    # Backfilled applicant data is retained to avoid deleting saved application information.
    pass
