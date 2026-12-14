import * as R from "ramda";
import React, { useCallback } from "react";
import { Link, type Path, useMatch } from "react-router";

import { Spinner } from "@/components/ui/spinner";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useHttp } from "@/hooks/use-http";
import { useRunButton } from "@/hooks/use-run-button";
import { isExternalUrl } from "@/lib/main-menu";
import { cn } from "@/lib/utils";
import type {
  ButtonResult,
  MainMenuButtonExtension,
  MainMenuLinkExtension,
} from "@/types";
import { ExtensionType } from "@/types";

/**
 * A row of the main menu: a link, or a button when it has no `to`.
 * Collapsed, only the icon shows, with the label as tooltip. `meta`
 * is quiet text at the row's end (a favorite's model); `action` is a
 * small button beside the row that shows on hover and focus.
 */
export function MenuItem({
  label,
  icon,
  to,
  collapsed,
  disabled,
  title,
  matchNested = false,
  meta,
  action,
  onClick,
}: {
  label: string;
  icon?: React.ReactNode | string;
  to?: Partial<Path> | string;
  collapsed: boolean;
  disabled?: boolean;
  title?: string;
  /** Also active on the pages below `to`, such as a model's edit page. */
  matchNested?: boolean;
  meta?: React.ReactNode;
  action?: React.ReactNode;
  onClick?(): void;
}) {
  const external = isExternalUrl(to);
  const Comp = external ? "a" : to ? Link : "button";
  const match = useMatch({
    path: external ? "" : `${to ?? ""}`,
    end: !matchNested,
  });
  const active = !R.isNil(to) && !external && !!match;

  const item = (
    <Comp
      // @ts-expect-error due to mixed component
      to={to && !external ? to : undefined}
      href={external ? (to as string) : undefined}
      target={external ? "_blank" : undefined}
      rel={external ? "noopener noreferrer" : undefined}
      type={to ? undefined : "button"}
      title={title}
      // The collapsed rail shows only the icon: the label names the item.
      aria-label={collapsed ? label : undefined}
      aria-current={active ? "page" : undefined}
      className={cn(
        "relative flex items-center h-8 rounded-md text-sm font-medium outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer disabled:opacity-50",
        active
          ? "bg-sidebar-accent text-sidebar-accent-foreground"
          : "text-sidebar-foreground/70 hover:bg-sidebar-accent/70 hover:text-sidebar-foreground",
        collapsed ? "w-9 mx-auto justify-center" : "w-full px-2 gap-2.5",
        // Room for the action on hover.
        !collapsed &&
          action &&
          "group-hover/row:pr-8 group-focus-within/row:pr-8",
      )}
      disabled={disabled}
      onClick={onClick}
    >
      {icon && <MenuIcon icon={icon} active={active} />}
      {!collapsed && (
        <span className="flex-1 truncate text-left first-letter:uppercase">
          {label}
        </span>
      )}
      {!collapsed && meta && (
        <span className="shrink-0 max-w-24 truncate text-xs font-normal text-muted-foreground first-letter:uppercase group-hover/row:hidden group-focus-within/row:hidden">
          {meta}
        </span>
      )}
    </Comp>
  );

  if (!collapsed) {
    if (!action) {
      return item;
    }

    return (
      <div className="group/row relative">
        {item}
        <div className="absolute right-1 top-1/2 -translate-y-1/2 opacity-0 group-hover/row:opacity-100 group-focus-within/row:opacity-100 has-[[data-state=open]]:opacity-100">
          {action}
        </div>
      </div>
    );
  }

  return (
    <Tooltip>
      <TooltipTrigger asChild>{item}</TooltipTrigger>
      <TooltipContent side="right" sideOffset={8}>
        <span className="first-letter:uppercase">{label}</span>
      </TooltipContent>
    </Tooltip>
  );
}

/** A menu row's icon: a component or a Phosphor font class. */
export function MenuIcon({
  icon,
  active = false,
}: {
  icon: React.ReactNode | string;
  active?: boolean;
}) {
  return (
    // Decorative: an icon font glyph would otherwise end up in the
    // item's accessible name.
    <span
      aria-hidden="true"
      className={cn(
        "shrink-0 flex items-center justify-center size-4 [&_svg]:size-4 text-base leading-none",
        active ? "text-foreground" : "text-muted-foreground",
      )}
    >
      {typeof icon === "string" ? <span className={cn(icon)} /> : icon}
    </span>
  );
}

/**
 * A MainMenuButton extension: runs the button's handle() on the server,
 * confirming first when it asks to, and shows its result.
 */
export function MenuButton({
  extension,
  collapsed,
}: {
  extension: MainMenuButtonExtension;
  collapsed: boolean;
}) {
  const http = useHttp();
  const { extension_id, config } = extension;
  const run = useCallback(async () => {
    const { data } = await http.post<ButtonResult>(
      `/extensions/${extension_id}/run`,
    );

    return data;
  }, [http, extension_id]);
  const { trigger, isPending } = useRunButton({ confirm: config.confirm, run });

  return (
    <MenuItem
      collapsed={collapsed}
      icon={
        isPending ? (
          <Spinner className="size-3" />
        ) : (
          <span className={config.icon ?? undefined} />
        )
      }
      label={config.label}
      disabled={isPending}
      onClick={trigger}
    />
  );
}

/** A MainMenuLink or MainMenuButton extension as a menu row. */
export function MenuExtension({
  extension,
  collapsed,
}: {
  extension: MainMenuLinkExtension | MainMenuButtonExtension;
  collapsed: boolean;
}) {
  return extension.extension_type === ExtensionType.MainMenuLink ? (
    <MenuItem
      collapsed={collapsed}
      to={extension.config.url}
      icon={<span className={extension.config.icon ?? undefined} />}
      label={extension.config.label}
    />
  ) : (
    <MenuButton collapsed={collapsed} extension={extension} />
  );
}
