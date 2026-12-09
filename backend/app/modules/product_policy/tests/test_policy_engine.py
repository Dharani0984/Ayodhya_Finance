from datetime import date
from decimal import Decimal

import pytest

from app.modules.product_policy.services import policy_engine as engine


def _values(monkeypatch, status="APPROVED"):
    product = {"id": 4, "product_code": "PERSONAL_EMPLOYEE", "sub_product_code": "STANDARD", "version": 2,
        "approval_status": status, "effective_from": date(2026, 1, 1), "effective_to": None, "is_active": True, "category":"SECURED",
        "amount_min": Decimal("10000"), "amount_max": Decimal("500000"), "tenure_min": 6, "tenure_max": 60,
        "configuration": {}}
    policies = {
        "age_min_at_application_years": {"policy_key": "age_min_at_application_years", "policy_value": 21, "version": 1, "status": "APPROVED"},
        "age_max_at_application_years": {"policy_key": "age_max_at_application_years", "policy_value": 58, "version": 3, "status": "APPROVED"},
        "age_max_at_maturity_years": {"policy_key": "age_max_at_maturity_years", "policy_value": 60, "version": 2, "status": "APPROVED"},
        "foir_max_pct": {"policy_key": "foir_max_pct", "policy_value": 50, "version": 1, "status": "APPROVED"},
        "bureau_min_score": {"policy_key": "bureau_min_score", "policy_value": 700, "version": 4, "status": "APPROVED"},
        "employer_min_months": {"policy_key": "employer_min_months", "policy_value": 6, "version": 1, "status": "APPROVED"},
        "ltv_max_pct": {"policy_key": "ltv_max_pct", "policy_value": 75, "version": 1, "status": "APPROVED"},
    }
    monkeypatch.setattr(engine, "_resolve", lambda app, test_mode=False: (product, policies, date(2026, 12, 9)))


def test_eligibility_boundaries_pass(monkeypatch):
    _values(monkeypatch)
    result = engine.evaluate_eligibility({"requested_amount": 500000, "tenure_months": 60,
        "date_of_birth": "2005-12-09", "maturity_date": "2065-12-09", "foir_pct": 50,
        "bureau_score": 700, "employment_type": "SALARIED", "months_with_current_employer": 6, "ltv_pct":75})
    assert result["eligible"] is True
    assert result["policy_versions"]["age_max_at_application_years"] == 3


@pytest.mark.parametrize("application", [
    {"requested_amount": 9999, "tenure_months": 6},
    {"requested_amount": 500001, "tenure_months": 6},
    {"requested_amount": 10000, "tenure_months": 5},
    {"requested_amount": 10000, "tenure_months": 61},
])
def test_product_amount_and_tenure_boundaries_fail(monkeypatch, application):
    _values(monkeypatch)
    result = engine.evaluate_eligibility(application)
    assert result["eligible"] is False


def test_age_foir_bureau_and_employer_failures(monkeypatch):
    _values(monkeypatch)
    result = engine.evaluate_eligibility({"requested_amount": 10000, "tenure_months": 6,
        "date_of_birth": "2006-12-10", "foir_pct": "50.01", "bureau_score": 699,
        "employment_type": "SELF_EMPLOYED", "months_with_current_employer": 5})
    assert result["eligible"] is False
    assert {rule["rule_code"] for rule in result["rules"] if not rule["passed"]} >= {
        "AGE_MIN", "FOIR_MAX", "BUREAU_MIN_SCORE", "EMPLOYMENT_TYPE", "EMPLOYER_TENURE_MIN"}


@pytest.mark.parametrize("application,rule", [
    ({"date_of_birth":"1967-12-09", "tenure_months":1}, "AGE_MAX_AT_APPLICATION"),
    ({"date_of_birth":"1968-12-09", "tenure_months":36}, "AGE_MAX_AT_MATURITY"),
    ({"date_of_birth":"1990-01-01", "tenure_months":12, "ltv_pct":75.01}, "LTV_MAX"),
])
def test_age_maturity_and_ltv_thresholds(monkeypatch, application, rule):
    _values(monkeypatch)
    result = engine.evaluate_eligibility({"requested_amount":10000,"tenure_months":12,**application})
    assert any(item["rule_code"] == rule and not item["passed"] for item in result["rules"])


def test_draft_is_never_selected_without_test_mode():
    row = {"approval_status": "DRAFT_PENDING_APPROVAL", "effective_from": date(2026, 1, 1), "effective_to": None}
    assert engine._effective(row, date(2026, 12, 9), False) is False
    assert engine._effective(row, date(2026, 12, 9), True) is True


