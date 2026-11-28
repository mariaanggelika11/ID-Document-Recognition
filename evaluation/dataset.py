"""Dataset provenance and annotation gates, separate from machine predictions.

This registry intentionally distinguishes actual identity captures, scans,
official specimens and authored synthetic cards. A specimen is never relabeled
as an authorized real identity merely because a camera photographed it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

SOURCE_KINDS = ("camera_real", "scan_real", "official_specimen", "synthetic")
STATES = frozenset(
    "AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY DC".split()
)
FIELDS = frozenset(
    (
        "license_number first_name given_names middle_name last_name name_suffix full_name date_of_birth issue_date expiration_date street_address address_line_2 city state zip_code license_class sex height weight eye_color hair_color restrictions endorsements document_discriminator real_id_indicator under_21_indicator"
    ).split()
)
VISIBILITY = frozenset(("readable", "unreadable", "not_printed", "cropped", "out_of_scope"))
SPLITS = frozenset(("development", "validation", "test"))
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,119}$")
SHA_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class DatasetValidationError(ValueError):
    """An invalid or unreviewed registry must not become accuracy evidence."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DatasetValidationError(message)


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _string_list(value: Any, *, allow_empty: bool = False) -> bool:
    return isinstance(value, list) and (allow_empty or bool(value)) and all(_text(item) for item in value)


def resolve_local_path(manifest_path: Path, value: str) -> Path:
    _require(
        _text(value) and "://" not in value and "\x00" not in value,
        "Paths must identify local files.",
    )
    path = Path(value).expanduser()
    return path.resolve() if path.is_absolute() else (manifest_path.parent / path).resolve()


def _validate_expected(sample: dict[str, Any], ready: bool) -> None:
    expected = sample.get("expected")
    _require(
        isinstance(expected, dict),
        "Each sample requires an expected annotation object.",
    )
    fields = expected.get("fields")
    _require(isinstance(fields, dict), "expected.fields must be a string/null map.")
    _require(
        all(key in FIELDS and (value is None or _text(value)) for key, value in fields.items()),
        "Unknown field or non-string/empty expected value.",
    )
    visibility = expected.get("field_visibility", {})
    _require(isinstance(visibility, dict), "field_visibility must be a map.")
    for key, state in visibility.items():
        _require(
            (key in fields or key == "issuing_jurisdiction") and state in VISIBILITY,
            "Invalid field visibility annotation.",
        )
        value = expected.get("issuing_jurisdiction") if key == "issuing_jurisdiction" else fields[key]
        _require(
            _text(value) if state == "readable" else value is None,
            "Visibility and truth disagree.",
        )
    reasons = expected.get("visibility_reasons", {})
    _require(
        isinstance(reasons, dict) and all(key in visibility and _text(reason) for key, reason in reasons.items()),
        "Visibility reasons must identify annotated fields and contain nonempty reasons.",
    )
    _require(
        all(key in reasons for key, state in visibility.items() if state in ("cropped", "out_of_scope")),
        "Cropped and out-of-scope annotations require an explicit reason.",
    )
    transcriptions = expected.get("transcriptions", {})
    _require(
        isinstance(transcriptions, dict)
        and all(
            key in visibility and visibility[key] == "readable" and _text(value)
            for key, value in transcriptions.items()
        ),
        "Printed transcriptions require readable field annotations and nonempty strings.",
    )
    if "full_document_contract" in expected:
        from evaluation.full_scope import validate_full_document_contract

        try:
            validate_full_document_contract(expected)
        except ValueError as error:
            raise DatasetValidationError(str(error)) from None
    if "issuing_jurisdiction" in expected:
        _require(
            expected["issuing_jurisdiction"] in STATES | {None},
            "Unknown expected issuing jurisdiction.",
        )
    if "given_name_field" in expected:
        _require(
            expected["given_name_field"] in ("first_name", "given_names"),
            "given_name_field must choose the printed semantic slot.",
        )
    if "document_type" in expected:
        _require(
            expected["document_type"] in ("US_DRIVER_LICENSE", "UNKNOWN"),
            "Unknown expected document type.",
        )
    if ready:
        _require(
            bool(fields) and set(fields) <= set(visibility),
            "Benchmark annotations require visibility for every scored field.",
        )
        _require(
            "issuing_jurisdiction" in visibility and "document_type" in expected,
            "Benchmark annotations require issuer visibility and document type.",
        )
        _require(
            sample.get("readability") in ("readable", "unreadable", "negative"),
            "Benchmark readability must be annotated before inference.",
        )
        if sample["readability"] == "readable":
            _require(
                expected["document_type"] == "US_DRIVER_LICENSE",
                "Readable positives must be front US licenses.",
            )
        if expected.get("issuing_jurisdiction"):
            _require(
                sample["issuing_state"] == expected["issuing_jurisdiction"],
                "State metadata and annotated issuer disagree.",
            )


