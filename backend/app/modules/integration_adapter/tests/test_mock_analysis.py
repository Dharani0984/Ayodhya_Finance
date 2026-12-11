from decimal import Decimal

from app.modules.integration_adapter.public import analyze_bank_statement, analyze_bureau


def test_mock_bank_statement_summary_aggregates_salary_bounces_and_emi():
    result = analyze_bank_statement({
        "transactions": [
            {"date": "2026-12-01", "type": "CREDIT", "amount": 50000, "salary": True},
            {"date": "2026-12-05", "type": "DEBIT", "amount": 12000, "narration": "HOME EMI"},
            {"date": "2026-12-06", "type": "DEBIT", "amount": 1500, "bounce": True},
        ],
        "monthly_balances": [{"closing_balance": 10000}, {"closing_balance": 20000}],
    })
    assert result["mode"] == "MOCK"
    assert result["salary_credit_months"] == 1
    assert result["bounce_count"] == 1
    assert Decimal(result["emi_ecs_total"]) == Decimal("12000")
    assert Decimal(result["average_balance"]) == Decimal("15000")


def test_mock_bureau_adapter_preserves_preops_summary():
    result = analyze_bureau({"score": 710, "active_loans": [{"emi": 1000}], "written_off": False})
    assert result["score"] == 710
    assert result["active_loans"] == [{"emi": 1000}]
    assert result["settled"] is False
