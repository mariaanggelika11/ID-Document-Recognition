"""General photo recovery exercises decoded pixels, geometry and final API fields."""

import io
from copy import deepcopy
from dataclasses import replace

import cv2
import numpy as np
import pytest
from app.core.errors import ServiceError
from app.ocr.robustness import rotate_image
from app.schemas.models import FieldResult, OCRResult
from app.services.recognition import RecognitionService
from app.validation.rules import apply_corrections, validate_result
from conftest import line
from PIL import Image


def _canonical_evidence(*, full_name=False):
    evidence = [
        line("California", x=45, y=20, width=230, id="state"),
        line("DRIVER LICENSE", x=45, y=60, width=250, id="title"),
        line("DL Q-00098765", x=45, y=110, width=300, id="number"),
        line("DOB 06/15/1995", x=45, y=270, width=300, id="dob"),
        line("ISS 01/01/2024", x=45, y=310, width=300, id="issue"),
        line("EXP 01/01/2034", x=45, y=350, width=300, id="expiry"),
        line("123 EXAMPLE ST", x=45, y=400, width=280, id="street"),
        line("EXAMPLE CITY, CA 90210", x=45, y=440, width=400, id="address"),
        line('Height 5-10"', x=45, y=480, width=250, id="height"),
    ]
    if full_name:
        evidence.append(line("FULL NAME: MORGAN ELLIS PARKER", x=45, y=180, width=650, id="full"))
    else:
        evidence.extend(
            [
                line("FN AMINA NOOR", x=45, y=180, width=300, id="given"),
                line("LN AL-SAYED", x=45, y=220, width=300, id="family"),
            ]
        )
    return evidence


def _pixels(evidence):
    pixels = np.full((600, 900, 3), (238, 243, 246), np.uint8)
    # Colored corner marks distinguish every orthogonal orientation without an
    # OCR-model dependency. The rendered text matches the sequenced evidence.
    pixels[:12, :12] = (25, 50, 180)
    pixels[-12:, -12:] = (190, 70, 40)
    for token in evidence:
        x, y = np.asarray(token.bbox, dtype=int).min(axis=0)
        cv2.putText(pixels, token.text, (int(x), int(y + 21)), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (24, 24, 24), 1)
    return pixels


def _payload(pixels):
    output = io.BytesIO()
    Image.fromarray(cv2.cvtColor(pixels, cv2.COLOR_BGR2RGB)).save(output, format="PNG")
    return output.getvalue()


def _map_evidence(evidence, transform):
    mapped = []
    for token in evidence:
        copy = token.model_copy(deep=True)
        copy.bbox = cv2.perspectiveTransform(np.float32(copy.bbox).reshape(1, 4, 2), transform)[0].tolist()
        mapped.append(copy)
    return mapped


class OrientationEngine:
    name = "authored-orientation-engine"
    model_version = "deterministic-pixel-oracle"

    def __init__(self, canonical, complete, partial, upload_transform):
        self.canonical = canonical
        self.complete = complete
        self.partial = _map_evidence(partial, upload_transform)
        self.upload = rotate_image(canonical, 90).pixels
        self.calls = []

    def recognize(self, pixels):
        self.calls.append(pixels.copy())
        if np.array_equal(pixels, self.canonical):
            return deepcopy(self.complete)
        if np.array_equal(pixels, self.upload):
            return deepcopy(self.partial)
        return []

    def recognize_detailed(self, pixels):
        return self.recognize(pixels)


@pytest.fixture
def isolate_regions(monkeypatch):
    # Region localization has its own geometry tests. Here the entire decoded
    # photograph is the document, so orthogonal transforms are isolated.
    monkeypatch.setattr("app.services.document_reading.find_document_regions", lambda *_args, **_kwargs: [])


