"""Calendar normalization with explicit numeric date-order provenance."""

import re
from dataclasses import asdict, dataclass
from datetime import date
from typing import Optional

_SEPARATOR_TRANSLATION = str.maketrans(
    {"⁄": "/", "∕": "/", "／": "/", "−": "-", "–": "-", "．": ".", "＼": "\\", "｜": "|"}
)
_NUMERIC_DATE = re.compile(r"(\d{1,4})\s*([/.\\|\-])\s*(\d{1,2})\s*([/.\\|\-])\s*(\d{1,4})")


@dataclass(frozen=True)
class DateNormalization:
    value: Optional[str]
    status: str
    input_format: Optional[str] = None
    date_order: Optional[str] = None
    separator_corrected: bool = False
    reason: Optional[str] = None

    def metadata(self):
        return asdict(self)


def normalize_date_details(raw, date_order=None):
    """Interpret only complete numeric dates; uncertain order stays unresolved.

    MDY/DMY are caller-supplied scope/profile contexts, never guessed from a
    person's age or date appearance order. ISO/year-first dates are independent
    of context. OCR separator repair is confined to an entire date candidate.
    """
    if raw is None or not str(raw).strip():
        return DateNormalization(None, "missing")
    if not isinstance(raw, str) or date_order not in (None, "MDY", "DMY", "YMD"):
        return DateNormalization(None, "invalid", reason="Unsupported date input or order")
    original = raw.strip()
    working = original.translate(_SEPARATOR_TRANSLATION)
    match = _NUMERIC_DATE.fullmatch(working)
    if not match:
        return DateNormalization(None, "invalid", reason="A complete numeric date with a four-digit year is required")
    first, separator_one, middle, separator_two, last = match.groups()
    corrected = (
        working != original
        or separator_one != separator_two
        or separator_one in ("\\", "|")
        or bool(re.search(r"\s", working))
    )
    if len(first) == 4 and len(middle) <= 2 and len(last) <= 2:
        year, month, day = int(first), int(middle), int(last)
        order, input_format = "YMD", "YYYY-MM-DD" if separator_one == separator_two == "-" else "YYYY/MM/DD"
    elif len(first) <= 2 and len(middle) <= 2 and len(last) == 4:
        left, right, year = int(first), int(middle), int(last)
        order = date_order
        if order is None:
            if 1 <= left <= 12 and 1 <= right <= 12 and left != right:
                return DateNormalization(
                    None,
                    "ambiguous",
                    date_order=None,
                    separator_corrected=corrected,
                    reason="Numeric month/day order requires explicit document or profile context",
                )
            order = "MDY"
        if order == "MDY":
            month, day, input_format = left, right, "MM/DD/YYYY"
        elif order == "DMY":
            day, month, input_format = left, right, "DD/MM/YYYY"
        else:
            return DateNormalization(
                None, "invalid", date_order=order, reason="Year-first context does not match this date"
            )
    else:
        return DateNormalization(None, "invalid", reason="A four-digit year is required")
    try:
        normalized = date(year, month, day).isoformat()
    except ValueError:
        return DateNormalization(
            None, "invalid", input_format, order, corrected, "The recognized date is not a calendar date"
        )
    return DateNormalization(normalized, "normalized", input_format, order, corrected)


def normalize_date(raw, date_order=None):
    return normalize_date_details(raw, date_order).value
