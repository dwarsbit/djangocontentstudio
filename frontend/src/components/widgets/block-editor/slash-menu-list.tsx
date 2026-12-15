import type {
  SuggestionKeyDownProps,
  SuggestionProps,
} from "@tiptap/suggestion";
import {
  type Ref,
  useEffect,
  useImperativeHandle,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import { cn } from "@/lib/utils";

import type { SlashItem } from "./slash-menu";

export interface SlashMenuHandle {
  onKeyDown(props: SuggestionKeyDownProps): boolean;
}

export type SlashMenuListProps = SuggestionProps<SlashItem, SlashItem> & {
  ref?: Ref<SlashMenuHandle>;
};

export function SlashMenuList({ items, command, ref }: SlashMenuListProps) {
  const { t } = useTranslation();
  const [selected, setSelected] = useState(0);
  const [lastItems, setLastItems] = useState(items);
  const list = useRef<HTMLDivElement>(null);

  // Other items: back to the first.
  if (lastItems !== items) {
    setLastItems(items);
    setSelected(0);
  }

  useImperativeHandle(ref, () => ({
    onKeyDown: ({ event }) => {
      if (items.length === 0) {
        return false;
      }
      if (event.key === "ArrowDown") {
        setSelected((selected + 1) % items.length);
        return true;
      }
      if (event.key === "ArrowUp") {
        setSelected((selected - 1 + items.length) % items.length);
        return true;
      }
      if (event.key === "Enter" || event.key === "Tab") {
        command(items[selected]);
        return true;
      }
      return false;
    },
  }));

  useEffect(() => {
    list.current
      ?.querySelector('[aria-selected="true"]')
      ?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  const groups = (["blocks", "text"] as const)
    .map((group) => ({
      group,
      items: items.filter((item) => item.group === group),
    }))
    .filter(({ items }) => items.length > 0);

  return (
    <div
      ref={list}
      role="listbox"
      aria-label={t("widgets.block_editor.insert")}
      className="z-50 w-72 max-h-80 overflow-y-auto scrollbar rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
      data-testid="slash-menu"
    >
      {items.length === 0 && (
        <div className="py-4 text-center text-sm text-muted-foreground">
          {t("widgets.block_widget.no_results")}
        </div>
      )}
      {groups.map(({ group, items: groupItems }) => (
        <div key={group} role="group">
          <div className="px-2 py-1.5 text-xs font-medium text-muted-foreground">
            {t(`widgets.block_editor.group_${group}`)}
          </div>
          {groupItems.map((item) => {
            const index = items.indexOf(item);

            return (
              <button
                key={item.key}
                type="button"
                role="option"
                aria-selected={index === selected}
                className={cn(
                  "flex w-full items-center gap-2.5 rounded-sm px-2 py-1.5 text-left text-sm outline-none cursor-pointer",
                  index === selected && "bg-accent text-accent-foreground",
                )}
                onMouseEnter={() => setSelected(index)}
                onMouseDown={(event) => event.preventDefault()}
                onClick={() => command(item)}
              >
                <span className="size-8 shrink-0 flex items-center justify-center rounded-md border bg-background text-accent-foreground">
                  {item.icon}
                </span>
                <span className="min-w-0">
                  <span className="block font-medium">{item.label}</span>
                  {item.description && (
                    <span className="block text-xs text-muted-foreground truncate">
                      {item.description}
                    </span>
                  )}
                </span>
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}
