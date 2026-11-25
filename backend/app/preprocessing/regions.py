"""Locate a small license inside a photograph without trusting surrounding page text.

All coordinates and both homographies refer to the input pixel frame. Scores rank
region proposals; they are deliberately not presented as calibrated confidence.
The caller must recognize a proposed crop again before using its extracted fields.
"""

import re
from dataclasses import dataclass, field, replace

import cv2
import numpy as np

_TITLE = re.compile(r"\b(?:(?:COMMERCIAL\s+)?DRIVER[’'`]?S?\s*LICEN[CS]E|DRIVING\s*LICEN[CS]E)\b", re.I)
_DATE = re.compile(r"(?<!\d)\d{1,2}\s*[/.-]\s*\d{1,2}\s*[/.-]\s*\d{2,4}(?!\d)")
_PROSE = re.compile(r"\b(?:UNVEILED|FEATURING|ANNOUNCED|OPTIONAL|REPORTER|NEWS|ARTICLE|PUBLISHED)\b", re.I)
_LABELS = {
    "number": re.compile(
        r"^(?:[45][A-Z]?\s+)?(?:CUSTOMER\s+IDENTIFIER|LICEN[CS]E\s*(?:NO|NUMBER|#)|DL[N#]|ID\s*(?:NO|NUMBER))\b", re.I
    ),
    "name": re.compile(r"^(?:[12]\s+)?(?:FAMILY\s+NAME|GIVEN\s+NAMES?|FIRST\s+NAME|LAST\s+NAME|SURNAME|LN|FN)\b", re.I),
    "birth": re.compile(r"^(?:[39]\s+)?(?:DATE\s+OF\s+BIRTH|DOB|BIRTH\s+DATE)\b", re.I),
    "expiry": re.compile(r"^(?:4[A-B]\s+)?(?:DATE\s+OF\s+EXP\w*|EXP(?:IRES|IRATION)?|EXPIRY)\b", re.I),
    "issue": re.compile(r"^(?:4[A-B]\s+)?(?:DATE\s+OF\s+ISSUE|ISS(?:UED|UE)?\s*(?:DATE)?)\b", re.I),
    "address": re.compile(r"^(?:8\s+)?(?:ADDRESS|ADDR)\b", re.I),
    "attribute": re.compile(
        r"^(?:[1256]\d?\s+)?(?:SEX|HEIGHT|HGT|WEIGHT|WGT|EYES|CLASS|CLASSIFICATIONS|RESTRICTIONS|ENDORSEMENTS)\b", re.I
    ),
}


@dataclass
class DocumentRegion:
    """One proposed document crop in the input image's coordinate system."""

    polygon: list[list[float]]
    original_to_region: np.ndarray = field(repr=False)
    region_to_original: np.ndarray = field(repr=False)
    width: int
    height: int
    score: float
    source: str
    reasons: tuple[str, ...]
    evidence_ids: tuple[str, ...]
    ambiguous: bool = False

    @property
    def bbox(self):
        points = np.asarray(self.polygon)
        return [
            float(points[:, 0].min()),
            float(points[:, 1].min()),
            float(points[:, 0].max()),
            float(points[:, 1].max()),
        ]

    def metadata(self):
        return {
            "polygon": self.polygon,
            "dimensions": {"width": self.width, "height": self.height},
            "original_to_region": self.original_to_region.tolist(),
            "region_to_original": self.region_to_original.tolist(),
            "score": self.score,
            "score_is_calibrated": False,
            "source": self.source,
            "reasons": list(self.reasons),
            "evidence_ids": list(self.evidence_ids),
            "ambiguous": self.ambiguous,
        }


@dataclass
class _Token:
    text: str
    points: np.ndarray
    key: str

    @property
    def bounds(self):
        return np.r_[self.points.min(axis=0), self.points.max(axis=0)]

    @property
    def center(self):
        return self.points.mean(axis=0)

    @property
    def height(self):
        bounds = self.bounds
        return max(1.0, bounds[3] - bounds[1])


