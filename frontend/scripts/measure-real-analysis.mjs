// Real browser -> proxy -> OCR timing and review/crop checks. No route/fetch mocks.
// Run from frontend: node scripts/measure-real-analysis.mjs --fixtures ../backend/tests/fixtures/robustness --report /tmp/browser-ocr.json
// --cold-start-confirmed is valid only after the operator starts an unloaded service.
// Generic --image PATH inputs do not record identity values unless --record-values is explicit.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFile, mkdir, writeFile } from "node:fs/promises";
import { dirname, extname, join, resolve } from "node:path";
import { parseArgs } from "node:util";
import { chromium } from "@playwright/test";
import { presentDocumentScope } from "../lib/result-presentation.ts";

const { values } = parseArgs({
  options: {
    image: { type: "string", multiple: true },
    fixtures: { type: "string" },
    dataset: { type: "string" },
    report: { type: "string" },
    runs: { type: "string", default: "2" },
    "cold-start-confirmed": { type: "boolean", default: false },
    "record-values": { type: "boolean", default: false },
    "base-url": { type: "string", default: "http://127.0.0.1:3000" },
  },
});
assert(
  (values.image?.length || values.fixtures || values.dataset) && values.report,
  "Supply --fixtures DIR, --dataset authored-registry.json, or --image PATH, plus --report PATH",
);
const runs = Number(values.runs);
assert(Number.isInteger(runs) && runs >= 1 && runs <= 20, "--runs must be an integer from 1 to 20");
const base = new URL(values["base-url"]);
assert(["127.0.0.1", "localhost", "[::1]"].includes(base.hostname), "Use a local test service");
const cohort = [
  "california-separated-name-labels-clean",
  "virginia-preserved-full-name-clean",
  "new-york-numbered-given-names-rotated",
  "florida-stacked-family-suffix-camera_light",
];
const inputs = [];
if (values.fixtures) {
  const manifestPath =
    extname(values.fixtures) === ".json"
      ? resolve(values.fixtures)
      : resolve(values.fixtures, "manifest.json");
  const manifest = JSON.parse(await readFile(manifestPath, "utf8"));
  for (const id of cohort) {
    const sample = manifest.samples.find((item) => item.id === id);
    assert(sample?.data_category === "authored_synthetic", `Missing authored cohort fixture ${id}`);
    inputs.push({
      id,
      path: join(dirname(manifestPath), sample.image_path),
      expected: sample.expected,
      condition: sample.condition,
      recordValues: true,
    });
  }
}
if (values.dataset) {
  const manifestPath = resolve(values.dataset),
    manifest = JSON.parse(await readFile(manifestPath, "utf8"));
  for (const sample of manifest.samples) {
    assert(
      sample.source_kind === "synthetic" && sample.annotation?.status === "authored",
      "Dataset scoring in this CLI is restricted to explicitly authored synthetic probes",
    );
    inputs.push({
      id: sample.id,
      path: resolve(dirname(manifestPath), sample.image_path),
      expected: sample.expected,
      condition: sample.conditions.join("/"),
      recordValues: true,
    });
  }
}
for (const [index, path] of (values.image || []).entries())
  inputs.push({
    id: `operator-input-${index + 1}`,
    path: resolve(path),
    condition: "operator_supplied",
    recordValues: values["record-values"],
  });
for (const input of inputs)
  input.sha256 = createHash("sha256")
    .update(await readFile(input.path))
    .digest("hex");
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE || undefined,
});
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
page.setDefaultTimeout(20_000);
const samples = [];
let browserErrorCount = 0;
page.on("pageerror", () => {
  browserErrorCount++;
});

