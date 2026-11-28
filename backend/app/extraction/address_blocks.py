"""Observed street, unit and locality lines within a bounded address block.

No state or postal digits are supplied from issuer metadata. Continuations need
an explicit street ending; other field labels and document legends stop a block.
"""

import re
import unicodedata

from app.classification.jurisdictions import STATES
from app.extraction.candidates import NON_NAME_TEXT
from app.extraction.tokens import bounds, make_span

STREET_END = r"(?:ST(?:REET)?|AVE(?:NUE)?|RD|ROAD|DR(?:IVE)?|LN|LANE|BLVD|WAY|CT|COURT|PL|PLACE|HWY|HIGHWAY)"
STREET = re.compile(r"\d+[A-Z-]*\s+.{1,120}\b" + STREET_END + r"\.?(?:\s+(?:N|S|E|W|NE|NW|SE|SW))?", re.I)
PO_BOX = re.compile(r"P\.?\s*O\.?\s*BOX\s+\d+[A-Z-]*", re.I)
UNIT_DESIGNATOR = r"(?:APT|APARTMENT|UNIT|SUITE|STE|FLOOR|FL|BLDG)"
UNIT = re.compile(
    UNIT_DESIGNATOR + r"(?:\.\s*|\s*[:#-]\s*|\s+|(?=\d))[A-Z0-9][A-Z0-9 /-]{0,20}|#\s*[A-Z0-9][A-Z0-9 /-]{0,20}", re.I
)
INLINE_UNIT = re.compile(r"\s+(?=" + UNIT_DESIGNATOR + r"(?:\b|(?=\d))|#)", re.I)


def _city(text):
    return bool(
        text
        and any(char.isalpha() for char in text)
        and all(unicodedata.category(char)[0] in {"L", "M"} or char in " .'-’" for char in text)
        and text.upper() not in NON_NAME_TEXT
    )


def _locality(text):
    # OCR sometimes joins a visible state and postal code with a separator
    # hyphen. The city/state boundary must still be explicitly observed.
    match = re.fullmatch(r"(.+?)[,\s]+([A-Za-z]{2})\s*(?:-\s*)?(\d{5}(?:-\d{4})?)", text)
    if match and _city(match[1].strip()) and match[2].upper() in STATES:
        return {"city": match[1].strip(), "state": match[2], "zip_code": match[3]}
    # A visible city/ZIP with an absent state is still useful. Requiring a word
    # boundary excludes fused RICHMOND23220 and never carves ND out of RICHMOND.
    match = re.fullmatch(r"(.+?)[,\s]+(\d{5}(?:-\d{4})?)", text)
    if match and _city(match[1].strip()):
        return {"city": match[1].strip(), "zip_code": match[2]}
    return None


def _maximal_rows(spans):
    eligible = [span for span in spans if not any(token.vertical for token in span.tokens)]
    keys = {id(span): tuple(token.key for token in span.tokens) for span in eligible}
    typed = [
        span
        for span in eligible
        if _locality(span.text.strip())
        or _state_zip(span.text.strip())
        or re.fullmatch(r"\d{5}(?:-\d{4})?", span.text.strip())
    ]
    typed_ids = {id(span) for span in typed}
    rows = []
    for span in eligible:
        signature = keys[id(span)]
        # A complete locality may share a row with a separate neighboring
        # field. Keep its complete prefix instead of the larger mixed span.
        # A preceding label is never discarded to expose a value behind it.
        if any(
            len(keys[id(part)]) < len(signature) and signature[: len(keys[id(part)])] == keys[id(part)]
            for part in typed
        ):
            continue
        parents = typed if id(span) in typed_ids else eligible
        if any(len(other.tokens) > len(span.tokens) and set(signature) < set(keys[id(other)]) for other in parents):
            continue
        rows.append(span)
    return rows


def _state_zip(text):
    match = re.fullmatch(r"([A-Za-z]{2})\s*(?:-\s*)?(\d{5}(?:-\d{4})?)", text)
    return bool(match and match[1].upper() in STATES)


def _locality_continuation(span, rows, foreign_keys):
    """Join at most one adjacent observed locality line ending in postal data."""
    text = span.text.strip()
    city_state = re.fullmatch(r"(.+?)[,\s]+([A-Za-z]{2})", text)
    has_state = bool(city_state and _city(city_state[1].strip()) and city_state[2].upper() in STATES)
    if not has_state and (not _city(text) or text.upper() in STATES):
        return None
    x1, y1, _, y2 = bounds(span)
    height = max(y2 - y1, 1)
    for other in rows:
        ox1, oy1, _, oy2 = bounds(other)
        other_height = max(oy2 - oy1, 1)
        if oy1 < y2 - 0.2 * min(height, other_height) or abs(ox1 - x1) > 1.8 * max(height, other_height):
            continue
        if oy1 - y2 > 1.8 * max(height, other_height):
            return None
        if any(token.key in foreign_keys for token in other.tokens):
            return None
        following = other.text.strip()
        closes = bool(re.fullmatch(r"\d{5}(?:-\d{4})?", following)) if has_state else _state_zip(following)
        if not closes:
            return None
        combined = make_span(span.tokens + other.tokens)
        if locality := _locality(combined.text):
            return locality, combined
        return None
    return None


