import { createContext, useContext } from "react";

/**
 * True inside a table's first column, which opens the row's item. A
 * format that would link elsewhere (an email, a URL, a file) shows its
 * value as plain text there, so the click opens the item.
 */
export const RowLinkContext = createContext(false);

export function useOpensRow() {
  return useContext(RowLinkContext);
}
