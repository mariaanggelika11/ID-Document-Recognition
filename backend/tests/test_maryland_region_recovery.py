"""Bounded Maryland pixel rereads preserve evidence, pixels and primary fields."""

from copy import deepcopy
from dataclasses import replace

import cv2
import numpy as np
import pytest
from app.core.errors import ServiceError
from app.ocr.maryland_recovery import maryland_data_region, recover_maryland_rows
from app.preprocessing.images import PreparedImage
from app.schemas.models import FieldResult
from app.services.document_reading import read_evidence
from app.services.recognition import RecognitionService
from conftest import FixtureEngine, line


def specimen(*, issuer="MARYLAND", title="DRIVER LICENSE", native_scale=1):
    pixels = np.zeros((700, 1000, 3), dtype=np.uint8)
    native = np.full((700 * native_scale, 1000 * native_scale, 3), [31, 143, 219], dtype=np.uint8)
    prepared = PreparedImage(
        pixels,
        1000 * native_scale,
        700 * native_scale,
        np.diag([native_scale, native_scale, 1.0]),
        {},
        native,
    )
    evidence = [
        line(issuer, x=40, y=10, width=270, id="issuer"),
        line(title, x=40, y=45, width=320, id="title"),
        line("Customer identifier", x=300, y=115, width=230, id="number-label"),
        line("Q-004-731-095-117", x=300, y=148, width=300, id="number"),
        line("HART", x=300, y=228, width=100, id="unassigned-family"),
        line("MIRA JOY", x=300, y=286, width=150, id="unassigned-given"),
        line("Address", x=300, y=350, width=110, id="address-label"),
        line("420 EXAMPLE ROAD", x=300, y=384, width=270, id="street"),
        line("HARBOR CITY MD 21230", x=300, y=418, width=300, id="locality"),
        line("02/18/1986", x=300, y=500, width=150, id="unassigned-dob"),
        line("03/22/2035", x=650, y=500, width=150, id="unassigned-expiry"),
    ]
    return prepared, read_evidence(evidence, pixels, True)


def recovered_rows(*, with_labels=True, label_score=0.99):
    result = [
        line("HART", x=300, y=228, width=100, id="family-value"),
        line("MIRA JOY", x=300, y=286, width=150, id="given-value"),
        line("02/18/1986", x=300, y=500, width=150, id="dob-value"),
        line("03/22/2035", x=650, y=500, width=150, id="expiry-value"),
    ]
    if with_labels:
        result += [
            line("Family name", x=300, y=198, width=150, confidence=label_score, id="family-label"),
            line("Given names", x=300, y=256, width=150, confidence=label_score, id="given-label"),
            line("Date of birth", x=300, y=470, width=165, confidence=label_score, id="dob-label"),
            line("Date of exp", x=650, y=470, width=150, confidence=label_score, id="expiry-label"),
        ]
    return result