async function verifyRenderedResult(result, input) {
  await page.getByRole("tab", { name: "Extracted text", exact: true }).click();
  const readonlyAdditional = page.locator("details.simple-additional");
  if (await readonlyAdditional.count()) {
    await readonlyAdditional.locator("summary").click();
    await readonlyAdditional
      .getByRole("checkbox", { name: "Include these details in JSON" })
      .check();
  }
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const json = JSON.parse(await page.getByLabel("Structured recognition result").textContent());
  assert(
    !("review_token" in json) && !("evidence" in json),
    "Compact JSON must omit signing token and OCR evidence",
  );
  await page.getByRole("tab", { name: "Extracted text", exact: true }).click();
  const issuerChecks = {
    api_matches_annotation:
      !input.expected || result.issuing_jurisdiction.code === input.expected.issuing_jurisdiction,
    json_matches_api:
      (json.issuing_jurisdiction?.code ?? null) === result.issuing_jurisdiction.code,
    heading_matches_api:
      (await page.locator(".simple-result-heading strong").textContent()) ===
      presentDocumentScope(result).heading,
  };
  const documentTypeMatches =
    (!input.expected || result.document_type === input.expected.document_type) &&
    json.document_type === result.document_type;
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  const editorAdditional = page.locator("details.additional-read-details");
  if (await editorAdditional.count()) {
    await editorAdditional.locator("summary").click();
    await editorAdditional.locator(".result-field input").first().waitFor();
  }
  const rendered = await page
    .locator(".result-field input")
    .evaluateAll((elements) =>
      Object.fromEntries(elements.map((element) => [element.name, element.value])),
    );
  const propagation = Object.fromEntries(
    Object.entries(result.fields).map(([key, field]) => [
      key,
      {
        ui_matches_api: (rendered[key] || null) === (field.value ?? null),
        json_matches_api: (json.fields[key]?.value ?? null) === (field.value ?? null),
      },
    ]),
  );
  const annotatedFields = Object.entries(input.expected?.fields || {}).filter(
    ([key]) =>
      !input.expected?.field_visibility ||
      ["readable", "not_printed"].includes(input.expected.field_visibility[key]),
  );
  const matches = Object.fromEntries(
    annotatedFields.map(([key, expected]) => {
      const actual = result.fields[key]?.value ?? null,
        uiValue = rendered[key] || null,
        jsonValue = json.fields[key]?.value ?? null;
      return [
        key,
        {
          api: actual === expected,
          ui: uiValue === expected,
          json: jsonValue === expected,
          ui_matches_api: uiValue === actual,
          json_matches_api: jsonValue === actual,
        },
      ];
    }),
  );
  const cropChecks = [];
  await page.getByRole("tab", { name: "Extracted image", exact: true }).click();
  const inlineCrops = (result.extracted_images || []).filter((image) =>
    /^data:image\/jpeg;base64,[A-Za-z0-9+/=]+$/.test(image.data_url),
  );
  assert.equal(await page.locator(".extracted-image-row").count(), inlineCrops.length);
  for (const crop of inlineCrops) {
    const image = page.locator(`.image-${crop.kind} img`);
    await image.waitFor();
    await image.evaluate((element) => element.decode());
    const pixels = await image.evaluate((element) => [element.naturalWidth, element.naturalHeight]);
    assert.deepEqual(
      pixels,
      [crop.width, crop.height],
      "Crop pixels and response dimensions must agree",
    );
    assert.equal(crop.coordinate_space, "original");
    assert(
      crop.bbox.every(
        ([x, y]) =>
          x >= -1 && x <= result.image.width + 1 && y >= -1 && y <= result.image.height + 1,
      ),
    );
    cropChecks.push({
      kind: crop.kind,
      width: crop.width,
      height: crop.height,
      pixel_dimensions_match: true,
      original_coordinates: true,
      requires_review: crop.requires_review,
    });
  }
  await page.getByRole("tab", { name: "Extracted text", exact: true }).click();
  const correctionKey = ["given_names", "first_name", "full_name", "last_name"].find(
    (key) => rendered[key],
  );
  let correction = { exercised: false };
  if (correctionKey) {
    const correctedValue = "AUDIT REVIEWED NAME";
    const field = page.locator(`#field-${correctionKey}`);
    await field.fill(correctedValue);
    const pending = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname === "/api/review" &&
        response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "Save corrections", exact: true }).click();
    const response = await pending;
    assert.equal(response.status(), 200, "Real signed correction must be accepted");
    const reviewed = await response.json();
    await page.waitForFunction(
      ({ key, value }) => document.querySelector(`#field-${key}`)?.value === value,
      { key: correctionKey, value: correctedValue },
    );
    assert.equal(reviewed.fields[correctionKey].value, correctedValue);
    assert.equal(reviewed.fields[correctionKey].source, "user");
    assert.equal(reviewed.fields[correctionKey].raw_value, result.fields[correctionKey].raw_value);
    assert.equal(reviewed.fields[correctionKey].original_value, result.fields[correctionKey].value);
    assert.deepEqual(reviewed.evidence, result.evidence);
    assert.equal(typeof reviewed.review_token, "string");
    await page.getByRole("tab", { name: "JSON", exact: true }).click();
    const reviewedJson = JSON.parse(
      await page.getByLabel("Structured recognition result").textContent(),
    );
    assert.equal(reviewedJson.fields[correctionKey].value, correctedValue);
    assert(!("review_token" in reviewedJson) && !("evidence" in reviewedJson));
    correction = {
      exercised: true,
      field: correctionKey,
      accepted_by_real_backend: true,
      source_user: true,
      original_value_preserved: true,
      raw_value_preserved: true,
      evidence_preserved: true,
      new_review_token_present: true,
      compact_json_verified: true,
    };
  }
  return {
    matches,
    issuer_checks: issuerChecks,
    document_type_matches: documentTypeMatches,
    all_response_values_match:
      Object.values(propagation).every((match) => match.ui_matches_api && match.json_matches_api) &&
      issuerChecks.json_matches_api &&
      issuerChecks.heading_matches_api,
    propagation_checks: propagation,
    annotation_scored: Boolean(input.expected),
    all_annotations_match: input.expected
      ? Object.values(matches).every((match) => match.api && match.ui && match.json) &&
        Object.values(issuerChecks).every(Boolean) &&
        documentTypeMatches
      : null,
    crops: cropChecks,
    correction,
    ...(input.recordValues
      ? {
          api_fields: Object.fromEntries(
            Object.entries(result.fields).map(([key, field]) => [
              key,
              {
                value: field.value,
                raw_value: field.raw_value,
                status: field.status,
                source: field.source,
              },
            ]),
          ),
          rendered_values: rendered,
          compact_json: json,
        }
      : {}),
  };
}

