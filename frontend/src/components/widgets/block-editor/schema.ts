import { Extension, mergeAttributes, Node } from "@tiptap/core";
import type { Node as PMNode } from "@tiptap/pm/model";
import { ReactNodeViewRenderer } from "@tiptap/react";

import {
  ALL_HEADING_LEVELS,
  getExtensions,
} from "@/components/widgets/rich-text-widget/extensions";
import { type BlockDefinition, FieldType, type ModelField } from "@/types";

import { BlockNodeView } from "./block-node-view";
import { SlotNodeView } from "./slot-node-view";

/**
 * The editor's schema, generated from the block definitions the field
 * sends. Text between blocks is the rich text editor's own nodes (the
 * "block" group). Each block type is a node: an atom when it has no
 * block fields or rich text fields, else a container of its parts. A
 * block field is a slot node, whose content is the blocks that field
 * takes (and text, when it has a text block); an HTMLField is a rich
 * text node, typed in place like the text around the block.
 */

// The node of the editor that holds text runs while they are parsed.
export const TEXT_RUN = "csTextRun";
// A block whose type the field no longer has: kept, so it can be removed.
export const UNKNOWN_BLOCK = "csUnknownBlock";

// The text nodes that may start a run of text, and so carry its id.
const TEXT_NODES = [
  "paragraph",
  "heading",
  "blockquote",
  "codeBlock",
  "bulletList",
  "orderedList",
  "horizontalRule",
  "table",
  "image",
  "mediaImage",
];

const safe = (name: string) => name.replace(/[^A-Za-z0-9_]/g, "_");

export const blockNodeName = (block: string) => `csBlock_${safe(block)}`;

export const slotNodeName = (block: string, field: string) =>
  `csSlot_${safe(block)}__${safe(field)}`;

export const richNodeName = (block: string, field: string) =>
  `csRich_${safe(block)}__${safe(field)}`;

export interface SlotSpec {
  block: string;
  field: string;
  nodeName: string;
}

export interface EditorSpec {
  // The model's own BlockField.
  field: ModelField;
  // Every block type in the field, at any depth, by name. A type whose
  // definition differs by depth (only in which nested fields are too
  // deep) is merged: the schema does not know depth.
  definitions: Map<string, BlockDefinition>;
  // A node's block type, by node name.
  blockOfNode: Map<string, string>;
  // A slot node's block and field, by node name.
  slots: Map<string, SlotSpec>;
  // A rich text node's block and field, by node name.
  riches: Map<string, SlotSpec>;
}

export const isBlockField = (field: ModelField | undefined) =>
  field?.type === FieldType.BlockField;

/** The block fields of a block, in order: its slots. */
export function blockFieldsOf(definition: BlockDefinition): string[] {
  return Object.keys(definition.fields).filter((name) =>
    isBlockField(definition.fields[name]),
  );
}

export const isRichTextField = (field: ModelField | undefined) =>
  field?.type === FieldType.HTMLField;

/** The HTML fields of a block, in order: typed in place. */
export function richFieldsOf(definition: BlockDefinition): string[] {
  return Object.keys(definition.fields).filter((name) =>
    isRichTextField(definition.fields[name]),
  );
}

/**
 * The fields of a block that are its node's content, in order: block
 * fields (slots) and HTML fields (rich text).
 */
export function partsOf(definition: BlockDefinition): string[] {
  return Object.keys(definition.fields).filter(
    (name) =>
      isBlockField(definition.fields[name]) ||
      isRichTextField(definition.fields[name]),
  );
}

// The data-block-* attributes the editor sets itself: a field with one of
// these names gets no attribute (W049 on the server).
const RESERVED_STYLE_NAMES = new Set(["type", "id"]);

/**
 * The data-block-<field> attribute a field's value goes in, for site
 * stylesheets (BLOCK_EDITOR_CSS), or null: only fields with choices and
 * BooleanFields, whose values are small and stable. Underscores become
 * dashes (text_color: data-block-text-color). blocks.py's
 * style_attribute_name keeps the same rules.
 */
export function styleAttributeOf(
  name: string,
  field: ModelField | undefined,
): string | null {
  if (
    !field ||
    !(field.type === FieldType.BooleanField || field.choices?.length)
  ) {
    return null;
  }

  const attribute = name.toLowerCase().replace(/_/g, "-");

  if (!/^[a-z0-9-]+$/.test(attribute) || RESERVED_STYLE_NAMES.has(attribute)) {
    return null;
  }
  return `data-block-${attribute}`;
}

