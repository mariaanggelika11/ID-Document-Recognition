"""Traceable jurisdiction coverage, kept separate from accuracy and validation.

The inputs are local provenance registries and persisted *actual* OCR records.
Old reports, parser unit tests, oracle tokens, manual crops, and unreviewed
specimens never become current full-image OCR success. Public outputs contain
counts and hashes, never reference/predicted field values or source image paths.
"""

from __future__ import annotations

import argparse
import ast
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evaluation.dataset import (
    SOURCE_KINDS,
    STATES,
    DatasetValidationError,
    _validate_annotation,
    _validate_expected,
    load_dataset,
    resolve_local_path,
)
from evaluation.diagnose import fingerprint

ROOT = Path(__file__).resolve().parents[1]
ROLES = frozenset(("current", "baseline", "candidate", "exploratory", "historical"))
TARGET = 0.99
REQUIRED_CONDITIONS = (
    "clear",
    "rotation",
    "perspective",
    "low_light",
    "shadow",
    "glare",
    "blur",
    "low_resolution",
    "compression",
    "incomplete_crop",
    "busy_background",
)
CONDITION_ALIASES = {
    "clear": {"clear", "clean"},
    "rotation": {"rotation", "rotated"},
    "perspective": {"perspective", "framed_perspective"},
    "low_light": {"low_light", "camera_light"},
    "shadow": {"shadow", "shadows"},
    "glare": {"glare", "reflection"},
    "blur": {"blur", "blurry"},
    "low_resolution": {"low_resolution", "low_res"},
    "compression": {"compression", "jpeg_compression"},
    "incomplete_crop": {"incomplete_crop", "partial_crop", "cropped"},
    "busy_background": {"busy_background", "cluttered_background"},
}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _json_hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _reference(path: Path) -> str:
    """A trace pointer without exposing absolute user directory names."""
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return f"external-local/{hashlib.sha256(str(path.resolve()).encode()).hexdigest()[:12]}/{path.name}"


def registered_states(app_root: Path) -> dict[str, str]:
    """Read the real registry without importing app startup or any OCR engine."""
    source = app_root / "app/classification/jurisdictions.py"
    tree = ast.parse(source.read_text())
    result = None
    for node in tree.body:
        if not isinstance(node, ast.Assign) or not any(
            isinstance(target, ast.Name) and target.id == "STATES" for target in node.targets
        ):
            continue
        value = node.value
        if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name) or value.func.id != "dict":
            break
        zipped = value.args[0]
        if not isinstance(zipped, ast.Call) or not isinstance(zipped.func, ast.Name) or zipped.func.id != "zip":
            break
        split_call, names_node = zipped.args
        if (
            not isinstance(split_call, ast.Call)
            or not isinstance(split_call.func, ast.Attribute)
            or split_call.func.attr != "split"
        ):
            break
        codes = ast.literal_eval(split_call.func.value).split()
        names = ast.literal_eval(names_node)
        if len(codes) != len(set(codes)) or len(codes) != len(names):
            raise ValueError("Application registry contains duplicate/misaligned state entries.")
        result = dict(zip(codes, names))
    if result is None or set(result) != STATES or len(result) != 51:
        raise ValueError("Application registry must contain exactly the 50 states and DC.")
    if result["WA"] != "Washington" or result["DC"] != "District of Columbia":
        raise ValueError("Washington state and District of Columbia must remain distinct.")
    return result


def _implementation(app_root: Path) -> dict:
    files = (
        "app/services/recognition.py",
        "app/ocr/engine.py",
        "app/extraction/spatial.py",
        "app/classification/jurisdictions.py",
        "profiles/generic/front-v1.yaml",
    )
    generic = all((app_root / name).is_file() for name in files)
    verified = defaultdict(list)
    for path in sorted((app_root / "profiles").rglob("*.yaml")):
        text = path.read_text()
        issuer = re.search(r"^jurisdiction:\s*['\"]?([A-Z]{2})['\"]?\s*$", text, re.M)
        if issuer and re.search(r"^verified:\s*true\s*$", text, re.M | re.I):
            verified[issuer.group(1)].append({"reference": _reference(path), "sha256": _sha(path)})
    return {
        "generic_front_pipeline": generic,
        "mechanism": "generic English label/geometry extraction with an issuer registry"
        if generic
        else "required source files missing",
        "source_files": [
            {"reference": name, "sha256": _sha(app_root / name)} for name in files if (app_root / name).is_file()
        ],
        "verified_profiles_by_state": dict(verified),
    }


def _readiness(sample: dict, image_verified: bool) -> list[str]:
    reasons = []
    rights = sample.get("authorization", {})
    if rights.get("status") != "approved" or rights.get("evaluation_permitted") is not True:
        reasons.append("evaluation_permission_missing")
    if not sample.get("image_sha256"):
        reasons.append("frozen_image_hash_missing")
    if not image_verified:
        reasons.append("source_image_bytes_not_verified")
    try:
        _validate_annotation(sample, True)
    except DatasetValidationError:
        reasons.append("ground_truth_not_ready")
    try:
        _validate_expected(sample, True)
    except DatasetValidationError:
        reasons.append("visibility_or_readability_not_ready")
    from evaluation.full_scope import validate_full_document_contract

    try:
        validate_full_document_contract(sample.get("expected", {}))
    except ValueError:
        reasons.append("full_document_contract_invalid")
    contract_mode = sample.get("expected", {}).get("full_document_contract", {}).get("evaluation_mode")
    if sample.get("evaluation_mode") and contract_mode and sample["evaluation_mode"] != contract_mode:
        reasons.append("conflicting_declared_evaluation_modes")
    return reasons


def _evaluation_mode(sample: dict) -> str:
    return sample.get("expected", {}).get("full_document_contract", {}).get("evaluation_mode") or sample.get(
        "evaluation_mode", "FRONT_ONLY"
    )


