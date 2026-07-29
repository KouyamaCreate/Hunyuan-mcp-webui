import { test, expect } from "@playwright/test";

test("text to multiview creates a visible job pipeline and downloadable outputs", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("まだアセットがありません")).toBeVisible();

  await page.locator('[data-mode-card="text_to_multiview"]').click();
  await page.locator("#prompt-input").fill("small red robot with rounded shoulders");
  await page.getByTestId("generate-button").click();

  await expect(page.locator("[data-job-view]")).toBeVisible();
  await expect(page.locator("[data-job-status]")).toHaveText("RUNNING");
  await expect(page.locator('[data-stage-id="reference_images_generated"]')).toBeVisible();
  await expect(page.locator('[data-history-list] [data-job-id]')).toHaveCount(1);
  await expect(page.locator("[data-job-status]")).toHaveText("COMPLETED", { timeout: 10000 });
  await expect(page.locator("[data-contract-version]")).toHaveText("schema_version 1.0.0");
  await expect(page.locator("[data-contract-validation]")).toHaveText("VALID v1", { timeout: 10000 });
  await expect(page.getByTestId("artifact-card")).toHaveCount(5);

  const downloadPromise = page.waitForEvent("download");
  await page.locator('[data-action="download"]').last().click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.glb$/);
});

test("a running job can be cancelled and retried", async ({ page }) => {
  await page.goto("/");
  await page.locator('[data-mode-card="text_to_image"]').click();
  await page.locator("#prompt-input").fill("a tiny blue house");
  await page.getByTestId("generate-button").click();
  await expect(page.getByTestId("cancel-button")).toBeVisible();
  await page.getByTestId("cancel-button").click();
  await expect(page.locator("[data-job-status]")).toHaveText("CANCELLED");
  await page.getByTestId("retry-button").click();
  await expect(page.locator("[data-job-status]")).toHaveText("COMPLETED", { timeout: 10000 });
});

test("an input image can be submitted through the image to 3D route", async ({ page }) => {
  await page.goto("/");
  const imageInput = page.locator("#image-input");
  await imageInput.setInputFiles({ name: "reference.png", mimeType: "image/png", buffer: Buffer.from("mock-image") });
  await expect(page.locator("[data-file-name]")).toHaveText("reference.png");
  await page.locator("#prompt-input").fill("keep the rounded silhouette");
  await page.getByTestId("generate-button").click();
  await expect(page.locator("[data-job-status]")).toHaveText("COMPLETED", { timeout: 10000 });
  await expect(page.getByTestId("artifact-card")).toHaveCount(2);
});
