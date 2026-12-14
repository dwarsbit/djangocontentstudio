"use client";

import * as React from "react";
import { PiXBold } from "react-icons/pi";

import { Badge } from "@/components/ui/badge";
import {
  Popover,
  PopoverAnchor,
  PopoverContent,
} from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export interface TagInputProps extends Omit<
  React.InputHTMLAttributes<HTMLInputElement>,
  "value" | "onChange"
> {
  /** Current list of tags (controlled). */
  value: string[];
  /** Called with the full next list of tags whenever it changes. */
  onChange: (tags: string[]) => void;
  /** Optional cap on number of tags. */
  maxTags?: number;
  /** Wrapper class name (the bordered "input-like" container). */
  className?: string;
  /**
   * Tags to suggest while the input has focus; those already added are
   * left out. Arrow keys move through them, Enter or a click adds one.
   */
  suggestions?: string[];
  /** Called with the text being typed, to narrow the suggestions. */
  onInputChange?: (text: string) => void;
}

/**
 * A shadcn/ui-style tag input.
 *
 * - Renders each tag as a <Badge> with an "x" remove button.
 * - New tags are committed on Enter, "," (comma), or on blur.
 * - Duplicate tags (case-insensitive) are ignored.
 * - Backspace on an empty input removes the last tag.
 *
 * Usage:
 *   const [tags, setTags] = React.useState<string[]>([])
 *   <TagInput value={tags} onChange={setTags} placeholder="Add a tag..." />
 */
export const TagInput = React.forwardRef<HTMLInputElement, TagInputProps>(
  (
    {
      value,
      onChange,
      maxTags,
      className,
      placeholder = "Add a tag...",
      disabled,
      suggestions,
      onInputChange,
      ...inputProps
    },
    ref,
  ) => {
    const [inputValue, setInputValueState] = React.useState("");
    const [focused, setFocused] = React.useState(false);
    const [highlighted, setHighlighted] = React.useState(-1);
    const listId = React.useId();

    const setInputValue = (text: string) => {
      setInputValueState(text);
      setHighlighted(-1);
      onInputChange?.(text);
    };
    const innerRef = React.useRef<HTMLInputElement>(null);
    const inputRef = (ref as React.RefObject<HTMLInputElement>) ?? innerRef;

    const atMax = typeof maxTags === "number" && value.length >= maxTags;
    const offered = (suggestions ?? []).filter(
      (suggestion) =>
        !value.some((tag) => tag.toLowerCase() === suggestion.toLowerCase()),
    );
    const showSuggestions = focused && !atMax && offered.length > 0;

    const commitTag = (raw: string) => {
      const tag = raw.trim();
      if (!tag) return;
      if (atMax) return;

      const exists = value.some((t) => t.toLowerCase() === tag.toLowerCase());
      if (exists) {
        setInputValue("");
        return;
      }

      onChange([...value, tag]);
      setInputValue("");
    };

    const removeTag = (index: number) => {
      if (disabled) return;
      const next = value.slice();
      next.splice(index, 1);
      onChange(next);
    };

    const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
      if (showSuggestions && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
        e.preventDefault();
        const step = e.key === "ArrowDown" ? 1 : -1;
        // -1 is the typed text; the steps wrap around the list.
        const size = offered.length + 1;
        setHighlighted((current) => ((current + 1 + step + size) % size) - 1);
        return;
      }

      if (e.key === "Escape" && highlighted >= 0) {
        setHighlighted(-1);
        return;
      }

      if (e.key === "Enter" || e.key === ",") {
        e.preventDefault();
        const suggestion =
          e.key === "Enter" && showSuggestions
            ? offered[highlighted]
            : undefined;
        commitTag(suggestion ?? inputValue);
        return;
      }

      // Tab commits the pending tag and lets focus move on with the natural
      // form order (blur would commit it otherwise, so this only makes the
      // commit happen before the leave).
      if (e.key === "Tab") {
        commitTag(inputValue);
        return;
      }

      if (e.key === "Backspace" && inputValue === "" && value.length > 0) {
        // Remove the last tag when backspacing on an empty field.
        removeTag(value.length - 1);
      }
    };

    const handleBlur = () => {
      setFocused(false);
      if (inputValue.trim()) {
        commitTag(inputValue);
      }
    };

    const field = (
      <div
        className={cn(
          "flex min-h-9 w-full flex-wrap items-center gap-1.5 rounded-md border border-input bg-background px-3 py-1 text-sm",
          "focus-within:border-ring focus-within:outline-none",
          disabled && "cursor-not-allowed opacity-50",
          className,
        )}
        onClick={() => inputRef.current?.focus()}
      >
        {value.map((tag, index) => (
          <Badge
            key={`${tag}-${index}`}
            variant="secondary"
            className="flex items-center gap-1 pr-1 font-normal"
          >
            <span>{tag}</span>
            <button
              type="button"
              aria-label={`Remove ${tag}`}
              disabled={disabled}
              onClick={(e) => {
                e.stopPropagation();
                removeTag(index);
              }}
              className={cn(
                "rounded-full p-0.5 outline-none",
                "hover:bg-muted-foreground/20 focus-visible:ring-1 focus-visible:ring-ring",
                disabled && "pointer-events-none",
              )}
            >
              <PiXBold className="size-3" />
            </button>
          </Badge>
        ))}

        <input
          {...inputProps}
          ref={inputRef}
          type="text"
          disabled={disabled || atMax}
          value={inputValue}
          onChange={(e) => setInputValue(e.target.value)}
          onKeyDown={handleKeyDown}
          onFocus={() => setFocused(true)}
          onBlur={handleBlur}
          role={suggestions ? "combobox" : undefined}
          aria-expanded={suggestions ? showSuggestions : undefined}
          aria-controls={suggestions ? listId : undefined}
          aria-autocomplete={suggestions ? "list" : undefined}
          aria-activedescendant={
            showSuggestions && highlighted >= 0
              ? `${listId}-${highlighted}`
              : undefined
          }
          placeholder={value.length === 0 ? placeholder : atMax ? "" : ""}
          className={cn(
            "flex-1 min-w-[80px] text-sm bg-transparent outline-none placeholder:text-muted-foreground",
            "disabled:cursor-not-allowed",
          )}
        />
      </div>
    );

    if (!suggestions) {
      return field;
    }

    // The list opens in a portal, so a card with hidden overflow around
    // the form does not cut it off. It opens and closes with the input's
    // focus and keeps the focus in the input.
    return (
      <Popover open={showSuggestions}>
        <PopoverAnchor asChild>{field}</PopoverAnchor>
        <PopoverContent
          asChild
          align="start"
          role="listbox"
          onOpenAutoFocus={(e) => e.preventDefault()}
          onCloseAutoFocus={(e) => e.preventDefault()}
          className="max-h-60 w-(--radix-popover-trigger-width) min-w-48 overflow-auto p-1 text-sm"
        >
          <ul id={listId}>
            {offered.map((suggestion, index) => (
              <li
                key={suggestion}
                id={`${listId}-${index}`}
                role="option"
                aria-selected={index === highlighted}
                className={cn(
                  "cursor-default rounded-sm px-2 py-1.5 select-none",
                  index === highlighted && "bg-accent text-accent-foreground",
                )}
                onMouseEnter={() => setHighlighted(index)}
                // Keeps the focus in the input, so blur does not add
                // the typed text first.
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => commitTag(suggestion)}
              >
                {suggestion}
              </li>
            ))}
          </ul>
        </PopoverContent>
      </Popover>
    );
  },
);

TagInput.displayName = "TagInput";
