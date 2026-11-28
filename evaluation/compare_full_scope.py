"""Compare paired frozen actual-OCR runs without importing or invoking a model."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from evaluation.dataset import SOURCE_KINDS, load_dataset, resolve_local_path
from evaluation.full_scope import assess_full_document, score_saved_run


def _view(scope: dict) -> dict:
    keys = (
        "sample_count",
        "source_card_group_count",
        "readable_positive_count",
        "printed_field_canonical_exact_match",
        "printed_field_normalized_match",
        "printed_field_strict_transcription_match",
        "complete_document",
        "printed_field_strict_raw_schema_unscorable_count",
        "strict_transcription_denominator_policy",
        "automatic_acceptance_coverage",
        "automatic_acceptance_precision",
        "outcome_rates",
        "dangerous_errors",
        "latency_ms",
        "stage_latency_ms",
        "retry_counts",
        "ocr_candidate_counts",
    )
    return {**{key: scope[key] for key in keys}, "per_field": scope["per_field"]}


def _delta(before: dict, after: dict) -> dict:
    left, right = before["value"], after["value"]
    return {
        "before_numerator": before["numerator"],
        "before_denominator": before["denominator"],
        "after_numerator": after["numerator"],
        "after_denominator": after["denominator"],
        "percentage_point_change": 100 * (right - left) if left is not None and right is not None else None,
    }


def compare_saved_runs(
    manifest_path: Path,
    baseline_records: Path,
    current_records: Path,
    baseline_summary: Path | None = None,
    current_summary: Path | None = None,
) -> dict:
    """Require the same manifest and exact input pairs; never select favorable rows."""
    before = score_saved_run(manifest_path, baseline_records, baseline_summary)
    after = score_saved_run(manifest_path, current_records, current_summary)
    manifest = load_dataset(manifest_path)
    samples = {sample["id"]: sample for sample in manifest["samples"]}
    old = {record["id"]: record["actual"] for record in json.loads(baseline_records.read_text())}
    new = {record["id"]: record["actual"] for record in json.loads(current_records.read_text())}
    if old.keys() != new.keys():
        raise ValueError("Paired comparisons require the exact same source image IDs in both runs.")
    partitions = {}
    for source in SOURCE_KINDS:
        base = before["partitions"][source]["full_scope"]
        current = after["partitions"][source]["full_scope"]
        changes = Counter()
        groups = set()
        paired_count = 0
        for sample_id in old:
            sample = samples[sample_id]
            if sample["source_kind"] != source:
                continue
            previous = assess_full_document(sample, old[sample_id])
            latest = assess_full_document(sample, new[sample_id])
            if not previous["positive"]:
                continue
            paired_count += 1
            groups.add(sample["card_group"])
            key = (
                "unchanged_correct"
                if previous["canonical_exact"] and latest["canonical_exact"]
                else "regressed"
                if previous["canonical_exact"]
                else "improved"
                if latest["canonical_exact"]
                else "unchanged_not_proven_correct"
            )
            changes[key] += 1
        partitions[source] = {
            "run_status": "run" if base["sample_count"] else "not_run",
            "before": _view(base),
            "after": _view(current),
            "changes": {
                "printed_field_canonical_exact": _delta(
                    base["printed_field_canonical_exact_match"], current["printed_field_canonical_exact_match"]
                ),
                "complete_document_canonical_exact": _delta(
                    base["complete_document"]["exact_match"], current["complete_document"]["exact_match"]
                ),
                "automatic_accuracy": _delta(
                    base["complete_document"]["automatic_accuracy"], current["complete_document"]["automatic_accuracy"]
                ),
                "per_field_canonical_exact": {
                    field: _delta(
                        base["per_field"][field]["canonical_exact_match"],
                        current["per_field"][field]["canonical_exact_match"],
                    )
                    for field in base["per_field"]
                },
                "latency_p95_ms": current["latency_ms"]["p95"] - base["latency_ms"]["p95"]
                if current["latency_ms"]["p95"] is not None and base["latency_ms"]["p95"] is not None
                else None,
                "paired_readable_documents": {
                    "count": paired_count,
                    "source_card_group_count": len(groups),
                    **{
                        key: changes[key]
                        for key in ("improved", "regressed", "unchanged_correct", "unchanged_not_proven_correct")
                    },
                },
            },
        }
    return {
        "schema_version": "1.0",
        "comparison": "paired_frozen_full_scope_actual_ocr",
        "manifest_sha256": before["manifest_sha256"],
        "paired_input_count": len(old),
        "manifest_sample_count": len(samples),
        "baseline_source_sha256": before["source_sha256"],
        "current_source_sha256": after["source_sha256"],
        "baseline_records_sha256": before["records_sha256"],
        "current_records_sha256": after["records_sha256"],
        "holdout_provenance": after["holdout_provenance"],
        "partitions": partitions,
        "note": "The same source image IDs/hashes and frozen annotations are required in both runs. Development/reused fixtures remain historical regression. Direct-service latency does not establish isolated-API termination behavior. No source images, field values or oracle/manual-crop successes are included.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--baseline-records", required=True, type=Path)
    parser.add_argument("--current-records", required=True, type=Path)
    parser.add_argument("--baseline-summary", type=Path)
    parser.add_argument("--current-summary", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    protected = {
        args.manifest.resolve(),
        args.baseline_records.resolve(),
        args.current_records.resolve(),
        (args.baseline_summary or args.baseline_records.with_name("summary.json")).resolve(),
        (args.current_summary or args.current_records.with_name("summary.json")).resolve(),
    }
    manifest = load_dataset(args.manifest)
    protected |= {resolve_local_path(args.manifest, sample["image_path"]) for sample in manifest["samples"]}
    if args.output.resolve() in protected:
        raise ValueError("Comparison output must not overwrite source images, annotations or run records.")
    report = compare_saved_runs(
        args.manifest, args.baseline_records, args.current_records, args.baseline_summary, args.current_summary
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
