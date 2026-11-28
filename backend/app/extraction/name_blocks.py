"""Read stacked names beneath a visible name label, without state coordinates."""

from collections import defaultdict
from dataclasses import replace

from app.extraction.candidates import Candidate, validate_candidate
from app.extraction.tokens import bounds, make_span


def is_combined_name(label):
    return label.alias in {"1,2 NAME", "2,1 NAME"}


def _candidate(field, span, label, method, association):
    return Candidate(
        field=field,
        value=span.text,
        evidence_ids=span.evidence_ids,
        label_ids=label.evidence_ids,
        label=label.text,
        method=method,
        association=association,
        ocr_confidence=span.confidence,
        label_quality=label.quality,
        valid=validate_candidate(field, span.text)[0],
        reason="labeled_name_block",
        token_keys=tuple(token.key for token in span.tokens),
        bbox=span.bbox,
    )


def name_block_candidates(tokens, labels, *, typed_license_context):
    """Only visible 1/2 references plus exactly two rows assign family/given.

    Ordinary full-name labels and wrapped/one-row joint blocks preserve the
    complete printed sequence as full_name. First/middle names are never split.
    Neighboring labels, column geometry, non-name text and line gaps bound the
    block. Recognizer text and source evidence remain unchanged.
    """
    if not typed_license_context:
        return []
    rows = defaultdict(list)
    for token in tokens:
        if not token.vertical:
            rows[token.region_id].append(token)
    spans = [make_span(sorted(row, key=lambda token: bounds(token)[0])) for row in rows.values()]
    spans.sort(key=lambda span: (bounds(span)[1], bounds(span)[0]))
    label_keys = {token.key for label in labels for token in label.anchor.tokens}
    anchors = {}
    for label in labels:
        if label.field == "full_name":
            key = tuple(token.key for token in label.anchor.tokens)
            previous = anchors.get(key)
            if previous is None or (label.quality, len(label.span.text)) > (previous.quality, len(previous.span.text)):
                anchors[key] = label
    candidates = []
    for label in anchors.values():
        left, top, right, bottom = bounds(label.anchor)
        height = max(bottom - top, 1)
        # A narrow adjacent field must not bridge the name's column. Labels at
        # the same left edge (e.g. Address) bound every remaining name row.
        stop = top + height * 8
        for other in labels:
            if other is label or {token.key for token in other.anchor.tokens} == {
                token.key for token in label.anchor.tokens
            }:
                continue
            ox1, oy1, ox2, oy2 = bounds(other.anchor)
            if (oy1 + oy2) / 2 <= (top + bottom) / 2 + height * 0.5:
                continue
            if abs(ox1 - left) <= height * 2.5 or min(right, ox2) > max(left, ox1):
                stop = min(stop, oy1)
        block = []
        inline = label.span.text[label.end :].strip(" :#|,;")
        if inline and validate_candidate("full_name", inline)[0]:
            block.append(replace(label.span, text=inline))
        for span in spans:
            if any(token.key in label_keys for token in span.tokens):
                continue
            x1, y1, x2, y2 = bounds(span)
            row_height = max(y2 - y1, 1)
            if (y1 + y2) / 2 <= (top + bottom) / 2 + min(height, row_height) * 0.35:
                continue
            if y1 >= stop or y1 - bottom > height * 6:
                continue
            if not left - height <= x1 <= left + height * 2.8:
                continue
            if block:
                previous = bounds(block[-1])
                if (y1 + y2) / 2 <= (previous[1] + previous[3]) / 2 + min(row_height, previous[3] - previous[1]) * 0.4:
                    continue
                max_gap = 0.45 if inline else 1.2
                if y1 - previous[3] > max(row_height, previous[3] - previous[1]) * max_gap:
                    break
                if abs(x1 - previous[0]) > max(row_height, height) * 1.5:
                    break
            elif y1 - bottom > max(height, row_height) * 1.6:
                break
            if not validate_candidate("full_name", span.text)[0]:
                break  # A street/date/code cannot be skipped to find a later name.
            block.append(span)
        if not block:
            continue
        if is_combined_name(label) and len(block) == 2:
            keys = ("last_name", "given_names") if label.alias.startswith("1,") else ("given_names", "last_name")
            if all(validate_candidate(key, span.text)[0] for key, span in zip(keys, block)):
                candidates.extend(
                    _candidate(key, span, label, "numbered_name_block", 0.94) for key, span in zip(keys, block)
                )
                continue
        if is_combined_name(label) or len(block) > 1:
            complete = make_span([token for span in block for token in span.tokens])
            complete.text = " ".join(span.text for span in block)
            association = 0.70 if is_combined_name(label) and len(block) != 2 else 0.91
            candidates.append(_candidate("full_name", complete, label, "labeled_name_block", association))
    return candidates
