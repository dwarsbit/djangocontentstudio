import { elementFromString, getHTMLFromFragment } from "@tiptap/core";
import {
  DOMParser as PMDOMParser,
  Fragment,
  type Node as PMNode,
  type Schema,
} from "@tiptap/pm/model";

import { newBlockId } from "@/components/widgets/block-widget/blocks";
import type { BlockValue, ModelField } from "@/types";

import {
  blockNodeName,
  type EditorSpec,
  htmlFieldOf,
  isBlockField,
  isTextNode,
  partNodeName,
  partsOf,
  TEXT_RUN,
  textBlockOf,
  UNKNOWN_BLOCK,
} from "./schema";

/**
 * The field's value (a list of blocks) and the editor's document, each
 * from the other. Text blocks become lines of text that remember the
 * block's id; every other block becomes its node, the lists inside a
 * block become its slots and its HTML fields its rich text nodes.
 * Saving gives back the same value, ids included.
 */

const asBlocks = (value: unknown): BlockValue[] =>
  Array.isArray(value) ? (value as BlockValue[]) : [];

const asData = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};

/** The nodes of a text block's HTML. */
export function parseText(schema: Schema, html: string): PMNode[] {
  // An inert document: nothing in the HTML loads or runs.
  const element = elementFromString(html);
  const run = PMDOMParser.fromSchema(schema).parse(element, {
    topNode: schema.nodes[TEXT_RUN].create(),
  });
  const nodes: PMNode[] = [];

  run.forEach((node) => nodes.push(node));
  return nodes;
}

function withId(node: PMNode, id: string): PMNode {
  return "textBlockId" in node.attrs
    ? node.type.create(
        { ...node.attrs, textBlockId: id },
        node.content,
        node.marks,
      )
    : node;
}

/** The nodes of a list of blocks. */
export function listToNodes(
  spec: EditorSpec,
  schema: Schema,
  blocks: unknown,
  field: ModelField,
): PMNode[] {
  const text = textBlockOf(field);
  const htmlField = htmlFieldOf(text ?? undefined);
  const nodes: PMNode[] = [];

  for (const block of asBlocks(blocks)) {
    const data = asData(block.data);

    if (text && htmlField && block.type === text.name) {
      const html = typeof data[htmlField] === "string" ? data[htmlField] : "";
      const lines = parseText(schema, html);

      nodes.push(
        ...(lines.length ? lines : [schema.nodes.paragraph.create()]).map(
          (line) => withId(line, block.id),
        ),
      );
      continue;
    }

    const definition = spec.definitions.get(block.type);
    const type = definition && schema.nodes[blockNodeName(definition.name)];

    if (!definition || !type) {
      nodes.push(
        schema.nodes[UNKNOWN_BLOCK].create({
          id: block.id,
          type: block.type,
          data,
        }),
      );
      continue;
    }

    const parts = partsOf(definition);
    const own = Object.fromEntries(
      Object.entries(data).filter(([name]) => !parts.includes(name)),
    );
    // The definition of the block here, for its lists' own options.
    const here =
      (field.blocks ?? []).find((d) => d.name === block.type) ?? definition;

    nodes.push(
      type.create(
        { id: block.id, data: own },
        parts.map((name) => {
          const partType = schema.nodes[partNodeName(definition, name)];

          if (!isBlockField(definition.fields[name])) {
            const html = typeof data[name] === "string" ? data[name] : "";
            // A line the field's features leave out keeps its text.
            const lines = parseText(schema, html).map((line) =>
              partType.validContent(Fragment.from(line))
                ? line
                : schema.nodes.paragraph.create(
                    null,
                    line.textContent ? schema.text(line.textContent) : null,
                  ),
            );

            return (
              partType.createAndFill(null, lines) ?? partType.createAndFill()!
            );
          }

          const slotField = here.fields[name] ?? definition.fields[name];
          const content = listToNodes(spec, schema, data[name], slotField);

          return partType.createAndFill(null, content) ?? partType.create();
        }),
      ),
    );
  }

  return nodes;
}

/** The editor's document for the field's value. */
export function blocksToDoc(
  spec: EditorSpec,
  schema: Schema,
  blocks: unknown,
): PMNode {
  const content = listToNodes(spec, schema, blocks, spec.field);
  const doc = schema.topNodeType.createAndFill(null, content);

  if (!doc) {
    throw new Error("The blocks do not fit the field's block types.");
  }

  return doc;
}

/** An id given while saving, to write back into the document. */
export interface IdFix {
  pos: number;
  attr: "id" | "textBlockId";
  id: string;
}