def test_sideways_capture_recovers_names_even_when_issuer_and_two_critical_values_were_read(settings, isolate_regions):
    complete = _canonical_evidence()
    canonical = _pixels(complete)
    upload = rotate_image(canonical, 90)
    partial = [item for item in complete if item.id in {"state", "title", "number", "dob"}]
    engine = OrientationEngine(canonical, complete, partial, upload.forward_transform)
    service = RecognitionService(
        replace(settings, robust_retry_enabled=True, attribute_retry_enabled=False, max_reading_attempts=7), engine
    )
    result = service.recognize(_payload(upload.pixels), "image/png", "sideways-known-issuer", True)

    assert result.document_type == "US_DRIVER_LICENSE"
    assert result.issuing_jurisdiction.code == "CA"
    assert result.fields["first_name"].value == "AMINA NOOR"
    assert result.fields["last_name"].value == "AL-SAYED"
    assert result.fields["date_of_birth"].value == "1995-06-15"
    assert result.fields["expiration_date"].value == "2034-01-01"
    assert result.processing["robust_reading"]["selected"] is True
    assert result.processing["reading_inference_count"] == len(engine.calls)
    assert len(engine.calls) <= 7
    assert result.image == {"width": 600, "height": 900}
    metadata = result.quality["preprocessing"]
    assert metadata["rotation_degrees_clockwise"] == 270
    assert metadata["processed_dimensions"] == {"width": 900, "height": 600}
    assert np.allclose(metadata["original_to_processed"], np.linalg.inv(upload.forward_transform))
    assert np.allclose(metadata["processed_to_original"], upload.forward_transform)
    by_id = {item.id: item for item in complete}
    for token in result.evidence:
        expected = cv2.perspectiveTransform(
            np.float32(by_id[token.id].bbox).reshape(1, 4, 2), upload.forward_transform
        )[0]
        assert np.allclose(token.bbox, expected, atol=0.001)
        assert np.allclose(token.processed_bbox, by_id[token.id].bbox, atol=0.001)
        assert np.allclose(token.normalized_bbox, np.asarray(by_id[token.id].bbox) / [900, 600], atol=0.001)
        assert all(0 <= x <= 600 and 0 <= y <= 900 for x, y in token.bbox)
    result_by_id = {item.id: item for item in result.evidence}
    for value in result.fields.values():
        assert value.bounding_boxes == [result_by_id[key].bbox for key in value.evidence_ids]


def test_complete_explicit_full_name_needs_no_invented_components_or_redundant_retries(settings, isolate_regions):
    complete = _canonical_evidence(full_name=True)
    canonical = _pixels(complete)
    engine = OrientationEngine(canonical, complete, [], np.eye(3))
    service = RecognitionService(replace(settings, robust_retry_enabled=True, attribute_retry_enabled=False), engine)
    result = service.recognize(_payload(canonical), "image/png", "full-name-representation", True)

    assert result.fields["full_name"].value == "MORGAN ELLIS PARKER"
    for key in ["first_name", "middle_name", "given_names", "last_name"]:
        assert result.fields[key].value is None
    assert result.validation["critical_fields"] == ["license_number", "full_name", "date_of_birth", "expiration_date"]
    assert not {"MISSING_FIRST_NAME", "MISSING_LAST_NAME"} & {item.code for item in result.warnings}
    assert len(engine.calls) == 1
    assert result.processing["robust_reading"]["attempted"] == 0


def test_failed_extra_reading_respects_budget_and_preserves_original_values_and_coordinates(settings, isolate_regions):
    complete = _canonical_evidence()
    partial = [item for item in complete if item.id in {"state", "title", "number", "dob"}]

    class FailingEngine:
        name = "authored-failing-extra-read"
        model_version = "first-pass-only"

        def __init__(self):
            self.calls = 0

        def recognize(self, _pixels):
            self.calls += 1
            if self.calls == 1:
                return deepcopy(partial)
            raise ServiceError("OCR_INFERENCE_FAILED", "Injected retry failure")

        recognize_detailed = recognize

    engine = FailingEngine()
    service = RecognitionService(
        replace(settings, robust_retry_enabled=True, attribute_retry_enabled=False, max_reading_attempts=2), engine
    )
    result = service.recognize(_payload(_pixels(complete)), "image/png", "bounded-failure", True)
    assert engine.calls == 2
    assert result.processing["reading_inference_count"] == 2
    assert result.processing["robust_reading"]["selected"] is False
    assert result.fields["license_number"].value == "Q-00098765"
    assert result.fields["date_of_birth"].value == "1995-06-15"
    assert result.fields["first_name"].value is None
    assert result.fields["last_name"].value is None
    assert {item.id for item in result.evidence} == {item.id for item in partial}
    for original, actual in zip(partial, result.evidence):
        assert np.allclose(actual.bbox, original.bbox)
    assert "IMAGE_RETRY_INCOMPLETE" in {item.code for item in result.warnings}
    assert result.requires_review is True


