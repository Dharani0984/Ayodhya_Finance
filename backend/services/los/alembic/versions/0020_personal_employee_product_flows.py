"""Extend the approved Application workflow to configured personal/employee loan products."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0020_personal_employee_product_flows"
down_revision = "0019_application_psr_photo_config"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    rows = bind.execute(sa.select(products)).mappings().all()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    workflow = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not workflow:
        return
    configuration = dict(workflow["configuration"] or {})
    product_configs = dict(configuration.get("products") or {})
    template = product_configs.get("PERSONAL_EMPLOYEE")
    if not template:
        return

    app_config = dict((template.get("application_stage") or {}))
    changed_codes = set()
    for row in rows:
        code = str(row["product_code"]).upper()
        name = str(row.get("product_name") or "").upper()
        if not (("PERSONAL" in code or "EMPLOYEE" in code or "PERSONAL" in name or "EMPLOYEE" in name)):
            continue
        if code not in product_configs:
            continue
        product_flow = dict(product_configs[code])
        product_flow["stages"] = template.get("stages", product_flow.get("stages", []))
        product_flow["application_stage"] = app_config
        product_configs[code] = product_flow
        row_configuration = dict(row["configuration"] or {})
        row_configuration["application_stage"] = app_config
        bind.execute(products.update().where(products.c.id == row["id"]).values(
            configuration=row_configuration
        ))
        changed_codes.add(code)

    if not changed_codes:
        return
    configuration["products"] = product_configs
    revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or workflow["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=configuration, revision=revision_num, updated_at=stamp
    ))
    bind.execute(versions.insert().values(
        revision=revision_num, configuration=configuration, status="APPROVED",
        maker_id=None, checker_id=None,
        change_reason="Application-stage flow enabled for configured Personal/Employee products",
        created_at=stamp, approved_at=stamp,
    ))


def downgrade():
    # Keep live workflow configuration and created-case compatibility intact.
    pass
