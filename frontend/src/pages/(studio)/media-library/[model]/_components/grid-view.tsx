import { ItemCard } from "@/components/media-library/item-card";
import {
  useDraggableMedia,
  useMovingMedia,
} from "@/components/media-library/media-dnd";
import { cn } from "@/lib/utils";
import type { MediaItem } from "@/types";

/**
 * The media library's grid view: one card per file. Clicking a card
 * opens the file; the checkbox on hover selects it for the bulk
 * actions; dragging it onto a folder moves it (with the selection).
 */
export function GridView({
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
    <div className="grid grid-cols-[repeat(auto-fill,minmax(168px,1fr))] gap-4">
      {items
        .filter((item) => !moving.has(String(item.id)))
        .map((item) => (
          <DraggableCard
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

function DraggableCard({
  item,
  selected,
  onToggle,
  onOpen,
}: {
  item: MediaItem;
  selected: boolean;
  onToggle(): void;
  onOpen(): void;
}) {
  const { setRef, dragProps, isDragging } = useDraggableMedia(item);

  return (
    <div
      ref={setRef}
      {...dragProps}
      data-dragging={isDragging || undefined}
      className={cn("min-w-0 transition-opacity", { "opacity-50": isDragging })}
    >
      <ItemCard
        item={item}
        selected={selected}
        onToggle={onToggle}
        onOpen={onOpen}
      />
    </div>
  );
}
