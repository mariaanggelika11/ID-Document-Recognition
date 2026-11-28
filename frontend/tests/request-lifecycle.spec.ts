import { expect, test, type Page } from "@playwright/test";
import type { OcrResult } from "../types/ocr";

// Authored contract fixtures and deliberately broken transports. These check
// client failure/race handling, not real OCR accuracy or state-layout coverage.
const fixture: OcrResult = {
  request_id: "synthetic-request-lifecycle",
  status: "needs_review",
  document_type: "US_DRIVER_LICENSE",
  document_side: "FRONT",
  issuing_jurisdiction: { code: "CA", name: "California", confidence: null },
  fields: Object.fromEntries(
    Object.entries({
      license_number: "SYN-00002468",
      given_names: "AMINA NOOR",
      last_name: "VAN EXAMPLE",
    }).map(([key, value]) => [
      key,
      {
        value,
        raw_value: value,
        confidence: null,
        status: "extracted",
        source: "ocr",
        evidence_ids: [],
      },
    ]),
  ),
  evidence: [],
  image: { width: 1000, height: 640 },
  warnings: [],
  processing: { engine: "contract-fixture", model_version: null, duration_ms: 20 },
  requires_review: true,
  validation: { document_authenticity_verified: false, dmv_record_verified: false },
  review_token: "preserve-signed-contract",
};
const png = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a1WQAAAAASUVORK5CYII=",
  "base64",
);
async function upload(page: Page, name = "synthetic-lifecycle.png") {
  await page
    .getByLabel("Upload driver license front")
    .setInputFiles({ name, mimeType: "image/png", buffer: png });
  await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeEnabled();
}
async function analyze(page: Page) {
  await page.getByRole("button", { name: "Analyze document", exact: true }).click();
}
async function doubleClickSynchronously(page: Page, label: string) {
  await page
    .getByRole("button", { name: label, exact: true })
    .evaluate((button: HTMLButtonElement) => {
      button.click();
      button.click();
    });
}

test("invalid successful responses and non-JSON failures recover without rendering a broken result", async ({
  page,
}) => {
  const browserErrors: string[] = [];
  page.on("pageerror", (error) => browserErrors.push(error.message));
  const invalidFields = structuredClone(fixture);
  invalidFields.fields.given_names.value = 4 as unknown as string;
  const invalidGeometry = {
    ...fixture,
    evidence: [{ id: "bad", text: "SYNTHETIC", confidence: 0.9, bbox: [null] }],
  };
  const replies = [
    null,
    [],
    {},
    { ...fixture, status: "complete" },
    { ...fixture, document_side: "BACK" },
    { ...fixture, document_type: "PASSPORT" },
    { ...fixture, fields: [] },
    { ...fixture, warnings: {} },
    invalidFields,
    invalidGeometry,
  ];
  let body: unknown;
  await page.route("**/api/ocr", (route) => route.fulfill({ json: body }));
  await page.goto("/");
  await upload(page);
  for (const reply of replies) {
    body = reply;
    await analyze(page);
    await expect(page.locator(".page-alert")).toContainText("incomplete or invalid result");
    await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeEnabled();
    await expect(page.locator(".simple-data")).toHaveCount(0);
  }
  await page.unroute("**/api/ocr");
  await page.route("**/api/ocr", (route) =>
    route.fulfill({ status: 502, contentType: "text/html", body: "<h1>Unavailable</h1>" }),
  );
  await analyze(page);
  await expect(page.locator(".page-alert")).toContainText("unreadable response");
  await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeEnabled();
  await page.unroute("**/api/ocr");
  await page.route("**/api/ocr", (route) => route.fulfill({ json: fixture }));
  await analyze(page);
  await expect(page.locator(".simple-data")).toContainText("AMINA NOOR");
  expect(browserErrors).toEqual([]);
});

