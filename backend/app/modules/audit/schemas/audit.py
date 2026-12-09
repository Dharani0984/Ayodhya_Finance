from datetime import date
from typing import Any

from pydantic import BaseModel, Field


class AuditEventInput(BaseModel):
    event_id: str
    actor_id: int | None = None
    actor_name: str = "system"
    actor_role: str = "UNKNOWN"
    branch_id: int | None = None
    occurred_at: str
    module: str
    entity: str
    entity_id: str | None = None
    action: str
    old_value: dict[str, Any] | None = None
    new_value: dict[str, Any] | None = None
    ip_address: str | None = None
    request_id: str | None = None
    reason: str | None = None


class ApprovalDecision(BaseModel):
    approved: bool
    reason: str | None = Field(default=None, max_length=1000)


class AuditFilters(BaseModel):
    user_id: int | None = None
    module: str | None = None
    entity: str | None = None
    action: str | None = None
    date_from: date | None = None
    date_to: date | None = None
