"""Conservative orientation context for targeted Maryland front rereading.

This gate recognizes observed headers and independently labeled values. It does
not provide missing identity text, validate a card design, or inspect portraits.
"""

import re

import numpy as np
from app.extraction.candidates import validate_candidate

_STATE_HEADER = re.compile(r"MARYLAND(?:\s+USA)?", re.I)
_LICENSE_TITLE = re.compile(r"DRIVER[’'`]?S?\s+LICENSE", re.I)
_ANCHOR_FIELDS = {"license_number", "street_address", "license_class", "height", "weight", "issue_date"}
_LABEL_METHODS = {"inline", "label_below", "label_right", "address_street_continuation"}


def supported_upright_maryland(reading):
    """Require strong horizontal header/title and two typed label associations.

    Missing critical names/dates alone are not evidence that this readable card
    needs three orthogonal rotations. Uncertain headers, sparse/sideways OCR,
    unsupported documents and other issuers retain the general retry policy.
    """
    if (
        reading.kind != "US_DRIVER_LICENSE"
        or reading.unsupported
        or reading.jurisdiction.code != "MD"
        or reading.jurisdiction.source != "ocr"
        or (reading.jurisdiction.confidence or 0) < 0.8
    ):
        return False
    horizontal = []
    vertical = 0
    for item in reading.evidence:
        try:
            box = np.asarray(item.bbox, np.float64)
        except (TypeError, ValueError):
            return False
        if box.shape != (4, 2) or not np.isfinite(box).all():
            return False
        width, height = np.ptp(box, axis=0)
        if min(width, height) <= 0:
            return False
        if width > height * 1.5:
            horizontal.append(item)
        elif height > width * 1.5:
            vertical += 1
    if len(horizontal) < 4 or len(horizontal) <= vertical * 2:
        return False
    strong = [item for item in horizontal if (item.confidence or 0) >= 0.85]
    if not any(_STATE_HEADER.fullmatch(item.text.strip()) for item in strong):
        return False
    if not any(_LICENSE_TITLE.fullmatch(item.text.strip()) for item in strong):
        return False
    strong_ids = {item.id for item in strong}
    anchors = {
        key: set(value.evidence_ids)
        for key in _ANCHOR_FIELDS
        if (value := reading.fields.get(key))
        and value.value
        and value.source == "ocr"
        and value.status not in {"missing", "invalid"}
        and value.extraction_method in _LABEL_METHODS
        and (value.ocr_confidence or 0) >= 0.8
        and (value.association_confidence or 0) >= 0.8
        and value.evidence_ids
        and set(value.evidence_ids).issubset(strong_ids)
        and validate_candidate(key, value.value, method=value.extraction_method)[0]
    }
    number_ids = anchors.get("license_number")
    return bool(number_ids) and any(
        key != "license_number" and number_ids.isdisjoint(ids) for key, ids in anchors.items()
    )
