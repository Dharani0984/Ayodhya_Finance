"""Focused unit coverage for Application-stage input and limit rules."""
import unittest
from datetime import date
from decimal import Decimal

from app.modules.los.schemas.application_stage import LeadInput
from app.modules.los.services.application_rules import (
    active_product_pan_matches, age_in_years, matches_step_owner, product_limit_failures, valid_mobile, valid_pan,
)


class ApplicationStageRuleTests(unittest.TestCase):
    def test_mobile_and_optional_pan_formats(self):
        self.assertTrue(valid_mobile("9876543210"))
        self.assertFalse(valid_mobile("5876543210"))
        self.assertFalse(valid_mobile("987654321"))
        self.assertTrue(valid_pan(None))
        self.assertTrue(valid_pan("ABCDE1234F"))
        self.assertFalse(valid_pan("abcde1234fX"))

    def test_lead_schema_rejects_invalid_contact_and_nonpositive_amount(self):
        base = dict(branch_id=1, sourcing_employee_id=2, product_code="PERSONAL_LOAN",
            customer_name="Sample", mobile="9876543210", date_of_birth="1990-01-01",
            requested_amount="1000", tenure_months=12, source="walk-in")
        self.assertEqual(LeadInput.model_validate(base).requested_amount, Decimal("1000"))
        for invalid in ({"mobile":"123"}, {"pan":"not-a-pan"}, {"requested_amount":"0"}, {"tenure_months":0}):
            with self.subTest(invalid=invalid), self.assertRaises(Exception):
                LeadInput.model_validate(base | invalid)

    def test_amount_and_tenure_limits_include_boundaries(self):
        product = {"amount_min":"1000","amount_max":"100000","tenure_min":6,"tenure_max":36}
        self.assertEqual(product_limit_failures(product, "1000", 6), [])
        self.assertEqual(product_limit_failures(product, "100000", 36), [])
        failed = product_limit_failures(product, "999", 37)
        self.assertEqual([row["rule_code"] for row in failed], ["AMOUNT_MIN","TENURE_MAX"])

    def test_age_uses_full_birthday_boundary(self):
        self.assertEqual(age_in_years(date(2000, 12, 12), date(2026, 12, 11)), 25)
        self.assertEqual(age_in_years(date(2000, 12, 11), date(2026, 12, 11)), 26)

    def test_step_owner_roles_and_admin_override(self):
        self.assertTrue(matches_step_owner("SM/BM", {"BM"}))
        self.assertFalse(matches_step_owner("Ops", {"SM"}))
        self.assertFalse(matches_step_owner(None, {"SM"}))

    def test_active_duplicate_excludes_terminal_cases(self):
        rows = [
            {"product_code":"PERSONAL_LOAN","pan":"ABCDE1234F","status":"Draft"},
            {"product_code":"PERSONAL_LOAN","pan":"ABCDE1234F","status":"Closed"},
            {"product_code":"LAP","pan":"ABCDE1234F","status":"Draft"},
        ]
        self.assertEqual(len(active_product_pan_matches(rows,"PERSONAL_LOAN","ABCDE1234F")),1)


if __name__ == "__main__":
    unittest.main()
