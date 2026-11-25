"""Aggregate evaluation; reports never contain source images or field values."""
from __future__ import annotations

import math
from collections import defaultdict
from typing import Any

CRITICAL_FIELDS = ("license_number", "first_name", "last_name", "date_of_birth", "expiration_date")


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
    return {"numerator": successes, "denominator": count, "value": p,
            "ci95": [max(0, center - radius), min(1, center + radius)]}


def percentile(values: list[float], quantile: float) -> float | None:
    if not values:
        return None
    values = sorted(values)
    position = (len(values) - 1) * quantile
    lo, hi = math.floor(position), math.ceil(position)
    return values[lo] + (values[hi] - values[lo]) * (position - lo)


def summarize(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    fields: dict[str, list[int]] = defaultdict(lambda: [0, 0])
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
    for sample, predicted in rows:
        expected = sample["expected"]
        critical_keys = set(CRITICAL_FIELDS)
        if expected["fields"].get("given_names") and not expected["fields"].get("first_name"):
            critical_keys.remove("first_name")
            critical_keys.add("given_names")
        predicted_fields = predicted.get("fields", {})
        matches = []
        failed = predicted.get("status") == "error"
        if failed:
            failure_count += 1
        for name, truth in expected["fields"].items():
            observed = predicted_fields.get(name, {})
            value = observed.get("value")
            same = truth == value and not failed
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
            if isinstance(score, (int, float)) and not isinstance(score, bool) and 0 <= score <= 1 and value is not None:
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
        needs_review = failed or predicted.get("requires_review", True)
        review_count += int(bool(needs_review))
        if not needs_review:
            auto_count += 1
            auto_wrong += int(not doc_match)
        if "raw_text" in expected:
            reference = expected["raw_text"]
            hypothesis = "\n".join(item.get("text", "") for item in predicted.get("evidence", []))
            char_edits += edit_distance(reference, hypothesis)
            char_count += len(reference)
            word_edits += edit_distance(reference.split(), hypothesis.split())
            word_count += len(reference.split())
            text_count += 1
        processing = predicted.get("processing", {})
        for key, target in (("duration_ms", latencies), ("cpu_time_ms", cpu_times),
                            ("peak_rss_mb", memory), ("gpu_peak_memory_mb", gpu_memory)):
            value = processing.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0:
                target.append(float(value))
    calibrated_count = sum(bucket[0] for bucket in calibration_bins)
    ece = sum(n * abs(score_sum / n - correct / n) for n, score_sum, correct in calibration_bins if n) / calibrated_count if calibrated_count else None
    count = len(rows)
    return {
        "sample_count": count,
        "failure_rate": proportion(failure_count, count),
        "field_exact_match": {name: proportion(*totals) for name, totals in sorted(fields.items())},
        "critical_field_exact_match": proportion(critical, critical_count),
        "critical_visible_field_exact_match": proportion(critical_visible, critical_visible_count),
        "full_document_exact_match": proportion(exact_docs, count),
        "jurisdiction_exact_match": proportion(exact_states, state_count),
        "document_type_exact_match": proportion(exact_types, type_count),
        "missing_field_detection": proportion(missing_ok, missing_count),
        "incorrect_value_acceptance": proportion(accepted_wrong, incorrect_count),
        "automatic_document_error_rate": proportion(auto_wrong, auto_count),
        "manual_review_rate": proportion(review_count, count),
        "cer": {"edits": char_edits, "reference_characters": char_count, "value": char_edits / char_count if char_count else None, "sample_count": text_count},
        "wer": {"edits": word_edits, "reference_words": word_count, "value": word_edits / word_count if word_count else None, "sample_count": text_count},
        "latency_ms": {"sample_count": len(latencies), "p50": percentile(latencies, .5), "p95": percentile(latencies, .95), "max": max(latencies) if latencies else None},
        "resources": {"cpu_time_ms_mean": sum(cpu_times) / len(cpu_times) if cpu_times else None,
                      "cpu_sample_count": len(cpu_times), "peak_rss_mb_max": max(memory) if memory else None,
                      "memory_sample_count": len(memory), "gpu_peak_memory_mb_max": max(gpu_memory) if gpu_memory else None,
                      "gpu_sample_count": len(gpu_memory)},
        "confidence_assessment": {"calibrated": False, "ece_10_bins": ece, "field_count": calibrated_count,
                                  "note": "Diagnostic only; OCR/extraction scores are not calibrated probabilities. Intervals assume independent observations; repeated fields/persons are correlated."},
    }


def evaluate(rows: list[tuple[dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    """Keep synthetic and authorized real samples in separate report partitions."""
    report: dict[str, Any] = {"schema_version": "1.0", "partitions": {}}
    for category in ("synthetic", "authorized_real"):
        selected = [(sample, prediction) for sample, prediction in rows if sample["data_category"] == category]
        jurisdictions: dict[str, list[Any]] = defaultdict(list)
        layouts: dict[str, list[Any]] = defaultdict(list)
        for sample, prediction in selected:
            jurisdictions[sample["jurisdiction"]].append((sample, prediction))
            layouts[sample["jurisdiction"] + "/" + sample["layout_id"]].append((sample, prediction))
        report["partitions"][category] = {
            "aggregate": summarize(selected),
            "by_jurisdiction": {key: summarize(value) for key, value in sorted(jurisdictions.items())},
            "by_layout": {key: summarize(value) for key, value in sorted(layouts.items())},
        }
    return report
