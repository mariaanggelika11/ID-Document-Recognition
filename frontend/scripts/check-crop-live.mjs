// Real browser/model check of a user-confirmed crop, not an automatic-ROI benchmark.
import assert from "node:assert/strict";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";

const { values } = parseArgs({
  options: {
    fixtures: { type: "string", default: "/private/tmp/clearline-small-card-fixtures" },
    "base-url": { type: "string", default: "http://127.0.0.1:3000" },
    report: { type: "string" },
    screenshot: { type: "string" },
  },
});
assert(values.report && values.screenshot);
assert(["127.0.0.1", "localhost", "[::1]"].includes(new URL(values["base-url"]).hostname));
const manifest = JSON.parse(await readFile(resolve(values.fixtures, "manifest.json"), "utf8"));
const sample = manifest.samples.find(
  (item) => item.id === "california-separated-name-labels-resolution_probe",
);
assert(sample?.data_category === "authored_synthetic");
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
page.setDefaultTimeout(120000);
const errors = [];
let requests = 0;
page.on("pageerror", (error) => errors.push(error.message));
page.on("request", (request) => {
  if (new URL(request.url()).pathname === "/api/ocr") requests += 1;
});
const pendingScan = () =>
  page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/ocr" && response.request().method() === "POST",
  );
const checkFields = async (result) => {
  assert.equal(result.processing.engine, "paddleocr");
  await page.getByRole("button", { name: "Edit details" }).click();
  for (const [key, expected] of Object.entries(sample.expected.fields)) {
    assert.equal(result.fields[key].value, expected, key);
    await page.locator(`#field-${key}`).waitFor();
    assert.equal(await page.locator(`#field-${key}`).inputValue(), expected, key);
  }
  await page.getByRole("button", { name: "Done editing" }).click();
};
try {
  await page.goto(values["base-url"]);
  const initialEvent = pendingScan();
  await page
    .getByLabel("Upload driver license front")
    .setInputFiles(resolve(values.fixtures, sample.image_path));
  await page.getByRole("button", { name: "Analyze document" }).click();
  const initialReply = await initialEvent;
  assert.equal(initialReply.status(), 200);
  const initial = await initialReply.json();
  await checkFields(initial);
  await page.getByRole("button", { name: "Adjust crop", exact: true }).click();
  // Test annotations simulate a deliberate user selection. They never enter
  // OCR/extraction or contribute to automatic detection accuracy statistics.
  const xs = sample.card_polygon_original.map((point) => point[0]),
    ys = sample.card_polygon_original.map((point) => point[1]);
  const edges = {
    left: (Math.max(0, Math.min(...xs) - 12) / initial.image.width) * 100,
    right: (Math.min(initial.image.width, Math.max(...xs) + 12) / initial.image.width) * 100,
    top: (Math.max(0, Math.min(...ys) - 12) / initial.image.height) * 100,
    bottom: (Math.min(initial.image.height, Math.max(...ys) + 12) / initial.image.height) * 100,
  };
  for (const [edge, value] of Object.entries(edges))
    await page.getByLabel(`Crop ${edge} percent`).fill(String(value));
  await mkdir(dirname(resolve(values.screenshot)), { recursive: true });
  await page.screenshot({ path: resolve(values.screenshot) });
  const croppedEvent = pendingScan();
  await page.getByRole("button", { name: "Apply crop", exact: true }).click();
  await page.getByRole("button", { name: "Analyze document" }).click();
  const croppedReply = await croppedEvent;
  assert.equal(croppedReply.status(), 200);
  const cropped = await croppedReply.json();
  await checkFields(cropped);
  const expectedWidth =
    Math.round((edges.right * initial.image.width) / 100) -
    Math.round((edges.left * initial.image.width) / 100);
  const expectedHeight =
    Math.round((edges.bottom * initial.image.height) / 100) -
    Math.round((edges.top * initial.image.height) / 100);
  assert.deepEqual(cropped.image, { width: expectedWidth, height: expectedHeight });
  assert.deepEqual(
    await page
      .locator(".source-image")
      .evaluate((image) => [image.naturalWidth, image.naturalHeight]),
    [expectedWidth, expectedHeight],
  );
  assert.equal(requests, 2);
  assert.equal(errors.length, 0);
  await mkdir(dirname(resolve(values.report)), { recursive: true });
  await writeFile(
    resolve(values.report),
    JSON.stringify(
      {
        status: "passed",
        route_mocks: false,
        input: sample.id,
        user_confirmed_crop: true,
        annotation_coordinates_used_only_as_test_user_selection: true,
        automatic_roi_benchmark: false,
        checked_fields_before: Object.keys(sample.expected.fields).length,
        checked_fields_after: Object.keys(sample.expected.fields).length,
        original_image: initial.image,
        cropped_image: cropped.image,
        manual_analysis_requests: requests,
        browser_errors: errors,
      },
      null,
      2,
    ) + "\n",
  );
  console.log(
    JSON.stringify({
      status: "passed",
      fields_checked: Object.keys(sample.expected.fields).length,
      scans: requests,
    }),
  );
} finally {
  await browser.close();
}
