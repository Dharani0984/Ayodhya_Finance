from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.modules.identity_org.public import has_role
from app.modules.product_policy.public import (
    calculate_application_fees, calculate_schedule, check_eligibility,
)

class ApplicationPolicyInput(BaseModel):
    application: dict
    test_mode: bool = False

class ScheduleInput(BaseModel):
    application: dict | None = None
    principal: Decimal = Field(gt=0)
    annual_rate_pct: Decimal = Field(ge=0)
    tenure_months: int = Field(gt=0)
    repayment_type: str = Field(pattern="^(EMI|BULLET|INTEREST_ONLY)$")

def create_router(actor_dependency):
    router = APIRouter(prefix="/api/policy-engine", tags=["Policy Engine"])

    def actor_id(user):
        return int(user)

    def test_mode_allowed(user):
        if not has_role(user, {"SUPER_ADMIN", "POLICY_APPROVER"}):
            raise HTTPException(403, "Only policy administrators may run draft test mode")

    @router.post("/eligibility")
    def eligibility(data: ApplicationPolicyInput, user=Depends(actor_dependency)):
        if data.test_mode: test_mode_allowed(user)
        try:
            return check_eligibility(data.application, data.test_mode, actor_id(user))
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/fees")
    def fees(data: ApplicationPolicyInput, user=Depends(actor_dependency)):
        if data.test_mode: test_mode_allowed(user)
        try:
            return calculate_application_fees(data.application, data.test_mode, actor_id(user))
        except LookupError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post("/schedule")
    def schedule(data: ScheduleInput, user=Depends(actor_dependency)):
        try:
            return calculate_schedule(data.principal, data.annual_rate_pct, data.tenure_months,
                data.repayment_type, data.application, actor_id(user))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    return router
