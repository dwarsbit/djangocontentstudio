import * as R from "ramda";
import React, { useCallback, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { LuMonitorCog, LuMoon, LuSun } from "react-icons/lu";
import {
  PiCaretUpDownBold,
  PiClockCounterClockwiseBold,
  PiHouseSimpleBold,
  PiImageBold,
  PiMagnifyingGlassBold,
  PiPulseBold,
  PiSidebarSimpleBold,
  PiSignOutBold,
  PiUserCircleBold,
} from "react-icons/pi";
import { TbCommand } from "react-icons/tb";
import { Link, useNavigate } from "react-router";
import { toast } from "sonner";

import { useAuth } from "@/auth";
import {
  EnvironmentBadge,
  EnvironmentDot,
  SiteLogo,
} from "@/components/branding";
import { NotificationsMenuItem } from "@/components/notifications/menu-item";
import { type Theme, useTheme } from "@/components/theme-provider";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { UserAvatar } from "@/components/ui/user-avatar";
import { useAdminInfo } from "@/hooks/use-admin-info";
import { useAuditLogEnabled } from "@/hooks/use-audit-log";
import { useEnvironment, useHasLogo } from "@/hooks/use-branding";
import { useDiscover } from "@/hooks/use-discover";
import { useHttp } from "@/hooks/use-http";
import { useMe } from "@/hooks/use-me";
import { NARROW_QUERY, useMediaQuery } from "@/hooks/use-media-query";
import { useRunButton } from "@/hooks/use-run-button";
import { useStatusEnabled, useStatusSummary } from "@/hooks/use-status";
import { getPageLanguages } from "@/lib/languages";
import { safeStorage } from "@/lib/safe-storage";
import { cn, getInitials } from "@/lib/utils";
import { useTenant } from "@/tenant";
import {
  type ButtonResult,
  ExtensionType,
  type MainMenuButtonExtension,
  type MainMenuLinkExtension,
  type UserMenuButtonExtension,
  type UserMenuLinkExtension,
} from "@/types";

type AnyMenuExtension =
  | MainMenuLinkExtension
  | MainMenuButtonExtension
  | UserMenuLinkExtension
  | UserMenuButtonExtension;

import { groupedExtensionIds, isExternalUrl } from "@/lib/main-menu";

import { MenuExtension, MenuItem } from "./menu-item";
import {
  FavoritesSection,
  ModelGroupSection,
  RecentSection,
} from "./menu-sections";
import { TenantSelector } from "./tenant-selector";

/**
 * Links and buttons of the given types, ordered by weight (lower
 * first); equal weights keep the order of the site's extensions.
 */
function useMenuExtensions<T extends AnyMenuExtension["extension_type"]>(
  types: T[],
) {
  const { data: discover } = useDiscover();

  return R.sortBy(
    (extension) => extension.config.weight ?? 0,
    discover?.extensions.filter(
      (
        extension,
      ): extension is Extract<AnyMenuExtension, { extension_type: T }> =>
        (types as string[]).includes(extension.extension_type),
    ) ?? [],
  );
}

/**
 * The main menu: the site (or the tenant), the search trigger, the
 * pages and extensions, the model groups as headings with their models
 * listed under them, and the user menu. Collapsed, or below 1024px, it
 * is a rail of icons with tooltips.
 */
export function MainMenu({ onOpenPalette }: { onOpenPalette(): void }) {
  const { t } = useTranslation();
  const { data: adminInfo } = useAdminInfo();
  const { data: discover } = useDiscover();
  const { enabled: tenant } = useTenant();
  const narrow = useMediaQuery(NARROW_QUERY);
  const [collapsedByUser, setCollapsedByUser] = useState(
    () => safeStorage.get("main-menu-collapsed") === "true",
  );
  const collapsed = narrow || collapsedByUser;

  useEffect(() => {
    safeStorage.set("main-menu-collapsed", String(collapsedByUser));
  }, [collapsedByUser]);

  const menuExtensions = useMenuExtensions([
    ExtensionType.MainMenuLink,
    ExtensionType.MainMenuButton,
  ]);
  const grouped = groupedExtensionIds(discover?.model_groups ?? []);

  return (
    <nav
      aria-label={t("main_menu.title")}
      className={cn(
        "shrink-0 flex flex-col bg-sidebar text-sidebar-foreground border-r border-sidebar-border transition-[width] duration-200 select-none",
        collapsed ? "w-14" : "w-60",
      )}
    >
      <div
        className={cn(
          "h-14 shrink-0 flex items-center",
          collapsed ? "justify-center" : "pl-4 pr-2 gap-2",
        )}
      >
        {tenant ? (
          <>
            <TenantSelector collapsed={collapsed} />
            {!collapsed && <EnvironmentBadge />}
          </>
        ) : (
          <Brand
            collapsed={collapsed}
            name={adminInfo?.site_header ?? ""}
            onExpand={narrow ? undefined : () => setCollapsedByUser(false)}
          />
        )}
        {!collapsed && (
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon-xs"
                className="text-muted-foreground"
                aria-label={t("main_menu.collapse")}
                onClick={() => setCollapsedByUser(true)}
              >
                <PiSidebarSimpleBold />
              </Button>
            </TooltipTrigger>
            <TooltipContent side="right">
              {t("main_menu.collapse")}
            </TooltipContent>
          </Tooltip>
        )}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto scrollbar px-2 pb-2 space-y-0.5">
        <SearchTrigger collapsed={collapsed} onClick={onOpenPalette} />
        <div className="h-2" />
        <MenuItem
          collapsed={collapsed}
          to="/"
          icon={<PiHouseSimpleBold />}
          label={t("main_menu.dashboard")}
        />
        {discover?.notifications?.enabled && (
          <NotificationsMenuItem collapsed={collapsed} />
        )}
        {discover?.media_library.enabled && (
          <MenuItem
            collapsed={collapsed}
            to="/media-library"
            icon={<PiImageBold />}
            label={t("main_menu.media_library")}
          />
        )}
        {menuExtensions
          // Those placed in a group show there instead.
          .filter((extension) => !grouped.has(extension.extension_id))
          .map((extension) => (
            <MenuExtension
              key={extension.extension_id}
              extension={extension}
              collapsed={collapsed}
            />
          ))}

        <FavoritesSection collapsed={collapsed} />
        <RecentSection collapsed={collapsed} />

        {discover?.model_groups.map((group) => (
          <ModelGroupSection
            key={group.name}
            group={group}
            collapsed={collapsed}
          />
        ))}
      </div>

      <UserMenu collapsed={collapsed} />
    </nav>
  );
}

/** The site: its mark and its name; collapsed, the mark expands the menu. */
function Brand({
  collapsed,
  name,
  onExpand,
}: {
  collapsed: boolean;
  name: string;
  // Absent on narrow screens, where the menu cannot expand.
  onExpand?: () => void;
}) {
  const { t } = useTranslation();
  const environment = useEnvironment();
  const hasLogo = useHasLogo();
  const mark = (
    <div className="relative size-6 shrink-0">
      {hasLogo ? (
        <SiteLogo className="size-6 rounded-md" />
      ) : (
        <div className="size-6 rounded-md bg-gradient-to-tl from-gray-900 to-gray-600 dark:from-gray-100 dark:to-gray-400 text-gray-50 dark:text-gray-900 flex items-center justify-center text-xs font-black">
          {name[0]}
        </div>
      )}
      {collapsed && <EnvironmentDot className="absolute -top-1 -right-1" />}
    </div>
  );
  // The collapsed menu has no room for the badge: its label goes in the
  // tooltip and the accessible name.
  const expandLabel = environment
    ? `${t("main_menu.expand")} · ${environment.label}`
    : t("main_menu.expand");

  if (collapsed && onExpand) {
    return (
      <Tooltip>
        <TooltipTrigger asChild>
          <button
            type="button"
            aria-label={expandLabel}
            className="rounded-md outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer"
            onClick={onExpand}
          >
            {mark}
          </button>
        </TooltipTrigger>
        <TooltipContent side="right">{expandLabel}</TooltipContent>
      </Tooltip>
    );
  }

  if (collapsed) {
    return (
      <span title={environment?.label}>
        {mark}
        {environment && <span className="sr-only">{environment.label}</span>}
      </span>
    );
  }

  return (
    <div className="flex-1 min-w-0 flex items-center gap-2">
      {mark}
      <h2 className="font-semibold text-base truncate">{name}</h2>
      <EnvironmentBadge />
    </div>
  );
}

function SearchTrigger({
  collapsed,
  onClick,
}: {
  collapsed: boolean;
  onClick(): void;
}) {
  const { t } = useTranslation();
  const isMac = navigator.platform.toUpperCase().includes("MAC");

  if (collapsed) {
    return (
      <MenuItem
        collapsed
        icon={<PiMagnifyingGlassBold />}
        label={t("palette.open")}
        title={t("palette.open")}
        onClick={onClick}
      />
    );
  }

  return (
    <button
      type="button"
      title={t("palette.open")}
      onClick={onClick}
      className="w-full h-8 flex items-center gap-2 rounded-md border bg-background shadow-xs px-2.5 text-sm text-muted-foreground hover:border-ring hover:text-foreground outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer"
    >
      <PiMagnifyingGlassBold className="shrink-0" />
      <span className="flex-1 text-left truncate">{t("palette.open")}</span>
      <kbd className="inline-flex items-center gap-0.5 rounded-sm border bg-background px-1 font-sans text-[11px] font-medium text-muted-foreground">
        {isMac ? (
          <>
            <TbCommand />
            <span>K</span>
          </>
        ) : (
          "Ctrl K"
        )}
      </kbd>
    </button>
  );
}

function UserMenu({ collapsed }: { collapsed: boolean }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { logout } = useAuth();
  const { data: me } = useMe();
  const { data: adminInfo } = useAdminInfo();
  const { data: discover } = useDiscover();
  const { theme, setTheme } = useTheme();
  const menuExtensions = useMenuExtensions([
    ExtensionType.UserMenuLink,
    ExtensionType.UserMenuButton,
  ]);

  const statusEnabled = useStatusEnabled();
  const auditLogEnabled = useAuditLogEnabled();
  const { data: summary } = useStatusSummary();
  // A dot on the avatar and the menu item while a service is degraded
  // or down.
  const attention =
    statusEnabled &&
    (summary?.status === "down" || summary?.status === "degraded")
      ? summary.status
      : null;

  if (!me) {
    return null;
  }

  const name = `${me.first_name ?? ""} ${me.last_name ?? ""}`.trim();
  // "Alex Morgan" is AM: the first letters of the first and last name.
  const initials = getInitials(name || me.username || "");

  return (
    <div className="p-2 border-t border-sidebar-border">
      <DropdownMenu>
        <DropdownMenuTrigger
          className={cn(
            "flex items-center rounded-md outline-none focus-visible:ring-3 focus-visible:ring-ring cursor-pointer hover:bg-sidebar-accent data-[state=open]:bg-sidebar-accent",
            collapsed
              ? "size-9 mx-auto justify-center"
              : "w-full gap-2.5 h-10 px-2 text-left",
          )}
          aria-label={collapsed ? name || me.username : undefined}
        >
          <span className="relative shrink-0">
            <UserAvatar
              name={name || me.username}
              initials={initials}
              className="size-7 [&_[data-slot=avatar-fallback]]:text-[11px]"
            />
            {attention && (
              <span
                data-slot="status-dot"
                role="img"
                aria-label={t(`status.summary.${attention}`)}
                className={cn(
                  "absolute -top-0.5 -right-0.5 size-2.5 rounded-full ring-2 ring-sidebar",
                  attention === "down" ? "bg-destructive" : "bg-warning",
                )}
              />
            )}
          </span>
          {!collapsed && (
            <>
              <div className="flex-1 min-w-0">
                <div className="font-medium truncate leading-tight">
                  {name || me.username}
                </div>
                {name && (
                  <div className="text-[11px] text-muted-foreground truncate leading-tight">
                    {me.username}
                  </div>
                )}
              </div>
              <PiCaretUpDownBold className="size-3.5 text-muted-foreground shrink-0" />
            </>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent
          side="top"
          align="start"
          className={cn(
            "p-0",
            !collapsed && "w-(--radix-dropdown-menu-trigger-width)",
          )}
        >
          <div className="px-3 py-2.5 border-b leading-tight">
            <div className="font-semibold">{name || me.username}</div>
            {name && (
              <div className="text-xs text-muted-foreground">{me.username}</div>
            )}
          </div>
          <div className="p-1">
            <DropdownMenuItem asChild>
              <Link to="/profile">
                {t("main_menu.profile")}
                <PiUserCircleBold />
              </Link>
            </DropdownMenuItem>
            {statusEnabled && (
              <DropdownMenuItem asChild>
                <Link to="/status">
                  <span className="flex-1 flex items-center gap-2">
                    {t("main_menu.status")}
                    {attention && (
                      <span
                        className={cn(
                          "size-1.5 rounded-full",
                          attention === "down"
                            ? "bg-destructive"
                            : "bg-warning",
                        )}
                      />
                    )}
                  </span>
                  <PiPulseBold />
                </Link>
              </DropdownMenuItem>
            )}
            {auditLogEnabled && (
              <DropdownMenuItem asChild>
                <Link to="/audit-log">
                  {t("main_menu.audit_log")}
                  <PiClockCounterClockwiseBold />
                </Link>
              </DropdownMenuItem>
            )}
            <DropdownMenuSeparator />
            <div className="flex items-center justify-between gap-2 pl-2 pr-1 py-1 text-sm">
              <span>{t("main_menu.theme")}</span>
              <ToggleGroup
                type="single"
                value={theme}
                size="sm"
                variant="outline"
                onValueChange={(value) => {
                  if (value) {
                    setTheme(value as Theme);
                  }
                }}
              >
                <ToggleGroupItem
                  value="system"
                  aria-label={t("palette.theme_system")}
                >
                  <LuMonitorCog />
                </ToggleGroupItem>
                <ToggleGroupItem
                  value="light"
                  aria-label={t("palette.theme_light")}
                >
                  <LuSun />
                </ToggleGroupItem>
                <ToggleGroupItem
                  value="dark"
                  aria-label={t("palette.theme_dark")}
                >
                  <LuMoon />
                </ToggleGroupItem>
              </ToggleGroup>
            </div>
            <LanguageMenu />
            <DropdownMenuSeparator />
            {menuExtensions.length > 0 && (
              <>
                {menuExtensions.map((extension) =>
                  extension.extension_type === ExtensionType.UserMenuLink ? (
                    <UserMenuLinkItem
                      key={extension.extension_id}
                      url={extension.config.url}
                      label={extension.config.label}
                      icon={extension.config.icon}
                    />
                  ) : (
                    <UserMenuButtonItem
                      key={extension.extension_id}
                      extension={extension}
                    />
                  ),
                )}
                <DropdownMenuSeparator />
              </>
            )}
            <DropdownMenuItem
              onClick={() => {
                logout().then((loggedOut) => {
                  if (loggedOut) {
                    navigate("/login");
                  }
                });
              }}
            >
              {t("main_menu.log_out")}
              <PiSignOutBold />
            </DropdownMenuItem>
          </div>
          {adminInfo && (
            <div className="px-3 py-2 bg-muted border-t text-xs text-muted-foreground flex items-center justify-between gap-2 cursor-default">
              <span className="truncate">{adminInfo.site_title}</span>
              {discover?.version && <span>{`v${discover.version}`}</span>}
            </div>
          )}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
}

/**
 * The language picker: sets Django's language cookie and reloads, so the
 * menus and the labels and errors from the server switch together. Shown
 * when the project offers more than one language.
 */
function LanguageMenu() {
  const { t, i18n } = useTranslation();
  const http = useHttp();
  const [languages] = useState(getPageLanguages);
  const [pending, setPending] = useState(false);

  if (languages.length < 2) {
    return null;
  }

  const current =
    languages.find((language) => language.locale === i18n.language) ??
    languages.find(
      (language) => language.locale === i18n.language?.split("-")[0],
    );

  return (
    <DropdownMenuSub>
      <DropdownMenuSubTrigger disabled={pending} className="gap-2">
        <span>{t("main_menu.language")}</span>
        <span className="ml-auto text-muted-foreground truncate">
          {current?.name}
        </span>
      </DropdownMenuSubTrigger>
      <DropdownMenuSubContent>
        <DropdownMenuRadioGroup
          value={current?.code}
          onValueChange={(code) => {
            if (code === current?.code) {
              return;
            }

            setPending(true);
            http
              .post("/language", { language: code })
              .then(() => window.location.reload())
              .catch(() => {
                setPending(false);
                toast.error(t("main_menu.language_failed"));
              });
          }}
        >
          {languages.map((language) => (
            <DropdownMenuRadioItem
              key={language.code}
              value={language.code}
              lang={language.locale}
            >
              {language.name}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuSubContent>
    </DropdownMenuSub>
  );
}

/** A UserMenuLink extension: a path in the admin, or a new tab. */
function UserMenuLinkItem({
  url,
  label,
  icon,
}: {
  url: string;
  label: string;
  icon: string | null;
}) {
  const content = (
    <>
      <span className="first-letter:uppercase">{label}</span>
      {icon && <span className={cn(icon, "text-muted-foreground")} />}
    </>
  );

  return (
    <DropdownMenuItem asChild>
      {isExternalUrl(url) ? (
        <a href={url} target="_blank" rel="noopener noreferrer">
          {content}
        </a>
      ) : (
        <Link to={url}>{content}</Link>
      )}
    </DropdownMenuItem>
  );
}

/**
 * A UserMenuButton extension: runs the button's handle() on the server
 * like a MainMenuButton.
 */
function UserMenuButtonItem({
  extension,
}: {
  extension: UserMenuButtonExtension;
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
    <DropdownMenuItem disabled={isPending} onClick={trigger}>
      <span className="first-letter:uppercase">{config.label}</span>
      {config.icon && (
        <span className={cn(config.icon, "text-muted-foreground")} />
      )}
    </DropdownMenuItem>
  );
}
