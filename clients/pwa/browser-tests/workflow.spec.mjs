import { expect, test } from "@playwright/test";
import { mockSession, mockTaskApi, waitForSession } from "./fixtures.mjs";

test("an objective is submitted through the existing session boundary and reaches a terminal result", async ({
  page,
}) => {
  const observations = {};
  await mockSession(page);
  await mockTaskApi(page, observations);
  await page.goto("/pwa/");
  await waitForSession(page);

  await page.locator('.command-grid [data-view="missions"]').click();
  await expect(page.locator("#objective-form")).toBeVisible();
  await page.locator("#objective").fill("Verify the ORQEVIA browser workflow");
  await page.locator("#submit-button").click();

  await expect(page.locator("#active-section")).toBeVisible();
  await expect(page.locator("#task-result")).toContainText("Browser verification result.");
  await expect(page.locator("#task-id")).toContainText("task-browser-verification");
  expect(observations.submitBody).toEqual({
    objective: "Verify the ORQEVIA browser workflow",
    uploaded_artifact_ids: [],
  });
  expect(observations.submitHeaders["x-orqevia-pwa"]).toBe("1");
  expect(observations.submitHeaders["idempotency-key"]).toMatch(/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/);
  expect(observations.submitHeaders.authorization).toBeUndefined();
  expect(observations.submitHeaders.cookie).toBeUndefined();
});


test("starting points cannot replace an existing mission draft", async ({page}) => {
  await mockSession(page);await page.goto("/pwa/?view=missions");await waitForSession(page);
  const objective=page.locator("#objective"),example=page.locator("[data-example]").first();
  await objective.fill("Keep my original research objective");
  await example.click();
  await expect(objective).toHaveValue("Keep my original research objective");
  await expect(page.locator("#message")).toContainText("Your existing draft is preserved");
  await objective.fill("");
  await example.click();
  await expect(objective).toHaveValue(await example.getAttribute("data-example"));
});
for (const [taskState,heading] of [["FAILED","Mission failed"],["CANCELLED","Mission cancelled"],["COMPLETED_WITH_FAILURES","Mission completed with failures"]]) {
  test(`terminal ${taskState} is not presented as a successful mission`, async ({page}) => {
    await mockSession(page);await mockTaskApi(page,{taskState,resultText:"Recorded partial output."});
    await page.goto("/pwa/?view=missions");await waitForSession(page);
    await page.locator("#objective").fill("Review synthetic mission outcome");
    await page.locator("#submit-button").click();
    await expect(page.locator("#active-title")).toHaveText(heading);
    await expect(page.locator("#task-result")).toContainText("Recorded partial output");
    await expect(page.locator("#task-result")).toContainText("Recorded partial output.");
    await expect(page.locator("#progress-track")).toBeHidden();
    await expect(page.locator("#task-state")).toContainText(taskState);
  });
}
