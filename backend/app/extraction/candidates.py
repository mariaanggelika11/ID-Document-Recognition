"""Typed candidate checks and evidence-based ranking, without value invention."""

import re
import unicodedata
from dataclasses import dataclass, field

from app.schemas.models import FieldResult
from app.validation.dates import normalize_date_details

DATE_FIELDS = {"date_of_birth", "issue_date", "expiration_date"}
NAME_FIELDS = {"first_name", "middle_name", "given_names", "last_name", "full_name", "name_suffix"}
NON_NAME_TEXT = {
    "DL",
    "DRIVER LICENSE",
    "DRIVER'S LICENSE",
    "ORGAN DONOR",
    "CLASSIFICATIONS",
    "SIGNATURE",
    "CUSTOMER IDENTIFIER",
    "CUSTOMER ID",
    "ADDRESS",
    "DATE OF BIRTH",
    "DATE OF ISSUE",
    "DATE OF EXP",
    "DATE OF EXPIRATION",
    "HEIGHT",
    "WEIGHT",
    "SEX",
    "EYES",
    "HAIR",
    "RESTRICTIONS",
    "ENDORSEMENTS",
    "NOT VALID FOR IDENTIFICATION",
    "UNITED STATES",
    "ISSUING AUTHORITY",
}
# Multiword document legends are not part of an adjacent printed name. Single
# words remain exact-only exclusions; broad substring/state blacklists would
# lose legitimate printed names such as Virginia and Sexton.
NON_NAME_PHRASES = tuple(text for text in NON_NAME_TEXT if " " in text)


def _contains_document_legend(value):
    words = " ".join(value.upper().split())
    return any(re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", words) for phrase in NON_NAME_PHRASES)


def date_shape(value):
    # Candidate screening checks calendar structure; final normalization still
    # requires document/profile context and preserves the exact recognized text.
    return normalize_date_details(value, date_order="MDY").value is not None


def validate_candidate(key, value, weak=False, method=""):
    if not value or len(value) > 200:
        return False, "empty_or_oversized_value"
    if key in DATE_FIELDS or key == "under_21_indicator":
        return (True, "calendar_date") if date_shape(value) else (False, "not_a_valid_calendar_date")
    if key in NAME_FIELDS:
        punctuation = " .'-’"
        if key in {"given_names", "full_name"}:
            punctuation += ","
        valid = any(char.isalpha() for char in value) and all(
            unicodedata.category(char)[0] in {"L", "M"} or char in punctuation for char in value
        )
        if value.upper() in NON_NAME_TEXT or _contains_document_legend(value):
            valid = False
        return valid, "name_text" if valid else "not_name_text"
    if key in {"license_number", "document_discriminator"}:
        valid = bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 -]{1,49}", value)) and any(c.isdigit() for c in value)
        if date_shape(value) or re.search(r"\b(?:STREET|ADDRESS|DOB|ISSUE|EXPIR|YEARS)\b", value, re.I):
            valid = False
        if weak and (
            method != "inline"
            and (len(value.replace(" ", "")) < 6 or value.isdigit() and len(value) in (5, 9))
            or method == "inline"
            and value.isdigit()
            and len(value) < 6
        ):
            valid = False
        return valid, "identifier_shape" if valid else "not_a_supported_identifier_candidate"
    if key == "street_address":
        valid = bool(
            re.match(r"(?:\d+[A-Za-z-]*\s+\S+|P\.?\s*O\.?\s*BOX\s+\d+)", value, re.I)
        ) and not _contains_document_legend(value)
        return valid, "street_text" if valid else "not_street_text"
    if key == "sex":
        valid = value.upper() in {"M", "F", "X", "U", "MALE", "FEMALE", "UNSPECIFIED"}
        return valid, "sex_designation" if valid else "not_a_sex_designation"
    if key == "height":
        imperial = re.fullmatch(r"([3-8])\s*(?:['’′]\s*-?|-\s*)\s*(\d{1,2})\s*[\"”″]?", value)
        metric = re.fullmatch(r"(\d{3})\s*CM", value, re.I)
        inches = re.fullmatch(r"(\d{2})\s*IN", value, re.I)
        valid = bool(
            imperial
            and int(imperial[2]) < 12
            or metric
            and 100 <= int(metric[1]) <= 250
            or inches
            and 40 <= int(inches[1]) <= 99
        )
        return valid, "height_measurement" if valid else "not_a_height_measurement"
    if key == "weight":
        match = re.fullmatch(r"(\d{2,3})\s*(?:LBS?|KG)?", value, re.I)
        valid = bool(match and 20 <= int(match[1]) <= 999)
        return valid, "weight_measurement" if valid else "not_a_weight_measurement"
    if key in {"license_class", "restrictions", "endorsements"}:
        valid = bool(re.fullmatch(r"[A-Z0-9][A-Z0-9 ,/-]{0,14}", value, re.I))
        if date_shape(value):
            valid = False
        if value.upper() == "DL" or re.search(r"\b(?:DATE|ISSUE|EXP|HEIGHT|WEIGHT|NAME|DONOR)\b", value, re.I):
            valid = False
        return valid, "attribute_code" if valid else "not_an_attribute_code"
    if key in {"eye_color", "hair_color"}:
        valid = bool(re.fullmatch(r"[A-Za-z]{1,12}", value))
        return valid, "color_text" if valid else "not_color_text"
    return True, "label_supported_text"