def test_validation_and_unrelated_user_correction_preserve_date_and_height_consensus_provenance():
    consensus = {
        "status": "agreement",
        "primary_model": "model-a",
        "alternate_model": "model-b",
        "scores_calibrated": False,
    }
    result = OCRResult(
        request_id="preserved-model-comparison", document_type="US_DRIVER_LICENSE", image={"width": 900, "height": 600}
    )
    result.fields["date_of_birth"] = FieldResult(
        value="06/15/1995",
        raw_value="06/15/1995",
        status="extracted",
        evidence_ids=["dob"],
        normalization={"model_consensus": deepcopy(consensus)},
    )
    result.fields["height"] = FieldResult(
        value='5-10"',
        raw_value='5-10"',
        status="extracted",
        evidence_ids=["height"],
        normalization={"model_consensus": deepcopy(consensus)},
    )
    first = validate_result(result)
    second = validate_result(first)
    reviewed = apply_corrections(second, {"license_number": "Q-00098766"})
    for key, normalized in [("date_of_birth", "1995-06-15"), ("height", "5'10\"")]:
        value = reviewed.fields[key]
        assert value.value == normalized
        assert value.normalization["model_consensus"] == consensus
        assert value.evidence_ids == [key if key == "height" else "dob"]
        assert value.raw_value == ("06/15/1995" if key == "date_of_birth" else '5-10"')


def test_two_model_service_retains_observed_word_breaks_and_date_provenance_through_final_validation(
    settings, isolate_regions
):
    primary = _canonical_evidence()
    primary = [item.model_copy(deep=True) for item in primary]
    next(item for item in primary if item.id == "given").text = "FN AMINANOOR"
    alternate = _canonical_evidence()
    canonical = _pixels(primary)

    class PairedEngine:
        name = "authored-paired-reading"
        model_version = "fixture-primary-v1"
        alternative_model_version = "fixture-secondary-v1"

        def __init__(self):
            self.calls = []

        def recognize(self, pixels):
            self.calls.append(("primary", pixels.copy()))
            return deepcopy(primary)

        def recognize_alternative(self, pixels):
            self.calls.append(("alternate", pixels.copy()))
            return deepcopy(alternate)

    engine = PairedEngine()
    configured = replace(
        settings,
        robust_retry_enabled=True,
        attribute_retry_enabled=False,
        recognition_model="fixture-primary",
        alternative_recognition_model="fixture-secondary",
        alternative_reading_policy="always",  # Exercise consensus even with an already complete primary reading.
    )
    result = RecognitionService(configured, engine).recognize(_payload(canonical), "image/png", "paired-photo", True)
    assert [method for method, _ in engine.calls] == ["primary", "alternate"]
    assert np.array_equal(engine.calls[0][1], engine.calls[1][1])
    assert result.processing["reading_inference_count"] == 2
    assert result.processing["ocr_inference_count"] == 2
    assert result.fields["first_name"].value == "AMINA NOOR"
    assert result.fields["first_name"].raw_value == "AMINA NOOR"
    assert result.fields["first_name"].status == "needs_review"
    name_provenance = result.fields["first_name"].normalization["model_consensus"]
    assert name_provenance["primary_value"] == "AMINANOOR"
    assert name_provenance["alternate_value"] == "AMINA NOOR"
    assert name_provenance["status"] == "whitespace_disagreement"
    assert name_provenance["selected_model"] == "fixture-secondary"
    date = result.fields["date_of_birth"]
    assert date.value == "1995-06-15"
    assert date.raw_value == "06/15/1995"
    assert date.normalization["model_consensus"]["status"] == "agreement"
    assert date.normalization["context_source"] == "document_type:US_DRIVER_LICENSE"
    assert result.fields["height"].value == "5'10\""
    assert result.fields["height"].normalization["method"] == "field_specific_feet_inches"
    assert result.fields["middle_name"].value is None
    ids = [item.id for item in result.evidence]
    assert len(ids) == len(set(ids))
    assert {"given", "alt-given"}.issubset(result.fields["first_name"].evidence_ids)
    by_id = {item.id: item for item in result.evidence}
    for field in result.fields.values():
        assert field.bounding_boxes == [by_id[key].bbox for key in field.evidence_ids]
    assert result.diagnostics["normalization"]["date_of_birth"]["details"]["model_consensus"]["status"] == "agreement"


