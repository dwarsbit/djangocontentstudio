import type { Node as PMNode } from "@tiptap/pm/model";
import { createContext, useContext } from "react";

import type { BlockDefinition, Model, ModelField } from "@/types";

import type { BlockErrors } from "./errors";
import type { EditorSpec } from "./schema";

export interface BlockEditorContextValue {
  spec: EditorSpec;
  model: Model;
  // The form field's name: the start of the related object pickers'
  // names ("<field>.<block>.<field>").
  name: string;
  errors: Map<string, BlockErrors>;
  disabled: boolean;
}

export const BlockEditorContext = createContext<BlockEditorContextValue | null>(
  null,
);

export function useBlockEditor(): BlockEditorContextValue {
  const context = useContext(BlockEditorContext);

  if (!context) {
    throw new Error("Block editor nodes must be inside a BlockEditorWidget.");
  }

  return context;
}

/** Where a position is: the list it is in, at which depth, and its name. */
export interface Place {
  // The list's own field, as the server sent it for this depth (its
  // too_deep, its blocks' nested fields).
  field: ModelField;
  // 0 for the field's own list, 1 inside a block, and so on.
  depth: number;
  // "<field>.<block>.<field>…": the relations endpoint's name of the list.
  relationPrefix: string;
}

/** The place of the list that holds the position. */
export function placeAt(
  context: Pick<BlockEditorContextValue, "spec" | "name">,
  doc: PMNode,
  pos: number,
): Place {
  const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));
  let field = context.spec.field;
  let depth = 0;
  let relationPrefix = context.name;

  for (let level = 1; level <= $pos.depth; level++) {
    const slot = context.spec.slots.get($pos.node(level).type.name);

    if (!slot) {
      continue;
    }

    const definition = definitionIn(context.spec, field, slot.block);

    field = definition.fields[slot.field];
    depth += 1;
    relationPrefix = `${relationPrefix}.${slot.block}.${slot.field}`;
  }

  return { field, depth, relationPrefix };
}

/** Whether a position is in a block's rich text (an HTML field). */
export function inRichText(
  spec: EditorSpec,
  doc: PMNode,
  pos: number,
): boolean {
  const $pos = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));

  for (let level = $pos.depth; level > 0; level--) {
    const name = $pos.node(level).type.name;

    if (spec.riches.has(name)) {
      return true;
    }
    if (spec.slots.has(name)) {
      return false;
    }
  }

  return false;
}

/** A block type's definition as the list sends it, else the merged one. */
export function definitionIn(
  spec: EditorSpec,
  field: ModelField,
  block: string,
): BlockDefinition {
  return (
    (field.blocks ?? []).find((definition) => definition.name === block) ??
    spec.definitions.get(block) ?? {
      name: block,
      verbose_name: block,
      description: "",
      icon: null,
      fields: {},
    }
  );
}
