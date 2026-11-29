"""Maryland fallback over observed OCR rows, without another model call.

Only explicit strong labels assign fields. Row completion retains source token
IDs and characters; absent labels and unrelated competing readings stay absent.
The caller supplies the independently classified issuer and document kind.
"""

from collections import defaultdict
from dataclasses import replace

from app.extraction.address_blocks import address_candidates
from app.extraction.candidates import NAME_FIELDS
from app.extraction.tokens import bounds, make_span

METHOD = "maryland_row_fallback"
ROW_FIELDS = NAME_FIELDS | {
    "license_number",
    "date_of_birth",
    "issue_date",
    "expiration_date",
    "street_address",
    "sex",
    "height",
    "weight",
    "license_class",
    "restrictions",
    "endorsements",
}
ADDRESS_FIELDS = {"street_address", "address_line_2", "city", "state", "zip_code"}


def _anchors(labels):
    anchors = {}
    for label in labels:
        if label.weak or label.fuzzy or label.ambiguous_box or label.quality < 0.95:
            continue
        key = (label.field, tuple(token.key for token in label.anchor.tokens))
        anchors.setdefault(key, label)
    return list(anchors.values())


def _rows(tokens):
    rows = defaultdict(list)
    for token in tokens:
        if not token.vertical:
            rows[token.line_id or f"token-{token.key}"].append(token)
    return sorted(
        (sorted(row, key=lambda token: bounds(token)[0]) for row in rows.values()),
        key=lambda row: min(bounds(token)[1] for token in row),
    )


def _column(label, anchors):
    left, top, right, bottom = bounds(label.anchor)
    height = max(bottom - top, 1)
    low, high = -float("inf"), float("inf")
    stop = float("inf")
    for other in anchors:
        if other is label:
            continue
        ox1, oy1, ox2, oy2 = bounds(other.anchor)
        other_height = max(oy2 - oy1, 1)
        distance = (oy1 + oy2 - top - bottom) / 2
        if abs(distance) <= max(height, other_height) * 0.9:
            if ox1 < left:
                low = max(low, ox2 - height * 0.2)
            elif ox1 > left:
                high = min(high, ox1 + height * 0.2)
        elif distance > 0 and (abs(ox1 - left) < height * 2.5 or min(right, ox2) > max(left, ox1)):
            stop = min(stop, (oy1 + oy2) / 2)
    return low, high, stop


def _next_row(label, rows, anchors, label_keys):
    left, top, _, bottom = bounds(label.anchor)
    height = max(bottom - top, 1)
    low, high, stop = _column(label, anchors)
    anchor_center = (top + bottom) / 2
    for row in rows:
        selected = [token for token in row if low < (bounds(token)[0] + bounds(token)[2]) / 2 < high]
        if not selected:
            continue
        span = make_span(selected)
        x1, y1, _, y2 = bounds(span)
        value_height = max(y2 - y1, 1)
        center = (y1 + y2) / 2
        if center <= anchor_center + min(height, value_height) * 0.35:
            continue
        scale = max(height, min(value_height, height * 3))
        if center >= stop or y1 - bottom > scale * 3.5:
            return None
        if not left - scale <= x1 <= left + scale * 2.5:
            continue
        # A visible label or an excessive gap ends this row. Never skip an
        # invalid first line to find a later plausible person/date/code.
        if any(token.key in label_keys for token in selected):
            return None
        if len(selected) > 32:
            return None
        for first, second in zip(selected, selected[1:]):
            gap = bounds(second)[0] - bounds(first)[2]
            if gap > max(first.height, second.height) * 2.5 or gap < -min(first.height, second.height):
                return None
        return span
    return None


def _can_complete_name(field, span, label, existing):
    if field not in NAME_FIELDS:
        return False
    keys = {token.key for token in span.tokens}
    label_ids = set(label.evidence_ids)
    if not all(
        value.token_keys and set(value.token_keys) <= keys and set(value.label_ids) == label_ids for value in existing
    ):
        return False
    return any(
        set(value.token_keys) < keys and span.text.casefold().startswith(value.value.casefold() + " ")
        for value in existing
    )


def maryland_row_candidates(tokens, labels, candidates, factory, *, jurisdiction_code, document_type):
    """Return missing-field candidates or proven same-label name completions.

    Passing a postal address containing MD is insufficient: jurisdiction_code
    must come from header classification and the type from document scope.
    No matching label means no fallback value, even if text looks like a name.
    """
    if jurisdiction_code != "MD" or document_type != "US_DRIVER_LICENSE":
        return []
    anchors = _anchors(labels)
    if not anchors:
        return []
    rows = _rows(tokens)
    label_keys = {token.key for label in labels for token in label.anchor.tokens}
    accepted = defaultdict(list)
    for candidate in candidates:
        if candidate.valid:
            accepted[candidate.field].append(candidate)
    recovered = []
    address_anchor = False
    for label in anchors:
        if label.field not in ROW_FIELDS:
            continue
        existing = accepted[label.field]
        if existing and label.field not in NAME_FIELDS:
            if label.field == "street_address":
                address_anchor |= any(set(label.evidence_ids) <= set(value.label_ids) for value in existing)
            continue
        span = _next_row(label, rows, anchors, label_keys)
        if span is None:
            continue
        if existing and not _can_complete_name(label.field, span, label, existing):
            continue
        candidate = factory(label.field, span.text, span, label, METHOD, 0.95 if existing else 0.91)
        if candidate.valid:
            recovered.append(candidate)
            address_anchor |= label.field == "street_address"
    if address_anchor and any(not accepted[key] for key in ("city", "state", "zip_code")):
        # Reuse the existing typed address parser, now with complete observed
        # rows instead of only the generic up-to-four-token span windows.
        complete_rows = [make_span(row) for row in rows]
        address_labels = [label for label in anchors if label.field == "street_address"]
        address_options = [
            replace(candidate)
            for candidate in candidates + recovered
            if candidate.field != "street_address"
            or any(set(label.evidence_ids) <= set(candidate.label_ids) for label in address_labels)
        ]
        previous = len(address_options)
        address_candidates(complete_rows, address_options, labels, factory)
        for candidate in address_options[previous:]:
            if candidate.field in ADDRESS_FIELDS and candidate.valid and not accepted[candidate.field]:
                candidate.method = METHOD
                recovered.append(candidate)
    return recovered
