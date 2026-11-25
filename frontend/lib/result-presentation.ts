import type { OcrField, OcrResult } from "@/types/ocr";

export const IMPORTANT_FIELD_GROUPS = [
  { title: "License information", keys: ["license_number", "license_class", "date_of_birth", "issue_date", "expiration_date"] },
  { title: "Personal information", keys: ["given_names", "first_name", "middle_name", "last_name", "name_suffix", "full_name", "sex"] },
  { title: "Address", keys: ["street_address", "address_line_2", "city", "state", "zip_code"] }
];

const importantKeys = new Set(IMPORTANT_FIELD_GROUPS.flatMap((group) => group.keys));
const hasText = (value: string | null | undefined) => typeof value === "string" && value.trim().length > 0;
const isPresent = (field: OcrField) => hasText(field.value) || field.source !== "user" && hasText(field.raw_value);

export function presentImportantFields(result: OcrResult): Record<string, OcrField> {
  return Object.fromEntries(IMPORTANT_FIELD_GROUPS.flatMap((group) => group.keys).flatMap((key) => {
    const field = result.fields[key];
    if (!field) return [];
    // Raw but unresolved OCR is evidence of visible text, not an absent field.
    // An explicitly cleared user correction is omitted after revalidation.
    const present = isPresent(field);
    return present ? [[key, field] as const] : [];
  }));
}

export function presentAdditionalFields(result: OcrResult): Record<string, OcrField> {
  return Object.fromEntries(Object.entries(result.fields).filter(([key, field]) => !importantKeys.has(key) && isPresent(field)));
}

export function relevantWarnings(result: OcrResult, includeAdditional = false) {
  const additionalKeys = includeAdditional ? new Set(Object.keys(presentAdditionalFields(result))) : new Set<string>();
  return result.warnings.filter((warning) => !warning.field || importantKeys.has(warning.field) || additionalKeys.has(warning.field));
}

export function compactResult(result: OcrResult, includeAdditional = false) {
  const selected = { ...presentImportantFields(result), ...(includeAdditional ? presentAdditionalFields(result) : {}) };
  const fields = Object.fromEntries(Object.entries(selected).map(([key, field]) => [key, {
    value: field.value,
    status: field.status,
    source: field.source,
    ...(hasText(field.raw_value) && field.raw_value !== field.value ? { raw_value: field.raw_value } : {}),
    ...(field.source === "user" && hasText(field.original_value) ? { original_value: field.original_value } : {})
  }]));
  const issuer = result.issuing_jurisdiction;
  const warnings = relevantWarnings(result, includeAdditional);
  // The complete signed response remains internal for review. A filtered export
  // is not signed and must not carry its token or dangling evidence references.
  return {
    document_type: result.document_type,
    document_side: result.document_side,
    ...(hasText(issuer.code) || hasText(issuer.name) ? { issuing_jurisdiction: {
      ...(hasText(issuer.code) ? { code: issuer.code } : {}),
      ...(hasText(issuer.name) ? { name: issuer.name } : {}),
      ...(issuer.source ? { source: issuer.source } : {}),
      ...(issuer.source === "user" && hasText(issuer.original_code) ? { original_code: issuer.original_code } : {})
    } } : {}),
    fields,
    requires_review: result.requires_review,
    ...(warnings.length ? { warnings } : {})
  };
}
