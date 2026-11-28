"""Explain detected unsupported documents without relabeling them as a license.

This is scope metadata only. It never supplies identity fields, establishes an
issuer, or expands the driver's-license endpoint to support state ID/passports.
"""

import re

_EXCLUDED_TITLES = (
    (
        "US_STATE_ID",
        "unsupported_state_id",
        re.compile(r"\b(?:IDENTIFICATION\s*CARD|NON[- ]DRIVER(?:\s+ID)?|STATE\s+ID(?:\s+CARD)?)\b", re.I),
        "An identification card was detected. This workspace currently extracts US driver license fronts only.",
    ),
    (
        "PASSPORT",
        "unsupported_passport",
        re.compile(r"\bPASSPORT\b", re.I),
        "A passport was detected. This workspace currently extracts US driver license fronts only.",
    ),
    (
        "LEARNER_PERMIT",
        "unsupported_learner_permit",
        re.compile(r"\bLEARNER[’'`]?S?\s+PERMIT\b", re.I),
        "A learner permit was detected. This workspace currently extracts US driver license fronts only.",
    ),
)


def describe_document_scope(evidence, detected_kind):
    """Return stable, value-free reason codes backed by explicit title text."""
    for kind, reason, pattern, message in _EXCLUDED_TITLES:
        ids = [item.id for item in evidence if pattern.search(item.text)]
        if ids:
            return {
                "recognized_kind": kind,
                "supported": False,
                "reason": reason,
                "message": message,
                "title_evidence_ids": ids,
            }
    if detected_kind == "US_DRIVER_LICENSE":
        return {
            "recognized_kind": "US_DRIVER_LICENSE",
            "supported": True,
            "reason": "supported_driver_license_front",
            "message": "US driver license front recognized.",
            "title_evidence_ids": [],
        }
    return {
        "recognized_kind": "UNKNOWN",
        "supported": False,
        "reason": "unrecognized_document",
        "message": "The document type could not be recognized. Upload the front of a US driver license.",
        "title_evidence_ids": [],
    }