def _orientation_metadata(sample: dict, rules: list[dict]) -> dict:
    """Source-bound layout form factor, separate from capture rotation/truth."""
    declared = sample.get("card_orientation")
    if declared in ("horizontal", "vertical"):
        return {
            "card_orientation": declared,
            "orientation_metadata": {
                "derived_metadata": False,
                "method": "declared_source_manifest",
            },
            "capture_transform": {"kind": "unknown", "rotation_degrees_ccw": None},
        }
    for rule in rules:
        if sample["layout_id"] not in rule["layout_ids"]:
            continue
        if (
            sample["source_kind"] == "synthetic"
            and sample["annotation"]["status"] in ("authored", "human_verified")
            and rule.get("renderer_reference")
        ):
            renderer = ROOT / rule["renderer_reference"]
            if not renderer.is_file() or _sha(renderer) != rule.get("renderer_sha256"):
                continue
            if sample.get("authorization", {}).get("source") not in rule.get("permitted_author_sources", []):
                continue
            conditions = set(sample["conditions"])
            transform = {"kind": "unrotated_authored_render", "rotation_degrees_ccw": 0}
            if "rotated" in conditions:
                degrees = next(
                    (
                        angle
                        for prefix, angle in rule.get("quarter_turn_degrees_ccw_by_sample_prefix", {}).items()
                        if sample["id"].startswith(prefix)
                    ),
                    None,
                )
                transform = {
                    "kind": "authored_quarter_turn",
                    "rotation_degrees_ccw": degrees,
                }
            elif "camera_light" in conditions:
                transform = {
                    "kind": "authored_dimming_blur_small_rotation",
                    "rotation_degrees_ccw": 3.0,
                }
            elif "framed_perspective" in conditions:
                transform = {
                    "kind": "authored_perspective_warp",
                    "rotation_degrees_ccw": None,
                }
            return {
                "card_orientation": rule["orientation"],
                "orientation_metadata": rule,
                "capture_transform": transform,
            }
        if (
            sample["source_kind"] == "official_specimen"
            and rule.get("source_kind") == "official_specimen"
            and sample.get("image_sha256") in rule.get("source_image_sha256", [])
        ):
            return {
                "card_orientation": rule["orientation"],
                "orientation_metadata": rule,
                "capture_transform": {
                    "kind": "published_page_or_specimen_crop",
                    "rotation_degrees_ccw": None,
                },
            }
    return {
        "card_orientation": "unknown",
        "orientation_metadata": {
            "derived_metadata": False,
            "method": "unavailable_provenance",
        },
        "capture_transform": {"kind": "unknown", "rotation_degrees_ccw": None},
    }


def _non_machine_result(prediction: dict) -> list[str]:
    from evaluation.full_scope import _corrected

    reasons = []
    if _corrected(prediction):
        reasons.append("human_corrected_result_excluded")
    processing = prediction.get("processing") or {}
    if (
        processing.get("not_end_to_end_ocr") is True
        or processing.get("diagnostic_path")
        or prediction.get("diagnostic_only_not_full_image_ocr") is True
    ):
        reasons.append("diagnostic_or_oracle_result_excluded")
    return reasons


def _sample_key(sample: dict, manifest_sha: str) -> str:
    # Crops/augmentations have separate image hashes but share one card_group.
    return sample.get("image_sha256") or f"unhashed:{manifest_sha}:{sample['id']}"


def _design(sample: dict, references: list[dict]) -> tuple[str, list[dict]]:
    matches = [
        ref
        for ref in references
        if ref.get("issuing_state") == sample["issuing_state"] and sample["layout_id"] in ref.get("layout_ids", [])
    ]
    if matches:
        return matches[0]["design_id"], matches
    # layout_id is an extraction-test layout, not evidence of an official version.
    return "unknown", []


def _counts(entries: list[dict]) -> dict:
    samples = [entry["sample"] for entry in entries]
    by_kind = {}
    for kind in SOURCE_KINDS:
        chosen = [sample for sample in samples if sample["source_kind"] == kind]
        by_kind[kind] = {
            "images": len(chosen),
            "unique_cards": len({sample["card_group"] for sample in chosen}),
            "benchmark_ready_images": sum(
                not entry["readiness_reasons"] for entry in entries if entry["sample"]["source_kind"] == kind
            ),
        }
    real = [sample for sample in samples if sample["source_kind"] in ("camera_real", "scan_real")]
    authorized_real = [
        sample
        for sample in real
        if sample.get("authorization", {}).get("status") == "approved"
        and sample.get("authorization", {}).get("evaluation_permitted") is True
    ]
    return {
        "image_count": len(samples),
        "unique_image_hash_count": len({sample["image_sha256"] for sample in samples if sample.get("image_sha256")}),
        "unique_card_count": len(
            {
                (
                    "real" if sample["source_kind"] in ("camera_real", "scan_real") else sample["source_kind"],
                    sample["card_group"],
                )
                for sample in samples
            }
        ),
        "real_unique_cards": len({sample["card_group"] for sample in real}),
        "authorized_real_unique_cards": len({sample["card_group"] for sample in authorized_real}),
        "authorized_real_images": len(authorized_real),
        "synthetic_images": by_kind["synthetic"]["images"],
        "official_specimen_images": by_kind["official_specimen"]["images"],
        "synthetic_unique_cards": by_kind["synthetic"]["unique_cards"],
        "official_specimen_unique_cards": by_kind["official_specimen"]["unique_cards"],
        "synthetic_layout_count": len(
            {sample["layout_id"] for sample in samples if sample["source_kind"] == "synthetic"}
        ),
        "authored_schematic_layout_count": len(
            {
                sample["layout_id"]
                for sample in samples
                if sample["source_kind"] == "synthetic"
                and sample["annotation"]["status"] in ("authored", "human_verified")
            }
        ),
        "unreviewed_synthetic_layout_count": len(
            {
                sample["layout_id"]
                for sample in samples
                if sample["source_kind"] == "synthetic"
                and sample["annotation"]["status"] not in ("authored", "human_verified")
            }
        ),
        "by_source_kind": by_kind,
        "ground_truth_status_counts": dict(Counter(sample["annotation"]["status"] for sample in samples)),
        "benchmark_ready_image_count": sum(not entry["readiness_reasons"] for entry in entries),
        "ground_truth_not_ready_image_count": sum(bool(entry["readiness_reasons"]) for entry in entries),
    }


def _score(rows: list[tuple[dict, dict]]) -> dict | None:
    if not rows:
        return None
    from evaluation.full_scope import summarize_full_scope

    return summarize_full_scope(rows)


def _fraction(value: Any) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, dict):
        for key in ("value", "accuracy", "rate"):
            if isinstance(value.get(key), (int, float)) and not isinstance(value[key], bool):
                return float(value[key])
    return None


def _below_target(partitions: dict) -> bool:
    for metrics in partitions.values():
        if not metrics:
            continue
        values = (
            _fraction(metrics.get("printed_field_canonical_exact_match")),
            _fraction(metrics.get("complete_document", {}).get("exact_match")),
        )
        if any(value is not None and value < TARGET for value in values):
            return True
    return False


def _problem_fields(partitions: dict) -> list[str]:
    problems = set()
    for metrics in partitions.values():
        for key, value in (metrics or {}).get("per_field", {}).items():
            score = _fraction(value.get("canonical_exact_match"))
            if score is not None and score < 1:
                problems.add(key)
            if any(
                value.get(name, 0)
                for name in (
                    "wrong_emitted_count",
                    "missing_readable_count",
                    "not_printed_hallucination_count",
                )
            ):
                problems.add(key)
    return sorted(problems)


def _status(counts: dict, current_by_kind: dict) -> str:
    # A high authored-fixture score never confers population validation.
    if counts["authorized_real_images"]:
        real_metrics = {kind: current_by_kind.get(kind) for kind in ("camera_real", "scan_real")}
        return "TESTED_BELOW_TARGET" if _below_target(real_metrics) else "REAL_DATA_INSUFFICIENT"
    if counts["official_specimen_images"]:
        return "OFFICIAL_SPECIMEN_ONLY"
    if counts["synthetic_images"]:
        return "SYNTHETIC_ONLY"
    return "NOT_TESTED"


