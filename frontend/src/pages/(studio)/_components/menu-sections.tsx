import * as R from "ramda";
import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  PiCaretDownBold,
  PiCaretRightBold,
  PiDotsThreeVerticalBold,
  PiFileTextBold,
} from "react-icons/pi";
import { Link, useLocation } from "react-router";

import { FavoriteButton } from "@/components/favorite-button";
import { Reorderable, RowDragHandle } from "@/components/reorderable";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useDiscover } from "@/hooks/use-discover";
import { favoritePath, useFavorites } from "@/hooks/use-favorites";
import { useRecentItems } from "@/hooks/use-recent-items";
import { useReorderableRow } from "@/hooks/use-reorderable-row";
import { groupItems } from "@/lib/main-menu";
import { safeStorage } from "@/lib/safe-storage";
import { cn } from "@/lib/utils";
import {
  ExtensionType,
  type MainMenuButtonExtension,
  type MainMenuLinkExtension,
  type Model,
  type ModelGroup,
  type ModelGroupItem,
} from "@/types";

import { MenuExtension, MenuIcon, MenuItem } from "./menu-item";

type MenuItemExtension = MainMenuLinkExtension | MainMenuButtonExtension;

/**
 * Whether a heading is open: as the editor left it (kept in the
 * browser), else open unless configured collapsed. Being or becoming
 * active (holding the current page) opens it, also after a manual close.
 */
function useOpenState(key: string, startCollapsed: boolean, active: boolean) {
  const [stored, setStored] = useState<boolean | null>(() => {
    const value = safeStorage.get(key);

    // Opening on the current page wins over a close kept from before.
    return value === null || (active && value === "closed")
      ? null
      : value === "open";
  });
  // State adjusted during render, as React advises for derived resets.
  const [wasActive, setWasActive] = useState(active);

  if (active !== wasActive) {
    setWasActive(active);

    if (active && stored === false) {
      setStored(null);
      safeStorage.remove(key);
    }
  }

  const open = stored ?? (active || !startCollapsed);

  return [
    open,
    (value: boolean) => {
      setStored(value);
      safeStorage.set(key, value ? "open" : "closed");
    },
  ] as const;
}

/** A section heading of the expanded menu: a toggle with a caret. */
function SectionHeading({
  label,
  open,
  onToggle,
}: {
  label: string;
  open: boolean;
  onToggle(): void;
}) {
  return (
    <button
      type="button"
      className="group/heading w-full h-7 px-2 flex items-center gap-1.5 rounded-md text-xs font-medium text-muted-foreground hover:text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer"
      aria-expanded={open}
      onClick={onToggle}
    >
      <span className="flex-1 text-left truncate first-letter:uppercase">
        {label}
      </span>
      {open ? (
        <PiCaretDownBold className="size-3 opacity-0 group-hover/heading:opacity-100 group-focus-visible/heading:opacity-100 transition-opacity" />
      ) : (
        <PiCaretRightBold className="size-3" />
      )}
    </button>
  );
}

