from datetime import date

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from sqlalchemy import MetaData, Table, create_engine, text

from backend.ayodhya.policy_master import create_policy_router
from backend.ayodhya.product_masters import create_product_master_router


def master_client(tmp_path, monkeypatch):
    identity_url = f"sqlite:///{tmp_path / 'identity.db'}"
    los_url = f"sqlite:///{tmp_path / 'los.db'}"
    monkeypatch.setenv("IDENTITY_DATABASE_URL", identity_url)
    monkeypatch.setenv("CUSTOMER_DATABASE_URL", f"sqlite:///{tmp_path / 'customer.db'}")
    monkeypatch.setenv("LOS_DATABASE_URL", los_url)
    command.upgrade(Config("backend/services/identity/alembic.ini"), "head")
    command.upgrade(Config("backend/services/los/alembic.ini"), "head")
    engines = {"identity": create_engine(identity_url), "los": create_engine(los_url)}

    def table(service, name):
        return Table(name, MetaData(), autoload_with=engines[service])

    def database(service):
        return engines[service]

    def actor(x_test_user: int = Header(default=2)):
        return x_test_user

    def identify(user_id, branch_id=None):
        role = {1: "SUPER_ADMIN", 2: "POLICY_MAKER", 3: "POLICY_APPROVER", 4: "ADMIN"}.get(user_id)
        return [{"code": role}] if role else []

    app = FastAPI()
    app.include_router(create_product_master_router(database, table, actor, identify))
    app.include_router(create_policy_router(database, table, actor, identify))
    return TestClient(app), engines, table


def test_product_charge_document_lifecycle_and_checker(tmp_path, monkeypatch):
    client, engines, table = master_client(tmp_path, monkeypatch)
    body = {
        "product_code": "TEST_LOAN", "sub_product_code": "STANDARD", "product_name": "Test Loan",
        "category": "UNSECURED", "rate_min_pa": 12, "rate_max_pa": 24,
        "interest_min_per_100_month": 1, "interest_max_per_100_month": 2,
        "amount_min": 10000, "amount_max": 200000, "tenure_min": 6, "tenure_max": 36,
        "tenure_unit": "MONTHS", "tenure_min_unit": "MONTHS", "tenure_max_unit": "MONTHS",
        "tenure_type": "FIXED_RANGE", "repayment_type": "EMI", "effective_from": date.today().isoformat(),
        "change_reason": "Initial test loan draft", "configuration": {"fields": []},
    }
    created = client.post("/api/masters/products", json=body, headers={"X-Test-User": "4"})
    assert created.status_code == 201, created.text
    product_id = created.json()["id"]
    assert created.json()["published_at"] is None
    assert created.json()["approval_status"] == "DRAFT_PENDING_APPROVAL"
    self_approval = client.post(f"/api/masters/products/{product_id}/approve", json={"remarks": "approve"},
        headers={"X-Test-User": "4"})
    assert self_approval.status_code == 409, self_approval.text

    charges = client.get("/api/masters/charges", headers={"X-Test-User": "2"}).json()["items"]
    docs = client.get("/api/masters/documents", headers={"X-Test-User": "2"}).json()["items"]
    assert len(charges) == 16 and len(docs) == 25
    assert client.post(f"/api/masters/charges/{charges[0]['id']}/approve",json={"remarks":"Seed charge reviewed"},headers={"X-Test-User":"3"}).status_code==200
    assert client.post(f"/api/masters/documents/{docs[0]['id']}/approve",json={"remarks":"Seed checklist reviewed"},headers={"X-Test-User":"3"}).status_code==200
    mapping = client.put(f"/api/masters/products/{product_id}/charges", json={"items":[{"charge_version_id":charges[0]["id"]}]}, headers={"X-Test-User":"2"})
    assert mapping.status_code == 200, mapping.text
    mapping = client.put(f"/api/masters/products/{product_id}/documents", json={"items":[{"document_version_id":docs[0]["id"],"needs_review":True}]}, headers={"X-Test-User":"2"})
    assert mapping.status_code == 200, mapping.text
    result = client.post(f"/api/masters/products/{product_id}/approve", json={"remarks":"Reviewed"}, headers={"X-Test-User":"3"})
    assert result.status_code == 200 and result.json()["published_at"]
    assert client.get("/api/masters/products/TEST_LOAN/STANDARD/history", headers={"X-Test-User":"3"}).json()["items"][0]["approval_status"] == "APPROVED"
    assert client.get(f"/api/masters/products/{product_id}/mappings", headers={"X-Test-User":"3"}).json()["documents"][0]["needs_review"] is True

    fee = client.post("/api/masters/charges", json={"charge_code":"TEST_FEE","name":"Test fee","calc_type":"FLAT","value":300,
        "gst_applicable":True,"gst_inclusive":False,"payable_stage":"DISBURSAL_DEDUCTION","refundable":False,"max_cap":300,
        "rules":{},"effective_from":date.today().isoformat(),"change_reason":"Initial test fee value"}, headers={"X-Test-User":"4"})
    assert fee.status_code == 201, fee.text
    fee_id=fee.json()["id"]
    assert client.post(f"/api/masters/charges/{fee_id}/approve",json={"remarks":"same maker"},headers={"X-Test-User":"4"}).status_code==409
    assert client.post(f"/api/masters/charges/{fee_id}/approve",json={"remarks":"checked"},headers={"X-Test-User":"3"}).status_code==200
    assert len(client.get("/api/masters/charges/TEST_FEE/history",headers={"X-Test-User":"3"}).json()["items"])==1

    doc = client.post("/api/masters/documents", json={"document_type":"TEST_PROOF","name":"Test proof","mandatory":True,
        "applicant_type":"BORROWER","allowed_formats":["pdf",".jpg"],"max_size_mb":5,"needs_review":False,
        "effective_from":date.today().isoformat(),"change_reason":"Initial test document"},headers={"X-Test-User":"2"})
    assert doc.status_code==201,doc.text
    assert client.post(f"/api/masters/documents/{doc.json()['id']}/approve",json={"remarks":"checked"},headers={"X-Test-User":"3"}).status_code==200
    for engine in engines.values(): engine.dispose()


def test_effective_policy_uses_product_override_then_global(tmp_path, monkeypatch):
    client, engines, table = master_client(tmp_path, monkeypatch)
    policies = table("los", "policy_master")
    with engines["los"].begin() as connection:
        for scope, value in (("GLOBAL_DEFAULT", 40), ("HOUSING", 55)):
            connection.execute(policies.update().where(policies.c.product_code == scope,
                policies.c.policy_key == "foir_max_pct").values(status="APPROVED", policy_value=value))
    result=client.get("/api/policies/effective/HOUSING",headers={"X-Test-User":"3"})
    assert result.status_code==200 and result.json()["policies"]["foir_max_pct"]==55
    result=client.get("/api/policies/effective/BNPL",headers={"X-Test-User":"3"})
    assert result.status_code==200 and result.json()["policies"]["foir_max_pct"]==40
    for engine in engines.values(): engine.dispose()