def _missing_conditions(samples: list[dict]) -> list[str]:
    observed = {condition for sample in samples for condition in sample.get("conditions", [])}
    return [name for name in REQUIRED_CONDITIONS if not observed & CONDITION_ALIASES[name]]


def _aggregate_scope(
    entries: list[dict],
    evidence: list[dict],
    mode: str | None = None,
    cohort: str | None = None,
) -> dict:
    keys = {entry["key"] for entry in entries}
    selected = [
        item
        for item in evidence
        if item["key"] in keys
        and (mode is None or _evaluation_mode(item["sample"]) == mode)
        and (cohort is None or item["cohort"] == cohort)
    ]
    by_mode = {}
    counts_by_mode = {}
    for selected_mode in ("FRONT_ONLY", "FRONT_WITH_BACK_ASSISTANCE"):
        by_mode[selected_mode], counts_by_mode[selected_mode] = {}, {}
        for kind in SOURCE_KINDS:
            rows = [
                (item["sample"], item["actual"])
                for item in selected
                if item["current"]
                and item["score_ready"]
                and item["sample"]["source_kind"] == kind
                and _evaluation_mode(item["sample"]) == selected_mode
            ]
            by_mode[selected_mode][kind] = _score(rows)
            counts_by_mode[selected_mode][kind] = len(rows)
    # Compatibility map is explicitly front-only; assisted records are never
    # pooled into this audit's main field/document accuracy.
    by_kind = by_mode["FRONT_ONLY"]
    all_partitions = {
        f"{selected_mode}:{kind}": metrics
        for selected_mode, kinds in by_mode.items()
        for kind, metrics in kinds.items()
    }
    current_counts, current_unscored, historical_counts = (
        Counter(),
        Counter(),
        Counter(),
    )
    for kind in SOURCE_KINDS:
        current_counts[kind] = sum(
            item["current"] and item["score_ready"] and item["sample"]["source_kind"] == kind for item in selected
        )
        current_unscored[kind] = sum(
            item["current"] and not item["score_ready"] and item["sample"]["source_kind"] == kind for item in selected
        )
        historical_counts[kind] = sum(
            not item["current"] and item["sample"]["source_kind"] == kind for item in selected
        )
    exploratory = []
    for item in selected:
        if item["current"] and not item["score_ready"]:
            exploratory.append(
                {
                    "run": item["run"],
                    "sample_id": item["sample"]["id"],
                    "source_kind": item["sample"]["source_kind"],
                    "unscored_reasons": item["unscored_reasons"],
                }
            )
    return {
        "current_metrics_by_source_kind": by_kind,
        "current_metrics_by_source_kind_mode": "FRONT_ONLY",
        "current_metrics_by_evaluation_mode": by_mode,
        "current_scored_image_counts_by_evaluation_mode": counts_by_mode,
        "current_scored_image_counts": dict(current_counts),
        "current_unscored_image_counts": dict(current_unscored),
        "historical_image_result_counts": dict(historical_counts),
        "current_tested_image_count": sum(item["current"] for item in selected),
        "current_tested_unique_image_count": len({item["key"] for item in selected if item["current"]}),
        "evaluation_count_policy": "Current result counts count image/mode evaluations; unique source image counts deduplicate bytes. Different front-only and assisted results never share accuracy denominators.",
        "current_evidence_cohort_counts": dict(Counter(item["cohort"] for item in selected if item["current"])),
        "current_scored_image_count": sum(current_counts.values()),
        "historical_result_count": sum(historical_counts.values()),
        "full_document_annotation_incomplete_count": sum(
            (metrics or {}).get("complete_document", {}).get("annotation_incomplete_count", 0)
            for metrics in all_partitions.values()
        ),
        "exploratory_unscored": exploratory,
        "problem_fields": _problem_fields(all_partitions),
        "tested_below_target_on_available_cohort": _below_target(all_partitions),
        "evidence": [item["public"] for item in selected],
    }


