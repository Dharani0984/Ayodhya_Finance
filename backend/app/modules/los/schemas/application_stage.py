"""Input schemas for the Personal / Employee Application stage."""
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class LeadInput(BaseModel):
    branch_id: int = Field(gt=0)
    sourcing_employee_id: int = Field(gt=0)
    product_code: str = Field(min_length=1, max_length=48)
    sub_product_code: str = Field(default="STANDARD", max_length=48)
    customer_name: str = Field(min_length=2, max_length=200)
    mobile: str = Field(pattern=r"^[6-9][0-9]{9}$")
    pan: str | None = Field(default=None, pattern=r"^[A-Z]{5}[0-9]{4}[A-Z]$")
    email: str | None = Field(default=None, max_length=254)
    date_of_birth: date
    requested_amount: Decimal = Field(gt=0, max_digits=18, decimal_places=2)
    tenure_months: int = Field(gt=0)
    loan_purpose: str | None = Field(default=None, max_length=255)
    source: str = Field(min_length=1, max_length=64)
    source_name_code: str | None = Field(default=None, max_length=160)
    remarks: str | None = Field(default=None, max_length=2000)
    duplicate_override_reason_code: str | None = Field(default=None, max_length=64)
    duplicate_override_reason: str | None = Field(default=None, max_length=500)
