import json
import shutil
import subprocess

import pytest

from app.core.errors import ServiceError
from app.schemas.models import OCRResult
from app.security.signatures import ResultSigner


def signed_result():
    signer = ResultSigner("test-signature-key")
    result = OCRResult(
        request_id="synthetic-browser-roundtrip",
        image={"width": 900, "height": 600},
        processing={"duration_ms": 120.0, "scores_calibrated": False},
        quality={"metrics": {"brightness_mean": 0.0, "nested": [1.0, -0.0, {"enabled": True}]}},
    )
    return signer, signer.sign(result)


def test_signature_survives_actual_javascript_json_roundtrip():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is needed to verify the actual browser JSON roundtrip")
    signer, result = signed_result()
    browser = subprocess.run(
        [
            node,
            "-e",
            "process.stdin.setEncoding('utf8');let data='';process.stdin.on('data',c=>data+=c);process.stdin.on('end',()=>process.stdout.write(JSON.stringify(JSON.parse(data))));",
        ],
        input=result.model_dump_json(),
        text=True,
        capture_output=True,
        check=True,
    )
    parsed = json.loads(browser.stdout)
    assert isinstance(parsed["processing"]["duration_ms"], int)
    assert isinstance(parsed["quality"]["metrics"]["brightness_mean"], int)
    assert parsed["quality"]["metrics"]["nested"][2]["enabled"] is True
    signer.verify(OCRResult.model_validate(parsed))


@pytest.mark.parametrize("change", ["duration", "boolean"])
def test_numeric_canonicalization_still_rejects_real_tampering(change):
    signer, result = signed_result()
    if change == "duration":
        result.processing["duration_ms"] = 121
    else:
        result.processing["scores_calibrated"] = 0
    with pytest.raises(ServiceError) as error:
        signer.verify(result)
    assert error.value.code == "RESULT_PROVENANCE_INVALID"
