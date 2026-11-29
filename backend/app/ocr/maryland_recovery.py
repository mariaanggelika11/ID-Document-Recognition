"""One native-pixel Maryland data-region reread before whole-image retries.

The region comes from observed labeled anchors, not a fixed card template.
Only freshly observed labels/values can fill missing fields; primary values
remain authoritative. Names and date order are never inferred from row order.
"""

from copy import deepcopy
from math import ceil, floor
from statistics import median

import cv2
import numpy as np
from app.core.errors import ServiceError
from app.extraction.candidates import DATE_FIELDS, validate_candidate
from app.services.document_reading import read_evidence
from app.services.maryland_context import supported_upright_maryland
from app.validation.critical import critical_slot_count
from app.validation.dates import normalize_date_details

TARGET_FIELDS = {
    "license_number",
    "given_names",
    "first_name",
    "last_name",
    "full_name",
    "date_of_birth",
    "expiration_date",
    "issue_date",
    "sex",
    "license_class",
    "street_address",
    "address_line_2",
    "city",
    "state",
    "zip_code",
}
LABELED_METHODS = {
    "inline",
    "label_below",
    "label_right",
    "labeled_name_block",
    "numbered_name_block",
    "address_block",
    "address_unit_line",
    "maryland_row_fallback",
}


def _bounds(item):
    points = np.asarray(item.bbox, np.float64)
    return np.r_[points.min(axis=0), points.max(axis=0)]


