import { useQuery } from "@tanstack/react-query";
import { useContext } from "react";
import { useWatch } from "react-hook-form";

import { ResourcePathContext } from "@/components/content-editor/resource-path";
import { useHttp } from "@/hooks/use-http";
import { normalize } from "@/lib/conditions";
import type { FallbackConfig, FallbackValue, Model } from "@/types";

// A name no form has, for useWatch without fields: it reads undefined.
const NO_FIELD = "__fallback_unset__";

/**
 * Where an empty field of the edit form takes its value from
 * (ModelStudio.fallbacks), and the value it leads to for the form's
 * current values: asked again whenever a field the paths start from
 * changes. Outside an editor, or for a field without a fallback, both
 * are null.
 */
export function useFallback<T = unknown>(
  model: Model,
  name: string,
): { config: FallbackConfig | null; resolved: FallbackValue<T> | null } {
  const http = useHttp();
  const resourcePath = useContext(ResourcePathContext);
  const config = model.admin?.fallbacks?.[name] ?? null;
  const fields = config?.fields ?? [];
  const watched = useWatch({
    name: ["id", "__fallbacks__", ...(fields.length ? fields : [NO_FIELD])],
  }) as unknown[] | undefined;
  const id = watched?.[0] ?? null;
  const initial = watched?.[1] as
    Record<string, FallbackValue | null> | undefined;
  const values: Record<string, unknown> = Object.fromEntries(
    fields.map((field, idx) => [field, normalize(watched?.[idx + 2] ?? null)]),
  );
  const enabled = config !== null && resourcePath !== null;

  const { data } = useQuery({
    enabled,
    queryKey: ["fallbacks", resourcePath, name, id, values],
    placeholderData: (previous) =>
      previous ??
      (initial && name in initial ? { [name]: initial[name] } : undefined),
    async queryFn() {
      const { data } = await http.post<Record<string, FallbackValue | null>>(
        `${resourcePath}/fallbacks`,
        { values, id, fields: [name] },
      );

      return data;
    },
  });

  return {
    config: enabled ? config : null,
    resolved: enabled
      ? ((data?.[name] as FallbackValue<T> | null | undefined) ?? null)
      : null,
  };
}
