import bytes from "bytes";
import * as R from "ramda";
import {
  PiFileAudioBold,
  PiFileBold,
  PiFilePdfBold,
  PiFileVideoBold,
  PiFileZipBold,
  PiImagesBold,
  PiPlayFill,
} from "react-icons/pi";

import { describeMetadata } from "@/lib/media-metadata";
import { cn } from "@/lib/utils";
import type { MediaItem, MediaMetadata } from "@/types";

/** The file's extension in upper case, from its name; empty without one. */
export function extensionOf(item: MediaItem): string {
  const match = /\.([a-z0-9]{1,8})$/i.exec(item.name ?? "");

  return match ? match[1].toUpperCase() : "";
}

/**
 * The name of a media item: its own name, or the file name from its URL
 * when it has none.
 */
export function mediaName(item: Pick<MediaItem, "name" | "file">): string {
  if (item.name) {
    return item.name;
  }

  const path = (item.file ?? "").split(/[?#]/)[0];

  try {
    return decodeURIComponent(path.split("/").pop() ?? "");
  } catch {
    return path.split("/").pop() ?? "";
  }
}

/** The file's size (stored in bytes), formatted; empty when unknown. */
export function sizeOf(item: Pick<MediaItem, "size">): string {
  return !R.isNil(item.size) && item.size > 0 ? (bytes(item.size) ?? "") : "";
}

/** The meta line of a file: "PNG · 1.2 MB", the type where the name
 * has no extension, then its metadata when known (a PDF's pages with
 * formatPages). */
export function describeFile(
  item: MediaItem,
  typeLabel: string,
  metadata: MediaMetadata | null = null,
  formatPages?: (count: number) => string,
): string {
  return [
    extensionOf(item) || typeLabel,
    sizeOf(item),
    describeMetadata(metadata, formatPages),
  ]
    .filter(Boolean)
    .join(" · ");
}

/** The icon of a file that has no thumbnail, by extension and type. */
export function FileIcon({
  item,
  className,
}: {
  item: MediaItem;
  className?: string;
}) {
  const extension = extensionOf(item);

  if (extension === "PDF") return <PiFilePdfBold className={className} />;
  if (["ZIP", "GZ", "TAR", "RAR", "7Z"].includes(extension))
    return <PiFileZipBold className={className} />;
  if (item.type === "video") return <PiFileVideoBold className={className} />;
  if (item.type === "audio") return <PiFileAudioBold className={className} />;
  if (item.type === "image") return <PiImagesBold className={className} />;

  return <PiFileBold className={className} />;
}

/**
 * What a thumbnail that is not an image's shows it is: a video's frame
 * or a PDF's first page. Null for images and items without a thumbnail.
 */
export function previewKindOf(item: MediaItem): "video" | "pdf" | null {
  if (!item.thumbnail || item.type === "image") return null;

  return item.type === "video" ? "video" : "pdf";
}

/**
 * A badge on a video's or PDF's thumbnail, so it is not taken for an
 * image: a play button on videos, "PDF" on documents. compact shows only
 * a small icon, for thumbnails of a few dozen pixels.
 */
export function PreviewBadge({
  item,
  compact = false,
}: {
  item: MediaItem;
  compact?: boolean;
}) {
  const kind = previewKindOf(item);

  if (!kind) return null;

  if (kind === "video") {
    return (
      <span
        aria-hidden
        data-slot="preview-badge"
        data-kind="video"
        className={cn(
          "pointer-events-none absolute flex items-center justify-center rounded-full bg-black/60 text-white",
          compact
            ? "right-0.5 bottom-0.5 size-3.5"
            : "left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 size-9",
        )}
      >
        {/* Important: the thumbnail's own [&_svg] size must not apply. */}
        <PiPlayFill
          className={cn("translate-x-px", compact ? "size-2!" : "size-4!")}
        />
      </span>
    );
  }

  return compact ? null : (
    <span
      aria-hidden
      data-slot="preview-badge"
      data-kind="pdf"
      className="pointer-events-none absolute right-1.5 bottom-1.5 rounded bg-black/60 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-white"
    >
      PDF
    </span>
  );
}

/** A file's thumbnail, or its type icon on a mist tile. */
export function Thumb({
  item,
  className,
}: {
  item: MediaItem;
  className?: string;
}) {
  return item.thumbnail ? (
    <span className={cn("relative block shrink-0", className)}>
      <img
        src={item.thumbnail}
        alt=""
        draggable={false}
        className="size-full rounded object-cover"
      />
      <PreviewBadge item={item} compact />
    </span>
  ) : (
    <span
      className={cn(
        "rounded bg-muted border flex items-center justify-center text-muted-foreground shrink-0 [&_svg]:size-4",
        className,
      )}
    >
      <FileIcon item={item} />
    </span>
  );
}
