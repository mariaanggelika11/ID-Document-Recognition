"use client";

import { useEffect, useRef, useState, type PointerEvent } from "react";
import { Icon } from "./icon";
import { MAX_UPLOAD_BYTES } from "@/lib/request-limits";

export interface CropRect {
  left: number;
  top: number;
  right: number;
  bottom: number;
}
const FULL_IMAGE: CropRect = { left: 0, top: 0, right: 100, bottom: 100 };
const clamp = (value: number) => Math.max(0, Math.min(100, value));

export function CropEditor({
  file,
  url,
  initialRect,
  onApply,
  onClose,
}: {
  file: File;
  url: string;
  initialRect?: CropRect;
  onApply: (file: File, rect: CropRect) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const surface = useRef<HTMLDivElement>(null);
  const image = useRef<HTMLImageElement | null>(null);
  const mounted = useRef(false);
  const dragStart = useRef<{ x: number; y: number } | null>(null);
  const [size, setSize] = useState<{ width: number; height: number } | null>(null);
  const [rect, setRect] = useState<CropRect>(initialRect || FULL_IMAGE);
  const [applying, setApplying] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    mounted.current = true;
    dialog.current?.showModal();
    const decoded = new Image();
    decoded.src = url;
    decoded
      .decode()
      .then(() => {
        if (!mounted.current) return;
        image.current = decoded;
        setSize({ width: decoded.naturalWidth, height: decoded.naturalHeight });
      })
      .catch(() => {
        if (mounted.current)
          setError("This image could not be opened for cropping. Replace it with another photo.");
      });
    return () => {
      mounted.current = false;
      image.current = null;
    };
  }, [url]);

  const outputWidth = size
    ? Math.max(
        0,
        Math.round((rect.right * size.width) / 100) - Math.round((rect.left * size.width) / 100),
      )
    : 0;
  const outputHeight = size
    ? Math.max(
        0,
        Math.round((rect.bottom * size.height) / 100) - Math.round((rect.top * size.height) / 100),
      )
    : 0;
  const valid = outputWidth >= 160 && outputHeight >= 160;
  const fullImage = rect.left === 0 && rect.top === 0 && rect.right === 100 && rect.bottom === 100;

  function point(event: PointerEvent) {
    const bounds = surface.current!.getBoundingClientRect();
    return {
      x: clamp(((event.clientX - bounds.left) / bounds.width) * 100),
      y: clamp(((event.clientY - bounds.top) / bounds.height) * 100),
    };
  }
  function startSelection(event: PointerEvent<HTMLDivElement>) {
    if (!size || applying || event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragStart.current = point(event);
  }
  function moveSelection(event: PointerEvent<HTMLDivElement>) {
    if (!dragStart.current || applying) return;
    const end = point(event),
      start = dragStart.current;
    setRect({
      left: Math.min(start.x, end.x),
      top: Math.min(start.y, end.y),
      right: Math.max(start.x, end.x),
      bottom: Math.max(start.y, end.y),
    });
  }
  function endSelection(event: PointerEvent<HTMLDivElement>) {
    if (dragStart.current) moveSelection(event);
    dragStart.current = null;
  }
  function changeEdge(edge: keyof CropRect, value: string) {
    const number = Number(value);
    if (!Number.isFinite(number)) return;
    // Allow intermediate values while typing (e.g. right=7 before right=70).
    // Applying remains disabled until the selected width/height are valid.
    setRect((current) => ({ ...current, [edge]: clamp(number) }));
  }
  async function apply() {
    if (!valid || !image.current || applying) return;
    if (fullImage) {
      onApply(file, FULL_IMAGE);
      return;
    }
    setApplying(true);
    setError("");
    try {
      const source = image.current;
      const left = Math.round((rect.left * source.naturalWidth) / 100),
        top = Math.round((rect.top * source.naturalHeight) / 100);
      const right = Math.round((rect.right * source.naturalWidth) / 100),
        bottom = Math.round((rect.bottom * source.naturalHeight) / 100);
      const canvas = document.createElement("canvas");
      canvas.width = right - left;
      canvas.height = bottom - top;
      const context = canvas.getContext("2d");
      if (!context)
        throw new Error("Cropping is unavailable in this browser. Try replacing the image.");
      context.fillStyle = "white";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(
        source,
        left,
        top,
        canvas.width,
        canvas.height,
        0,
        0,
        canvas.width,
        canvas.height,
      );
      // Keep a lossless crop when it fits; large camera crops use the same JPEG
      // quality as preview capture, without resizing or rotating any pixels.
      const encode = (type: string) =>
        new Promise<Blob>((resolve, reject) =>
          canvas.toBlob(
            (value) =>
              value
                ? resolve(value)
                : reject(new Error("The crop could not be created. Try another selection.")),
            type,
            0.95,
          ),
        );
      let blob = await encode("image/png");
      if (blob.size > MAX_UPLOAD_BYTES) blob = await encode("image/jpeg");
      if (blob.size > MAX_UPLOAD_BYTES)
        throw new Error(
          "This selection is too large to upload. Select the card more closely or use another photo.",
        );
      if (mounted.current)
        onApply(
          new File([blob], `cropped-document.${blob.type === "image/png" ? "png" : "jpg"}`, {
            type: blob.type,
          }),
          rect,
        );
    } catch (reason) {
      if (mounted.current)
        setError(reason instanceof Error ? reason.message : "The crop could not be created.");
    } finally {
      if (mounted.current) setApplying(false);
    }
  }

  return (
    <dialog ref={dialog} className="crop-dialog" aria-labelledby="crop-title" onCancel={onClose}>
      <div className="dialog-heading">
        <div>
          <span className="eyebrow">KEEP ALL PRINTED DETAILS</span>
          <h2 id="crop-title">Adjust the card crop</h2>
        </div>
        <button className="icon-button" aria-label="Close crop adjustment" onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      <p>
        Drag a box around the entire card. Leave a small margin around all four corners so no
        printed text is cut off.
      </p>
      {error && (
        <div className="alert" role="alert">
          {error}
        </div>
      )}
      {size ? (
        <>
          <div className="crop-stage">
            <div
              className="crop-surface"
              ref={surface}
              style={{ maxWidth: `${(50 * size.width) / size.height}vh` }}
              onPointerDown={startSelection}
              onPointerMove={moveSelection}
              onPointerUp={endSelection}
              onPointerCancel={() => {
                dragStart.current = null;
              }}
              role="group"
              aria-label="Crop selection area"
            >
              {/* Browser-local original pixels; no external image request. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={url} alt="Entire original image for crop adjustment" draggable={false} />
              <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                <path
                  fillRule="evenodd"
                  d={`M0 0H100V100H0Z M${rect.left} ${rect.top}V${rect.bottom}H${rect.right}V${rect.top}Z`}
                  className="crop-shade"
                />
                <rect
                  x={rect.left}
                  y={rect.top}
                  width={Math.max(0, rect.right - rect.left)}
                  height={Math.max(0, rect.bottom - rect.top)}
                  className="crop-outline"
                />
              </svg>
            </div>
          </div>
          <div className="crop-edges" aria-label="Crop edges in percent">
            {(["left", "top", "right", "bottom"] as const).map((edge) => (
              <label key={edge}>
                <span>{edge[0].toUpperCase() + edge.slice(1)} (%)</span>
                <input
                  type="number"
                  min={0}
                  max={100}
                  step={0.1}
                  aria-label={`Crop ${edge} percent`}
                  value={Math.round(rect[edge] * 10) / 10}
                  onChange={(event) => changeEdge(edge, event.target.value)}
                  disabled={applying}
                />
              </label>
            ))}
          </div>
          <p className="crop-dimensions" role="status">
            Selected area: {outputWidth} × {outputHeight} pixels.
            {!valid && " Keep a larger selection so the text remains readable."}
          </p>
        </>
      ) : (
        <p role="status">Opening the full image…</p>
      )}
      <div className="dialog-actions">
        <button className="text-button" onClick={() => setRect(FULL_IMAGE)} disabled={applying}>
          Reset selection
        </button>
        <button className="button secondary" onClick={onClose}>
          Cancel
        </button>
        <button className="button primary" onClick={apply} disabled={!valid || applying}>
          {applying ? "Applying crop…" : "Apply crop"}
        </button>
      </div>
    </dialog>
  );
}
