"""Persist configurable stage, menu and sub-menu assignments."""

import sqlalchemy as sa
from datetime import datetime, timezone
from alembic import op


revision = "0006_workflow_menu_master"
down_revision = "0005_los_transition_detail"
branch_labels = None
depends_on = None


STAGES = [
    ("Sales", "Application", ["Lead Registration", "Application Entry", "PSR Upload", "Sales Submission"],
     ["Borrower", "Guarantor", "PSR", "Financial", "Stage", "Query", "TAT"]),
    ("Pre-Ops", "Pre-Ops", ["KYC Verification", "Document Scrutiny", "Query Clearance"],
     ["Borrower", "Guarantor", "PSR", "Bureau", "Deviation", "Query", "Stage", "Financial", "Rejected Docs", "TAT"]),
    ("Credit", "Credit", ["Credit Allocation", "Credit Appraisal", "Deviation Review", "Credit Recommendation"],
     ["Borrower", "Guarantor", "PSR", "Bureau", "Bank summary", "Deviation", "Query", "Stage", "Financial", "Rejected Docs", "TAT"]),
    ("Pre-Sanction", "Pre-Sanction", ["Conditions Review", "Pre-Sanction Credit"],
     ["Borrower", "Guarantor", "PSR", "Bureau", "Bank summary", "Deviation", "Query", "Stage", "Financial", "Rejected Docs", "TAT"]),
    ("Sanction", "Sanction", ["Sanction Decision", "Generate Sanction Order", "Decision declined"],
     ["Borrower", "Guarantor", "PSR", "Deviation", "Query", "Stage", "Financial", "Agreement", "Rejected Docs", "TAT"]),
    ("Post-Ops", "Post-Ops", ["Agreement and KFS Verification", "eSign", "Pre-disbursement Clearance"],
     ["Borrower", "Guarantor", "PSR", "Agreement", "Financial", "Query", "Stage", "Rejected Docs", "TAT"]),
    ("Disbursement", "Disbursal", ["Disbursement Request", "Disbursement Approval", "Disbursement"],
     ["Borrower", "Guarantor", "Bank summary", "Disbursement", "Query", "Stage", "Rejected Docs", "TAT"]),
    ("QC", "QC", ["Quality Check", "Completed", "Rework"],
     ["Borrower", "Guarantor", "Agreement", "Disbursement", "QC", "Stage", "Rejected Docs", "TAT"]),
]

MENU_CODES = {
    "Borrower": "borrower", "Guarantor": "guarantor", "PSR": "psr", "Bureau": "bureau",
    "Bank summary": "bank_summary", "Deviation": "deviation", "Query": "query", "Stage": "stage",
    "Financial": "financial", "Agreement": "agreement", "Disbursement": "disbursement",
    "QC": "qc", "Rejected Docs": "rejected_docs", "TAT": "tat",
}
ENTRY_SUBSTAGES = {
    "Sales": "Application Entry", "Pre-Ops": "Document Scrutiny", "Credit": "Credit Appraisal",
    "Pre-Sanction": "Conditions Review", "Sanction": "Sanction Decision",
    "Post-Ops": "Agreement and KFS Verification", "Disbursement": "Disbursement Request",
    "QC": "Quality Check",
}
OUTCOME_SUBSTAGES = {
    "Sanction": {"declined": "Decision declined"},
    "Post-Ops": {"rework": "Pre-disbursement Clearance"},
    "QC": {"completed": "Completed"},
}


def upgrade():
    op.create_table(
        "workflow_master",
        sa.Column("id", sa.SmallInteger(), primary_key=True),
        sa.Column("configuration", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("updated_by", sa.BigInteger()),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )

    stages = []
    for position, (code, label, substages, menu_names) in enumerate(STAGES, start=1):
        menus = []
        for menu_position, name in enumerate(menu_names, start=1):
            children = []
            if name == "PSR":
                children = [
                    {"code": value.lower(), "label": value, "sort_order": child_position, "active": True}
                    for child_position, value in enumerate(("Business", "Residence", "Address", "Images", "Log"), start=1)
                ]
            menus.append({
                "code": MENU_CODES[name], "label": name, "screen_key": name,
                "sort_order": menu_position, "active": True, "submenus": children,
            })
        stages.append({
            "code": code, "label": label, "sort_order": position, "active": True,
            "sub_stages": substages,
            "entry_substage": ENTRY_SUBSTAGES[code],
            "outcome_substages": OUTCOME_SUBSTAGES.get(code, {}),
            "menus": menus,
        })

    workflow = sa.table(
        "workflow_master",
        sa.column("id", sa.SmallInteger()),
        sa.column("configuration", sa.JSON()),
        sa.column("revision", sa.Integer()),
        sa.column("updated_at", sa.DateTime()),
    )
    op.bulk_insert(workflow, [{
        "id": 1, "configuration": {"stages": stages}, "revision": 1,
        "updated_at": datetime.now(timezone.utc).replace(tzinfo=None),
    }])


def downgrade():
    op.drop_table("workflow_master")
