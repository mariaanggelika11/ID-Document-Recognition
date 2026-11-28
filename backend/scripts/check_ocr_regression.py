"""Run real local OCR against authored specimens and an optional supplied Maryland example.

Expected annotations are test assertions, never production output. Original uploads
are read in place and full diagnostic responses go only to a private temp directory.
"""

import argparse
import json
import mimetypes
import os
import sys
import tempfile
import uuid
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import Settings
from app.ocr.engine import PaddleEngine
from app.services.recognition import RecognitionService
from create_camera_regression import camera_scene
from create_ocr_regression_fixtures import create


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maryland-example", type=Path)
    parser.add_argument(
        "--camera-scenes", action="store_true", help="Also test simulated phone/news framing with real OCR"
    )
    parser.add_argument("--report", type=Path, default=Path("/private/tmp/clearline-ocr-regression-summary.json"))
    parser.add_argument(
        "--fixtures", type=Path, default=Path(__file__).resolve().parents[1] / "tests/fixtures/ocr-regression"
    )
    args = parser.parse_args()
    manifest = create(args.fixtures)
    cases = [(sample, args.fixtures / sample["image_path"]) for sample in manifest["samples"]]
    if args.maryland_example:
        expected = dict(manifest["samples"][0]["expected"]["fields"])
        # The supplied photo's classification/restrictions are not assumptions
        # used to populate fields. Only the clearly annotated regression targets count.
        for key in ("license_class", "restrictions", "endorsements"):
            expected.pop(key)
        cases.append(
            (
                {
                    "id": "supplied-maryland-example",
                    "data_category": "user_supplied_example",
                    "expected": {
                        "issuing_jurisdiction": "MD",
                        "document_type": "US_DRIVER_LICENSE",
                        "fields": expected,
                    },
                },
                args.maryland_example,
            )
        )
    if args.camera_scenes:
        cases += [
            (dict(sample, id=sample["id"] + "-camera-scene", camera_scene=True), path) for sample, path in list(cases)
        ]
    engine = PaddleEngine(Settings())
    service = RecognitionService(Settings(), engine)
    private = Path(tempfile.mkdtemp(prefix="clearline-ocr-regression-"))
    results = []
    for sample, path in cases:
        media_type = mimetypes.guess_type(path.name)[0]
        if sample.get("camera_scene"):
            encoded, payload = cv2.imencode(".jpg", camera_scene(path), [cv2.IMWRITE_JPEG_QUALITY, 92])
            assert encoded
            payload, media_type = payload.tobytes(), "image/jpeg"
        else:
            payload = path.read_bytes()
        result = service.recognize(payload, media_type, str(uuid.uuid4()), True)
        full = private / (sample["id"] + ".json")
        descriptor = os.open(full, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w") as handle:
            handle.write(result.model_dump_json(indent=2))
        expected = sample["expected"]
        comparisons = {
            key: {
                "expected": truth,
                "actual": result.fields[key].value,
                "raw_value": result.fields[key].raw_value,
                "status": result.fields[key].status,
                "matches": result.fields[key].value == truth,
            }
            for key, truth in expected["fields"].items()
        }
        matches = sum(item["matches"] for item in comparisons.values())
        passed = (
            matches == len(comparisons)
            and result.issuing_jurisdiction.code == expected["issuing_jurisdiction"]
            and result.document_type == expected["document_type"]
        )
        results.append(
            {
                "case": sample["id"],
                "category": sample["data_category"],
                "camera_scene_simulated": bool(sample.get("camera_scene")),
                "passed": passed,
                "ocr_lines": len(result.evidence),
                "matching_annotated_fields": matches,
                "annotated_field_count": len(comparisons),
                "comparisons": comparisons,
                "issuing_jurisdiction": result.issuing_jurisdiction.code,
                "processing": result.processing,
                "requires_review": result.requires_review,
                "warnings": [item.code for item in result.warnings],
            }
        )
        print(
            f"{sample['id']}: {matches}/{len(comparisons)} annotated fields; passed={passed}; real engine={engine.name}"
        )
    report = {
        "test_kind": "actual_cpu_ocr_regression",
        "route_mocks": False,
        "notice": "Authored specimens and one supplied example do not validate nationwide card-design coverage.",
        "cases": results,
        "passed": all(item["passed"] for item in results),
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(args.report, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print("Full diagnostic responses saved in a private temporary directory; the source image was not copied.")
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