@dataclass
class Candidate:
    field: str
    value: str
    evidence_ids: list[str]
    label_ids: list[str]
    label: str | None
    method: str
    association: float
    ocr_confidence: float | None
    label_quality: float = 1.0
    valid: bool = True
    reason: str = ""
    token_keys: tuple = ()
    bbox: list = field(default_factory=list)

    @property
    def score(self):
        score = (
            self.association * (self.ocr_confidence if self.ocr_confidence is not None else 0.5) * self.label_quality
        )
        # A fragment-complete street is preferred over its strict prefix.
        if self.field == "street_address":
            score += min(0.05, max(0, len(self.token_keys) - 1) * 0.025)
        return round(score, 6)

    def diagnostic(self):
        return {
            "field": self.field,
            "raw_value": self.value,
            "evidence_ids": self.evidence_ids,
            "label_evidence_ids": self.label_ids,
            "label": self.label,
            "method": self.method,
            "ocr_confidence": self.ocr_confidence,
            "association_confidence": round(self.association, 4),
            "label_match_score": round(self.label_quality, 4),
            "score": self.score,
            "accepted": self.valid,
            "reason": self.reason,
            "selected": False,
        }


def choose_candidates(candidates, fields, trace=None):
    selected = {}
    for key in fields:
        accepted = [candidate for candidate in candidates if candidate.field == key and candidate.valid]
        if not accepted:
            continue
        accepted.sort(
            key=lambda candidate: (candidate.score, 0 if key in NAME_FIELDS else len(candidate.value)), reverse=True
        )
        best = accepted[0]
        if key in NAME_FIELDS:
            # OCR often emits a multiword name as several adjacent boxes. A
            # slightly higher score for its first word must not truncate the name.
            complete = [
                candidate
                for candidate in accepted
                if candidate.value.casefold().startswith(best.value.casefold() + " ")
                and candidate.score >= best.score - 0.08
                and set(candidate.label_ids) & set(best.label_ids)
                and best.token_keys
                and set(best.token_keys).issubset(candidate.token_keys)
                and _same_row(candidate, best)
            ]
            if complete:
                best = max(complete, key=lambda candidate: (len(candidate.value), candidate.score))
        alternatives = []
        for candidate in accepted:
            if candidate is best:
                continue
            different = candidate.value.casefold() != best.value.casefold()
            if key in NAME_FIELDS | {"street_address"} and best.value.casefold().startswith(
                candidate.value.casefold() + " "
            ):
                different = False
            if different and candidate.score >= best.score - 0.10:
                alternatives.append(candidate)
        needs_review = bool(alternatives) or best.score < 0.75 or best.label_quality < 0.9
        # Conflicting alternatives belong in diagnostics, never in the selected
        # value's source evidence. Downstream name reconciliation reads these IDs.
        supporting = [
            candidate
            for candidate in accepted
            if candidate.value.casefold() == best.value.casefold() and candidate.score >= best.score - 0.10
        ]
        ids = list(
            dict.fromkeys(
                best.evidence_ids + best.label_ids + [item for c in supporting for item in c.evidence_ids + c.label_ids]
            )
        )
        fields[key] = FieldResult(
            value=best.value,
            raw_value=best.value,
            ocr_confidence=best.ocr_confidence,
            association_confidence=best.association * best.label_quality,
            status="needs_review" if needs_review else "extracted",
            source="ocr",
            evidence_ids=ids,
            extraction_method=best.method,
        )
        selected[key] = best
    if trace is not None:
        trace["candidates"] = []
        for candidate in candidates:
            record = candidate.diagnostic()
            record["selected"] = selected.get(candidate.field) is candidate
            if candidate.valid and not record["selected"]:
                record["reason"] = "lower_ranked_or_conflicting_candidate"
            trace["candidates"].append(record)
        trace["selected"] = {key: candidate.diagnostic() | {"selected": True} for key, candidate in selected.items()}
        trace["rejected"] = [record for record in trace["candidates"] if not record["selected"]]
    return selected


def _same_row(first, second):
    if not first.bbox or not second.bbox:
        return False
    first_y, second_y = [point[1] for point in first.bbox], [point[1] for point in second.bbox]
    small, large = sorted((max(first_y) - min(first_y), max(second_y) - min(second_y)))
    center_distance = abs((max(first_y) + min(first_y) - max(second_y) - min(second_y)) / 2)
    overlap = min(max(first_y), max(second_y)) - max(min(first_y), min(second_y))
    return small > 0 and large <= small * 1.8 and center_distance <= small * 0.45 and overlap > small * 0.5
