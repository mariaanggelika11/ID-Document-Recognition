"""Retain missing labeled details already read from the same source photograph.

Every imported token is transformed into the final processed frame. This adds no
OCR calls and never overrides a populated field or a user's cleared correction.
"""

import re
from copy import deepcopy

import cv2
import numpy as np
from app.classification.jurisdictions import STATES
from app.extraction.address_blocks import UNIT
from app.extraction.candidates import DATE_FIELDS, NAME_FIELDS, validate_candidate
from app.services.document_reading import DocumentReading
from app.validation.name_values import same_name_characters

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
RETAINABLE_FIELDS = (
    NAME_FIELDS
    | DATE_FIELDS
    | {
        "license_number",
        "license_class",
        "sex",
        "height",
        "weight",
        "eye_color",
        "hair_color",
        "street_address",
        "address_line_2",
        "city",
        "state",
        "zip_code",
        "restrictions",
        "endorsements",
        "document_discriminator",
    }
)


def _compact(value):
    return "".join((value or "").split()).casefold()


def _matrix(value):
    try:
        matrix = np.asarray(value, np.float64)
        if matrix.shape == (3, 3) and np.isfinite(matrix).all() and abs(np.linalg.det(matrix)) > 1e-12:
            return matrix
    except (TypeError, ValueError):
        pass
    return None


def _typed(key, value):
    if not value or not validate_candidate(key, value)[0]:
        return False
    if key == "state":
        return value in STATES
    if key == "zip_code":
        return bool(re.fullmatch(r"\d{5}(?:-\d{4})?", value))
    if key == "city":
        return all(char.isalpha() or char in " .'-’" for char in value)
    return True


def _context_error(current, prior):
    if current.kind != "US_DRIVER_LICENSE" or prior.kind != "US_DRIVER_LICENSE":
        return "document_type_not_established"
    if current.jurisdiction.code and prior.jurisdiction.code and current.jurisdiction.code != prior.jurisdiction.code:
        return "issuing_jurisdiction_conflict"
    current_number = current.fields.get("license_number")
    prior_number = prior.fields.get("license_number")
    if current_number and prior_number and current_number.value and prior_number.value:
        if _compact(current_number.value) != _compact(prior_number.value):
            return "license_number_conflict"
    return None


def _box(item):
    try:
        points = np.asarray(item.bbox, np.float64)
    except (TypeError, ValueError):
        return None
    if points.shape != (4, 2) or not np.isfinite(points).all():
        return None
    if np.any(np.ptp(points, axis=0) <= 0) or abs(cv2.contourArea(points.astype(np.float32))) < 0.25:
        return None
    return points


def _overlap(first, second):
    first, second = np.asarray(first), np.asarray(second)
    low, high = np.maximum(first.min(axis=0), second.min(axis=0)), np.minimum(first.max(axis=0), second.max(axis=0))
    intersection = np.maximum(high - low, 0).prod()
    smaller = min(np.ptp(first, axis=0).prod(), np.ptp(second, axis=0).prod())
    return float(intersection / max(smaller, 1))


def _labeled_support(key, field, prior, by_id):
    if (
        field.source != "ocr"
        or field.status in {"missing", "invalid"}
        or not _typed(key, field.value)
        or not field.raw_value
        or not _typed(key, field.raw_value)
        or (field.ocr_confidence or 0) < 0.8
        or (field.association_confidence or 0) < 0.7
        or not field.evidence_ids
        or any(token_id not in by_id for token_id in field.evidence_ids)
    ):
        return False
    recognized = "".join(_compact(by_id[token_id].text) for token_id in field.evidence_ids)
    if _compact(field.raw_value) not in recognized:
        return False
    if field.extraction_method in LABEL_METHODS:
        return True
    if (
        key in ADDRESS_COMPONENTS
        and field.extraction_method == "address_block"
        or key == "address_line_2"
        and field.extraction_method == "address_unit_line"
        and UNIT.fullmatch(field.raw_value)
    ):
        street = prior.fields.get("street_address")
        return bool(
            street
            and street.value
            and _typed("street_address", street.value)
            and street.evidence_ids
            and all(token_id in by_id for token_id in street.evidence_ids)
        )
    return False


