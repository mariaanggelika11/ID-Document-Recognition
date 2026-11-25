"""Non-text diagnostics distinguish missing association from unreadable evidence."""

import re
from statistics import median

from app.validation.critical import critical_field_keys, supported
from app.validation.dates import normalize_date_details

DATE_FIELDS = {"date_of_birth", "issue_date", "expiration_date"}
DATE_PATTERN = re.compile(r"(?<!\d)\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{4}(?!\d)")


def flag_edge_values(result):
    """A partial word at an image/crop edge must not look fully extracted."""
    width, height = result.image["width"], result.image["height"]
    processed = result.quality.get("preprocessing", {}).get("processed_dimensions", {})
    by_id = {item.id: item for item in result.evidence}
    notices = result.quality.setdefault("warnings", [])
    for key, field in result.fields.items():
        if field.source != "ocr" or not field.value or field.status == "invalid":
            continue
        raw = "".join((field.raw_value or field.value).split()).casefold()
        contact = False
        for token_id in field.evidence_ids:
            item = by_id.get(token_id)
            if item is None:
                continue
            text = "".join(item.text.split()).casefold()
            if not text or not (raw in text or text in raw):
                continue
            for box, frame_width, frame_height in (
                (item.bbox, width, height),
                (item.processed_bbox, processed.get("width"), processed.get("height")),
            ):
                if not box or not frame_width or not frame_height:
                    continue
                xs, ys = zip(*box)
                if min(xs) <= 1 or min(ys) <= 1 or max(xs) >= frame_width - 1 or max(ys) >= frame_height - 1:
                    contact = True
        if contact:
            field.status = "needs_review"
            field.normalization["source_edge_contact"] = True
            notices.append(
                {
                    "code": "TEXT_AT_IMAGE_EDGE",
                    "field": key,
                    "message": "This detail touches the photo or crop edge and may be cut off. Widen the crop or retake the entire card.",
                }
            )
    return result


def assess_extraction(result, coverage):
    # A date-like OCR region is evidence of date text, never evidence of which
    # printed date it represents. No expected names/values are consulted.
    date_regions = sum(
        any(normalize_date_details(match.group(), date_order="MDY").value for match in DATE_PATTERN.finditer(item.text))
        for item in result.evidence
    )
    fields = {}
    for key, value in result.fields.items():
        facts = coverage.get(key, {})
        if value.value and value.status == "invalid":
            state = "validation_failed"
        elif value.value:
            state = "read_requires_review" if value.status == "needs_review" else "read"
        elif facts.get("valid_candidate_count", 0):
            state = "candidate_not_returned"
        elif facts.get("label_detected"):
            state = "label_seen_value_unresolved"
        elif key in DATE_FIELDS and date_regions:
            state = "date_text_seen_without_field_association"
        else:
            state = "no_supported_field_evidence"
        fields[key] = {"state": state, **facts}
    missing = [key for key in critical_field_keys(result.fields) if not supported(result.fields, key)]
    issue_codes = {item["code"] for item in result.quality.get("warnings", [])}
    quality_issue = bool(
        issue_codes & {"POSSIBLE_BLUR", "LOW_RESOLUTION", "IMAGE_DARK", "IMAGE_BRIGHT", "LOW_CONTRAST"}
    )
    box_heights = [
        ((item.bbox[3][0] - item.bbox[0][0]) ** 2 + (item.bbox[3][1] - item.bbox[0][1]) ** 2) ** 0.5
        for item in result.evidence
        if len(item.bbox) == 4
    ]
    median_text_height = median(box_heights) if box_heights else None
    small_text = median_text_height is not None and median_text_height < 12
    return {
        "scope": "machine_result_before_manual_review",
        "text_regions": len(result.evidence),
        "date_like_text_regions": date_regions,
        "missing_critical_fields": missing,
        "median_text_height_original_pixels": round(median_text_height, 2) if median_text_height is not None else None,
        "recapture_recommended": bool(
            "TEXT_AT_IMAGE_EDGE" in issue_codes or missing and (quality_issue or small_text or not result.evidence)
        ),
        "crop_adjustment_recommended": bool(missing and not result.quality.get("document_detected")),
        "not_read_does_not_mean_absent": True,
        "fields": fields,
    }
