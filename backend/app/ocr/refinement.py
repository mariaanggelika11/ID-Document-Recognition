"""Bounded image-grounded rereading of weak, spatially labeled short attributes.

This does not translate character lookalikes. A replacement must be recognized
again from the same pixels, overlap the original token, and improve its OCR score.
"""

from copy import deepcopy
from math import ceil, floor

from app.core.errors import ServiceError
from app.extraction.candidates import validate_candidate

SHORT_ATTRIBUTES = {"sex", "license_class", "restrictions", "endorsements", "eye_color", "hair_color"}


def refine_short_attributes(engine, pixels, evidence, fields, *, max_attempts=2):
    by_id = {item.id: item for item in evidence}
    additions, events = [], []
    height, width = pixels.shape[:2]
    for key, field in fields.items():
        if len(events) >= max_attempts:
            break
        if (
            key not in SHORT_ATTRIBUTES
            or not field.raw_value
            or len(field.raw_value) > 4
            or field.ocr_confidence is None
            or field.ocr_confidence >= 0.5
            or (field.association_confidence or 0) < 0.85
            or field.extraction_method not in {"label_below", "label_right"}
        ):
            continue
        original = next(
            (
                by_id[item]
                for item in field.evidence_ids
                if item in by_id and by_id[item].text.strip() == field.raw_value
            ),
            None,
        )
        if original is None:
            continue
        xs, ys = zip(*original.bbox)
        left, top, right, bottom = min(xs), min(ys), max(xs), max(ys)
        margin = max(16, ceil((bottom - top) * 0.8))
        x1, y1 = max(0, floor(left) - margin), max(0, floor(top) - margin)
        x2, y2 = min(width, ceil(right) + margin), min(height, ceil(bottom) + margin)
        if x2 <= x1 or y2 <= y1:
            continue
        event = {
            "field": key,
            "method": "padded_attribute_crop",
            "original_evidence_id": original.id,
            "original_raw_value": original.text,
            "original_ocr_confidence": original.confidence,
            "crop_bbox_processed": [[x1, y1], [x2, y1], [x2, y2], [x1, y2]],
            "accepted": False,
        }
        events.append(event)
        try:
            candidates = engine.recognize(pixels[y1:y2, x1:x2])
        except ServiceError as error:
            event["reason"] = "retry_failed"
            event["error_code"] = error.code
            continue
        accepted = []
        for candidate in candidates:
            valid, _ = validate_candidate(key, candidate.text)
            if (
                not valid
                or len(candidate.text) > 4
                or candidate.confidence is None
                or candidate.confidence < max(0.85, field.ocr_confidence + 0.2)
            ):
                continue
            box = [[x + x1, y + y1] for x, y in candidate.bbox]
            cx = sum(point[0] for point in box) / len(box)
            cy = sum(point[1] for point in box) / len(box)
            tolerance = max(right - left, bottom - top) * 0.35
            if not left - tolerance <= cx <= right + tolerance or not top - tolerance <= cy <= bottom + tolerance:
                continue
            accepted.append((candidate, box))
        if not accepted:
            event["reason"] = "no_stronger_overlapping_image_reading"
            continue
        accepted.sort(key=lambda item: item[0].confidence, reverse=True)
        selected, box = accepted[0]
        if any(
            item[0].text.casefold() != selected.text.casefold() and selected.confidence - item[0].confidence < 0.1
            for item in accepted[1:]
        ):
            event["reason"] = "conflicting_crop_readings"
            continue
        retry = selected.model_copy(deep=True)
        retry.id = f"{original.id}-crop-{len(events)}"
        retry.bbox = deepcopy(box)
        additions.append(retry)
        event.update(
            {
                "accepted": True,
                "reason": "stronger_overlapping_image_reading",
                "new_evidence_id": retry.id,
                "new_raw_value": retry.text,
                "new_ocr_confidence": retry.confidence,
            }
        )
    return evidence + additions, events