def _value_tokens(field, evidence):
    raw = _compact(field.raw_value or field.value)
    matches = [item.id for item in evidence if (text := _compact(item.text)) and (raw in text or text in raw)]
    return matches or [item.id for item in evidence]


def retain_prior_readings(
    current: DocumentReading,
    current_inverse,
    current_size,
    history: list[tuple[DocumentReading, np.ndarray]],
) -> tuple[DocumentReading, list[dict]]:
    """Fill absent fields from earlier in-bounds OCR evidence; return safe events.

    Inverse matrices map each reading to the same EXIF-oriented upload. All
    supplied readings must still use processed coordinates. The caller performs
    final validation and original-coordinate serialization after this function.
    """
    result = deepcopy(current)
    events, imported_tokens = [], []
    inverse = _matrix(current_inverse)
    try:
        width, height = (int(value) for value in current_size)
    except (TypeError, ValueError, OverflowError):
        width, height = 0, 0
    if inverse is None or min(width, height) <= 0:
        return result, [{"field": None, "accepted": False, "reason": "invalid_final_coordinate_frame"}]
    if any(item.coordinate_space != "processed" for item in current.evidence):
        return result, [{"field": None, "accepted": False, "reason": "final_coordinates_already_mapped"}]
    original_to_current = np.linalg.inv(inverse)
    current_boxes = [(item, _box(item)) for item in current.evidence]
    current_boxes = [(item, box) for item, box in current_boxes if box is not None]
    candidates = {}
    for index, (prior, prior_inverse) in enumerate(history):
        reason = _context_error(current, prior)
        matrix = _matrix(prior_inverse)
        if reason or matrix is None or any(item.coordinate_space != "processed" for item in prior.evidence):
            events.append(
                {
                    "field": None,
                    "accepted": False,
                    "history_index": index,
                    "reason": reason or "invalid_prior_coordinate_frame",
                }
            )
            continue
        transform = original_to_current @ matrix
        by_id = {item.id: item for item in prior.evidence}
        for key, field in prior.fields.items():
            present = current.fields.get(key)
            if (
                key not in RETAINABLE_FIELDS
                or present is None
                or present.source == "user"
                or present.value
                or present.raw_value
            ):
                continue
            event = {"field": key, "history_index": index, "accepted": False}
            if field.extraction_method == "full_name_family_boundary":
                full, prior_full = current.fields.get("full_name"), prior.fields.get("full_name")
                if (
                    full
                    and full.value
                    and prior_full
                    and prior_full.value
                    and not same_name_characters(full.value, prior_full.value)
                ):
                    events.append(event | {"reason": "mapped_name_conflicts_with_current_full_name"})
                    continue
            if not _labeled_support(key, field, prior, by_id):
                if field.value:
                    events.append(event | {"reason": "unsupported_prior_field"})
                continue
            mapped, rejected = {}, None
            for token_id in field.evidence_ids:
                item = by_id[token_id]
                points = _box(item)
                if points is None:
                    rejected = "invalid_prior_evidence_geometry"
                    break
                points = cv2.perspectiveTransform(points.astype(np.float32).reshape(1, 4, 2), transform)[0]
                if not np.isfinite(points).all() or abs(cv2.contourArea(points)) < 0.25:
                    rejected = "invalid_transformed_geometry"
                    break
                if (
                    points[:, 0].min() < -2
                    or points[:, 1].min() < -2
                    or points[:, 0].max() > width + 2
                    or points[:, 1].max() > height + 2
                ):
                    rejected = "prior_evidence_outside_final_region"
                    break
                points[:, 0] = np.clip(points[:, 0], 0, width)
                points[:, 1] = np.clip(points[:, 1], 0, height)
                mapped[token_id] = points.astype(float).tolist()
            if rejected:
                events.append(event | {"reason": rejected})
                continue
            value_ids = _value_tokens(field, [by_id[token_id] for token_id in field.evidence_ids])
            mapped_value_boxes = [mapped[token_id] for token_id in value_ids]
            corroborated = any(
                _overlap(box, value_box) >= 0.2 for _, box in current_boxes for value_box in mapped_value_boxes
            )
            # Do not reinterpret an already populated given/full-name region as
            # new name components just because an earlier parser split it.
            representations = ["full_name"] if key in NAME_FIELDS - {"full_name", "name_suffix"} else []
            if key in {"first_name", "middle_name"}:
                representations.append("given_names")
            if key == "given_names":
                representations.append("first_name")
            overlaps_name = False
            current_by_id = {item.id: item for item in current.evidence}
            for representation in representations:
                other = current.fields.get(representation)
                if other and other.value:
                    other_boxes = [
                        _box(current_by_id[token_id]) for token_id in other.evidence_ids if token_id in current_by_id
                    ]
                    overlaps_name |= any(
                        _overlap(box, value_box) >= 0.2
                        for box in other_boxes
                        if box is not None
                        for value_box in mapped_value_boxes
                    )
            if overlaps_name:
                events.append(event | {"reason": "preserve_current_name_representation"})
                continue
            candidates.setdefault(key, []).append(
                (
                    corroborated,
                    field.ocr_confidence * field.association_confidence,
                    index,
                    field,
                    prior,
                    mapped,
                    transform,
                )
            )
    used_ids = {item.id for item in result.evidence}
    imported = {}
    for key, choices in candidates.items():
        if len({_compact(choice[3].raw_value) for choice in choices}) > 1:
            events.append({"field": key, "accepted": False, "reason": "conflicting_prior_readings"})
            continue
        corroborated, _score, index, field, prior, mapped, transform = max(choices, key=lambda choice: choice[:3])
        by_id = {item.id: item for item in prior.evidence}
        evidence_ids = []
        for old_id in field.evidence_ids:
            cache_key = (index, old_id)
            if cache_key not in imported:
                item = by_id[old_id].model_copy(deep=True)
                item.bbox = deepcopy(mapped[old_id])
                item.processed_bbox = item.normalized_bbox = None
                item.line_id = item.region_id = None
                item.reading_order = None
                candidate = f"prior-{index}-{old_id}"
                suffix = 2
                while candidate in used_ids:
                    candidate = f"prior-{index}-{suffix}-{old_id}"
                    suffix += 1
                item.id = candidate
                used_ids.add(candidate)
                imported[cache_key] = candidate
                result.evidence.append(item)
                imported_tokens.append(
                    {
                        "id": item.id,
                        "text": item.text,
                        "bbox": deepcopy(item.bbox),
                        "coordinate_space": "processed_document",
                    }
                )
            evidence_ids.append(imported[cache_key])
        retained = field.model_copy(deep=True)
        # Reuse only the actually recognized source string. Final validation
        # applies documented date/measurement normalization in the new result.
        retained.value = retained.raw_value
        retained.status = "needs_review"
        retained.confidence = None
        retained.evidence_ids = evidence_ids
        retained.bounding_boxes = []
        retained.normalization["prior_image_reading"] = {
            "history_index": index,
            "original_evidence_ids": field.evidence_ids[:],
            "imported_evidence_ids": evidence_ids[:],
            "prior_to_current": transform.tolist(),
            "original_extraction_method": field.extraction_method,
            "current_region_corroborated": corroborated,
            "scores_calibrated": False,
        }
        result.fields[key] = retained
        facts = deepcopy(prior.coverage.get(key, {}))
        facts["retained_from_prior_image_reading"] = True
        result.coverage[key] = facts
        events.append(
            {
                "field": key,
                "accepted": True,
                "history_index": index,
                "reason": "retained_prior_labeled_reading",
                "evidence_ids": evidence_ids,
                "current_region_corroborated": corroborated,
            }
        )
    if result.trace is not None:
        result.trace["prior_image_readings"] = {"events": deepcopy(events), "mapped_tokens": imported_tokens}
    return result, events
