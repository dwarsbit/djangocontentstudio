import { elementFromString } from "@tiptap/core";
import type { ComponentType } from "react";

import { CustomBoundary } from "@/runtime/custom-boundary";
import { useCustomComponent } from "@/runtime/use-custom-component";
import type { BlockDefinition, BlockPreview, BlockValue } from "@/types";

/**
 * What a block shows below its header in the editor (Meta.preview): a
 * line, its image, its text, or a component of the project's own.
 */
export function BlockPreviewBody({
  preview,
  definition,
  block,
  className,
}: {
  preview: BlockPreview;
  definition: BlockDefinition;
  block: BlockValue;
  className?: string;
}) {
  const content = previewContent(preview, definition, block);

  return content ? (
    <div contentEditable={false} className={className}>
      {content}
    </div>
  ) : null;
}

function previewContent(
  preview: BlockPreview,
  definition: BlockDefinition,
  block: BlockValue,
) {
  if (preview === "line") {
    return <hr className="my-1 border-t-2 border-foreground/40" />;
  }

  if (preview === "image") {
    const src = imageOf(definition, block);

    return src ? (
      <img
        src={src}
        alt=""
        className="max-h-48 rounded-md object-contain bg-muted"
        draggable={false}
      />
    ) : null;
  }

  if (preview === "text") {
    const text = textOf(definition, block);

    return text ? (
      <p className="text-sm whitespace-pre-line line-clamp-6">{text}</p>
    ) : null;
  }

  return <CustomPreview config={preview} block={block} />;
}

function CustomPreview({
  config,
  block,
}: {
  config: Exclude<BlockPreview, string>;
  block: BlockValue;
}) {
  const state = useCustomComponent("preview", config.component, config.script);

  if (state.status !== "ready") {
    return null;
  }

  const Component = state.component as ComponentType<{
    block: BlockValue;
    options: Record<string, unknown>;
  }>;

  return (
    <CustomBoundary kind="preview" name={config.component} fallback={null}>
      <Component block={block} options={config.options ?? {}} />
    </CustomBoundary>
  );
}

/** The first image among the block's values: a media item's thumbnail. */
function imageOf(definition: BlockDefinition, block: BlockValue) {
  for (const name of Object.keys(definition.fields)) {
    const value: unknown = block.data?.[name];
    const item = Array.isArray(value) ? (value[0] as unknown) : value;

    if (typeof item === "object" && item !== null) {
      const thumbnail = (item as { thumbnail?: unknown }).thumbnail;

      if (typeof thumbnail === "string" && thumbnail) {
        return thumbnail;
      }
    }
  }

  return null;
}

/** The first text among the block's values, without markup. */
function textOf(definition: BlockDefinition, block: BlockValue) {
  for (const name of Object.keys(definition.fields)) {
    const value: unknown = block.data?.[name];

    if (typeof value === "string" && value.trim()) {
      // Paragraph and line breaks stay as line breaks. The parsed
      // document is inert: nothing in it loads or runs.
      const html = value
        .replace(/<br\s*\/?>/gi, "\n")
        .replace(/<\/(p|h[1-6]|li|blockquote)>/gi, "\n");

      return (elementFromString(html).textContent ?? "").trim();
    }
  }

  return "";
}