async function measure(input, phase, run) {
  const sample = {
    input_id: input.id,
    image_sha256: input.sha256,
    condition: input.condition,
    phase,
    run,
  };
  await page.getByLabel("Upload driver license front").setInputFiles(input.path);
  const button = page.getByRole("button", { name: "Analyze document", exact: true });
  try {
    await page.waitForFunction(() => !document.querySelector(".simple-analyze .button")?.disabled);
  } catch {
    return { ...sample, outcome: "input_not_ready", button_to_visible_ms: null };
  }
  let apiResult, apiStatus, apiTask;
  const onResponse = (response) => {
    if (new URL(response.url()).pathname !== "/api/ocr" || response.request().method() !== "POST")
      return;
    apiStatus = response.status();
    apiTask = response
      .json()
      .then((body) => {
        apiResult = body;
      })
      .catch(() => {});
  };
  page.on("response", onResponse);
  // Start at the actual click event; finish after result/error DOM reaches its
  // next render frame. This includes upload, proxy, model and React work.
  await page.evaluate(() => {
    window.__analysisTiming = { started: null, elapsed: null, outcome: null };
    document.querySelector(".simple-analyze .button").addEventListener(
      "click",
      () => {
        const probe = window.__analysisTiming;
        probe.started = performance.now();
        const observer = new MutationObserver(() => {
          const result = document.querySelector(".simple-result-content"),
            error = document.querySelector(".page-alert");
          if (!result && !error) return;
          observer.disconnect();
          requestAnimationFrame(() => {
            probe.elapsed = performance.now() - probe.started;
            probe.outcome = result ? "result_visible" : "error_visible";
          });
        });
        observer.observe(document.querySelector(".simple-main"), {
          subtree: true,
          childList: true,
          characterData: true,
        });
        window.__analysisTimingObserver = observer;
      },
      { once: true, capture: true },
    );
  });
  await button.click();
  try {
    await page.waitForFunction(() => window.__analysisTiming.elapsed !== null);
  } catch {
    /* Record, never omit, failed runs. */
  }
  const observed = await page.evaluate(() => {
    window.__analysisTimingObserver?.disconnect();
    return {
      ...window.__analysisTiming,
      visible_rows: document.querySelectorAll(".simple-data>div").length,
    };
  });
  page.off("response", onResponse);
  await apiTask;
  Object.assign(sample, {
    button_to_visible_ms: observed.elapsed === null ? null : Math.round(observed.elapsed),
    outcome: observed.outcome || "no_result_within20s",
    visible_rows: observed.visible_rows,
    api_status: apiStatus ?? null,
    api_duration_ms: apiResult?.processing?.duration_ms ?? null,
    pipeline_revision: apiResult?.processing?.pipeline_revision ?? null,
    stage_timings_ms: apiResult?.processing?.stage_timings_ms ?? null,
    inference_count: apiResult?.processing?.reading_inference_count ?? null,
    execution_mode: apiResult?.processing?.execution_mode ?? null,
    model_phase: apiResult?.processing?.execution_phase ?? null,
    worker_generation: apiResult?.processing?.worker_generation ?? null,
    model_load_ms: apiResult?.processing?.model_load_ms ?? null,
    requires_review: apiResult?.requires_review ?? null,
  });
  sample.error_code = apiResult?.error?.code ?? null;
  if (sample.outcome === "result_visible" && apiStatus === 200) {
    try {
      sample.verification = await verifyRenderedResult(apiResult, input);
    } catch (error) {
      sample.verification_error = input.recordValues
        ? error.message
        : "Review, crop or result verification failed";
    }
  }
  return sample;
}

