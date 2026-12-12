"""Persist the customer signer identity attached to insurance election consent."""
import sqlalchemy as sa
from alembic import op

revision = "insurance_0002_consent_signer"
down_revision = "insurance_0001_foundation"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("insurance_elections", sa.Column("consent_signer_name", sa.String(180), nullable=True))
    with op.batch_alter_table("insurance_elections") as batch:
        batch.alter_column("consent_recorded_by", existing_type=sa.BigInteger(), nullable=True)


def downgrade():
    op.drop_column("insurance_elections", "consent_signer_name")
    with op.batch_alter_table("insurance_elections") as batch:
        batch.alter_column("consent_recorded_by", existing_type=sa.BigInteger(), nullable=False)
