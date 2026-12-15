import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { getSchema } from "@tiptap/core";
import { EditorState } from "@tiptap/pm/state";
import { useEffect } from "react";
import { useForm, type UseFormReturn } from "react-hook-form";
import { MemoryRouter } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { Form, FormField } from "@/components/ui/form";
import { newBlockValue } from "@/components/widgets/block-editor/commands";
import { placeAt } from "@/components/widgets/block-editor/context";
import {
  blocksToDoc,
  docToBlocks,
  type IdFix,
} from "@/components/widgets/block-editor/convert";
import { errorsByBlock } from "@/components/widgets/block-editor/errors";
import {
  blockNodeName,
  buildSpec,
  getEditorExtensions,
  slotNodeName,
} from "@/components/widgets/block-editor/schema";
import { filterItems } from "@/components/widgets/block-editor/slash-menu";
import { BlockWidget } from "@/components/widgets/block-field-widget";
import {
  type BlockDefinition,
  type BlockValue,
  FieldType,
  FieldWidget,
  type Model,
  type ModelField,
} from "@/types";

vi.mock("@/hooks/use-admin-info", () => ({
  useAdminInfo: () => ({
    data: {
      formats: {},
      widgets: {
        [FieldType.CharField]: { name: FieldWidget.InputWidget },
        [FieldType.TextField]: { name: FieldWidget.TextAreaWidget },
      },
    },
  }),
}));

vi.mock("@/hooks/use-discover", () => ({
  useDiscover: () => ({ data: { models: [], media_library: null } }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, options?: { block?: string; count?: number }) =>
      options?.block ? `${key}:${options.block}` : key,
  }),
}));

// The field's text block: text between blocks is saved as it.
const TEXT: BlockDefinition = {
  name: "text",
  verbose_name: "Text",
  description: "",
  icon: null,
  fields: { body: { type: FieldType.HTMLField, verbose_name: "body" } },
};

const IMAGE: BlockDefinition = {
  name: "image",
  verbose_name: "Image",
  description: "A picture",
  icon: null,
  fields: {
    caption: { type: FieldType.CharField, verbose_name: "caption" },
    alt: { type: FieldType.CharField, verbose_name: "alt text" },
  },
};

const DIVIDER: BlockDefinition = {
  name: "divider",
  verbose_name: "Divider",
  description: "",
  icon: null,
  fields: {},
  preview: "line",
};

function textList(blocks: BlockDefinition[], extra: Partial<ModelField> = {}) {
  return {
    type: FieldType.BlockField,
    verbose_name: "content",
    blocks,
    text_block: "text",
    ...extra,
  } as ModelField;
}

// A column takes text; columns take only columns, two to three.
const COLUMN: BlockDefinition = {
  name: "column",
  verbose_name: "Column",
  description: "",
  icon: null,
  fields: { content: textList([TEXT, IMAGE]) },
};

const COLUMNS: BlockDefinition = {
  name: "columns",
  verbose_name: "Columns",
  description: "",
  icon: null,
  layout: "columns",
  fields: {
    columns: {
      type: FieldType.BlockField,
      verbose_name: "columns",
      blocks: [COLUMN],
      min_num: 2,
      max_num: 3,
    },
  },
};

const COLLAPSIBLE: BlockDefinition = {
  name: "collapsible",
  verbose_name: "Collapsible",
  description: "",
  icon: null,
  title_field: "title",
  fields: {
    title: { type: FieldType.CharField, verbose_name: "title" },
    content: textList([TEXT, IMAGE, COLUMNS]),
  },
};

const FIELD = textList([TEXT, IMAGE, DIVIDER, COLUMNS, COLLAPSIBLE], {
  verbose_name: "body",
});

const MODEL: Model = {
  label: "blog.page",
  verbose_name: "page",
  verbose_name_plural: "pages",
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
    edit: { main: [], sidebar: [], inlines: [] },
    permissions: {
      add_permission: true,
      change_permission: true,
      delete_permission: true,
      view_permission: true,
    },
  },
  fields: { body: FIELD },
};

const text = (id: string, body: string): BlockValue => ({
  id,
  type: "text",
  data: { body },
});

