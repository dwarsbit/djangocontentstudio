import { createContext, useContext } from "react";

/**
 * True inside a widget that shows a fallback value greyed out (see
 * FallbackFrame): the value is not the field's own, so the widget offers
 * nothing to remove, and what the editor picks replaces it instead of
 * adding to it.
 */
export const FallbackGhostContext = createContext(false);

export function useFallbackGhost(): boolean {
  return useContext(FallbackGhostContext);
}
