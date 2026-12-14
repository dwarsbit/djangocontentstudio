import { useTranslation } from "react-i18next";

import { Badge } from "@/components/ui/badge";
import { countryCodes, countryFlag } from "@/lib/countries";
import type { ModelField } from "@/types";

import { MAX_CHIPS } from "./chip-list";

type Show = "name" | "code" | "flag";

/**
 * A django-countries CountryField as its flag and name (🇳🇱 Netherlands),
 * its flag and code (show="code") or its flag alone (show="flag"); the
 * last two keep the name on hover. Several countries show as the first
 * three, then "+N".
 */
export function CountryFormat({
  value,
  field,
  emptyValue,
  options,
}: {
  value: unknown;
  field?: ModelField;
  emptyValue?: string | null;
  options?: Record<string, unknown>;
}) {
  const { t } = useTranslation();
  const show = (options?.show as Show | undefined) ?? "name";
  const codes = countryCodes(value);
  const names = new Map(
    (field?.choices ?? []).map(([code, name]) => [String(code), name]),
  );

  if (codes.length === 0) {
    return <span>{emptyValue ?? ""}</span>;
  }

  const hidden = codes.slice(MAX_CHIPS);

  return (
    <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
      {codes.slice(0, MAX_CHIPS).map((code) => {
        const name = names.get(code) ?? code;
        const flag = countryFlag(code);
        const text = show === "name" ? name : show === "code" ? code : "";

        return (
          <span
            key={code}
            className="inline-flex items-center gap-1 whitespace-nowrap"
            title={show === "name" ? undefined : name}
          >
            {flag && <span aria-hidden={show !== "flag"}>{flag}</span>}
            {(text || !flag) && <span>{text || name}</span>}
            {show === "flag" && flag && <span className="sr-only">{name}</span>}
          </span>
        );
      })}
      {hidden.length > 0 && (
        <Badge
          variant="outline"
          title={hidden.map((code) => names.get(code) ?? code).join(", ")}
        >
          {t("formats.more", { count: hidden.length })}
        </Badge>
      )}
    </span>
  );
}