def _get(value, key, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def _tokens(evidence, width, height):
    result = []
    for index, item in enumerate(evidence):
        text = str(_get(item, "text", "")).strip()
        try:
            points = np.asarray(_get(item, "bbox", []), dtype=np.float32)
        except (TypeError, ValueError):
            continue
        if not text or points.shape != (4, 2) or not np.isfinite(points).all():
            continue
        if not (0 <= points[:, 0].mean() <= width and 0 <= points[:, 1].mean() <= height):
            continue
        result.append(_Token(text, points, str(_get(item, "id", f"region-token-{index}"))))
    return result


def _short_title(text):
    # An article sentence mentioning a license is not a card title.
    match = _TITLE.search(text)
    if len(text) > 52 or len(text.split()) > 7 or _PROSE.search(text) or not match:
        return False
    prefix, suffix = text[: match.start()].strip(" -:|"), text[match.end() :].strip(" -:|")
    return (not prefix or (prefix.isupper() and len(prefix.split()) <= 3 and not re.search(r"\d", prefix))) and (
        not suffix or bool(re.fullmatch(r"(?:CARD|ID|CLASS\s+[A-Z])", suffix, re.I))
    )


def _title_anchors(tokens):
    anchors = [token for token in tokens if _short_title(token.text)]
    for left in tokens:
        if not re.fullmatch(r"(?:COMMERCIAL\s+)?(?:DRIVER[’'`]?S?|DRIVING)", left.text, re.I):
            continue
        for right in tokens:
            if not re.fullmatch(r"LICEN[CS]E", right.text, re.I):
                continue
            a, b = left.bounds, right.bounds
            if abs(left.center[1] - right.center[1]) > max(left.height, right.height) * 0.65:
                continue
            if not -left.height * 0.3 <= b[0] - a[2] <= left.height * 3:
                continue
            bounds = np.r_[np.minimum(a[:2], b[:2]), np.maximum(a[2:], b[2:])]
            anchors.append(_Token(left.text + " " + right.text, _rectangle(bounds), left.key + "+" + right.key))
    return anchors


def _kinds(token):
    text = token.text.strip()
    if len(text) > 64 or len(text.split()) > 9 or _PROSE.search(text):
        return set()
    kinds = {"label:" + key for key, pattern in _LABELS.items() if pattern.search(text)}
    if _DATE.search(text):
        kinds.add("date")
    compact = re.sub(r"[\s#-]", "", text)
    if (
        not _DATE.search(text)
        and re.fullmatch(r"[A-Z0-9]{6,25}", compact, re.I)
        and len(re.findall(r"\d", compact)) >= 5
    ):
        kinds.add("identifier")
    return kinds


def _rectangle(bounds):
    left, top, right, bottom = bounds
    return np.array([[left, top], [right, top], [right, bottom], [left, bottom]], dtype=np.float32)


def _ordered(points):
    # Sorting around the center avoids duplicated corners on a strongly skewed quad.
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    center = points.mean(axis=0)
    points = points[np.argsort(np.arctan2(points[:, 1] - center[1], points[:, 0] - center[0]))]
    return np.roll(points, -int(np.argmin(points.sum(axis=1))), axis=0)


def _geometry(points):
    points = _ordered(points)
    width = max(np.linalg.norm(points[1] - points[0]), np.linalg.norm(points[2] - points[3]))
    height = max(np.linalg.norm(points[3] - points[0]), np.linalg.norm(points[2] - points[1]))
    return points, max(1, int(round(width))), max(1, int(round(height)))


def _inside(token, polygon):
    return cv2.pointPolygonTest(polygon, tuple(float(value) for value in token.center), False) >= 0


def _supported(tokens):
    kinds = [_kinds(token) for token in tokens]
    labels = {kind for values in kinds for kind in values if kind.startswith("label:")}
    dates = sum("date" in values for values in kinds)
    identifiers = sum("identifier" in values for values in kinds)
    # Values can recover a region when faint small labels disappear from the first OCR pass.
    enough = (
        (len(labels) >= 3 and dates + identifiers >= 1)
        or (len(labels) >= 2 and dates >= 1 and identifiers >= 1)
        or (dates >= 2 and identifiers >= 1)
    )
    return enough, labels, dates, identifiers


def _proposal(polygon, tokens, anchors, image_area, source):
    polygon, width, height = _geometry(polygon)
    area = abs(cv2.contourArea(polygon))
    if min(width, height) < 85 or not 0.025 <= area / image_area <= 0.97 or not 1.12 <= width / height <= 2.3:
        return None
    destination = _rectangle([0, 0, width - 1, height - 1])
    forward = cv2.getPerspectiveTransform(polygon, destination)
    contained = [token for token in tokens if _inside(token, polygon)]
    title = next(
        (
            anchor
            for anchor in anchors
            if _inside(anchor, polygon)
            and cv2.perspectiveTransform(anchor.points.reshape(1, 4, 2), forward)[0, :, 1].mean() / height < 0.44
        ),
        None,
    )
    if title is None:
        return None
    supported, labels, dates, identifiers = _supported(
        [token for token in contained if token.center[1] >= title.bounds[1] - title.height]
    )
    if not supported:
        return None
    prose = sum(bool(_PROSE.search(token.text)) or len(token.text.split()) > 10 for token in contained)
    score = 0.55 + min(0.15, len(labels) * 0.025) + min(0.12, dates * 0.04) + min(0.08, identifiers * 0.04)
    score += 0.08 if source == "contour" else 0
    score -= min(0.3, prose * 0.1)
    reasons = ["license_title_inside_region", "credential_field_cluster"]
    reasons.append("four_corner_image_boundary" if source == "contour" else "ocr_extent_boundary_unconfirmed")
    if prose:
        reasons.append("surrounding_prose_inside_region")
    return DocumentRegion(
        polygon.astype(float).tolist(),
        forward,
        np.linalg.inv(forward),
        width,
        height,
        round(score, 4),
        source,
        tuple(reasons),
        tuple(token.key for token in contained),
    )


def _contour_quads(pixels):
    # Searching the contour hierarchy also finds a card nested inside a phone/page.
    height, width = pixels.shape[:2]
    scale = min(1.0, 1200 / max(width, height))
    reduced = cv2.resize(pixels, None, fx=scale, fy=scale) if scale < 1 else pixels
    gray = cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY) if reduced.ndim == 3 else reduced
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    for low, high in ((25, 80), (65, 180)):
        edges = cv2.Canny(blurred, low, high)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:90]:
            if cv2.contourArea(contour) < reduced.shape[0] * reduced.shape[1] * 0.025:
                continue
            perimeter = cv2.arcLength(contour, True)
            for epsilon in (0.015, 0.025, 0.04, 0.055):
                approximation = cv2.approxPolyDP(contour, epsilon * perimeter, True)
                if len(approximation) == 4 and cv2.isContourConvex(approximation):
                    yield approximation.reshape(4, 2).astype(np.float32) / scale
                    break


