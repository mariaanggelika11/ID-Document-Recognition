import { expect, test, type Page } from "@playwright/test";
import type { OcrResult } from "../types/ocr";

// Presentation contracts only. These fixtures do not measure OCR accuracy.
const field = (
  value: string | null,
  status: "extracted" | "missing" | "needs_review" = value ? "extracted" : "missing",
) => ({
  value,
  raw_value: value,
  status,
  confidence: null,
  source: "ocr" as const,
  evidence_ids: [],
});
function fixture(): OcrResult {
  return {
    request_id: "review-clarity-contract",
    status: "needs_review",
    document_type: "US_DRIVER_LICENSE",
    document_side: "FRONT",
    issuing_jurisdiction: { code: "MD", name: "Maryland", confidence: null },
    fields: {
      given_names: field("AUTHORED SAMPLE"),
      street_address: field("123 EXAMPLE RD"),
      city: field(null),
      state: field(null),
      zip_code: field(null),
    },
    evidence: [],
    image: { width: 900, height: 600 },
    warnings: [{ code: "UNVALIDATED_LAYOUT", message: "This layout requires validation." }],
    requires_review: true,
    processing: { engine: "contract-fixture", model_version: null, duration_ms: 10 },
    validation: { document_authenticity_verified: false, dmv_record_verified: false },
  };
}
async function analyze(page: Page, result: OcrResult) {
  await page.route("**/api/ocr", (route) => route.fulfill({ json: result }));
  await page.goto("/");
  const bytes = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 900;
    canvas.height = 600;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "white";
    context.fillRect(0, 0, 900, 600);
    context.fillStyle = "black";
    context.font = "24px Arial";
    context.fillText("AUTHORED UI CONTRACT", 30, 40);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  await page.getByLabel("Upload driver license front").setInputFiles({
    name: "authored-review.png",
    mimeType: "image/png",
    buffer: Buffer.from(bytes, "base64"),
  });
  await page.getByRole("button", { name: "Analyze document", exact: true }).click();
  await expect(page.locator(".simple-result-content")).toBeVisible();
}

test("unsupported state ID explains document scope without calling it a driver license", async ({
  page,
}) => {
  const result = fixture();
  result.document_type = "UNKNOWN";
  result.issuing_jurisdiction = { code: null, name: null, confidence: null };
  result.fields = {};
  result.processing = {
    ...result.processing,
    document_scope: {
      recognized_kind: "US_STATE_ID",
      supported: false,
      reason: "unsupported_state_id",
      message:
        "This is a state identification card. Upload a US driver license front for extraction.",
    },
  } as OcrResult["processing"];
  result.warnings = [
    {
      code: "UNSUPPORTED_DOCUMENT_TYPE",
      message: "State identification cards are outside the supported driver license scope.",
    },
  ];
  await analyze(page, result);
  await expect(page.locator(".simple-result-heading strong")).toHaveText(
    "State identification card",
  );
  await expect(page.locator(".simple-result-heading")).toContainText(
    "Outside the supported document type",
  );
  await expect(page.locator(".simple-result-content")).toContainText(
    "Upload a US driver license front",
  );
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const exported = JSON.parse(
    (await page.getByLabel("Structured recognition result").textContent())!,
  );
  expect(exported.document_type).toBe("UNKNOWN");
  expect(exported.fields).toEqual({});
  expect(exported.warnings).toEqual(result.warnings);
  expect(exported.requires_review).toBe(true);
});

test("unknown input uses a neutral heading and is not a recognized excluded type", async ({
  page,
}) => {
  const result = fixture();
  result.document_type = "UNKNOWN";
  result.fields = {};
  result.issuing_jurisdiction = { code: null, name: null, confidence: null };
  result.processing.document_scope = {
    recognized_kind: "UNKNOWN",
    supported: false,
    reason: "unrecognized_document",
  };
  await analyze(page, result);
  await expect(page.locator(".simple-result-heading strong")).toHaveText("Document not recognized");
  await expect(page.locator(".simple-result-content")).toContainText(
    "A supported US driver license front was not identified",
  );
  await expect(page.locator(".simple-result-heading")).not.toContainText(
    "Outside the supported document type",
  );
});

