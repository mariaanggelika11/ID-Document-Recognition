"use client";

import type { OcrField, OcrResult } from "@/types/ocr";
import { useState } from "react";
import {
  ADDRESS_FIELD_KEYS,
  IMPORTANT_FIELD_GROUPS,
  presentAdditionalFields,
  presentImportantFields,
} from "@/lib/result-presentation";

export const fieldLabel = (key: string) =>
  ({
    given_names: "Given names (as printed)",
    date_of_birth: "Date of birth",
    zip_code: "ZIP code",
    real_id_indicator: "REAL ID indicator",
    under_21_indicator: "Under-21 indicator",
    state: "Address state",
    name_suffix: "Suffix",
  })[key] || key.replaceAll("_", " ").replace(/^./, (letter) => letter.toUpperCase());

export function ResultFields({
  result,
  values,
  disabled,
  onChange,
  onFocus,
  includeAdditional,
  onIncludeAdditionalChange,
}: {
  result: OcrResult;
  values: Record<string, string>;
  disabled: boolean;
  onChange: (key: string, value: string) => void;
  onFocus: (key: string | null) => void;
  includeAdditional: boolean;
  onIncludeAdditionalChange: (value: boolean) => void;
}) {
  const [additionalOpen, setAdditionalOpen] = useState(false);
  const present = presentImportantFields(result);
  const additional = Object.keys(presentAdditionalFields(result));
  const addressPresent = ADDRESS_FIELD_KEYS.some((key) => present[key]);
  const groups = IMPORTANT_FIELD_GROUPS.map((group) => ({
    ...group,
    keys:
      group.title === "Address" && addressPresent
        ? ADDRESS_FIELD_KEYS
        : group.keys.filter((key) => present[key]),
  })).filter((group) => group.keys.length);
  const renderField = (key: string) => {
    const field: OcrField = result.fields[key] || {
      value: null,
      raw_value: null,
      confidence: null,
      status: "missing",
      source: "ocr",
      evidence_ids: [],
    };
    const dirty = (values[key] ?? "") !== (field.value || "");
    const unresolved =
      field.status === "missing" || field.status === "needs_review" || field.status === "invalid";
    const warning = result.warnings.find((item) => item.field === key);
    const rawUnresolved = !!field.raw_value && !field.value;
    const hasRawDifference = !!field.raw_value && field.raw_value !== field.value;
    return (
      <div
        className={`result-field ${["street_address", "given_names", "full_name", "address_line_2", "document_discriminator"].includes(key) ? "field-wide" : ""}`}
        key={key}
      >
        <div className="field-label-row">
          <label htmlFor={`field-${key}`}>{fieldLabel(key)}</label>
          <span
            className={`field-state ${dirty || field.source === "user" ? "corrected" : unresolved ? "review" : ""}`}
          >
            {dirty
              ? "Unsaved edit"
              : field.source === "user"
                ? "User corrected"
                : rawUnresolved
                  ? "Review OCR text"
                  : field.status === "missing"
                    ? "Not read"
                    : unresolved
                      ? "Review"
                      : "Extracted"}
          </span>
        </div>
        <input
          id={`field-${key}`}
          name={key}
          value={values[key] ?? ""}
          onChange={(event) => onChange(key, event.target.value)}
          onFocus={() => onFocus(key)}
          disabled={disabled}
          autoComplete="off"
          spellCheck={false}
          placeholder={rawUnresolved ? "Review recognized text below" : "Not found on image"}
          className={unresolved ? "needs-review" : ""}
          aria-invalid={field.status === "invalid"}
          aria-describedby={`hint-${key}${hasRawDifference ? ` raw-${key}` : ""}`}
        />
        {hasRawDifference && (
          <span id={`raw-${key}`} className="raw-field-value">
            OCR read: <strong>{field.raw_value}</strong>
            {rawUnresolved && <span>Not normalized; review the printed value.</span>}
          </span>
        )}
        <span id={`hint-${key}`} className="field-hint">
          {warning
            ? warning.message
            : dirty
              ? "Save corrections to revalidate this value."
              : field.source === "user"
                ? `OCR original: ${field.raw_value || "not read"}`
                : field.ocr_confidence != null
                  ? `OCR score ${field.ocr_confidence.toFixed(2)} · uncalibrated`
                  : "No calibrated confidence available"}
        </span>
        {key === "given_names" && (
          <span className="field-hint">
            Preserved as printed. Components are not automatically split into first and middle
            names.
          </span>
        )}
      </div>
    );
  };
  return (
    <div className="field-groups">
      {!groups.length && (
        <p className="field-section muted small-text" role="status">
          No important details could be read clearly. Try a sharper photo.
        </p>
      )}
      {groups.map((group) => (
        <section className="field-section" key={group.title}>
          <h3>{group.title}</h3>
          <div className="field-grid">{group.keys.map(renderField)}</div>
        </section>
      ))}
      {additional.length > 0 && (
        <details
          className="additional-read-details"
          onToggle={(event) => setAdditionalOpen(event.currentTarget.open)}
        >
          <summary>Additional read details ({additional.length})</summary>
          {additionalOpen && (
            <>
              <p>Other details read from this image. Empty fields are omitted.</p>
              <label className="additional-export-option">
                <input
                  type="checkbox"
                  checked={includeAdditional}
                  onChange={(event) => onIncludeAdditionalChange(event.target.checked)}
                  disabled={disabled}
                />{" "}
                Include these details in JSON
              </label>
              <div className="field-grid">{additional.map(renderField)}</div>
            </>
          )}
        </details>
      )}
    </div>
  );
}