def _validate_annotation(sample: dict[str, Any], ready: bool) -> None:
    annotation = sample.get("annotation")
    _require(isinstance(annotation, dict), "An annotation review record is required.")
    _require(
        annotation.get("status") in ("draft", "machine_transcribed", "authored", "human_verified"),
        "Unknown annotation status.",
    )
    _require(
        _string_list(annotation.get("reviewers", []), allow_empty=True),
        "Reviewers must be an opaque identifier list.",
    )
    if annotation["status"] == "human_verified":
        _require(
            bool(annotation.get("reviewers")),
            "Human-verified annotations require reviewer identifiers.",
        )
        try:
            date.fromisoformat(annotation.get("reviewed_at", ""))
        except (TypeError, ValueError):
            raise DatasetValidationError("Human-verified annotations require reviewed_at YYYY-MM-DD.") from None
    if annotation["status"] == "authored":
        _require(
            sample["source_kind"] == "synthetic" and _text(annotation.get("author")),
            "Authored annotations are restricted to declared synthetic fixtures.",
        )
    if ready:
        permitted = ("authored", "human_verified") if sample["source_kind"] == "synthetic" else ("human_verified",)
        _require(
            annotation["status"] in permitted,
            "Unverified annotations cannot be benchmark ground truth.",
        )


def _validate_diagnostics(sample: dict[str, Any], path: Path, check_files: bool) -> None:
    diagnostics = sample.get("diagnostics")
    if diagnostics is None:
        return
    _require(
        isinstance(diagnostics, dict) and set(diagnostics) <= {"oracle_path", "manual_crop"},
        "Unknown diagnostic annotation field.",
    )
    crop = diagnostics.get("manual_crop")
    if crop is not None:
        _require(
            isinstance(crop, list)
            and len(crop) == 4
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in crop),
            "manual_crop must be a finite [left,top,right,bottom] rectangle.",
        )
        _require(
            0 <= crop[0] < crop[2] and 0 <= crop[1] < crop[3],
            "manual_crop must be positive and nonempty.",
        )
    if "oracle_path" in diagnostics:
        oracle_path = resolve_local_path(path, diagnostics["oracle_path"])
        if check_files:
            _require(oracle_path.is_file(), "Oracle annotation file is unavailable.")
            oracle = json.loads(oracle_path.read_text())
            _require(
                isinstance(oracle, dict) and oracle.get("coordinate_space") == "original_exif_oriented",
                "Oracle coordinates must identify the EXIF-oriented original frame.",
            )
            _require(
                oracle.get("image_sha256") == sample.get("image_sha256"),
                "Oracle belongs to a different source image.",
            )
            allowed = (
                oracle.get("annotation_status") == "authored"
                and sample["source_kind"] == "synthetic"
                and _text(oracle.get("author"))
            )
            allowed = (
                allowed or oracle.get("annotation_status") == "human_verified" and _string_list(oracle.get("reviewers"))
            )
            _require(
                allowed,
                "Oracle must be explicitly authored synthetic or human-verified.",
            )
            tokens = oracle.get("tokens")
            _require(isinstance(tokens, list), "Oracle tokens must be a list.")
            ids = set()
            for token in tokens:
                _require(
                    isinstance(token, dict)
                    and _text(token.get("id"))
                    and token["id"] not in ids
                    and _text(token.get("text")),
                    "Oracle tokens need unique IDs and nonempty text.",
                )
                ids.add(token["id"])
                box = token.get("bbox")
                _require(
                    isinstance(box, list)
                    and len(box) == 4
                    and all(
                        isinstance(point, list)
                        and len(point) == 2
                        and all(
                            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0
                            for v in point
                        )
                        for point in box
                    ),
                    "Oracle boxes must be finite nonnegative quadrilaterals.",
                )
            field_ids = oracle.get("field_token_ids", {})
            _require(
                isinstance(field_ids, dict)
                and all(
                    key in FIELDS | {"issuing_jurisdiction"} and isinstance(value, list) and set(value) <= ids
                    for key, value in field_ids.items()
                ),
                "Oracle field-token references must exist.",
            )