def test_fee_calculation_gst_actuals_and_net_disbursal(monkeypatch):
    from sqlalchemy import Boolean, Column, Date, Integer, JSON, MetaData, Numeric, String, Table, create_engine
    from app.modules.product_policy.services import policy_engine as module
    db = create_engine("sqlite://")
    meta=MetaData()
    products=Table("product_policy_products",meta,Column("id",Integer,primary_key=True),Column("product_code",String),Column("sub_product_code",String),Column("version",Integer),Column("product_name",String),Column("category",String),Column("rate_min_pa",Numeric),Column("rate_max_pa",Numeric),Column("interest_min_per_100_month",Numeric),Column("interest_max_per_100_month",Numeric),Column("amount_min",Numeric),Column("amount_max",Numeric),Column("tenure_min",Integer),Column("tenure_max",Integer),Column("tenure_unit",String),Column("tenure_type",String),Column("repayment_type",String),Column("approval_status",String),Column("effective_from",Date),Column("effective_to",Date),Column("is_active",Boolean),Column("configuration",JSON))
    policies=Table("product_policy_policies",meta,Column("id",Integer,primary_key=True),Column("product_code",String),Column("policy_key",String),Column("version",Integer),Column("policy_value",JSON),Column("description",String),Column("status",String),Column("effective_from",Date),Column("effective_to",Date),Column("created_by",Integer),Column("approved_by",Integer),Column("approved_at",String))
    charges=Table("product_policy_charges",meta,Column("id",Integer,primary_key=True),Column("charge_code",String),Column("version",Integer),Column("name",String),Column("calc_type",String),Column("value",Numeric),Column("gst_applicable",Boolean),Column("gst_inclusive",Boolean),Column("payable_stage",String),Column("refundable",Boolean),Column("max_cap",Numeric),Column("rules",JSON),Column("status",String),Column("effective_from",Date),Column("effective_to",Date))
    mappings=Table("product_policy_charge_mappings",meta,Column("product_version_id",Integer,primary_key=True),Column("charge_version_id",Integer,primary_key=True),Column("is_applicable",Boolean))
    meta.create_all(db)
    with db.begin() as connection:
        connection.execute(products.insert().values(id=1,product_code="PERSONAL_EMPLOYEE",sub_product_code="STANDARD",version=1,approval_status="APPROVED",effective_from=date(2026,1,1),is_active=True,amount_min=10000,amount_max=500000,tenure_min=6,tenure_max=60,configuration={}))
        rows=[(1,"PROCESSING_FEE","PERCENT",2,True,False,"DISBURSAL"),(2,"LOGIN_FEE","FLAT",2000,True,True,"LOGIN"),(3,"DOCUMENT_CHARGE","FLAT",2000,True,True,"DISBURSAL"),(4,"DOCUMENT_HANDLING","FLAT",500,True,True,"DISBURSAL"),(5,"GST_RATE","PERCENT",18,False,False,"DISBURSAL")]
        for ident,code,calc,value,gst,inclusive,stage in rows:
            connection.execute(charges.insert().values(id=ident,charge_code=code,version=1,name=code,calc_type=calc,value=value,gst_applicable=gst,gst_inclusive=inclusive,payable_stage=stage,refundable=False,status="APPROVED",effective_from=date(2026,1,1),rules={}))
            if ident < 5: connection.execute(mappings.insert().values(product_version_id=1,charge_version_id=ident,is_applicable=True))
        connection.execute(mappings.insert().values(product_version_id=1,charge_version_id=5,is_applicable=True))
    monkeypatch.setattr(module,"database",lambda _name:db)
    monkeypatch.setattr(module,"table",lambda _service,name:{"products":products,"policies":policies,"charges":charges,"charge_mappings":mappings}[name])
    result=module.calculate_fees({"product_code":"PERSONAL_EMPLOYEE","requested_amount":100000,"actuals":{},"as_of_date":"2026-12-09"})
    assert result["total_charges"] == "6860.00"
    assert result["net_disbursal"] == "95140.00"
    assert result["is_draft"] is False


@pytest.mark.parametrize("repayment", ["EMI", "BULLET", "INTEREST_ONLY"])
def test_schedule_and_apr(repayment):
    result = engine.calculate_emi_schedule(Decimal("100000"), Decimal("24"), 12, repayment)
    assert len(result["schedule"]) == 12
    assert result["apr_pct"] > 0
    if repayment == "EMI":
        assert Decimal(result["schedule"][-1]["balance"]) == 0
    elif repayment == "BULLET":
        assert Decimal(result["schedule"][-1]["principal"]) == Decimal("100000.00")
    else:
        assert all(Decimal(row["principal"]) == 0 for row in result["schedule"][:-1])
        assert Decimal(result["schedule"][-1]["principal"]) == Decimal("100000.00")

