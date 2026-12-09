"""Versioned event contracts exchanged across modules."""
from pydantic import BaseModel, ConfigDict


class BranchChangedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: int
    branch_code: str
    name: str
    status: str
