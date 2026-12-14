import { type ReactNode, useState } from "react";
import { PiCheckBold } from "react-icons/pi";

import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { cn } from "@/lib/utils";

export interface PickerOption {
  value: string;
  label: string;
  // Shown before the label, such as a flag.
  icon?: ReactNode;
  // Extra words the search matches, such as a code.
  keywords?: string[];
}

/**
 * A searchable list of options in a popover, opened by its trigger: the
 * currency picker of the MoneyWidget and the CountryWidget's list.
 */
export function SearchablePicker({
  options,
  selected,
  onSelect,
  trigger,
  searchPlaceholder,
  emptyText,
  footer,
}: {
  options: PickerOption[];
  selected: string[];
  onSelect(value: string): void;
  trigger: ReactNode;
  searchPlaceholder: string;
  emptyText: string;
  // Below the options, such as a Clear item.
  footer?(close: () => void): ReactNode;
}) {
  const [open, setOpen] = useState(false);

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent className="w-72 p-0" align="start">
        <Command>
          <CommandInput placeholder={searchPlaceholder} />
          <CommandList className="scrollbar">
            <CommandEmpty>{emptyText}</CommandEmpty>
            <CommandGroup>
              {options.map((option) => (
                <CommandItem
                  key={option.value}
                  value={option.value}
                  keywords={[option.label, ...(option.keywords ?? [])]}
                  onSelect={() => {
                    onSelect(option.value);
                    setOpen(false);
                  }}
                >
                  {option.icon !== undefined && (
                    <span className="w-5 shrink-0 text-center">
                      {option.icon}
                    </span>
                  )}
                  <span className="min-w-0 flex-1 truncate">
                    {option.label}
                  </span>
                  <PiCheckBold
                    className={cn(
                      "size-3.5",
                      selected.includes(option.value)
                        ? "opacity-100"
                        : "opacity-0",
                    )}
                  />
                </CommandItem>
              ))}
            </CommandGroup>
            {footer?.(() => setOpen(false))}
          </CommandList>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
