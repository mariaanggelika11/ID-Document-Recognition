import { expect, test } from "@playwright/test";

test("production hashed scripts remain secure and are reused on a normal reload", async ({
  page,
  request,
}) => {
  // Navigation's load event includes the static scripts. Unrelated capabilities
  // requests may remain pending when the backend is unavailable or unauthorized.
  await page.goto("/");
  const assetPath = await page.locator('script[src^="/_next/static/"]').first().getAttribute("src");
  expect(assetPath).toBeTruthy();
  const asset = await request.get(assetPath!);
  expect(asset.ok()).toBe(true);
  const headers = asset.headers();
  expect(headers["cache-control"]).toContain("max-age=31536000");
  expect(headers["cache-control"]).toContain("immutable");
  expect(headers["cache-control"]).not.toContain("no-store");
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["x-frame-options"]).toBe("DENY");
  expect(headers["content-security-policy"]).toContain("frame-ancestors 'none'");

  await page.reload();
  const resource = await page.evaluate((path) => {
    const url = new URL(path, location.origin).href;
    const entry = performance.getEntriesByName(url, "resource")[0] as
      | PerformanceResourceTiming
      | undefined;
    return entry && { transferSize: entry.transferSize, decodedBodySize: entry.decodedBodySize };
  }, assetPath!);
  expect(resource).toBeTruthy();
  expect(resource!.decodedBodySize).toBeGreaterThan(0);
  expect(resource!.transferSize).toBe(0);
});

test("HTML, API responses, unhashed assets and static lookalikes remain no-store", async ({
  request,
}) => {
  for (const path of [
    "/",
    "/clearline-logo.svg",
    "/apple-touch-icon.png",
    "/_next/static-other/private.json",
    "/documents/_next/static/private.json",
  ]) {
    const response = await request.get(path);
    expect(response.headers()["cache-control"], path).toContain("no-store");
    expect(response.headers()["x-content-type-options"], path).toBe("nosniff");
    expect(response.headers()["referrer-policy"], path).toBe("no-referrer");
  }

  // This reaches the real proxy's input validation without invoking OCR or
  // requiring a live backend. Neither success nor failure may be cached.
  const response = await request.post("/api/ocr", {
    headers: { "Content-Type": "text/plain" },
    data: "invalid upload",
  });
  expect(response.status()).toBe(400);
  expect(response.headers()["cache-control"]).toBe("no-store");
  expect(await response.json()).toMatchObject({ error: { code: "INVALID_UPLOAD" } });
});
