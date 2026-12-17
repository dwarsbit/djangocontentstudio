import "./rich-text.css";

import type { Editor } from "@tiptap/core";
import { Placeholder } from "@tiptap/extensions";
import { Tiptap, useEditor } from "@tiptap/react";
import * as R from "ramda";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  FocusButton,
  FocusMode,
  FocusPlaceholder,
} from "@/components/widgets/focus-mode/focus-mode";
import { useFocusMode } from "@/components/widgets/focus-mode/use-focus-mode";
import { useDiscover } from "@/hooks/use-discover";
import { useUpload } from "@/hooks/use-upload";
import type { MediaItem, ModelField, RichTextWidgetOptions } from "@/types";

import { FocusBubbleMenu } from "./components/focus-bubble-menu";
import { FormattingMenu } from "./components/formatting-menu";
import { ImageButton } from "./components/image-button";
import { LinkMenu } from "./components/link-button";
import { LinkDialog } from "./components/link-dialog";
import { TableButton, TableMenu } from "./components/table-menu";
import { ALL_FEATURES, ALL_HEADING_LEVELS, getExtensions } from "./extensions";
import {
  imageAttributes,
  type ImageOptions,
  ImageOptionsContext,
  ORIGINAL_SIZE,
} from "./image-utils";

/** The image files among a paste or drop. */
function imageFiles(data: DataTransfer | null): File[] {
  return Array.from(data?.files ?? []).filter((file) =>
    file.type.startsWith("image/"),
  );
}

export function RichTextWidget({
  value,
  onChange,
  disabled,
  options = {},
  field,
  name,
}: RichtTextProps) {
  const { t } = useTranslation();
  const { data: discover } = useDiscover();
  const focus = useFocusMode();
  const features = options.features ?? ALL_FEATURES;
  const headingLevels = options.heading_levels ?? ALL_HEADING_LEVELS;
  const mediaLibrary = discover?.media_library;
  const canPickImages = features.includes("image") && !!mediaLibrary?.enabled;
  const imageOptions = useMemo<ImageOptions>(() => {
    const known = mediaLibrary?.image_sizes ?? [];
    const sizes = options.image_sizes
      ? options.image_sizes.filter(
          (size) => size === ORIGINAL_SIZE || known.includes(size),
        )
      : [ORIGINAL_SIZE, ...known];

    return {
      sizes: R.isEmpty(sizes) ? [ORIGINAL_SIZE] : sizes,
      canPick: canPickImages,
      metadataAttr: mediaLibrary?.metadata ?? null,
    };
  }, [mediaLibrary, options.image_sizes, canPickImages]);
  const models = useMemo(() => discover?.models ?? [], [discover]);
  const linkModels = useMemo(
    () =>
      models.filter(
        (model) =>
          model.admin.linkable &&
          !model.inline_only &&
          (!options.link_models || options.link_models.includes(model.label)),
      ),
    [models, options.link_models],
  );
  const [linkDialog, setLinkDialog] = useState(false);
  const upload = useUpload();

  // Pasted and dropped image files go to the media library; the
  // editor's handlers are created once, so they read the latest state.
  const pasteRef = useRef<
    (editor: Editor, files: File[], pos?: number) => void
  >(() => {});
  const canPasteRef = useRef(false);

  useEffect(() => {
    canPasteRef.current = canPickImages;
    pasteRef.current = (editor, files, pos) => {
      void (async () => {
        const items = (await upload(files)).filter(
          (item): item is MediaItem => !R.isNil(item) && item.type === "image",
        );

        if (R.isEmpty(items)) {
          return;
        }

        const content = items.map((item) => ({
          type: "mediaImage",
          attrs: imageAttributes(
            item,
            imageOptions.sizes[0],
            imageOptions.metadataAttr,
          ),
        }));
        const chain = editor.chain().focus();

        (pos === undefined
          ? chain.insertContent(content)
          : chain.insertContentAt(pos, content)
        ).run();
      })();
    };
  }, [canPickImages, imageOptions, upload]);

  // The editor is created once; its extensions follow the options it
  // was created with.
  const [extensions] = useState(() => [
    ...getExtensions(options.features, headingLevels),
    // Shown in focus mode only (focus-mode.css).
    Placeholder.configure({
      placeholder: t("widgets.focus_mode.placeholder"),
    }),
  ]);
  const editor = useEditor({
    extensions,
    content: value ?? "",
    editable: !disabled,
    editorProps: {
      attributes: {
        class: "rich-text-field",
      },
      handlePaste(_view, event) {
        const files = imageFiles(event.clipboardData);

        if (!canPasteRef.current || R.isEmpty(files)) {
          return false;
        }

        pasteRef.current(editor, files);
        return true;
      },
      handleDrop(view, event, _slice, moved) {
        const files = imageFiles(event.dataTransfer);

        if (moved || !canPasteRef.current || R.isEmpty(files)) {
          return false;
        }

        const pos = view.posAtCoords({
          left: event.clientX,
          top: event.clientY,
        })?.pos;

        event.preventDefault();
        pasteRef.current(editor, files, pos);
        return true;
      },
    },
    onUpdate({ editor }) {
      onChange?.(editor.getHTML());
    },
  });
  /*
   * Update editor state if it doesn't match
   * the current value.
   */
  useEffect(() => {
    if (value !== editor.getHTML()) {
      editor.commands.setContent(value ?? "");
    }
  }, [value, editor]);

  const toolbarFeatures = features.filter(
    (feature) => feature !== "image" || canPickImages,
  );
  // The table and link menus go with the text: in the form, or in focus
  // mode.
  const menus = (
    <>
      {features.includes("table") && <TableMenu editor={editor} />}
      {features.includes("link") && (
        <LinkMenu
          editor={editor}
          models={models}
          onEdit={() => setLinkDialog(true)}
        />
      )}
    </>
  );

  return (
    <Tiptap editor={editor}>
      <ImageOptionsContext.Provider value={imageOptions}>
        <div
          {...focus.wrapperProps}
          className="border border-solid rounded-md bg-background focus-within:border-ring"
        >
          <FormattingMenu
            features={toolbarFeatures}
            headingLevels={headingLevels}
            onLink={() => setLinkDialog(true)}
            end={<FocusButton onClick={() => focus.setOpen(true)} />}
          />
          {focus.open ? (
            <div className="p-4">
              <FocusPlaceholder onClick={() => focus.setOpen(false)} />
            </div>
          ) : (
            <>
              <div className="max-h-[600px] overflow-y-auto scrollbar">
                <Tiptap.Content />
              </div>
              {menus}
            </>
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
            label={field?.verbose_name || name || ""}
            onClose={() => focus.setOpen(false)}
            actions={
              <>
                {toolbarFeatures.includes("image") && <ImageButton />}
                {toolbarFeatures.includes("table") && <TableButton />}
              </>
            }
          >
            <Tiptap.Content />
            {menus}
            <FocusBubbleMenu
              editor={editor}
              features={toolbarFeatures}
              headingLevels={headingLevels}
              onLink={() => setLinkDialog(true)}
            />
          </FocusMode>
        )}
      </ImageOptionsContext.Provider>
    </Tiptap>
  );
}

interface RichtTextProps {
  value?: string | null;
  onChange?(value: string): void;
  disabled?: boolean;
  options?: RichTextWidgetOptions;
  field?: ModelField;
  name?: string;
}
