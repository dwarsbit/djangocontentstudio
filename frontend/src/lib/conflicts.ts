import axios from "axios";
import * as R from "ramda";

import { sameValue } from "@/lib/recovery";
import type { PresenceUser } from "@/types";

/**
 * Edit conflicts: a save from the edit page carries the values its
 * fields were loaded with (the base) and the fields the editor changed,
 * so the server keeps what someone else saved meanwhile in the other
 * fields, and refuses a save of a field both changed (409).
 */

// The latest change of an object made in the admin: on detail and save
// responses as a token, from the presence heartbeat in full.
export interface SavedMarker {
  // null when only the activity log knows (no token to compare).
  token: string | null;
  action: string | null;
  at: string | null;
  user: Omit<PresenceUser, "state"> | null;
  // Saved by the signed-in user, in another tab or window.
  own: boolean;
}

// A save's answer when it kept fields someone else saved meanwhile.
export interface KeptFields {
  fields: string[];
  saved: SavedMarker | null;
}

export interface EditConflict {
  conflicts: Record<string, { current: unknown }>;
  saved: SavedMarker | null;
}

// What the edit page receives with an object that is no field.
const RECEIVED_KEYS = ["__saved__", "__kept__"];

/** The object without the keys that only describe the response. */
export function withoutReceived<T extends Record<string, unknown>>(data: T): T {
  return R.omit(RECEIVED_KEYS, data) as T;
}

/** The names of the fields whose values differ from their base. */
export function changedFields(
  values: Record<string, unknown>,
  defaults: Record<string, unknown>,
): string[] {
  return Object.keys(values).filter(
    (name) =>
      !name.startsWith("__") &&
      name !== "id" &&
      !sameValue(values[name], defaults[name]),
  );
}

/** A save's body: the values, with the base and the changed fields. */
export function saveBody(
  values: Record<string, unknown>,
  base: Record<string, unknown> | null,
  changed: string[],
): Record<string, unknown> {
  const body = withoutReceived(values);

  return base
    ? { ...body, __base__: withoutReceived(base), __changed__: changed }
    : body;
}

/** The body of a save refused because both editors changed fields. */
export function getEditConflict(error: unknown): EditConflict | null {
  if (
    axios.isAxiosError(error) &&
    error.response?.status === 409 &&
    R.is(Object, error.response.data?.conflicts)
  ) {
    return {
      conflicts: error.response.data.conflicts,
      saved: error.response.data.saved ?? null,
    };
  }

  return null;
}

/**
 * The fields of a newer version that clash with the editor's changes:
 * changed fields whose value someone else changed too (the newer value
 * differs from the base and from the editor's).
 */
export function clashingFields(
  changed: string[],
  values: Record<string, unknown>,
  base: Record<string, unknown>,
  newer: Record<string, unknown>,
): string[] {
  return changed.filter(
    (name) =>
      name in newer &&
      !sameValue(newer[name], base[name]) &&
      !sameValue(newer[name], values[name]),
  );
}
