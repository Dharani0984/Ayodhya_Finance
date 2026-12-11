"""Versioned Application-stage event payloads."""
from pydantic import BaseModel, ConfigDict


class DocumentScanRequestedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    document_id: int
    storage_key: str
    sha256: str


class LoginFeeReceivedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: int
    application_number: str
    receipt_number: str
    amount: str
    payment_mode: str
    collected_by: int
    occurred_at: str


class SalesSubmittedV1(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: int
    application_number: str
    branch_id: int
    product_code: str
    submitted_by: int
    occurred_at: str
    pre_ops_due_at: str | None = None
