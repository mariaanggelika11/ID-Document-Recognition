"""One bounded image reread for a missing date with an observed exact label.

A character offset inside a merged OCR box is only a crop hypothesis. Returned
source evidence always comes from the actual crop OCR quadrilaterals; a label
must be recognized again before its observed calendar date can be imported.
"""

from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import cv2
import numpy as np
from app.core.errors import ServiceError
from app.extraction.candidates import DATE_FIELDS
from app.extraction.labels import match_labels
from app.extraction.spatial import document_kind, extract_fields
from app.extraction.tokens import build_tokens, source_bbox
from app.ocr.attribute_recovery import _crop
from app.validation.dates import normalize_date_details


def _calendar(value):
    return normalize_date_details(value, date_order="MDY").value


def _label_box(label):
    """Raw processed-pixel crop hypothesis, independent of association deskew."""
    if len(label.anchor.tokens) != 1:
        return source_bbox(label.anchor), False
    token = label.anchor.tokens[0]
    offset = next(left for item, (left, _) in zip(label.span.tokens, label.span.offsets) if item.key == token.key)
    start, end = max(0, label.start - offset), min(len(token.text), label.end - offset)
    if not label.ambiguous_box or not 0 <= start < end <= len(token.text):
        return deepcopy(token.bbox), False
    polygon = np.asarray(token.bbox, np.float64)
    if polygon.shape != (4, 2) or not np.isfinite(polygon).all():
        return None, True
    # This proportional estimate is never treated as an observed glyph box.
    lo, hi = start / len(token.text), end / len(token.text)
    top, bottom = polygon[1] - polygon[0], polygon[2] - polygon[3]
    return [
        (polygon[0] + top * lo).tolist(),
        (polygon[0] + top * hi).tolist(),
        (polygon[3] + bottom * hi).tolist(),
        (polygon[3] + bottom * lo).tolist(),
    ], True


def _same_value(field, left, right):
    return _calendar(left) == _calendar(right) if field in DATE_FIELDS else left == right


def _nearby_primary_dates(anchor, evidence, fields, target):
    left, top, right, bottom = (
        np.asarray(anchor.bbox).min(axis=0).tolist() + np.asarray(anchor.bbox).max(axis=0).tolist()
    )
    height = max(bottom - top, 1)
    occupied = {key for name, value in fields.items() if name != target and value.value for key in value.evidence_ids}
    nearby = []
    for item in evidence:
        if item.id in occupied or (item.confidence or 0) < 0.8 or not _calendar(item.text):
            continue
        polygon = np.asarray(item.bbox, np.float64)
        if polygon.shape != (4, 2) or not np.isfinite(polygon).all():
            continue
        x1, y1 = polygon.min(axis=0)
        x2, y2 = polygon.max(axis=0)
        value_height = max(y2 - y1, 1)
        gap_height = max(height, min(value_height, height * 2))
        if (
            min(right, x2) - max(left, x1) > min(right - left, x2 - x1) * 0.3
            and -0.45 * min(height, value_height) <= y1 - bottom < 2.6 * gap_height
            and (y1 + y2) / 2 > (top + bottom) / 2 + min(height, value_height) * 0.3
        ):
            nearby.append(item)
    return nearby


