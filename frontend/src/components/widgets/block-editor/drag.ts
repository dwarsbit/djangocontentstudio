import { NodeSelection } from "@tiptap/pm/state";
import type { EditorView } from "@tiptap/pm/view";
import type { DragEvent } from "react";

import type { EditorSpec } from "./schema";

/** A line of text or a block in a list: what the handle moves. */
export interface Unit {
  pos: number;
  dom: HTMLElement;
}

/** The innermost line or block of a list under a point. */
export function unitAt(
  view: EditorView,
  spec: EditorSpec,
  left: number,
  top: number,
): Unit | null {
  const hit = view.posAtCoords({ left, top });

  if (!hit) {
    return null;
  }

  const pos = hit.inside >= 0 ? hit.inside : hit.pos;
  const $pos = view.state.doc.resolve(pos);

  for (let depth = $pos.depth; depth >= 0; depth--) {
    const list = $pos.node(depth);

    if (depth > 0 && !spec.slots.has(list.type.name)) {
      continue;
    }

    let start: number;

    if (depth === $pos.depth) {
      const node = $pos.nodeAfter ?? $pos.nodeBefore;

      if (!node) {
        return null;
      }
      start = $pos.nodeAfter ? pos : pos - node.nodeSize;
    } else {
      start = $pos.before(depth + 1);
    }

    const dom = view.nodeDOM(start);

    return dom instanceof HTMLElement ? { pos: start, dom } : null;
  }

  return null;
}

/**
 * Starts dragging a line or block by its handle: the editor moves it to
 * where it is dropped, like dragging selected text.
 */
export function startDrag(view: EditorView, unit: Unit, event: DragEvent) {
  const selection = NodeSelection.create(view.state.doc, unit.pos);

  view.dispatch(view.state.tr.setSelection(selection));

  const slice = selection.content();
  const { dom, text } = view.serializeForClipboard(slice);

  event.dataTransfer.clearData();
  event.dataTransfer.setData("text/html", dom.innerHTML);
  event.dataTransfer.setData("text/plain", text);
  event.dataTransfer.effectAllowed = "copyMove";
  event.dataTransfer.setDragImage(unit.dom, 0, 0);
  view.dragging = { slice, move: true };
}
