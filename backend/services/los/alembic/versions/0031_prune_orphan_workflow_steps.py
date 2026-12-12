"""Remove blank application workflow rows left by retired workflow entries."""
from datetime import datetime, timezone
import re

import sqlalchemy as sa
from alembic import op


revision = "0031_prune_orphan_workflow_steps"
down_revision = "0030_retire_login_fee_step"
branch_labels = None
depends_on = None


_RETIRED_NAMES = {"login_fee", "login_fee_received"}


def _normalized(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _is_retired(value):
    if isinstance(value, str):
        return _normalized(value) in _RETIRED_NAMES
    if isinstance(value, dict):
        return any(_normalized(value.get(key)) in _RETIRED_NAMES
                   for key in ("code", "key", "label", "name", "step", "sub_stage"))
    return False


def _clean(value, parent_key=None):
    if isinstance(value, dict):
        return {key: _clean(item, key) for key, item in value.items()}
    if isinstance(value, list):
        cleaned = []
        for item in value:
            if _is_retired(item):
                continue
            if parent_key in {"steps", "sub_stages"}:
                label = item if isinstance(item, str) else item.get("label") if isinstance(item, dict) else None
                if not isinstance(label, str) or not label.strip():
                    continue
            cleaned.append(_clean(item))
        return cleaned
    return value


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("workflow_master"):
        return

    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    current = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if current is None:
        return

    old_configuration = current["configuration"] or {}
    configuration = _clean(old_configuration)
    if configuration == old_configuration:
        return

    versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
    next_revision = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    values = {"configuration": configuration, "revision": next_revision}
    if "updated_at" in master.c:
        values["updated_at"] = stamp
    bind.execute(master.update().where(master.c.id == current["id"]).values(**values))
    bind.execute(versions.insert().values(
        revision=next_revision,
        configuration=configuration,
        status="APPROVED",
        maker_id=None,
        checker_id=None,
        change_reason="Remove blank active workflow steps; preserve case history",
        created_at=stamp,
        approved_at=stamp,
    ))


def downgrade():
    # Deleted blank config entries cannot safely be restored as valid workflow steps.
    pass