try {
  await page.goto(base.href);
  samples.push(
    await measure(inputs[0], values["cold-start-confirmed"] ? "cold" : "first_observed", 1),
  );
  for (let run = 1; run <= runs; run++)
    for (const input of inputs) samples.push(await measure(input, "warm", run));
} finally {
  await browser.close();
}
function stats(selected) {
  const completed = selected.filter(
    (sample) => sample.outcome === "result_visible" && sample.api_status === 200,
  );
  const durations = completed.map((sample) => sample.button_to_visible_ms).sort((a, b) => a - b);
  const percentile = (fraction) => {
    if (!durations.length) return null;
    const index = (durations.length - 1) * fraction,
      lower = Math.floor(index),
      upper = Math.ceil(index);
    return Math.round(durations[lower] + (durations[upper] - durations[lower]) * (index - lower));
  };
  return {
    total: selected.length,
    completed_results: completed.length,
    failed_or_timed_out: selected.length - completed.length,
    annotation_scored_results: completed.filter((sample) => sample.verification?.annotation_scored)
      .length,
    annotation_unscored_results: completed.filter(
      (sample) => sample.verification?.annotation_scored === false,
    ).length,
    verification_failures: completed.filter(
      (sample) =>
        sample.verification_error ||
        (sample.verification?.annotation_scored && !sample.verification.all_annotations_match),
    ).length,
    response_propagation_failures: completed.filter(
      (sample) => sample.verification_error || !sample.verification?.all_response_values_match,
    ).length,
    completed_over10s: durations.filter((duration) => duration > 10_000).length,
    p50_ms: percentile(0.5),
    p95_ms: percentile(0.95),
    p99_ms: percentile(0.99),
    max_ms: durations.at(-1) ?? null,
  };
}
const groups = Object.fromEntries(
  [...new Set(samples.map((sample) => `${sample.phase}/${sample.condition}`))].map((group) => [
    group,
    stats(samples.filter((sample) => `${sample.phase}/${sample.condition}` === group)),
  ]),
);
const report = {
  generated_at: new Date().toISOString(),
  route_mocks: false,
  measurement: "Actual Analyze click event to result/error DOM at next render frame",
  percentile_method: "linear interpolation at (n-1)*q",
  source_images_copied: false,
  identity_values_recorded_for: inputs
    .filter((input) => input.recordValues)
    .map((input) => input.id),
  physical_camera_tested: false,
  cold_start_confirmed_by_operator: values["cold-start-confirmed"],
  samples,
  summary: stats(samples),
  by_phase_condition: groups,
  browser_errors: browserErrorCount,
  limitations: [
    "Only supplied inputs; authored layouts do not establish real-state or population accuracy",
    "Initial sample is cold only when operator confirms fresh unloaded service",
    "Completed latency statistics exclude failures, counted separately",
    "Review/crop verification occurs after the timed recognition result",
  ],
};
await mkdir(dirname(resolve(values.report)), { recursive: true });
await writeFile(resolve(values.report), JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify({ ...report.summary, browser_errors: browserErrorCount }));
if (report.summary.failed_or_timed_out || report.summary.verification_failures || browserErrorCount)
  process.exitCode = 1;
