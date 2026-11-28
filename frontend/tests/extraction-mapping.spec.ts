import { expect, test, type Page } from "@playwright/test";
import type { OcrResult } from "../types/ocr";

// Contract fixtures only: these tests prove UI mapping/lifecycle, not OCR accuracy.
const printedValues: Record<string, string> = {
  license_number: "MD-12345678901",
  given_names: "JOHN DOE",
  last_name: "SAMPLE",
  date_of_birth: "1990-05-25",
  issue_date: "2025-10-01",
  expiration_date: "2033-10-01",
  sex: "M",
  height: "5'10\"",
  weight: "180",
  street_address: "123 LONG EXAMPLE NAME ST 1000",
  city: "ANYTOWN",
  state: "MD",
  zip_code: "20650",
  restrictions: "T",
};
const rawDates: Record<string, string> = {
  date_of_birth: "05/25/1990",
  issue_date: "10/01/2025",
  expiration_date: "10/01/2033",
};
const keys = [
  ...Object.keys(printedValues),
  "first_name",
  "middle_name",
  "license_class",
  "full_name",
  "name_suffix",
  "address_line_2",
  "endorsements",
];
const fixture: OcrResult = {
  request_id: "synthetic-maryland-contract",
  status: "needs_review",
  document_type: "US_DRIVER_LICENSE",
  document_side: "FRONT",
  issuing_jurisdiction: { code: "MD", name: "Maryland", confidence: 0.9, source: "ocr" },
  fields: Object.fromEntries(
    keys.map((key) => [
      key,
      {
        value: printedValues[key] || null,
        raw_value: rawDates[key] || printedValues[key] || null,
        status: printedValues[key] ? "extracted" : "missing",
        source: "ocr",
        confidence: null,
        ocr_confidence: 0.96,
        association_confidence: 0.9,
        evidence_ids: printedValues[key] ? [key] : [],
        normalization: rawDates[key]
          ? { status: "normalized", date_order: "MDY", context_source: "US_DRIVER_LICENSE" }
          : {},
      },
    ]),
  ),
  evidence: Object.entries(printedValues).map(([key, value], index) => ({
    id: key,
    text: rawDates[key] || value,
    confidence: 0.96,
    bbox: [
      [400, 60 + index * 30],
      [800, 60 + index * 30],
      [800, 82 + index * 30],
      [400, 82 + index * 30],
    ],
  })),
  image: { width: 1000, height: 640 },
  warnings: [
    {
      code: "UNVALIDATED_LAYOUT",
      message: "This synthetic layout has no authorized real-state benchmark.",
    },
  ],
  requires_review: true,
  processing: { engine: "paddleocr", model_version: "mocked-contract-only", duration_ms: 100 },
  validation: {
    document_authenticity_verified: false,
    dmv_record_verified: false,
    critical_fields: [
      "license_number",
      "given_names",
      "last_name",
      "date_of_birth",
      "expiration_date",
    ],
  },
  review_token: "contract-token-unchanged",
  diagnostics: null,
};

async function uploadSynthetic(page: Page, marker = "SYNTHETIC CONTRACT IMAGE") {
  const data = await page.evaluate((text) => {
    const canvas = document.createElement("canvas");
    canvas.width = 1000;
    canvas.height = 640;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "white";
    context.fillRect(0, 0, 1000, 640);
    context.fillStyle = "black";
    context.font = "24px Arial";
    context.fillText(text, 30, 40);
    return canvas.toDataURL("image/png").split(",")[1];
  }, marker);
  await page.getByLabel("Upload driver license front").setInputFiles({
    name: "synthetic-contract.png",
    mimeType: "image/png",
    buffer: Buffer.from(data, "base64"),
  });
}

