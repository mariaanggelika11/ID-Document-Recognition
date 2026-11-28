"""Aggregate evaluation; reports never contain source images or field values."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Any

CRITICAL_FIELDS = ("license_number", "first_name", "last_name", "date_of_birth", "expiration_date")
TARGET_CRITICAL_FIELDS = ("license_number", "given_name", "last_name", "date_of_birth", "issuing_jurisdiction")
REVIEW_FIELD_STATUSES = frozenset(("needs_review", "invalid", "corrected"))
HIGH_CONFIDENCE_THRESHOLD = 0.95


def _nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _timed_out(prediction: dict[str, Any]) -> bool:
    """Only explicit timeout evidence counts; a slow result is not a timeout."""
    codes = {item.get("code") for item in prediction.get("warnings", []) if isinstance(item, dict)}
    return (
        prediction.get("error_status") in (408, 504, "timeout", "processing_timeout")
        or prediction.get("error", {}).get("code") == "OCR_TIMEOUT"
        or prediction.get("processing", {}).get("deadline_exceeded") is True
        or bool(codes & {"OCR_TIMEOUT", "PROCESSING_TIMEOUT", "REQUEST_TIMEOUT", "TIMEOUT"})
    )


def _requires_recapture(prediction: dict[str, Any]) -> bool:
    codes = {item.get("code") for item in prediction.get("warnings", []) if isinstance(item, dict)}
    quality = prediction.get("quality", {})
    return (
        prediction.get("recommended_action") in ("recapture", "retake")
        or quality.get("recapture_required") is True
        or quality.get("retake_required") is True
        or prediction.get("processing", {}).get("extraction_assessment", {}).get("recapture_recommended") is True
        or bool(codes & {"RECAPTURE_REQUIRED", "RETAKE_REQUIRED"})
    )


def _critical_assessment(sample: dict[str, Any], prediction: dict[str, Any], failed: bool) -> tuple[bool, bool]:
    """Assess the product target independently of the legacy extraction metric.

    Visibility is human annotation made before inference. An unannotated critical
    slot never becomes correct just because the model omitted it. Full name never
    stands in for a missing first/given or family name.
    """
    expected, observed = sample["expected"], prediction.get("fields", {})
    truth = expected["fields"]
    given_key = expected.get("given_name_field")
    if given_key is None:
        given_key = "given_names" if _nonempty(truth.get("given_names")) else "first_name"
    visibility = expected.get("field_visibility", {})
    complete = expected.get("document_type") == "US_DRIVER_LICENSE"
    matches = []
    for name in ("license_number", given_key, "last_name", "date_of_birth", "issuing_jurisdiction"):
        value = expected.get(name) if name == "issuing_jurisdiction" else truth.get(name)
        actual = (
            prediction.get("issuing_jurisdiction", {}).get("code")
            if name == "issuing_jurisdiction"
            else observed.get(name, {}).get("value")
        )
        visible = visibility.get(name)
        if visible == "not_printed" and value is None and name != "issuing_jurisdiction":
            matches.append(actual is None)
            continue
        if visible != "readable" or not _nonempty(value):
            complete = False
        matches.append(value == actual)
    exact = (
        complete
        and not failed
        and bool(matches)
        and all(matches)
        and prediction.get("document_type") == "US_DRIVER_LICENSE"
    )
    return complete, exact


def _latency_summary(values: list[float]) -> dict[str, Any]:
    return {
        "sample_count": len(values),
        "p50": percentile(values, 0.5),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
        "max": max(values) if values else None,
    }


def edit_distance(reference: list[Any] | str, hypothesis: list[Any] | str) -> int:
    """Levenshtein distance with linear auxiliary memory."""
    previous = list(range(len(hypothesis) + 1))
    for i, left in enumerate(reference, 1):
        current = [i]
        for j, right in enumerate(hypothesis, 1):
            current.append(min(current[-1] + 1, previous[j] + 1, previous[j - 1] + (left != right)))
        previous = current
    return previous[-1]


def proportion(successes: int, count: int) -> dict[str, Any]:
    """95% Wilson interval; absent evidence is null, never a perfect score."""
    if not count:
        return {"numerator": successes, "denominator": count, "value": None, "ci95": None}
    p, z = successes / count, 1.959963984540054
    scale = 1 + z * z / count
    center = (p + z * z / (2 * count)) / scale
    radius = z * math.sqrt(p * (1 - p) / count + z * z / (4 * count * count)) / scale
    return {
        "numerator": successes,
        "denominator": count,
        "value": p,
        "ci95": [max(0, center - radius), min(1, center + radius)],
    }


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * quantile
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo] + (values[hi] - values[lo]) * (position - lo)


def clustered_proportion(trials: list[tuple[str | None, bool]]) -> dict[str, Any]:
    """Resample whole subjects, keeping repeated captures together.

    Small convenience fixtures cannot provide a reliable release confidence
    bound. Wilson is retained only as a labeled descriptive diagnostic.
    """
    result = proportion(sum(correct for _, correct in trials), len(trials))
    result["wilson_ci95_descriptive"] = result.pop("ci95")
    groups: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    unclustered = 0
    for group, correct in trials:
        if not group:
            unclustered += 1
            continue
        groups[group][0] += int(correct)
        groups[group][1] += 1
    interval = None
    if len(groups) >= 2 and not unclustered:
        totals, rng = list(groups.values()), random.Random(0)
        estimates = []
        for _ in range(2000):
            successes = count = 0
            for _ in totals:
                group_successes, group_count = rng.choice(totals)
                successes += group_successes
                count += group_count
            estimates.append(successes / count)
        bounds = [percentile(estimates, 0.025), percentile(estimates, 0.975)]
        # An all-success/all-failure bootstrap is degenerate and cannot infer an
        # unseen error rate. Do not present [1, 1] as certainty from a small set.
        if bounds[0] != bounds[1]:
            interval = bounds
    result.update(
        ci95=interval,
        ci95_method="subject_cluster_bootstrap_percentile_2000_seed_0" if interval else None,
        independent_subject_group_count=len(groups),
        unclustered_document_count=unclustered,
        interval_limitation="Few or all-identical subject outcomes cannot establish a population accuracy bound; degenerate bootstrap intervals are null. Development subjects are not an independent holdout.",
    )
    return result


def summarize(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    fields: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    printed_fields: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    critical = exact_docs = exact_states = state_count = review_count = 0
    critical_visible = critical_visible_count = exact_types = type_count = 0
    critical_count = missing_ok = missing_count = incorrect_count = accepted_wrong = 0
    auto_count = auto_wrong = char_edits = char_count = word_edits = word_count = 0
    text_count = 0
    latencies: list[float] = []
    cpu_times: list[float] = []
    memory: list[float] = []
    gpu_memory: list[float] = []
    calibration_bins: list[list[float]] = [[0, 0, 0] for _ in range(10)]
    failure_count = 0
    client_latencies: list[float] = []
    stage_latencies: dict[str, list[float]] = defaultdict(list)
    printed_correct = printed_count = empty_fields = empty_docs = partial_docs = 0
    timeout_count = recapture_count = strict_review_count = inconsistent_auto = 0
    readable_count = annotation_complete = 0
    scored_auto = correct_scored_auto = unscorable_auto = 0
    high_confidence_accepted = high_confidence_wrong = 0
    critical_trials: list[tuple[str | None, bool]] = []
    automation_trials: list[tuple[str | None, bool]] = []
    for sample, predicted in rows:
        expected = sample["expected"]
        critical_keys = set(CRITICAL_FIELDS)
        if expected["fields"].get("given_names") and not expected["fields"].get("first_name"):
            critical_keys.remove("first_name")
            critical_keys.add("given_names")
        predicted_fields = predicted.get("fields", {})
        matches = []
        timeout = _timed_out(predicted)
        failed = predicted.get("status") == "error"
        request_failed = failed or timeout
        timeout_count += int(timeout)
        recapture = _requires_recapture(predicted)
        recapture_count += int(recapture)
        printed_values = []
        if request_failed:
            failure_count += 1
        for name, truth in expected["fields"].items():
            observed = predicted_fields.get(name, {})
            value = observed.get("value")
            same = truth == value and not failed
            if _nonempty(truth):
                printed_count += 1
                printed_correct += int(same)
                printed_fields[name][0] += int(same)
                printed_fields[name][1] += 1
                empty_fields += int(not _nonempty(value))
                printed_values.append(_nonempty(value))
            matches.append(same)
            fields[name][0] += int(same)
            fields[name][1] += 1
            if name in critical_keys:
                critical += int(same)
                critical_count += 1
                if truth is not None:
                    critical_visible += int(same)
                    critical_visible_count += 1
            if truth is None:
                missing_count += 1
                missing_ok += int(not failed and value is None and observed.get("status", "missing") == "missing")
            if value is not None and not same:
                incorrect_count += 1
                accepted_wrong += int(not failed and observed.get("status") == "extracted")
            score = observed.get("confidence")
            if (
                isinstance(score, (int, float))
                and not isinstance(score, bool)
                and 0 <= score <= 1
                and value is not None
            ):
                bucket = min(9, int(score * 10))
                calibration_bins[bucket][0] += 1
                calibration_bins[bucket][1] += score
                calibration_bins[bucket][2] += int(same)
        doc_match = bool(matches) and all(matches) and predicted.get("status") != "error"
        expected_state = expected.get("issuing_jurisdiction")
        actual_state = predicted.get("issuing_jurisdiction", {}).get("code")
        if "issuing_jurisdiction" in expected:
            state_count += 1
            exact_states += int(not failed and expected_state == actual_state)
            doc_match = doc_match and expected_state == actual_state
        if "document_type" in expected:
            type_count += 1
            same_type = not failed and expected["document_type"] == predicted.get("document_type")
            exact_types += int(same_type)
            doc_match = doc_match and same_type
        exact_docs += int(doc_match)
        # Missing requires_review is conservative: an API error is never automatic acceptance.
        needs_review = request_failed or predicted.get("requires_review", True)
        review_count += int(bool(needs_review))
        if not needs_review:
            auto_count += 1
            auto_wrong += int(not doc_match)
        # The product target counts review/timeout as automation failures even
        # when OCR strings happen to match. Field review cannot be hidden by an
        # inconsistent top-level completed/false response.
        field_review = any(field.get("status") in REVIEW_FIELD_STATUSES for field in predicted_fields.values())
        strict_review = bool(needs_review or predicted.get("status") != "completed" or field_review or recapture)
        strict_review_count += int(strict_review)
        accepted = (
            predicted.get("status") == "completed" and predicted.get("requires_review") is False and not request_failed
        )
        inconsistent_auto += int(accepted and (field_review or recapture))
        empty_docs += int(not any(_nonempty(field.get("value")) for field in predicted_fields.values()))
        if printed_values:
            partial_docs += int(any(printed_values) and not all(printed_values))
        complete, critical_exact = _critical_assessment(sample, predicted, failed)
        if sample.get("readability") == "readable":
            readable_count += 1
            annotation_complete += int(complete)
            critical_trials.append((sample.get("subject_group"), critical_exact))
            automation_trials.append((sample.get("subject_group"), critical_exact and accepted and not strict_review))
        if accepted:
            if complete:
                scored_auto += 1
                correct_scored_auto += int(critical_exact and not strict_review)
            else:
                unscorable_auto += 1
            for name, truth in expected["fields"].items():
                item = predicted_fields.get(name, {})
                score = item.get("confidence")
                if (
                    item.get("status") == "extracted"
                    and _nonempty(item.get("value"))
                    and isinstance(score, (int, float))
                    and not isinstance(score, bool)
                    and math.isfinite(score)
                    and HIGH_CONFIDENCE_THRESHOLD <= score <= 1
                ):
                    high_confidence_accepted += 1
                    high_confidence_wrong += int(item["value"] != truth)
        if "raw_text" in expected:
            reference = expected["raw_text"]
            hypothesis = "\n".join(item.get("text", "") for item in predicted.get("evidence", []))
            char_edits += edit_distance(reference, hypothesis)
            char_count += len(reference)
            word_edits += edit_distance(reference.split(), hypothesis.split())
            word_count += len(reference.split())
            text_count += 1
        processing = predicted.get("processing", {})
        for key, target in (
            ("duration_ms", latencies),
            ("client_duration_ms", client_latencies),
            ("cpu_time_ms", cpu_times),
            ("peak_rss_mb", memory),
            ("gpu_peak_memory_mb", gpu_memory),
        ):
            value = processing.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                target.append(float(value))
        for key, value in processing.get("stage_timings_ms", {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                stage_latencies[key].append(float(value))
    calibrated_count = sum(bucket[0] for bucket in calibration_bins)
    ece = (
        sum(n * abs(score_sum / n - correct / n) for n, score_sum, correct in calibration_bins if n) / calibrated_count
        if calibrated_count
        else None
    )
    count = len(rows)
    return {
        "sample_count": count,
        "failure_rate": proportion(failure_count, count),
        "field_exact_match": {name: proportion(*totals) for name, totals in sorted(fields.items())},
        "printed_field_exact_match": proportion(printed_correct, printed_count),
        "printed_field_exact_match_by_field": {
            name: proportion(*totals) for name, totals in sorted(printed_fields.items())
        },
        "critical_field_exact_match": proportion(critical, critical_count),
        "critical_visible_field_exact_match": proportion(critical_visible, critical_visible_count),
        "full_document_exact_match": proportion(exact_docs, count),
        "jurisdiction_exact_match": proportion(exact_states, state_count),
        "document_type_exact_match": proportion(exact_types, type_count),
        "missing_field_detection": proportion(missing_ok, missing_count),
        "incorrect_value_acceptance": proportion(accepted_wrong, incorrect_count),
        "automatic_document_error_rate": proportion(auto_wrong, auto_count),
        "manual_review_rate": proportion(review_count, count),
        "critical_document": {
            "contract": list(TARGET_CRITICAL_FIELDS),
            "readable_document_count": readable_count,
            "complete_annotation_count": annotation_complete,
            "incomplete_annotation_count": readable_count - annotation_complete,
            "unannotated_readability_count": sum(
                sample.get("readability") not in ("readable", "unreadable", "negative") for sample, _ in rows
            ),
            "annotation_completeness": proportion(annotation_complete, readable_count),
            "exact_match": clustered_proportion(critical_trials),
            "automatic_accuracy": clustered_proportion(automation_trials),
            "automatic_acceptance_precision": proportion(correct_scored_auto, scored_auto + unscorable_auto),
            "scorable_automatic_acceptance_precision": proportion(correct_scored_auto, scored_auto),
            "scorable_automatic_acceptance_count": scored_auto,
            "unscorable_automatic_acceptance_count": unscorable_auto,
            "note": "Readable documents with incomplete annotations remain in the target denominator as failures. Full name does not substitute for given/first and family names. Review and timeout cannot be automatic successes.",
        },
        "automatic_acceptance_coverage": proportion(scored_auto + unscorable_auto, count),
        "outcome_rates": {
            "empty_printed_fields": proportion(empty_fields, printed_count),
            "empty_document": proportion(empty_docs, count),
            "partial_document": proportion(partial_docs, count),
            "requires_review": proportion(strict_review_count, count),
            "recapture": proportion(recapture_count, count),
            "timeout": proportion(timeout_count, count),
            "failure": proportion(failure_count, count),
            "inconsistent_automatic_acceptance_count": inconsistent_auto,
            "note": "Outcomes overlap; partial/empty describes returned values, review/recapture/timeout/failure describes the action or failure. Empty fields exclude unprinted null ground truth.",
        },
        "high_confidence_automatic_field_error": {
            **proportion(high_confidence_wrong, high_confidence_accepted),
            "threshold": HIGH_CONFIDENCE_THRESHOLD,
            "note": "Diagnostic for uncalibrated raw field confidence among explicitly autoaccepted results; not an identity correctness probability.",
        },
        "cer": {
            "edits": char_edits,
            "reference_characters": char_count,
            "value": char_edits / char_count if char_count else None,
            "sample_count": text_count,
        },
        "wer": {
            "edits": word_edits,
            "reference_words": word_count,
            "value": word_edits / word_count if word_count else None,
            "sample_count": text_count,
        },
        "latency_ms": _latency_summary(latencies),
        "client_latency_ms": _latency_summary(client_latencies),
        "stage_latency_ms": {key: _latency_summary(values) for key, values in sorted(stage_latencies.items())},
        "resources": {
            "cpu_time_ms_mean": sum(cpu_times) / len(cpu_times) if cpu_times else None,
            "cpu_sample_count": len(cpu_times),
            "peak_rss_mb_max": max(memory) if memory else None,
            "memory_sample_count": len(memory),
            "gpu_peak_memory_mb_max": max(gpu_memory) if gpu_memory else None,
            "gpu_sample_count": len(gpu_memory),
        },
        "confidence_assessment": {
            "calibrated": False,
            "ece_10_bins": ece,
            "field_count": calibrated_count,
            "note": "Diagnostic only; OCR/extraction scores are not calibrated probabilities. Intervals assume independent observations; repeated fields/persons are correlated.",
        },
    }


def evaluate(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    """Keep synthetic and authorized real samples in separate report partitions."""
    report: dict[str, Any] = {"schema_version": "1.1", "partitions": {}}
    for category in ("synthetic", "authorized_real"):
        selected = [(sample, prediction) for sample, prediction in rows if sample["data_category"] == category]
        jurisdictions: dict[str, list[Any]] = defaultdict(list)
        layouts: dict[str, list[Any]] = defaultdict(list)
        splits: dict[str, list[Any]] = defaultdict(list)
        readability: dict[str, list[Any]] = defaultdict(list)
        quality: dict[str, list[Any]] = defaultdict(list)
        phases: dict[str, list[Any]] = defaultdict(list)
        for sample, prediction in selected:
            jurisdictions[sample["jurisdiction"]].append((sample, prediction))
            layouts[sample["jurisdiction"] + "/" + sample["layout_id"]].append((sample, prediction))
            splits[sample.get("split", "unspecified")].append((sample, prediction))
            readability[sample.get("readability", "unannotated")].append((sample, prediction))
            quality[sample.get("quality_group", "unannotated")].append((sample, prediction))
            phase = prediction.get("processing", {}).get("execution_phase", "unknown")
            phases[phase if phase in ("cold", "warm") else "unknown"].append((sample, prediction))
        report["partitions"][category] = {
            "aggregate": summarize(selected),
            "by_jurisdiction": {key: summarize(value) for key, value in sorted(jurisdictions.items())},
            "by_layout": {key: summarize(value) for key, value in sorted(layouts.items())},
            "by_split": {key: summarize(value) for key, value in sorted(splits.items())},
            "by_readability": {key: summarize(value) for key, value in sorted(readability.items())},
            "by_quality": {key: summarize(value) for key, value in sorted(quality.items())},
            "by_execution_phase": {key: summarize(value) for key, value in sorted(phases.items())},
        }
    return report
