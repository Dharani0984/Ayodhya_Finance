"""Seed editable bilingual templates used by the Personal/Employee workflow."""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op


revision = "masters_0003_post_sanction_templates"
down_revision = "masters_0002_workflow_templates"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    templates = sa.Table("masters_workflow_templates", sa.MetaData(), autoload_with=bind)
    stamp = datetime.now(timezone.utc).replace(tzinfo=None)
    defaults = [
        ("SANCTION_ORDER", "SANCTION_ORDER_EN", "Sanction Order", "Sanction terms, conditions and accepted fee breakup for {{application_number}}.", "SANCTION", "Post-Ops", 1),
        ("SANCTION_ORDER", "SANCTION_ORDER_TE", "మంజూరు ఉత్తర్వు", "{{application_number}} కోసం మంజూరు నిబంధనలు, షరతులు మరియు ఫీజుల వివరాలు.", "SANCTION", "Post-Ops", 2),
        ("KFS", "KFS_EN", "Key Facts Statement", "Gross sanctioned amount, each fee and GST, net disbursal, APR, EMI and repayment schedule for {{application_number}}.", "SANCTION", "Post-Ops", 1),
        ("KFS", "KFS_TE", "ముఖ్య వివరాల ప్రకటన", "{{application_number}} కోసం మంజూరు మొత్తం, ప్రతి ఫీజు మరియు GST, నెట్ పంపిణీ, APR, EMI మరియు తిరిగి చెల్లింపు షెడ్యూల్.", "SANCTION", "Post-Ops", 2),
        ("AGREEMENT", "AGREEMENT_EN", "Loan Agreement", "Agreement terms from the approved sanction, fee breakup and repayment schedule for {{application_number}}.", "OPS", "Post-Ops", 1),
        ("AGREEMENT", "AGREEMENT_TE", "రుణ ఒప్పందం", "{{application_number}} కోసం ఆమోదించిన మంజూరు, ఫీజుల వివరాలు మరియు తిరిగి చెల్లింపు షెడ్యూల్.", "OPS", "Post-Ops", 2),
        ("QC_CHECKLIST", "BORROWER_MATCH", "Borrower data matches application and KYC", "Compare borrower identity and contact details across the application and verified KYC.", "QC", "QC", 1),
        ("QC_CHECKLIST", "SANCTION_TERMS_MATCH", "Sanction terms match agreement and KFS", "Compare approved amount, tenure, rate, conditions and fee breakup across the sanction, agreement and KFS.", "QC", "QC", 2),
        ("QC_CHECKLIST", "SIGNATURES_VERIFIED", "Signatures verified", "Confirm required borrower and guarantor signatures are present and verified.", "QC", "QC", 3),
        ("QC_CHECKLIST", "MANDATE_VERIFIED", "Mandate or fallback verified", "Confirm the eNACH mandate or recorded PDC/SI fallback details.", "QC", "QC", 4),
        ("QC_CHECKLIST", "BANK_VERIFIED", "Beneficiary bank verified", "Confirm the verified beneficiary bank details and override evidence, if applicable.", "QC", "QC", 5),
        ("QC_CHECKLIST", "FEE_BREAKUP_MATCH", "Fee breakup matches", "Compare the accepted KFS fee breakup with the disbursement request.", "QC", "QC", 6),
        ("POST_SANCTION_NOTIFICATION", "EN_STEP_ASSIGNED", "English task notification", "{{step}} is ready for application {{application_number}}.", "OPS", "Post-Ops", 1),
        ("POST_SANCTION_NOTIFICATION", "TE_STEP_ASSIGNED", "తెలుగు పని నోటిఫికేషన్", "{{application_number}} దరఖాస్తుకు {{step}} పని కేటాయించబడింది.", "OPS", "Post-Ops", 2),
    ]
    for template_type, code, title, description, owner, due_stage, order in defaults:
        exists = bind.execute(sa.select(templates.c.id).where(templates.c.template_type == template_type,
            templates.c.code == code, templates.c.product_code == "PERSONAL_EMPLOYEE")).first()
        if exists:
            continue
        bind.execute(templates.insert().values(template_type=template_type, code=code,
            product_code="PERSONAL_EMPLOYEE", title=title, description=description,
            condition_type="CHECK" if template_type == "QC_CHECKLIST" else "TEMPLATE",
            owner_role=owner, due_stage=due_stage, status="ACTIVE", deleted_at=None,
            sort_order=order, created_by=None, updated_by=None, created_at=stamp, updated_at=stamp))


def downgrade():
    # Keep templates in place so generated documents and audit references remain valid.
    pass
