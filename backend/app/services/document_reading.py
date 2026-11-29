"""Bounded card-region rereading for camera photos containing a page or screen."""

from copy import deepcopy
from dataclasses import dataclass, field

import cv2
import numpy as np
from app.classification.jurisdictions import classify_jurisdiction
from app.core.errors import ServiceError
from app.extraction.spatial import document_kind, extract_fields, unsupported_document_marker
from app.preprocessing.regions import find_document_regions
from app.profiles.loader import select_profile
from app.schemas.models import FIELD_NAMES, Evidence, FieldResult, Jurisdiction
from app.validation.critical import critical_slot_count
from app.validation.dates import normalize_date_details

IMPORTANT = (
    "license_number",
    "license_class",
    "given_names",
    "first_name",
    "last_name",
    "full_name",
    "date_of_birth",
    "issue_date",
    "expiration_date",
    "street_address",
    "city",
    "state",
    "zip_code",
)


@dataclass
class DocumentReading:
    evidence: list[Evidence]
    fields: dict[str, FieldResult]
    jurisdiction: Jurisdiction
    profile: dict
    trace: dict | None
    kind: str
    coverage: dict = field(default_factory=dict)
    unsupported: bool = False


def read_evidence(evidence, pixels, include_diagnostics):
    height, width = pixels.shape[:2]
    jurisdiction = classify_jurisdiction(evidence, height)
    profile = select_profile(jurisdiction, evidence)
    trace = {} if include_diagnostics else None
    coverage = {}
    fields = extract_fields(evidence, profile, trace=trace, image_size=(width, height), coverage=coverage)
    unsupported = unsupported_document_marker(evidence)
    if unsupported:
        # Shared labels (given names, surname, DOB) do not make a passport or
        # non-driver ID a partial driver-license extraction. Keep raw evidence
        # for review, but do not populate this endpoint's identity fields.
        fields = {key: FieldResult() for key in FIELD_NAMES}
        jurisdiction = Jurisdiction()
        if trace is not None:
            trace["unsupported_document_type"] = True
            trace["selected"] = {}
            for candidate in trace.get("candidates", []):
                candidate.update(selected=False, reason="unsupported_document_type")
            trace["rejected"] = list(trace.get("candidates", []))
    return DocumentReading(
        evidence, fields, jurisdiction, profile, trace, document_kind(evidence), coverage, unsupported
    )


def _rank(reading):
    valid = {
        key
        for key, field in reading.fields.items()
        if field.value
        and (
            key not in {"date_of_birth", "issue_date", "expiration_date"}
            or normalize_date_details(field.value, date_order="MDY").value
        )
    }
    validated_fields = {key: field for key, field in reading.fields.items() if key in valid}
    critical = critical_slot_count(validated_fields)
    confidences = [reading.fields[key].ocr_confidence or 0 for key in IMPORTANT if key in valid]
    return (
        reading.kind == "US_DRIVER_LICENSE",
        critical,
        sum(key in valid for key in IMPORTANT),
        reading.jurisdiction.code is not None,
        round(sum(confidences) / max(len(confidences), 1), 3),
    )


def _native_crop(prepared, region):
    # Proposals came from the bounded first pass. Warp from the original pixels
    # to avoid throwing away camera detail during that pass's downscale.
    polygon = cv2.perspectiveTransform(
        np.asarray(region.polygon, dtype=np.float32).reshape(1, 4, 2), prepared.inverse_transform
    )[0]
    width = max(np.linalg.norm(polygon[1] - polygon[0]), np.linalg.norm(polygon[2] - polygon[3]))
    height = max(np.linalg.norm(polygon[3] - polygon[0]), np.linalg.norm(polygon[2] - polygon[1]))
    scale = min(2.0, 1500 / max(width, height))
    out_width, out_height = max(1, round(width * scale)), max(1, round(height * scale))
    destination = np.float32([[0, 0], [out_width - 1, 0], [out_width - 1, out_height - 1], [0, out_height - 1]])
    forward = cv2.getPerspectiveTransform(polygon, destination)
    if prepared.original_pixels is not None:
        crop = cv2.warpPerspective(prepared.original_pixels, forward, (out_width, out_height))
    else:
        # PreparedImage remains compatible with injected/test preparations.
        crop = cv2.warpPerspective(prepared.pixels, forward @ prepared.inverse_transform, (out_width, out_height))
    return crop, np.linalg.inv(forward), polygon.astype(float).tolist()


