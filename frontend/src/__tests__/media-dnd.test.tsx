import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { canDrop } from "@/components/media-library/media-dnd";
import { MediaLibraryPage } from "@/pages/(studio)/media-library/[model]/page";
import type { MediaFolder, MediaItem, PaginatedResponse } from "@/types";

const http = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  patch: vi.fn(),
}));
const useDiscoverMock = vi.hoisted(() => vi.fn());
const toastMock = vi.hoisted(() => ({
  success: vi.fn(),
  error: vi.fn(),
  loading: vi.fn(),
}));

vi.mock("@/hooks/use-http", () => ({ useHttp: () => http }));
vi.mock("@/hooks/use-discover", () => ({ useDiscover: useDiscoverMock }));
vi.mock("@/hooks/use-media-upload", () => ({
  useMediaUpload: () => ({ uploads: [], start: vi.fn() }),
}));
vi.mock("@/hooks/use-media-tags", () => ({
  useMediaTags: () => ({ data: [] }),
}));
vi.mock("sonner", () => ({ toast: toastMock }));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: Record<string, unknown>) =>
      options ? `${key} ${JSON.stringify(options)}` : key,
    i18n: { language: "en" },
  }),
}));
vi.mock("react-paginate", () => ({ default: { default: () => null } }));

window.HTMLElement.prototype.scrollIntoView = vi.fn();

function discover({
  changeItems = true,
  changeFolders = true,
}: { changeItems?: boolean; changeFolders?: boolean } = {}) {
  const model = (label: string, change: boolean) => ({
    label,
    admin: {
      permissions: {
        add_permission: true,
        change_permission: change,
        delete_permission: true,
        view_permission: true,
      },
    },
  });

  return {
    dashboard: { widgets: [] },
    extensions: [],
    model_groups: [],
    models: [
      model("media.image", changeItems),
      model("media.folder", changeFolders),
    ],
    user_model: "auth.user",
    multitenancy: { enabled: false, tenant_model: null },
    media_library: {
      enabled: true,
      folders: true,
      crop: false,
      properties: null,
      models: { media_model: "media.image", folder_model: "media.folder" },
    },
  };
}

const item = (id: string, name: string): MediaItem => ({
  id,
  folder: null,
  name,
  thumbnail: "",
  file: `/${name}`,
  tags: [],
  alt_text: "",
  type: "file",
  size: 1024,
});

const items = [item("1", "report.pdf"), item("2", "notes.pdf")];

const folders: MediaFolder[] = [
  { id: "10", name: "Photos", parent: null, has_children: false, count: 0 },
  { id: "11", name: "Archive", parent: null, has_children: false, count: 0 },
];

function paginated<T>(results: T[]): PaginatedResponse<T> {
  return {
    pagination: { count: results.length, current: 1, pages: 1 },
    results,
  };
}

// jsdom lays nothing out: the tests give the elements they drop on a
// box, and everything else none.
const boxes = new Map<Element, DOMRect>();
const nowhere = new DOMRect(-1000, -1000, 0, 0);
const originalRect = Element.prototype.getBoundingClientRect;

function placeAt(element: Element, x: number, y: number) {
  // The droppable is the element or one of its parents.
  for (let node: Element | null = element; node; node = node.parentElement) {
    boxes.set(node, new DOMRect(x, y, 100, 20));
  }
}

function folderRow(name: string) {
  return screen.getByRole("button", { name: new RegExp(`^${name}`) });
}

async function drag(source: Element, target: Element) {
  placeAt(target, 500, 500);

  fireEvent.mouseDown(source, { button: 0, clientX: 10, clientY: 10 });
  await act(async () => {
    fireEvent.mouseMove(document, { clientX: 30, clientY: 30 });
  });
  await act(async () => {
    fireEvent.mouseMove(document, { clientX: 520, clientY: 510 });
  });
  await act(async () => {
    fireEvent.mouseUp(document, { clientX: 520, clientY: 510 });
  });
}

