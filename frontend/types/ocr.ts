export type FieldStatus = "missing" | "needs_review" | "invalid" | "extracted" | "corrected";
export interface OcrField {
  value: string | null;
  raw_value: string | null;
  confidence: number | null;
  ocr_confidence?: number | null;
  association_confidence?: number | null;
  status: FieldStatus;
  source: "ocr" | "user";
  evidence_ids: string[];
  original_value?: string | null;
  extraction_method?: string | null;
  normalization?: Record<string, unknown>;
  bounding_boxes?: number[][][];
}
export interface OcrEvidence {
  id: string;
  text: string;
  confidence: number | null;
  bbox: number[][];
}
export interface ExtractedImage {
  kind: "document" | "ghost_portrait" | "portrait" | "signature";
  label: string;
  data_url: string;
  width: number;
  height: number;
  bbox: number[][];
  coordinate_space: "original";
  method: string;
  requires_review: boolean;
}
export interface OcrResult {
  request_id: string;
  status: "completed" | "needs_review";
  document_type: "US_DRIVER_LICENSE" | "UNKNOWN";
  document_side: "FRONT";
  issuing_jurisdiction: {
    code: string | null;
    name: string | null;
    confidence: number | null;
    alternatives?: unknown[];
    source?: "ocr" | "user";
    original_code?: string | null;
  };
  fields: Record<string, OcrField>;
  evidence: OcrEvidence[];
  extracted_images?: ExtractedImage[];
  image: {
    width: number;
    height: number;
    preview_data_url?: string | null;
    coordinate_space?: string;
  };
  warnings: { code: string; message: string; field?: string | null }[];
  processing: {
    engine: string;
    model_version: string | null;
    duration_ms: number | null;
    pipeline_revision?: string;
    document_scope?: {
      recognized_kind: string;
      supported: boolean;
      reason: string;
      message?: string;
      title_evidence_ids?: string[];
    };
  };
  requires_review: boolean;
  validation: {
    document_authenticity_verified: false;
    dmv_record_verified: false;
    [key: string]: unknown;
  };
  diagnostics?: Record<string, unknown> | null;
  [key: string]: unknown;
}
