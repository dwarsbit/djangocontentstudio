import type { ReactNode } from "react";
import { Fragment } from "react";
import { useTranslation } from "react-i18next";

import {
  type MediaDropData,
  useFolderDropTarget,
} from "@/components/media-library/media-dnd";
import { useFolderPath } from "@/hooks/use-folder-path";
import { cn } from "@/lib/utils";

/**
 * The breadcrumb above the files: the library's root, then the path to
 * the current folder; each segment navigates, and files or folders
 * dropped on a segment move to that folder.
 */
export function FolderPath({
  folder,
  onSelect,
  className,
}: {
  folder: string | null;
  onSelect(folder: string | null): void;
  className?: string;
}) {
  const { t } = useTranslation();
  const { isFetching, data } = useFolderPath(folder);
  const path = folder ? (data ?? []) : [];

  return (
    <nav
      aria-label={t("media_library.folder_path")}
      className={cn(
        "flex items-center gap-1.5 text-sm min-h-7 min-w-0",
        { "animate-pulse": isFetching },
        className,
      )}
    >
      <Segment
        id="media-path-root"
        drop={{ folder: null, name: t("media_library.title"), ancestors: [] }}
        current={!path.length}
        onClick={() => onSelect(null)}
      >
        {t("media_library.title")}
      </Segment>
      {path.map((entry, index) => (
        <Fragment key={entry.id}>
          <span className="text-muted-foreground/50 select-none">/</span>
          <Segment
            id={`media-path:${entry.id}`}
            drop={{
              folder: String(entry.id),
              name: entry.name,
              ancestors: path
                .slice(0, index)
                .map((parent) => String(parent.id)),
            }}
            current={index === path.length - 1}
            onClick={() => onSelect(entry.id)}
          >
            {entry.name}
          </Segment>
        </Fragment>
      ))}
    </nav>
  );
}

function Segment({
  id,
  drop,
  current,
  onClick,
  children,
}: {
  id: string;
  drop: MediaDropData;
  current: boolean;
  onClick(): void;
  children: ReactNode;
}) {
  const { setRef, isOver } = useFolderDropTarget(id, drop);

  return (
    <button
      ref={setRef}
      type="button"
      className={cn(
        "truncate cursor-pointer rounded-sm px-1 -mx-1 hover:text-foreground outline-none focus-visible:underline",
        current ? "font-medium" : "text-muted-foreground",
        { "bg-accent text-foreground ring-2 ring-ring": isOver },
      )}
      onClick={onClick}
    >
      {children}
    </button>
  );
}
