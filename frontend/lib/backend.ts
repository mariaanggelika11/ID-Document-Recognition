import "server-only";
import {
  MAX_UPLOAD_BYTES,
  RECOGNITION_REQUEST_TIMEOUT_MS,
  UPLOAD_MIME_TYPES,
} from "./request-limits";

const MAX_MULTIPART_BYTES = MAX_UPLOAD_BYTES + 64 * 1024;
const responseHeaders = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };

export function errorResponse(code: string, message: string, status: number) {
  return Response.json({ error: { code, message } }, { status, headers: responseHeaders });
}

function matchesRequestOrigin(request: Request, origin: string): boolean {
  try {
    const supplied = new URL(origin);
    const host = request.headers.get("host");
    // Standalone Next.js can normalize request.url to localhost internally.
    // Host preserves the browser's authority. Never trust X-Forwarded-Host here.
    return (
      !!host &&
      ["http:", "https:"].includes(supplied.protocol) &&
      supplied.origin === origin &&
      supplied.host.toLowerCase() === host.toLowerCase() &&
      supplied.protocol === new URL(request.url).protocol
    );
  } catch {
    return false;
  }
}

/** Bound reading before parsing multipart/JSON; Content-Length alone is untrusted. */
async function readBounded(request: Request, maxBytes: number): Promise<Uint8Array | null> {
  if (!request.body) return new Uint8Array();
  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    total += value.byteLength;
    if (total > maxBytes) {
      await reader.cancel();
      return null;
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.length;
  }
  return bytes;
}

export async function proxyBackend(
  request: Request,
  path: string,
  kind: "upload" | "review" | "get",
) {
  const origin = request.headers.get("origin");
  if (kind !== "get" && origin && !matchesRequestOrigin(request, origin)) {
    return errorResponse(
      "ORIGIN_REJECTED",
      "Open this workspace directly before submitting a document.",
      403,
    );
  }
  const apiKey = process.env.BACKEND_API_KEY;
  if (!apiKey)
    return errorResponse(
      "BACKEND_NOT_CONFIGURED",
      "The OCR service is not configured. Ask the operator to set the backend API key.",
      503,
    );
  const backendUrl = process.env.BACKEND_URL || "http://127.0.0.1:8000";
  const headers: Record<string, string> = { "X-API-Key": apiKey };
  let body: FormData | string | undefined;
  try {
    if (kind === "upload") {
      const contentType = request.headers.get("content-type") || "";
      if (!contentType.startsWith("multipart/form-data;"))
        return errorResponse("INVALID_UPLOAD", "Choose a JPEG, PNG, or WebP image.", 400);
      const bytes = await readBounded(request, MAX_MULTIPART_BYTES);
      if (!bytes)
        return errorResponse(
          "FILE_TOO_LARGE",
          "This image is too large. Choose a file smaller than 10 MB.",
          413,
        );
      const parsed = await new Response(bytes as BodyInit, {
        headers: { "Content-Type": contentType },
      }).formData();
      const file = parsed.get("file");
      if (!(file instanceof File) || !UPLOAD_MIME_TYPES.includes(file.type))
        return errorResponse("INVALID_FILE_TYPE", "Upload a JPEG, PNG, or WebP image.", 415);
      if (file.size > MAX_UPLOAD_BYTES)
        return errorResponse(
          "FILE_TOO_LARGE",
          "This image is too large. Choose a file smaller than 10 MB.",
          413,
        );
      body = new FormData();
      body.append("file", file, "document-image");
      if (parsed.get("diagnostics") === "true") body.append("diagnostics", "true");
    } else if (kind === "review") {
      const bytes = await readBounded(request, 2 * 1024 * 1024);
      if (!bytes)
        return errorResponse(
          "RESULT_TOO_LARGE",
          "This review payload is too large. Scan the document again.",
          413,
        );
      const parsed: unknown = JSON.parse(new TextDecoder().decode(bytes));
      body = JSON.stringify(parsed);
      headers["Content-Type"] = "application/json";
    }
    const timeout = Math.max(
      1000,
      Math.min(
        Number(process.env.BACKEND_TIMEOUT_MS) || RECOGNITION_REQUEST_TIMEOUT_MS,
        RECOGNITION_REQUEST_TIMEOUT_MS,
      ),
    );
    const response = await fetch(new URL(path, backendUrl), {
      method: kind === "get" ? "GET" : "POST",
      headers,
      body,
      cache: "no-store",
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(timeout)]),
    });
    if (!response.headers.get("content-type")?.includes("application/json"))
      return errorResponse(
        "BACKEND_ERROR",
        "The OCR service returned an unexpected response. Try again or contact the operator.",
        502,
      );
    return new Response(await response.text(), {
      status: response.status,
      headers: { ...responseHeaders, "Content-Type": "application/json" },
    });
  } catch (error) {
    if (error instanceof SyntaxError || (error instanceof TypeError && kind === "upload" && !body))
      return errorResponse(
        "INVALID_REQUEST",
        "This file could not be read. Choose another image.",
        400,
      );
    if (error instanceof Error && (error.name === "TimeoutError" || error.name === "AbortError"))
      return errorResponse(
        "REQUEST_TIMEOUT",
        "Processing took too long or was cancelled. Try a smaller, sharper image.",
        504,
      );
    return errorResponse(
      "BACKEND_UNAVAILABLE",
      "The OCR service is unavailable. Check the backend connection and try again.",
      503,
    );
  }
}
