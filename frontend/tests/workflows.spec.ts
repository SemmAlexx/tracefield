import { test, expect, type Page } from "@playwright/test";
import { readFile } from "node:fs/promises";
let sourceId = "",
  sourceName = "",
  csrf = "";
const original =
  "id,email,phone,pan_reference,aadhaar_reference\n1,demo@example.test,+1 202 555 0111,AAAAA1234A,9999 1111 2222\n2,second@example.test,,,\n";
async function fixture(
  page: Page,
  name: string,
  content = original,
  kind = "csv",
) {
  const r = await page.request.post("/api/sources", {
    headers: { "X-Tracefield-CSRF": csrf },
    multipart: {
      name,
      kind,
      file: {
        name: "synthetic." + kind,
        mimeType: "application/octet-stream",
        buffer: Buffer.from(content),
      },
    },
  });
  expect(r.ok()).toBeTruthy();
  return r.json();
}
test.beforeEach(async ({ page }, info) => {
  csrf = (await (await page.request.get("/api/session")).json()).csrf;
  sourceName = "Browser " + info.testId;
  sourceId = (await fixture(page, sourceName)).id;
  await page.goto("/");
  await expect(page.locator("h1")).toBeVisible();
  await expect(
    page.getByLabel("Include " + sourceName, { exact: true }),
  ).toBeChecked();
  for (const input of await page.locator(".source-card input").all())
    if ((await input.getAttribute("aria-label")) !== "Include " + sourceName)
      await input.uncheck();
});
async function start(page: Page) {
  const acceptance = page.waitForResponse(
    (response) =>
      response.url().endsWith("/api/runs") &&
      response.request().method() === "POST",
  );
  await page
    .getByRole("button", { name: "Run inventory ↗", exact: true })
    .click();
  const response = await acceptance;
  expect(response.ok()).toBeTruthy();
  const accepted = await response.json();
  await expect(page.locator(".run-banner code")).toContainText(
    accepted.id.slice(0, 10),
  );
  await expect(page.locator(".run-banner .state")).toHaveText("complete", {
    timeout: 15000,
  });
}

async function latest(page: Page) {
  const w = await (await page.request.get("/api/workspace")).json();
  return w.runs.find(
    (r: any) => r.sources.length === 1 && r.sources[0].id === sourceId,
  );
}
async function uploadDialog(
  page: Page,
  content: string,
  name: string,
  kind = "csv",
  version = false,
) {
  if (version)
    await page
      .locator(".source-card")
      .filter({
        has: page.getByRole("heading", { name: sourceName, exact: true }),
      })
      .getByRole("button", { name: "Add version ↗", exact: true })
      .click();
  else {
    await page
      .getByRole("button", { name: "＋ Add snapshot", exact: true })
      .click();
    await page.getByLabel("Source name", { exact: true }).fill(name);
    await page.getByLabel("Source format", { exact: true }).selectOption(kind);
  }
  await page.getByLabel("Snapshot file", { exact: true }).setInputFiles({
    name: "synthetic." + kind,
    mimeType: "application/octet-stream",
    buffer: Buffer.from(content),
  });
  await page
    .getByRole("button", { name: "Validate & retain snapshot ↗", exact: true })
    .click();
}
async function findings(page: Page) {
  await page.getByRole("button", { name: /^Findings / }).click();
}

