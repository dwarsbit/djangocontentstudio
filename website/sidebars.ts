import type { SidebarsConfig } from "@docusaurus/plugin-content-docs";

export type Item =
  | string
  | {
      type: "category";
      label: string;
      collapsible: boolean;
      collapsed: boolean;
      items: Item[];
    }
  | { type: "link"; label: string; href: string };

const category = (label: string, items: Item[], collapsed = false): Item => ({
  type: "category",
  label,
  collapsible: true,
  collapsed,
  items,
});

const sidebars: { docs: Item[]; guides: Item[] } = {
  // The reference documentation, in four groups: what every project uses,
  // the building blocks you switch on, extending and running it, and the
  // pages you look things up on.
  docs: [
    category("Core", [
      "intro",
      "getting-started",
      "registering-models",
      "list-page",
      "edit-page",
      "widgets",
      "block-fields",
      "dashboard",
      "permissions",
      "authentication",
      "users",
      "profile",
      "multi-tenancy",
      "branding",
      "languages",
      "main-menu",
      "command-palette",
      "presence",
    ]),
    category("Apps", [
      "apps",
      category(
        "Content",
        [
          "media-library",
          "publishing",
          "review",
          "previews",
          "translations",
          "history",
        ],
        true,
      ),
      category("Collaboration", ["comments", "notifications"], true),
      category("Website", ["webhooks", "analytics", "captcha"], true),
      category(
        "Operations",
        [
          "system-status",
          "health-checks",
          "backups",
          "email-activity",
          "audit-log",
          "error-reports",
        ],
        true,
      ),
    ]),
    category("Development", [
      "extensions",
      "custom-widgets",
      "environment-settings",
      "logging",
      "developer-tools",
      "deployment",
      "docker-compose",
      "ai-agents",
    ]),
    category("Reference", [
      "settings",
      "public-api",
      "system-checks",
      "comparison",
      {
        type: "link",
        label: "Changelog",
        href: "https://github.com/dwarsbit/djangocontentstudio/blob/main/CHANGELOG.md",
      },
    ]),
  ],
  // Task walkthroughs that link into the reference documentation.
  guides: [
    "guides/set-up",
    "guides/moving-from-django-admin",
    "guides/forms",
    "guides/displaying-content",
    "guides/deploying",
  ],
};

export default sidebars satisfies SidebarsConfig;