def _ocr_quads(tokens, anchors, width, height):
    for anchor in anchors:
        bounds = anchor.bounds
        title_width = max(bounds[2] - bounds[0], anchor.height * 3)
        nearby = [
            token
            for token in tokens
            if _kinds(token)
            and bounds[0] - title_width * 1.3 <= token.center[0] <= bounds[2] + title_width * 3.2
            and bounds[1] - anchor.height <= token.center[1] <= bounds[3] + title_width * 2.8
        ]
        if not _supported(nearby)[0]:
            continue
        points = np.concatenate([anchor.points] + [token.points for token in nearby])
        left, top = points.min(axis=0)
        right, bottom = points.max(axis=0)
        cluster_width = right - left
        # The title often sits immediately below the large issuer heading. Extend
        # upward by its observed text height, never by a state-specific location.
        top = min(top, bounds[1] - anchor.height * 2.5)
        left -= max(anchor.height * 2, cluster_width * 0.16)
        right += max(anchor.height, cluster_width * 0.06)
        bottom += anchor.height * 1.5
        left, right = max(0, left), min(width - 1, right)
        top, bottom = max(0, top), min(height - 1, bottom)
        region_width, region_height = right - left, bottom - top
        if region_width / max(region_height, 1) < 1.25:
            # Expand into the available horizontal space after clamping. A left
            # text column near the frame edge cannot grow farther to the left;
            # its remaining margin belongs on the right, above the page caption.
            deficit = region_height * 1.4 - region_width
            extend_left = min(left, deficit)
            left -= extend_left
            right = min(width - 1, right + deficit - extend_left)
        yield _rectangle([left, top, right, bottom])


def _overlap(first, second):
    a, b = np.asarray(first.polygon, dtype=np.float32), np.asarray(second.polygon, dtype=np.float32)
    intersection, _ = cv2.intersectConvexConvex(a, b)
    area_a, area_b = abs(cv2.contourArea(a)), abs(cv2.contourArea(b))
    return intersection / max(area_a + area_b - intersection, 1), intersection / max(min(area_a, area_b), 1)


