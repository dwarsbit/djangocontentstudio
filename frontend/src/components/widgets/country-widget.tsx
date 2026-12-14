import { useTranslation } from "react-i18next";
import { PiCaretDownBold, PiXBold } from "react-icons/pi";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { CommandGroup, CommandItem } from "@/components/ui/command";
import { countryCodes, countryFlag } from "@/lib/countries";
import type { ModelField, WidgetProps } from "@/types";

import { type PickerOption, SearchablePicker } from "./searchable-picker";

/**
 * A django-countries CountryField: a searchable list of its countries,
 * each with its flag. With multiple=True the chosen countries show as
 * pills and the list adds to them.
 */
export function CountryWidget({
  field,
  value,
  onChange,
  id,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: {
  field?: ModelField;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
} & WidgetProps<string | string[] | null>) {
  const { t } = useTranslation();
  const multiple = Boolean(field?.multiple);
  const codes = countryCodes(value);
  const names = new Map(
    (field?.choices ?? []).map(([code, name]) => [String(code), name]),
  );
  const options: PickerOption[] = (field?.choices ?? []).map(
    ([code, name]) => ({
      value: String(code),
      label: name,
      icon: countryFlag(String(code)),
      keywords: [String(code)],
    }),
  );
  const label = (code: string) =>
    [countryFlag(code), names.get(code) ?? code].filter(Boolean).join(" ");

  const picker = (
    <SearchablePicker
      options={
        multiple
          ? options.filter((option) => !codes.includes(option.value))
          : options
      }
      selected={codes}
      onSelect={(code) => onChange(multiple ? [...codes, code] : code)}
      searchPlaceholder={t("widgets.country_widget.search")}
      emptyText={t("widgets.country_widget.no_results")}
      footer={
        !multiple && !field?.required && codes.length > 0
          ? (close) => (
              <CommandGroup>
                <CommandItem
                  value="__clear__"
                  onSelect={() => {
                    onChange("");
                    close();
                  }}
                >
                  {t("common.clear")}
                </CommandItem>
              </CommandGroup>
            )
          : undefined
      }
      trigger={
        <Button
          id={id}
          type="button"
          variant="outline"
          aria-describedby={ariaDescribedBy}
          aria-invalid={ariaInvalid}
          className="h-9 justify-between gap-2 font-normal shadow-none"
        >
          {multiple || codes.length === 0 ? (
            <span className="text-muted-foreground">
              {multiple
                ? t("widgets.country_widget.add")
                : t("widgets.country_widget.placeholder")}
            </span>
          ) : (
            <span className="truncate">{label(codes[0])}</span>
          )}
          <PiCaretDownBold className="size-3 opacity-60" />
        </Button>
      }
    />
  );

  if (!multiple) {
    return <div>{picker}</div>;
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {codes.map((code) => (
        <Badge
          key={code}
          variant="secondary"
          className="flex items-center gap-1 pr-1 font-normal"
        >
          <span>{label(code)}</span>
          <button
            type="button"
            aria-label={t("widgets.country_widget.remove", {
              country: names.get(code) ?? code,
            })}
            onClick={() => onChange(codes.filter((item) => item !== code))}
            className="rounded-full p-0.5 outline-none hover:bg-muted-foreground/20 focus-visible:ring-1 focus-visible:ring-ring"
          >
            <PiXBold className="size-3" />
          </button>
        </Badge>
      ))}
      {picker}
    </div>
  );
}
