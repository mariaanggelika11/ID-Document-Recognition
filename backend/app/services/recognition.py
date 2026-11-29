import time
from copy import deepcopy

from app.core.errors import ServiceError
from app.core.version import PIPELINE_REVISION
from app.extraction.name_components import reconcile_name_components
from app.extraction.spatial import extract_fields
from app.ocr.address_recovery import recover_address_locality
from app.ocr.attribute_recovery import recover_missing_attributes
from app.ocr.labeled_recovery import recover_missing_labeled_dates
from app.ocr.maryland_recovery import recover_maryland_rows
from app.ocr.refinement import refine_short_attributes
from app.ocr.robustness import needs_robust_reading
from app.preprocessing.images import map_bbox_to_original, prepare_image
from app.schemas.models import OCRResult
from app.services.assessment import assess_extraction, flag_edge_values
from app.services.diagnostics import diagnostic_report
from app.services.document_reading import focus_document, read_evidence
from app.services.document_scope import describe_document_scope
from app.services.image_extraction import extract_images
from app.services.model_consensus import merge_model_readings
from app.services.prior_readings import retain_prior_readings
from app.services.robust_recognition import ReadingBudget, recover_reading
from app.services.visual_recovery import recover_visual_region
from app.validation.rules import validate_result


class RecognitionService:
    def __init__(self, settings, engine):
        self.settings = settings
        self.engine = engine

    def recognize(self, payload, content_type, request_id, include_diagnostics=False, deadline=None, admitted=None):
        started = admitted if admitted is not None else time.monotonic()
        deadline = min(
            deadline if deadline is not None else float("inf"), started + self.settings.processing_budget_seconds
        )
        if time.monotonic() >= deadline:
            raise ServiceError("OCR_TIMEOUT", "The processing time budget was reached.", 504)
        stage_started = time.monotonic()
        timings = {"admission": round((stage_started - started) * 1000, 2)}

        def mark(stage):
            nonlocal stage_started
            now = time.monotonic()
            timings[stage] = round((now - stage_started) * 1000, 2)
            stage_started = now

        was_loaded = getattr(self.engine, "loaded", None)
        prepared = prepare_image(payload, content_type, self.settings)
        mark("decode_preprocess")
        reader = ReadingBudget(self.engine, self.settings.max_reading_attempts, deadline=deadline, clock=time.monotonic)
        evidence = reader.recognize(prepared.pixels)
        mark("primary_ocr")
        initial_line_count = len(evidence)
        reading = read_evidence(evidence, prepared.pixels, include_diagnostics)
        prior_readings = [(deepcopy(reading), prepared.inverse_transform.copy())]
        mark("layout_extraction")
        # Region discovery still checks for multiple cards. A complete, strong
        # first pass needs no second reading of the same observed text cluster.
        reading, region_reread = focus_document(
            reader,
            prepared,
            reading,
            include_diagnostics,
            allow_reread=reader.remaining > 0
            and (needs_robust_reading(reading.kind, reading.fields) or reading.jurisdiction.code is None),
        )
        mark("document_region")
        if region_reread["selected"]:
            prior_readings.append((deepcopy(reading), prepared.inverse_transform.copy()))
        maryland_rows = {"attempted": 0, "selected": False, "recovered_fields": []}
        if (
            self.settings.robust_retry_enabled
            and not region_reread["ambiguous"]
            and not reading.unsupported
            and reader.remaining > 0
        ):
            reading, maryland_rows = recover_maryland_rows(
                reader, prepared, reading, include_diagnostics=include_diagnostics
            )
            if maryland_rows["selected"] or maryland_rows["conflicting_fields"]:
                prior_readings.append((deepcopy(reading), prepared.inverse_transform.copy()))
        mark("maryland_row_recovery")
        visual_recovery = {"attempted": 0, "selected": False, "ambiguous": False, "candidates": []}
        robustness = {"attempted": 0, "selected": False, "attempts": []}
        if (
            self.settings.robust_retry_enabled
            and not region_reread["ambiguous"]
            and not reading.unsupported
            and reader.remaining > 0
        ):
            reserve = int(
                bool(
                    self.settings.alternative_recognition_model
                    and self.settings.alternative_recognition_model != self.settings.recognition_model
                    and hasattr(self.engine, "recognize_alternative")
                )
            )
            reading, visual_recovery = recover_visual_region(
                reader,
                prepared,
                reading,
                include_diagnostics=include_diagnostics,
                reserve_calls=reserve,
            )
            if visual_recovery["selected"]:
                prior_readings.append((deepcopy(reading), prepared.inverse_transform.copy()))
            if not visual_recovery["ambiguous"]:
                reading, robustness = recover_reading(
                    reader, prepared, reading, include_diagnostics=include_diagnostics, reserve_calls=reserve
                )
            if visual_recovery["ambiguous"] or robustness.get("ambiguous"):
                region_reread["ambiguous"] = True
        mark("robust_recovery")
        evidence, fields = reading.evidence, reading.fields
        jurisdiction, profile, trace = reading.jurisdiction, reading.profile, reading.trace
        # State/layout association uses corrected document-space geometry; only returned evidence is mapped.
        height, width = prepared.pixels.shape[:2]
        original_line_count = len(evidence)
        refinement = []
        attribute_recovery = []
        if (
            self.settings.attribute_retry_enabled
            and not region_reread["ambiguous"]
            and not reading.unsupported
            and reader.remaining > 0
        ):
            recovered, attribute_recovery = recover_missing_attributes(
                reader,
                prepared,
                evidence,
                fields,
                profile,
                document_type=reading.kind,
                reserve_calls=1
                if self.settings.robust_retry_enabled and self.settings.alternative_recognition_model
                else 0,
            )
            if len(recovered) > len(evidence):
                evidence = recovered
                trace = {} if include_diagnostics else None
                fields = extract_fields(
                    evidence, profile, trace=trace, image_size=(width, height), coverage=reading.coverage
                )
                fields["sex"].normalization["attribute_recovery"] = {"method": "missing_attribute_label_crop"}
            refined, refinement = (
                refine_short_attributes(
                    reader, prepared.pixels, evidence, fields, max_attempts=min(2, reader.remaining)
                )
                if reader.remaining > 0
                else (evidence, [])
            )
            for event in refinement:
                if event.get("reason") == "retry_failed":
                    prepared.quality["warnings"].append(
                        {
                            "code": "ATTRIBUTE_RETRY_FAILED",
                            "field": event["field"],
                            "message": "A low-confidence detail could not be reread. Review that field.",
                        }
                    )
            if len(refined) > len(evidence):
                evidence = refined
                trace = {} if include_diagnostics else None
                fields = extract_fields(
                    evidence, profile, trace=trace, image_size=(width, height), coverage=reading.coverage
                )
                for event in refinement:
                    if event["accepted"]:
                        value = fields[event["field"]]
                        value.normalization["recognition_retry"] = {
                            key: event[key]
                            for key in ("method", "original_raw_value", "original_evidence_id", "new_evidence_id")
                        }
                        if event["original_raw_value"] != event["new_raw_value"]:
                            value.status = "needs_review"
        mark("attribute_recovery")
        labeled_date_recovery = []
        if (
            self.settings.robust_retry_enabled
            and not region_reread["ambiguous"]
            and not reading.unsupported
            and reader.remaining > 0
        ):
            recovered, labeled_date_recovery = recover_missing_labeled_dates(
                reader,
                prepared,
                evidence,
                fields,
                profile,
                document_type=reading.kind,
                reserve_calls=int(needs_robust_reading(reading.kind, fields)),
            )
            if len(recovered) > len(evidence):
                evidence = recovered
                trace = {} if include_diagnostics else None
                fields = extract_fields(
                    evidence, profile, trace=trace, image_size=(width, height), coverage=reading.coverage
                )
                for event in labeled_date_recovery:
                    if event["accepted"]:
                        fields[event["field"]].normalization["labeled_date_recovery"] = event
                        fields[event["field"]].status = "needs_review"
        mark("labeled_date_recovery")
        consensus = []
        alternative_needed = (
            self.settings.alternative_reading_policy == "always"
            or needs_robust_reading(reading.kind, fields)
            or reading.jurisdiction.code is None
        )
        if (
            self.settings.robust_retry_enabled
            and not region_reread["ambiguous"]
            and not reading.unsupported
            and self.settings.alternative_recognition_model
            and self.settings.alternative_recognition_model != self.settings.recognition_model
            and reader.remaining > 0
            and hasattr(self.engine, "recognize_alternative")
            and alternative_needed
        ):
            try:
                alternative_evidence = reader.recognize_alternative(prepared.pixels)
                if alternative_evidence is not None:
                    alternative = read_evidence(alternative_evidence, prepared.pixels, include_diagnostics)
                    reading.evidence, reading.fields, reading.trace = evidence, fields, trace
                    reading, consensus = merge_model_readings(
                        reading,
                        alternative,
                        primary_model=self.settings.recognition_model,
                        alternate_model=self.settings.alternative_recognition_model,
                    )
                    evidence, fields, trace = reading.evidence, reading.fields, reading.trace
            except ServiceError:
                prepared.quality["warnings"].append(
                    {
                        "code": "SECONDARY_READING_UNAVAILABLE",
                        "message": "An additional text reading was unavailable. Review the extracted details.",
                    }
                )
        mark("secondary_ocr_and_consensus")
        prior_retention = []
        if not region_reread["ambiguous"]:
            reading.evidence, reading.fields, reading.trace = evidence, fields, trace
            reading, prior_retention = retain_prior_readings(
                reading, prepared.inverse_transform, (width, height), prior_readings
            )
            evidence, fields, trace = reading.evidence, reading.fields, reading.trace
        name_mapping = reconcile_name_components(
            fields,
            evidence,
            document_type=reading.kind if not region_reread["ambiguous"] else "UNKNOWN",
            trace=trace,
            coverage=reading.coverage,
        )
        mark("prior_and_name_reconciliation")
        address_recovery = []
        if (
            self.settings.robust_retry_enabled
            and not region_reread["ambiguous"]
            and not reading.unsupported
            and self.settings.alternative_recognition_model
            and self.settings.alternative_recognition_model != self.settings.recognition_model
            and hasattr(self.engine, "recognize_alternative")
            and reader.remaining > 0
        ):
            reading.evidence, reading.fields, reading.trace = evidence, fields, trace
            reading, address_recovery = recover_address_locality(
                reader, prepared, reading, include_diagnostics=include_diagnostics
            )
            evidence, fields, trace = reading.evidence, reading.fields, reading.trace
        mark("targeted_address_recovery")
        budget_limited = reader.deadline_stop_reason is not None or reader.deadline_exceeded
        if budget_limited:
            prepared.quality["warnings"].append(
                {
                    "code": "PROCESSING_TIMEOUT" if reader.deadline_exceeded else "PROCESSING_BUDGET_EXHAUSTED",
                    "message": "The processing time budget limited additional readings. Review the available extracted details.",
                }
            )
        images = (
            extract_images(prepared, evidence, document_type=reading.kind, ambiguous=region_reread["ambiguous"])
            if reader.remaining_seconds > 0.2
            else []
        )
        mark("image_crops")
        result = OCRResult(
            request_id=request_id,
            document_type=reading.kind,
            issuing_jurisdiction=jurisdiction,
            fields=fields,
            image={"width": prepared.width, "height": prepared.height},
            quality=prepared.quality,
            extracted_images=images,
            processing={
                "pipeline_revision": PIPELINE_REVISION,
                "document_scope": describe_document_scope(evidence, reading.kind),
                "name_mapping": name_mapping,
                "engine": self.engine.name,
                "recognition_batch_size": self.settings.recognition_batch_size,
                "alternative_recognition_batch_size": self.settings.alternative_recognition_batch_size,
                "model_version": self.engine.model_version,
                "budget_seconds": self.settings.processing_budget_seconds,
                "deadline_exceeded": reader.deadline_exceeded,
                "budget_exhausted": budget_limited,
                "retry_stop_reason": reader.deadline_stop_reason,
                "execution_phase": "warm" if was_loaded else "cold" if was_loaded is False else "unknown",
                "model_load_ms": getattr(self.engine, "load_duration_ms", None) if was_loaded is False else 0,
                "inference_timings_ms": reader.inference_timings,
                "secondary_reading": {"policy": self.settings.alternative_reading_policy, "needed": alternative_needed},
                "scores_calibrated": False,
                "ocr_line_count": len(evidence),
                "original_ocr_line_count": original_line_count,
                "initial_ocr_line_count": initial_line_count,
                "document_region_reread": region_reread,
                "maryland_row_recovery": maryland_rows,
                "visual_region_recovery": visual_recovery,
                "robust_reading": robustness,
                "reading_inference_count": reader.calls,
                "ocr_inference_count": reader.calls,
                "alternative_model_version": getattr(self.engine, "alternative_model_version", None),
                "model_consensus": consensus,
                "prior_reading_retention": prior_retention,
                "attribute_retry_count": len(refinement),
                "missing_attribute_recovery": attribute_recovery,
                "labeled_date_recovery": labeled_date_recovery,
                "address_region_recovery": address_recovery,
            },
            layout={"id": profile["id"], "status": profile["status"], "verified": profile["verified"]},
        )
        for line in evidence:
            line.processed_bbox = deepcopy(line.bbox)
            line.normalized_bbox = [[point[0] / width, point[1] / height] for point in line.bbox]
            line.bbox = map_bbox_to_original(line.bbox, prepared)
            line.coordinate_space = "original"
            line.normalized_coordinate_space = "processed_document"
        result.evidence = evidence
        by_id = {item.id: item for item in evidence}
        for value in result.fields.values():
            value.bounding_boxes = [deepcopy(by_id[key].bbox) for key in value.evidence_ids if key in by_id]
        result = validate_result(flag_edge_values(result))
        result.processing["extraction_assessment"] = assess_extraction(result, reading.coverage)
        result.processing["extracted_field_count"] = sum(value.value is not None for value in result.fields.values())
        if include_diagnostics:
            result.diagnostics = diagnostic_report(prepared, result, trace)
            result.diagnostics["recognition_refinement"] = refinement
        mark("validation_assessment_and_diagnostics")
        result.processing["stage_timings_ms"] = timings
        result.processing["duration_ms"] = round((time.monotonic() - started) * 1000, 2)
        result.processing["deadline_exceeded"] = reader.deadline_exceeded
        return result
