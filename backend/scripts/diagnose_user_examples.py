"""Run user-authorized local examples without treating AI labels as ground truth.

Private predictions retain evidence/diagnostics. Public summaries contain field
names and machine statuses only. Original files are read, never copied/published.
"""

import argparse
import hashlib
import json
import mimetypes
import sys
import uuid
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from evaluation.diagnose import fingerprint, private_json  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--app-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    catalog = json.loads(args.cases.read_text())
    app_root = args.app_root.resolve()
    frozen = fingerprint(app_root)
    load_dotenv(ROOT / "backend/.env")
    sys.path.insert(0, str(app_root))
    from app.core.config import Settings
    from app.core.errors import ServiceError
    from app.ocr.engine import PaddleEngine
    from app.services.recognition import RecognitionService

    service = RecognitionService(Settings(), PaddleEngine(Settings()))
    cases = []
    for case in catalog["cases"]:
        path = Path(case["image_path"])
        payload = path.read_bytes()
        assert hashlib.sha256(payload).hexdigest() == case["image_sha256"]
        try:
            result = service.recognize(
                payload, mimetypes.guess_type(path.name)[0], str(uuid.uuid4()), True
            ).model_dump()
        except ServiceError as error:
            result = {"error": {"code": error.code, "status": error.status_code}}
        private_json(args.output_dir / (case["id"] + ".json"), result)
        cases.append(
            {
                "id": case["id"],
                "image_sha256": case["image_sha256"],
                "accuracy_scored": False,
                "source_kind": case["source_kind"],
                "document_type": result.get("document_type"),
                "issuer_code": result.get("issuing_jurisdiction", {}).get("code"),
                "populated_fields": [name for name, field in result.get("fields", {}).items() if field.get("value")],
                "warnings": [{"code": w["code"], "field": w.get("field")} for w in result.get("warnings", [])],
                "processing": result.get("processing"),
                "error": result.get("error"),
            }
        )
        print(
            json.dumps(
                {"id": case["id"], "field_count": len(cases[-1]["populated_fields"]), "error": cases[-1]["error"]}
            ),
            flush=True,
        )
    summary = {
        "source_sha256": frozen,
        "source_unchanged_during_run": frozen == fingerprint(app_root),
        "case_manifest_sha256": hashlib.sha256(args.cases.read_bytes()).hexdigest(),
        "route_mocks": False,
        "execution_boundary": "direct_service_in_process",
        "accuracy_scored": False,
        "note": "Unverified user-supplied reproduction examples. No human ground truth, population metric or real-state validation inferred.",
        "cases": cases,
    }
    private_json(args.output_dir / "summary.json", summary)


if __name__ == "__main__":
    main()
