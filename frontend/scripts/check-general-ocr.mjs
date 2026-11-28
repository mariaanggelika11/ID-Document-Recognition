// Operator-run check through the real browser/proxy/model; authored inputs only.
import assert from "node:assert/strict";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { resolve, dirname } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";

const { values } = parseArgs({
  options: {
    "base-url": { type: "string", default: "http://127.0.0.1:3000" },
    report: { type: "string" },
    screenshot: { type: "string" },
  },
});
assert(values.report && values.screenshot, "Supply --report and --screenshot");
const endpoint = new URL(values["base-url"]);
assert(["127.0.0.1", "localhost", "[::1]"].includes(endpoint.hostname));
const fixtures = resolve("backend/tests/fixtures/robustness");
const manifest = JSON.parse(await readFile(resolve(fixtures, "manifest.json"), "utf8"));
const ids = [
  "new-york-numbered-given-names-rotated",
  "virginia-preserved-full-name-clean",
  "florida-stacked-family-suffix-clean",
];
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
page.setDefaultTimeout(120000);
const errors = [],
  cases = [];
page.on("pageerror", (error) => errors.push(error.message));
try {
  await page.goto(endpoint.href);
  for (const id of ids) {
    const sample = manifest.samples.find((item) => item.id === id);
    assert(sample);
    const pending = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/ocr" && response.request().method() === "POST",
    );
    await page
      .getByLabel("Upload driver license front")
      .setInputFiles(resolve(fixtures, sample.image_path));
    await page.getByRole("button", { name: "Analyze document" }).click();
    const reply = await pending;
    assert.equal(reply.status(), 200);
    const result = await reply.json();
    assert.equal(result.processing.engine, "paddleocr");
    assert(result.processing.alternative_model_version?.includes("en_PP-OCRv5_mobile_rec"));
    assert.equal(result.issuing_jurisdiction.code, sample.expected.issuing_jurisdiction);
    await page.getByRole("button", { name: "Edit details" }).click();
    await page.locator("#field-license_number").waitFor();
    for (const [key, expected] of Object.entries(sample.expected.fields)) {
      assert.equal(result.fields[key].value, expected, `${id} API ${key}`);
      assert.equal(await page.locator(`#field-${key}`).inputValue(), expected, `${id} UI ${key}`);
    }
    for (const key of sample.expected_absent_name_fields) {
      assert.equal(result.fields[key].value, null);
      assert.equal(await page.locator(`#field-${key}`).count(), 0);
    }
    const critical = result.validation.critical_fields.length;
    assert(critical > 0);
    for (const item of result.evidence) {
      assert.equal(item.coordinate_space, "original");
      for (const [x, y] of item.bbox)
        assert(x >= 0 && x <= result.image.width && y >= 0 && y <= result.image.height);
    }
    await page.getByRole("tab", { name: "JSON", exact: true }).click();
    const exported = JSON.parse(
      await page.getByLabel("Structured recognition result").textContent(),
    );
    for (const key of sample.name_fields)
      assert.equal(exported.fields[key].value, sample.expected.fields[key]);
    for (const key of sample.expected_absent_name_fields) assert(!(key in exported.fields));
    assert(!("review_token" in exported) && !("evidence" in exported));
    await page.getByRole("tab", { name: "Extracted text" }).click();
    cases.push({
      id,
      passed: true,
      expected_printed_fields: Object.keys(sample.expected.fields).length,
      name_fields: sample.name_fields,
      critical_values: critical,
      reading_inference_count: result.processing.reading_inference_count,
      duration_ms: result.processing.duration_ms,
      original_coordinate_boxes_checked: result.evidence.length,
    });
    if (id !== ids.at(-1)) await page.getByRole("button", { name: "Remove", exact: true }).click();
  }
  await page.getByRole("button", { name: "Done editing" }).click();
  const dismiss = page.getByRole("button", { name: "Dismiss notification" });
  if (await dismiss.isVisible()) await dismiss.click();
  await page.evaluate(() => {
    document.activeElement?.blur();
    window.scrollTo(0, 0);
  });
  await page.waitForTimeout(150);
  await mkdir(dirname(resolve(values.screenshot)), { recursive: true });
  await page.screenshot({ path: resolve(values.screenshot), fullPage: true });
  assert.equal(errors.length, 0);
  await mkdir(dirname(resolve(values.report)), { recursive: true });
  await writeFile(
    resolve(values.report),
    JSON.stringify(
      {
        status: "passed",
        route_mocks: false,
        pipeline:
          "Browser upload -> Next.js proxy -> real local PaddleOCR -> review fields and compact JSON",
        inputs: "Three authored synthetic fixtures, no real identity documents",
        cases,
        browser_errors: errors,
        limitations: [
          "Browser upload, not physical camera optics",
          "No claim of nationwide or all-photo accuracy",
        ],
      },
      null,
      2,
    ) + "\n",
  );
  console.log(
    JSON.stringify({ status: "passed", cases: cases.length, browser_errors: errors.length }),
  );
} finally {
  await browser.close();
}
