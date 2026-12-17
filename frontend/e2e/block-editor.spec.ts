import { expect, test } from "@playwright/test";

import { fieldByLabel, login, uniqueSuffix } from "./helpers";

test.beforeEach(async ({ page }) => {
  await login(page);
});

test("the margin + adds a block inside a block too", async ({ page }) => {
  await page.goto("/admin/content/demo_blog.guide/new");
  await fieldByLabel(page, "title").fill(`Guide ${uniqueSuffix()}`);

  const editor = page.locator(".cs-block-editor");

  await editor.click();
  await page.keyboard.type("/collaps");
  await page.keyboard.press("Enter");

  const collapsible = editor.locator(
    '.cs-block[data-block-type="collapsible"]',
  );

  await expect(collapsible).toHaveCount(1);

  const line = collapsible.locator('[data-slot-field="content"] p').first();

  await line.click();
  await page.keyboard.type("Inside the block");
  await line.hover();

  const add = page.getByRole("button", { name: "Add a block" });

  // The pointer crosses the block's padding on its way to the handle.
  await add.hover();
  await add.click();
  await page.getByRole("option", { name: /Columns/ }).click();

  await expect(
    collapsible.locator('.cs-block[data-block-type="columns"]'),
  ).toHaveCount(1);
});
