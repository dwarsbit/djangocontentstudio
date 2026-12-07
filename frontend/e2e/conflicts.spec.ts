import { expect, test } from "@playwright/test";

import { fieldByLabel, login, uniqueSuffix } from "./helpers";

/**
 * Two tabs edit the same article: a save keeps the fields the other tab
 * saved meanwhile, a field both changed opens the conflict dialog, and
 * the heartbeat shows a newer save with Load changes.
 */
test("a save never undoes a newer save from another tab", async ({
  page,
  context,
}) => {
  test.setTimeout(90_000);
  const title = `Conflicts ${uniqueSuffix()}`;

  await login(page);
  await page.goto("/admin/content/demo_blog.article/new");
  await fieldByLabel(page, "title").fill(title);
  await fieldByLabel(page, "body").fill("First body.");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page).toHaveURL(/\/content\/demo_blog\.article\/\d+$/);

  const other = await context.newPage();
  await other.goto(page.url());
  await expect(fieldByLabel(other, "title")).toHaveValue(title);

  // The other tab changes the body.
  await fieldByLabel(other, "body").fill("Body from the other tab.");
  await other.getByRole("button", { name: "Save", exact: true }).click();
  await expect(other.getByText("Unsaved changes")).toBeHidden();

  // This tab changes only the title: the other tab's body is kept.
  await fieldByLabel(page, "title").fill(`${title} (first tab)`);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByText(/Kept Body as you, in another tab/),
  ).toBeVisible();
  await expect(fieldByLabel(page, "body")).toHaveValue(
    "Body from the other tab.",
  );

  // The other tab changes the title too: both changed it.
  await fieldByLabel(other, "title").fill(`${title} (other tab)`);
  await other.getByRole("button", { name: "Save", exact: true }).click();
  const dialog = other.getByTestId("conflict-dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByTestId("use-mine-title").click();
  await dialog.getByTestId("conflict-confirm").click();
  await expect(dialog).toBeHidden();
  await expect(fieldByLabel(other, "title")).toHaveValue(
    `${title} (other tab)`,
  );

  // The first tab learns of it from its heartbeat.
  const banner = page.getByTestId("newer-save-banner");
  await expect(banner).toBeVisible({ timeout: 30_000 });
  await banner.getByRole("button", { name: "Load changes" }).click();
  await expect(fieldByLabel(page, "title")).toHaveValue(`${title} (other tab)`);
  await expect(banner).toBeHidden();

  await page.reload();
  await expect(fieldByLabel(page, "title")).toHaveValue(`${title} (other tab)`);
  await expect(fieldByLabel(page, "body")).toHaveValue(
    "Body from the other tab.",
  );
});