def build_matrix(
    bindings: dict,
    *,
    base_dir: Path,
    app_root: Path = ROOT / "backend",
    references: dict | None = None,
    check_files: bool = True,
) -> dict:
    """Build evidence counts; the explicit last matching current run wins per image.

    Results must bind the exact manifest, image, unchanged app source and actual
    (unmocked) inference. Historical source versions remain traceable but never
    enter current numeric results. Candidate configurations require role=candidate.
    """
    states = registered_states(app_root)
    current_source_hash = fingerprint(app_root)
    implementation = _implementation(app_root)
    refs = (references or {}).get("references", [])
    orientation_rules = (references or {}).get("layout_orientation_evidence", [])
    manifest_cache, inventory, manifests_public = {}, {}, []
    rejections, run_public, all_evidence = [], [], []

    def path_for(value: str) -> Path:
        path = Path(value).expanduser()
        return path.resolve() if path.is_absolute() else (base_dir / path).resolve()

    def manifest_for(value: str, *, inventory_priority: bool) -> tuple[Path, dict, str]:
        path = path_for(value)
        if path not in manifest_cache:
            data = load_dataset(path, require_benchmark_ready=False, check_files=check_files)
            # Report metadata never writes to frozen manifests, expected field
            # values, or the actual OCR inference input.
            data = {
                **data,
                "samples": [
                    {**sample, **_orientation_metadata(sample, orientation_rules)} for sample in data["samples"]
                ],
            }
            digest = _sha(path)
            manifest_cache[path] = (data, digest)
            manifests_public.append(
                {
                    "reference": _reference(path),
                    "sha256": digest,
                    "dataset_id": data["dataset_id"],
                    "sample_count": len(data["samples"]),
                    "evaluation_protocol": data.get("evaluation_protocol", {}),
                    "protocol_notes": data.get("protocol_notes"),
                    "annotation_provenance": data.get("annotation_provenance"),
                    "source_image_bytes_verified": check_files,
                }
            )
        data, digest = manifest_cache[path]
        for sample in data["samples"]:
            key = _sample_key(sample, digest)
            entry = {
                "key": key,
                "sample": sample,
                "manifest_sha256": digest,
                "readiness_reasons": _readiness(sample, check_files),
            }
            if key in inventory:
                old = inventory[key]["sample"]
                if any(old.get(name) != sample.get(name) for name in ("source_kind", "card_group", "issuing_state")):
                    raise ValueError(
                        "The same source image has conflicting identity/source/state metadata across registries."
                    )
            if inventory_priority or key not in inventory:
                inventory[key] = entry
        return path, data, digest

    for value in bindings.get("manifests", []):
        manifest_for(value, inventory_priority=True)

    labels = set()
    expected_config = bindings.get("current_configuration")
    for run in bindings.get("runs", []):
        label, role = run.get("label"), run.get("role")
        if not isinstance(label, str) or not label or label in labels or role not in ROLES:
            raise ValueError("Runs require unique nonempty labels and an explicit supported role.")
        labels.add(label)
        manifest_path, manifest, manifest_sha = manifest_for(run["manifest"], inventory_priority=False)
        cohort = run.get("cohort", manifest["dataset_id"])
        if not isinstance(cohort, str) or not cohort:
            raise ValueError("A run cohort must be a nonempty label.")
        directory = path_for(run["results_dir"])
        summary_path, records_path = (
            directory / "summary.json",
            directory / "records.json",
        )
        summary, records = (
            json.loads(summary_path.read_text()),
            json.loads(records_path.read_text()),
        )
        if not isinstance(records, list):
            raise ValueError("records.json must contain a list of persisted actual OCR records.")
        failures = []
        if summary.get("manifest_sha256") != manifest_sha:
            failures.append("manifest_hash_mismatch")
        if summary.get("source_unchanged_during_run") is not True:
            failures.append("source_changed_or_unverified_during_run")
        if summary.get("route_mocks") is not False:
            failures.append("actual_unmocked_route_not_proven")
        if not isinstance(summary.get("source_sha256"), str) or not re.fullmatch(
            r"[0-9a-f]{64}", summary["source_sha256"]
        ):
            failures.append("source_hash_missing")
        config_match = expected_config is None or summary.get("configuration") == expected_config
        current = (
            role == "current" and summary.get("source_sha256") == current_source_hash and config_match and check_files
        )
        classification = (
            "current"
            if current
            else "unverified_metadata_only"
            if not check_files
            else role
            if role != "current"
            else "historical_source_or_configuration"
        )
        summary_ref = {
            "label": label,
            "role": role,
            "cohort": cohort,
            "classification": classification,
            "results_reference": _reference(directory),
            "summary_sha256": _sha(summary_path),
            "records_sha256": _sha(records_path),
            "manifest_sha256": manifest_sha,
            "source_sha256": summary.get("source_sha256"),
            "matches_current_source": summary.get("source_sha256") == current_source_hash,
            "configuration": summary.get("configuration"),
            "matches_required_configuration": config_match,
            "execution_boundary": summary.get("execution_boundary"),
            "deadline_limitation": summary.get("deadline_limitation"),
            "exploratory_unscored": summary.get("exploratory_unscored") is True,
            "binding_failures": failures,
        }
        from evaluation.full_scope import holdout_provenance

        summary_ref["holdout_provenance"] = holdout_provenance(manifest, summary)
        if run.get("source_root"):
            snapshot = path_for(run["source_root"])
            snapshot_hash = fingerprint(snapshot)
            summary_ref["source_snapshot_reference"] = _reference(snapshot)
            summary_ref["source_snapshot_sha256"] = snapshot_hash
            summary_ref["source_snapshot_verified"] = snapshot_hash == summary.get("source_sha256")
            if not summary_ref["source_snapshot_verified"]:
                failures.append("declared_source_snapshot_hash_mismatch")
        else:
            summary_ref["source_snapshot_verified"] = summary.get("source_sha256") == current_source_hash
        run_public.append(summary_ref)
        by_id = {sample["id"]: sample for sample in manifest["samples"]}
        seen = set()
        for index, record in enumerate(records):
            sample = by_id.get(record.get("id"))
            rejected = list(failures)
            if sample is None:
                rejected.append("record_not_in_bound_manifest")
            elif record["id"] in seen:
                rejected.append("duplicate_sample_record")
            if sample is not None:
                seen.add(record["id"])
                digest = sample.get("image_sha256")
                if (
                    not digest
                    or record.get("image_sha256") != digest
                    or summary.get("input_image_hashes", {}).get(sample["id"]) != digest
                ):
                    rejected.append("input_image_hash_not_bound")
            if not isinstance(record.get("actual"), dict):
                rejected.append("actual_prediction_missing")
            else:
                rejected.extend(_non_machine_result(record["actual"]))
            if rejected:
                rejections.append(
                    {
                        "run": label,
                        "record_index": index,
                        "sample_id": record.get("id"),
                        "reasons": rejected,
                    }
                )
                continue
            reasons = _readiness(sample, check_files)
            if summary.get("exploratory_unscored") is True:
                reasons.append("run_explicitly_exploratory")
            public = {
                "run": label,
                "role": role,
                "cohort": cohort,
                "classification": classification,
                "sample_id": sample["id"],
                "image_sha256": sample["image_sha256"],
                "manifest_sha256": manifest_sha,
                "record_index": index,
                "prediction_sha256": _json_hash(record["actual"]),
                "source_sha256": summary["source_sha256"],
                "current": current,
                "evaluation_mode": _evaluation_mode(sample),
                "accuracy_scored": current and not reasons,
                "unscored_reasons": reasons,
            }
            all_evidence.append(
                {
                    "key": _sample_key(sample, manifest_sha),
                    "run": label,
                    "role": role,
                    "cohort": cohort,
                    "configuration_sha256": _json_hash(summary.get("configuration")),
                    "current": current,
                    "score_ready": not reasons,
                    "sample": sample,
                    "actual": record["actual"],
                    "public": public,
                    "unscored_reasons": reasons,
                }
            )
        missing = sorted(set(by_id) - seen)
        summary_ref["manifest_images_without_result_count"] = len(missing)
        summary_ref["valid_actual_record_count"] = sum(item["run"] == label for item in all_evidence)
        run_predictions = [item["actual"] for item in all_evidence if item["run"] == label]
        summary_ref["observed_pipeline_revisions"] = sorted(
            {
                prediction.get("processing", {}).get("pipeline_revision")
                for prediction in run_predictions
                if isinstance(prediction.get("processing", {}).get("pipeline_revision"), str)
            }
        )
        summary_ref["observed_engine_versions"] = sorted(
            {
                prediction.get("processing", {}).get("model_version")
                for prediction in run_predictions
                if isinstance(prediction.get("processing", {}).get("model_version"), str)
            }
        )
        summary_ref["observed_alternative_model_versions"] = sorted(
            {
                prediction.get("processing", {}).get("alternative_model_version")
                for prediction in run_predictions
                if isinstance(
                    prediction.get("processing", {}).get("alternative_model_version"),
                    str,
                )
            }
        )
        summary_ref["model_weight_hashes"] = summary.get("model_weight_hashes")
        summary_ref["model_weight_hash_status"] = (
            "recorded" if summary.get("model_weight_hashes") else "not_recorded_in_source_run"
        )

    # Deterministic supersession, never best-score selection. Earlier runs remain
    # evidence with current=false and do not count the same image twice.
    last_current = {}
    for index, item in enumerate(all_evidence):
        if item["current"]:
            dedup_key = (item["key"], _evaluation_mode(item["sample"]))
            if dedup_key in last_current:
                previous = all_evidence[last_current[dedup_key]]
                previous["current"] = previous["public"]["current"] = False
                previous["public"]["classification"] = "superseded_current_run"
                previous["public"]["accuracy_scored"] = False
            last_current[dedup_key] = index
    current_configs = {_json_hash(run["configuration"]) for run in run_public if run["classification"] == "current"}
    entries = list(inventory.values())
    summary_scope = _aggregate_scope(entries, all_evidence)
    total_counts = _counts(entries)
    cohort_comparisons = {}
    for cohort in sorted({item["cohort"] for item in all_evidence}):
        group = [item for item in all_evidence if item["cohort"] == cohort]
        current_scope = _aggregate_scope(entries, group)
        baseline_by_image_mode = {}
        for item in group:
            if item["role"] == "baseline" and item["score_ready"]:
                baseline_by_image_mode[(item["key"], _evaluation_mode(item["sample"]))] = item
        baseline = list(baseline_by_image_mode.values())
        current = [item for item in group if item["current"] and item["score_ready"]]
        baseline_inputs = {(item["key"], _evaluation_mode(item["sample"])) for item in baseline}
        current_inputs = {(item["key"], _evaluation_mode(item["sample"])) for item in current}
        baseline_manifests = {item["public"]["manifest_sha256"] for item in baseline}
        current_manifests = {item["public"]["manifest_sha256"] for item in current}
        baseline_configurations = {item["configuration_sha256"] for item in baseline}
        current_configurations = {item["configuration_sha256"] for item in current}
        cohort_comparisons[cohort] = {
            "baseline_run_labels": sorted({item["run"] for item in baseline}),
            "current_run_labels": sorted({item["run"] for item in current}),
            "candidate_or_historical_run_labels": sorted(
                {item["run"] for item in group if not item["current"] and item["role"] != "baseline"}
            ),
            "baseline_image_mode_evaluation_count": len(baseline),
            "current_image_mode_evaluation_count": len(current),
            "baseline_manifest_sha256": sorted(baseline_manifests),
            "current_manifest_sha256": sorted(current_manifests),
            "same_manifest_inputs_and_configuration": bool(
                baseline
                and current
                and baseline_inputs == current_inputs
                and baseline_manifests == current_manifests
                and baseline_configurations == current_configurations
            ),
            "baseline_metrics_by_evaluation_mode": {
                mode: {
                    kind: _score(
                        [
                            (item["sample"], item["actual"])
                            for item in baseline
                            if _evaluation_mode(item["sample"]) == mode and item["sample"]["source_kind"] == kind
                        ]
                    )
                    for kind in SOURCE_KINDS
                }
                for mode in ("FRONT_ONLY", "FRONT_WITH_BACK_ASSISTANCE")
            },
            "current_metrics_by_evaluation_mode": current_scope["current_metrics_by_evaluation_mode"],
            "comparison_policy": "An unpaired supplemental cohort remains separate. Only the same frozen manifest, input image/mode set and configuration supports a paired baseline/current comparison; historical/candidate runs do not become current results.",
        }
    inventory_manifest = {
        "schema_version": "1.0",
        "purpose": "Sanitized source inventory only; no ground-truth values, source images or private image paths. Re-run from the private hash-bound ground-truth manifests.",
        "source_sha256": current_source_hash,
        "counts": total_counts,
        "source_manifests": [
            {
                "dataset_id": item["dataset_id"],
                "sha256": item["sha256"],
                "declared_sample_count": item["sample_count"],
            }
            for item in manifests_public
        ],
        "samples": [],
    }
    for entry in sorted(entries, key=lambda item: item["sample"]["id"]):
        sample = entry["sample"]
        source_category = "real" if sample["source_kind"] in ("camera_real", "scan_real") else sample["source_kind"]
        card_alias = hashlib.sha256(
            f"clearline-coverage-card-v1:{source_category}:{sample['card_group']}".encode()
        ).hexdigest()[:20]
        visibility = sample.get("expected", {}).get("field_visibility", {})
        authorization = sample.get("authorization", {})
        inventory_manifest["samples"].append(
            {
                "sample_id": sample["id"],
                "source_kind": sample["source_kind"],
                "issuing_state": sample["issuing_state"],
                "design": _design(sample, refs)[0],
                "layout_id": sample["layout_id"],
                "card_orientation": sample.get("card_orientation", "unknown"),
                "orientation_metadata": sample.get("orientation_metadata"),
                "capture_transform": sample.get("capture_transform"),
                "conditions": sample["conditions"],
                "capture_mode": sample.get("capture_mode", "unknown"),
                "card_group_alias": card_alias,
                "image_sha256": sample.get("image_sha256"),
                "annotation_status": sample["annotation"]["status"],
                "human_review_recorded": sample["annotation"]["status"] == "human_verified"
                and bool(sample["annotation"].get("reviewers"))
                and bool(sample["annotation"].get("reviewed_at")),
                "authorization": {
                    "status": authorization["status"],
                    **{
                        key: authorization.get(key)
                        for key in (
                            "evaluation_permitted",
                            "training_permitted",
                            "redistribution_permitted",
                        )
                    },
                },
                "readable_field_names": sorted(field for field, state in visibility.items() if state == "readable"),
                "not_printed_field_names": sorted(
                    field for field, state in visibility.items() if state == "not_printed"
                ),
                "out_of_scope_field_names": sorted(
                    field for field, state in visibility.items() if state == "out_of_scope"
                ),
                "expected_manifest_sha256": entry["manifest_sha256"],
                "evaluation_mode": _evaluation_mode(sample),
                "split": sample["split"],
                "benchmark_ready": not entry["readiness_reasons"],
                "ineligible_reasons": entry["readiness_reasons"],
            }
        )
    state_rows, cells = [], []
    for code, name in states.items():
        selected = [entry for entry in entries if entry["sample"]["issuing_state"] == code]
        samples = [entry["sample"] for entry in selected]
        counts = _counts(selected)
        scored = _aggregate_scope(selected, all_evidence)
        design_ids = sorted({_design(sample, refs)[0] for sample in samples}) or ["unknown"]
        known_designs = sorted({design for design in design_ids if design != "unknown"})
        gaps = []
        if not counts["authorized_real_images"]:
            gaps.append("No authorized real camera photos or scans; real-world accuracy is not_run.")
        if not known_designs:
            gaps.append("Official design/version unknown; authored layout IDs are not verified state designs.")
        else:
            gaps.append(
                "Only the listed official sample design is documented; other circulating designs remain unknown."
            )
        if counts["ground_truth_not_ready_image_count"]:
            gaps.append(
                f"{counts['ground_truth_not_ready_image_count']} source images lack benchmark-ready ground truth/permission."
            )
        if not scored["current_tested_image_count"]:
            gaps.append("No hash-bound inference results for the current source/configuration.")
        if scored["problem_fields"]:
            gaps.append("Current cohort errors: " + ", ".join(scored["problem_fields"]) + ".")
        if scored["full_document_annotation_incomplete_count"]:
            gaps.append(
                f"Full-document truth/critical semantic mapping incomplete for {scored['full_document_annotation_incomplete_count']} current readable images; full-document successes are not awarded."
            )
        gaps.append("No independent representative validation/holdout with a frozen calibrated acceptance policy.")
        row = {
            "code": code,
            "name": name,
            "registered": True,
            "implemented": {
                "generic_front_pipeline": implementation["generic_front_pipeline"],
                "state_specific_verified_profile": bool(implementation["verified_profiles_by_state"].get(code)),
                "verified_profile_references": implementation["verified_profiles_by_state"].get(code, []),
            },
            "tested": {
                "current_actual_ocr": scored["current_tested_image_count"] > 0,
                "historical_actual_ocr": scored["historical_result_count"] > 0,
                "authorized_real_current": any(
                    item["current"]
                    and item["key"] in {entry["key"] for entry in selected}
                    and item["sample"]["source_kind"] in ("camera_real", "scan_real")
                    and item["sample"].get("authorization", {}).get("evaluation_permitted") is True
                    for item in all_evidence
                ),
                "parser_unit_tests_are_not_image_tests": True,
            },
            "validated": {
                "for_stated_scope": False,
                "reason": "No approved population/scope validation contract with independent authorized real data and calibrated release criteria.",
            },
            "status": _status(counts, scored["current_metrics_by_source_kind"]),
            "designs": design_ids,
            "known_official_design_count": len(known_designs),
            "authored_layout_ids": sorted(
                {
                    sample["layout_id"]
                    for sample in samples
                    if sample["source_kind"] == "synthetic"
                    and sample["annotation"]["status"] in ("authored", "human_verified")
                }
            ),
            "synthetic_layout_ids": sorted(
                {sample["layout_id"] for sample in samples if sample["source_kind"] == "synthetic"}
            ),
            "document_kinds_observed": sorted(
                {
                    sample.get(
                        "document_kind",
                        sample.get("expected", {}).get("document_type", "unknown"),
                    )
                    for sample in samples
                }
            ),
            "document_kind_scope": ["US_DRIVER_LICENSE"],
            "orientation_observed": sorted({sample.get("card_orientation", "unknown") for sample in samples})
            or ["unknown"],
            "evaluation_modes": sorted(
                {_evaluation_mode(sample) for sample in samples}
                | {
                    _evaluation_mode(item["sample"])
                    for item in all_evidence
                    if item["key"] in {entry["key"] for entry in selected}
                }
            )
            or ["FRONT_ONLY"],
            "conditions_observed": sorted({condition for sample in samples for condition in sample["conditions"]}),
            "conditions_without_samples": _missing_conditions(samples),
            "authorized_real_conditions_without_samples": _missing_conditions(
                [
                    sample
                    for sample in samples
                    if sample["source_kind"] in ("camera_real", "scan_real")
                    and sample.get("authorization", {}).get("evaluation_permitted") is True
                ]
            ),
            "counts": counts,
            **scored,
            "gaps": gaps,
        }
        state_rows.append(row)
        grouped = defaultdict(list)
        cell_entries = list(selected)
        # One image may be evaluated in both modes. Count its pixels once in
        # inventory, but retain distinct cells and current predictions per mode.
        present = {(entry["key"], _evaluation_mode(entry["sample"])) for entry in cell_entries}
        selected_keys = {entry["key"] for entry in selected}
        for item in all_evidence:
            pair = (item["key"], _evaluation_mode(item["sample"]))
            if item["key"] in selected_keys and pair not in present:
                cell_entries.append(
                    {
                        "key": item["key"],
                        "sample": item["sample"],
                        "readiness_reasons": _readiness(item["sample"], check_files),
                    }
                )
                present.add(pair)
        for entry in cell_entries:
            sample = entry["sample"]
            key = (
                _design(sample, refs)[0],
                sample["layout_id"],
                sample.get("document_kind", sample["expected"].get("document_type", "unknown")),
                "+".join(sorted(sample["conditions"])),
                sample["source_kind"],
                sample.get("card_orientation", "unknown"),
                _evaluation_mode(sample),
            )
            grouped[key].append(entry)
        for key, group in sorted(grouped.items()):
            design, layout, document, condition, kind, orientation, mode = key
            group_scope = _aggregate_scope(group, all_evidence, mode)
            group_counts = _counts(group)
            cells.append(
                {
                    "code": code,
                    "name": name,
                    "design": design,
                    "layout_id": layout,
                    "layout_provenance": sorted(
                        {entry["sample"].get("layout_provenance", "unknown") for entry in group}
                    ),
                    "design_references": _design(group[0]["sample"], refs)[1],
                    "document_kind": document,
                    "condition": condition,
                    "source_kind": kind,
                    "card_orientation": orientation,
                    "orientation_metadata": group[0]["sample"].get("orientation_metadata"),
                    "capture_transforms": [entry["sample"].get("capture_transform") for entry in group],
                    "evaluation_mode": mode,
                    "counts": group_counts,
                    **group_scope,
                    "status": _status(group_counts, group_scope["current_metrics_by_source_kind"]),
                    "validated_for_stated_scope": False,
                }
            )
        if not grouped:
            cells.append(
                {
                    "code": code,
                    "name": name,
                    "design": "unknown",
                    "layout_id": "unknown",
                    "design_references": [],
                    "document_kind": "US_DRIVER_LICENSE",
                    "condition": "all_required_conditions_unrepresented",
                    "source_kind": "not_available",
                    "card_orientation": "unknown",
                    "evaluation_mode": "FRONT_ONLY",
                    "counts": counts,
                    **scored,
                    "status": "NOT_TESTED",
                    "validated_for_stated_scope": False,
                }
            )

    if len(state_rows) != 51 or {row["code"] for row in state_rows} != STATES:
        raise AssertionError("Coverage output lost a jurisdiction.")
    real_states = [row["code"] for row in state_rows if row["tested"]["authorized_real_current"]]
    unassigned = [entry for entry in entries if entry["sample"]["issuing_state"] == "UNKNOWN"]
    groups = defaultdict(set)
    for entry in entries:
        sample = entry["sample"]
        groups[
            (
                "real" if sample["source_kind"] in ("camera_real", "scan_real") else sample["source_kind"],
                sample["card_group"],
            )
        ].add(sample["split"])
    if fingerprint(app_root) != current_source_hash:
        raise ValueError("Application sources changed while building the matrix; freeze them and rerun.")
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(UTC).isoformat(),
        "source_sha256": current_source_hash,
        "source_unchanged_while_building_matrix": fingerprint(app_root) == current_source_hash,
        "coverage_tool_sha256": _sha(Path(__file__)),
        "full_scope_scorer_sha256": _sha(ROOT / "evaluation/full_scope.py")
        if (ROOT / "evaluation/full_scope.py").is_file()
        else None,
        "registry_source": {
            "reference": "backend/app/classification/jurisdictions.py",
            "sha256": _sha(app_root / "app/classification/jurisdictions.py"),
        },
        "implementation": implementation,
        "references": refs,
        "evidence_selection": "Explicit last matching role=current run per image hash; other actual runs remain historical/candidate/exploratory. No best-score selection; no mocks, oracle or manually corrected outputs scored.",
        "current_configuration_contract": expected_config,
        "current_run_configuration_count": len(current_configs),
        "configuration_warning": "Current runs have differing configurations; interpret separate run evidence, not a single frozen production benchmark."
        if len(current_configs) > 1
        else None,
        "counts": total_counts,
        "current_metrics_by_source_kind": summary_scope["current_metrics_by_source_kind"],
        "current_metrics_by_source_kind_mode": "FRONT_ONLY",
        "current_metrics_by_evaluation_mode": summary_scope["current_metrics_by_evaluation_mode"],
        "current_scored_image_counts_by_evaluation_mode": summary_scope[
            "current_scored_image_counts_by_evaluation_mode"
        ],
        "cohort_comparisons": cohort_comparisons,
        "current_scored_image_counts": summary_scope["current_scored_image_counts"],
        "current_unscored_image_counts": summary_scope["current_unscored_image_counts"],
        "summary": {
            "registered_jurisdictions": 51,
            "generic_implemented_jurisdictions": 51 if implementation["generic_front_pipeline"] else 0,
            "current_actual_ocr_jurisdictions": sum(row["tested"]["current_actual_ocr"] for row in state_rows),
            "historical_actual_ocr_jurisdictions": sum(row["tested"]["historical_actual_ocr"] for row in state_rows),
            "authorized_real_tested_jurisdictions": len(real_states),
            "authorized_real_tested_state_codes": real_states,
            "validated_jurisdictions": 0,
            "current_actual_unique_image_count": len({item["key"] for item in all_evidence if item["current"]}),
            "current_actual_unique_card_count": len(
                {
                    (
                        "real"
                        if item["sample"]["source_kind"] in ("camera_real", "scan_real")
                        else item["sample"]["source_kind"],
                        item["sample"]["card_group"],
                    )
                    for item in all_evidence
                    if item["current"]
                }
            ),
            "current_actual_schematic_layout_count": len(
                {
                    item["sample"]["layout_id"]
                    for item in all_evidence
                    if item["current"]
                    and item["sample"]["source_kind"] == "synthetic"
                    and item["sample"]["annotation"]["status"] in ("authored", "human_verified")
                }
            ),
            "known_official_designs_with_source_images": len(
                {_design(entry["sample"], refs)[0] for entry in entries} - {"unknown"}
            ),
            "authored_schematic_layout_count": total_counts["authored_schematic_layout_count"],
            "unreviewed_synthetic_layout_count": total_counts["unreviewed_synthetic_layout_count"],
            "state_status_counts": dict(Counter(row["status"] for row in state_rows)),
            "card_groups_crossing_declared_splits": sum(len(splits) > 1 for splits in groups.values()),
            "unknown_issuer_image_count": len(unassigned),
        },
        "metric_scope": {
            "field_accuracy": "Printed canonical exact match from the address-inclusive full_scope scorer; strict transcription and normalization reported separately.",
            "document_accuracy": "All predeclared critical fields including address components; legacy five-slot success does not confer full-document credit.",
            "source_kinds_never_pooled": list(SOURCE_KINDS),
            "evaluation_modes_never_pooled": [
                "FRONT_ONLY",
                "FRONT_WITH_BACK_ASSISTANCE",
            ],
            "target_per_field_and_document": TARGET,
            "validation_claim": "None; a small schematic/specimen score cannot establish 99% on real population.",
            "latency_scope": "Per-request recorded backend duration; browser upload-to-display latency is a separate measurement. Small-cell p95 is descriptive only.",
        },
        "manifests": manifests_public,
        "runs": run_public,
        "rejected_records": rejections,
        "sanitized_dataset_manifest": inventory_manifest,
        "jurisdictions": state_rows,
        "cells": cells,
        "unknown_issuer_scope": {
            "counts": _counts(unassigned),
            **_aggregate_scope(unassigned, all_evidence),
        },
    }


