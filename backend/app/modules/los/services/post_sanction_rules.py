"""Pure guards for maker-checker and locked-fee disbursement decisions."""
from app.modules.product_policy.public import fee_breakups_match, validate_net_payout


def require_different_employee(maker_id, checker_id, label="maker and checker"):
    if maker_id is not None and int(maker_id) == int(checker_id):
        raise ValueError(f"{label} must be different employees")


def require_locked_fee_match(accepted_breakup, proposed_breakup):
    if not accepted_breakup or not proposed_breakup or not fee_breakups_match(accepted_breakup, proposed_breakup):
        raise ValueError("Fee breakup differs from the customer-accepted sanction KFS")
    return accepted_breakup


def require_net_payout(fee_breakup, payout_amount):
    return validate_net_payout(fee_breakup, payout_amount)
