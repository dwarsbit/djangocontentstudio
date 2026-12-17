import {
  createContext,
  type KeyboardEvent as ReactKeyboardEvent,
  useContext,
  useState,
} from "react";

import { isMac } from "@/lib/shortcuts";

/** Ctrl+Shift+F (⌘⇧F on macOS) opens a rich text field in focus mode. */
export function isFocusShortcut(event: KeyboardEvent | ReactKeyboardEvent) {
  return (
    (event.metaKey || event.ctrlKey) &&
    event.shiftKey &&
    !event.altKey &&
    event.key.toLowerCase() === "f"
  );
}

export function focusShortcutLabel() {
  return isMac() ? "⌘⇧F" : "Ctrl+Shift+F";
}

/**
 * Focus mode for a field with a Tiptap editor: `open` and the props for
 * the field's wrapper, which opens it on Ctrl+Shift+F.
 */
export function useFocusMode() {
  const [open, setOpen] = useState(false);

  return {
    open,
    setOpen,
    wrapperProps: {
      onKeyDown(event: ReactKeyboardEvent) {
        if (!open && isFocusShortcut(event)) {
          event.preventDefault();
          setOpen(true);
        }
      },
    },
  };
}

// The focus page's scrolling element, for menus that follow the text.
export const FocusScrollContext = createContext<HTMLElement | null>(null);

export function useFocusScroll() {
  return useContext(FocusScrollContext);
}
