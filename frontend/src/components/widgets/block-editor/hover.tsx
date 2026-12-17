import { type RefObject, useEffect } from "react";

/**
 * The block under the pointer, innermost only, shows its tab and actions
 * (CSS hover would show every block around it too). Rendered inside the
 * editor's container, so it attaches wherever the document is: in the
 * form or in focus mode, which mounts its container a moment later.
 */
export function BlockHover({
  container,
}: {
  container: RefObject<HTMLDivElement | null>;
}) {
  useEffect(() => {
    const element = container.current;
    let hovered: Element | null = null;

    if (!element) {
      return;
    }

    const set = (next: Element | null) => {
      if (next !== hovered) {
        hovered?.classList.remove("cs-hover");
        next?.classList.add("cs-hover");
        hovered = next;
      }
    };
    const onOver = (event: MouseEvent) =>
      set((event.target as Element).closest?.(".cs-block") ?? null);
    const onLeave = () => set(null);

    element.addEventListener("mouseover", onOver);
    element.addEventListener("mouseleave", onLeave);
    return () => {
      element.removeEventListener("mouseover", onOver);
      element.removeEventListener("mouseleave", onLeave);
      set(null);
    };
  }, [container]);

  return null;
}
