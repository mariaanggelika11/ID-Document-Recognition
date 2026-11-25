"""Bounded image attempts for difficult OCR, with exact coordinate provenance.

These helpers never choose a document reading or change recognized characters.
The caller must compare real OCR/extraction results, bound the total inference
budget and retain review status when supported readings disagree.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field

import cv2
import numpy as np

from app.validation.critical import critical_field_keys, critical_slot_count


@dataclass(frozen=True)
class ImageAttempt:
    pixels: np.ndarray = field(repr=False)
    forward_transform: np.ndarray = field(repr=False)
    inverse_transform: np.ndarray = field(repr=False)
    operation: str
    rotation_degrees_clockwise: int = 0
    reasons: tuple[str, ...] = ()

    def metadata(self):
        height, width = self.pixels.shape[:2]
        return {
            "operation": self.operation,
            "rotation_degrees_clockwise": self.rotation_degrees_clockwise,
            "dimensions": {"width": width, "height": height},
            "input_to_attempt": self.forward_transform.tolist(),
            "attempt_to_input": self.inverse_transform.tolist(),
            "reasons": list(self.reasons),
        }


def _property(item, name, default=None):
    return item.get(name, default) if isinstance(item, Mapping) else getattr(item, name, default)


def needs_robust_reading(document_type, fields, *, min_name_ocr_score=0.8):
    """Skip extra inference for a supported reading with all important slots.

    A low name OCR score triggers an attempt, not a claim of character accuracy.
    Scores are not calibrated probabilities and cannot verify a person's name.
    """
    if document_type != "US_DRIVER_LICENSE":
        return True

    def supported(key):
        value = fields.get(key)
        return bool(_property(value, "value")) and _property(value, "status") != "invalid"

    if critical_slot_count(fields) < 5:
        return True
    name_keys = [
        key
        for key in critical_field_keys(fields)
        if key in {"full_name", "given_names", "first_name", "last_name"} and supported(key)
    ]
    return any(
        (score := _property(fields[key], "ocr_confidence")) is not None and score < min_name_ocr_score
        for key in name_keys
    )


def rotate_image(pixels, clockwise_degrees):
    """Rotate pixels without interpolation; matrices use pixel-center geometry."""
    if pixels is None or pixels.ndim not in (2, 3) or not all(pixels.shape[:2]):
        raise ValueError("Choose a nonempty grayscale or color image")
    if clockwise_degrees not in (90, 180, 270):
        raise ValueError("OCR rotation attempts must be 90, 180 or 270 degrees clockwise")
    height, width = pixels.shape[:2]
    if clockwise_degrees == 90:
        forward = np.array([[0, -1, height - 1], [1, 0, 0], [0, 0, 1]], dtype=np.float64)
        rotated = cv2.rotate(pixels, cv2.ROTATE_90_CLOCKWISE)
    elif clockwise_degrees == 180:
        forward = np.array([[-1, 0, width - 1], [0, -1, height - 1], [0, 0, 1]], dtype=np.float64)
        rotated = cv2.rotate(pixels, cv2.ROTATE_180)
    else:
        forward = np.array([[0, 1, 0], [-1, 0, width - 1], [0, 0, 1]], dtype=np.float64)
        rotated = cv2.rotate(pixels, cv2.ROTATE_90_COUNTERCLOCKWISE)
    return ImageAttempt(
        pixels=rotated,
        forward_transform=forward,
        inverse_transform=np.linalg.inv(forward),
        operation="whole_document_rotation",
        rotation_degrees_clockwise=clockwise_degrees,
        reasons=("incomplete_or_uncertain_structured_reading",),
    )


def _predominantly_horizontal(evidence):
    horizontal, vertical = 0, 0
    for line in evidence:
        points = np.asarray(_property(line, "bbox", []), dtype=np.float64)
        if points.shape != (4, 2) or not np.isfinite(points).all():
            continue
        width, height = np.ptp(points, axis=0)
        if width > height * 1.5:
            horizontal += 1
        elif height > width * 1.5:
            vertical += 1
    return horizontal >= 3 and horizontal > vertical * 2


def orientation_attempts(pixels, evidence=(), *, max_candidates=3) -> Iterator[ImageAttempt]:
    """Yield at most three attempts; the caller can stop after a strong reading.

    Existing horizontal text favors an upside-down attempt first. Sideways or
    empty evidence tries quarter turns first. The order is a cost heuristic;
    OCR confidence alone must never select the winning orientation.
    """
    if max_candidates <= 0:
        return
    rotations = (180, 90, 270) if _predominantly_horizontal(evidence) else (90, 270, 180)
    for degrees in rotations[: min(3, int(max_candidates))]:
        yield rotate_image(pixels, degrees)


def enhancement_attempt(pixels, quality=None):
    """One conservative appearance attempt, only for measured poor illumination.

    Whole-image CLAHE is deliberately avoided: security artwork and faint labels
    can acquire artifacts. A mild gamma lift and unsharp mask preserve geometry;
    they cannot restore detail that the camera did not capture.
    """
    if pixels is None or pixels.ndim not in (2, 3) or not all(pixels.shape[:2]):
        raise ValueError("Choose a nonempty grayscale or color image")
    gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY) if pixels.ndim == 3 else pixels
    metrics = (quality or {}).get("metrics", {})
    same_frame = (metrics.get("height"), metrics.get("width")) == pixels.shape[:2]
    brightness = metrics.get("brightness_mean", float(gray.mean())) if same_frame else float(gray.mean())
    contrast = metrics.get("contrast_stddev", float(gray.std())) if same_frame else float(gray.std())
    if brightness >= 105 and contrast >= 28:
        return None
    # A nearly blank frame offers no recoverable text and should not be amplified.
    if contrast < 3:
        return None
    working = pixels.copy()
    reasons = []
    if brightness < 105:
        gamma = 0.75
        table = np.rint(np.power(np.arange(256, dtype=np.float64) / 255, gamma) * 255).astype(np.uint8)
        working = cv2.LUT(working, table)
        reasons.append("measured_low_brightness")
    if contrast < 28:
        reasons.append("measured_low_contrast")
    softened = cv2.GaussianBlur(working, (0, 0), 0.8)
    working = cv2.addWeighted(working, 1.3, softened, -0.3, 0)
    identity = np.eye(3, dtype=np.float64)
    return ImageAttempt(
        pixels=working,
        forward_transform=identity,
        inverse_transform=identity.copy(),
        operation="mild_illumination_and_sharpening",
        reasons=tuple(reasons),
    )


def local_contrast_attempt(pixels):
    """One optional label-reading attempt; caller gates/budgets its real OCR.

    This is deliberately not the default image. It can damage other characters,
    so a caller must retain the original and compare structured extraction.
    """
    gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY) if pixels.ndim == 3 else pixels.copy()
    enhanced = cv2.createCLAHE(clipLimit=1.3, tileGridSize=(8, 8)).apply(gray)
    output = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR) if pixels.ndim == 3 else enhanced
    identity = np.eye(3, dtype=np.float64)
    return ImageAttempt(
        output, identity, identity.copy(), "grayscale_local_contrast_retry", reasons=("date_text_without_field_labels",)
    )
