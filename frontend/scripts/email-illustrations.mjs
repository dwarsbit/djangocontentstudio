// Draws the emails' illustrations as PNG files from the admin's SVG
// files, in the light theme's colors on the email card's white:
//
//   npm run build:email-illustrations
//
// Mail clients drop inline SVG and CSS variables, so the emails attach
// these PNG files (content_studio/emails/illustrations, committed).
// Run it after changing one of the pictures below or the light theme's
// colors. Set CHROMIUM_PATH to use a Chromium other than Playwright's.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FRONTEND = path.resolve(HERE, "..");
const SOURCE = path.join(FRONTEND, "src/components/illustrations");
const TARGET = path.resolve(FRONTEND, "../content_studio/emails/illustrations");

// The pictures the emails use (content_studio/emails/__init__.py).
const NAMES = [
  "invite",
  "password",
  "two-factor",
  "new-login",
  "email-changed",
  "test",
  "digest",
];

// The light theme's colors, from the :root block of index.css.
const css = fs.readFileSync(path.join(FRONTEND, "src/index.css"), "utf8");
const root = css.match(/\n:root\s*\{([\s\S]*?)\n\}/)[1];
const tokens = [...root.matchAll(/--([\w-]+)\s*:\s*([^;]+);/g)]
  .map((m) => `--${m[1]}: ${m[2].trim()};`)
  .join("\n");
const rules = fs.readFileSync(path.join(SOURCE, "illustrations.css"), "utf8");

const browser = await chromium.launch(
  process.env.CHROMIUM_PATH
    ? { executablePath: process.env.CHROMIUM_PATH }
    : {},
);
const page = await browser.newPage({ deviceScaleFactor: 2 });
fs.mkdirSync(TARGET, { recursive: true });
for (const name of NAMES) {
  const svg = fs.readFileSync(path.join(SOURCE, `${name}.svg`), "utf8");
  await page.setContent(
    `<style>:root{${tokens}--card:#ffffff}body{margin:0;background:#ffffff}` +
      `.dcs-illustration{width:200px;height:150px}${rules}</style>` +
      `<div class="dcs-illustration">${svg}</div>`,
  );
  await page.evaluate(() => document.fonts.ready);
  await page
    .locator(".dcs-illustration")
    .screenshot({ path: path.join(TARGET, `${name}.png`) });
  console.log(`content_studio/emails/illustrations/${name}.png`);
}
await browser.close();
