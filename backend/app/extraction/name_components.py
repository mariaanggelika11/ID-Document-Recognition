"""Recover given names only when a separately observed family name bounds them."""

import re

from app.extraction.candidates import validate_candidate
from app.schemas.models import FieldResult
from app.validation.name_values import name_key

LABEL_METHODS = {"inline", "label_below", "label_right", "numbered_name_block", "labeled_name_block"}
SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def _words(text):
    return [(name_key(match[0].strip(",")), match.start(), match.end()) for match in re.finditer(r"\S+", text)]


def _remainder(full, family):
    parts, surname = _words(full), [word[0] for word in _words(family)]
    length = len(surname)
    if not length or len(parts) <= length:
        return None
    possibilities = []
    if [word[0] for word in parts[:length]] == surname:
        possibilities.append(full[parts[length - 1][2] :].strip(" ,"))
    if [word[0] for word in parts[-length:]] == surname:
        possibilities.append(full[: parts[-length][1]].strip(" ,"))
    # A surname in the middle, two different boundary interpretations, suffixes
    # or extra comma groups do not establish an unambiguous given-name sequence.
    unique = {name_key(value): value for value in possibilities}
    if len(unique) != 1:
        return None
    value = next(iter(unique.values()))
    if "," in value or name_key(value).strip(".") in SUFFIXES or not validate_candidate("given_names", value)[0]:
        return None
    return value


def reconcile_name_components(fields, evidence, *, document_type, trace=None, coverage=None):
    """Mutate only a missing machine given_names field; retain full_name verbatim.

    Both source fields must be labeled OCR with original evidence. A known
    family-name boundary is removed as whole words; first/middle are not guessed.
    This also works after model reconciliation or retained source readings.
    """
    if document_type != "US_DRIVER_LICENSE":
        return []
    given = fields.get("given_names")
    first = fields.get("first_name")
    full, family = fields.get("full_name"), fields.get("last_name")
    if (
        given is not None
        and given.source == "ocr"
        and given.value
        and given.extraction_method == "full_name_family_boundary"
    ):
        return [
            {
                "field": "given_names",
                "method": "full_name_family_boundary",
                "accepted": True,
                "reason": "preserved_observed_family_name_boundary",
                "evidence_ids": given.evidence_ids[:],
            }
        ]
    if given is None or given.value or given.source == "user" or first and (first.value or first.source == "user"):
        return []
    if not full or not family or not full.value or not family.value:
        return []
    if not validate_candidate("full_name", full.value)[0] or not validate_candidate("last_name", family.value)[0]:
        return []
    by_id = {item.id: item for item in evidence}
    for field in (full, family):
        if (
            field.source != "ocr"
            or field.status in {"missing", "invalid"}
            or field.extraction_method not in LABEL_METHODS
            or not field.evidence_ids
            or (field.association_confidence or 0) < 0.7
            or any(key not in by_id for key in field.evidence_ids)
            or field.normalization.get("source_edge_contact")
            or field.normalization.get("conflicting_image_readings")
            or field.normalization.get("model_consensus", {}).get("status") == "models_disagree"
        ):
            return []
        recognized = name_key(" ".join(by_id[key].text for key in field.evidence_ids)).replace(" ", "")
        if name_key(field.value).replace(" ", "") not in recognized:
            return []
    value = _remainder(full.value, family.value)
    event = {
        "field": "given_names",
        "method": "full_name_family_boundary",
        "accepted": bool(value),
        "reason": "observed_family_name_boundary" if value else "ambiguous_or_missing_given_sequence",
    }
    if value:
        ids = list(dict.fromkeys(full.evidence_ids + family.evidence_ids))
        score = (
            min(full.ocr_confidence, family.ocr_confidence)
            if full.ocr_confidence is not None and family.ocr_confidence is not None
            else None
        )
        fields["given_names"] = FieldResult(
            value=value,
            raw_value=value,
            status="needs_review",
            source="ocr",
            confidence=None,
            ocr_confidence=score,
            association_confidence=min(full.association_confidence, family.association_confidence, 0.85),
            evidence_ids=ids,
            extraction_method="full_name_family_boundary",
            normalization={
                "name_components": {
                    "method": "full_name_family_boundary",
                    "source_fields": ["full_name", "last_name"],
                    "original_full_name": full.value,
                    "original_family_name": family.value,
                    "first_middle_split": False,
                    "scores_calibrated": False,
                }
            },
        )
        event["evidence_ids"] = ids
        if coverage is not None:
            coverage["given_names"] = {
                **coverage.get("given_names", {}),
                "candidate_count": 1,
                "valid_candidate_count": 1,
                "recovered_from_full_name": True,
            }
        if trace is not None:
            trace.setdefault("name_components", []).append(event.copy())
    return [event]