test("manual analysis renders only read values and keeps corrections and JSON", async ({
  page,
}) => {
  await page.route("**/api/ocr", (route) => route.fulfill({ json: fixture }));
  await page.route("**/api/review", async (route) => {
    const body = route.request().postDataJSON();
    expect(body.result.review_token).toBe(fixture.review_token);
    const result = structuredClone(body.result);
    for (const [key, value] of Object.entries(body.corrections))
      result.fields[key] = { ...result.fields[key], value, source: "user", status: "corrected" };
    return route.fulfill({ json: result });
  });
  await page.goto("/");
  await uploadSynthetic(page);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data").first()).toContainText("JOHN DOE");
  await expect(page.locator(".simple-data").first()).not.toContainText("Middle name");
  await expect(
    page.locator(".simple-data>div").filter({ has: page.getByText("Sex", { exact: true }) }),
  ).toContainText("M");
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Given names (as printed)").fill("JOHN DOE REVIEWED");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await expect(
    page.getByText("Corrections saved and revalidated.", { exact: false }),
  ).toBeVisible();
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const exported = JSON.parse(
    (await page.getByLabel("Structured recognition result").textContent())!,
  );
  expect(exported.fields.given_names.value).toBe("JOHN DOE REVIEWED");
  expect(exported.review_token).toBeUndefined();
  expect(exported.evidence).toBeUndefined();
  expect(exported.fields.sex.value).toBe("M");
});

test("replacement never analyzes automatically and failed analysis permits retry", async ({
  page,
}) => {
  let calls = 0;
  await page.route("**/api/ocr", async (route) => {
    calls++;
    if (calls === 1)
      return route.fulfill({ status: 503, json: { error: { message: "Try again" } } });
    return route.fulfill({ json: fixture });
  });
  await page.goto("/");
  await uploadSynthetic(page);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".page-alert")).toContainText("Try again");
  await uploadSynthetic(page, "REPLACEMENT");
  await expect(page.getByRole("button", { name: "Analyze document" })).toBeEnabled();
  expect(calls).toBe(1);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data").first()).toContainText("JOHN DOE");
  expect(calls).toBe(2);
});

for (const value of ["F", null]) {
  test(`Sex is ${value ? "visible in the main result and JSON" : "omitted when not read"}`, async ({
    page,
  }) => {
    const result = structuredClone(fixture);
    result.fields.sex = {
      ...result.fields.sex,
      value,
      raw_value: value,
      status: value ? "extracted" : "missing",
    };
    await page.route("**/api/ocr", (route) => route.fulfill({ json: result }));
    await page.goto("/");
    await uploadSynthetic(page);
    await page.getByRole("button", { name: "Analyze document" }).click();
    await expect(page.locator(".simple-data").first()).toContainText("JOHN DOE");
    const row = page
      .locator(".simple-data>div")
      .filter({ has: page.getByText("Sex", { exact: true }) });
    await expect(row).toHaveCount(value ? 1 : 0);
    if (value) await expect(row.locator("dd")).toHaveText(value);
    await page.getByRole("tab", { name: "JSON", exact: true }).click();
    const exported = JSON.parse(
      (await page.getByLabel("Structured recognition result").textContent())!,
    );
    expect(exported.fields.sex?.value).toBe(value || undefined);
  });
}

for (const hasFamily of [true, false]) {
  test(`full-name representation ${hasFamily ? "shows recovered Given names without losing Full name" : "stays whole when components are unconfirmed"}`, async ({
    page,
  }) => {
    const result = structuredClone(fixture);
    result.fields.full_name = {
      ...result.fields.full_name,
      value: "AMINA NOOR HART",
      raw_value: "AMINA NOOR HART",
      status: "extracted",
    };
    result.fields.last_name = {
      ...result.fields.last_name,
      value: hasFamily ? "HART" : null,
      raw_value: hasFamily ? "HART" : null,
      status: hasFamily ? "extracted" : "missing",
    };
    result.fields.given_names = {
      ...result.fields.given_names,
      value: hasFamily ? "AMINA NOOR" : null,
      raw_value: hasFamily ? "AMINA NOOR" : null,
      status: hasFamily ? "needs_review" : "missing",
    };
    await page.route("**/api/ocr", (route) => route.fulfill({ json: result }));
    await page.goto("/");
    await uploadSynthetic(page);
    await page.getByRole("button", { name: "Analyze document" }).click();
    await expect(page.locator(".simple-data").first()).toContainText("AMINA NOOR HART");
    const given = page
      .locator(".simple-data>div")
      .filter({ has: page.getByText("Given names (as printed)", { exact: true }) });
    await expect(given).toHaveCount(hasFamily ? 1 : 0);
    if (hasFamily) await expect(given).toContainText("AMINA NOOR");
    await page.getByRole("tab", { name: "JSON", exact: true }).click();
    const exported = JSON.parse(
      (await page.getByLabel("Structured recognition result").textContent())!,
    );
    expect(exported.fields.full_name.value).toBe("AMINA NOOR HART");
    expect(exported.fields.given_names?.value).toBe(hasFamily ? "AMINA NOOR" : undefined);
    expect(exported.fields.first_name).toBeUndefined();
    expect(exported.fields.middle_name).toBeUndefined();
  });
}