test("review explains conflicting readings while preserving the value and exported status", async ({
  page,
}) => {
  const result = fixture();
  result.fields.given_names = {
    ...result.fields.given_names,
    status: "needs_review",
    normalization: { model_consensus: { status: "models_disagree" } },
  };
  await analyze(page, result);
  const name = page
    .locator(".simple-data>div")
    .filter({ has: page.getByText("Given names (as printed)", { exact: true }) });
  await expect(name).toContainText("AUTHORED SAMPLE");
  await expect(name.locator("small")).toHaveText("Review · readings differ");
  await expect(name.locator("small")).toHaveAttribute(
    "title",
    "Separate readings disagree on this value. Compare it with the printed text.",
  );
  await page.locator(".simple-warnings summary").click();
  await expect(page.locator(".simple-warnings")).toContainText("Review flags uncertainty");
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const exported = JSON.parse(
    (await page.getByLabel("Structured recognition result").textContent())!,
  );
  expect(exported.fields.given_names).toMatchObject({
    value: "AUTHORED SAMPLE",
    status: "needs_review",
    source: "ocr",
  });
  expect(exported.warnings).toEqual(result.warnings);
  expect(exported.requires_review).toBe(true);
});

test("partial address identifies unresolved parts without supplying the issuer state", async ({
  page,
}) => {
  await analyze(page, fixture());
  const address = page.locator(".simple-address-row");
  await expect(address.locator(".simple-address-value")).toHaveText("123 EXAMPLE RD");
  await expect(address).toContainText("not resolved: city, address state, ZIP code");
  await expect(address.locator(".simple-address-value")).not.toContainText("MD");
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const exported = JSON.parse(
    (await page.getByLabel("Structured recognition result").textContent())!,
  );
  expect(exported.fields.state).toBeUndefined();
  expect(exported.issuing_jurisdiction.code).toBe("MD");
});

for (const scenario of [
  {
    name: "recovered Maryland text",
    normalization: {
      maryland_row_recovery: {
        method: "native_pixel_labeled_data_region",
        characters_inferred: false,
      },
    },
    label: "Review · recovered text",
    reason: "This value was recovered in another reading of the image. Compare it with the card.",
  },
  {
    name: "a conflicting Maryland reread",
    normalization: {
      maryland_row_recovery: {
        method: "native_pixel_labeled_data_region",
        characters_inferred: false,
      },
      maryland_row_conflict: { primary_value_preserved: true, alternate_evidence_ids: ["reread"] },
    },
    label: "Review · readings differ",
    reason:
      "A closer reading disagrees with this value. The original reading was kept; compare it with the card.",
  },
]) {
  test(`${scenario.name} explains review and preserves the value in JSON without rescanning`, async ({
    page,
  }) => {
    const result = fixture();
    result.fields.given_names = {
      ...result.fields.given_names,
      status: "needs_review",
      normalization: scenario.normalization,
    };
    let ocrRequests = 0;
    page.on("request", (request) => {
      if (request.url().endsWith("/api/ocr")) ocrRequests += 1;
    });
    await analyze(page, result);
    const name = page
      .locator(".simple-data>div")
      .filter({ has: page.getByText("Given names (as printed)", { exact: true }) });
    await expect(name).toContainText("AUTHORED SAMPLE");
    await expect(name.locator("small")).toHaveText(scenario.label);
    await expect(name.locator("small")).toHaveAttribute("title", scenario.reason);
    expect(ocrRequests).toBe(1);

    await page.getByRole("tab", { name: "JSON", exact: true }).click();
    const exported = JSON.parse(
      (await page.getByLabel("Structured recognition result").textContent())!,
    );
    expect(exported.fields.given_names).toMatchObject({
      value: "AUTHORED SAMPLE",
      status: "needs_review",
      source: "ocr",
    });
    expect(exported.requires_review).toBe(true);
    expect(exported.fields.given_names.normalization).toBeUndefined();
    await page.getByRole("tab", { name: "Extracted text", exact: true }).click();
    await expect(name).toContainText("AUTHORED SAMPLE");
    expect(ocrRequests).toBe(1);
  });
}