def excluded_supported_fields(reading, region, candidate):
    """Reject a crop that loses strongly associated, already observed details."""
    by_id = {item.id: item for item in reading.evidence}
    polygon = np.asarray(region.polygon, np.float32)
    excluded = []
    for key, value in reading.fields.items():
        replacement = candidate.fields.get(key)
        if (
            not value
            or not value.value
            or value.status == "invalid"
            or (value.association_confidence or 0) < 0.8
            or value.extraction_method
            not in {
                "inline",
                "label_below",
                "label_right",
                "address_block",
                "address_street_continuation",
                "address_unit_line",
                "numbered_name_block",
                "labeled_name_block",
                "full_name_family_boundary",
                "maryland_row_fallback",
            }
            or replacement
            and replacement.value == value.value
        ):
            continue
        for token_id in value.evidence_ids:
            item = by_id.get(token_id)
            if item is None:
                continue
            center = np.asarray(item.bbox, np.float32).mean(axis=0)
            if cv2.pointPolygonTest(polygon, (float(center[0]), float(center[1])), True) < -3:
                excluded.append(key)
                break
    return excluded


def adopt_document_region(prepared, crop, inverse, boundary, region, *, operation="credential_region_reread"):
    prepared.pixels = crop
    prepared.inverse_transform = inverse
    prepared.quality["document_detected"] = region.source == "contour"
    prepared.quality["perspective_corrected"] = region.source == "contour"
    if region.source == "contour":
        prepared.quality["warnings"] = [
            item for item in prepared.quality["warnings"] if item["code"] != "DOCUMENT_REGION_UNCONFIRMED"
        ]
    elif not any(item["code"] == "DOCUMENT_REGION_UNCONFIRMED" for item in prepared.quality["warnings"]):
        prepared.quality["warnings"].append(
            {
                "code": "DOCUMENT_REGION_UNCONFIRMED",
                "message": "The text area was located, but the card edges remain unconfirmed. Check the crop includes the entire card.",
            }
        )
    metadata = deepcopy(prepared.quality["preprocessing"])
    metadata["initial_pass"] = deepcopy(metadata)
    metadata.update(
        {
            "processed_dimensions": {"width": crop.shape[1], "height": crop.shape[0]},
            "document_boundary_original": boundary,
            "original_to_processed": np.linalg.inv(inverse).tolist(),
            "processed_to_original": inverse.tolist(),
            "applied_operations": metadata["applied_operations"] + [operation],
            "region_source": region.source,
            "region_score_is_calibrated": False,
        }
    )
    prepared.quality["preprocessing"] = metadata


def focus_document(engine, prepared, initial, include_diagnostics=False, *, allow_reread=True):
    """Reread at most two supported crops; never infer absent field values."""
    regions = find_document_regions(prepared.pixels, initial.evidence, max_candidates=2)
    details = {"attempted": 0, "selected": False, "candidates": [], "ambiguous": False}
    if any(region.ambiguous for region in regions):
        details["ambiguous"] = True
        prepared.quality["warnings"].append(
            {
                "code": "MULTIPLE_DOCUMENT_REGIONS",
                "message": "Multiple licenses were found. Upload or capture one license at a time.",
            }
        )
        initial.fields = {key: FieldResult() for key in FIELD_NAMES}
        initial.jurisdiction = Jurisdiction()
        initial.kind = "UNKNOWN"
        if initial.trace is not None:
            initial.trace = {"selected": {}, "candidates": [], "rejected": [], "labels": [], "tokens": []}
        return initial, details
    if not allow_reread:
        return initial, details
    winner, best_rank = initial, _rank(initial)
    adopted = None
    base_area = prepared.pixels.shape[0] * prepared.pixels.shape[1]
    for region in regions:
        area_fraction = abs(cv2.contourArea(np.asarray(region.polygon, np.float32))) / base_area
        # Full-card scans need no extra inference. Framed photos gain a pass
        # even when their first pass happened to populate all critical fields.
        if area_fraction > 0.82 and best_rank[1] == 5:
            continue
        crop, inverse, boundary = _native_crop(prepared, region)
        event = {"source": region.source, "area_fraction": round(area_fraction, 4), "accepted": False}
        details["attempted"] += 1
        try:
            candidate = read_evidence(engine.recognize(crop), crop, include_diagnostics)
        except ServiceError:
            event["reason"] = "recognition_failed"
            details["candidates"].append(event)
            prepared.quality["warnings"].append(
                {
                    "code": "DOCUMENT_REREAD_FAILED",
                    "message": "The card area could not be reread. Review the extracted details or try another photo.",
                }
            )
            continue
        rank = _rank(candidate)
        event["critical_fields"] = rank[1]
        event["important_fields"] = rank[2]
        excluded = excluded_supported_fields(initial, region, candidate)
        if excluded:
            event["reason"] = "crop_would_exclude_supported_fields"
            event["excluded_fields"] = excluded
        elif rank > best_rank:
            winner, best_rank = candidate, rank
            adopted = (crop, inverse, boundary, region)
            for previous in details["candidates"]:
                if previous["accepted"]:
                    previous["accepted"] = False
                    previous["reason"] = "superseded_by_higher_ranked_reading"
            event["accepted"] = True
        details["candidates"].append(event)
    if adopted is not None:
        crop, inverse, boundary, region = adopted
        adopt_document_region(prepared, crop, inverse, boundary, region)
        details["selected"] = True
    return winner, details
