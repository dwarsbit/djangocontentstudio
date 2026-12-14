import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, AxiosHeaders } from "axios";
import type { ReactElement } from "react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { toast } from "sonner";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ConfirmDialogProvider } from "@/components/confirm-dialog-provider";
import { Editor } from "@/components/content-editor/editor";
import {
  changedFields,
  clashingFields,
  getEditConflict,
  saveBody,
} from "@/lib/conflicts";
import type { Model, ModelField } from "@/types";
import { FieldType, FieldWidget } from "@/types";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
}));
const useAdminInfoMock = vi.hoisted(() => vi.fn());
const useDiscoverMock = vi.hoisted(() => vi.fn());

vi.mock("@/hooks/use-http", () => ({ useHttp: () => httpMock }));
vi.mock("@/hooks/use-admin-info", () => ({ useAdminInfo: useAdminInfoMock }));
vi.mock("@/hooks/use-discover", () => ({ useDiscover: useDiscoverMock }));
vi.mock("sonner", () => ({
  toast: { error: vi.fn(), success: vi.fn(), info: vi.fn() },
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

function conflictError(data: unknown) {
  return new AxiosError("Conflict", "ERR_BAD_REQUEST", undefined, undefined, {
    status: 409,
    statusText: "Conflict",
    data,
    headers: {},
    config: { headers: new AxiosHeaders() },
  });
}

describe("conflict helpers", () => {
  it("lists the changed fields, leaving out the id and response keys", () => {
    expect(
      changedFields(
        { id: "1", title: "New", body: "Same", __publishing__: {} },
        { id: 1, title: "Old", body: "Same" },
      ),
    ).toEqual(["title"]);
  });

  it("sends the base and the changed fields with the values", () => {
    expect(
      saveBody(
        { title: "New", __saved__: "t1", __kept__: { fields: [] } },
        { title: "Old", __saved__: "t1" },
        ["title"],
      ),
    ).toEqual({
      title: "New",
      __base__: { title: "Old" },
      __changed__: ["title"],
    });
    expect(saveBody({ title: "New" }, null, ["title"])).toEqual({
      title: "New",
    });
  });

  it("finds the fields both changed", () => {
    expect(
      clashingFields(
        ["title", "body", "lead"],
        { title: "Mine", body: "Mine", lead: "Same" },
        { title: "Old", body: "Old", lead: "Old" },
        { title: "Theirs", body: "Old", lead: "Same" },
      ),
    ).toEqual(["title"]);
  });

  it("reads a refused save", () => {
    const saved = { token: "t2", user: { name: "Ben" }, own: false };

    expect(
      getEditConflict(
        conflictError({ conflicts: { title: { current: "x" } }, saved }),
      ),
    ).toEqual({ conflicts: { title: { current: "x" } }, saved });
    expect(getEditConflict(conflictError({ detail: "x" }))).toBeNull();
    expect(getEditConflict(new Error("x"))).toBeNull();
  });
});

const fields: Record<string, ModelField> = {
  id: {
    type: FieldType.UUIDField,
    primary_key: true,
    readonly: true,
    verbose_name: "ID",
  },
  title: { type: FieldType.CharField, verbose_name: "Title", default: "" },
  is_published: {
    type: FieldType.BooleanField,
    verbose_name: "Published",
    default: false,
  },
};

function makeModel(edit: Partial<Model["admin"]["edit"]> = {}): Model {
  return {
    label: "testapp.article",
    verbose_name: "article",
    verbose_name_plural: "articles",
    tenant_field: null,
    admin: {
      is_singleton: false,
      icon: null,
      list: {
        per_page: 10,
        description: "",
        display: [],
        search: false,
        filter: [],
        sortable_by: null,
        actions: [],
      },
      edit: {
        main: [
          {
            label: "",
            formsets: [
              {
                title: "",
                description: "",
                fields: ["title", "is_published"].map((name) => ({
                  type: "field",
                  name,
                  label: null,
                  readonly: false,
                  col_span: 1,
                  widget: null,
                  component_id: "",
                  component_type: "LinkButton",
                  copy: false,
                  icon: "",
                })),
              },
            ],
          },
        ],
        sidebar: [],
        readonly_fields: [],
        prepopulated_fields: {},
        inlines: [],
        ...edit,
      },
      permissions: {
        add_permission: true,
        change_permission: true,
        delete_permission: true,
        view_permission: true,
      },
    },
    fields,
  } as Model;
}

const adminInfo = {
  formats: {},
  widgets: {
    [FieldType.CharField]: { name: FieldWidget.InputWidget },
    [FieldType.BooleanField]: { name: FieldWidget.CheckboxWidget },
  },
  settings: {
    created_at_attr: "created_at",
    created_by_attr: "created_by",
    edited_at_attr: "edited_at",
    edited_by_attr: "edited_by",
    recovery_max_age: 7,
  },
};

function discover(model: Model) {
  return {
    data: {
      dashboard: { widgets: [] },
      extensions: [],
      model_groups: [],
      models: [model],
      user_model: "auth.User",
      multitenancy: { enabled: false, tenant_model: null },
      media_library: {
        enabled: false,
        folders: false,
        models: { media_model: null, folder_model: null },
      },
    },
  };
}

function renderEditor(ui: ReactElement) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const router = createMemoryRouter([{ path: "/", element: ui }]);

  return render(
    <QueryClientProvider client={queryClient}>
      <ConfirmDialogProvider>
        <RouterProvider router={router} />
      </ConfirmDialogProvider>
    </QueryClientProvider>,
  );
}

function serve(...objects: Record<string, unknown>[]) {
  let index = 0;

  httpMock.get.mockImplementation((url: string) => {
    if (url === "/me") {
      return Promise.resolve({ data: { id: 7, username: "editor" } });
    }
    if (url.endsWith("/activity")) {
      return Promise.resolve({ data: [] });
    }
    const object = objects[Math.min(index, objects.length - 1)];
    index += 1;
    return Promise.resolve({ data: object });
  });
}

const BEN = { token: "t2", action: "updated", at: null, own: false };
const BEN_USER = { id: 2, name: "Ben", initials: "B", avatar: null };

describe("Editor edit conflicts", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    localStorage.clear();
    useAdminInfoMock.mockReturnValue({ data: adminInfo });
    useDiscoverMock.mockReturnValue(discover(makeModel()));
  });

  async function changeTitle(value: string) {
    const user = userEvent.setup();
    const title = await screen.findByDisplayValue("Old title");
    await user.clear(title);
    await user.type(title, value);
    return user;
  }

  it("sends what the form was loaded with and what changed", async () => {
    serve({
      id: "abc",
      title: "Old title",
      is_published: false,
      __saved__: "t1",
    });
    httpMock.put.mockResolvedValue({
      data: {
        id: "abc",
        title: "New title",
        is_published: false,
        __saved__: "t3",
      },
    });

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);
    const user = await changeTitle("New title");
    await user.click(screen.getByRole("button", { name: "common.save" }));

    await waitFor(() => expect(httpMock.put).toHaveBeenCalled());
    const [, body] = httpMock.put.mock.calls[0];
    expect(body.__base__).toEqual({
      id: "abc",
      title: "Old title",
      is_published: false,
    });
    expect(body.__changed__).toEqual(["title"]);
    expect(body.__saved__).toBeUndefined();
  });

  it("says which fields kept someone else's value", async () => {
    serve({
      id: "abc",
      title: "Old title",
      is_published: false,
      __saved__: "t1",
    });
    httpMock.put.mockResolvedValue({
      data: {
        id: "abc",
        title: "New title",
        is_published: true,
        __saved__: "t3",
        __kept__: {
          fields: ["is_published"],
          saved: { ...BEN, user: BEN_USER },
        },
      },
    });

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);
    const user = await changeTitle("New title");
    await user.click(screen.getByRole("button", { name: "common.save" }));

    await waitFor(() =>
      expect(toast.info).toHaveBeenCalledWith("conflicts.kept"),
    );
    expect(screen.getByRole("checkbox")).toBeChecked();
  });

  it("asks about a field both changed and saves the editor's pick", async () => {
    serve(
      { id: "abc", title: "Old title", is_published: false, __saved__: "t1" },
      { id: "abc", title: "Their title", is_published: true, __saved__: "t2" },
    );
    httpMock.put
      .mockRejectedValueOnce(
        conflictError({
          conflicts: { title: { current: "Their title" } },
          saved: { ...BEN, user: BEN_USER },
        }),
      )
      .mockResolvedValueOnce({
        data: {
          id: "abc",
          title: "My title",
          is_published: true,
          __saved__: "t3",
        },
      });

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);
    const user = await changeTitle("My title");
    await user.click(screen.getByRole("button", { name: "common.save" }));

    const dialog = await screen.findByTestId("conflict-dialog");
    expect(dialog).toHaveTextContent("conflicts.title");
    expect(toast.error).not.toHaveBeenCalled();
    // The field only Ben changed took his value meanwhile.
    expect(screen.getByRole("checkbox", { hidden: true })).toBeChecked();

    await user.click(screen.getByTestId("use-mine-title"));
    await user.click(screen.getByTestId("conflict-confirm"));

    await waitFor(() => expect(httpMock.put).toHaveBeenCalledTimes(2));
    const [, body] = httpMock.put.mock.calls[1];
    expect(body.title).toBe("My title");
    expect(body.__base__.title).toBe("Their title");
    expect(body.__base__.is_published).toBe(true);
  });

  it("keeps their value when the editor keeps theirs", async () => {
    serve(
      { id: "abc", title: "Old title", is_published: false, __saved__: "t1" },
      { id: "abc", title: "Their title", is_published: false, __saved__: "t2" },
    );
    httpMock.put.mockRejectedValueOnce(
      conflictError({
        conflicts: { title: { current: "Their title" } },
        saved: { ...BEN, user: BEN_USER },
      }),
    );
    httpMock.put.mockResolvedValueOnce({
      data: { id: "abc", title: "Their title", is_published: false },
    });

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);
    const user = await changeTitle("My title");
    await user.click(screen.getByRole("button", { name: "common.save" }));
    await user.click(await screen.findByTestId("conflict-confirm"));

    await waitFor(() => expect(httpMock.put).toHaveBeenCalledTimes(2));
    expect(httpMock.put.mock.calls[1][1].title).toBe("Their title");
  });

  it("shows a newer save from the heartbeat and loads it", async () => {
    useDiscoverMock.mockReturnValue(
      discover({
        ...makeModel(),
        admin: { ...makeModel().admin, presence: true },
      } as Model),
    );
    serve(
      { id: "abc", title: "Old title", is_published: false, __saved__: "t1" },
      { id: "abc", title: "Their title", is_published: true, __saved__: "t2" },
    );
    httpMock.post.mockResolvedValue({
      data: { users: [], saved: { ...BEN, user: BEN_USER } },
    });
    httpMock.delete.mockResolvedValue({});

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);

    expect(await screen.findByTestId("newer-save-banner")).toHaveTextContent(
      "conflicts.banner_title",
    );

    await userEvent.click(
      screen.getByRole("button", { name: "conflicts.get_changes" }),
    );

    expect(await screen.findByDisplayValue("Their title")).toBeInTheDocument();
    expect(screen.queryByTestId("newer-save-banner")).not.toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("conflicts.loaded");
  });

  it("loads an own save from another tab and hides the banner", async () => {
    useDiscoverMock.mockReturnValue(
      discover({
        ...makeModel(),
        admin: { ...makeModel().admin, presence: true },
      } as Model),
    );
    // The loaded object carries no save marker: the banner still goes.
    serve(
      { id: "abc", title: "Old title", is_published: false, __saved__: "t1" },
      { id: "abc", title: "My other title", is_published: false },
    );
    httpMock.post.mockResolvedValue({
      data: { users: [], saved: { ...BEN, own: true, user: BEN_USER } },
    });
    httpMock.delete.mockResolvedValue({});

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);

    expect(await screen.findByTestId("newer-save-banner")).toHaveTextContent(
      "conflicts.banner_title_own",
    );

    await userEvent.click(
      screen.getByRole("button", { name: "conflicts.get_changes" }),
    );

    expect(
      await screen.findByDisplayValue("My other title"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("newer-save-banner")).not.toBeInTheDocument();
    expect(toast.success).toHaveBeenCalledWith("conflicts.loaded_own");
  });

  it("does not show its own save as newer", async () => {
    useDiscoverMock.mockReturnValue(
      discover({
        ...makeModel(),
        admin: { ...makeModel().admin, presence: true },
      } as Model),
    );
    serve({
      id: "abc",
      title: "Old title",
      is_published: false,
      __saved__: "t1",
    });
    httpMock.post.mockResolvedValue({
      data: { users: [], saved: { ...BEN, token: "t1" } },
    });
    httpMock.delete.mockResolvedValue({});

    renderEditor(<Editor modelLabel="testapp.article" id="abc" />);

    await screen.findByDisplayValue("Old title");
    await waitFor(() => expect(httpMock.post).toHaveBeenCalled());
    expect(screen.queryByTestId("newer-save-banner")).not.toBeInTheDocument();
  });
});
