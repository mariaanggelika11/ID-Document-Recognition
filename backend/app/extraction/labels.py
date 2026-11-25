"""Configurable aliases with bounded, label-only OCR tolerance."""

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from app.extraction.tokens import make_span

WEAK_ALIASES = {"DL", "CL", "NAME", "BIRTH"}
NUMBERED_FIELDS = {
    "1": "last_name",
    "2": "given_names",
    "3": "date_of_birth",
    "4A": "issue_date",
    "4B": "expiration_date",
    "4D": "license_number",
}
NUMBER_PREFIX = re.compile(r"^\s*(4\s*[ABD]|[123])\s*(?:[.)]\s*|(?=\s)\s+)", re.I)
COMBINED_NAME = re.compile(r"^\s*([12])\s*[,./&-]\s*([12])\s*[.)]?\s*NAME\b\s*[:#-]?\s*", re.I)


def combined_name_match(text):
    match = COMBINED_NAME.match(text)
    return match if match and match[1] != match[2] else None


@lru_cache(maxsize=256)
def _pattern(alias, field):
    # Character alternatives apply exclusively inside known label aliases.
    parts = []
    for word in alias.upper().split():
        parts.append(
            "".join(
                {"O": "[O0]", "I": "[I1L]", "S": "[S5]", "/": r"\s*/\s*", "&": r"\s*&\s*"}.get(char, re.escape(char))
                for char in word
            )
        )
    boundary = r"(?![A-Z0-9])"
    if field in {"date_of_birth", "issue_date", "expiration_date", "height", "weight", "license_number"}:
        boundary = r"(?![A-Z])"  # A numeric value may touch its printed label.
    elif field == "sex":
        boundary = r"(?:(?![A-Z0-9])|(?=[MFXU](?:\s|$)))"
    # OCR may drop the small gap within a printed multiword label. Requiring a
    # boundary around the whole alias keeps this tolerance out of field values.
    return r"(?<![A-Z0-9])" + r"[\s.]*".join(parts) + boundary + r"\.?\s*[:#-]?\s*"


@dataclass
class Label:
    field: str
    alias: str
    text: str
    span: object
    anchor: object
    start: int
    end: int
    quality: float
    fuzzy: bool = False
    ambiguous_box: bool = False

    @property
    def weak(self):
        return self.alias.upper() in WEAK_ALIASES

    @property
    def evidence_ids(self):
        return self.anchor.evidence_ids


def _exact(text, aliases):
    candidates = []
    for field, names in aliases.items():
        for alias in names:
            for match in re.finditer(_pattern(alias, field), text, re.I):
                if field in {
                    "first_name",
                    "middle_name",
                    "given_names",
                    "last_name",
                    "full_name",
                    "name_suffix",
                } and re.match(r"^\s*\d{2,}\s+", text[: match.start()]):
                    # A street number followed by words resembling a label is
                    # address text, including OCR-fused 'FIRSTNAME STREET'.
                    continue
                if alias.upper() in WEAK_ALIASES and text[: match.start()].strip():
                    # NAME inside a street (EXAMPLE NAME ST) is not a name label.
                    continue
                candidates.append((match.start(), match.end(), field, alias))
    chosen = []
    for item in sorted(candidates, key=lambda item: (-(item[1] - item[0]), item[0])):
        if not any(item[0] < old[1] and item[1] > old[0] for old in chosen):
            chosen.append(item)
    return sorted(chosen)


def match_labels(spans, aliases):
    labels = []
    for span in spans:
        combined = combined_name_match(span.text)
        if combined:
            end = combined.end()
            parts = [token for token, (left, _) in zip(span.tokens, span.offsets) if left < end]
            labels.append(Label("full_name", f"{combined[1]},{combined[2]} NAME", span.text[:end].strip(),
                                span, make_span(parts), 0, end, 0.98))
        exact = _exact(span.text, aliases)
        for start, end, field, alias in exact:
            parts = [token for token, (left, right) in zip(span.tokens, span.offsets) if right > start and left < end]
            anchor = make_span(parts)
            ambiguous = any(len(_exact(token.text, aliases)) > 1 for token in parts)
            labels.append(
                Label(
                    field, alias, span.text[start:end].strip(), span, anchor, start, end, 1.0, ambiguous_box=ambiguous
                )
            )
        if exact or re.search(r"\d", span.text) or len(span.tokens) > 3:
            continue
        compact = re.sub(r"[^A-Z]", "", span.text.upper())
        possibilities = []
        for field, names in aliases.items():
            for alias in names:
                target = re.sub(r"[^A-Z]", "", alias.upper())
                if len(target) < 6:
                    # A truncated SEX label is useful only with a typed spatial candidate.
                    if alias.upper() == "SEX" and compact == "SE":
                        possibilities.append((0.8, field, alias))
                    continue
                if not 6 <= len(compact) <= len(target) + 2:
                    continue
                ratio = SequenceMatcher(None, compact, target).ratio()
                if ratio >= 0.8:
                    possibilities.append((ratio, field, alias))
        if possibilities:
            possibilities.sort(reverse=True)
            score, field, alias = possibilities[0]
            competing = next((item[0] for item in possibilities if item[1] != field), 0)
            if score - competing >= 0.06:
                labels.append(Label(field, alias, span.text, span, span, 0, len(span.text), score, fuzzy=True))
    # A standalone OCR fragment "name" must not compete with a stronger
    # grouped "Family name" / "Given names" label containing that fragment.
    return [
        label
        for label in labels
        if not (
            label.weak
            and any(
                other.field != label.field
                and not other.weak
                and re.search(r"\b" + re.escape(label.alias) + r"\b", other.alias, re.I)
                and {token.key for token in label.anchor.tokens}.issubset({token.key for token in other.anchor.tokens})
                for other in labels
            )
        )
    ]


def numbered_labels(spans, aliases):
    """Visible AAMVA on-card references; callers establish license context.

    Numeric references are matched only at the start of an OCR span, with a
    separator. A digit embedded in an identifier or street never acts as a label.
    This standard defines 2 as all given names, so it does not split first/middle.
    """
    result = []
    for span in spans:
        if combined_name_match(span.text):
            continue  # "1.2Name" is a joint name block, never a standalone "1.".
        match = NUMBER_PREFIX.match(span.text)
        if not match:
            continue
        marker = re.sub(r"\s", "", match[1]).upper()
        field = NUMBERED_FIELDS[marker]
        # A visible word label provides stronger semantics, e.g. "1 LAST NAME".
        # Include it in the reference instead of treating its words as the name.
        word_label = next((found for found in _exact(span.text, aliases) if found[2] == field), None)
        end = word_label[1] if word_label else match.end()
        parts = [token for token, (left, right) in zip(span.tokens, span.offsets) if right > 0 and left < end]
        result.append(Label(field, marker, span.text[:end].strip(), span, make_span(parts), 0, end, 0.94))
    return result
