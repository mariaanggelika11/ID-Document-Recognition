import io

import cv2
import numpy as np
from PIL import Image

from app.preprocessing.images import map_bbox_to_original, prepare_image


def test_perspective_mapping_and_original_are_preserved(settings):
    source = np.full((1200, 2000, 3), 45, dtype=np.uint8)
    corners = np.array([[300, 200], [1700, 120], [1800, 980], [200, 1050]], dtype=np.int32)
    cv2.fillConvexPoly(source, corners, (235, 235, 235))
    cv2.polylines(source, [corners], True, (10, 10, 10), 5)
    buffer = io.BytesIO()
    Image.fromarray(source).save(buffer, "PNG")
    prepared = prepare_image(buffer.getvalue(), "image/png", settings)
    assert prepared.original_pixels.shape == source.shape
    assert prepared.original_pixels is not prepared.pixels
    assert prepared.quality["perspective_corrected"] is True
    metadata = prepared.quality["preprocessing"]
    assert metadata["original_dimensions"] == {"width": 2000, "height": 1200}
    forward = np.asarray(metadata["original_to_processed"])
    inverse = np.asarray(metadata["processed_to_original"])
    assert np.allclose(forward @ inverse, np.eye(3), atol=1e-6)
    height, width = prepared.pixels.shape[:2]
    mapped = map_bbox_to_original([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]], prepared)
    assert np.allclose(mapped, metadata["document_boundary_original"], atol=2)
    assert metadata["processed_dimensions"] == {"width": width, "height": height}
