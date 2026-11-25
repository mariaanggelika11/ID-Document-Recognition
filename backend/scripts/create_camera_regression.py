"""Render repeatable camera framing from a supplied image, without changing its text.

The default inputs are authored specimens. Never save a user's input/derived
portrait image in the repository; pass a private temporary output directory.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np
from create_ocr_regression_fixtures import font
from PIL import Image, ImageDraw


def camera_scene(card, *, blur=0.35):
    page = Image.new("RGB", (1040, 1400), (244, 241, 236))
    draw = ImageDraw.Draw(page)
    caption_font = font(24)
    draw.text((45, 65), "EXAMPLE NEWS | National desk", font=caption_font, fill=(45, 45, 50))
    draw.text((45, 105), "Updated October 1, 2025 at 5:08 PM", font=caption_font, fill=(65, 65, 70))
    with Image.open(card) as source:
        rgba = source.convert("RGBA")
        image = Image.new("RGBA", rgba.size, "white")
        image.alpha_composite(rgba)
        image = image.convert("RGB")
        image.thumbnail((950, 650), Image.Resampling.LANCZOS)
        page.paste(image, ((1040 - image.width) // 2, 230))
    draw.text((45, 900), "A new driver's license design was shown today.", font=caption_font, fill=(65, 65, 70))
    draw.text((45, 940), "Photo caption: an example credential for the news.", font=caption_font, fill=(65, 65, 70))
    background = np.full((1400, 2000, 3), (65, 70, 76), dtype=np.uint8)
    page_pixels = cv2.cvtColor(np.array(page), cv2.COLOR_RGB2BGR)
    src = np.float32([[0, 0], [1039, 0], [1039, 1399], [0, 1399]])
    dst = np.float32([[520, 10], [1520, 60], [1480, 1390], [460, 1360]])
    matrix = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(page_pixels, matrix, (2000, 1400))
    mask = cv2.warpPerspective(np.full((1400, 1040), 255, np.uint8), matrix, (2000, 1400))
    background[mask > 0] = warped[mask > 0]
    if blur:
        background = cv2.GaussianBlur(background, (3, 3), blur)
    return background


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    written = cv2.imwrite(str(args.output), camera_scene(args.input), [cv2.IMWRITE_JPEG_QUALITY, 92])
    if not written:
        raise OSError("Could not write the camera regression image")
    args.output.chmod(0o600)


if __name__ == "__main__":
    main()