const PAGE: BlockValue[] = [
  text("t1", "<h2>Welcome</h2><p>Hello <strong>world</strong></p>"),
  { id: "i1", type: "image", data: { caption: "A tree", alt: "" } },
  // Two text blocks in a row stay two.
  text("t2", "<p>Second</p>"),
  text("t3", "<ul><li><p>One</p></li></ul>"),
  { id: "d1", type: "divider", data: {} },
  {
    id: "c1",
    type: "columns",
    data: {
      columns: [
        {
          id: "k1",
          type: "column",
          data: { content: [text("t4", "<p>Left</p>")] },
        },
        {
          id: "k2",
          type: "column",
          data: {
            content: [{ id: "i2", type: "image", data: { caption: "Right" } }],
          },
        },
      ],
    },
  },
  {
    id: "x1",
    type: "collapsible",
    data: { title: "More", content: [text("t5", "<p>Inside</p>")] },
  },
  { id: "u1", type: "gone", data: { anything: 1 } },
];

function setUp(field = FIELD) {
  const spec = buildSpec(field);
  const schema = getSchema(getEditorExtensions(spec));

  return { spec, schema };
}

describe("blocks and the document", () => {
  it("gives back the same value, ids included", () => {
    const { spec, schema } = setUp();
    const doc = blocksToDoc(spec, schema, PAGE);

    expect(docToBlocks(spec, doc)).toEqual(PAGE);
  });

  it("makes text blocks lines, and other blocks nodes", () => {
    const { spec, schema } = setUp();
    const doc = blocksToDoc(spec, schema, PAGE);
    const types: string[] = [];

    doc.forEach((node) => types.push(node.type.name));

    expect(types).toEqual([
      "heading",
      "paragraph",
      blockNodeName("image"),
      "paragraph",
      "bulletList",
      blockNodeName("divider"),
      blockNodeName("columns"),
      blockNodeName("collapsible"),
      "csUnknownBlock",
    ]);
    expect(doc.child(0).attrs.textBlockId).toBe("t1");
    expect(doc.child(1).attrs.textBlockId).toBe("t1");
    expect(doc.child(6).child(0).type.name).toBe(
      slotNodeName("columns", "columns"),
    );
  });

  it("saves new text as a new text block, and leaves empty lines out", () => {
    const { spec, schema } = setUp();
    const doc = schema.nodes.doc.create(null, [
      schema.nodes.paragraph.create(null, schema.text("Typed")),
      schema.nodes.paragraph.create(),
      schema.nodes[blockNodeName("divider")].create({ id: "d1", data: {} }),
      schema.nodes.paragraph.create(),
    ]);
    const blocks = docToBlocks(spec, doc);

    expect(blocks.map((block) => block.type)).toEqual(["text", "divider"]);
    expect(blocks[0].data.body).toBe("<p>Typed</p>");
    expect(blocks[0].id).toEqual(expect.any(String));
  });

  it("gives a copied block and the second half of split text new ids", () => {
    const { spec, schema } = setUp();
    const line = (words: string) =>
      schema.nodes.paragraph.create({ textBlockId: "t1" }, schema.text(words));
    const divider = schema.nodes[blockNodeName("divider")].create({
      id: "d1",
      data: {},
    });
    const doc = schema.nodes.doc.create(null, [
      line("Before"),
      divider,
      line("After"),
      divider,
    ]);
    const blocks = docToBlocks(spec, doc);

    expect(blocks.map((block) => block.id)).toEqual([
      "t1",
      "d1",
      expect.not.stringMatching(/^t1$/),
      expect.not.stringMatching(/^d1$/),
    ]);
  });

  it("gives new text an id that stays, also inside blocks", () => {
    const { spec, schema } = setUp();
    let state = EditorState.create({
      doc: blocksToDoc(spec, schema, [
        {
          id: "c1",
          type: "columns",
          data: { columns: [newBlockValue(COLUMN)] },
        },
      ]),
    });
    let line = -1;

    state.doc.descendants((node, pos) => {
      if (line < 0 && node.type.name === "paragraph") {
        line = pos;
      }
    });
    state = state.apply(state.tr.insertText("Typed", line + 1));

    const fixes: IdFix[] = [];
    const first = docToBlocks(spec, state.doc, fixes);
    const tr = state.tr;

    expect(fixes).toHaveLength(1);
    for (const fix of fixes) {
      tr.setNodeAttribute(fix.pos, fix.attr, fix.id);
    }
    state = state.apply(tr);

    const again: IdFix[] = [];

    expect(docToBlocks(spec, state.doc, again)).toEqual(first);
    expect(again).toEqual([]);
  });

  it("starts a block with what its lists need", () => {
    const block = newBlockValue(COLUMNS);
    const columns = block.data.columns as BlockValue[];

    expect(columns.map((column) => column.type)).toEqual(["column", "column"]);
    expect(columns[0].data.content).toEqual([]);
  });

  it("knows the list and depth of a position", () => {
    const { spec, schema } = setUp();
    const doc = blocksToDoc(spec, schema, PAGE);
    let inside = -1;

    doc.descendants((node, pos) => {
      if (node.attrs.textBlockId === "t4") {
        inside = pos + 1;
      }
    });

    const place = placeAt({ spec, name: "body" }, doc, inside);

    expect(place.depth).toBe(2);
    expect(place.relationPrefix).toBe("body.columns.columns.column.content");
    expect(place.field.blocks?.map((block) => block.name)).toEqual([
      "text",
      "image",
    ]);
  });
});

