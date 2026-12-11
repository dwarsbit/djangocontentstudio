import { expect, test } from "@playwright/test";

import { fieldByLabel, login } from "./helpers";

// The demo's meetups fall back to their city's host
// (fallbacks = {"host": Fallback("city.host", label="City host")}); the
// seed makes "editor" Amsterdam's host.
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

test("shows the city's host greyed out until a host is picked", async ({
  page,
}) => {
  const host = picker(page, "host");
  const fallback = host.locator('[data-slot="fallback-value"]');

  await choose(page, "country", "Netherlands");
  await choose(page, "city", "Amsterdam");

  await expect(fallback).toContainText("editor");
  await expect(host).toContainText("City host");

  // Utrecht has no host, so there is nothing to fall back to.
  await choose(page, "city", "Utrecht");
  await expect(fallback).toHaveCount(0);

  await choose(page, "city", "Amsterdam");
  await expect(fallback).toContainText("editor");

  await choose(page, "host", "admin");
  await expect(host).toContainText("admin");
  await expect(fallback).toHaveCount(0);
});

test("keeps the host empty on save and still shows the fallback", async ({
  page,
}) => {
  await fieldByLabel(page, "title").fill("Fallback meetup");
  await choose(page, "country", "Netherlands");
  await choose(page, "city", "Amsterdam");

  await page.getByRole("button", { name: "Create", exact: true }).click();
  await expect(page).toHaveURL(/\/content\/demo_blog\.meetup\/\d+$/);

  await expect(
    picker(page, "host").locator('[data-slot="fallback-value"]'),
  ).toContainText("editor");
});

test("shows the title as the SEO title's placeholder", async ({ page }) => {
  await fieldByLabel(page, "title").fill("Typography night");

  await expect(fieldByLabel(page, "SEO title")).toHaveAttribute(
    "placeholder",
    "Typography night",
  );

  await fieldByLabel(page, "SEO title").fill("Type night");
  await expect(fieldByLabel(page, "SEO title")).toHaveValue("Type night");
});
