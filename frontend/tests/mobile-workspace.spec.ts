import { expect, test } from "@playwright/test";
import { apiFetch, configureApiClient } from "../lib/api-client";

let calls: { path: RequestInfo | URL; init?: RequestInit }[];
let originalFetch: typeof fetch;

test.beforeEach(() => {
  calls = [];
  configureApiClient(null);
  originalFetch = globalThis.fetch;
  globalThis.fetch = async (path, init) => {
    calls.push({ path, init });
    return new Response("{}", { headers: { "Content-Type": "application/json" } });
  };
});

test.afterEach(() => {
  configureApiClient(null);
  globalThis.fetch = originalFetch;
});

test("the browser retains the original relative request and options", async () => {
  const init = { method: "POST", body: new FormData(), credentials: "same-origin" as const };
  await apiFetch("/api/ocr", init);
  expect(calls).toHaveLength(1);
  expect(calls[0].path).toBe("/api/ocr");
  expect(calls[0].init).toBe(init);
});

test("native requests preserve multipart pixels, cancellation and the configured base path", async () => {
  configureApiClient({ baseUrl: "https://ocr.example.test/mobile/", accessToken: "session-token" });
  const body = new FormData();
  body.append("file", new Blob(["fixture-image"], { type: "image/jpeg" }), "document.jpg");
  const controller = new AbortController();
  const headers = new Headers({ "X-Request-Id": "native-fixture" });
  await apiFetch("/api/ocr", {
    method: "POST",
    body,
    signal: controller.signal,
    headers,
    credentials: "include",
    redirect: "follow",
  });
  expect(calls).toHaveLength(1);
  const request = calls[0];
  expect(request.path).toBe("https://ocr.example.test/mobile/api/ocr");
  expect(request.init?.body).toBe(body);
  expect(request.init?.signal).toBe(controller.signal);
  expect(request.init?.credentials).toBe("omit");
  expect(request.init?.redirect).toBe("error");
  const sentHeaders = new Headers(request.init?.headers);
  expect(sentHeaders.get("Authorization")).toBe("Bearer session-token");
  expect(sentHeaders.get("X-Request-Id")).toBe("native-fixture");
  expect(sentHeaders.has("Content-Type")).toBe(false);
  expect(headers.has("Authorization")).toBe(false);
});

test("an optional mobile token is applied only to supported gateway routes", async () => {
  configureApiClient({ baseUrl: "https://ocr.example.test", accessToken: "configured-token" });
  for (const path of ["/api/capabilities", "/api/ocr", "/api/review"]) {
    await apiFetch(path);
    expect(new Headers(calls.at(-1)?.init?.headers).get("Authorization")).toBe(
      "Bearer configured-token",
    );
  }
  const before = calls.length;
  for (const path of [
    "https://external.example.test/api/ocr",
    "https://ocr.example.test/api/ocr",
    "//external.example.test/api/ocr",
    "/api/ocr/../private",
    "/api/ocr?destination=external",
    "/api/unknown",
  ])
    await expect(apiFetch(path)).rejects.toThrow("not supported");
  expect(calls).toHaveLength(before);
});

test("production HTTPS also works without a token or browser cookies", async () => {
  configureApiClient({ baseUrl: "https://scandriverlicense.bulmar.tech" });
  await apiFetch("/api/capabilities", { headers: { Authorization: "Bearer stale-token" } });
  expect(calls[0].path).toBe("https://scandriverlicense.bulmar.tech/api/capabilities");
  expect(new Headers(calls[0].init?.headers).has("Authorization")).toBe(false);
  expect(calls[0].init?.credentials).toBe("omit");
});

test("an explicit native transport receives the bounded request and its abort signal", async () => {
  const controller = new AbortController();
  const body = new FormData();
  body.append("file", new Blob(["pixels"], { type: "image/png" }), "photo.png");
  let received: { url: string; init?: RequestInit } | undefined;
  const response = new Response("native-response");
  configureApiClient({
    baseUrl: "https://ocr.example.test/native",
    transport: async (url, init) => {
      received = { url, init };
      return response;
    },
  });
  const result = await apiFetch("/api/ocr", { method: "POST", body, signal: controller.signal });
  expect(result).toBe(response);
  expect(calls).toHaveLength(0);
  expect(received?.url).toBe("https://ocr.example.test/native/api/ocr");
  expect(received?.init?.body).toBe(body);
  expect(received?.init?.signal).toBe(controller.signal);
  expect(received?.init?.credentials).toBe("omit");
  expect(received?.init?.redirect).toBe("error");
});

test("loopback HTTP is available for an emulator while remote HTTP is rejected", async () => {
  for (const baseUrl of [
    "http://10.0.2.2:3000",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://[::1]:3000",
  ]) {
    configureApiClient({ baseUrl });
    await apiFetch("/api/capabilities");
    expect(String(calls.at(-1)?.path)).toBe(`${baseUrl}/api/capabilities`);
  }
  expect(() => configureApiClient({ baseUrl: "http://ocr.example.test" })).toThrow("HTTPS");
  expect(() => configureApiClient({ baseUrl: "http://10.0.2.2.attacker.test" })).toThrow("HTTPS");
});

test("credentials, URL suffixes and non-HTTP server schemes fail before a request", () => {
  for (const baseUrl of [
    "https://user:password@ocr.example.test",
    "https://@ocr.example.test",
    "https://ocr.example.test?token=secret",
    "https://ocr.example.test?",
    "https://ocr.example.test#fragment",
    "https://ocr.example.test#",
    "https://ocr.exa\nmple.test",
    "https://ocr.example.test\\other",
    "ftp://ocr.example.test",
    "file:///api",
    "javascript:alert(1)",
    "not-a-server",
  ])
    expect(() => configureApiClient({ baseUrl })).toThrow();
  expect(calls).toHaveLength(0);
});

test("a token cannot inject headers and resetting configuration restores browser transport", async () => {
  for (const accessToken of ["", "token with spaces", "token\nInjected: header", "token\u007f"])
    expect(() => configureApiClient({ baseUrl: "https://ocr.example.test", accessToken })).toThrow(
      "token",
    );
  configureApiClient({ baseUrl: "https://ocr.example.test", accessToken: "session-token" });
  configureApiClient(null);
  await apiFetch("/api/capabilities");
  expect(calls[0].path).toBe("/api/capabilities");
  expect(calls[0].init).toBeUndefined();
});