describe("errors on blocks", () => {
  it("finds a block's errors by id, also inside blocks", () => {
    const errors = {
      1: { data: { caption: { message: "Too long." } } },
      5: {
        data: {
          columns: {
            1: { data: { content: { 0: { message: "Bad image." } } } },
          },
        },
      },
    };

    const found = errorsByBlock(errors, PAGE);

    expect(found.get("i1")).toEqual({
      message: undefined,
      fields: { caption: "Too long." },
    });
    expect(found.get("i2")).toEqual({ message: "Bad image.", fields: {} });
    expect(found.size).toBe(2);
  });
});

describe("the / menu", () => {
  it("filters items by every word typed", () => {
    const items = [
      { key: "a", search: "Heading 2" },
      { key: "b", search: "Image A picture" },
    ].map((item) => ({
      ...item,
      group: "blocks" as const,
      label: item.search,
      icon: null,
      run: () => {},
    }));

    expect(filterItems(items, "hea 2").map((item) => item.key)).toEqual(["a"]);
    expect(filterItems(items, "pic").map((item) => item.key)).toEqual(["b"]);
    expect(filterItems(items, "").map((item) => item.key)).toEqual(["a", "b"]);
  });
});

let form: UseFormReturn<{ body: BlockValue[] }>;

function Harness({
  body,
  field = FIELD,
}: {
  body: BlockValue[];
  field?: ModelField;
}) {
  const instance = useForm<{ body: BlockValue[] }>({
    defaultValues: { body },
  });

  useEffect(() => {
    form = instance;
  });

  return (
    <MemoryRouter>
      <Form {...instance}>
        <FormField
          control={instance.control}
          name="body"
          render={({ field: controller }) => (
            <BlockWidget
              name="body"
              model={{ ...MODEL, fields: { body: field } }}
              field={field}
              value={controller.value}
              onChange={controller.onChange}
            />
          )}
        />
      </Form>
    </MemoryRouter>
  );
}

describe("BlockEditorWidget", () => {
  beforeEach(() => {
    // jsdom has no layout.
    document.elementFromPoint = vi.fn(() => null);
  });

  it("shows text and blocks in one document", async () => {
    render(<Harness body={PAGE} />);

    expect(await screen.findByText("Welcome")).toBeInTheDocument();
    expect(screen.getByText("Second")).toBeInTheDocument();
    expect(screen.getAllByText("Image")).toHaveLength(2);
    expect(screen.getByDisplayValue("More")).toBeInTheDocument();
    expect(screen.getByText("Left")).toBeInTheDocument();
    expect(
      screen.getByText("widgets.block_widget.unknown_type"),
    ).toBeInTheDocument();
  });

  it("edits a block's title in its header", async () => {
    render(<Harness body={PAGE} />);

    fireEvent.change(await screen.findByDisplayValue("More"), {
      target: { value: "Read more" },
    });

    await waitFor(() =>
      expect(form.getValues("body")[6].data.title).toBe("Read more"),
    );
    // The rest of the value is as it was.
    expect(form.getValues("body").map((block) => block.id)).toEqual(
      PAGE.map((block) => block.id),
    );
  });

  it("shows the list of cards for a field without a text block", () => {
    render(
      <Harness
        body={[{ id: "i1", type: "image", data: { caption: "A tree" } }]}
        field={{ ...FIELD, text_block: null, blocks: [IMAGE] }}
      />,
    );

    expect(screen.getByTestId("block-list")).toBeInTheDocument();
  });

  it("marks blocks with errors and lists them", async () => {
    render(<Harness body={PAGE} />);
    await screen.findByText("Welcome");

    form.setError("body.1.data.caption", {
      type: "server",
      message: "Too long.",
    });

    expect(await screen.findByRole("alert")).toHaveTextContent("Too long.");
  });
});
