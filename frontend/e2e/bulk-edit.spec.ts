import { expect, test } from "@playwright/test";

import { fieldByLabel, login, rowByText, uniqueSuffix } from "./helpers";

test("sets a field on the selected articles", async ({ page }) => {
  await login(page);
  const suffix = uniqueSuffix();
  const titles = [`E2E bulk A ${suffix}`, `E2E bulk B ${suffix}`];

  // Articles of their own, so parallel tests keep theirs.
  for (const title of titles) {
    await page.goto("/admin/content/demo_blog.article/new");
    await fieldByLabel(page, "title").fill(title);
    await page.getByRole("button", { name: "Create" }).click();
    await expect(page).toHaveURL(/\/content\/demo_blog\.article\/\d+$/);
  }

  await page.goto("/admin/content/demo_blog.article");
  await page.getByPlaceholder("Search", { exact: true }).fill(suffix);
  // A new search clears the selection: select once it applies.
  await expect(page).toHaveURL(/search=/);

  for (const title of titles) {
    const row = rowByText(page, title);
    await expect(row).toBeVisible();
    await row.getByRole("checkbox", { name: "Select row" }).click();
  }

  // The icon font's glyph is part of the button's name.
  await page.getByRole("button", { name: /^\W*Edit$/ }).click();
  const dialog = page.getByRole("dialog", { name: "Edit 2 items" });
  await expect(dialog).toBeVisible();

  await dialog.getByRole("combobox", { name: "Field" }).click();
  await page.getByRole("option", { name: "Featured" }).click();
  await expect(dialog.getByText("Now: No (2)")).toBeVisible();
  await dialog.getByRole("checkbox").click();
  await dialog.getByRole("button", { name: "Save 2 items" }).click();

  await expect(page.getByText("Changed 2 items")).toBeVisible();
  await expect(dialog).toBeHidden();

  for (const title of titles) {
    await expect(
      rowByText(page, title).getByRole("switch", { name: "featured" }),
    ).toBeChecked();
  }
});