class Reader:
    remaining = 7

    def __init__(self, prepared, reading, rows=None, *, outside=False, fail=False):
        proposal = maryland_data_region(prepared, reading)
        assert proposal is not None
        self.pixels, inverse, _ = proposal
        forward = np.linalg.inv(inverse)
        self.items = []
        self.calls = 0
        self.fail = fail
        for item in rows if rows is not None else recovered_rows():
            points = cv2.perspectiveTransform(np.float32(item.bbox).reshape(1, 4, 2), forward)[0]
            if outside:
                points += self.pixels.shape[1] * 2
            self.items.append(item.model_copy(update={"bbox": points.tolist()}, deep=True))

    def recognize_attribute(self, pixels):
        self.calls += 1
        assert pixels.shape == self.pixels.shape
        if self.fail:
            raise ServiceError("OCR_INFERENCE_FAILED", "Synthetic reader failure")
        np.testing.assert_array_equal(pixels[pixels.shape[0] // 2, pixels.shape[1] // 2], [143, 143, 143])
        return deepcopy(self.items)


def test_proposal_transform_matches_the_actual_native_pixels_not_only_the_output_shape():
    prepared, reading = specimen(native_scale=2)
    y, x = np.indices(prepared.original_pixels.shape[:2])
    prepared.original_pixels[:, :, 0] = x // 8
    prepared.original_pixels[:, :, 1] = y // 8
    pixels, inverse, region = maryland_data_region(prepared, reading)
    point = np.float32([[[round(pixels.shape[1] * 0.37), round(pixels.shape[0] * 0.61)]]])
    processed_point = cv2.perspectiveTransform(point, inverse)
    source_point = cv2.perspectiveTransform(processed_point, prepared.inverse_transform)[0, 0]
    expected = prepared.original_pixels[round(float(source_point[1])), round(float(source_point[0]))]
    observed = pixels[round(float(point[0, 0, 1])), round(float(point[0, 0, 0]))]
    np.testing.assert_allclose(observed, expected, atol=2)
    assert region[0][0] > 200 and region[0][1] < 115
    assert region[2][0] > 800 and region[2][1] > 524


@pytest.mark.parametrize("native_scale", [1, 2])
def test_one_native_pixel_reread_recovers_labeled_fields_and_maps_real_boxes(native_scale):
    prepared, reading = specimen(native_scale=native_scale)
    original_fields = deepcopy(reading.fields)
    original_evidence = deepcopy(reading.evidence)
    reader = Reader(prepared, reading)
    result, details = recover_maryland_rows(reader, prepared, reading, include_diagnostics=True)
    assert reader.calls == details["attempted"] == 1
    assert details["selected"] is True
    assert reading.fields == original_fields and reading.evidence == original_evidence
    assert result.fields["license_number"] == original_fields["license_number"]
    assert result.fields["street_address"] == original_fields["street_address"]
    expected = {
        "last_name": "HART",
        "given_names": "MIRA JOY",
        "date_of_birth": "02/18/1986",
        "expiration_date": "03/22/2035",
    }
    for key, value in expected.items():
        assert result.fields[key].value == result.fields[key].raw_value == value
        assert result.fields[key].status == "needs_review"
        assert result.fields[key].normalization["maryland_row_recovery"]["characters_inferred"] is False
        assert set(result.fields[key].evidence_ids) <= {item.id for item in result.evidence}
    assert result.fields["first_name"].value is None and result.fields["middle_name"].value is None
    new = [item for item in result.evidence if item.id.startswith("md-row-")]
    assert new and all(0 <= x <= 1000 and 0 <= y <= 700 for item in new for x, y in item.bbox)
    reread_family = next(item for item in new if item.text == "Family name")
    np.testing.assert_allclose(reread_family.bbox, [[300, 198], [450, 198], [450, 222], [300, 222]], atol=0.01)
    assert np.all(prepared.pixels == 0)


@pytest.mark.parametrize("cause", ["other_issuer", "unresolved_issuer", "state_id", "no_second_anchor", "no_budget"])
def test_unsupported_or_unestablished_context_does_not_invoke_ocr(cause):
    prepared, reading = specimen(
        issuer="VIRGINIA" if cause == "other_issuer" else "UNREADABLE" if cause == "unresolved_issuer" else "MARYLAND",
        title="IDENTIFICATION CARD" if cause == "state_id" else "DRIVER LICENSE",
    )
    if cause == "no_second_anchor":
        reading.fields["street_address"] = FieldResult()

    class Never:
        remaining = 0 if cause == "no_budget" else 7

        def recognize_attribute(self, _pixels):
            raise AssertionError("Ineligible context must not spend an OCR call")

    result, details = recover_maryland_rows(Never(), prepared, reading)
    assert result is reading and details["attempted"] == 0 and not details["selected"]


def test_complete_critical_values_do_not_trigger_a_speculative_reread():
    prepared, reading = specimen()
    for key, value in {
        "last_name": "HART",
        "given_names": "MIRA JOY",
        "date_of_birth": "02/18/1986",
        "expiration_date": "03/22/2035",
    }.items():
        reading.fields[key] = FieldResult(value=value, raw_value=value, status="extracted")
    reader = Reader(prepared, reading)
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and details["attempted"] == reader.calls == 0


def test_failed_reread_leaves_primary_evidence_and_fields_unchanged():
    prepared, reading = specimen()
    original = deepcopy(reading)
    reader = Reader(prepared, reading, fail=True)
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and reader.calls == details["attempted"] == 1
    assert details["selected"] is False and details["reason"] == "reread_failed"
    assert reading.evidence == original.evidence and reading.fields == original.fields


def test_unlabeled_reread_values_do_not_create_names_or_dates_by_row_order():
    prepared, reading = specimen()
    reader = Reader(prepared, reading, recovered_rows(with_labels=False))
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and reader.calls == 1 and not details["selected"]
    assert all(
        not reading.fields[key].value for key in ("given_names", "last_name", "date_of_birth", "expiration_date")
    )


def test_low_confidence_new_labels_cannot_authorize_existing_unassigned_high_score_values():
    prepared, reading = specimen()
    reader = Reader(prepared, reading, recovered_rows(label_score=0.5))
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and reader.calls == 1 and not details["selected"]


def sex_rows(value="F", *, value_score=0.74, label_score=0.99, value_x=500, value_y=500):
    return [
        line("Sex", x=500, y=470, width=40, confidence=label_score, id="sex-label"),
        line(value, x=value_x, y=value_y, width=25, confidence=value_score, id="sex-value"),
    ]


@pytest.mark.parametrize("value", ["M", "F", "X", "U"])
def test_single_typed_sex_glyph_can_be_recovered_with_strong_label_and_alignment(value):
    prepared, reading = specimen()
    reader = Reader(prepared, reading, sex_rows(value))
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert reader.calls == 1 and details["selected"]
    field = result.fields["sex"]
    assert field.value == field.raw_value == value
    assert field.ocr_confidence == 0.74
    assert field.status == "needs_review"
    assert field.normalization["maryland_row_recovery"]["characters_inferred"] is False


@pytest.mark.parametrize("value_score,label_score", [(0.74, 0.9), (0.69, 0.99)])
def test_single_sex_glyph_exception_still_requires_strong_label_and_minimum_value_score(value_score, label_score):
    prepared, reading = specimen()
    reader = Reader(prepared, reading, sex_rows(value_score=value_score, label_score=label_score))
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert reader.calls == 1
    assert result is reading and not details["selected"] and not result.fields["sex"].value


def test_single_sex_glyph_exception_does_not_bridge_a_weakly_associated_right_hand_value():
    prepared, reading = specimen()
    reader = Reader(prepared, reading, sex_rows(value_x=600, value_y=470))
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert reader.calls == 1
    assert result is reading and not details["selected"] and not result.fields["sex"].value


@pytest.mark.parametrize(
    "field,old_value_id,label_id,value_id",
    [
        ("last_name", "unassigned-family", "family-label", "family-value"),
        ("given_names", "unassigned-given", "given-label", "given-value"),
    ],
)
def test_sex_glyph_score_exception_does_not_lower_name_value_requirements(field, old_value_id, label_id, value_id):
    prepared, reading = specimen()
    reading = read_evidence([item for item in reading.evidence if item.id != old_value_id], prepared.pixels, True)
    rows = [item for item in recovered_rows() if item.id in {label_id, value_id}]
    next(item for item in rows if item.id == value_id).confidence = 0.74
    reader = Reader(prepared, reading, rows)
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert reader.calls == 1
    assert result is reading and not details["selected"] and not result.fields[field].value


def test_new_evidence_outside_the_proposed_data_region_is_rejected():
    prepared, reading = specimen()
    reader = Reader(prepared, reading, outside=True)
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and reader.calls == 1
    assert not details["selected"] and details["reason"] == "no_observed_region_text"


@pytest.mark.parametrize(
    "polygon",
    [
        [[100, 100]] * 4,
        [[100, 100], [110, 110], [120, 120], [130, 130]],
        [[100, 100], [140, 140], [100, 140], [140, 100]],
    ],
)
def test_degenerate_reread_quadrilaterals_do_not_supply_new_identity_fields(polygon):
    prepared, reading = specimen()
    reader = Reader(prepared, reading)
    for item in reader.items:
        item.bbox = deepcopy(polygon)
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and reader.calls == 1
    assert not details["selected"] and details["reason"] == "no_observed_region_text"


def test_new_passport_title_in_the_reread_cannot_be_merged_into_a_driver_license():
    prepared, reading = specimen()
    original = deepcopy(reading)
    foreign_title = line("UNITED STATES PASSPORT", x=300, y=180, width=400, id="foreign-title")
    reader = Reader(prepared, reading, [foreign_title, *recovered_rows()])
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert result is reading and reader.calls == 1
    assert not details["selected"] and details["reason"] == "reread_document_scope_disagreement"
    assert reading.fields == original.fields and reading.evidence == original.evidence


@pytest.mark.parametrize("fresh_address_label", [False, True])
def test_locality_requires_an_observed_address_label_in_primary_or_reread(fresh_address_label):
    prepared, reading = specimen()
    evidence = [item for item in reading.evidence if item.id not in {"address-label", "locality"}]
    # Keep two independent typed associations for the Maryland context while
    # the street itself is only an unlabeled shape candidate.
    evidence.append(line("Classifications: C", x=650, y=450, width=230, id="class"))
    reading = read_evidence(evidence, prepared.pixels, True)
    assert reading.fields["street_address"].extraction_method == "street_shape"
    rows = recovered_rows() + [line("HARBOR CITY MD 21230", x=300, y=418, width=300, id="new-locality")]
    if fresh_address_label:
        rows.append(line("Address", x=300, y=350, width=110, id="new-address-label"))
    reader = Reader(prepared, reading, rows)
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert reader.calls == 1 and details["selected"]
    assert result.fields["street_address"] == reading.fields["street_address"]
    expected = {"city": "HARBOR CITY", "state": "MD", "zip_code": "21230"}
    for key, value in expected.items():
        assert result.fields[key].value == (value if fresh_address_label else None)


def test_primary_values_remain_authoritative_when_the_reread_disagrees():
    prepared, reading = specimen()
    original_number = reading.fields["license_number"].model_dump()
    conflicting_number = line("Customer identifier: Q-999-999-999-999", x=300, y=148, width=510, id="different-number")
    reader = Reader(prepared, reading, [conflicting_number, *recovered_rows()])
    result, details = recover_maryland_rows(reader, prepared, reading)
    assert details["selected"]
    number = result.fields["license_number"]
    for key in ("value", "raw_value", "evidence_ids", "source"):
        assert getattr(number, key) == original_number[key]
    assert number.status == "needs_review"
    conflict = number.normalization["maryland_row_conflict"]
    assert conflict["primary_value"] == original_number["value"]
    assert conflict["reread_value"] == "Q-999-999-999-999"
    assert conflict["characters_inferred"] is False
    assert conflict["reread_evidence_ids"]
    assert set(conflict["reread_evidence_ids"]) <= {item.id for item in result.evidence}
    assert result.fields["given_names"].value == "MIRA JOY"


def test_explicitly_unsupported_flag_stops_reread_even_with_old_license_metadata():
    prepared, reading = specimen()
    reader = Reader(prepared, reading)
    result, details = recover_maryland_rows(reader, prepared, replace(reading, unsupported=True))
    assert result.unsupported and details["attempted"] == reader.calls == 0


def test_disabling_robust_retries_skips_maryland_region_recovery_in_the_service(settings, image_bytes, monkeypatch):
    _, reading = specimen()

    def forbidden(*_args, **_kwargs):
        raise AssertionError("OCR_ROBUST_RETRY_ENABLED=false must skip the Maryland reread")

    monkeypatch.setattr("app.services.recognition.recover_maryland_rows", forbidden)
    monkeypatch.setattr("app.services.document_reading.find_document_regions", lambda *_args, **_kwargs: [])
    monkeypatch.setattr("app.services.recognition.extract_images", lambda *_args, **_kwargs: [])
    service = RecognitionService(
        replace(settings, robust_retry_enabled=False, attribute_retry_enabled=False), FixtureEngine(reading.evidence)
    )
    result = service.recognize(image_bytes, "image/png", "disabled-maryland-retry")
    assert result.processing["maryland_row_recovery"]["attempted"] == 0
    assert result.processing["ocr_inference_count"] == 1
    assert result.fields["license_number"].value == "Q-004-731-095-117"
    assert result.fields["given_names"].value is None
