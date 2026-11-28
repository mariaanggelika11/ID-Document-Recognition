"""Small, session-only crops from observed pixels; no identity matching.

Faces are located with OpenCV's bundled frontal-face cascade. A smaller face is
only a secondary/ghost portrait candidate, not proof of a security feature or a
match to the primary face. Signatures use visible ink near an OCR signature
anchor or beneath an observed primary face, never fixed state coordinates.
Absent/ambiguous detections are omitted. Every non-document crop needs review.
"""

import base64
import re

import cv2
import numpy as np
from app.schemas.models import ExtractedImage

_LABELS = {"document": "Document", "ghost_portrait": "Ghost portrait", "portrait": "Portrait", "signature": "Signature"}
_SIGNATURE = re.compile(r"^(?:(?:HOLDER|BEARER|DRIVER|APPLICANT)[’'S]*\s+)?SIGNATURE\s*:?$", re.I)


def _clip(rect, width, height):
    x1, y1, x2, y2 = rect
    return [
        max(0, int(np.floor(x1))),
        max(0, int(np.floor(y1))),
        min(width, int(np.ceil(x2))),
        min(height, int(np.ceil(y2))),
    ]


def _polygon(rect):
    left, top, right, bottom = rect
    return np.float32([[left, top], [right, top], [right, bottom], [left, bottom]])


def _crop(prepared, rect, kind, method, *, requires_review=True):
    height, width = prepared.pixels.shape[:2]
    left, top, right, bottom = _clip(rect, width, height)
    if right - left < 8 or bottom - top < 8:
        return None
    # Inclusive corners match the actual selected pixel extent. Warp the native
    # EXIF-oriented upload rather than enlarging the OCR's downscaled image.
    points = _polygon([left, top, right - 1, bottom - 1])
    original = cv2.perspectiveTransform(points.reshape(1, 4, 2), prepared.inverse_transform)[0]
    original[:, 0] = np.clip(original[:, 0], 0, prepared.width - 1)
    original[:, 1] = np.clip(original[:, 1], 0, prepared.height - 1)
    crop_width = max(np.linalg.norm(original[1] - original[0]), np.linalg.norm(original[2] - original[3])) + 1
    crop_height = max(np.linalg.norm(original[3] - original[0]), np.linalg.norm(original[2] - original[1])) + 1
    limit = 900 if kind == "document" else 560 if kind == "signature" else 420
    scale = min(1.0, limit / max(crop_width, crop_height))
    out_width, out_height = max(8, round(crop_width * scale)), max(8, round(crop_height * scale))
    source = prepared.original_pixels
    if source is None:
        source = prepared.pixels
        source_points = points
    else:
        source_points = original
    transform = cv2.getPerspectiveTransform(source_points, _polygon([0, 0, out_width - 1, out_height - 1]))
    crop = cv2.warpPerspective(source, transform, (out_width, out_height), borderMode=cv2.BORDER_REPLICATE)
    encoded, data = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not encoded:
        return None
    return ExtractedImage(
        kind=kind,
        label=_LABELS[kind],
        data_url="data:image/jpeg;base64," + base64.b64encode(data).decode("ascii"),
        width=out_width,
        height=out_height,
        bbox=original.astype(float).tolist(),
        method=method,
        requires_review=requires_review,
    )


def _detect_faces(pixels):
    """Bounded local detector; cascade availability never blocks text OCR."""
    height, width = pixels.shape[:2]
    scale = min(1.0, 1000 / max(width, height))
    small = cv2.resize(pixels, None, fx=scale, fy=scale) if scale < 1 else pixels
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml")
    if cascade.empty():
        return []
    faces = cascade.detectMultiScale(
        cv2.equalizeHist(gray),
        scaleFactor=1.06,
        minNeighbors=5,
        minSize=(24, 24),
        maxSize=(max(25, round(small.shape[0] * 0.68)),) * 2,
    )
    return [
        [float(x / scale), float(y / scale), float((x + w) / scale), float((y + h) / scale)] for x, y, w, h in faces
    ]


def _portraits(pixels, evidence):
    height, width = pixels.shape[:2]
    faces = []
    for rect in _detect_faces(pixels):
        x1, y1, x2, y2 = rect
        area = (x2 - x1) * (y2 - y1)
        if not 0.001 <= area / (width * height) <= 0.32:
            continue
        # Dense ordinary OCR text is a frequent false face detection. A date
        # printed across a genuine secondary portrait covers only a small part.
        overlap = 0.0
        for token in evidence:
            points = np.asarray(token.bbox, np.float32)
            left, top = points.min(axis=0)
            right, bottom = points.max(axis=0)
            overlap += max(0, min(x2, right) - max(x1, left)) * max(0, min(y2, bottom) - max(y1, top))
        if overlap / area < 0.45:
            faces.append(rect)
    faces.sort(key=lambda r: (r[2] - r[0]) * (r[3] - r[1]), reverse=True)
    if not faces:
        return []

    def area(rect):
        return (rect[2] - rect[0]) * (rect[3] - rect[1])

    if len(faces) > 1 and area(faces[1]) > area(faces[0]) * 0.65:
        # Two similarly sized faces cannot establish a primary/ghost ordering.
        return []
    result = [("portrait", faces[0])]
    if len(faces) > 1:
        result.append(("ghost_portrait", faces[1]))
    return result


