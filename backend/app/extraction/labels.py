"""Configurable aliases with bounded, label-only OCR tolerance."""

import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from app.extraction.candidates import DATE_FIELDS, NAME_FIELDS, validate_candidate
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
    boundary = r"(?!\w)"
    if field in {
        "date_of_birth",
        "issue_date",
        "expiration_date",
        "height",
        "weight",
        "license_number",
        "document_discriminator",
    }:
        boundary = r"(?![^\W\d_])"  # A numeric value may touch its printed label.
    elif field == "sex":
        boundary = r"(?:(?!\w)|(?=[MFXU](?:\s|$)))"
    # OCR may drop the small gap within a printed multiword label. Requiring a
    # boundary around the whole alias keeps this tolerance out of field values.
    return r"(?<!\w)(?P<alias>" + r"[\s.]*".join(parts) + ")" + boundary + r"\.?\s*[:#-]?\s*"


def _inside_name_word(text, start, end, field):
    """Punctuation in an observed name is not a field-label separator.

    Exact source offsets are retained; no normalization/replacement changes
    identity characters. Explicit FN-NAME syntax and numeric DOB-01... syntax
    remain supported. Alphabetic CLASS-MOREAU is a lexical compound unless its
    label/value separator is explicit whitespace or a colon.
    """
    if start and unicodedata.category(text[start - 1])[0] == "M":
        return True  # A combining accent is part of the preceding letter.
    if end < len(text) and unicodedata.category(text[end])[0] == "M":
        return True  # The alias cannot consume a base letter of an accented word.
    joiners = "-'’"
    if start >= 2 and text[start - 1] in joiners and text[start - 2].isalpha():
        return True
    if field not in NAME_FIELDS and end + 1 < len(text) and text[end] in joiners and text[end + 1].isalpha():
        if field in {"license_number", "document_discriminator"} and text[end] == "-":
            # Printed ID labels may use a dash before an alphabetic prefix.
            # An observed numeric-bearing identifier is not a name compound.
            # Check bounded prefixes so a later DOB/EXP label in the same OCR
            # box cannot contaminate the identifier's type check.
            suffix = text[end + 1 : end + 51]
            for part in re.finditer(r"[A-Za-z0-9]+", suffix):
                candidate = suffix[: part.end()]
                if re.search(r"[^A-Za-z0-9 -]", candidate):
                    break
                if validate_candidate(field, candidate, method="inline")[0]:
                    return False
        # A complete typed one-letter sex value can follow its label. It does
        # not make a long word such as SEX-WEST a supported sex designation.
        return not (field == "sex" and re.match(r"-[MFXU](?=\s|$)", text[end:], re.I))
    return False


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
        # ORI/DUP are printed issue-event qualifiers, not part of the date.
        # Keep this tolerance on the exact ISS label: OCR may remove either
        # label gap (ISSORI), while ORIGAMI/DUPREE must remain whole words.
        effective_names = list(names)
        if field == "issue_date" and "ISS" in names:
            effective_names += ["ISS ORI", "ISS DUP"]
        for alias in effective_names:
            for match in re.finditer(_pattern(alias, field), text, re.I):
                if _inside_name_word(text, match.start("alias"), match.end("alias"), field):
                    continue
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
            labels.append(
                Label(
                    "full_name",
                    f"{combined[1]},{combined[2]} NAME",
                    span.text[:end].strip(),
                    span,
                    make_span(parts),
                    0,
                    end,
                    0.98,
                )
            )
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
        if any((char.isalpha() and not char.isascii()) or unicodedata.category(char)[0] == "M" for char in span.text):
            # Deleting Unicode letters/accents can turn a valid name into an
            # English alias (ÉHEIGHT -> HEIGHT). Fuzzy tolerance is label-only,
            # not a license to remove identity characters before comparison.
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

    Numeric references start an OCR span and require a separator, except a known
    date reference fused to its matching explicit alias and valid calendar value.
    A digit embedded in an identifier or street never acts as a label.
    This standard defines 2 as all given names, so it does not split first/middle.
    """
    result = []
    for span in spans:
        if combined_name_match(span.text):
            continue  # "1.2Name" is a joint name block, never a standalone "1.".
        match = NUMBER_PREFIX.match(span.text)
        if match:
            marker = re.sub(r"\s", "", match[1]).upper()
            field = NUMBERED_FIELDS[marker]
            word_label = next((found for found in _exact(span.text, aliases) if found[2] == field), None)
            end = word_label[1] if word_label else match.end()
        else:
            # OCR sometimes removes the printed gap in 3 DOB / 4b EXP. Limit
            # this tolerance to standardized date refs, an exact matching word
            # alias, and an observed valid date. It cannot relabel names or IDs.
            fused = re.match(r"^\s*(3|4\s*[AB])(?=[A-Za-z])", span.text, re.I)
            if not fused:
                continue
            marker = re.sub(r"\s", "", fused[1]).upper()
            field = NUMBERED_FIELDS[marker]
            suffix = span.text[fused.end() :]
            word_label = next((found for found in _exact(suffix, aliases) if found[0] == 0 and found[2] == field), None)
            if field not in DATE_FIELDS or not word_label:
                continue
            end = fused.end() + word_label[1]
            if not validate_candidate(field, span.text[end:].strip(), method="inline")[0]:
                continue
        # A visible word label provides stronger semantics, e.g. "1 LAST NAME".
        # Include it in the reference instead of treating its words as the name.
        parts = [token for token, (left, right) in zip(span.tokens, span.offsets) if right > 0 and left < end]
        result.append(Label(field, marker, span.text[:end].strip(), span, make_span(parts), 0, end, 0.94))
    return result


def numbered_attribute_labels(spans, aliases):
    """Exact printed attribute references, including an OCR-dropped label gap.

    Caller requires a separately established driver-license title and typed
    identity/date evidence. This label never contributes evidence for enabling
    numbered-name interpretation. A reference alone or word SEXTON is insufficient.
    """
    result = []
    fields = {
        "15": "sex",
        "16": "height",
        "17": "weight",
        "18": "eye_color",
        "19": "hair_color",
        "5": "document_discriminator",
    }
    pattern = re.compile(r"^\s*(15|16|17|18|19|5)\s*[.)]?\s*", re.I)
    for span in spans:
        match = pattern.match(span.text)
        if not match:
            continue
        marker, offset = match[1], match.end()
        field = fields[marker]
        word = next((item for item in _exact(span.text[offset:], aliases) if item[0] == 0 and item[2] == field), None)
        if not word:
            continue
        end = offset + word[1]
        value = span.text[end:].strip()
        if value and not validate_candidate(field, value, method="inline")[0]:
            continue
        if field == "document_discriminator" and value and not re.fullmatch(r"[A-Za-z0-9-]+", value):
            # The compact numbered-reference fallback cannot decide whether
            # another word is part of an identifier or a neighboring field.
            # Explicit ordinary DD labels retain their existing format rules.
            continue
        parts = [token for token, (left, _) in zip(span.tokens, span.offsets) if left < end]
        result.append(
            Label(field, marker + " " + word[3], span.text[:end].strip(), span, make_span(parts), 0, end, 0.98)
        )
    return result
