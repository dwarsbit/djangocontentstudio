import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { createMemoryRouter, RouterProvider } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ConfirmDialogProvider } from "@/components/confirm-dialog-provider";
import { ValueDialogProvider } from "@/components/value-dialog-provider";
import { MainMenu } from "@/pages/(studio)/_components/main-menu";
import { ExtensionType } from "@/types";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  delete: vi.fn(),
}));
const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));
const useDiscoverMock = vi.hoisted(() => vi.fn());

vi.mock("@/hooks/use-http", () => ({ useHttp: () => httpMock }));
vi.mock("@/hooks/use-discover", () => ({ useDiscover: useDiscoverMock }));
vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: () => ({ data: undefined }),
}));
const meMock = vi.hoisted(() => ({
  data: undefined as { id: number } | undefined,
}));
vi.mock("@/hooks/use-me", () => ({ useMe: () => meMock }));
vi.mock("sonner", () => ({ toast: toastMock }));
vi.mock("@/components/theme-provider", () => ({
  useTheme: () => ({ theme: "light", setTheme: vi.fn() }),
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

function discover(confirm: string | null = null) {
  return {
    data: {
      extensions: [
        {
          extension_id: "link-1",
          extension_type: ExtensionType.MainMenuLink,
          config: {
            url: "https://example.com",
            label: "Website",
            icon: null,
            color: null,
          },
        },
        {
          extension_id: "button-1",
          extension_type: ExtensionType.MainMenuButton,
          config: {
            label: "Deploy",
            icon: "ph-bold ph-rocket-launch",
            color: null,
            confirm,
          },
        },
      ],
      model_groups: [],
      models: [],
      media_library: { enabled: false },
    },
  };
}

function renderMenu(path = "/") {
  const queryClient = new QueryClient();
  const router = createMemoryRouter(
    [
      {
        path: "*",
        element: (
          <ConfirmDialogProvider>
            <ValueDialogProvider>
              <MainMenu onOpenPalette={vi.fn()} />
            </ValueDialogProvider>
          </ConfirmDialogProvider>
        ),
      },
    ],
    { initialEntries: [path] },
  );

  return render(
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe("Main menu buttons", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
  });

  it("runs a button and shows its message", async () => {
    useDiscoverMock.mockReturnValue(discover());
    httpMock.post.mockResolvedValue({
      data: { message: "Deploying.", value: null },
    });

    renderMenu();
    expect(screen.getByText("Website")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Deploy/ }));

    expect(httpMock.post).toHaveBeenCalledWith("/extensions/button-1/run");
    await waitFor(() =>
      expect(toastMock.success).toHaveBeenCalledWith("Deploying."),
    );
  });

  it("confirms first, and shows a returned value once", async () => {
    useDiscoverMock.mockReturnValue(discover("Rebuild the site?"));
    httpMock.post.mockResolvedValue({
      data: { message: null, value: "build-42" },
    });
    const user = userEvent.setup();

    renderMenu();
    await user.click(screen.getByRole("button", { name: /Deploy/ }));

    expect(await screen.findByText("Rebuild the site?")).toBeInTheDocument();
    expect(httpMock.post).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "common.continue" }));

    expect(await screen.findByText("build-42")).toBeInTheDocument();
    expect(toastMock.success).toHaveBeenCalledWith("button.done");
  });

  it("orders links and buttons by weight, keeping ties in order", () => {
    const link = (id: string, label: string, weight?: number) => ({
      extension_id: id,
      extension_type: ExtensionType.MainMenuLink,
      config: { url: `/${id}`, label, icon: null, color: null, weight },
    });
    useDiscoverMock.mockReturnValue({
      data: {
        ...discover().data,
        extensions: [
          link("docs", "Docs", 10),
          link("blog", "Blog"),
          link("shop", "Shop"),
          {
            extension_id: "deploy",
            extension_type: ExtensionType.MainMenuButton,
            config: {
              label: "Deploy",
              icon: null,
              color: null,
              confirm: null,
              weight: -1,
            },
          },
        ],
      },
    });

    renderMenu();

    const labels = ["Deploy", "Blog", "Shop", "Docs"].map((label) =>
      screen.getByText(label),
    );
    for (let index = 1; index < labels.length; index++) {
      expect(
        labels[index - 1].compareDocumentPosition(labels[index]) &
          Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy();
    }
  });
});

