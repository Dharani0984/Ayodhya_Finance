"""Align configured Application case tabs with the shared case-detail layout."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0021_application_case_tabs"
down_revision = "0020_personal_employee_product_flows"
branch_labels = None
depends_on = None

CASE_TABS = [
    "Summary", "Borrower", "Co-applicants & Guarantors", "Financial", "Bureau",
    "Bank Summary", "Documents", "Deviation", "Query", "Fees", "TAT", "Timeline",
    "References", "Communication", "PSR",
]


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    workflow = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not workflow:
        return
    configuration = dict(workflow["configuration"] or {})
    product_configs = dict(configuration.get("products") or {})
    changed = False
    for code, flow in list(product_configs.items()):
        app = flow.get("application_stage")
        if not app:
            continue
        app = dict(app)
        app["tabs"] = CASE_TABS
        flow = dict(flow)
        flow["application_stage"] = app
        product_configs[code] = flow
        changed = True
    if not changed:
        return
    configuration["products"] = product_configs
    product_rows = bind.execute(sa.select(products)).mappings().all()
    for row in product_rows:
        code = str(row["product_code"]).upper()
        if code not in product_configs:
            continue
        row_config = dict(row["configuration"] or {})
        app = dict(row_config.get("application_stage") or {})
        app["tabs"] = CASE_TABS
        row_config["application_stage"] = app
        bind.execute(products.update().where(products.c.id == row["id"]).values(configuration=row_config))
    revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or workflow["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=configuration, revision=revision_num, updated_at=stamp
    ))
    bind.execute(versions.insert().values(
        revision=revision_num, configuration=configuration, status="APPROVED",
        maker_id=None, checker_id=None,
        change_reason="Aligned Application case tabs with shared case detail layout",
        created_at=stamp, approved_at=stamp,
    ))


def downgrade():
    # Keep the tab layout used by cases created after deployment.
    pass
