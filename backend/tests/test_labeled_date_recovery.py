"""Date crop recovery uses real source geometry with injected OCR contracts only."""

from copy import deepcopy

import numpy as np
import pytest
from app.core.errors import ServiceError
from app.extraction.spatial import extract_fields
from app.ocr.labeled_recovery import recover_missing_labeled_dates
from app.preprocessing.images import PreparedImage
from app.profiles.loader import select_profile
from app.schemas.models import Evidence, FieldResult, Jurisdiction
from app.services.robust_recognition import ReadingBudget
from conftest import line


def specimen(label="Endorsements Date of issue", *, field="issue_date", native_scale=1):
    pixels = np.full((400, 650, 3), 190, np.uint8)
    native = np.full((400 * native_scale, 650 * native_scale, 3), [30, 140, 220], np.uint8)
    inverse = np.diag([native_scale, native_scale, 1.0])
    prepared = PreparedImage(pixels, 650 * native_scale, 400 * native_scale, inverse, {}, native)
    evidence = [
        line("DRIVER LICENSE", x=25, y=20, width=180, id="title"),
        line(label, x=330, y=180, width=210, id="merged-label"),
    ]
    profile = select_profile(Jurisdiction(), evidence)
    return prepared, evidence, {field: FieldResult()}, profile


class Reader:
    def __init__(self, label="Date of issue", value="03/30/2022", score=0.99):
        self.calls, self.label, self.value, self.score = 0, label, value, score
        self.last = None

    def recognize_attribute(self, pixels):
        self.calls += 1
        height, width = pixels.shape[:2]
        self.last = [
            Evidence(
                id="label",
                text=self.label,
                confidence=0.98,
                bbox=[[20, 20], [width - 20, 20], [width - 20, 50], [20, 50]],
            ),
            Evidence(
                id="date",
                text=self.value,
                confidence=self.score,
                bbox=[[22, 65], [width - 18, 65], [width - 18, 100], [22, 100]],
            ),
        ]
        return deepcopy(self.last)

    recognize = recognize_attribute


def run(reader, prepared, evidence, fields, profile, **kwargs):
    return recover_missing_labeled_dates(
        reader,
        prepared,
        evidence,
        fields,
        profile,
        document_type=kwargs.pop("document_type", "US_DRIVER_LICENSE"),
        **kwargs,
    )


def test_merged_label_only_proposes_a_crop_and_recovered_boxes_are_actual_reread_boxes():
    prepared, evidence, fields, profile = specimen()
    original = deepcopy(evidence)
    reader = Reader()
    recovered, events = run(reader, prepared, evidence, fields, profile)
    assert reader.calls == 1 and events[0]["accepted"]
    assert events[0]["label_fragment_hypothesis"] is True
    assert events[0]["label_hypothesis_bbox_processed"][0][0] > 330
    assert evidence == original and fields["issue_date"].value is None
    selected = extract_fields(recovered, profile)["issue_date"]
    assert selected.value == "03/30/2022"
    assert any(item.startswith("labeled-date-issue_date-") for item in selected.evidence_ids)
    additions = recovered[len(evidence) :]
    assert {item.text for item in additions} == {"Date of issue", "03/30/2022"}
    for item in additions:
        assert item.coordinate_space == "processed"
        assert item.bbox != events[0]["label_hypothesis_bbox_processed"]
        assert all(0 <= x <= 650 and 0 <= y <= 400 for x, y in item.bbox)


@pytest.mark.parametrize(
    "key,label,date",
    [("date_of_birth", "Date of birth", "07/01/1985"), ("expiration_date", "Expiration date", "07/01/2030")],
)
def test_other_missing_labeled_dates_use_the_same_typed_reread(key, label, date):
    prepared, evidence, fields, profile = specimen(label, field=key)
    recovered, events = run(Reader(label, date), prepared, evidence, fields, profile)
    assert events[0]["accepted"]
    assert extract_fields(recovered, profile)[key].value == date


@pytest.mark.parametrize(
    "label,value,score",
    [
        ("Expiration date", "03/30/2022", 0.99),
        ("Date of issue", "03/99/2022", 0.99),
        ("Date of issue", "03/30/2022", 0.5),
        ("Date of issue", "", 0.99),
        ("Date of issue Endorsements", "03/30/2022", 0.99),
    ],
)
def test_wrong_ambiguous_label_or_untyped_date_cannot_be_imported(label, value, score):
    prepared, evidence, fields, profile = specimen()
    recovered, events = run(Reader(label, value, score), prepared, evidence, fields, profile)
    assert recovered == evidence and not events[0]["accepted"]


