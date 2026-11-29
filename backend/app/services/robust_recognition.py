"""Recover incomplete readings with bounded image-based attempts, without guessing text."""

import time
from copy import deepcopy
from dataclasses import replace

import numpy as np
from app.core.errors import ServiceError
from app.extraction.candidates import date_shape
from app.ocr.robustness import (
    ImageAttempt,
    enhancement_attempt,
    local_contrast_attempt,
    needs_robust_reading,
    orientation_attempts,
)
from app.services.document_reading import _rank, focus_document, read_evidence
from app.services.maryland_context import supported_upright_maryland
from app.validation.critical import critical_slot_count, supported


class ReadingBudget:
    def __init__(self, engine, maximum, *, deadline=None, clock=time.monotonic, finish_reserve=0.25):
        self.engine = engine
        self.maximum = maximum
        self.calls = 0
        self.deadline = deadline
        self.clock = clock
        self.finish_reserve = finish_reserve
        self.inference_timings = []
        self.deadline_stop_reason = None

    @property
    def remaining_seconds(self):
        return max(0.0, self.deadline - self.clock()) if self.deadline is not None else float("inf")

    @property
    def deadline_exceeded(self):
        return self.deadline is not None and self.clock() >= self.deadline

    def can_start(self):
        # Native inference cannot safely be interrupted. Keep time to finalize
        # the current reading, and use observed call cost to avoid a predictably
        # over-budget retry. This is a scheduling estimate, not an SLA claim.
        estimate = max((item["duration_ms"] / 1000 for item in self.inference_timings), default=0) * 1.2
        required = self.finish_reserve + estimate if self.calls else 0
        if self.remaining_seconds <= required:
            self.deadline_stop_reason = "deadline_reached" if self.deadline_exceeded else "insufficient_time_for_retry"
            return False
        return True

    @property
    def remaining(self):
        return max(0, self.maximum - self.calls) if self.can_start() else 0

    def _call(self, method, pixels):
        if self.remaining <= 0:
            if self.deadline_stop_reason:
                raise ServiceError("OCR_TIMEOUT", "The processing time budget was reached.", 504)
            raise ServiceError("OCR_RETRY_BUDGET_EXHAUSTED", "The bounded image-reading budget was reached.")
        self.calls += 1
        started = self.clock()
        try:
            return method(pixels)
        finally:
            self.inference_timings.append(
                {"method": method.__name__, "duration_ms": round((self.clock() - started) * 1000, 2)}
            )

    def recognize(self, pixels):
        return self._call(self.engine.recognize, pixels)

    def recognize_detailed(self, pixels):
        return self._call(getattr(self.engine, "recognize_detailed", self.engine.recognize), pixels)

    def recognize_attribute(self, pixels):
        return self._call(getattr(self.engine, "recognize_attribute", self.engine.recognize), pixels)

    def recognize_alternative(self, pixels):
        method = getattr(self.engine, "recognize_alternative", None)
        return self._call(method, pixels) if method and self.remaining > 0 else None


def _prepared_attempt(prepared, attempt):
    inverse = prepared.inverse_transform @ attempt.inverse_transform
    quality = deepcopy(prepared.quality)
    metadata = quality["preprocessing"]
    metadata["processed_dimensions"] = {"width": attempt.pixels.shape[1], "height": attempt.pixels.shape[0]}
    metadata["original_to_processed"] = np.linalg.inv(inverse).tolist()
    metadata["processed_to_original"] = inverse.tolist()
    metadata["applied_operations"] = metadata["applied_operations"] + [attempt.operation]
    if attempt.rotation_degrees_clockwise:
        metadata["orientation"] = "EXIF and OCR-supported orthogonal rotation"
        metadata["rotation_degrees_clockwise"] = attempt.rotation_degrees_clockwise
    return replace(prepared, pixels=attempt.pixels, inverse_transform=inverse, quality=quality)