test("same-tick Analyze clicks submit once, and replacing a pending photo keeps old responses out", async ({
  page,
}) => {
  await page.addInitScript(
    (oldResult) => {
      const realFetch = window.fetch.bind(window);
      const state = window as unknown as { lifecycleCalls: number; releaseOldResult: () => void };
      state.lifecycleCalls = 0;
      window.fetch = (input, init) => {
        if (String(input) === "/api/ocr" && ++state.lifecycleCalls === 1) {
          // An intentionally noncompliant transport ignores cancellation, so a
          // late response must also be isolated by the request generation.
          return new Promise<Response>((resolve) => {
            state.releaseOldResult = () => resolve(new Response(JSON.stringify(oldResult)));
          });
        }
        return realFetch(input, init);
      };
    },
    {
      ...fixture,
      fields: {
        ...fixture.fields,
        given_names: {
          ...fixture.fields.given_names,
          value: "OLD RESPONSE",
          raw_value: "OLD RESPONSE",
        },
      },
    },
  );
  let newRequests = 0;
  await page.route("**/api/ocr", (route) => {
    newRequests++;
    return route.fulfill({ json: fixture });
  });
  await page.goto("/");
  await upload(page);
  await doubleClickSynchronously(page, "Analyze document");
  await expect(page.getByRole("button", { name: "Cancel request", exact: true })).toBeVisible();
  expect(
    await page.evaluate(() => (window as unknown as { lifecycleCalls: number }).lifecycleCalls),
  ).toBe(1);
  await expect(page.getByRole("button", { name: "Upload a photo", exact: true })).toBeEnabled();
  await upload(page, "replacement.png");
  expect(newRequests).toBe(0); // Replacement remains manual.
  await analyze(page);
  await expect(page.locator(".simple-data")).toContainText("AMINA NOOR");
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  await page.getByLabel("Given names (as printed)").fill("UNSAVED CORRECTION");
  await page.evaluate(() =>
    (window as unknown as { releaseOldResult: () => void }).releaseOldResult(),
  );
  await expect(page.getByLabel("Given names (as printed)")).toHaveValue("UNSAVED CORRECTION");
  await expect(page.locator(".correction-bar")).toContainText("Unsaved corrections");
  await expect(page.locator(".page-alert")).toHaveCount(0);
  expect(newRequests).toBe(1);
});

test("cancelling a stalled analysis permits a new request and ignores a late old result", async ({
  page,
}) => {
  let first = true,
    release!: () => void;
  const gate = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/api/ocr", async (route) => {
    if (first) {
      first = false;
      await gate;
    }
    await route.fulfill({ json: fixture });
  });
  await page.goto("/");
  await upload(page);
  await analyze(page);
  await page.getByRole("button", { name: "Cancel request", exact: true }).click();
  await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeEnabled();
  await analyze(page);
  await expect(page.locator(".simple-data")).toContainText("AMINA NOOR");
  release();
  await expect(page.locator(".simple-data")).toContainText("AMINA NOOR");
  await expect(page.locator(".page-alert")).toHaveCount(0);
});

test("analysis watchdog settles a transport that ignores abort and permits retry", async ({
  page,
}) => {
  await page.clock.install();
  await page.addInitScript(() => {
    const realFetch = window.fetch.bind(window);
    let stalled = false;
    window.fetch = (input, init) => {
      if (String(input) === "/api/ocr" && !stalled) {
        stalled = true;
        return new Promise<Response>(() => {});
      }
      return realFetch(input, init);
    };
  });
  await page.route("**/api/ocr", (route) => route.fulfill({ json: fixture }));
  await page.goto("/");
  await upload(page);
  await analyze(page);
  await page.clock.fastForward(15_001);
  await expect(page.locator(".page-alert")).toContainText("Processing took too long");
  await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeEnabled();
  await analyze(page);
  await expect(page.locator(".simple-data")).toContainText("AMINA NOOR");
});

test("failed and timed-out reviews retain edits, prevent duplicate saves and allow a signed retry", async ({
  page,
}) => {
  await page.clock.install();
  await page.addInitScript(() => {
    const realFetch = window.fetch.bind(window);
    const state = window as unknown as { reviewCalls: number; releaseInvalidReview: () => void };
    state.reviewCalls = 0;
    window.fetch = (input, init) => {
      if (String(input) === "/api/review") {
        state.reviewCalls++;
        if (state.reviewCalls === 1)
          return new Promise<Response>((resolve) => {
            state.releaseInvalidReview = () => resolve(new Response("{}"));
          });
        if (state.reviewCalls === 2) return new Promise<Response>(() => {});
      }
      return realFetch(input, init);
    };
  });
  await page.route("**/api/ocr", (route) => route.fulfill({ json: fixture }));
  await page.route("**/api/review", (route) => {
    const { result, corrections } = route.request().postDataJSON();
    expect(result.review_token).toBe(fixture.review_token);
    expect(corrections).toEqual({ given_names: "REVIEWED NAME" });
    result.fields.given_names = {
      ...result.fields.given_names,
      value: corrections.given_names,
      source: "user",
      status: "corrected",
    };
    return route.fulfill({ json: result });
  });
  await page.goto("/");
  await upload(page);
  await analyze(page);
  await page.getByRole("button", { name: "Edit details", exact: true }).click();
  await page.getByLabel("Given names (as printed)").fill("REVIEWED NAME");
  await doubleClickSynchronously(page, "Save corrections");
  expect(
    await page.evaluate(() => (window as unknown as { reviewCalls: number }).reviewCalls),
  ).toBe(1);
  await page.evaluate(() =>
    (window as unknown as { releaseInvalidReview: () => void }).releaseInvalidReview(),
  );
  await expect(page.locator(".page-alert")).toContainText("incomplete or invalid result");
  await expect(page.getByLabel("Given names (as printed)")).toHaveValue("REVIEWED NAME");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await page.clock.fastForward(15_001);
  await expect(page.locator(".page-alert")).toContainText("Your edits are still here");
  await expect(page.getByLabel("Given names (as printed)")).toHaveValue("REVIEWED NAME");
  await page.getByRole("button", { name: "Save corrections", exact: true }).click();
  await expect(page.getByRole("button", { name: "Save corrections", exact: true })).toHaveCount(0);
  await expect(page.getByLabel("Given names (as printed)")).toHaveValue("REVIEWED NAME");
});

