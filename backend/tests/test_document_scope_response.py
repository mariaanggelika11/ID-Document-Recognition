"""Explicit excluded types are not presented as missing license fields."""

from app.services.recognition import RecognitionService
from conftest import FixtureEngine, line


def test_state_id_is_explicitly_excluded_without_missing_license_diagnostics(settings, image_bytes):
    evidence = [
        line("VIRGINIA", y=10),
        line("IDENTIFICATION CARD", y=50),
        line("CUSTOMER NUMBER T0012345", y=100),
        line("DOB 01/17/1989", y=160),
    ]
    result = RecognitionService(settings, FixtureEngine(evidence)).recognize(image_bytes, "image/png", "scope-state-id")
    assert result.document_type == "UNKNOWN"
    assert all(field.value is None for field in result.fields.values())
    assert result.processing["document_scope"]["recognized_kind"] == "US_STATE_ID"
    assert result.processing["document_scope"]["supported"] is False
    codes = {w.code for w in result.warnings}
    assert "UNSUPPORTED_DOCUMENT_TYPE" in codes
    assert "MISSING_FIRST_NAME" not in codes and "ISSUER_UNRESOLVED" not in codes
    assert result.validation["critical_fields"] == []
    assert result.requires_review and result.status == "needs_review"


def test_ocr_fused_identification_title_still_cannot_populate_license_fields(settings, image_bytes):
    result = RecognitionService(
        settings, FixtureEngine([line("IDENTIFICATIONCARD"), line("DL 00012345", y=100), line("FN ALEX", y=140)])
    ).recognize(image_bytes, "image/png", "fused-state-id")
    assert result.document_type == "UNKNOWN"
    assert not any(field.value for field in result.fields.values())
    assert result.processing["document_scope"]["reason"] == "unsupported_state_id"
