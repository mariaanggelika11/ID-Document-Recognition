"""Address-inclusive, predeclared evaluation independent of historical metrics.

Truth and contracts belong to the source manifest, never the model input. Public
results contain counts and field names only. Rescoring cannot prove a fresh
holdout: the frozen manifest/run hashes and explicit use history are required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

from evaluation.dataset import FIELDS, SOURCE_KINDS
from evaluation.metrics import (
    _requires_recapture,
    _timed_out,
    clustered_proportion,
    edit_distance,
    percentile,
    proportion,
)

BASE_REQUIRED_FIELDS = (
    "license_number",
    "$given_name",
    "last_name",
    "date_of_birth",
    "issuing_jurisdiction",
    "street_address",
    "city",
    "state",
    "zip_code",
)
EVALUATION_MODES = ("FRONT_ONLY", "FRONT_WITH_BACK_ASSISTANCE")
NORMALIZATION_POLICY = (
    "Unicode NFC and whitespace folding only; uppercase state/issuer codes; "
    "unambiguous printed MM/DD/YYYY dates may map to ISO dates. Name case, accents, "
    "punctuation, identifier leading zeros and ZIP+4 separators are preserved. "
    "Strict transcription compares raw_value byte-for-byte to supplied printed "
    "transcription. Omitted outputs are failures with full deletion CER/WER; a "
    "present value with unavailable raw schema text is explicitly unscorable."
)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_full_document_contract(expected: dict) -> None:
    """Validate optional declarations before any inference; old manifests stay valid."""
    contract = expected.get("full_document_contract")
    if contract is None:
        return
    allowed = {"required_fields", "evaluation_mode", "all_readable_fields_required", "forbid_unprinted_values"}
    if not isinstance(contract, dict) or set(contract) != allowed:
        raise ValueError("full_document_contract requires exactly the four declared contract keys.")
    required = contract["required_fields"]
    if (
        not isinstance(required, list)
        or not required
        or any(
            not isinstance(key, str) or key not in FIELDS | {"$given_name", "issuing_jurisdiction"} for key in required
        )
        or len(required) != len(set(required))
    ):
        raise ValueError("Contract required_fields must be unique supported semantic fields.")
    if not set(BASE_REQUIRED_FIELDS) <= set(required):
        raise ValueError("Full-document contract must include identity five plus street, city, state and ZIP.")
    if contract["evaluation_mode"] not in EVALUATION_MODES:
        raise ValueError("Contract must declare FRONT_ONLY or FRONT_WITH_BACK_ASSISTANCE.")
    if contract["all_readable_fields_required"] is not True or contract["forbid_unprinted_values"] is not True:
        raise ValueError("Full-document scoring requires all declared readable fields and forbids unprinted values.")
    if expected.get("given_name_field") not in ("first_name", "given_names"):
        visibility, reasons = expected.get("field_visibility", {}), expected.get("visibility_reasons", {})
        if not (
            "given_name_field" not in expected
            and all(
                visibility.get(key) == "out_of_scope" and _text(reasons.get(key))
                for key in ("first_name", "given_names")
            )
        ):
            raise ValueError(
                "Resolve $given_name before inference or explicitly annotate both component slots out of scope with reasons; unresolved semantics remain incomplete."
            )


def normalized_value(field: str, value: Any) -> str | None:
    """A deliberately conservative second metric, never a substitute for exactness."""
    if not isinstance(value, str):
        return None
    value = " ".join(unicodedata.normalize("NFC", value).split())
    if field in ("state", "issuing_jurisdiction"):
        return value.upper()
    if field in ("date_of_birth", "issue_date", "expiration_date"):
        printed = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", value)
        if printed:
            try:
                return date(int(printed[3]), int(printed[1]), int(printed[2])).isoformat()
            except ValueError:
                pass
    return value


def observed_value(prediction: dict, field: str, *, raw: bool = False) -> Any:
    if field == "issuing_jurisdiction":
        issuer = prediction.get("issuing_jurisdiction") or {}
        return issuer.get("raw_value" if raw else "code")
    item = (prediction.get("fields") or {}).get(field) or {}
    return item.get("raw_value" if raw else "value")


def _corrected(prediction: dict) -> bool:
    objects = list((prediction.get("fields") or {}).values())
    objects.append(prediction.get("issuing_jurisdiction") or {})
    return (
        prediction.get("human_corrected") is True
        or prediction.get("user_corrected") is True
        or any(
            isinstance(item, dict)
            and (
                item.get("source") in ("user", "human", "manual", "user_corrected") or item.get("status") == "corrected"
            )
            for item in objects
        )
    )


def _annotation_eligible(sample: dict) -> bool:
    annotation = sample.get("annotation") or {}
    if annotation.get("status") == "authored":
        return sample.get("source_kind") == "synthetic" and _text(annotation.get("author"))
    if annotation.get("status") == "human_verified":
        try:
            date.fromisoformat(annotation.get("reviewed_at", ""))
        except (TypeError, ValueError):
            return False
        return bool(annotation.get("reviewers"))
    return False


def _failed(prediction: dict) -> bool:
    return bool(
        prediction.get("error_status")
        or prediction.get("error")
        or prediction.get("status") not in ("completed", "success", "needs_review")
    )


def _automatic(prediction: dict) -> bool:
    objects = list((prediction.get("fields") or {}).values())
    objects.append(prediction.get("issuing_jurisdiction") or {})
    return (
        prediction.get("status") == "completed"
        and not _failed(prediction)
        and not _timed_out(prediction)
        and not _requires_recapture(prediction)
        and prediction.get("requires_review") is False
        and not any(
            isinstance(item, dict) and item.get("status") in ("needs_review", "invalid", "corrected")
            for item in objects
        )
    )


def _review(prediction: dict) -> bool:
    objects = list((prediction.get("fields") or {}).values())
    objects.append(prediction.get("issuing_jurisdiction") or {})
    return (
        prediction.get("requires_review") is not False
        or prediction.get("status") == "needs_review"
        or any(
            isinstance(item, dict) and item.get("status") in ("needs_review", "invalid", "corrected")
            for item in objects
        )
    )


def _group(sample: dict) -> str | None:
    return sample.get("card_group") or sample.get("subject_group")


def _truth(expected: dict, field: str) -> Any:
    return (
        expected.get("issuing_jurisdiction")
        if field == "issuing_jurisdiction"
        else expected.get("fields", {}).get(field)
    )


def _mode_mismatch(prediction: dict, mode: str | None) -> bool:
    processing = prediction.get("processing") or {}
    observed_mode = processing.get("evaluation_mode") or prediction.get("evaluation_mode")
    back_used = (
        processing.get("barcode_assistance_used") is True
        or processing.get("back_assistance_used") is True
        or prediction.get("barcode_assistance_used") is True
    )
    return bool(mode and ((observed_mode and observed_mode != mode) or mode == "FRONT_ONLY" and back_used))


def assess_full_document(sample: dict, prediction: dict) -> dict:
    """Return a value-free assessment; incomplete truth cannot produce a success."""
    if _corrected(prediction):
        raise ValueError("Human-corrected predictions are excluded from automatic OCR evaluation.")
    expected = sample.get("expected") or {}
    contract = expected.get("full_document_contract")
    validate_full_document_contract(expected)
    visibility = expected.get("field_visibility") or {}
    positive = sample.get("readability") == "readable" and expected.get("document_type") == "US_DRIVER_LICENSE"
    eligible = _annotation_eligible(sample)
    required = set()
    if contract:
        required = {
            expected.get("given_name_field", "$given_name") if field == "$given_name" else field
            for field in contract["required_fields"]
        }
        required |= {field for field, state in visibility.items() if state == "readable"}
    missing_annotations = sorted(
        field
        for field in required
        if visibility.get(field) not in ("readable", "not_printed")
        or visibility.get(field) == "readable"
        and not _text(_truth(expected, field))
    )
    annotation_complete = bool(contract and eligible and positive and required and not missing_annotations)
    mode = contract.get("evaluation_mode") if contract else None
    mode_mismatch = _mode_mismatch(prediction, mode)
    predictions_match_type = prediction.get("document_type") == expected.get("document_type")
    canonical = normalized = strict = bool(
        annotation_complete and not _failed(prediction) and predictions_match_type and not mode_mismatch
    )
    strict_available = annotation_complete
    transcriptions = expected.get("transcriptions") or {}
    hallucinations = []
    for field, state in visibility.items():
        if state == "not_printed" and _text(observed_value(prediction, field)):
            hallucinations.append(field)
    for field in required:
        state, reference = visibility.get(field), _truth(expected, field)
        actual = observed_value(prediction, field)
        if state == "not_printed":
            canonical &= not _text(actual)
            normalized &= not _text(actual)
            strict &= not _text(actual)
        elif state == "readable":
            canonical &= actual == reference
            normalized &= normalized_value(field, actual) == normalized_value(field, reference)
            # Missing printed truth is unknown. A model's omitted readable
            # output is a known failure, not a reason to drop the denominator.
            # A present value without schema raw text remains unscorable.
            if not _text(transcriptions.get(field)):
                strict_available = False
            elif not _text(actual):
                strict = False
            elif not _text(observed_value(prediction, field, raw=True)):
                strict_available = False
            else:
                strict &= observed_value(prediction, field, raw=True) == transcriptions[field]
        else:
            canonical = normalized = strict = False
    if hallucinations:
        canonical = normalized = strict = False
    return {
        "positive": positive,
        "annotation_eligible": eligible,
        "contract_declared": bool(contract),
        "annotation_complete": annotation_complete,
        "incomplete_annotation_fields": missing_annotations,
        "canonical_exact": bool(canonical),
        "normalized_exact": bool(normalized),
        "strict_transcription_available": bool(strict_available),
        "strict_transcription_exact": bool(strict and strict_available),
        "unprinted_hallucination_fields": hallucinations,
        "mode": mode,
        "mode_mismatch": mode_mismatch,
        "automatic": _automatic(prediction),
        "failed": _failed(prediction),
    }


def _latencies(values: list[float]) -> dict:
    return {
        "sample_count": len(values),
        "p50": percentile(values, 0.5),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
        "max": max(values) if values else None,
    }


def _number(value: Any) -> bool:
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def summarize_full_scope(rows: list[tuple[dict, dict]]) -> dict:
    """Score all declared supported fields, including the complete printed address.

    Full-document denominator is every readable positive, including incomplete
    annotations. Unknown annotations never earn success. A separate completeness
    count exposes that limitation. Per-field denominators contain only explicitly
    readable authored/reviewed truth. Extra/missing/out-of-scope annotations are
    never converted into favorable null comparisons.
    """
    assessments = [(sample, prediction, assess_full_document(sample, prediction)) for sample, prediction in rows]
    per_field = {}
    all_fields = sorted(FIELDS | {"issuing_jurisdiction"})
    field_trials = []
    strict_trials = []
    normalized_trials = []
    swap_pairs = Counter()
    swap_documents = 0
    unknown_emitted = 0
    accepted_wrong_fields = 0
    ungrounded = 0
    grounding_assessed = 0
    for field in all_fields:
        exact, normalized, strict = [], [], []
        visibility_counts = Counter()
        wrong = missing = hallucinated = unassessed_emitted = missing_raw = 0
        raw_schema_unscorable = missing_output_failure = 0
        character_edits = character_count = word_edits = word_count = 0
        for sample, prediction, assessment in assessments:
            expected = sample.get("expected") or {}
            state = expected.get("field_visibility", {}).get(field, "unannotated")
            visibility_counts[state] += 1
            actual = observed_value(prediction, field)
            if not assessment["annotation_eligible"]:
                continue
            if state == "readable" and _text(_truth(expected, field)):
                reference = _truth(expected, field)
                usable_mode = not assessment["mode_mismatch"]
                match = actual == reference and not assessment["failed"] and usable_mode
                canonical_normalized = (
                    normalized_value(field, actual) == normalized_value(field, reference)
                    and not assessment["failed"]
                    and usable_mode
                )
                exact.append((_group(sample), match))
                normalized.append((_group(sample), canonical_normalized))
                wrong += int(_text(actual) and actual != reference)
                missing += int(not _text(actual))
                accepted_wrong_fields += int(assessment["automatic"] and _text(actual) and actual != reference)
                transcription = expected.get("transcriptions", {}).get(field)
                if _text(transcription):
                    raw = observed_value(prediction, field, raw=True)
                    missing_raw += int(not _text(raw))
                    if not _text(actual):
                        strict.append((_group(sample), False))
                        missing_output_failure += 1
                        if usable_mode:
                            character_edits += len(transcription)
                            character_count += len(transcription)
                            word_edits += len(transcription.split())
                            word_count += len(transcription.split())
                    elif _text(raw):
                        strict.append(
                            (_group(sample), raw == transcription and not assessment["failed"] and usable_mode)
                        )
                        if usable_mode:
                            character_edits += edit_distance(transcription, raw)
                            character_count += len(transcription)
                            word_edits += edit_distance(transcription.split(), raw.split())
                            word_count += len(transcription.split())
                    else:
                        raw_schema_unscorable += 1
                item = (prediction.get("fields") or {}).get(field) or {}
                if field == "issuing_jurisdiction":
                    item = prediction.get("issuing_jurisdiction") or {}
                # Only explicit evidence metadata can establish missing grounding;
                # a wrong OCR string alone does not prove that a model guessed.
                evidence_key = "evidence_ids" if "evidence_ids" in item else "evidence" if "evidence" in item else None
                if _text(actual) and evidence_key:
                    grounding_assessed += 1
                    ungrounded += int(not item[evidence_key])
            elif state == "not_printed":
                hallucinated += int(_text(actual))
            elif _text(actual):
                unassessed_emitted += 1
        # Issuer classification has its own semantic output and per-field metric;
        # keep the historical printed API-field denominator directly comparable.
        if field != "issuing_jurisdiction":
            field_trials.extend(exact)
            normalized_trials.extend(normalized)
            strict_trials.extend(strict)
        unknown_emitted += unassessed_emitted
        per_field[field] = {
            "canonical_exact_match": clustered_proportion(exact),
            "normalized_match": clustered_proportion(normalized),
            "strict_transcription_match": clustered_proportion(strict),
            "strict_transcription_missing_raw_count": missing_raw,
            "strict_transcription_raw_schema_unscorable_count": raw_schema_unscorable,
            "strict_transcription_missing_output_failure_count": missing_output_failure,
            "transcription_character_error_rate": {
                "edit_count": character_edits,
                "reference_character_count": character_count,
                "value": character_edits / character_count if character_count else None,
            },
            "transcription_word_error_rate": {
                "edit_count": word_edits,
                "reference_word_count": word_count,
                "value": word_edits / word_count if word_count else None,
            },
            "visibility_counts": dict(visibility_counts),
            "wrong_emitted_count": wrong,
            "missing_readable_count": missing,
            "not_printed_hallucination_count": hallucinated,
            "emitted_without_scorable_truth_count": unassessed_emitted,
        }
    for sample, prediction, assessment in assessments:
        if not assessment["annotation_eligible"]:
            continue
        expected = sample["expected"]
        fields = sorted(
            field
            for field, visibility in expected.get("field_visibility", {}).items()
            if visibility == "readable" and _text(_truth(expected, field))
        )
        swapped = False
        for i, left in enumerate(fields):
            for right in fields[i + 1 :]:
                a, b = _truth(expected, left), _truth(expected, right)
                if a != b and observed_value(prediction, left) == b and observed_value(prediction, right) == a:
                    swap_pairs[f"{left}<->{right}"] += 1
                    swapped = True
        swap_documents += int(swapped)
    positives = [(sample, prediction, result) for sample, prediction, result in assessments if result["positive"]]
    exact_documents = [(_group(sample), result["canonical_exact"]) for sample, _, result in positives]
    normalized_documents = [(_group(sample), result["normalized_exact"]) for sample, _, result in positives]
    strict_documents = [
        (_group(sample), result["strict_transcription_exact"])
        for sample, _, result in positives
        if result["strict_transcription_available"]
    ]
    accepted = [(sample, prediction, result) for sample, prediction, result in positives if result["automatic"]]
    accepted_all = [(sample, prediction, result) for sample, prediction, result in assessments if result["automatic"]]
    # Automatic precision includes accepted negatives/unreadable/unscorable rows;
    # these cannot be counted as known-correct identity outputs.
    accepted_correct = sum(result["canonical_exact"] for _, _, result in accepted_all)
    durations, retries, counts = [], [], []
    stages = defaultdict(list)
    for _, prediction, _ in assessments:
        processing = prediction.get("processing") or {}
        if _number(processing.get("duration_ms")):
            durations.append(processing["duration_ms"])
        for name, duration in (processing.get("stage_timings_ms") or {}).items():
            if _number(duration):
                stages[name].append(duration)
        count_value = processing.get(
            "ocr_inference_count", processing.get("reading_inference_count", processing.get("ocr_candidate_count"))
        )
        if _number(count_value):
            counts.append(count_value)
        # A model call after the first reading is a retry, while attribute_retry_count
        # is a separate stage-specific counter and is not the total model-call count.
        retry_value = processing.get("retry_count", max(0, count_value - 1) if _number(count_value) else None)
        if _number(retry_value):
            retries.append(retry_value)
    groups = {_group(sample) for sample, _ in rows if _group(sample)}
    count = len(rows)
    return {
        "contract_version": "full_document_address_inclusive_v1",
        "sample_count": count,
        "source_card_group_count": len(groups),
        "annotation_eligible_count": sum(result["annotation_eligible"] for _, _, result in assessments),
        "readable_positive_count": len(positives),
        "printed_field_canonical_exact_match": clustered_proportion(field_trials),
        "printed_field_normalized_match": clustered_proportion(normalized_trials),
        "printed_field_strict_transcription_match": clustered_proportion(strict_trials),
        "printed_field_strict_raw_schema_unscorable_count": sum(
            item["strict_transcription_raw_schema_unscorable_count"]
            for field, item in per_field.items()
            if field != "issuing_jurisdiction"
        ),
        "per_field": per_field,
        "complete_document": {
            "exact_match": clustered_proportion(exact_documents),
            "normalized_match": clustered_proportion(normalized_documents),
            "strict_transcription_match": clustered_proportion(strict_documents),
            "strict_transcription_unscorable_count": len(positives) - len(strict_documents),
            "annotation_complete_count": sum(result["annotation_complete"] for _, _, result in positives),
            "annotation_incomplete_count": sum(not result["annotation_complete"] for _, _, result in positives),
            "contract_missing_count": sum(not result["contract_declared"] for _, _, result in positives),
            "automatic_accuracy": clustered_proportion(
                [(_group(sample), result["automatic"] and result["canonical_exact"]) for sample, _, result in positives]
            ),
        },
        "automatic_acceptance_coverage": proportion(len(accepted), len(positives)),
        "automatic_acceptance_precision": proportion(accepted_correct, len(accepted_all)),
        "outcome_rates": {
            "review": proportion(sum(_review(prediction) for _, prediction, _ in assessments), count),
            "recapture": proportion(sum(_requires_recapture(prediction) for _, prediction, _ in assessments), count),
            "timeout": proportion(sum(_timed_out(prediction) for _, prediction, _ in assessments), count),
            "error": proportion(sum(result["failed"] for _, _, result in assessments), count),
            "automatic_acceptance_all_inputs": proportion(len(accepted_all), count),
        },
        "dangerous_errors": {
            "wrong_emitted_field_count": sum(item["wrong_emitted_count"] for item in per_field.values()),
            "missing_readable_field_count": sum(item["missing_readable_count"] for item in per_field.values()),
            "not_printed_hallucination_count": sum(
                item["not_printed_hallucination_count"] for item in per_field.values()
            ),
            "proven_swap_document_count": swap_documents,
            "proven_swap_pairs": dict(swap_pairs),
            "accepted_wrong_field_count": accepted_wrong_fields,
            "accepted_proven_wrong_document_count": sum(
                result["annotation_complete"] and not result["canonical_exact"] for _, _, result in accepted_all
            ),
            "accepted_unproven_document_count": sum(not result["annotation_complete"] for _, _, result in accepted_all),
            "accepted_without_proven_correct_document_count": len(accepted_all) - accepted_correct,
            "emitted_without_scorable_truth_count": unknown_emitted,
            "explicitly_ungrounded_emitted_field_count": ungrounded,
            "grounding_metadata_assessed_count": grounding_assessed,
            "mode_mismatch_document_count": sum(result["mode_mismatch"] for _, _, result in assessments),
            "guessing_measurement": "Only explicit evidence metadata is assessed; missing metadata is unknown and does not establish guessing.",
        },
        "evaluation_mode_counts": dict(Counter(result["mode"] or "undeclared" for _, _, result in assessments)),
        "document_type_counts": dict(
            Counter(sample.get("expected", {}).get("document_type", "undeclared") for sample, _ in rows)
        ),
        "latency_ms": _latencies(durations),
        "stage_latency_ms": {name: _latencies(values) for name, values in sorted(stages.items())},
        "retry_counts": {
            "observed_count": len(retries),
            "total": sum(retries),
            "max": max(retries) if retries else None,
        },
        "ocr_candidate_counts": {
            "observed_count": len(counts),
            "total": sum(counts),
            "max": max(counts) if counts else None,
        },
        "model_call_count_policy": "ocr_inference_count, falling back to reading_inference_count or legacy ocr_candidate_count; retries are calls after the first unless an explicit retry_count is available.",
        "normalization_policy": NORMALIZATION_POLICY,
        "strict_transcription_denominator_policy": "Every eligible readable field with a frozen printed transcription is included when its output is missing (failure plus full deletion CER/WER), or when raw output is available. A present value whose schema exposes no raw text is explicitly unscorable; missing reference transcriptions are also unscorable. Issuer raw-schema gaps are reported separately from printed API fields.",
        "denominator_policy": "Readable positive inputs remain in document denominators even with incomplete truth, and cannot succeed. Per-field denominators contain eligible explicitly readable truth only. Unprinted, cropped, unreadable and out-of-scope states are separate, never null-match accuracy credit.",
        "decision_score_calibration": "This scorer does not calibrate OCR/decision scores or claim 99% population accuracy from small convenience samples.",
    }


def holdout_provenance(manifest: dict, run_summary: dict | None = None) -> dict:
    """Classify declared evidence; absence of run history never proves one-shot use."""
    protocol = manifest.get("evaluation_protocol") or {}
    use = protocol.get("holdout_use") or {}
    reasons = []
    if protocol.get("kind", "development") == "development":
        reasons.append("development_protocol")
    if protocol.get("test_layouts_used_for_tuning") is not False:
        reasons.append("test_layout_tuning_not_explicitly_excluded")
    if use.get("role") != "one_shot_holdout":
        reasons.append("one_shot_role_not_declared")
    if use.get("prior_evaluation_count") != 0 or isinstance(use.get("prior_evaluation_count"), bool):
        reasons.append("prior_zero_evaluations_not_declared")
    if use.get("results_used_for_tuning") is not False:
        reasons.append("result_tuning_not_explicitly_excluded")
    if not _text(protocol.get("configuration_fingerprint")):
        reasons.append("frozen_configuration_not_declared")
    if not run_summary:
        reasons.append("frozen_run_summary_unavailable")
    elif run_summary.get("source_unchanged_during_run") is not True:
        reasons.append("source_not_proven_unchanged_during_run")
    if use.get("role") == "historical_regression" or use.get("results_used_for_tuning") is True:
        status = "historical_regression"
    elif not reasons:
        status = "declared_one_shot_holdout"
    else:
        status = "not_proven_independent_holdout"
    return {
        "status": status,
        "limitations": reasons,
        "self_declared_use_history": True,
        "note": "Run hashes freeze inputs/configuration; a declaration cannot independently verify undisclosed prior use. Any later tuning makes this evidence historical regression.",
    }


def summarize_partitions(rows: list[tuple[dict, dict]]) -> dict:
    partitions = {}
    for source in SOURCE_KINDS:
        selected = [(sample, prediction) for sample, prediction in rows if sample.get("source_kind") == source]
        groups = {
            key: defaultdict(list)
            for key in (
                "by_issuing_state",
                "by_layout",
                "by_document_type",
                "by_conditions",
                "by_split",
                "by_evaluation_mode",
            )
        }
        for sample, prediction in selected:
            keys = {
                "by_issuing_state": sample.get("issuing_state", "UNKNOWN"),
                "by_layout": sample.get("layout_id", "unknown"),
                "by_document_type": sample.get("expected", {}).get("document_type", "undeclared"),
                "by_conditions": "+".join(sample.get("conditions", [])),
                "by_split": sample.get("split", "undeclared"),
                "by_evaluation_mode": sample.get("expected", {})
                .get("full_document_contract", {})
                .get("evaluation_mode", "undeclared"),
            }
            for key, value in keys.items():
                groups[key][value].append((sample, prediction))
        partitions[source] = {
            "run_status": "run" if selected else "not_run",
            "full_scope": summarize_full_scope(selected),
            **{
                key: {name: summarize_full_scope(group) for name, group in sorted(values.items())}
                for key, values in groups.items()
            },
        }
    return partitions


def score_saved_run(manifest_path: Path, records_path: Path, summary_path: Path | None = None) -> dict:
    """Rescore actual OCR only, binding saved predictions to frozen input hashes."""
    from evaluation.dataset import load_dataset

    manifest = load_dataset(manifest_path, require_benchmark_ready=True, check_files=True)
    records = json.loads(records_path.read_text())
    summary_path = summary_path or records_path.with_name("summary.json")
    run_summary = json.loads(summary_path.read_text())
    manifest_sha = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    if run_summary.get("exploratory_unscored") is True:
        raise ValueError("Exploratory predictions cannot be promoted to benchmark evidence by rescoring.")
    if run_summary.get("manifest_sha256") != manifest_sha:
        raise ValueError("Manifest differs from the pre-inference frozen run manifest.")
    by_id = {sample["id"]: sample for sample in manifest["samples"]}
    seen, rows = set(), []
    for record in records:
        sample = by_id.get(record.get("id"))
        if not sample or sample["id"] in seen:
            raise ValueError("Prediction IDs must uniquely belong to the frozen manifest.")
        seen.add(sample["id"])
        if (
            record.get("image_sha256") != sample["image_sha256"]
            or run_summary.get("input_image_hashes", {}).get(sample["id"]) != sample["image_sha256"]
        ):
            raise ValueError("Saved prediction input differs from the annotated source image.")
        if not isinstance(record.get("actual"), dict):
            raise ValueError("Only saved actual OCR predictions may be scored.")
        rows.append((sample, record["actual"]))
    frozen_ids = set(run_summary.get("input_image_hashes", {}))
    if seen != frozen_ids:
        raise ValueError("Saved records must cover every input declared by the frozen run summary.")
    return {
        "schema_version": "1.0",
        "evaluation_contract": "full_document_address_inclusive_v1",
        "dataset_id": manifest["dataset_id"],
        "manifest_sha256": manifest_sha,
        "records_sha256": hashlib.sha256(records_path.read_bytes()).hexdigest(),
        "source_sha256": run_summary.get("source_sha256"),
        "input_count": len(rows),
        "manifest_sample_count": len(by_id),
        "actual_ocr_only": True,
        "oracle_and_manual_crop_excluded": True,
        "holdout_provenance": holdout_provenance(manifest, run_summary),
        "partitions": summarize_partitions(rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--records", required=True, type=Path)
    parser.add_argument("--summary", type=Path)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    if arguments.output:
        from evaluation.dataset import resolve_local_path

        manifest_contents = json.loads(arguments.manifest.read_text())
        protected = {
            arguments.manifest.resolve(),
            arguments.records.resolve(),
            (arguments.summary or arguments.records.with_name("summary.json")).resolve(),
        }
        protected |= {
            resolve_local_path(arguments.manifest, sample["image_path"])
            for sample in manifest_contents.get("samples", [])
        }
        if arguments.output.resolve() in protected:
            raise ValueError("Aggregate output must not overwrite source images, annotations or private run records.")
    report = score_saved_run(arguments.manifest, arguments.records, arguments.summary)
    payload = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
    if arguments.output:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(payload)
    else:
        print(payload, end="")


if __name__ == "__main__":
    main()
