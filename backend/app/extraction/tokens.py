"""Document-space OCR geometry and conservative same-line text grouping."""

from dataclasses import dataclass
from math import atan2, cos, degrees, hypot, radians, sin
from statistics import median


def bounds(item):
    polygon = getattr(item, "association_bbox", None) or item.bbox
    xs, ys = zip(*polygon)
    return min(xs), min(ys), max(xs), max(ys)


@dataclass
class Token:
    key: int
    id: str
    text: str
    confidence: float | None
    bbox: list
    line_id: str = ""
    region_id: str = ""
    reading_order: int = 0
    association_bbox: list | None = None
    association_rotation_degrees: float = 0

    @property
    def height(self):
        _, top, _, bottom = bounds(self)
        return max(bottom - top, 1)

    @property
    def vertical(self):
        left, top, right, bottom = bounds(self)
        return bottom - top > 2.8 * max(right - left, 1)


@dataclass
class Span:
    text: str
    tokens: list[Token]
    offsets: list[tuple[int, int]]
    bbox: list

    @property
    def confidence(self):
        values = [token.confidence for token in self.tokens if token.confidence is not None]
        return min(values) if values else None

    @property
    def evidence_ids(self):
        return list(dict.fromkeys(token.id for token in self.tokens))


def source_bbox(span):
    """Source-space diagnostic geometry, independent of layout normalization."""
    points = [point for token in span.tokens for point in token.bbox]
    xs, ys = zip(*points)
    left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
    return [[left, top], [right, top], [right, bottom], [left, bottom]]


def _normalize_association_geometry(tokens):
    # Bounding-box extrema of long slanted text can overlap the next row even
    # when its actual quadrilateral is clearly below the label. Normalize only
    # internal spatial comparisons; never rotate pixels or returned source boxes.
    angles = []
    for token in tokens:
        if len(token.bbox) != 4:
            continue
        a, b, c, d = token.bbox
        dx, dy = ((b[0] - a[0]) + (c[0] - d[0])) / 2, ((b[1] - a[1]) + (c[1] - d[1])) / 2
        height = (hypot(d[0] - a[0], d[1] - a[1]) + hypot(c[0] - b[0], c[1] - b[1])) / 2
        angle = degrees(atan2(dy, dx))
        if hypot(dx, dy) >= max(30, height * 2.5) and abs(angle) <= 25:
            angles.append(angle)
    if len(angles) < 3:
        return
    angle = median(angles)
    if abs(angle) < 1 or median(abs(value - angle) for value in angles) > 5:
        return
    cosine, sine = cos(radians(angle)), sin(radians(angle))
    for token in tokens:
        token.association_bbox = [[cosine * x + sine * y, -sine * x + cosine * y] for x, y in token.bbox]
        token.association_rotation_degrees = angle


def make_span(tokens):
    text, offsets = "", []
    for token in tokens:
        if text:
            text += " "
        start = len(text)
        text += token.text
        offsets.append((start, len(text)))
    boxes = [bounds(token) for token in tokens]
    left, top = min(box[0] for box in boxes), min(box[1] for box in boxes)
    right, bottom = max(box[2] for box in boxes), max(box[3] for box in boxes)
    return Span(text, tokens, offsets, [[left, top], [right, top], [right, bottom], [left, bottom]])


def _row_distance(token, row):
    """Compare typical text geometry so a tall signature cannot bridge rows."""
    if token.vertical or row[0].vertical:
        return None
    row_height = median(item.height for item in row)
    small_height, large_height = sorted((token.height, row_height))
    if large_height > small_height * 2:
        return None
    _, top, _, bottom = bounds(token)
    row_center = median((bounds(item)[1] + bounds(item)[3]) / 2 for item in row)
    distance = abs((top + bottom) / 2 - row_center)
    if distance > max(small_height * 0.45, large_height * 0.30):
        return None
    return distance / small_height + 0.15 * (large_height / small_height - 1)


def build_tokens(evidence):
    tokens = [
        Token(index, item.id, item.text.strip(), item.confidence, [point[:] for point in item.bbox])
        for index, item in enumerate(evidence)
        if item.text.strip()
    ]
    _normalize_association_geometry(tokens)
    rows = []
    for token in sorted(tokens, key=lambda item: (bounds(item)[1], bounds(item)[0])):
        possible_rows = [
            (distance, index) for index, row in enumerate(rows) if (distance := _row_distance(token, row)) is not None
        ]
        row = rows[min(possible_rows)[1]] if possible_rows else None
        if row is None:
            rows.append([token])
        else:
            row.append(token)
    order = 0
    spans = []
    for row_index, row in enumerate(rows):
        row.sort(key=lambda item: bounds(item)[0])
        segment = 0
        for index, token in enumerate(row):
            if index and bounds(token)[0] - bounds(row[index - 1])[2] > max(token.height, row[index - 1].height) * 3:
                segment += 1
            token.line_id = f"line-{row_index}"
            token.region_id = f"region-{row_index}-{segment}"
            token.reading_order = order
            order += 1
            original = evidence[token.key]
            original.line_id, original.region_id, original.reading_order = (
                token.line_id,
                token.region_id,
                token.reading_order,
            )
        for start in range(len(row)):
            spans.append(make_span([row[start]]))
            group = [row[start]]
            if row[start].vertical:
                continue
            for token in row[start + 1 : start + 4]:
                gap = bounds(token)[0] - bounds(group[-1])[2]
                if (
                    token.vertical
                    or gap > max(token.height, group[-1].height) * 1.8
                    or gap < -min(token.height, group[-1].height)
                ):
                    break
                group.append(token)
                spans.append(make_span(group[:]))
    return tokens, spans


def token_diagnostics(tokens, image_size=None):
    width, height = image_size or (
        max((bounds(t)[2] for t in tokens), default=1),
        max((bounds(t)[3] for t in tokens), default=1),
    )
    return [
        {
            "id": token.id,
            "text": token.text,
            "bbox": token.bbox,
            "association_bbox": token.association_bbox or token.bbox,
            "association_rotation_degrees": token.association_rotation_degrees,
            "normalized_bbox": [[x / max(width, 1), y / max(height, 1)] for x, y in token.bbox],
            "confidence": token.confidence,
            "line_id": token.line_id,
            "region_id": token.region_id,
            "reading_order": token.reading_order,
            "coordinate_space": "processed_document",
        }
        for token in tokens
    ]
