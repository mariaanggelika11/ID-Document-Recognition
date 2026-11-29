"""Paired local OCR and separately labelled text/geometry diagnosis.

Actual inference receives only image bytes, a MIME type, and a random request ID.
Reference text/boxes are never passed to the OCR service. Per-sample values and
images are written privately; the shareable report contains aggregate metrics.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import mimetypes
import os
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SOURCE_KINDS = ("camera_real", "scan_real", "official_specimen", "synthetic")
ROOT = Path(__file__).resolve().parents[1]


def private_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def fingerprint(app_root: Path) -> str:
    digest = hashlib.sha256()
    files = sorted((app_root / "app").rglob("*.py"))
    files += sorted(path for path in (app_root / "profiles").rglob("*") if path.is_file())
    for path in files:
        digest.update(str(path.relative_to(app_root)).encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def validate_app_root(app_root: Path) -> None:
    required = (
        "app/services/recognition.py",
        "app/core/config.py",
        "app/extraction/spatial.py",
    )
    if not all((app_root / name).is_file() for name in required) or not (app_root / "profiles").is_dir():
        raise ValueError(
            "Application source root must contain the requested app/ and profiles/, not a fallback import."
        )


def protect_sources(
    manifest_path: Path,
    manifest: dict,
    output: Path,
    labels: list[str],
    report_path: Path | None,
) -> None:
    from evaluation.dataset import resolve_local_path

    sources = {manifest_path.resolve()}
    for sample in manifest["samples"]:
        sources.add(resolve_local_path(manifest_path, sample["image_path"]))
        if sample.get("diagnostics", {}).get("oracle_path"):
            sources.add(resolve_local_path(manifest_path, sample["diagnostics"]["oracle_path"]))
    destinations = set()
    for label in labels:
        directory = output / label
        destinations.update(directory / name for name in ("records.json", "summary.json", "worker_log.json"))
        for sample in manifest["samples"]:
            case = directory / hashlib.sha256(sample["id"].encode()).hexdigest()[:16]
            destinations.update(
                case / name
                for name in (
                    "actual.json",
                    "oracle.json",
                    "manual_crop.json",
                    "errors.json",
                )
            )
    if report_path:
        destinations.add(report_path.resolve())
    if sources & {path.resolve() for path in destinations}:
        raise ValueError("Diagnostic outputs must not overwrite source images, annotations or their manifest.")


def expected_slots(sample: dict) -> dict:
    expected = sample["expected"]
    visibility = expected.get("field_visibility", {})
    values = {
        field: value
        for field, value in expected["fields"].items()
        if visibility.get(field) not in ("out_of_scope", "cropped", "unreadable")
    }
    if "issuing_jurisdiction" in expected:
        values["issuing_jurisdiction"] = expected["issuing_jurisdiction"]
    if "document_type" in expected:
        values["document_type"] = expected["document_type"]
    return values


def observed_value(prediction: dict, field: str):
    if field == "issuing_jurisdiction":
        return prediction.get("issuing_jurisdiction", {}).get("code")
    if field == "document_type":
        return prediction.get("document_type")
    return prediction.get("fields", {}).get(field, {}).get("value")


def normalized_evidence_text(value: str | None) -> str:
    # Diagnostic matching only. Scored exact-match values remain unchanged.
    return " ".join((value or "").split())


def box_overlap(first: list, second: list) -> bool:
    if len(first) != 4 or len(second) != 4:
        return False
    ax, ay = zip(*first)
    bx, by = zip(*second)
    intersection = max(0, min(max(ax), max(bx)) - max(min(ax), min(bx))) * max(
        0, min(max(ay), max(by)) - max(min(ay), min(by))
    )
    reference_area = max(1, (max(bx) - min(bx)) * (max(by) - min(by)))
    return intersection / reference_area >= 0.2


def diagnose_errors(
    sample: dict,
    actual: dict,
    oracle: dict | None = None,
    oracle_annotation: dict | None = None,
    manual: dict | None = None,
) -> list[dict]:
    """Hypotheses grounded in two paths; never infer an error stage from score alone."""
    reference = expected_slots(sample)
    actual_evidence = actual.get("evidence", [])
    errors = []
    visibility = sample["expected"].get("field_visibility", {})
    for key, truth in reference.items():
        value = observed_value(actual, key)
        if actual.get("status") != "error" and value == truth:
            continue
        token_ids = (oracle_annotation or {}).get("field_token_ids", {}).get(key, [])
        tokens = [token for token in (oracle_annotation or {}).get("tokens", []) if token["id"] in token_ids]
        relevant = [
            item
            for item in actual_evidence
            if any(box_overlap(item.get("bbox", []), token["bbox"]) for token in tokens)
        ]
        oracle_raw = oracle.get("fields", {}).get(key, {}).get("raw_value") if oracle else None
        raw_reference = oracle_raw if isinstance(oracle_raw, str) and oracle_raw else truth
        matching = [
            item
            for item in actual_evidence
            if isinstance(raw_reference, str)
            and normalized_evidence_text(raw_reference) in normalized_evidence_text(item.get("text"))
        ]
        oracle_matches = oracle is not None and observed_value(oracle, key) == truth
        manual_matches = manual is not None and observed_value(manual, key) == truth
        if actual.get("status") == "error":
            category = "timeout_or_service_failure"
            evidence = "Actual inference failed; no parser success can substitute for this request."
        elif visibility.get(key) == "not_printed":
            category = "unsupported_value_on_unprinted_field"
            evidence = "Independent annotation says this field is not printed."
        elif manual_matches:
            category = "crop_or_context_sensitive"
            evidence = "The separately annotated manual crop recovered this value through actual OCR; crop geometry, resolution and removed competing context still need inspection."
        elif matching:
            category = "field_mapping_or_candidate_selection"
            evidence = (
                "The exact reference character sequence is present in actual OCR evidence but not the returned field."
            )
        elif oracle is not None and not oracle_matches:
            category = "mapping_layout"
            evidence = "The same extractor also fails with separately reviewed/authored reference text and geometry."
        elif oracle_matches and tokens and not relevant:
            category = "text_detection_or_crop"
            evidence = "Oracle mapping succeeds; no actual text region overlaps the annotated field region by20% reference area."
        elif oracle_matches and relevant:
            category = "text_recognition_or_segmentation"
            evidence = "Oracle mapping succeeds; actual regions overlap but the reference text is absent."
        elif oracle_matches:
            category = "ocr_detection_or_recognition_unresolved"
            evidence = "Oracle mapping succeeds but no reviewed field-region references distinguish detection from recognition."
        else:
            category = "undetermined_requires_reviewed_reference"
            evidence = "No reviewed text/geometry or successful manual-crop comparison is available."
        errors.append(
            {
                "sample_id": sample["id"],
                "card_group": sample["card_group"],
                "source_kind": sample["source_kind"],
                "split": sample["split"],
                "layout_id": sample["layout_id"],
                "field": key,
                "expected": truth,
                "oracle_printed_reference": raw_reference if oracle else None,
                "actual": value,
                "field_visibility": visibility.get(key, "not_annotated"),
                "first_stage_hypothesis": category,
                "supporting_evidence": evidence,
                "oracle_value": observed_value(oracle, key) if oracle else None,
                "manual_crop_value": observed_value(manual, key) if manual else None,
                "reference_tokens": tokens,
                "relevant_actual_ocr": relevant or matching,
                "field_evidence_ids": actual.get("fields", {}).get(key, {}).get("evidence_ids", []),
                "duration_ms": actual.get("processing", {}).get("duration_ms"),
                "hypothesis_not_independent_detector_ground_truth": True,
            }
        )
    return errors


def validate_oracle(annotation: dict, sample: dict, image_sha256: str, size: tuple[int, int]) -> None:
    status = annotation.get("annotation_status")
    reviewers = annotation.get("reviewers")
    human = (
        status == "human_verified"
        and isinstance(reviewers, list)
        and bool(reviewers)
        and all(isinstance(item, str) and item.strip() for item in reviewers)
    )
    authored = (
        status == "authored"
        and sample["source_kind"] == "synthetic"
        and isinstance(annotation.get("author"), str)
        and bool(annotation["author"].strip())
    )
    if not (human or authored):
        raise ValueError(
            "Oracle text/positions require independent human verification or an explicitly authored synthetic reference."
        )
    if annotation.get("image_sha256") != image_sha256 or annotation.get("coordinate_space") != "original_exif_oriented":
        raise ValueError("Oracle image fingerprint/frame does not match this input.")
    tokens = annotation.get("tokens")
    if not isinstance(tokens, list) or not tokens:
        raise ValueError("Oracle must include verified text and quadrilaterals.")
    ids = set()
    for token in tokens:
        if not isinstance(token, dict) or not isinstance(token.get("id"), str) or not token["id"] or token["id"] in ids:
            raise ValueError("Oracle token IDs must be unique strings.")
        ids.add(token["id"])
        if not isinstance(token.get("text"), str) or not token["text"].strip():
            raise ValueError("Oracle token text must be nonempty.")
        bbox = token.get("bbox")
        if not isinstance(bbox, list) or len(bbox) != 4:
            raise ValueError("Oracle quadrilaterals must have four points.")
        for point in bbox:
            if (
                not isinstance(point, list)
                or len(point) != 2
                or any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in point)
            ):
                raise ValueError("Oracle coordinates must be numeric pairs.")
            x, y = point
            if not (0 <= x <= size[0] and 0 <= y <= size[1]):
                raise ValueError("Oracle coordinates must be in the EXIF-oriented original frame.")
    references = annotation.get("field_token_ids", {})
    if not isinstance(references, dict) or any(
        not isinstance(values, list) or not set(values).issubset(ids) for values in references.values()
    ):
        raise ValueError("Oracle field references must identify known token IDs.")


def oracle_prediction(annotation: dict, pixels, request_id: str) -> dict:
    """Shared production extractor/validator, but deliberately no detector/recognizer."""
    from app.schemas.models import Evidence, OCRResult
    from app.services.assessment import assess_extraction, flag_edge_values
    from app.services.document_reading import read_evidence
    from app.validation.rules import validate_result

    started = time.monotonic()
    evidence = [
        Evidence(
            id=token["id"],
            text=token["text"],
            bbox=token["bbox"],
            confidence=1.0,
            coordinate_space="original",
        )
        for token in annotation["tokens"]
    ]
    reading = read_evidence(evidence, pixels, True)
    height, width = pixels.shape[:2]
    result = OCRResult(
        request_id=request_id,
        document_type=reading.kind,
        issuing_jurisdiction=reading.jurisdiction,
        fields=reading.fields,
        evidence=reading.evidence,
        image={"width": width, "height": height},
        layout={"id": reading.profile["id"], "verified": reading.profile["verified"]},
        quality={"warnings": []},
    )
    result = validate_result(flag_edge_values(result))
    result.processing = {
        "duration_ms": round((time.monotonic() - started) * 1000, 2),
        "diagnostic_path": "reference_text_positions_shared_extractor",
        "not_end_to_end_ocr": True,
        "reference_annotation_status": annotation["annotation_status"],
        "perfect_recognition_score_assumed": 1.0,
        "extraction_assessment": assess_extraction(result, reading.coverage),
    }
    return result.model_dump()


def _metrics_sample(sample: dict) -> dict:
    return {
        **sample,
        "subject_group": sample["card_group"],
        "jurisdiction": sample["issuing_state"],
        "quality_group": "+".join(sample.get("conditions", [])),
    }


def aggregate(records: list[dict], samples: list[dict], *, score_annotations: bool = True) -> dict:
    from evaluation.full_scope import summarize_full_scope
    from evaluation.metrics import percentile, summarize

    by_id = {sample["id"]: _metrics_sample(sample) for sample in samples}
    partitions = {}
    for kind in SOURCE_KINDS:
        selected = [record for record in records if by_id[record["id"]]["source_kind"] == kind]
        if not score_annotations:
            durations = [record["actual"].get("processing", {}).get("duration_ms") for record in selected]
            durations = [
                value for value in durations if isinstance(value, (int, float)) and not isinstance(value, bool)
            ]
            partitions[kind] = {
                "run_status": "run" if selected else "not_run",
                "accuracy_status": "not_scored_pending_human_review" if selected else "not_run",
                "image_count": len(selected),
                "card_group_count": len({by_id[record["id"]]["card_group"] for record in selected}),
                "layout_count": len({by_id[record["id"]]["layout_id"] for record in selected}),
                "actual_ocr": None,
                "full_scope": None,
                "accuracy": None,
                "prediction_status_counts": dict(
                    Counter(record["actual"].get("status", "unknown") for record in selected)
                ),
                "latency_ms": {
                    "p50": percentile(durations, 0.5),
                    "p95": percentile(durations, 0.95),
                    "p99": percentile(durations, 0.99),
                },
                "reference_annotations_used_for_scoring": False,
            }
            continue
        rows = [(by_id[record["id"]], record["actual"]) for record in selected]
        groups = defaultdict(list)
        phases, states, splits, conditions = (defaultdict(list) for _ in range(4))
        for sample, prediction in rows:
            groups[sample["layout_id"]].append((sample, prediction))
            phases[prediction.get("processing", {}).get("execution_phase", "unknown")].append((sample, prediction))
            states[sample["issuing_state"]].append((sample, prediction))
            splits[sample["split"]].append((sample, prediction))
            conditions["+".join(sample.get("conditions", []))].append((sample, prediction))
        partitions[kind] = {
            "run_status": "run" if selected else "not_run",
            "image_count": len(rows),
            "card_group_count": len({sample["card_group"] for sample, _ in rows}),
            "layout_count": len(groups),
            "actual_ocr": summarize(rows),
            "full_scope": summarize_full_scope(rows),
            "by_layout": {name: summarize(values) for name, values in sorted(groups.items())},
            "by_execution_phase": {name: summarize(values) for name, values in sorted(phases.items())},
            "by_issuing_state": {name: summarize(values) for name, values in sorted(states.items())},
            "by_split": {name: summarize(values) for name, values in sorted(splits.items())},
            "by_conditions": {name: summarize(values) for name, values in sorted(conditions.items())},
            "error_category_counts": dict(
                Counter(error["first_stage_hypothesis"] for record in selected for error in record["errors"])
            ),
            "oracle_reference_counts": dict(
                Counter(record.get("oracle_annotation_status", "unavailable") for record in selected)
            ),
            "oracle_all_field_match_count": sum(record.get("oracle_all_fields_match") is True for record in selected),
            "manual_crop_run_count": sum(record.get("manual_crop_ran") is True for record in selected),
            "manual_crop_all_field_match_count": sum(
                record.get("manual_crop_all_fields_match") is True for record in selected
            ),
            "oracle_successes_excluded_from_actual_ocr_metrics": True,
        }
    return {
        "partitions": partitions,
        "normalization": "Exact canonical string comparison; diagnostic evidence-text matching is not scoring normalization.",
        "note": "Four source kinds stay separate. Oracle and manual-crop paths diagnose failures and never count as full-image OCR success. Authored references are not human-reviewed real data. Exploratory outputs are never scored against unverified annotations.",
    }


def _decode_original(payload: bytes):
    import cv2
    import numpy as np
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(payload)) as source:
        image = ImageOps.exif_transpose(source).convert("RGB")
        return image, cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def run_worker(
    manifest_path: Path,
    app_root: Path,
    directory: Path,
    *,
    select: list[str] | None = None,
    exploratory: bool = False,
) -> dict:
    from dotenv import load_dotenv

    from evaluation.dataset import load_dataset, resolve_local_path

    manifest_path, app_root, directory = (
        manifest_path.resolve(),
        app_root.resolve(),
        directory.resolve(),
    )
    manifest = load_dataset(manifest_path, require_benchmark_ready=not exploratory, check_files=True)
    samples = [sample for sample in manifest["samples"] if not select or sample["id"] in select]
    if select and not set(select).issubset({sample["id"] for sample in samples}):
        raise ValueError("Selected sample IDs must exist; a typo must not hide inputs.")
    if exploratory and any(
        sample["authorization"].get("status") != "approved"
        or sample["authorization"].get("evaluation_permitted") is not True
        for sample in samples
    ):
        raise ValueError("Exploratory inference does not bypass image-use authorization.")
    protect_sources(manifest_path, manifest, directory, [""], None)
    if not samples:
        report = {
            **aggregate([], []),
            "run_status": "not_run",
            "reason": "No authorized reviewed samples available in this manifest.",
            "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "source_sha256": fingerprint(app_root),
            "route_mocks": False,
            "model_loaded": False,
            "source_unchanged_during_run": True,
            "input_image_hashes": {},
            "configuration": None,
        }
        private_json(directory / "records.json", [])
        private_json(directory / "summary.json", report)
        return report
    validate_app_root(app_root)
    load_dotenv(ROOT / "backend/.env")
    sys.path.insert(0, str(app_root))
    from app.core.config import Settings
    from app.core.errors import ServiceError
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    imported_source = Path(sys.modules[RecognitionService.__module__].__file__).resolve()
    if not imported_source.is_relative_to(app_root / "app"):
        raise ValueError("An application module from another source version is already imported; use isolated workers.")

    source_before = fingerprint(app_root)
    settings = Settings()
    service = RecognitionService(settings, PaddleEngine(settings))
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    records = []
    for sample in samples:
        image_path = resolve_local_path(manifest_path, sample["image_path"])
        payload = image_path.read_bytes()
        image_hash = hashlib.sha256(payload).hexdigest()
        sample_dir = directory / hashlib.sha256(sample["id"].encode()).hexdigest()[:16]
        started = time.monotonic()
        cpu_started = time.process_time()
        try:
            # No expected value, filename, state/layout metadata, or reference
            # transcription enters this call. uuid is independent of identity.
            actual = service.recognize(
                payload,
                mimetypes.guess_type(image_path.name)[0],
                str(uuid.uuid4()),
                True,
            ).model_dump()
        except ServiceError as error:
            actual = {
                "status": "error",
                "requires_review": True,
                "fields": {},
                "error": {"code": error.code},
                "issuing_jurisdiction": {"code": None},
                "document_type": "UNKNOWN",
                "evidence": [],
                "processing": {"duration_ms": round((time.monotonic() - started) * 1000, 2)},
            }
        except Exception:
            # Keep the failed sample in the denominator without echoing a
            # provider/runtime exception that might contain identity text.
            actual = {
                "status": "error",
                "requires_review": True,
                "fields": {},
                "error": {"code": "DIAGNOSTIC_INFERENCE_FAILED"},
                "evidence": [],
                "issuing_jurisdiction": {"code": None},
                "document_type": "UNKNOWN",
                "processing": {"duration_ms": round((time.monotonic() - started) * 1000, 2)},
            }
        actual.setdefault("processing", {})["execution_boundary"] = "direct_service_in_process"
        actual["processing"]["deadline_limitation"] = (
            "Retry checks are cooperative; a native model call may overrun the budget. This diagnostic does not exercise the API worker isolation boundary."
        )
        actual["processing"]["cpu_time_ms"] = round((time.process_time() - cpu_started) * 1000, 2)
        try:
            import resource

            unit = 1 if sys.platform == "darwin" else 1024
            actual["processing"]["peak_rss_mb"] = round(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * unit / 1024**2, 2
            )
            actual["processing"]["peak_rss_scope"] = "process_highwater_since_startup_includes_previous_calls"
        except ImportError:
            pass
        private_json(sample_dir / "actual.json", actual)
        oracle = oracle_annotation = manual = None
        diagnostics = {} if exploratory else sample.get("diagnostics", {})
        if diagnostics:
            image, pixels = _decode_original(payload)
            if diagnostics.get("oracle_path"):
                oracle_annotation = json.loads(
                    resolve_local_path(manifest_path, diagnostics["oracle_path"]).read_text()
                )
                validate_oracle(oracle_annotation, sample, image_hash, image.size)
                oracle = oracle_prediction(oracle_annotation, pixels, str(uuid.uuid4()))
                private_json(sample_dir / "oracle.json", oracle)
            if diagnostics.get("manual_crop"):
                box = diagnostics["manual_crop"]
                if len(box) != 4 or not (0 <= box[0] < box[2] <= image.width and 0 <= box[1] < box[3] <= image.height):
                    raise ValueError("Manual crop must lie within the EXIF-oriented image.")
                crop = image.crop(tuple(box))
                stream = io.BytesIO()
                crop.save(stream, format="PNG")
                try:
                    manual = service.recognize(stream.getvalue(), "image/png", str(uuid.uuid4()), True).model_dump()
                except ServiceError as error:
                    manual = {
                        "status": "error",
                        "fields": {},
                        "error": {"code": error.code},
                    }
                manual["diagnostic_only_not_full_image_ocr"] = True
                private_json(sample_dir / "manual_crop.json", manual)
        errors = [] if exploratory else diagnose_errors(sample, actual, oracle, oracle_annotation, manual)
        private_json(sample_dir / "errors.json", errors)
        record = {
            "id": sample["id"],
            "image_sha256": image_hash,
            "actual": actual,
            "errors": errors,
            "oracle_annotation_status": oracle_annotation.get("annotation_status") if oracle_annotation else None,
            "oracle_all_fields_match": all(
                observed_value(oracle, key) == value for key, value in expected_slots(sample).items()
            )
            if oracle
            else None,
            "manual_crop_ran": manual is not None,
            "manual_crop_all_fields_match": all(
                observed_value(manual, key) == value for key, value in expected_slots(sample).items()
            )
            if manual
            else None,
        }
        records.append(record)
    private_json(directory / "records.json", records)
    configuration = {
        name: getattr(settings, name)
        for name in (
            "device",
            "detection_model",
            "recognition_model",
            "alternative_recognition_model",
            "alternative_reading_policy",
            "max_reading_attempts",
            "processing_budget_seconds",
        )
    }
    # Legacy pipelines used six; snapshots with only one batch setting shared
    # it between both recognizers. Keep each historical configuration truthful.
    configuration["recognition_batch_size"] = getattr(settings, "recognition_batch_size", 6)
    configuration["alternative_recognition_batch_size"] = getattr(
        settings, "alternative_recognition_batch_size", configuration["recognition_batch_size"]
    )
    report = {
        **aggregate(records, samples, score_annotations=not exploratory),
        "exploratory_unscored": exploratory,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "source_sha256": source_before,
        "source_unchanged_during_run": source_before == fingerprint(app_root),
        "configuration": configuration,
        "execution_boundary": "direct_service_in_process",
        "deadline_limitation": "A single native model call can overrun the cooperative service budget; isolated API termination is measured separately.",
        "route_mocks": False,
        "input_image_hashes": {sample["id"]: record["image_sha256"] for sample, record in zip(samples, records)},
    }
    private_json(directory / "summary.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--app-root", type=Path, default=ROOT / "backend")
    parser.add_argument("--baseline-app-root", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--sample", action="append")
    parser.add_argument(
        "--exploratory",
        action="store_true",
        help="Approved images without reviewed truth: infer privately, publish no accuracy scores",
    )
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.worker:
            run_worker(
                args.manifest.resolve(),
                args.app_root.resolve(),
                args.output_dir.resolve(),
                select=args.sample,
                exploratory=args.exploratory,
            )
            return
        output = args.output_dir.resolve()
        output.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(output, 0o700)
        versions = (
            {"baseline": args.baseline_app_root, "after": args.app_root}
            if args.baseline_app_root
            else {"current": args.app_root}
        )
        from evaluation.dataset import load_dataset

        manifest = load_dataset(
            args.manifest.resolve(),
            require_benchmark_ready=not args.exploratory,
            check_files=True,
        )
        protect_sources(args.manifest.resolve(), manifest, output, list(versions), args.report)
        reports = {}
        for label, app_root in versions.items():
            command = [
                sys.executable,
                "-m",
                "evaluation.diagnose",
                str(args.manifest.resolve()),
                "--app-root",
                str(app_root.resolve()),
                "--output-dir",
                str(output / label),
                "--worker",
            ]
            for sample in args.sample or []:
                command.extend(["--sample", sample])
            if args.exploratory:
                command.append("--exploratory")
            # Baseline and current imports live in separate processes. A shared
            # Python app module cache must never mix two versions' extractors.
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            private_json(
                output / label / "worker_log.json",
                {
                    "stdout": completed.stdout,
                    "stderr": completed.stderr,
                    "exit_code": completed.returncode,
                },
            )
            if completed.returncode:
                raise ValueError(
                    "Diagnostic worker failed; inspect dataset permissions/annotations/models. No raw model output is copied to general logs."
                )
            reports[label] = json.loads((output / label / "summary.json").read_text())
        report = {
            "test_kind": "actual_local_ocr_with_separate_reference_diagnosis",
            "versions": reports,
            "paired_input_hashes_match": reports.get("baseline", {}).get("input_image_hashes")
            == reports.get("after", {}).get("input_image_hashes")
            if "baseline" in reports
            else None,
            "raw_case_values_are_private": True,
            "note": "No human-reference or manual-crop result is included in actual full-image OCR success counts.",
        }
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
        print("Diagnostic runs complete. Aggregate report contains no field values; per-sample values remain private.")
    except (ValueError, TypeError, OSError, KeyError):
        parser.exit(
            2,
            "Diagnosis stopped. Check the dataset validator, reviewed references, local models and output permissions.\n",
        )


if __name__ == "__main__":
    main()
