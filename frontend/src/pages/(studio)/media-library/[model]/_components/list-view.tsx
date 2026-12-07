import { useTranslation } from "react-i18next";

import { describeFile, Thumb } from "@/components/media-library/file-meta";
import { ItemActions } from "@/components/media-library/item-card";
import {
  useDraggableMedia,
  useMovingMedia,
} from "@/components/media-library/media-dnd";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { useDiscover } from "@/hooks/use-discover";
import { metadataOf } from "@/lib/media-metadata";
import { cn } from "@/lib/utils";
import type { MediaItem } from "@/types";

/**
 * The media library's list view: one row per file — the preview, the
 * name with its meta line, the tags — with the row anatomy of the
 * content list: a checkbox on hover selects, clicking the row opens
 * the file, the more button holds its actions. Dragging a row onto a
 * folder moves it (with the selection).
 */
export function ListView({
  items,
  selected,
  onToggle,
  onOpen,
}: {
  items: MediaItem[];
  selected: Set<string>;
  onToggle(id: string): void;
  onOpen(id: string): void;
}) {
  const moving = useMovingMedia();

  return (
    <div className="rounded-lg border bg-card overflow-hidden">
      {items
        .filter((item) => !moving.has(String(item.id)))
        .map((item) => (
          <ListRow
            key={item.id}
            item={item}
            selected={selected.has(String(item.id))}
            onToggle={() => onToggle(String(item.id))}
            onOpen={() => onOpen(String(item.id))}
          />
        ))}
    </div>
  );
}

function ListRow({
  item,
  selected: isSelected,
  onToggle,
  onOpen,
}: {
  item: MediaItem;
  selected: boolean;
  onToggle(): void;
  onOpen(): void;
}) {
  const { t } = useTranslation();
  const { data: discover } = useDiscover();
  const metadataAttr = discover?.media_library.metadata;
  const { setRef, dragProps, isDragging } = useDraggableMedia(item);

  return (
    <div
      ref={setRef}
      {...dragProps}
      data-slot="media-row"
      data-dragging={isDragging || undefined}
      className={cn(
        "group flex items-center gap-3 pl-3 pr-2 border-b last:border-b-0 hover:bg-muted transition-opacity",
        { "bg-accent": isSelected, "opacity-50": isDragging },
      )}
    >
      <span
        className={cn(
          "flex items-center transition-opacity",
          isSelected
            ? "opacity-100"
            : "opacity-0 group-hover:opacity-100 focus-within:opacity-100",
        )}
      >
        <Checkbox
          checked={isSelected}
          aria-label={t("common.select_item")}
          onCheckedChange={onToggle}
        />
      </span>
      <button
        type="button"
        onClick={onOpen}
        className="flex-1 min-w-0 flex items-center gap-3 py-2 text-left cursor-pointer outline-none rounded-md focus-visible:ring-2 focus-visible:ring-ring"
      >
        <Thumb item={item} className="size-10" />
        <span className="flex-1 min-w-0">
          <span className="block font-medium truncate">{item.name}</span>
          <span className="block text-xs text-muted-foreground truncate">
            {describeFile(
              item,
              t(`media_library.file_types.${item.type}`),
              metadataOf(item, metadataAttr),
              (count) => t("media_library.pages", { count }),
            )}
          </span>
        </span>
      </button>
      {item.tags.length > 0 && (
        <span className="hidden md:flex items-center gap-1">
          {item.tags.map((tag) => (
            <Badge
              key={tag}
              variant="outline"
              className="text-muted-foreground"
            >
              {tag}
            </Badge>
          ))}
        </span>
      )}
      <ItemActions
        item={item}
        variant="ghost"
        onOpen={onOpen}
        className="text-muted-foreground opacity-0 group-hover:opacity-100 focus-visible:opacity-100"
      />
    </div>
  );
}
