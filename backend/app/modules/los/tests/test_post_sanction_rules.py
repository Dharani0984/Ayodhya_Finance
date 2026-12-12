from decimal import Decimal

import pytest

from app.modules.los.services.post_sanction_rules import (
    require_different_employee,
    require_locked_fee_match,
    require_net_payout,
)


def test_maker_checker_requires_two_employees():
    require_different_employee(11, 12)
    with pytest.raises(ValueError, match="different employees"):
        require_different_employee(11, 11)


def test_customer_accepted_fee_breakup_is_locked():
    breakup = {"gross_sanctioned_amount":"300000.00","total_fees":"2360.00",
        "net_disbursal":"297640.00","apr_pct":"42.13","charges":[
            {"charge_code":"PROCESSING_FEE","base":"2000.00","gst":"360.00","total":"2360.00"}]}
    assert require_locked_fee_match(breakup, dict(breakup)) is breakup
    changed = dict(breakup, net_disbursal="297000.00")
    with pytest.raises(ValueError, match="customer-accepted"):
        require_locked_fee_match(breakup, changed)


def test_payout_must_equal_locked_net_disbursal():
    breakup = {"net_disbursal":"297640.00"}
    assert require_net_payout(breakup, Decimal("297640.00")) == Decimal("297640.00")
    with pytest.raises(ValueError, match="net disbursal"):
        require_net_payout(breakup, Decimal("300000.00"))
