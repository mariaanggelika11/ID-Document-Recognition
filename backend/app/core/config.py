import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    environment: str = os.getenv("APP_ENV", "development")
    api_key: str = os.getenv("OCR_API_KEY", "")
    allowed_origins: str = os.getenv("CORS_ORIGINS", "http://localhost:3000")
    max_upload_bytes: int = int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024)))
    max_image_pixels: int = int(os.getenv("MAX_IMAGE_PIXELS", "20000000"))
    minimum_dimension: int = int(os.getenv("MIN_IMAGE_DIMENSION", "160"))
    blur_warning: float = float(os.getenv("BLUR_WARNING_THRESHOLD", "45"))
    dark_warning: float = float(os.getenv("DARK_WARNING_THRESHOLD", "45"))
    bright_warning: float = float(os.getenv("BRIGHT_WARNING_THRESHOLD", "235"))
    contrast_warning: float = float(os.getenv("CONTRAST_WARNING_THRESHOLD", "20"))
    upload_timeout: float = float(os.getenv("UPLOAD_TIMEOUT_SECONDS", "15"))
    inference_timeout: float = float(os.getenv("INFERENCE_TIMEOUT_SECONDS", "90"))
    inference_concurrency: int = int(os.getenv("INFERENCE_CONCURRENCY", "1"))
    requests_per_minute: int = int(os.getenv("REQUESTS_PER_MINUTE", "30"))
    device: str = os.getenv("OCR_DEVICE", "cpu")
    detection_model: str = os.getenv("OCR_DETECTION_MODEL", "PP-OCRv5_mobile_det")
    recognition_model: str = os.getenv("OCR_RECOGNITION_MODEL", "en_PP-OCRv4_mobile_rec")
    detection_model_dir: str = os.getenv("OCR_DETECTION_MODEL_DIR", "")
    recognition_model_dir: str = os.getenv("OCR_RECOGNITION_MODEL_DIR", "")
    alternative_recognition_model: str = os.getenv("OCR_ALTERNATIVE_RECOGNITION_MODEL", "en_PP-OCRv5_mobile_rec")
    robust_retry_enabled: bool = os.getenv("OCR_ROBUST_RETRY_ENABLED", "true").lower() == "true"
    max_reading_attempts: int = int(os.getenv("OCR_MAX_READING_ATTEMPTS", "7"))
    diagnostics_enabled: bool = os.getenv("OCR_DIAGNOSTICS_ENABLED", "false").lower() == "true"
    attribute_retry_enabled: bool = os.getenv("OCR_ATTRIBUTE_RETRY_ENABLED", "true").lower() == "true"

    @property
    def can_diagnose(self):
        return self.environment == "development" and self.diagnostics_enabled

    def validate(self):
        if self.environment == "production" and len(self.api_key) < 32:
            raise RuntimeError("Production requires OCR_API_KEY with at least 32 characters")
        if self.inference_concurrency < 1 or self.inference_timeout <= 0 or self.upload_timeout <= 0:
            raise RuntimeError("Invalid inference limits")
        if self.max_upload_bytes <= 0 or self.max_image_pixels <= 0 or self.requests_per_minute < 1:
            raise RuntimeError("Invalid input limits")
        if not 1 <= self.max_reading_attempts <= 10:
            raise RuntimeError("OCR_MAX_READING_ATTEMPTS must be between 1 and 10")
