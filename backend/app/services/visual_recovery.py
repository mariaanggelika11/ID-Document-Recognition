"""Read plausible whole-card boundaries when the first OCR missed the header."""

from copy import deepcopy
from dataclasses import replace

import cv2
import numpy as np

from app.core.errors import ServiceError
from app.preprocessing.regions import find_visual_document_regions
from app.schemas.models import FIELD_NAMES, FieldResult, Jurisdiction
from app.services.document_reading import (
    _native_crop,
    _rank,
    adopt_document_region,
    excluded_supported_fields,
    read_evidence,
)
from app.validation.critical import critical_slot_count, supported


def _source_frame(prepared):
    if prepared.original_pixels is None:
        return replace(prepared, quality=deepcopy(prepared.quality))
    pixels = prepared.original_pixels
    scale = min(1.0, 1800 / max(pixels.shape[:2]))
    pixels = cv2.resize(pixels, None, fx=scale, fy=scale) if scale < 1 else pixels
    inverse = np.diag([1 / scale, 1 / scale, 1.0])
    return replace(prepared, pixels=pixels, inverse_transform=inverse, quality=deepcopy(prepared.quality))


def _supported_license(reading):
    return (
        reading.kind == "US_DRIVER_LICENSE"
        and critical_slot_count(reading.fields) >= 3
        and supported(reading.fields, "license_number")
        and any(supported(reading.fields, key) for key in ("date_of_birth", "expiration_date"))
        and any(supported(reading.fields, key) for key in ("first_name", "given_names", "last_name", "full_name"))
    )


def _intersection_fraction(first, second):
    first, second = np.asarray(first, np.float32), np.asarray(second, np.float32)
    intersection, _ = cv2.intersectConvexConvex(first, second)
    return intersection / max(1, min(abs(cv2.contourArea(first)), abs(cv2.contourArea(second))))


def recover_visual_region(budget, prepared, initial, *, include_diagnostics=False, max_candidates=2, reserve_calls=1):
    details = {"attempted": 0, "selected": False, "ambiguous": False, "candidates": []}
    if critical_slot_count(initial.fields) == 5 or budget.remaining <= reserve_calls:
        return initial, details
    source = _source_frame(prepared)
    regions = find_visual_document_regions(source.pixels, max_candidates=max_candidates)
    best, best_rank, adopted = initial, _rank(initial), None
    established = []
    original_to_initial = np.linalg.inv(prepared.inverse_transform)
    for region in regions:
        if budget.remaining <= reserve_calls:
            break
        crop, inverse, boundary = _native_crop(source, region)
        event = {"source": region.source, "polygon_original": boundary, "accepted": False}
        details["attempted"] += 1
        try:
            candidate = read_evidence(budget.recognize_detailed(crop), crop, include_diagnostics)
        except ServiceError:
            details["candidates"].append(event | {"reason": "recognition_failed"})
            continue
        rank = _rank(candidate)
        event.update({"critical_fields": rank[1], "important_fields": rank[2]})
        if not _supported_license(candidate):
            details["candidates"].append(event | {"reason": "no_supported_license_reading"})
            continue
        if any(_intersection_fraction(boundary, old) < 0.35 for old in established):
            details["ambiguous"] = True
            for old in details["candidates"]:
                old["accepted"] = False
                old["reason"] = "not_selected_multiple_documents"
            initial.fields = {key: FieldResult() for key in FIELD_NAMES}
            initial.jurisdiction = Jurisdiction()
            initial.trace = (
                {"selected": {}, "tokens": [], "labels": [], "candidates": [], "rejected": []}
                if include_diagnostics
                else None
            )
            prepared.quality["warnings"].append(
                {
                    "code": "MULTIPLE_DOCUMENT_REGIONS",
                    "message": "Multiple licenses were found. Upload or capture one license at a time.",
                }
            )
            details["candidates"].append(event | {"reason": "multiple_supported_licenses"})
            return initial, details
        established.append(boundary)
        # Compare original reading evidence in its own pixel coordinate frame.
        mapped = cv2.perspectiveTransform(np.asarray(boundary, np.float32).reshape(1, 4, 2), original_to_initial)[0]
        comparable = replace(region, polygon=mapped.tolist())
        excluded = excluded_supported_fields(initial, comparable, candidate)
        if excluded:
            event.update({"reason": "crop_would_exclude_supported_fields", "excluded_fields": excluded})
        elif rank > best_rank:
            best, best_rank, adopted = candidate, rank, (crop, inverse, boundary, region)
            for old in details["candidates"]:
                old["accepted"] = False
            event["accepted"] = True
        details["candidates"].append(event)
    if adopted is not None:
        adopt_document_region(prepared, *adopted, operation="visual_card_region_reread")
        details["selected"] = True
        return best, details
    return initial, details