def find_document_regions(pixels, evidence, *, max_candidates=3):
    """Return bounded, OCR-supported crop proposals for an upright license front.

    This does not classify an issuer or extract any field. A state mentioned in an
    article cannot anchor a proposal. Separate supported cards are flagged so the
    caller can request review instead of silently choosing an identity.
    """
    if pixels is None or pixels.ndim not in (2, 3) or not max_candidates:
        return []
    height, width = pixels.shape[:2]
    if not height or not width:
        return []
    tokens = _tokens(evidence, width, height)
    anchors = _title_anchors(tokens)
    if not anchors:
        return []
    proposals = []
    for source, polygons in (
        ("contour", _contour_quads(pixels)),
        ("ocr_cluster", _ocr_quads(tokens, anchors, width, height)),
    ):
        for polygon in polygons:
            proposal = _proposal(polygon, tokens, anchors, width * height, source)
            if proposal is not None:
                proposals.append(proposal)
    limit = max(1, min(int(max_candidates), 5))
    selected = []
    for proposal in sorted(proposals, key=lambda item: (-item.score, item.width * item.height)):
        if any(_overlap(proposal, old)[0] > 0.60 or _overlap(proposal, old)[1] > 0.88 for old in selected):
            continue
        selected.append(proposal)
        # Inspect one additional separate region even when the caller asks for
        # just one crop; the output limit must not hide a second identity.
        if len(selected) >= max(2, limit + 1):
            break
    ambiguous = any(_overlap(a, b)[1] < 0.35 for index, a in enumerate(selected) for b in selected[index + 1 :])
    return [replace(item, ambiguous=True) for item in selected[:limit]] if ambiguous else selected[:limit]


def _visual_quad_contours(pixels):
    """Search nested boundaries without requiring any recognized text."""
    height, width = pixels.shape[:2]
    scale = min(1.0, 1400 / max(width, height))
    reduced = cv2.resize(pixels, None, fx=scale, fy=scale) if scale < 1 else pixels
    gray = cv2.cvtColor(reduced, cv2.COLOR_BGR2GRAY) if reduced.ndim == 3 else reduced
    blurred = cv2.GaussianBlur(gray, (5, 5), 0)
    image_area = reduced.shape[0] * reduced.shape[1]
    for low, high in ((20, 65), (55, 160)):
        edges = cv2.Canny(blurred, low, high)
        contours, _ = cv2.findContours(edges, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:150]:
            area = abs(cv2.contourArea(contour))
            if not 0.02 <= area / image_area <= 0.90:
                continue
            hull = cv2.convexHull(contour)
            if area / max(abs(cv2.contourArea(hull)), 1) < 0.85:
                continue
            perimeter = cv2.arcLength(hull, True)
            for epsilon in (0.012, 0.02, 0.035, 0.055):
                approximation = cv2.approxPolyDP(hull, epsilon * perimeter, True)
                if len(approximation) == 4 and cv2.isContourConvex(approximation):
                    yield (
                        approximation.reshape(4, 2).astype(np.float32) / scale,
                        hull.reshape(-1, 2).astype(np.float32) / scale,
                        min(1.0, area / max(abs(cv2.contourArea(approximation)), 1)),
                    )
                    break


def _enclosing_visual_polygon(quad, contour, image_width, image_height):
    """Keep the entire contour when rounded corners gave an inscribed quad.

    Padding in the quad's rectified frame retains edge text and the full rounded
    boundary. It adds a narrow context margin; it does not claim exact corners.
    """
    quad, width, height = _geometry(quad)
    if min(width, height) < 85 or not 1.12 <= width / height <= 2.35:
        return None
    forward = cv2.getPerspectiveTransform(quad, _rectangle([0, 0, width - 1, height - 1]))
    if not np.isfinite(forward).all() or abs(np.linalg.det(forward)) < 1e-10:
        return None
    extent = cv2.perspectiveTransform(contour.reshape(1, -1, 2), forward)[0]
    margin = max(3.0, min(width, height) * 0.018)
    lower = np.minimum(extent.min(axis=0), [0, 0]) - margin
    upper = np.maximum(extent.max(axis=0), [width - 1, height - 1]) + margin
    expanded = cv2.perspectiveTransform(_rectangle([*lower, *upper]).reshape(1, 4, 2), np.linalg.inv(forward))[0]
    expanded[:, 0] = np.clip(expanded[:, 0], 0, image_width - 1)
    expanded[:, 1] = np.clip(expanded[:, 1], 0, image_height - 1)
    if not np.isfinite(expanded).all() or not cv2.isContourConvex(expanded):
        return None
    return expanded


