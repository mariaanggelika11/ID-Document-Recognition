import hashlib
import hmac
import json
import math
import secrets

from app.core.errors import ServiceError


def _canonical_numbers(value):
    # Browser JSON.parse/stringify preserves numeric values, not Python's 120.0
    # representation. Normalize integral floats in generic dictionaries/lists.
    # Booleans retain their distinct JSON type and never become integer 0/1.
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("Non-finite numbers cannot be signed")
        return int(value) if value.is_integer() else value
    if isinstance(value, dict):
        return {key: _canonical_numbers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_canonical_numbers(item) for item in value]
    return value


class ResultSigner:
    """Authenticate session-result provenance without retaining document data."""

    def __init__(self, service_key):
        self.key = service_key.encode() if service_key else secrets.token_bytes(32)

    def signature(self, result):
        data = _canonical_numbers(result.model_dump(mode="json", exclude={"review_token"}))
        payload = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
        return hmac.new(self.key, b"frontier-review-v1\0" + payload, hashlib.sha256).hexdigest()

    def sign(self, result):
        result.review_token = self.signature(result)
        return result

    def verify(self, result):
        try:
            valid = bool(result.review_token) and hmac.compare_digest(result.review_token, self.signature(result))
        except (ValueError, TypeError):
            valid = False
        if not valid:
            raise ServiceError(
                "RESULT_PROVENANCE_INVALID",
                "The OCR result changed or the service key was rotated. Scan the document again before saving corrections.",
                422,
            )
