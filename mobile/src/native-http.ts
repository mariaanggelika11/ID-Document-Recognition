import { CapacitorHttp, type HttpOptions, type HttpResponse } from "@capacitor/core";

type NativeRequest = (options: HttpOptions) => Promise<HttpResponse>;

interface MultipartEntry {
  key: string;
  value: string;
  type: "string" | "base64File";
  contentType?: string;
  fileName?: string;
}

const requestTimeoutMs = 15_000;

function throwIfAborted(signal: AbortSignal | null | undefined): void {
  if (signal?.aborted)
    throw signal.reason ?? new DOMException("The request was cancelled.", "AbortError");
}

async function encodeMultipart(form: FormData): Promise<MultipartEntry[]> {
  const entries: MultipartEntry[] = [];
  for (const [key, value] of form.entries()) {
    if (/[\r\n"\\]/.test(key)) throw new TypeError("Invalid multipart field name.");
    if (typeof value === "string") {
      entries.push({ key, value, type: "string" });
      continue;
    }
    const bytes = new Uint8Array(await value.arrayBuffer());
    let binary = "";
    for (let offset = 0; offset < bytes.length; offset += 0x8000)
      binary += String.fromCharCode(...bytes.subarray(offset, offset + 0x8000));
    entries.push({
      key,
      value: btoa(binary),
      type: "base64File",
      contentType: value.type || "application/octet-stream",
      // Android writes this value into a multipart header. Preserve normal names
      // while preventing a selected filename from injecting another header.
      fileName: value.name.replace(/[\r\n"\\]/g, "_"),
    });
  }
  return entries;
}

async function requestOptions(url: string, init: RequestInit): Promise<HttpOptions> {
  const endpoint = new URL(url);
  if (
    endpoint.protocol !== "https:" ||
    endpoint.username ||
    endpoint.password ||
    endpoint.hash ||
    /[\s\\]/.test(url)
  )
    throw new TypeError("The API requires an HTTPS URL without credentials or a fragment.");
  const method = (init.method || "GET").toUpperCase();
  if (method !== "GET" && method !== "POST") throw new TypeError("Unsupported API method.");
  const headers = new Headers(init.headers);
  if (headers.has("X-API-Key") || headers.has("API-Key"))
    throw new TypeError("Server API keys cannot be sent by the mobile app.");
  const authorization = headers.get("Authorization");
  if (authorization !== null && !/^Bearer [!-~]+$/.test(authorization))
    throw new TypeError("Only a runtime bearer token is supported.");
  // A native request has no browser Origin or cookie session. Authentication,
  // when configured, comes from the API client's explicit runtime bearer token.
  for (const name of ["Origin", "Cookie", "Host", "Content-Length", "Transfer-Encoding"])
    headers.delete(name);
  const nativeHeaders = Object.fromEntries(headers.entries());
  const options: HttpOptions = {
    url: endpoint.href,
    method,
    headers: nativeHeaders,
    connectTimeout: requestTimeoutMs,
    readTimeout: requestTimeoutMs,
    disableRedirects: true,
    responseType: "json",
  };
  if (init.body === undefined || init.body === null) return options;
  if (method !== "POST") throw new TypeError("GET requests cannot contain a body.");
  if (init.body instanceof FormData) {
    options.data = await encodeMultipart(init.body);
    options.dataType = "formData";
    delete nativeHeaders["content-type"];
    // Android generates the boundary and writes the original decoded file bytes.
    nativeHeaders["Content-Type"] = "multipart/form-data";
  } else if (typeof init.body === "string") {
    const contentType = headers.get("Content-Type");
    if (contentType && !/^application\/json(?:\s*;|$)/i.test(contentType))
      throw new TypeError("Only JSON or multipart API bodies are supported.");
    JSON.parse(init.body);
    options.data = init.body;
    delete nativeHeaders["content-type"];
    nativeHeaders["Content-Type"] = contentType || "application/json";
  } else {
    throw new TypeError("Only JSON or multipart API bodies are supported.");
  }
  return options;
}

function asResponse(result: HttpResponse): Response {
  if (result.status >= 300 && result.status < 400)
    throw new TypeError("API redirects are not allowed.");
  const headers = new Headers(result.headers);
  // Native networking has already decoded the response. Rebuilding JSON changes
  // its byte length, so wire compression/length headers no longer describe it.
  for (const name of ["Content-Encoding", "Content-Length", "Transfer-Encoding"])
    headers.delete(name);
  headers.set("Cache-Control", "no-store");
  const empty = result.status === 204 || result.status === 205;
  const body = empty
    ? null
    : typeof result.data === "string"
      ? result.data
      : JSON.stringify(result.data);
  return new Response(body, { status: result.status, headers });
}

/** Injectable native boundary keeps multipart bytes and cancellation testable. */
export function createNativeApiFetch(nativeRequest: NativeRequest) {
  return async (url: string, init: RequestInit = {}): Promise<Response> => {
    const signal = init.signal;
    throwIfAborted(signal);
    let onAbort: (() => void) | undefined;
    const aborted = signal
      ? new Promise<never>((_resolve, reject) => {
          onAbort = () =>
            reject(signal.reason ?? new DOMException("The request was cancelled.", "AbortError"));
          signal.addEventListener("abort", onAbort, { once: true });
        })
      : null;
    const execute = async () => {
      const options = await requestOptions(url, init);
      throwIfAborted(signal);
      const result = await nativeRequest(options);
      throwIfAborted(signal);
      return asResponse(result);
    };
    try {
      // Capacitor exposes no per-request native abort. Settle the UI immediately,
      // ignore late results, and bound the underlying connection/read waits.
      return await (aborted ? Promise.race([execute(), aborted]) : execute());
    } finally {
      if (signal && onAbort) signal.removeEventListener("abort", onAbort);
    }
  };
}

const nativeFetch = createNativeApiFetch((options) => CapacitorHttp.request(options));

export function nativeApiFetch(url: string, init?: RequestInit): Promise<Response> {
  return nativeFetch(url, init);
}