describe("Main menu active item", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    useDiscoverMock.mockReturnValue({
      data: {
        ...discover().data,
        extensions: [],
        model_groups: [
          { name: "Blog", models: ["blog.post", "blog.postcategory"] },
        ],
        models: [
          { label: "blog.post", verbose_name_plural: "posts", admin: {} },
          {
            label: "blog.postcategory",
            verbose_name_plural: "categories",
            admin: {},
          },
        ],
      },
    });
  });

  const current = () =>
    screen
      .getAllByRole("link")
      .filter((link) => link.getAttribute("aria-current") === "page")
      .map((link) => link.textContent);

  it.each([
    ["/content/blog.post", ["posts"]],
    ["/content/blog.post/12", ["posts"]],
    ["/content/blog.post/trash", ["posts"]],
    ["/content/blog.postcategory/3", ["categories"]],
    ["/", ["main_menu.dashboard"]],
  ])("on %s marks %j", (path, expected) => {
    renderMenu(path);
    expect(current()).toEqual(expected);
  });
});

const models = [
  {
    label: "blog.post",
    verbose_name: "post",
    verbose_name_plural: "posts",
    admin: {},
  },
  {
    label: "blog.postcategory",
    verbose_name: "category",
    verbose_name_plural: "categories",
    admin: {},
  },
  {
    label: "shop.order",
    verbose_name: "order",
    verbose_name_plural: "orders",
    admin: {},
  },
];

function nestedDiscover(extra: object = {}) {
  return {
    data: {
      ...discover().data,
      model_groups: [
        {
          name: "content",
          label: "Content",
          models: ["blog.post", "blog.postcategory"],
          items: [
            { type: "model", model: "blog.post" },
            {
              type: "group",
              group: {
                name: "taxonomy",
                label: "Taxonomy",
                icon: null,
                models: ["blog.postcategory"],
                items: [{ type: "model", model: "blog.postcategory" }],
              },
            },
            { type: "extension", extension_id: "link-1" },
          ],
        },
      ],
      models,
      ...extra,
    },
  };
}