def address_candidates(spans, candidates, labels, factory):
    """Append typed address candidates; preserve printed unit designators."""
    foreign_keys = {
        token.key
        for label in labels
        if label.field not in {"street_address", "address_line_2"}
        for token in label.anchor.tokens
    }
    label_keys = {token.key for label in labels if label.field == "street_address" for token in label.anchor.tokens}

    def candidate(key, value, span, street, method, association):
        result = factory(key, value, span, None, method, association)
        # The generic label separator trim must not consume an observed # unit.
        result.value = value.strip()
        if street:
            result.label_ids = list(dict.fromkeys(street.label_ids + street.evidence_ids))
            result.label = "Visible street and contiguous address lines"
        candidates.append(result)
        return result

    # Full single-line streets are also available without an address label.
    # Explicit inline units can be observed even when the unit label shares the
    # same OCR box, which would otherwise exclude that box from spatial values.
    for span in spans:
        keys = {token.key for token in span.tokens}
        if keys & (foreign_keys | label_keys) or any(token.vertical for token in span.tokens):
            continue
        text = span.text.strip()
        parts = INLINE_UNIT.split(text, maxsplit=1)
        if len(parts) == 2 and STREET.fullmatch(parts[0]) and UNIT.fullmatch(parts[1]):
            street = candidate("street_address", parts[0], span, None, "street_shape", 0.82)
            candidate("address_line_2", parts[1], span, street, "address_unit_line", 0.99)
            # A typed street+unit is deliberately represented as two fields.
            for old in candidates:
                if old is not street and old.field == "street_address" and old.value == text:
                    old.valid, old.reason = False, "unit_component_separated"
        elif STREET.fullmatch(text) or PO_BOX.fullmatch(text):
            candidate("street_address", text, span, None, "street_shape", 0.77)
    streets = [value for value in candidates if value.field == "street_address" and value.valid]
    if not streets:
        return
    street = max(streets, key=lambda value: (value.score, len(value.value)))
    sx1, sy1 = street.bbox[0]
    _, sy2 = street.bbox[2]
    previous_bottom, previous_height = sy2, max(sy2 - sy1, 1)
    used = set(street.token_keys)
    rows = _maximal_rows(spans)
    rows.sort(key=lambda span: (bounds(span)[1], bounds(span)[0]))
    steps = 0
    for span in rows:
        x1, y1, _, y2 = bounds(span)
        height = max(y2 - y1, 1)
        keys = {token.key for token in span.tokens}
        if keys & used or y1 < sy2 - 0.2 * previous_height or abs(x1 - sx1) > 1.8 * max(height, previous_height):
            continue
        gap = y1 - previous_bottom
        if gap > 1.8 * max(height, previous_height) or steps >= 4:
            break
        if gap < -0.2 * min(height, previous_height):
            continue
        text = span.text.strip()
        if keys & foreign_keys or text.upper() in NON_NAME_TEXT:
            break
        is_unit = bool(UNIT.fullmatch(text))
        locality = None if is_unit else _locality(text)
        locality_span = span
        if not is_unit and not locality:
            continuation = _locality_continuation(span, rows, foreign_keys)
            if continuation:
                locality, locality_span = continuation
        if locality:
            for key, value in locality.items():
                candidate(key, value, locality_span, street, "address_block", 0.89)
            break
        fused = re.fullmatch(r"(.+?)([A-Za-z]{2})(\d{5}(?:-\d{4})?)", text)
        if fused and fused[2].upper() in STATES and _city(fused[1]):
            result = candidate("address_line_2", text, span, street, "unparsed_address_line", 0.70)
            result.label = "Adjacent locality line; city/state word boundary requires review"
            break
        if is_unit:
            candidate("address_line_2", text, span, street, "address_unit_line", 0.99)
        elif not (STREET.fullmatch(street.value) or PO_BOX.fullmatch(street.value)) and STREET.fullmatch(
            street.value + " " + text
        ):
            # A wrapped street must actually reach a street suffix. Arbitrary
            # unlabeled name/legend lines cannot extend a completed street.
            ordered = []
            seen = set()
            for token in [token for item in spans for token in item.tokens if token.key in used] + span.tokens:
                if token.key not in seen:
                    seen.add(token.key)
                    ordered.append(token)
            ordered.sort(key=lambda token: (bounds(token)[1], bounds(token)[0]))
            combined = make_span(ordered)
            street = candidate(
                "street_address",
                street.value + " " + text,
                combined,
                street,
                "address_street_continuation",
                max(street.association, 0.93),
            )
        else:
            break
        used |= keys
        previous_bottom, previous_height = y2, height
        steps += 1
