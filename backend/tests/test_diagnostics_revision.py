"""Sensitive diagnostics require configured development mode AND explicit opt-in."""

from dataclasses import replace

from conftest import FixtureEngine
from fastapi.testclient import TestClient

from app.main import create_app


def test_diagnostics_disabled_by_default(client, auth, image_bytes):
    assert client.get("/api/v1/capabilities", headers=auth).json()["diagnostics_enabled"] is False
    response = client.post(
        "/api/v1/ocr/driver-license/front",
        headers=auth,
        files={"file": ("specimen.png", image_bytes, "image/png")},
        data={"diagnostics": "true"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "DIAGNOSTICS_DISABLED"


def test_opt_in_diagnostics_include_trace_but_normal_response_does_not(settings, auth, image_bytes, synthetic_evidence):
    with TestClient(
        create_app(replace(settings, diagnostics_enabled=True), FixtureEngine(synthetic_evidence))
    ) as client:
        assert client.get("/api/v1/capabilities", headers=auth).json()["diagnostics_enabled"] is True
        for opted_in in (False, True):
            response = client.post(
                "/api/v1/ocr/driver-license/front",
                headers=auth,
                files={"file": ("specimen.png", image_bytes, "image/png")},
                data={"diagnostics": str(opted_in).lower()},
            )
            assert response.status_code == 200
            result = response.json()
            if not opted_in:
                assert result.get("diagnostics") is None
                continue
            diagnostic = result["diagnostics"]
            assert diagnostic["enabled"] is True and diagnostic["sensitive"] is True
            assert diagnostic["tokens"] and diagnostic["candidates"]
            assert diagnostic["normalization"]["license_number"]["normalized_value"] == "00012345"
            preprocessing = diagnostic["preprocessing"]
            assert preprocessing["original_dimensions"] == {"width": 900, "height": 600}
            assert preprocessing["processed_dimensions"]["width"] > 0
            for line in result["evidence"]:
                assert line["coordinate_space"] == "original"
                assert line["processed_bbox"]
                assert line["normalized_coordinate_space"] == "processed_document"
                assert all(0 <= number <= 1 for point in line["normalized_bbox"] for number in point)
            assert result["fields"]["license_number"]["bounding_boxes"]
            assert result["review_token"]
            reviewed = client.post(
                "/api/v1/ocr/review", headers=auth, json={"result": result, "corrections": {"first_name": "REVIEWED"}}
            )
            assert reviewed.status_code == 200
            updated = reviewed.json()
            assert updated["diagnostics"]["normalization"]["first_name"]["normalized_value"] == "REVIEWED"
            assert updated["diagnostics"]["normalization"]["first_name"]["source"] == "user"
            assert updated["diagnostics"]["machine_normalization"]["first_name"]["normalized_value"] == "SAMPLE"
            assert updated["evidence"] == result["evidence"]


def test_production_never_exposes_diagnostics(settings, image_bytes, synthetic_evidence):
    key = "production-test-key-that-is-longer-than-32-characters"
    with TestClient(
        create_app(
            replace(settings, environment="production", diagnostics_enabled=True, api_key=key),
            FixtureEngine(synthetic_evidence),
        )
    ) as client:
        headers = {"X-API-Key": key}
        assert client.get("/api/v1/capabilities", headers=headers).json()["diagnostics_enabled"] is False
        response = client.post(
            "/api/v1/ocr/driver-license/front",
            headers=headers,
            files={"file": ("specimen.png", image_bytes, "image/png")},
            data={"diagnostics": "true"},
        )
        assert response.status_code == 403


def test_diagnostics_still_require_authentication(settings, image_bytes, synthetic_evidence):
    with TestClient(
        create_app(replace(settings, diagnostics_enabled=True), FixtureEngine(synthetic_evidence))
    ) as client:
        response = client.post(
            "/api/v1/ocr/driver-license/front",
            files={"file": ("specimen.png", image_bytes, "image/png")},
            data={"diagnostics": "true"},
        )
        assert response.status_code == 401
