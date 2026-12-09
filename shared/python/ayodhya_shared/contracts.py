from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict

class EventEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: str
    event_type: str
    occurred_at: datetime
    aggregate_id: str
    payload: dict[str, Any]
