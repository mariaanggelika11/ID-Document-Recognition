// Explicit local integration check; no remote inference or route mocks.
import assert from "node:assert/strict";
import { mkdir, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";

const { values } = parseArgs({
  options: {
    source: { type: "string" },
    report: { type: "string" },
    screenshot: { type: "string" },
    "base-url": { type: "string", default: "http://127.0.0.1:3000" },
  },
});
assert(values.source, "Pass --source with an operator-selected local test photo");
const endpoint = new URL(values["base-url"]);
assert(["127.0.0.1", "localhost", "[::1]"].includes(endpoint.hostname));
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1200 },
  acceptDownloads: true,
});
page.setDefaultTimeout(120000);
const errors = [];
let analyses = 0;
page.on("pageerror", (error) => errors.push(error.message));
page.on("request", (request) => {
  if (new URL(request.url()).pathname === "/api/ocr") analyses++;
});
const reply = () =>
  page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/ocr" && response.request().method() === "POST",
  );
try {
  await page.goto(endpoint.href);
  await page.getByLabel("Upload driver license front").setInputFiles(resolve(values.source));
  await page.getByRole("button", { name: "Analyze document" }).waitFor({ state: "visible" });
  assert.equal(analyses, 0);
  const responseEvent = reply();
  await page.getByRole("button", { name: "Analyze document" }).click();
  const response = await responseEvent;
  assert.equal(response.status(), 200);
  const result = await response.json();
  assert.equal(result.processing.engine, "paddleocr");
  assert.deepEqual(
    result.extracted_images.map((item) => item.kind),
    ["document", "ghost_portrait", "portrait", "signature"],
  );
  await page.getByRole("tab", { name: "Extracted image", exact: true }).click();
  const rows = [];
  for (const item of result.extracted_images) {
    const element = page.locator(`.image-${item.kind} img`);
    await element.waitFor();
    assert.equal(await element.getAttribute("src"), item.data_url);
    const dimensions = await element.evaluate(async (image) => {
      await image.decode();
      const bounds = image.getBoundingClientRect();
      return {
        width: image.naturalWidth,
        height: image.naturalHeight,
        rendered_ratio: bounds.width / bounds.height,
      };
    });
    assert.equal(dimensions.width, item.width);
    assert.equal(dimensions.height, item.height);
    assert(Math.abs(dimensions.rendered_ratio - item.width / item.height) < 0.02);
    assert(
      item.bbox.every(
        ([x, y]) =>
          Number.isFinite(x) &&
          Number.isFinite(y) &&
          x >= 0 &&
          x < result.image.width &&
          y >= 0 &&
          y < result.image.height,
      ),
    );
    rows.push({
      kind: item.kind,
      width: item.width,
      height: item.height,
      method: item.method,
      requires_review: item.requires_review,
      decoded: true,
    });
  }
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Signature image" }).click();
  const download = await downloadEvent;
  assert.equal(download.suggestedFilename(), "signature.jpg");
  const stream = await download.createReadStream();
  const chunks = [];
  for await (const chunk of stream) chunks.push(chunk);
  assert.deepEqual(
    Buffer.concat(chunks),
    Buffer.from(
      result.extracted_images.find((item) => item.kind === "signature").data_url.split(",")[1],
      "base64",
    ),
  );
  await download.delete();
  if (values.screenshot)
    await page.screenshot({ path: resolve(values.screenshot), fullPage: true });
  await page.setViewportSize({ width: 390, height: 844 });
  if (values.screenshot)
    await page.screenshot({
      path: resolve(values.screenshot).replace(/\.png$/, "-mobile.png"),
      fullPage: true,
    });
  assert(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    "Mobile layout must fit without horizontal overflow",
  );
  await page.setViewportSize({ width: 1440, height: 1200 });
  await page.getByRole("tab", { name: "Extracted text", exact: true }).click();
  await page.getByRole("button", { name: "Edit details" }).click();
  const nameKey = ["given_names", "first_name", "full_name"].find(
    (key) => result.fields[key]?.value,
  );
  assert(nameKey);
  await page.locator(`#field-${nameKey}`).fill(result.fields[nameKey].value + " REVIEWED");
  const reviewEvent = page.waitForResponse(
    (response) => new URL(response.url()).pathname === "/api/review",
  );
  await page.getByRole("button", { name: "Save corrections" }).click();
  const reviewResponse = await reviewEvent;
  assert.equal(reviewResponse.status(), 200);
  assert.deepEqual((await reviewResponse.json()).extracted_images, result.extracted_images);
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const exported = JSON.parse(await page.getByLabel("Structured recognition result").textContent());
  assert.equal(exported.extracted_images, undefined);
  assert(!JSON.stringify(exported).includes("base64"));
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  assert.equal(await page.locator(".extracted-image-row").count(), 0);
  await page
    .getByLabel("Upload driver license front")
    .setInputFiles(
      resolve("backend/tests/fixtures/robustness/virginia-preserved-full-name-clean.png"),
    );
  assert.equal(analyses, 1);
  const fixtureEvent = reply();
  await page.getByRole("button", { name: "Analyze document" }).click();
  const fixtureResponse = await fixtureEvent;
  assert.equal(fixtureResponse.status(), 200);
  const fixture = await fixtureResponse.json();
  assert.deepEqual(
    fixture.extracted_images.map((item) => item.kind),
    ["document"],
  );
  await page.getByRole("tab", { name: "Extracted image", exact: true }).click();
  assert.equal(await page.locator(".extracted-image-row").count(), 1);
  assert.equal(errors.length, 0);
  const report = {
    status: "passed",
    route_mocks: false,
    engine: result.processing.engine,
    detected_crops: rows,
    signature_download_bytes_verified: true,
    signed_review_preserves_crops: true,
    compact_json_excludes_image_bytes: true,
    replacement_clears_crops: true,
    absent_parts_omitted: true,
    manual_analysis_requests: analyses,
    mobile_horizontal_overflow: false,
    browser_errors: errors,
    limitations: [
      "One operator-selected sample plus one authored no-portrait fixture; not a general detection accuracy benchmark",
      "Ghost portrait and signature are candidates requiring visual review",
    ],
    source_images_saved_to_repository: false,
  };
  if (values.report) {
    await mkdir(dirname(resolve(values.report)), { recursive: true });
    await writeFile(resolve(values.report), JSON.stringify(report, null, 2) + "\n");
  }
  console.log(JSON.stringify(report, null, 2));
} finally {
  await browser.close();
}
