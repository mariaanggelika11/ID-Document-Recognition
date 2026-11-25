import json
import time
from dataclasses import replace

from conftest import FixtureEngine
from fastapi.testclient import TestClient

from app.core.errors import ServiceError
from app.core.version import PIPELINE_REVISION
from app.main import create_app


def test_upload_and_compatibility_route(client, auth, image_bytes):
    for endpoint in ("/api/v1/ocr/driver-license/front", "/api/ocr/front"):
        response = client.post(endpoint, files={"file": ("synthetic.png", image_bytes, "image/png")}, headers=auth)
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["fields"]["license_number"]["value"] == "00012345"
        assert data["issuing_jurisdiction"]["code"] == "CA"
        assert data["processing"]["engine"] == "test-fixture-only"
        assert data["processing"]["pipeline_revision"] == PIPELINE_REVISION
        assert data["requires_review"] is True
        assert response.headers["cache-control"] == "no-store"
        assert data["image"] == {"width": 900, "height": 600}
        assert data["evidence"][0]["bbox"][0][0] >= 0


def test_authentication_and_health(client, image_bytes):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/v1/capabilities").status_code == 401
    assert (
        client.post(
            "/api/v1/ocr/driver-license/front", files={"file": ("test.png", image_bytes, "image/png")}
        ).status_code
        == 401
    )


def test_capabilities_and_registry(client, auth):
    assert client.get("/api/ready", headers=auth).json()["ready"] is True
    capabilities = client.get("/api/v1/capabilities", headers=auth).json()
    assert capabilities["pipeline_revision"] == PIPELINE_REVISION
    assert capabilities["validated_jurisdictions"] == []
    registry = client.get("/api/v1/jurisdictions", headers=auth).json()
    assert len(registry["jurisdictions"]) == 51


