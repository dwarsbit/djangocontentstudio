import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StatusPage } from "@/pages/(studio)/status/page";

const httpMock = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }));
const useDiscoverMock = vi.hoisted(() => vi.fn());

const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));

vi.mock("@/hooks/use-http", () => ({ useHttp: () => httpMock }));
vi.mock("sonner", () => ({ toast: toastMock }));
vi.mock("@/hooks/use-discover", () => ({ useDiscover: useDiscoverMock }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
    i18n: { language: "en" },
  }),
}));

const now = new Date().toISOString();

function service(overrides: Record<string, unknown>) {
  return {
    key: "content_studio.database",
    label: "Database",
    group: "Content Studio",
    icon: "ph-bold ph-database",
    status: "ok",
    detail: "PostgreSQL 17.2",
    message: "",
    duration: 3,
    ...overrides,
  };
}

const services = {
  checked_at: now,
  status: "degraded",
  services: [
    service({}),
    service({
      key: "content_studio.email",
      label: "Email",
      status: "unknown",
      detail: "Console backend",
    }),
    service({
      key: "shop.payments",
      label: "Payments",
      group: "Shop",
      icon: null,
      status: "degraded",
      detail: "Mollie",
      message: "Responding slowly.",
      duration: 2400,
    }),
  ],
};

const tasks = {
  connected: true,
  pending: [
    {
      key: null,
      title: "Import articles",
      source: "Magazine",
      status: "QUEUED",
      at: null,
      duration: null,
      error_message: null,
    },
  ],
  finished: [
    {
      key: "shop.tasks.sync_orders",
      title: "Sync orders",
      source: "Shop",
      status: "FAILURE",
      at: now,
      duration: 31,
      error_message: "The shop answered 503",
    },
  ],
  recurring: [
    {
      key: "backups.database",
      title: "Back up database",
      source: "Backups",
      schedule: "Every day at 02:00",
      next_run_at: now,
      last_run_at: now,
      last_status: "SUCCESS",
      error_message: null,
      overdue: true,
    },
  ],
  counts: { pending: 1, failed: 1 },
  errors: [],
};

function command(overrides: Record<string, unknown>) {
  return {
    key: "content_studio.publish",
    label: "Publish scheduled content",
    description: "Record content that went live.",
    group: "Publishing and delivery",
    icon: null,
    confirm: false,
    destructive: false,
    long_running: false,
    command: "content_studio_publish",
    options: [],
    last_run: null,
    ...overrides,
  };
}

const cleanUp = command({
  key: "content_studio.clean_up",
  label: "Clean up old data",
  group: "Clean-up",
  confirm: true,
  destructive: true,
  command: "",
  options: [
    {
      name: "notifications",
      label: "Notifications",
      help: "Read ones older than 90 days",
      type: "boolean",
      default: true,
      counted: true,
      flag: null,
    },
    {
      name: "uploads",
      label: "Unused uploads",
      help: "",
      type: "boolean",
      default: true,
      counted: true,
      flag: null,
    },
  ],
  last_run: {
    status: "failed",
    options: {},
    output: "Something broke.",
    user: "Sam de Vries",
    queued_at: now,
    started_at: now,
    finished_at: now,
    duration: 4,
  },
});

const imageSizes = command({
  key: "content_studio.image_sizes",
  label: "Make image sizes",
  group: "Media library",
  confirm: true,
  long_running: true,
  command: "content_studio_image_sizes",
  options: [
    {
      name: "all",
      label: "Make every size again",
      help: "",
      type: "boolean",
      default: null,
      counted: false,
      flag: "--all",
    },
  ],
});

const maintenance = {
  in_background: false,
  commands: [imageSizes, command({}), cleanUp],
};