def find_visual_document_regions(pixels, *, max_candidates=3):
    """Propose visual crops when first-pass OCR missed the license title.

    A rectangle is not proof of a license. These candidates deliberately have no
    text evidence, no identity ambiguity assertion, and an unverified boundary.
    Callers must reread their native source pixels and establish driver-license
    type plus structured credential support before adopting any candidate.
    """
    try:
        limit = max(0, min(int(max_candidates), 5))
    except (TypeError, ValueError, OverflowError):
        return []
    if not limit or pixels is None or pixels.ndim not in (2, 3) or not all(pixels.shape[:2]):
        return []
    height, width = pixels.shape[:2]
    gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY) if pixels.ndim == 3 else pixels
    proposals = []
    for quad, contour, rectangularity in _visual_quad_contours(pixels):
        polygon = _enclosing_visual_polygon(quad, contour, width, height)
        if polygon is None:
            continue
        polygon, crop_width, crop_height = _geometry(polygon)
        fraction = abs(cv2.contourArea(polygon)) / (width * height)
        if not 0.02 <= fraction <= 0.94:
            continue
        destination = _rectangle([0, 0, crop_width - 1, crop_height - 1])
        forward = cv2.getPerspectiveTransform(polygon, destination)
        # Small text-like edge texture ranks a card above a large surrounding
        # table/page boundary. It is only a proposal heuristic, never a license
        # detector or a calibrated statement about text readability.
        sample_scale = min(1.0, 500 / max(crop_width, crop_height))
        sample_width, sample_height = (
            max(1, round(crop_width * sample_scale)),
            max(1, round(crop_height * sample_scale)),
        )
        sample_forward = np.diag([sample_scale, sample_scale, 1.0]) @ forward
        sample = cv2.warpPerspective(gray, sample_forward, (sample_width, sample_height))
        inset = max(2, round(min(sample_height, sample_width) * 0.05))
        interior = sample[inset:-inset, inset:-inset]
        if interior.size == 0:
            continue
        edge_density = float((cv2.Canny(interior, 30, 110) > 0).mean())
        texture_score = min(1.0, edge_density / 0.05)
        aspect_score = max(0.0, 1 - abs(np.log((crop_width / crop_height) / 1.6)))
        score = 0.25 * aspect_score + 0.30 * rectangularity + 0.35 * texture_score + 0.10 * min(1.0, fraction / 0.08)
        reasons = ["visual_boundary_unverified", "nested_quadrilateral", "whole_contour_with_margin"]
        if edge_density < 0.003:
            reasons.append("low_visible_texture")
        proposals.append(
            DocumentRegion(
                polygon.astype(float).tolist(),
                forward,
                np.linalg.inv(forward),
                crop_width,
                crop_height,
                round(score, 4),
                "visual_contour",
                tuple(reasons),
                (),
            )
        )
    selected = []
    for proposal in sorted(proposals, key=lambda item: (-item.score, item.width * item.height)):
        duplicate = None
        proposal_area = abs(cv2.contourArea(np.float32(proposal.polygon)))
        for index, old in enumerate(selected):
            old_area = abs(cv2.contourArea(np.float32(old.polygon)))
            ratio = max(proposal_area, old_area) / max(min(proposal_area, old_area), 1)
            overlap, containment = _overlap(proposal, old)
            if overlap > 0.58 or (containment > 0.88 and ratio < 1.65):
                duplicate = index
                # Similar nested borders belong to one object. Keep the larger
                # one to avoid trimming edge fields. A much larger surrounding
                # table/page is a separate proposal and must not hide the card.
                if proposal_area > old_area:
                    selected[index] = proposal
                break
        if duplicate is not None:
            continue
        selected.append(proposal)
    return sorted(selected, key=lambda item: (-item.score, item.width * item.height))[:limit]


def warp_document_region(pixels, region):
    return cv2.warpPerspective(pixels, region.original_to_region, (region.width, region.height))