def load_dataset(path: Path | str, require_benchmark_ready: bool = True, check_files: bool = True) -> dict[str, Any]:
    """Validate a provenance registry before inference or truth-based scoring.

    Draft validation allows pending permissions/annotations and missing files;
    callers must explicitly choose that mode and must not publish accuracy from
    such rows. Relative paths are relative to this manifest, never the process cwd.
    """
    path = Path(path).resolve()
    try:
        manifest = json.loads(path.read_text())
        _require(
            isinstance(manifest, dict) and manifest.get("schema_version") == "1.0",
            "Expected dataset schema_version 1.0.",
        )
        _require(
            _text(manifest.get("dataset_id")) and isinstance(manifest.get("samples"), list),
            "Expected dataset_id and sample list.",
        )
        ids, groups, hashes, paths = set(), {}, {}, {}
        for sample in manifest["samples"]:
            _require(isinstance(sample, dict), "Each sample must be an object.")
            sample_id = sample.get("id")
            _require(
                isinstance(sample_id, str) and ID_PATTERN.fullmatch(sample_id) and sample_id not in ids,
                "Sample IDs must be unique opaque safe identifiers.",
            )
            ids.add(sample_id)
            _require(
                isinstance(sample.get("card_group"), str) and ID_PATTERN.fullmatch(sample["card_group"]),
                "A card/identity group identifier is required.",
            )
            _require(
                sample.get("issuing_state") in STATES | {"UNKNOWN"},
                "Unknown state metadata.",
            )
            _require(
                _text(sample.get("layout_id")) and sample.get("split") in SPLITS,
                "Explicit layout and split required.",
            )
            _require(sample.get("source_kind") in SOURCE_KINDS, "Unknown source kind.")
            _require(
                _string_list(sample.get("conditions")),
                "Capture conditions must be annotated.",
            )
            if "capture_mode" in sample:
                _require(
                    sample["capture_mode"]
                    in (
                        "camera",
                        "scanner",
                        "camera_of_specimen",
                        "scan_of_specimen",
                        "digital_render",
                    ),
                    "Unknown capture mode.",
                )
                if sample["capture_mode"] in ("camera_of_specimen", "scan_of_specimen"):
                    _require(
                        sample["source_kind"] == "official_specimen",
                        "A specimen capture remains official_specimen.",
                    )
                allowed_capture = {
                    "camera_real": {"camera"},
                    "scan_real": {"scanner"},
                    "official_specimen": {
                        "camera_of_specimen",
                        "scan_of_specimen",
                        "digital_render",
                    },
                    "synthetic": {"digital_render"},
                }
                _require(
                    sample["capture_mode"] in allowed_capture[sample["source_kind"]],
                    "Capture mode contradicts source kind.",
                )
            image_path = resolve_local_path(path, sample.get("image_path"))
            group, split = sample["card_group"], sample["split"]
            _require(
                group not in groups or groups[group] == split,
                "Card/identity group leakage across splits.",
            )
            groups[group] = split
            _require(
                str(image_path) not in paths or paths[str(image_path)] == split,
                "Source image path leakage across splits.",
            )
            paths[str(image_path)] = split
            digest = sample.get("image_sha256")
            _require(
                digest is None or isinstance(digest, str) and SHA_PATTERN.fullmatch(digest),
                "Invalid image_sha256.",
            )
            if check_files:
                _require(image_path.is_file(), "Source image file is unavailable.")
                actual_digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
                _require(
                    digest is None or digest == actual_digest,
                    "Source image hash differs from annotated image.",
                )
                digest = actual_digest
            if digest:
                _require(
                    digest not in hashes or hashes[digest] == (split, group),
                    "Identical image bytes cannot cross splits or become independent card groups.",
                )
                hashes[digest] = (split, group)
            if require_benchmark_ready:
                _require(
                    bool(sample.get("image_sha256")),
                    "Benchmark inputs require a frozen image hash.",
                )
            authorization = sample.get("authorization")
            _require(
                isinstance(authorization, dict) and authorization.get("status") in ("approved", "pending", "rejected"),
                "Explicit authorization status required.",
            )
            for permission in (
                "evaluation_permitted",
                "training_permitted",
                "redistribution_permitted",
            ):
                if permission in authorization:
                    _require(
                        isinstance(authorization[permission], bool),
                        "Rights permissions must be explicit booleans.",
                    )
            if authorization["status"] == "approved" or require_benchmark_ready:
                _require(
                    authorization["status"] == "approved"
                    and all(_text(authorization.get(key)) for key in ("reference", "source", "license")),
                    "Approved usage requires recorded permission, source and rights basis.",
                )
            if require_benchmark_ready:
                _require(
                    authorization.get("evaluation_permitted") is True,
                    "Evaluation permission is required for benchmarks.",
                )
            _validate_annotation(sample, require_benchmark_ready)
            _validate_expected(sample, require_benchmark_ready)
            _validate_diagnostics(sample, path, check_files)
        _validate_protocol(manifest)
    except DatasetValidationError:
        raise
    except (OSError, TypeError, KeyError, ValueError):
        raise DatasetValidationError(
            "Dataset could not be loaded; check local files and annotation structure."
        ) from None
    return manifest


