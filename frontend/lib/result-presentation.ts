import type { OcrField, OcrResult } from "@/types/ocr";

export const ADDRESS_FIELD_KEYS = ["street_address", "address_line_2", "city", "state", "zip_code"];

export const IMPORTANT_FIELD_GROUPS = [
  {
    title: "License information",
    keys: ["license_number", "license_class", "date_of_birth", "issue_date", "expiration_date"],
  },
  {
    title: "Personal information",
    keys: [
      "given_names",
      "first_name",
      "middle_name",
      "last_name",
      "name_suffix",
      "full_name",
      "sex",
    ],
  },
  { title: "Address", keys: ADDRESS_FIELD_KEYS },
];

const importantKeys = new Set(IMPORTANT_FIELD_GROUPS.flatMap((group) => group.keys));
const hasText = (value: string | null | undefined) =>
  typeof value === "string" && value.trim().length > 0;
const isPresent = (field: OcrField) =>
  hasText(field.value) || (field.source !== "user" && hasText(field.raw_value));
const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

/** Explain the declared scope without presenting an unsupported ID as a failed license scan. */
export function presentDocumentScope(result: OcrResult) {
  if (result.document_type === "US_DRIVER_LICENSE")
    return {
      heading: result.issuing_jurisdiction.name || "Driver license",
      message: null,
      unsupported: false,
    };
  const metadata = "document_scope" in result.processing ? result.processing.document_scope : null;
  const scope = record(metadata) ? metadata : null;
  const unsupported =
    scope?.supported === false &&
    ["US_STATE_ID", "PASSPORT", "LEARNER_PERMIT"].includes(String(scope?.recognized_kind));
  return {
    heading:
      unsupported && scope?.recognized_kind === "US_STATE_ID"
        ? "State identification card"
        : "Document not recognized",
    message:
      unsupported && typeof scope?.message === "string" && hasText(scope.message)
        ? scope.message
        : "A supported US driver license front was not identified. Check the document type or try another photo.",
    unsupported,
  };
}

/** Status stays unchanged; give the user the available reason for checking a value. */
export function presentFieldReview(result: OcrResult, key: string) {
  const field = result.fields[key];
  if (!field || !["missing", "invalid", "needs_review"].includes(field.status)) return null;
  const warning = result.warnings.find(
    (item) => item.field === key && item.code !== "UNCERTAIN_FIELD",
  );
  if (!field.value && field.raw_value)
    return {
      label: "OCR text · review",
      reason:
        warning?.message ||
        "This text was read but could not be normalized or mapped confidently. Compare it with the card.",
    };
  if (field.status === "invalid")
    return {
      label: "Review",
      reason:
        warning?.message ||
        "This value did not pass a format or consistency check. Compare it with the card.",
    };
  const normalization = field.normalization || {};
  const consensus = record(normalization.model_consensus) ? normalization.model_consensus : null;
  if (normalization.maryland_row_conflict === true || record(normalization.maryland_row_conflict))
    return {
      label: "Review · readings differ",
      reason:
        "A closer reading disagrees with this value. The original reading was kept; compare it with the card.",
    };
  if (consensus?.status === "models_disagree")
    return {
      label: "Review · readings differ",
      reason: "Separate readings disagree on this value. Compare it with the printed text.",
    };
  if (consensus?.status === "whitespace_disagreement")
    return {
      label: "Review · spacing differs",
      reason: "Separate readings found different word spacing. Check the printed word boundaries.",
    };
  if (normalization.source_edge_contact === true)
    return {
      label: "Review · photo edge",
      reason: "This text touches the image edge and may be cut off. Check the full card.",
    };
  if (
    record(normalization.prior_image_reading) ||
    record(normalization.maryland_row_recovery) ||
    record(normalization.labeled_date_recovery) ||
    record(normalization.address_region_recovery) ||
    consensus?.status === "recovered_missing_labeled_field"
  )
    return {
      label: "Review · recovered text",
      reason: "This value was recovered in another reading of the image. Compare it with the card.",
    };
  if (field.association_confidence != null && field.association_confidence < 0.8)
    return {
      label: "Review · field mapping",
      reason:
        "The association between this text and its field is uncertain. Check the printed label and value.",
    };
  return {
    label: "Review",
    reason:
      warning?.message ||
      "This extraction needs confirmation against the card. The review flag does not establish that the value is wrong.",
  };
}