function renderPage(options?: Parameters<typeof discover>[0]) {
  useDiscoverMock.mockReturnValue({ data: discover(options) });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });

  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/media-library"]}>
        <Routes>
          <Route path="/media-library" element={<MediaLibraryPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("canDrop", () => {
  const photos = { folder: "10", name: "Photos", ancestors: [] };

  it("moves files to another folder only", () => {
    expect(canDrop({ kind: "items", items: [item("1", "a")] }, photos)).toBe(
      true,
    );
    expect(
      canDrop(
        { kind: "items", items: [{ ...item("1", "a"), folder: "10" }] },
        photos,
      ),
    ).toBe(false);
  });

  it("never moves a folder into itself, its subtree or where it is", () => {
    const folder = { ...folders[0] };

    expect(canDrop({ kind: "folder", folder }, photos)).toBe(false);
    expect(
      canDrop(
        { kind: "folder", folder },
        { folder: "20", name: "Nested", ancestors: ["10"] },
      ),
    ).toBe(false);
    expect(
      canDrop(
        { kind: "folder", folder },
        { folder: null, name: "Root", ancestors: [] },
      ),
    ).toBe(false);
    expect(
      canDrop(
        { kind: "folder", folder },
        { folder: "11", name: "Archive", ancestors: [] },
      ),
    ).toBe(true);
  });
});

describe("Dragging in the media library", () => {
  beforeEach(() => {
    boxes.clear();
    Element.prototype.getBoundingClientRect = function () {
      return boxes.get(this) ?? nowhere;
    };
    http.get.mockReset();
    http.post.mockReset();
    http.patch.mockReset();
    toastMock.success.mockReset();
    toastMock.error.mockReset();
    http.get.mockImplementation((url: string) => {
      if (url === "/media-library/items") {
        return Promise.resolve({ data: paginated(items) });
      }
      if (url === "/media-library/folders") {
        return Promise.resolve({ data: paginated(folders) });
      }
      if (url === "/media-library/folders/path") {
        return Promise.resolve({ data: [] });
      }
      return Promise.reject(new Error(`unexpected GET ${url}`));
    });
    http.post.mockResolvedValue({ data: { count: 1 } });
    http.patch.mockResolvedValue({ data: {} });
    localStorage.clear();
  });

  afterEach(() => {
    Element.prototype.getBoundingClientRect = originalRect;
  });

  it("moves a file dropped on a folder and undoes it from the toast", async () => {
    renderPage();
    const file = await screen.findByText("report.pdf");
    await screen.findByText("Photos");

    await drag(file, folderRow("Photos"));

    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith("/media-library/items/bulk", {
        action: "move",
        ids: ["1"],
        folder: "10",
      }),
    );
    await waitFor(() => expect(toastMock.success).toHaveBeenCalled());

    const [message, { action }] = toastMock.success.mock.calls[0] as [
      string,
      { action: { onClick(): void } },
    ];
    expect(message).toContain("media_library.dnd.moved_items");
    expect(message).toContain('"name":"Photos"');

    act(() => action.onClick());

    await waitFor(() =>
      expect(http.post).toHaveBeenLastCalledWith("/media-library/items/bulk", {
        action: "move",
        ids: ["1"],
        folder: null,
      }),
    );
  });

  it("takes the selection along when a selected file is dragged", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByText("report.pdf");
    await screen.findByText("Photos");

    for (const checkbox of screen.getAllByRole("checkbox", {
      name: "common.select_item",
    })) {
      await user.click(checkbox);
    }

    await drag(screen.getByText("notes.pdf"), folderRow("Archive"));

    await waitFor(() =>
      expect(http.post).toHaveBeenCalledWith("/media-library/items/bulk", {
        action: "move",
        ids: ["1", "2"],
        folder: "11",
      }),
    );
  });

  it("moves a folder dropped on another folder", async () => {
    renderPage();
    await screen.findByText("Photos");

    await drag(folderRow("Archive"), folderRow("Photos"));

    await waitFor(() =>
      expect(http.patch).toHaveBeenCalledWith("/media-library/folders/11", {
        parent: "10",
      }),
    );
  });

  it("drags nothing without the change permission", async () => {
    renderPage({ changeItems: false, changeFolders: false });
    const file = await screen.findByText("report.pdf");
    await screen.findByText("Photos");

    await drag(file, folderRow("Photos"));
    await drag(folderRow("Archive"), folderRow("Photos"));

    expect(http.post).not.toHaveBeenCalled();
    expect(http.patch).not.toHaveBeenCalled();
  });
});