function respond(overrides: Record<string, unknown> = {}) {
  const responses: Record<string, unknown> = {
    "/status": services,
    "/status/tasks": tasks,
    "/status/commands": { in_background: false, commands: [] },
    ...overrides,
  };

  httpMock.get.mockImplementation((url: string) =>
    url in responses
      ? Promise.resolve({ data: responses[url] })
      : Promise.reject(new Error(url)),
  );
}

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <StatusPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("StatusPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useDiscoverMock.mockReturnValue({ data: { status: { enabled: true } } });
    respond();
  });

  it("lists the services by group with their status", async () => {
    renderPage();

    const shop = await screen.findByRole("group", { name: "Shop" });
    const payments = within(shop).getByText("Payments").closest("li")!;

    expect(payments).toHaveAttribute("data-status", "degraded");
    expect(payments).toHaveTextContent("Mollie · 2.4 s");
    expect(payments).toHaveTextContent("Responding slowly.");
    expect(payments).toHaveTextContent("status.service_status.degraded");

    const core = screen.getByRole("group", { name: "Content Studio" });

    expect(within(core).getByText("PostgreSQL 17.2 · 3 ms")).toBeVisible();
    // A service that is not checked shows no time and is not counted.
    expect(within(core).getByText("Console backend")).toBeVisible();
    expect(
      screen.getByText('status.services.operational {"count":1,"total":2}'),
    ).toBeVisible();
  });

  it("links a service with a url", async () => {
    respond({
      "/status": {
        ...services,
        services: [
          ...services.services,
          service({
            key: "content_studio.backups",
            label: "Database backups",
            url: "backups",
          }),
        ],
      },
    });
    renderPage();

    expect(
      await screen.findByRole("link", { name: "Database backups" }),
    ).toHaveAttribute("href", "/backups");
    expect(
      screen.queryByRole("link", { name: "Database" }),
    ).not.toBeInTheDocument();
  });

  it("sums up what needs attention", async () => {
    renderPage();

    expect(
      await screen.findByText('status.overview.degraded {"count":1}'),
    ).toBeVisible();
    await waitFor(() =>
      expect(
        screen.getByText(
          /Payments: Responding slowly\. status\.overview\.failed_tasks/,
        ),
      ).toBeVisible(),
    );
  });

  it("filters the recent tasks", async () => {
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByText("Import articles")).toBeVisible();
    expect(screen.getByText("The shop answered 503")).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: /status\.tasks\.filters\.pending/ }),
    );

    expect(screen.getByText("Import articles")).toBeVisible();
    expect(screen.queryByText("Sync orders")).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /status\.tasks\.filters\.finished/ }),
    );

    expect(screen.queryByText("Import articles")).not.toBeInTheDocument();
    expect(screen.getByText("Sync orders")).toBeVisible();
  });

  it("shows a recurring task past its time as due", async () => {
    renderPage();

    const row = (await screen.findByText("Back up database")).closest("li")!;

    expect(row).toHaveAttribute("data-overdue", "true");
    expect(row).toHaveTextContent("Every day at 02:00");
    expect(row).toHaveTextContent("status.recurring.due");
    expect(row).toHaveTextContent("status.recurring.succeeded");
  });

  it("explains that no task backend is connected", async () => {
    respond({
      "/status/tasks": {
        ...tasks,
        connected: false,
        pending: [],
        finished: [],
        recurring: [],
      },
    });
    renderPage();

    expect(
      await screen.findByText("status.tasks.disconnected_title"),
    ).toBeVisible();
    expect(
      screen.queryByText("status.recurring.title"),
    ).not.toBeInTheDocument();
  });

  it("checks again on Refresh", async () => {
    const user = userEvent.setup();
    httpMock.post.mockResolvedValue({
      data: { ...services, status: "ok", services: [service({})] },
    });
    renderPage();

    await screen.findByRole("group", { name: "Shop" });
    await user.click(screen.getByRole("button", { name: "status.refresh" }));

    expect(httpMock.post).toHaveBeenCalledWith("/status/refresh");
    expect(await screen.findByText("status.overview.ok")).toBeVisible();
    expect(
      screen.queryByRole("group", { name: "Shop" }),
    ).not.toBeInTheDocument();
  });

  it("lists the recent errors in email mode", async () => {
    respond({
      "/status/errors": {
        enabled: true,
        errors: [
          {
            id: 1,
            title: "Internal Server Error: /shop/",
            logger: "django.request",
            count: 3,
            first_seen: now,
            last_seen: now,
            read: false,
          },
          {
            id: 2,
            title: "Sync failed",
            logger: "shop.tasks",
            count: 1,
            first_seen: now,
            last_seen: now,
            read: true,
          },
        ],
      },
    });
    renderPage();

    const row = (
      await screen.findByText("Internal Server Error: /shop/")
    ).closest("li")!;

    expect(row).toHaveTextContent("django.request");
    expect(row).toHaveTextContent('status.errors.count {"count":3}');
    expect(screen.getByText("Sync failed").closest("li")).toHaveAttribute(
      "data-read",
      "true",
    );
    expect(
      screen.getByRole("link", { name: "status.errors.all" }),
    ).toHaveAttribute(
      "href",
      "/notifications?event=error_reports.server_error",
    );
  });

  it("leaves the recent errors out outside email mode", async () => {
    respond({ "/status/errors": { enabled: false, errors: [] } });
    renderPage();

    await screen.findByRole("group", { name: "Shop" });
    expect(screen.queryByText("status.errors.title")).not.toBeInTheDocument();
  });

  it("says so when the page is not available", async () => {
    useDiscoverMock.mockReturnValue({ data: { status: { enabled: false } } });
    renderPage();

    expect(await screen.findByText("status.unavailable_title")).toBeVisible();
  });

  it("runs a maintenance command without options at once", async () => {
    respond({ "/status/commands": maintenance });
    httpMock.post.mockResolvedValue({ data: command({}) });
    renderPage();

    const group = await screen.findByRole("group", {
      name: "Publishing and delivery",
    });
    expect(group).toHaveTextContent("status.maintenance.never");
    await userEvent.click(
      within(group).getByRole("button", { name: "status.maintenance.run" }),
    );

    expect(httpMock.post).toHaveBeenCalledWith(
      "/status/commands/content_studio.publish/run",
      { options: {} },
    );
    await waitFor(() => expect(toastMock.success).toHaveBeenCalled());
  });

  it("asks before running a command with options", async () => {
    respond({ "/status/commands": maintenance });
    httpMock.post.mockResolvedValue({ data: imageSizes });
    renderPage();

    const group = await screen.findByRole("group", { name: "Media library" });
    await userEvent.click(
      within(group).getByRole("button", {
        name: "status.maintenance.run_ellipsis",
      }),
    );

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("manage.py content_studio_image_sizes");
    // Runs in the request: a long run may time out.
    expect(dialog).toHaveTextContent("status.maintenance.long_run");

    await userEvent.click(
      within(dialog).getByLabelText("Make every size again"),
    );
    expect(dialog).toHaveTextContent(
      "manage.py content_studio_image_sizes --all",
    );
    await userEvent.click(
      within(dialog).getByRole("button", { name: "status.maintenance.run" }),
    );

    expect(httpMock.post).toHaveBeenCalledWith(
      "/status/commands/content_studio.image_sizes/run",
      { options: { all: true } },
    );
  });

  it("counts what a clean-up would delete", async () => {
    respond({
      "/status/commands": maintenance,
      "/status/commands/content_studio.clean_up/counts": {
        counts: { notifications: 12, uploads: 3 },
      },
    });
    renderPage();

    const group = await screen.findByRole("group", { name: "Clean-up" });
    // The last run failed: its output can be read.
    expect(group).toHaveTextContent("Sam de Vries");
    await userEvent.click(
      within(group).getByRole("button", {
        name: "status.maintenance.show_output",
      }),
    );
    expect(within(group).getByText("Something broke.")).toBeVisible();

    await userEvent.click(
      within(group).getByRole("button", {
        name: "status.maintenance.run_ellipsis",
      }),
    );
    const dialog = await screen.findByRole("dialog");

    await waitFor(() => expect(dialog).toHaveTextContent('"count":15'));
    await userEvent.click(within(dialog).getByLabelText("Notifications"));
    expect(dialog).toHaveTextContent('"count":3');

    // Nothing ticked, nothing to delete.
    await userEvent.click(within(dialog).getByLabelText("Unused uploads"));
    expect(
      within(dialog).getByRole("button", { name: /delete_count/ }),
    ).toBeDisabled();
  });
});