/** Compose only observed address components. The issuer never supplies a missing address state. */
export function presentAddress(result: OcrResult) {
  const visible = ADDRESS_FIELD_KEYS.filter(
    (key) => result.fields[key] && isPresent(result.fields[key]),
  );
  if (!visible.length) return null;
  const value = (key: string) => {
    const field = result.fields[key];
    return field && isPresent(field) ? (field.value || field.raw_value || "").trim() : "";
  };
  const normalized = (key: string) => {
    const field = result.fields[key];
    return field && hasText(field.value) && !["missing", "invalid"].includes(field.status);
  };
  const structuredLocation = ["city", "state", "zip_code"].every(normalized);
  const line2 = result.fields.address_line_2;
  const unparsedLocation =
    line2?.source !== "user" && line2?.extraction_method === "unparsed_address_line";
  const street = [value("street_address"), !unparsedLocation && value("address_line_2")]
    .filter(Boolean)
    .join(", ");
  const locality = [value("city"), value("state")].filter(Boolean).join(", ");
  const location =
    unparsedLocation && !structuredLocation
      ? value("address_line_2")
      : [locality, value("zip_code")].filter(Boolean).join(" ");
  const unresolvedComponents = ["street_address", "city", "state", "zip_code"].filter(
    (key) => !normalized(key),
  );
  const partial = unresolvedComponents.length > 0;
  const displayedKeys = visible.filter(
    (key) => key !== "address_line_2" || !unparsedLocation || !structuredLocation,
  );
  return {
    text: [street, location].filter(Boolean).join("\n"),
    partial,
    unresolvedComponents,
    rawUnresolved: displayedKeys.some(
      (key) => !hasText(result.fields[key].value) && hasText(result.fields[key].raw_value),
    ),
    needsReview: displayedKeys.some((key) =>
      ["missing", "invalid", "needs_review"].includes(result.fields[key].status),
    ),
  };
}

export function presentImportantFields(result: OcrResult): Record<string, OcrField> {
  return Object.fromEntries(
    IMPORTANT_FIELD_GROUPS.flatMap((group) => group.keys).flatMap((key) => {
      const field = result.fields[key];
      if (!field) return [];
      // Raw but unresolved OCR is evidence of visible text, not an absent field.
      // An explicitly cleared user correction is omitted after revalidation.
      const present = isPresent(field);
      return present ? [[key, field] as const] : [];
    }),
  );
}

export function presentAdditionalFields(result: OcrResult): Record<string, OcrField> {
  return Object.fromEntries(
    Object.entries(result.fields).filter(
      ([key, field]) => !importantKeys.has(key) && isPresent(field),
    ),
  );
}

export function relevantWarnings(result: OcrResult, includeAdditional = false) {
  const additionalKeys = includeAdditional
    ? new Set(Object.keys(presentAdditionalFields(result)))
    : new Set<string>();
  return result.warnings.filter(
    (warning) =>
      !warning.field || importantKeys.has(warning.field) || additionalKeys.has(warning.field),
  );
}

export function compactResult(result: OcrResult, includeAdditional = false) {
  const selected = {
    ...presentImportantFields(result),
    ...(includeAdditional ? presentAdditionalFields(result) : {}),
  };
  const fields = Object.fromEntries(
    Object.entries(selected).map(([key, field]) => [
      key,
      {
        value: field.value,
        status: field.status,
        source: field.source,
        ...(hasText(field.raw_value) && field.raw_value !== field.value
          ? { raw_value: field.raw_value }
          : {}),
        ...(field.source === "user" && hasText(field.original_value)
          ? { original_value: field.original_value }
          : {}),
      },
    ]),
  );
  const issuer = result.issuing_jurisdiction;
  const warnings = relevantWarnings(result, includeAdditional);
  // The complete signed response remains internal for review. A filtered export
  // is not signed and must not carry its token or dangling evidence references.
  return {
    document_type: result.document_type,
    document_side: result.document_side,
    ...(hasText(issuer.code) || hasText(issuer.name)
      ? {
          issuing_jurisdiction: {
            ...(hasText(issuer.code) ? { code: issuer.code } : {}),
            ...(hasText(issuer.name) ? { name: issuer.name } : {}),
            ...(issuer.source ? { source: issuer.source } : {}),
            ...(issuer.source === "user" && hasText(issuer.original_code)
              ? { original_code: issuer.original_code }
              : {}),
          },
        }
      : {}),
    fields,
    requires_review: result.requires_review,
    ...(warnings.length ? { warnings } : {}),
  };
}