test("actual CSV inventory produces fully masked evidence", async ({
  page,
}) => {
  await start(page);
  await expect(page.locator(".coverage")).toContainText("2");
  const r = await latest(page);
  expect(r.counts.findings).toBe(5);
  expect(JSON.stringify(r)).not.toContain("demo@example.test");
  await findings(page);
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(5);
  await expect(page.locator(".masked").first()).toHaveText("••••••••");
});
test("unchanged input reuses evidence instead of rereading cells", async ({
  page,
}) => {
  await start(page);
  await start(page);
  const r = await latest(page);
  expect(r.counts.reused).toBe(1);
  expect(r.counts.scanned).toBe(0);
  expect(r.counts.readCells).toBe(0);
  await expect(page.locator(".reuse")).toHaveText("Reused");
});
test("actual uploaded new source appears and can be scanned", async ({
  page,
}) => {
  const name = "Uploaded browser fixture";
  await uploadDialog(page, "email\nuploaded@example.test\n", name);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("heading", { name, exact: true })).toBeVisible();
  await start(page);
  const w = await (await page.request.get("/api/workspace")).json();
  expect(w.runs[0].sources).toHaveLength(2);
  expect(w.runs[0].counts.findings).toBe(6);
});
test("new source version changes the evidence and invalidates old observation identity", async ({
  page,
}) => {
  await start(page);
  const first = await latest(page);
  await uploadDialog(
    page,
    original.replace("demo@example.test", "changed@example.test"),
    sourceName,
    "csv",
    true,
  );
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await start(page);
  const r = await latest(page);
  expect(r.sources[0].version).toBe(2);
  expect(r.counts.scanned).toBe(1);
  expect(r.results[0].change.added).toBe(1);
  expect(r.results[0].change.removed).toBe(1);
  expect(r.evidenceHash).not.toBe(first.evidenceHash);
});
test("malformed upload is refused with no phantom source", async ({ page }) => {
  const before = await page.locator(".source-card").count();
  await uploadDialog(page, "a,a\n1,2\n", "Rejected duplicate columns");
  await expect(page.getByRole("alert")).toContainText("unique");
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(page.locator(".source-card")).toHaveCount(before);
});
test("actual JSONL upload follows its supported adapter", async ({ page }) => {
  await uploadDialog(
    page,
    '{"contact_email":"jsonl@example.test","order_number":"123456789012"}\n',
    "JSONL browser input",
    "jsonl",
  );
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await start(page);
  const w = await (await page.request.get("/api/workspace")).json();
  expect(
    w.runs[0].results.find((s: any) => s.kind === "jsonl").findings,
  ).toHaveLength(1);
});
test("reasoned review persists and private note stays out of exports", async ({
  page,
}) => {
  await start(page);
  await findings(page);
  await page
    .locator(".findings-table tbody tr")
    .first()
    .getByRole("button")
    .click();
  await expect(
    page.getByRole("button", { name: "Save exact decision ↗", exact: true }),
  ).toBeDisabled();
  await page
    .getByLabel("Review note", { exact: true })
    .fill("Private human review text excluded from downloaded evidence.");
  await page
    .getByRole("button", { name: "Save exact decision ↗", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page
    .getByLabel("Review state", { exact: true })
    .selectOption("confirmed");
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(1);
  const r = await latest(page);
  const exportData = await page.request.get("/api/runs/" + r.id + "/export");
  expect(await exportData.text()).not.toContain("Private human review text");
  await page.reload();
  await findings(page);
  await page
    .getByLabel("Review state", { exact: true })
    .selectOption("confirmed");
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(1);
});
test("dismiss and reopen a candidate without changing the source", async ({
  page,
}) => {
  await start(page);
  await findings(page);
  await page
    .locator(".findings-table tbody tr")
    .first()
    .getByRole("button")
    .click();
  await page.getByLabel("Decision", { exact: true }).selectOption("dismissed");
  await page
    .getByLabel("Review note", { exact: true })
    .fill("This synthetic pattern is outside the requested review purpose.");
  await page
    .getByRole("button", { name: "Save exact decision ↗", exact: true })
    .click();
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page
    .getByLabel("Review state", { exact: true })
    .selectOption("dismissed");
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(1);
  await page.locator(".findings-table tbody tr").getByRole("button").click();
  await page.getByLabel("Decision", { exact: true }).selectOption("unreviewed");
  await page
    .getByLabel("Review note", { exact: true })
    .fill("Reopened because the review purpose needs clarification.");
  await page
    .getByRole("button", { name: "Save exact decision ↗", exact: true })
    .click();
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(0);
});
test("pattern and source filtering show actual locations", async ({ page }) => {
  await start(page);
  await findings(page);
  await page
    .getByLabel("Candidate pattern", { exact: true })
    .selectOption("pan");
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(1);
  await expect(page.locator(".findings-table tbody")).toContainText(
    "row:1/pan_reference",
  );
  await page
    .getByLabel("Search source or field", { exact: true })
    .fill("missing field");
  await expect(page.locator(".findings-table tbody tr")).toHaveCount(0);
  await expect(
    page.getByText("No observations match these filters.", { exact: true }),
  ).toBeVisible();
});
test("JSON CSV and portable HTML actually download masked findings", async ({
  page,
}) => {
  await start(page);
  const r = await latest(page);
  for (const format of ["JSON", "CSV", "HTML"]) {
    const next = page.waitForEvent("download");
    await page
      .getByRole("link", { name: format + " evidence ↓", exact: true })
      .click();
    const download = await next;
    const path = await download.path();
    expect(path).toBeTruthy();
    const data = (await readFile(path!)).toString();
    expect(data).not.toContain("demo@example.test");
    if (format === "JSON")
      expect(JSON.parse(data).run.evidenceHash).toBe(r.evidenceHash);
    else expect(data).toContain(sourceName);
  }
});
test("history reopens the exact prior source version", async ({ page }) => {
  await start(page);
  const first = await latest(page);
  await start(page);
  await page.getByRole("button", { name: /^History / }).click();
  await page
    .getByRole("button", { name: "Open inventory " + first.id, exact: true })
    .click();
  await expect(page.locator(".run-banner")).toContainText(
    first.id.slice(0, 10),
  );
  await expect(page.locator(".reuse")).toHaveText("New scan");
});
test("cancelled inventory cannot export complete coverage", async ({
  page,
}) => {
  await uploadDialog(
    page,
    "email\n" + "cancel@example.test\n".repeat(1000),
    sourceName,
    "csv",
    true,
  );
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page
    .getByRole("button", { name: "Run inventory ↗", exact: true })
    .click();
  await page
    .getByRole("button", { name: "Cancel inventory", exact: true })
    .click();
  await expect(page.locator(".run-banner .state")).toHaveText("cancelled", {
    timeout: 10000,
  });
  await expect(page.locator(".export-links a")).toHaveCount(0);
});
test("foreign origin and missing CSRF cannot create inventories", async ({
  page,
}) => {
  const r = await page.request.post("/api/runs", {
    data: {},
    headers: { "X-Tracefield-CSRF": "invalid" },
  });
  expect(r.status()).toBe(403);
  const other = await page.request.post("/api/runs", {
    data: {},
    headers: { "X-Tracefield-CSRF": csrf, Origin: "https://outside.invalid" },
  });
  expect(other.status()).toBe(403);
});
test("three views fit four widths with an eighty-character source name", async ({
  page,
}) => {
  const name = "Source " + "long_name_".repeat(8).slice(0, 73);
  expect(name.length).toBe(80);
  await uploadDialog(page, "email\nwide@example.test\n", name);
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await start(page);
  for (const width of [360, 390, 768, 1440]) {
    await page.setViewportSize({ width, height: 1000 });
    for (const view of ["Inventory ↗", /^Findings /, /^History /]) {
      await page.getByRole("button", { name: view, exact: true }).click();
      await expect(page.locator("h1")).toBeVisible();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth + 1,
        ),
      ).toBe(true);
    }
  }
});
test("public viewer exposes actual native evidence with mutation controls disabled", async ({
  page,
}) => {
  await page.goto("http://127.0.0.1:8893/");
  await expect(page.locator(".recorded-strip")).toContainText(
    "No files are processed on this website",
  );
  await expect(
    page.getByRole("button", { name: "Run inventory ↗", exact: true }),
  ).toBeDisabled();
  await expect(page.locator(".run-banner .state")).toHaveText("complete");
  await expect(page.locator(".coverage")).toContainText("2");
  const snapshot = await (
    await page.request.get("http://127.0.0.1:8893/snapshot.json")
  ).json();
  expect(snapshot.curation.actualNativeEvidence).toBe(true);
  expect(
    snapshot.workspace.runs.some((r: any) => r.state === "interrupted"),
  ).toBe(true);
  expect(snapshot.workspace.runs.some((r: any) => r.state === "failed")).toBe(
    true,
  );
  expect(JSON.stringify(snapshot)).not.toContain("changed@example.test");
});