def _percentage(value: Any) -> str:
    fraction = _fraction(value)
    if fraction is None:
        return "not_scored"
    suffix = ""
    if isinstance(value, dict) and value.get("denominator") is not None:
        suffix = f" (n={value['denominator']})"
    return f"{100 * fraction:.2f}%{suffix}"


def _display_metric(row: dict, key: str) -> str:
    output = []
    partitions = {
        kind if mode == "FRONT_ONLY" else f"{mode}/{kind}": metrics
        for mode, kinds in row["current_metrics_by_evaluation_mode"].items()
        for kind, metrics in kinds.items()
    }
    for kind, metrics in partitions.items():
        if metrics is None:
            continue
        if key == "field":
            value = metrics.get("printed_field_canonical_exact_match")
        elif key == "document":
            value = metrics.get("complete_document", {}).get("exact_match")
        elif key == "accepted":
            value = metrics.get("automatic_acceptance_coverage")
        else:
            value = metrics.get("latency_ms", {}).get("p95")
        result = (
            f"{value:.0f} ms"
            if key == "latency" and isinstance(value, (int, float))
            else "not_run"
            if key == "latency"
            else _percentage(value)
        )
        output.append(f"{kind}: {result}")
    return "; ".join(output) or "not_run"


def table_rows(matrix: dict) -> list[dict[str, Any]]:
    result = []
    for row in matrix["jurisdictions"]:
        result.append(
            {
                "State": f"{row['code']} — {row['name']}",
                "Design": ", ".join(row["designs"]),
                "Real unique cards": row["counts"]["authorized_real_unique_cards"],
                "Synthetic/specimen": f"{row['counts']['synthetic_images']} synthetic images/{row['counts']['synthetic_unique_cards']} cards; {row['counts']['official_specimen_images']} specimen images/{row['counts']['official_specimen_unique_cards']} cards",
                "Field accuracy": _display_metric(row, "field"),
                "Document accuracy": _display_metric(row, "document"),
                "Auto-accept rate": _display_metric(row, "accepted"),
                "p95": _display_metric(row, "latency"),
                "Status": row["status"],
                "Gaps": " ".join(row["gaps"]),
            }
        )
    return result


