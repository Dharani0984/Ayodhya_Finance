from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import BigInteger, Column, DateTime, Integer, MetaData, String, Table, create_engine
from sqlalchemy.pool import StaticPool

from backend.ayodhya.org import create_org_router


def test_branch_source_selector_is_branch_scoped_and_role_filtered():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    metadata = MetaData()
    branches = Table("branches", metadata, Column("id", Integer, primary_key=True), Column("branch_code", String), Column("name", String), Column("status", String), Column("created_at", DateTime), Column("updated_at", DateTime))
    users = Table("users", metadata, Column("id", Integer, primary_key=True), Column("employee_code", String), Column("full_name", String), Column("email", String), Column("mobile", String), Column("password_hash", String), Column("status", String))
    roles = Table("roles", metadata, Column("id", Integer, primary_key=True), Column("code", String))
    assignments = Table("user_branch_roles", metadata, Column("user_id", BigInteger, primary_key=True), Column("branch_id", Integer, primary_key=True), Column("role_id", BigInteger, primary_key=True))
    metadata.create_all(engine)
    with engine.begin() as db:
        db.execute(branches.insert(), [{"id": 1, "branch_code": "BR001", "name": "Branch 1", "status": "active"}, {"id": 2, "branch_code": "BR002", "name": "Branch 2", "status": "active"}])
        db.execute(users.insert(), [{"id": 4, "employee_code": "SM01", "full_name": "Sales Manager", "password_hash": "x", "status": "active"}, {"id": 5, "employee_code": "OPS01", "full_name": "Ops User", "password_hash": "x", "status": "active"}])
        db.execute(roles.insert(), [{"id": 1, "code": "SM"}, {"id": 2, "code": "PREOPS"}])
        db.execute(assignments.insert(), [{"user_id": 4, "branch_id": 1, "role_id": 1}, {"user_id": 5, "branch_id": 1, "role_id": 2}])

    def identify(_user_id, branch_id=None):
        return [{"branch_id": branch_id or 1, "code": "SUPER_ADMIN"}]

    app = FastAPI()
    app.include_router(create_org_router(lambda _: engine, lambda _, name: {"branches": branches, "users": users, "roles": roles, "user_branch_roles": assignments}[name], lambda: 99, identify, lambda value: value))
    result = TestClient(app).get("/api/org/branches/1/source-users")
    assert result.status_code == 200
    assert [row["employee_code"] for row in result.json()["items"]] == ["SM01"]
    assert result.json()["items"][0]["full_name"] == "Sales Manager"
    engine.dispose()
