"""Versioned event contracts exchanged across modules."""
from pydantic import BaseModel, ConfigDict


class BranchChangedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: int
    branch_code: str
    name: str
    status: str


class MasterAuditRecordedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    entity: str
    entity_id: int | None = None
    action: str
    actor_id: int
    occurred_at: str | None = None


class NotificationRequestedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    event_name: str
    channel: str
    language: str
    recipient: str
    variables: dict[str, str]


BRANCH_CHANGED = "identity.branch.changed"
BRANCH_CHANGED_VERSION = 1
MASTERS_AUDIT_RECORDED = "masters.audit.recorded"
MASTERS_AUDIT_RECORDED_VERSION = 1
NOTIFICATION_AUDIT_RECORDED = "notification.audit.recorded"
NOTIFICATION_AUDIT_RECORDED_VERSION = 1
NOTIFICATION_REQUESTED = "notification.requested"
NOTIFICATION_REQUESTED_VERSION = 1