/** A line of text without the ids the editor keeps, for saving. */
function withoutIds(node: PMNode): PMNode {
  if (node.isText) {
    return node;
  }

  const children: PMNode[] = [];
  node.forEach((child) => children.push(withoutIds(child)));

  const attrs =
    "textBlockId" in node.attrs && node.attrs.textBlockId !== null
      ? { ...node.attrs, textBlockId: null }
      : node.attrs;

  return node.type.create(attrs, Fragment.from(children), node.marks);
}

const isEmptyLine = (node: PMNode) =>
  node.type.name === "paragraph" && node.childCount === 0;

/** The HTML of a rich text node: "" when it is only empty lines. */
export function richToHTML(schema: Schema, node: PMNode): string {
  const lines: PMNode[] = [];

  node.forEach((line) => lines.push(withoutIds(line)));
  while (lines.length && isEmptyLine(lines[lines.length - 1])) lines.pop();

  return lines.length ? getHTMLFromFragment(Fragment.from(lines), schema) : "";
}

/**
 * The blocks of a list node's content: each run of text between blocks
 * is one text block, split where the id the lines came with changes.
 */
export function nodesToList(
  spec: EditorSpec,
  schema: Schema,
  parent: PMNode,
  field: ModelField,
  seen: Set<string>,
  // Where the list's content starts, and the ids given that the
  // document lacks (new text, a pasted copy), to write back: else the
  // next save would give them other ids.
  base = 0,
  fixes?: IdFix[],
): BlockValue[] {
  const text = textBlockOf(field);
  const htmlField = htmlFieldOf(text ?? undefined);
  const blocks: BlockValue[] = [];
  let run: {
    id: string | null;
    lines: { node: PMNode; pos: number }[];
  } | null = null;

  const uniqueId = (id: unknown) => {
    const next = typeof id === "string" && id && !seen.has(id) ? id : null;
    const result = next ?? newBlockId();

    seen.add(result);
    return result;
  };

  const flush = () => {
    // Empty lines around text are where the cursor goes, not content.
    const lines = run ? [...run.lines] : [];

    while (lines.length && isEmptyLine(lines[0].node)) lines.shift();
    while (lines.length && isEmptyLine(lines[lines.length - 1].node)) {
      lines.pop();
    }

    if (run && text && htmlField && lines.length) {
      const id = uniqueId(run.id);

      for (const line of run.lines) {
        if (line.node.attrs.textBlockId !== id) {
          fixes?.push({ pos: line.pos, attr: "textBlockId", id });
        }
      }

      blocks.push({
        id,
        type: text.name,
        data: {
          [htmlField]: getHTMLFromFragment(
            Fragment.from(lines.map((line) => withoutIds(line.node))),
            schema,
          ),
        },
      });
    }

    run = null;
  };

  const blockId = (node: PMNode, pos: number) => {
    const id = uniqueId(node.attrs.id);

    if (id !== node.attrs.id) {
      fixes?.push({ pos, attr: "id", id });
    }
    return id;
  };

  parent.forEach((node, offset) => {
    const pos = base + offset;

    if (isTextNode(node)) {
      const id = (node.attrs.textBlockId as string | null) ?? null;

      if (run && (id === null || id === run.id)) {
        run.lines.push({ node, pos });
      } else {
        flush();
        run = { id, lines: [{ node, pos }] };
      }
      return;
    }

    flush();

    if (node.type.name === UNKNOWN_BLOCK) {
      blocks.push({
        id: blockId(node, pos),
        type: String(node.attrs.type),
        data: asData(node.attrs.data),
      });
      return;
    }

    const name = spec.blockOfNode.get(node.type.name);
    const definition = name ? spec.definitions.get(name) : undefined;

    if (!name || !definition) {
      return;
    }

    const here =
      (field.blocks ?? []).find((d) => d.name === name) ?? definition;
    const data: Record<string, unknown> = { ...asData(node.attrs.data) };
    const id = blockId(node, pos);

    node.forEach((slot, slotOffset) => {
      const slotSpec = spec.slots.get(slot.type.name);
      const richSpec = spec.riches.get(slot.type.name);

      if (richSpec) {
        data[richSpec.field] = richToHTML(schema, slot);
      } else if (slotSpec) {
        data[slotSpec.field] = nodesToList(
          spec,
          schema,
          slot,
          here.fields[slotSpec.field] ?? definition.fields[slotSpec.field],
          seen,
          // The slot's content: inside the block, inside the slot.
          pos + 1 + slotOffset + 1,
          fixes,
        );
      }
    });

    blocks.push({ id, type: name, data });
  });

  flush();
  return blocks;
}

/**
 * The field's value for the editor's document. With fixes, also the ids
 * given to text and blocks that had none (or a copied one).
 */
export function docToBlocks(
  spec: EditorSpec,
  doc: PMNode,
  fixes?: IdFix[],
): BlockValue[] {
  return nodesToList(
    spec,
    doc.type.schema,
    doc,
    spec.field,
    new Set(),
    0,
    fixes,
  );
}
