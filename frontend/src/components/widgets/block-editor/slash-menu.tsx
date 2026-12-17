import { type Editor, Extension, type Range } from "@tiptap/core";
import { PluginKey } from "@tiptap/pm/state";
import { ReactRenderer } from "@tiptap/react";
import { Suggestion } from "@tiptap/suggestion";
import type { ReactNode } from "react";
import {
  PiCodeBold,
  PiListBulletsBold,
  PiListNumbersBold,
  PiQuotesBold,
  PiTextHOneBold,
  PiTextHThreeBold,
  PiTextHTwoBold,
} from "react-icons/pi";

import { BlockIcon } from "@/components/widgets/block-widget/block-icon";
import type { BlockDefinition } from "@/types";

import { blocksFor, insertBlock, newBlockNode } from "./commands";
import {
  type BlockEditorContextValue,
  definitionIn,
  inRichText,
  placeAt,
} from "./context";
import { textBlockOf } from "./schema";
import {
  type SlashMenuHandle,
  SlashMenuList,
  type SlashMenuListProps,
} from "./slash-menu-list";

/**
 * The "/" menu: typed at the start of a line, it lists the text styles
 * and the blocks the list at the cursor takes, filtered as you type.
 */

export interface SlashItem {
  key: string;
  group: "text" | "blocks";
  // A translation key, or a block's own name.
  label: string;
  description?: string;
  icon: ReactNode;
  search: string;
  run(editor: Editor, range: Range): void;
}

const TEXT_STYLES: {
  key: string;
  label: string;
  icon: ReactNode;
  run(editor: Editor): void;
}[] = [
  {
    key: "heading2",
    label: "widgets.rich_text_widget.heading2",
    icon: <PiTextHTwoBold />,
    run: (editor) => editor.chain().focus().setHeading({ level: 2 }).run(),
  },
  {
    key: "heading3",
    label: "widgets.rich_text_widget.heading3",
    icon: <PiTextHThreeBold />,
    run: (editor) => editor.chain().focus().setHeading({ level: 3 }).run(),
  },
  {
    key: "heading1",
    label: "widgets.rich_text_widget.heading1",
    icon: <PiTextHOneBold />,
    run: (editor) => editor.chain().focus().setHeading({ level: 1 }).run(),
  },
  {
    key: "bullet_list",
    label: "widgets.rich_text_widget.bullet_list",
    icon: <PiListBulletsBold />,
    run: (editor) => editor.chain().focus().toggleBulletList().run(),
  },
  {
    key: "ordered_list",
    label: "widgets.rich_text_widget.ordered_list",
    icon: <PiListNumbersBold />,
    run: (editor) => editor.chain().focus().toggleOrderedList().run(),
  },
  {
    key: "blockquote",
    label: "widgets.rich_text_widget.blockquote",
    icon: <PiQuotesBold />,
    run: (editor) => editor.chain().focus().toggleBlockquote().run(),
  },
  {
    key: "codeBlock",
    label: "widgets.rich_text_widget.codeBlock",
    icon: <PiCodeBold />,
    run: (editor) => editor.chain().focus().toggleCodeBlock().run(),
  },
];

/** The menu's items at a position, before filtering. */
export function slashItems(
  context: Pick<BlockEditorContextValue, "spec" | "name">,
  editor: Editor,
  pos: number,
  translate: (key: string) => string,
): SlashItem[] {
  const place = placeAt(context, editor.state.doc, pos);
  const takesText =
    !!textBlockOf(place.field) ||
    inRichText(context.spec, editor.state.doc, pos);
  const text: SlashItem[] = takesText
    ? TEXT_STYLES.map((style) => ({
        key: style.key,
        group: "text",
        label: translate(style.label),
        icon: style.icon,
        search: translate(style.label),
        run: (editor, range) => {
          editor.chain().focus().deleteRange(range).run();
          style.run(editor);
        },
      }))
    : [];

  const blocks: SlashItem[] = blocksFor(context, editor, pos).map(
    (definition: BlockDefinition) => ({
      key: `block:${definition.name}`,
      group: "blocks",
      label: definition.verbose_name,
      description: definition.description,
      icon: <BlockIcon icon={definition.icon} />,
      search: `${definition.verbose_name} ${definition.description} ${definition.name}`,
      run: (editor, range) => {
        const node = newBlockNode(
          context.spec,
          editor,
          definitionIn(context.spec, place.field, definition.name),
          place.field,
        );

        if (!node) {
          return;
        }

        editor.chain().focus().deleteRange(range).run();

        // An empty line becomes the block; else it goes after the line.
        const { $from } = editor.state.selection;
        const line = $from.parent;

        if (line.isTextblock && line.childCount === 0 && $from.depth > 0) {
          const from = $from.before();
          const tr = editor.state.tr.delete(from, $from.after());

          editor.view.dispatch(tr);
          insertBlock(editor, from, node);
        } else {
          insertBlock(editor, $from.after(), node);
        }
      },
    }),
  );

  return [...blocks, ...text];
}

/** Items whose words all start a word of the item, like "hea 2". */
export function filterItems(items: SlashItem[], query: string): SlashItem[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);

  return items.filter((item) => {
    const haystack = item.search.toLowerCase();
    return words.every((word) => haystack.includes(word));
  });
}

export const slashMenuKey = new PluginKey("blockEditorSlashMenu");

export interface SlashMenuOptions {
  context: Pick<BlockEditorContextValue, "spec" | "name"> | null;
  translate: (key: string) => string;
}

export const SlashMenu = Extension.create<SlashMenuOptions>({
  name: "slashMenu",

  addOptions() {
    return { context: null, translate: (key: string) => key };
  },

  addProseMirrorPlugins() {
    const { context, translate } = this.options;

    if (!context) {
      return [];
    }

    return [
      Suggestion<SlashItem, SlashItem>({
        editor: this.editor,
        pluginKey: slashMenuKey,
        char: "/",
        startOfLine: true,
        allowSpaces: true,
        items: ({ editor, query }) =>
          filterItems(
            slashItems(context, editor, editor.state.selection.from, translate),
            query,
          ),
        command: ({ editor, range, props }) => props.run(editor, range),
        render: () => {
          let renderer: ReactRenderer<
            SlashMenuHandle,
            SlashMenuListProps
          > | null = null;
          let unmount: (() => void) | null = null;

          return {
            onStart: (props) => {
              renderer = new ReactRenderer(SlashMenuList, {
                props,
                editor: props.editor,
              });
              // In a dialog (focus mode, an editor dialog) the menu goes
              // in the dialog: outside it, a modal dialog takes the
              // pointer from it.
              const element = renderer.element;
              const host =
                props.editor.view.dom.closest('[role="dialog"]') ??
                document.body;

              host.appendChild(element);
              const unmountMenu = props.mount(element);

              unmount = () => {
                unmountMenu();
                element.remove();
              };
            },
            onUpdate: (props) => renderer?.updateProps(props),
            onKeyDown: (props) => {
              if (props.event.key === "Escape") {
                return false;
              }
              return renderer?.ref?.onKeyDown(props) ?? false;
            },
            onExit: () => {
              unmount?.();
              renderer?.destroy();
              renderer = null;
              unmount = null;
            },
          };
        },
      }),
    ];
  },
});
