import "./focus-mode.css";

import type { Editor } from "@tiptap/core";
import { useEditorState } from "@tiptap/react";
import { Dialog as DialogPrimitive } from "radix-ui";
import { type ReactNode, useContext, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  PiArrowArcLeftBold,
  PiArrowArcRightBold,
  PiCornersOutBold,
  PiXBold,
} from "react-icons/pi";

import { EditorSaveContext } from "@/components/content-editor/editor-save";
import { useSaveShortcut } from "@/components/content-editor/save-shortcut";
import { Button } from "@/components/ui/button";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { isMac } from "@/lib/shortcuts";

import { FocusScrollContext, focusShortcutLabel } from "./use-focus-mode";

/** The button at the end of a field's toolbar that opens focus mode. */
export function FocusButton({ onClick }: { onClick: VoidFunction }) {
  const { t } = useTranslation();
  const label = t("widgets.focus_mode.open");

  return (
    <Tooltip>
      <TooltipContent>
        {label} <span className="opacity-60">{focusShortcutLabel()}</span>
      </TooltipContent>
      <TooltipTrigger asChild>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          className="ml-auto shrink-0"
          aria-label={label}
          aria-keyshortcuts={isMac() ? "Meta+Shift+F" : "Control+Shift+F"}
          onClick={onClick}
        >
          <PiCornersOutBold />
        </Button>
      </TooltipTrigger>
    </Tooltip>
  );
}

/** What field is open there, shown where the form showed it. */
export function FocusPlaceholder({ onClick }: { onClick: VoidFunction }) {
  const { t } = useTranslation();

  return (
    <div className="flex items-center justify-between gap-3 border border-dashed rounded-md px-4 py-6 text-sm text-muted-foreground">
      {t("widgets.focus_mode.editing")}
      <Button type="button" size="sm" variant="outline" onClick={onClick}>
        {t("widgets.focus_mode.back")}
      </Button>
    </div>
  );
}

function SaveShortcut({
  root,
  save,
}: {
  root: React.RefObject<HTMLElement | null>;
  save: (() => void) | null;
}) {
  useSaveShortcut(root, save);
  return null;
}

/**
 * The field alone, over the whole admin: a plain page, 1040px wide, with
 * a slim top bar (where the field is, undo and redo, Save and Done).
 * The field keeps its editor: the same text, history and value, in the
 * form as soon as you type. Done or Esc goes back to the form.
 */
export function FocusMode({
  editor,
  label,
  onClose,
  actions,
  onEscape,
  children,
}: {
  editor: Editor;
  // The field's name, as its label shows it.
  label: string;
  onClose: VoidFunction;
  // More buttons for the top bar (inserting an image or a table).
  actions?: ReactNode;
  // Esc for the editor first: true when it closed a menu of its own
  // (the / menu), which keeps focus mode open.
  onEscape?: () => boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const editorSave = useContext(EditorSaveContext);
  const contentRef = useRef<HTMLDivElement>(null);
  const [scroller, setScroller] = useState<HTMLElement | null>(null);
  const history = useEditorState({
    editor,
    selector: ({ editor }) => ({
      undo: editor.isEditable && editor.can().undo(),
      redo: editor.isEditable && editor.can().redo(),
    }),
  });

  return (
    <DialogPrimitive.Root
      open
      onOpenChange={(open) => {
        if (!open) {
          onClose();
        }
      }}
    >
      <DialogPrimitive.Portal>
        <DialogPrimitive.Content
          ref={contentRef}
          data-slot="focus-mode"
          aria-describedby={undefined}
          className="fixed inset-0 z-50 flex flex-col bg-background text-foreground outline-none data-[state=open]:animate-in data-[state=open]:fade-in-0"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            editor.chain().focus(null, { scrollIntoView: true }).run();
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            // The field is back in the form by now; the cursor stays.
            setTimeout(() => {
              if (!editor.isDestroyed) {
                editor.commands.focus(null, { scrollIntoView: true });
              }
            });
          }}
          onEscapeKeyDown={(event) => {
            if (onEscape?.()) {
              event.preventDefault();
            }
          }}
        >
          <SaveShortcut root={contentRef} save={editorSave?.save ?? null} />
          <div className="h-13 shrink-0 flex items-center gap-2 px-3 sm:pl-3 sm:pr-4">
            <DialogPrimitive.Close asChild>
              <Button
                type="button"
                size="icon-sm"
                variant="ghost"
                aria-label={t("widgets.focus_mode.close")}
              >
                <PiXBold />
              </Button>
            </DialogPrimitive.Close>
            <div className="flex items-center gap-1.5 min-w-0 text-sm">
              {(editorSave?.trail ?? []).map((crumb, index) => (
                <span
                  key={index}
                  className="flex items-center gap-1.5 min-w-0 text-muted-foreground max-md:hidden"
                >
                  <span className="truncate first-letter:uppercase">
                    {crumb}
                  </span>
                  <span className="text-muted-foreground/50">/</span>
                </span>
              ))}
              <DialogPrimitive.Title className="font-medium truncate first-letter:uppercase">
                {label}
              </DialogPrimitive.Title>
            </div>
            <div className="flex-1" />
            {editorSave?.dirty && (
              <span className="flex items-center gap-1.5 text-sm text-muted-foreground mr-1 max-lg:hidden">
                <span className="size-1.5 rounded-full bg-warning" />
                {t("widgets.focus_mode.unsaved")}
              </span>
            )}
            {actions}
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              aria-label={t("widgets.focus_mode.undo")}
              disabled={!history.undo}
              onClick={() => editor.chain().focus().undo().run()}
            >
              <PiArrowArcLeftBold />
            </Button>
            <Button
              type="button"
              size="icon-sm"
              variant="ghost"
              aria-label={t("widgets.focus_mode.redo")}
              disabled={!history.redo}
              onClick={() => editor.chain().focus().redo().run()}
            >
              <PiArrowArcRightBold />
            </Button>
            {editorSave && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!editorSave.save}
                onClick={() => editorSave.save?.()}
              >
                {t("common.save")}
              </Button>
            )}
            <Button type="button" size="sm" onClick={onClose}>
              {t("common.done")}
            </Button>
          </div>
          <div
            ref={setScroller}
            className="flex-1 min-h-0 overflow-y-auto scrollbar"
          >
            <FocusScrollContext value={scroller}>
              <div className="cs-focus-mode mx-auto w-full max-w-[1040px] px-6 pt-10 pb-[40vh] sm:pt-16">
                {children}
              </div>
            </FocusScrollContext>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