def test_unavailable_second_model_returns_original_reading_with_review_warning(settings, isolate_regions):
    primary = _canonical_evidence()

    class UnavailableAlternate:
        name = "authored-unavailable-alternate"
        model_version = "fixture-primary-v1"

        def __init__(self):
            self.calls = 0

        def recognize(self, _pixels):
            self.calls += 1
            return deepcopy(primary)

        def recognize_alternative(self, _pixels):
            self.calls += 1
            raise ServiceError("OCR_ENGINE_UNAVAILABLE", "Injected alternate-model failure")

    engine = UnavailableAlternate()
    configured = replace(
        settings,
        robust_retry_enabled=True,
        attribute_retry_enabled=False,
        recognition_model="fixture-primary",
        alternative_recognition_model="fixture-secondary",
        alternative_reading_policy="always",  # Explicit failure injection into the secondary path.
    )
    result = RecognitionService(configured, engine).recognize(
        _payload(_pixels(primary)), "image/png", "alternate-unavailable", True
    )
    assert engine.calls == 2
    assert result.processing["reading_inference_count"] == 2
    assert result.fields["first_name"].value == "AMINA NOOR"
    assert result.fields["last_name"].value == "AL-SAYED"
    assert {item.id for item in result.evidence} == {item.id for item in primary}
    assert result.processing["model_consensus"] == []
    assert "SECONDARY_READING_UNAVAILABLE" in {item.code for item in result.warnings}
    assert result.requires_review is True


@pytest.mark.parametrize("upload_degrees,maximum_calls", [(90, 7), (270, 3)])
def test_multiple_cards_discovered_after_rotation_clear_identity_and_stop_all_reading(
    monkeypatch, settings, upload_degrees, maximum_calls
):
    from app.preprocessing.regions import DocumentRegion

    single = _canonical_evidence()
    first = _map_evidence(single, np.array([[0.45, 0, 12], [0, 0.45, 20], [0, 0, 1]], dtype=float))
    second = _map_evidence(single, np.array([[0.45, 0, 460], [0, 0.45, 20], [0, 0, 1]], dtype=float))
    for item in second:
        item.id += "-second"
    complete = first + second
    canonical = _pixels(complete)
    upload = rotate_image(canonical, upload_degrees)
    partial = [item for item in first if item.id in {"state", "title", "number", "dob"}]

    class AmbiguousEngine(OrientationEngine):
        def __init__(self):
            super().__init__(canonical, complete, partial, upload.forward_transform)
            self.upload = upload.pixels
            self.ambiguity_discovered = False
            self.calls_at_discovery = None

        def recognize(self, pixels):
            assert not self.ambiguity_discovered, "No further OCR may select an identity after multiple cards are found"
            return super().recognize(pixels)

        def recognize_alternative(self, _pixels):
            raise AssertionError("An alternate recognizer may not repopulate ambiguous identity fields")

    engine = AmbiguousEngine()

    def regions(pixels, _evidence, **_kwargs):
        if not np.array_equal(pixels, canonical):
            return []
        engine.ambiguity_discovered = True
        engine.calls_at_discovery = len(engine.calls)
        result = []
        for left in [12, 460]:
            result.append(
                DocumentRegion(
                    polygon=[[left, 20], [left + 405, 20], [left + 405, 290], [left, 290]],
                    original_to_region=np.eye(3),
                    region_to_original=np.eye(3),
                    width=405,
                    height=270,
                    score=0.9,
                    source="contour",
                    reasons=("license_title_inside_region", "credential_field_cluster"),
                    evidence_ids=(),
                    ambiguous=True,
                )
            )
        return result

    def forbidden_attributes(*_args, **_kwargs):
        raise AssertionError("Short-attribute retries must be skipped after ambiguity is discovered")

    monkeypatch.setattr("app.services.document_reading.find_document_regions", regions)
    monkeypatch.setattr("app.services.recognition.refine_short_attributes", forbidden_attributes)
    configured = replace(
        settings, robust_retry_enabled=True, attribute_retry_enabled=True, max_reading_attempts=maximum_calls
    )
    result = RecognitionService(configured, engine).recognize(
        _payload(upload.pixels), "image/png", "rotated-multiple-cards", True
    )
    assert engine.ambiguity_discovered is True
    assert len(engine.calls) == engine.calls_at_discovery
    assert result.processing["document_region_reread"]["ambiguous"] is True
    assert result.processing["attribute_retry_count"] == 0
    assert result.processing["model_consensus"] == []
    assert all(field.value is None and field.bounding_boxes == [] for field in result.fields.values())
    assert result.issuing_jurisdiction.code is None
    assert "MULTIPLE_DOCUMENT_REGIONS" in {item.code for item in result.warnings}
    assert result.requires_review is True
