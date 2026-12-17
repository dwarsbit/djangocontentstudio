import type { Editor } from "@tiptap/core";
import { NodeSelection } from "@tiptap/pm/state";
import { type RefObject, useEffect, useRef, useState } from "react";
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
 * click selects it, for the keyboard: Delete, copy and paste). Lines
 * and blocks inside a block get the same handle, in the margin beside
 * them.
 */
/** The room the handle takes left of its line, in pixels. */
const GUTTER_WIDTH = 50;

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
  const current = useRef<Unit | null>(null);

  useEffect(() => {
    current.current = unit;
  }, [unit]);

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
      // On the way from a line to its handle: the pointer crosses the
      // padding of the block around it, keep the line.
      if (current.current?.dom.isConnected) {
        const rect = current.current.dom.getBoundingClientRect();

        if (
          event.clientY >= rect.top &&
          event.clientY <= rect.bottom &&
          event.clientX < rect.left &&
          event.clientX >= rect.left - GUTTER_WIDTH
        ) {
          return;
        }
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
  // A block drags by its own tab: the gutter only adds after it.
  const isBlock = !isTextNode(node);
  const choices = blocksFor(context, editor, after);
  // Lines of text: the handle sits by the first line.
  const lineHeight = node.isTextblock
    ? Math.min(rect.height, 28)
    : Math.min(rect.height, 32);

  return (
    <div
      data-block-gutter=""
      contentEditable={false}
      className={cn(
        // No margin to hover on a phone: "/" and the lists' buttons add.
        "absolute z-20 flex items-center gap-0.5 rounded-md max-sm:hidden",
        // Inside a block it may sit on a border or a column guide.
        place.depth > 0 && "bg-background",
      )}
      style={{
        top: rect.top - box.top + (lineHeight - 24) / 2,
        left: rect.left - box.left - GUTTER_WIDTH,
      }}
    >
      {choices.length > 0 ? (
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
