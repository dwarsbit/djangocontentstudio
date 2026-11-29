import { expect, test } from "@playwright/test";

import { login } from "./helpers";

// The demo's custom widget and format live in
// demo/blog/static/blog/studio/components.js, loaded on first use.

test("a custom widget loads on first use and blocks invalid input", async ({
  page,
}) => {
  const scripts: string[] = [];
  page.on("request", (request) => {
    if (request.url().includes("blog/studio/components.js")) {
      scripts.push(request.url());
    }
  });

  await login(page);
  // The dashboard shows no custom widget: the script stays unloaded.
  expect(scripts).toHaveLength(0);

  await page.goto("/admin/content/demo_blog.sitesettings");

  const handle = page.getByRole("textbox", { name: "fediverse handle" });
  await expect(handle).toBeVisible();
  expect(scripts).toHaveLength(1);

  const saves: string[] = [];
  page.on("request", (request) => {
    if (["PUT", "POST", "PATCH"].includes(request.method())) {
      saves.push(request.url());
    }
  });

  await handle.fill("not a handle");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByText("Enter a handle like @you@example.social."),
  ).toBeVisible();
  expect(saves).toHaveLength(0);

  await handle.fill("demo@example.social");
  await expect(page.getByText("Valid", { exact: true })).toBeVisible();

  const saved = page.waitForResponse(
    (response) =>
      response.url().includes("demo_blog.sitesettings") &&
      ["PUT", "POST", "PATCH"].includes(response.request().method()),
  );
  await page.getByRole("button", { name: "Save", exact: true }).click();
  const response = await saved;

  expect(response.ok()).toBe(true);
  expect(await response.json()).toMatchObject({
    fediverse_handle: "@demo@example.social",
  });
});

test("a custom format shows in the table", async ({ page }) => {
  await login(page);
  await page.goto("/admin/content/demo_blog.category");

  await expect(
    page.getByRole("columnheader", { name: "Articles" }),
  ).toBeVisible();
  await expect(page.getByTestId("bar-fill").first()).toBeVisible();
});
