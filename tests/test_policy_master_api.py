from datetime import date

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, Column, Date, DateTime, Integer, JSON, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

from backend.ayodhya.policy_master import create_policy_router


def client_fixture():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    policies = Table(
        "policy_master", metadata,
        Column("id", Integer, primary_key=True), Column("product_code", String(40), nullable=False),
        Column("policy_key", String(80), nullable=False), Column("version", Integer, nullable=False),
        Column("policy_value", JSON, nullable=False), Column("description", String(255), nullable=False),
        Column("status", String(32), nullable=False), Column("effective_from", Date, nullable=False),
        Column("effective_to", Date), Column("change_reason", String(500)), Column("created_by", BigInteger),
        Column("approved_by", BigInteger), Column("created_at", DateTime, nullable=False), Column("approved_at", DateTime),
    )
    metadata.create_all(engine)
    actor_state = {"id": 1}

    def database(_service):
        return engine

    def table(_service, _name):
        return policies

    def identify(user_id):
        return [{"code": "POLICY_MAKER"}, {"code": "POLICY_APPROVER"}]

    def actor():
        return actor_state["id"]

    app = FastAPI()
    app.include_router(create_policy_router(database, table, actor, identify))
    return TestClient(app), actor_state, engine


def test_draft_not_effective_and_checker_approval_activates():
    client, actor, engine = client_fixture()
    payload = {"product_code": "PERSONAL_EMPLOYEE", "policy_key": "foir_max_pct", "policy_value": 50,
               "description": "Maximum FOIR", "effective_from": date.today().isoformat(),
               "change_reason": "Initial policy awaiting approval"}
    created = client.post("/api/policies", json=payload)
    assert created.status_code == 201
    policy_id = created.json()["id"]
    assert created.json()["status"] == "DRAFT_PENDING_APPROVAL"
    assert client.get("/api/policies/effective/PERSONAL_EMPLOYEE").json()["policies"] == {}
    assert client.post(f"/api/policies/{policy_id}/approve", json={}).status_code == 409
    actor["id"] = 2
    approved = client.post(f"/api/policies/{policy_id}/approve", json={})
    assert approved.status_code == 200
    assert approved.json()["status"] == "APPROVED"
    assert client.get("/api/policies/effective/PERSONAL_EMPLOYEE").json()["policies"]["foir_max_pct"] == 50
    engine.dispose()


def test_policy_update_creates_new_draft_version():
    client, actor, engine = client_fixture()
    payload = {"product_code": "PERSONAL_EMPLOYEE", "policy_key": "bureau_min_score", "policy_value": 700,
               "description": "Minimum bureau score", "effective_from": date.today().isoformat(),
               "change_reason": "Initial policy awaiting approval"}
    first = client.post("/api/policies", json=payload).json()
    second = client.put(f"/api/policies/{first['id']}", json={
        "policy_value": 710, "description": "Minimum bureau score", "effective_from": date.today().isoformat(),
        "change_reason": "Risk committee update"})
    assert second.status_code == 201
    assert second.json()["version"] == 2
    assert second.json()["policy_value"] == 710
    assert second.json()["status"] == "DRAFT_PENDING_APPROVAL"
    items = client.get("/api/policies?product_code=PERSONAL_EMPLOYEE").json()["items"]
    assert len(items) == 2
    assert {item["status"] for item in items} == {"SUPERSEDED", "DRAFT_PENDING_APPROVAL"}
    engine.dispose()
