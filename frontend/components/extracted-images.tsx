"use client";

import type { ExtractedImage } from "@/types/ocr";
import { Icon } from "./icon";

const labels: Record<ExtractedImage["kind"], string> = {
  document: "Document",
  ghost_portrait: "Ghost portrait",
  portrait: "Portrait",
  signature: "Signature",
};
const order = ["document", "ghost_portrait", "portrait", "signature"];

export function ExtractedImages({ images = [] }: { images?: ExtractedImage[] }) {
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
      <div className="extracted-image-list" aria-label="Extracted document images">
        {present.map((item) => (
          <figure className={`extracted-image-row image-${item.kind}`} key={item.kind}>
            <figcaption>
              <span>{labels[item.kind]}</span>
              <a
                className="icon-button"
                href={item.data_url}
                download={`${item.kind}.jpg`}
                aria-label={`Download ${labels[item.kind]} image`}
                title={`Download ${labels[item.kind]} image`}
              >
                <Icon name="download" size={17} />
              </a>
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
