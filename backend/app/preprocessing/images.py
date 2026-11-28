import io
import warnings
from dataclasses import dataclass, field

import cv2
import numpy as np
from app.core.errors import ServiceError
from app.schemas.models import WarningItem
from PIL import Image, ImageOps, UnidentifiedImageError

ALLOWED = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


@dataclass
class PreparedImage:
    pixels: np.ndarray
    width: int
    height: int
    inverse_transform: np.ndarray
    quality: dict
    original_pixels: np.ndarray | None = field(default=None, repr=False)


def _ordered_corners(points):
    points = np.asarray(points, dtype=np.float32)
    sums = points.sum(axis=1)
    differences = np.diff(points, axis=1).ravel()
    return np.array(
        [
            points[np.argmin(sums)],
            points[np.argmin(differences)],
            points[np.argmax(sums)],
            points[np.argmax(differences)],
        ],
        dtype=np.float32,
    )


def prepare_image(payload, content_type, settings):
    if content_type not in ALLOWED:
        raise ServiceError("UNSUPPORTED_MEDIA_TYPE", "Choose a JPEG, PNG, or WebP image.", 415)
    if not payload:
        raise ServiceError("EMPTY_IMAGE", "Choose an image before scanning.", 400)
    if len(payload) > settings.max_upload_bytes:
        raise ServiceError("FILE_TOO_LARGE", "The image exceeds the upload size limit.", 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(payload)) as source:
                if source.format != ALLOWED[content_type]:
                    raise ServiceError("CONTENT_TYPE_MISMATCH", "The image content does not match its file type.", 415)
                if source.width * source.height > settings.max_image_pixels:
                    raise ServiceError("IMAGE_TOO_LARGE", "Reduce the image resolution before scanning.", 413)
                if min(source.size) < settings.minimum_dimension:
                    raise ServiceError("IMAGE_TOO_SMALL", "Capture a larger image with readable license text.")
                if getattr(source, "n_frames", 1) > 1:
                    raise ServiceError("ANIMATED_IMAGE", "Choose a single, still image.", 415)
                oriented = ImageOps.exif_transpose(source)
                if oriented.mode in ("RGBA", "LA") or "transparency" in oriented.info:
                    rgba = oriented.convert("RGBA")
                    background = Image.new("RGBA", rgba.size, "white")
                    background.alpha_composite(rgba)
                    oriented = background.convert("RGB")
                pixels = cv2.cvtColor(np.array(oriented.convert("RGB")), cv2.COLOR_RGB2BGR)
    except ServiceError:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise ServiceError(
            "INVALID_IMAGE", "The image could not be decoded safely. Choose another image.", 422
        ) from None
    height, width = pixels.shape[:2]
    gray = cv2.cvtColor(pixels, cv2.COLOR_BGR2GRAY)
    # Measurements are advisory until thresholds are calibrated with license captures.
    metrics = {
        "width": width,
        "height": height,
        "sharpness_laplacian": round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 3),
        "brightness_mean": round(float(gray.mean()), 3),
        "contrast_stddev": round(float(gray.std()), 3),
        "near_white_fraction": round(float((gray > 250).mean()), 4),
    }
    notices = []
    if metrics["sharpness_laplacian"] < settings.blur_warning:
        notices.append(
            WarningItem(
                code="POSSIBLE_BLUR", message="Text may be blurry. Review the image or capture a sharper photo."
            )
        )
    if metrics["brightness_mean"] < settings.dark_warning:
        notices.append(
            WarningItem(code="IMAGE_DARK", message="The image is dark. Use even lighting and avoid shadows.")
        )
    if metrics["brightness_mean"] > settings.bright_warning:
        notices.append(
            WarningItem(code="IMAGE_BRIGHT", message="The image is very bright. Check for glare or washed-out text.")
        )
    if metrics["contrast_stddev"] < settings.contrast_warning:
        notices.append(
            WarningItem(code="LOW_CONTRAST", message="Text contrast is low. Check that all details are readable.")
        )
    if min(width, height) < 500:
        notices.append(
            WarningItem(
                code="LOW_RESOLUTION", message="A higher-resolution capture may improve small text recognition."
            )
        )
    # Resize for bounded contour/OCR cost; transform tracks coordinates back to input.
    scale = min(1.0, 1800.0 / max(width, height))
    resized = cv2.resize(pixels, None, fx=scale, fy=scale) if scale < 1 else pixels
    transform = np.diag([scale, scale, 1.0]).astype(np.float64)
    small_gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(cv2.GaussianBlur(small_gray, (5, 5), 0), 50, 150)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    detected = False
    corrected = False
    boundary = None
    image_area = resized.shape[0] * resized.shape[1]
    card_candidates = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:10]:
        approximation = cv2.approxPolyDP(contour, 0.02 * cv2.arcLength(contour, True), True)
        area = cv2.contourArea(approximation)
        if len(approximation) != 4 or not cv2.isContourConvex(approximation) or not 0.06 < area / image_area < 0.98:
            continue
        corners = _ordered_corners(approximation.reshape(4, 2))
        card_width = max(np.linalg.norm(corners[1] - corners[0]), np.linalg.norm(corners[2] - corners[3]))
        card_height = max(np.linalg.norm(corners[3] - corners[0]), np.linalg.norm(corners[2] - corners[1]))
        ratio = card_width / max(card_height, 1)
        if not (1.3 < ratio < 1.95 or 0.51 < ratio < 0.77):
            continue
        if min(card_width, card_height) < 85:
            continue
        card_candidates.append((corners, card_width, card_height, area))
    # Choosing the largest rectangle first can silently discard another card.
    # Preserve the whole frame when separate plausible rectangles exist. Their
    # shape alone never declares multiple identities: downstream OCR must still
    # establish credential titles/fields in both regions.
    crop_deferred = False
    for index, (first, _, _, first_area) in enumerate(card_candidates):
        for second, _, _, second_area in card_candidates[index + 1 :]:
            intersection, _ = cv2.intersectConvexConvex(first, second)
            if intersection / max(1, min(first_area, second_area)) < 0.1:
                crop_deferred = True
                break
        if crop_deferred:
            break
    for corners, card_width, card_height, area in card_candidates:
        if crop_deferred or area / image_area <= 0.35 or min(card_width, card_height) < 160:
            continue
        out_width, out_height = int(card_width), int(card_height)
        destination = np.array(
            [[0, 0], [out_width - 1, 0], [out_width - 1, out_height - 1], [0, out_height - 1]], dtype=np.float32
        )
        perspective = cv2.getPerspectiveTransform(corners, destination)
        boundary = (corners / scale).astype(float).tolist()
        resized = cv2.warpPerspective(resized, perspective, (out_width, out_height))
        transform = perspective @ transform
        detected = corrected = True
        break
    if not detected:
        notices.append(
            WarningItem(
                code="DOCUMENT_REGION_UNCONFIRMED",
                message="Card edges were not confidently detected. Check that the entire license front is visible.",
            )
        )
    return PreparedImage(
        resized,
        width,
        height,
        np.linalg.inv(transform),
        {
            "metrics": metrics,
            "warnings": [w.model_dump() for w in notices],
            "document_detected": detected,
            "perspective_corrected": corrected,
            "preprocessing": {
                "original_dimensions": {"width": width, "height": height},
                "processed_dimensions": {"width": resized.shape[1], "height": resized.shape[0]},
                "original_frame": "EXIF-oriented upload",
                "processed_frame": "processed_document",
                "document_boundary_original": boundary,
                "initial_crop_deferred": crop_deferred,
                "candidate_card_regions_original": [
                    (corners / scale).astype(float).tolist() for corners, *_ in card_candidates
                ],
                "original_to_processed": transform.tolist(),
                "processed_to_original": np.linalg.inv(transform).tolist(),
                "orientation": "EXIF only; no inferred whole-document rotation",
                "applied_operations": (["downscale"] if scale < 1 else []) + (["perspective"] if corrected else []),
            },
        },
        pixels,
    )


def map_bbox_to_original(bbox, prepared):
    points = np.asarray(bbox, dtype=np.float32).reshape(1, -1, 2)
    mapped = cv2.perspectiveTransform(points, prepared.inverse_transform).reshape(-1, 2)
    mapped[:, 0] = np.clip(mapped[:, 0], 0, prepared.width)
    mapped[:, 1] = np.clip(mapped[:, 1], 0, prepared.height)
    return mapped.astype(float).tolist()
