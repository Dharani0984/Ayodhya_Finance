from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.product_policy.api import router as policy_api


def test_policy_engine_endpoints_and_draft_flag(monkeypatch):
    monkeypatch.setattr(policy_api, "check_eligibility", lambda application, test_mode, actor_id: {"eligible":True,"rules":[],"policy_versions":{"product":2},"is_draft":bool(test_mode)})
    monkeypatch.setattr(policy_api, "calculate_application_fees", lambda application, test_mode, actor_id: {"net_disbursal":"100.00","is_draft":bool(test_mode)})
    monkeypatch.setattr(policy_api, "calculate_schedule", lambda *args, **kwargs: {"emi":"10.00","apr_pct":12})
    monkeypatch.setattr(policy_api, "has_role", lambda user, roles: True)
    app=FastAPI(); app.include_router(policy_api.create_router(lambda: 1)); client=TestClient(app)
    eligibility=client.post("/api/policy-engine/eligibility",json={"application":{"product_code":"PERSONAL_EMPLOYEE"}})
    assert eligibility.status_code==200 and eligibility.json()["eligible"] is True
    draft=client.post("/api/policy-engine/eligibility",json={"test_mode":True,"application":{"product_code":"PERSONAL_EMPLOYEE"}})
    assert draft.status_code==200 and draft.json()["is_draft"] is True
    fees=client.post("/api/policy-engine/fees",json={"application":{"product_code":"PERSONAL_EMPLOYEE"}})
    assert fees.status_code==200 and fees.json()["net_disbursal"]=="100.00"
    schedule=client.post("/api/policy-engine/schedule",json={"principal":1000,"annual_rate_pct":24,"tenure_months":12,"repayment_type":"EMI"})
    assert schedule.status_code==200 and schedule.json()["apr_pct"]==12
