import pytest
from sqlalchemy import create_engine


def test_audit_events_are_append_only_in_sqlite():
    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE audit_events (id INTEGER PRIMARY KEY, action TEXT)")
        connection.exec_driver_sql("CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit_events are append-only'); END")
        connection.exec_driver_sql("CREATE TRIGGER audit_events_no_delete BEFORE DELETE ON audit_events BEGIN SELECT RAISE(ABORT, 'audit_events are append-only'); END")
        connection.exec_driver_sql("INSERT INTO audit_events (action) VALUES ('LOGIN')")
    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as connection:
            connection.exec_driver_sql("UPDATE audit_events SET action='LOGOUT' WHERE id=1")
    with pytest.raises(Exception, match="append-only"):
        with engine.begin() as connection:
            connection.exec_driver_sql("DELETE FROM audit_events WHERE id=1")
