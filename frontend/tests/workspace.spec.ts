import { expect, test, type Page } from "@playwright/test";
import type { OcrResult } from "../types/ocr";

// Explicitly mocked contract tests. These do not measure real OCR or state/layout accuracy.
const fixture: OcrResult = {
  request_id: "synthetic-ui-test",
  status: "needs_review",
  document_type: "US_DRIVER_LICENSE",
  document_side: "FRONT",
  issuing_jurisdiction: { code: "CA", name: "California", confidence: null, source: "ocr" },
  fields: Object.fromEntries(
    [
      "license_number",
      "first_name",
      "middle_name",
      "last_name",
      "date_of_birth",
      "expiration_date",
      "city",
      "state",
      "zip_code",
    ].map((key) => [
      key,
      {
        value:
          (
            {
              license_number: "00001234",
              first_name: "SYNTHETIC",
              last_name: "SAMPLE",
              date_of_birth: "1990-01-01",
              expiration_date: "2030-01-01",
              state: "CA",
            } as Record<string, string>
          )[key] || null,
        raw_value: key === "first_name" ? "SYNTHETIC" : null,
        confidence: null,
        ocr_confidence: 0.9,
        association_confidence: 0.8,
        status: ["city", "zip_code", "middle_name"].includes(key) ? "missing" : "extracted",
        source: "ocr",
        evidence_ids: ["line-1"],
      },
    ]),
  ),
  evidence: [
    {
      id: "line-1",
      text: "SYNTHETIC SAMPLE",
      confidence: 0.9,
      bbox: [
        [10, 10],
        [90, 10],
        [90, 30],
        [10, 30],
      ],
    },
  ],
  image: { width: 100, height: 100 },
  warnings: [{ code: "MISSING_ZIP", message: "ZIP code requires review.", field: "zip_code" }],
  processing: { engine: "paddleocr", model_version: "mocked-test-only", duration_ms: 100 },
  requires_review: true,
  validation: { document_authenticity_verified: false, dmv_record_verified: false },
  review_token: "test-signature-preserved",
};
const png = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1WQAAAAASUVORK5CYII=",
  "base64",
);
async function upload(page: Page) {
  await page
    .getByLabel("Upload driver license front")
    .setInputFiles({ name: "synthetic.png", mimeType: "image/png", buffer: png });
}
async function openWorkspace(page: Page) {
  await page.goto("/");
}
test("simple workspace waits for Analyze after upload and stays responsive", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/ocr", (route) => {
    calls++;
    return route.fulfill({ json: fixture });
  });
  await openWorkspace(page);
  await expect(
    page.getByRole("heading", { name: "ID Document Recognition", exact: true }),
  ).toBeVisible();
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeDisabled();
  await upload(page);
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  await page.waitForTimeout(250);
  expect(calls).toBe(0);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data")).toContainText("00001234");
  expect(calls).toBe(1);
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
    true,
  );
});

