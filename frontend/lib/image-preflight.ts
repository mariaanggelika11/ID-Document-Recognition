export interface ImagePreflight {
  issues: { code: string; message: string }[];
}

// A small, local preview check. These heuristics advise the user; they neither
// establish readability nor reject a document before the actual OCR runs.
export function inspectImagePreview(image: HTMLImageElement): ImagePreflight {
  const width = image.naturalWidth,
    height = image.naturalHeight;
  const issues: ImagePreflight["issues"] = [];
  if (Math.min(width, height) < 500)
    issues.push({
      code: "SMALL_IMAGE",
      message: "Small image: move closer to the card or use a higher-resolution photo.",
    });
  const scale = Math.min(1, 320 / Math.max(width, height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d", { willReadFrequently: true });
  if (!context) return { issues };
  context.fillStyle = "white";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  let data: Uint8ClampedArray;
  try {
    data = context.getImageData(0, 0, canvas.width, canvas.height).data;
  } catch {
    return { issues };
  }
  const gray = new Float32Array(canvas.width * canvas.height);
  let sum = 0,
    squared = 0,
    white = 0;
  for (let index = 0; index < gray.length; index += 1) {
    const value =
      0.299 * data[index * 4] + 0.587 * data[index * 4 + 1] + 0.114 * data[index * 4 + 2];
    gray[index] = value;
    sum += value;
    squared += value * value;
    white += Number(value > 250);
  }
  const brightness = sum / gray.length;
  const contrast = Math.sqrt(Math.max(0, squared / gray.length - brightness * brightness));
  if (brightness < 65)
    issues.push({
      code: "DARK_PREVIEW",
      message: "The photo looks dark. Use even lighting so the small print stays visible.",
    });
  if (white / gray.length > 0.65 && contrast < 35)
    issues.push({
      code: "BRIGHT_PREVIEW",
      message: "Large bright areas: check that glare is not covering the printed details.",
    });
  let laplacianSquared = 0,
    samples = 0;
  for (let y = 1; y < canvas.height - 1; y += 1)
    for (let x = 1; x < canvas.width - 1; x += 1) {
      const index = y * canvas.width + x;
      const value =
        gray[index - 1] +
        gray[index + 1] +
        gray[index - canvas.width] +
        gray[index + canvas.width] -
        4 * gray[index];
      laplacianSquared += value * value;
      samples += 1;
    }
  if (contrast > 8 && samples > 0 && laplacianSquared / samples < 20)
    issues.push({
      code: "SOFT_PREVIEW",
      message: "The preview may be soft. Check the small text; retake if letters are not sharp.",
    });
  return { issues };
}
