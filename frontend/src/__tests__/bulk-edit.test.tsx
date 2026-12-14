import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { AxiosError, type AxiosResponse } from "axios";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BulkEditDialog } from "@/components/bulk-edit-dialog";
import { getBulkEditFormField, getCurrentValues } from "@/lib/bulk-edit";
import { FieldType, FieldWidget, type Model, type Resource } from "@/types";

const httpMock = vi.hoisted(() => ({ post: vi.fn() }));
const toastMock = vi.hoisted(() => ({ success: vi.fn(), error: vi.fn() }));

vi.mock("@/hooks/use-http", () => ({ useHttp: () => httpMock }));

// The English strings, with i18next's plural keys and interpolation.
vi.mock("react-i18next", async () => {
  const en = (await import("../../public/locales/en/translation.json"))
    .default as Record<string, unknown>;
  const lookup = (key: string) =>
    key
      .split(".")
      .reduce<unknown>(
        (node, part) => (node as Record<string, unknown> | undefined)?.[part],
        en,
      );
  const t = (key: string, options: Record<string, unknown> = {}) => {
    const plural =
      options.count === undefined
        ? undefined
        : lookup(`${key}_${options.count === 1 ? "one" : "other"}`);
    const text = (plural ?? lookup(key) ?? key) as string;

    return text.replace(/{{(\w+)}}/g, (_, name) => String(options[name]));
  };

  return {
    useTranslation: () => ({ t, i18n: { language: "en" } }),
  };
});
vi.mock("sonner", () => ({ toast: toastMock }));
vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: () => ({
    data: {
      formats: {},
      widgets: {
        [FieldType.CharField]: { name: FieldWidget.InputWidget },
        [FieldType.TextField]: { name: FieldWidget.TextAreaWidget },
      },
      settings: {},
    },
  }),
}));

const MODEL = {
  label: "testapp.article",
  verbose_name: "article",
  verbose_name_plural: "articles",
  tenant_field: null,
  admin: {
    is_singleton: false,
    icon: null,
    list: {
      per_page: 20,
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
              fields: [
                {
                  type: "field",
                  name: "status",
                  label: "Workflow status",
                  readonly: false,
                  col_span: 1,
                  widget: null,
                  when: { field: "title", lookup: "exact", value: "x" },
                },
              ],
            },
          ],
        },
      ],
      sidebar: [],
      inlines: [],
    },
    permissions: {
      add_permission: true,
      change_permission: true,
      delete_permission: true,
      view_permission: true,
    },
  },
  fields: {
    status: {
      type: FieldType.CharField,
      required: true,
      verbose_name: "Status",
      choices: [
        ["draft", "Draft"],
        ["published", "Published"],
      ],
    },
    summary: {
      type: FieldType.TextField,
      required: false,
      verbose_name: "Summary",
    },
    categories: {
      type: FieldType.ManyToManyField,
      required: false,
      verbose_name: "Categories",
    },
  },
} as unknown as Model;

const ROWS = [
  { id: "1", __str__: "A", status: "draft" },
  { id: "2", __str__: "B", status: "draft" },
  { id: "3", __str__: "C", status: "published" },
] as unknown as Resource[];

// Radix's select asks for layout jsdom does not have.
window.HTMLElement.prototype.scrollIntoView = vi.fn();
window.HTMLElement.prototype.hasPointerCapture = vi.fn(() => false);
window.HTMLElement.prototype.releasePointerCapture = vi.fn();

const LABELS = { empty: "Empty", yes: "Yes", no: "No" };

describe("getCurrentValues", () => {
  it("counts what the selected rows hold, most common first", () => {
    expect(
      getCurrentValues(MODEL, "status", false, ["1", "2", "3"], ROWS, LABELS),
    ).toEqual([
      { label: "Draft", count: 2 },
      { label: "Published", count: 1 },
    ]);
  });

  it("tells nothing for rows on another page or columns not shown", () => {
    expect(
      getCurrentValues(MODEL, "status", false, ["1", "9"], ROWS, LABELS),
    ).toBeNull();
    expect(
      getCurrentValues(MODEL, "summary", false, ["1"], ROWS, LABELS),
    ).toBeNull();
  });

  it("tells nothing for many-to-many fields", () => {
    expect(
      getCurrentValues(MODEL, "categories", true, ["1"], ROWS, LABELS),
    ).toBeNull();
  });

  it("names related objects and empty values", () => {
    const rows = [
      { id: "1", __str__: "A", author: { id: 4, __str__: "Ann" } },
      { id: "2", __str__: "B", author: null },
    ] as unknown as Resource[];

    expect(
      getCurrentValues(MODEL, "author", false, ["1", "2"], rows, LABELS),
    ).toEqual([
      { label: "Ann", count: 1 },
      { label: "Empty", count: 1 },
    ]);
  });
});

