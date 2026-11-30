import * as R from "ramda";
import {
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { PiInfo } from "react-icons/pi";

import { useHttp } from "@/hooks/use-http";
import { normalize } from "@/lib/conditions";
import {
  allowedChoices,
  choiceKey,
  type DependentPicker,
  DependentPickerContext,
  isEmptyValue,
  type LimitChoicesTo,
  missingFields,
} from "@/lib/dependent-choices";
import type { Model, Resource } from "@/types";

import { ResourcePathContext } from "./resource-path";

/**
 * A field whose options depend on other values of its form
 * (limit_choices_to): its widget offers only what fits those values,
 * waits with a hint while one of them is empty, and clears what no
 * longer fits when one changes, with a note saying why.
 *
 * Relation pickers ask the relations endpoint with the values the limit
 * reads; a field with choices filters its own choices.
 */
export function DependentChoices({
  limit,
  model,
  name,
  value,
  onChange,
  pathOf = R.identity,
  labelOf,
  children,
}: {
  limit: LimitChoicesTo;
  // The model whose fields[name] is the field.
  model: Model;
  name: string;
  value: unknown;
  onChange(value: unknown): void;
  // The form path of a field the limit reads, for a field of a block.
  pathOf?(name: string): string;
  // The label of a field the limit reads.
  labelOf(name: string): string;
  // The widget, with the model whose field offers only what fits.
  children(model: Model): ReactNode;
}) {
  const { t } = useTranslation();
  const http = useHttp();
  const resourcePath =
    useContext(ResourcePathContext) ?? `/content/${model.label}`;
  const paths = limit.fields.map(pathOf);
  const watched = useWatch({ name: paths }) as unknown[] | undefined;
  const raw: Record<string, unknown> = Object.fromEntries(
    limit.fields.map((field, idx) => [field, watched?.[idx]]),
  );
  const values: Record<string, unknown> = R.map(normalize, raw);
  const key = JSON.stringify(values);
  const field = model.fields[name];
  const missing = missingFields(limit, values);
  const labels = limit.fields.map(labelOf).join(", ");
  const [note, setNote] = useState<string | null>(null);
  // The value the last clear left, so the note goes once the editor
  // picks something else.
  const clearedTo = useRef<string | null>(null);
  const previousKey = useRef(key);
  const latest = useRef({ value, onChange });
  const run = useRef(0);

  // Declared first, so the effects below read this render's value.
  useEffect(() => {
    latest.current = { value, onChange };
  });

  useEffect(() => {
    if (
      clearedTo.current !== null &&
      JSON.stringify(value ?? null) !== clearedTo.current
    ) {
      clearedTo.current = null;
      setNote(null);
    }
  }, [value]);

  // A value that no longer fits is cleared once a value the limit reads
  // changes; values loaded with the form stay as they are.
  useEffect(() => {
    if (previousKey.current === key) {
      return;
    }

    previousKey.current = key;
    const current = latest.current.value;

    if (isEmptyValue(current)) {
      return;
    }

    const token = ++run.current;
    const clear = (kept: unknown, removed: string[]) => {
      if (token !== run.current || removed.length === 0) {
        return;
      }

      clearedTo.current = JSON.stringify(kept ?? null);
      latest.current.onChange(kept);
      setNote(
        t("dependent_choices.cleared", {
          count: removed.length,
          items: removed.join(", "),
          fields: labels,
        }),
      );
    };
    const many = Array.isArray(current);
    const items = (many ? current : [current]) as unknown[];
    const choiceLabel = (item: unknown) =>
      field?.choices?.find(
        ([choice]) => choiceKey(choice) === choiceKey(item),
      )?.[1] ?? choiceKey(item);
    const resourceLabel = (item: unknown) =>
      (item as Resource | null)?.__str__ ?? choiceKey(item);

    if (limit.choices) {
      const allowed = allowedChoices(limit, values) ?? new Set();
      const kept = items.filter((item) => allowed.has(choiceKey(item)));
      const removed = items.filter((item) => !allowed.has(choiceKey(item)));

      clear(
        many ? kept : typeof current === "string" ? "" : null,
        removed.map(choiceLabel),
      );
      return;
    }

    if (missing.length) {
      clear(many ? [] : null, items.map(resourceLabel));
      return;
    }

    const ids = items.map(normalize);

    http
      .post<Resource[]>(`${resourcePath}/relations/${name}`, {
        search: "",
        depends: values,
        ...(many ? { pks: ids } : { pk: ids[0] }),
      })
      .then(({ data }) => {
        const fits = new Set(data.map((option) => String(option.id)));
        const kept = items.filter((item) => fits.has(String(normalize(item))));
        const removed = items.filter(
          (item) => !fits.has(String(normalize(item))),
        );

        clear(many ? kept : null, removed.map(resourceLabel));
      })
      .catch(() => {
        // The server checks the value again on save.
      });
    // Runs when the values the limit reads change; the rest is read
    // from refs or derived from the same values.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const picker = useMemo<DependentPicker>(
    () => ({
      depends: values,
      relationsPath: resourcePath,
      prefill: Object.fromEntries(
        Object.entries(limit.prefill ?? {}).map(([related, form]) => [
          related,
          raw[form],
        ]),
      ),
    }),
    // values and raw are new objects each render; key covers them.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [key, resourcePath, limit.prefill],
  );

  // A field with choices offers those that fit, and the current value
  // (loaded with the form) until it is changed.
  const narrowed = useMemo<Model>(() => {
    const allowed = allowedChoices(limit, values);

    if (!allowed || !field?.choices) {
      return model;
    }

    const currentKeys = new Set(
      (Array.isArray(value) ? value : [value]).map(choiceKey),
    );

    return {
      ...model,
      fields: {
        ...model.fields,
        [name]: {
          ...field,
          choices: field.choices.filter(
            ([choice]) =>
              allowed.has(choiceKey(choice)) ||
              currentKeys.has(choiceKey(choice)),
          ),
        },
      },
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, model, name, field, value, limit]);

  // While a value the limit reads is empty, the field waits for it.
  const waiting = missing.length > 0 && isEmptyValue(value);

  return (
    <div className="space-y-1.5">
      <DependentPickerContext value={picker}>
        {waiting ? (
          // The field's own widget, disabled until the values it reads
          // are filled in.
          <div
            aria-disabled
            data-slot="dependent-choices-waiting"
            className="cursor-not-allowed"
          >
            <div inert className="pointer-events-none select-none opacity-50">
              {children(narrowed)}
            </div>
          </div>
        ) : (
          children(narrowed)
        )}
      </DependentPickerContext>
      {waiting && (
        <p
          role="note"
          className="flex items-start gap-1.5 text-xs text-muted-foreground"
        >
          <PiInfo className="size-3.5 mt-px shrink-0" />
          <span>
            {t("dependent_choices.choose_first", {
              field: labelOf(missing[0]),
            })}
          </span>
        </p>
      )}
      {note && (
        <p
          role="status"
          data-slot="dependent-choices-note"
          className="flex items-start gap-1.5 text-xs text-muted-foreground"
        >
          <PiInfo className="size-3.5 mt-px shrink-0" />
          <span>{note}</span>
        </p>
      )}
    </div>
  );
}
