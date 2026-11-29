/** The browser uses its existing same-origin gateway. Native shells configure
 * their HTTPS gateway before mounting the shared workspace; no server API key
 * belongs in this client configuration.
 */
export interface ApiClientConfiguration {
  baseUrl: string;
  accessToken?: string;
  transport?: (url: string, init?: RequestInit) => Promise<Response>;
}

const routes = new Set(["/api/capabilities", "/api/ocr", "/api/review"]);
const debugHttpHosts = new Set(["localhost", "127.0.0.1", "[::1]", "10.0.2.2"]);
let configuration: ApiClientConfiguration | null = null;

export function configureApiClient(options: ApiClientConfiguration | null): void {
  if (options === null) {
    configuration = null;
    return;
  }
  const base = options.baseUrl;
  const authority = typeof base === "string" ? /^https?:\/\/([^/?#]+)/i.exec(base)?.[1] : null;
  if (
    !authority ||
    authority.includes("@") ||
    [...base].some(
      (character) => character.charCodeAt(0) <= 32 || character.charCodeAt(0) === 127,
    ) ||
    ["?", "#", "\\"].some((character) => base.includes(character))
  )
    throw new Error("Enter an HTTPS API URL without credentials, query parameters, or a fragment.");
  let url: URL;
  try {
    url = new URL(base);
  } catch {
    throw new Error("Enter a valid HTTPS API server URL.");
  }
  if (
    url.username ||
    url.password ||
    url.search ||
    url.hash ||
    (url.protocol !== "https:" && !(url.protocol === "http:" && debugHttpHosts.has(url.hostname)))
  )
    throw new Error("Use an HTTPS API URL without credentials, query parameters, or a fragment.");
  const token = options.accessToken;
  if (
    token !== undefined &&
    (!token ||
      [...token].some((character) => character.charCodeAt(0) < 33 || character.charCodeAt(0) > 126))
  )
    throw new Error("The API access token is invalid.");
  configuration = {
    baseUrl: url.href.replace(/\/+$/, ""),
    accessToken: token,
    transport: options.transport,
  };
}

export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  if (!configuration) return fetch(path, init);
  if (!routes.has(path)) throw new Error("This API route is not supported by the mobile client.");
  const headers = new Headers(init?.headers);
  headers.delete("Authorization");
  if (configuration.accessToken)
    headers.set("Authorization", `Bearer ${configuration.accessToken}`);
  const transport = configuration.transport || fetch;
  return transport(`${configuration.baseUrl}${path}`, {
    ...init,
    headers,
    credentials: "omit",
    // Do not forward a session token to a redirected endpoint or origin.
    redirect: "error",
  });
}
