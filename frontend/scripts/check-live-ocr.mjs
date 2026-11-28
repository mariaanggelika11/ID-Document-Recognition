// Explicit operator-run integration check. Uses real services; never installs route mocks.
import assert from "node:assert/strict";
import { readFile, writeFile, mkdir } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";

const { values } = parseArgs({
  options: {
    source: { type: "string" },
    fixture: { type: "string" },
    manifest: { type: "string" },
    report: { type: "string" },
    screenshot: { type: "string" },
    diagnostics: { type: "boolean", default: false },
    "source-camera-simulation": { type: "boolean", default: false },
    "base-url": { type: "string", default: "http://127.0.0.1:3001" },
  },
});
for (const key of ["source", "fixture", "manifest", "report", "screenshot"])
  assert(values[key], `Missing --${key}`);
const endpoint = new URL(values["base-url"]);
assert(
  ["127.0.0.1", "localhost", "[::1]"].includes(endpoint.hostname),
  "Only local test services are supported",
);
const manifest = JSON.parse(await readFile(resolve(values.manifest), "utf8"));
const authored = manifest.samples.find((sample) => sample.id === "maryland-label-columns");
assert(authored);
// Optional class/restriction/endorsement annotations belong to our authored
// fixture. The supplied photo is checked against the user's primary annotation
// set separately; unread optional attributes must not be invented to match it.
const expectedSource = Object.fromEntries(
  Object.entries(authored.expected.fields).filter(
    ([key]) => !["license_class", "restrictions", "endorsements"].includes(key),
  ),
);
const importantKeys = new Set([
  "license_number",
  "license_class",
  "given_names",
  "first_name",
  "middle_name",
  "last_name",
  "name_suffix",
  "full_name",
  "sex",
  "date_of_birth",
  "issue_date",
  "expiration_date",
  "street_address",
  "address_line_2",
  "city",
  "state",
  "zip_code",
]);
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1100 },
  acceptDownloads: true,
});
page.setDefaultTimeout(120000);
const errors = [];
let requestCount = 0;
page.on("pageerror", (error) => errors.push(error.message));
page.on("request", (request) => {
  if (new URL(request.url()).pathname === "/api/ocr") requestCount += 1;
});
const scanResponse = () =>
  page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/ocr" && response.request().method() === "POST",
    { timeout: 120000 },
  );

