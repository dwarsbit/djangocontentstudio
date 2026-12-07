import {
  DndContext,
  type DragEndEvent,
  DragOverlay,
  type DragStartEvent,
  type Modifier,
  MouseSensor,
  pointerWithin,
  useDndContext,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
} from "@dnd-kit/core";
import { getEventCoordinates } from "@dnd-kit/utilities";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import * as R from "ramda";
import type { ReactNode } from "react";
import { createContext, use, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { PiFolderSimpleBold } from "react-icons/pi";
import { toast } from "sonner";

import { Thumb } from "@/components/media-library/file-meta";
import { useBulkMedia } from "@/hooks/use-bulk-media";
import { useDiscover } from "@/hooks/use-discover";
import { useHttp } from "@/hooks/use-http";
import { getErrorMessage } from "@/lib/utils";
import type { MediaFolder, MediaItem } from "@/types";

/** What is being dragged: files (one, or the selection) or a folder. */
export type MediaDragData =
  | { kind: "items"; items: MediaItem[] }
  | { kind: "folder"; folder: MediaFolder };

/**
 * Where it can be dropped: a folder (null for the library's root),
 * with the ids of its ancestors so a folder is never dropped into its
 * own subtree.
 */
export type MediaDropData = {
  folder: string | null;
  name: string;
  ancestors: string[];
};

/** Whether `drag` can be dropped on `drop`; dropping in place is not a move. */
export function canDrop(drag: MediaDragData, drop: MediaDropData): boolean {
  if (drag.kind === "items") {
    return drag.items.some((item) => (item.folder ?? null) !== drop.folder);
  }

  const id = String(drag.folder.id);

  return (
    drop.folder !== id &&
    !drop.ancestors.includes(id) &&
    (drag.folder.parent ?? null) !== drop.folder
  );
}

/**
 * The drag preview starts at the dragged card's corner; this keeps it
 * just below and right of the mouse instead, wherever the card was
 * grabbed.
 */
const followCursor: Modifier = ({
  activatorEvent,
  draggingNodeRect,
  transform,
}) => {
  const start = activatorEvent && getEventCoordinates(activatorEvent);

  if (!start || !draggingNodeRect) {
    return transform;
  }

  return {
    ...transform,
    x: transform.x + start.x - draggingNodeRect.left + 12,
    y: transform.y + start.y - draggingNodeRect.top + 12,
  };
};

const MediaDndContext = createContext<{
  /** Files that are being moved away, hidden until the move settles. */
  movingIds: Set<string>;
  /** Whether files and folders can be dragged. */
  canMoveItems: boolean;
  canMoveFolders: boolean;
  /** The files a drag of `item` takes along: the selection if it holds it. */
  dragItems(item: MediaItem): MediaItem[];
}>({
  movingIds: new Set(),
  canMoveItems: false,
  canMoveFolders: false,
  dragItems: (item) => [item],
});

function useMoveFolder() {
  const http = useHttp();
  const queryClient = useQueryClient();

  return useMutation({
    async mutationFn({ id, parent }: { id: string; parent: string | null }) {
      return http.patch(`/media-library/folders/${id}`, { parent });
    },
    async onSuccess() {
      await queryClient.invalidateQueries({
        queryKey: ["media-library", "folders"],
      });
      await queryClient.invalidateQueries({
        queryKey: ["media-library", "folder-path"],
      });
    },
  });
}

/**
 * Drag and drop in the media library: files (a card or row) and
 * folders (a tree row) are dragged onto a folder of the tree or a
 * segment of the breadcrumb to move them there. Dragging a selected
 * file takes the whole selection along. A drop moves at once and
 * offers Undo in its toast. Mouse only: the Move menu of a file and
 * the bulk bar are the keyboard and touch way to move.
 */
export function MediaDndProvider({
  items,
  selected,
  onMoved,
  children,
}: {
  /** The files on the page. */
  items: MediaItem[];
  /** The ids of the selected files. */
  selected: Set<string>;
  /** Called after a selection was moved, to clear it. */
  onMoved(): void;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const { data: discover } = useDiscover();
  const { mutateAsync: bulk } = useBulkMedia();
  const { mutateAsync: moveFolder } = useMoveFolder();
  const [active, setActive] = useState<MediaDragData | null>(null);
  const [movingIds, setMovingIds] = useState<Set<string>>(() => new Set());

  const permissions = (label?: string | null) =>
    discover?.models.find(R.whereEq({ label }))?.admin?.permissions;
  const canMoveItems = Boolean(
    discover?.media_library.folders &&
    permissions(discover.media_library.models.media_model)?.change_permission,
  );
  const canMoveFolders = Boolean(
    discover?.media_library.folders &&
    permissions(discover.media_library.models.folder_model)?.change_permission,
  );

  // A mouse that moves a few pixels drags; one that doesn't clicks, so
  // cards, rows and folders still open on click.
  const sensors = useSensors(
    useSensor(MouseSensor, { activationConstraint: { distance: 6 } }),
  );

  const dragItems = (item: MediaItem) =>
    selected.has(String(item.id))
      ? items.filter((entry) => selected.has(String(entry.id)))
      : [item];

  // Moves files to `folder`, or back to where each came from.
  const moveItems = async (
    moved: MediaItem[],
    folder: string | null,
    name: string,
  ) => {
    const ids = moved.map((item) => String(item.id));

    setMovingIds((previous) => new Set([...previous, ...ids]));

    try {
      const { count } = await bulk({ action: "move", ids, folder });

      if (moved.some((item) => selected.has(String(item.id)))) {
        onMoved();
      }

      toast.success(t("media_library.dnd.moved_items", { count, name }), {
        action: {
          label: t("media_library.dnd.undo"),
          onClick: () => {
            // Each file goes back to its own folder.
            const groups = R.groupBy(
              (item: MediaItem) => String(item.folder ?? ""),
              moved,
            );

            Promise.all(
              Object.entries(groups).map(([from, group]) =>
                bulk({
                  action: "move",
                  ids: (group ?? []).map((item) => String(item.id)),
                  folder: from || null,
                }),
              ),
            ).catch((e: unknown) => toast.error(getErrorMessage(e)));
          },
        },
      });
    } catch (e) {
      toast.error(getErrorMessage(e));
    } finally {
      setMovingIds((previous) => {
        const next = new Set(previous);
        ids.forEach((id) => next.delete(id));
        return next;
      });
    }
  };

  const moveFolderTo = async (
    folder: MediaFolder,
    parent: string | null,
    name: string,
  ) => {
    const id = String(folder.id);
    const from = folder.parent ?? null;

    try {
      await moveFolder({ id, parent });
      toast.success(
        t("media_library.dnd.moved_folder", { folder: folder.name, name }),
        {
          action: {
            label: t("media_library.dnd.undo"),
            onClick: () => {
              moveFolder({ id, parent: from }).catch((e: unknown) =>
                toast.error(getErrorMessage(e)),
              );
            },
          },
        },
      );
    } catch (e) {
      toast.error(getErrorMessage(e));
    }
  };

  const onDragStart = ({ active }: DragStartEvent) =>
    setActive((active.data.current as MediaDragData | undefined) ?? null);

  const onDragEnd = ({ active, over }: DragEndEvent) => {
    setActive(null);
    suppressNextClick();

    const drag = active.data.current as MediaDragData | undefined;
    const drop = over?.data.current as MediaDropData | undefined;

    if (!drag || !drop || !canDrop(drag, drop)) {
      return;
    }

    if (drag.kind === "items") {
      void moveItems(
        drag.items.filter((item) => (item.folder ?? null) !== drop.folder),
        drop.folder,
        drop.name,
      );
    } else {
      void moveFolderTo(drag.folder, drop.folder, drop.name);
    }
  };

  return (
    <MediaDndContext
      value={{ movingIds, canMoveItems, canMoveFolders, dragItems }}
    >
      <DndContext
        sensors={sensors}
        collisionDetection={pointerWithin}
        onDragStart={onDragStart}
        onDragEnd={onDragEnd}
        onDragCancel={() => setActive(null)}
      >
        {children}
        <DragOverlay dropAnimation={null} modifiers={[followCursor]}>
          {active && <DragPreview drag={active} />}
        </DragOverlay>
      </DndContext>
    </MediaDndContext>
  );
}

/**
 * A drop ends with a click on whatever is under the mouse when the
 * drag started and ended on the same element (a card dropped back on
 * itself); that click is swallowed so it doesn't open the file.
 */
function suppressNextClick() {
  const swallow = (event: MouseEvent) => {
    event.stopPropagation();
    event.preventDefault();
  };

  window.addEventListener("click", swallow, { capture: true, once: true });
  // Only the click of this mouseup: a later click goes through.
  setTimeout(
    () => window.removeEventListener("click", swallow, { capture: true }),
    0,
  );
}

/** The chip that follows the mouse: the file, the files or the folder. */
function DragPreview({ drag }: { drag: MediaDragData }) {
  const { t } = useTranslation();

  const [icon, label] =
    drag.kind === "folder"
      ? [
          <PiFolderSimpleBold
            key="icon"
            className="size-4 text-muted-foreground"
          />,
          drag.folder.name,
        ]
      : [
          <Thumb key="icon" item={drag.items[0]} className="size-7" />,
          drag.items.length === 1
            ? drag.items[0].name
            : t("media_library.dnd.files", { count: drag.items.length }),
        ];

  return (
    <div
      data-slot="media-drag-preview"
      className="relative inline-flex items-center gap-2 max-w-60 rounded-md border bg-popover text-popover-foreground shadow-lg px-2 py-1.5 text-sm font-medium cursor-grabbing"
    >
      {drag.kind === "items" && drag.items.length > 1 && (
        <span
          aria-hidden
          className="absolute inset-0 -z-10 translate-x-1 translate-y-1 rounded-md border bg-popover"
        />
      )}
      {icon}
      <span className="truncate">{label}</span>
    </div>
  );
}

/** The ids of the files being moved away, hidden until the move settles. */
export function useMovingMedia() {
  return use(MediaDndContext).movingIds;
}

/** Makes a file card or row draggable (with its selection). */
export function useDraggableMedia(item: MediaItem) {
  const { canMoveItems, dragItems } = use(MediaDndContext);
  const { active } = useDndContext();
  const { setNodeRef, listeners, isDragging } = useDraggable({
    id: `media-item:${item.id}`,
    data: { kind: "items", items: dragItems(item) } satisfies MediaDragData,
    disabled: !canMoveItems,
  });
  // The other selected files fade along with the one under the mouse.
  const data = active?.data.current as MediaDragData | undefined;
  const dragged =
    isDragging ||
    (data?.kind === "items" &&
      data.items.some((entry) => String(entry.id) === String(item.id)));

  return {
    setRef: setNodeRef,
    // Mouse listeners only: there are no attributes to add, as the
    // card or row keeps its own button for the keyboard.
    dragProps: canMoveItems ? listeners : {},
    isDragging: dragged,
  };
}

/** Makes a folder of the tree draggable. */
export function useDraggableFolder(folder: MediaFolder) {
  const { canMoveFolders } = use(MediaDndContext);
  const { setNodeRef, listeners, isDragging } = useDraggable({
    id: `media-folder:${folder.id}`,
    data: { kind: "folder", folder } satisfies MediaDragData,
    disabled: !canMoveFolders,
  });

  return {
    setRef: setNodeRef,
    dragProps: canMoveFolders ? listeners : {},
    isDragging,
  };
}

/**
 * Makes a folder (or the root, `folder` null) a drop target. `isOver`
 * is true while something that can move there is above it.
 */
export function useFolderDropTarget(
  id: string,
  drop: MediaDropData,
): { setRef(node: HTMLElement | null): void; isOver: boolean } {
  const { active } = useDndContext();
  const drag = active?.data.current as MediaDragData | undefined;
  const allowed = drag ? canDrop(drag, drop) : false;
  const { setNodeRef, isOver } = useDroppable({
    id,
    data: drop,
    disabled: Boolean(drag) && !allowed,
  });

  return { setRef: setNodeRef, isOver: isOver && allowed };
}

/**
 * Opens a collapsed folder after the dragged thing rests on it for a
 * moment, so nested folders can be reached.
 */
export function useExpandOnHover(isOver: boolean, expand: () => void) {
  const expandRef = useRef(expand);

  useEffect(() => {
    expandRef.current = expand;
  });

  useEffect(() => {
    if (!isOver) {
      return;
    }

    const timer = setTimeout(() => expandRef.current(), 700);

    return () => clearTimeout(timer);
  }, [isOver]);
}
