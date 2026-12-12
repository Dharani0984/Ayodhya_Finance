"""Pure validation for fields defined by an approved product version."""
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException


def validate_product_fields(configuration, submitted, require_required=False, tab_label="Financial"):
    definitions = {field["key"]: field for field in (configuration or {}).get("fields", [])
                   if isinstance(field, dict) and field.get("key")}
    unknown = set(submitted) - set(definitions)
    if unknown:
        raise HTTPException(422, f"{tab_label} tab · Unknown field(s): " + ", ".join(sorted(unknown)))
    for key, definition in definitions.items():
        value = submitted.get(key)
        empty = value is None or not str(value).strip()
        if empty:
            if require_required and definition.get("required"):
                raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} is required")
            continue
        kind = definition.get("type", "text")
        if kind == "number":
            try:
                number = Decimal(str(value))
            except (InvalidOperation, TypeError, ValueError):
                raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} must be a number")
            if not number.is_finite():
                raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} must be a finite number")
            if definition.get("min") is not None and number < Decimal(str(definition["min"])):
                raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} is below the allowed minimum")
            if definition.get("max") is not None and number > Decimal(str(definition["max"])):
                raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} exceeds the allowed maximum")
        elif kind == "select":
            if value not in definition.get("options", []):
                raise HTTPException(422, f"{tab_label} tab · Choose a valid option for {definition.get('label', key)}")
        elif kind not in {"text", "textarea", "date", "tel", "email"}:
            raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} has an unsupported field type")
        if kind in {"text", "textarea", "date", "tel", "email"} and definition.get("max_length") is not None:
            if len(str(value)) > int(definition["max_length"]):
                raise HTTPException(422, f"{tab_label} tab · {definition.get('label', key)} is too long")
