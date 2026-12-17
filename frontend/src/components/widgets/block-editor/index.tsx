import "@/components/widgets/rich-text-widget/rich-text.css";
import "./block-editor.css";

import { getSchema } from "@tiptap/core";
import { Placeholder } from "@tiptap/extensions";
import { Tiptap, useEditor } from "@tiptap/react";
import { exitSuggestion } from "@tiptap/suggestion";
import * as R from "ramda";
import { useEffect, useMemo, useRef, useState } from "react";
import { get, useFormState } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { PiWarningBold } from "react-icons/pi";

import {
  FocusButton,
  FocusMode,
  FocusPlaceholder,
} from "@/components/widgets/focus-mode/focus-mode";
import { useFocusMode } from "@/components/widgets/focus-mode/use-focus-mode";
import { FocusBubbleMenu } from "@/components/widgets/rich-text-widget/components/focus-bubble-menu";
import { FormattingMenu } from "@/components/widgets/rich-text-widget/components/formatting-menu";
import { ImageButton } from "@/components/widgets/rich-text-widget/components/image-button";
import { LinkMenu } from "@/components/widgets/rich-text-widget/components/link-button";
import { LinkDialog } from "@/components/widgets/rich-text-widget/components/link-dialog";
import {
  TableButton,
  TableMenu,
} from "@/components/widgets/rich-text-widget/components/table-menu";
import {
  ALL_FEATURES,
  ALL_HEADING_LEVELS,
} from "@/components/widgets/rich-text-widget/extensions";
import {
  type ImageOptions,
  ImageOptionsContext,
  ORIGINAL_SIZE,
} from "@/components/widgets/rich-text-widget/image-utils";
import { useDiscover } from "@/hooks/use-discover";
import type { BlockValue, Model, ModelField, WidgetProps } from "@/types";

import { findBlockPos } from "./commands";
import { BlockEditorContext, type BlockEditorContextValue } from "./context";
import { blocksToDoc, docToBlocks, type IdFix } from "./convert";
import { errorsByBlock } from "./errors";
import { Gutter } from "./gutter";
import { buildSpec, getEditorExtensions, textBlockOf } from "./schema";
import { SlashMenu, slashMenuKey } from "./slash-menu";

const asBlocks = (value: unknown): BlockValue[] =>
  Array.isArray(value) ? (value as BlockValue[]) : [];

/**
 * A BlockField as one document: text between blocks is typed like in
 * the rich text editor and saved as the field's text block; every other
 * block is a card in the text, and a block's own block fields are lists
 * inside it. "/" or the "+" beside a line adds a block; the grip moves
 * lines and blocks, also into and out of other blocks.
 */