def _validate_protocol(manifest: dict[str, Any]) -> None:
    protocol = manifest.get("evaluation_protocol", {"kind": "development"})
    _require(
        isinstance(protocol, dict)
        and protocol.get("kind") in ("development", "known_layout_new_cards", "unseen_layouts"),
        "Unknown evaluation protocol.",
    )
    if "holdout_use" in protocol:
        use = protocol["holdout_use"]
        _require(
            isinstance(use, dict)
            and use.get("role") in ("development", "historical_regression", "one_shot_holdout")
            and isinstance(use.get("prior_evaluation_count"), int)
            and not isinstance(use.get("prior_evaluation_count"), bool)
            and use["prior_evaluation_count"] >= 0
            and isinstance(use.get("results_used_for_tuning"), bool),
            "Holdout use must explicitly record role, prior evaluation count and tuning history.",
        )
    if protocol["kind"] == "development":
        return
    _require(
        _text(protocol.get("configuration_fingerprint")),
        "Test protocols require a frozen configuration fingerprint.",
    )
    development = {sample["layout_id"] for sample in manifest["samples"] if sample["split"] == "development"}
    validation = {sample["layout_id"] for sample in manifest["samples"] if sample["split"] == "validation"}
    development |= set(protocol.get("development_layout_ids", []))
    validation |= set(protocol.get("validation_layout_ids", []))
    test = {sample["layout_id"] for sample in manifest["samples"] if sample["split"] == "test"}
    _require(
        bool(test) and not ({"unknown", "UNKNOWN"} & test),
        "Known/unseen layout tests need identified test layouts.",
    )
    if protocol["kind"] == "known_layout_new_cards":
        _require(
            test <= development,
            "Known-layout tests require prior development examples of every test layout.",
        )
    else:
        _require(
            not test & (development | validation),
            "Unseen test layouts were exposed during development/validation.",
        )
        _require(
            protocol.get("test_layouts_used_for_tuning") is False,
            "Unseen-layout tests must explicitly record no test-layout tuning.",
        )


def validate_collection(
    paths: list[Path | str],
    require_benchmark_ready: bool = True,
    check_files: bool = True,
) -> list[dict[str, Any]]:
    """Check source groups and image hashes across separate dataset manifests."""
    manifests = [load_dataset(path, require_benchmark_ready, check_files) for path in paths]
    groups, hashes = {}, {}
    development_layouts, validation_layouts = set(), set()
    for manifest in manifests:
        for sample in manifest["samples"]:
            group, split = sample["card_group"], sample["split"]
            _require(
                group not in groups or groups[group] == split,
                "Card/identity group leakage across manifests.",
            )
            groups[group] = split
            digest = sample.get("image_sha256")
            if digest:
                _require(
                    digest not in hashes or hashes[digest] == (split, group),
                    "Image bytes leak across manifests or independent groups.",
                )
                hashes[digest] = (split, group)
            if split == "development":
                development_layouts.add(sample["layout_id"])
            if split == "validation":
                validation_layouts.add(sample["layout_id"])
    for manifest in manifests:
        if manifest.get("evaluation_protocol", {}).get("kind") == "unseen_layouts":
            test = {sample["layout_id"] for sample in manifest["samples"] if sample["split"] == "test"}
            _require(
                not test & (development_layouts | validation_layouts),
                "Unseen layout was exposed in another development/validation manifest.",
            )
    return manifests


