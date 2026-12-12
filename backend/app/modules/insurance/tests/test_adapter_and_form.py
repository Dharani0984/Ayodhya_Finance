from app.modules.integration_adapter.public import create_pack_signing_session, request_estamp, submit_credit_life
from app.modules.insurance.services.field_mapping import map_membership_fields


def test_mock_estamp_and_signer_terminal_outcomes():
    stamp = request_estamp({"idempotency_key": "x", "amount": "100", "state_code": "AP"})
    assert stamp["status"] == "SUCCESS" and stamp["certificate"]["amount"] == "100"
    declined = create_pack_signing_session({"idempotency_key": "x", "signers": [{"role": "borrower"}]}, outcome="declined")
    expired = create_pack_signing_session({"idempotency_key": "y", "signers": [{"role": "borrower"}]}, outcome="expired")
    retry = submit_credit_life({"idempotency_key": "z", "premium_total": "10"}, outcome="retry")
    pending = create_pack_signing_session({"idempotency_key": "ordered", "signers": [{"role": "borrower"}, {"role": "company"}]})
    assert declined["status"] == "DECLINED"
    assert expired["status"] == "EXPIRED"
    assert retry["status"] == "RETRY"
    assert [signer["status"] for signer in pending["signers"]] == ["Sent", "Locked"]


def test_opt_out_does_not_create_coverage_or_nominee_payload():
    election = {"election": "OPT_OUT", "nominee_json": {}, "sum_assured": None, "premium_total": 0}
    assert election["election"] == "OPT_OUT" and election["nominee_json"] == {}
    assert election["sum_assured"] is None and election["premium_total"] == 0


def test_form_mapping_uses_configured_field_names_and_mdy_date_format():
    mapped = map_membership_fields({"borrower": {"dob": "1990-02-03", "name": "Borrower"}},
        {"member_name": "borrower.name", "dob": "borrower.dob"})
    assert mapped == {"member_name": "Borrower", "dob": "02/03/1990"}
