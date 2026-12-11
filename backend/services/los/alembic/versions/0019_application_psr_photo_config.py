"""Configure private PSR image upload constraints without rewriting prior migrations."""
import sqlalchemy as sa
from alembic import op

revision = "0019_application_psr_photo_config"
down_revision = "0018_application_stage_psr_photos"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    products = sa.Table("product_versions", sa.MetaData(), autoload_with=bind)
    rows = bind.execute(sa.select(products).where(
        products.c.product_code == "PERSONAL_EMPLOYEE"
    )).mappings().all()
    for row in rows:
        configuration = dict(row["configuration"] or {})
        application_stage = dict(configuration.get("application_stage") or {})
        application_stage.setdefault("psr_photo_allowed_formats", ["jpg", "jpeg", "png", "webp"])
        application_stage.setdefault("psr_photo_max_size_mb", 10)
        configuration["application_stage"] = application_stage
        bind.execute(products.update().where(products.c.id == row["id"]).values(
            configuration=configuration
        ))


def downgrade():
    # Preserve approved product configuration; reverting may remove live settings.
    pass
