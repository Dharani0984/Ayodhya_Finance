"""Add the stage transition matrix to workflow configuration."""
from datetime import datetime, timezone
from alembic import op
import sqlalchemy as sa

revision = "0014_workflow_transition_matrix"
down_revision = "0013_product_workflow_snapshots"
branch_labels = None
depends_on = None

EDGES = [
    {"from": "Application", "to": "Pre-Ops"},
    {"from": "Pre-Ops", "to": "Credit"},
    {"from": "Credit", "to": "Pre-Sanction"},
    {"from": "Credit", "to": "Application"},
    {"from": "Pre-Sanction", "to": "Sanction"},
    {"from": "Pre-Sanction", "to": "Credit"},
    {"from": "Sanction", "to": "Post-Ops"},
    {"from": "Sanction", "to": "Sanction"},
    {"from": "Post-Ops", "to": "QC"},
    {"from": "QC", "to": "Disbursal"},
    {"from": "QC", "to": "Post-Ops"},
    {"from": "Disbursal", "to": "Disbursal"},
]

def upgrade():
    bind = op.get_bind()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    row = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if not row:
        return
    configuration = dict(row["configuration"] or {})
    if configuration.get("allowed_stage_transitions") == EDGES:
        return
    configuration["allowed_stage_transitions"] = EDGES
    revision_num = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or row["revision"]) + 1
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    bind.execute(master.update().where(master.c.id == 1).values(
        configuration=configuration, revision=revision_num, updated_at=now,
    ))
    bind.execute(versions.insert().values(
        revision=revision_num, configuration=configuration, status="APPROVED",
        maker_id=None, checker_id=None, change_reason="Configured workflow transition matrix",
        created_at=now, approved_at=now,
    ))

def downgrade():
    # Retain workflow rules to protect cases already moved using this matrix.
    pass
