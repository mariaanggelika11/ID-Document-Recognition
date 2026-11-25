"""Required identity details follow the name representation printed on the card."""

from collections.abc import Mapping


def supported(fields, key):
    field = fields.get(key)
    if field is None:
        return False
    value = field.get("value") if isinstance(field, Mapping) else field.value
    status = field.get("status") if isinstance(field, Mapping) else field.status
    return isinstance(value, str) and bool(value.strip()) and status not in {"invalid", "missing"}


def critical_field_keys(fields):
    has_given = supported(fields, "first_name") or supported(fields, "given_names")
    if supported(fields, "full_name") and not (has_given and supported(fields, "last_name")):
        return ("license_number", "full_name", "date_of_birth", "expiration_date")
    given_key = "given_names" if supported(fields, "given_names") else "first_name"
    return ("license_number", given_key, "last_name", "date_of_birth", "expiration_date")


def critical_slot_count(fields):
    names = (
        2
        if supported(fields, "full_name")
        else (
            int(supported(fields, "first_name") or supported(fields, "given_names"))
            + int(supported(fields, "last_name"))
        )
    )
    return names + sum(supported(fields, key) for key in ("license_number", "date_of_birth", "expiration_date"))