test("server updates mark existing results without automatic analysis or lost corrections", async ({
  page,
}) => {
  let revision = "revision-1",
    analyses = 0;
  await page.route("**/api/capabilities", (route) =>
    route.fulfill({ json: { pipeline_revision: revision } }),
  );
  await page.route("**/api/ocr", (route) => {
    analyses++;
    return route.fulfill({
      json: { ...fixture, processing: { ...fixture.processing, pipeline_revision: revision } },
    });
  });
  await page.route("**/api/review", (route) => {
    const { result, corrections } = route.request().postDataJSON();
    result.fields.given_names = {
      ...result.fields.given_names,
      value: corrections.given_names,
      source: "user",
      status: "corrected",
    };
    return route.fulfill({ json: result });
  });
  await page.goto("/");
  await uploadSynthetic(page);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data").first()).toContainText("JOHN DOE");
  await expect(page.locator(".result-update")).toHaveCount(0);
  await page.getByRole("button", { name: "Edit details" }).click();
  await page.getByLabel("Given names (as printed)").fill("REVIEWED NAME");
  revision = "revision-2";
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.locator(".result-update")).toContainText("Click Analyze document");
  expect(analyses).toBe(1);
  await expect(page.getByLabel("Given names (as printed)")).toHaveValue("REVIEWED NAME");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await expect(
    page.getByText("Corrections saved and revalidated.", { exact: false }),
  ).toBeVisible();
  await expect(page.locator(".result-update")).toBeVisible(); // Review does not rerun recognition.
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".result-update")).toHaveCount(0);
  await expect(page.getByLabel("Given names (as printed)")).toHaveValue("JOHN DOE");
  expect(analyses).toBe(2);
});

test("a delayed older capabilities response cannot mark a newer scan as outdated", async ({
  page,
}) => {
  let release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  let capabilitiesStarted = false;
  await page.route("**/api/capabilities", async (route) => {
    capabilitiesStarted = true;
    await gate;
    return route.fulfill({ json: { pipeline_revision: "revision-1" } });
  });
  await page.route("**/api/ocr", (route) =>
    route.fulfill({
      json: { ...fixture, processing: { ...fixture.processing, pipeline_revision: "revision-2" } },
    }),
  );
  await page.goto("/");
  await expect.poll(() => capabilitiesStarted).toBe(true);
  await uploadSynthetic(page);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect(page.locator(".simple-data").first()).toContainText("JOHN DOE");
  const response = page.waitForResponse("**/api/capabilities");
  release();
  await response;
  await expect(page.locator(".result-update")).toHaveCount(0);
});

test("a server update during an older scan still marks that result as outdated", async ({
  page,
}) => {
  let revision = "revision-1",
    scanStarted = false,
    release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/capabilities", (route) =>
    route.fulfill({ json: { pipeline_revision: revision } }),
  );
  await page.route("**/api/ocr", async (route) => {
    scanStarted = true;
    await gate;
    return route.fulfill({
      json: { ...fixture, processing: { ...fixture.processing, pipeline_revision: "revision-1" } },
    });
  });
  await page.goto("/");
  await uploadSynthetic(page);
  await page.getByRole("button", { name: "Analyze document" }).click();
  await expect.poll(() => scanStarted).toBe(true);
  revision = "revision-2";
  const response = page.waitForResponse("**/api/capabilities");
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await response;
  release();
  await expect(page.locator(".simple-data").first()).toContainText("JOHN DOE");
  await expect(page.locator(".result-update")).toBeVisible();
});
