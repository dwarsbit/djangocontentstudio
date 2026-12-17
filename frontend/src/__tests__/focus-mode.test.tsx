import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { type ReactNode, useEffect } from "react";
import { useForm, type UseFormReturn } from "react-hook-form";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  type EditorSave,
  EditorSaveContext,
} from "@/components/content-editor/editor-save";
import { Form, FormField } from "@/components/ui/form";
import { BlockWidget } from "@/components/widgets/block-field-widget";
import { isFocusShortcut } from "@/components/widgets/focus-mode/use-focus-mode";
import { RichTextWidget } from "@/components/widgets/rich-text-widget";
import {
  type BlockDefinition,
  type BlockValue,
  FieldType,
  type Model,
  type ModelField,
} from "@/types";

vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: () => ({ data: { formats: {}, widgets: {} } }),
}));

vi.mock("@/hooks/use-discover", () => ({
  useDiscover: () => ({ data: { models: [], media_library: null } }),
}));

vi.mock("@/hooks/use-upload", () => ({ useUpload: () => vi.fn() }));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

const TEXT: BlockDefinition = {
  name: "text",
  verbose_name: "Text",
  description: "",
  icon: null,
  fields: { body: { type: FieldType.HTMLField, verbose_name: "body" } },
};

const FIELD = {
  type: FieldType.BlockField,
  verbose_name: "content",
  blocks: [TEXT],
  text_block: "text",
} as ModelField;

const MODEL = {
  label: "blog.page",
  verbose_name: "page",
  verbose_name_plural: "pages",
  fields: { body: FIELD },
} as unknown as Model;

const BODY: BlockValue[] = [
  { id: "t1", type: "text", data: { body: "<p>Hello focus</p>" } },
];

let form: UseFormReturn<{ body: BlockValue[] }>;

function BlockHarness({ save }: { save?: EditorSave }) {
  const instance = useForm<{ body: BlockValue[] }>({
    defaultValues: { body: BODY },
  });

  useEffect(() => {
    form = instance;
  });

  const widget = (
    <FormField
      control={instance.control}
      name="body"
      render={({ field }) => (
        <BlockWidget
          name="body"
          model={MODEL}
          field={FIELD}
          value={field.value}
          onChange={field.onChange}
        />
      )}
    />
  );

  return (
    <MemoryRouter>
      <Form {...instance}>
        {save ? (
          <EditorSaveContext value={save}>{widget}</EditorSaveContext>
        ) : (
          widget
        )}
      </Form>
    </MemoryRouter>
  );
}

function wrap(children: ReactNode) {
  return <MemoryRouter>{children}</MemoryRouter>;
}

const focusDialog = () => screen.findByRole("dialog");

describe("focus mode", () => {
  beforeEach(() => {
    // jsdom has no layout; focusing scrolls the cursor into view.
    document.elementFromPoint = vi.fn(() => null);
    const rects = () =>
      ({
        length: 0,
        item: () => null,
        [Symbol.iterator]: [][Symbol.iterator],
      }) as unknown as DOMRectList;
    Range.prototype.getClientRects = rects;
    Range.prototype.getBoundingClientRect = () => new DOMRect();
  });

  it("knows its shortcut", () => {
    const key = (init: KeyboardEventInit) =>
      isFocusShortcut(new KeyboardEvent("keydown", init));

    expect(key({ key: "F", ctrlKey: true, shiftKey: true })).toBe(true);
    expect(key({ key: "f", metaKey: true, shiftKey: true })).toBe(true);
    expect(key({ key: "f", ctrlKey: true })).toBe(false);
    expect(key({ key: "f", ctrlKey: true, shiftKey: true, altKey: true })).toBe(
      false,
    );
  });

  it("moves a block field's document to a page of its own and back", async () => {
    render(<BlockHarness />);

    expect(await screen.findByText("Hello focus")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "widgets.focus_mode.open" }),
    );

    const dialog = await focusDialog();

    expect(within(dialog).getByText("content")).toBeInTheDocument();
    expect(within(dialog).getByText("Hello focus")).toBeInTheDocument();
    // The form says where the field went; the text is only in focus mode.
    expect(screen.getByText("widgets.focus_mode.editing")).toBeInTheDocument();
    expect(screen.getAllByText("Hello focus")).toHaveLength(1);
    // No page to save from: no Save button.
    expect(
      within(dialog).queryByRole("button", { name: "common.save" }),
    ).not.toBeInTheDocument();

    fireEvent.click(
      within(dialog).getByRole("button", { name: "common.done" }),
    );

    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Hello focus")).toBeInTheDocument();
    expect(
      screen.queryByText("widgets.focus_mode.editing"),
    ).not.toBeInTheDocument();
    // Moving the document changed nothing.
    expect(form.getValues("body")).toEqual(BODY);
  });

  it("opens on Ctrl+Shift+F in the field and closes on Esc", async () => {
    render(<BlockHarness />);

    const text = await screen.findByText("Hello focus");

    fireEvent.keyDown(text, { key: "F", ctrlKey: true, shiftKey: true });

    const dialog = await focusDialog();

    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
  });

  it("saves the page and says where the field is", async () => {
    const save = vi.fn();

    render(
      <BlockHarness
        save={{ save, dirty: true, trail: ["pages", "Requests"] }}
      />,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "widgets.focus_mode.open" }),
    );

    const dialog = await focusDialog();

    expect(within(dialog).getByText("pages")).toBeInTheDocument();
    expect(within(dialog).getByText("Requests")).toBeInTheDocument();
    expect(
      within(dialog).getByText("widgets.focus_mode.unsaved"),
    ).toBeInTheDocument();

    fireEvent.click(
      within(dialog).getByRole("button", { name: "common.save" }),
    );
    expect(save).toHaveBeenCalledTimes(1);

    // Ctrl+S saves too, though the form behind is out of reach.
    fireEvent.keyDown(dialog, { key: "s", ctrlKey: true });
    expect(save).toHaveBeenCalledTimes(2);
  });

  it("opens a rich text field in focus mode", async () => {
    const onChange = vi.fn();

    render(
      wrap(
        <RichTextWidget
          value="<p>Plain rich text</p>"
          onChange={onChange}
          name="intro"
          field={{ type: FieldType.HTMLField, verbose_name: "intro" }}
        />,
      ),
    );

    expect(await screen.findByText("Plain rich text")).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", { name: "widgets.focus_mode.open" }),
    );

    const dialog = await focusDialog();

    expect(within(dialog).getByText("intro")).toBeInTheDocument();
    expect(within(dialog).getByText("Plain rich text")).toBeInTheDocument();

    fireEvent.click(
      within(dialog).getByRole("button", { name: "common.done" }),
    );
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("Plain rich text")).toBeInTheDocument();
    expect(onChange).not.toHaveBeenCalled();
  });
});
