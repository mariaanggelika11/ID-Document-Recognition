import re
from datetime import date

from app.classification.jurisdictions import STATES
from app.schemas.models import FIELD_NAMES, FieldResult, WarningItem
from app.validation.critical import critical_field_keys
from app.validation.dates import normalize_date_details
from app.validation.name_values import name_key

DATE_FIELDS = ("date_of_birth", "issue_date", "expiration_date")


def date_context(result):
    """Use an explicit verified profile or the established US-license scope."""
    profile_order = result.layout.get("date_order")
    if result.layout.get("verified") and profile_order in ("MDY", "DMY", "YMD"):
        return profile_order, "verified_profile:" + str(result.layout.get("id", "unknown"))
    if result.document_type == "US_DRIVER_LICENSE":
        return "MDY", "document_type:US_DRIVER_LICENSE"
    return None, None


def normalize_height(value):
    """Repair feet/inches punctuation only inside an explicitly mapped height."""
    working = value.translate(str.maketrans({"’": "'", "′": "'", "″": '"', "“": '"', "”": '"'}))
    match = re.fullmatch(r"(\d)\s*(?:'\s*-?|-\s*)\s*(\d{1,2})\s*\"?", working)
    if match:
        feet, inches = (int(piece) for piece in match.groups())
        if 1 <= feet <= 9 and 0 <= inches < 12:
            return f"{feet}'{inches}\""
    return value


def normalize_value(key, value):
    if value is None or not value.strip():
        return None
    value = re.sub(r"\s+", " ", value).strip()
    if key == "height":
        return normalize_height(value)
    if key in ("sex", "eye_color", "hair_color", "license_class"):
        return value.upper()
    if key == "state":
        if value.upper() in STATES:
            return value.upper()
        names = {name.upper(): code for code, name in STATES.items()}
        return names.get(value.upper(), value.upper())
    return value


