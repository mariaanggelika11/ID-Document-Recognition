"""Recover a missing printed sex designation from a visible label hypothesis.

A small OCR label one edit from SEX only proposes a local reread. Recovery must
observe the exact label again plus a strong, spatially associated typed value.
No portrait, name, expected value, issuer template or fixed card coordinates is
used. Absent/ambiguous readings remain absent.
"""

import re
from copy import deepcopy
from difflib import SequenceMatcher

import cv2
import numpy as np
from app.core.errors import ServiceError
from app.extraction.labels import match_labels
from app.extraction.spatial import extract_fields
from app.extraction.tokens import bounds, build_tokens


def _label_hypothesis(text):
    text = re.sub(r"^\s*\d{1,2}[.)\s]*", "", text).strip().upper()
    return text in {"SEX", "SE"} or len(text) == 3 and SequenceMatcher(None, text, "SEX").ratio() >= 2 / 3


def _crop(prepared, token, labels):
    left, top, right, bottom = bounds(token)
    height = max(bottom - top, 1)
    image_height, image_width = prepared.pixels.shape[:2]
    x1, y1 = max(0, round(left - height * 0.55)), max(0, round(top - height * 0.55))
    x2, y2 = min(image_width, round(right + height * 0.55)), min(image_height, round(bottom + height * 1.1))
    for label in labels:
        lx1, ly1, lx2, ly2 = bounds(label.anchor)
        overlap = min(bottom, ly2) - max(top, ly1)
        if overlap > min(height, ly2 - ly1) * 0.35 and lx1 >= right:
            x2 = min(x2, round(lx1))  # Do not include the neighboring attribute column.
        elif ly1 > bottom and min(x2, lx2) > max(x1, lx1):
            y2 = min(y2, round(ly1))
    if x2 - x1 < 10 or y2 - y1 < height * 1.3:
        return None
    scale = float(min(4, max(2, round(64 / height))))
    size = (round((x2 - x1) * scale), round((y2 - y1) * scale))
    if prepared.original_pixels is not None:
        quad = np.float32([[x1, y1], [x2 - 1, y1], [x2 - 1, y2 - 1], [x1, y2 - 1]])
        native_quad = cv2.perspectiveTransform(quad.reshape(1, 4, 2), prepared.inverse_transform)[0]
        native_width = max(
            2,
            round(max(np.linalg.norm(native_quad[1] - native_quad[0]), np.linalg.norm(native_quad[2] - native_quad[3])))
            + 1,
        )
        native_height = max(
            2,
            round(max(np.linalg.norm(native_quad[3] - native_quad[0]), np.linalg.norm(native_quad[2] - native_quad[1])))
            + 1,
        )
        destination = np.float32(
            [[0, 0], [native_width - 1, 0], [native_width - 1, native_height - 1], [0, native_height - 1]]
        )
        native_forward = cv2.getPerspectiveTransform(native_quad, destination)
        # Rectify at native size first, then resize with edge replication. A
        # single large warp mixes pixels from outside a tiny crop into its edge
        # and can turn a one-letter stroke into another character.
        native = cv2.warpPerspective(
            prepared.original_pixels,
            native_forward,
            (native_width, native_height),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        pixels = cv2.resize(native, size, interpolation=cv2.INTER_CUBIC)
        sx, sy = size[0] / native_width, size[1] / native_height
        resize = np.array([[sx, 0, (sx - 1) / 2], [0, sy, (sy - 1) / 2], [0, 0, 1]], np.float64)
        inverse = np.linalg.inv(prepared.inverse_transform) @ np.linalg.inv(resize @ native_forward)
    else:
        pixels = cv2.resize(prepared.pixels[y1:y2, x1:x2], size, interpolation=cv2.INTER_CUBIC)
        forward = np.array(
            [[scale, 0, scale * (0.5 - x1) - 0.5], [0, scale, scale * (0.5 - y1) - 0.5], [0, 0, 1]], np.float64
        )
        inverse = np.linalg.inv(forward)
    return pixels, inverse, [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]


def recover_missing_attributes(
    engine, prepared, evidence, fields, profile, *, document_type, max_attempts=2, reserve_calls=0
):
    field = fields.get("sex")
    if document_type != "US_DRIVER_LICENSE" or field is None or field.value:
        return evidence, []
    tokens, spans = build_tokens(evidence)
    labels = match_labels(spans, profile["labels"])
    other_labels = {token.key for label in labels if label.field != "sex" for token in label.anchor.tokens}
    occupied_ids = {
        key for name, value in fields.items() if name != "sex" and value.value for key in value.evidence_ids
    }
    hypotheses = [
        token
        for token in tokens
        if token.key not in other_labels
        and token.id not in occupied_ids
        and not token.vertical
        and _label_hypothesis(token.text)
    ]
    additions, events = [], []
    for token in hypotheses:
        if len(events) >= max_attempts or getattr(engine, "remaining", max_attempts) <= reserve_calls:
            break
        attempt = _crop(prepared, token, labels)
        if attempt is None:
            continue
        pixels, inverse, crop_box = attempt
        event = {
            "field": "sex",
            "method": "missing_attribute_label_crop",
            "label_evidence_id": token.id,
            "crop_bbox_processed": crop_box,
            "accepted": False,
        }
        events.append(event)
        try:
            reread = getattr(engine, "recognize_attribute", engine.recognize)(pixels)
        except ServiceError:
            event["reason"] = "retry_failed"
            continue
        _, retry_spans = build_tokens(reread)
        exact = [
            label
            for label in match_labels(retry_spans, profile["labels"])
            if label.field == "sex" and label.quality == 1 and not label.fuzzy
        ]
        retry_trace = {}
        candidate = extract_fields(reread, profile, trace=retry_trace)["sex"]
        if (
            not exact
            or not candidate.value
            or (candidate.ocr_confidence or 0) < 0.8
            or (candidate.association_confidence or 0) < 0.85
        ):
            event["reason"] = "no_strong_labeled_attribute_reading"
            continue
        # Conflicting characters are never resolved just by choosing the higher
        # score. The crop still needs manual review when two valid values occur.
        values = {
            item["raw_value"].upper()
            for item in retry_trace["candidates"]
            if item["field"] == "sex"
            and item["accepted"]
            and (item["ocr_confidence"] or 0) >= 0.8
            and item["association_confidence"] >= 0.85
        }
        if len(values) > 1:
            event["reason"] = "conflicting_crop_readings"
            continue
        selected = [item for item in reread if item.id in candidate.evidence_ids]
        if any(
            not np.isfinite(np.asarray(item.bbox)).all()
            or any(x < -1 or y < -1 or x > pixels.shape[1] or y > pixels.shape[0] for x, y in item.bbox)
            for item in selected
        ):
            event["reason"] = "reading_outside_crop"
            continue
        for item in reread:
            if item.id not in candidate.evidence_ids:
                continue
            recovered = item.model_copy(deep=True)
            recovered.id = f"attribute-sex-{len(events)}-{item.id}"
            mapped = cv2.perspectiveTransform(np.asarray(item.bbox, np.float32).reshape(1, 4, 2), inverse)[0]
            recovered.bbox = mapped.astype(float).tolist()
            additions.append(recovered)
        event.update(
            {
                "accepted": True,
                "reason": "strong_labeled_image_reading",
                "new_evidence_ids": [item.id for item in additions],
            }
        )
        break
    return evidence + deepcopy(additions), events
