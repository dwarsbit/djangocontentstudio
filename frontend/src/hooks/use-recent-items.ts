import { useEffect } from "react";

import { useDiscover } from "@/hooks/use-discover";
import { useMe } from "@/hooks/use-me";
import { useUpdatePreferences } from "@/hooks/use-profile";
import { useStoredList } from "@/lib/stored-list";
import { useTenant } from "@/tenant";

export interface RecentItem {
  model: string;
  // The object's id; null for a singleton, whose page is the model's.
  id: string | null;
  title: string;
  // When it was opened last (ms since the epoch).
  at: number;
}

// Kept beyond the shown count, so removing one still leaves a full list.
const KEPT = 20;

const same = (item: RecentItem, model: string, id: string | null) =>
  item.model === model && (item.id ?? null) === (id ?? null);

/** Where this user's list is kept: per user and per tenant. */
function useStorageKey() {
  const { data: me } = useMe();
  const { tenantId } = useTenant();

  return me ? `recent-items:${me.id}:${tenantId ?? ""}` : null;
}

/**
 * The edit pages the editor opened last, newest first, as many as
 * MAIN_MENU_RECENT (0: off). Kept in the browser.
 */
export function useRecentItems() {
  const { data: discover } = useDiscover();
  const limit = discover?.recent?.limit ?? 0;
  const [items, update] = useStoredList<RecentItem>(useStorageKey());
  const known = new Set((discover?.models ?? []).map((model) => model.label));
  const { show } = useShowRecent();
  const enabled = limit > 0 && show;

  return {
    enabled,
    // Models the editor no longer sees are left out.
    items: enabled ? items.filter((item) => known.has(item.model)) : [],
    limit,
    remove(model: string, id: string | null) {
      update((items) => items.filter((item) => !same(item, model, id)));
    },
    record(model: string, id: string | null, title: string) {
      update((items) =>
        [
          { model, id, title, at: Date.now() },
          ...items.filter((item) => !same(item, model, id)),
        ].slice(0, KEPT),
      );
    },
  };
}

/**
 * Whether the editor shows recent pages: a preference with the
 * preferences app, kept in this browser without it. `available` is
 * false when MAIN_MENU_RECENT turns them off for everyone.
 */
export function useShowRecent() {
  const { data: discover } = useDiscover();
  const { data: me } = useMe();
  const { mutate: savePreferences } = useUpdatePreferences();
  const stored = !!discover?.recent?.stored;
  // A one-entry list: [true] while hidden in this browser.
  const [hidden, setHidden] = useStoredList<boolean>(
    !stored && me ? `recent-hidden:${me.id}` : null,
  );

  return {
    available: (discover?.recent?.limit ?? 0) > 0,
    stored,
    show: stored ? discover?.recent?.show !== false : hidden[0] !== true,
    setShow(
      show: boolean,
      options?: { onSuccess?(): void; onError?(error: unknown): void },
    ) {
      if (stored) {
        savePreferences(
          { show_recent: show },
          {
            onSuccess: () => options?.onSuccess?.(),
            onError: options?.onError,
          },
        );
      } else {
        setHidden(() => (show ? [] : [true]));
        options?.onSuccess?.();
      }
    },
  };
}

/**
 * Records an edit page as opened: when it loads and when its title
 * changes (a save can rename it).
 */
export function useRecordRecent(
  model: string | undefined,
  id: string | null | undefined,
  title: string | undefined,
) {
  const { enabled, record } = useRecentItems();

  useEffect(() => {
    if (enabled && model && id !== undefined && title) {
      record(model, id, title);
    }
    // record changes with every render; the page and title decide.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, model, id, title]);
}