def validate_result(result):
    # Recompute derived warnings/checks on every review; keep image warnings separately.
    warnings = [WarningItem(**w) for w in result.quality.get("warnings", [])]
    checks = []
    date_order, context_source = date_context(result)
    scope = result.processing.get("document_scope", {})
    unsupported = scope.get("supported") is False and scope.get("recognized_kind") in {
        "US_STATE_ID",
        "PASSPORT",
        "LEARNER_PERMIT",
    }
    required_keys = () if unsupported else critical_field_keys(result.fields)
    for key in FIELD_NAMES:
        field = result.fields.setdefault(key, FieldResult())
        before = field.value
        previous_status = field.status
        if key in DATE_FIELDS:
            prior_normalization = field.normalization
            if (
                prior_normalization.get("status") in ("normalized", "invalid", "ambiguous")
                and prior_normalization.get("value") == before
            ):
                input_value = prior_normalization.get("input_value", before)
            elif before is None and previous_status == "invalid" and field.source == "ocr":
                input_value = field.raw_value
            else:
                input_value = before
            normalized = normalize_date_details(input_value, date_order=date_order)
            field.value = normalized.value
            field.normalization = {
                **field.normalization,
                **normalized.metadata(),
                "input_value": input_value,
                "context_source": "self_describing_year_first" if normalized.date_order == "YMD" else context_source,
            }
        else:
            field.value = normalize_value(key, before)
            if key == "height" and field.value is not None:
                height_input = (
                    field.normalization.get("input_value", before)
                    if field.normalization.get("value") == before
                    else before
                )
                field.normalization = {
                    **field.normalization,
                    "status": "normalized" if field.value != height_input else "unchanged",
                    "input_value": height_input,
                    "value": field.value,
                    "method": "field_specific_feet_inches" if field.value != height_input else "whitespace_only",
                }
        if field.value is None:
            field.status = "invalid" if before or previous_status == "invalid" else "missing"
        elif field.source == "user":
            field.status = "corrected"
        elif field.status in ("invalid", "missing", "corrected"):
            field.status = "needs_review"
        if key in DATE_FIELDS and field.value is None and (before or previous_status == "invalid"):
            checks.append(
                {
                    "field": key,
                    "code": "INVALID_DATE",
                    "status": "invalid",
                    "message": "Use a valid YYYY-MM-DD date or a numeric date with explicit document date-order context.",
                }
            )
            warnings.append(
                WarningItem(
                    code="INVALID_DATE", field=key, message="The date is invalid or ambiguous. Review the printed date."
                )
            )
        elif key in DATE_FIELDS and field.value:
            checks.append(
                {
                    "field": key,
                    "code": "VALID_DATE_FORMAT",
                    "status": "valid",
                    "type": "format",
                    "message": "The date is a valid calendar date under the documented date-order context.",
                }
            )
        if field.value and key == "zip_code" and not re.fullmatch(r"\d{5}(?:-\d{4})?", field.value):
            field.status = "invalid"
            warnings.append(WarningItem(code="INVALID_ZIP", field=key, message="Use a five-digit ZIP or ZIP+4."))
        if field.value and key == "state" and field.value not in STATES:
            field.status = "invalid"
            warnings.append(
                WarningItem(code="INVALID_ADDRESS_STATE", field=key, message="Review the address state code.")
            )
        if key in required_keys and field.value is None:
            warnings.append(
                WarningItem(
                    code="MISSING_" + key.upper(),
                    field=key,
                    message=key.replace("_", " ").capitalize() + " requires review.",
                )
            )
        if field.status == "needs_review" and field.value:
            warnings.append(
                WarningItem(
                    code="UNCERTAIN_FIELD",
                    field=key,
                    message=key.replace("_", " ").capitalize() + " needs manual review.",
                )
            )
    given = result.fields.get("given_names")
    if given and given.source == "ocr" and given.extraction_method == "full_name_family_boundary":
        mapping = given.normalization.get("name_components", {})
        stale = any(
            name_key(result.fields[key].value) != name_key(mapping.get(original))
            for key, original in (("full_name", "original_full_name"), ("last_name", "original_family_name"))
        )
        if stale:
            given.status = "needs_review"
            mapping["source_fields_changed"] = True
            warnings.append(
                WarningItem(
                    code="NAME_COMPONENTS_CHANGED",
                    field="given_names",
                    message="A source name was edited. Check the given names mapped from the original full name.",
                )
            )
    today = date.today()
    dates = {key: date.fromisoformat(result.fields[key].value) for key in DATE_FIELDS if result.fields[key].value}

    def invalidate(key, code, message):
        result.fields[key].status = "invalid"
        checks.append({"field": key, "code": code, "status": "invalid", "message": message})
        warnings.append(WarningItem(code=code, field=key, message=message))

    dob = dates.get("date_of_birth")
    if dob and (dob > today or (today - dob).days > 120 * 366):
        invalidate("date_of_birth", "IMPLAUSIBLE_DOB", "The birth date is outside the configured plausibility range.")
    issued, expires = dates.get("issue_date"), dates.get("expiration_date")
    if issued and issued > today:
        invalidate("issue_date", "FUTURE_ISSUE_DATE", "The issue date is in the future.")
    if issued and expires and issued >= expires:
        invalidate("expiration_date", "DATE_ORDER", "Expiration must be after issue date.")
    if dob and issued and dob >= issued:
        invalidate("issue_date", "DATE_ORDER", "Issue date must be after birth date.")
    if expires and expires < today:
        warnings.append(
            WarningItem(
                code="DOCUMENT_EXPIRED",
                field="expiration_date",
                message="The printed expiration date is in the past. This is not a DMV status check.",
            )
        )
    if result.issuing_jurisdiction.code is None and not unsupported:
        warnings.append(
            WarningItem(
                code="ISSUER_UNRESOLVED",
                message="The issuing jurisdiction could not be confidently identified from the header.",
            )
        )
    if unsupported:
        warnings.append(WarningItem(code="UNSUPPORTED_DOCUMENT_TYPE", message=scope["message"]))
    elif result.document_type == "UNKNOWN":
        warnings.append(
            WarningItem(
                code="UNRECOGNIZED_DOCUMENT",
                message="A US driver license front could not be established. Check the image and document type.",
            )
        )
    if not unsupported and not result.layout.get("verified", False):
        warnings.append(
            WarningItem(
                code="UNVALIDATED_LAYOUT",
                message="This layout has no authorized state-design benchmark. Review all extracted details.",
            )
        )
    result.warnings = warnings
    result.requires_review = (
        bool(warnings)
        or any(field.status == "invalid" for field in result.fields.values())
        or any(result.fields[k].status in ("missing", "invalid", "needs_review") for k in required_keys)
    )
    result.status = "needs_review" if result.requires_review else "completed"
    result.validation = {
        "document_authenticity_verified": False,
        "dmv_record_verified": False,
        "checks": checks,
        "critical_fields": list(required_keys),
        "date_context": {"date_order": date_order, "source": context_source},
    }
    return result


def apply_corrections(result, corrections):
    if any(key not in FIELD_NAMES and key != "issuing_jurisdiction" for key in corrections):
        raise ValueError("Unknown correction field")
    result = result.model_copy(deep=True)
    for key, value in corrections.items():
        if value is not None and len(value) > 200:
            raise ValueError("Correction value exceeds limit")
        if key == "issuing_jurisdiction":
            code = value.strip().upper() if value and value.strip() else None
            if code is not None and code not in STATES:
                raise ValueError("Unknown issuing jurisdiction")
            jurisdiction = result.issuing_jurisdiction
            if jurisdiction.source != "user":
                jurisdiction.original_code = jurisdiction.code
                jurisdiction.original_name = jurisdiction.name
                jurisdiction.original_confidence = jurisdiction.confidence
            jurisdiction.code = code
            jurisdiction.name = STATES[code] if code else None
            jurisdiction.confidence = None
            jurisdiction.source = "user"
            continue
        field = result.fields.setdefault(key, FieldResult())
        if field.source != "user":
            field.original_value = field.value
        field.value = value
        field.source = "user"
        field.status = "corrected" if value else "missing"
        field.normalization = {}
    return validate_result(result)
