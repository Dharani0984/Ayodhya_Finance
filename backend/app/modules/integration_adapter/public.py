"""Stable integration adapter interface for bureau and bank analysis.

The development/UAT implementation is deterministic MOCK mode. Provider calls
can replace these functions without LOS importing integration internals.
"""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from threading import Lock


_payout_lock = Lock()
_payout_results = {}


def analyze_bank_statement(statement, mode="MOCK"):
    if mode != "MOCK":
        raise ValueError("Only MOCK bank-statement analysis is configured")
    transactions = (statement or {}).get("transactions") or []
    monthly = defaultdict(lambda: {"credits": Decimal("0"), "debits": Decimal("0"),
                                   "salary_credits": Decimal("0"), "bounces": 0,
                                   "emi_ecs_debits": Decimal("0")})
    flags = []
    for row in transactions:
        try:
            amount = Decimal(str(row.get("amount", 0)))
        except Exception as exc:
            raise ValueError("Transaction amount must be numeric") from exc
        month = str(row.get("date", ""))[:7]
        if len(month) != 7:
            raise ValueError("Every transaction needs an ISO date")
        bucket = monthly[month]
        kind = str(row.get("type", "")).upper()
        narration = str(row.get("narration", "")).upper()
        if kind == "CREDIT":
            bucket["credits"] += amount
            if row.get("salary") or "SALARY" in narration:
                bucket["salary_credits"] += amount
        elif kind == "DEBIT":
            bucket["debits"] += amount
            if row.get("bounce"):
                bucket["bounces"] += 1
                flags.append({"code": "BOUNCE", "date": row.get("date"), "narration": row.get("narration")})
            if row.get("emi_ecs") or any(term in narration for term in ("EMI", "ECS", "NACH")):
                bucket["emi_ecs_debits"] += amount
    months = []
    for month, values in sorted(monthly.items()):
        months.append({key: (str(value) if isinstance(value, Decimal) else value)
                       for key, value in {"month": month, **values}.items()})
    balances = [Decimal(str(item.get("closing_balance", 0))) for item in (statement or {}).get("monthly_balances", [])]
    average_balance = sum(balances) / len(balances) if balances else None
    return {"mode": "MOCK", "monthly": months,
            "average_balance": str(average_balance) if average_balance is not None else None,
            "salary_credit_months": sum(1 for item in months if Decimal(item["salary_credits"]) > 0),
            "bounce_count": sum(item["bounces"] for item in months),
            "emi_ecs_total": str(sum((Decimal(item["emi_ecs_debits"]) for item in months), Decimal("0"))),
            "red_flags": flags, "manual_upload_required": not bool(transactions)}


def analyze_bureau(summary, mode="MOCK"):
    if mode != "MOCK":
        raise ValueError("Only MOCK bureau analysis is configured")
    value = dict(summary or {})
    return {"mode": "MOCK", "score": value.get("score"),
            "active_loans": value.get("active_loans", []), "dpd": value.get("dpd", []),
            "enquiries": value.get("enquiries", []),
            "written_off": value.get("written_off", False),
            "settled": value.get("settled", False),
            "source": "Pre-Ops bureau summary" if value else "No bureau summary available"}


def create_esign_request(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK eSign is configured")
    result = str(outcome).lower()
    if result not in {"success", "declined", "expired", "retry"}:
        raise ValueError("Unsupported eSign MOCK outcome")
    reference = "ESIGN-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    return {"mode": mode, "status": result.upper(), "reference": reference,
            "signed_document": (b"MOCK-SIGNED:" + str(payload.get("document_sha256", "")).encode()) if result == "success" else None}


def register_enach_mandate(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK eNACH is configured")
    result = str(outcome).lower()
    if result not in {"success", "failed", "pending"}:
        raise ValueError("Unsupported eNACH MOCK outcome")
    reference = "NACH-" + sha256(str(payload.get("idempotency_key", "")).encode()).hexdigest()[:16].upper()
    return {"mode": mode, "status": result.upper(), "mandate_reference": reference}


def verify_bank_account(payload, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK penny-drop is configured")
    result = str(outcome).lower()
    if result not in {"success", "failure", "timeout"}:
        raise ValueError("Unsupported penny-drop MOCK outcome")
    expected = str(payload.get("beneficiary_name", "")).strip().lower()
    returned = str(payload.get("mock_account_name") or payload.get("beneficiary_name", "")).strip()
    score = Decimal("100.00") if result == "success" and expected == returned.lower() else Decimal("70.00") if result == "success" else Decimal("0.00")
    return {"mode": mode, "status": "SUCCESS" if result == "success" else result.upper(),
            "account_name": returned, "name_match_score": str(score),
            "reference": "PD-" + sha256(str(payload.get("account_reference", "")).encode()).hexdigest()[:16].upper()}


def submit_payout(payload, idempotency_key, mode="MOCK", outcome="success"):
    if mode != "MOCK":
        raise ValueError("Only MOCK payout is configured")
    if not idempotency_key:
        raise ValueError("Payout idempotency key is required")
    with _payout_lock:
        if idempotency_key in _payout_results:
            return dict(_payout_results[idempotency_key], replayed=True)
        result = str(outcome).lower()
        if result not in {"success", "failure", "pending", "timeout"}:
            raise ValueError("Unsupported payout MOCK outcome")
        digest = sha256(idempotency_key.encode()).hexdigest()[:20].upper()
        response = {"mode": mode, "status": result.upper(),
            "utr": "MOCK" + digest if result == "success" else None,
            "idempotency_key": idempotency_key, "replayed": False}
        _payout_results[idempotency_key] = response
        return dict(response)


__all__ = ["analyze_bank_statement", "analyze_bureau", "create_esign_request",
           "register_enach_mandate", "submit_payout", "verify_bank_account"]
