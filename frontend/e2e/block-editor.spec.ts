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

test("focus mode shows a block's tab on hover", async ({ page }) => {
  await page.goto("/admin/content/demo_blog.guide/new");
  await fieldByLabel(page, "title").fill(`Guide ${uniqueSuffix()}`);
  await page.locator(".cs-block-editor").click();
  await page.keyboard.type("/callout");
  await page.keyboard.press("Enter");
  await page.keyboard.type("In a panel");

  await page.getByRole("button", { name: "Focus mode" }).click();

  const callout = page
    .getByRole("dialog")
    .locator('.cs-block[data-block-type="callout"]');

  await callout.hover();
  await expect(callout).toHaveClass(/cs-hover/);
});

test("columns stack on a phone and tabs stay clear of the buttons", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/admin/content/demo_blog.guide/new");
  await fieldByLabel(page, "title").fill(`Guide ${uniqueSuffix()}`);

  const editor = page.locator(".cs-block-editor");

  await editor.click();
  await page.keyboard.type("/columns");
  await page.keyboard.press("Enter");

  const columns = editor.locator('.cs-block[data-block-type="columns"]');
  const left = columns.locator('[data-slot-field="left"]');
  const right = columns.locator('[data-slot-field="right"]');

  await left.locator("p").first().click();
  await page.keyboard.type("/callout");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Narrow");

  const leftBox = (await left.boundingBox())!;
  const rightBox = (await right.boundingBox())!;

  expect(rightBox.y).toBeGreaterThanOrEqual(leftBox.y + leftBox.height);

  const callout = left.locator('.cs-block[data-block-type="callout"]');

  await callout.hover();
  await expect(callout).toHaveClass(/cs-hover/);

  const tab = (await callout.locator(".cs-block-tab").boundingBox())!;
  const actions = (await callout
    .locator(".cs-block-chrome > div")
    .boundingBox())!;

  expect(tab.x + tab.width).toBeLessThanOrEqual(actions.x);
});
