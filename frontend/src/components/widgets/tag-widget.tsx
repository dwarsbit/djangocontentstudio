import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { TagInput } from "@/components/ui/tag-input";
import { useDebounced } from "@/hooks/use-debounced";
import { useHttp } from "@/hooks/use-http";
import type { Model, ModelField, TagWidgetOptions } from "@/types";

/**
 * A free-form tag input: tags are arbitrary strings, committed with
 * Enter, Tab or a comma. With the suggestions option, typing suggests
 * the tags already saved in the field, the most used first.
 */
export function TagWidget({
  value = [],
  onChange,
  model,
  name,
  options,
}: {
  field: ModelField;
  onChange(value: string[]): void;
  value?: string[];
  model?: Model;
  name?: string;
  options?: TagWidgetOptions;
}) {
  const { t } = useTranslation();
  const [text, setText] = useState("");
  const search = useDebounced(text.trim(), 200);
  const http = useHttp();
  const suggest = Boolean(options?.suggestions && model && name);
  const { data } = useQuery({
    queryKey: ["tag-suggestions", model?.label, name, search],
    enabled: suggest,
    staleTime: 30_000,
    retry: false,
    async queryFn() {
      const { data } = await http.get<{ tags: string[] }>(
        `/content/${model?.label}/tags/${name}`,
        { params: search ? { search } : {} },
      );

      return data.tags;
    },
  });

  // Values are string lists; tolerate anything else by normalizing to one.
  const tags = !value ? [] : Array.isArray(value) ? value : [value];

  return (
    <TagInput
      value={tags}
      onChange={onChange}
      placeholder={t("widgets.tag_widget.placeholder")}
      suggestions={suggest ? (data ?? []) : undefined}
      onInputChange={suggest ? setText : undefined}
    />
  );
}
