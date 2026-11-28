"""Fetch one pinned fictitious official specimen for private exploratory checks.

No real identity document is downloaded. The source is a California DMV press
release hosted by the California Attorney General. Annotations remain provisional
until a human has reviewed them; this helper never enables accuracy or training.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

SOURCE = "https://oag.ca.gov/system/files/media/dmv-press-release-dated-10012025.pdf"
POLICY = "https://www.dmv.ca.gov/portal/conditions-of-use/"
SOURCE_SHA256 = "4d3ca089a4a1b4304f2158d20d7fd3d33df0d9fb41e544f9002179738b909a57"
PAGE_SIZE = (3429, 3667)
CROP = (735, 2195, 1625, 2775)
MAX_BYTES = 2 * 1024 * 1024


def build_registry(output: Path) -> dict:
    common = {
        "card_group": "official-ca-2025-sample-janice",
        "issuing_state": "CA",
        "layout_id": "ca-official-2025-press-release",
        "layout_provenance": "Fictitious official DMV sample published October 1, 2025; not population coverage",
        "source_kind": "official_specimen",
        "capture_mode": "digital_render",
        "split": "development",
        "annotation": {
            "status": "machine_transcribed",
            "reviewers": [],
            "notes": "AI visual transcription before inference, not independent human ground truth. License leading I/1 requires adjudication. Overall readability is intentionally not annotated by a human.",
        },
        "authorization": {
            "status": "approved",
            "reference": POLICY,
            "source": SOURCE,
            "license": "DMV Ownership policy generally public domain unless otherwise indicated; private local evaluation of DMV-owned fictitious sample only. Third-party and branding exceptions retained.",
            "evaluation_permitted": True,
            "training_permitted": False,
            "redistribution_permitted": False,
        },
        "expected": {
            "document_type": "US_DRIVER_LICENSE",
            "issuing_jurisdiction": "CA",
            "given_name_field": "given_names",
            "fields": {
                "license_number": None,
                "given_names": "JANICE",
                "last_name": "SAMPLE",
                "date_of_birth": "1957-11-26",
                "expiration_date": "2030-11-26",
                "issue_date": "2025-11-09",
                "sex": "F",
                "license_class": "A",
            },
            "field_visibility": {
                "license_number": "unreadable",
                "given_names": "readable",
                "last_name": "readable",
                "date_of_birth": "readable",
                "expiration_date": "readable",
                "issue_date": "readable",
                "sex": "readable",
                "license_class": "readable",
                "issuing_jurisdiction": "readable",
            },
        },
    }
    samples = []
    for suffix, filename, conditions in (
        (
            "page",
            "ca-dmv-2025-native-page.png",
            ["webpage_raster_in_official_pdf", "small_embedded_specimen"],
        ),
        ("crop", "ca-dmv-2025-specimen.png", ["manual_crop_of_official_specimen"]),
    ):
        sample = json.loads(json.dumps(common))
        sample.update(
            id="official-ca-2025-" + suffix,
            image_path=filename,
            image_sha256=hashlib.sha256((output / filename).read_bytes()).hexdigest(),
            conditions=conditions,
        )
        if suffix == "page":
            sample["diagnostics"] = {"manual_crop": list(CROP)}
        samples.append(sample)
    return {
        "schema_version": "1.0",
        "dataset_id": "official-ca-2025-exploratory",
        "purpose": "Exploratory official-image inference only; draft annotations cannot establish accuracy or real-camera evidence",
        "evaluation_protocol": {"kind": "development"},
        "samples": samples,
    }


def prepare(output: Path, download: bool = False) -> Path:
    if "private" not in output.resolve().parts:
        raise ValueError("Store this evaluation-only sample under a private directory.")
    output.mkdir(parents=True, exist_ok=True)
    source = output / "ca-dmv-press-2025.pdf"
    if download:
        request = Request(SOURCE, headers={"User-Agent": "Clearline-local-evaluation/1.0"})
        with urlopen(request, timeout=30) as response:
            data = response.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
            raise ValueError("Publisher bytes changed; inspect source and rights before updating the pin.")
        source.write_bytes(data)
    if hashlib.sha256(source.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("Pinned source PDF is missing or differs from the reviewed asset.")
    import pypdfium2 as pdfium

    with pdfium.PdfDocument(source) as document:
        page = document[0]
        found = False
        for obj in page.get_objects():
            if not isinstance(obj, pdfium.PdfImage):
                continue
            metadata = obj.get_metadata()
            if (metadata.width, metadata.height) != PAGE_SIZE:
                continue
            image = obj.get_bitmap().to_pil().convert("RGB")
            image.save(output / "ca-dmv-2025-native-page.png")
            image.crop(CROP).save(output / "ca-dmv-2025-specimen.png")
            found = True
            break
        if not found:
            raise ValueError("Reviewed native image not found; do not guess another crop.")
    manifest = output / "ca-2025-specimen.dataset.json"
    manifest.write_text(json.dumps(build_registry(output), indent=2) + "\n")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/private/official-specimens"))
    parser.add_argument(
        "--download",
        action="store_true",
        help="Fetch only the pinned PDF; otherwise inspect the existing local copy",
    )
    args = parser.parse_args()
    try:
        manifest = prepare(args.output_dir, args.download)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Specimen preparation failed: {error}\n")
    print(
        f"Exploratory official-specimen registry: {manifest}. Human review and any further rights review remain required before scored use."
    )


if __name__ == "__main__":
    main()