def recover_reading(budget, prepared, initial, *, include_diagnostics=False, reserve_calls=1):
    details = {"attempted": 0, "selected": False, "attempts": [], "failures": 0}
    if not needs_robust_reading(initial.kind, initial.fields):
        return initial, details
    source = replace(prepared, quality=deepcopy(prepared.quality))
    best, best_rank = initial, _rank(initial)
    adopted = None

    def try_attempt(attempt, *, detailed=False):
        nonlocal best, best_rank, adopted
        if budget.remaining <= reserve_calls:
            return
        candidate_prepared = _prepared_attempt(source, attempt)
        event = {
            "operation": attempt.operation,
            "rotation_degrees_clockwise": attempt.rotation_degrees_clockwise,
            "accepted": False,
        }
        details["attempted"] += 1
        try:
            method = budget.recognize_detailed if detailed else budget.recognize
            candidate = read_evidence(method(candidate_prepared.pixels), candidate_prepared.pixels, include_diagnostics)
            # A supported orientation can expose a smaller embedded card. Keep
            # one call for model comparison rather than spending it on a crop.
            if candidate.kind == "US_DRIVER_LICENSE":
                candidate, region = focus_document(
                    budget,
                    candidate_prepared,
                    candidate,
                    include_diagnostics,
                    allow_reread=budget.remaining > reserve_calls + 1
                    and (needs_robust_reading(candidate.kind, candidate.fields) or candidate.jurisdiction.code is None),
                )
                event["region_reread"] = region
                if region["ambiguous"]:
                    # A different orientation can expose two cards hidden from
                    # the first pass. Preserve that finding and its empty fields.
                    best, adopted = candidate, candidate_prepared
                    details["ambiguous"] = True
                    details["attempts"].append(event | {"reason": "multiple_documents"})
                    return
            rank = _rank(candidate)
        except ServiceError:
            details["failures"] += 1
            details["attempts"].append(event | {"reason": "recognition_failed"})
            return
        event["critical_fields"] = rank[1]
        event["important_fields"] = rank[2]
        if rank > best_rank:
            for key, field in candidate.fields.items():
                previous = best.fields.get(key)
                if previous and previous.value and field.value and previous.value.casefold() != field.value.casefold():
                    field.status = "needs_review"
                    field.normalization["conflicting_image_readings"] = True
            best, best_rank, adopted = candidate, rank, candidate_prepared
            for previous_event in details["attempts"]:
                previous_event["accepted"] = False
            event["accepted"] = True
        details["attempts"].append(event)

    horizontal, vertical = 0, 0
    for item in initial.evidence:
        extent = np.ptp(np.asarray(item.bbox), axis=0)
        horizontal += extent[0] > extent[1] * 1.5
        vertical += extent[1] > extent[0] * 1.5
    sideways_text = vertical >= 2 and vertical > horizontal
    upright_maryland = supported_upright_maryland(initial)
    if upright_maryland and critical_slot_count(initial.fields) < 2:
        details["orientation_skip_reason"] = "supported_upright_maryland_header_and_labeled_values"
    if (
        initial.kind != "US_DRIVER_LICENSE"
        or sideways_text
        or critical_slot_count(initial.fields) < 2
        and not upright_maryland
    ):
        for attempt in orientation_attempts(source.pixels, initial.evidence):
            try_attempt(attempt)
            if (
                details.get("ambiguous")
                or not needs_robust_reading(best.kind, best.fields)
                or budget.remaining <= reserve_calls
            ):
                break
    if (
        not details.get("ambiguous")
        and needs_robust_reading(best.kind, best.fields)
        and budget.remaining > reserve_calls
    ):
        # Higher-resolution detection changes no input pixels or geometry.
        identity = np.eye(3)
        current = adopted or source
        # This last pass should operate in the currently best orientation.
        source = current
        try_attempt(
            ImageAttempt(current.pixels, identity, identity.copy(), "higher_resolution_text_detection"), detailed=True
        )
    if (
        not details.get("ambiguous")
        and needs_robust_reading(best.kind, best.fields)
        and budget.remaining > reserve_calls
    ):
        current = adopted or source
        source = current
        appearance = enhancement_attempt(current.pixels, current.quality)
        if appearance is not None:
            try_attempt(appearance, detailed=True)
    if (
        not details.get("ambiguous")
        and best.kind == "US_DRIVER_LICENSE"
        and supported(best.fields, "license_number")
        and any(supported(best.fields, key) for key in ("first_name", "given_names", "last_name", "full_name"))
        and any(not supported(best.fields, key) for key in ("date_of_birth", "expiration_date"))
        and sum(date_shape(item.text) for item in best.evidence) >= 2
        and budget.remaining > reserve_calls
    ):
        current = adopted or source
        source = current
        try_attempt(local_contrast_attempt(current.pixels), detailed=True)
    if adopted is not None:
        prepared.pixels = adopted.pixels
        prepared.inverse_transform = adopted.inverse_transform
        prepared.quality = adopted.quality
        details["selected"] = True
    if details["failures"]:
        prepared.quality["warnings"].append(
            {
                "code": "IMAGE_RETRY_INCOMPLETE",
                "message": "Some additional image readings were unavailable. Review the extracted details.",
            }
        )
    return best, details
