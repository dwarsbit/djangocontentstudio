import { expect, test } from "@playwright/test";

import { login } from "./helpers";

test("the article list offers both views and toggles between them", async ({
  page,
}) => {
  await login(page);
  await page.goto("/admin/content/demo_blog.article");

  // The table is the default view.
  await expect(
    page.getByRole("columnheader", { name: "title", exact: true }),
  ).toBeVisible();

  // Both views are offered: the toggle appears.
  await page.getByTitle("List view").click();

  // The list view renders the resolved display: title, description and
  // the meta badge from the demo's custom get_status_display. Parallel
  // tests add more published articles, so scope to the first badge —
  // the seeded article leads the pk-ordered list.
  const row = page.getByRole("main").getByText("Hello, Content Studio");
  await expect(row).toBeVisible();
  await expect(
    page.getByText("Published", { exact: true }).first(),
  ).toBeVisible();

  // A row opens the editor as its own route.
  await row.click();
  await expect(page).toHaveURL(/\/content\/demo_blog\.article\/\d+$/);
  await expect(page.getByRole("heading", { name: "articles" })).toBeVisible();

  // The back button returns to the list.
  await page.getByRole("button", { name: "Back to the list" }).click();
  await expect(page).toHaveURL(/\/content\/demo_blog\.article$/);

  // Reload keeps the chosen view; the choice is remembered per model.
  await page.getByTitle("List view").click();
  await page.reload();
  await expect(page.getByTitle("List view")).toBeVisible();
  await expect(
    page.getByRole("main").getByText("Hello, Content Studio"),
  ).toBeVisible();
});

test("custom filters and filters across relations narrow the list", async ({
  page,
}) => {
  await login(page);
  await page.goto("/admin/content/demo_blog.article");
  await expect(page.getByText("Tips and tricks for inlines")).toBeVisible();

  // ReachFilter, a custom filter: its options come from the server.
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByRole("menuitem", { name: "Reach" }).click();
  await page
    .getByRole("menuitemcheckbox", { name: "Steady (100 to 999)" })
    .click();
  await page.keyboard.press("Escape");

  await expect(
    page.getByRole("main").getByText("Hello, Content Studio"),
  ).toBeVisible();
  await expect(page.getByText("Tips and tricks for inlines")).toBeHidden();
  await expect(
    page.getByRole("button", { name: /^Reach.*Steady/ }),
  ).toBeVisible();

  await page.getByRole("button", { name: "Clear all filters" }).first().click();

  // review__stars, a number range across the reviews of an article.
  await page.getByRole("button", { name: "Filter", exact: true }).click();
  await page.getByRole("menuitem", { name: "Review stars" }).click();
  await page.getByRole("spinbutton", { name: "Min" }).fill("5");
  await page.keyboard.press("Enter");

  await expect(
    page.getByRole("main").getByText("Hello, Content Studio"),
  ).toBeVisible();
  await expect(page.getByText("Tips and tricks for inlines")).toBeHidden();
});