try {
  await page.goto(endpoint.href);
  if (values.diagnostics) await page.getByLabel("Include development diagnostics").check();
  assert.equal(await page.getByLabel("Automatically scan new images").count(), 0);
  const responseEvent = scanResponse();
  await page.getByLabel("Upload driver license front").setInputFiles(resolve(values.source));
  await page.getByRole("button", { name: "Analyze document" }).click();
  const sourceReply = await responseEvent;
  assert.equal(sourceReply.status(), 200);
  const sourceResult = await sourceReply.json();
  assert.equal(sourceResult.processing.engine, "paddleocr");
  assert.equal(!!sourceResult.diagnostics?.enabled, values.diagnostics);
  assert.equal(sourceResult.issuing_jurisdiction.code, "MD");
  const sourceChecks = {};
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.locator("#field-license_number").waitFor();
  for (const [key, expected] of Object.entries(expectedSource)) {
    assert.equal(sourceResult.fields[key].value, expected, `Source OCR field ${key}`);
    if (importantKeys.has(key) && expected !== null)
      assert.equal(
        await page.locator(`#field-${key}`).inputValue(),
        expected,
        `Source UI field ${key}`,
      );
    else
      assert.equal(
        await page.locator(`#field-${key}`).count(),
        0,
        `Empty/nonessential UI field ${key} must stay hidden`,
      );
    sourceChecks[key] = { expected, actual: sourceResult.fields[key].value, passed: true };
  }
  assert.equal(sourceResult.fields.first_name.value, null);
  assert.equal(sourceResult.fields.middle_name.value, null);
  assert.equal(await page.getByLabel("Given names (as printed)").inputValue(), "JOHN DOE");
  assert.equal(sourceResult.validation.critical_fields.length, 5);
  await page.getByLabel("Given names (as printed)").focus();
  assert(
    (await page.getByLabel("Selected OCR source evidence").textContent()).includes("JOHN DOE"),
  );
  if (values.diagnostics) {
    await page.getByText("Development OCR diagnostics", { exact: true }).click();
    assert(
      (await page.getByLabel("OCR development diagnostics").textContent()).includes(
        "license_number",
      ),
    );
    await page.getByText("Development OCR diagnostics", { exact: true }).click();
  }

  assert.equal(requestCount, 1, "OCR only starts on Analyze");

  const correction = "JOHN DOE REVIEWED";
  await page.getByLabel("Given names (as printed)").fill(correction);
  const reviewEvent = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/api/review" && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "Save corrections" }).click();
  const reviewedReply = await reviewEvent;
  assert.equal(reviewedReply.status(), 200);
  const reviewed = await reviewedReply.json();
  assert.equal(reviewed.fields.given_names.value, correction);
  assert.equal(reviewed.fields.given_names.raw_value, sourceResult.fields.given_names.raw_value);
  assert.equal(reviewed.fields.given_names.original_value, "JOHN DOE");
  assert.equal(reviewed.fields.given_names.source, "user");
  assert.deepEqual(reviewed.evidence, sourceResult.evidence);
  assert(reviewed.review_token);
  if (values.diagnostics) {
    assert.equal(reviewed.diagnostics.normalization.given_names.normalized_value, correction);
    assert.equal(reviewed.diagnostics.normalization.given_names.source, "user");
    assert.equal(
      reviewed.diagnostics.machine_normalization.given_names.normalized_value,
      "JOHN DOE",
    );
    await page.getByText("Development OCR diagnostics", { exact: true }).click();
    assert(
      (await page.getByLabel("OCR development diagnostics").textContent()).includes(correction),
    );
    await page.getByText("Development OCR diagnostics", { exact: true }).click();
  }
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download JSON" }).click();
  const download = await downloadEvent;
  const exported = JSON.parse(await readFile(await download.path(), "utf8"));
  assert.equal(exported.fields.given_names.value, correction);
  assert.equal(exported.fields.given_names.raw_value, sourceResult.fields.given_names.raw_value);
  assert.equal(Object.keys(exported.fields).length, 11);
  for (const key of ["height", "weight", "restrictions", "first_name", "middle_name"])
    assert(!(key in exported.fields));
  for (const key of ["review_token", "evidence", "diagnostics"]) assert(!(key in exported));
  await page.getByRole("button", { name: "Remove", exact: true }).click();
  assert(await page.getByRole("button", { name: "Analyze document" }).isDisabled());

  // Persist only our authored fixture, never the portrait-bearing source image.
  const authoredResponseEvent = scanResponse();
  await page.getByLabel("Upload driver license front").setInputFiles(resolve(values.fixture));
  await page.getByRole("button", { name: "Analyze document" }).click();
  const authoredReply = await authoredResponseEvent;
  assert.equal(authoredReply.status(), 200);
  const authoredResult = await authoredReply.json();
  for (const [key, expected] of Object.entries(authored.expected.fields))
    assert.equal(authoredResult.fields[key].value, expected, `Authored fixture ${key}`);
  await page.getByText("maryland-label-columns.png", { exact: true }).waitFor();
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Given names (as printed)").waitFor();
  assert.equal(await page.getByLabel("Given names (as printed)").inputValue(), "JOHN DOE");
  const dismissNotice = page.getByRole("button", { name: "Dismiss notification" });
  if (await dismissNotice.isVisible()) await dismissNotice.click();
  await page.evaluate(() => {
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    window.scrollTo(0, 0);
    const fields = document.querySelector(".field-groups");
    if (fields) fields.scrollTop = 0;
  });
  await page.waitForTimeout(150);
  await mkdir(dirname(resolve(values.screenshot)), { recursive: true });
  await page.screenshot({ path: resolve(values.screenshot), fullPage: true });
  assert.equal(errors.length, 0);
  const report = {
    test_date: new Intl.DateTimeFormat("en-CA", {
      timeZone: "Asia/Jakarta",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
    }).format(new Date()),
    status: "passed",
    route_mocks: false,
    original_source_image_copied: false,
    screenshot_uses_authored_synthetic_fixture: true,
    source_input_kind: values["source-camera-simulation"]
      ? "simulated_camera_scene_from_supplied_example"
      : "supplied_example",
    exact_reported_camera_capture_tested: false,
    pipeline:
      "Browser manual Analyze -> Next.js proxy -> FastAPI -> real PaddleOCR CPU -> structured fields",
    model_version: sourceResult.processing.model_version,
    source_duration_ms: sourceResult.processing.duration_ms,
    source_ocr_regions: sourceResult.evidence.length,
    source_populated_fields: Object.values(sourceResult.fields).filter(
      (field) => field.value !== null,
    ).length,
    compact_exported_fields: Object.keys(exported.fields).length,
    source_annotated_field_checks: sourceChecks,
    critical_values_present: 5,
    unsplit_given_names_preserved: true,
    diagnostics_explicitly_requested: values.diagnostics,
    analysis_requires_explicit_click: true,
    user_correction_and_original_evidence_preserved: true,
    downloaded_json_verified: true,
    reset_verified: true,
    diagnostics_review_value_refreshed_and_machine_original_preserved: values.diagnostics
      ? true
      : null,
    authored_fixture_annotations_checked: Object.keys(authored.expected.fields).length,
    browser_errors: errors,
    limitations: [
      values["source-camera-simulation"]
        ? "Controlled camera simulation plus one authored fixture; the exact reported camera JPEG was unavailable."
        : "Original sample plus one authored synthetic fixture; no real-state design benchmark or nationwide accuracy claim.",
      "Physical camera was not exercised by this upload flow.",
    ],
  };
  await mkdir(dirname(resolve(values.report)), { recursive: true });
  await writeFile(resolve(values.report), JSON.stringify(report, null, 2) + "\n");
  console.log(
    JSON.stringify({
      status: report.status,
      source_fields_checked: Object.keys(sourceChecks).length,
      source_ocr_regions: report.source_ocr_regions,
      source_populated_fields: report.source_populated_fields,
      authored_annotations: report.authored_fixture_annotations_checked,
      request_count: requestCount,
      browser_errors: errors.length,
    }),
  );
} finally {
  await browser.close();
}
