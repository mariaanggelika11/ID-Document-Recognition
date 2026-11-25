"""Layout-aware field extraction from label, geometry and typed candidate evidence."""

import re

from app.classification.jurisdictions import STATES
from app.extraction.candidates import Candidate, choose_candidates, validate_candidate
from app.extraction.labels import match_labels, numbered_labels
from app.extraction.name_blocks import is_combined_name, name_block_candidates
from app.extraction.tokens import bounds, build_tokens, source_bbox, token_diagnostics
from app.schemas.models import FIELD_NAMES, FieldResult


def _candidate(field, value, span, label, method, association):
    value = re.sub(r"\s+", " ", value).strip(" :#|,;")
    valid, reason = validate_candidate(field, value, weak=bool(label and label.weak), method=method)
    return Candidate(
        field,
        value,
        span.evidence_ids,
        label.evidence_ids if label else [],
        label.text if label else None,
        method,
        max(0.1, min(1.0, association)),
        span.confidence,
        label.quality if label else 1.0,
        valid,
        reason,
        tuple(token.key for token in span.tokens),
        span.bbox,
    )


def _blocked(anchor, value, labels, direction):
    ax1, ay1, ax2, ay2 = bounds(anchor.anchor)
    vx1, vy1, vx2, vy2 = bounds(value)
    for other in labels:
        if other is anchor or other.field == anchor.field:
            continue
        ox1, oy1, ox2, oy2 = bounds(other.anchor)
        if direction == "right":
            if min(ay2, vy2, oy2) > max(ay1, vy1, oy1) and ax2 <= ox1 and ox2 <= vx1:
                return True
        elif ay2 <= oy1 and oy2 <= vy1 and min(ax2, vx2, ox2) > max(ax1, vx1, ox1):
            return True
    return False


def _in_column(label, value, anchors):
    ax1, ay1, _, ay2 = bounds(label.anchor)
    vx1, _, vx2, _ = bounds(value)
    center = (vx1 + vx2) / 2
    height = max(ay2 - ay1, 1)
    left, right = -float("inf"), float("inf")
    for other in anchors:
        if other.field == label.field:
            continue
        ox1, oy1, _, oy2 = bounds(other.anchor)
        if min(ay2, oy2) - max(ay1, oy1) < min(height, max(oy2 - oy1, 1)) * 0.35:
            continue
        if ox1 < ax1:
            left = max(left, (ox1 + ax1) / 2)
        elif ox1 > ax1:
            right = min(right, (ox1 + ax1) / 2)
    return left < center < right


def _label_candidates(tokens, spans, labels):
    candidates = []
    label_keys = {token.key for label in labels for token in label.anchor.tokens}
    by_span = {}
    for label in labels:
        by_span.setdefault(id(label.span), []).append(label)
    anchors = {}
    for label in labels:
        if is_combined_name(label):
            continue  # Joint references are handled as a complete name block.
        key = (label.field, tuple(token.key for token in label.anchor.tokens))
        old = anchors.get(key)
        if old is None or label.quality > old.quality:
            anchors[key] = label
        stop = min(
            (other.start for other in by_span[id(label.span)] if other.start > label.start),
            default=len(label.span.text),
        )
        # A fuzzy label can be recognized on its own OCR token but absent from
        # the larger grouped span's exact matches. It still bounds the inline
        # value, otherwise e.g. 'ndorsements' becomes the adjacent license class.
        other_label_keys = {
            token.key for other in labels if other.field != label.field for token in other.anchor.tokens
        }
        stop = min(
            [stop]
            + [
                left
                for token, (left, _) in zip(label.span.tokens, label.span.offsets)
                if token.key in other_label_keys and left >= label.end
            ]
        )
        value = label.span.text[label.end : stop].strip()
        if value and not (label.ambiguous_box and len(label.span.tokens) > 1):
            candidates.append(_candidate(label.field, value, label.span, label, "inline", 0.97))
    anchors = list(anchors.values())
    for label in anchors:
        if label.ambiguous_box:
            continue
        ax1, ay1, ax2, ay2 = bounds(label.anchor)
        height = max(ay2 - ay1, 1)
        anchor_keys = {token.key for token in label.anchor.tokens}
        for span in spans:
            keys = {token.key for token in span.tokens}
            if keys & anchor_keys or keys & label_keys or any(token.vertical for token in span.tokens):
                continue
            vx1, vy1, vx2, vy2 = bounds(span)
            value_height = max(vy2 - vy1, 1)
            overlap = min(ay2, vy2) - max(ay1, vy1)
            right_gap = (vx1 - ax2) / height
            below_gap = (vy1 - ay2) / height
            horizontal_overlap = min(ax2, vx2) - max(ax1, vx1)
            aligned = horizontal_overlap > min(ax2 - ax1, vx2 - vx1) * 0.2 or abs(vx1 - ax1) < height * 1.3
            if overlap > min(height, value_height) * 0.3 and -0.25 <= right_gap < (1.8 if label.weak else 5):
                if not _blocked(label, span, anchors, "right"):
                    candidates.append(
                        _candidate(label.field, span.text, span, label, "label_right", 0.91 - max(0, right_gap) * 0.035)
                    )
            elif (
                -(min(height, value_height) * 0.45) / height <= below_gap < (1.3 if label.weak else 2.6)
                and (vy1 + vy2) / 2 > (ay1 + ay2) / 2 + min(height, value_height) * 0.3
                and aligned
                and _in_column(label, span, anchors)
                and not _blocked(label, span, anchors, "below")
            ):
                alignment = abs(vx1 - ax1) / height
                association = 0.94 - max(0, below_gap) * 0.025 - min(alignment, 2) * 0.025
                if label.weak:
                    association = min(association, 0.72)
                candidates.append(_candidate(label.field, span.text, span, label, "label_below", association))
    return candidates


