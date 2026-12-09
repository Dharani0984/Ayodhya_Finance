"""Common payload validation for reference-data resources."""
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class MasterRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any]


class Page(BaseModel):
    items: list[dict[str, Any]]
    total: int
    page: int
    page_size: int


class PincodeLookup(BaseModel):
    pincode: str = Field(pattern=r"^\d{6}$")


class VendorRecord(BaseModel):
    vendor_type: str = Field(pattern="^(VALUER|ADVOCATE|DEALER|APPRAISER|FIELD_AGENT)$")
    name: str = Field(min_length=2, max_length=180)
    contact: dict[str, Any] = Field(default_factory=dict)
    gst_number: str | None = None
    pan_number: str | None = None
    bank_details: dict[str, Any] | None = None
    city_ids: list[int] = Field(default_factory=list)
    branch_ids: list[int] = Field(default_factory=list)
    empanelment_status: str = Field(default="PENDING", pattern="^(PENDING|ACTIVE|SUSPENDED|EXPIRED)$")
    empanelment_from: date | None = None
    empanelment_to: date | None = None
    fee_schedule: dict[str, Any] = Field(default_factory=dict)
    effective_from: date | None = None
    effective_to: date | None = None
    status: str = Field(default="ACTIVE", pattern="^(ACTIVE|INACTIVE)$")
    needs_review: bool = False
