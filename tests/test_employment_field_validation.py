"""Unit tests for the Personal / Employee Loan employment field gate."""
import unittest

from fastapi import HTTPException

from ayodhya.product_field_validation import validate_product_fields


class EmploymentFieldValidationTests(unittest.TestCase):
    def setUp(self):
        self.configuration = {"fields": [
            {"key": "employer_name", "label": "Employer name", "type": "text", "required": True},
            {"key": "employee_id", "label": "Employee ID", "type": "text", "required": True},
            {"key": "gross_monthly_salary", "label": "Gross monthly salary (₹)",
             "type": "number", "required": True, "min": 0},
            {"key": "employment_type", "label": "Employment type", "type": "select",
             "options": ["Salaried"]},
        ]}

    def test_missing_employer_names_financial_tab_and_field(self):
        with self.assertRaises(HTTPException) as error:
            validate_product_fields(self.configuration, {"employee_id": "EMP001"},
                                    require_required=True, tab_label="Financial")
        self.assertEqual(error.exception.status_code, 422)
        self.assertEqual(error.exception.detail, "Financial tab · Employer name is required")

    def test_required_employee_id_and_salary_cannot_be_skipped(self):
        for submitted, label in (({"employer_name": "Example"}, "Employee ID"),
                                 ({"employer_name": "Example", "employee_id": "EMP001"}, "Gross monthly salary (₹)")):
            with self.subTest(label=label), self.assertRaises(HTTPException) as error:
                validate_product_fields(self.configuration, submitted,
                                        require_required=True, tab_label="Financial")
            self.assertIn(f"Financial tab · {label} is required", error.exception.detail)

    def test_invalid_employment_type_and_salary_are_rejected(self):
        base = {"employer_name": "Example", "employee_id": "EMP001", "gross_monthly_salary": "25000"}
        validate_product_fields(self.configuration, base | {"employment_type": "Salaried"},
                                tab_label="Financial")
        with self.assertRaises(HTTPException):
            validate_product_fields(self.configuration, base | {"employment_type": "Contract"},
                                    tab_label="Financial")
        with self.assertRaises(HTTPException):
            validate_product_fields(self.configuration, base | {"gross_monthly_salary": "not-a-number"},
                                    tab_label="Financial")


if __name__ == "__main__":
    unittest.main()
