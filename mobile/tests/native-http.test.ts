import assert from "node:assert/strict";
import { test } from "node:test";
import type { HttpOptions, HttpResponse } from "@capacitor/core";
import { createNativeApiFetch } from "../src/native-http.ts";

const endpoint = "https://scandriverlicense.bulmar.tech/api/ocr";
const success = (): HttpResponse => ({
  url: endpoint,
  status: 200,
  data: { fields: { given_names: "JANE DIANE" } },
  headers: { "Content-Type": "application/json", "Content-Length": "123" },
});

test("native multipart preserves every file byte, MIME and text field without Origin", async () => {
  // Includes zero, high bytes, CRLF and more than one encoder chunk.
  const original = Uint8Array.from({ length: 70_001 }, (_, index) => index % 256);
  const form = new FormData();
  form.append("file", new File([original], "front.png", { type: "image/png" }));
  form.append("diagnostics", "true");
  let request: HttpOptions | undefined;
  const transport = createNativeApiFetch(async (options) => {
    request = options;
    return success();
  });
  const response = await transport(endpoint, {
    method: "POST",
    headers: { Origin: "https://localhost", Authorization: "Bearer runtime-token" },
    body: form,
  });
  assert.ok(request);
  assert.equal(request.method, "POST");
  assert.equal(request.dataType, "formData");
  assert.equal(request.headers?.["Content-Type"], "multipart/form-data");
  assert.equal(request.headers?.origin, undefined);
  assert.equal(request.headers?.authorization, "Bearer runtime-token");
  const [image, diagnostics] = request.data;
  assert.equal(image.key, "file");
  assert.equal(image.type, "base64File");
  assert.equal(image.fileName, "front.png");
  assert.equal(image.contentType, "image/png");
  assert.deepEqual(Buffer.from(image.value, "base64"), Buffer.from(original));
  assert.deepEqual(diagnostics, { key: "diagnostics", value: "true", type: "string" });
  assert.equal(request.connectTimeout, 15_000);
  assert.equal(request.readTimeout, 15_000);
  assert.equal(request.disableRedirects, true);
  assert.deepEqual(await response.json(), success().data);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  assert.equal(response.headers.has("Content-Length"), false);
});

test("JSON review strings reach the native boundary without double encoding", async () => {
  const review = { result: { given_names: "JANE DIANE" }, corrections: { sex: "F" } };
  const transport = createNativeApiFetch(async (options) => {
    assert.deepEqual(JSON.parse(options.data), review);
    assert.equal(options.headers?.["Content-Type"], "application/json");
    assert.equal(options.dataType, undefined);
    return success();
  });
  await transport(endpoint.replace("ocr", "review"), {
    method: "POST",
    body: JSON.stringify(review),
  });
});

test("unsafe URLs, methods and embedded server API keys never call native HTTP", async () => {
  let calls = 0;
  const transport = createNativeApiFetch(async () => {
    calls += 1;
    return success();
  });
  for (const url of [
    "http://scandriverlicense.bulmar.tech/api/ocr",
    "https://user:password@scandriverlicense.bulmar.tech/api/ocr",
    `${endpoint}#fragment`,
  ])
    await assert.rejects(transport(url), TypeError);
  await assert.rejects(transport(endpoint, { method: "DELETE" }), TypeError);
  await assert.rejects(
    transport(endpoint, { headers: { "X-API-Key": "server-secret" } }),
    TypeError,
  );
  await assert.rejects(
    transport(endpoint, { headers: { Authorization: "Basic user-password" } }),
    TypeError,
  );
  assert.equal(calls, 0);
});

test("a redirect is rejected without following it or retrying the POST", async () => {
  let calls = 0;
  const transport = createNativeApiFetch(async (options) => {
    calls += 1;
    assert.equal(options.disableRedirects, true);
    return { ...success(), status: 307, headers: { Location: "https://another.example/api/ocr" } };
  });
  await assert.rejects(transport(endpoint, { method: "POST", body: "{}" }), /redirects/);
  assert.equal(calls, 1);
});

test("pre-aborted requests send no bytes", async () => {
  let calls = 0;
  const controller = new AbortController();
  controller.abort();
  const transport = createNativeApiFetch(async () => {
    calls += 1;
    return success();
  });
  await assert.rejects(transport(endpoint, { signal: controller.signal }), { name: "AbortError" });
  assert.equal(calls, 0);
});

test("cancellation settles promptly, ignores late native results, and removes its listener", async () => {
  const controller = new AbortController();
  let complete!: (result: HttpResponse) => void;
  let started!: () => void;
  const nativeStarted = new Promise<void>((resolve) => {
    started = resolve;
  });
  const transport = createNativeApiFetch(() => {
    started();
    return new Promise<HttpResponse>((resolve) => {
      complete = resolve;
    });
  });
  let removed = 0;
  const originalRemove = controller.signal.removeEventListener.bind(controller.signal);
  controller.signal.removeEventListener = (
    ...args: Parameters<AbortSignal["removeEventListener"]>
  ) => {
    removed += 1;
    return originalRemove(...args);
  };
  const result = transport(endpoint, { method: "POST", body: "{}", signal: controller.signal });
  await nativeStarted;
  controller.abort();
  await assert.rejects(result, { name: "AbortError" });
  assert.equal(removed, 1);
  complete(success());
  await new Promise((resolve) => setImmediate(resolve));
});

test("native failures remain failures and do not retry an upload", async () => {
  let calls = 0;
  const transport = createNativeApiFetch(async () => {
    calls += 1;
    throw new Error("Connection timed out");
  });
  await assert.rejects(transport(endpoint, { method: "POST", body: "{}" }), /timed out/);
  assert.equal(calls, 1);
});