def test_existing_dates_and_no_observed_label_do_not_spend_another_call():
    prepared, evidence, fields, profile = specimen()
    reader = Reader()
    populated = {"issue_date": FieldResult(value="2022-03-30", raw_value="03/30/2022")}
    for source, current in [(evidence, populated), ([evidence[0], line("03/30/2022")], fields)]:
        recovered, events = run(reader, prepared, source, current, profile)
        assert recovered == source and events == []
    assert reader.calls == 0


def test_unknown_or_explicitly_unsupported_inputs_and_reserved_budget_skip_calls():
    prepared, evidence, fields, profile = specimen()
    reader = Reader()
    unsupported = [line("IDENTIFICATION CARD", id="id-title"), *evidence]
    for source, scope, budget, reserve in [
        (evidence, "UNKNOWN", reader, 0),
        (unsupported, "US_DRIVER_LICENSE", reader, 0),
        (evidence, "US_DRIVER_LICENSE", ReadingBudget(reader, 1), 1),
    ]:
        recovered, events = run(budget, prepared, source, fields, profile, document_type=scope, reserve_calls=reserve)
        assert recovered == source and events == []
    assert reader.calls == 0


def test_shared_budget_and_max_attempts_still_allow_only_one_actual_call():
    prepared, evidence, fields, profile = specimen()
    evidence.append(line("DOB", x=50, y=280, width=70, id="second-date-label"))
    fields["date_of_birth"] = FieldResult()
    reader = Reader(label="Unrecognized text")
    budget = ReadingBudget(reader, 7)
    recovered, events = run(budget, prepared, evidence, fields, profile, max_attempts=99)
    assert reader.calls == budget.calls == len(events) == 1
    assert recovered == evidence


def test_retry_failure_does_not_change_original_fields_or_evidence():
    prepared, evidence, fields, profile = specimen()

    class Unavailable(Reader):
        def recognize_attribute(self, _pixels):
            raise ServiceError("OCR_INFERENCE_FAILED", "Unavailable")

    recovered, events = run(Unavailable(), prepared, evidence, fields, profile)
    assert recovered == evidence and fields["issue_date"].value is None
    assert events[0]["reason"] == "retry_failed"


