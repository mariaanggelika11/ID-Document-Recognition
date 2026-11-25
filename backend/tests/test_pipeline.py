import io
from dataclasses import replace

import numpy as np
import pytest
from conftest import line
from PIL import Image

from app.classification.jurisdictions import STATES, classify_jurisdiction, coverage_registry
from app.core.errors import ServiceError
from app.extraction.spatial import document_kind, extract_fields
from app.preprocessing.images import PreparedImage, map_bbox_to_original, prepare_image
from app.profiles.loader import select_profile
from app.schemas.models import FieldResult, Jurisdiction, OCRResult
from app.validation.rules import apply_corrections, normalize_date, validate_result


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("06/15/1995", "1995-06-15"),
        ("1995-06-15", "1995-06-15"),
        ("2/29/2024", "2024-02-29"),
        ("2/29/2023", None),
        ("13/01/1995", None),
        ("01/02/95", None),
        ("1995-13-01", None),
    ],
)
def test_date_normalization(raw, expected):
    assert normalize_date(raw) == expected


def test_registry_is_not_validated_coverage():
    assert len(STATES) == 51 and STATES["DC"] == "District of Columbia"
    assert all(row["measured_field_accuracy"] is None and row["profiles"] == [] for row in coverage_registry())


def test_issuer_does_not_use_address():
    assert classify_jurisdiction([line("EXAMPLE CITY, CA 90210", y=300)], 600).code is None
    assert classify_jurisdiction([line("123 California ST", y=20)], 600).code is None
    assert classify_jurisdiction([line("California", y=20), line("DRIVER LICENSE", y=50)], 600).code == "CA"
    assert classify_jurisdiction([line("West Virginia", y=20), line("DRIVER LICENSE", y=50)], 600).code == "WV"


def test_conflicting_headers_remain_unknown():
    assert (
        classify_jurisdiction([line("California", y=20), line("Texas", y=40), line("DRIVER LICENSE", y=80)], 600).code
        is None
    )


def test_spatial_extraction_preserves_leading_zero(synthetic_evidence):
    profile = select_profile(Jurisdiction(code="CA"), synthetic_evidence, 900, 600)
    fields = extract_fields(synthetic_evidence, profile)
    assert fields["license_number"].value == "00012345"
    assert fields["first_name"].value == "SAMPLE"
    assert fields["last_name"].value == "PERSON"
    assert fields["city"].value == "EXAMPLE CITY"
    assert fields["zip_code"].value == "90210"
    assert fields["middle_name"].value is None
    assert fields["real_id_indicator"].value is None
    assert fields["license_number"].confidence is None


def test_spatial_right_and_below_neighbors():
    profile = select_profile(Jurisdiction(), [], 900, 600)
    evidence = [
        line("DOB", x=20, y=100, width=50),
        line("06/15/1995", x=90, y=100, width=150),
        line("LAST NAME", x=20, y=200, width=140),
        line("PERSON", x=20, y=235, width=120),
    ]
    fields = extract_fields(evidence, profile)
    assert fields["date_of_birth"].value == "06/15/1995"
    assert fields["last_name"].value == "PERSON"


def test_multiple_labels_are_separated():
    profile = select_profile(Jurisdiction(), [], 900, 600)
    fields = extract_fields([line("DOB 06/15/1995 EXP 01/01/2030", width=600)], profile)
    assert fields["date_of_birth"].value == "06/15/1995"
    assert fields["expiration_date"].value == "01/01/2030"


def test_unlabeled_name_is_not_invented():
    profile = select_profile(Jurisdiction(), [], 900, 600)
    fields = extract_fields([line("SAMPLE PERSON")], profile)
    assert fields["first_name"].value is None and fields["last_name"].value is None


def test_non_driver_and_no_document_handling():
    assert document_kind([line("DRIVER LICENSE")]) == "US_DRIVER_LICENSE"
    assert document_kind([line("NON DRIVER IDENTIFICATION CARD")]) == "UNKNOWN"
    assert document_kind([line("RESTAURANT RECEIPT")]) == "UNKNOWN"


def test_safe_decode_and_metrics(settings, image_bytes):
    prepared = prepare_image(image_bytes, "image/png", settings)
    assert prepared.width == 900 and prepared.height == 600
    assert "sharpness_laplacian" in prepared.quality["metrics"]
    # Blank/dark heuristics warn rather than rejecting an uncalibrated threshold.
    buf = io.BytesIO()
    Image.new("RGB", (500, 500), "black").save(buf, "PNG")
    prepared = prepare_image(buf.getvalue(), "image/png", settings)
    assert any(w["code"] == "IMAGE_DARK" for w in prepared.quality["warnings"])


@pytest.mark.parametrize(
    "payload,kind,code",
    [
        (b"bad", "image/png", "INVALID_IMAGE"),
        (b"", "image/png", "EMPTY_IMAGE"),
        (b"bad", "image/gif", "UNSUPPORTED_MEDIA_TYPE"),
    ],
)
def test_bad_images(settings, payload, kind, code):
    with pytest.raises(ServiceError) as error:
        prepare_image(payload, kind, settings)
    assert error.value.code == code


def test_spoofed_type_and_pixel_limit(settings, image_bytes):
    with pytest.raises(ServiceError) as error:
        prepare_image(image_bytes, "image/jpeg", settings)
    assert error.value.code == "CONTENT_TYPE_MISMATCH"
    with pytest.raises(ServiceError) as error:
        prepare_image(image_bytes, "image/png", replace(settings, max_image_pixels=100))
    assert error.value.code == "IMAGE_TOO_LARGE"


def test_bbox_inverse_transform():
    image = PreparedImage(np.zeros((50, 50, 3)), 100, 100, np.diag([2.0, 2.0, 1.0]), {})
    assert map_bbox_to_original([[0, 0], [50, 0], [50, 50], [0, 50]], image) == [[0, 0], [100, 0], [100, 100], [0, 100]]


def test_manual_correction_preserves_evidence_and_revalidates():
    result = OCRResult(request_id="test", image={"width": 900, "height": 600})
    result.fields["license_number"] = FieldResult(
        value="00012345", raw_value="00012345", status="extracted", evidence_ids=["dl"]
    )
    corrected = apply_corrections(result, {"license_number": "00012346", "date_of_birth": "02/30/1995"})
    assert corrected.fields["license_number"].original_value == "00012345"
    assert corrected.fields["license_number"].raw_value == "00012345"
    assert corrected.fields["license_number"].evidence_ids == ["dl"]
    assert corrected.fields["license_number"].source == "user"
    assert corrected.fields["date_of_birth"].status == "invalid"
    assert corrected.requires_review
    assert result.fields["license_number"].value == "00012345"


def test_validation_does_not_claim_authenticity():
    result = validate_result(OCRResult(request_id="test", image={"width": 900, "height": 600}))
    assert result.validation["document_authenticity_verified"] is False
    assert result.validation["dmv_record_verified"] is False
    assert result.status == "needs_review"