def test_invalid_inputs_and_safe_error(client, auth):
    response = client.post(
        "/api/v1/ocr/driver-license/front",
        files={"file": ("private-name.png", b"secret-private-payload", "image/png")},
        headers=auth,
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_IMAGE"
    assert "secret-private-payload" not in response.text
    assert "private-name" not in response.text
    assert client.post("/api/v1/ocr/driver-license/front", headers=auth).status_code == 422
    assert client.post("/api/v1/ocr/review", json={"secret": "private-value"}, headers=auth).status_code == 422


def test_review_contract(client, auth, image_bytes):
    result = client.post(
        "/api/v1/ocr/driver-license/front", files={"file": ("synthetic.png", image_bytes, "image/png")}, headers=auth
    ).json()
    response = client.post(
        "/api/v1/ocr/review",
        json={"result": result, "corrections": {"license_number": "00000001", "date_of_birth": "1995-06-15"}},
        headers=auth,
    )
    assert response.status_code == 200
    data = response.json()
    assert data["fields"]["license_number"]["source"] == "user"
    assert data["fields"]["license_number"]["original_value"] == "00012345"
    response = client.post(
        "/api/v1/ocr/review", json={"result": result, "corrections": {"unrecognized": "bad"}}, headers=auth
    )
    assert response.status_code == 422


def test_size_limit(settings, auth):
    with TestClient(create_app(replace(settings, max_upload_bytes=10), FixtureEngine([]))) as client:
        response = client.post(
            "/api/v1/ocr/driver-license/front", files={"file": ("test.png", b"x" * 11, "image/png")}, headers=auth
        )
        assert response.status_code == 413
        response = client.post("/api/v1/ocr/driver-license/front", content=b"x" * 70000, headers=auth)
        assert response.status_code == 413


def test_rate_limit(settings, auth):
    with TestClient(create_app(replace(settings, requests_per_minute=1), FixtureEngine([]))) as client:
        assert client.get("/api/v1/capabilities", headers=auth).status_code == 200
        response = client.get("/api/v1/capabilities", headers=auth)
        assert response.status_code == 429


def test_engine_unavailability(settings, auth):
    class Unavailable(FixtureEngine):
        def ready(self):
            raise ServiceError("OCR_ENGINE_UNAVAILABLE", "Install the model.", 503)

    with TestClient(create_app(settings, Unavailable([]))) as client:
        assert client.get("/api/ready", headers=auth).status_code == 503


def test_timeout_keeps_worker_capacity(settings, auth, image_bytes):
    class Slow(FixtureEngine):
        def recognize(self, pixels):
            time.sleep(0.3)
            return []

    with TestClient(create_app(replace(settings, inference_timeout=0.02), Slow([]))) as client:
        first = client.post(
            "/api/v1/ocr/driver-license/front", files={"file": ("test.png", image_bytes, "image/png")}, headers=auth
        )
        assert first.status_code == 504
        second = client.post(
            "/api/v1/ocr/driver-license/front", files={"file": ("test.png", image_bytes, "image/png")}, headers=auth
        )
        assert second.status_code == 429
        time.sleep(0.4)
        assert client.get("/api/ready", headers=auth).status_code == 200


def test_production_refuses_missing_key(settings):
    try:
        create_app(replace(settings, environment="production", api_key=""), FixtureEngine([]))
    except RuntimeError:
        pass
    else:
        raise AssertionError("Missing production key accepted")


def test_review_rejects_tampered_provenance(client, auth, image_bytes):
    result = client.post(
        "/api/v1/ocr/driver-license/front", files={"file": ("synthetic.png", image_bytes, "image/png")}, headers=auth
    ).json()
    result["fields"]["license_number"]["raw_value"] = "forged"
    response = client.post(
        "/api/v1/ocr/review", json={"result": result, "corrections": {"license_number": "0001"}}, headers=auth
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RESULT_PROVENANCE_INVALID"


def test_missing_key_fails_closed_in_development(settings):
    with TestClient(create_app(replace(settings, api_key=""), FixtureEngine([]))) as client:
        assert client.get("/api/health").status_code == 200
        response = client.get("/api/v1/capabilities")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "SERVICE_NOT_CONFIGURED"


def test_openapi_contract_marks_service_auth(client):
    schema = client.get("/openapi.json").json()
    assert schema["components"]["securitySchemes"]["ServiceKey"]["name"] == "X-API-Key"
    assert schema["paths"]["/api/v1/ocr/driver-license/front"]["post"]["security"] == [{"ServiceKey": []}]
    assert "security" not in schema["paths"]["/api/health"]["get"]


def test_malformed_multipart_has_safe_contract_error(client, auth):
    response = client.post(
        "/api/v1/ocr/driver-license/front",
        content=b"not-a-valid-form",
        headers={**auth, "content-type": "multipart/form-data"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "MALFORMED_REQUEST"
    assert "not-a-valid-form" not in response.text


def test_issuer_correction_is_distinct_from_address_state(client, auth, image_bytes):
    result = client.post(
        "/api/v1/ocr/driver-license/front", files={"file": ("synthetic.png", image_bytes, "image/png")}, headers=auth
    ).json()
    response = client.post(
        "/api/v1/ocr/review", json={"result": result, "corrections": {"issuing_jurisdiction": "NY"}}, headers=auth
    )
    assert response.status_code == 200
    corrected = response.json()
    issuer = corrected["issuing_jurisdiction"]
    assert issuer["code"] == "NY" and issuer["name"] == "New York"
    assert issuer["source"] == "user" and issuer["confidence"] is None
    assert issuer["original_code"] == "CA" and issuer["original_name"] == "California"
    assert corrected["fields"]["state"]["value"] == "CA"
    again = client.post(
        "/api/v1/ocr/review", json={"result": corrected, "corrections": {"issuing_jurisdiction": "DC"}}, headers=auth
    ).json()
    assert again["issuing_jurisdiction"]["original_code"] == "CA"
    assert again["issuing_jurisdiction"]["code"] == "DC"
    assert again["requires_review"] is True
    invalid = client.post(
        "/api/v1/ocr/review", json={"result": result, "corrections": {"issuing_jurisdiction": "ZZ"}}, headers=auth
    )
    assert invalid.status_code == 422


def test_cors_preflight_and_actual_auth(client):
    endpoint = "/api/v1/ocr/driver-license/front"
    allowed = client.options(
        endpoint,
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-api-key",
        },
    )
    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    denied = client.options(
        endpoint, headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "POST"}
    )
    assert denied.status_code == 400
    assert "access-control-allow-origin" not in denied.headers
    assert client.options(endpoint).status_code == 401
    actual = client.post(endpoint, headers={"Origin": "http://localhost:3000"})
    assert actual.status_code == 401


def test_review_nonfinite_json_returns_safe_client_error(client, auth, image_bytes):
    result = client.post(
        "/api/v1/ocr/driver-license/front", files={"file": ("synthetic.png", image_bytes, "image/png")}, headers=auth
    ).json()
    result["processing"]["duration_ms"] = float("nan")
    response = client.post(
        "/api/v1/ocr/review",
        content=json.dumps({"result": result, "corrections": {}}),
        headers={**auth, "Content-Type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RESULT_PROVENANCE_INVALID"


def test_review_non_ascii_token_returns_safe_client_error(client, auth, image_bytes):
    result = client.post(
        "/api/v1/ocr/driver-license/front", files={"file": ("synthetic.png", image_bytes, "image/png")}, headers=auth
    ).json()
    result["review_token"] = "é"
    response = client.post("/api/v1/ocr/review", json={"result": result, "corrections": {}}, headers=auth)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "RESULT_PROVENANCE_INVALID"
