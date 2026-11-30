import { expect, test } from "@playwright/test";

import { login } from "./helpers";

// The demo's meetup editor limits the city to the chosen country's
// cities (Field("city", limit_choices_to=Q(country=F("country")))).
test.beforeEach(async ({ page }) => {
  await login(page);
  await page.goto("/admin/content/demo_blog.meetup/new");
});

function picker(page: import("@playwright/test").Page, label: string) {
  return page
    .locator("label")
    .filter({ hasText: new RegExp(`^${label}$`, "i") })
    .locator("xpath=following::button[1]");
}

async function choose(
  page: import("@playwright/test").Page,
  label: string,
  option: string,
) {
  await picker(page, label).click();
  await page.getByRole("option", { name: option }).click();
}

test("offers the cities of the chosen country", async ({ page }) => {
  const waiting = page.getByText("Choose Country first");

  await expect(waiting).toBeVisible();

  await choose(page, "country", "Netherlands");
  await expect(waiting).toHaveCount(0);

  await picker(page, "city").click();
  await expect(page.getByRole("option", { name: "Amsterdam" })).toBeVisible();
  await expect(page.getByRole("option", { name: "Ghent" })).toHaveCount(0);
  await page.getByRole("option", { name: "Amsterdam" }).click();

  await expect(picker(page, "city")).toHaveText("Amsterdam");
});

test("clears a city that no longer fits, with a note", async ({ page }) => {
  await choose(page, "country", "Netherlands");
  await choose(page, "city", "Utrecht");

  const checked = page.waitForResponse((response) =>
    response.url().includes("/relations/city"),
  );
  await choose(page, "country", "Belgium");
  await checked;

  await expect(
    page.getByText(
      "Utrecht was cleared: it isn’t available for the chosen Country.",
    ),
  ).toBeVisible();
  await expect(picker(page, "city")).toHaveText("");

  await choose(page, "city", "Ghent");
  await expect(page.getByText(/was cleared/)).toHaveCount(0);
});
