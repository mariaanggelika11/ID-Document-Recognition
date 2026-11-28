import { expect, test } from "@playwright/test";
import type { ExtractedImage, OcrResult } from "../types/ocr";

// Authored color panels prove UI mapping and downloads, not detection accuracy.
test("extracted image rows preserve proportions, download pixels and clear on replacement", async ({
  page,
}) => {
  await page.goto("/");
  const samples = (await page.evaluate(() => {
    return [
      { kind: "signature", width: 360, height: 100, color: "#f3d3c5" },
      { kind: "portrait", width: 180, height: 260, color: "#d3dbe9" },
      { kind: "document", width: 800, height: 500, color: "#e8ecdf" },
      { kind: "ghost_portrait", width: 90, height: 120, color: "#e2d3e9" },
    ].map((item) => {
      const canvas = document.createElement("canvas");
      canvas.width = item.width;
      canvas.height = item.height;
      const context = canvas.getContext("2d")!;
      context.fillStyle = item.color;
      context.fillRect(0, 0, item.width, item.height);
      context.fillStyle = "#333";
      context.font = "14px Arial";
      context.fillText("SYNTHETIC TEST", 10, 30);
      return {
        kind: item.kind,
        label: item.kind,
        width: item.width,
        height: item.height,
        data_url: canvas.toDataURL("image/jpeg"),
        bbox: [
          [0, 0],
          [item.width, 0],
          [item.width, item.height],
          [0, item.height],
        ],
        coordinate_space: "original",
        method: "mocked-contract",
        requires_review: true,
      };
    });
  })) as ExtractedImage[];
  const result: OcrResult = {
    request_id: "synthetic-image-contract",
    status: "needs_review",
    document_type: "US_DRIVER_LICENSE",
    document_side: "FRONT",
    issuing_jurisdiction: { code: null, name: null, confidence: null },
    fields: {},
    evidence: [],
    extracted_images: samples,
    image: { width: 800, height: 500 },
    warnings: [],
    requires_review: true,
    processing: { engine: "mocked-contract", model_version: null, duration_ms: 10 },
    validation: { document_authenticity_verified: false, dmv_record_verified: false },
  };
  let analyses = 0;
  await page.route("**/api/ocr", (route) => {
    analyses++;
    return route.fulfill({ json: result });
  });
  const documentSample = samples.find((item) => item.kind === "document")!;
  const upload = {
    name: "59e6771c-5955-453e-80a8-c9f8cef8288d-synthetic-contract-long-filename.jpg",
    mimeType: "image/jpeg",
    buffer: Buffer.from(documentSample.data_url.split(",")[1], "base64"),
  };
  await page.getByLabel("Upload driver license front").setInputFiles(upload);
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  expect(analyses).toBe(0);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await page.getByRole("tab", { name: "Extracted image", exact: true }).click();
  const rows = page.locator(".extracted-image-row");
  await expect(rows).toHaveCount(4);
  expect(await rows.locator("figcaption span").allTextContents()).toEqual([
    "Document",
    "Ghost portrait",
    "Portrait",
    "Signature",
  ]);
  for (const item of samples) {
    const image = page.locator(`.image-${item.kind} img`);
    expect(await image.getAttribute("src")).toBe(item.data_url);
    const ratio = await image.evaluate(
      (element: HTMLImageElement) =>
        element.getBoundingClientRect().width / element.getBoundingClientRect().height,
    );
    expect(ratio).toBeCloseTo(item.width / item.height, 2);
  }
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Signature image" }).click();
  const download = await downloadEvent;
  expect(download.suggestedFilename()).toBe("signature.jpg");
  const stream = await download.createReadStream();
  const chunks = [];
  for await (const chunk of stream!) chunks.push(chunk);
  expect(Buffer.concat(chunks)).toEqual(Buffer.from(samples[0].data_url.split(",")[1], "base64"));
  await page.setViewportSize({ width: 390, height: 844 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  await expect(page.getByAltText("Extracted portrait")).toBeVisible();
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  await expect(rows).toHaveCount(0);
  await page.getByLabel("Upload driver license front").setInputFiles(upload);
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  expect(analyses).toBe(1);
  await expect(rows).toHaveCount(0);
});

test("absent crops and remote URLs do not create portrait or signature placeholders", async ({
  page,
}) => {
  let remoteRequests = 0;
  page.on("request", (request) => {
    if (request.url().includes("external.example")) remoteRequests++;
  });
  await page.route("**/api/ocr", (route) =>
    route.fulfill({
      json: {
        request_id: "absent-crops",
        status: "needs_review",
        document_type: "US_DRIVER_LICENSE",
        document_side: "FRONT",
        fields: {},
        evidence: [],
        image: { width: 900, height: 600 },
        requires_review: true,
        issuing_jurisdiction: { code: null, name: null, confidence: null },
        warnings: [],
        processing: { engine: "mocked-contract", model_version: null, duration_ms: 10 },
        validation: { document_authenticity_verified: false, dmv_record_verified: false },
        extracted_images: [
          {
            kind: "portrait",
            label: "Portrait",
            data_url: "https://external.example/portrait.jpg",
            width: 100,
            height: 100,
            bbox: [
              [0, 0],
              [100, 0],
              [100, 100],
              [0, 100],
            ],
            coordinate_space: "original",
            method: "mocked-contract",
            requires_review: true,
          },
        ],
      },
    }),
  );
  await page.goto("/");
  await page
    .getByLabel("Upload driver license front")
    .setInputFiles("../backend/tests/fixtures/ocr-regression/texas-inline-rows.png");
  await page.getByRole("button", { name: "Analyze document" }).click();
  await page.getByRole("tab", { name: "Extracted image", exact: true }).click();
  await expect(page.getByText("No extracted images available.", { exact: true })).toBeVisible();
  await expect(page.locator(".extracted-image-row")).toHaveCount(0);
  expect(remoteRequests).toBe(0);
});