def test_crop_reads_native_pixels_then_maps_back_into_current_processed_coordinates():
    prepared, evidence, fields, profile = specimen(native_scale=2)
    prepared.pixels[:] = 0

    class Native(Reader):
        def recognize_attribute(self, pixels):
            np.testing.assert_array_equal(pixels[pixels.shape[0] // 2, pixels.shape[1] // 2], [30, 140, 220])
            return super().recognize_attribute(pixels)

    recovered, events = run(Native(), prepared, evidence, fields, profile)
    assert events[0]["accepted"]
    assert all(0 <= x <= 650 and 0 <= y <= 400 for item in recovered for x, y in item.bbox)


def test_reread_geometry_outside_the_crop_is_rejected():
    prepared, evidence, fields, profile = specimen()

    class Outside(Reader):
        def recognize_attribute(self, pixels):
            values = super().recognize_attribute(pixels)
            for item in values:
                item.bbox = [[x + pixels.shape[1], y] for x, y in item.bbox]
            return values

    recovered, events = run(Outside(), prepared, evidence, fields, profile)
    assert recovered == evidence and events[0]["reason"] == "reading_outside_crop"


def test_conflicting_valid_dates_remain_unresolved():
    prepared, evidence, fields, profile = specimen()

    class Conflicting(Reader):
        def recognize_attribute(self, pixels):
            values = super().recognize_attribute(pixels)
            values.append(
                Evidence(
                    id="other-date",
                    text="04/30/2022",
                    confidence=0.99,
                    bbox=[[22, 112], [pixels.shape[1] - 18, 112], [pixels.shape[1] - 18, 144], [22, 144]],
                )
            )
            return values

    recovered, events = run(Conflicting(), prepared, evidence, fields, profile)
    assert recovered == evidence and events[0]["reason"] == "conflicting_crop_readings"


def test_recovery_refuses_any_change_to_an_existing_value(monkeypatch):
    prepared, evidence, fields, profile = specimen()
    fields["license_number"] = FieldResult(value="00012345", raw_value="00012345")
    # A source value absent from the evidence cannot be silently overwritten by
    # the combined re-extraction. This also exercises the no-overwrite guard.
    recovered, events = run(Reader(), prepared, evidence, fields, profile)
    assert recovered == evidence and fields["license_number"].value == "00012345"
    assert events[0]["reason"] == "would_change_existing_fields"
    assert events[0]["conflicting_fields"] == ["license_number"]


def test_recovering_issue_date_preserves_existing_identifier_and_calendar_values():
    prepared, evidence, fields, profile = specimen()
    evidence.extend(
        [
            line("License number: 00012345", x=25, y=75, width=220, id="license"),
            line("DOB: 01/05/1987", x=25, y=120, width=200, id="dob"),
        ]
    )
    fields["license_number"] = FieldResult(value="00012345", raw_value="00012345", evidence_ids=["license"])
    fields["date_of_birth"] = FieldResult(value="1987-01-05", raw_value="01/05/1987", evidence_ids=["dob"])
    original_fields = deepcopy(fields)
    recovered, events = run(Reader(), prepared, evidence, fields, profile)
    assert events[0]["accepted"]
    assert fields == original_fields
    combined = extract_fields(recovered, profile)
    assert combined["license_number"].value == "00012345"
    assert combined["date_of_birth"].value == "01/05/1987"
    assert combined["issue_date"].value == "03/30/2022"


def add_primary_date(evidence, value="03/30/2022", confidence=0.99, id="primary-date"):
    evidence.append(
        Evidence(id=id, text=value, confidence=confidence, bbox=[[442, 201], [570, 199], [571, 239], [442, 242]])
    )


def test_unassigned_primary_date_extends_the_crop_to_include_its_full_quadrilateral():
    prepared, evidence, fields, profile = specimen(native_scale=2)
    prepared.pixels[:] = 0
    add_primary_date(evidence)

    class Native(Reader):
        def recognize_attribute(self, pixels):
            np.testing.assert_array_equal(pixels[pixels.shape[0] // 2, pixels.shape[1] // 2], [30, 140, 220])
            return super().recognize_attribute(pixels)

    recovered, events = run(Native(), prepared, evidence, fields, profile)
    assert events[0]["accepted"]
    assert events[0]["primary_date_evidence_id"] == "primary-date"
    crop = events[0]["crop_bbox_processed"]
    assert crop[0][0] < 442 and crop[0][1] < 199
    assert crop[2][0] > 571 and crop[2][1] > 242
    assert extract_fields(recovered, profile)["issue_date"].value == "03/30/2022"
    assert all(0 <= x <= 650 and 0 <= y <= 400 for item in recovered for x, y in item.bbox)


def test_a_reread_date_that_conflicts_with_the_primary_image_reading_is_rejected():
    prepared, evidence, fields, profile = specimen()
    add_primary_date(evidence)
    recovered, events = run(Reader(value="03/30/2023"), prepared, evidence, fields, profile)
    assert recovered == evidence and events[0]["reason"] == "conflicting_primary_date_reading"


def test_two_nearby_unassigned_primary_dates_skip_ambiguous_recovery_without_ocr():
    prepared, evidence, fields, profile = specimen()
    add_primary_date(evidence)
    add_primary_date(evidence, value="04/30/2022", id="competing-primary-date")
    reader = Reader()
    recovered, events = run(reader, prepared, evidence, fields, profile)
    assert recovered == evidence and reader.calls == 0
    assert events[0]["reason"] == "ambiguous_primary_date_readings"
    assert events[0]["ocr_call_started"] is False


def test_a_neighbor_label_prevents_expanding_the_crop_across_its_column():
    prepared, evidence, fields, profile = specimen()
    add_primary_date(evidence)
    evidence.append(line("EXP", x=560, y=180, width=50, id="next-column"))
    reader = Reader()
    recovered, events = run(reader, prepared, evidence, fields, profile)
    assert recovered == evidence and reader.calls == 0 and events == []


def test_low_confidence_primary_date_does_not_supply_an_expansion_or_conflict_reference():
    prepared, evidence, fields, profile = specimen()
    add_primary_date(evidence, value="03/30/2023", confidence=0.5)
    recovered, events = run(Reader(), prepared, evidence, fields, profile)
    assert events[0]["accepted"] and events[0]["primary_date_evidence_id"] is None
    assert events[0]["crop_bbox_processed"][2][1] < 242
    assert extract_fields(recovered, profile)["issue_date"].value == "03/30/2022"
