import { useEditorState, useTiptap } from "@tiptap/react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import {
  PiArrowArcLeftBold,
  PiArrowArcRightBold,
  PiListBulletsBold,
  PiListNumbersBold,
  PiTextBBold,
  PiTextItalicBold,
  PiTextStrikethroughBold,
  PiTextUnderlineBold,
} from "react-icons/pi";
import { TbClearFormatting } from "react-icons/tb";

import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { Toggle } from "@/components/ui/toggle";
import type { HeadingLevel, RichTextFeature } from "@/types";

import { HeadingMenu } from "./heading-menu";
import { ImageButton } from "./image-button";
import { LinkButton } from "./link-button";
import { TableButton } from "./table-menu";

export function FormattingMenu({
  features,
  headingLevels,
  onLink,
  variant = "toolbar",
  end,
}: {
  // The features the editor has; the others get no button.
  features: RichTextFeature[];
  headingLevels: HeadingLevel[];
  // Opens the link dialog.
  onLink: VoidFunction;
  // The toolbar above the field, or the menu floating above a selection
  // in focus mode: text styles, marks, link and lists only.
  variant?: "toolbar" | "bubble";
  // At the toolbar's end (the focus mode button).
  end?: ReactNode;
}) {
  const bubble = variant === "bubble";
  const { t } = useTranslation();
  const { editor } = useTiptap();
  const has = (feature: RichTextFeature) => features.includes(feature);
  const hasBlockTypes =
    has("heading") || has("blockquote") || has("code_block");
  const hasMarks =
    has("bold") || has("italic") || has("underline") || has("strike");
  const hasLists = has("ordered_list") || has("bullet_list");
  const state = useEditorState({
    editor,
    selector: ({ editor }) => ({
      bold: editor.isActive("bold"),
      italic: editor.isActive("italic"),
      underline: editor.isActive("underline"),
      strike: editor.isActive("strike"),
      orderedList: editor.isActive("orderedList"),
      bulletList: editor.isActive("bulletList"),
    }),
  });

  return (
    <div
      role={bubble ? "toolbar" : undefined}
      aria-label={bubble ? t("widgets.focus_mode.formatting") : undefined}
      className={
        bubble
          ? "cs-focus-bubble flex items-center gap-1 rounded-lg border bg-popover text-popover-foreground p-1 shadow-lg"
          : "border-b flex items-center gap-2 p-1 overflow-x-auto overflow-y-hidden"
      }
    >
      {!bubble && (
        <>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => editor?.chain().focus().undo().run()}
          >
            <PiArrowArcLeftBold />
          </Button>
          <Button
            size="sm"
            variant="ghost"
            onClick={() => editor?.chain().focus().redo().run()}
          >
            <PiArrowArcRightBold />
          </Button>
        </>
      )}

      {hasBlockTypes && (
        <div className={bubble ? "w-[132px]" : "w-[140px]"}>
          <HeadingMenu
            features={features}
            headingLevels={headingLevels}
            triggerClassName={
              bubble
                ? "h-8 border-0 shadow-none bg-transparent dark:bg-transparent"
                : undefined
            }
          />
        </div>
      )}

      {has("bold") && (
        <Toggle
          aria-label={t("widgets.rich_text_widget.bold")}
          pressed={state.bold}
          onPressedChange={() => editor?.chain().focus().toggleBold().run()}
        >
          <PiTextBBold />
        </Toggle>
      )}
      {has("italic") && (
        <Toggle
          aria-label={t("widgets.rich_text_widget.italic")}
          pressed={state.italic}
          onPressedChange={() => editor?.chain().focus().toggleItalic().run()}
        >
          <PiTextItalicBold />
        </Toggle>
      )}
      {has("underline") && (
        <Toggle
          aria-label={t("widgets.rich_text_widget.underline")}
          pressed={state.underline}
          onPressedChange={() =>
            editor?.chain().focus().toggleUnderline().run()
          }
        >
          <PiTextUnderlineBold />
        </Toggle>
      )}
      {has("strike") && (
        <Toggle
          aria-label={t("widgets.rich_text_widget.strike")}
          pressed={state.strike}
          onPressedChange={() => editor?.chain().focus().toggleStrike().run()}
        >
          <PiTextStrikethroughBold />
        </Toggle>
      )}

      {hasMarks && (
        <Separator orientation="vertical" className="h-auto! self-stretch" />
      )}

      {!bubble && (
        <Toggle
          pressed={state.orderedList}
          onClick={() =>
            editor?.chain().focus().unsetAllMarks().setNode("paragraph").run()
          }
        >
          <TbClearFormatting />
        </Toggle>
      )}

      {hasLists && !bubble && (
        <Separator orientation="vertical" className="h-auto! self-stretch" />
      )}

      {has("ordered_list") && (
        <Toggle
          aria-label={t("widgets.rich_text_widget.ordered_list")}
          pressed={state.orderedList}
          onClick={() => editor?.chain().focus().toggleOrderedList().run()}
        >
          <PiListNumbersBold />
        </Toggle>
      )}
      {has("bullet_list") && (
        <Toggle
          aria-label={t("widgets.rich_text_widget.bullet_list")}
          pressed={state.bulletList}
          onClick={() => editor?.chain().focus().toggleBulletList().run()}
        >
          <PiListBulletsBold />
        </Toggle>
      )}

      {bubble ? (
        <>
          {has("link") && (
            <>
              <Separator
                orientation="vertical"
                className="h-auto! self-stretch"
              />
              <LinkButton onClick={onLink} />
            </>
          )}
        </>
      ) : (
        <>
          {(has("link") || has("image") || has("table")) && (
            <Separator
              orientation="vertical"
              className="h-auto! self-stretch"
            />
          )}
          {has("link") && <LinkButton onClick={onLink} />}
          {has("image") && <ImageButton />}
          {has("table") && <TableButton />}
          {end}
        </>
      )}
    </div>
  );
}
