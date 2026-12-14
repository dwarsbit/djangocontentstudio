import { useTranslation } from "react-i18next";
import { PiCaretDownBold } from "react-icons/pi";

import {
  InputGroup,
  InputGroupAddon,
  InputGroupButton,
  InputGroupInput,
  InputGroupText,
} from "@/components/ui/input-group";
import { moneyValue } from "@/lib/money";
import type { ModelField, MoneyValue, WidgetProps } from "@/types";

import { SearchablePicker } from "./searchable-picker";

/**
 * A django-money MoneyField: the amount with its currency beside it, a
 * searchable picker of the field's currencies, or the currency as a
 * label when the field allows only one. An empty amount is no value.
 */
export function MoneyWidget({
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
} & WidgetProps<MoneyValue | null>) {
  const { t } = useTranslation();
  const currencies = field?.currencies ?? [];
  const money = moneyValue(value);
  const currency =
    money?.currency || field?.default_currency || currencies[0]?.[0] || "";

  function change(next: MoneyValue) {
    onChange(next.amount.trim() === "" && !field?.required ? null : next);
  }

  return (
    <InputGroup className="h-9 max-w-xs">
      <InputGroupInput
        id={id}
        inputMode="decimal"
        value={money?.amount ?? ""}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid}
        onChange={(e) => change({ amount: e.target.value, currency })}
      />
      <InputGroupAddon align="inline-end">
        {currencies.length > 1 ? (
          <SearchablePicker
            options={currencies.map(([code, name]) => ({
              value: code,
              label: `${code} · ${name}`,
              keywords: [name],
            }))}
            selected={[currency]}
            onSelect={(code) =>
              change({ amount: money?.amount ?? "", currency: code })
            }
            searchPlaceholder={t("widgets.money_widget.search")}
            emptyText={t("widgets.money_widget.no_results")}
            trigger={
              <InputGroupButton
                size="xs"
                aria-label={t("widgets.money_widget.currency", {
                  currency,
                })}
                className="font-medium tabular-nums"
              >
                {currency}
                <PiCaretDownBold className="size-3" />
              </InputGroupButton>
            }
          />
        ) : (
          <InputGroupText className="font-medium">{currency}</InputGroupText>
        )}
      </InputGroupAddon>
    </InputGroup>
  );
}
