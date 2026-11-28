"""Conservative reconciliation of two real OCR readings of the same pixels.

The primary recognizer remains authoritative for differing characters. Secondary
readings can recover missing labeled values or additional observed word breaks;
they never generate characters, split a name by convention, or verify identity.
"""

import re
from copy import deepcopy

import numpy as np
from app.classification.jurisdictions import STATES
from app.extraction.address_blocks import UNIT
from app.extraction.candidates import DATE_FIELDS, NAME_FIELDS, validate_candidate
from app.services.document_reading import DocumentReading
from app.validation.dates import normalize_date_details
from app.validation.name_values import same_name_characters

SUPPORTED_FIELDS = (
    NAME_FIELDS
    | DATE_FIELDS
    | {
        "license_number",
        "license_class",
        "sex",
        "height",
        "weight",
        "street_address",
        "address_line_2",
        "city",
        "state",
        "zip_code",
    }
)
LABEL_METHODS = {
    "inline",
    "label_below",
    "label_right",
    "numbered_name_block",
    "labeled_name_block",
    "full_name_family_boundary",
    "address_street_continuation",
}
ADDRESS_COMPONENTS = {"city", "state", "zip_code"}


def _evidence_bounds(item):
    polygon = np.asarray(item.bbox, dtype=np.float64)
    if polygon.shape != (4, 2) or not np.isfinite(polygon).all():
        return None
    minimum, maximum = polygon.min(axis=0), polygon.max(axis=0)
    return np.r_[minimum, maximum] if np.all(maximum > minimum) else None


def _bounds(field, evidence):
    if not field.evidence_ids or any(key not in evidence for key in field.evidence_ids):
        return None
    boxes = [_evidence_bounds(evidence[key]) for key in field.evidence_ids]
    if any(box is None for box in boxes):
        return None
    return np.r_[np.min(np.asarray(boxes)[:, :2], axis=0), np.max(np.asarray(boxes)[:, 2:], axis=0)]


def _overlap(first, second):
    if first is None or second is None:
        return 0.0
    intersection = np.maximum(np.minimum(first[2:], second[2:]) - np.maximum(first[:2], second[:2]), 0).prod()
    smaller = min((first[2:] - first[:2]).prod(), (second[2:] - second[:2]).prod())
    return float(intersection / max(smaller, 1))


def _supported(key, field, reading, by_id):
    if not field.value or field.status == "invalid" or (field.association_confidence or 0) < 0.75:
        return False
    labeled = field.extraction_method in LABEL_METHODS
    if (
        key in ADDRESS_COMPONENTS
        and field.extraction_method == "address_block"
        or key == "address_line_2"
        and field.extraction_method == "address_unit_line"
        and UNIT.fullmatch(field.raw_value or "")
    ):
        street = reading.fields.get("street_address")
        labeled = bool(street and street.value and validate_candidate("street_address", street.value)[0])
    if not labeled or not validate_candidate(key, field.value, method=field.extraction_method or "")[0]:
        return False
    if key == "city" and not all(char.isalpha() or char in " .'-’" for char in field.value):
        return False
    if key == "state" and field.value not in STATES:
        return False
    if key == "zip_code" and not re.fullmatch(r"\d{5}(?:-\d{4})?", field.value):
        return False
    return _bounds(field, by_id) is not None


def _word_breaks(value):
    boundaries, count = set(), 0
    for char in value.strip():
        if char.isspace():
            boundaries.add(count)
        else:
            count += 1
    return boundaries


def _same_value(key, first, second):
    if first == second:
        return True
    if key in DATE_FIELDS:
        normalized = normalize_date_details(first, date_order="MDY").value
        return normalized is not None and normalized == normalize_date_details(second, date_order="MDY").value
    return False


