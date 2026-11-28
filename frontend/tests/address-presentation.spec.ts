import { expect, test, type Page } from "@playwright/test";
import type { OcrResult } from "../types/ocr";

// Mock API contracts: address presentation and human edits, not OCR accuracy.
const addressKeys = ["street_address", "address_line_2", "city", "state", "zip_code"];
const addressValues: Record<string, string> = {
  street_address: "123 ANY STREET",
  address_line_2: "APT 4B",
  city: "GLEN BURNIE",
  state: "MD",
  zip_code: "21062",
};
function result(values: Record<string, string> = addressValues): OcrResult {
  return {
    request_id: "authored-address-contract",
    status: "needs_review",
    document_type: "US_DRIVER_LICENSE",
    document_side: "FRONT",
    // Issuer deliberately differs from the address state.
    issuing_jurisdiction: { code: "CA", name: "California", confidence: null, source: "ocr" },
    fields: Object.fromEntries(
      [...addressKeys, "given_names", "middle_name", "height"].map((key) => {
        const value = key === "given_names" ? "AUTHORED SAMPLE" : values[key] || null;
        return [
          key,
          {
            value,
            raw_value: value,
            confidence: null,
            source: "ocr",
            status: value ? "extracted" : "missing",
            evidence_ids: [],
          },
        ];
      }),
    ),
    evidence: [],
    image: { width: 1000, height: 640 },
    warnings: [],
    requires_review: true,
    processing: { engine: "contract-only", model_version: null, duration_ms: 10 },
    validation: { document_authenticity_verified: false, dmv_record_verified: false },
    review_token: "address-review-token",
  };
}

async function analyze(page: Page, response: OcrResult) {
  await page.route("**/api/ocr", (route) => route.fulfill({ json: response }));
  await page.goto("/");
  const bytes = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 1000;
    canvas.height = 640;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "white";
    context.fillRect(0, 0, 1000, 640);
    context.fillStyle = "black";
    context.font = "24px Arial";
    context.fillText("AUTHORED CONTRACT IMAGE", 30, 40);
    return canvas.toDataURL("image/png").split(",")[1];
  });
  await page.getByLabel("Upload driver license front").setInputFiles({
    name: "synthetic-address.png",
    mimeType: "image/png",
    buffer: Buffer.from(bytes, "base64"),
  });
  await page.getByRole("button", { name: "Analyze document", exact: true }).click();
  await expect(page.locator(".simple-result-content")).toBeVisible();
}

async function exported(page: Page) {
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  return JSON.parse((await page.getByLabel("Structured recognition result").textContent())!);
}

test("complete address is composed in two lines and JSON retains its components", async ({
  page,
}) => {
  await analyze(page, result());
  const row = page.locator(".simple-address-row");
  await expect(row).toContainText("Address");
  expect(await row.locator(".simple-address-value").textContent()).toBe(
    "123 ANY STREET, APT 4B\nGLEN BURNIE, MD 21062",
  );
  await expect(row.locator(".simple-address-value")).toHaveCSS("white-space", "pre-line");
  await expect(row).not.toContainText("Partial address");
  await expect(
    page
      .locator(".simple-data dt")
      .filter({ hasText: /^(Street address|City|Address state|ZIP code)$/ }),
  ).toHaveCount(0);
  const json = await exported(page);
  for (const [key, value] of Object.entries(addressValues))
    expect(json.fields[key].value).toBe(value);
  expect(json.issuing_jurisdiction.code).toBe("CA");
  expect(json.fields.full_address).toBeUndefined();
  expect(json.fields.address).toBeUndefined();
});

