"""Add contact fields for LOS application intake."""

import sqlalchemy as sa
from alembic import op

revision = "0002_customer_contact"
down_revision = "0001_customers"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("customers", sa.Column("mobile", sa.String(24), nullable=True))
    op.add_column("customers", sa.Column("email", sa.String(254), nullable=True))
    op.add_column("customers", sa.Column("customer_type", sa.String(24), nullable=False, server_default="INDIVIDUAL"))
    op.create_index("ix_customers_mobile", "customers", ["mobile"])


def downgrade():
    op.drop_index("ix_customers_mobile", table_name="customers")
    op.drop_column("customers", "customer_type")
    op.drop_column("customers", "email")
    op.drop_column("customers", "mobile")