/**
 * A block's data-block-<field> attributes with their values: the field's
 * default while it has no value, so a new block is styled at once.
 */
export function styleAttributesOf(
  definition: BlockDefinition | undefined,
  data: Record<string, unknown>,
): Record<string, string> {
  const attributes: Record<string, string> = {};

  for (const [name, field] of Object.entries(definition?.fields ?? {})) {
    const attribute = styleAttributeOf(name, field);

    if (!attribute) {
      continue;
    }

    const empty = (value: unknown) =>
      value === undefined || value === null || value === "";
    const value = empty(data[name]) ? field.default : data[name];

    if (
      typeof value === "string"
        ? value !== ""
        : typeof value === "number" || typeof value === "boolean"
    ) {
      attributes[attribute] = String(value);
    }
  }
  return attributes;
}

/** The node name of a part of a block. */
export function partNodeName(definition: BlockDefinition, field: string) {
  return isBlockField(definition.fields[field])
    ? slotNodeName(definition.name, field)
    : richNodeName(definition.name, field);
}

/** The one HTML field of a text block. */
export function htmlFieldOf(definition: BlockDefinition | undefined) {
  return definition ? (Object.keys(definition.fields)[0] ?? null) : null;
}

/** The text block of a list of blocks, when it takes text. */
export function textBlockOf(field: ModelField | undefined) {
  if (!field?.text_block || field.too_deep) {
    return null;
  }

  return (
    (field.blocks ?? []).find(
      (definition) => definition.name === field.text_block,
    ) ?? null
  );
}

export function buildSpec(field: ModelField): EditorSpec {
  const definitions = new Map<string, BlockDefinition>();

  function merge(definition: BlockDefinition) {
    const known = definitions.get(definition.name);

    if (!known) {
      definitions.set(definition.name, {
        ...definition,
        fields: { ...definition.fields },
      });
    } else {
      // The same block type deeper down: add the blocks its block fields
      // take there to what they take elsewhere.
      for (const name of blockFieldsOf(definition)) {
        const ours = known.fields[name];
        const theirs = definition.fields[name];
        const blocks = [...(ours.blocks ?? [])];

        for (const block of theirs.blocks ?? []) {
          if (!blocks.some((b) => b.name === block.name)) {
            blocks.push(block);
          }
        }

        known.fields[name] = {
          ...ours,
          blocks,
          text_block: ours.text_block ?? theirs.text_block,
          too_deep: ours.too_deep && theirs.too_deep,
        };
      }
    }

    for (const name of blockFieldsOf(definition)) {
      for (const nested of definition.fields[name].blocks ?? []) {
        // A block that holds its own type: seen already.
        if (nested !== definition) {
          merge(nested);
        }
      }
    }
  }

  for (const definition of field.blocks ?? []) {
    merge(definition);
  }

  const blockOfNode = new Map<string, string>();
  const slots = new Map<string, SlotSpec>();
  const riches = new Map<string, SlotSpec>();

  for (const definition of definitions.values()) {
    blockOfNode.set(blockNodeName(definition.name), definition.name);

    for (const name of blockFieldsOf(definition)) {
      const nodeName = slotNodeName(definition.name, name);
      slots.set(nodeName, { block: definition.name, field: name, nodeName });
    }

    for (const name of richFieldsOf(definition)) {
      const nodeName = richNodeName(definition.name, name);
      riches.set(nodeName, { block: definition.name, field: name, nodeName });
    }
  }

  return { field, definitions, blockOfNode, slots, riches };
}

/**
 * The content expression of a list: its blocks, and text when it has a
 * text block (then at least one node, so there is a line to type on).
 */
function listContent(field: ModelField): string {
  const text = textBlockOf(field);
  const names = (field.blocks ?? [])
    .filter((definition) => definition.name !== text?.name)
    .map((definition) => blockNodeName(definition.name));
  const choices = [...(text ? ["block"] : []), ...names, UNKNOWN_BLOCK];

  return `(${choices.join(" | ")})${text ? "+" : "*"}`;
}

const jsonAttribute = (name: string, fallback: unknown) => ({
  default: fallback,
  parseHTML: (element: HTMLElement) => {
    const raw = element.getAttribute(`data-${name}`);

    try {
      return raw === null ? fallback : (JSON.parse(raw) as unknown);
    } catch {
      return fallback;
    }
  },
  renderHTML: (attrs: Record<string, unknown>) => ({
    [`data-${name}`]: JSON.stringify(attrs[name]),
  }),
});

