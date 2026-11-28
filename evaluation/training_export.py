"""Prepare reviewed local OCR annotations for future training; never train a model.

Evaluation permission does not imply training permission. Test-split images are
never exported, and incomplete text-region annotation cannot train a detector.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from evaluation.dataset import DatasetValidationError, load_dataset, resolve_local_path


def inspect(manifest_path: Path, *, allow_synthetic=False) -> dict:
    manifest = load_dataset(manifest_path, require_benchmark_ready=True, check_files=True)
    eligible, blocked = [], []
    for sample in manifest["samples"]:
        reasons = []
        if sample["split"] == "test":
            reasons.append("test_split_never_exported")
        if sample["authorization"].get("training_permitted") is not True:
            reasons.append("training_permission_missing")
        if sample["source_kind"] == "synthetic" and not allow_synthetic:
            reasons.append("synthetic_requires_explicit_opt_in")
        oracle_path = sample.get("diagnostics", {}).get("oracle_path")
        oracle = None
        if oracle_path:
            oracle = json.loads(resolve_local_path(manifest_path, oracle_path).read_text())
            if sample["source_kind"] != "synthetic" and oracle.get("annotation_status") != "human_verified":
                reasons.append("text_regions_not_human_verified")
            if not oracle.get("tokens"):
                reasons.append("no_text_region_annotations")
        else:
            reasons.append("text_regions_missing")
        record = {"id": sample["id"], "split": sample["split"], "reasons": reasons}
        if reasons:
            blocked.append(record)
        else:
            eligible.append({"sample": sample, "oracle": oracle})
    development = sum(item["sample"]["split"] == "development" for item in eligible)
    validation = sum(item["sample"]["split"] == "validation" for item in eligible)
    return {
        "status": "ready_for_export" if development and validation else "not_ready",
        "training_executed": False,
        "development_count": development,
        "validation_count": validation,
        "blocked": blocked,
        "eligible": eligible,
    }


def _private_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as handle:
        handle.write(text)


def export(manifest_path: Path, output: Path, *, detector=False, allow_synthetic=False) -> dict:
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    readiness = inspect(manifest_path, allow_synthetic=allow_synthetic)
    if readiness["status"] != "ready_for_export":
        raise DatasetValidationError("Training export needs permitted development and validation groups.")
    if output.exists():
        raise DatasetValidationError("Choose a new empty export directory; existing data will not be overwritten.")
    # Validate every source and polygon before writing any training files.
    prepared = []
    for entry in readiness["eligible"]:
        sample, oracle = entry["sample"], entry["oracle"]
        if detector and oracle.get("all_text_regions_reviewed") is not True:
            raise DatasetValidationError("Detector export requires all_text_regions_reviewed=true.")
        with Image.open(resolve_local_path(manifest_path, sample["image_path"])) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
        for token in oracle["tokens"]:
            points = np.asarray(token["bbox"], dtype=np.float32)
            if not all(0 <= x <= image.width and 0 <= y <= image.height for x, y in points):
                raise DatasetValidationError("Text quadrilateral exceeds the EXIF-oriented original image.")
            if abs(cv2.contourArea(points)) <= 1 or not cv2.isContourConvex(points):
                raise DatasetValidationError("Text quadrilateral must be a nondegenerate convex ordered polygon.")
            if any(char in token["text"] for char in "\t\r\n"):
                raise DatasetValidationError("Training transcription must be one unambiguous line.")
            if token["text"] == "###":
                raise DatasetValidationError(
                    "Ignored/illegible regions require a separate reviewed export; ### cannot be recognizer truth."
                )
        prepared.append((sample, oracle, image))
    output.mkdir(parents=True, mode=0o700)
    det_lines, rec_lines = {"train": [], "val": []}, {"train": [], "val": []}
    counts = {"train": 0, "val": 0}
    for sample, oracle, image in prepared:
        split = "train" if sample["split"] == "development" else "val"
        image_path = Path("images") / (sample["id"] + ".png")
        (output / image_path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        image.save(output / image_path)
        os.chmod(output / image_path, 0o600)
        regions = []
        pixels = np.array(image)
        for index, token in enumerate(oracle["tokens"]):
            points = np.asarray(token["bbox"], dtype=np.float32)
            width = max(
                2,
                round(
                    max(
                        np.linalg.norm(points[1] - points[0]),
                        np.linalg.norm(points[2] - points[3]),
                    )
                ),
            )
            height = max(
                2,
                round(
                    max(
                        np.linalg.norm(points[3] - points[0]),
                        np.linalg.norm(points[2] - points[1]),
                    )
                ),
            )
            destination = np.float32([[0, 0], [width - 1, 0], [width - 1, height - 1], [0, height - 1]])
            crop = cv2.warpPerspective(
                pixels,
                cv2.getPerspectiveTransform(points, destination),
                (width, height),
            )
            crop_path = Path("crops") / f"{sample['id']}-{index:04d}.png"
            (output / crop_path).parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            Image.fromarray(crop).save(output / crop_path)
            os.chmod(output / crop_path, 0o600)
            rec_lines[split].append(f"{crop_path.as_posix()}\t{token['text']}\n")
            regions.append({"transcription": token["text"], "points": token["bbox"]})
            counts[split] += 1
        if detector:
            det_lines[split].append(image_path.as_posix() + "\t" + json.dumps(regions, ensure_ascii=False) + "\n")
    for split in ("train", "val"):
        _private_text(output / f"rec_{split}.txt", "".join(rec_lines[split]))
        if detector:
            _private_text(output / f"det_{split}.txt", "".join(det_lines[split]))
    summary = {
        "status": "exported_not_trained",
        "training_executed": False,
        "line_counts": counts,
        "detector_annotations_exported": detector,
        "test_split_exported": False,
        "development_images": readiness["development_count"],
        "validation_images": readiness["validation_count"],
    }
    _private_text(output / "export-summary.json", json.dumps(summary, indent=2) + "\n")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--inspect", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--detector", action="store_true")
    parser.add_argument("--allow-synthetic", action="store_true")
    args = parser.parse_args()
    try:
        if args.inspect:
            report = inspect(args.manifest, allow_synthetic=args.allow_synthetic)
            report.pop("eligible")
        else:
            if args.output is None:
                parser.error("Choose --inspect or --output.")
            report = export(
                args.manifest,
                args.output,
                detector=args.detector,
                allow_synthetic=args.allow_synthetic,
            )
    except (DatasetValidationError, OSError, ValueError):
        parser.exit(
            2,
            "Export blocked: verify permission, reviewed text regions, geometry, and grouped development/validation splits.\n",
        )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