def _portrait_rect(face):
    x1, y1, x2, y2 = face
    width, height = x2 - x1, y2 - y1
    return [x1 - width * 0.18, y1 - height * 0.38, x2 + width * 0.18, y2 + height * 0.22]


def _ink_region(pixels, search, *, minimum_width, minimum_height, ignore=()):
    """Require a long connected ink stroke, excluding recognized printed text."""
    height, width = pixels.shape[:2]
    left, top, right, bottom = _clip(search, width, height)
    if right - left < minimum_width or bottom - top < minimum_height:
        return None
    patch = pixels[top:bottom, left:right]
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    channels = patch.astype(np.int16)
    neutral = channels.max(axis=2) - channels.min(axis=2) < 65
    mask = ((gray < 125) & neutral).astype(np.uint8) * 255
    for box in ignore:
        points = np.asarray(box, np.float32).copy()
        points -= [left, top]
        cv2.fillConvexPoly(mask, points.astype(np.int32), 0)
    # A tiny closing joins a pen stroke interrupted by security printing without
    # joining whole lines of ordinary typeset characters into a signature.
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2, max(2, round(width / 450))), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    candidates = []
    for index in range(1, count):
        x, y, w, h, ink = stats[index]
        density = ink / max(w * h, 1)
        if w >= minimum_width and h >= minimum_height and 1.8 <= w / h <= 15 and 0.04 <= density <= 0.65:
            if h < height * 0.23 and w < width * 0.65:
                candidates.append((w * h, [left + x, top + y, left + x + w, top + y + h]))
    if not candidates:
        return None
    rect = max(candidates)[1]
    # Keep disconnected capitals/dots alongside the long cursive stroke. The
    # text masks above prevent neighboring printed values joining the crop.
    baseline = rect.copy()
    for x, y, w, h, ink in stats[1:]:
        box = [left + x, top + y, left + x + w, top + y + h]
        vertical = max(0, min(box[3], baseline[3]) - max(box[1], baseline[1]))
        gap = max(0, baseline[0] - box[2], box[0] - baseline[2])
        if ink >= 20 and h >= (baseline[3] - baseline[1]) * 0.3 and vertical >= h * 0.4 and gap <= width * 0.04:
            rect = [min(rect[0], box[0]), min(rect[1], box[1]), max(rect[2], box[2]), max(rect[3], box[3])]
    margin = max(4, round(height * 0.015))
    return [rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin]


def _signature(pixels, evidence, primary_face):
    height, width = pixels.shape[:2]
    anchors = [item for item in evidence if _SIGNATURE.fullmatch(item.text.strip())]
    for anchor in anchors:
        points = np.asarray(anchor.bbox, np.float32)
        left, top = points.min(axis=0)
        right, bottom = points.max(axis=0)
        # OCR can read the actual cursive word used as a specimen signature.
        if bottom - top > height * 0.045 and right - left > width * 0.13:
            return [left - 8, top - 6, right + 8, bottom + 6], "ocr_signature_anchor"
        search = [left - width * 0.07, top - height * 0.17, min(width, left + width * 0.40), bottom + height * 0.10]
        found = _ink_region(
            pixels,
            search,
            minimum_width=width * 0.10,
            minimum_height=height * 0.025,
            ignore=[item.bbox for item in evidence],
        )
        if found:
            return found, "signature_label_and_ink"
    if primary_face:
        left, top, right, bottom = primary_face
        fw, fh = right - left, bottom - top
        search = [left - fw * 0.45, bottom + fh * 0.18, right + fw * 0.45, min(height, bottom + fh * 1.05)]
        found = _ink_region(
            pixels,
            search,
            minimum_width=width * 0.10,
            minimum_height=height * 0.025,
            ignore=[item.bbox for item in evidence if not _SIGNATURE.fullmatch(item.text.strip())],
        )
        if found:
            return found, "portrait_adjacent_ink"
    return None


def extract_images(prepared, evidence, *, document_type, ambiguous=False):
    height, width = prepared.pixels.shape[:2]
    document = _crop(
        prepared,
        [0, 0, width, height],
        "document",
        "processed_document",
        requires_review=not prepared.quality.get("document_detected", False),
    )
    images = [document] if document else []
    if document_type != "US_DRIVER_LICENSE" or ambiguous:
        return images
    try:
        portraits = _portraits(prepared.pixels, evidence)
        primary = next((rect for kind, rect in portraits if kind == "portrait"), None)
        crops = {kind: _crop(prepared, _portrait_rect(rect), kind, "local_face_detector") for kind, rect in portraits}
        signature = _signature(prepared.pixels, evidence, primary)
        if signature:
            rect, method = signature
            crops["signature"] = _crop(prepared, rect, "signature", method)
        # The simple result list follows the user's requested visual order.
        images.extend(crops[kind] for kind in ("ghost_portrait", "portrait", "signature") if crops.get(kind))
    except (cv2.error, OSError):
        # Crops are supplementary; a detector failure must preserve text OCR.
        pass
    return images