def merge_model_readings(
    primary: DocumentReading,
    alternate: DocumentReading,
    *,
    alternate_model="alternate_recognizer",
    primary_model="primary_recognizer",
) -> tuple[DocumentReading, list[dict]]:
    """Return (copied reading, value-free events); inputs remain unchanged.

    Both readings must refer to exactly the same pixel coordinate frame. The
    caller must not rerun extraction after merging; that would erase selection
    provenance. Calendar normalization can run afterward while retaining the
    ``model_consensus`` normalization entry.
    """
    result = deepcopy(primary)
    events = []

    def finish():
        if result.trace is not None:
            result.trace["model_consensus"] = {
                "primary_model": primary_model,
                "alternate_model": alternate_model,
                "events": deepcopy(events),
                "alternate_extraction": deepcopy(alternate.trace),
            }
        return result, events

    reason = None
    if primary.kind != "US_DRIVER_LICENSE" or alternate.kind != "US_DRIVER_LICENSE":
        reason = "document_type_disagreement"
    elif (
        primary.jurisdiction.code
        and alternate.jurisdiction.code
        and primary.jurisdiction.code != alternate.jurisdiction.code
    ):
        reason = "issuing_jurisdiction_conflict"
    elif {item.coordinate_space for item in primary.evidence} != {item.coordinate_space for item in alternate.evidence}:
        reason = "different_coordinate_frames"
    if reason:
        events.append({"field": None, "accepted": False, "reason": reason})
        for key, field in result.fields.items():
            if key in SUPPORTED_FIELDS and field.value and field.source != "user":
                field.status = "needs_review"
        return finish()

    original_by_id = {item.id: item for item in primary.evidence}
    alternate_by_id = {item.id: item for item in alternate.evidence}
    used_ids = set(original_by_id)
    imported = {}

    def import_evidence(field):
        ids = []
        for key in field.evidence_ids:
            if key not in imported:
                item = alternate_by_id[key].model_copy(deep=True)
                candidate = f"alt-{key}"
                suffix = 2
                while candidate in used_ids:
                    candidate = f"alt-{suffix}-{key}"
                    suffix += 1
                item.id = candidate
                used_ids.add(candidate)
                imported[key] = candidate
                result.evidence.append(item)
            ids.append(imported[key])
        return ids

    for key, secondary in alternate.fields.items():
        if key not in SUPPORTED_FIELDS or not secondary.value:
            continue
        current = result.fields.get(key)
        if current is None or current.source == "user":
            continue
        if not _supported(key, secondary, alternate, alternate_by_id):
            events.append({"field": key, "accepted": False, "reason": "unsupported_alternate_field"})
            continue
        if secondary.extraction_method == "full_name_family_boundary":
            primary_full, alternate_full = primary.fields.get("full_name"), alternate.fields.get("full_name")
            if (
                primary_full
                and primary_full.value
                and alternate_full
                and alternate_full.value
                and not same_name_characters(primary_full.value, alternate_full.value)
            ):
                events.append(
                    {"field": key, "accepted": False, "reason": "mapped_name_conflicts_with_primary_full_name"}
                )
                continue
        secondary_box = _bounds(secondary, alternate_by_id)
        if current.value and _overlap(_bounds(current, original_by_id), secondary_box) < 0.25:
            current.status = "needs_review"
            events.append({"field": key, "accepted": False, "reason": "different_field_regions"})
            continue
        if not current.value:
            # A field from the second model must overlap observed first-pass
            # text. This rules out importing a detached name from another card.
            matching_text = any(_overlap(_evidence_bounds(item), secondary_box) >= 0.25 for item in primary.evidence)
            if not matching_text:
                events.append({"field": key, "accepted": False, "reason": "no_primary_geometric_support"})
                continue
            if key in {"first_name", "middle_name"}:
                given = primary.fields.get("given_names")
                if given and given.value and _overlap(_bounds(given, original_by_id), secondary_box) >= 0.25:
                    events.append({"field": key, "accepted": False, "reason": "preserve_unsplit_given_names"})
                    continue

        original_value = current.value
        selected_alternate = not original_value
        status = "recovered_missing_labeled_field" if selected_alternate else "models_disagree"
        if original_value and _same_value(key, original_value, secondary.value):
            status = "agreement"
        elif original_value and "".join(original_value.split()) == "".join(secondary.value.split()):
            status = "whitespace_disagreement"
            selected_alternate = _word_breaks(original_value) < _word_breaks(secondary.value)

        alternate_ids = import_evidence(secondary)
        primary_ids = current.evidence_ids[:]
        if selected_alternate:
            selected = secondary.model_copy(deep=True)
            selected.evidence_ids = list(dict.fromkeys(primary_ids + alternate_ids))
            result.fields[key] = current = selected
        else:
            current.evidence_ids = list(dict.fromkeys(primary_ids + alternate_ids))
        if status != "agreement":
            current.status = "needs_review"
        current.normalization["model_consensus"] = {
            "status": status,
            "primary_model": primary_model,
            "alternate_model": alternate_model,
            "selected_model": alternate_model if selected_alternate else primary_model,
            "primary_value": original_value,
            "alternate_value": secondary.value,
            "alternate_raw_value": secondary.raw_value,
            "alternate_evidence_ids": alternate_ids,
            "scores_calibrated": False,
        }
        events.append(
            {
                "field": key,
                "accepted": selected_alternate or status == "agreement",
                "reason": status,
                "selected_model": alternate_model if selected_alternate else primary_model,
                "alternate_evidence_ids": alternate_ids,
            }
        )
    return finish()
