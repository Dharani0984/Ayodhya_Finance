"""Remove the retired Login Fee step from active workflows safely."""
from datetime import datetime, timezone
import re

import sqlalchemy as sa
from alembic import op


revision = "0030_retire_login_fee_step"
down_revision = "0029_post_sanction_workflow"
branch_labels = None
depends_on = None


_RETIRED_NAMES = {"login_fee", "login_fee_received", "login_fee_receipts", "application_stage_login_fees"}
_IDENTITY_KEYS = ("code", "key", "label", "name", "step", "step_name", "sub_stage", "substage")


def _normalized(value):
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _is_retired_step(value):
    if isinstance(value, str):
        return _normalized(value) in _RETIRED_NAMES
    if isinstance(value, dict):
        return any(_normalized(value.get(key)) in _RETIRED_NAMES for key in _IDENTITY_KEYS)
    return False


def _prune(value):
    if isinstance(value, list):
        result = []
        for item in value:
            if _is_retired_step(item):
                continue
            cleaned = _prune(item)
            if cleaned is not None:
                result.append(cleaned)
        return result
    if isinstance(value, dict):
        if _is_retired_step(value):
            return None
        result = {}
        for key, item in value.items():
            if _normalized(key) in _RETIRED_NAMES:
                continue
            cleaned = _prune(item)
            if cleaned is not None:
                result[key] = cleaned
        if "sub_stages" in result and result.get("sub_stages") and result.get("entry_substage") not in result["sub_stages"]:
            stages = result.get("sub_stages") or []
            result["entry_substage"] = next(
                (name for name in stages if _normalized(name) == "application_entry"),
                stages[0] if stages else None,
            )
        return result
    if isinstance(value, str) and _normalized(value) in _RETIRED_NAMES:
        return None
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
    configuration = _prune(old_configuration)
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    if configuration != old_configuration:
        versions = sa.Table("workflow_master_versions", sa.MetaData(), autoload_with=bind)
        next_revision = (bind.scalar(sa.select(sa.func.max(versions.c.revision))) or current["revision"]) + 1
        values = {"configuration": configuration, "revision": next_revision}
        if "updated_at" in master.c:
            values["updated_at"] = stamp
        bind.execute(master.update().where(master.c.id == current["id"]).values(**values))
        bind.execute(versions.insert().values(
            revision=next_revision, configuration=configuration, status="APPROVED",
            maker_id=None, checker_id=None,
            change_reason="Retire Login Fee collection step; existing records retained",
            created_at=stamp, approved_at=stamp,
        ))

    # Existing cases at the retired step continue at Sales Submission. The old
    # history remains intact and a transition record documents the correction.
    if inspector.has_table("los_summary"):
        summary = sa.Table("los_summary", sa.MetaData(), autoload_with=bind)
        history = sa.Table("stage_history", sa.MetaData(), autoload_with=bind) if inspector.has_table("stage_history") else None
        rows = bind.execute(sa.select(summary).where(
            summary.c.stage == "Application", summary.c.sub_stage == "Login Fee"
        )).mappings().all()
        for row in rows:
            bind.execute(summary.update().where(summary.c.application_id == row["application_id"]).values(
                sub_stage="Sales Submission"
            ))
            if history is not None:
                history_values = {
                    "application_id": row["application_id"], "actor_id": 0,
                    "from_stage": "Application", "to_stage": "Application",
                    "remarks": "Login Fee step retired; case continued to Sales Submission",
                    "elapsed_seconds": 0, "created_at": stamp,
                }
                if "from_sub_stage" in history.c:
                    history_values.update(from_sub_stage="Login Fee", to_sub_stage="Sales Submission")
                if "from_status" in history.c:
                    history_values.update(from_status=row["status"], to_status=row["status"])
                bind.execute(history.insert().values(**history_values))


def downgrade():
    # Keep the retired step and historical case data out of active workflow.
    pass