describe("Main menu nested groups", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    meMock.data = undefined;
  });

  it("shows subgroups and links inside their group", async () => {
    useDiscoverMock.mockReturnValue(nestedDiscover());
    const user = userEvent.setup();

    renderMenu();

    const subgroup = screen.getByRole("button", { name: "Taxonomy" });
    expect(subgroup).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("link", { name: "categories" }),
    ).toBeInTheDocument();
    // A link placed in a group shows there only.
    expect(screen.getAllByText("Website")).toHaveLength(1);

    await user.click(subgroup);

    expect(
      screen.queryByRole("link", { name: "categories" }),
    ).not.toBeInTheDocument();
    expect(localStorage.getItem("main-menu-group:taxonomy")).toBe("closed");
  });

  it("opens the subgroup holding the current model", () => {
    localStorage.setItem("main-menu-group:taxonomy", "closed");
    useDiscoverMock.mockReturnValue(nestedDiscover());

    renderMenu("/content/blog.postcategory/3");

    expect(screen.getByRole("link", { name: "categories" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("falls back to the group's models without items", () => {
    useDiscoverMock.mockReturnValue({
      data: {
        ...discover().data,
        model_groups: [{ name: "blog", label: "Blog", models: ["blog.post"] }],
        models,
      },
    });

    renderMenu();

    expect(screen.getByRole("link", { name: "posts" })).toBeInTheDocument();
  });

  it("lists a subgroup's models in a menu in the icon rail", async () => {
    localStorage.setItem("main-menu-collapsed", "true");
    useDiscoverMock.mockReturnValue(nestedDiscover());
    const user = userEvent.setup();

    renderMenu();
    await user.click(screen.getByRole("button", { name: "Taxonomy" }));

    expect(
      await screen.findByRole("menuitem", { name: "categories" }),
    ).toHaveAttribute("href", "/content/blog.postcategory");
  });
});

describe("Main menu favorites and recent", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    meMock.data = {
      id: 1,
      username: "ada",
      first_name: "Ada",
      last_name: "L",
      email: "",
    } as never;
  });

  const section = (name: string) =>
    screen.queryByRole("button", { name, expanded: true });

  it("stars a model and keeps it in the browser without the app", async () => {
    useDiscoverMock.mockReturnValue(
      nestedDiscover({ favorites: { enabled: true, stored: false } }),
    );
    const user = userEvent.setup();

    renderMenu();
    expect(section("favorites.title")).not.toBeInTheDocument();

    await user.click(
      screen.getAllByRole("button", { name: "favorites.add_named" })[0],
    );

    expect(section("favorites.title")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "posts" })).toHaveLength(2);
    expect(JSON.parse(localStorage.getItem("favorites:1:")!)).toEqual([
      {
        id: "blog.post:",
        model: "blog.post",
        object_id: null,
        title: "posts",
      },
    ]);

    await user.click(screen.getByRole("button", { name: "favorites.options" }));
    await user.click(
      await screen.findByRole("menuitem", { name: "favorites.remove" }),
    );

    expect(section("favorites.title")).not.toBeInTheDocument();
  });

  it("lists stored favorites with an object's model beside it", async () => {
    useDiscoverMock.mockReturnValue(
      nestedDiscover({ favorites: { enabled: true, stored: true } }),
    );
    httpMock.get.mockResolvedValue({
      data: [
        { id: 4, model: "blog.post", object_id: "12", title: "Hello" },
        { id: 5, model: "gone.model", object_id: null, title: "gone" },
      ],
    });

    renderMenu();

    const link = await screen.findByRole("link", { name: /Hello/ });
    expect(link).toHaveAttribute("href", "/content/blog.post/12");
    expect(link).toHaveTextContent("post");
    expect(httpMock.get).toHaveBeenCalledWith("/favorites");
    // Models the editor no longer sees are left out.
    expect(screen.queryByText("gone")).not.toBeInTheDocument();
  });

  it("lists recent pages, without favorites, up to the limit", () => {
    useDiscoverMock.mockReturnValue(
      nestedDiscover({
        favorites: { enabled: true, stored: false },
        recent: { limit: 2 },
      }),
    );
    localStorage.setItem(
      "favorites:1:",
      JSON.stringify([
        { id: "blog.post:1", model: "blog.post", object_id: "1", title: "One" },
      ]),
    );
    localStorage.setItem(
      "recent-items:1:",
      JSON.stringify([
        { model: "blog.post", id: "1", title: "One", at: 4 },
        { model: "blog.post", id: "2", title: "Two", at: 3 },
        { model: "shop.order", id: "3", title: "Three", at: 2 },
        { model: "blog.post", id: "4", title: "Four", at: 1 },
      ]),
    );

    renderMenu();

    expect(section("main_menu.recent")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: /One/ })).toHaveLength(1);
    expect(screen.getByRole("link", { name: /Two/ })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Three/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: /Four/ }),
    ).not.toBeInTheDocument();
  });

  it("leaves recent pages out when the editor hides them", () => {
    useDiscoverMock.mockReturnValue(
      nestedDiscover({ recent: { limit: 5, stored: true, show: false } }),
    );
    localStorage.setItem(
      "recent-items:1:",
      JSON.stringify([{ model: "blog.post", id: "2", title: "Two", at: 3 }]),
    );

    renderMenu();

    expect(screen.queryByRole("link", { name: /Two/ })).not.toBeInTheDocument();
  });

  it("leaves recent pages out when hidden in this browser", () => {
    useDiscoverMock.mockReturnValue(nestedDiscover({ recent: { limit: 5 } }));
    localStorage.setItem("recent-hidden:1", "[true]");
    localStorage.setItem(
      "recent-items:1:",
      JSON.stringify([{ model: "blog.post", id: "2", title: "Two", at: 3 }]),
    );

    renderMenu();

    expect(screen.queryByRole("link", { name: /Two/ })).not.toBeInTheDocument();
  });

  it("leaves recent pages out of the icon rail", () => {
    localStorage.setItem("main-menu-collapsed", "true");
    useDiscoverMock.mockReturnValue(nestedDiscover({ recent: { limit: 5 } }));
    localStorage.setItem(
      "recent-items:1:",
      JSON.stringify([{ model: "blog.post", id: "2", title: "Two", at: 3 }]),
    );

    renderMenu();

    expect(screen.queryByRole("link", { name: "Two" })).not.toBeInTheDocument();
  });
});
