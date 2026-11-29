import type { ComponentType } from "react";

import { CustomBoundary } from "@/runtime/custom-boundary";
import { useCustomComponent } from "@/runtime/use-custom-component";
import type { FormatConfig, FormatDisplay, ModelField } from "@/types";

import { TextFormat } from "./text-format";

/** What a CustomFormat's component gets (CustomFormatProps in the d.ts). */
export interface CustomFormatProps {
  value: unknown;
  options: Record<string, unknown>;
  field?: ModelField;
  display: FormatDisplay;
  emptyValue?: string | null;
}

/**
 * A format of the project's own: the React component its script
 * registered under the config's component name, loaded on first use.
 * Until it loads nothing shows; if it fails, the value shows as text.
 */
export function CustomFormat({
  config,
  value,
  field,
  emptyValue,
  display = "cell",
}: {
  config: FormatConfig;
  value: unknown;
  field?: ModelField;
  emptyValue?: string | null;
  display?: FormatDisplay;
}) {
  const state = useCustomComponent("format", config.component, config.script);
  const fallback = (
    <TextFormat
      value={
        typeof value === "object" && value !== null
          ? JSON.stringify(value)
          : value
      }
      emptyValue={emptyValue}
      display={display}
    />
  );

  if (state.status === "loading") {
    return <span aria-busy="true" data-testid="custom-format-loading" />;
  }

  if (state.status === "failed") {
    return fallback;
  }

  const Format = state.component as ComponentType<CustomFormatProps>;

  return (
    <CustomBoundary
      kind="format"
      name={config.component ?? ""}
      fallback={fallback}
    >
      <Format
        value={value ?? null}
        options={config.options ?? {}}
        field={field}
        display={display}
        emptyValue={emptyValue}
      />
    </CustomBoundary>
  );
}
