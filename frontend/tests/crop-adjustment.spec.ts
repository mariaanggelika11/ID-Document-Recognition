import { expect, test, type Page } from "@playwright/test";
import type { OcrResult } from "../types/ocr";

// These fixtures test actual browser cropping/lifecycle, not model accuracy.
const fixture: OcrResult = {
  request_id: "crop-ui-contract",
  status: "needs_review",
  document_type: "US_DRIVER_LICENSE",
  document_side: "FRONT",
  issuing_jurisdiction: { code: "CA", name: "California", confidence: null, source: "ocr" },
  fields: Object.fromEntries(
    Object.entries({
      license_number: "SYN-002468",
      given_names: "ALEX MARIA",
      last_name: "VAN EXAMPLE",
      date_of_birth: "1991-03-21",
      expiration_date: "2035-11-09",
    }).map(([key, value]) => [
      key,
      {
        value,
        raw_value: value,
        confidence: null,
        ocr_confidence: 0.95,
        association_confidence: 0.9,
        status: "extracted",
        source: "ocr",
        evidence_ids: key === "given_names" ? ["name-region"] : [],
      },
    ]),
  ),
  evidence: [
    {
      id: "name-region",
      text: "ALEX MARIA",
      confidence: 0.95,
      bbox: [
        [200, 50],
        [500, 50],
        [500, 80],
        [200, 80],
      ],
    },
  ],
  image: { width: 1000, height: 640 },
  warnings: [],
  requires_review: true,
  processing: {
    engine: "contract-fixture",
    model_version: "not-a-model-benchmark",
    duration_ms: 10,
  },
  validation: { document_authenticity_verified: false, dmv_record_verified: false },
  review_token: "unchanged-contract-token",
};

async function uploadImage(page: Page, width = 1000, height = 640) {
  const data = await page.evaluate(
    ({ width, height }) => {
      const canvas = document.createElement("canvas");
      canvas.width = width;
      canvas.height = height;
      const context = canvas.getContext("2d")!;
      context.fillStyle = "#e8eef5";
      context.fillRect(0, 0, width, height);
      context.fillStyle = "#24384e";
      context.fillRect(width * 0.1, height * 0.1, width * 0.6, height * 0.8);
      context.fillStyle = "#fff";
      context.font = "28px Arial";
      context.fillText("SYNTHETIC CROP TEST", width * 0.2, height * 0.3);
      return canvas.toDataURL("image/png").split(",")[1];
    },
    { width, height },
  );
  await page.getByLabel("Upload driver license front").setInputFiles({
    name: "synthetic-crop-source.png",
    mimeType: "image/png",
    buffer: Buffer.from(data, "base64"),
  });
}

test("crop changes pixels but waits for explicit analysis", async ({ page }) => {
  let calls = 0;
  await page.route("**/api/ocr", (route) => {
    calls++;
    return route.fulfill({ json: fixture });
  });
  await page.goto("/");
  await uploadImage(page);
  await page.getByRole("button", { name: "Adjust crop", exact: true }).click();
  await page.getByLabel("Crop left percent").fill("10");
  await page.getByLabel("Crop top percent").fill("10");
  await page.getByLabel("Crop right percent").fill("70");
  await page.getByLabel("Crop bottom percent").fill("90");
  await page.getByRole("button", { name: "Apply crop", exact: true }).click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  expect(
    await page
      .locator(".source-image")
      .evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]),
  ).toEqual([600, 512]);
  expect(calls).toBe(0);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data").first()).toContainText("ALEX MARIA");
  expect(calls).toBe(1);
  await page.getByRole("button", { name: "Adjust crop", exact: true }).click();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  expect(calls).toBe(1);
});
