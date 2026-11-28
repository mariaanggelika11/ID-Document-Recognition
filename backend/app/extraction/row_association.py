"""Conservative fallback for a visibly aligned label/value table on a license.

The caller independently establishes the credential title and issuer. This does
not assign unlabeled lines, use state coordinates, or rewrite observed values.
"""

from app.extraction.candidates import DATE_FIELDS, NAME_FIELDS, validate_candidate
from app.extraction.tokens import bounds, make_span

TYPED_FIELDS = NAME_FIELDS | DATE_FIELDS | {"license_number", "document_discriminator", "sex", "height", "weight"}


def wide_row_candidates(tokens, labels, candidates, factory):
    anchors = {}
    for label in labels:
        key = (label.field, tuple(token.key for token in label.anchor.tokens))
        if key not in anchors or label.quality > anchors[key].quality:
            anchors[key] = label
    anchors = list(anchors.values())
    proposals = []
    for label in anchors:
        if label.field not in TYPED_FIELDS or label.weak or label.fuzzy or label.quality != 1 or label.ambiguous_box:
            continue
        anchor_keys = {token.key for token in label.anchor.tokens}
        row_ids = {token.line_id for token in label.anchor.tokens}
        if len(row_ids) != 1:
            continue
        row_id = next(iter(row_ids))
        row_labels = [other for other in anchors if any(token.line_id == row_id for token in other.anchor.tokens)]
        if len(row_labels) != 1:
            continue  # Another label on this row defines another column/value.
        ax1, ay1, ax2, ay2 = bounds(label.anchor)
        height = max(ay2 - ay1, 1)
        values = [token for token in tokens if token.line_id == row_id and token.key not in anchor_keys]
        if not values or any(token.vertical or bounds(token)[0] < ax2 for token in values):
            continue
        values.sort(key=lambda token: bounds(token)[0])
        if any(
            bounds(second)[0] - bounds(first)[2] > 1.8 * max(first.height, second.height)
            or bounds(second)[0] - bounds(first)[2] < -min(first.height, second.height)
            for first, second in zip(values, values[1:])
        ):
            continue  # More than one separated value group is ambiguous.
        span = make_span(values)
        vx1, vy1, vx2, vy2 = bounds(span)
        value_height = max(vy2 - vy1, 1)
        typography = max(height, value_height)
        if (
            max(height, value_height) > 2 * min(height, value_height)
            or min(ay2, vy2) - max(ay1, vy1) < 0.65 * min(height, value_height)
            or abs((ay1 + ay2 - vy1 - vy2) / 2) > 0.35 * typography
            or not 0 <= vx1 - ax2 <= 18 * typography
        ):
            continue
        if not validate_candidate(label.field, span.text, method="label_right")[0]:
            continue
        competing_above = False
        for other in anchors:
            if other is label:
                continue
            ox1, oy1, ox2, oy2 = bounds(other.anchor)
            other_height = max(oy2 - oy1, 1)
            if 0 <= vy1 - oy2 < 2.6 * other_height and min(vx2, ox2) - max(vx1, ox1) > 0.2 * min(vx2 - vx1, ox2 - ox1):
                competing_above = True
                break
        if not competing_above:
            proposals.append((label, span, ax1, vx1, typography))
    populated = {candidate.field for candidate in candidates if candidate.valid}
    for label, span, left, value_left, height in proposals:
        if label.field in populated:
            continue  # Existing bounded associations retain precedence.
        aligned_other_row = any(
            other.field != label.field
            and abs(other_left - left) <= 2.5 * max(height, other_height)
            and abs(other_value_left - value_left) <= 2 * max(height, other_height)
            for other, _, other_left, other_value_left, other_height in proposals
        )
        if aligned_other_row:
            candidate = factory(label.field, span.text, span, label, "label_right", 0.82)
            candidate.reason = "unique_typed_value_in_repeated_label_value_rows"
            candidates.append(candidate)
