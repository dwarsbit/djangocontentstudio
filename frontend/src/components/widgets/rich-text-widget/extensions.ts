import { Image } from "@tiptap/extension-image";
import { Link } from "@tiptap/extension-link";
import { TableCell, TableHeader, TableKit } from "@tiptap/extension-table";
import { Typography } from "@tiptap/extension-typography";
import { StarterKit } from "@tiptap/starter-kit";

import type { HeadingLevel, RichTextFeature } from "@/types";

import { MediaImage } from "./extensions/media-image";

export const ALL_FEATURES: RichTextFeature[] = [
  "heading",
  "blockquote",
  "code_block",
  "bold",
  "italic",
  "underline",
  "strike",
  "ordered_list",
  "bullet_list",
  "link",
  "image",
  "table",
];

export const ALL_HEADING_LEVELS: HeadingLevel[] = [1, 2, 3, 4, 5, 6];

/**
 * A link that may point to an object in the studio: its model and id
 * are kept next to the URL (data-link-model, data-link-id), so the site
 * can refresh the URL when it renders the HTML.
 */
const StudioLink = Link.extend({
  addAttributes() {
    return {
      ...this.parent?.(),
      linkModel: {
        default: null,
        parseHTML: (el) => el.getAttribute("data-link-model"),
        renderHTML: (attrs) =>
          attrs.linkModel ? { "data-link-model": attrs.linkModel } : {},
      },
      linkId: {
        default: null,
        parseHTML: (el) => el.getAttribute("data-link-id"),
        renderHTML: (attrs) =>
          attrs.linkId ? { "data-link-id": attrs.linkId } : {},
      },
    };
  },
});

/**
 * The editor's extensions for the given features. A feature left out
 * is left out of the editor's schema too, so pasted text loses it.
 * Without a feature list, the editor has everything, including the
 * extras that have no toolbar button (inline code, rules).
 */
export function getExtensions(
  features: RichTextFeature[] | undefined,
  headingLevels: HeadingLevel[],
  // The block editor brings a document node of its own.
  { document = true }: { document?: boolean } = {},
) {
  const has = (feature: RichTextFeature) =>
    !features || features.includes(feature);
  const hasLists = has("ordered_list") || has("bullet_list");
  // Table cells hold text and lists: no images or tables.
  const cellContent = [
    "paragraph",
    ...(has("bullet_list") ? ["bulletList"] : []),
    ...(has("ordered_list") ? ["orderedList"] : []),
  ].join(" | ");

  return [
    StarterKit.configure({
      document: document ? undefined : false,
      heading: has("heading") ? { levels: headingLevels } : false,
      blockquote: has("blockquote") ? {} : false,
      codeBlock: has("code_block") ? {} : false,
      bold: has("bold") ? {} : false,
      italic: has("italic") ? {} : false,
      underline: has("underline") ? {} : false,
      strike: has("strike") ? {} : false,
      orderedList: has("ordered_list") ? {} : false,
      bulletList: has("bullet_list") ? {} : false,
      listItem: hasLists ? {} : false,
      listKeymap: hasLists ? {} : false,
      link: false,
      code: features ? false : {},
      horizontalRule: features ? false : {},
    }),
    Typography,
    ...(has("link")
      ? [
          StudioLink.configure({
            autolink: true,
            linkOnPaste: true,
            openOnClick: false,
            // "Open in a new tab" in the link dialog sets the target.
            HTMLAttributes: { target: null, rel: null },
          }),
        ]
      : []),
    ...(has("image")
      ? [
          MediaImage,
          // Images that are not from the media library, such as pasted
          // ones, stay as they are.
          Image.configure({ HTMLAttributes: { class: "rich-text-image" } }),
        ]
      : []),
    ...(has("table")
      ? [
          TableKit.configure({
            table: { resizable: false },
            tableCell: false,
            tableHeader: false,
          }),
          TableCell.extend({
            content: `(${cellContent})+`,
            addAttributes: withoutDefaultSpans,
          }),
          TableHeader.extend({
            content: `(${cellContent})+`,
            addAttributes: withoutDefaultSpans,
          }),
        ]
      : []),
  ];
}

/**
 * A table cell's attributes, without colspan="1" and rowspan="1" in
 * the HTML: cells span one row and column unless they say otherwise.
 */
function withoutDefaultSpans(this: {
  parent?: () => Record<string, Record<string, unknown>>;
}) {
  const attributes = this.parent?.() ?? {};

  return {
    ...attributes,
    colspan: {
      ...attributes.colspan,
      renderHTML: (attrs: Record<string, number>) =>
        attrs.colspan > 1 ? { colspan: attrs.colspan } : {},
    },
    rowspan: {
      ...attributes.rowspan,
      renderHTML: (attrs: Record<string, number>) =>
        attrs.rowspan > 1 ? { rowspan: attrs.rowspan } : {},
    },
  };
}
