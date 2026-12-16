import type { Editor } from "@tiptap/core";
import { NodeSelection } from "@tiptap/pm/state";
import { type RefObject, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { PiDotsSixVerticalBold, PiPlusBold } from "react-icons/pi";

import { BlockPicker } from "@/components/widgets/block-widget/block-picker";
import { cn } from "@/lib/utils";

import { blocksFor, insertBlock, newBlockNode } from "./commands";
import { type BlockEditorContextValue, definitionIn, placeAt } from "./context";
import { startDrag, type Unit, unitAt } from "./drag";
import { isTextNode } from "./schema";

/**
 * The handle beside the line or block under the pointer: "+" adds a
 * block after it, and the grip drags it anywhere a list takes it (a
 * click selects it, for the keyboard: Delete, copy and paste).
 */
export function Gutter({
  editor,
  context,
  container,
}: {
  editor: Editor;
  context: BlockEditorContextValue;
  container: RefObject<HTMLDivElement | null>;
}) {
  const { t } = useTranslation();
  const [unit, setUnit] = useState<Unit | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    const element = container.current;

    if (!element) {
      return;
    }

    function onMove(event: MouseEvent) {
      if (menuOpen || editor.isDestroyed) {
        return;
      }
      // Over the handle itself: keep the line it belongs to.
      if ((event.target as HTMLElement).closest("[data-block-gutter]")) {
        return;
      }

      const content = editor.view.dom.getBoundingClientRect();
      const left = Math.max(event.clientX, content.left + 1);

      setUnit(unitAt(editor.view, context.spec, left, event.clientY));
    }

    function onLeave() {
      if (!menuOpen) {
        setUnit(null);
      }
    }

    element.addEventListener("mousemove", onMove);
    element.addEventListener("mouseleave", onLeave);
    return () => {
      element.removeEventListener("mousemove", onMove);
      element.removeEventListener("mouseleave", onLeave);
    };
  }, [container, context.spec, editor, menuOpen]);

  // Edits move or remove lines: start over at the next pointer move.
  useEffect(() => {
    const clear = () => setUnit(null);

    editor.on("update", clear);
    return () => {
      editor.off("update", clear);
    };
  }, [editor]);

  if (!unit || !container.current || !unit.dom.isConnected) {
    return null;
  }

  const box = container.current.getBoundingClientRect();
  const rect = unit.dom.getBoundingClientRect();
  const node = editor.state.doc.nodeAt(unit.pos);

  if (!node) {
    return null;
  }

  const after = unit.pos + node.nodeSize;
  const place = placeAt(context, editor.state.doc, unit.pos);
  // Inside a block there is little room: only the grip. Its lists add
  // blocks with "/" or their own button.
  const nested = place.depth > 0;
  // A block drags by its own tab: the gutter only adds after it.
  const isBlock = !isTextNode(node);

  if (nested && isBlock) {
    return null;
  }
  const choices = nested ? [] : blocksFor(context, editor, after);
  // Lines of text: the handle sits by the first line.
  const lineHeight = node.isTextblock
    ? Math.min(rect.height, 28)
    : Math.min(rect.height, 32);

  return (
    <div
      data-block-gutter=""
      contentEditable={false}
      className="absolute z-20 flex items-center gap-0.5"
      style={{
        top: rect.top - box.top + (lineHeight - 24) / 2,
        left: rect.left - box.left - (nested ? 24 : 50),
      }}
    >
      {nested ? null : choices.length > 0 ? (
        <BlockPicker
          blocks={choices}
          onOpenChange={setMenuOpen}
          // The editor keeps the focus, in the new block.
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            editor.view.focus();
          }}
          onSelect={(choice) => {
            const block = newBlockNode(
              context.spec,
              editor,
              definitionIn(context.spec, place.field, choice.name),
              place.field,
            );

            if (block) {
              insertBlock(editor, after, block);
            }
            setUnit(null);
          }}
          trigger={
            <button
              type="button"
              aria-label={t("widgets.block_editor.insert")}
              className={cn(
                "size-6 flex items-center justify-center rounded-md text-muted-foreground cursor-pointer outline-none",
                "hover:bg-foreground/5 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
              )}
            >
              <PiPlusBold className="size-3.5" />
            </button>
          }
        />
      ) : (
        <span className="size-6" />
      )}
      {!isBlock && (
        <button
          type="button"
          draggable
          aria-label={t("widgets.block_editor.drag")}
          className={cn(
            "size-6 flex items-center justify-center rounded-md text-muted-foreground outline-none",
            "cursor-grab active:cursor-grabbing hover:bg-foreground/5 hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring",
          )}
          onDragStart={(event) => startDrag(editor.view, unit, event)}
          onDragEnd={() => setUnit(null)}
          onClick={() => {
            const { view } = editor;

            view.dispatch(
              view.state.tr.setSelection(
                NodeSelection.create(view.state.doc, unit.pos),
              ),
            );
            view.focus();
          }}
        >
          <PiDotsSixVerticalBold className="size-3.5" />
        </button>
      )}
    </div>
  );
}