def write_outputs(matrix: dict, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "jurisdiction-matrix.json").write_text(
        json.dumps(matrix, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )
    rows = table_rows(matrix)
    with (output_dir / "jurisdiction-matrix.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    detail_rows = []
    for cell in matrix["cells"]:
        detail_rows.append(
            {
                "State": cell["code"],
                "Design": cell["design"],
                "Layout ID": cell["layout_id"],
                "Document kind": cell["document_kind"],
                "Photo conditions": cell["condition"],
                "Source kind": cell["source_kind"],
                "Orientation": cell["card_orientation"],
                "Evaluation mode": cell["evaluation_mode"],
                "Unique cards": cell["counts"]["unique_card_count"],
                "Images": cell["counts"]["image_count"],
                "Benchmark-ready images": cell["counts"]["benchmark_ready_image_count"],
                "Current actual OCR images": cell["current_tested_image_count"],
                "Incomplete full-document annotation images": cell["full_document_annotation_incomplete_count"],
                "Field accuracy": _display_metric(cell, "field"),
                "Document accuracy": _display_metric(cell, "document"),
                "Auto-accept rate": _display_metric(cell, "accepted"),
                "p95": _display_metric(cell, "latency"),
                "Status": cell["status"],
                "Problem fields": ", ".join(cell["problem_fields"]),
                "Result references": "; ".join(
                    f"{item['run']}#record={item['record_index']}" for item in cell["evidence"]
                ),
            }
        )
    with (output_dir / "jurisdiction-cells.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(detail_rows[0]))
        writer.writeheader()
        writer.writerows(detail_rows)
    gap_rows = [
        {
            "State": row["code"],
            "Official design coverage": ", ".join(row["designs"]),
            "Authorized real camera/scan images": row["counts"]["authorized_real_images"],
            "Unready annotations/permissions": row["counts"]["ground_truth_not_ready_image_count"],
            "Photo conditions without any sample": ", ".join(row["conditions_without_samples"]),
            "Photo conditions without authorized real sample": ", ".join(
                row["authorized_real_conditions_without_samples"]
            ),
            "Missing evidence": " ".join(row["gaps"]),
        }
        for row in matrix["jurisdictions"]
    ]
    with (output_dir / "jurisdiction-gaps.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(gap_rows[0]))
        writer.writeheader()
        writer.writerows(gap_rows)
    lines = [
        "# Jurisdiction evidence matrix",
        "",
        f"Generated from verified local manifests/results. Current backend source: `{matrix['source_sha256']}`.",
        "",
        f"Registered: 51. Authorized real jurisdictions with current test evidence: {matrix['summary']['authorized_real_tested_jurisdictions']}. Validated jurisdictions: 0.",
        "",
        "Metrics are separated by source kind and use the address-inclusive full-document contract. `not_run` means no eligible current evidence; unreviewed specimen annotations are never scored. Synthetic layout IDs are not official state designs. The p95 column is backend duration, not browser upload-to-display latency.",
        "",
        "| " + " | ".join(rows[0]) + " |",
        "| " + " | ".join("---" for _ in rows[0]) + " |",
    ]
    for row in rows:
        lines.append(
            "| " + " | ".join(str(value).replace("|", "\\|").replace("\n", " ") for value in row.values()) + " |"
        )
    lines += [
        "",
        "## Missing evidence",
        "",
        "For every state: obtain permission for independent camera photos and scans, identify circulating official designs from issuing authorities, label horizontal/vertical layouts, and have a human reviewer transcribe fields and visibility before inference. Cover clear, rotated, perspective, low light, shadow, glare, blur, low resolution, compressed, cropped, and cluttered inputs. Keep all captures of the same card/identity in one split. State IDs and learner permits need separate declared scopes; no Driver License result establishes their accuracy.",
        "",
        "The JSON contains per-field metrics, reviewed/ready counts, hash-bound actual-result references, rejected evidence and historical/current separation. The companion jurisdiction-cells.csv contains the state × design × document kind × photo-condition cells; jurisdiction-gaps.csv lists missing conditions per state. No independent calibrated validation contract has been approved, so no row is VALIDATED_FOR_STATED_SCOPE.",
        "",
        "## References",
        "",
    ]
    for ref in matrix["references"]:
        lines.append(
            f"- [{ref['title']}]({ref['source']}), published {ref.get('published_at', 'unknown')}; accessed {ref.get('accessed_at', 'unknown')}. {ref.get('verification', '')}"
        )
    (output_dir / "jurisdiction-matrix.md").write_text("\n".join(lines) + "\n")


def protect_output_paths(
    bindings: dict,
    evidence_path: Path,
    reference_path: Path,
    output_dir: Path,
    public_manifest: Path | None = None,
) -> None:
    """A report path must never overwrite frozen sources or machine evidence."""
    sources = {evidence_path.resolve(), reference_path.resolve()}
    base = evidence_path.resolve().parent

    def local(value: str) -> Path:
        path = Path(value).expanduser()
        return path.resolve() if path.is_absolute() else (base / path).resolve()

    manifest_paths = {local(value) for value in bindings.get("manifests", [])}
    for run in bindings.get("runs", []):
        manifest_paths.add(local(run["manifest"]))
        sources.update(local(run["results_dir"]) / name for name in ("summary.json", "records.json"))
    for path in manifest_paths:
        sources.add(path)
        manifest = load_dataset(path, require_benchmark_ready=False, check_files=False)
        for sample in manifest["samples"]:
            sources.add(resolve_local_path(path, sample["image_path"]))
            if sample.get("diagnostics", {}).get("oracle_path"):
                sources.add(resolve_local_path(path, sample["diagnostics"]["oracle_path"]))
    destinations = {
        (output_dir / name).resolve()
        for name in (
            "jurisdiction-matrix.json",
            "jurisdiction-matrix.csv",
            "jurisdiction-matrix.md",
            "jurisdiction-cells.csv",
            "jurisdiction-gaps.csv",
        )
    }
    if public_manifest:
        if public_manifest.resolve() in destinations:
            raise ValueError("Sanitized manifest and matrix output paths must differ.")
        destinations.add(public_manifest.resolve())
    if destinations & sources:
        raise ValueError(
            "Coverage outputs must not overwrite frozen images, annotations, bindings or actual result evidence."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--evidence",
        type=Path,
        required=True,
        help="JSON with manifests[] and explicit labelled runs[].",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--app-root", type=Path, default=ROOT / "backend")
    parser.add_argument(
        "--references",
        type=Path,
        default=ROOT / "evaluation/jurisdiction-reference-evidence.json",
    )
    parser.add_argument(
        "--public-manifest",
        type=Path,
        help="Write a sanitized field-name-only source inventory, never ground truth values/images.",
    )
    parser.add_argument(
        "--metadata-only",
        action="store_true",
        help="Inventory without source image verification; all accuracy remains unscored.",
    )
    args = parser.parse_args()
    bindings = json.loads(args.evidence.read_text())
    refs = json.loads(args.references.read_text())
    matrix = build_matrix(
        bindings,
        base_dir=args.evidence.resolve().parent,
        app_root=args.app_root.resolve(),
        references=refs,
        check_files=not args.metadata_only,
    )
    protect_output_paths(bindings, args.evidence, args.references, args.output_dir, args.public_manifest)
    write_outputs(matrix, args.output_dir)
    if args.public_manifest:
        args.public_manifest.parent.mkdir(parents=True, exist_ok=True)
        args.public_manifest.write_text(
            json.dumps(
                matrix["sanitized_dataset_manifest"],
                ensure_ascii=False,
                indent=2,
                allow_nan=False,
            )
            + "\n"
        )
    print(
        json.dumps(
            {
                "output_dir": str(args.output_dir),
                "summary": matrix["summary"],
                "counts": matrix["counts"],
                "rejected_record_count": len(matrix["rejected_records"]),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
