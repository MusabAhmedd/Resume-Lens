import assert from "node:assert/strict";
import { mkdir, readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { chromium } from "playwright";

const base = process.env.RESUMELENS_URL || "http://127.0.0.1:8000";
const path = (value) =>
  fileURLToPath(new URL(`../../${value}`, import.meta.url));
const capture = process.env.CAPTURE === "1";
const browser = await chromium.launch();
const errors = [];

async function ready(page) {
  await page.locator("#results").waitFor();
  assert.equal(await page.locator("#radar .radar-data").count(), 1);
  assert.equal(await page.locator("#score-values li").count(), 5);
}

try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1060 },
    reducedMotion: "reduce",
  });
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(base);
  assert.match(await page.locator("h1").innerText(), /better light/);
  await page.keyboard.press("Tab");
  assert.equal(await page.locator(":focus").innerText(), "Skip to content");
  await page.locator("h1").click();
  if (capture) {
    await mkdir(path("docs/screenshots"), { recursive: true });
    await mkdir(path("docs/sample-reports"), { recursive: true });
    await page.screenshot({
      path: path("docs/screenshots/01-studio.png"),
      fullPage: true,
    });
  }
  await page.getByRole("button", { name: "Analyze resume" }).click();
  assert.match(await page.locator("#form-status").innerText(), /select a pdf/i);
  const sampleResponse = page.waitForResponse((res) =>
    res.url().endsWith("/api/demo/developing"),
  );
  await page.getByRole("button", { name: "Run sample review" }).click();
  const sample = await (await sampleResponse).json();
  await ready(page);
  assert.match(
    await page.locator("#report-subtitle").innerText(),
    /SAMPLE data/,
  );
  assert.equal(
    await page.locator("#score-value").innerText(),
    String(sample.overall),
  );
  assert.match(await page.locator("#rewrites").innerText(), /\[add metric\]/);
  await page.getByText("Structure & ATS checks").click();
  assert.match(await page.locator("#structure").innerText(), /pagination/);
  if (capture)
    await page
      .locator("#results")
      .screenshot({ path: path("docs/screenshots/02-report.png") });
  const pending = page.waitForEvent("download");
  await page.getByRole("button", { name: "Export PDF" }).click();
  const download = await pending;
  assert.equal(download.suggestedFilename(), "resume-evaluation.pdf");
  assert.equal(
    (await readFile(await download.path())).subarray(0, 4).toString(),
    "%PDF",
  );
  if (capture)
    await download.saveAs(
      path("docs/sample-reports/SAMPLE_developing_report.pdf"),
    );
  await page.getByRole("button", { name: "Delete report" }).click();
  await page.locator("#results").waitFor({ state: "hidden" });
  assert.equal(
    (await page.request.get(`${base}/api/report/${sample.id}`)).status(),
    404,
  );
  console.log(
    "Desktop demo, radar, rewrite comparison, PDF download, and server-side deletion: PASS",
  );

  await page.getByText("Add a job description").click();
  await page
    .getByLabel("Paste the job description")
    .fill("Python and Docker are required.");
  const data = (
    await readFile(path("data/sample/SAMPLE_resume_01.pdf"))
  ).toString("base64");
  const transfer = await page.evaluateHandle((encoded) => {
    const source = Uint8Array.from(atob(encoded), (character) =>
      character.charCodeAt(0),
    );
    const dt = new DataTransfer();
    dt.items.add(
      new File([source], "SAMPLE_resume_01.pdf", { type: "application/pdf" }),
    );
    return dt;
  }, data);
  await page
    .locator("#dropzone")
    .dispatchEvent("drop", { dataTransfer: transfer });
  assert.equal(
    await page.locator("#file-name").innerText(),
    "SAMPLE_resume_01.pdf",
  );
  if (await page.locator("#ocr-option").count())
    assert.ok(await page.locator("#ocr-option").isVisible());
  const apiSpec = await (await page.request.get(`${base}/openapi.json`)).json();
  assert.deepEqual(
    apiSpec.paths["/api/evaluate"].post.requestBody.content[
      "multipart/form-data"
    ].schema.properties.ai_consent.enum,
    ["0", "1"],
  );
  await page.getByRole("button", { name: "Analyze resume" }).click();
  await ready(page);
  assert.match(await page.locator("#jd-result").innerText(), /50%/);
  assert.match(await page.locator("#jd-result").innerText(), /Docker/);
  console.log(
    "Drag-and-drop PDF, real API upload, and keyword comparison: PASS",
  );
  await page.goto(`${base}/docs`);
  await page.getByRole("heading", { name: "ResumeLens API" }).waitFor();
  assert.ok(await page.getByText("/api/evaluate", { exact: true }).isVisible());
  console.log("Local Swagger UI renders the OpenAPI routes: PASS");

  const mobile = await browser.newPage({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 1,
    reducedMotion: "reduce",
  });
  mobile.on("pageerror", (error) => errors.push(error.message));
  await mobile.goto(base);
  assert.equal(
    await mobile.evaluate(() => document.documentElement.scrollWidth),
    390,
  );
  if (capture)
    await mobile.screenshot({
      path: path("docs/screenshots/03-mobile.png"),
      fullPage: true,
    });
  await mobile.getByRole("button", { name: "Run sample review" }).tap();
  await ready(mobile);
  assert.equal(
    await mobile.evaluate(() => document.documentElement.scrollWidth),
    390,
  );
  assert.deepEqual(errors, []);
  console.log(
    "390 px touch viewport, no horizontal overflow, and no page errors: PASS",
  );
} finally {
  await browser.close();
}
