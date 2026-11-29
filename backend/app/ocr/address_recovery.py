"""One bounded reread of observed address pixels when locality word breaks fail.

The original street and a nearby postal-looking OCR row define the ROI. A local
alternate recognizer must observe a complete typed locality with exactly the same
letters/digits as that row. No city list, issuer fill or synthetic characters are
used. Existing unrelated fields stay authoritative and every recovery needs review.
"""

import re
from copy import deepcopy

import cv2
import numpy as np
from app.classification.jurisdictions import STATES
from app.core.errors import ServiceError
from app.extraction.candidates import validate_candidate
from app.extraction.labels import match_labels
from app.extraction.tokens import build_tokens
from app.schemas.models import FieldResult
from app.services.document_reading import read_evidence
from app.services.model_consensus import merge_model_readings

LOCALITY_FIELDS = {"city", "state", "zip_code"}


def _characters(text):
    # Separator/whitespace differences may explain lost word breaks; identity
    # letters, accent marks and postal digits must agree with the first reading.
    return re.sub(r"[\s,]", "", text).casefold()


def _possible_joined_city_state(reading, row):
    """Recognize an ambiguous row for rereading, without assigning a state."""
    city, state, postal = (reading.fields[key] for key in ("city", "state", "zip_code"))
    if state.value or not all(
        field.value and field.source == "ocr" and field.extraction_method == "address_block" for field in (city, postal)
    ):
        return False
    match = re.fullmatch(r"(.+?)([A-Za-z]{2})\s+(\d{5}(?:-\d{4})?)", row.text.strip())
    return bool(
        match
        and match[2].upper() in STATES
        and match[3] == postal.value
        and set(row.evidence_ids) <= set(city.evidence_ids) & set(postal.evidence_ids)
        and _characters(city.value + postal.value) == _characters(row.text)
    )


