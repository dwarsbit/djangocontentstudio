import { keepPreviousData, useQuery } from "@tanstack/react-query";
import * as R from "ramda";
import { useContext, useMemo, useState } from "react";
import { useFormContext } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { FiChevronDown } from "react-icons/fi";
import { PiArrowCounterClockwiseBold, PiCheckBold } from "react-icons/pi";

import { FallbackBadge } from "@/components/formats/fallback-value";
import {
  Command,
  CommandGroup,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import { Input } from "@/components/ui/input";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import { Spinner } from "@/components/ui/spinner";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { useFallback } from "@/hooks/use-fallback";
import { useHttp } from "@/hooks/use-http";
import { useRelatedObjectDialog } from "@/hooks/use-related-object-dialog";
import { DependentPickerContext } from "@/lib/dependent-choices";
import type { Model, Resource, WidgetProps } from "@/types";

import { CreateRelatedItem, EditRelatedButton } from "./related-object-dialog";
import { RelationGlyph } from "./relation-glyph";
import { RelationOption } from "./relation-option";

export function ForeignKeyWidget({
  name,
  model,
  value,
  onChange,
  options,
}: {
  name: string;
  model: Model;
} & WidgetProps<Resource | null>) {
  const { t } = useTranslation();
  const http = useHttp();
  const form = useFormContext();
  // The relations endpoint filters on the form's values (a studio's
  // get_related_<field> hook). They are read when the picker opens: the
  // popover is modal, so the form cannot change while it is open, and
  // subscribing to the whole form made every keystroke in any field
  // refetch the options.
  const [formValues, setFormValues] = useState<Record<string, unknown>>({});
  const [search, setSearch] = useState("");
  const [open, setOpen] = useState(false);
  // A field whose options depend on other form values
  // (limit_choices_to) sends those values, to its editor's endpoint.
  const dependent = useContext(DependentPickerContext);
  const relationsPath = dependent?.relationsPath ?? `/content/${model.label}`;
  const depends = dependent?.depends;
  const handleOpenChange = (nextOpen: boolean) => {
    if (nextOpen) {
      setFormValues(form.getValues());
    }

    setOpen(nextOpen);
  };
  const { data = [], isLoading } = useQuery({
    enabled: open,
    queryKey: [
      "related-model",
      model.label,
      name,
      formValues,
      relationsPath,
      depends ?? null,
      search,
    ],
    placeholderData: keepPreviousData,
    async queryFn() {
      const { data } = await http.post<Resource[]>(
        `${relationsPath}/relations/${name}`,
        {
          search,
          form: formValues,
          ...(depends && { depends }),
        },
      );

      return data;
    },
  });
  const relatedObjects = useRelatedObjectDialog({
    model,
    name,
    options,
    getRelationsBody: () => ({ form: form.getValues() }),
    onCreated: (option) => {
      setSearch("");
      onChange?.(option);
    },
    onEdited: (option) => onChange?.(option),
  });
  // Where the field takes its value from while it is empty
  // (ModelStudio.fallbacks): shown greyed out in its place.
  const fallback = useFallback<Resource>(model, name);
  const ghost = R.isNil(value) ? fallback.resolved : null;
  const fallbackFrom = fallback.resolved
    ? t("fallbacks.from", { source: fallback.resolved.source })
    : null;
  // A rule's label is a badge; a value copied on save needs none.
  const badge =
    fallback.config && !fallback.config.on_save ? fallback.config.label : null;
  const dataWithValue = useMemo<Resource[]>(() => {
    const withCurrent =
      !R.isNil(value) && R.isEmpty(search) ? [value, ...data] : data;

    // The current value's id may be a string where the options' are
    // numbers.
    return R.uniqBy((option) => String(option.id), withCurrent);
  }, [data, value, search]);

  return (
    <div className="flex items-center gap-2">
      {relatedObjects.dialog}
      <Popover modal open={open} onOpenChange={handleOpenChange}>
        <PopoverTrigger className="flex-1 min-w-0 font-medium text-foreground flex items-center justify-between text-left border border-border hover:border-ring cursor-pointer rounded-md px-3 h-9 select-none">
          {ghost ? (
            <div
              data-slot="fallback-value"
              title={fallbackFrom ?? undefined}
              className="flex-1 flex items-center gap-2 min-w-0 text-muted-foreground font-normal"
            >
              <span className="opacity-50 flex">
                <RelationGlyph
                  avatar={ghost.value.avatar}
                  initials={ghost.value.initials}
                  icon={ghost.value.icon}
                  size="size-4"
                  text="text-[9px]"
                />
              </span>
              <span className="line-clamp-1">{ghost.value.__str__}</span>
              {badge && <FallbackBadge label={badge} />}
              <span className="sr-only">{fallbackFrom}</span>
            </div>
          ) : (
            <div className="flex-1 flex items-center gap-2 min-w-0">
              <RelationGlyph
                avatar={value?.avatar}
                initials={value?.initials}
                icon={value?.icon}
                size="size-4"
                text="text-[9px]"
              />
              <span className="line-clamp-1">{value?.__str__}</span>
            </div>
          )}
          <FiChevronDown className="size-4 opacity-50" />
        </PopoverTrigger>
        <PopoverContent className="max-h-[400px] w-[var(--radix-popover-trigger-width)] overflow-hidden p-0 flex flex-col">
          <div className="border-b border-border">
            <Input
              autoFocus
              placeholder={t("common.search")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="border-0"
            />
          </div>
          <Command shouldFilter={false}>
            <CommandList className="scrollbar">
              {fallback.resolved && R.isEmpty(search) && (
                // The fallback comes first: choosing it empties the
                // field, which then follows (or, on save, copies) it.
                <CommandGroup heading={t("fallbacks.heading")}>
                  <CommandItem
                    data-slot="fallback-option"
                    onSelect={() => {
                      onChange?.(null);
                      handleOpenChange(false);
                    }}
                  >
                    <RelationOption option={fallback.resolved.value} />
                    {badge && <FallbackBadge label={badge} />}
                    {R.isNil(value) && (
                      <PiCheckBold
                        aria-label={t("fallbacks.selected")}
                        className="ml-auto size-4"
                      />
                    )}
                  </CommandItem>
                </CommandGroup>
              )}
              {isLoading ? (
                <div role="status" className="py-6 flex justify-center">
                  <Spinner />
                </div>
              ) : R.isEmpty(dataWithValue) ? (
                <div className="py-6 text-center text-sm text-muted-foreground select-none">
                  {t("widgets.relation_widget.no_results")}
                </div>
              ) : (
                <CommandGroup>
                  {dataWithValue.map((option) => (
                    <CommandItem
                      key={option.id}
                      onSelect={() => {
                        onChange?.(option);
                        handleOpenChange(false);
                      }}
                    >
                      <RelationOption option={option} />
                    </CommandItem>
                  ))}
                </CommandGroup>
              )}
            </CommandList>
            {relatedObjects.related && relatedObjects.canCreate && (
              <CreateRelatedItem
                model={relatedObjects.related}
                search={search}
                onSelect={() => {
                  handleOpenChange(false);
                  relatedObjects.openCreate(search);
                }}
              />
            )}
          </Command>
        </PopoverContent>
      </Popover>
      {fallback.config &&
        !fallback.config.on_save &&
        fallback.resolved &&
        !R.isNil(value) && (
          // Back to following the fallback.
          <Tooltip>
            <TooltipTrigger asChild>
              <button
                type="button"
                aria-label={t("fallbacks.reset", {
                  item: fallback.resolved.value.__str__,
                })}
                onClick={() => onChange?.(null)}
                className="shrink-0 rounded-md size-9 border border-border hover:border-ring flex items-center justify-center text-muted-foreground hover:text-foreground cursor-pointer outline-none focus-visible:ring-1 focus-visible:ring-ring"
              >
                <PiArrowCounterClockwiseBold className="size-4" />
              </button>
            </TooltipTrigger>
            <TooltipContent side="top">
              {t("fallbacks.reset", { item: fallback.resolved.value.__str__ })}
            </TooltipContent>
          </Tooltip>
        )}
      {relatedObjects.canEdit && value && (
        <EditRelatedButton
          option={value}
          onClick={() => relatedObjects.openEdit(value)}
        />
      )}
    </div>
  );
}
