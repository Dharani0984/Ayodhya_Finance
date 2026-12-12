"""Public entry points for document pack management."""

def create_router(actor_dependency, identify, context_loader):
    from app.modules.documents.api.router import create_router as build
    return build(actor_dependency, identify, context_loader)


def is_application_pack_signed(application_id):
    from sqlalchemy import select
    from app.shared.db import database, table
    packs = table("documents", "pack_versions")
    with database("documents").connect() as conn:
        row = conn.execute(select(packs.c.id).where(packs.c.application_id == application_id,
            packs.c.status == "SIGNED").limit(1)).first()
    return bool(row)

__all__ = ["create_router", "is_application_pack_signed"]
