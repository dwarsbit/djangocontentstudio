import type { BlockValue, Model, ModelField, WidgetProps } from "@/types";

import { BlockEditorWidget } from "./block-editor";
import { BlockListWidget } from "./block-widget/block-widget";

type Props = {
  field: ModelField;
  model: Model;
  name: string;
} & WidgetProps<BlockValue[] | null>;

/**
 * A BlockField's default widget (BlockWidget): the document editor when
 * the field has a text block, so text goes between the blocks, else the
 * list of cards, for a list of items such as slides.
 */
export function BlockWidget(props: Props) {
  return props.field.text_block ? (
    <BlockEditorWidget {...props} />
  ) : (
    <BlockListWidget {...props} />
  );
}
