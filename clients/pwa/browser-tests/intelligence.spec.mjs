import { expect, test } from "@playwright/test";
import { mockSession, waitForSession } from "./fixtures.mjs";

for (const width of [320, 390, 1440]) {
test(`God’s Eye at ${width}px loads records without auto-starting WebGL`, async ({
  page,
}) => {
  await mockSession(page);
  await page.route(/\/api\/orqevia\/intelligence\/health(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true }),
    }),
  );
  await page.route(/\/api\/orqevia\/intelligence\/geo\/events(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        records: [
          {
            event_id: "compact-safety-fixture",
            place: "Compact fixture",
            magnitude: 5,
            location: { lat: 1.35, lon: 103.82 },
            source_url: "https://earthquake.usgs.gov/example",
            observed_at: "2026-10-20T08:00:00Z",
            ingested_at: "2026-10-20T08:05:00Z",
          },
          ...Array.from({ length: 44 }, (_, index) => ({
            event_id: "observation-" + (index + 1),
            place: "Observation " + (index + 1),
            magnitude: 4,
            location: { lat: 1.35, lon: 103.82 },
            source_url: "https://earthquake.usgs.gov/example",
            observed_at: "2026-10-20T08:00:00Z",
            ingested_at: "2026-10-20T08:05:00Z",
          })),
        ],
      }),
    }),
  );
  await page.route(/\/api\/orqevia\/intelligence\/detection\/alerts(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ alerts: [] }),
    }),
  );
  for (const endpoint of ["sources", "history/timeline"]) {
    await page.route(
      new RegExp(`/api/orqevia/intelligence/${endpoint}(?:\\?.*)?$`),
      (route) =>
        route.fulfill({
          status: 200,
          contentType: "application/json",
          body: JSON.stringify({}),
        }),
    );
  }
  await page.route(/\/interface\/v1\/telemetry(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        observed_at: new Date().toISOString(),
        freshness_seconds: 60,
        agents: [],
        metrics: [],
      }),
    }),
  );
  await page.route(/\/pwa\/agent-readiness\.json(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ agents: {} }),
    }),
  );
  await page.route(/\/pwa\/vendor\/maplibre-gl\.mjs(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 503,
      contentType: "text/plain",
      body: "controlled map asset failure",
    }),
  );

  await page.route(/\/api\/orqevia\/intelligence\/rag\/retrieve(?:\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        status: "GROUNDED",
        results: [
          { passage: "Source reports a temperature of 26 C.", source: "https://example.org/evidence", doc_version: 2, observed_at: "2026-10-20T08:00:00Z" },
          { passage: "<script>untrusted fixture</script>", source: "javascript:alert(1)" },
        ],
      }),
    }),
  );

  await page.setViewportSize({ width, height: 844 });
  await page.goto("/pwa/");
  await waitForSession(page);
  await page.locator('.command-grid [data-view="intelligence"]').click();

  await expect(page.locator("#intelligence-title")).toHaveText("GOD’S EYE · Connected observations & geographic tools");
  await expect(page.locator("#intelligence-state")).toHaveAttribute("data-state", "ready");
  await expect(
    page.locator("#intelligence-content summary").filter({ hasText: "Compact fixture" }),
  ).toBeVisible();
  await expect(
    page.getByText("Interactive map startup is paused until requested", {
      exact: false,
    }),
  ).toBeVisible();
  const more = page.getByRole("button", { name: "Show more observations" });
  await expect(page.getByText("Showing 20 of 45 returned observations")).toBeVisible();
  await expect(page.locator("#intelligence-content summary").filter({ hasText: "Observation 44" })).toHaveCount(0);
  await more.focus();
  await more.press("Enter");
  await expect(page.getByText("Showing 40 of 45 returned observations")).toBeVisible();
  await more.press("Enter");
  const count = page.getByText("Showing 45 of 45 returned observations");
  await expect(count).toBeVisible();
  await expect(count).toBeFocused();
  await expect(more).toBeHidden();
  await expect(page.locator("#intelligence-content summary").filter({ hasText: "Observation 44" })).toBeVisible();

  await page.getByLabel("Search stored knowledge").fill("temperature");
  await page.getByRole("button", { name: "Retrieve", exact: true }).click();
  await expect(page.getByText("Source reports a temperature of 26 C.", { exact: true })).toBeVisible();
  await expect(page.getByText("<script>untrusted fixture</script>", { exact: true })).toBeVisible();
  await expect(page.getByRole("link", { name: "Open cited source for passage 1" })).toHaveAttribute("href", "https://example.org/evidence");
  await expect(page.getByRole("link", { name: "Open cited source for passage 2" })).toHaveCount(0);
  const raw = page.locator("#intelligence-content details").filter({ has: page.locator("summary", { hasText: "Inspect original retrieval response" }) });
  await expect(raw).toHaveCount(1);
  await expect(raw.locator("pre")).toBeHidden();
  await raw.locator("summary").click();
  await expect(raw.locator("pre")).toBeVisible();

  const mapButton = page.getByRole("button", { name: "Show interactive map" });
  await expect(mapButton).toBeVisible();
  await mapButton.click();
  await expect(page.getByText("Interactive map unavailable", { exact: false })).toBeVisible();
  await expect(page.locator("#intelligence-workspace")).toBeVisible();
});

}
