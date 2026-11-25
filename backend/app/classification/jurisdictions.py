import re

from app.schemas.models import Jurisdiction

STATES = dict(
    zip(
        "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split(),
        [
            "Alabama",
            "Alaska",
            "Arizona",
            "Arkansas",
            "California",
            "Colorado",
            "Connecticut",
            "Delaware",
            "Florida",
            "Georgia",
            "Hawaii",
            "Idaho",
            "Illinois",
            "Indiana",
            "Iowa",
            "Kansas",
            "Kentucky",
            "Louisiana",
            "Maine",
            "Maryland",
            "Massachusetts",
            "Michigan",
            "Minnesota",
            "Mississippi",
            "Missouri",
            "Montana",
            "Nebraska",
            "Nevada",
            "New Hampshire",
            "New Jersey",
            "New Mexico",
            "New York",
            "North Carolina",
            "North Dakota",
            "Ohio",
            "Oklahoma",
            "Oregon",
            "Pennsylvania",
            "Rhode Island",
            "South Carolina",
            "South Dakota",
            "Tennessee",
            "Texas",
            "Utah",
            "Vermont",
            "Virginia",
            "Washington",
            "West Virginia",
            "Wisconsin",
            "Wyoming",
            "District of Columbia",
        ],
    )
)


_LICENSE_TITLE = re.compile(
    r"\b(?:(?:COMMERCIAL\s+)?DRIVER[’'`]?S?|DRIVING)\s*LICEN[CS]E\b", re.IGNORECASE
)
_ADDRESS_WORDS = re.compile(r"\d{3,}|\b(?:ST|STREET|AVE|AVENUE|ROAD|RD|BLVD|ZIP)\b")


def _header_text(text):
    """Keep a complete short header; never search a state inside prose."""
    text = _LICENSE_TITLE.sub(" ", text.upper())
    text = re.sub(r"[^A-Z0-9 ]", " ", text)
    text = " ".join(text.split())
    text = re.sub(r"^(?:STATE|COMMONWEALTH) OF\s+", "", text)
    text = re.sub(r"\s+(?:STATE|USA|U S A|DL)$", "", text)
    return text


def _one_edit_apart(left, right):
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        return sum(a != b for a, b in zip(left, right)) == 1
    shorter, longer = sorted((left, right), key=len)
    index = next((i for i, (a, b) in enumerate(zip(shorter, longer)) if a != b), len(shorter))
    return shorter[index:] == longer[index + 1 :]


def _state_headers(text):
    normalized = _header_text(text)
    if normalized == "WASHINGTON D C":
        return [("DC", 1.0)]
    exact = [(code, 1.0) for code, name in STATES.items() if normalized == name.upper()]
    if exact:
        return exact
    # A single OCR edit is bounded to the entire state name, with a penalty.
    # Short names and postal abbreviations remain exact-only to avoid guessing.
    return [
        (code, 0.94)
        for code, name in STATES.items()
        if len(name.replace(" ", "")) >= 5 and _one_edit_apart(normalized, name.upper())
    ]


def _bounds(line):
    xs, ys = zip(*line.bbox)
    return min(xs), min(ys), max(xs), max(ys)


def _near_title(line, title, image_height):
    left, top, right, bottom = _bounds(line)
    tleft, ttop, tright, tbottom = _bounds(title)
    text_height = max(bottom - top, tbottom - ttop, 1)
    # Anchor to the credential title instead of the surrounding photograph.
    # This also works when the card is embedded below a news byline on a screen.
    if abs((top + bottom - ttop - tbottom) / 2) > min(image_height * 0.16, text_height * 4.5):
        return False
    if top > tbottom + text_height * 1.5:
        return False
    horizontal_gap = max(tleft - right, left - tright, 0)
    return horizontal_gap <= text_height * 6


def classify_jurisdiction(evidence, height, *, min_score=0.70, min_margin=0.12):
    """Associate a complete state header with a nearby short credential title."""
    candidates = {}
    titles = [
        line
        for line in evidence
        if _LICENSE_TITLE.search(line.text)
        and len(line.text) <= 85
        and not _ADDRESS_WORDS.search(line.text.upper())
        and (not _header_text(line.text) or _state_headers(line.text))
    ]
    if not titles:
        return Jurisdiction()
    for line in evidence:
        text = line.text.upper().strip()
        if len(text) > 85 or _ADDRESS_WORDS.search(text):
            continue
        if not any(_near_title(line, title, max(height, 1)) for title in titles):
            continue
        ocr_score = line.confidence if line.confidence is not None else 0.5
        for code, match_score in _state_headers(text):
            score = 0.90 * ocr_score * match_score
            candidates[code] = max(score, candidates.get(code, 0))
    ranked = sorted(candidates.items(), key=lambda pair: -pair[1])
    alternatives = [{"code": c, "name": STATES[c], "confidence": round(s, 3)} for c, s in ranked]
    if not ranked or ranked[0][1] < min_score or (len(ranked) > 1 and ranked[0][1] - ranked[1][1] < min_margin):
        return Jurisdiction(alternatives=alternatives)
    code, score = ranked[0]
    return Jurisdiction(code=code, name=STATES[code], confidence=round(score, 3), alternatives=alternatives[1:])


def coverage_registry():
    return [
        {
            "code": code,
            "name": name,
            "support_status": "not_researched",
            "profiles": [],
            "authorized_real_samples": 0,
            "measured_field_accuracy": None,
            "last_evaluation_date": None,
            "horizontal": "not_evaluated",
            "vertical": "not_evaluated",
            "real_id": "not_evaluated",
            "legacy": "not_evaluated",
        }
        for code, name in STATES.items()
    ]