test("camera denial offers a real upload recovery path", async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator, "mediaDevices", {
      value: { getUserMedia: () => Promise.reject(new DOMException("Denied", "NotAllowedError")) },
      configurable: true,
    });
  });
  await openWorkspace(page);
  await page.getByRole("button", { name: "Take a photo", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("dialog").getByRole("alert")).toContainText(
    "Camera access was denied",
  );
  await expect(page.getByRole("button", { name: "Capture photo" })).toBeDisabled();
  await page.getByRole("button", { name: "Use upload instead" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("camera captures the full preview frame, closes the stream, and supports retake", async ({
  page,
}) => {
  await page.addInitScript(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 800;
    canvas.height = 500;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#eff4ff";
    context.fillRect(0, 0, 800, 500);
    context.fillStyle = "#234";
    context.font = "32px Arial";
    context.fillText("SYNTHETIC CAMERA TEST", 80, 150);
    const state = window as unknown as { cameraTestStreams: MediaStream[] };
    state.cameraTestStreams = [];
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: async () => {
          const stream = canvas.captureStream(10);
          state.cameraTestStreams.push(stream);
          setInterval(() => {
            context.fillStyle = "#eff4ff";
            context.fillRect(0, 0, 1, 1);
          }, 80);
          return stream;
        },
      },
    });
  });
  await openWorkspace(page);
  await page.getByRole("button", { name: "Take a photo", exact: true }).click();
  await expect(page.getByRole("button", { name: "Capture photo" })).toBeEnabled();
  await page.getByRole("button", { name: "Capture photo" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  expect(
    await page.evaluate(() =>
      (window as unknown as { cameraTestStreams: MediaStream[] }).cameraTestStreams[0]
        .getTracks()
        .every((track) => track.readyState === "ended"),
    ),
  ).toBe(true);
  await expect(page.getByText("camera-capture.jpg", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  expect(
    await page
      .locator(".source-image")
      .evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]),
  ).toEqual([800, 500]);
  await page.getByRole("button", { name: "Rotate", exact: true }).click();
  await expect(page.getByText("rotated-document.png", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Take a photo", exact: true }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Close camera" }).click();
});

test("camera waits for Analyze and captures preview without native still delay", async ({
  page,
}) => {
  let calls = 0;
  await page.route("**/api/ocr", (route) => {
    calls++;
    return route.fulfill({ json: fixture });
  });
  await page.addInitScript(() => {
    const preview = document.createElement("canvas");
    preview.width = 800;
    preview.height = 500;
    const state = window as unknown as {
      cameraTestStream: MediaStream;
      cameraRequestedConstraints: MediaStreamConstraints;
      cameraStillCount: number;
    };
    state.cameraStillCount = 0;
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: async (constraints: MediaStreamConstraints) => {
          state.cameraRequestedConstraints = constraints;
          state.cameraTestStream = preview.captureStream(10);
          const context = preview.getContext("2d")!;
          setInterval(() => {
            context.fillStyle = "#eff4ff";
            context.fillRect(0, 0, 800, 500);
          }, 80);
          return state.cameraTestStream;
        },
      },
    });
    Object.defineProperty(window, "ImageCapture", {
      configurable: true,
      value: class {
        takePhoto() {
          state.cameraStillCount += 1;
          // A stalled still-photo API must not delay capture of the visible frame.
          return new Promise<Blob>(() => {});
        }
      },
    });
  });
  await openWorkspace(page);
  await page.getByRole("button", { name: "Take a photo", exact: true }).click();
  await expect(page.getByRole("button", { name: "Capture photo" })).toBeEnabled();
  await page.getByRole("button", { name: "Capture photo" }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0, { timeout: 2000 });
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  expect(
    await page
      .locator(".source-image")
      .evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]),
  ).toEqual([800, 500]);
  expect(
    await page.evaluate(() => {
      const state = window as unknown as {
        cameraTestStream: MediaStream;
        cameraRequestedConstraints: MediaStreamConstraints;
        cameraStillCount: number;
      };
      return {
        stills: state.cameraStillCount,
        stopped: state.cameraTestStream.getTracks().every((track) => track.readyState === "ended"),
        requested: state.cameraRequestedConstraints.video,
      };
    }),
  ).toMatchObject({
    stills: 0,
    stopped: true,
    requested: { width: { ideal: 1920 }, height: { ideal: 1080 } },
  });
  expect(calls).toBe(0);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data")).toContainText("00001234");
  expect(calls).toBe(1);
});

test("proxy rejects cross-origin POST before reaching backend", async ({ request }) => {
  const response = await request.post("/api/ocr", {
    headers: { Origin: "https://untrusted.example" },
    data: "bad",
  });
  expect(response.status()).toBe(403);
  expect(await response.json()).toMatchObject({ error: { code: "ORIGIN_REJECTED" } });
});

test("real proxy accepts the browser origin on the127.0.0.1 standalone host", async ({ page }) => {
  await openWorkspace(page);
  // No route mock: the browser supplies Origin automatically. Invalid content
  // must reach upload validation rather than fail standalone host comparison.
  const response = await page.evaluate(async () => {
    const reply = await fetch("/api/ocr", {
      method: "POST",
      headers: { "Content-Type": "text/plain" },
      body: "invalid upload",
    });
    return { status: reply.status, body: await reply.json() };
  });
  expect(response.status).toBe(400);
  expect(response.body).toMatchObject({ error: { code: "INVALID_UPLOAD" } });
});

test("proxy ignores forged forwarded hosts and rejects opaque origins", async ({ request }) => {
  for (const origin of ["http://localhost:3000", "https://untrusted.example", "null"]) {
    const response = await request.post("/api/ocr", {
      headers: {
        Origin: origin,
        "X-Forwarded-Host": new URL(origin === "null" ? "http://untrusted.example" : origin).host,
      },
      data: "bad",
    });
    expect(response.status()).toBe(403);
    expect(await response.json()).toMatchObject({ error: { code: "ORIGIN_REJECTED" } });
  }
});
