import { expect, test } from "@playwright/test";

// Needs the API running with AUTH_MODE=local and `python -m app.cli seed-test-users`.
const password = process.env.E2E_TEST_PASSWORD ?? "";

test("viewer signs in and sees no Admin menu", async ({ page }) => {
  test.skip(!password, "E2E_TEST_PASSWORD not set");
  await page.goto("/");
  await page.getByLabel("ADS ID").fill("test_viewer");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("who")).toHaveText("test_viewer");
  await expect(page.getByText("Admin", { exact: true })).toHaveCount(0);
});

test("super admin sees the Admin menu", async ({ page }) => {
  test.skip(!password, "E2E_TEST_PASSWORD not set");
  await page.goto("/");
  await page.getByLabel("ADS ID").fill("test_super_admin");
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Admin", { exact: true })).toBeVisible();
});
