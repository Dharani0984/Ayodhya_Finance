"""Field-level mapping for approved insurer membership-form configurations."""
from datetime import date


def map_membership_fields(template_values, source_map, optional_fields=()):
    output = {}
    missing = []
    optional = set(optional_fields or [])
    for form_field, source_path in source_map.items():
        value = _path(template_values, source_path)
        if value is None or (isinstance(value, str) and not value.strip()):
            if form_field not in optional:
                missing.append(form_field)
            output[form_field] = None
            continue
        if form_field.lower() in {"dob", "date_of_birth", "member_dob"}:
            value = date.fromisoformat(str(value)[:10]).strftime("%m/%d/%Y")
        output[form_field] = value
    if missing:
        raise ValueError("Required insurer form values are missing: " + ", ".join(missing))
    return output


def _path(source, path):
    for part in str(path).split("."):
        if not isinstance(source, dict): return None
        source = source.get(part)
    return source


__all__ = ["map_membership_fields"]
