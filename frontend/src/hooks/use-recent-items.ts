import { useEffect } from "react";

import { useDiscover } from "@/hooks/use-discover";
import { useMe } from "@/hooks/use-me";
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

  return {
    enabled: limit > 0,
    // Models the editor no longer sees are left out.
    items: limit > 0 ? items.filter((item) => known.has(item.model)) : [],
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
