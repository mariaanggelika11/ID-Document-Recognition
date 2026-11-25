from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

FIELD_NAMES = (
    "license_number",
    "first_name",
    "given_names",
    "middle_name",
    "last_name",
    "name_suffix",
    "full_name",
    "date_of_birth",
    "issue_date",
    "expiration_date",
    "street_address",
    "address_line_2",
    "city",
    "state",
    "zip_code",
    "license_class",
    "sex",
    "height",
    "weight",
    "eye_color",
    "hair_color",
    "restrictions",
    "endorsements",
    "document_discriminator",
    "real_id_indicator",
    "under_21_indicator",
)
CRITICAL_FIELDS = ("license_number", "first_name", "last_name", "date_of_birth", "expiration_date")


class FieldResult(BaseModel):
    value: Optional[str] = None
    raw_value: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    ocr_confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    association_confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    status: Literal["missing", "needs_review", "invalid", "extracted", "corrected"] = "missing"
    source: Literal["ocr", "user"] = "ocr"
    evidence_ids: List[str] = Field(default_factory=list)
    original_value: Optional[str] = None
    extraction_method: Optional[str] = None
    normalization: Dict = Field(default_factory=dict)
    bounding_boxes: List[List[List[float]]] = Field(default_factory=list)


class Evidence(BaseModel):
    id: str
    text: str
    confidence: Optional[float] = Field(default=None, ge=0, le=1)
    bbox: List[List[float]]
    coordinate_space: Literal["processed", "original"] = "processed"
    processed_bbox: Optional[List[List[float]]] = None
    normalized_bbox: Optional[List[List[float]]] = None
    normalized_coordinate_space: Literal["processed_document"] = "processed_document"
    line_id: Optional[str] = None
    region_id: Optional[str] = None
    reading_order: Optional[int] = None


class WarningItem(BaseModel):
    code: str
    message: str
    field: Optional[str] = None


class Jurisdiction(BaseModel):
    source: Literal["ocr", "user"] = "ocr"
    original_code: Optional[str] = None
    original_name: Optional[str] = None
    original_confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    code: Optional[str] = None
    name: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    alternatives: List[Dict] = Field(default_factory=list)


class ExtractedImage(BaseModel):
    kind: Literal["document", "ghost_portrait", "portrait", "signature"]
    label: str
    data_url: str
    width: int = Field(gt=0, le=900)
    height: int = Field(gt=0, le=900)
    bbox: List[List[float]]
    coordinate_space: Literal["original"] = "original"
    method: str
    requires_review: bool = True


class OCRResult(BaseModel):
    request_id: str
    review_token: Optional[str] = None
    status: Literal["needs_review", "completed"] = "needs_review"
    document_type: Literal["US_DRIVER_LICENSE", "UNKNOWN"] = "UNKNOWN"
    document_side: Literal["FRONT"] = "FRONT"
    issuing_jurisdiction: Jurisdiction = Field(default_factory=Jurisdiction)
    fields: Dict[str, FieldResult] = Field(default_factory=lambda: {key: FieldResult() for key in FIELD_NAMES})
    evidence: List[Evidence] = Field(default_factory=list)
    extracted_images: List[ExtractedImage] = Field(default_factory=list)
    image: Dict[str, int]
    quality: Dict = Field(default_factory=dict)
    warnings: List[WarningItem] = Field(default_factory=list)
    requires_review: bool = True
    processing: Dict = Field(default_factory=dict)
    validation: Dict = Field(
        default_factory=lambda: {"document_authenticity_verified": False, "dmv_record_verified": False, "checks": []}
    )
    layout: Dict = Field(default_factory=dict)
    diagnostics: Optional[Dict] = None


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    result: OCRResult
    corrections: Dict[str, Optional[str]]