const blockAttributes = () => ({
  id: {
    default: null,
    parseHTML: (element: HTMLElement) => element.getAttribute("data-id"),
    renderHTML: (attrs: Record<string, unknown>) => ({ "data-id": attrs.id }),
  },
  data: jsonAttribute("data", {}),
});

/** The editor's extensions for the field. */
export function getEditorExtensions(spec: EditorSpec) {
  const nodes = [];

  for (const definition of spec.definitions.values()) {
    const name = blockNodeName(definition.name);
    const slots = blockFieldsOf(definition);
    const parts = partsOf(definition);
    const isContainer = parts.length > 0;

    nodes.push(
      Node.create({
        name,
        group: "csBlock",
        atom: !isContainer,
        content: isContainer
          ? parts.map((field) => partNodeName(definition, field)).join(" ")
          : undefined,
        draggable: true,
        selectable: true,
        isolating: true,
        defining: true,
        addAttributes: blockAttributes,
        parseHTML: () => [{ tag: `div[data-cs-block="${definition.name}"]` }],
        renderHTML: ({ HTMLAttributes }) =>
          isContainer
            ? [
                "div",
                mergeAttributes(HTMLAttributes, {
                  "data-cs-block": definition.name,
                }),
                0,
              ]
            : [
                "div",
                mergeAttributes(HTMLAttributes, {
                  "data-cs-block": definition.name,
                }),
              ],
        addNodeView: () => ReactNodeViewRenderer(BlockNodeView),
      }),
    );

    for (const field of slots) {
      const slotName = slotNodeName(definition.name, field);

      nodes.push(
        Node.create({
          name: slotName,
          content: listContent(definition.fields[field]),
          isolating: true,
          defining: true,
          selectable: false,
          parseHTML: () => [{ tag: `div[data-cs-slot="${slotName}"]` }],
          renderHTML: () => ["div", { "data-cs-slot": slotName }, 0],
          addNodeView: () => ReactNodeViewRenderer(SlotNodeView),
        }),
      );
    }

    for (const field of richFieldsOf(definition)) {
      const richName = richNodeName(definition.name, field);
      const label = definition.fields[field].verbose_name ?? field;

      nodes.push(
        Node.create({
          name: richName,
          // Like the rich text widget of a block field: every feature.
          content: "block+",
          isolating: true,
          defining: true,
          selectable: false,
          parseHTML: () => [{ tag: `div[data-cs-rich="${richName}"]` }],
          renderHTML: () => [
            "div",
            {
              "data-cs-rich": richName,
              "data-field": field,
              "data-label": label,
              class: "cs-rich",
            },
            0,
          ],
        }),
      );
    }
  }

  return [
    ...getExtensions(undefined, ALL_HEADING_LEVELS, { document: false }),
    Node.create({
      name: "doc",
      topNode: true,
      content: listContent(spec.field),
    }),
    Node.create({
      name: TEXT_RUN,
      content: "block*",
    }),
    Node.create({
      name: UNKNOWN_BLOCK,
      group: "csBlock",
      atom: true,
      draggable: true,
      selectable: true,
      addAttributes: () => ({
        ...blockAttributes(),
        type: {
          default: null,
          parseHTML: (element: HTMLElement) =>
            element.getAttribute("data-type"),
          renderHTML: (attrs: Record<string, unknown>) => ({
            "data-type": attrs.type,
          }),
        },
      }),
      parseHTML: () => [{ tag: "div[data-cs-unknown-block]" }],
      renderHTML: ({ HTMLAttributes }) => [
        "div",
        mergeAttributes(HTMLAttributes, { "data-cs-unknown-block": "" }),
      ],
      addNodeView: () => ReactNodeViewRenderer(BlockNodeView),
    }),
    ...nodes,
    // The id of the text block a line of text came from: kept when the
    // line is split. It is in the editor's HTML, which the editor reads
    // back as you type; saving leaves it out (withoutIds).
    Extension.create({
      name: "textBlockId",
      addGlobalAttributes: () => [
        {
          types: TEXT_NODES,
          attributes: {
            textBlockId: {
              default: null,
              keepOnSplit: true,
              parseHTML: (element) =>
                element.getAttribute("data-text-block-id"),
              renderHTML: (attrs) =>
                attrs.textBlockId
                  ? { "data-text-block-id": attrs.textBlockId }
                  : {},
            },
          },
        },
      ],
    }),
  ];
}

export const isTextNode = (node: PMNode) =>
  node.type.spec.group?.split(" ").includes("block") ?? false;
