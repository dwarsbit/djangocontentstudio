import { useCallback, useSyncExternalStore } from "react";

import { safeStorage } from "@/lib/safe-storage";

// Every component reading a key re-renders when one writes it; other
// tabs learn of changes through the storage event.
const listeners = new Map<string, Set<() => void>>();
// The parsed value per key and the raw string it came from, so a read
// returns the same array until the stored value changes.
const cache = new Map<string, { raw: string | null; value: unknown[] }>();

const EMPTY: unknown[] = [];

function read<T>(key: string): T[] {
  const raw = safeStorage.get(key);
  const cached = cache.get(key);

  if (cached && cached.raw === raw) {
    return cached.value as T[];
  }

  let value: unknown[] = EMPTY;

  if (raw) {
    try {
      const parsed = JSON.parse(raw);
      value = Array.isArray(parsed) ? parsed : EMPTY;
    } catch {
      value = EMPTY;
    }
  }

  cache.set(key, { raw, value });

  return value as T[];
}

function notify(key: string) {
  listeners.get(key)?.forEach((listener) => listener());
}

function subscribe(key: string, listener: () => void) {
  const set = listeners.get(key) ?? new Set();
  set.add(listener);
  listeners.set(key, set);

  const onStorage = (event: StorageEvent) => {
    if (event.key === key) {
      listener();
    }
  };
  window.addEventListener("storage", onStorage);

  return () => {
    set.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function writeStoredList<T>(key: string, value: T[]) {
  safeStorage.set(key, JSON.stringify(value));
  notify(key);
}

export function readStoredList<T>(key: string): T[] {
  return read<T>(key);
}

/**
 * A list kept in localStorage under `key` (null: none, nothing kept),
 * shared by every component that reads the same key.
 */
export function useStoredList<T>(
  key: string | null,
): [T[], (update: (items: T[]) => T[]) => void] {
  const items = useSyncExternalStore(
    useCallback(
      (listener: () => void) => (key ? subscribe(key, listener) : () => {}),
      [key],
    ),
    () => (key ? read<T>(key) : (EMPTY as T[])),
  );
  const update = useCallback(
    (fn: (items: T[]) => T[]) => {
      if (key) {
        writeStoredList(key, fn(read<T>(key)));
      }
    },
    [key],
  );

  return [items, update];
}