def dataset_summary(manifest: dict[str, Any]) -> dict[str, Any]:
    samples = manifest["samples"]
    partitions = {}
    for kind in SOURCE_KINDS:
        rows = [sample for sample in samples if sample["source_kind"] == kind]
        missing_slots = Counter()
        for row in rows:
            expected = row["expected"]
            given = expected.get("given_name_field") or (
                "given_names" if expected["fields"].get("given_names") else "first_name"
            )
            visible = expected.get("field_visibility", {})
            for name in (
                "license_number",
                given,
                "last_name",
                "date_of_birth",
                "issuing_jurisdiction",
            ):
                if (
                    visible.get(name) not in ("readable", "not_printed")
                    or name == "issuing_jurisdiction"
                    and visible.get(name) != "readable"
                ):
                    missing_slots[name] += 1
        partitions[kind] = {
            "image_count": len(rows),
            "unique_image_hash_count": len({row["image_sha256"] for row in rows if row.get("image_sha256")}),
            "card_group_count": len({row["card_group"] for row in rows}),
            "layout_count": len({row["layout_id"] for row in rows}),
            "annotation_status": dict(Counter(row["annotation"]["status"] for row in rows)),
            "missing_or_unreadable_critical_annotation_slots": dict(missing_slots),
            "benchmark_status": "not_run",
            "accuracy": None,
        }
    coverage = []
    for state in sorted(STATES):
        rows = [row for row in samples if row["issuing_state"] == state]
        real = [row for row in rows if row["source_kind"] in ("camera_real", "scan_real")]
        coverage.append(
            {
                "state": state,
                "status": "not_tested" if not rows else "limited",
                "real_image_count": len(real),
                "real_card_count": len({row["card_group"] for row in real}),
                "specimen_image_count": sum(row["source_kind"] == "official_specimen" for row in rows),
                "synthetic_image_count": sum(row["source_kind"] == "synthetic" for row in rows),
                "verified_official_layout_count": 0,
            }
        )
    return {
        "dataset_id": manifest["dataset_id"],
        "image_count": len(samples),
        "unique_image_hash_count": len({row["image_sha256"] for row in samples if row.get("image_sha256")}),
        "card_group_count": len({row["card_group"] for row in samples}),
        "by_source_kind": partitions,
        "state_coverage": coverage,
        "note": "Inventory is not inference accuracy or verified state-design coverage.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--draft",
        action="store_true",
        help="Inspect incomplete collection records; not valid accuracy evidence",
    )
    parser.add_argument("--skip-files", action="store_true", help="Schema/provenance validation only")
    parser.add_argument("--report", type=Path)
    parser.add_argument(
        "--reference",
        action="append",
        type=Path,
        default=[],
        help="Additional manifests for cross-file card/hash/layout leakage checks",
    )
    args = parser.parse_args()
    try:
        manifest = validate_collection(
            [args.manifest, *args.reference],
            require_benchmark_ready=not args.draft,
            check_files=not args.skip_files,
        )[0]
        report = dataset_summary(manifest)
        report["validation_mode"] = (
            "draft_ineligible_for_accuracy"
            if args.draft
            else "schema_only_files_not_verified"
            if args.skip_files
            else "benchmark_ready"
        )
        report["source_files_verified"] = not args.skip_files
        if args.report:
            _require(
                args.report.resolve() != args.manifest.resolve(),
                "Report must not overwrite annotations.",
            )
            args.report.parent.mkdir(parents=True, exist_ok=True)
            args.report.write_text(json.dumps(report, indent=2) + "\n")
    except DatasetValidationError as error:
        parser.exit(2, f"Dataset validation failed: {error}\n")
    print(json.dumps({key: report[key] for key in ("image_count", "card_group_count", "validation_mode")}))


if __name__ == "__main__":
    main()