test("partial street address can be completed manually without filling from issuer", async ({
  page,
}) => {
  let corrections: Record<string, string | null> | undefined;
  await page.route("**/api/review", (route) => {
    const body = route.request().postDataJSON();
    corrections = body.corrections;
    expect(body.result.review_token).toBe("address-review-token");
    const reviewed = structuredClone(body.result);
    for (const [key, value] of Object.entries(body.corrections))
      reviewed.fields[key] = {
        ...reviewed.fields[key],
        value,
        source: "user",
        status: "corrected",
      };
    return route.fulfill({ json: reviewed });
  });
  await analyze(page, result({ street_address: "123 ANY STREET" }));
  const row = page.locator(".simple-address-row");
  await expect(row).toContainText("Partial address");
  expect(await row.locator(".simple-address-value").textContent()).toBe("123 ANY STREET");
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  for (const label of ["City", "Address state", "ZIP code", "Address line 2"])
    await expect(page.getByLabel(label, { exact: true })).toHaveValue("");
  await expect(page.getByLabel("Middle name", { exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Height", { exact: true })).toHaveCount(0);
  await page.getByLabel("City", { exact: true }).fill("GLEN BURNIE");
  await page.getByLabel("Address state", { exact: true }).fill("MD");
  await page.getByLabel("ZIP code", { exact: true }).fill("21062");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await expect(
    page.getByText("Corrections saved and revalidated.", { exact: false }),
  ).toBeVisible();
  expect(corrections).toEqual({ city: "GLEN BURNIE", state: "MD", zip_code: "21062" });
  await page.getByRole("button", { name: "Done editing", exact: true }).click();
  expect(await row.locator(".simple-address-value").textContent()).toBe(
    "123 ANY STREET\nGLEN BURNIE, MD 21062",
  );
  await expect(row).not.toContainText("Partial address");
  const json = await exported(page);
  expect(json.fields.city.value).toBe("GLEN BURNIE");
  expect(json.fields.state.value).toBe("MD");
  expect(json.fields.zip_code.value).toBe("21062");
  expect(json.issuing_jurisdiction.code).toBe("CA");
});

test("explicitly cleared street and state never reappear from OCR or issuer", async ({ page }) => {
  await page.route("**/api/review", (route) => {
    const body = route.request().postDataJSON();
    expect(body.corrections).toEqual({ street_address: null, state: null });
    for (const [key, value] of Object.entries(body.corrections))
      body.result.fields[key] = {
        ...body.result.fields[key],
        value,
        source: "user",
        status: "corrected",
      };
    return route.fulfill({ json: body.result });
  });
  await analyze(
    page,
    result({
      street_address: "123 ANY STREET",
      city: "GLEN BURNIE",
      state: "MD",
      zip_code: "21062",
    }),
  );
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  await page.getByLabel("Street address", { exact: true }).fill("");
  await page.getByLabel("Address state", { exact: true }).fill("");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await expect(
    page.getByText("Corrections saved and revalidated.", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Done editing", exact: true }).click();
  const row = page.locator(".simple-address-row");
  expect(await row.locator(".simple-address-value").textContent()).toBe("GLEN BURNIE 21062");
  await expect(row).toContainText("Partial address");
  const json = await exported(page);
  expect(json.fields.street_address).toBeUndefined();
  expect(json.fields.state).toBeUndefined();
  expect(json.fields.city.value).toBe("GLEN BURNIE");
  expect(json.issuing_jurisdiction.code).toBe("CA");
});

test("raw unresolved address remains a partial review candidate and absent addresses stay omitted", async ({
  page,
}) => {
  const response = result({ street_address: "123 ANY STREET", state: "MD", zip_code: "21062" });
  response.fields.city = {
    ...response.fields.city,
    value: null,
    raw_value: "GLEN BURNIE",
    status: "invalid",
  };
  await analyze(page, response);
  const row = page.locator(".simple-address-row");
  await expect(row).toContainText("GLEN BURNIE");
  await expect(row).toContainText("Partial address · review OCR text");
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  await expect(page.getByLabel("City", { exact: true })).toHaveValue("");
  await expect(page.locator("#raw-city")).toContainText("GLEN BURNIE");
  const json = await exported(page);
  expect(json.fields.city.value).toBeNull();
  expect(json.fields.city.raw_value).toBe("GLEN BURNIE");
  await page.unroute("**/api/ocr");
  await analyze(page, result({}));
  await expect(page.locator(".simple-address-row")).toHaveCount(0);
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  await expect(page.getByLabel("Street address", { exact: true })).toHaveCount(0);
});

test("unparsed locality line stays visible until structured parts are filled without duplicate display", async ({
  page,
}) => {
  const response = result({
    street_address: "123 ANY STREET",
    address_line_2: "GLEN BURNIEMD21062",
  });
  response.fields.address_line_2.extraction_method = "unparsed_address_line";
  response.fields.address_line_2.status = "needs_review";
  await page.route("**/api/review", (route) => {
    const body = route.request().postDataJSON();
    for (const [key, value] of Object.entries(body.corrections))
      body.result.fields[key] = {
        ...body.result.fields[key],
        value,
        source: "user",
        status: "corrected",
      };
    return route.fulfill({ json: body.result });
  });
  await analyze(page, response);
  const row = page.locator(".simple-address-row");
  expect(await row.locator(".simple-address-value").textContent()).toBe(
    "123 ANY STREET\nGLEN BURNIEMD21062",
  );
  await expect(row).toContainText("Partial address");
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  await page.getByLabel("City", { exact: true }).fill("GLEN BURNIE");
  await page.getByLabel("Address state", { exact: true }).fill("MD");
  await page.getByLabel("ZIP code", { exact: true }).fill("21062");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await expect(
    page.getByText("Corrections saved and revalidated.", { exact: false }),
  ).toBeVisible();
  await page.getByRole("button", { name: "Done editing", exact: true }).click();
  expect(await row.locator(".simple-address-value").textContent()).toBe(
    "123 ANY STREET\nGLEN BURNIE, MD 21062",
  );
  await expect(row).not.toContainText("Partial address");
  const json = await exported(page);
  expect(json.fields.address_line_2.value).toBe("GLEN BURNIEMD21062");
  expect(json.fields.city.value).toBe("GLEN BURNIE");
});

test("a user-written unit remains visible despite old unparsed-line provenance", async ({
  page,
}) => {
  const response = result();
  response.fields.address_line_2 = {
    ...response.fields.address_line_2,
    source: "user",
    status: "corrected",
    extraction_method: "unparsed_address_line",
  };
  await analyze(page, response);
  expect(await page.locator(".simple-address-value").textContent()).toBe(
    "123 ANY STREET, APT 4B\nGLEN BURNIE, MD 21062",
  );
});
