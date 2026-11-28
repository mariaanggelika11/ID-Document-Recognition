import type { OcrResult } from "@/types/ocr";

export function documentBoundary(result: OcrResult | null): number[][] | null {
  if (!result) return null;
  const quality = result.quality as
    | { preprocessing?: { document_boundary_original?: unknown } }
    | undefined;
  const boundary = quality?.preprocessing?.document_boundary_original;
  const { width, height } = result.image;
  if (!(width > 0 && height > 0) || !Array.isArray(boundary) || boundary.length !== 4) return null;
  if (
    !boundary.every(
      (point) =>
        Array.isArray(point) &&
        point.length === 2 &&
        point.every((value) => typeof value === "number" && Number.isFinite(value)) &&
        point[0] >= -1 &&
        point[0] <= width + 1 &&
        point[1] >= -1 &&
        point[1] <= height + 1,
    )
  )
    return null;
  return boundary.map(([x, y]) => [
    Math.max(0, Math.min(width, x)),
    Math.max(0, Math.min(height, y)),
  ]);
}