def _expanded_date_crop(prepared, anchor, barriers, primary_date, target):
    attempt = _crop(prepared, anchor, barriers)
    if attempt is None or primary_date is None:
        return attempt
    old_pixels, _, box = attempt
    x1, y1 = box[0]
    x2, y2 = box[2]
    original_left = x1
    source = np.asarray(primary_date.bbox, np.float64)
    vx1, vy1 = source.min(axis=0)
    vx2, vy2 = source.max(axis=0)
    anchor_points = np.asarray(anchor.bbox)
    ax1, ay1 = anchor_points.min(axis=0)
    ax2, ay2 = anchor_points.max(axis=0)
    height = max(ay2 - ay1, 1)
    padding = max(2, int(np.ceil(height * 0.3)))
    image_height, image_width = prepared.pixels.shape[:2]
    x1, y1 = max(0, min(x1, int(np.floor(vx1)) - padding)), max(0, min(y1, int(np.floor(vy1)) - padding))
    x2, y2 = (
        min(image_width, max(x2, int(np.ceil(vx2)) + padding)),
        min(image_height, max(y2, int(np.ceil(vy2)) + padding)),
    )
    for barrier in barriers:
        if barrier.field == target:
            continue
        points = np.asarray(barrier.anchor.bbox)
        lx1, ly1 = points.min(axis=0)
        lx2, ly2 = points.max(axis=0)
        if min(ay2, ly2) - max(ay1, ly1) > min(height, ly2 - ly1) * 0.35:
            if lx1 >= ax2:
                x2 = min(x2, int(np.floor(lx1)))
            elif x1 < original_left and lx2 <= ax1:
                x1 = max(x1, int(np.ceil(lx2)))
        elif ly1 > ay2 and min(x2, lx2) > max(x1, lx1):
            y2 = min(y2, int(np.floor(ly1)))
    if not (x1 < vx1 and y1 < vy1 and x2 > vx2 and y2 > vy2):
        return None  # A full observed date cannot cross a neighboring label.
    scale = old_pixels.shape[0] / (box[2][1] - box[0][1])
    size = (round((x2 - x1) * scale), round((y2 - y1) * scale))
    if prepared.original_pixels is not None:
        quad = np.float32([[x1, y1], [x2 - 1, y1], [x2 - 1, y2 - 1], [x1, y2 - 1]])
        native_quad = cv2.perspectiveTransform(quad.reshape(1, 4, 2), prepared.inverse_transform)[0]
        width = max(
            2,
            round(max(np.linalg.norm(native_quad[1] - native_quad[0]), np.linalg.norm(native_quad[2] - native_quad[3])))
            + 1,
        )
        native_height = max(
            2,
            round(max(np.linalg.norm(native_quad[3] - native_quad[0]), np.linalg.norm(native_quad[2] - native_quad[1])))
            + 1,
        )
        destination = np.float32([[0, 0], [width - 1, 0], [width - 1, native_height - 1], [0, native_height - 1]])
        forward = cv2.getPerspectiveTransform(native_quad, destination)
        native = cv2.warpPerspective(
            prepared.original_pixels,
            forward,
            (width, native_height),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        pixels = cv2.resize(native, size, interpolation=cv2.INTER_CUBIC)
        sx, sy = size[0] / width, size[1] / native_height
        resize = np.array([[sx, 0, (sx - 1) / 2], [0, sy, (sy - 1) / 2], [0, 0, 1]], np.float64)
        inverse = np.linalg.inv(prepared.inverse_transform) @ np.linalg.inv(resize @ forward)
    else:
        pixels = cv2.resize(prepared.pixels[y1:y2, x1:x2], size, interpolation=cv2.INTER_CUBIC)
        forward = np.array(
            [[scale, 0, scale * (0.5 - x1) - 0.5], [0, scale, scale * (0.5 - y1) - 0.5], [0, 0, 1]], np.float64
        )
        inverse = np.linalg.inv(forward)
    return pixels, inverse, [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def _strong_candidate(trace, key, exact_labels):
    selected = trace.get("selected", {}).get(key)
    if not selected or not selected["accepted"] or (selected.get("ocr_confidence") or 0) < 0.8:
        return None
    if (selected.get("association_confidence") or 0) < 0.85 or selected.get("method") not in {
        "inline",
        "label_below",
        "label_right",
    }:
        return None
    if not _calendar(selected.get("raw_value")):
        return None
    source_labels = set(selected.get("label_evidence_ids", []))
    if not any(set(label.evidence_ids) <= source_labels for label in exact_labels):
        return None
    return selected


def recover_missing_labeled_dates(
    budget, prepared, evidence, fields, profile, *, document_type, max_attempts=1, reserve_calls=0
):
    if document_type != "US_DRIVER_LICENSE" or document_kind(evidence) != "US_DRIVER_LICENSE" or max_attempts <= 0:
        return evidence, []
    missing = {key for key in DATE_FIELDS if key in fields and not fields[key].value}
    if not missing or getattr(budget, "remaining", 1) <= reserve_calls:
        return evidence, []
    _, spans = build_tokens(deepcopy(evidence))
    labels = match_labels(spans, profile["labels"])
    proposals, barriers, seen = [], [], set()
    for label in labels:
        box, fragment = _label_box(label)
        if box is None or not np.isfinite(np.asarray(box)).all():
            continue
        anchor = SimpleNamespace(bbox=box)
        barriers.append(replace(label, anchor=anchor))
        if label.field not in missing or label.fuzzy or label.quality != 1 or label.weak:
            continue
        signature = (label.field, tuple(label.evidence_ids), tuple(round(n, 2) for point in box for n in point))
        if signature in seen:
            continue
        seen.add(signature)
        proposals.append((label, anchor, fragment))
    # The field order is policy, not a guess about the values: missing birth and
    # expiry are operationally critical; optional issue is considered afterward.
    priority = {"date_of_birth": 0, "expiration_date": 1, "issue_date": 2}
    proposals.sort(key=lambda item: (priority[item[0].field], not item[2]))
    events = []
    for label, anchor, fragment in proposals:
        if events or getattr(budget, "remaining", 1) <= reserve_calls:
            break  # One actual model call, even if max_attempts was set higher.
        primary_dates = _nearby_primary_dates(anchor, evidence, fields, label.field)
        if len(primary_dates) > 1:
            events.append(
                {
                    "field": label.field,
                    "method": "missing_labeled_date_crop",
                    "accepted": False,
                    "reason": "ambiguous_primary_date_readings",
                    "ocr_call_started": False,
                }
            )
            break
        primary_date = primary_dates[0] if primary_dates else None
        try:
            attempt = _expanded_date_crop(prepared, anchor, barriers, primary_date, label.field)
        except (ValueError, np.linalg.LinAlgError, cv2.error):
            continue
        if attempt is None:
            continue
        pixels, inverse, crop_box = attempt
        event = {
            "field": label.field,
            "method": "missing_labeled_date_crop",
            "accepted": False,
            "label_evidence_ids": label.evidence_ids,
            "label_fragment_hypothesis": fragment,
            "label_hypothesis_bbox_processed": deepcopy(anchor.bbox),
            "crop_bbox_processed": crop_box,
            "primary_date_evidence_id": primary_date.id if primary_date else None,
            "ocr_call_started": True,
        }
        events.append(event)
        try:
            reread = getattr(budget, "recognize_attribute", budget.recognize)(pixels)
        except ServiceError as error:
            event.update(reason="retry_failed", error_code=error.code)
            continue
        _, retry_spans = build_tokens(reread)
        exact = [
            found
            for found in match_labels(retry_spans, profile["labels"])
            if found.field == label.field and found.quality == 1 and not found.fuzzy and not found.ambiguous_box
        ]
        trace = {}
        candidate = extract_fields(reread, profile, trace=trace).get(label.field)
        selected = _strong_candidate(trace, label.field, exact)
        if not exact or not candidate or not candidate.value or not selected:
            event["reason"] = "no_strong_labeled_date_reading"
            continue
        if primary_date is not None and not _same_value(label.field, candidate.value, primary_date.text):
            event["reason"] = "conflicting_primary_date_reading"
            continue
        alternatives = {
            _calendar(item["raw_value"])
            for item in trace.get("candidates", [])
            if item["field"] == label.field
            and item["accepted"]
            and (item.get("ocr_confidence") or 0) >= 0.8
            and (item.get("association_confidence") or 0) >= 0.85
        }
        if len(alternatives - {None}) > 1:
            event["reason"] = "conflicting_crop_readings"
            continue
        value_ids = set(selected.get("evidence_ids", []))
        competing = [
            item
            for item in trace.get("candidates", [])
            if item["field"] in DATE_FIELDS - {label.field}
            and item["accepted"]
            and (item.get("association_confidence") or 0) >= 0.85
            and value_ids & set(item.get("evidence_ids", []))
        ]
        if competing:
            event["reason"] = "ambiguous_date_field_association"
            continue
        imported, source_ids = [], set(candidate.evidence_ids)
        existing_ids = {item.id for item in evidence}
        for item in reread:
            if item.id not in source_ids:
                continue
            polygon = np.asarray(item.bbox, np.float64)
            if (
                polygon.shape != (4, 2)
                or not np.isfinite(polygon).all()
                or any(x < -1 or y < -1 or x > pixels.shape[1] or y > pixels.shape[0] for x, y in polygon)
            ):
                event["reason"] = "reading_outside_crop"
                break
            mapped = cv2.perspectiveTransform(polygon.astype(np.float32).reshape(1, 4, 2), inverse)[0]
            if not np.isfinite(mapped).all() or any(
                x < -1 or y < -1 or x > prepared.pixels.shape[1] or y > prepared.pixels.shape[0] for x, y in mapped
            ):
                event["reason"] = "mapped_reading_outside_image"
                break
            recovered = item.model_copy(deep=True)
            stem = f"labeled-date-{label.field}-{len(events)}-{item.id}"
            recovered.id = stem
            suffix = 2
            while recovered.id in existing_ids:
                recovered.id = f"{stem}-{suffix}"
                suffix += 1
            existing_ids.add(recovered.id)
            recovered.bbox = mapped.astype(float).tolist()
            recovered.coordinate_space = "processed"
            recovered.processed_bbox = recovered.normalized_bbox = None
            recovered.line_id = recovered.region_id = recovered.reading_order = None
            imported.append(recovered)
        else:
            combined = extract_fields(deepcopy(evidence + imported), profile)
            target = combined.get(label.field)
            changed = [
                key
                for key, value in fields.items()
                if value.value and (not combined.get(key) or not _same_value(key, value.value, combined[key].value))
            ]
            if changed:
                event.update(reason="would_change_existing_fields", conflicting_fields=changed)
            elif not target or not _same_value(label.field, candidate.value, target.value):
                event["reason"] = "crop_not_supported_in_document_context"
            else:
                event.update(
                    accepted=True,
                    reason="strong_labeled_image_reading",
                    new_evidence_ids=[item.id for item in imported],
                )
                return evidence + imported, events
    return evidence, events