def _proposal(prepared, reading):
    street = reading.fields.get("street_address")
    if (
        not street
        or not street.value
        or street.source != "ocr"
        or not validate_candidate("street_address", street.value)[0]
    ):
        return None
    missing = sum(not reading.fields[key].value for key in LOCALITY_FIELDS)
    if not missing:
        return None
    tokens, spans = build_tokens(reading.evidence)
    labels = match_labels(spans, reading.profile["labels"])
    foreign = {
        token.key
        for label in labels
        if label.field not in {"street_address", "address_line_2"}
        for token in label.anchor.tokens
    }
    street_tokens = [
        token
        for token in tokens
        if token.id in street.evidence_ids and _characters(street.raw_value or street.value) in _characters(token.text)
    ]
    if not street_tokens:
        return None
    # Use source pixel geometry. Deskewed association boxes are not crop coords.
    points = np.asarray([point for token in street_tokens for point in token.bbox], np.float64)
    left, top = points.min(axis=0)
    right, bottom = points.max(axis=0)
    height = max(bottom - top, 1)
    rows = []
    for span in spans:
        box = np.asarray([point for token in span.tokens for point in token.bbox])
        x1, y1 = box.min(axis=0)
        x2, y2 = box.max(axis=0)
        postal = re.search(r"([A-Za-z]{2})[\s,-]*(\d{5}(?:-\d{4})?)$", span.text)
        if (
            postal
            and postal[1].upper() in STATES
            and (missing >= 2 or _possible_joined_city_state(reading, span))
            and not any(token.key in foreign or token.vertical for token in span.tokens)
            and y1 >= bottom - 0.25 * height
            and y1 <= bottom + 4 * height
            and abs(x1 - left) <= 2 * height
            and x2 > left
        ):
            rows.append((y1, -len(span.text), span))
    if not rows:
        return None
    _, _, locality = min(rows, key=lambda item: item[:2])
    local_points = np.asarray([point for token in locality.tokens for point in token.bbox], np.float64)
    lx1, ly1 = local_points.min(axis=0)
    lx2, ly2 = local_points.max(axis=0)
    image_height, image_width = prepared.pixels.shape[:2]
    x1, y1 = max(0, int(min(left, lx1) - 0.6 * height)), max(0, int(top - 0.6 * height))
    x2, y2 = min(image_width, int(max(right, lx2) + 0.6 * height)), min(image_height, int(ly2 + 0.6 * height))
    if x2 - x1 < 20 or y2 - y1 < height:
        return None
    scale = min(3.0, max(1.5, 60 / height), 1800 / (x2 - x1))
    size = (max(2, round((x2 - x1) * scale)), max(2, round((y2 - y1) * scale)))
    quad = np.float32([[x1, y1], [x2 - 1, y1], [x2 - 1, y2 - 1], [x1, y2 - 1]])
    if prepared.original_pixels is not None:
        source_quad = cv2.perspectiveTransform(quad.reshape(1, 4, 2), prepared.inverse_transform)[0]
        source = prepared.original_pixels
    else:
        source_quad, source = quad, prepared.pixels
    destination = np.float32([[0, 0], [size[0] - 1, 0], [size[0] - 1, size[1] - 1], [0, size[1] - 1]])
    forward = cv2.getPerspectiveTransform(source_quad, destination)
    pixels = cv2.warpPerspective(source, forward, size, flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    to_processed = (
        np.linalg.inv(prepared.inverse_transform) @ np.linalg.inv(forward)
        if prepared.original_pixels is not None
        else np.linalg.inv(forward)
    )
    return pixels, to_processed, [[x1, y1], [x2, y1], [x2, y2], [x1, y2]], locality


def recover_address_locality(budget, prepared, reading, *, include_diagnostics=False):
    """Return (copied reading, value-free events), sharing the caller's budget."""
    if reading.kind != "US_DRIVER_LICENSE" or reading.unsupported or budget.remaining <= 0:
        return reading, []
    attempt = _proposal(prepared, reading)
    if attempt is None:
        return reading, []
    pixels, inverse, crop_box, original_row = attempt
    event = {
        "method": "address_region_alternate_reread",
        "accepted": False,
        "crop_bbox_processed": crop_box,
        "source_evidence_ids": original_row.evidence_ids,
        "recovered_fields": [],
    }
    try:
        reread = budget.recognize_alternative(pixels)
    except ServiceError:
        event["reason"] = "reread_failed_or_budget_reached"
        return reading, [event]
    if not reread:
        event["reason"] = "secondary_reading_unavailable"
        return reading, [event]
    mapped = []
    for index, item in enumerate(reread):
        box = np.asarray(item.bbox, np.float64)
        if (
            box.shape != (4, 2)
            or not np.isfinite(box).all()
            or np.any(box[:, 0] < -1)
            or np.any(box[:, 1] < -1)
            or np.any(box[:, 0] > pixels.shape[1] + 1)
            or np.any(box[:, 1] > pixels.shape[0] + 1)
        ):
            event["reason"] = "reread_outside_crop"
            return reading, [event]
        value = item.model_copy(deep=True)
        value.id = f"address-reread-{index}-{item.id}"
        value.bbox = (
            cv2.perspectiveTransform(box.astype(np.float32).reshape(1, 4, 2), inverse)[0].astype(float).tolist()
        )
        mapped.append(value)
    # Different readings of the same row must not become neighboring words in
    # one extraction pass. Keep the parent context outside the crop; the primary
    # reading/evidence stays intact and is reconciled separately below.
    crop_low, crop_high = np.min(crop_box, axis=0), np.max(crop_box, axis=0)
    context = []
    for item in reading.evidence:
        box = np.asarray(item.bbox, np.float64)
        center = box.mean(axis=0)
        if not np.all((center >= crop_low) & (center <= crop_high)):
            context.append(item.model_copy(deep=True))
    alternative = read_evidence(context + mapped, prepared.pixels, include_diagnostics)
    selected = {key: alternative.fields[key] for key in LOCALITY_FIELDS}
    new_ids = {item.id for item in mapped}
    if not all(
        value.value
        and value.extraction_method == "address_block"
        and (value.ocr_confidence or 0) >= 0.8
        and (value.association_confidence or 0) >= 0.8
        and set(value.evidence_ids) & new_ids
        for value in selected.values()
    ):
        event["reason"] = "no_complete_strong_reread_locality"
        return reading, [event]
    candidate_characters = _characters("".join(selected[key].value for key in ("city", "state", "zip_code")))
    if candidate_characters != _characters(original_row.text):
        event["reason"] = "locality_characters_disagree"
        return reading, [event]
    joined_city = _possible_joined_city_state(reading, original_row)
    resegmented_city = bool(
        joined_city
        and _characters(reading.fields["city"].value) == _characters(selected["city"].value + selected["state"].value)
        and reading.fields["zip_code"].value == selected["zip_code"].value
    )
    for key, current in reading.fields.items():
        if key not in LOCALITY_FIELDS | {"street_address"}:
            alternative.fields[key] = FieldResult()
        elif (
            key in LOCALITY_FIELDS
            and current.value
            and current.value != alternative.fields[key].value
            and not (key == "city" and resegmented_city)
        ):
            event["reason"] = "existing_locality_value_conflict"
            return reading, [event]
    settings = getattr(getattr(budget, "engine", None), "settings", None)
    primary_model = getattr(settings, "recognition_model", "primary_recognizer")
    alternate_model = getattr(settings, "alternative_recognition_model", "alternate_recognizer")
    primary = reading
    if resegmented_city:
        # Only the same observed postal row may be resegmented. The second
        # recognizer must actually read the word breaks and conserve all row
        # characters; an independently sourced city remains authoritative.
        primary = deepcopy(reading)
        primary.fields["city"] = FieldResult()
    result, consensus = merge_model_readings(
        primary, alternative, primary_model=primary_model, alternate_model=alternate_model
    )
    event["recognition_model"] = alternate_model
    recovered = [key for key in LOCALITY_FIELDS if not reading.fields[key].value and result.fields[key].value]
    if not all(result.fields[key].value for key in LOCALITY_FIELDS) or not recovered:
        event["reason"] = "reread_not_selected"
        return reading, [event]
    corrected = ["city"] if resegmented_city else []
    for key in recovered + corrected:
        field = result.fields[key]
        field.status = "needs_review"
        field.normalization["address_region_recovery"] = {
            "method": event["method"],
            "source_evidence_ids": original_row.evidence_ids,
            "original_locality_text": original_row.text,
            "crop_bbox_processed": crop_box,
            "characters_unchanged": True,
            "recognition_model": alternate_model,
        }
        if key in corrected:
            field.normalization["address_region_recovery"]["original_city_value"] = reading.fields["city"].value
        result.coverage[key] = {
            **result.coverage.get(key, {}),
            "label_detected": True,
            "candidate_count": 1,
            "valid_candidate_count": 1,
            "rejection_reasons": [],
        }
    carrier = result.fields.get("address_line_2")
    if (
        carrier
        and carrier.extraction_method == "unparsed_address_line"
        and _characters(carrier.value or carrier.raw_value or "") == candidate_characters
    ):
        result.fields["address_line_2"] = FieldResult()
        event["raw_locality_carrier_resolved"] = True
    event.update(
        accepted=True,
        reason="same_characters_with_observed_word_breaks",
        recovered_fields=sorted(recovered),
        resegmented_fields=corrected,
        consensus=consensus,
    )
    if result.trace is not None:
        result.trace["address_region_recovery"] = [event]
    return result, [event]