describe("getBulkEditFormField", () => {
  it("uses the edit page's field without its condition", () => {
    const field = getBulkEditFormField(MODEL, "status");

    expect(field.label).toBe("Workflow status");
    expect(field.when).toBeNull();
  });

  it("falls back to the model field for fields not on the form", () => {
    const field = getBulkEditFormField(MODEL, "summary");

    expect(field.name).toBe("summary");
    expect(field.widget).toBeNull();
  });
});

function renderDialog(
  props: Partial<React.ComponentProps<typeof BulkEditDialog>> = {},
) {
  const onDone = vi.fn();
  const onOpenChange = vi.fn();

  render(
    <QueryClientProvider client={new QueryClient()}>
      <BulkEditDialog
        open
        onOpenChange={onOpenChange}
        model={MODEL}
        fields={["status", "summary", "categories"]}
        many={["categories"]}
        ids={["1", "2", "3"]}
        rows={ROWS}
        onDone={onDone}
        {...props}
      />
    </QueryClientProvider>,
  );

  return { onDone, onOpenChange };
}

async function pickField(name: string, index = 0) {
  const user = userEvent.setup();
  await user.click(screen.getAllByRole("combobox", { name: "Field" })[index]);
  await user.click(await screen.findByRole("option", { name }));
}

describe("BulkEditDialog", () => {
  beforeEach(() => {
    httpMock.post.mockReset();
    toastMock.success.mockReset();
  });

  it("saves the picked field on the selection", async () => {
    httpMock.post.mockResolvedValue({ data: { count: 3 } });
    const { onDone } = renderDialog();

    expect(screen.getByText("Edit 3 items")).toBeInTheDocument();
    const save = screen.getByRole("button", { name: "Save 3 items" });
    expect(save).toBeDisabled();

    await pickField("Summary");
    await userEvent.type(screen.getByRole("textbox"), "Short");
    await userEvent.click(save);

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/content/testapp.article/bulk",
        {
          action: "edit",
          ids: ["1", "2", "3"],
          data: { values: { summary: "Short" }, modes: {} },
        },
      ),
    );
    expect(toastMock.success).toHaveBeenCalledWith("Changed 3 items");
    expect(onDone).toHaveBeenCalled();
  });

  it("shows what the selection holds now", async () => {
    renderDialog();

    await pickField("Status");

    expect(screen.getByTestId("bulk-edit-now")).toHaveTextContent(
      "Now: Draft (2), Published (1)",
    );
  });

  it("adds fields, each picked once", async () => {
    renderDialog();

    await pickField("Summary");
    await userEvent.click(screen.getByRole("button", { name: "Add field" }));
    await userEvent.click(
      screen.getAllByRole("combobox", { name: "Field" })[1],
    );

    expect(
      screen.queryByRole("option", { name: "Summary" }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "Status" })).toBeInTheDocument();
  });

  it("sends the many-to-many mode", async () => {
    httpMock.post.mockResolvedValue({ data: { count: 1 } });
    renderDialog({ fields: ["categories"] });

    await pickField("Categories");
    await userEvent.click(screen.getByRole("radio", { name: "Remove" }));
    await userEvent.click(screen.getByRole("button", { name: "Save 3 items" }));

    await waitFor(() => expect(httpMock.post).toHaveBeenCalled());
    expect(httpMock.post.mock.calls[0][1].data.modes).toEqual({
      categories: "remove",
    });
  });

  it("lists the objects that refused the values and stays open", async () => {
    httpMock.post.mockRejectedValue(
      new AxiosError("Bad", "400", undefined, undefined, {
        status: 400,
        data: {
          non_field_errors: [
            "Nothing was saved: 1 items could not be changed.",
          ],
          objects: [{ id: "2", __str__: "B", errors: ["Not allowed."] }],
        },
      } as AxiosResponse),
    );
    const { onDone, onOpenChange } = renderDialog();

    await pickField("Summary");
    await userEvent.click(screen.getByRole("button", { name: "Save 3 items" }));

    expect(
      await screen.findByText(
        "Nothing was saved: 1 items could not be changed.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText("B")).toBeInTheDocument();
    expect(screen.getByText(/Not allowed\./)).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
    expect(onOpenChange).not.toHaveBeenCalled();
  });
});