def maryland_data_region(prepared, reading):
    """Return (pixels, crop-to-processed transform, processed region), or None."""
    by_id = {item.id: item for item in reading.evidence}
    anchor_ids = {
        key
        for name in ("license_number", "street_address")
        if (value := reading.fields.get(name)) and value.value
        for key in value.evidence_ids
    }
    anchors = [by_id[key] for key in anchor_ids if key in by_id]
    if not anchors:
        return None
    boxes = [_bounds(item) for item in anchors]
    left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
    body = [_bounds(item) for item in reading.evidence]
    body = [box for box in body if (box[0] + box[2]) / 2 >= left and (box[1] + box[3]) / 2 >= top]
    if not body:
        return None
    padding = max(2, median(box[3] - box[1] for box in boxes))
    height, width = prepared.pixels.shape[:2]
    x1, y1 = max(0, floor(left - padding * 0.5)), max(0, floor(top - padding * 1.5))
    x2 = min(width, ceil(max(box[2] for box in body) + padding))
    y2 = min(height, ceil(max(box[3] for box in body) + padding))
    if x2 - x1 < 2 or y2 - y1 < 2:
        return None
    scale = min(3.0, 1500 / max(x2 - x1, y2 - y1))
    size = (max(2, round((x2 - x1) * scale)), max(2, round((y2 - y1) * scale)))
    region = [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]
    if prepared.original_pixels is None or np.allclose(prepared.inverse_transform, np.eye(3)):
        # A plain scan needs no perspective interpolation. Resize with OpenCV's
        # pixel-center convention so tiny label strokes are not warped twice.
        source = prepared.original_pixels if prepared.original_pixels is not None else prepared.pixels
        pixels = cv2.resize(source[y1:y2, x1:x2], size, interpolation=cv2.INTER_CUBIC)
        sx, sy = size[0] / (x2 - x1), size[1] / (y2 - y1)
        inverse = np.array(
            [[1 / sx, 0, x1 + (1 / sx - 1) / 2], [0, 1 / sy, y1 + (1 / sy - 1) / 2], [0, 0, 1]],
            np.float64,
        )
        return pixels, inverse, region
    quad = np.float32([[x1, y1], [x2 - 1, y1], [x2 - 1, y2 - 1], [x1, y2 - 1]])
    original = prepared.original_pixels
    to_processed = np.eye(3)
    if original is not None:
        quad = cv2.perspectiveTransform(quad.reshape(1, 4, 2), prepared.inverse_transform)[0]
        to_processed = np.linalg.inv(prepared.inverse_transform)
    else:
        original = prepared.pixels
    destination = np.float32([[0, 0], [size[0] - 1, 0], [size[0] - 1, size[1] - 1], [0, size[1] - 1]])
    forward = cv2.getPerspectiveTransform(quad, destination)
    pixels = cv2.warpPerspective(original, forward, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return pixels, to_processed @ np.linalg.inv(forward), region


def _mapped_evidence(items, inverse, region, reading):
    existing_ids = {item.id for item in reading.evidence}
    minimum, maximum = np.asarray(region).min(axis=0), np.asarray(region).max(axis=0)
    mapped = []
    for index, item in enumerate(items):
        polygon = np.asarray(item.bbox, np.float64)
        if (
            polygon.shape != (4, 2)
            or not np.isfinite(polygon).all()
            or np.any(np.ptp(polygon, axis=0) <= 0)
            or abs(cv2.contourArea(polygon.astype(np.float32))) < 0.25
        ):
            continue
        polygon = cv2.perspectiveTransform(polygon.astype(np.float32).reshape(1, 4, 2), inverse)[0]
        if (
            not np.isfinite(polygon).all()
            or np.any(np.ptp(polygon, axis=0) <= 0)
            or abs(cv2.contourArea(polygon)) < 0.25
            or np.any(polygon.min(axis=0) < minimum - 1)
            or np.any(polygon.max(axis=0) > maximum + 1)
        ):
            continue
        value = item.model_copy(deep=True)
        identity = f"md-row-{index}"
        while identity in existing_ids:
            identity = "reread-" + identity
        value.id = identity
        existing_ids.add(identity)
        value.bbox = polygon.astype(float).tolist()
        mapped.append(value)
    return mapped


def _trusted_street(reading):
    street = reading.fields.get("street_address")
    by_id = {item.id: item for item in reading.evidence}
    return bool(
        street
        and street.value
        and street.source == "ocr"
        and street.extraction_method
        in {"inline", "label_below", "label_right", "address_street_continuation", "maryland_row_fallback"}
        and (street.association_confidence or 0) >= 0.8
        and street.evidence_ids
        and all(key in by_id and (by_id[key].confidence or 0) >= 0.8 for key in street.evidence_ids)
        and validate_candidate("street_address", street.value)[0]
    )


def _supported_missing_field(key, field, candidate, new_by_id, *, trusted_street):
    labels = set(candidate.get("label_evidence_ids", [])) & new_by_id.keys() if candidate else set()
    # Recognition scores for one glyph are noisy. A typed designation may be
    # retained for review only with an exact, independently strong Sex label
    # and a tight spatial association. Names and dates keep the higher floor.
    strong_short_sex = (
        key == "sex"
        and field.value
        and field.value.upper() in {"M", "F", "X", "U"}
        and candidate
        and candidate.get("label_match_score") == 1
        and (field.association_confidence or 0) >= 0.9
        and labels
        and all((new_by_id[label].confidence or 0) >= 0.95 for label in labels)
    )
    if (
        not field.value
        or field.status == "invalid"
        or field.source != "ocr"
        or (field.ocr_confidence or 0) < (0.7 if strong_short_sex else 0.8)
        or (field.association_confidence or 0) < 0.8
        or field.extraction_method not in LABELED_METHODS
        or not candidate
        or candidate.get("label_match_score", 0) < 0.9
        or not set(field.evidence_ids) & new_by_id.keys()
    ):
        return False
    if key in {"city", "state", "zip_code", "address_line_2"}:
        if not trusted_street:
            return False
    else:
        if not labels or any((new_by_id[label].confidence or 0) < 0.8 for label in labels):
            return False
    return validate_candidate(key, field.value, method=field.extraction_method or "")[0]


def _same_value(key, first, second):
    if key in DATE_FIELDS:
        left = normalize_date_details(first, date_order="MDY").value
        return left is not None and left == normalize_date_details(second, date_order="MDY").value
    return " ".join(first.casefold().split()) == " ".join(second.casefold().split())


def recover_maryland_rows(reader, prepared, initial, *, include_diagnostics=False):
    """Spend at most one shared-budget call to recover missing labeled rows."""
    details = {"attempted": 0, "selected": False, "recovered_fields": [], "conflicting_fields": []}
    if not supported_upright_maryland(initial) or critical_slot_count(initial.fields) == 5 or reader.remaining <= 0:
        return initial, details
    proposal = maryland_data_region(prepared, initial)
    if proposal is None:
        return initial, details
    pixels, inverse, region = proposal
    # Red labels lose contrast in ordinary luminance grayscale. The green
    # channel keeps their observed strokes dark while preserving black text;
    # this changes neither geometry nor the source image shown to the user.
    if pixels.ndim == 3:
        pixels = cv2.cvtColor(pixels[:, :, 1], cv2.COLOR_GRAY2BGR)
    details.update(
        attempted=1,
        method="native_pixel_labeled_data_region",
        crop_bbox_processed=region,
        appearance="green_channel_label_contrast",
    )
    try:
        items = reader.recognize_attribute(pixels)
    except ServiceError as error:
        details.update(reason="reread_failed", error_code=error.code)
        return initial, details
    mapped = _mapped_evidence(items, inverse, region, initial)
    if not mapped:
        details["reason"] = "no_observed_region_text"
        return initial, details
    # Reattach actual reread quadrilaterals to the observed full-card header.
    # The crop itself has no manufactured Maryland/title/name tokens.
    candidate = read_evidence(deepcopy(initial.evidence) + mapped, prepared.pixels, True)
    if (
        candidate.unsupported
        or candidate.kind != initial.kind
        or candidate.jurisdiction.code not in {None, initial.jurisdiction.code}
    ):
        details["reason"] = "reread_document_scope_disagreement"
        return initial, details
    new_by_id = {item.id: item for item in mapped}
    trusted_street = _trusted_street(initial) or _trusted_street(candidate)
    recovered = []
    conflicts = []
    for key in TARGET_FIELDS:
        previous = initial.fields.get(key)
        field = candidate.fields.get(key)
        if previous is None or field is None:
            continue
        selected = candidate.trace.get("selected", {}).get(key)
        if _supported_missing_field(key, field, selected, new_by_id, trusted_street=trusted_street):
            if not previous.value:
                recovered.append(key)
            elif not _same_value(key, previous.value, field.value):
                conflicts.append(key)
    if not recovered and not conflicts:
        details["reason"] = "no_strong_missing_labeled_values"
        return initial, details
    result = deepcopy(initial)
    result.evidence = candidate.evidence
    for key in recovered:
        field = candidate.fields[key].model_copy(deep=True)
        field.status = "needs_review"
        field.normalization["maryland_row_recovery"] = {"method": details["method"], "characters_inferred": False}
        result.fields[key] = field
        result.coverage[key] = deepcopy(candidate.coverage.get(key, {}))
    for key in conflicts:
        field = result.fields[key]
        field.status = "needs_review"
        field.normalization["maryland_row_conflict"] = {
            "primary_value": field.value,
            "reread_value": candidate.fields[key].value,
            "reread_evidence_ids": candidate.fields[key].evidence_ids[:],
            "characters_inferred": False,
        }
    if include_diagnostics:
        result.trace = deepcopy(initial.trace) if initial.trace is not None else {"selected": {}, "candidates": []}
        for key in recovered:
            result.trace.setdefault("selected", {})[key] = deepcopy(candidate.trace["selected"][key])
        result.trace["maryland_row_reread"] = candidate.trace
    details.update(selected=bool(recovered), recovered_fields=sorted(recovered), conflicting_fields=sorted(conflicts))
    return result, details