export function BlockEditorWidget({
  value,
  onChange,
  field,
  model,
  name,
}: {
  field: ModelField;
  model: Model;
  name: string;
} & WidgetProps<BlockValue[] | null>) {
  const disabled = !!field.readonly;
  const { t } = useTranslation();
  const { data: discover } = useDiscover();
  const { errors: formErrors } = useFormState({ name });
  const container = useRef<HTMLDivElement>(null);
  const [linkDialog, setLinkDialog] = useState(false);
  const focus = useFocusMode();

  // The editor is made once, for the field as the page loaded it.
  const [setup] = useState(() => {
    const spec = buildSpec(field);
    const extensions = [
      ...getEditorExtensions(spec),
      SlashMenu.configure({
        context: { spec, name },
        translate: (key: string) => t(key),
      }),
      // Shown in focus mode only (focus-mode.css), on text lines.
      ...(textBlockOf(field)
        ? [
            Placeholder.configure({
              placeholder: t("widgets.focus_mode.placeholder_blocks"),
            }),
          ]
        : []),
    ];

    return { spec, extensions, schema: getSchema(extensions) };
  });
  const { spec } = setup;

  // The values this widget reported: one of them coming back, even one
  // that a later edit already replaced, needs no new document.
  const emitted = useRef(new WeakSet<object>());

  const editor = useEditor({
    extensions: setup.extensions,
    content: blocksToDoc(spec, setup.schema, value).toJSON(),
    editable: !disabled,
    editorProps: { attributes: { class: "rich-text-field cs-block-editor" } },
    onUpdate({ editor }) {
      const fixes: IdFix[] = [];
      const blocks = docToBlocks(spec, editor.state.doc, fixes);

      if (fixes.length) {
        // The ids go into the document first, right after this update;
        // that update reports the value.
        queueMicrotask(() => {
          if (editor.isDestroyed) {
            return;
          }

          const current: IdFix[] = [];
          const { tr } = editor.state;

          docToBlocks(spec, editor.state.doc, current);
          for (const fix of current) {
            tr.setNodeAttribute(fix.pos, fix.attr, fix.id);
          }
          editor.view.dispatch(tr.setMeta("addToHistory", false));
        });
        return;
      }

      emitted.current.add(blocks);
      onChange?.(blocks);
    },
  });

  // A value from elsewhere (a restored version, recovered changes).
  useEffect(() => {
    if (
      editor.isDestroyed ||
      (typeof value === "object" &&
        value !== null &&
        emitted.current.has(value))
    ) {
      return;
    }

    if (R.equals(asBlocks(value), docToBlocks(spec, editor.state.doc))) {
      return;
    }

    const doc = blocksToDoc(spec, editor.schema, value);
    const tr = editor.state.tr
      .replaceWith(0, editor.state.doc.content.size, doc.content)
      .setMeta("addToHistory", false);

    editor.view.dispatch(tr);
  }, [editor, spec, value]);

  useEffect(() => {
    if (editor.isEditable === disabled) {
      // No update event: the value did not change.
      editor.setEditable(!disabled, false);
    }
  }, [disabled, editor]);

  const errors = useMemo(
    () => errorsByBlock(get(formErrors, name), asBlocks(value)),
    [formErrors, name, value],
  );
  const context = useMemo<BlockEditorContextValue>(
    () => ({ spec, model, name, errors, disabled: !!disabled }),
    [spec, model, name, errors, disabled],
  );

  const mediaLibrary = discover?.media_library;
  const canPickImages = !!mediaLibrary?.enabled;
  const imageOptions = useMemo<ImageOptions>(
    () => ({
      sizes: [ORIGINAL_SIZE, ...(mediaLibrary?.image_sizes ?? [])],
      canPick: canPickImages,
      metadataAttr: mediaLibrary?.metadata ?? null,
    }),
    [mediaLibrary, canPickImages],
  );
  const linkModels = useMemo(
    () =>
      (discover?.models ?? []).filter(
        (item) => item.admin.linkable && !item.inline_only,
      ),
    [discover],
  );
  // Text between blocks, or in blocks' rich text fields.
  const takesText = !!textBlockOf(field) || spec.riches.size > 0;

  // The block under the pointer, innermost only, shows its tab and
  // actions (CSS hover would show every block around it too).
  useEffect(() => {
    const element = container.current;
    let hovered: Element | null = null;

    if (!element) {
      return;
    }

    const set = (next: Element | null) => {
      if (next !== hovered) {
        hovered?.classList.remove("cs-hover");
        next?.classList.add("cs-hover");
        hovered = next;
      }
    };
    const onOver = (event: MouseEvent) =>
      set((event.target as Element).closest?.(".cs-block") ?? null);
    const onLeave = () => set(null);

    element.addEventListener("mouseover", onOver);
    element.addEventListener("mouseleave", onLeave);
    return () => {
      element.removeEventListener("mouseover", onOver);
      element.removeEventListener("mouseleave", onLeave);
      set(null);
    };
    // The document moves between the form and focus mode.
  }, [focus.open]);

  const toolbarFeatures = ALL_FEATURES.filter(
    (feature) => feature !== "image" || canPickImages,
  );
  const errorList = errors.size > 0 && (
    <div
      role="alert"
      className="mb-2 rounded-md border border-destructive/40 bg-destructive/5 px-3 py-2 text-sm text-destructive"
    >
      <div className="flex items-center gap-2 font-medium">
        <PiWarningBold aria-hidden />
        {t("widgets.block_editor.errors", { count: errors.size })}
      </div>
      <ul className="mt-1 space-y-0.5">
        {[...errors.entries()].map(([id, error]) => (
          <li key={id}>
            <button
              type="button"
              className="underline underline-offset-2 cursor-pointer text-left"
              onClick={() => {
                const pos = findBlockPos(editor, id);
                const dom = pos === null ? null : editor.view.nodeDOM(pos);

                if (dom instanceof HTMLElement) {
                  dom.scrollIntoView({ block: "center" });
                }
              }}
            >
              {error.message ?? Object.values(error.fields)[0]}
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
  // The document with its margin (+ and grip) and menus: in the form, or
  // in focus mode.
  const editorArea = (className: string) => (
    <>
      <div ref={container} className={className}>
        <Tiptap.Content />
        {!disabled && (
          <Gutter editor={editor} context={context} container={container} />
        )}
      </div>
      <TableMenu editor={editor} />
      <LinkMenu
        editor={editor}
        models={discover?.models ?? []}
        onEdit={() => setLinkDialog(true)}
      />
    </>
  );
  const focusButton = <FocusButton onClick={() => focus.setOpen(true)} />;

  return (
    <BlockEditorContext.Provider value={context}>
      <Tiptap editor={editor}>
        <ImageOptionsContext.Provider value={imageOptions}>
          {!focus.open && errorList}
          <div
            {...focus.wrapperProps}
            className="border border-solid rounded-md bg-background focus-within:border-ring"
          >
            {takesText ? (
              <FormattingMenu
                features={toolbarFeatures}
                headingLevels={ALL_HEADING_LEVELS}
                onLink={() => setLinkDialog(true)}
                end={focusButton}
              />
            ) : (
              <div className="border-b flex items-center p-1">
                {focusButton}
              </div>
            )}
            {focus.open ? (
              <div className="p-4">
                <FocusPlaceholder onClick={() => focus.setOpen(false)} />
              </div>
            ) : (
              editorArea("relative pl-12 pr-3")
            )}
            {linkDialog && (
              <LinkDialog
                editor={editor}
                linkModels={linkModels}
                onClose={() => setLinkDialog(false)}
              />
            )}
          </div>
          {focus.open && (
            <FocusMode
              editor={editor}
              label={field.verbose_name || name}
              onClose={() => focus.setOpen(false)}
              onEscape={() => {
                // The page's Esc reaches the editor too late: the / menu
                // closes here.
                if (!slashMenuKey.getState(editor.state)?.active) {
                  return false;
                }
                exitSuggestion(editor.view, slashMenuKey);
                return true;
              }}
              actions={
                takesText && (
                  <>
                    {canPickImages && <ImageButton />}
                    <TableButton />
                  </>
                )
              }
            >
              {errorList}
              {/* The margin for + and the grip sits left of the text. */}
              {editorArea("relative pl-12 sm:-ml-12")}
              {takesText && (
                <FocusBubbleMenu
                  editor={editor}
                  features={toolbarFeatures}
                  headingLevels={ALL_HEADING_LEVELS}
                  onLink={() => setLinkDialog(true)}
                />
              )}
            </FocusMode>
          )}
        </ImageOptionsContext.Provider>
      </Tiptap>
    </BlockEditorContext.Provider>
  );
}
