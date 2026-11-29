import {
  type ComponentType,
  useCallback,
  useLayoutEffect,
  useRef,
} from "react";

import { Skeleton } from "@/components/ui/skeleton";
import { InvalidInput } from "@/lib/invalid-input";
import { CustomBoundary } from "@/runtime/custom-boundary";
import { useCustomComponent } from "@/runtime/use-custom-component";
import type { ModelField, WidgetConfig } from "@/types";

import { FallbackWidget } from "./fallback-widget";

/** What a CustomWidget's component gets (CustomWidgetProps in the d.ts). */
export interface CustomWidgetProps {
  value: unknown;
  onChange(value: unknown): void;
  options: Record<string, unknown>;
  field: ModelField;
  name: string;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
  error: string | null;
  setError(message: string | null): void;
}

function invalid(value: unknown, message: string) {
  let text = "";

  try {
    text = typeof value === "string" ? value : (JSON.stringify(value) ?? "");
  } catch {
    // A value JSON cannot hold keeps no text.
  }

  return new InvalidInput(text, message, value);
}

/**
 * A widget of the project's own: the React component its script
 * registered under the config's component name, loaded on first use.
 * setError turns the value into an InvalidInput, which keeps the form
 * from saving it, and back.
 */
export function CustomWidget({
  config,
  value,
  onChange,
  field,
  name,
  id,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
}: {
  config: WidgetConfig;
  value: unknown;
  onChange(value: unknown): void;
  field: ModelField;
  name: string;
  id?: string;
  "aria-describedby"?: string;
  "aria-invalid"?: boolean;
}) {
  const state = useCustomComponent("widget", config.component, config.script);
  const draft = value instanceof InvalidInput ? value.value : value;
  const error = value instanceof InvalidInput ? value.message : null;

  // The latest draft and error, for calls in the same tick (onChange
  // then setError) that the props do not show yet.
  const latest = useRef({ draft, error });

  useLayoutEffect(() => {
    latest.current = { draft, error };
  }, [draft, error]);

  const handleChange = useCallback(
    (next: unknown) => {
      const { error: current } = latest.current;
      latest.current = { draft: next, error: current };
      onChange(current ? invalid(next, current) : next);
    },
    [onChange],
  );

  const setError = useCallback(
    (message: string | null) => {
      const { draft: current } = latest.current;
      const text = message ? String(message) : null;
      latest.current = { draft: current, error: text };
      onChange(text ? invalid(current, text) : current);
    },
    [onChange],
  );

  const fallback = <FallbackWidget value={draft} />;

  if (state.status === "loading") {
    return (
      <Skeleton className="h-8 w-full" data-testid="custom-widget-loading" />
    );
  }

  if (state.status === "failed") {
    return fallback;
  }

  const Widget = state.component as ComponentType<CustomWidgetProps>;

  return (
    <CustomBoundary
      kind="widget"
      name={config.component ?? ""}
      fallback={fallback}
    >
      <Widget
        value={draft ?? null}
        onChange={handleChange}
        options={config.options ?? {}}
        field={field}
        name={name}
        id={id}
        aria-describedby={ariaDescribedBy}
        aria-invalid={ariaInvalid}
        error={error}
        setError={setError}
      />
    </CustomBoundary>
  );
}
