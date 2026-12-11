"""Redesign workflow configuration and migrate legacy case stage labels safely."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0011_workflow_redesign"
down_revision = "0010_catalog_seed"
branch_labels = None
depends_on = None

STAGE_SPECS = [
    ("Application", "Application", [
        ("Lead Registration", "SM", True, False, None),
        ("Application Entry", "SM", True, False, None),
        ("Documents Upload", "SM", True, False, None),
        ("PSR Upload", "SM", True, False, None),
        ("Login Fee", "ACCOUNTS", True, False, None),
        ("Sales Submission", "SM", True, False, None),
    ], "Application Entry", "tat_application_hours"),
    ("Pre-Ops", "Pre-Ops", [
        ("Document Scrutiny", "OPS", True, False, None),
        ("KYC Verification", "OPS", True, False, None),
        ("Screening (dedupe, bureau, CERSAI)", "OPS", True, False, None),
        ("Query Clearance", "OPS", True, False, None),
    ], "Document Scrutiny", "tat_pre_ops_hours"),
    ("Credit", "Credit", [
        ("Credit Allocation", "CREDIT", True, False, None),
        ("Credit Appraisal", "CREDIT", True, False, None),
        ("Deviation Review", "CREDIT", True, False, None),
        ("Credit Recommendation", "CREDIT", True, False, None),
    ], "Credit Allocation", "tat_credit_hours"),
    ("Pre-Sanction", "Pre-Sanction", [
        ("Valuation", "OPS", False, True, ["HOUSING", "LAP_MORTGAGE"]),
        ("Legal (TSR)", "LEGAL", False, True, ["HOUSING", "LAP_MORTGAGE"]),
        ("Conditions Review", "CREDIT", True, False, None),
        ("Final Credit Approval", "CREDIT", True, False, None),
    ], "Conditions Review", "tat_sanction_hours"),
    ("Sanction", "Sanction", [
        ("Sanction Decision", "SANCTION", True, False, None),
        ("Sanction Order + KFS", "SANCTION", True, False, None),
        ("Customer Acceptance", "OPS", True, False, None),
    ], "Sanction Decision", "tat_sanction_hours"),
    ("Post-Ops", "Post-Ops", [
        ("Agreement Generation", "OPS", True, False, None),
        ("Agreement Verification", "OPS", True, False, None),
        ("eSign", "OPS", True, False, None),
        ("eNACH Mandate", "OPS", True, False, None),
        ("Security Creation", "OPS", True, False, None),
        ("Pre-disbursement Clearance", "OPS", True, False, None),
    ], "Agreement Generation", "tat_rtd_hours"),
    ("QC", "QC", [
        ("QC Checklist", "QC", True, False, None),
        ("Rework", "QC", False, False, None),
        ("QC Approval", "QC", True, False, None),
    ], "QC Checklist", "tat_rtd_hours"),
    ("Disbursal", "Disbursal", [
        ("Bank Verification (penny-drop)", "ACCOUNTS", True, False, None),
        ("Disbursement Request", "ACCOUNTS", True, False, None),
        ("Disbursement Approval", "ACCOUNTS", True, False, None),
        ("Payout (UTR)", "ACCOUNTS", True, False, None),
    ], "Bank Verification (penny-drop)", "tat_disbursement_hours"),
]

PRODUCT_CODES = [
    "HOUSING", "LAP_MORTGAGE", "GOLD_LOAN", "CAR_LOAN", "TWO_WHEELER_LOAN",
    "THREE_WHEELER_LOAN", "COMMERCIAL_VEHICLE_LOAN", "PERSONAL_EMPLOYEE",
    "CONSUMER_DURABLE_LOAN", "EDUCATION_LOAN", "BNPL", "SME_BUSINESS",
]
COMMON_TABS = [
    "Summary", "Borrower", "Co-applicants & Guarantors", "Financial", "Bureau",
    "Bank Summary", "Documents", "Deviation", "Query", "Fees", "TAT", "Timeline",
]
VEHICLE_PRODUCTS = {"CAR_LOAN", "TWO_WHEELER_LOAN", "THREE_WHEELER_LOAN", "COMMERCIAL_VEHICLE_LOAN"}
PROPERTY_PRODUCTS = {"HOUSING", "LAP_MORTGAGE"}


def step_code(label):
    import re
    return re.sub(r"_+", "_", re.sub(r"[^a-z0-9]+", "_", label.lower())).strip("_")


def make_configuration(previous):
    stages = []
    for position, (code, label, specs, entry, tat_key) in enumerate(STAGE_SPECS, 1):
        steps = []
        for order, (name, owner, mandatory, parallel, products) in enumerate(specs, 1):
            steps.append({
                "code": step_code(name), "label": name, "sort_order": order,
                "owner_role": owner, "mandatory": mandatory, "parallel": parallel,
                "applicable_products": products, "tat_policy_key": tat_key,
            })
        old = next((row for row in previous.get("stages", []) if row.get("code") == code), {})
        old_menus = []
        for menu in old.get("menus", []):
            item = dict(menu)
            if item.get("screen_key") == "Disbursement":
                item["screen_key"] = "Disbursal"
                item["label"] = "Disbursal"
            old_menus.append(item)
        if old_menus:
            old["menus"] = old_menus
        stages.append({
            **old, "code": code, "label": label, "sort_order": position, "active": True,
            "steps": steps, "sub_stages": [item["label"] for item in steps],
            "entry_substage": entry, "outcome_substages": {},
        })
    products = {}
    for code in PRODUCT_CODES:
        entity = ("Property" if code in PROPERTY_PRODUCTS else "Vehicle" if code in VEHICLE_PRODUCTS
                  else "Gold" if code == "GOLD_LOAN" else None)
        tabs = list(COMMON_TABS)
        if entity:
            tabs.insert(3, entity)
        products[code] = {"tabs": tabs}
    return {
        **previous, "stages": stages, "products": products,
        "step_statuses": ["Pending", "In Progress", "Completed", "Query Raised", "Rework"],
        "terminal_statuses": ["Hold", "Rejected", "Cancelled", "Completed"],
        "parallel_steps": {"Pre-Sanction": ["valuation", "legal_tsr"]},
        "post_disbursal_event": {"name": "lms.boarding.requested", "version": 1, "automatic": True},
    }


STAGE_RENAMES = {"Sales": "Application", "Disbursement": "Disbursal"}
STEP_RENAMES = {
    "Sales": {},
    "Pre-Ops": {},
    "Pre-Sanction": {"Pre-Sanction Credit": "Final Credit Approval"},
    "Sanction": {"Generate Sanction Order": "Sanction Order + KFS", "Decision declined": "Sanction Decision"},
    "Post-Ops": {"Agreement and KFS Verification": "Agreement Verification"},
    "QC": {"Quality Check": "QC Checklist", "Completed": "QC Approval"},
    "Disbursement": {"Disbursement": "Payout"},
}
OLD_STEP_STAGE = {
    "Sales": "Application", "Pre-Ops": "Pre-Ops", "Credit": "Credit",
    "Pre-Sanction": "Pre-Sanction", "Sanction": "Sanction",
    "Post-Ops": "Post-Ops", "QC": "QC", "Disbursement": "Disbursal",
}


def _map_stage(value):
    return STAGE_RENAMES.get(value, value)


def _map_step(stage, value):
    if value is None:
        return value
    return STEP_RENAMES.get(stage, {}).get(value, value)


def upgrade():
    bind = op.get_bind()
    master = sa.Table("workflow_master", sa.MetaData(), autoload_with=bind)
    versions = sa.Table(
        "workflow_master_versions", sa.MetaData(),
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("maker_id", sa.BigInteger()),
        sa.Column("checker_id", sa.BigInteger()),
        sa.Column("change_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime()),
        sa.UniqueConstraint("revision", name="uq_workflow_master_revision"),
    )
    op.create_table(
        "workflow_master_versions",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("maker_id", sa.BigInteger()),
        sa.Column("checker_id", sa.BigInteger()),
        sa.Column("change_reason", sa.String(500)),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("approved_at", sa.DateTime()),
        sa.UniqueConstraint("revision", name="uq_workflow_master_revision"),
    )
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    row = bind.execute(sa.select(master).where(master.c.id == 1)).mappings().one_or_none()
    if row:
        original = dict(row["configuration"] or {})
        old_revision = int(row["revision"] or 1)
        bind.execute(versions.insert().values(
            revision=old_revision, configuration=original, status="APPROVED",
            change_reason="Legacy workflow configuration snapshot", created_at=now, approved_at=now,
        ))
        configuration = make_configuration(original)
        new_revision = old_revision + 1
        bind.execute(master.update().where(master.c.id == 1).values(
            configuration=configuration, revision=new_revision, updated_at=now,
        ))
        bind.execute(versions.insert().values(
            revision=new_revision, configuration=configuration, status="APPROVED",
            change_reason="Workflow redesign baseline", created_at=now, approved_at=now,
        ))

    summary = sa.Table("los_summary", sa.MetaData(), autoload_with=bind)
    rows = bind.execute(sa.select(summary.c.application_id, summary.c.stage, summary.c.sub_stage, summary.c.status)).mappings()
    for row in rows:
        old_stage = row["stage"]
        new_stage = _map_stage(old_stage)
        new_step = _map_step(old_stage, row["sub_stage"])
        new_status = row["status"]
        if old_stage == "QC" and new_status == "Disbursed":
            new_stage, new_step, new_status = "Disbursal", "Payout (UTR)", "Completed"
        elif old_stage == "QC" and new_status == "Completed":
            new_step = "QC Approval"
        bind.execute(summary.update().where(summary.c.application_id == row["application_id"]).values(
            stage=new_stage, sub_stage=new_step, status=new_status,
        ))

    history = sa.Table("stage_history", sa.MetaData(), autoload_with=bind)
    for row in bind.execute(sa.select(history)).mappings():
        from_stage, to_stage = row["from_stage"], row["to_stage"]
        values = {
            "from_stage": _map_stage(from_stage), "to_stage": _map_stage(to_stage),
            "from_sub_stage": _map_step(from_stage, row.get("from_sub_stage")),
            "to_sub_stage": _map_step(to_stage, row.get("to_sub_stage")),
        }
        bind.execute(history.update().where(history.c.id == row["id"]).values(**values))


def downgrade():
    # Keep migrated case labels and workflow versions. This is intentionally
    # non-destructive because cases may have advanced under the redesigned flow.
    pass