test("raw unresolved values are marked for review, missing values stay omitted, exports keep status", async ({
  page,
}) => {
  const result = structuredClone(fixture);
  result.fields.date_of_birth = {
    ...result.fields.given_names,
    value: null,
    raw_value: "03/??/1990",
    status: "invalid",
  };
  result.fields.sex = {
    ...result.fields.given_names,
    value: null,
    raw_value: null,
    status: "missing",
  };
  result.fields.height = {
    ...result.fields.given_names,
    value: "5'??\"",
    raw_value: "5'??\"",
    status: "invalid",
  };
  await page.route("**/api/ocr", (route) => route.fulfill({ json: result }));
  await page.goto("/");
  await upload(page);
  await analyze(page);
  const dob = page
    .locator(".simple-data>div")
    .filter({ has: page.getByText("Date of birth", { exact: true }) });
  await expect(dob).toContainText("03/??/1990");
  await expect(dob.locator("small")).toHaveText("OCR text · review");
  await expect(
    page.locator(".simple-data>div").filter({ has: page.getByText("Sex", { exact: true }) }),
  ).toHaveCount(0);
  await page.getByText("Additional read details (1)", { exact: true }).click();
  await expect(page.locator(".simple-additional small")).toHaveText("Review");
  await page.getByRole("tab", { name: "JSON", exact: true }).click();
  const exported = JSON.parse(
    (await page.getByLabel("Structured recognition result").textContent())!,
  );
  expect(exported.fields.date_of_birth).toMatchObject({
    value: null,
    raw_value: "03/??/1990",
    status: "invalid",
  });
  expect(exported.fields.sex).toBeUndefined();
});

test("corrupt images cannot be analyzed, and JPEG EXIF/original bytes reach upload unchanged", async ({
  page,
}) => {
  let requests = 0;
  await page.route("**/api/ocr", async (route) => {
    requests++;
    expect(route.request().postDataBuffer()!.includes(orientedJpeg)).toBe(true);
    return route.fulfill({ json: fixture });
  });
  await page.goto("/");
  await page.getByLabel("Upload driver license front").setInputFiles({
    name: "corrupt.png",
    mimeType: "image/png",
    buffer: Buffer.from("not an image"),
  });
  await expect(page.locator(".page-alert")).toContainText("could not be decoded");
  await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeDisabled();
  const jpeg = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 800;
    canvas.height = 500;
    const context = canvas.getContext("2d")!;
    context.fillStyle = "#e8eef5";
    context.fillRect(0, 0, 800, 500);
    context.fillStyle = "#123";
    context.font = "24px Arial";
    context.fillText("AUTHORED EXIF TEST", 50, 80);
    return canvas.toDataURL("image/jpeg").split(",")[1];
  });
  const pixels = Buffer.from(jpeg, "base64");
  // Authored TIFF orientation 6: the browser preview is portrait while original
  // camera bytes/EXIF are left intact for the backend's orientation handling.
  const exif = Buffer.from(
    "45786966000049492a0008000000010012010300010000000600000000000000",
    "hex",
  );
  const length = Buffer.alloc(2);
  length.writeUInt16BE(exif.length + 2);
  const orientedJpeg = Buffer.concat([
    pixels.subarray(0, 2),
    Buffer.from([0xff, 0xe1]),
    length,
    exif,
    pixels.subarray(2),
  ]);
  await page
    .getByLabel("Upload driver license front")
    .setInputFiles({ name: "authored-exif.jpg", mimeType: "image/jpeg", buffer: orientedJpeg });
  await expect(page.getByRole("button", { name: "Analyze document", exact: true })).toBeEnabled();
  expect(
    await page
      .locator(".source-image")
      .evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]),
  ).toEqual([500, 800]);
  expect(requests).toBe(0);
  await analyze(page);
  await expect(page.locator(".simple-data")).toContainText("AMINA NOOR");
  expect(requests).toBe(1);
});
