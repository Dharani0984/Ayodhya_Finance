from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.modules.audit.api import router as audit_api


def test_audit_viewer_filters_and_csv_export(monkeypatch):
    captured = {}
    monkeypatch.setattr(audit_api, "has_role", lambda user, allowed: True)
    def query(filters, page=None, page_size=None):
        captured.update(filters)
        return ([{"id":1,"actor_id":7,"actor_name":"Checker","actor_role":"QC","branch_id":2,
            "occurred_at":"2026-12-09T10:00:00","module":"los","entity":"case","entity_id":"9",
            "action":"UPDATE","ip_address":"127.0.0.1","request_id":"req-1"}], 1)
    monkeypatch.setattr(audit_api, "query_events", query)
    app=FastAPI(); app.include_router(audit_api.create_router(lambda:1)); client=TestClient(app)
    response=client.get("/api/audit/events?user_id=7&module=los&entity=case&action=UPDATE&date_from=2026-12-09&date_to=2026-12-09")
    assert response.status_code==200 and response.json()["total"]==1
    assert captured["user_id"]==7 and captured["module"]=="los" and captured["action"]=="UPDATE"
    exported=client.get("/api/audit/events/export.csv?module=los")
    assert exported.status_code==200 and "actor_id,actor_name" in exported.text and "Checker" in exported.text