def _address_candidates(spans, candidates, labels):
    # Fallback is anchored to a visible street, never used as issuing-state evidence.
    street_pattern = r"(?:\d+[A-Z-]*\s+.{1,100}\b(?:ST(?:REET)?|AVE(?:NUE)?|RD|ROAD|DR(?:IVE)?|LN|LANE|BLVD|WAY|CT|COURT|PL|PLACE|HWY|HIGHWAY)\.?\s*(?:[A-Z0-9# -]{0,25})|P\.?\s*O\.?\s+BOX\s+\d+)"
    label_keys = {token.key for label in labels for token in label.anchor.tokens}
    for span in spans:
        if any(token.key in label_keys or token.vertical for token in span.tokens):
            continue
        if re.fullmatch(street_pattern, span.text, re.I):
            candidates.append(_candidate("street_address", span.text, span, None, "street_shape", 0.77))
    streets = [candidate for candidate in candidates if candidate.field == "street_address" and candidate.valid]
    if not streets:
        return
    street = max(streets, key=lambda candidate: (candidate.score, len(candidate.value)))
    sx1, sy1 = street.bbox[0]
    sx2, sy2 = street.bbox[2]
    street_height = max(sy2 - sy1, 1)
    for span in spans:
        x1, y1, _, y2 = bounds(span)
        if not -0.2 * street_height <= y1 - sy2 < street_height * 4.5 or abs(x1 - sx1) > street_height * 4:
            continue
        # The OCR may omit the whitespace between state and ZIP ("MD20650").
        match = re.fullmatch(r"([A-Za-z .'-]+?)[,\s]+([A-Z]{2})\s*(\d{5}(?:-\d{4})?)", span.text.strip())
        if not match or match[2] not in STATES:
            continue
        for key, value in zip(("city", "state", "zip_code"), match.groups()):
            candidate = _candidate(key, value.strip(), span, None, "address_block", 0.89)
            candidate.label = "Visible street and adjacent city/state/ZIP line"
            candidate.label_ids = street.evidence_ids
            candidates.append(candidate)


def extract_fields(evidence, profile, *, trace=None, image_size=None, coverage=None):
    """Return evidence-grounded fields; sensitive trace stays in caller-owned memory."""
    fields = {key: FieldResult() for key in FIELD_NAMES}
    tokens, spans = build_tokens(evidence)
    labels = match_labels(spans, profile["labels"])
    candidates = _label_candidates(tokens, spans, labels)
    typed_context = False
    # Standard printed 1/2 name references are meaningful only on an established
    # license front with multiple visible references. This never assigns an
    # arbitrary unlabeled all-caps line to a person.
    if document_kind(evidence) == "US_DRIVER_LICENSE":
        numbered = numbered_labels(spans, profile["labels"])
        supported = {
            label.alias
            for label in numbered
            if (value := label.span.text[label.end :].strip()) and validate_candidate(label.field, value)[0]
        }
        typed_context = bool(supported & {"3", "4A", "4B", "4D"}) or any(
            candidate.valid
            and (
                candidate.field in {"date_of_birth", "issue_date", "expiration_date"}
                or candidate.field == "license_number"
                and candidate.method == "inline"
                and candidate.label_quality == 1
            )
            for candidate in candidates
        )
        if len(supported) >= 2 and typed_context:
            labels += numbered
            candidates = _label_candidates(tokens, spans, labels)
    candidates += name_block_candidates(tokens, labels, typed_license_context=typed_context)
    _address_candidates(spans, candidates, labels)
    # Identical candidates can arise from several overlapping grouped spans.
    unique = {}
    for candidate in candidates:
        key = (
            candidate.field,
            candidate.value,
            tuple(candidate.evidence_ids),
            tuple(candidate.label_ids),
            candidate.method,
        )
        if key not in unique or candidate.score > unique[key].score:
            unique[key] = candidate
    if trace is not None:
        trace["tokens"] = token_diagnostics(tokens, image_size)
        trace["labels"] = [
            {
                "field": label.field,
                "alias": label.alias,
                "text": label.text,
                "evidence_ids": label.evidence_ids,
                "bbox": source_bbox(label.anchor),
                "association_bbox": label.anchor.bbox,
                "association_coordinate_space": "deskewed_text_layout",
                "association_rotation_degrees": label.anchor.tokens[0].association_rotation_degrees,
                "match_score": label.quality,
                "match_method": "fuzzy_label" if label.fuzzy else "alias",
                "coordinate_space": "processed_document",
            }
            for label in labels
        ]
    choose_candidates(list(unique.values()), fields, trace)
    if coverage is not None:
        coverage.clear()
        for key in fields:
            options = [item for item in unique.values() if item.field == key]
            coverage[key] = {
                "label_detected": any(label.field == key for label in labels),
                "candidate_count": len(options),
                "valid_candidate_count": sum(item.valid for item in options),
                "rejection_reasons": sorted({item.reason for item in options if not item.valid}),
            }
    return fields


def document_kind(evidence):
    text = " ".join(line.text.upper() for line in evidence)
    if re.search(r"\b(?:IDENTIFICATION CARD|NON[- ]DRIVER|PASSPORT|LEARNER.?S? PERMIT)\b", text):
        return "UNKNOWN"
    if re.search(r"\b(?:DRIVER.?S?|COMMERCIAL DRIVER.?S?)\s*LICEN[CS]E\b|\bDRIVING\s*LICEN[CS]E\b", text):
        return "US_DRIVER_LICENSE"
    return "UNKNOWN"
