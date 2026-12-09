"""Event-driven synchronization of identity branch snapshots into LOS."""
from app.shared.db import database, table
from app.shared.events.contracts import BranchChangedV1


def handle_branch_changed_v1(event: BranchChangedV1) -> None:
    refs = table("los", "branch_references")
    values = {"branch_code": event.branch_code, "name": event.name, "status": event.status}
    with database("los").begin() as connection:
        current = connection.execute(refs.select().where(refs.c.branch_id == event.branch_id)).mappings().one_or_none()
        if current:
            connection.execute(refs.update().where(refs.c.branch_id == event.branch_id).values(**values))
        else:
            connection.execute(refs.insert().values(branch_id=event.branch_id, **values))
