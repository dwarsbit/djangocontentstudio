import type { Editor } from "@tiptap/core";
import { TextSelection } from "@tiptap/pm/state";
import { BubbleMenu } from "@tiptap/react/menus";

import { useFocusScroll } from "@/components/widgets/focus-mode/use-focus-mode";
import type { HeadingLevel, RichTextFeature } from "@/types";

import { FormattingMenu } from "./formatting-menu";

/**
 * Focus mode's formatting, floating above the selected text in place of
 * the toolbar: text style, marks, link and lists.
 */
export function FocusBubbleMenu({
  editor,
  features,
  headingLevels,
  onLink,
}: {
  editor: Editor;
  features: RichTextFeature[];
  headingLevels: HeadingLevel[];
  onLink: VoidFunction;
}) {
  const scroller = useFocusScroll();

  return (
    <BubbleMenu
      editor={editor}
      pluginKey="focusFormattingMenu"
      shouldShow={({ editor, state, view, element }) => {
        const { selection } = state;

        return (
          editor.isEditable &&
          selection instanceof TextSelection &&
          !selection.empty &&
          state.doc.textBetween(selection.from, selection.to).trim() !== "" &&
          (view.hasFocus() || element.contains(document.activeElement))
        );
      }}
      options={{
        placement: "top",
        offset: 8,
        ...(scroller ? { scrollTarget: scroller } : {}),
      }}
    >
      <FormattingMenu
        variant="bubble"
        features={features}
        headingLevels={headingLevels}
        onLink={onLink}
      />
    </BubbleMenu>
  );
}
