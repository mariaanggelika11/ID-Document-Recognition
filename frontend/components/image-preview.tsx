"use client";

import type { OcrResult } from "@/types/ocr";
import { Icon } from "./icon";
import { useEffect, useRef, useState } from "react";
import { fieldLabel } from "./result-fields";
import { documentBoundary } from "@/lib/document-region";

export function ImagePreview({
  url,
  result,
  activeField,
  disabled,
  onRotate,
  onInspectEvidence,
}: {
  url: string;
  result: OcrResult;
  activeField: string | null;
  disabled: boolean;
  onRotate: () => void;
  onInspectEvidence: () => void;
}) {
  const [zoom, setZoom] = useState(1);
  const [boxes, setBoxes] = useState(true);
  const [inspectedId, setInspectedId] = useState<string | null>(null);
  const stage = useRef<HTMLDivElement>(null);
  const polygons = useRef(new Map<string, SVGPolygonElement>());
  const evidenceIds = activeField
    ? result.fields[activeField]?.evidence_ids || []
    : inspectedId
      ? [inspectedId]
      : [];
  const linkedEvidence = result.evidence.filter((item) => evidenceIds.includes(item.id));
  const field = activeField ? result.fields[activeField] : null;
  const firstEvidenceId = evidenceIds[0];
  const boundary = documentBoundary(result);
  useEffect(() => {
    const viewport = stage.current;
    const polygon = firstEvidenceId ? polygons.current.get(firstEvidenceId) : null;
    if (!viewport || !polygon || zoom <= 1) return;
    const frame = viewport.getBoundingClientRect();
    const target = polygon.getBoundingClientRect();
    viewport.scrollTo({
      left: Math.max(0, viewport.scrollLeft + target.left - frame.left - viewport.clientWidth / 2),
      top: Math.max(0, viewport.scrollTop + target.top - frame.top - viewport.clientHeight / 2),
      behavior: "auto",
    });
  }, [firstEvidenceId, zoom]);
  const inspect = (id: string) => {
    setInspectedId(id);
    onInspectEvidence();
  };
  return (
    <>
      <div className="preview-toolbar">
        <div className="toolbar-group">
          <button
            title="Rotate image clockwise"
            aria-label="Rotate image clockwise"
            className="icon-button"
            disabled={disabled}
            onClick={onRotate}
          >
            <Icon name="rotate" size={17} />
          </button>
          <span className="toolbar-divider" />
          <button
            aria-label="Zoom out"
            title="Zoom out"
            className="icon-button"
            disabled={zoom <= 1}
            onClick={() => setZoom(Math.max(1, zoom - 0.25))}
          >
            <Icon name="minus" size={17} />
          </button>
          <span className="zoom-label">{Math.round(zoom * 100)}%</span>
          <button
            aria-label="Zoom in"
            title="Zoom in"
            className="icon-button"
            disabled={zoom >= 2}
            onClick={() => setZoom(Math.min(2, zoom + 0.25))}
          >
            <Icon name="plus" size={17} />
          </button>
        </div>
        <button
          className={`text-button ${boxes ? "is-active" : ""}`}
          aria-pressed={boxes}
          onClick={() => setBoxes(!boxes)}
        >
          <Icon name="eye" size={16} /> Text regions
        </button>
      </div>
      <div className="preview-stage" ref={stage}>
        <div className="image-surface" style={{ width: `${zoom * 100}%` }}>
          {/* Source stays browser-local; native img preserves the pixel frame used by evidence. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={url}
            alt="Selected driver license front, ready for recognition"
            className="source-image"
          />
          {boxes && (
            <svg
              className="evidence-overlay inspectable"
              viewBox={`0 0 ${result.image.width} ${result.image.height}`}
              aria-label="OCR text regions"
            >
              {boundary && (
                <polygon
                  className="document-boundary"
                  points={boundary.map((point) => point.join(",")).join(" ")}
                  pointerEvents="none"
                >
                  <title>Suggested card area. Check that all four corners are included.</title>
                </polygon>
              )}
              {result.evidence.map((evidence, index) => (
                <polygon
                  key={evidence.id}
                  ref={(element) => {
                    if (element) polygons.current.set(evidence.id, element);
                    else polygons.current.delete(evidence.id);
                  }}
                  points={evidence.bbox.map((point) => point.join(",")).join(" ")}
                  className={
                    evidenceIds.includes(evidence.id) ? "evidence-selected" : "evidence-box"
                  }
                  role="button"
                  tabIndex={0}
                  aria-label={`Inspect OCR region ${index + 1}: ${evidence.text}`}
                  onClick={() => inspect(evidence.id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" || event.key === " ") {
                      event.preventDefault();
                      inspect(evidence.id);
                    }
                  }}
                >
                  <title>{evidence.text}</title>
                </polygon>
              ))}
            </svg>
          )}
        </div>
      </div>
      {boundary && boxes && (
        <p className="preview-boundary-note">
          Suggested card area. Use Adjust crop if it misses any part of the card.
        </p>
      )}
      {(activeField || inspectedId) && (
        <div className="source-evidence" aria-label="Selected OCR source evidence">
          <strong>{activeField ? fieldLabel(activeField) : "OCR region"} — source evidence</strong>
          {field?.raw_value && (
            <p>
              Raw recognized value: <span>{field.raw_value}</span>
            </p>
          )}
          {linkedEvidence.length ? (
            <ul>
              {linkedEvidence.map((line) => (
                <li key={line.id}>
                  <span>{line.text}</span>
                  <small>
                    {line.confidence != null
                      ? `OCR score ${line.confidence.toFixed(2)} · uncalibrated`
                      : "No OCR score available"}
                  </small>
                </li>
              ))}
            </ul>
          ) : (
            <p>No linked OCR region is available for this field.</p>
          )}
        </div>
      )}
    </>
  );
}
