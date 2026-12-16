import type { Editor } from "@tiptap/core";
import { Fragment, type Node as PMNode } from "@tiptap/pm/model";
import { NodeSelection, TextSelection } from "@tiptap/pm/state";

import {
  createBlock,
  newBlockId,
} from "@/components/widgets/block-widget/blocks";
import type { BlockDefinition, BlockValue, ModelField } from "@/types";

import { type BlockEditorContextValue, inRichText, placeAt } from "./context";
import { listToNodes, nodesToList } from "./convert";
import { blockFieldsOf, type EditorSpec, textBlockOf } from "./schema";

/**
 * A new block's value: its fields' defaults, and in a list that takes
 * one kind of block and needs some (columns that need two columns),
 * those blocks already.
 */
export function newBlockValue(definition: BlockDefinition): BlockValue {
  const block = createBlock(definition);

  for (const name of blockFieldsOf(definition)) {
    const field = definition.fields[name];
    const only = field.blocks?.length === 1 ? field.blocks[0] : null;
    const needed =
      only && only !== definition && !field.too_deep ? (field.min_num ?? 0) : 0;

    block.data[name] = Array.from({ length: needed }, () =>
      newBlockValue(only as BlockDefinition),
    );
  }

  return block;
}

/** A new block's node, for a list with this field. */
export function newBlockNode(
  spec: EditorSpec,
  editor: Editor,
  definition: BlockDefinition,
  field: ModelField,
): PMNode | null {
  return (
    listToNodes(spec, editor.schema, [newBlockValue(definition)], field)[0] ??
    null
  );
}

/** The blocks a list may still take: its types, as long as it has room. */
export function blocksFor(
  context: Pick<BlockEditorContextValue, "spec" | "name">,
  editor: Editor,
  pos: number,
): BlockDefinition[] {
  const place = placeAt(context, editor.state.doc, pos);
  const $pos = editor.state.doc.resolve(pos);
  const list = listNodeAt($pos.depth, (depth) => $pos.node(depth), context);

  // A block's rich text takes text only.
  if (place.field.too_deep || inRichText(context.spec, editor.state.doc, pos)) {
    return [];
  }

  const maxNum = place.field.max_num ?? null;

  if (maxNum !== null && list) {
    const count = nodesToList(
      context.spec,
      editor.schema,
      list,
      place.field,
      new Set(),
    ).length;

    if (count >= maxNum) {
      return [];
    }
  }

  const text = textBlockOf(place.field);

  return (place.field.blocks ?? []).filter(
    (definition) => definition.name !== text?.name,
  );
}

/** The innermost list node (the document or a slot) around a depth. */
function listNodeAt(
  depth: number,
  nodeAt: (depth: number) => PMNode,
  context: Pick<BlockEditorContextValue, "spec">,
): PMNode | null {
  for (let level = depth; level >= 0; level--) {
    const node = nodeAt(level);

    if (level === 0 || context.spec.slots.has(node.type.name)) {
      return node;
    }
  }

  return null;
}

/** A copy of a node, with new block ids inside, and text that is new. */
export function withNewIds(node: PMNode): PMNode {
  const attrs = { ...node.attrs };

  if ("id" in attrs && attrs.id) {
    attrs.id = newBlockId();
  }
  if ("textBlockId" in attrs) {
    attrs.textBlockId = null;
  }

  if (node.isText) {
    return node;
  }

  const children: PMNode[] = [];
  node.forEach((child) => children.push(withNewIds(child)));

  return node.type.create(attrs, Fragment.from(children), node.marks);
}

/** Puts a block in at a position, and the cursor after or into it. */
export function insertBlock(editor: Editor, pos: number, node: PMNode) {
  const { tr } = editor.state;

  tr.insert(pos, node);

  const after = pos + node.nodeSize;
  const $after = tr.doc.resolve(after);
  const textAfter = $after.nodeAfter?.isTextblock;

  // A list that takes text: a line to go on typing after the block.
  if (!textAfter) {
    const paragraph = editor.schema.nodes.paragraph;
    const index = $after.index();

    if ($after.parent.canReplaceWith(index, index, paragraph)) {
      tr.insert(after, paragraph.create());
    }
  }

  // Into the block's first line of text, else the line after it, else
  // the block selected: typing must not replace the new block.
  let target: number | null = null;

  tr.doc.nodesBetween(pos, pos + node.nodeSize, (child, childPos) => {
    if (target === null && child.isTextblock) {
      target = childPos + 1;
    }
    return target === null;
  });

  if (target === null && tr.doc.resolve(after).nodeAfter?.isTextblock) {
    target = after + 1;
  }

  tr.setSelection(
    target === null
      ? NodeSelection.create(tr.doc, pos)
      : TextSelection.create(tr.doc, target),
  );
  editor.view.dispatch(tr.scrollIntoView());
  editor.view.focus();
}

/** Moves the node at pos one place up or down in its list. */
export function moveNode(editor: Editor, pos: number, by: -1 | 1) {
  const { state } = editor;
  const $pos = state.doc.resolve(pos);
  const node = $pos.nodeAfter;
  const index = $pos.index();
  const parent = $pos.parent;

  if (!node || index + by < 0 || index + by >= parent.childCount) {
    return;
  }

  const sibling = parent.child(index + by);
  const tr = state.tr.delete(pos, pos + node.nodeSize);
  const target = by < 0 ? pos - sibling.nodeSize : pos + sibling.nodeSize;

  tr.insert(target, node);
  tr.setSelection(NodeSelection.create(tr.doc, target));
  editor.view.dispatch(tr.scrollIntoView());
}

/** Puts a copy of the node at pos right after it. */
export function duplicateNode(editor: Editor, pos: number) {
  const node = editor.state.doc.nodeAt(pos);

  if (!node) {
    return;
  }

  const copy = withNewIds(node);
  const tr = editor.state.tr.insert(pos + node.nodeSize, copy);

  tr.setSelection(NodeSelection.create(tr.doc, pos + node.nodeSize));
  editor.view.dispatch(tr.scrollIntoView());
}

/** Removes the node at pos. */
export function removeNode(editor: Editor, pos: number) {
  const node = editor.state.doc.nodeAt(pos);

  if (!node) {
    return;
  }

  const tr = editor.state.tr.delete(pos, pos + node.nodeSize);

  editor.view.dispatch(tr.scrollIntoView());
}

/** The position of the block or text block with this id. */
export function findBlockPos(editor: Editor, id: string): number | null {
  let found: number | null = null;

  editor.state.doc.descendants((node, pos) => {
    if (found !== null) {
      return false;
    }
    if (node.attrs.id === id || node.attrs.textBlockId === id) {
      found = pos;
      return false;
    }
    return true;
  });

  return found;
}