/** A section of the menu; collapsed, a divider above its icons. */
function Section({
  storageKey,
  label,
  collapsed,
  startCollapsed = false,
  active = false,
  children,
}: {
  storageKey: string;
  label: string;
  collapsed: boolean;
  startCollapsed?: boolean;
  active?: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useOpenState(storageKey, startCollapsed, active);

  if (collapsed) {
    return (
      <div className="pt-2 mt-2 border-t border-sidebar-border space-y-0.5">
        {children}
      </div>
    );
  }

  return (
    <div className="pt-3">
      <SectionHeading
        label={label}
        open={open}
        onToggle={() => setOpen(!open)}
      />
      {open && <div className="space-y-0.5">{children}</div>}
    </div>
  );
}

function useActiveModel() {
  const location = useLocation();

  return /^\/content\/([^/]+)/.exec(location.pathname)?.[1] ?? null;
}

function modelIcon(model: Model | undefined) {
  return model?.admin.icon ?? <PiFileTextBold />;
}

/** A model's row, with the star that makes it a favorite on hover. */
function ModelRow({ model, collapsed }: { model: Model; collapsed: boolean }) {
  const { enabled } = useFavorites();

  return (
    <MenuItem
      collapsed={collapsed}
      to={`/content/${model.label}`}
      // Stays active on the model's edit and trash pages.
      matchNested
      label={model.verbose_name_plural}
      icon={modelIcon(model)}
      action={
        enabled && !collapsed ? (
          <FavoriteButton
            model={model.label}
            objectId={null}
            title={model.verbose_name_plural}
            size="xs"
          />
        ) : undefined
      }
    />
  );
}

/** The rows of a group's entries. */
function GroupEntries({
  items,
  collapsed,
  nested,
}: {
  items: ModelGroupItem[];
  collapsed: boolean;
  nested: boolean;
}) {
  const { data: discover } = useDiscover();
  const extensions = (discover?.extensions ?? []).filter(
    (extension): extension is MenuItemExtension =>
      extension.extension_type === ExtensionType.MainMenuLink ||
      extension.extension_type === ExtensionType.MainMenuButton,
  );

  return items
    .map((item) => {
      if (item.type === "model") {
        const model = discover?.models.find(R.whereEq({ label: item.model }));

        return model ? (
          <ModelRow key={item.model} model={model} collapsed={collapsed} />
        ) : null;
      }

      if (item.type === "extension") {
        // Left out when the editor may not see it.
        const extension = extensions.find(
          R.whereEq({ extension_id: item.extension_id }),
        );

        return extension ? (
          <MenuExtension
            key={item.extension_id}
            extension={extension}
            collapsed={collapsed}
          />
        ) : null;
      }

      // Subgroups nest one level deep.
      return nested ? null : (
        <Subgroup
          key={`group:${item.group.name}`}
          group={item.group}
          collapsed={collapsed}
        />
      );
    })
    .filter((element) => !R.isNil(element));
}

/**
 * A model group: a heading with its models, subgroups and links under
 * it. It starts open unless configured collapsed, remembers how the
 * editor left it, and the group of the current model opens whenever
 * that model changes.
 */
export function ModelGroupSection({
  group,
  collapsed,
}: {
  group: ModelGroup;
  collapsed: boolean;
}) {
  const activeModel = useActiveModel();

  return (
    <Section
      storageKey={`main-menu-group:${group.name}`}
      label={group.label}
      collapsed={collapsed}
      startCollapsed={!!group.collapsed}
      active={!!activeModel && group.models.includes(activeModel)}
    >
      <GroupEntries
        items={groupItems(group)}
        collapsed={collapsed}
        nested={false}
      />
    </Section>
  );
}

/**
 * A subgroup: a row that opens to show its entries, indented. In the
 * icon rail it is one icon whose menu lists them.
 */
function Subgroup({
  group,
  collapsed,
}: {
  group: ModelGroup;
  collapsed: boolean;
}) {
  const { t } = useTranslation();
  const { data: discover } = useDiscover();
  const activeModel = useActiveModel();
  const active = !!activeModel && group.models.includes(activeModel);
  const [open, setOpen] = useOpenState(
    `main-menu-group:${group.name}`,
    !!group.collapsed,
    active,
  );
  const icon = group.icon ?? <PiFileTextBold />;

  if (collapsed) {
    const items = groupItems(group).filter((item) => item.type === "model");

    return (
      <DropdownMenu modal={false}>
        <Tooltip>
          <TooltipTrigger asChild>
            <DropdownMenuTrigger
              aria-label={group.label}
              className={cn(
                "relative flex items-center justify-center h-8 w-9 mx-auto rounded-md outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer",
                active || undefined
                  ? "bg-sidebar-accent text-sidebar-accent-foreground"
                  : "text-sidebar-foreground/70 hover:bg-sidebar-accent/70 data-[state=open]:bg-sidebar-accent",
              )}
            >
              <MenuIcon icon={icon} active={active} />
              {/* Marks the icon as one that opens a menu. */}
              <span
                aria-hidden="true"
                className="absolute right-1 bottom-1 size-0 border-l-4 border-b-4 border-l-transparent border-b-muted-foreground"
              />
            </DropdownMenuTrigger>
          </TooltipTrigger>
          <TooltipContent side="right" sideOffset={8}>
            <span className="first-letter:uppercase">{group.label}</span>
          </TooltipContent>
        </Tooltip>
        <DropdownMenuContent side="right" align="start" className="w-52">
          <DropdownMenuLabel className="text-xs font-medium text-muted-foreground first-letter:uppercase">
            {group.label}
          </DropdownMenuLabel>
          {items.length === 0 && (
            <DropdownMenuItem disabled>
              {t("main_menu.empty_group")}
            </DropdownMenuItem>
          )}
          {items.map((item) => {
            const model =
              item.type === "model"
                ? discover?.models.find(R.whereEq({ label: item.model }))
                : undefined;

            return model ? (
              <DropdownMenuItem key={model.label} asChild>
                <Link
                  to={`/content/${model.label}`}
                  aria-current={
                    model.label === activeModel ? "page" : undefined
                  }
                >
                  <MenuIcon icon={modelIcon(model)} />
                  <span className="first-letter:uppercase">
                    {model.verbose_name_plural}
                  </span>
                </Link>
              </DropdownMenuItem>
            ) : null;
          })}
        </DropdownMenuContent>
      </DropdownMenu>
    );
  }

  return (
    <div className="space-y-0.5">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="w-full flex items-center h-8 px-2 gap-2.5 rounded-md text-sm font-medium text-sidebar-foreground/70 hover:bg-sidebar-accent/70 hover:text-sidebar-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer"
      >
        <MenuIcon icon={icon} />
        <span className="flex-1 truncate text-left first-letter:uppercase">
          {group.label}
        </span>
        {open ? (
          <PiCaretDownBold className="size-3 text-muted-foreground" />
        ) : (
          <PiCaretRightBold className="size-3 text-muted-foreground" />
        )}
      </button>
      {open && (
        <div className="ml-[15px] pl-2 border-l border-sidebar-border space-y-0.5">
          <GroupEntries items={groupItems(group)} collapsed={false} nested />
        </div>
      )}
    </div>
  );
}

/** A favorite's or a recent item's model, title and icon. */
function useEntryDisplay(entry: {
  model: string;
  object_id: string | null;
  title: string;
}) {
  const { data: discover } = useDiscover();
  const model = discover?.models.find(R.whereEq({ label: entry.model }));

  return {
    model,
    label:
      entry.object_id === null
        ? (model?.verbose_name_plural ?? entry.title)
        : entry.title,
    // An object's model, quiet at the row's end.
    meta: entry.object_id === null ? undefined : model?.verbose_name,
    icon: modelIcon(model),
  };
}

function FavoriteRow({
  favorite,
  collapsed,
  index,
  count,
}: {
  favorite: ReturnType<typeof useFavorites>["favorites"][number];
  collapsed: boolean;
  index: number;
  count: number;
}) {
  const { t } = useTranslation();
  const { remove, move } = useFavorites();
  const { label, meta, icon } = useEntryDisplay(favorite);
  const { ref, style, handleProps } = useReorderableRow(favorite.id, collapsed);
  const path = favoritePath(favorite);

  return (
    <div
      ref={ref}
      style={style}
      className={cn(!collapsed && "group/fav relative")}
    >
      <MenuItem
        collapsed={collapsed}
        to={path}
        // A model favorite stays active on the model's pages.
        matchNested={favorite.object_id === null}
        label={label}
        icon={icon}
        meta={meta}
        action={
          collapsed ? undefined : (
            <DropdownMenu modal={false}>
              <DropdownMenuTrigger
                aria-label={t("favorites.options", { name: label })}
                className="inline-flex items-center justify-center size-6 rounded-md text-muted-foreground hover:bg-foreground/5 hover:text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring cursor-pointer"
              >
                <PiDotsThreeVerticalBold />
              </DropdownMenuTrigger>
              <DropdownMenuContent align="start" side="right" className="w-48">
                <DropdownMenuItem
                  disabled={index === 0}
                  onSelect={() => move(favorite.id, { position: "up" })}
                >
                  {t("reorder.move_up")}
                </DropdownMenuItem>
                <DropdownMenuItem
                  disabled={index === count - 1}
                  onSelect={() => move(favorite.id, { position: "down" })}
                >
                  {t("reorder.move_down")}
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem onSelect={() => remove(favorite.id)}>
                  {t("favorites.remove")}
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          )
        }
      />
      {!collapsed && count > 1 && (
        // The grip shows on hover, over the row's left edge.
        <div className="absolute -left-2 top-1/2 -translate-y-1/2 opacity-0 group-hover/fav:opacity-100 focus-within:opacity-100 [&_[data-slot=drag-handle]]:size-5 [&_svg]:size-3">
          <RowDragHandle handleProps={handleProps} />
        </div>
      )}
    </div>
  );
}

/**
 * The editor's favorites, at the top of the menu: drag or use a row's
 * menu to reorder. Hidden while there are none.
 */
export function FavoritesSection({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation();
  const { enabled, favorites, move } = useFavorites();

  if (!enabled || favorites.length === 0) {
    return null;
  }

  return (
    <Section
      storageKey="main-menu-section:favorites"
      label={t("favorites.title")}
      collapsed={collapsed}
    >
      <Reorderable
        ids={favorites.map((favorite) => favorite.id)}
        getLabel={(id) =>
          favorites.find((favorite) => favorite.id === String(id))?.title ?? ""
        }
        onMove={(id, to) => move(String(id), to)}
      >
        {favorites.map((favorite, index) => (
          <FavoriteRow
            key={favorite.id}
            favorite={favorite}
            collapsed={collapsed}
            index={index}
            count={favorites.length}
          />
        ))}
      </Reorderable>
    </Section>
  );
}

function RecentRow({
  item,
}: {
  item: { model: string; id: string | null; title: string };
}) {
  const entry = { model: item.model, object_id: item.id, title: item.title };
  const { label, meta, icon } = useEntryDisplay(entry);

  return (
    <MenuItem
      collapsed={false}
      to={favoritePath(entry)}
      label={label}
      icon={icon}
      meta={meta}
    />
  );
}

/**
 * The edit pages the editor opened last, newest first, without those
 * already in Favorites. Kept in the browser; not in the icon rail.
 */
export function RecentSection({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation();
  const { enabled, items, limit } = useRecentItems();
  const { isFavorite } = useFavorites();

  if (!enabled || collapsed) {
    return null;
  }

  const shown = items
    .filter((item) => !isFavorite(item.model, item.id))
    .slice(0, limit);

  if (shown.length === 0) {
    return null;
  }

  return (
    <Section
      storageKey="main-menu-section:recent"
      label={t("main_menu.recent")}
      collapsed={false}
    >
      {shown.map((item) => (
        <RecentRow key={`${item.model}:${item.id ?? ""}`} item={item} />
      ))}
    </Section>
  );
}
