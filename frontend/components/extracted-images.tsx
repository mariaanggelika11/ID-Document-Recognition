"use client";

import type { ExtractedImage } from "@/types/ocr";
import type { WorkspacePlatform } from "@/lib/workspace-platform";
import { useEffect, useRef, useState } from "react";
import { Icon } from "./icon";

const labels: Record<ExtractedImage["kind"], string> = {
  document: "Document",
  ghost_portrait: "Ghost portrait",
  portrait: "Portrait",
  signature: "Signature",
};
const order = ["document", "ghost_portrait", "portrait", "signature"];

export function ExtractedImages({
  images = [],
  saveFile,
}: {
  images?: ExtractedImage[];
  saveFile?: WorkspacePlatform["saveFile"];
}) {
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function exportImage(item: ExtractedImage) {
    if (!saveFile || exporting) return;
    setError("");
    setExporting(true);
    try {
      const bytes = Uint8Array.from(atob(item.data_url.split(",")[1]), (character) =>
        character.charCodeAt(0),
      );
      await saveFile(`${item.kind}.jpg`, new Blob([bytes], { type: "image/jpeg" }));
    } catch (reason) {
      if (mounted.current)
        setError(
          reason instanceof Error ? reason.message : "The image could not be exported. Try again.",
        );
    } finally {
      if (mounted.current) setExporting(false);
    }
  }
  // Display only inline raster crops produced by this analysis. No remote image
  // requests or invented portrait placeholders are needed for a missing crop.
  const present = images
    .filter(
      (item) =>
        order.includes(item.kind) &&
        /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(item.data_url),
    )
    .sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
  if (!present.length)
    return (
      <p className="extracted-images-empty" role="status">
        No extracted images available.
      </p>
    );
  return (
    <div className="extracted-images">
      {error && <p role="alert">{error}</p>}
      <div className="extracted-image-list" aria-label="Extracted document images">
        {present.map((item) => (
          <figure className={`extracted-image-row image-${item.kind}`} key={item.kind}>
            <figcaption>
              <span>{labels[item.kind]}</span>
              {saveFile ? (
                <button
                  className="icon-button"
                  aria-label={`Download ${labels[item.kind]} image`}
                  title={`Download ${labels[item.kind]} image`}
                  onClick={() => void exportImage(item)}
                  disabled={exporting}
                >
                  <Icon name="download" size={17} />
                </button>
              ) : (
                <a
                  className="icon-button"
                  href={item.data_url}
                  download={`${item.kind}.jpg`}
                  aria-label={`Download ${labels[item.kind]} image`}
                  title={`Download ${labels[item.kind]} image`}
                >
                  <Icon name="download" size={17} />
                </a>
              )}
            </figcaption>
            <div className="extracted-image-preview">
              {/* Session-only pixel crops supplied by the local OCR service. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={item.data_url}
                width={item.width}
                height={item.height}
                alt={`Extracted ${labels[item.kind].toLowerCase()}`}
              />
            </div>
          </figure>
        ))}
      </div>
      {present.some((item) => item.requires_review) && (
        <p className="extracted-image-note">Review detected crops before use.</p>
      )}
    </div>
  );
}
