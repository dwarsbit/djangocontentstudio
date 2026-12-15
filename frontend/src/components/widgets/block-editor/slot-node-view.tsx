import {
  NodeViewContent,
  type NodeViewProps,
  NodeViewWrapper,
} from "@tiptap/react";
import { useTranslation } from "react-i18next";
import { PiPlusBold } from "react-icons/pi";

import { Button } from "@/components/ui/button";
import { BlockPicker } from "@/components/widgets/block-widget/block-picker";
import { cn } from "@/lib/utils";

import { blocksFor, insertBlock, newBlockNode } from "./commands";
import { definitionIn, placeAt, useBlockEditor } from "./context";
import { textBlockOf } from "./schema";

/**
 * One block field of a block: its list, edited in place. A list that
 * takes text is typed in like the page; a list of blocks only has a
 * button to add one (in a columns block: a column).
 */
export function SlotNodeView({ node, editor, getPos }: NodeViewProps) {
  const { t } = useTranslation();
  const context = useBlockEditor();
  const slot = context.spec.slots.get(node.type.name);
  const pos = getPos();

  if (!slot || pos === undefined) {
    return (
      <NodeViewWrapper>
        <NodeViewContent />
      </NodeViewWrapper>
    );
  }

  // The list's field here: inside this slot.
  const place = placeAt(context, editor.state.doc, pos + 1);
  const container = editor.state.doc.resolve(pos).parent;
  const outer = placeAt(context, editor.state.doc, pos);
  const definition = definitionIn(context.spec, outer.field, slot.block);
  const field = place.field;
  const takesText = !!textBlockOf(field);
  const isColumns = definition.layout === "columns";
  // One list of columns: its blocks side by side.
  const blocksSideBySide = isColumns && container.childCount === 1;
  const showLabel = container.childCount > 1 && !isColumns;
  const editable = !context.disabled && editor.isEditable;
  const end = pos + node.nodeSize - 1;
  const choices = editable ? blocksFor(context, editor, end) : [];
  const error = context.errors.get(String(container.attrs.id ?? ""))?.fields[
    slot.field
  ];

  if (field.too_deep) {
    return (
      <NodeViewWrapper className="hidden">
        <NodeViewContent />
      </NodeViewWrapper>
    );
  }

  return (
    <NodeViewWrapper
      className={cn(
        "cs-slot min-w-0",
        !blocksSideBySide && "rounded-md",
        isColumns && !blocksSideBySide && "border border-dashed p-2",
      )}
      data-slot-field={slot.field}
    >
      {showLabel && (
        <div
          contentEditable={false}
          className="text-xs font-medium text-muted-foreground mb-1 select-none first-letter:uppercase"
        >
          {field.verbose_name}
        </div>
      )}
      <NodeViewContent
        className={cn(
          "cs-slot-content",
          takesText && "cs-slot-text",
          blocksSideBySide && "cs-layout-columns",
        )}
      />
      {error && (
        <p contentEditable={false} className="text-sm text-destructive mt-1">
          {error}
        </p>
      )}
      {!takesText && choices.length > 0 && (
        <div contentEditable={false} className="mt-2">
          <BlockPicker
            blocks={choices}
            // The editor keeps the focus, in the new block.
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              editor.view.focus();
            }}
            onSelect={(choice) => {
              const block = newBlockNode(
                context.spec,
                editor,
                definitionIn(context.spec, field, choice.name),
                field,
              );

              if (block) {
                insertBlock(editor, end, block);
              }
            }}
            trigger={
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="w-full border-dashed shadow-none text-accent-foreground"
              >
                <PiPlusBold />
                {choices.length === 1
                  ? t("widgets.block_editor.add", {
                      block: choices[0].verbose_name,
                    })
                  : t("widgets.block_widget.add_block")}
              </Button>
            }
          />
        </div>
      )}
    </NodeViewWrapper>
  );
}
