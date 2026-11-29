import type { OcrResult } from "@/types/ocr";
import { apiFetch } from "./api-client";
import { RECOGNITION_REQUEST_TIMEOUT_MS } from "./request-limits";

const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);
const textOrNull = (value: unknown) => value === null || typeof value === "string";
const numberOrNull = (value: unknown) =>
  value === null || (typeof value === "number" && Number.isFinite(value));
const optional = (value: unknown, check: (value: unknown) => boolean) =>
  value === undefined || check(value);
const strings = (value: unknown) =>
  Array.isArray(value) && value.every((item) => typeof item === "string");
const polygon = (value: unknown) =>
  Array.isArray(value) &&
  value.every(
    (point) =>
      Array.isArray(point) &&
      point.length === 2 &&
      point.every((coordinate) => typeof coordinate === "number" && Number.isFinite(coordinate)),
  );
const positive = (value: unknown) =>
  typeof value === "number" && Number.isFinite(value) && value > 0;
const fieldStatuses = new Set(["missing", "needs_review", "invalid", "extracted", "corrected"]);

/** Check the network boundary before components use fields, scores and geometry.
 * Return the original signed payload unchanged; rebuilding it would break review.
 */
function isRecognitionResult(value: unknown): value is OcrResult {
  if (
    !record(value) ||
    typeof value.request_id !== "string" ||
    !value.request_id ||
    (value.status !== "completed" && value.status !== "needs_review") ||
    (value.document_type !== "US_DRIVER_LICENSE" && value.document_type !== "UNKNOWN") ||
    value.document_side !== "FRONT" ||
    typeof value.requires_review !== "boolean" ||
    !record(value.fields)
  )
    return false;
  const issuer = value.issuing_jurisdiction;
  if (
    !record(issuer) ||
    !textOrNull(issuer.code) ||
    !textOrNull(issuer.name) ||
    !numberOrNull(issuer.confidence) ||
    !optional(issuer.source, (source) => source === "ocr" || source === "user") ||
    !optional(issuer.original_code, textOrNull)
  )
    return false;
  if (
    !Object.values(value.fields).every(
      (field) =>
        record(field) &&
        textOrNull(field.value) &&
        textOrNull(field.raw_value) &&
        numberOrNull(field.confidence) &&
        optional(field.ocr_confidence, numberOrNull) &&
        optional(field.association_confidence, numberOrNull) &&
        typeof field.status === "string" &&
        fieldStatuses.has(field.status) &&
        (field.source === "ocr" || field.source === "user") &&
        strings(field.evidence_ids) &&
        optional(field.original_value, textOrNull) &&
        optional(field.extraction_method, textOrNull) &&
        optional(field.normalization, record) &&
        optional(field.bounding_boxes, (boxes) => Array.isArray(boxes) && boxes.every(polygon)),
    )
  )
    return false;
  if (
    !Array.isArray(value.evidence) ||
    !value.evidence.every(
      (line) =>
        record(line) &&
        typeof line.id === "string" &&
        typeof line.text === "string" &&
        numberOrNull(line.confidence) &&
        polygon(line.bbox),
    )
  )
    return false;
  if (!record(value.image) || !positive(value.image.width) || !positive(value.image.height))
    return false;
  if (
    !Array.isArray(value.warnings) ||
    !value.warnings.every(
      (warning) =>
        record(warning) &&
        typeof warning.code === "string" &&
        typeof warning.message === "string" &&
        optional(warning.field, textOrNull),
    )
  )
    return false;
  const processing = value.processing;
  if (
    !record(processing) ||
    typeof processing.engine !== "string" ||
    !textOrNull(processing.model_version) ||
    !numberOrNull(processing.duration_ms) ||
    !optional(processing.pipeline_revision, (revision) => typeof revision === "string")
  )
    return false;
  if (
    !record(value.validation) ||
    value.validation.document_authenticity_verified !== false ||
    value.validation.dmv_record_verified !== false
  )
    return false;
  if (!optional(value.diagnostics, (diagnostic) => diagnostic === null || record(diagnostic)))
    return false;
  return optional(
    value.extracted_images,
    (images) =>
      Array.isArray(images) &&
      images.every(
        (image) =>
          record(image) &&
          ["document", "ghost_portrait", "portrait", "signature"].includes(String(image.kind)) &&
          typeof image.label === "string" &&
          typeof image.data_url === "string" &&
          positive(image.width) &&
          positive(image.height) &&
          polygon(image.bbox) &&
          image.coordinate_space === "original" &&
          typeof image.method === "string" &&
          typeof image.requires_review === "boolean",
      ),
  );
}

async function readRecognitionResponse(response: Response): Promise<OcrResult> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    throw new Error("The OCR service returned an unreadable response. Try again.");
  }
  if (!response.ok) {
    const failure = record(body) ? body : {};
    const detail = [
      record(failure.error) ? failure.error.message : null,
      typeof failure.detail === "string"
        ? failure.detail
        : record(failure.detail)
          ? failure.detail.message
          : null,
      failure.message,
    ].find((message) => typeof message === "string" && message);
    throw new Error(
      typeof detail === "string" ? detail : "The document could not be processed. Try again.",
    );
  }
  if (!isRecognitionResult(body))
    throw new Error("The OCR service returned an incomplete or invalid result. Try again.");
  return body;
}

/** Covers fetch and response decoding, and settles even if a transport ignores abort. */
export async function requestRecognition(
  path: string,
  init: RequestInit,
  controller: AbortController,
): Promise<OcrResult> {
  if (controller.signal.aborted) throw controller.signal.reason;
  let rejectCancelled!: (reason: unknown) => void;
  const cancelled = new Promise<never>((_resolve, reject) => {
    rejectCancelled = reject;
  });
  const onAbort = () => rejectCancelled(controller.signal.reason);
  controller.signal.addEventListener("abort", onAbort, { once: true });
  const timer = setTimeout(
    () => controller.abort(new DOMException("The request timed out.", "TimeoutError")),
    RECOGNITION_REQUEST_TIMEOUT_MS,
  );
  try {
    return await Promise.race([
      apiFetch(path, { ...init, signal: controller.signal }).then(readRecognitionResponse),
      cancelled,
    ]);
  } finally {
    clearTimeout(timer);
    controller.signal.removeEventListener("abort", onAbort);
  }
}
