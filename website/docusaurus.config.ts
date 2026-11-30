import { readFileSync } from "node:fs";

import type { Config } from "@docusaurus/types";
import type * as Preset from "@docusaurus/preset-classic";

import checkYaml from "./plugins/check-yaml";
import llmsTxt from "./plugins/llms-txt";
import sidebars, { type Item } from "./sidebars";

// Every doc ID in a sidebar, in reading order, for llms.txt.
function docIds(items: Item[]): string[] {
  return items.flatMap((item) => {
    if (typeof item === "string") return [item];
    if (item.type === "category") return docIds(item.items);
    return [];
  });
}

// The released version, which the Release workflow writes to pyproject.toml
// before it redeploys the website.
const pyproject = readFileSync(new URL("../pyproject.toml", import.meta.url), "utf8");
const version = pyproject.match(/^version = "(.+)"$/m)![1];
const releaseUrl = `https://github.com/dwarsbit/djangocontentstudio/releases/tag/v${version}`;

const config: Config = {
  title: "Django Content Studio",
  tagline: "A modern Django admin alternative, batteries included",
  favicon: "img/favicon.svg",
  url: "https://djangocontentstudio.org",
  baseUrl: "/",
  organizationName: "dwarsbit",
  projectName: "djangocontentstudio",
  onBrokenLinks: "throw",
  markdown: {
    hooks: {
      onBrokenMarkdownLinks: "warn",
    },
  },
  trailingSlash: false,
  customFields: { version, releaseUrl },
  themes: [],
  plugins: [
    checkYaml,
    [
      llmsTxt,
      {
        summary:
          "A modern alternative to the classic Django admin, with batteries " +
          "included. Register a plain Django model and editors get a list " +
          "page, an edit page with dedicated widgets, a dashboard and a " +
          "media library, all configured in Python.",
        details: [
          "Content Studio is configured in Python: a studio (a `ModelStudio` " +
            "subclass registered with `content_studio.register` in an app's " +
            "`admin.py`) per model, and a site (a `ContentStudioSite` " +
            "subclass, named by the `ADMIN_SITE` setting) for the dashboard, " +
            "menus and extensions. Only the names on the Public API page are " +
            "supported. Custom widgets and formats are (`CustomWidget`, " +
            "`CustomFormat`); custom component and dashboard widget types are " +
            "not. Run `python manage.py check` after a change: the system " +
            "checks report most configuration mistakes.",
          "Next to the admin itself, Content Studio provides the building " +
            "blocks of a CMS as apps you switch on: a media library, drafts " +
            "with scheduled publishing, review and approval, previews and " +
            "shared draft links, translated content, history with restore, " +
            "comments, notifications, webhooks, analytics, a captcha, and " +
            "operations pages for system status, health checks, backups, " +
            "email activity, an audit log and error reports. The Apps page " +
            "lists them all.",
        ],
        docs: [
          ...docIds(sidebars.docs as Item[]),
          ...docIds(sidebars.guides as Item[]),
        ],
        optional: ["comparison"],
        skillsDir: "skills",
      },
    ],
    [
      "@docusaurus/plugin-client-redirects",
      {
        redirects: [
          { from: "/docs/content/registering-models", to: "/docs/registering-models" },
          { from: "/docs/content/block-fields", to: "/docs/block-fields" },
          { from: "/docs/forms/widgets", to: "/docs/widgets" },
          { from: "/docs/forms/form-sets", to: "/docs/edit-page" },
          { from: "/docs/security", to: "/docs/deployment" },
          { from: "/docs/category/content", to: "/docs/registering-models" },
          { from: "/docs/category/widgets--forms", to: "/docs/widgets" },
        ],
      },
    ],
  ],
  themeConfig: {
    colorMode: {
      defaultMode: "light",
      respectPrefersColorScheme: true,
    },
    navbar: {
      title: "Django Content Studio",
      logo: {
        alt: "Django Content Studio",
        src: "img/logo.svg",
      },
      items: [
        {
          type: "html",
          position: "left",
          value: `<a class="dcs-version" href="${releaseUrl}" title="Release notes for v${version}">v${version}</a>`,
        },
        {
          type: "docSidebar",
          sidebarId: "docs",
          label: "Docs",
          position: "left",
        },
        {
          type: "docSidebar",
          sidebarId: "guides",
          label: "Guides",
          position: "left",
        },
        {
          href: "https://djangoheadless.org",
          label: "Django Headless",
          position: "right",
        },
        {
          href: "https://github.com/dwarsbit/djangocontentstudio",
          label: "GitHub",
          position: "right",
        },
        {
          href: "https://pypi.org/project/django-content-studio/",
          label: "PyPI",
          position: "right",
        },
      ],
    },
    footer: {
      style: "dark",
      copyright: `Copyright © ${new Date().getFullYear()} Leon van der Grient. Built with Django and Docusaurus.`,
      links: [
        {
          title: "Docs",
          items: [
            { label: "Introduction", to: "/docs/intro" },
            { label: "Guides", to: "/docs/guides/set-up" },
            { label: "Getting started", to: "/docs/getting-started" },
            { label: "Apps", to: "/docs/apps" },
            { label: "Deployment", to: "/docs/deployment" },
            { label: "Settings reference", to: "/docs/settings" },
          ],
        },
        {
          title: "Project",
          items: [
            {
              label: "GitHub",
              href: "https://github.com/dwarsbit/djangocontentstudio",
            },
            {
              label: "PyPI",
              href: "https://pypi.org/project/django-content-studio/",
            },
            {
              label: "Changelog",
              href: "https://github.com/dwarsbit/djangocontentstudio/blob/main/CHANGELOG.md",
            },
          ],
        },
        {
          title: "Related",
          items: [
            {
              label: "Django Headless",
              href: "https://djangoheadless.org",
            },
          ],
        },
      ],
    },
    prism: {
      additionalLanguages: ["python", "bash", "json", "docker"],
    },
  },
  presets: [
    [
      "classic",
      {
        docs: {
          routeBasePath: "docs",
          sidebarPath: "./sidebars.ts",
          editUrl:
            "https://github.com/dwarsbit/djangocontentstudio/edit/main/website/",
          showLastUpdateTime: true,
        },
        blog: false,
        theme: {
          customCss: "./src/css/custom.css",
        },
      } satisfies Preset.Options,
    ],
  ],
};

export default config;
